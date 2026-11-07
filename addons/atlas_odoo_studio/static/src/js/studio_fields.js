/**
 * Metadatos compartidos por la paleta, el diálogo de creación y el servicio.
 *
 * Mantener aquí la lista de tipos evita que la paleta, el formulario y la
 * validación del cliente se desincronicen cuando se añade un tipo nuevo.
 */

export const FIELD_TYPES = Object.freeze([
    { value: "char", label: "Texto" },
    { value: "text", label: "Texto largo" },
    { value: "html", label: "HTML" },
    { value: "integer", label: "Entero" },
    { value: "float", label: "Decimal" },
    { value: "monetary", label: "Monetario" },
    { value: "boolean", label: "Booleano" },
    { value: "date", label: "Fecha" },
    { value: "datetime", label: "Fecha y hora" },
    { value: "selection", label: "Selección" },
    { value: "many2one", label: "Many2one" },
    { value: "one2many", label: "One2many" },
    { value: "many2many", label: "Many2many" },
    { value: "binary", label: "Binario" },
]);

export const RELATIONAL_TYPES = new Set(["many2one", "one2many", "many2many"]);

/** Fichas de la paleta "Nuevos campos". */
export const FIELD_TEMPLATES = Object.freeze([
    { ttype: "char", label: "Texto", icon: "fa-font" },
    { ttype: "text", label: "Texto largo", icon: "fa-align-left" },
    { ttype: "integer", label: "Entero", icon: "fa-hashtag" },
    { ttype: "float", label: "Decimal", icon: "fa-calculator" },
    { ttype: "monetary", label: "Importe", icon: "fa-money" },
    { ttype: "boolean", label: "Casilla", icon: "fa-check-square-o" },
    { ttype: "date", label: "Fecha", icon: "fa-calendar" },
    { ttype: "datetime", label: "Fecha y hora", icon: "fa-clock-o" },
    { ttype: "selection", label: "Selección", icon: "fa-list-ul" },
    { ttype: "many2one", label: "Relación", icon: "fa-link" },
    { ttype: "one2many", label: "Líneas", icon: "fa-table" },
    { ttype: "many2many", label: "Etiquetas", icon: "fa-tags" },
    { ttype: "binary", label: "Archivo", icon: "fa-paperclip" },
    { ttype: "html", label: "HTML", icon: "fa-code" },
]);

/** Widgets sugeridos según el tipo del campo seleccionado. */
export const WIDGET_SUGGESTIONS = Object.freeze({
    char: ["email", "phone", "url", "domain", "text"],
    text: ["text", "html"],
    html: ["html"],
    boolean: ["boolean_toggle"],
    integer: ["integer", "progressbar", "badge"],
    float: ["float", "monetary", "percentpie", "progressbar"],
    monetary: ["monetary"],
    selection: ["selection", "radio", "badge", "priority"],
    many2one: ["many2one", "radio", "many2one_avatar", "many2one_avatar_user"],
    many2many: ["many2many_tags", "many2many_checkboxes"],
    one2many: ["one2many"],
    date: ["date"],
    datetime: ["datetime"],
    binary: ["binary", "image", "pdf_viewer"],
    reference: ["reference"],
});

const TYPE_ICONS = Object.freeze({
    char: "fa-font",
    text: "fa-align-left",
    html: "fa-code",
    integer: "fa-hashtag",
    float: "fa-calculator",
    monetary: "fa-money",
    boolean: "fa-check-square-o",
    date: "fa-calendar",
    datetime: "fa-clock-o",
    selection: "fa-list-ul",
    many2one: "fa-link",
    one2many: "fa-table",
    many2many: "fa-tags",
    binary: "fa-paperclip",
    reference: "fa-bookmark-o",
});

export function iconForType(ttype) {
    return TYPE_ICONS[ttype] || "fa-cube";
}

export function typeLabel(ttype) {
    const found = FIELD_TYPES.find((item) => item.value === ttype);
    return found ? found.label : ttype;
}

export function toSlug(value) {
    return String(value || "")
        .normalize("NFD")
        .replace(/[\u0300-\u036f]/g, "")
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "_")
        .replace(/^_+|_+$/g, "");
}

/**
 * Nombre técnico libre para un campo manual.
 * @param {string} label
 * @param {Iterable<string>} taken
 * @returns {string}
 */
export function uniqueTechnicalName(label, taken) {
    const names = new Set(taken || []);
    const slug = (toSlug(label) || "campo").slice(0, 52);
    const base = `x_sr_${slug}`;
    let candidate = base;
    let suffix = 2;
    while (names.has(candidate)) {
        candidate = `${base}_${suffix++}`;
    }
    return candidate;
}

/**
 * Convierte el textarea de opciones en la lista que espera el backend.
 * @param {string} text
 * @returns {{value: string, label: string}[]}
 */
export function parseSelectionText(text) {
    return String(text || "")
        .split(/\r?\n/)
        .map((line) => line.trim())
        .filter(Boolean)
        .map((line) => {
            const [value, ...rest] = line.split("|");
            const label = rest.join("|").trim() || value.trim();
            return { value: value.trim(), label };
        })
        .filter((item) => item.value);
}

/**
 * Diccionario de campo que espera el renderer real de Odoo.
 * @param {object} field
 * @returns {object}
 */
export function fieldMetadata(field) {
    return {
        type: field.ttype,
        string: field.string || field.name,
        relation: field.relation || false,
        required: Boolean(field.required),
        readonly: Boolean(field.readonly),
        store: field.store !== false,
        selection: field.selection || [],
    };
}
