import uuid

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from psycopg2 import IntegrityError

from ..services.bridge_client import bridge_request


class PosFiscalJob(models.Model):
    _name = "pos.fiscal.job"
    _description = "Trabajo de impresión fiscal POS"
    _order = "create_date desc, id desc"
    _check_company_auto = True

    name = fields.Char(required=True, copy=False, default="/", index=True)
    company_id = fields.Many2one("res.company", required=True, index=True, ondelete="cascade")
    config_id = fields.Many2one(
        "pos.config", required=True, check_company=True, ondelete="restrict"
    )
    session_id = fields.Many2one("pos.session", check_company=True, ondelete="set null", index=True)
    device_id = fields.Many2one(
        "pos.fiscal.device", required=True, check_company=True, ondelete="restrict"
    )
    order_id = fields.Many2one("pos.order", check_company=True, ondelete="set null", index=True)
    operation = fields.Selection(
        [
            ("invoice", "Factura fiscal HKA"),
            ("thermal", "Ticket no fiscal Xprinter"),
            ("report_x", "Reporte X"),
            ("report_z", "Reporte Z"),
        ],
        required=True,
        index=True,
    )
    state = fields.Selection(
        [
            ("queued", "Pendiente"),
            ("sending", "Enviando"),
            ("accepted", "Aceptado por el dispositivo"),
            ("confirmed", "Confirmado"),
            ("unknown", "Resultado desconocido"),
            ("failed", "Fallido"),
        ],
        required=True,
        default="queued",
        index=True,
        copy=False,
    )
    idempotency_key = fields.Char(required=True, index=True, copy=False)
    bridge_job_id = fields.Char(copy=False, index=True)
    fiscal_number = fields.Char(string="Número fiscal", copy=False, index=True)
    device_serial = fields.Char(string="Serial confirmado", copy=False)
    device_date = fields.Datetime(string="Fecha/hora de impresora", copy=False)
    requested_by = fields.Many2one(
        "res.users", required=True, default=lambda self: self.env.user, copy=False
    )
    authorized_by = fields.Many2one("res.users", copy=False)
    requested_at = fields.Datetime(default=fields.Datetime.now, required=True, copy=False)
    completed_at = fields.Datetime(copy=False)
    request_summary = fields.Json(
        string="Resumen transmitido",
        copy=False,
        help="Datos fiscales necesarios para reconciliar; no contiene credenciales.",
    )
    response_data = fields.Json(string="Respuesta del puente/equipo", copy=False)
    error_message = fields.Text(copy=False)
    safe_to_retry = fields.Boolean(default=False, copy=False)
    is_reprint = fields.Boolean(
        string="Reimpresión", default=False, copy=False, readonly=True, index=True
    )
    reconciliation_method = fields.Selection(
        [
            ("device", "Confirmación automática S1"),
            ("manual", "Comprobante físico verificado"),
        ],
        string="Método de conciliación",
        readonly=True,
        copy=False,
    )
    reconciled_by = fields.Many2one("res.users", string="Conciliado por", readonly=True, copy=False)
    reconciled_at = fields.Datetime(string="Conciliado el", readonly=True, copy=False)
    manual_reconciliation_note = fields.Text(
        string="Evidencia de conciliación manual", readonly=True, copy=False
    )
    is_fiscal = fields.Boolean(compute="_compute_is_fiscal", store=True)

    _idempotency_key_unique = models.Constraint(
        "unique(idempotency_key)",
        "La clave de idempotencia debe ser única.",
    )

    @api.depends("operation")
    def _compute_is_fiscal(self):
        for job in self:
            job.is_fiscal = job.operation in ("invoice", "report_x", "report_z")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "/") == "/":
                vals["name"] = self.env["ir.sequence"].sudo().next_by_code("pos.fiscal.job") or "/"
            vals.setdefault("idempotency_key", str(uuid.uuid4()))
        return super().create(vals_list)

    @api.model
    def _create_once(self, vals):
        """Create a durable job once for a stable idempotency key."""
        key = vals.get("idempotency_key")
        if not key:
            vals["idempotency_key"] = str(uuid.uuid4())
            key = vals["idempotency_key"]
        existing = self.sudo().search([("idempotency_key", "=", key)], limit=1)
        if existing:
            return existing
        try:
            with self.env.cr.savepoint():
                return self.sudo().create(vals)
        except IntegrityError:
            existing = self.sudo().search([("idempotency_key", "=", key)], limit=1)
            if existing:
                return existing
            raise

    def _assert_user_can_run(self):
        self.ensure_one()
        if not (
            self.env.user.has_group("point_of_sale.group_pos_user")
            or self.env.user.has_group("point_of_sale.group_pos_manager")
        ):
            raise AccessError(_("No tiene permiso para operar impresoras desde el POS."))
        if (
            self.operation == "report_z"
            and not self.env.user.has_group("point_of_sale.group_pos_manager")
            and not self.env.user.has_group("pos_ve_fiscal.group_pos_fiscal_manager")
        ):
            raise AccessError(_("Solo un gerente POS puede ejecutar el Reporte Z."))

    def _bridge_profile(self):
        self.ensure_one()
        device = self.device_id.sudo()
        return {
            "model": device.model,
            "serial_number": device.serial_number or "",
            "serial_port": device.serial_port,
            "baudrate": device.baudrate,
            "data_bits": device.data_bits,
            "parity": device.parity,
            "stop_bits": device.stop_bits,
            "rts_cts": device.rts_cts,
            "timeout_seconds": device.timeout_seconds,
            "thermal_printer_name": device.thermal_printer_name or "",
            "thermal_paper_width": int(device.thermal_paper_width or "80"),
            "thermal_auto_cut": device.thermal_auto_cut,
            "flag_21": device.flag_21,
            "flag_50_state": device.flag_50_state,
        }

    def _apply_bridge_result(self, result):
        self.ensure_one()
        state = result.get("state") or "unknown"
        if state not in {"queued", "sending", "accepted", "confirmed", "unknown", "failed"}:
            state = "unknown"
        detail = result.get("result") or {}
        vals = {
            "state": state,
            "bridge_job_id": result.get("job_id") or self.bridge_job_id,
            "fiscal_number": (
                result.get("fiscal_number") or detail.get("fiscal_number") or self.fiscal_number
            ),
            "device_serial": (
                result.get("device_serial") or detail.get("device_serial") or self.device_serial
            ),
            "device_date": (
                result.get("device_date") or detail.get("device_date") or self.device_date
            ),
            "response_data": result,
            "error_message": result.get("error") or False,
            "safe_to_retry": bool(result.get("safe_to_retry", False)),
        }
        if state == "confirmed":
            vals.update(
                {
                    "reconciliation_method": "device",
                    "reconciled_by": self.env.user.id,
                    "reconciled_at": fields.Datetime.now(),
                }
            )
        if state in {"accepted", "confirmed", "failed"}:
            vals["completed_at"] = fields.Datetime.now()
        self.sudo().write(vals)
        if self.order_id and not self.is_reprint:
            self.order_id.sudo()._ve_update_fiscal_result(self)
        return self.public_result()

    def public_result(self):
        self.ensure_one()
        return {
            "job_id": self.id,
            "name": self.name,
            "operation": self.operation,
            "state": self.state,
            "fiscal_number": self.fiscal_number or False,
            "device_serial": self.device_serial or False,
            "error": self.error_message or False,
            "safe_to_retry": self.safe_to_retry,
            "simulation": bool(
                (self.response_data or {}).get("simulation")
                or ((self.response_data or {}).get("result") or {}).get("simulation")
            ),
            "message": (
                ((self.response_data or {}).get("result") or {}).get("message")
                or (self.response_data or {}).get("message")
                or False
            ),
        }

    def _dispatch(self, payload):
        self.ensure_one()
        self._assert_user_can_run()
        if self.state in {"accepted", "confirmed"}:
            return self.public_result()
        if self.state == "unknown":
            raise UserError(
                _(
                    "El resultado del trabajo es desconocido. Reconcílielo con la impresora "
                    "antes de volver a emitir para evitar duplicados."
                )
            )
        if self.operation in {"invoice", "report_z"}:
            unresolved = self.sudo().search(
                [
                    ("device_id", "=", self.device_id.id),
                    ("operation", "in", ["invoice", "report_z"]),
                    ("state", "in", ["queued", "sending", "unknown"]),
                    ("id", "!=", self.id),
                ],
                limit=1,
            )
            if unresolved:
                message = (
                    _(
                        "No se envió el trabajo: la impresora tiene otro trabajo fiscal "
                        "sin resolver (%s). Concílielo primero."
                    )
                    % unresolved.display_name
                )
                self.sudo().write(
                    {
                        "state": "failed",
                        "safe_to_retry": True,
                        "error_message": message,
                    }
                )
                if self.order_id and not self.is_reprint:
                    self.order_id.sudo()._ve_update_fiscal_result(self)
                return self.public_result()
        self.sudo().write(
            {
                "state": "sending",
                "safe_to_retry": False,
                "request_summary": payload.get("summary") or {},
                "error_message": False,
            }
        )
        request_payload = {
            "job_id": self.idempotency_key,
            "operation": self.operation,
            "device": self._bridge_profile(),
            "payload": payload.get("payload") or {},
        }
        try:
            result = bridge_request(
                self.device_id,
                "POST",
                "/v1/jobs",
                request_payload,
                timeout=max(150, self.device_id.sudo().timeout_seconds + 120),
            )
        except UserError as error:
            # The request may have reached the local bridge before the response
            # was lost. Never retry an external fiscal side effect blindly.
            self.sudo().write(
                {
                    "state": "unknown",
                    "safe_to_retry": False,
                    "error_message": str(error),
                }
            )
            if self.order_id and not self.is_reprint:
                self.order_id.sudo()._ve_update_fiscal_result(self)
            return self.public_result()
        return self._apply_bridge_result(result)

    def _reconcile(self):
        self.ensure_one()
        self._assert_user_can_run()
        if self.state == "failed":
            # A known failure is handled only through the explicit safe-retry
            # path, never by a device-side S1 reconciliation.
            return self.public_result()
        if self.state not in {"sending", "unknown", "queued"}:
            return self.public_result()
        if self.operation in {"invoice", "report_z"}:
            other_unresolved = self.sudo().search(
                [
                    ("device_id", "=", self.device_id.id),
                    ("operation", "in", ["invoice", "report_z"]),
                    ("state", "in", ["queued", "sending", "unknown"]),
                    ("id", "!=", self.id),
                ],
                limit=1,
            )
            if other_unresolved:
                message = (
                    _(
                        "Hay otro trabajo fiscal sin resolver para esta impresora (%s). "
                        "No se consultó S1 para evitar atribuir el número más reciente "
                        "al trabajo equivocado. Verifique los comprobantes y use la "
                        "conciliación manual autorizada."
                    )
                    % other_unresolved.display_name
                )
                self.sudo().write({"error_message": message, "safe_to_retry": False})
                return self.public_result()
        try:
            device = self.device_id.sudo()
            result = bridge_request(
                self.device_id,
                "POST",
                f"/v1/jobs/{self.idempotency_key}/reconcile",
                {
                    "device": {
                        "model": device.model,
                        "serial_port": device.serial_port,
                        "baudrate": device.baudrate,
                        "data_bits": device.data_bits,
                        "parity": device.parity,
                        "stop_bits": device.stop_bits,
                        "rts_cts": device.rts_cts,
                        "timeout_seconds": device.timeout_seconds,
                        "flag_21": device.flag_21,
                        "flag_50_state": device.flag_50_state,
                    }
                },
                timeout=90,
            )
        except UserError as error:
            self.sudo().write({"error_message": str(error)})
            return self.public_result()
        if result.get("state") == "not_found":
            # The bridge queue may have been lost after the device printed.
            # Treat absence as ambiguous, never as proof that replay is safe.
            result = dict(result)
            result.update(
                {
                    "state": "unknown",
                    "safe_to_retry": False,
                    "error": _(
                        "El puente no conserva este trabajo. La impresora pudo haberlo "
                        "procesado; verifique el comprobante antes de cualquier acción."
                    ),
                }
            )
        return self._apply_bridge_result(result)

    def _assert_fiscal_reconciliation_manager(self):
        if not (
            self.env.user.has_group("pos_ve_fiscal.group_pos_fiscal_manager")
            or self.env.user.has_group("base.group_system")
        ):
            raise AccessError(
                _("Solo un gerente fiscal puede conciliar trabajos desde el backend.")
            )

    def action_reconcile_from_backend(self):
        self.ensure_one()
        self._assert_fiscal_reconciliation_manager()
        if self.operation not in {"invoice", "report_z"}:
            raise UserError(_("La conciliación S1 solo aplica a facturas y reportes Z."))
        result = self._reconcile()
        message = (
            result.get("error") or result.get("message") or _("Estado: %s") % result.get("state")
        )
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Conciliación fiscal"),
                "message": message,
                "type": "success" if result.get("state") == "confirmed" else "warning",
                "sticky": True,
            },
        }

    def action_open_manual_reconciliation(self):
        self.ensure_one()
        self._assert_fiscal_reconciliation_manager()
        if self.operation != "invoice" or self.state != "unknown":
            raise UserError(
                _(
                    "La conciliación manual solo está disponible para facturas de resultado desconocido."
                )
            )
        return {
            "type": "ir.actions.act_window",
            "name": _("Registrar comprobante fiscal"),
            "res_model": "pos.fiscal.job.reconcile.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_job_id": self.id},
        }

    def _confirm_manual_reconciliation(self, fiscal_number, evidence_note):
        self.ensure_one()
        self._assert_fiscal_reconciliation_manager()
        if self.operation != "invoice" or self.state != "unknown":
            raise UserError(
                _(
                    "Solo se puede conciliar manualmente una factura cuyo resultado siga desconocido."
                )
            )
        number = (fiscal_number or "").strip()
        if not number or len(number) > 20 or any(char not in "0123456789" for char in number):
            raise UserError(_("Indique el número fiscal impreso, usando solo dígitos."))
        note = (evidence_note or "").strip()
        if len(note) < 10:
            raise UserError(
                _("Describa el comprobante y la verificación realizada (mínimo 10 caracteres).")
            )
        duplicate = self.sudo().search(
            [
                ("device_id", "=", self.device_id.id),
                ("state", "=", "confirmed"),
                ("fiscal_number", "=", number),
                ("id", "!=", self.id),
            ],
            limit=1,
        )
        if duplicate:
            raise UserError(
                _("El número fiscal %s ya está asignado al trabajo %s.")
                % (number, duplicate.display_name)
            )

        bridge_job_id = self.bridge_job_id or self.idempotency_key
        bridge_result = bridge_request(
            self.device_id,
            "POST",
            f"/v1/jobs/{bridge_job_id}/manual-reconcile",
            {
                "fiscal_number": number,
                "note": note,
                "device_serial": self.device_id.sudo().serial_number or "",
                "reconciled_by": self.env.user.display_name,
            },
            timeout=15,
        )
        if bridge_result.get("state") not in {"confirmed", "not_found"}:
            raise UserError(
                _("El puente no registró la conciliación manual; el trabajo Odoo no se modificó.")
            )
        if (
            bridge_result.get("state") == "confirmed"
            and bridge_result.get("fiscal_number")
            and bridge_result.get("fiscal_number") != number
        ):
            raise UserError(_("El puente ya tiene asociado otro número fiscal a este trabajo."))

        now = fields.Datetime.now()
        response = dict(self.response_data or {})
        response["manual_reconciliation"] = {
            "fiscal_number": number,
            "note": note,
            "user_id": self.env.user.id,
            "user_name": self.env.user.display_name,
            "reconciled_at": fields.Datetime.to_string(now),
        }
        self.sudo().write(
            {
                "state": "confirmed",
                "fiscal_number": number,
                "device_serial": self.device_id.serial_number or False,
                "reconciliation_method": "manual",
                "reconciled_by": self.env.user.id,
                "reconciled_at": now,
                "manual_reconciliation_note": note,
                "authorized_by": self.env.user.id,
                "completed_at": now,
                "safe_to_retry": False,
                "error_message": False,
                "response_data": response,
            }
        )
        if self.order_id:
            self.order_id.sudo()._ve_update_fiscal_result(self)
        return self.public_result()

    def _retry_safe(self, payload=None):
        self.ensure_one()
        self._assert_user_can_run()
        if self.state != "failed" or not self.safe_to_retry:
            raise UserError(_("Este trabajo no está marcado como seguro para reintentar."))
        if not payload:
            raise UserError(_("No hay datos de reintento para este trabajo."))
        return self._dispatch(payload)


class PosFiscalJobReconcileWizard(models.TransientModel):
    _name = "pos.fiscal.job.reconcile.wizard"
    _description = "Conciliación manual de comprobante fiscal"

    job_id = fields.Many2one("pos.fiscal.job", required=True, readonly=True, ondelete="cascade")
    fiscal_number = fields.Char(string="Número fiscal impreso", required=True)
    evidence_note = fields.Text(
        string="Verificación del comprobante",
        required=True,
        help=(
            "Indique qué comprobante revisó y si los importes son correctos. "
            "Esta acción solo registra evidencia; nunca vuelve a imprimir."
        ),
    )

    def action_confirm(self):
        self.ensure_one()
        self.job_id._confirm_manual_reconciliation(self.fiscal_number, self.evidence_note)
        return {"type": "ir.actions.act_window_close"}
