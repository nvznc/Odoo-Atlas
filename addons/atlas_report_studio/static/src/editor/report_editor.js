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
        return (
            JSON.stringify(this.state.draftSpec) !== this.state.savedSpecJson ||
            JSON.stringify(this.state.settings) !== this.state.savedSettingsJson
        );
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
        if (this.selectedSection && meta) {
            tabs.push({ key: "seccion", label: `Sección: ${meta.label}`, contextual: true });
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
        this.state.explorerKey = "root";
    }

    applyPayload(payload, refresh = true, resetRecord = true) {
        this.state.template = payload;
        this.state.selectedId = payload.id;
        this.state.baseHash = payload.working_hash || "";
        this.state.draftSpec = clone(payload.spec);
        this.state.savedSpecJson = JSON.stringify(payload.spec);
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
    }

    setStyle(key, ev) {
        this.state.draftSpec.style[key] = ev.target.value;
    }

    setFontSize(ev) {
        const value = Number(ev.target.value);
        if (!Number.isNaN(value)) {
            this.state.draftSpec.style.font_size = Math.max(8, Math.min(16, value));
        }
    }

    setCompact(ev) {
        this.state.draftSpec.style.compact = Boolean(ev.target.checked);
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
        this.state.explorerKey = `section:${sectionKey}`;
        this.state.activeTab = "sections";
        this.state.activeMenu = "seccion";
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
            default:
                break;
        }
    }

    toggleSection(sectionKey, ev) {
        const section = this.state.draftSpec.sections.find((item) => item.key === sectionKey);
        if (section) {
            section.enabled = Boolean(ev.target.checked);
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
    }

    setSectionOption(sectionKey, optionKey, value) {
        const section = this.state.draftSpec.sections.find((item) => item.key === sectionKey);
        if (section) {
            section.options[optionKey] = value;
        }
    }

    setLabel(key, ev) {
        this.state.draftSpec.labels[key] = ev.target.value;
    }

    resetLabel(key) {
        this.state.draftSpec.labels[key] = "";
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
