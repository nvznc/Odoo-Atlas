/**
 * Componentes OWL de la previsualización editable.
 *
 * El lienzo representa el arch real de la vista (formulario, lista o kanban)
 * y expone cada nodo con `data-atlas-node` para poder insertar campos
 * arrastrándolos. La interacción se concentra en `StudioCanvas`, de modo que
 * los componentes de presentación no dependen de servicios de Odoo.
 */

import { Component, onMounted, onPatched, onWillUnmount, useEffect, useRef, useState } from "@odoo/owl";
import { View } from "@web/views/view";
import { canBeDragged, formatValue, normalizeResId } from "./studio_arch";
import { formatStatValue } from "./studio_buttons";
import { beginPointerDrag, computeDropLine, computeDropTargetAt } from "./studio_dnd";
import { iconForType } from "./studio_fields";

/**
 * Calcula la caja de la línea indicadora a partir de la caja del nodo destino.
 * (La implementación vive en `studio_dnd.js` para compartirla con el motor de
 * arrastre por puntero; se reexporta para no romper importaciones antiguas.)
 */
export { computeDropLine };

export class PreviewView extends Component {
    static template = "atlas_odoo_studio.PreviewView";
    static props = { node: Object, studio: Object };

    setup() {
        // `useState` suscribe el componente al estado del servicio: sin él las
        // lecturas no provocan repintado cuando cambia la selección o el arrastre.
        this.state = useState(this.props.studio.state);
    }

    get node() {
        return this.props.node;
    }

    get studio() {
        return this.props.studio;
    }

    get kind() {
        return this.node.kind;
    }

    get selectedAttr() {
        return this.props.studio.state.selectedPath === this.node.path ? "1" : "0";
    }

    get headerNode() {
        return this.node.children.find((child) => child.kind === "header") || null;
    }

    get headerButtons() {
        const header = this.headerNode;
        return header ? header.children.filter((child) => child.kind === "button") : [];
    }

    get statusField() {
        const header = this.headerNode;
        if (!header) {
            return null;
        }
        return (
            header.children.find(
                (child) => child.kind === "field" && child.attrs.widget === "statusbar"
            ) || null
        );
    }

    get bodyChildren() {
        return this.node.children.filter(
            (child) => child.kind !== "header" && child.kind !== "footer"
        );
    }

    get listFields() {
        return this.node.children.filter((child) => child.kind === "field");
    }

    get rows() {
        const records = (this.state.previewRecords || []).slice(0, 3);
        while (records.length < 3) {
            records.push({});
        }
        return records;
    }

    /**
     * Texto de una celda de la previsualización de lista.
     * @param {object} column
     * @param {object} row
     * @returns {string}
     */
    cellText(column, row) {
        const value = formatValue(column.field, row ? row[column.attrs.name] : undefined);
        if (value.checkbox) {
            return value.checked ? "✓" : "";
        }
        return value.text;
    }
}

/**
 * Vista real de Odoo dentro del lienzo.
 *
 * `View` compila el arch combinado con el mismo renderer que usa Odoo (form,
 * list o kanban), por lo que la distribución es la de la vista normal. Encima
 * de ese DOM se añaden las marcas necesarias para seleccionar nodos y
 * arrastrarlos.
 */
export class StudioRealView extends Component {
    static template = "atlas_odoo_studio.StudioRealView";
    static components = { View };
    static props = { studio: Object };

    setup() {
        this.host = useRef("host");
        this.state = useState(this.props.studio.state);
        this._observer = null;
        this._decorateScheduled = false;
        // Las props del renderer real solo cambian al reconstruir la vista.
        // Reutilizarlas evita que Odoo recargue filas/tarjetas al seleccionar
        // o arrastrar, lo que desconectaría el nodo bajo el puntero.
        this._viewProps = null;
        this._viewPropsKey = "";
        this._handlers = {
            pointerdown: (event) => this.onPointerDown(event),
            click: (event) => this.onClick(event),
            keydown: (event) => this.onKeyDown(event),
            focusin: (event) => this.onFocusIn(event),
            dblclick: (event) => this.preventDefaults(event),
            dragstart: (event) => this.onDragStart(event),
            dragend: (event) => this.onDragEnd(event),
            dragover: (event) => this.onDragOver(event),
            dragleave: (event) => this.onDragLeave(event),
            drop: (event) => this.onDrop(event),
        };
        onMounted(() => {
            this.bindHost();
            this.observeHost();
            this.decorate();
        });
        onPatched(() => this.decorate());
        onWillUnmount(() => {
            this.unbindHost();
            this.unobserveHost();
        });
        useEffect(
            () => this.decorate(),
            () => [this.state.previewRevision, this.state.selectedPath, this.state.flashPath]
        );
    }

