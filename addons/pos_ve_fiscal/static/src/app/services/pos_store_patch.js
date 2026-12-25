import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { PosStore } from "@point_of_sale/app/services/pos_store";
import { patch } from "@web/core/utils/patch";

import { renderThermalReceiptImage } from "../utils/thermal_receipt";

function reprintRequestKey() {
    if (globalThis.crypto?.randomUUID) {
        return globalThis.crypto.randomUUID();
    }
    return `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

patch(PosStore.prototype, {
    async printReceipt() {
        const order = arguments[0]?.order ?? this.getOrder();
        const emitted = ["accepted", "confirmed"].includes(order?.veFiscalStatus);
        if (order?.veFiscalOutput === "thermal") {
            if (emitted) {
                if (this._veReprintInProgress) {
                    return { successful: false, pending: true };
                }
                this._veReprintInProgress = true;
                try {
                    return await this.reprintThermalReceipt(order);
                } finally {
                    this._veReprintInProgress = false;
                }
            }
            // Initial autoPrint during validation: the thermal job is emitted
            // separately by action_emit_selected_document.
            return { successful: true, ve_fiscal_output: true };
        }
        if (order?.veFiscalOutput === "fiscal") {
            if (emitted) {
                this.env?.services?.dialog?.add(AlertDialog, {
                    title: _t("Factura fiscal ya emitida"),
                    body: _t(
                        "La factura fiscal no se reimprime desde este botón. Solo se puede reimprimir el ticket térmico."
                    ),
                });
            }
            return { successful: true, ve_fiscal_output: true };
        }
        return super.printReceipt(...arguments);
    },

    async reprintThermalReceipt(order) {
        const dialog = this.env?.services?.dialog;
        try {
            const image = await renderThermalReceiptImage(this, order);
            const result = await this.data.call(
                "pos.order",
                "action_reprint_thermal_receipt",
                [[order.id], image || false, reprintRequestKey()]
            );
            if (result?.state === "accepted" || result?.state === "confirmed") {
                this.env?.services?.notification?.add(
                    _t("Ticket térmico reenviado a la impresora."),
                    { type: "success" }
                );
                return { successful: true, ...result };
            }
            dialog?.add(AlertDialog, {
                title: _t("Reimpresión del ticket"),
                body:
                    result?.error ||
                    result?.message ||
                    _t("No se pudo reimprimir el ticket térmico."),
            });
            return { successful: false, ...result };
        } catch (error) {
            dialog?.add(AlertDialog, {
                title: _t("No se pudo reimprimir el ticket"),
                body:
                    error?.data?.message ||
                    error?.message ||
                    _t("Revise el puente y la impresora térmica."),
            });
            return { successful: false };
        }
    },
});
