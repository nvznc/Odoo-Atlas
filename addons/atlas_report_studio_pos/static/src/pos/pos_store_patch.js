import { PosStore } from "@point_of_sale/app/services/pos_store";
import { patch } from "@web/core/utils/patch";

import { RECEIPT_CACHE_PREFIX, normalizeReceiptLayout } from "./receipt_layout";

function cacheGet(configId) {
    try {
        const raw = globalThis.localStorage?.getItem(`${RECEIPT_CACHE_PREFIX}${configId}`);
        return raw ? JSON.parse(raw) : null;
    } catch {
        return null;
    }
}

function cacheSet(configId, layout) {
    try {
        globalThis.localStorage?.setItem(
            `${RECEIPT_CACHE_PREFIX}${configId}`,
            JSON.stringify(layout)
        );
    } catch {
        // El almacenamiento local puede estar deshabilitado; la vista previa sigue funcionando.
    }
}

patch(PosStore.prototype, {
    /**
     * Descarga el formato POS vigente después de cargar los datos del servidor.
     * Si la consulta falla, usa la última copia local para conservar el modo offline.
     *
     * @override
     * @returns {Promise<Object>} resultado original de la carga de datos
     */
    async afterProcessServerData() {
        const result = await super.afterProcessServerData(...arguments);
        await this.atlasLoadReceiptLayout();
        return result;
    },

    /**
     * Consulta el layout publicado al servidor y lo deja disponible para el recibo.
     *
     * @returns {Promise<void>}
     */
    async atlasLoadReceiptLayout() {
        const configId = this.config?.id;
        if (!configId) {
            return;
        }
        let layout = null;
        let fetched = false;
        try {
            layout = await this.data.call("pos.config", "get_atlas_receipt_layout", [[configId]]);
            fetched = true;
        } catch (error) {
            layout = cacheGet(configId);
            console.warn(
                "Atlas Formatos POS: no se pudo consultar el formato; se usa la caché local.",
                error
            );
        }
        const normalized = normalizeReceiptLayout(layout);
        if (fetched) {
            cacheSet(configId, normalized || { enabled: false });
        }
        this.atlasReceiptLayout = normalized;
        if (this.config) {
            this.config.atlasReceiptLayout = normalized;
        }
    },
});