    get studio() {
        return this.props.studio;
    }

    get canRender() {
        return Boolean(
            this.state.renderArch &&
                this.state.viewFields &&
                Object.keys(this.state.viewFields).length &&
                this.state.model &&
                this.state.previewModel === this.state.model
        );
    }

    get previewKind() {
        return this.state.previewKind;
    }

    get hostClasses() {
        const kind = this.previewKind;
        const classes = [
            "o_atlas_real_view_host",
            `o_atlas_real_${kind}_host`,
            "o_atlas_preview",
            `o_atlas_preview_${kind}`,
        ];
        // Leer `flashPath` mantiene viva la suscripción: al insertar un campo
        // Owl repinta y `syncSelection` aplica el destello sobre el nodo.
        if (this.state.flashPath) {
            classes.push("o_atlas_flash_pending");
        }
        return classes.join(" ");
    }

    get viewProps() {
        const kind = this.previewKind;
        const resId = kind === "form" ? normalizeResId(this.state.resId) : false;
        const key = [
            this.state.previewRevision,
            this.state.model,
            kind,
            this.state.baseViewId || false,
            resId,
        ].join(":");
        if (this._viewPropsKey === key) {
            return this._viewProps;
        }
        const props = {
            type: kind,
            resModel: this.state.model,
            viewId: this.state.baseViewId || false,
            views: [[this.state.baseViewId || false, kind]],
            arch: this.state.renderArch,
            fields: this.state.viewFields,
            relatedModels: this.state.relatedModels,
            context: this.state.context || {},
            display: { controlPanel: false, searchPanel: false },
            className: `o_atlas_real_${kind}`,
        };
        if (kind === "form") {
            props.resId = resId;
        } else if (kind === "list" || kind === "kanban") {
            // El renderer real carga sus propios registros. Un dominio vacío
            // muestra los primeros registros legibles por el usuario actual.
            props.domain = [];
            props.groupBy = [];
            props.orderBy = [];
            props.limit = 20;
        }
        this._viewProps = props;
        this._viewPropsKey = key;
        return props;
    }

    bindHost() {
        const host = this.host.el;
        if (!host || this._bound) {
            return;
        }
        this._bound = true;
        for (const [name, handler] of Object.entries(this._handlers)) {
            host.addEventListener(name, handler, true);
        }
    }

    unbindHost() {
        const host = this.host.el;
        if (!host || !this._bound) {
            return;
        }
        this._bound = false;
        for (const [name, handler] of Object.entries(this._handlers)) {
            host.removeEventListener(name, handler, true);
        }
    }

    /**
     * Odoo repinta filas y tarjetas sin que Studio reciba un `onPatched`.
     * El observador vuelve a aplicar las marcas cuando reemplaza ese DOM.
     */
    observeHost() {
        const host = this.host.el;
        if (!host || this._observer) {
            return;
        }
        this._observer = new MutationObserver((records) => {
            const relevant = records.some((record) =>
                Array.from(record.addedNodes)
                    .concat(Array.from(record.removedNodes))
                    .some(
                        (node) =>
                            node.nodeType === Node.ELEMENT_NODE &&
                            !node.classList?.contains("o_atlas_drag_handle") &&
                            !node.closest?.(".o_atlas_drag_handle")
                    )
            );
            if (relevant) {
                this.scheduleDecorate();
            }
        });
        this._observer.observe(host, { childList: true, subtree: true });
    }

    unobserveHost() {
        if (this._observer) {
            this._observer.disconnect();
            this._observer = null;
        }
    }

    scheduleDecorate() {
        if (this._decorateScheduled) {
            return;
        }
        this._decorateScheduled = true;
        requestAnimationFrame(() => {
            this._decorateScheduled = false;
            this.decorate();
        });
    }

    get hostElement() {
        return this.host.el;
    }

