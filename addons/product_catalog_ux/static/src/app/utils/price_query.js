/**
 * Utilidades de la "Consulta de precio" del POS.
 *
 * La consulta reutiliza la busqueda flexible del POS (todas las palabras de la
 * consulta deben estar en el producto, en cualquier orden) y las mismas reglas
 * de visibilidad que usa el catalogo (productos excluidos, activos y
 * disponibles en el POS).
 */

export const PRICE_QUERY_MAX_RESULTS = 50;

/**
 * Busca productos del POS para la consulta de precio.
 *
 * @param {object} pos instancia de PosStore
 * @param {string} searchWord texto escrito por el usuario
 * @param {number} [limit] maximo de resultados a devolver
 * @returns {{products: object[], total: number, truncated: boolean}}
 */
export function searchPriceQueryProducts(pos, searchWord, limit = PRICE_QUERY_MAX_RESULTS) {
    const word = (searchWord || "").trim();
    if (!word) {
        return { products: [], total: 0, truncated: false };
    }
    const allProducts = Array.from(pos.models["product.template"].toRaw().getIterator());
    const matchedProducts = pos.getProductsBySearchWord(word, allProducts);
    const availableProducts = pos.filterExcludedProducts(matchedProducts);
    return {
        products: availableProducts.slice(0, limit),
        total: availableProducts.length,
        truncated: availableProducts.length > limit,
    };
}

/**
 * Calcula el precio sin impuesto y con impuesto de un producto del POS usando
 * la lista de precios y la posicion fiscal del pedido actual (si existen).
 *
 * @param {object} product registro de product.template del POS
 * @param {{pricelist?: object|false, fiscalPosition?: object|false}} [options]
 * @returns {{
 *     taxDetails: object|null,
 *     priceWithoutTax: number,
 *     priceWithTax: number,
 *     taxes: object[],
 * }}
 */
export function getPriceQueryDetails(product, { pricelist = false, fiscalPosition = false } = {}) {
    const overridedValues = {};
    if (pricelist) {
        overridedValues.pricelist = pricelist;
    }
    if (fiscalPosition) {
        overridedValues.fiscalPosition = fiscalPosition;
    }
    const taxDetails =
        product.type === "combo" && product.getComboTaxDetails
            ? product.getComboTaxDetails({ overridedValues })
            : product.getTaxDetails({ overridedValues });
    return {
        taxDetails: taxDetails || null,
        priceWithoutTax: taxDetails?.total_excluded_currency ?? taxDetails?.total_excluded ?? 0,
        priceWithTax: taxDetails?.total_included_currency ?? taxDetails?.total_included ?? 0,
        taxes: taxDetails?.taxes_data || [],
    };
}
