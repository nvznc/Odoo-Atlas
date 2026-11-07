import { Component, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import {
    BUTTON_ASPECTS,
    BUTTON_ICONS,
    aspectLabel,
    isRelationalField,
    relationalTypeLabel,
} from "./studio_buttons";

function errorMessage(error) {
    return error?.data?.message || error?.message || String(error);
}

const TYPE_ORDER = ["many2one", "one2many", "many2many"];

/**
 * Diálogo para añadir un botón a la cabecera del formulario.
 *
 * Reproduce el flujo de Odoo Studio: etiqueta, icono con buscador y campo
 * relacional. Además permite escoger el aspecto visual del botón.
 */
export class HeaderButtonDialog extends Component {
    static template = "atlas_odoo_studio.HeaderButtonDialog";
    static components = { Dialog };
    static props = {
        studio: Object,
        close: Function,
    };

    setup() {
        this.state = useState({
            label: "",
            icon: "fa-rocket",
            iconSearch: "",
            fieldName: "",
            fieldSearch: "",
            aspect: "default",
            busy: false,
            error: "",
        });
    }

    get modelLabel() {
        const state = this.props.studio.state;
        return state.modelLabel || state.model || "";
    }

    get icons() {
        const term = this.state.iconSearch.trim().toLowerCase();
        if (!term) {
            return BUTTON_ICONS;
        }
        return BUTTON_ICONS.filter(
            (item) =>
                item.label.toLowerCase().includes(term) ||
                item.icon.toLowerCase().includes(term)
        );
    }

    get aspects() {
        return BUTTON_ASPECTS;
    }

    get relationalFields() {
        const term = this.state.fieldSearch.trim().toLowerCase();
        return (this.props.studio.state.fields || [])
            .filter(isRelationalField)
            .filter((field) => {
                if (!term) {
                    return true;
                }
                return (
                    String(field.string || "").toLowerCase().includes(term) ||
                    field.name.toLowerCase().includes(term) ||
                    String(field.relation || "").toLowerCase().includes(term)
                );
            })
            .sort((a, b) => String(a.string || a.name).localeCompare(String(b.string || b.name)));
    }

    get fieldGroups() {
        const groups = [];
        for (const ttype of TYPE_ORDER) {
            const fields = this.relationalFields.filter((field) => field.ttype === ttype);
            if (fields.length) {
                groups.push({
                    key: ttype,
                    label: relationalTypeLabel(ttype),
                    fields,
                });
            }
        }
        return groups;
    }

    get selectedField() {
        return (
            (this.props.studio.state.fields || []).find(
                (field) => field.name === this.state.fieldName
            ) || null
        );
    }

    get previewIcon() {
        return this.state.icon || "fa-cube";
    }

    get previewValue() {
        const field = this.selectedField;
        if (!field) {
            return "—";
        }
        return field.ttype === "many2one" ? "—" : "0";
    }

    get previewLabel() {
        return (
            this.state.label.trim() ||
            this.selectedField?.string ||
            "Etiqueta del botón"
        );
    }

    get previewAspectLabel() {
        return aspectLabel(this.state.aspect);
    }

    get confirmDisabled() {
        return this.state.busy || !this.state.label.trim() || !this.state.fieldName;
    }

    selectIcon(icon) {
        this.state.icon = icon;
    }

    async confirm() {
        if (this.state.busy) {
            return;
        }
        const label = this.state.label.trim();
        if (!label) {
            this.state.error = "La etiqueta del botón es obligatoria.";
            return;
        }
        if (!this.state.fieldName) {
            this.state.error = "Selecciona un campo relacional.";
            return;
        }
        this.state.error = "";
        this.state.busy = true;
        try {
            await this.props.studio.createHeaderButton({
                label,
                icon: this.state.icon,
                fieldName: this.state.fieldName,
                aspect: this.state.aspect,
            });
            this.props.close();
        } catch (error) {
            this.state.error = errorMessage(error);
        } finally {
            this.state.busy = false;
        }
    }
}
