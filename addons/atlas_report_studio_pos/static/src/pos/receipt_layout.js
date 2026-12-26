export const RECEIPT_CACHE_PREFIX = "atlas_report_studio.receipt.";

export const RECEIPT_FONT_STACKS = Object.freeze({
    sans: "'Helvetica Neue', Helvetica, Arial, sans-serif",
    serif: "Georgia, 'Times New Roman', serif",
    mono: "'Courier New', Courier, monospace",
});

export const DEFAULT_RECEIPT_LAYOUT = Object.freeze({
    enabled: false,
    header_enabled: false,
    title_text: "",
    subtitle_text: "",
    footer_enabled: false,
    footer_text: "",
    show_powered_by: true,
    accent_color: "#0f766e",
    text_color: "#111827",
    font_family: "sans",
    font_stack: RECEIPT_FONT_STACKS.sans,
    font_size: 10,
});

export const RECEIPT_OBJECT_DEFAULTS = Object.freeze({
    receipt: { text: "Recibo" },
    date: { text: "Fecha" },
    cashier: { text: "Atendido por" },
    pos_config: { text: "Punto de venta" },
    product: { text: "Producto" },
    amount: { text: "Importe" },
    subtotal: { text: "Subtotal" },
    tax: { text: "IVA 16%" },
    total: { text: "Total" },
    change: { text: "Cambio" },
});

const HEX_COLOR_RE = /^#[0-9a-f]{6}$/i;

function safeColor(value, fallback) {
    return typeof value === "string" && HEX_COLOR_RE.test(value)
        ? value.toLowerCase()
        : fallback;
}

function safeFontFamily(value) {
    return Object.prototype.hasOwnProperty.call(RECEIPT_FONT_STACKS, value) ? value : "sans";
}

function safeFontSize(value) {
    return Number.isInteger(value) && value >= 8 && value <= 16
        ? value
        : DEFAULT_RECEIPT_LAYOUT.font_size;
}

function safeText(value) {
    return typeof value === "string" ? value : "";
}

function safeOffset(value) {
    return Number.isInteger(value) && value >= -120 && value <= 120 ? value : 0;
}

function objectStyle(obj) {
    if (!obj.visible) {
        return "display: none;";
    }
    return `display: inline-block; transform: translate(${obj.offset_x}px, ${obj.offset_y}px);`;
}

/**
 * Normaliza las etiquetas visuales del ticket para layouts antiguos o parciales.
 *
 * @param {Object|null} rawObjects
 * @returns {Object}
 */
export function normalizeReceiptObjects(rawObjects) {
    const source = rawObjects && typeof rawObjects === "object" ? rawObjects : {};
    const objects = {};
    for (const [key, defaults] of Object.entries(RECEIPT_OBJECT_DEFAULTS)) {
        const entry = source[key] && typeof source[key] === "object" ? source[key] : {};
        const obj = {
            text: typeof entry.text === "string" ? entry.text.slice(0, 80) : defaults.text,
            visible: entry.visible !== false,
            offset_x: safeOffset(entry.offset_x),
            offset_y: safeOffset(entry.offset_y),
        };
        objects[key] = { ...obj, style: objectStyle(obj) };
    }
    return objects;
}

/**
 * Normaliza un layout POS, completando valores por defecto para layouts
 * antiguos guardados en localStorage o respuestas parciales.
 *
 * @param {Object|null} layout
 * @returns {Object|null}
 */
export function normalizeReceiptLayout(layout) {
    if (!layout || layout.enabled !== true) {
        return null;
    }
    const fontFamily = safeFontFamily(layout.font_family);
    return {
        ...DEFAULT_RECEIPT_LAYOUT,
        ...layout,
        enabled: true,
        header_enabled: Boolean(layout.header_enabled),
        title_text: safeText(layout.title_text),
        subtitle_text: safeText(layout.subtitle_text),
        footer_enabled: Boolean(layout.footer_enabled),
        footer_text: safeText(layout.footer_text),
        show_powered_by: layout.show_powered_by !== false,
        accent_color: safeColor(
            layout.accent_color,
            DEFAULT_RECEIPT_LAYOUT.accent_color
        ),
        text_color: safeColor(layout.text_color, DEFAULT_RECEIPT_LAYOUT.text_color),
        font_family: fontFamily,
        font_stack: RECEIPT_FONT_STACKS[fontFamily],
        font_size: safeFontSize(layout.font_size),
        objects: normalizeReceiptObjects(layout.objects),
    };
}

/**
 * Resuelve el layout que se aplica al recibo OWL. El documento fiscal TFHKA
 * queda fuera del editor; el ticket térmico no fiscal sí puede personalizarse.
 *
 * @param {Object|null} order
 * @param {Object|null} layout
 * @returns {Object|null}
 */
export function resolveReceiptLayout(order, layout) {
    if (order?.veFiscalOutput === "fiscal") {
        return null;
    }
    return normalizeReceiptLayout(layout);
}
