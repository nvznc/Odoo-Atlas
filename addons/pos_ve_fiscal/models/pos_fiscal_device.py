from odoo import _, api, fields, models
from odoo.exceptions import AccessError, ValidationError

from ..services.bridge_client import bridge_request, validate_bridge_url


FLAG_21_OPTIONS = [
    ("00", "00 — Precio 8 enteros + 2 decimales"),
    ("01", "01 — Precio 7 enteros + 3 decimales"),
    ("02", "02 — Precio 6 enteros + 4 decimales"),
    ("11", "11 — Precio 9 enteros + 1 decimal"),
    ("12", "12 — Precio 10 enteros"),
    ("30", "30 — Precio ampliado 14 enteros + 2 decimales"),
]

FLAG_63_OPTIONS = [
    ("00", "00 — Estructura reducida"),
    ("01", "01 — Estructura ampliada"),
    ("02", "02 — Reducida con percibido"),
    ("03", "03 — Ampliada con percibido"),
    ("16", "16 — Reducida con IGTF y percibido"),
    ("17", "17 — Ampliada con IGTF y percibido"),
    ("18", "18 — Reducida con IGTF y percibido"),
    ("19", "19 — Ampliada con IGTF y percibido"),
]


class PosFiscalDevice(models.Model):
    _name = "pos.fiscal.device"
    _description = "Impresora fiscal venezolana"
    _order = "name"
    _check_company_auto = True

    name = fields.Char(required=True)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        "res.company",
        required=True,
        default=lambda self: self.env.company,
        index=True,
        ondelete="cascade",
    )
    model = fields.Selection(
        [
            ("hka80", "HKA-80"),
            ("hka112", "HKA-112"),
        ],
        required=True,
        default="hka80",
        string="Modelo TFHKA",
    )
    serial_number = fields.Char(string="Serial de la impresora", copy=False)
    machine_registration = fields.Char(string="Registro de máquina", copy=False)
    serial_port = fields.Char(
        string="Puerto COM",
        required=True,
        default="COM1",
        help="Puerto COM del equipo Windows que ejecuta el puente local.",
    )
    baudrate = fields.Integer(default=9600, readonly=True)
    data_bits = fields.Integer(default=8, readonly=True)
    parity = fields.Selection([("even", "Par")], default="even", readonly=True)
    stop_bits = fields.Integer(default=1, readonly=True)
    rts_cts = fields.Boolean(
        string="Control de flujo RTS/CTS",
        default=True,
        help="El manual TFHKA describe RTS/CTS como señales de disponibilidad.",
    )
    timeout_seconds = fields.Integer(default=8, string="Timeout de respuesta (s)")
    bridge_url = fields.Char(
        required=True,
        default="http://127.0.0.1:8765",
        help=(
            "URL del puente en la PC de la caja: 127.0.0.1 si el puente corre en el "
            "mismo servidor Odoo, o la IP LAN/VPN de la estación (p. ej. "
            "http://192.168.0.50:8765)."
        ),
    )
    bridge_token = fields.Char(
        string="Token del puente local",
        groups="base.group_system",
        copy=False,
        help="Secreto compartido con el puente. Nunca se carga al navegador POS.",
    )
    commissioned = fields.Boolean(
        string="Equipo fiscal verificado",
        default=False,
        help=(
            "Marcar solo después de comprobar el modelo, serial, tasas fiscales "
            "y comunicación del equipo. No programa parámetros en la impresora."
        ),
    )
    flag_21 = fields.Selection(
        FLAG_21_OPTIONS,
        required=True,
        default="02",
        string="Flag 21 verificado",
    )
    flag_63 = fields.Selection(
        FLAG_63_OPTIONS,
        required=True,
        default="00",
        string="Flag 63 verificado",
    )
    flag_50_state = fields.Selection(
        [
            ("unknown", "No verificado"),
            ("00", "00 — Divisas/IGTF deshabilitados"),
            ("01", "01 — Divisas/IGTF habilitados"),
        ],
        required=True,
        default="unknown",
        string="Flag 50 verificado",
        help="Debe coincidir con el valor programado físicamente en la impresora.",
    )
    igtf_enabled = fields.Boolean(
        string="IGTF programado/verificado en el equipo",
        default=False,
        help=(
            "Estado informativo del equipo. Esta entrega bloquea pagos fiscales USD/divisa "
            "hasta definir su registro contable en Odoo."
        ),
    )
    igtf_rate = fields.Float(
        string="Tasa IGTF (%)",
        digits=(5, 2),
        default=0.0,
        help="Sin valor predeterminado: confirmar la tasa vigente y programada en el equipo.",
    )
    reconciliation_tolerance = fields.Float(
        string="Tolerancia de redondeo Bs",
        digits=(12, 4),
        default=0.02,
        help=(
            "Diferencia máxima entre la estimación fiscal y el total POS convertido. "
            "La consulta S2 con hardware real debe confirmarse antes de producción."
        ),
    )
    thermal_printer_name = fields.Char(
        string="Cola Xprinter de Windows",
        help="Nombre exacto de la cola de impresión Windows (por ejemplo, Xprinter XP-80).",
    )
    thermal_paper_width = fields.Selection(
        [("58", "58 mm"), ("80", "80 mm")],
        default="80",
        required=True,
        string="Ancho Xprinter",
    )
    thermal_auto_cut = fields.Boolean(
        string="Enviar comando de corte",
        default=False,
        help="Desactívelo si el modelo/driver no tiene cortador compatible.",
    )
    tax_map_ids = fields.One2many(
        "pos.fiscal.tax.map", "device_id", string="Mapeo de impuestos POS"
    )
    job_ids = fields.One2many("pos.fiscal.job", "device_id", string="Trabajos fiscales")

    @api.onchange("model")
    def _onchange_model(self):
        for device in self:
            if device.model == "hka112":
                device.flag_21 = "01"
                if device.flag_50_state == "01":
                    device.flag_50_state = "unknown"
                    device.igtf_enabled = False
                    device.igtf_rate = 0.0
            elif device.model == "hka80" and not device.flag_21:
                device.flag_21 = "02"

    @api.constrains("serial_port", "timeout_seconds", "baudrate", "data_bits", "stop_bits")
    def _check_serial_configuration(self):
        for device in self:
            if not device.serial_port or not device.serial_port.strip().upper().startswith("COM"):
                raise ValidationError(
                    _("El puerto debe ser un nombre COM de Windows, por ejemplo COM3.")
                )
            if device.timeout_seconds < 1 or device.timeout_seconds > 120:
                raise ValidationError(_("El timeout debe estar entre 1 y 120 segundos."))
            if (device.baudrate, device.data_bits, device.stop_bits) != (9600, 8, 1):
                raise ValidationError(
                    _("El protocolo TFHKA requiere 9600, 8 bits y 1 bit de parada.")
                )

    @api.constrains("bridge_url")
    def _check_bridge_url(self):
        for device in self:
            try:
                validate_bridge_url(device.bridge_url)
            except ValueError as error:
                raise ValidationError(
                    _(
                        "El puente debe usar http(s)://IP:puerto en loopback, LAN o VPN "
                        "(sin credenciales, ruta, query ni fragmento)."
                    )
                ) from error

    @api.constrains(
        "model",
        "flag_21",
        "flag_63",
        "flag_50_state",
        "igtf_enabled",
        "igtf_rate",
        "reconciliation_tolerance",
    )
    def _check_igtf_configuration(self):
        for device in self:
            if device.model == "hka112" and device.flag_21 == "30":
                raise ValidationError(_("El manual indica que HKA-112 no admite Flag 21=30."))
            if device.model == "hka112" and device.flag_63 in ("16", "17", "18", "19"):
                raise ValidationError(_("HKA-112 no documenta Flag 63=16–19."))
            if device.model == "hka112" and device.flag_50_state == "01":
                raise ValidationError(
                    _("El manual no documenta Flag 50/medios de divisa 20–24 para HKA-112.")
                )
            if device.igtf_enabled and device.flag_50_state != "01":
                raise ValidationError(
                    _("Para habilitar IGTF, el Flag 50 debe estar verificado en 01.")
                )
            if device.igtf_enabled and device.igtf_rate <= 0:
                raise ValidationError(_("Configure la tasa IGTF vigente antes de habilitarla."))
            if device.reconciliation_tolerance < 0:
                raise ValidationError(_("La tolerancia de redondeo no puede ser negativa."))

    def fiscal_payment_limit(self):
        self.ensure_one()
        return 24 if self.model == "hka80" else 16

    def action_check_bridge(self):
        self.ensure_one()
        if not (
            self.env.user.has_group("point_of_sale.group_pos_manager")
            or self.env.user.has_group("base.group_system")
        ):
            raise AccessError(_("Solo un gerente puede probar el puente de impresoras."))
        result = bridge_request(self, "GET", "/v1/health", timeout=5)
        simulation = bool(result.get("simulation_mode", True))
        message = (
            _("Puente accesible en modo simulación. No se consultó ni imprimió la fiscal.")
            if simulation
            else _("Puente accesible. Esta comprobación no envió comandos a la fiscal.")
        )
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Puente fiscal"),
                "message": message,
                "type": "success",
                "sticky": False,
            },
        }

    def action_check_fiscal_status(self):
        self.ensure_one()
        if not (
            self.env.user.has_group("point_of_sale.group_pos_manager")
            or self.env.user.has_group("base.group_system")
        ):
            raise AccessError(_("Solo un gerente puede consultar el estado de la fiscal."))
        device = self.sudo()
        result = bridge_request(
            self,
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
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Estado TFHKA"),
                "message": result.get("message") or _("No se recibió estado."),
                "type": "success" if result.get("ok") else "warning",
                "sticky": True,
            },
        }