    /**
     * Nodo del arch que corresponde a un elemento del DOM real.
     * @param {Element} element
     * @returns {object|null}
     */
    nodeForElement(element) {
        const path = element?.dataset?.atlasPath;
        return path ? this.state.nodeIndex[path] || null : null;
    }

    /**
     * Busca el primer nodo de un tipo (sheet, header, notebook...).
     * @param {(node: object) => boolean} predicate
     * @returns {object|null}
     */
    findNode(predicate) {
        // El índice se llena en postorden: los nodos de subvistas aparecen
        // antes que sus contenedores. Para los singletons (sheet, header,
        // notebook...) interesa siempre el ancestro menos profundo.
        let found = null;
        for (const node of Object.values(this.state.nodeIndex || {})) {
            if (predicate(node) && (!found || node.depth < found.depth)) {
                found = node;
            }
        }
        return found;
    }

    /**
     * Ruta del nodo asociado al evento, incluyendo etiquetas de campo y
     * contenedores singletons que Odoo no decora con clases.
     * @param {Event} event
     * @returns {string}
     */
    pathFromEvent(event) {
        const target = event.target;
        if (!(target instanceof Element)) {
            return "";
        }
        const marked = target.closest("[data-atlas-path]");
        if (marked?.dataset.atlasPath) {
            return marked.dataset.atlasPath;
        }
        const cell = target.closest(".o_cell");
        const field = cell?.querySelector("[data-atlas-path]");
        if (field?.dataset.atlasPath) {
            return field.dataset.atlasPath;
        }
        const fallback = target.closest(
            ".o_form_sheet, .o_form_statusbar, .o_notebook, " +
                ".o_form_renderer, .o_list_renderer, .o_kanban_renderer"
        );
        return fallback?.dataset.atlasPath || "";
    }

    preventDefaults(event) {
        event.preventDefault();
        event.stopPropagation();
    }

    onPointerDown(event) {
        const target = event.target;
        if (!(target instanceof Element) || event.button !== 0) {
            return;
        }
        const element = target.closest("[data-atlas-path]");
        const path = element?.dataset.atlasPath || this.pathFromEvent(event);
        const node = path ? this.state.nodeIndex[path] : null;
        // El campo (o su asa) inicia un arrastre por puntero. El motor solo se
        // activa tras superar el umbral, así un clic normal sigue seleccionando.
        if (path && node && canBeDragged(node) && this.state.canvasMode === "preview") {
            this.studio.selectById(path);
            beginPointerDrag({
                event,
                studio: this.studio,
                payload: { kind: "node", path, field: node.field },
                sourceElement: target.closest(".o_atlas_drag_handle") || element,
                ghost: {
                    label: node.string || node.attrs.name || "Campo",
                    meta: `${node.attrs.name || ""} · ${node.field?.ttype || "campo"}`,
                    icon: iconForType(node.field?.ttype),
                },
            });
            // El lienzo exterior no debe abrir una segunda sesión de arrastre.
            event.preventDefault();
            event.stopPropagation();
            return;
        }
        // Las pestañas del notebook son la única interacción que se conserva.
        if (target.closest(".o_notebook_headers .nav-link")) {
            if (path) {
                this.studio.selectById(path);
            }
            return;
        }
        if (path) {
            this.studio.selectById(path);
        }
        // Bloquea foco, edición y cualquier acción de la vista real.
        this.preventDefaults(event);
    }

    onClick(event) {
        const target = event.target;
        if (!(target instanceof Element)) {
            return;
        }
        if (target.closest(".o_notebook_headers .nav-link")) {
            return;
        }
        const path = this.pathFromEvent(event);
        if (path) {
            this.studio.selectById(path);
        }
        this.preventDefaults(event);
    }

    onKeyDown(event) {
        if (event.target instanceof Element && event.target.closest(".o_notebook_headers")) {
            return;
        }
        this.preventDefaults(event);
    }

    onFocusIn(event) {
        const target = event.target;
        if (!(target instanceof Element)) {
            return;
        }
        if (target.closest(".o_notebook_headers")) {
            return;
        }
        if (target.matches("input, textarea, select, [contenteditable='true']")) {
            target.blur();
        }
    }

