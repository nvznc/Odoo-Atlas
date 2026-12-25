from decimal import Decimal, ROUND_HALF_UP
import uuid

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from ..services.tfhka import (
    FiscalPayloadError,
    build_invoice_commands,
    estimate_invoice_total,
)


class PosOrder(models.Model):
    _inherit = "pos.order"

    ve_fiscal_output = fields.Selection(
        [
            ("fiscal", "Factura fiscal TFHKA"),
            ("thermal", "Ticket no fiscal (impresora térmica)"),
        ],
        string="Salida fiscal POS",
        copy=False,
        readonly=True,
    )
    ve_fiscal_status = fields.Selection(
        [
            ("not_requested", "No solicitado"),
            ("queued", "Pendiente"),
            ("sending", "Enviando"),
            ("accepted", "Aceptado por el dispositivo"),
            ("confirmed", "Confirmado"),
            ("unknown", "Resultado desconocido"),
            ("failed", "Fallido"),
        ],
        string="Estado de impresión",
        default="not_requested",
        copy=False,
        readonly=True,
        index=True,
    )
    ve_fiscal_number = fields.Char(string="Número fiscal TFHKA", copy=False, readonly=True)
    ve_fiscal_serial = fields.Char(string="Serial TFHKA", copy=False, readonly=True)
    ve_fiscal_job_ids = fields.One2many(
        "pos.fiscal.job", "order_id", string="Trabajos fiscales/térmicos"
    )

    def write(self, vals):
        if "ve_fiscal_output" in vals:
            for order in self:
                new_output = vals["ve_fiscal_output"] or False
                if order.state != "draft" and new_output != order.ve_fiscal_output:
                    raise UserError(
                        _("No se puede cambiar el tipo de salida de una orden ya pagada.")
                    )
                if order.ve_fiscal_job_ids and new_output != order.ve_fiscal_output:
                    raise UserError(
                        _("La orden ya tiene un trabajo de impresión fiscal/térmico asociado.")
                    )
        return super().write(vals)

    # Do not override _load_pos_data_fields: in Odoo 19 pos.order returns an
    # empty field list, which means "read all fields". ve_fiscal_output,
    # ve_fiscal_status, ve_fiscal_number and ve_fiscal_serial are therefore
    # sent automatically to the POS.

    def _ve_update_fiscal_result(self, job):
        for order in self.sudo():
            values = {
                "ve_fiscal_status": job.state,
                "ve_fiscal_number": job.fiscal_number or False,
                "ve_fiscal_serial": job.device_serial or False,
            }
            order.write(values)

    def _ve_fiscal_device(self, require_commissioned=True):
        self.ensure_one()
        config = self.config_id
        company = self.company_id
        if not company.ve_fiscal_enabled:
            raise UserError(_("La empresa no tiene habilitada la gestión fiscal POS."))
        device = config.ve_fiscal_device_id
        if not device or not device.active:
            raise UserError(_("Configure una impresora fiscal activa en la caja POS."))
        if device.company_id != company:
            raise UserError(_("La impresora fiscal pertenece a otra compañía."))
        if require_commissioned and not device.commissioned:
            raise UserError(
                _("El equipo fiscal todavía no está verificado/configurado para emitir.")
            )
        if require_commissioned and device.flag_50_state not in ("00", "01"):
            raise UserError(_("Verifique el Flag 50 real de la impresora antes de emitir."))
        return device

    def _ve_tax_mapping_for_line(self, line, device):
        taxes = getattr(line, "tax_ids_after_fiscal_position", False) or line.tax_ids
        if any(tax.amount_type != "percent" for tax in taxes):
            raise UserError(
                _("El producto %(product)s tiene un impuesto no porcentual no soportado por TFHKA.")
                % {"product": line.product_id.display_name}
            )
        if not taxes:
            return {
                "fiscal_slot": "exempt",
                "tax_mode": "excluded",
                "fiscal_rate": 0.0,
            }
        if len(taxes) != 1:
            raise UserError(
                _(
                    "El producto %(product)s tiene más de un impuesto aplicable. "
                    "TFHKA requiere una tasa fiscal única por línea."
                )
                % {"product": line.product_id.display_name}
            )
        tax = taxes[0]
        mapping = device.tax_map_ids.filtered(lambda item: item.tax_id == tax)[:1]
        if not mapping:
            raise UserError(
                _("Falta mapear el impuesto %(tax)s a una tasa TFHKA en %(device)s.")
                % {"tax": tax.display_name, "device": device.display_name}
            )
        if abs(mapping.fiscal_rate - tax.amount) >= 0.01:
            raise UserError(
                _(
                    "La tasa del impuesto %(tax)s (%(odoo)s%%) no coincide con la tasa "
                    "verificada en TFHKA (%(printer)s%%)."
                )
                % {
                    "tax": tax.display_name,
                    "odoo": tax.amount,
                    "printer": mapping.fiscal_rate,
                }
            )
        if mapping.tax_mode == "included" and not tax.price_include:
            raise UserError(
                _("El impuesto %(tax)s debe coincidir con el modo incluido configurado.")
                % {"tax": tax.display_name}
            )
        if mapping.tax_mode == "excluded" and tax.price_include:
            raise UserError(
                _("El impuesto %(tax)s debe coincidir con el modo excluido configurado.")
                % {"tax": tax.display_name}
            )
        return {
            "fiscal_slot": mapping.fiscal_slot,
            "tax_mode": mapping.tax_mode,
            "fiscal_rate": mapping.fiscal_rate,
        }

    def _ve_invoice_payload(self, device):
        self.ensure_one()
        if self.state not in ("paid", "done", "invoiced"):
            raise UserError(_("Solo se puede emitir fiscalmente una orden POS ya pagada."))
        if not self.bcv_rate or self.bcv_rate <= 0 or not self.bcv_currency_id:
            raise UserError(_("La orden no tiene una tasa BCV/moneda VEF válida congelada."))
        if self.is_refund or self.amount_total < 0 or any(line.qty < 0 for line in self.lines):
            raise UserError(
                _("Las devoluciones/notas de crédito no están incluidas en esta entrega.")
            )
        partner = self.partner_id
        if not partner or not partner.vat or not (partner.name or partner.parent_name):
            raise UserError(_("Factura fiscal requiere cliente con RIF/CI y razón social."))
        if device.model == "hka112" and device.flag_50_state == "01":
            raise UserError(_("Flag 50=01 no está documentado para HKA-112."))

        rate = Decimal(str(self.bcv_rate))
        lines = []
        for line in self.lines:
            if not line.product_id:
                continue
            mapping = self._ve_tax_mapping_for_line(line, device)
            unit_price_usd = Decimal(str(line.price_unit or 0))
            discount = Decimal(str(line.discount or 0))
            unit_price_ves = unit_price_usd * (Decimal("1") - discount / Decimal("100")) * rate
            lines.append(
                {
                    "fiscal_slot": mapping["fiscal_slot"],
                    "tax_mode": mapping["tax_mode"],
                    "tax_rate": str(mapping.get("fiscal_rate", 0)),
                    "unit_price_ves": str(unit_price_ves),
                    "quantity": str(line.qty),
                    "product_code": line.product_id.default_code or line.product_id.barcode or "",
                    "description": line.full_product_name or line.product_id.display_name,
                }
            )

        payments = []
        for payment in self.payment_ids.filtered(lambda item: not item.is_change):
            method = payment.payment_method_id
            code = method.ve_fiscal_payment_code
            if not code:
                raise UserError(
                    _("Asigne un código de medio de pago TFHKA a %(method)s.")
                    % {"method": method.display_name}
                )
            if device.model == "hka112" and code > 16:
                raise UserError(_("HKA-112 solo documenta medios de pago 01–16."))
            payment_currency = payment.payment_currency_id or method.currency_id
            if payment_currency == self.bcv_currency_id:
                if code >= 20:
                    raise UserError(
                        _("Un pago en VEF no puede usar los medios de pago TFHKA 20–24.")
                    )
                amount_ves = Decimal(str(payment.payment_amount or 0))
            elif payment_currency == self.currency_id:
                raise UserError(
                    _(
                        "La factura fiscal con pagos USD/divisa está bloqueada hasta "
                        "definir la contabilización del IGTF en Odoo. Use pago en Bs "
                        "o seleccione ticket no fiscal Xprinter."
                    )
                )
            else:
                raise UserError(
                    _("La moneda %(currency)s del pago no está soportada para TFHKA.")
                    % {"currency": payment_currency.display_name}
                )
            if amount_ves <= 0:
                continue
            payments.append(
                {
                    "fiscal_code": code,
                    "amount_ves": str(amount_ves),
                    "currency": payment_currency.name,
                    "method": method.display_name,
                }
            )

        expected_total_ves = Decimal(str(self.amount_total or 0)) * rate
        rounding = Decimal(str(self.bcv_currency_id.rounding or "0.01"))
        estimated_total_ves = estimate_invoice_total(lines, device.flag_21, str(rounding))
        expected_total_ves = expected_total_ves.quantize(rounding, rounding="ROUND_HALF_UP")
        tolerance = Decimal(str(device.reconciliation_tolerance or 0))
        delta = abs(estimated_total_ves - expected_total_ves)
        if delta > tolerance:
            raise UserError(
                _(
                    "El total fiscal estimado (%(printer)s Bs) difiere del total POS "
                    "convertido (%(pos)s Bs) en %(delta)s Bs. Revise precisión, tasa e "
                    "impuestos antes de enviar a la impresora."
                )
                % {
                    "printer": estimated_total_ves,
                    "pos": expected_total_ves,
                    "delta": delta,
                }
            )

        payload = {
            "model": device.model,
            "flag_21": device.flag_21,
            "flag_50_state": device.flag_50_state,
            "bcv_rate": str(rate),
            "bcv_rate_date": str(self.bcv_rate_date or ""),
            "currency": self.bcv_currency_id.name,
            "order_reference": self.pos_reference or self.name,
            "customer": {
                "vat": partner.vat,
                "name": partner.name or partner.parent_name,
            },
            "lines": lines,
            "payments": payments,
            "expected_total_ves": str(expected_total_ves),
            "estimated_total_ves": str(estimated_total_ves),
            "reconciliation_tolerance_ves": str(tolerance),
            "expected_igtf_rate": "0",
        }
        try:
            commands = build_invoice_commands(payload)
        except FiscalPayloadError as error:
            raise UserError(str(error)) from error
        return {
            "operation": "invoice",
            "payload": {"commands": commands, "fiscal_data": payload},
            "summary": {
                "order_reference": payload["order_reference"],
                "line_count": len(lines),
                "payment_count": len(payments),
                "total_ves": payload["expected_total_ves"],
                "estimated_total_ves": payload["estimated_total_ves"],
                "bcv_rate": payload["bcv_rate"],
                "foreign_payment": False,
            },
        }

    def _ve_thermal_payload(self, device, thermal_image=None):
        self.ensure_one()
        if not self.company_id.ve_fiscal_allow_thermal_ticket:
            raise UserError(_("La compañía no permite tickets POS no fiscales."))
        if not device.thermal_printer_name:
            raise UserError(_("Configure la cola Xprinter de Windows."))
        rate = Decimal(str(self.bcv_rate or 0))
        if rate <= 0 or not self.bcv_currency_id:
            raise UserError(
                _("La orden no tiene tasa BCV válida para imprimir los importes en Bs.")
            )
        usd_rounding = Decimal(str((self.currency_id and self.currency_id.rounding) or "0.01"))
        ves_rounding = Decimal(str(self.bcv_currency_id.rounding or "0.01"))

        def fmt(value, rounding):
            amount = Decimal(str(value or 0)).quantize(rounding, rounding=ROUND_HALF_UP)
            return format(amount, "f")

        def money(value, rounding):
            return Decimal(str(value or 0)).quantize(rounding, rounding=ROUND_HALF_UP)

        lines = []
        for line in self.lines:
            if not line.product_id:
                continue
            quantity = Decimal(str(line.qty or 0))
            subtotal_incl = Decimal(str(line.price_subtotal_incl or 0))
            unit_incl = subtotal_incl / quantity if quantity else Decimal(str(line.price_unit or 0))
            lines.append(
                {
                    "description": line.full_product_name or line.product_id.display_name,
                    "quantity": str(line.qty),
                    "unit_price_usd": fmt(unit_incl, usd_rounding),
                    "subtotal_usd": fmt(subtotal_incl, usd_rounding),
                    "subtotal_ves": fmt(subtotal_incl * rate, ves_rounding),
                }
            )
        payments = []
        for payment in self.payment_ids.filtered(lambda item: not item.is_change):
            currency = payment.payment_currency_id or payment.payment_method_id.currency_id
            if payment.payment_amount:
                native_amount = Decimal(str(payment.payment_amount))
            else:
                native_amount = Decimal(str(payment.amount or 0))
            amount_ves = native_amount if currency == self.bcv_currency_id else native_amount * rate
            currency_rounding = Decimal(str((currency and currency.rounding) or "0.01"))
            payments.append(
                {
                    "method": payment.payment_method_id.display_name,
                    "currency": currency.name if currency else self.currency_id.name,
                    "amount": fmt(native_amount, currency_rounding),
                    "amount_ves": fmt(amount_ves, ves_rounding),
                }
            )
        total_usd = money(self.amount_total, usd_rounding)
        total_ves = money(Decimal(str(self.amount_total or 0)) * rate, ves_rounding)
        change_usd = money(self.amount_return, usd_rounding)
        change_ves = money(Decimal(str(self.amount_return or 0)) * rate, ves_rounding)
        local_date = (
            fields.Datetime.context_timestamp(self, self.date_order) if self.date_order else None
        )
        image_base64 = (thermal_image or "").strip() if isinstance(thermal_image, str) else ""
        if image_base64.startswith("data:"):
            image_base64 = image_base64.partition(",")[2]
        if len(image_base64) > 1_500_000:
            raise UserError(_("El ticket térmico es demasiado grande para el puente."))
        payload = {
            "printer_name": device.thermal_printer_name,
            "paper_width_mm": int(device.thermal_paper_width or "80"),
            "cut": device.thermal_auto_cut,
            "heading": "RECIBO NO FISCAL",
            "company": {
                "name": self.company_id.name,
                "vat": self.company_id.vat or "",
                "street": self.company_id.street or "",
                "city": self.company_id.city or "",
            },
            "order_reference": self.pos_reference or self.name,
            "date": local_date.strftime("%d/%m/%Y %H:%M") if local_date else "",
            "customer": self.partner_id.name if self.partner_id else "Consumidor final",
            "lines": lines,
            "payments": payments,
            "total_usd": format(total_usd, "f"),
            "total_ves": format(total_ves, "f"),
            "change_usd": format(change_usd, "f"),
            "change_ves": format(change_ves, "f"),
            "bcv_rate": str(rate),
            "currency_ves": self.bcv_currency_id.name if self.bcv_currency_id else "VEF",
            "footer": ["DOCUMENTO NO FISCAL"],
        }
        if image_base64:
            payload["image_base64"] = image_base64
        return {
            "operation": "thermal",
            "payload": payload,
            "summary": {
                "order_reference": self.pos_reference or self.name,
                "line_count": len(lines),
                "total_ves": format(total_ves, "f"),
                "has_receipt_image": bool(image_base64),
            },
        }

    def action_emit_selected_document(self, thermal_image=None):
        self.ensure_one()
        if not self.env.user.has_group(
            "point_of_sale.group_pos_user"
        ) and not self.env.user.has_group("point_of_sale.group_pos_manager"):
            raise AccessError(_("Solo usuarios POS pueden emitir documentos desde la caja."))
        if (
            self.session_id
            and self.session_id.user_id != self.env.user
            and not self.env.user.has_group("point_of_sale.group_pos_manager")
        ):
            raise AccessError(_("La orden pertenece a otra sesión POS."))
        if self.state not in ("paid", "done", "invoiced"):
            raise UserError(_("La orden debe estar pagada y sincronizada antes de imprimir."))
        if not self.ve_fiscal_output:
            raise UserError(_("Seleccione factura fiscal o ticket no fiscal antes de cobrar."))

        operation = "invoice" if self.ve_fiscal_output == "fiscal" else "thermal"
        device = self._ve_fiscal_device(require_commissioned=operation == "invoice")
        other_output_job = self.env["pos.fiscal.job"].search(
            [
                ("order_id", "=", self.id),
                ("operation", "in", ["invoice", "thermal"]),
                ("operation", "!=", operation),
            ],
            limit=1,
        )
        if other_output_job:
            raise UserError(
                _("Esta orden ya tiene otro tipo de salida registrado; no se puede duplicar.")
            )
        job_model = self.env["pos.fiscal.job"]
        existing = job_model.search(
            [
                ("order_id", "=", self.id),
                ("operation", "=", operation),
                ("is_reprint", "=", False),
            ],
            limit=1,
        )
        if existing:
            if existing.state in ("accepted", "confirmed"):
                return existing.public_result()
            if existing.state in ("sending", "unknown"):
                return existing._reconcile()
            if existing.state == "failed" and not existing.safe_to_retry:
                return existing.public_result()
            job = existing
        else:
            job = job_model._create_once(
                {
                    "company_id": self.company_id.id,
                    "config_id": self.config_id.id,
                    "session_id": self.session_id.id,
                    "device_id": device.id,
                    "order_id": self.id,
                    "operation": operation,
                    "state": "queued",
                    "idempotency_key": f"pos-order-{self.id}-{operation}",
                    "request_summary": {"order_reference": self.pos_reference or self.name},
                }
            )
        self.sudo().write({"ve_fiscal_status": job.state})
        try:
            request = (
                self._ve_invoice_payload(device)
                if operation == "invoice"
                else self._ve_thermal_payload(device, thermal_image=thermal_image)
            )
        except UserError as error:
            job.sudo().write(
                {
                    "state": "failed",
                    "safe_to_retry": True,
                    "error_message": str(error),
                    "request_summary": {"order_reference": self.pos_reference or self.name},
                }
            )
            self.sudo().write({"ve_fiscal_status": "failed"})
            return job.public_result()
        if job.state == "failed":
            if not job.safe_to_retry:
                return job.public_result()
            return job._retry_safe(request)
        if job.state == "queued":
            return job._dispatch(request)
        return job.public_result()

    def action_reprint_thermal_receipt(self, thermal_image=None, client_request_id=None):
        """Reprint an already emitted thermal ticket without altering the order."""
        self.ensure_one()
        if not (
            self.env.user.has_group("point_of_sale.group_pos_user")
            or self.env.user.has_group("point_of_sale.group_pos_manager")
        ):
            raise AccessError(_("Solo usuarios POS pueden reimprimir tickets térmicos."))
        if (
            self.session_id
            and self.session_id.user_id != self.env.user
            and not self.env.user.has_group("point_of_sale.group_pos_manager")
        ):
            raise AccessError(_("La orden pertenece a otra sesión POS."))
        if self.state not in ("paid", "done", "invoiced"):
            raise UserError(_("Solo se puede reimprimir una orden ya pagada."))
        if self.ve_fiscal_output != "thermal":
            raise UserError(
                _(
                    "La reimpresión solo está disponible para órdenes emitidas por la "
                    "impresora térmica."
                )
            )
        job_model = self.env["pos.fiscal.job"]
        original = job_model.search(
            [
                ("order_id", "=", self.id),
                ("operation", "=", "thermal"),
                ("is_reprint", "=", False),
            ],
            order="id desc",
            limit=1,
        )
        if not original or original.state not in ("accepted", "confirmed"):
            raise UserError(
                _("La orden no tiene un ticket térmico emitido que se pueda reimprimir.")
            )
        request_id = (client_request_id or "").strip() if isinstance(client_request_id, str) else ""
        request_id = request_id[:80] or str(uuid.uuid4())
        device = self._ve_fiscal_device(require_commissioned=False)
        job = job_model._create_once(
            {
                "company_id": self.company_id.id,
                "config_id": self.config_id.id,
                "session_id": self.session_id.id,
                "device_id": device.id,
                "order_id": self.id,
                "operation": "thermal",
                "state": "queued",
                "is_reprint": True,
                "idempotency_key": f"pos-order-{self.id}-thermal-reprint-{request_id}",
                "request_summary": {
                    "order_reference": self.pos_reference or self.name,
                    "reprint": True,
                    "original_job": original.name,
                },
            }
        )
        if job.state in ("accepted", "confirmed", "sending", "unknown"):
            return job.public_result()
        if job.state == "failed" and not job.safe_to_retry:
            return job.public_result()
        try:
            request = self._ve_thermal_payload(device, thermal_image=thermal_image)
        except UserError as error:
            job.sudo().write(
                {
                    "state": "failed",
                    "safe_to_retry": True,
                    "error_message": str(error),
                }
            )
            return job.public_result()
        summary = dict(request.get("summary") or {})
        summary.update({"reprint": True, "original_job": original.name})
        request = dict(request)
        request["summary"] = summary
        if job.state == "failed":
            return job._retry_safe(request)
        return job._dispatch(request)

    def action_reconcile_fiscal_output(self):
        self.ensure_one()
        if not self.env.user.has_group(
            "point_of_sale.group_pos_user"
        ) and not self.env.user.has_group("point_of_sale.group_pos_manager"):
            raise AccessError(_("Solo usuarios POS pueden reconciliar trabajos de impresión."))
        if (
            self.session_id
            and self.session_id.user_id != self.env.user
            and not self.env.user.has_group("point_of_sale.group_pos_manager")
        ):
            raise AccessError(_("La orden pertenece a otra sesión POS."))
        job = self.env["pos.fiscal.job"].search(
            [
                ("order_id", "=", self.id),
                ("operation", "in", ["invoice", "thermal"]),
            ],
            order="id desc",
            limit=1,
        )
        if not job:
            if not self.ve_fiscal_output:
                raise UserError(_("No hay ningún trabajo de impresión para reconciliar."))
            device = self._ve_fiscal_device(require_commissioned=self.ve_fiscal_output == "fiscal")
            operation = "invoice" if self.ve_fiscal_output == "fiscal" else "thermal"
            request = (
                self._ve_invoice_payload(device)
                if operation == "invoice"
                else self._ve_thermal_payload(device)
            )
            job = self.env["pos.fiscal.job"]._create_once(
                {
                    "company_id": self.company_id.id,
                    "config_id": self.config_id.id,
                    "session_id": self.session_id.id,
                    "device_id": device.id,
                    "order_id": self.id,
                    "operation": operation,
                    "state": "unknown",
                    "idempotency_key": f"pos-order-{self.id}-{operation}",
                    "request_summary": request["summary"],
                    "error_message": _(
                        "Trabajo local perdido; comprobando el identificador idempotente del puente."
                    ),
                }
            )
            self.sudo().write({"ve_fiscal_status": job.state})
        return job._reconcile()
