import { _t } from "@web/core/l10n/translation";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { SelectionPopup } from "@point_of_sale/app/components/popups/selection_popup/selection_popup";
import { ask, makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";
import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";
import { patch } from "@web/core/utils/patch";

import { renderThermalReceiptImage } from "../utils/thermal_receipt";

patch(OrderPaymentValidation.prototype, {
    async askBeforeValidation() {
        const allowed = await super.askBeforeValidation(...arguments);
        if (allowed === false) {
            return false;
        }

        const config = this.pos.config;
        if (!config.ve_fiscal_enabled) {
            return allowed;
        }

        const options = [];
        if (config.ve_fiscal_ready) {
            options.push({
                id: "fiscal",
                label: _t("Factura fiscal TFHKA"),
                description: _t("Emite la factura fiscal en la impresora TFHKA."),
                isSelected: this.order.veFiscalOutput === "fiscal",
                item: "fiscal",
            });
        }
        if (config.ve_allow_thermal_ticket && config.ve_thermal_ready) {
            options.push({
                id: "thermal",
                label: _t("Ticket no fiscal (impresora térmica)"),
                description: _t("No sustituye la factura fiscal."),
                isSelected: this.order.veFiscalOutput === "thermal",
                item: "thermal",
            });
        }
        if (!options.length) {
            this.pos.dialog.add(AlertDialog, {
                title: _t("Impresión fiscal no configurada"),
                body: _t(
                    "Configure una impresora TFHKA y/o habilite el ticket Xprinter antes de validar."
                ),
            });
            return false;
        }

        const offeredOutputs = options.map((option) => option.item);
        let output = this.order.veFiscalOutput;
        if (!offeredOutputs.includes(output)) {
            output = await makeAwaitable(this.pos.dialog, SelectionPopup, {
                title: _t("Seleccione el documento de salida"),
                list: options,
            });
            if (!output) {
                return false;
            }
        }

        try {
            const bridgeMode = await this.pos.data.call(
                "pos.config",
                "action_get_ve_bridge_mode",
                [[config.id], output]
            );
            if (bridgeMode?.simulation_mode) {
                this.pos.dialog.add(AlertDialog, {
                    title: _t("Puente en modo simulación"),
                    body: _t(
                        "No se validó la orden con esta salida. El puente no emitirá una factura fiscal ni imprimirá un ticket."
                    ),
                });
                return false;
            }
            if (
                output === "fiscal" &&
                !bridgeMode?.allow_fiscal_operations
            ) {
                this.pos.dialog.add(AlertDialog, {
                    title: _t("Emisión fiscal deshabilitada en el puente"),
                    body: _t(
                        "El puente local todavía no está habilitado para operaciones fiscales. No se validó la orden."
                    ),
                });
                return false;
            }
            if (
                output === "thermal" &&
                !bridgeMode?.allow_thermal_printing
            ) {
                this.pos.dialog.add(AlertDialog, {
                    title: _t("Ticket Xprinter deshabilitado"),
                    body: _t(
                        "El puente local todavía no está habilitado para imprimir tickets. No se validó la orden."
                    ),
                });
                return false;
            }
            if (
                output === "fiscal" &&
                bridgeMode?.hardware_status &&
                (!bridgeMode.hardware_status.model_matches ||
                    !bridgeMode.hardware_status.country_matches)
            ) {
                this.pos.dialog.add(AlertDialog, {
                    title: _t("Perfil de impresora incorrecto"),
                    body:
                        bridgeMode.hardware_status.message ||
                        _t("El modelo/país no coincide; no se enviarán comandos fiscales."),
                });
                return false;
            }
            if (!bridgeMode?.ok) {
                const proceed = await ask(this.pos.dialog, {
                    title: _t("Impresora no está lista"),
                    body: _t(
                        "La impresora no confirmó estado fiscal disponible. Si continúa, la orden quedará pendiente para reconciliar. ¿Desea continuar?"
                    ),
                    confirmLabel: _t("Continuar pendiente"),
                    cancelLabel: _t("Volver"),
                });
                if (!proceed) {
                    return false;
                }
            }
        } catch (error) {
            const proceed = await ask(this.pos.dialog, {
                title: _t("Puente de impresión no disponible"),
                body: _t(
                    "Si continúa, la orden se guardará pero el documento quedará pendiente para reconciliar. ¿Desea continuar sin confirmación de impresora?"
                ),
                confirmLabel: _t("Continuar pendiente"),
                cancelLabel: _t("Volver"),
            });
            if (!proceed) {
                return false;
            }
        }

        if (!this.order.bcvRate || !this.order.bcvCurrency) {
            this.pos.dialog.add(AlertDialog, {
                title: _t("Tasa BCV no disponible"),
                body: _t(
                    "La orden no tiene una tasa BCV congelada. No se puede imprimir el total en Bs."
                ),
            });
            return false;
        }

        if (output === "fiscal") {
            if (this.order.isRefund) {
                this.pos.dialog.add(AlertDialog, {
                    title: _t("Devolución fiscal no incluida"),
                    body: _t(
                        "Esta entrega emite facturas de venta. Para devoluciones se requiere una nota de crédito fiscal, que no está incluida."
                    ),
                });
                return false;
            }
            const partner = this.order.getPartner();
            if (!partner?.vat || !(partner.name || partner.parent_name)) {
                this.pos.dialog.add(AlertDialog, {
                    title: _t("Datos fiscales del cliente requeridos"),
                    body: _t(
                        "Seleccione un cliente con RIF/CI y razón social para emitir la factura fiscal."
                    ),
                });
                return false;
            }
            const activePayments = this.order.payment_ids.filter((payment) => !payment.is_change);
            for (const payment of activePayments) {
                const method = payment.payment_method_id;
                const code = Number(method.ve_fiscal_payment_code || 0);
                if (!code) {
                    this.pos.dialog.add(AlertDialog, {
                        title: _t("Medio de pago sin código TFHKA"),
                        body: _t("Asigne un código de pago fiscal a %s.", method.name),
                    });
                    return false;
                }
                const currency =
                    payment.paymentCurrency || method.currency_id || this.order.currency;
                if (currency?.id === this.order.bcvCurrency?.id) {
                    if (code >= 20 || (config.ve_fiscal_model === "hka112" && code > 16)) {
                        this.pos.dialog.add(AlertDialog, {
                            title: _t("Código de pago no compatible"),
                            body: _t(
                                "El medio %s debe usar un código nacional 01–19 (01–16 en HKA-112).",
                                method.name
                            ),
                        });
                        return false;
                    }
                } else {
                    this.pos.dialog.add(AlertDialog, {
                        title: _t("IGTF pendiente de integración contable"),
                        body: _t(
                            "Por ahora no se permite emitir fiscalmente pagos USD/divisa porque Odoo aún no registra el IGTF. Elija ticket Xprinter no fiscal o cobre en Bs."
                        ),
                    });
                    return false;
                }
            }
        }

        // Persist a popup selection only after all checks pass. A choice made
        // directly on PaymentScreen is already stored on the order.
        this.order.setVeFiscalOutput(output);
        return true;
    },

    async afterOrderValidation() {
        const result = await super.afterOrderValidation(...arguments);
        const order = this.order;
        if (!order.veFiscalOutput) {
            return result;
        }
        if (!order.isSynced || !order.id) {
            order.setVeFiscalResult({
                state: "queued",
                error: _t(
                    "Orden pendiente de sincronización. No se envió ninguna instrucción fiscal."
                ),
            });
            return result;
        }

        try {
            const rpcArgs = [[order.id]];
            if (order.veFiscalOutput === "thermal") {
                const thermalImage = await renderThermalReceiptImage(this.pos, order);
                if (thermalImage) {
                    rpcArgs.push(thermalImage);
                }
            }
            const jobResult = await this.pos.data.call(
                "pos.order",
                "action_emit_selected_document",
                rpcArgs
            );
            order.setVeFiscalResult(jobResult);
            if (jobResult?.simulation) {
                this.pos.dialog.add(AlertDialog, {
                    title: _t("Modo simulación"),
                    body: _t(
                        "El puente está en simulación. No se emitió factura ni se imprimió ticket."
                    ),
                });
            } else if (jobResult?.state === "unknown" || jobResult?.state === "failed") {
                this.pos.dialog.add(AlertDialog, {
                    title: _t("Resultado de impresión pendiente"),
                    body:
                        jobResult.error ||
                        _t("Revise y reconcilie el trabajo antes de intentar otra emisión."),
                });
            }
        } catch (error) {
            const errorMessage =
                error?.data?.message ||
                error?.message ||
                _t("No se pudo confirmar la salida seleccionada.");
            order.setVeFiscalResult({
                state: "failed",
                error: errorMessage,
                safe_to_retry: false,
            });
            this.pos.dialog.add(AlertDialog, {
                title: _t("No se pudo confirmar la salida"),
                body:
                    errorMessage ||
                    _t(
                        "No reintente a ciegas. Consulte el estado del trabajo antes de emitir de nuevo."
                    ),
            });
        }
        return result;
    },
});