    onDragStart(event) {
        const target = event.target;
        if (!(target instanceof Element)) {
            return;
        }
        const source = target.closest(".o_atlas_drag_handle, [data-atlas-field]");
        if (!source) {
            return;
        }
        const path =
            source.closest("[data-atlas-path]")?.dataset.atlasPath || source.dataset.atlasPath;
        if (!path) {
            return;
        }
        event.stopPropagation();
        this.studio.selectById(path);
        this.studio.startNodeDrag(event, path);
    }

    onDragEnd(event) {
        event.stopPropagation();
        if (this.state.drag) {
            this.studio.endDrag();
        }
    }

    /**
     * La vista real contiene widgets que pueden interceptar drag/drop.
     * La captura en el host mantiene el cálculo y la inserción en Atlas.
     * @param {DragEvent} event
     */
    onDragOver(event) {
        if (!this.state.drag || this.state.canvasMode !== "preview") {
            return;
        }
        event.preventDefault();
        event.stopPropagation();
        if (event.dataTransfer) {
            event.dataTransfer.dropEffect =
                this.state.drag.kind === "palette" || this.state.drag.kind === "newField"
                    ? "copy"
                    : "move";
        }
        const viewport =
            this.studio.canvasViewport || this.host.el?.closest(".o_atlas_viewport");
        const target = computeDropTargetAt(
            this.studio,
            viewport,
            event.clientX,
            event.clientY,
            event.target instanceof Element ? event.target : null
        );
        if (!target) {
            this.studio.setDropTarget(null);
            return;
        }
        const clean = { ...target };
        delete clean.element;
        this.studio.setDropTarget(clean);
    }

    onDragLeave(event) {
        const related = event.relatedTarget;
        if (related instanceof Node && this.host.el?.contains(related)) {
            return;
        }
        this.studio.setDropTarget(null);
    }

    onDrop(event) {
        if (!this.state.drag) {
            return;
        }
        event.preventDefault();
        event.stopPropagation();
        let target = this.state.dropTarget;
        if (!target) {
            // Si el navegador no envió `dragover`, resolvemos con el punto del
            // propio `drop` para no perder la inserción.
            const viewport =
                this.studio.canvasViewport || this.host.el?.closest(".o_atlas_viewport");
            const computed = computeDropTargetAt(
                this.studio,
                viewport,
                event.clientX,
                event.clientY,
                event.target instanceof Element ? event.target : null
            );
            if (computed) {
                target = { ...computed };
                delete target.element;
            }
        }
        this.studio.dropOn(target);
    }

    /**
     * Pinta las marcas del arch sobre el DOM recién generado por Odoo.
     */
    decorate() {
        const host = this.host.el;
        if (!host) {
            return;
        }
        for (const handle of host.querySelectorAll(".o_atlas_drag_handle")) {
            handle.remove();
        }
        for (const element of host.querySelectorAll("[data-atlas-path]")) {
            delete element.dataset.atlasPath;
            delete element.dataset.atlasNode;
            delete element.dataset.atlasField;
            delete element.dataset.atlasSelected;
        }
        for (const element of host.querySelectorAll(".o_atlas_selected_node")) {
            element.classList.remove("o_atlas_selected_node");
        }

        for (const [path, marker] of this.studio._markerByPath || []) {
            // Los campos de listas y kanban se repiten por cada registro.
            // Marcamos todas las copias para que cualquier celda/tarjeta
            // seleccione el nodo correcto; el asa solo se añade a la primera.
            const elements = host.querySelectorAll(`.${marker}`);
            elements.forEach((element, index) =>
                this.markElement(
                    element,
                    path,
                    this.previewKind === "list" ? false : index === 0
                )
            );
        }

        this.markListHeaders(host);

        const root = this.state.preview?.root;
        if (root) {
            const rendererSelector = {
                form: ".o_form_renderer",
                list: ".o_list_renderer",
                kanban: ".o_kanban_renderer",
            }[this.previewKind];
            if (rendererSelector) {
                this.markSingleton(host.querySelector(rendererSelector), root.path);
            }
        }

        if (this.previewKind === "form") {
            this.markSingleton(
                host.querySelector(".o_form_sheet"),
                this.findNode((node) => node.kind === "sheet")?.path
            );
            this.markSingleton(
                host.querySelector(".o_form_statusbar"),
                this.findNode((node) => node.kind === "header")?.path
            );
            this.markSingleton(
                host.querySelector(".o_notebook"),
                this.findNode((node) => node.kind === "notebook")?.path
            );
            this.markSingleton(
                host.querySelector(".oe_button_box"),
                this.findNode(
                    (node) =>
                        node.tag === "div" &&
                        (node.attrs.name === "button_box" ||
                            (node.attrs.class || "").includes("oe_button_box"))
                )?.path
            );
            const activeTab = host.querySelector(".o_notebook_headers .nav-link.active");
            if (activeTab?.dataset.atlasPath) {
                const activePane = activeTab
                    .closest(".o_notebook")
                    ?.querySelector(".tab-pane.active");
                this.markSingleton(activePane, activeTab.dataset.atlasPath);
            }
        }

        this.syncSelection();
    }

