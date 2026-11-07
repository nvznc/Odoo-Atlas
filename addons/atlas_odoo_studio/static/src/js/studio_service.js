import { reactive } from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { registry } from "@web/core/registry";
import {
    absolutePath,
    applyOperation,
    buildNodeModel,
    canBeDragged,
    canContainChildren,
    collectFieldNames,
    findElement,
    findModelNode,
    isSameOrDescendant,
    markArch,
    normalizeResId,
    parseArch,
    planInsertion,
    planMove,
    removeTag,
    serializeArch,
} from "./studio_arch";
import { fieldMetadata, parseSelectionText } from "./studio_fields";
import { HeaderButtonDialog } from "./studio_header_button_dialog";
import {
    aspectFromElement,
    iconFromElement,
    newButtonMarker,
    normalizeIcon,
    smartButtonNodeXml,
    studioMarkerFromElement,
} from "./studio_buttons";
import { NewFieldDialog } from "./studio_new_field_dialog";

const BOOLEAN_ATTRIBUTES = new Set(["invisible", "readonly", "required", "nolabel"]);
const TEXT_ATTRIBUTES = ["string", "widget", "placeholder", "help"];
const MAX_PREVIEW_FIELDS = 60;
const PREVIEW_ROWS = 3;

function isTruthyAttribute(value) {
    return (
        value === true ||
        value === 1 ||
        ["1", "true", "yes", "True"].includes(String(value ?? "").trim())
    );
}

function emptyAttrForm() {
    return {
        string: "",
        widget: "",
        placeholder: "",
        help: "",
        required: false,
        readonly: false,
        invisible: false,
        nolabel: false,
    };
}

function clone(value) {
    return value === undefined ? value : JSON.parse(JSON.stringify(value));
}

function errorMessage(error) {
    return error?.data?.message || error?.message || String(error);
}

/**
 * Convierte la lista de la paleta en el diccionario que espera `View`.
 * El backend envía `view_fields` con la descripción completa; esta función
 * solo cubre el caso de una respuesta antigua o incompleta.
 * @param {string} model
 * @param {object[]} fields
 * @param {object} viewFields
 * @param {object} relatedModels
 * @returns {{fields: object, relatedModels: object}}
 */
function normalizeViewMetadata(model, fields, viewFields, relatedModels) {
    if (viewFields && Object.keys(viewFields).length) {
        return {
            fields: viewFields,
            relatedModels:
                relatedModels && Object.keys(relatedModels).length
                    ? relatedModels
                    : { [model]: { fields: viewFields } },
        };
    }
    const fallback = {};
    for (const field of fields || []) {
        fallback[field.name] = {
            type: field.ttype,
            string: field.string,
            relation: field.relation,
            required: field.required,
            readonly: field.readonly,
            selection: field.selection || [],
        };
    }
    return { fields: fallback, relatedModels: { [model]: { fields: fallback } } };
}

function parseSelection(text) {
    return parseSelectionText(text);
}

