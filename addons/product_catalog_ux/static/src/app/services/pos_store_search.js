import { patch } from "@web/core/utils/patch";
import { PosStore } from "@point_of_sale/app/services/pos_store";
import { matchProductsBySearchTokens } from "@product_catalog_ux/app/utils/product_search";

patch(PosStore.prototype, {
    /**
     * Busqueda flexible del POS: todas las palabras de la consulta deben estar
     * en el producto, en cualquier orden (por ejemplo "shell 10w40" encuentra
     * "ACEITE SHELL HX7 10W40 SINTETICO 1L").
     */
    getProductsBySearchWord(searchWord, products) {
        return matchProductsBySearchTokens(searchWord, products);
    },
});
