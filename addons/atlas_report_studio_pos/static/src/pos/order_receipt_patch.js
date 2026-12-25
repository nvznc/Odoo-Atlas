import { OrderReceipt } from "@point_of_sale/app/screens/receipt_screen/receipt/order_receipt";
import { patch } from "@web/core/utils/patch";

const CACHE_PREFIX = "atlas_report_studio.receipt.";

function cachedLayout(configId) {
    if (!configId) {
        return null;
    }
    try {
        const raw = globalThis.localStorage?.getItem(`${CACHE_PREFIX}${configId}`);
        return raw ? JSON.parse(raw) : null;
    } catch {
        return null;
    }
}

patch(OrderReceipt.prototype, {
    /**
     * Layout POS activo en el almacén, en la configuración del pedido o en la
     * caché local para conservar el formato cuando el POS inicia sin conexión.
     *
     * @returns {Object|null}
     */
    get atlasReceiptLayout() {
        const layout =
            this.env?.services?.pos?.atlasReceiptLayout ||
            this.order?.config?.atlasReceiptLayout ||
            cachedLayout(this.order?.config?.id) ||
            null;
        return layout && layout.enabled ? layout : null;
    },
});
