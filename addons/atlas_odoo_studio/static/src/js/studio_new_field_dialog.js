import { Component, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import {
    FIELD_TYPES,
    RELATIONAL_TYPES,
    iconForType,
    parseSelectionText,
    typeLabel,
    uniqueTechnicalName,
} from "./studio_fields";

const DEFAULT_SELECTION = "draft|Borrador\nconfirmed|Confirmado\ndone|Hecho";
const NAME_RE = /^x_[a-z][a-z0-9_]{0,60}$/;

function errorMessage(error) {
    return error?.data?.message || error?.message || String(error);
}

/**
 * Diálogo de creación de un campo.
 *
 * Se abre al soltar una ficha de tipo en el lienzo (con `drop` indicando el
 * destino exacto) o al pulsar la ficha / el botón «Campo».
 */
export class NewFieldDialog extends Component {
    static template = "atlas_odoo_studio.NewFieldDialog";
    static components = { Dialog };
    static props = {
        studio: Object,
        ttype: { type: String, optional: true },
        drop: { type: Object, optional: true },
        close: Function,
    };
    static defaultProps = {
        ttype: "char",
    };

    setup() {
        const ttype = FIELD_TYPES.some((item) => item.value === this.props.ttype)
            ? this.props.ttype
            : "char";
        this.state = useState({
            label: "",
            name: uniqueTechnicalName("", this.takenNames),
            ttype,
            relation: "",
            relationField: "",
            selectionText: ttype === "selection" ? DEFAULT_SELECTION : "",
            required: false,
            readonly: false,
            help: "",
            busy: false,
            error: "",
        });
        this.nameTouched = false;
    }

    get takenNames() {
        return (this.props.studio.state.fields || []).map((field) => field.name);
    }

    get fieldTypes() {
        return FIELD_TYPES;
    }

    get models() {
        return this.props.studio.state.bootstrap?.models || [];
    }

    get isRelational() {
        return RELATIONAL_TYPES.has(this.state.ttype);
    }

    get isOne2Many() {
        return this.state.ttype === "one2many";
    }

    get isSelection() {
        return this.state.ttype === "selection";
    }

    get modelLabel() {
        const state = this.props.studio.state;
        return state.modelLabel || state.model || "";
    }

    get title() {
        return `Nuevo campo · ${typeLabel(this.state.ttype)}`;
    }

    get templateIcon() {
        return iconForType(this.state.ttype);
    }

    get confirmLabel() {
        return this.props.drop ? "Crear e insertar" : "Crear campo";
    }

    get destinationLabel() {
        if (this.props.drop) {
            return "Se insertará exactamente donde lo has soltado.";
        }
        return "Se insertará junto al elemento seleccionado.";
    }

    onLabelInput(event) {
        this.state.label = event.target.value;
        if (!this.nameTouched) {
            this.state.name = uniqueTechnicalName(this.state.label, this.takenNames);
        }
    }

    onNameInput(event) {
        this.nameTouched = true;
        this.state.name = event.target.value;
    }

    regenerateName() {
        this.nameTouched = false;
        this.state.name = uniqueTechnicalName(this.state.label, this.takenNames);
    }

    onTypeChange(event) {
        this.state.ttype = event.target.value;
        if (this.state.ttype === "selection" && !this.state.selectionText.trim()) {
            this.state.selectionText = DEFAULT_SELECTION;
        }
    }

    validate() {
        const state = this.state;
        const label = state.label.trim();
        const name = state.name.trim();
        if (!label) {
            return "La etiqueta del campo es obligatoria.";
        }
        if (!NAME_RE.test(name)) {
            return "El nombre técnico debe empezar por x_, usar minúsculas, números y guiones bajos.";
        }
        if (RELATIONAL_TYPES.has(state.ttype) && !state.relation) {
            return "Selecciona el modelo relacionado.";
        }
        if (state.ttype === "one2many" && !state.relationField.trim()) {
            return "Un one2many necesita el nombre del campo many2one inverso.";
        }
        if (state.ttype === "selection" && !parseSelectionText(state.selectionText).length) {
            return "Añade al menos una opción con formato valor|etiqueta.";
        }
        if (this.takenNames.includes(name)) {
            return `El campo ${name} ya existe en este modelo.`;
        }
        return "";
    }

    async confirm() {
        if (this.state.busy) {
            return;
        }
        const error = this.validate();
        if (error) {
            this.state.error = error;
            return;
        }
        this.state.error = "";
        this.state.busy = true;
        const payload = {
            label: this.state.label.trim(),
            name: this.state.name.trim(),
            ttype: this.state.ttype,
            relation: this.state.relation,
            relationField: this.state.relationField.trim(),
            selection: parseSelectionText(this.state.selectionText),
            required: this.state.required,
            readonly: this.state.readonly,
            help: this.state.help.trim(),
        };
        try {
            await this.props.studio.createFieldAt(payload, this.props.drop);
            this.props.close();
        } catch (error_) {
            this.state.error = errorMessage(error_);
        } finally {
            this.state.busy = false;
        }
    }
}
