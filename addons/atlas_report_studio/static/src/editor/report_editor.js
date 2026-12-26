import { Component, onMounted, useState } from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_service";

const FONT_OPTIONS = [
    { value: "sans", label: "Sans serif (Helvetica / Arial)" },
    { value: "serif", label: "Serif (Georgia / Times)" },
    { value: "mono", label: "Monoespaciada (Courier)" },
];

const STYLE_FIELDS = [
    { key: "accent_color", label: "Color de acento" },
    { key: "text_color", label: "Color de texto" },
    { key: "muted_color", label: "Color secundario" },
    { key: "border_color", label: "Color de bordes" },
];

const THEME_PROFILE = "theme.generic";

const POS_OBJECT_META = {
    receipt: { label: "Recibo", group: "Información", defaultText: "Recibo" },
    date: { label: "Fecha", group: "Información", defaultText: "Fecha" },
    cashier: { label: "Atendido por", group: "Información", defaultText: "Atendido por" },
    pos_config: {
        label: "Punto de venta",
        group: "Información",
        defaultText: "Punto de venta",
    },
    product: { label: "Producto", group: "Detalle de productos", defaultText: "Producto" },
    amount: { label: "Importe", group: "Detalle de productos", defaultText: "Importe" },
    subtotal: { label: "Subtotal", group: "Totales", defaultText: "Subtotal" },
    tax: { label: "Impuesto", group: "Totales", defaultText: "IVA 16%" },
    total: { label: "Total", group: "Totales", defaultText: "Total" },
    change: { label: "Cambio", group: "Pagos", defaultText: "Cambio" },
};

const POS_OBJECT_OFFSET_LIMIT = 120;

function clone(value) {
    return JSON.parse(JSON.stringify(value));
}

function errorText(error) {
    return error?.data?.message || error?.message || String(error);
}

function payloadInfo(payload) {
    return {
        id: payload.id,
        name: payload.name,
        profile: payload.profile,
        variant: payload.variant,
        profile_label: payload.profile_label,
        variant_label: payload.variant_label,
        area: payload.area,
        state: payload.state,
        state_label: payload.state_label,
        version: payload.version,
        priority: payload.priority,
        paperformat_id: payload.paperformat_id,
        has_unpublished_changes: payload.has_unpublished_changes,
        client_side: payload.client_side,
        updated: payload.updated,
    };
}

