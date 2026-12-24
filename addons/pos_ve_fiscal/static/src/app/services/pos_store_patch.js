import { PosStore } from "@point_of_sale/app/services/pos_store";
import { patch } from "@web/core/utils/patch";

patch(PosStore.prototype, {
    async printReceipt() {
        const order = arguments[0]?.order ?? this.getOrder();
        if (order?.veFiscalOutput) {
            // The order has its own fiscal/thermal job. Do not send a second,
            // ordinary POS receipt to another printer.
            return { successful: true, ve_fiscal_output: true };
        }
        return super.printReceipt(...arguments);
    },
});

