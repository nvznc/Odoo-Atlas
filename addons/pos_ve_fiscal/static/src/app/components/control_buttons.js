import { _t } from "@web/core/l10n/translation";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { ControlButtons } from "@point_of_sale/app/screens/product_screen/control_buttons/control_buttons";
import { ask } from "@point_of_sale/app/utils/make_awaitable_dialog";
import { patch } from "@web/core/utils/patch";

function requestKey() {
    if (globalThis.crypto?.randomUUID) {
        return globalThis.crypto.randomUUID();
    }
    return `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

patch(ControlButtons.prototype, {
    async requestVeFiscalReport(reportType) {
        this.props.close?.();
        if (!this.pos.config.ve_fiscal_ready) {
            this.dialog.add(AlertDialog, {
                title: _t("Impresora fiscal no disponible"),
                body: _t("Configure y verifique la impresora fiscal de esta caja."),
            });
            return;
        }
        if (reportType === "z") {
            const confirmed = await ask(this.dialog, {
                title: _t("Confirmar Reporte Z"),
                body: _t(
                    "El Reporte Z cierra la jornada fiscal y reinicia los acumuladores. Esta acción no se puede deshacer. ¿Desea continuar?"
                ),
                confirmLabel: _t("Emitir Reporte Z"),
                cancelLabel: _t("Cancelar"),
            });
            if (!confirmed) {
                return;
            }
        }
        try {
            const result = await this.pos.data.call(
                "pos.config",
                "action_pos_fiscal_report",
                [[this.pos.config.id], reportType, requestKey()]
            );
            this.dialog.add(AlertDialog, {
                title:
                    result?.state === "confirmed"
                        ? _t("Reporte confirmado")
                        : result?.simulation
                          ? _t("Modo simulación")
                          : _t("Resultado del reporte"),
                body:
                    result?.error ||
                    result?.message ||
                    (result?.simulation
                        ? _t("No se imprimió ningún reporte.")
                        : _t("Estado: %s", result?.state || "desconocido")),
            });
        } catch (error) {
            this.dialog.add(AlertDialog, {
                title: _t("No se pudo ejecutar el reporte"),
                body:
                    error?.data?.message ||
                    error?.message ||
                    _t("Revise el estado de la impresora antes de intentar de nuevo."),
            });
        }
    },
});