export class ReportEditor extends Component {
    static template = "atlas_report_studio.ReportEditor";
    static props = { ...standardActionServiceProps };

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.dialog = useService("dialog");
        this.state = useState({
            loading: true,
            busy: false,
            error: "",
            profiles: [],
            templates: [],
            paperformats: [],
            catalog: [],
            selectedId: false,
            template: null,
            baseHash: "",
            draftSpec: null,
            savedSpecJson: "",
            settings: { name: "", priority: 10, paperformat_id: false },
            savedSettingsJson: "",
            activeTab: "design",
            recordId: false,
            previewLoading: false,
            previewNonce: 0,
            posPreviewHtml: "",
            previewError: "",
            showHistory: false,
            versions: [],
            showNew: false,
            newProfile: "",
            newVariant: "",
            newName: "",
            catalogSearch: "",
            activeMenu: "inicio",
            selectedSectionKey: "",
            selectedObjectKey: "",
            draftRevision: 0,
            explorerKey: "root",
            showExplorer: true,
            showInspector: true,
        });
        onMounted(() => {
            this.load(this.props.action?.params?.template_id || false);
        });
    }

    // ------------------------------------------------------------------
    // Estado derivado
    // ------------------------------------------------------------------
    get dirty() {
        if (!this.state.draftSpec) {
            return false;
        }
        // La revisión explícita notifica cambios en objetos anidados del spec.
        void this.state.draftRevision;
        return (
            JSON.stringify(this.state.draftSpec) !== this.state.savedSpecJson ||
            JSON.stringify(this.state.settings) !== this.state.savedSettingsJson
        );
    }

    touchDraft() {
        this.state.draftRevision += 1;
    }

    get currentProfile() {
        const template = this.state.template;
        if (!template) {
            return null;
        }
        return this.state.profiles.find((profile) => profile.code === template.profile) || null;
    }

    get fontOptions() {
        return FONT_OPTIONS;
    }

    get styleFields() {
        return STYLE_FIELDS;
    }

    get newProfileMeta() {
        return this.state.profiles.find((item) => item.code === this.state.newProfile) || null;
    }

    get newVariants() {
        const profile = this.newProfileMeta;
        if (!profile) {
            return [];
        }
        if (profile.theme_mode || profile.code === THEME_PROFILE) {
            return this.state.catalog
                .filter((item) => item.theme_available)
                .map((item) => ({
                    code: item.report_name,
                    label: `${item.name} (${item.model})`,
                    title: "Tema visual",
                }));
        }
        return profile.variants;
    }

    get isThemeMode() {
        return Boolean(this.state.template && this.state.template.theme_mode);
    }

    get filteredCatalog() {
        const term = (this.state.catalogSearch || "").trim().toLowerCase();
        if (!term) {
            return this.state.catalog;
        }
        return this.state.catalog.filter((item) =>
            [item.name, item.model, item.report_name, item.profile_label]
                .filter(Boolean)
                .some((value) => value.toLowerCase().includes(term))
        );
    }

    get previewUrl() {
        const template = this.state.template;
        if (!template || template.client_side || !template.preview_ref || !this.state.recordId) {
            return "about:blank";
        }
        return `/report/html/${template.preview_ref}/${this.state.recordId}?nonce=${this.state.previewNonce}`;
    }

    get canPublish() {
        const template = this.state.template;
        if (!template || this.state.busy) {
            return false;
        }
        return template.state === "draft" || this.dirty;
    }

    get publishLabel() {
        const template = this.state.template;
        if (!template) {
            return "Publicar";
        }
        if (template.state === "published" && !this.dirty) {
            return `Publicado v${template.version}`;
        }
        return template.state === "published" ? "Publicar cambios" : "Publicar";
    }

    get canOpenPdf() {
        const template = this.state.template;
        return Boolean(
            template && !template.client_side && template.preview_ref && this.state.recordId
        );
    }

    get selectedSection() {
        const spec = this.state.draftSpec;
        if (!spec || !Array.isArray(spec.sections)) {
            return null;
        }
        return spec.sections.find((section) => section.key === this.state.selectedSectionKey) || null;
    }

    get selectedSectionIndex() {
        const spec = this.state.draftSpec;
        if (!spec || !Array.isArray(spec.sections)) {
            return -1;
        }
        return spec.sections.findIndex((section) => section.key === this.state.selectedSectionKey);
    }

    get selectedSectionMeta() {
        const section = this.selectedSection;
        return section ? this.sectionMeta(section.key) : null;
    }

    get selectedObjectMeta() {
        const key = this.state.selectedObjectKey;
        if (!key) {
            return null;
        }
        return POS_OBJECT_META[key] || { label: key, group: "Etiqueta", defaultText: "" };
    }

    get selectedObject() {
        const key = this.state.selectedObjectKey;
        const objects = this.state.draftSpec && this.state.draftSpec.objects;
        if (!key || !objects || !objects[key]) {
            return null;
        }
        return {
            key,
            ...this.selectedObjectMeta,
            ...objects[key],
        };
    }

    get ribbonTabs() {
        const template = this.state.template;
        if (!template) {
            return [];
        }
        const tabs = [
            { key: "archivo", label: "Archivo" },
            { key: "inicio", label: "Inicio" },
            { key: "insertar", label: "Insertar" },
            { key: "formato", label: "Formato" },
        ];
        if (!template.client_side) {
            tabs.push({ key: "datos", label: "Datos" });
        }
        tabs.push({ key: "vista", label: "Vista" });
        const meta = this.selectedSectionMeta;
        if (
            this.selectedSection &&
            meta &&
            (this.state.activeTab === "sections" || this.state.explorerKey.startsWith("section:"))
        ) {
            tabs.push({ key: "seccion", label: `Sección: ${meta.label}`, contextual: true });
        }
        if (this.selectedObject) {
            const text = this.selectedObject.text || this.selectedObject.label;
            tabs.push({ key: "objeto", label: `Etiqueta: ${text}`, contextual: true });
        }
        return tabs;
    }

    get activeMenuKey() {
        const tabs = this.ribbonTabs;
        return tabs.some((tab) => tab.key === this.state.activeMenu) ? this.state.activeMenu : "inicio";
    }

    makeCmd(action, label, icon, disabled = false, title = "") {
        return {
            key: `${action}:${label}`,
            action,
            label,
            icon,
            disabled: Boolean(disabled),
            title: title || label,
        };
    }

    get activeRibbonGroups() {
        const template = this.state.template;
        if (!template) {
            return [];
        }
        const busy = this.state.busy;
        const dirty = this.dirty;
        const hasLabels = Boolean(this.currentProfile && this.currentProfile.labels.length);
        const groups = [];
        const add = (label, commands) => {
            const list = commands.filter(Boolean);
            if (list.length) {
                groups.push({ key: label.replace(/\s+/g, "_"), label, commands: list });
            }
        };
        switch (this.activeMenuKey) {
            case "archivo":
                add("Formato", [
                    this.makeCmd("new", "Nuevo", "fa-plus", busy),
                    this.makeCmd("save", "Guardar", "fa-save", busy || !dirty),
                    this.makeCmd("duplicate", "Duplicar", "fa-copy", busy || dirty),
                ]);
                add("Publicación", [
                    this.makeCmd(
                        "publish",
                        this.publishLabel,
                        "fa-cloud-upload",
                        busy || !this.canPublish
                    ),
                    this.makeCmd("pdf", "PDF", "fa-file-pdf-o", busy || !this.canOpenPdf),
                    this.makeCmd("history", "Versiones", "fa-history", busy),
                ]);
                break;
            case "inicio":
                add("Vista previa", [
                    this.makeCmd("preview", "Actualizar", "fa-refresh", busy),
                    this.makeCmd("save", "Guardar", "fa-save", busy || !dirty),
                    this.makeCmd(
                        "publish",
                        this.publishLabel,
                        "fa-cloud-upload",
                        busy || !this.canPublish
                    ),
                ]);
                add("Edición", [
                    this.makeCmd("tab-design", "Diseño", "fa-paint-brush"),
                    this.makeCmd("tab-sections", "Secciones", "fa-th-list"),
                    this.makeCmd("tab-texts", "Textos", "fa-font", !hasLabels),
                ]);
                add("Paneles", [
                    this.makeCmd(
                        "toggle-explorer",
                        this.state.showExplorer ? "Ocultar explorador" : "Mostrar explorador",
                        "fa-sitemap"
                    ),
                    this.makeCmd(
                        "toggle-inspector",
                        this.state.showInspector ? "Ocultar inspector" : "Mostrar inspector",
                        "fa-sliders"
                    ),
                ]);
                break;
            case "insertar":
                add("Bloques del formato", [
                    this.makeCmd("tab-sections", "Secciones", "fa-th-list"),
                    this.makeCmd("tab-texts", "Etiquetas y textos", "fa-font", !hasLabels),
                    this.makeCmd("tab-catalog", "Catálogo de reportes", "fa-cubes"),
                ]);
                add("Navegación", [
                    this.makeCmd(
                        "toggle-explorer",
                        this.state.showExplorer ? "Ocultar explorador" : "Mostrar explorador",
                        "fa-sitemap"
                    ),
                    this.makeCmd("tab-design", "Estilo general", "fa-paint-brush"),
                ]);
                break;
            case "formato":
                add("Estilo", [
                    this.makeCmd("tab-design", "Abrir diseño", "fa-paint-brush"),
                    this.makeCmd(
                        "toggle-compact",
                        template.client_side
                            ? "Tablas compactas"
                            : this.state.draftSpec.style.compact
                              ? "Tablas normales"
                              : "Tablas compactas",
                        "fa-table",
                        template.client_side
                    ),
                ]);
                add("Secciones", [
                    this.makeCmd("tab-sections", "Ordenar secciones", "fa-th-list"),
                    this.makeCmd("preview", "Vista previa", "fa-refresh", busy),
                ]);
                break;
            case "datos":
                add("Documento de prueba", [
                    this.makeCmd("preview", "Actualizar vista previa", "fa-refresh", busy),
                    this.makeCmd("pdf", "Exportar PDF", "fa-file-pdf-o", busy || !this.canOpenPdf),
                ]);
                add("Fuente", [this.makeCmd("tab-design", "Ajustes generales", "fa-cog")]);
                break;
            case "vista":
                add("Paneles", [
                    this.makeCmd(
                        "toggle-explorer",
                        this.state.showExplorer ? "Ocultar explorador" : "Mostrar explorador",
                        "fa-sitemap"
                    ),
                    this.makeCmd(
                        "toggle-inspector",
                        this.state.showInspector ? "Ocultar inspector" : "Mostrar inspector",
                        "fa-sliders"
                    ),
                ]);
                add("Sesión", [
                    this.makeCmd("preview", "Actualizar vista previa", "fa-refresh", busy),
                    this.makeCmd("history", "Versiones", "fa-history", busy),
                ]);
                break;
            case "seccion": {
                const section = this.selectedSection;
                if (section) {
                    add("Sección seleccionada", [
                        this.makeCmd(
                            "section-toggle",
                            section.enabled ? "Ocultar sección" : "Mostrar sección",
                            section.enabled ? "fa-eye-slash" : "fa-eye",
                            busy
                        ),
                        this.makeCmd(
                            "section-up",
                            "Subir",
                            "fa-arrow-up",
                            busy || this.selectedSectionIndex <= 0
                        ),
                        this.makeCmd(
                            "section-down",
                            "Bajar",
                            "fa-arrow-down",
                            busy ||
                                this.selectedSectionIndex >= this.state.draftSpec.sections.length - 1
                        ),
                    ]);
                    add("Propiedades", [
                        this.makeCmd("section-options", "Editar opciones", "fa-sliders"),
                        this.makeCmd("tab-texts", "Textos", "fa-font", !hasLabels),
                    ]);
                }
                break;
            }
            case "objeto": {
                const obj = this.selectedObject;
                if (obj) {
                    add("Etiqueta seleccionada", [
                        this.makeCmd("object-focus", "Editar texto", "fa-i-cursor"),
                        this.makeCmd("object-toggle", obj.visible ? "Eliminar" : "Mostrar", obj.visible ? "fa-eye-slash" : "fa-eye"),
                    ]);
                    add("Mover", [
                        this.makeCmd("object-left", "Izquierda", "fa-arrow-left", obj.offset_x <= -POS_OBJECT_OFFSET_LIMIT),
                        this.makeCmd("object-right", "Derecha", "fa-arrow-right", obj.offset_x >= POS_OBJECT_OFFSET_LIMIT),
                        this.makeCmd("object-up", "Arriba", "fa-arrow-up", obj.offset_y <= -POS_OBJECT_OFFSET_LIMIT),
                        this.makeCmd("object-down", "Abajo", "fa-arrow-down", obj.offset_y >= POS_OBJECT_OFFSET_LIMIT),
                    ]);
                    add("Propiedades", [
                        this.makeCmd("object-reset", "Restablecer", "fa-undo"),
                        this.makeCmd("object-clear", "Deseleccionar", "fa-times"),
                    ]);
                }
                break;
            }
            default:
                break;
        }
        return groups;
    }

    get ribbonContextLabel() {
        const template = this.state.template;
        if (!template) {
            return "";
        }
        if (this.activeMenuKey === "objeto" && this.selectedObject) {
            const obj = this.selectedObject;
            return `${obj.group} · arrastre la etiqueta en la vista previa o edite sus propiedades`;
        }
        if (this.activeMenuKey === "seccion" && this.selectedSectionMeta) {
            return [this.selectedSectionMeta.label, this.selectedSectionMeta.help]
                .filter(Boolean)
                .join(". ");
        }
        if (this.activeMenuKey === "datos" && !template.client_side) {
            const count = (template.records || []).length;
            return `${template.model || "Documento"} · ${count} registro(s) de prueba`;
        }
        if (this.activeMenuKey === "formato") {
            return `Perfil ${template.profile_label} · ${template.variant_label}`;
        }
        return `${template.profile_label} · ${template.variant_label}`;
    }

    get explorerNodes() {
        const template = this.state.template;
        if (!template) {
            return [];
        }
        const nodes = [
            {
                key: "root",
                depth: 0,
                icon: "fa-file-text-o",
                label: template.name,
                meta: template.variant_label || "",
            },
            {
                key: "document",
                depth: 1,
                icon: "fa-file-o",
                label: "Documento y datos",
                meta: template.client_side
                    ? "Vista previa"
                    : `${(template.records || []).length} registros`,
                menu: "datos",
                tab: "design",
            },
            {
                key: "style",
                depth: 1,
                icon: "fa-paint-brush",
                label: "Estilo y tipografía",
                meta: template.theme_mode ? "Tema" : "",
                menu: "formato",
                tab: "design",
            },
        ];
        const spec = this.state.draftSpec;
        if (template.client_side && spec && spec.objects) {
            const objectEntries = Object.entries(spec.objects);
            const visibleObjects = objectEntries.filter(([, obj]) => obj.visible).length;
            nodes.push({
                key: "objects",
                depth: 1,
                icon: "fa-tags",
                label: "Etiquetas del ticket",
                meta: `${visibleObjects}/${objectEntries.length}`,
                menu: "insertar",
                tab: "design",
            });
            for (const [key, obj] of objectEntries) {
                const meta = POS_OBJECT_META[key] || { label: key };
                nodes.push({
                    key: `object:${key}`,
                    depth: 2,
                    icon: obj.visible ? "fa-tag" : "fa-eye-slash",
                    label: obj.text || meta.label,
                    meta: obj.visible ? "Visible" : "Oculta",
                    menu: "objeto",
                    objectKey: key,
                });
            }
        }
        if (spec && Array.isArray(spec.sections) && spec.sections.length) {
            const visible = spec.sections.filter((section) => section.enabled).length;
            nodes.push({
                key: "sections",
                depth: 1,
                icon: "fa-th-list",
                label: "Secciones",
                meta: `${visible}/${spec.sections.length}`,
                menu: "insertar",
                tab: "sections",
            });
            for (const section of spec.sections) {
                const meta = this.sectionMeta(section.key);
                nodes.push({
                    key: `section:${section.key}`,
                    depth: 2,
                    icon: section.enabled ? "fa-check-square-o" : "fa-square-o",
                    label: meta.label,
                    meta: section.enabled ? "Visible" : "Oculta",
                    menu: "seccion",
                    tab: "sections",
                    sectionKey: section.key,
                });
            }
        }
        if (this.currentProfile && this.currentProfile.labels.length) {
            nodes.push({
                key: "texts",
                depth: 1,
                icon: "fa-font",
                label: "Etiquetas y textos",
                meta: `${this.currentProfile.labels.length}`,
                menu: "insertar",
                tab: "texts",
            });
        }
        nodes.push({
            key: "catalog",
            depth: 1,
            icon: "fa-cubes",
            label: "Catálogo de reportes",
            meta: "",
            menu: "insertar",
            tab: "catalog",
        });
        if (template.id) {
            nodes.push({
                key: "history",
                depth: 1,
                icon: "fa-history",
                label: "Versiones publicadas",
                meta: template.state === "published" ? `v${template.version}` : "Borrador",
                menu: "archivo",
                action: "history",
            });
        }
        return nodes.map((node) => ({
            ...node,
            active: node.key === this.state.explorerKey,
        }));
    }

    // ------------------------------------------------------------------
    // Carga y aplicación de datos
    // ------------------------------------------------------------------
    async load(templateId) {
        this.state.loading = true;
        this.state.error = "";
        try {
            const data = await this.orm.call("atlas.report.template", "editor_bootstrap", [], {
                template_id: templateId ? Number(templateId) : false,
            });
            this.state.profiles = data.profiles || [];
            this.state.paperformats = data.paperformats || [];
            this.state.catalog = data.catalog || [];
            this.state.templates = data.templates || [];
            this.state.showHistory = false;
            this.state.showNew = false;
            this.state.activeMenu = "inicio";
            this.state.explorerKey = "root";
            this.state.selectedObjectKey = "";
            this.state.recordId = false;
            this.state.previewNonce = 0;
            if (data.selected) {
                this.applyPayload(data.selected, true, true);
            } else {
                this.clearSelection();
            }
        } catch (error) {
            this.state.error = errorText(error);
        } finally {
            this.state.loading = false;
        }
    }

    clearSelection() {
        this.state.selectedId = false;
        this.state.template = null;
        this.state.baseHash = "";
        this.state.draftSpec = null;
        this.state.savedSpecJson = "";
        this.state.recordId = false;
        this.state.posPreviewHtml = "";
        this.state.previewLoading = false;
        this.state.error = "";
        this.state.activeMenu = "inicio";
        this.state.selectedSectionKey = "";
        this.state.selectedObjectKey = "";
        this.state.explorerKey = "root";
    }

    ensureDraftObjects() {
        const draft = this.state.draftSpec;
        if (!draft || !this.state.template || !this.state.template.client_side) {
            return;
        }
        if (!draft.objects || typeof draft.objects !== "object") {
            draft.objects = {};
        }
        for (const [key, meta] of Object.entries(POS_OBJECT_META)) {
            const current = draft.objects[key] || {};
            const offsetX = Number.isInteger(current.offset_x) ? current.offset_x : 0;
            const offsetY = Number.isInteger(current.offset_y) ? current.offset_y : 0;
            draft.objects[key] = {
                text: typeof current.text === "string" ? current.text : meta.defaultText,
                visible: current.visible !== false,
                offset_x: Math.max(-POS_OBJECT_OFFSET_LIMIT, Math.min(POS_OBJECT_OFFSET_LIMIT, offsetX)),
                offset_y: Math.max(-POS_OBJECT_OFFSET_LIMIT, Math.min(POS_OBJECT_OFFSET_LIMIT, offsetY)),
            };
        }
    }

    applyPayload(payload, refresh = true, resetRecord = true) {
        this.state.template = payload;
        this.state.selectedId = payload.id;
        this.state.baseHash = payload.working_hash || "";
        this.state.draftSpec = clone(payload.spec);
        this.ensureDraftObjects();
        this.state.savedSpecJson = JSON.stringify(this.state.draftSpec);
        const objects = (this.state.draftSpec && this.state.draftSpec.objects) || {};
        if (!this.state.selectedObjectKey || !objects[this.state.selectedObjectKey]) {
            this.state.selectedObjectKey = "";
        }
        this.state.settings = {
            name: payload.name,
            priority: payload.priority,
            paperformat_id: payload.paperformat_id || false,
        };
        this.state.savedSettingsJson = JSON.stringify(this.state.settings);
        const sectionKeys = ((this.state.draftSpec && this.state.draftSpec.sections) || []).map(
            (section) => section.key
        );
        if (!sectionKeys.includes(this.state.selectedSectionKey)) {
            this.state.selectedSectionKey = sectionKeys[0] || "";
        }
        const records = payload.records || [];
        if (resetRecord || !records.some((record) => record.id === this.state.recordId)) {
            this.state.recordId = records.length ? records[0].id : false;
        }
        const info = payloadInfo(payload);
        const index = this.state.templates.findIndex((item) => item.id === payload.id);
        if (index >= 0) {
            this.state.templates[index] = { ...this.state.templates[index], ...info };
        } else {
            this.state.templates.push(info);
        }
        if (refresh) {
            this.refreshPreview(false);
        }
    }

    async refreshPreview(saveFirst = true) {
        if (!this.state.template) {
            return;
        }
        this.state.previewError = "";
        if (saveFirst && this.dirty) {
            const saved = await this.save(true, false);
            if (!saved) {
                return;
            }
        }
        this.state.previewLoading = true;
        if (this.state.template.client_side) {
            await this.loadPosPreview();
        } else if (this.state.recordId) {
            this.state.previewNonce += 1;
        } else {
            this.state.previewLoading = false;
        }
    }

    async loadPosPreview() {
        const template = this.state.template;
        if (!template || !template.client_side) {
            return;
        }
        try {
            const html = await this.orm.call(
                "atlas.report.template",
                "get_visual_preview_html",
                [[template.id], false]
            );
            this.state.posPreviewHtml = html || "";
        } catch (error) {
            this.state.previewError = errorText(error);
            this.state.posPreviewHtml = "";
        } finally {
            this.state.previewLoading = false;
        }
    }

    onRecordChange(ev) {
        const value = Number(ev.target.value);
        this.state.recordId = value || false;
        this.state.previewError = "";
        if (this.state.template && this.state.template.client_side) {
            this.state.previewLoading = true;
            this.loadPosPreview();
        } else if (this.state.recordId) {
            this.state.previewLoading = true;
            this.state.previewNonce += 1;
        } else {
            this.state.previewLoading = false;
        }
    }

    onPreviewLoad() {
        this.state.previewLoading = false;
        this.state.previewError = "";
    }

    onPreviewError() {
        this.state.previewLoading = false;
        this.state.previewError =
            "No se pudo cargar la vista previa. Guarde el borrador y vuelva a intentarlo.";
    }

    // ------------------------------------------------------------------
    // Acciones principales
    // ------------------------------------------------------------------
    async selectTemplate(templateId) {
        if (this.state.busy || templateId === this.state.selectedId) {
            return;
        }
        if (this.dirty) {
            this.dialog.add(ConfirmationDialog, {
                title: "Descartar cambios",
                body: "Hay cambios sin guardar. ¿Desea descartarlos y abrir otro formato?",
                confirmLabel: "Descartar y abrir",
                cancelLabel: "Cancelar",
                confirm: () => this.load(templateId),
            });
            return;
        }
        await this.load(templateId);
    }

    async save(silent = false, refresh = true) {
        if (!this.state.template || this.state.busy) {
            return false;
        }
        this.state.busy = true;
        this.state.error = "";
        try {
            const payload = await this.orm.call(
                "atlas.report.template",
                "editor_save",
                [[this.state.template.id], this.state.draftSpec],
                {
                    settings: this.state.settings,
                    expected_hash: this.state.baseHash || null,
                }
            );
            this.applyPayload(payload, refresh, false);
            if (!silent) {
                this.notification.add("Borrador guardado.", { type: "success" });
            }
            return true;
        } catch (error) {
            this.state.error = errorText(error);
            this.notification.add(this.state.error, { type: "danger" });
            return false;
        } finally {
            this.state.busy = false;
        }
    }

    async publish() {
        const template = this.state.template;
        if (!template || this.state.busy) {
            return;
        }
        if (this.dirty) {
            const saved = await this.save(true, false);
            if (!saved) {
                return;
            }
        }
        this.state.busy = true;
        this.state.error = "";
        try {
            const testId = this.state.template.client_side ? false : this.state.recordId || false;
            const payload = await this.orm.call(
                "atlas.report.template",
                "action_publish",
                [[this.state.template.id], testId]
            );
            this.applyPayload(payload, true, false);
            this.notification.add(`Formato publicado en la versión ${payload.version}.`, {
                type: "success",
            });
        } catch (error) {
            this.state.error = errorText(error);
            this.notification.add(this.state.error, { type: "danger" });
        } finally {
            this.state.busy = false;
        }
    }

    async openPdf() {
        if (!this.state.template || this.state.template.client_side) {
            return;
        }
        if (this.dirty) {
            const saved = await this.save(true, false);
            if (!saved) {
                return;
            }
        }
        if (!this.state.recordId || !this.state.template.preview_ref) {
            this.notification.add("Seleccione un documento para generar el PDF.", {
                type: "warning",
            });
            return;
        }
        const url = `/report/pdf/${this.state.template.preview_ref}/${this.state.recordId}`;
        window.open(url, "_blank", "noopener");
    }

    async duplicateTemplate() {
        if (!this.state.template || this.state.busy) {
            return;
        }
        if (this.dirty) {
            this.notification.add("Guarde o descarte los cambios antes de duplicar.", {
                type: "warning",
            });
            return;
        }
        this.state.busy = true;
        this.state.error = "";
        try {
            const payload = await this.orm.call(
                "atlas.report.template",
                "action_duplicate",
                [[this.state.template.id]]
            );
            await this.load(payload.id);
            this.notification.add("Formato duplicado como nuevo borrador.", { type: "success" });
        } catch (error) {
            this.state.error = errorText(error);
            this.notification.add(this.state.error, { type: "danger" });
        } finally {
            this.state.busy = false;
        }
    }

    // ------------------------------------------------------------------
    // Creación
    // ------------------------------------------------------------------
    defaultVariantForProfile(profileCode) {
        const profile = this.state.profiles.find((item) => item.code === profileCode);
        if (!profile) {
            return "";
        }
        if (profile.theme_mode || profile.code === THEME_PROFILE) {
            const report = this.state.catalog.find((item) => item.theme_available);
            return report ? report.report_name : "";
        }
        return profile.variants.length ? profile.variants[0].code : "";
    }

    openNewForm() {
        const firstProfile = this.state.profiles[0];
        this.state.showNew = true;
        this.state.newProfile = firstProfile ? firstProfile.code : "";
        this.state.newVariant = this.defaultVariantForProfile(this.state.newProfile);
        this.state.newName = "";
    }

    closeNewForm() {
        this.state.showNew = false;
    }

    onNewProfileChange(ev) {
        this.state.newProfile = ev.target.value;
        this.state.newVariant = this.defaultVariantForProfile(this.state.newProfile);
    }

    async createThemeForReport(report) {
        if (!report || !report.report_name || this.state.busy) {
            return;
        }
        if (this.dirty) {
            this.notification.add("Guarde o descarte los cambios antes de crear un tema.", {
                type: "warning",
            });
            return;
        }
        this.state.busy = true;
        this.state.error = "";
        try {
            const payload = await this.orm.call("atlas.report.template", "editor_create", [
                THEME_PROFILE,
                report.report_name,
                `Tema · ${report.name}`,
            ]);
            await this.load(payload.id);
            this.notification.add("Tema visual creado en borrador.", { type: "success" });
        } catch (error) {
            this.state.error = errorText(error);
            this.notification.add(this.state.error, { type: "danger" });
        } finally {
            this.state.busy = false;
        }
    }

    async createTemplate() {
        if (!this.state.newProfile || !this.state.newVariant || this.state.busy) {
            return;
        }
        this.state.busy = true;
        this.state.error = "";
        try {
            const payload = await this.orm.call(
                "atlas.report.template",
                "editor_create",
                [this.state.newProfile, this.state.newVariant, this.state.newName]
            );
            this.state.showNew = false;
            await this.load(payload.id);
            this.notification.add("Formato creado en borrador.", { type: "success" });
        } catch (error) {
            this.state.error = errorText(error);
            this.notification.add(this.state.error, { type: "danger" });
        } finally {
            this.state.busy = false;
        }
    }

    // ------------------------------------------------------------------
    // Historial
    // ------------------------------------------------------------------
    async openHistory() {
        if (!this.state.template) {
            return;
        }
        try {
            this.state.versions = await this.orm.call(
                "atlas.report.template",
                "get_versions",
                [[this.state.template.id]]
            );
            this.state.showHistory = true;
        } catch (error) {
            this.state.error = errorText(error);
        }
    }

    closeHistory() {
        this.state.showHistory = false;
    }

    confirmLoadVersion(version) {
        const run = async () => {
            this.state.busy = true;
            this.state.error = "";
            try {
                const payload = await this.orm.call(
                    "atlas.report.template",
                    "action_load_version",
                    [[this.state.template.id], version.id]
                );
                this.state.showHistory = false;
                this.applyPayload(payload, true, false);
                this.notification.add(
                    `Versión ${version.version} cargada en el borrador de trabajo. Publíquela para aplicarla.`,
                    { type: "success" }
                );
            } catch (error) {
                this.state.error = errorText(error);
                this.notification.add(this.state.error, { type: "danger" });
            } finally {
                this.state.busy = false;
            }
        };
        if (this.dirty) {
            this.dialog.add(ConfirmationDialog, {
                title: "Reemplazar borrador",
                body: "Hay cambios sin guardar. ¿Desea reemplazarlos por la versión seleccionada?",
                confirmLabel: "Cargar versión",
                cancelLabel: "Cancelar",
                confirm: run,
            });
            return;
        }
        run();
    }

    formatDate(value) {
        if (!value) {
            return "";
        }
        return String(value).replace("T", " ").slice(0, 16);
    }

    // ------------------------------------------------------------------
    // Edición de la especificación
    // ------------------------------------------------------------------
    sectionMeta(key) {
        const profile = this.currentProfile;
        if (!profile) {
            return { key, label: key, help: "", options: [] };
        }
        return (
            profile.sections.find((section) => section.key === key) || {
                key,
                label: key,
                help: "",
                options: [],
            }
        );
    }

    sectionOption(sectionKey, optionKey) {
        if (!this.state.draftSpec) {
            return false;
        }
        const section = this.state.draftSpec.sections.find((item) => item.key === sectionKey);
        return section && section.options ? section.options[optionKey] : false;
    }

    setTitle(ev) {
        this.state.draftSpec.title = ev.target.value;
        this.touchDraft();
    }

    setStyle(key, ev) {
        this.state.draftSpec.style[key] = ev.target.value;
        this.touchDraft();
    }

    setFontSize(ev) {
        const value = Number(ev.target.value);
        if (!Number.isNaN(value)) {
            this.state.draftSpec.style.font_size = Math.max(8, Math.min(16, value));
            this.touchDraft();
        }
    }

    setCompact(ev) {
        this.state.draftSpec.style.compact = Boolean(ev.target.checked);
        this.touchDraft();
    }

    setSetting(key, ev) {
        if (key === "priority") {
            const value = Number(ev.target.value);
            this.state.settings.priority = Number.isNaN(value) ? 0 : value;
        } else if (key === "paperformat_id") {
            this.state.settings.paperformat_id = ev.target.value
                ? Number(ev.target.value)
                : false;
        } else {
            this.state.settings[key] = ev.target.value;
        }
    }

    selectMenu(menuKey) {
        this.state.activeMenu = menuKey;
    }

    selectSection(sectionKey) {
        if (!sectionKey) {
            return;
        }
        this.state.selectedSectionKey = sectionKey;
        this.state.selectedObjectKey = "";
        this.state.explorerKey = `section:${sectionKey}`;
        this.state.activeTab = "sections";
        this.state.activeMenu = "seccion";
        this.syncPosPreviewSelection();
    }

    onSectionToggle(sectionKey, ev) {
        this.selectSection(sectionKey);
        this.toggleSection(sectionKey, ev);
    }

    onExplorerClick(node) {
        if (!node) {
            return;
        }
        this.state.explorerKey = node.key;
        if (node.action) {
            this.runRibbonCommand(
                this.makeCmd(node.action, node.label || "Acción", node.icon || "fa-cog")
            );
            return;
        }
        if (node.objectKey) {
            this.state.selectedObjectKey = node.objectKey;
            this.state.explorerKey = node.key;
            this.state.activeMenu = "objeto";
            this.syncPosPreviewSelection();
            return;
        }
        this.state.selectedObjectKey = "";
        this.syncPosPreviewSelection();
        if (node.sectionKey) {
            this.state.selectedSectionKey = node.sectionKey;
        }
        if (node.tab) {
            this.state.activeTab = node.tab;
        }
        if (node.menu) {
            this.state.activeMenu = node.menu;
        }
        if (node.sectionKey) {
            this.state.activeTab = "sections";
            this.state.activeMenu = "seccion";
        }
    }

    async runRibbonCommand(cmd) {
        if (!cmd || cmd.disabled) {
            return;
        }
        switch (cmd.action) {
            case "new":
                this.openNewForm();
                break;
            case "save":
                await this.save(false, true);
                break;
            case "publish":
                await this.publish();
                break;
            case "preview":
                await this.refreshPreview(true);
                break;
            case "pdf":
                await this.openPdf();
                break;
            case "history":
                await this.openHistory();
                break;
            case "duplicate":
                await this.duplicateTemplate();
                break;
            case "tab-design":
                this.selectTab("design");
                break;
            case "tab-sections":
                this.selectTab("sections");
                break;
            case "tab-texts":
                this.selectTab("texts");
                break;
            case "tab-catalog":
                this.selectTab("catalog");
                break;
            case "toggle-compact":
                if (this.state.draftSpec && !this.state.template.client_side) {
                    this.state.draftSpec.style.compact = !this.state.draftSpec.style.compact;
                    this.touchDraft();
                }
                break;
            case "toggle-explorer":
                this.state.showExplorer = !this.state.showExplorer;
                break;
            case "toggle-inspector":
                this.state.showInspector = !this.state.showInspector;
                break;
            case "section-toggle":
                if (this.selectedSection) {
                    this.selectedSection.enabled = !this.selectedSection.enabled;
                }
                break;
            case "section-up":
                this.moveSection(this.selectedSectionIndex, -1);
                break;
            case "section-down":
                this.moveSection(this.selectedSectionIndex, 1);
                break;
            case "section-options":
                this.selectTab("sections");
                this.state.activeMenu = "seccion";
                break;
            case "object-focus":
                this.focusObjectText();
                break;
            case "object-toggle":
                this.toggleSelectedObject();
                break;
            case "object-left":
                this.nudgeSelectedObject(-4, 0);
                break;
            case "object-right":
                this.nudgeSelectedObject(4, 0);
                break;
            case "object-up":
                this.nudgeSelectedObject(0, -4);
                break;
            case "object-down":
                this.nudgeSelectedObject(0, 4);
                break;
            case "object-reset":
                this.resetSelectedObject();
                break;
            case "object-clear":
                this.selectObject("");
                break;
            default:
                break;
        }
    }

    selectObject(key) {
        this.state.selectedObjectKey = key || "";
        if (key) {
            this.state.activeMenu = "objeto";
            this.state.explorerKey = `object:${key}`;
        } else {
            this.state.explorerKey = "root";
            if (this.state.activeMenu === "objeto") {
                this.state.activeMenu =
                    this.state.activeTab === "sections" && this.selectedSection
                        ? "seccion"
                        : "inicio";
            }
        }
        this.syncPosPreviewSelection();
    }

    posObjectElement(key) {
        const doc = this.posPreviewDoc;
        if (!doc || !key) {
            return null;
        }
        return doc.querySelector(`[data-atlas-object="${key}"]`);
    }

    applyObjectPreviewStyle(key) {
        const obj = this.state.draftSpec && this.state.draftSpec.objects?.[key];
        const el = this.posObjectElement(key);
        if (!obj || !el) {
            return;
        }
        el.textContent = obj.text || "";
        if (!obj.visible) {
            el.style.display = "none";
            return;
        }
        el.style.display = "inline-block";
        el.style.transform = `translate(${obj.offset_x || 0}px, ${obj.offset_y || 0}px)`;
    }

    syncPosPreviewSelection() {
        const doc = this.posPreviewDoc;
        if (!doc) {
            return;
        }
        for (const el of doc.querySelectorAll("[data-atlas-object]")) {
            el.classList.toggle(
                "atlas-selected",
                el.dataset.atlasObject === this.state.selectedObjectKey
            );
        }
        for (const el of doc.querySelectorAll("[data-atlas-section]")) {
            el.classList.toggle(
                "atlas-section-selected",
                el.dataset.atlasSection === this.state.selectedSectionKey
            );
        }
    }

    applyPosPreviewState() {
        const objects = (this.state.draftSpec && this.state.draftSpec.objects) || {};
        for (const key of Object.keys(objects)) {
            this.applyObjectPreviewStyle(key);
        }
        this.syncPosPreviewSelection();
    }

    onPosPreviewLoad(ev) {
        this.state.previewLoading = false;
        this.state.previewError = "";
        const iframe = ev.target;
        const doc = iframe.contentDocument;
        if (!doc) {
            return;
        }
        this.posPreviewDoc = doc;
        const style = doc.createElement("style");
        style.id = "atlas-pos-editor-style";
        style.textContent = `
            [data-atlas-object] {
                cursor: move;
                border-radius: 2px;
                transition: outline-color 0.12s ease, background-color 0.12s ease;
            }
            [data-atlas-object]:hover {
                outline: 1px dashed rgba(15, 118, 110, 0.7);
                outline-offset: 2px;
            }
            [data-atlas-object].atlas-selected {
                outline: 2px solid #0f766e;
                outline-offset: 2px;
                background: rgba(15, 118, 110, 0.10);
            }
            [data-atlas-section] { cursor: pointer; }
            [data-atlas-section]:hover { outline: 1px dashed rgba(113, 75, 103, 0.5); }
            [data-atlas-section].atlas-section-selected {
                outline: 2px solid rgba(113, 75, 103, 0.75);
                outline-offset: 3px;
            }
        `;
        doc.head.appendChild(style);
        doc.addEventListener(
            "mousedown",
            (event) => {
                const objectEl = event.target.closest?.("[data-atlas-object]");
                if (objectEl) {
                    event.preventDefault();
                    const key = objectEl.dataset.atlasObject;
                    this.selectObject(key);
                    this.startPosObjectDrag(event, key);
                    return;
                }
                const sectionEl = event.target.closest?.("[data-atlas-section]");
                if (sectionEl) {
                    event.preventDefault();
                    this.selectSection(sectionEl.dataset.atlasSection);
                    this.syncPosPreviewSelection();
                }
            },
            true
        );
        doc.addEventListener(
            "selectstart",
            (event) => {
                if (event.target.closest?.("[data-atlas-object], [data-atlas-section]")) {
                    event.preventDefault();
                }
            },
            true
        );
        doc.addEventListener(
            "click",
            (event) => {
                if (event.target.closest?.("[data-atlas-object], [data-atlas-section]")) {
                    event.preventDefault();
                    event.stopPropagation();
                }
            },
            true
        );
        this.applyPosPreviewState();
    }

    startPosObjectDrag(event, key) {
        if (event.button !== 0) {
            return;
        }
        const doc = this.posPreviewDoc;
        const obj = this.state.draftSpec && this.state.draftSpec.objects?.[key];
        if (!doc || !obj) {
            return;
        }
        const startX = event.clientX;
        const startY = event.clientY;
        const originX = obj.offset_x || 0;
        const originY = obj.offset_y || 0;
        let moved = false;
        const onMove = (moveEvent) => {
            const dx = Math.round(moveEvent.clientX - startX);
            const dy = Math.round(moveEvent.clientY - startY);
            if (!moved && Math.abs(dx) + Math.abs(dy) < 2) {
                return;
            }
            moved = true;
            obj.offset_x = Math.max(
                -POS_OBJECT_OFFSET_LIMIT,
                Math.min(POS_OBJECT_OFFSET_LIMIT, originX + dx)
            );
            obj.offset_y = Math.max(
                -POS_OBJECT_OFFSET_LIMIT,
                Math.min(POS_OBJECT_OFFSET_LIMIT, originY + dy)
            );
            this.touchDraft();
            this.applyObjectPreviewStyle(key);
        };
        const onUp = () => {
            doc.removeEventListener("mousemove", onMove);
            doc.removeEventListener("mouseup", onUp);
        };
        doc.addEventListener("mousemove", onMove);
        doc.addEventListener("mouseup", onUp);
    }

    onObjectTextInput(ev) {
        const key = this.state.selectedObjectKey;
        const obj = this.state.draftSpec && this.state.draftSpec.objects?.[key];
        if (!obj) {
            return;
        }
        obj.text = ev.target.value;
        this.touchDraft();
        this.applyObjectPreviewStyle(key);
    }

    onObjectOffsetInput(axis, ev) {
        const obj = this.state.draftSpec && this.state.draftSpec.objects?.[this.state.selectedObjectKey];
        if (!obj) {
            return;
        }
        const value = Number(ev.target.value);
        obj[axis] = Number.isNaN(value)
            ? 0
            : Math.max(-POS_OBJECT_OFFSET_LIMIT, Math.min(POS_OBJECT_OFFSET_LIMIT, Math.round(value)));
        this.touchDraft();
        this.applyObjectPreviewStyle(this.state.selectedObjectKey);
    }

    onObjectVisibleChange(ev) {
        const obj = this.state.draftSpec && this.state.draftSpec.objects?.[this.state.selectedObjectKey];
        if (!obj) {
            return;
        }
        obj.visible = Boolean(ev.target.checked);
        this.touchDraft();
        this.applyObjectPreviewStyle(this.state.selectedObjectKey);
    }

    nudgeSelectedObject(dx, dy) {
        const obj = this.state.draftSpec && this.state.draftSpec.objects?.[this.state.selectedObjectKey];
        if (!obj) {
            return;
        }
        obj.offset_x = Math.max(
            -POS_OBJECT_OFFSET_LIMIT,
            Math.min(POS_OBJECT_OFFSET_LIMIT, (obj.offset_x || 0) + dx)
        );
        obj.offset_y = Math.max(
            -POS_OBJECT_OFFSET_LIMIT,
            Math.min(POS_OBJECT_OFFSET_LIMIT, (obj.offset_y || 0) + dy)
        );
        this.touchDraft();
        this.applyObjectPreviewStyle(this.state.selectedObjectKey);
    }

    toggleSelectedObject() {
        const obj = this.state.draftSpec && this.state.draftSpec.objects?.[this.state.selectedObjectKey];
        if (!obj) {
            return;
        }
        obj.visible = !obj.visible;
        this.touchDraft();
        this.applyObjectPreviewStyle(this.state.selectedObjectKey);
    }

    resetSelectedObject() {
        const key = this.state.selectedObjectKey;
        const obj = this.state.draftSpec && this.state.draftSpec.objects?.[key];
        const meta = POS_OBJECT_META[key];
        if (!obj || !meta) {
            return;
        }
        obj.text = meta.defaultText;
        obj.visible = true;
        obj.offset_x = 0;
        obj.offset_y = 0;
        this.touchDraft();
        this.applyObjectPreviewStyle(key);
    }

    focusObjectText() {
        const input = document.getElementById("atlas-object-text");
        if (input) {
            input.focus();
            input.select();
        }
    }

    toggleSection(sectionKey, ev) {
        const section = this.state.draftSpec.sections.find((item) => item.key === sectionKey);
        if (section) {
            section.enabled = Boolean(ev.target.checked);
            this.touchDraft();
        }
    }

    moveSection(index, delta) {
        const sections = this.state.draftSpec.sections;
        const target = index + delta;
        if (target < 0 || target >= sections.length) {
            return;
        }
        const copy = sections.slice();
        const [item] = copy.splice(index, 1);
        copy.splice(target, 0, item);
        this.state.draftSpec.sections = copy;
        this.touchDraft();
    }

    setSectionOption(sectionKey, optionKey, value) {
        const section = this.state.draftSpec.sections.find((item) => item.key === sectionKey);
        if (section) {
            section.options[optionKey] = value;
            this.touchDraft();
        }
    }

    setLabel(key, ev) {
        this.state.draftSpec.labels[key] = ev.target.value;
        this.touchDraft();
    }

    resetLabel(key) {
        this.state.draftSpec.labels[key] = "";
        this.touchDraft();
    }

    selectTab(tab) {
        this.state.activeTab = tab;
        if (tab === "design") {
            this.state.activeMenu = "formato";
        } else if (tab === "sections") {
            this.state.activeMenu = this.selectedSection ? "seccion" : "insertar";
        } else if (tab === "texts" || tab === "catalog") {
            this.state.activeMenu = "insertar";
        }
    }

    clearError() {
        this.state.error = "";
    }

    onPreviewFrameClick() {
        // La vista previa es de solo lectura; el iframe no debe recibir foco del editor.
    }
}

registry.category("actions").add("atlas_report_studio.editor", ReportEditor);
