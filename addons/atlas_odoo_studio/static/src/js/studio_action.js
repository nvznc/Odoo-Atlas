import { Component, onMounted, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_service";
import {
    FIELD_TEMPLATES,
    FIELD_TYPES,
    RELATIONAL_TYPES,
    WIDGET_SUGGESTIONS,
    iconForType,
    toSlug,
} from "./studio_fields";
import { beginPointerDrag } from "./studio_dnd";
import { StudioCanvas } from "./studio_preview";

export class StudioEditor extends Component {
    static template = "atlas_odoo_studio.StudioEditor";
    static props = { ...standardActionServiceProps };
    static components = { StudioCanvas };

    setup() {
        this.studio = useService("studio");
        this.state = useState(this.studio.state);
        this.ui = useState({ panel: "properties" });
        // La carga inicial puede tardar en modelos con muchas vistas. No la
        // bloqueamos en onWillStart para que Odoo no la aborte a los 3 s en
        // modo de desarrollo; el editor muestra su estado de carga mientras
        // llega la respuesta.
        onMounted(() => {
            this.studio.open(this.props.action?.params || {}).catch((error) => {
                this.state.error = error?.message || String(error);
            });
        });
    }

    get models() {
        return this.state.bootstrap?.models || [];
    }

    get viewTypes() {
        return this.state.bootstrap?.view_types || [];
    }

    get fieldTypes() {
        return FIELD_TYPES;
    }

    get fieldTemplates() {
        return FIELD_TEMPLATES;
    }

    get isRelational() {
        return RELATIONAL_TYPES.has(this.state.newField.ttype);
    }

    get isOne2Many() {
        return this.state.newField.ttype === "one2many";
    }

    get isSelection() {
        return this.state.newField.ttype === "selection";
    }

    get canUndo() {
        return this.state.history.length > 0;
    }

    get canRedo() {
        return this.state.future.length > 0;
    }

    get filteredFields() {
        const term = this.state.fieldSearch.trim().toLowerCase();
        const unusedOnly = this.state.fieldFilter === "unused";
        return this.state.fields.filter((field) => {
            if (unusedOnly && this.isFieldUsed(field)) {
                return false;
            }
            if (!term) {
                return true;
            }
            return (
                field.name.toLowerCase().includes(term) ||
                String(field.string || "").toLowerCase().includes(term)
            );
        });
    }

    get usedFieldCount() {
        return this.state.fields.filter((field) => this.isFieldUsed(field)).length;
    }

    get unusedFieldCount() {
        return this.state.fields.length - this.usedFieldCount;
    }

    isFieldUsed(field) {
        return this.state.usedFields.includes(field.name);
    }

    fieldIcon(field) {
        return iconForType(field.ttype);
    }

    fieldClass(field) {
        const classes = ["o_atlas_field"];
        if (this.isFieldUsed(field)) {
            classes.push("o_atlas_field_is_used");
        }
        const drag = this.state.drag;
        if (drag && drag.kind === "palette" && drag.field && drag.field.name === field.name) {
            classes.push("o_atlas_field_dragging");
        }
        return classes.join(" ");
    }

    get canvasTitle() {
        const view = this.viewTypes.find((item) => item.value === this.state.viewType);
        return `${this.state.modelLabel || this.state.model} · ${view ? view.label : this.state.viewType}`;
    }

    get isPreviewMode() {
        return this.state.canvasMode === "preview";
    }

    get dragHint() {
        if (!this.state.drag) {
            return "";
        }
        if (this.state.drag.kind === "palette") {
            return "Suelta el campo donde quieras insertarlo";
        }
        if (this.state.drag.kind === "newField") {
            return "Suelta para crear el campo en esa posición";
        }
        return "Suelta para mover el campo";
    }

    get selectedNode() {
        return this.state.selectedNode;
    }

    get selectedIsField() {
        return this.state.selectedNode?.kind === "field";
    }

    get selectedHeaderButton() {
        const node = this.state.selectedNode;
        if (!node) {
            return null;
        }
        return (
            (this.state.headerButtons || []).find(
                (button) => button.path === node.path
            ) || null
        );
    }

    get selectedCanMove() {
        return Boolean(this.state.selectedNode && this.state.selectedNode.depth > 0);
    }

    get selectedFieldTtype() {
        return this.state.selectedNode?.field?.ttype || "";
    }

    get widgetSuggestions() {
        return ["", ...(WIDGET_SUGGESTIONS[this.selectedFieldTtype] || [])];
    }

    get operationCount() {
        return this.state.operations.length;
    }

    setPanel(panel) {
        this.ui.panel = panel;
    }

    clearError() {
        this.studio.state.error = "";
    }

    onModelChange(ev) {
        this.studio.load(ev.target.value, this.state.viewType, false);
    }

    onViewTypeChange(viewType) {
        if (viewType === this.state.viewType) {
            return;
        }
        this.studio.load(this.state.model, viewType, false);
    }

    onBaseViewChange(ev) {
        this.studio.load(this.state.model, this.state.viewType, Number(ev.target.value) || false);
    }

    onPaletteDragStart(ev, field) {
        this.studio.startPaletteDrag(ev, field);
    }

    onPaletteDragEnd() {
        this.studio.endDrag();
    }

    /**
     * Arrastre por puntero de un campo existente de la paleta.
     * @param {PointerEvent} ev
     * @param {object} field
     */
    onPalettePointerDown(ev, field) {
        if (ev.button !== 0) {
            return;
        }
        beginPointerDrag({
            event: ev,
            studio: this.studio,
            payload: { kind: "palette", field },
            sourceElement: ev.currentTarget,
            ghost: {
                label: field.string || field.name,
                meta: `${field.name} · ${field.ttype}`,
                icon: iconForType(field.ttype),
            },
        });
    }

    /**
     * Arrastre de una ficha de tipo: al soltarla se abre el diálogo de
     * creación ya apuntando a la posición exacta del lienzo.
     * @param {PointerEvent} ev
     * @param {object} template
     */
    onTemplatePointerDown(ev, template) {
        if (ev.button !== 0) {
            return;
        }
        beginPointerDrag({
            event: ev,
            studio: this.studio,
            payload: { kind: "newField", template },
            sourceElement: ev.currentTarget,
            ghost: {
                label: `Nuevo ${template.label}`,
                meta: template.ttype,
                icon: template.icon,
                tone: "new",
            },
        });
    }

    onTemplateClick(template) {
        if (this.studio.dragRecentlyEnded?.()) {
            return;
        }
        this.studio.openNewFieldDialog(template, null);
    }

    /**
     * Clic en un campo de la paleta. Se ignora si acaba de terminar un
     * arrastre, porque el navegador emite un `click` tardío sobre el origen.
     * @param {object} field
     */
    onPaletteFieldClick(field) {
        if (this.studio.dragRecentlyEnded?.()) {
            return;
        }
        this.studio.addField(field.name);
    }

    toggleFieldTemplates() {
        this.state.showFieldTemplates = !this.state.showFieldTemplates;
    }

    setFieldFilter(filter) {
        this.state.fieldFilter = filter === "unused" ? "unused" : "all";
    }

    setCanvasMode(mode) {
        this.studio.setCanvasMode(mode);
    }

    suggestFieldName() {
        const slug = toSlug(this.state.newField.label) || "campo";
        this.state.newField.name = `x_sr_${slug}`;
    }

    suggestModelName() {
        const slug = toSlug(this.state.newModel.label) || "app";
        this.state.newModel.name = `x_sr_${slug}`;
    }

    operationDetails(operation) {
        if (operation.node_xml) {
            return operation.node_xml;
        }
        const entries = Object.entries(operation.attributes || {});
        return entries.map(([key, value]) => `${key}="${value}"`).join(" ");
    }

    save() {
        this.studio.save();
    }

    refresh() {
        this.studio.refresh();
    }

    close() {
        this.studio.close();
    }
}

registry.category("actions").add("atlas_odoo_studio.editor", StudioEditor);
