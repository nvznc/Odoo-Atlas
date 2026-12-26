import { OrderReceipt } from "@point_of_sale/app/screens/receipt_screen/receipt/order_receipt";
import { patch } from "@web/core/utils/patch";

import { RECEIPT_CACHE_PREFIX, resolveReceiptLayout } from "./receipt_layout";

function cachedLayout(configId) {
    if (!configId) {
        return null;
    }
    try {
        const raw = globalThis.localStorage?.getItem(`${RECEIPT_CACHE_PREFIX}${configId}`);
        return raw ? JSON.parse(raw) : null;
    } catch {
        return null;
    }
}

patch(OrderReceipt.prototype, {
    /**
     * Layout POS activo en el almacén, en la configuración del pedido o en la
     * caché local para conservar el formato cuando el POS inicia sin conexión.
     * Los layouts antiguos se normalizan y el documento fiscal TFHKA queda
     * excluido del editor.
     *
     * @returns {Object|null}
     */
    get atlasReceiptLayout() {
        const layout =
            this.env?.services?.pos?.atlasReceiptLayout ||
            this.order?.config?.atlasReceiptLayout ||
            cachedLayout(this.order?.config?.id) ||
            null;
        return resolveReceiptLayout(this.order, layout);
    },

    get atlasReceiptStyle() {
        const layout = this.atlasReceiptLayout;
        if (!layout) {
            return "";
        }
        return (
            `border-top: 6px solid ${layout.accent_color};` +
            ` color: ${layout.text_color};` +
            ` font-family: ${layout.font_stack};` +
            ` font-size: ${layout.font_size}pt;`
        );
    },

    atlasObjectText(key, fallback) {
        const obj = this.atlasReceiptLayout?.objects?.[key];
        return obj && typeof obj.text === "string" ? obj.text : fallback;
    },

    atlasObjectStyle(key) {
        return this.atlasReceiptLayout?.objects?.[key]?.style || "";
    },
});
