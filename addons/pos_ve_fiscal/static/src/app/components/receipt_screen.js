import { _t } from "@web/core/l10n/translation";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { ReceiptScreen } from "@point_of_sale/app/screens/receipt_screen/receipt_screen";
import { patch } from "@web/core/utils/patch";

patch(ReceiptScreen.prototype, {
    setup() {
        super.setup(...arguments);
        this.reconcileFiscalOutput = async () => {
            if (!this.currentOrder.isSynced || !this.currentOrder.id) {
                this.dialog.add(AlertDialog, {
                    title: _t("Orden pendiente de sincronización"),
                    body: _t(
                        "Sincronice la orden con Odoo antes de reconciliar el trabajo de impresión."
                    ),
                });
                return;
            }
            try {
                const result = await this.pos.data.call(
                    "pos.order",
                    "action_reconcile_fiscal_output",
                    [[this.currentOrder.id]]
                );
                this.currentOrder.setVeFiscalResult(result);
                if (result?.state === "unknown") {
                    this.dialog.add(AlertDialog, {
                        title: _t("Resultado aún desconocido"),
                        body:
                            result.error ||
                            _t(
                                "No se reenviaron comandos. Revise la impresora y continúe la conciliación manual."
                            ),
                    });
                }
            } catch (error) {
                this.dialog.add(AlertDialog, {
                    title: _t("Error de conciliación"),
                    body:
                        error?.data?.message ||
                        error?.message ||
                        _t("No se pudo consultar el trabajo."),
                });
            }
        };
        this.retryFiscalOutput = async () => {
            try {
                const result = await this.pos.data.call(
                    "pos.order",
                    "action_emit_selected_document",
                    [[this.currentOrder.id]]
                );
                this.currentOrder.setVeFiscalResult(result);
            } catch (error) {
                this.dialog.add(AlertDialog, {
                    title: _t("No se pudo reintentar"),
                    body:
                        error?.data?.message ||
                        error?.message ||
                        _t("El trabajo no está marcado como seguro para reintentar."),
                });
            }
        };
    },
});