    /**
     * Odoo no copia la clase marcadora del arch a las cabeceras de la lista.
     * Las relacionamos por `data-name` con los nodos de campo de primer nivel.
     * @param {HTMLElement} host
     */
    markListHeaders(host) {
        if (this.previewKind !== "list") {
            return;
        }
        const root = this.state.preview?.root;
        if (!root) {
            return;
        }
        const byName = new Map();
        for (const node of root.children || []) {
            if (node.kind === "field" && node.attrs.name) {
                byName.set(node.attrs.name, node);
            }
        }
        for (const header of host.querySelectorAll(
            ".o_list_renderer thead th[data-name]"
        )) {
            const name = header.dataset.name;
            const node =
                byName.get(name) ||
                this.findNode((item) => item.kind === "field" && item.attrs.name === name);
            if (node) {
                this.markElement(header, node.path, true);
            }
        }
    }

    markElement(element, path, primary = true) {
        const node = this.state.nodeIndex[path];
        element.dataset.atlasPath = path;
        element.dataset.atlasNode = path;
        element.dataset.atlasSelected = this.state.selectedPath === path ? "1" : "0";
        if (node?.kind === "field") {
            element.dataset.atlasField = node.attrs.name || "";
            if (primary && canBeDragged(node)) {
                // El asa mantiene el recorrido nativo (teclado y pruebas) y
                // también sirve de punto de agarre para el motor de puntero.
                const handle = document.createElement("span");
                handle.className = "o_atlas_drag_handle";
                handle.draggable = true;
                handle.title = `${node.attrs.name || "campo"} · arrastrar`;
                handle.innerHTML = '<i class="fa fa-ellipsis-v"/>';
                element.appendChild(handle);
            }
        }
    }

    markSingleton(element, path) {
        if (!element || !path) {
            return;
        }
        element.dataset.atlasPath = path;
        element.dataset.atlasNode = path;
    }

    syncSelection() {
        const host = this.host.el;
        if (!host) {
            return;
        }
        const flashPath = this.state.flashPath;
        for (const element of host.querySelectorAll("[data-atlas-path]")) {
            const selected = element.dataset.atlasPath === this.state.selectedPath;
            element.dataset.atlasSelected = selected ? "1" : "0";
            element.classList.toggle("o_atlas_selected_node", selected);
            element.classList.toggle(
                "o_atlas_flash_node",
                Boolean(flashPath) && element.dataset.atlasPath === flashPath
            );
        }
    }
}

export class PreviewNode extends Component {
    static template = "atlas_odoo_studio.PreviewNode";
    static props = { node: Object, studio: Object, layout: { type: String, optional: true } };
    static defaultProps = { layout: "block" };

    setup() {
        this.state = useState(this.props.studio.state);
    }

    get node() {
        return this.props.node;
    }

    get studio() {
        return this.props.studio;
    }

    get layout() {
        return this.props.layout;
    }

    get selectedAttr() {
        return this.state.selectedPath === this.node.path ? "1" : "0";
    }

    get maxCols() {
        const cols = Number(this.node.attrs.col);
        return Number.isFinite(cols) && cols >= 1 && cols <= 6 ? cols : 2;
    }

    get groupStyle() {
        return `grid-template-columns: repeat(${this.maxCols}, minmax(0, 1fr));`;
    }

