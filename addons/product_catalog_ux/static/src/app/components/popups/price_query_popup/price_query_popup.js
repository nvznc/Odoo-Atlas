import { Component, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { useAutofocus, useService } from "@web/core/utils/hooks";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { OptionalProductPopup } from "@point_of_sale/app/components/popups/optional_products_popup/optional_products_popup";
import "@product_catalog_ux/app/services/pos_store_search";
import {
    PRICE_QUERY_MAX_RESULTS,
    getPriceQueryDetails,
    searchPriceQueryProducts,
} from "@product_catalog_ux/app/utils/price_query";

export class PriceQueryPopup extends Component {
    static template = "product_catalog_ux.PriceQueryPopup";
    static components = { Dialog };
    static props = {
        close: Function,
    };

    setup() {
        this.pos = usePos();
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.state = useState({ searchWord: "" });
        useAutofocus();
        this.priceCache = new Map();
        this.cachedQuery = null;
        this.cachedResult = { products: [], total: 0, truncated: false };
    }

    get maxResults() {
        return PRICE_QUERY_MAX_RESULTS;
    }

    get searchWord() {
        return this.state.searchWord.trim();
    }

    get hasSearch() {
        return Boolean(this.searchWord);
    }

    get result() {
        const query = this.searchWord;
        if (this.cachedQuery !== query) {
            this.cachedQuery = query;
            this.cachedResult = query
                ? searchPriceQueryProducts(this.pos, query, this.maxResults)
                : { products: [], total: 0, truncated: false };
        }
        return this.cachedResult;
    }

    onSearchInput(ev) {
        this.state.searchWord = ev.target.value;
    }

    getPriceDetails(product) {
        if (!this.priceCache.has(product.id)) {
            const order = this.pos.getOrder();
            this.priceCache.set(
                product.id,
                getPriceQueryDetails(product, {
                    pricelist: order?.pricelist_id || false,
                    fiscalPosition: order?.fiscal_position_id || false,
                })
            );
        }
        return this.priceCache.get(product.id);
    }

    formatPrice(product, field) {
        return this.pos.env.utils.formatCurrency(this.getPriceDetails(product)[field] || 0);
    }

    async addProduct(product) {
        try {
            const line = await this.pos.addLineToCurrentOrder({ product_tmpl_id: product }, {});
            if (!line) {
                return;
            }
            this.props.close();
            if (product.pos_optional_product_ids?.length) {
                this.dialog.add(OptionalProductPopup, { productTemplate: product });
            }
        } catch (error) {
            this.notification.add(
                error?.message || _t("No se pudo agregar el producto al pedido."),
                { type: "danger" }
            );
        }
    }
}
