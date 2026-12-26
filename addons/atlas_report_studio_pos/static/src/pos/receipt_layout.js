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