    /**
     * Celdas del grupo con su ancho en columnas.
     * @returns {object[]}
     */
    get cells() {
        const cells = [];
        for (const child of this.node.children) {
            if (child.kind === "newline") {
                cells.push({
                    key: child.path,
                    node: child,
                    style: "grid-column: 1 / -1; height: 0; padding: 0; border: 0;",
                });
                continue;
            }
            let span = Number(child.attrs.colspan || 1);
            if (!Number.isFinite(span) || span < 1) {
                span = 1;
            }
            if (["separator", "block", "group", "notebook"].includes(child.kind)) {
                span = this.maxCols;
            }
            span = Math.min(span, this.maxCols);
            cells.push({ key: child.path, node: child, style: `grid-column: span ${span};` });
        }
        return cells;
    }

    get showLabel() {
        if (this.node.kind !== "field") {
            return false;
        }
        return this.node.attrs.nolabel !== "1";
    }

    get draggable() {
        return canBeDragged(this.node);
    }

    get fieldTitle() {
        const name = this.node.attrs.name || "";
        if (!this.draggable && this.node.children.length) {
            return `${name} · contiene una subvista y no se puede arrastrar`;
        }
        return this.draggable ? `${name} · arrastra para moverlo` : name;
    }

    get fieldClasses() {
        const classes = ["o_atlas_field_widget", `o_atlas_type_${this.node.field?.ttype || "char"}`];
        if (this.draggable) {
            classes.push("o_atlas_draggable");
        }
        if (this.node.attrs.invisible === "1") {
            classes.push("o_atlas_field_invisible");
        }
        if (this.node.attrs.required === "1") {
            classes.push("o_atlas_field_required");
        }
        if (this.state.flashPath && this.state.flashPath === this.node.path) {
            classes.push("o_atlas_flash_node");
        }
        return classes.join(" ");
    }

    get value() {
        return formatValue(this.node.field, this.node.value);
    }
}

export class DropIndicator extends Component {
    static template = "atlas_odoo_studio.DropIndicator";
    static props = { studio: Object };

    setup() {
        this.state = useState(this.props.studio.state);
    }

    get target() {
        return this.state.dropTarget;
    }

    get visible() {
        return Boolean(this.target && this.target.line);
    }

    get orientation() {
        const line = this.target?.line;
        if (!line) {
            return "horizontal";
        }
        return line.height > line.width ? "vertical" : "horizontal";
    }

    get label() {
        const position = this.target?.position;
        if (position === "inside") {
            return "Insertar dentro";
        }
        return position === "before" ? "Insertar antes" : "Insertar después";
    }

    get style() {
        const line = this.target.line;
        return [
            `left: ${line.left}px`,
            `top: ${line.top}px`,
            `width: ${line.width}px`,
            `height: ${line.height}px`,
        ].join("; ");
    }
}

export class ArchNode extends Component {
    static template = "atlas_odoo_studio.ArchNode";
    static props = { node: Object, studio: Object };

    setup() {
        this.state = useState(this.props.studio.state);
    }

    get node() {
        return this.props.node;
    }

    get studio() {
        return this.props.studio;
    }

    get isSelected() {
        return this.state.selectedPath === this.node.path;
    }

    select() {
        this.props.studio.selectById(this.node.path);
    }
}

export class StudioHeaderButtons extends Component {
    static template = "atlas_odoo_studio.StudioHeaderButtons";
    static props = { studio: Object };

    setup() {
        this.state = useState(this.props.studio.state);
    }

    get studio() {
        return this.props.studio;
    }

    get buttons() {
        return this.state.headerButtons || [];
    }

    get visible() {
        return this.state.previewKind === "form";
    }

    /**
     * Valor que mostraría el smart button en Odoo (contador o nombre).
     * @param {object} button
     * @returns {string}
     */
    valueFor(button) {
        if (!button.fieldName) {
            return "—";
        }
        const value = (this.state.headerButtonValues || {})[button.fieldName];
        return formatStatValue(button.fieldType, value) || "—";
    }

    buttonClass(button) {
        const classes = [
            "o_atlas_header_button",
            `o_atlas_header_button_${button.aspect || "default"}`,
        ];
        if (this.state.selectedPath === button.path) {
            classes.push("o_atlas_selected_node");
        }
        if (this.state.flashPath && this.state.flashPath === button.path) {
            classes.push("o_atlas_flash_node");
        }
        return classes.join(" ");
    }