class PosFiscalTaxMap(models.Model):
    _name = "pos.fiscal.tax.map"
    _description = "Mapeo de impuesto Odoo a tasa fiscal TFHKA"
    _check_company_auto = True

    device_id = fields.Many2one(
        "pos.fiscal.device", required=True, ondelete="cascade", check_company=True
    )
    company_id = fields.Many2one(
        related="device_id.company_id", store=True, readonly=True, index=True
    )
    tax_id = fields.Many2one(
        "account.tax",
        required=True,
        ondelete="restrict",
        check_company=True,
        domain="[('company_id', '=', company_id), ('amount_type', '=', 'percent')]",
    )
    fiscal_slot = fields.Selection(
        [
            ("exempt", "Exento"),
            ("rate1", "Tasa 1 — General"),
            ("rate2", "Tasa 2 — Reducida"),
            ("rate3", "Tasa 3 — Adicional/percibido según modelo"),
            ("rate4", "Tasa 4 — Percibido (HKA-80)"),
        ],
        required=True,
        string="Tasa de la impresora",
    )
    fiscal_rate = fields.Float(
        string="Tasa programada en la impresora (%)",
        digits=(5, 2),
        required=True,
    )
    tax_mode = fields.Selection(
        [("included", "Impuesto incluido en precio"), ("excluded", "Impuesto excluido")],
        required=True,
        default="excluded",
        string="Modo fiscal",
        help="Debe concordar con la configuración del impuesto en la impresora.",
    )

    _device_tax_unique = models.Constraint(
        "unique(device_id, tax_id)",
        "Cada impuesto solo puede tener un mapeo por impresora.",
    )

    @api.constrains("device_id", "tax_id", "fiscal_slot", "fiscal_rate")
    def _check_tax_mapping(self):
        for mapping in self:
            if mapping.tax_id.amount_type != "percent":
                raise ValidationError(_("Solo se pueden mapear impuestos porcentuales TFHKA."))
            if mapping.fiscal_rate < 0 or mapping.fiscal_rate > 99.99:
                raise ValidationError(_("La tasa fiscal debe estar entre 0 y 99,99 %."))
            if mapping.fiscal_slot == "exempt" and mapping.tax_id.amount != 0:
                raise ValidationError(_("Solo un impuesto de 0 % puede mapearse como exento."))
            if mapping.fiscal_slot == "rate4" and mapping.device_id.model != "hka80":
                raise ValidationError(_("La Tasa 4 solo está documentada para HKA-80."))
            if (
                mapping.tax_id.company_id
                and mapping.tax_id.company_id != mapping.device_id.company_id
            ):
                raise ValidationError(
                    _("El impuesto y la impresora deben pertenecer a la misma compañía.")
                )