export const studioService = {
    dependencies: ["orm", "dialog", "notification", "action"],
    start(env, { orm, dialog, notification, action }) {
        const service = {
            env,
            orm,
            dialog,
            notification,
            action,
            /** Documento XML vigente (no reactivo). */
            _doc: null,
            /** Firma de los campos ya consultados para la vista previa. */
            _fetchedFields: "",
            _valuesPending: false,
            /** Firma de los valores de los botones de cabecera ya consultados. */
            _headerValuesSignature: "",
            /** Relación entre las clases marcadoras y los XPath del arch. */
            _markerByPath: new Map(),
            _pathByMarker: new Map(),
            /** Elemento desplazable del lienzo; lo registra `StudioCanvas`. */
            canvasViewport: null,
            _flashTimer: null,

            state: reactive({
                active: false,
                loading: false,
                error: "",
                bootstrap: null,
                model: "",
                modelLabel: "",
                viewType: "form",
                baseViewId: false,
                views: [],
                fields: [],
                viewFields: {},
                relatedModels: {},
                headerButtons: [],
                headerButtonValues: {},
                operations: [],
                history: [],
                future: [],
                baseArch: "",
                arch: "",
                renderArch: "",
                previewRevision: 0,
                previewModel: "",
                resId: false,
                context: {},
                tree: null,
                nodeIndex: {},
                preview: null,
                previewKind: "form",
                previewRecords: [],
                showInvisible: false,
                showChatter: false,
                previewError: "",
                usedFields: [],
                canvasMode: "preview",
                drag: null,
                dropTarget: null,
                flashPath: "",
                selectedPath: "",
                selectedNode: null,
                attrForm: emptyAttrForm(),
                fieldSearch: "",
                fieldFilter: "all",
                showFieldTemplates: true,
                addPosition: "after",
                showNewField: false,
                newField: {
                    label: "",
                    name: "",
                    ttype: "char",
                    relation: "",
                    relationField: "",
                    selectionText: "",
                    required: false,
                    readonly: false,
                },
                showNewModel: false,
                newModel: {
                    label: "",
                    name: "",
                    description: "",
                },
                customization: false,
                dirty: false,
                params: {},
            }),

            notify(message, type = "success") {
                this.notification.add(message, { type });
            },

            // ------------------------------------------------------------------
            // Carga
            // ------------------------------------------------------------------

            async ensureBootstrap() {
                if (this.state.bootstrap) {
                    return;
                }
                this.state.loading = true;
                try {
                    this.state.bootstrap = await this.orm.call(
                        "studio.metadata.service",
                        "get_bootstrap",
                        []
                    );
                } finally {
                    this.state.loading = false;
                }
            },

            async open(params = {}) {
                this.state.active = true;
                this.state.params = params;
                this.state.error = "";
                try {
                    await this.ensureBootstrap();
                } catch (error) {
                    this.state.error = errorMessage(error);
                    return;
                }
                const models = this.state.bootstrap?.models || [];
                const preferred =
                    params.model ||
                    this.state.model ||
                    (models.find((item) => item.model === "res.partner") || models[0] || {}).model;
                if (preferred) {
                    await this.load(preferred, params.viewType || "form", params.viewId || false, {
                        resId: params.resId || false,
                        context: params.context || {},
                    });
                }
            },

            async load(model, viewType = "form", baseViewId = false, options = {}) {
                if (!model) {
                    return;
                }
                this.state.loading = true;
                this.state.error = "";
                // Evita que el renderer real reciba un arch de un modelo con
                // metadatos de otro mientras termina la llamada al servidor.
                this.state.previewModel = "";
                try {
                    const data = await this.orm.call(
                        "studio.metadata.service",
                        "get_editor_data",
                        [model, viewType, baseViewId || false]
                    );
                    this.state.model = data.model;
                    this.state.modelLabel = data.model_label;
                    this.state.viewType = data.view_type;
                    this.state.baseViewId = data.base_view_id;
                    this.state.views = data.views || [];
                    this.state.fields = data.fields || [];
                    const metadata = normalizeViewMetadata(
                        data.model,
                        this.state.fields,
                        data.view_fields,
                        data.related_models
                    );
                    this.state.viewFields = metadata.fields;
                    this.state.relatedModels = metadata.relatedModels;
                    this.state.resId = normalizeResId(options.resId);
                    this.state.context = options.context || {};
                    this.state.customization = data.customization || false;
                    this.state.operations = clone(data.operations || []);
                    this.state.baseArch = data.arch || "";
                    this.state.history = [];
                    this.state.future = [];
                    this.state.selectedPath = "";
                    this.state.selectedNode = null;
                    this.state.attrForm = emptyAttrForm();
                    this.state.dirty = false;
                    this.state.showNewField = false;
                    this.state.showNewModel = false;
                    this.state.showInvisible = false;
                    this.state.showChatter = false;
                    this.state.drag = null;
                    this.state.dropTarget = null;
                    this.state.flashPath = "";
                    this.state.previewRecords = [];
                    this.state.previewError = "";
                    this.state.headerButtons = [];
                    this.state.headerButtonValues = {};
                    this.state.canvasMode = "preview";
                    this._doc = null;
                    this._fetchedFields = "";
                    this._headerValuesSignature = "";
                    this._markerByPath = new Map();
                    this._pathByMarker = new Map();
                    this.rebuild();
                    if (this.state.previewKind === "other") {
                        // Sin previsualización navegable, la estructura es más útil.
                        this.state.canvasMode = "structure";
                    }
                } catch (error) {
                    this.state.error = errorMessage(error);
                } finally {
                    this.state.loading = false;
                }
            },

            /**
             * Recompone el arch aplicando las operaciones pendientes y
             * reconstruye el modelo que alimenta la vista previa.
             */
            rebuild() {
                if (!this.state.baseArch) {
                    return;
                }
                try {
                    const doc = parseArch(this.state.baseArch);
                    for (const operation of this.state.operations) {
                        applyOperation(doc, operation);
                    }
                    this._doc = doc;
                    this.state.arch = serializeArch(doc);

                    // El renderer real recibe una copia marcada. Las rutas y las
                    // operaciones siguen trabajando sobre el documento limpio.
                    const renderDoc = doc.cloneNode(true);
                    if (!this.state.showChatter) {
                        removeTag(renderDoc, "chatter");
                    }
                    if (this.state.showInvisible) {
                        for (const element of Array.from(
                            renderDoc.querySelectorAll("[invisible], [column_invisible]")
                        )) {
                            element.removeAttribute("invisible");
                            element.removeAttribute("column_invisible");
                        }
                    }
                    const marked = markArch(renderDoc);
                    this._renderDoc = marked.doc;
                    this._markerByPath = marked.markerByPath;
                    this._pathByMarker = marked.pathByMarker;
                    this.state.renderArch = serializeArch(marked.doc);
                    this.state.previewRevision += 1;
                    this.state.previewError = "";

                    const model = buildNodeModel(doc, {
                        fields: this.state.fields,
                        record: this.state.previewRecords[0] || {},
                        viewType: this.state.viewType,
                    });
                    this.state.preview = model;
                    this.state.previewKind = model.kind;
                    this.state.previewModel = this.state.model;
                    this.state.tree = model.root;
                    this.state.nodeIndex = model.index;
                    this.state.usedFields = Array.from(collectFieldNames(model.root));
                    this._buildHeaderButtons();
                    this._scheduleHeaderValueRefresh();
                    const selected = this.state.selectedPath
                        ? findModelNode(model.root, this.state.selectedPath)
                        : null;
                    this.selectNode(selected);
                    if (!["form", "list", "kanban"].includes(model.kind)) {
                        // El renderer real carga sus propios registros; solo las
                        // previsualizaciones no soportadas usan la muestra.
                        this._scheduleValueRefresh();
                    }
                } catch (error) {
                    this.state.error = `Error al previsualizar: ${error.message || error}`;
                }
            },

            toggleShowInvisible() {
                this.state.showInvisible = !this.state.showInvisible;
                this.rebuild();
            },

            toggleShowChatter() {
                this.state.showChatter = !this.state.showChatter;
                this.rebuild();
            },

            /**
             * Pide una muestra de registros reales cuando aparecen campos
             * nuevos en la vista. Si el modelo no se puede leer se mantiene la
             * vista previa con marcadores vacíos.
             */
            _scheduleValueRefresh() {
                const root = this.state.preview && this.state.preview.root;
                if (!root) {
                    return;
                }
                const signature = Array.from(collectFieldNames(root)).sort().join(",");
                if (signature === this._fetchedFields || this._valuesPending) {
                    return;
                }
                this._valuesPending = true;
                Promise.resolve().then(() => {
                    this._valuesPending = false;
                    return this._refreshValues(signature);
                });
            },

            async _refreshValues(signature) {
                const wanted = new Set(signature.split(",").filter(Boolean));
                const names = this.state.fields
                    .filter(
                        (field) =>
                            wanted.has(field.name) &&
                            !["binary", "one2many"].includes(field.ttype)
                    )
                    .slice(0, MAX_PREVIEW_FIELDS)
                    .map((field) => field.name);
                this._fetchedFields = signature;
                if (!names.length) {
                    if (this.state.previewRecords.length) {
                        this.state.previewRecords = [];
                        this.rebuild();
                    }
                    return;
                }
                let records = [];
                try {
                    records = await this.orm.call(
                        this.state.model,
                        "search_read",
                        [[], names],
                        { limit: PREVIEW_ROWS }
                    );
                } catch {
                    records = [];
                }
                this.state.previewRecords = Array.isArray(records) ? records : [];
                this.rebuild();
            },

            // ------------------------------------------------------------------
            // Botones de cabecera (smart buttons)
            // ------------------------------------------------------------------

            /**
             * Describe los botones de `div[name='button_box']` para pintarlos
             * en la barra propia de Studio. Son de solo lectura: nunca se
             * ejecuta su acción, solo se selecciona el nodo.
             */
            _buildHeaderButtons() {
                if (this.state.viewType !== "form" || !this._doc) {
                    this.state.headerButtons = [];
                    return;
                }
                const box =
                    this._doc.querySelector("div[name='button_box']") ||
                    this._doc.querySelector("div.oe_button_box");
                if (!box) {
                    this.state.headerButtons = [];
                    return;
                }
                const fieldsByName = new Map(
                    (this.state.fields || []).map((field) => [field.name, field])
                );
                const buttons = [];
                for (const element of Array.from(box.querySelectorAll("button"))) {
                    const fieldElement = element.querySelector("field");
                    const fieldName = fieldElement?.getAttribute("name") || "";
                    const field = fieldsByName.get(fieldName) || null;
                    const viewField = this.state.viewFields?.[fieldName] || null;
                    const label =
                        element.getAttribute("string") ||
                        fieldElement?.getAttribute("string") ||
                        field?.string ||
                        viewField?.string ||
                        element.getAttribute("name") ||
                        "Botón";
                    const markerInfo = studioMarkerFromElement(element);
                    buttons.push({
                        path: absolutePath(element),
                        label,
                        icon: iconFromElement(element) || "fa-cube",
                        fieldName,
                        fieldType: field?.ttype || viewField?.type || "",
                        aspect: aspectFromElement(element),
                        readonly: true,
                        // Los botones antiguos (creados antes del marcador) se
                        // reconocen por su acción genérica de Atlas.
                        created:
                            markerInfo.created ||
                            element.getAttribute("name") ===
                                "atlas_open_related_record",
                        marker: markerInfo.marker,
                    });
                }
                this.state.headerButtons = buttons;
            },

            _scheduleHeaderValueRefresh() {
                Promise.resolve().then(() => this._refreshHeaderButtonValues());
            },

            /**
             * Lee los valores de los campos usados por los botones para
             * mostrar el contador o el nombre del registro relacionado.
             */
            async _refreshHeaderButtonValues() {
                const names = Array.from(
                    new Set(
                        (this.state.headerButtons || [])
                            .map((button) => button.fieldName)
                            .filter(Boolean)
                    )
                );
                const resId = normalizeResId(this.state.resId);
                const signature = `${resId}|${names.join(",")}`;
                if (signature === this._headerValuesSignature) {
                    return;
                }
                this._headerValuesSignature = signature;
                if (!resId || !names.length) {
                    if (Object.keys(this.state.headerButtonValues || {}).length) {
                        this.state.headerButtonValues = {};
                    }
                    return;
                }
                try {
                    const rows = await this.orm.call(this.state.model, "read", [
                        [resId],
                        names,
                    ]);
                    this.state.headerButtonValues =
                        (Array.isArray(rows) && rows[0]) || {};
                } catch {
                    this.state.headerButtonValues = {};
                }
            },

            /** ¿El nodo es un botón de la cabecera existente? */
            isHeaderButton(node = this.state.selectedNode) {
                if (!node) {
                    return false;
                }
                return (this.state.headerButtons || []).some(
                    (button) => button.path === node.path
                );
            },

            /** ¿El botón de cabecera fue creado desde Atlas Studio? */
            isStudioHeaderButton(node = this.state.selectedNode) {
                if (!node) {
                    return false;
                }
                const button = (this.state.headerButtons || []).find(
                    (item) => item.path === node.path
                );
                return Boolean(button?.created);
            },

            /**
             * Localiza la operación que creó un smart button de Studio.
             *
             * Los botones nuevos llevan un marcador de clase único. Los
             * creados antes de existir el marcador se reconocen por su campo y
             * etiqueta.
             * @param {object} node Nodo seleccionado del botón.
             * @returns {number} Índice de la operación o -1.
             */
            _findHeaderButtonOperation(node) {
                const button = (this.state.headerButtons || []).find(
                    (item) => item.path === node?.path
                );
                if (!button) {
                    return -1;
                }
                const token = button.marker
                    ? `o_atlas_studio_button_${button.marker}`
                    : "";
                return this.state.operations.findIndex((operation) => {
                    if (operation.op_type !== "add_node" || !operation.node_xml) {
                        return false;
                    }
                    if (token) {
                        return operation.node_xml.includes(token);
                    }
                    // Compatibilidad con botones creados sin marcador.
                    const xml = operation.node_xml;
                    return (
                        xml.includes('name="atlas_open_related_record"') &&
                        xml.includes(
                            `args="['${button.fieldName}']"`
                        ) &&
                        xml.includes(`string="${button.label}"`)
                    );
                });
            },

            openNewHeaderButtonDialog() {
                this.state.showNewField = false;
                this.state.showNewModel = false;
                this.dialog.add(HeaderButtonDialog, { studio: this });
            },

            /**
             * Añade un smart button al final de `button_box`. Si la vista no
             * tiene ese contenedor se crea dentro de la hoja del formulario.
             * @param {{label: string, icon: string, fieldName: string, aspect?: string}} payload
             */
            createHeaderButton(payload) {
                const label = String(payload?.label || "").trim();
                const fieldName = String(payload?.fieldName || "").trim();
                if (!label) {
                    throw new Error("La etiqueta del botón es obligatoria.");
                }
                const field = (this.state.fields || []).find(
                    (item) => item.name === fieldName
                );
                if (
                    !field ||
                    !["many2one", "one2many", "many2many"].includes(field.ttype)
                ) {
                    throw new Error("Selecciona un campo relacional válido.");
                }
                if (field.store === false) {
                    throw new Error("El campo relacional debe ser almacenado.");
                }
                const doc = this._doc;
                if (!doc) {
                    throw new Error("No hay una vista cargada.");
                }
                const icon = normalizeIcon(payload?.icon) || "fa-cube";
                const aspect = ["default", "primary", "success", "warning", "link"].includes(
                    payload?.aspect
                )
                    ? payload.aspect
                    : "default";
                const marker = newButtonMarker();
                const nodeXml = smartButtonNodeXml({
                    label,
                    icon,
                    fieldName,
                    aspect,
                    marker,
                });
                const box =
                    doc.querySelector("div[name='button_box']") ||
                    doc.querySelector("div.oe_button_box");
                let operation;
                if (box) {
                    const firstButton = Array.from(box.children).find(
                        (child) => child.tagName.toLowerCase() === "button"
                    );
                    if (firstButton) {
                        // Se inserta el primero para que Odoo no lo esconda
                        // dentro del desplegable «Más» del control panel.
                        operation = {
                            op_type: "add_node",
                            target_xpath: absolutePath(firstButton),
                            position: "before",
                            node_xml: nodeXml,
                        };
                    } else {
                        operation = {
                            op_type: "add_node",
                            target_xpath: absolutePath(box),
                            position: "inside",
                            node_xml: nodeXml,
                        };
                    }
                } else {
                    const container = doc.querySelector("sheet") || doc.querySelector("form");
                    if (!container) {
                        throw new Error("La vista no admite una barra de botones.");
                    }
                    operation = {
                        op_type: "add_node",
                        target_xpath: absolutePath(container),
                        position: "inside",
                        node_xml: `<div class="oe_button_box" name="button_box">${nodeXml}</div>`,
                    };
                }
                this.addOperation(operation);
                this._headerValuesSignature = "";
                const created = [...(this.state.headerButtons || [])]
                    .reverse()
                    .find(
                        (button) =>
                            (button.marker && button.marker === marker) ||
                            (!button.marker &&
                                button.fieldName === fieldName &&
                                button.label === label)
                    );
                if (created) {
                    this.selectById(created.path);
                    this.flashNode(created.path);
                }
                this.notify(`Botón «${label}» añadido a la cabecera.`);
                return created || { label, fieldName, marker };
            },

            /** ¿El botón creado ya es el primero de la cabecera? */
            isHeaderButtonFirst(node = this.state.selectedNode) {
                const buttons = this.state.headerButtons || [];
                return Boolean(node) && Boolean(buttons.length) &&
                    buttons[0].path === node.path;
            },

            /**
             * Mueve un botón creado por Studio al principio del `button_box`.
             *
             * Odoo solo pinta los primeros botones del contenedor; el resto va
             * al desplegable «Más». Reordenar la operación que lo creó evita
             * que el botón quede escondido.
             * @param {object} node Nodo seleccionado del botón.
             */
            promoteHeaderButton(node = this.state.selectedNode) {
                if (!this.isStudioHeaderButton(node)) {
                    this.notify(
                        "Solo los botones creados por Studio se pueden mover.",
                        "warning"
                    );
                    return;
                }
                if (this.isHeaderButtonFirst(node)) {
                    this.notify("El botón ya está entre los primeros.", "info");
                    return;
                }
                const index = this._findHeaderButtonOperation(node);
                if (index < 0) {
                    this.notify(
                        "No se encontró la operación que creó este botón.",
                        "warning"
                    );
                    return;
                }
                const buttons = this.state.headerButtons || [];
                // Se ancla a un botón original para que el XPath exista antes
                // de aplicar esta operación.
                const anchor =
                    buttons.find((button) => !button.created && button.path !== node.path) ||
                    buttons.find((button) => button.path !== node.path);
                if (!anchor) {
                    return;
                }
                const operation = this.state.operations[index];
                if (
                    operation.position === "before" &&
                    operation.target_xpath === anchor.path
                ) {
                    this.notify("El botón ya está entre los primeros.", "info");
                    return;
                }
                const current = buttons.find((button) => button.path === node.path);
                this.snapshot();
                this.state.operations.splice(index, 1, {
                    ...operation,
                    target_xpath: anchor.path,
                    position: "before",
                });
                this.state.dirty = true;
                this.rebuild();
                // La ruta cambia al reordenar: se vuelve a localizar el botón.
                const moved = (this.state.headerButtons || []).find((button) =>
                    current?.marker
                        ? button.marker === current.marker
                        : button.created &&
                          button.fieldName === current?.fieldName &&
                          button.label === current?.label
                );
                if (moved) {
                    this.selectById(moved.path);
                }
                this.notify("El botón pasará al principio de la cabecera al guardar.");
            },

            // ------------------------------------------------------------------
            // Selección y atributos
            // ------------------------------------------------------------------

            selectById(path) {
                const node = this.state.nodeIndex[path];
                if (node) {
                    this.selectNode(node);
                }
            },

            selectNode(node) {
                this.state.selectedNode = node || null;
                this.state.selectedPath = node ? node.path : "";
                if (!node) {
                    this.state.attrForm = emptyAttrForm();
                    return;
                }
                const attrs = node.attrs || {};
                this.state.attrForm = {
                    string: attrs.string || "",
                    widget: attrs.widget || "",
                    placeholder: attrs.placeholder || "",
                    help: attrs.help || "",
                    required: isTruthyAttribute(attrs.required),
                    readonly: isTruthyAttribute(attrs.readonly),
                    invisible: isTruthyAttribute(attrs.invisible),
                    nolabel: isTruthyAttribute(attrs.nolabel),
                };
            },

            applyAttributes() {
                const node = this.state.selectedNode;
                if (!node) {
                    return;
                }
                if (this.isHeaderButton(node)) {
                    this.notify(
                        "Los botones de la cabecera se muestran en solo lectura. Usa «+» para añadir uno nuevo.",
                        "info"
                    );
                    return;
                }
                const attributes = {};
                const form = this.state.attrForm;
                for (const key of TEXT_ATTRIBUTES) {
                    const value = String(form[key] ?? "").trim();
                    const current = node.attrs[key] || "";
                    if (value !== current && (value || current)) {
                        attributes[key] = value;
                    }
                }
                for (const key of BOOLEAN_ATTRIBUTES) {
                    const value = form[key] ? "1" : "0";
                    const current = node.attrs[key] || "";
                    if (value !== current && !(value === "0" && !current)) {
                        attributes[key] = value;
                    }
                }
                if (!Object.keys(attributes).length) {
                    this.notify("No hay cambios de atributos.", "info");
                    return;
                }
                this.addOperation({
                    op_type: "set_attribute",
                    target_xpath: node.path,
                    position: "attributes",
                    attributes,
                });
            },

            removeSelected() {
                const node = this.state.selectedNode;
                if (!node) {
                    return;
                }
                if (this.isHeaderButton(node)) {
                    if (!this.isStudioHeaderButton(node)) {
                        this.notify(
                            "Los botones originales de la cabecera son de solo lectura.",
                            "warning"
                        );
                        return;
                    }
                    const button = (this.state.headerButtons || []).find(
                        (item) => item.path === node.path
                    );
                    const index = this._findHeaderButtonOperation(node);
                    if (index >= 0) {
                        // El botón nació de una operación: quitarla restaura
                        // la vista y mantiene el historial coherente.
                        this.snapshot();
                        this.state.operations.splice(index, 1);
                        this.state.dirty = true;
                        this.rebuild();
                        this.selectNode(null);
                        this.notify(
                            `Botón «${button?.label || "sin nombre"}» eliminado de la cabecera.`
                        );
                        return;
                    }
                    this.addOperation({
                        op_type: "remove_node",
                        target_xpath: node.path,
                        position: "replace",
                    });
                    this.selectNode(null);
                    return;
                }
                if (node.depth === 0) {
                    this.notify("No se puede eliminar el nodo raíz.", "warning");
                    return;
                }
                this.addOperation({
                    op_type: "remove_node",
                    target_xpath: node.path,
                    position: "replace",
                });
                this.selectNode(null);
            },

            // ------------------------------------------------------------------
            // Historial y operaciones
            // ------------------------------------------------------------------

            snapshot() {
                this.state.history.push(clone(this.state.operations));
                this.state.future = [];
            },

            addOperation(operation) {
                this.addOperations([operation]);
            },

            addOperations(operations) {
                if (!operations || !operations.length) {
                    return;
                }
                this.snapshot();
                this.state.operations.push(...operations);
                this.state.dirty = true;
                this.rebuild();
            },

            undo() {
                if (!this.state.history.length) {
                    return;
                }
                this.state.future.push(clone(this.state.operations));
                this.state.operations = this.state.history.pop();
                this.state.dirty = true;
                this.rebuild();
            },

            redo() {
                if (!this.state.future.length) {
                    return;
                }
                this.state.history.push(clone(this.state.operations));
                this.state.operations = this.state.future.pop();
                this.state.dirty = true;
                this.rebuild();
            },

            // ------------------------------------------------------------------
            // Arrastrar y soltar
            // ------------------------------------------------------------------

            /**
             * Activa un arrastre sin depender de `DataTransfer`. Lo usa tanto
             * el motor de puntero como los eventos nativos de respaldo.
             * @param {object} payload
             */
            startDragPayload(payload) {
                if (!payload) {
                    return;
                }
                this.state.drag = payload;
                this.state.dropTarget = null;
            },

            startPaletteDrag(event, field) {
                if (!field) {
                    return;
                }
                this.startDragPayload({ kind: "palette", field });
                const transfer = event?.dataTransfer;
                if (transfer) {
                    try {
                        transfer.effectAllowed = "copy";
                        transfer.setData("text/plain", field.name || "");
                    } catch {
                        // Algunos navegadores restringen dataTransfer en eventos sintéticos.
                    }
                }
            },

            startNodeDrag(event, path) {
                const node = this.state.nodeIndex[path];
                if (!canBeDragged(node)) {
                    event?.preventDefault?.();
                    return;
                }
                this.startDragPayload({ kind: "node", path, field: node.field });
                const transfer = event?.dataTransfer;
                if (transfer) {
                    try {
                        transfer.effectAllowed = "move";
                        transfer.setData("text/plain", node.attrs.name || "");
                    } catch {
                        // Ignorado: el arrastre funciona igual sin dataTransfer.
                    }
                }
            },

            endDrag() {
                this.state.drag = null;
                this.state.dropTarget = null;
            },

            /**
             * Marca el final de un arrastre real. El `click` que el navegador
             * emite después de soltar llegaría al origen y duplicaría la
             * inserción, así que los manejadores de clic lo ignoran.
             */
            markDragEnded() {
                this._dragEndedAt = Date.now();
            },

            /**
             * @param {number} [windowMs]
             * @returns {boolean} true si acaba de terminar un arrastre.
             */
            dragRecentlyEnded(windowMs = 350) {
                return Boolean(this._dragEndedAt) && Date.now() - this._dragEndedAt < windowMs;
            },

            setDropTarget(target) {
                const current = this.state.dropTarget;
                if (!target) {
                    if (current) {
                        this.state.dropTarget = null;
                    }
                    return;
                }
                if (
                    current &&
                    current.path === target.path &&
                    current.position === target.position &&
                    current.line &&
                    target.line &&
                    current.line.top === target.line.top &&
                    current.line.left === target.line.left
                ) {
                    return;
                }
                this.state.dropTarget = target;
            },

            canDropOn(target) {
                const drag = this.state.drag;
                if (!drag || !target) {
                    return false;
                }
                if (drag.kind === "node" && isSameOrDescendant(target.path, drag.path)) {
                    return false;
                }
                const node = this.state.nodeIndex[target.path];
                if (!node) {
                    return false;
                }
                if (target.position === "inside") {
                    return node.depth === 0 || canContainChildren(node);
                }
                return true;
            },

            dropOn(target) {
                const drag = this.state.drag;
                const drop = target || this.state.dropTarget;
                this.endDrag();
                if (!drag || !drop) {
                    return;
                }
                if (drag.kind === "newField") {
                    this.openNewFieldDialog(drag.template, {
                        path: drop.path,
                        position: drop.position,
                    });
                    return;
                }
                if (drag.kind === "palette") {
                    this.insertField(drag.field.name, drop.path, drop.position);
                } else if (drag.kind === "node") {
                    this.moveNode(drag.path, drop.path, drop.position);
                }
            },

            // ------------------------------------------------------------------
            // Edición de la vista
            // ------------------------------------------------------------------

            insertField(fieldName, targetPath, position = "after", options = {}) {
                const root = this.state.preview && this.state.preview.root;
                const node = this.state.nodeIndex[targetPath] || root;
                const plan = planInsertion(node, fieldName, position);
                if (!plan) {
                    this.notify("Selecciona un destino válido de la vista.", "warning");
                    return false;
                }
                const meta = this.state.fields.find((field) => field.name === fieldName);
                this.addOperations(plan.operations);
                this._selectFieldNear(plan.selection, fieldName);
                if (options.notify !== false) {
                    this.notify(`Campo «${meta ? meta.string : fieldName}» insertado.`);
                }
                return true;
            },

            moveNode(sourcePath, targetPath, position = "after") {
                const source = this.state.nodeIndex[sourcePath];
                const target = this.state.nodeIndex[targetPath];
                if (!canBeDragged(source) || !target) {
                    this.notify("Ese nodo no se puede mover.", "warning");
                    return;
                }
                if (isSameOrDescendant(targetPath, sourcePath)) {
                    this.notify("No se puede mover un campo dentro de sí mismo.", "warning");
                    return;
                }
                const plan = planMove(this.state.nodeIndex, this._doc, sourcePath, target, position);
                if (!plan) {
                    this.notify("El destino no es válido para mover el campo.", "warning");
                    return;
                }
                const name = source.attrs.name;
                this.addOperations(plan.operations);
                this._selectFieldNear(plan.selection, name);
            },

            /** Selecciona el campo recién insertado o movido. */
            _selectFieldNear(selection, fieldName) {
                let parentPath = selection.path;
                if (selection.position !== "inside") {
                    const targetNode = this.state.nodeIndex[selection.path];
                    parentPath = targetNode ? targetNode.parentPath : "";
                }
                let found = null;
                for (const node of Object.values(this.state.nodeIndex)) {
                    if (
                        node.kind === "field" &&
                        node.attrs.name === fieldName &&
                        node.parentPath === parentPath
                    ) {
                        found = node;
                    }
                }
                if (found) {
                    this.selectNode(found);
                    this.flashNode(found.path);
                }
            },

            /** Destello breve sobre el nodo insertado o movido. */
            flashNode(path) {
                this.state.flashPath = path || "";
                clearTimeout(this._flashTimer);
                this._flashTimer = setTimeout(() => {
                    this.state.flashPath = "";
                }, 1000);
            },

            addField(fieldName, options = {}) {
                const root = this.state.preview && this.state.preview.root;
                const node = this.state.selectedNode || root;
                if (!node) {
                    this.notify("Selecciona un nodo de la vista.", "warning");
                    return false;
                }
                const position =
                    node.depth === 0 || canContainChildren(node)
                        ? "inside"
                        : this.state.addPosition;
                return this.insertField(fieldName, node.path, position, options);
            },

            moveSelected(direction) {
                const node = this.state.selectedNode;
                if (!node) {
                    return;
                }
                if (this.isHeaderButton(node)) {
                    this.notify(
                        "Los botones existentes de la cabecera son de solo lectura.",
                        "warning"
                    );
                    return;
                }
                if (node.depth === 0) {
                    this.notify("El nodo raíz no se puede mover.", "warning");
                    return;
                }
                const element = findElement(this._doc, node.path);
                if (!element) {
                    return;
                }
                const sibling =
                    direction < 0 ? element.previousElementSibling : element.nextElementSibling;
                if (!sibling) {
                    this.notify("El nodo ya está en el extremo.", "info");
                    return;
                }
                this.moveNode(node.path, absolutePath(sibling), direction < 0 ? "before" : "after");
            },

            setCanvasMode(mode) {
                this.state.canvasMode = mode === "structure" ? "structure" : "preview";
                this.state.drag = null;
                this.state.dropTarget = null;
            },

            // ------------------------------------------------------------------
            // Campos y modelos
            // ------------------------------------------------------------------

            toggleNewField() {
                this.openNewFieldDialog({ ttype: "char" });
            },

            /**
             * Abre el diálogo de creación. Si viene de un arrastre, `drop`
             * conserva la posición exacta donde se soltó la ficha.
             * @param {{ttype?: string}} template
             * @param {{path: string, position: string}|null} drop
             */
            openNewFieldDialog(template = {}, drop = null) {
                this.state.showNewField = false;
                this.state.showNewModel = false;
                this.dialog.add(NewFieldDialog, {
                    studio: this,
                    ttype: template?.ttype || "char",
                    drop: drop && drop.path ? drop : undefined,
                });
            },

            toggleNewModel() {
                this.state.showNewModel = !this.state.showNewModel;
                this.state.showNewField = false;
            },

            resetNewField() {
                this.state.newField = {
                    label: "",
                    name: "",
                    ttype: "char",
                    relation: "",
                    relationField: "",
                    selectionText: "",
                    required: false,
                    readonly: false,
                };
            },

            /**
             * Crea un campo manual y lo coloca en la vista.
             * @param {object} payload
             * @param {{path: string, position: string}|null} drop
             * @returns {Promise<object>}
             */
            async createFieldAt(payload, drop = null) {
                const label = String(payload?.label || "").trim();
                const name = String(payload?.name || "").trim();
                const ttype = payload?.ttype || "char";
                if (!label || !name) {
                    throw new Error("La etiqueta y el nombre técnico son obligatorios.");
                }
                const options = {};
                if (["many2one", "one2many", "many2many"].includes(ttype)) {
                    if (!payload.relation) {
                        throw new Error("Selecciona el modelo relacionado.");
                    }
                    options.relation = payload.relation;
                }
                if (ttype === "one2many") {
                    if (!payload.relationField) {
                        throw new Error("Indica el campo many2one inverso.");
                    }
                    options.relation_field = payload.relationField;
                }
                if (ttype === "selection") {
                    options.selection = payload.selection || [];
                }
                if (payload.required) {
                    options.required = true;
                }
                if (payload.readonly) {
                    options.readonly = true;
                }
                if (payload.help) {
                    options.help = payload.help;
                }

                const created = await this.orm.call(
                    "studio.metadata.service",
                    "create_field",
                    [this.state.model, name, label, ttype],
                    options
                );
                this.state.fields.push(created);
                this.state.fields.sort((a, b) => a.name.localeCompare(b.name));
                this._registerFieldMetadata(created);
                await this._ensureRelatedModel(created);
                this.state.showNewField = false;
                this.resetNewField();

                let inserted = false;
                if (drop && drop.path) {
                    inserted = this.insertField(
                        created.name,
                        drop.path,
                        drop.position || "after",
                        { notify: false }
                    );
                } else if (this.state.selectedNode) {
                    inserted = this.addField(created.name, { notify: false });
                }
                this.notify(
                    inserted
                        ? `Campo «${created.string}» creado e insertado.`
                        : `Campo «${created.string}» creado.`
                );
                return created;
            },

            /**
             * Añade el campo recién creado a los metadatos que recibe el
             * renderer real de Odoo; sin esto no podría compilar la vista.
             * @param {object} created
             */
            _registerFieldMetadata(created) {
                const meta = fieldMetadata(created);
                this.state.viewFields[created.name] = meta;
                const related = this.state.relatedModels?.[this.state.model];
                if (related) {
                    related.fields = related.fields || {};
                    related.fields[created.name] = meta;
                }
            },

            /**
             * Los campos x2many recién creados necesitan los metadatos del
             * modelo relacionado para que el renderer real genere la subvista.
             * @param {object} created
             */
            async _ensureRelatedModel(created) {
                const relation = created.relation;
                if (!relation || this.state.relatedModels?.[relation]) {
                    return;
                }
                try {
                    const fields = await this.orm.call("studio.field.service", "get_fields", [
                        relation,
                    ]);
                    const map = {};
                    for (const field of fields) {
                        map[field.name] = fieldMetadata(field);
                    }
                    this.state.relatedModels[relation] = { fields: map };
                } catch {
                    // Sin metadatos el campo se inserta igualmente; Odoo puede
                    // cargar el modelo relacionado por su cuenta.
                }
            },

            async createField() {
                const field = this.state.newField;
                const node = this.state.selectedNode;
                const drop = node
                    ? {
                          path: node.path,
                          position:
                              node.depth === 0 || canContainChildren(node)
                                  ? "inside"
                                  : this.state.addPosition,
                      }
                    : null;
                try {
                    await this.createFieldAt(
                        {
                            label: field.label,
                            name: field.name,
                            ttype: field.ttype,
                            relation: field.relation,
                            relationField: field.relationField,
                            selection: parseSelection(field.selectionText),
                            required: field.required,
                            readonly: field.readonly,
                        },
                        drop
                    );
                } catch (error) {
                    this.state.error = errorMessage(error);
                }
            },

            deleteField(fieldId, fieldName) {
                this.dialog.add(ConfirmationDialog, {
                    title: "Eliminar campo",
                    body: `¿Eliminar el campo ${fieldName}? Los datos de la columna se perderán.`,
                    confirmLabel: "Eliminar",
                    confirm: async () => {
                        try {
                            await this.orm.call(
                                "studio.metadata.service",
                                "delete_field",
                                [fieldId]
                            );
                            this.state.fields = this.state.fields.filter(
                                (field) => field.id !== fieldId
                            );
                            delete this.state.viewFields[fieldName];
                            const related = this.state.relatedModels?.[this.state.model];
                            if (related?.fields) {
                                delete related.fields[fieldName];
                            }
                            this.notify("Campo eliminado.");
                        } catch (error) {
                            this.state.error = errorMessage(error);
                        }
                    },
                });
            },

            async createModel() {
                const model = this.state.newModel;
                if (!model.label) {
                    this.notify("La etiqueta de la app es obligatoria.", "warning");
                    return;
                }
                this.state.loading = true;
                try {
                    const result = await this.orm.call(
                        "studio.metadata.service",
                        "create_model",
                        [model.label],
                        {
                            model_name: model.name || "",
                            description: model.description || "",
                        }
                    );
                    this.state.showNewModel = false;
                    this.state.newModel = { label: "", name: "", description: "" };
                    this.state.bootstrap = null;
                    await this.ensureBootstrap();
                    this.notify(`App ${model.label} creada.`);
                    await this.load(result.model, "form", result.form_view_id);
                } catch (error) {
                    this.state.error = errorMessage(error);
                } finally {
                    this.state.loading = false;
                }
            },

            // ------------------------------------------------------------------
            // Persistencia
            // ------------------------------------------------------------------

            async save() {
                if (!this.state.model || !this.state.operations.length) {
                    this.notify("No hay cambios para guardar.", "info");
                    return;
                }
                this.state.loading = true;
                this.state.error = "";
                try {
                    const result = await this.orm.call(
                        "studio.metadata.service",
                        "save_customization",
                        [this.state.model, this.state.viewType, this.state.operations],
                        {
                            base_view_id: this.state.baseViewId,
                            customization_id: this.state.customization?.id || false,
                            name:
                                this.state.customization?.name ||
                                `Atlas Studio ${this.state.modelLabel} ${this.state.viewType}`,
                        }
                    );
                    this.state.customization = {
                        id: result.customization_id,
                        name:
                            this.state.customization?.name ||
                            `Atlas Studio ${this.state.modelLabel} ${this.state.viewType}`,
                        version: result.version,
                        state: "applied",
                        extension_view_id: result.extension_view_id,
                    };
                    this.state.dirty = false;
                    this.notify(`Cambios guardados. Versión ${result.version}.`);
                    await this.load(
                        this.state.model,
                        this.state.viewType,
                        this.state.baseViewId,
                        { resId: this.state.resId, context: this.state.context }
                    );
                } catch (error) {
                    this.state.error = errorMessage(error);
                } finally {
                    this.state.loading = false;
                }
            },

            async refresh() {
                await this.load(this.state.model, this.state.viewType, this.state.baseViewId, {
                    resId: this.state.resId,
                    context: this.state.context,
                });
            },

            async close() {
                if (this.state.dirty) {
                    this.dialog.add(ConfirmationDialog, {
                        title: "Cambios sin guardar",
                        body: "Hay cambios sin guardar. ¿Salir de Atlas Studio?",
                        confirmLabel: "Salir",
                        confirm: () => this._leave(),
                    });
                    return;
                }
                await this._leave();
            },

            async _leave() {
                this.state.active = false;
                const previous = this.state.params.previousControllerJsId;
                try {
                    await this.action.restore(previous || undefined);
                } catch {
                    this.action.doAction({
                        type: "ir.actions.act_window",
                        res_model: this.state.model,
                        view_mode: "list,form",
                    });
                }
            },
        };
        return service;
    },
};

registry.category("services").add("studio", studioService);
