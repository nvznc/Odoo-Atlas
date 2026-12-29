import { patch } from "@web/core/utils/patch";
import { Navbar } from "@point_of_sale/app/components/navbar/navbar";
import { PriceQueryPopup } from "@product_catalog_ux/app/components/popups/price_query_popup/price_query_popup";

patch(Navbar.prototype, {
    openPriceQuery() {
        this.dialog.add(PriceQueryPopup, {});
    },
});
