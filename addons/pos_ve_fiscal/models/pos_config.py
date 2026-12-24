import uuid

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from ..services.bridge_client import bridge_request
from ..services.tfhka import report_command


class PosConfig(models.Model):
    _inherit = "pos.config"

    ve_fiscal_device_id = fields.Many2one(
        "pos.fiscal.device",
        string="Impresora fiscal TFHKA",
        ondelete="restrict",
        check_company=True,
        domain="[('company_id', '=', company_id), ('active', '=', True)]",
    )
    ve_fiscal_enabled = fields.Boolean(
        related="company_id.ve_fiscal_enabled",
        string="Gestión fiscal habilitada por compañía",
        readonly=True,
    )
    ve_allow_thermal_ticket = fields.Boolean(
        related="company_id.ve_fiscal_allow_thermal_ticket",
        string="Permitir ticket no fiscal",
        readonly=True,
    )
    ve_fiscal_ready = fields.Boolean(
        compute="_compute_ve_fiscal_ready",
        string="Dispositivo fiscal disponible",
    )
    ve_fiscal_model = fields.Selection(related="ve_fiscal_device_id.model", readonly=True)
    ve_fiscal_flag50_state = fields.Selection(
        related="ve_fiscal_device_id.flag_50_state", readonly=True
    )
    ve_fiscal_igtf_enabled = fields.Boolean(
        related="ve_fiscal_device_id.igtf_enabled", readonly=True
    )
    ve_thermal_ready = fields.Boolean(
        compute="_compute_ve_thermal_ready",
        string="Xprinter disponible",
    )

    @api.depends(
        "company_id.ve_fiscal_enabled",
        "company_id.currency_id",
        "bcv_enabled",
        "bcv_currency_id",
        "ve_fiscal_device_id",
        "ve_fiscal_device_id.active",
        "ve_fiscal_device_id.commissioned",
        "ve_fiscal_device_id.flag_50_state",
        "ve_fiscal_device_id.bridge_token",
    )
    def _compute_ve_fiscal_ready(self):
        for config in self:
            config.ve_fiscal_ready = bool(
                config.company_id.ve_fiscal_enabled
                and config.company_id.currency_id.name == "USD"
                and config.bcv_enabled
                and config.bcv_currency_id
                and config.bcv_currency_id.name == "VEF"
                and config.ve_fiscal_device_id
                and config.ve_fiscal_device_id.active
                and config.ve_fiscal_device_id.commissioned
                and config.ve_fiscal_device_id.flag_50_state in ("00", "01")
                and bool(config.ve_fiscal_device_id.sudo().bridge_token)
            )

    @api.depends(
        "company_id.ve_fiscal_allow_thermal_ticket",
        "ve_fiscal_device_id",
        "ve_fiscal_device_id.active",
        "ve_fiscal_device_id.thermal_printer_name",
        "ve_fiscal_device_id.bridge_token",
    )
    def _compute_ve_thermal_ready(self):
        for config in self:
            config.ve_thermal_ready = bool(
                config.company_id.ve_fiscal_allow_thermal_ticket
                and config.ve_fiscal_device_id
                and config.ve_fiscal_device_id.active
                and config.ve_fiscal_device_id.thermal_printer_name
                and config.ve_fiscal_device_id.sudo().bridge_token
            )

    def _ve_check_pos_session_user(self):
        self.ensure_one()
        if self.env.user.has_group("point_of_sale.group_pos_manager"):
            return
        session = self.current_session_id
        if not session or session.user_id != self.env.user:
            raise AccessError(_("La caja no pertenece a la sesión POS del usuario actual."))

    @api.constrains("company_id", "ve_fiscal_device_id", "bcv_enabled", "bcv_currency_id")
    def _check_ve_fiscal_device_company(self):
        for config in self:
            if config.ve_fiscal_device_id and (
                config.ve_fiscal_device_id.company_id != config.company_id
            ):
                raise ValidationError(
                    _("La impresora fiscal debe pertenecer a la compañía de la caja POS.")
                )
            if config.company_id.ve_fiscal_enabled:
                if not config.bcv_enabled or not config.bcv_currency_id:
                    raise ValidationError(
                        _("Active cobro BCV y configure la moneda VEF en esta caja POS.")
                    )
                if config.bcv_currency_id.name != "VEF":
                    raise ValidationError(
                        _("La moneda fiscal debe ser VEF (bolívares) para el protocolo TFHKA.")
                    )

    # Odoo 19 loads every pos.config field because the base
    # _load_pos_data_fields returns an empty list ("read all fields"), so
    # the ve_fiscal_* fields are included without overriding that method.

    def action_pos_fiscal_report(self, report_type, client_request_id=None):
        self.ensure_one()
        if not self.env.user.has_group(
            "point_of_sale.group_pos_user"
        ) and not self.env.user.has_group("point_of_sale.group_pos_manager"):
            raise AccessError(_("Solo usuarios POS pueden solicitar reportes fiscales."))
        self._ve_check_pos_session_user()
        if report_type not in ("x", "z"):
            raise UserError(_("Tipo de reporte no válido."))
        if report_type == "z" and not self.env.user.has_group("point_of_sale.group_pos_manager"):
            raise AccessError(_("Solo un gerente POS puede ejecutar el Reporte Z."))
        if not self.company_id.ve_fiscal_enabled:
            raise UserError(_("La empresa no tiene habilitada la gestión fiscal POS."))
        device = self.ve_fiscal_device_id
        if not device or not device.active or not device.commissioned:
            raise UserError(_("Configure y verifique la impresora fiscal antes del reporte."))
        if device.flag_50_state not in ("00", "01"):
            raise UserError(_("Verifique el Flag 50 real de la impresora antes del reporte."))

        if report_type == "z":
            unresolved = self.env["pos.fiscal.job"].search(
                [
                    ("device_id", "=", device.id),
                    ("operation", "=", "report_z"),
                    ("state", "in", ["queued", "sending", "accepted", "unknown"]),
                ],
                limit=1,
            )
            if unresolved:
                return unresolved._reconcile()
            invoice_jobs = self.env["pos.fiscal.job"].search(
                [
                    ("device_id", "=", device.id),
                    ("operation", "=", "invoice"),
                    ("state", "in", ["queued", "sending", "accepted", "unknown", "failed"]),
                ],
            )
            unresolved_invoice = invoice_jobs.filtered(
                lambda job: job.state != "failed" or not job.safe_to_retry
            )[:1]
            if unresolved_invoice:
                raise UserError(
                    _(
                        "Hay una factura fiscal de resultado no confirmado. "
                        "Reconcíliela antes de cerrar con Z."
                    )
                )
            if session := self.current_session_id:
                draft_order = self.env["pos.order"].search(
                    [
                        ("session_id", "=", session.id),
                        ("state", "=", "draft"),
                        ("lines", "!=", False),
                    ],
                    limit=1,
                )
                if draft_order:
                    raise UserError(
                        _(
                            "Hay una orden POS pendiente. Termine o cancele las órdenes "
                            "abiertas antes de emitir Reporte Z."
                        )
                    )

        try:
            command = report_command(report_type)
        except ValueError as error:
            raise UserError(str(error)) from error
        session = self.current_session_id
        if report_type == "z" and not session:
            raise UserError(_("Abra una sesión POS antes de ejecutar el Reporte Z."))
        client_request_id = client_request_id or str(uuid.uuid4())
        operation = f"report_{report_type}"
        idempotency_key = (
            f"pos-z-device-{device.id}-session-{session.id}"
            if report_type == "z"
            else f"pos-config-{self.id}-{operation}-{client_request_id}"
        )
        job = self.env["pos.fiscal.job"]._create_once(
            {
                "company_id": self.company_id.id,
                "config_id": self.id,
                "session_id": session.id if session else False,
                "device_id": device.id,
                "operation": operation,
                "state": "queued",
                "idempotency_key": idempotency_key,
                "authorized_by": self.env.user.id if report_type == "z" else False,
                "request_summary": {
                    "report": report_type.upper(),
                    "command": command,
                    "device": device.display_name,
                    "requested_by": self.env.user.display_name,
                },
            }
        )
        if job.state in ("accepted", "confirmed"):
            return job.public_result()
        if job.state in ("sending", "unknown"):
            return job._reconcile()
        if job.state == "failed":
            if not job.safe_to_retry:
                return job.public_result()
            return job._retry_safe(
                {
                    "payload": {
                        "commands": [command],
                        "wait_after_seconds": 20 if report_type == "z" else 3,
                    },
                    "summary": {
                        "report": report_type.upper(),
                        "device": device.display_name,
                    },
                }
            )
        return job._dispatch(
            {
                "payload": {
                    "commands": [command],
                    "wait_after_seconds": 20 if report_type == "z" else 3,
                },
                "summary": {
                    "report": report_type.upper(),
                    "device": device.display_name,
                },
            }
        )

    def action_get_ve_bridge_mode(self, output=None):
        """Check bridge health and, for fiscal output, query read-only ENQ/SV."""
        self.ensure_one()
        if not self.env.user.has_group(
            "point_of_sale.group_pos_user"
        ) and not self.env.user.has_group("point_of_sale.group_pos_manager"):
            raise AccessError(_("Solo usuarios POS pueden consultar el puente."))
        self._ve_check_pos_session_user()
        device = self.ve_fiscal_device_id
        if not device:
            raise UserError(_("Configure una impresora/puente para esta caja POS."))
        health = bridge_request(device, "GET", "/v1/health", timeout=3)
        result = {
            "ok": bool(health.get("ok")),
            "simulation_mode": bool(health.get("simulation_mode", True)),
            "allow_fiscal_operations": bool(health.get("allow_fiscal_operations", False)),
            "allow_thermal_printing": bool(health.get("allow_thermal_printing", False)),
        }
        if result["simulation_mode"]:
            return result
        if output == "fiscal":
            hardware = bridge_request(
                device,
                "POST",
                "/v1/status",
                {
                    "device": {
                        "model": device.model,
                        "serial_number": device.serial_number or "",
                        "serial_port": device.serial_port,
                        "baudrate": device.baudrate,
                        "data_bits": device.data_bits,
                        "parity": device.parity,
                        "stop_bits": device.stop_bits,
                        "rts_cts": device.rts_cts,
                        "timeout_seconds": device.timeout_seconds,
                    }
                },
                timeout=15,
            )
            result.update(
                {
                    "ok": bool(hardware.get("ok")),
                    "hardware_status": hardware,
                }
            )
        return result