    select(button) {
        this.studio.selectById(button.path);
    }

    addButton() {
        this.studio.openNewHeaderButtonDialog();
    }
}

export class StudioCanvas extends Component {
    static template = "atlas_odoo_studio.StudioCanvas";
    static components = { ArchNode, DropIndicator, PreviewView, StudioRealView, StudioHeaderButtons };
    static props = { studio: Object };

    setup() {
        this.viewport = useRef("viewport");
        this.state = useState(this.props.studio.state);
        onMounted(() => {
            this.props.studio.canvasViewport = this.viewport.el;
        });
        onWillUnmount(() => {
            if (this.props.studio.canvasViewport === this.viewport.el) {
                this.props.studio.canvasViewport = null;
            }
        });
    }

    get studio() {
        return this.props.studio;
    }

    get isRealPreview() {
        return ["form", "list", "kanban"].includes(this.state.previewKind);
    }

    /**
     * Elemento del arch más cercano al puntero del evento.
     * @param {Event} event
     * @returns {Element|null}
     */
    nodeElement(event) {
        const target = event.target;
        if (!(target instanceof Element)) {
            return null;
        }
        return target.closest("[data-atlas-node]");
    }

    /**
     * Arrastre por puntero del árbol de estructura y de las vistas de respaldo.
     * La vista real gestiona su propio arrastre en `StudioRealView`.
     * @param {PointerEvent} event
     */
    onPointerDown(event) {
        if (
            this.state.canvasMode !== "preview" ||
            !this.state.preview ||
            event.button !== 0 ||
            (event.target instanceof Element &&
                event.target.closest(".o_atlas_real_view_host"))
        ) {
            return;
        }
        const element = this.nodeElement(event);
        const path = element?.dataset.atlasNode;
        const node = path ? this.state.nodeIndex[path] : null;
        if (!node || !canBeDragged(node)) {
            return;
        }
        this.studio.selectById(path);
        beginPointerDrag({
            event,
            studio: this.studio,
            payload: { kind: "node", path, field: node.field },
            sourceElement: element,
            ghost: {
                label: node.string || node.attrs.name || "Campo",
                meta: `${node.attrs.name || ""} · ${node.field?.ttype || "campo"}`,
                icon: iconForType(node.field?.ttype),
            },
        });
        event.preventDefault();
        event.stopPropagation();
    }

    onDragStart(event) {
        const element = this.nodeElement(event);
        if (!element) {
            return;
        }
        this.studio.startNodeDrag(event, element.dataset.atlasNode);
    }

    onDragOver(event) {
        if (!this.state.drag || this.state.canvasMode !== "preview") {
            return;
        }
        event.preventDefault();
        const target = computeDropTargetAt(
            this.studio,
            this.viewport.el,
            event.clientX,
            event.clientY,
            event.target instanceof Element ? event.target : null
        );
        if (!target) {
            this.studio.setDropTarget(null);
            return;
        }
        const clean = { ...target };
        delete clean.element;
        this.studio.setDropTarget(clean);
    }

    onDragLeave(event) {
        const related = event.relatedTarget;
        const viewportEl = this.viewport.el;
        if (related && viewportEl && viewportEl.contains(related)) {
            return;
        }
        this.studio.setDropTarget(null);
    }

    onDrop(event) {
        if (!this.state.drag) {
            return;
        }
        event.preventDefault();
        let target = this.state.dropTarget;
        if (!target) {
            const computed = computeDropTargetAt(
                this.studio,
                this.viewport.el,
                event.clientX,
                event.clientY,
                event.target instanceof Element ? event.target : null
            );
            if (computed) {
                target = { ...computed };
                delete target.element;
            }
        }
        this.studio.dropOn(target);
    }

    onDragEnd() {
        if (this.state.drag) {
            this.studio.endDrag();
        }
    }

    onClick(event) {
        event.preventDefault();
        const element = this.nodeElement(event);
        if (element) {
            this.studio.selectById(element.dataset.atlasNode);
        }
    }
}

// Las referencias a componentes propios se asignan después de definir las
// clases para no chocar con la zona muerta temporal de las declaraciones.
PreviewView.components = { PreviewNode };
PreviewNode.components = { PreviewNode };
ArchNode.components = { ArchNode };

