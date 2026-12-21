from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_compare, float_round

# Precisión de las tasas de cambio y de los importes de costo/precio calculados.
RATE_DIGITS = (12, 6)
AMOUNT_DIGITS = (16, 6)
# Contexto usado al materializar el descuento global en las líneas.
CTX_GLOBAL_SYNC = "product_custom_margin_global_sync"
# Parámetro opcional de porcentaje máximo para usuarios sin rol gerente.
MAX_GLOBAL_DISCOUNT_PARAM = "product_custom_margin.max_global_discount_percent"
GLOBAL_DISCOUNT_TYPES = [("percent", "Porcentaje (%)"), ("amount", "Monto fijo")]
# El POS venezolano exige VEF; se acepta VES como alternativa en instalaciones
# que solo tengan activa esa moneda.
BCV_CURRENCY_CODES = ("VEF", "VES")
MARGIN_LINE_FIELDS = frozenset(
    {
        "margin_unit_cost_usd",
        "margin_gain_percent",
        "margin_sale_price_usd",
        "margin_tax_percent",
        "margin_tax_amount_usd",
        "margin_final_price_usd",
    }
)


class ProductCustomMarginMixin(models.AbstractModel):
    """Tasas de cambio compartidas por órdenes de compra y facturas de proveedor."""

    _name = "product.custom.margin.mixin"
    _description = "Tasas Binance/BCV para compras y facturas (Venezuela)"

    margin_binance_rate = fields.Float(
        string="Tasa Binance USDT (Bs)",
        digits=RATE_DIGITS,
        default=0.0,
        copy=True,
        help="Precio manual de 1 USDT en bolívares (por ejemplo, el promedio P2P "
        "de compra de Binance).\n"
        "Se usa para convertir el costo en USD al costo de reposición en bolívares.",
    )
    margin_bcv_rate = fields.Float(
        string="Tasa BCV (Bs/USD)",
        digits=RATE_DIGITS,
        default=lambda self: self._default_margin_bcv_rate(),
        copy=True,
        help="Tasa oficial BCV: bolívares por 1 USD.\n"
        "Se toma de la última tasa VEF/VES registrada en Odoo y puede editarse. "
        "Pulse 'Recargar BCV' para leer nuevamente la tasa guardada.",
    )
    margin_bcv_rate_date = fields.Date(
        string="Fecha tasa BCV",
        default=lambda self: self._default_margin_bcv_rate_date(),
        copy=True,
        help="Fecha de la tasa BCV utilizada en este documento.",
    )
    margin_bcv_rate_source = fields.Selection(
        selection=[("bcv", "BCV"), ("manual", "Manual")],
        string="Origen tasa BCV",
        default=lambda self: self._default_margin_bcv_rate_source(),
        copy=True,
        help="BCV: obtenida desde el módulo currency_rate_bcv.\n"
        "Manual: cargada o editada manualmente en Odoo.",
    )
    margin_global_discount_type = fields.Selection(
        selection=GLOBAL_DISCOUNT_TYPES,
        string="Tipo de descuento global",
        default="percent",
        copy=True,
        tracking=True,
        help="Porcentaje: descuento porcentual para todo el documento.\n"
        "Monto fijo: importe antes de IVA en la moneda del documento, repartido "
        "proporcionalmente entre las líneas de producto.",
    )
    margin_global_discount_value = fields.Float(
        string="Descuento global",
        digits=(16, 2),
        default=0.0,
        copy=True,
        tracking=True,
        help="Valor del descuento global. Si el tipo es porcentaje debe ser menor a 100; "
        "si es monto fijo se expresa en la moneda del documento y debe ser menor a la "
        "base neta de las líneas. Se aplica después del descuento de línea y antes del IVA.",
    )
    margin_global_discount_amount = fields.Float(
        string="Descuento global (monto)",
        digits=AMOUNT_DIGITS,
        compute="_compute_margin_global_discount_amount",
        help="Monto estimado del descuento global en la moneda del documento.",
    )
    margin_global_discount_applied_type = fields.Selection(
        selection=GLOBAL_DISCOUNT_TYPES,
        string="Tipo de descuento global aplicado",
        copy=True,
        readonly=True,
    )
    margin_global_discount_applied_value = fields.Float(
        string="Descuento global aplicado",
        digits=(16, 2),
        default=0.0,
        copy=True,
        readonly=True,
    )
    margin_global_discount_is_pending = fields.Boolean(
        string="Descuento global pendiente",
        compute="_compute_margin_global_discount_is_pending",
        help="Hay un descuento global escrito que no coincide con el aplicado en las líneas. "
        "Pulse Aplicar descuento global o Quitar descuento antes de confirmar/validar.",
    )
    margin_global_discount_reason = fields.Char(
        string="Motivo del descuento (opcional)",
        copy=True,
        tracking=True,
        help="Motivo comercial del descuento global, para auditoría.",
    )

    # ------------------------------------------------------------------
    # Validaciones
    # ------------------------------------------------------------------
    @api.constrains("margin_binance_rate", "margin_bcv_rate")
    def _check_margin_values(self):
        """Rechaza tasas Binance o BCV negativas."""
        for record in self:
            if record.margin_binance_rate < 0 or record.margin_bcv_rate < 0:
                raise ValidationError(_("Las tasas Binance y BCV no pueden ser negativas."))

    @api.constrains("margin_global_discount_type", "margin_global_discount_value")
    def _check_margin_global_discount_values(self):
        """Rechaza valores negativos y porcentajes globales de 100 % o más."""
        for record in self:
            if not record._margin_global_discount_applies_to_document():
                continue
            value = record.margin_global_discount_value or 0.0
            if value < 0:
                raise ValidationError(_("El descuento global no puede ser negativo."))
            if record.margin_global_discount_type == "percent" and value >= 100:
                raise ValidationError(
                    _(
                        "El porcentaje de descuento global debe ser menor a 100 %. "
                        "Para un descuento total use una nota de crédito."
                    )
                )

    # ------------------------------------------------------------------
    # Descuento global
    # ------------------------------------------------------------------
    def _margin_global_discount_applies_to_document(self):
        """Indica si el documento admite descuento global (cada modelo lo concreta)."""
        return True

    def _margin_get_global_discount_lines(self):
        """Devuelve las líneas de producto elegibles para el descuento global."""
        raise NotImplementedError

    def _margin_get_global_discount_base_amount(self):
        """Devuelve la base neta (sin IVA y después del descuento original)."""
        self.ensure_one()
        return sum(
            line._margin_global_discount_base()
            for line in self._margin_get_global_discount_lines()
            if line._margin_global_discount_base() > 0
        )

    def _margin_global_discount_currency(self):
        """Moneda del documento usada para redondear el descuento global."""
        self.ensure_one()
        return self.currency_id or self.company_id.currency_id or self.env.company.currency_id

    def _compute_margin_global_discount_amount(self):
        """Calcula el monto estimado del descuento global en la moneda del documento."""
        for record in self:
            value = max(record.margin_global_discount_value or 0.0, 0.0)
            if record.margin_global_discount_type == "percent":
                amount = (
                    record._margin_get_global_discount_base_amount() * min(value, 100.0) / 100.0
                )
            else:
                amount = value
            record.margin_global_discount_amount = record._margin_global_discount_currency().round(
                amount
            )

    def _compute_margin_global_discount_is_pending(self):
        """Detecta un descuento escrito que no coincide con lo aplicado en las líneas."""
        for record in self:
            if not record._margin_global_discount_applies_to_document():
                record.margin_global_discount_is_pending = False
                continue
            value = float_round(record.margin_global_discount_value or 0.0, precision_digits=2)
            applied = float_round(
                record.margin_global_discount_applied_value or 0.0, precision_digits=2
            )
            if applied <= 0:
                record.margin_global_discount_is_pending = value > 0
                continue
            pending = (
                record.margin_global_discount_type != record.margin_global_discount_applied_type
                or abs(value - applied) > 0.01
            )
            if not pending:
                pending = any(
                    (line.margin_global_discount_applied_percent or 0.0) <= 0
                    for line in record._margin_get_global_discount_lines()
                    if line._margin_global_discount_base() > 0
                )
            record.margin_global_discount_is_pending = pending

    def _margin_check_global_discount_editable(self):
        """Valida que el documento permita aplicar o quitar el descuento global."""
        return

    def _margin_check_global_discount_limit(self, value, total_base):
        """Aplica el límite opcional de porcentaje global para usuarios no gerentes."""
        if (self.margin_global_discount_type or "percent") == "percent":
            effective_percent = value
        else:
            effective_percent = value / total_base * 100.0 if total_base else 0.0
        param = (
            self.env["ir.config_parameter"]
            .sudo()
            .get_param(MAX_GLOBAL_DISCOUNT_PARAM, default=False)
        )
        if not param:
            return
        try:
            max_percent = float(param)
        except (TypeError, ValueError):
            return
        if max_percent <= 0 or effective_percent <= max_percent + 1e-6:
            return
        user = self.env.user
        if user.has_group("purchase.group_purchase_manager") or user.has_group(
            "account.group_account_manager"
        ):
            return
        raise UserError(
            _(
                "El descuento global de %(value)s %% supera el máximo permitido de "
                "%(limit)s %% para su usuario. Solicite a un gerente de compras o "
                "contabilidad que lo aplique.",
                value=f"{effective_percent:.2f}",
                limit=f"{max_percent:.2f}",
            )
        )

    def _margin_global_discount_precision(self):
        """Precisión decimal configurada para el campo Descuento de Odoo."""
        return self.env["decimal.precision"].precision_get("Discount") or 2

    def _margin_global_discount_percents(self, lines, total_base, value):
        """Calcula el porcentaje global efectivo que corresponde a cada línea."""
        precision = self._margin_global_discount_precision()
        dtype = self.margin_global_discount_type or "percent"
        if dtype == "percent":
            return {line.id: float_round(value, precision_digits=precision) for line in lines}
        # Monto fijo antes de IVA repartido proporcional al neto de cada línea.
        raw_percent = value / total_base * 100.0
        max_percent = 100.0 - 10.0 ** (-precision)
        base_percent = min(float_round(raw_percent, precision_digits=precision), max_percent)
        percents = {line.id: base_percent for line in lines}
        # Ajusta el residuo de redondeo en la última línea elegible.
        actual = sum(
            line._margin_global_discount_base() * percents[line.id] / 100.0 for line in lines
        )
        diff = value - actual
        last_line = lines[-1]
        last_base = last_line._margin_global_discount_base()
        if last_base > 0 and abs(diff) > 0.000001:
            adjusted = float_round(
                base_percent + diff / last_base * 100.0,
                precision_digits=precision,
            )
            percents[last_line.id] = max(0.0, min(adjusted, max_percent))
        return percents

    def _margin_apply_global_discount(self):
        """Materializa el descuento global en el descuento de cada línea de producto."""
        self.ensure_one()
        self._margin_check_global_discount_editable()
        if not self._margin_global_discount_applies_to_document():
            raise UserError(
                _("El descuento global solo aplica a órdenes de compra y facturas de proveedor.")
            )
        precision = self._margin_global_discount_precision()
        dtype = self.margin_global_discount_type or "percent"
        value = float_round(self.margin_global_discount_value or 0.0, precision_digits=precision)
        if value <= 0:
            raise UserError(_("Indique un descuento global mayor a cero antes de aplicarlo."))
        lines = [
            line
            for line in self._margin_get_global_discount_lines()
            if line._margin_global_discount_base() > 0
        ]
        if not lines:
            raise UserError(
                _("No hay líneas de producto con importe mayor a cero para aplicar el descuento.")
            )
        total_base = sum(line._margin_global_discount_base() for line in lines)
        if dtype == "percent":
            if value >= 100:
                raise UserError(_("El porcentaje de descuento global debe ser menor a 100 %."))
        elif value >= total_base:
            raise UserError(
                _(
                    "El monto fijo del descuento global (%(value)s) debe ser menor a la base "
                    "neta de las líneas (%(base)s).",
                    value=value,
                    base=total_base,
                )
            )
        self._margin_check_global_discount_limit(value, total_base)
        percents = self._margin_global_discount_percents(lines, total_base, value)
        for line in lines:
            line._margin_apply_global_percent(percents[line.id])
        self.write(
            {
                "margin_global_discount_type": dtype,
                "margin_global_discount_value": value,
                "margin_global_discount_applied_type": dtype,
                "margin_global_discount_applied_value": value,
            }
        )
        return len(lines)

    def _margin_remove_global_discount(self):
        """Restaura el descuento original de cada línea y limpia el descuento global."""
        self.ensure_one()
        self._margin_check_global_discount_editable()
        lines = self._margin_get_global_discount_lines()
        restored = len(
            lines.filtered(lambda line: (line.margin_global_discount_applied_percent or 0) > 0)
        )
        lines._margin_restore_global_discount()
        self.write(
            {
                "margin_global_discount_value": 0.0,
                "margin_global_discount_applied_type": False,
                "margin_global_discount_applied_value": 0.0,
            }
        )
        return restored

    def action_apply_global_discount(self):
        """Botón: aplica el descuento global escrito en la cabecera."""
        self.ensure_one()
        count = self._margin_apply_global_discount()
        return self._margin_notify(
            _(
                "Descuento global aplicado en %(count)s línea(s) de producto.",
                count=count,
            )
        )

    def action_remove_global_discount(self):
        """Botón: quita el descuento global y restaura el descuento original."""
        self.ensure_one()
        count = self._margin_remove_global_discount()
        return self._margin_notify(
            _(
                "Descuento global quitado; se restauró el descuento original en "
                "%(count)s línea(s).",
                count=count,
            )
        )

    def _margin_check_global_discount_pending(self):
        """Bloquea confirmación/validación si hay un descuento global sin aplicar o pendiente."""
        for record in self:
            if record.margin_global_discount_is_pending:
                raise UserError(
                    _(
                        "El documento %(doc)s tiene un descuento global pendiente de aplicar. "
                        "Pulse 'Aplicar descuento global' o 'Quitar descuento' antes de continuar.",
                        doc=record.display_name,
                    )
                )

    # ------------------------------------------------------------------
    # Tasa BCV
    # ------------------------------------------------------------------
    @api.model
    def _get_bcv_currency(self):
        """Devuelve la moneda activa usada para la tasa BCV (VEF o VES)."""
        currencies = self.env["res.currency"].sudo().with_context(active_test=False)
        for code in BCV_CURRENCY_CODES:
            currency = currencies.search([("name", "=", code)], limit=1)
            if currency and currency.active:
                return currency
        return currencies.browse()

    @api.model
    def _get_bcv_rate_data(self, company=None, date=None):
        """Lee la última tasa BCV guardada en Odoo para ``company`` y ``date``.

        Devuelve un diccionario con ``rate`` (Bs por USD), ``date`` (fecha de la
        tasa) y ``source`` (``bcv`` o ``manual``). Si no hay tasa devuelve
        ``rate = 0.0``.
        """
        company = company or self.env.company
        empty = {"rate": 0.0, "date": False, "source": False}
        currency = self._get_bcv_currency()
        if not currency:
            return empty
        date = date or fields.Date.context_today(self)
        rate = (
            self.env["res.currency.rate"]
            .sudo()
            .search(
                [
                    ("currency_id", "=", currency.id),
                    ("company_id", "in", [False, company.root_id.id]),
                    ("name", "<=", date),
                ],
                order="name desc, id desc",
                limit=1,
            )
        )
        if not rate:
            return empty
        source = "manual"
        if "source" in rate._fields and rate.source:
            source = rate.source
        return {
            "rate": rate.company_rate or 0.0,
            "date": rate.name,
            "source": source,
        }

    @api.model
    def _default_margin_bcv_rate(self):
        """Tasa BCV vigente para la compañía actual."""
        return self._get_bcv_rate_data()["rate"]

    @api.model
    def _default_margin_bcv_rate_date(self):
        """Fecha de la tasa BCV vigente para la compañía actual."""
        return self._get_bcv_rate_data()["date"]

    @api.model
    def _default_margin_bcv_rate_source(self):
        """Origen de la tasa BCV vigente para la compañía actual."""
        return self._get_bcv_rate_data()["source"]

    def _get_margin_rate_date(self):
        """Fecha del documento usada para buscar la tasa BCV."""
        self.ensure_one()
        return fields.Date.context_today(self)

    def action_refresh_margin_bcv_rate(self):
        """Recarga en el documento la última tasa BCV guardada en Odoo."""
        self.ensure_one()
        data = self._get_bcv_rate_data(self.company_id, self._get_margin_rate_date())
        self.write(
            {
                "margin_bcv_rate": data["rate"],
                "margin_bcv_rate_date": data["date"],
                "margin_bcv_rate_source": data["source"],
            }
        )
        if not data["rate"]:
            return self._margin_notify(
                _(
                    "No hay una tasa BCV (VEF/VES) registrada para la compañía y fecha. "
                    "Actualícela en Contabilidad > Configuración > Divisas o cárguela manualmente."
                ),
                "warning",
            )
        return True

    # ------------------------------------------------------------------
    # Cálculo y aplicación
    # ------------------------------------------------------------------
    def _margin_can_apply(self):
        """Indica si el documento tiene compañía USD y ambas tasas válidas."""
        self.ensure_one()
        return bool(
            self.company_id
            and self.company_id.currency_id.name == "USD"
            and self.margin_binance_rate > 0
            and self.margin_bcv_rate > 0
        )

    def _check_margin_inputs_ready(self):
        """Valida compañía y tasas del documento, con error explicativo."""
        self.ensure_one()
        if not self.company_id or self.company_id.currency_id.name != "USD":
            raise UserError(
                _(
                    "La moneda base de la compañía debe ser USD para calcular el precio "
                    "de venta con tasa Binance y tasa BCV."
                )
            )
        missing = []
        if self.margin_binance_rate <= 0:
            missing.append(_("Tasa Binance USDT (Bs) mayor a cero"))
        if self.margin_bcv_rate <= 0:
            missing.append(_("Tasa BCV (Bs/USD) mayor a cero"))
        if missing:
            raise UserError(_("Complete los datos del cálculo de venta: %s.") % ", ".join(missing))

    @api.model
    def _margin_sale_price_from_cost(self, cost_usd, binance_rate, bcv_rate, margin_percent):
        """Calcula el precio de venta (base sin IVA) con margen financiero.

        Fórmula:
            Costo ajustado = Costo USD * Tasa Binance / Tasa BCV
            Precio venta   = Costo ajustado / (1 - Ganancia / 100)

        Devuelve ``0.0`` si la tasa BCV no es válida o la ganancia es >= 100 %.
        """
        if not bcv_rate or bcv_rate <= 0:
            return 0.0
        adjusted_cost = (cost_usd or 0.0) * (binance_rate or 0.0) / bcv_rate
        price = self.env["product.template"]._price_from_margin(
            adjusted_cost, margin_percent or 0.0
        )
        return price or 0.0

    def _margin_group_product_costs(self, entries):
        """Agrupa líneas por producto con costo, precio y tasa IVA ponderados.

        Cada entrada es un diccionario con ``product``, ``quantity``, ``cost``,
        ``sale_price`` y ``tax_percent``. Devuelve una lista de diccionarios con
        los valores promedio ponderados por cantidad para cada producto.
        """
        buckets = {}
        for entry in entries:
            product = entry.get("product")
            quantity = entry.get("quantity") or 0.0
            cost = entry.get("cost") or 0.0
            sale_price = entry.get("sale_price") or 0.0
            if not product or quantity <= 0 or cost <= 0 or sale_price <= 0:
                continue
            bucket = buckets.setdefault(
                product.id,
                {
                    "product": product,
                    "quantity": 0.0,
                    "cost_value": 0.0,
                    "sale_value": 0.0,
                    "tax_value": 0.0,
                },
            )
            bucket["quantity"] += quantity
            bucket["cost_value"] += cost * quantity
            bucket["sale_value"] += sale_price * quantity
            bucket["tax_value"] += (entry.get("tax_percent") or 0.0) * quantity
        return [
            {
                "product": bucket["product"],
                "cost": bucket["cost_value"] / bucket["quantity"],
                "sale_price": bucket["sale_value"] / bucket["quantity"],
                "tax_percent": bucket["tax_value"] / bucket["quantity"],
            }
            for bucket in buckets.values()
        ]

    def _margin_apply_product_costs(self, entries, grouped=None):
        """Actualiza costo, precio de venta e IVA de los productos indicados.

        ``entries`` contiene una entrada por línea de producto. Si un producto
        aparece varias veces se usan valores promedio ponderados por cantidad.
        ``grouped`` permite reutilizar la agrupación ya calculada. Devuelve la
        cantidad de productos actualizados.
        """
        self.ensure_one()
        grouped = grouped if grouped is not None else self._margin_group_product_costs(entries)
        updated = 0
        for group in grouped:
            product = group["product"].with_company(self.company_id)
            product._apply_margin_cost_and_price(
                group["cost"], group["sale_price"], group["tax_percent"]
            )
            updated += 1
        return updated

    def _margin_notify(self, message, notification_type="success"):
        """Devuelve una notificación cliente que además recarga el formulario."""
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Margen y precio de venta"),
                "message": message,
                "type": notification_type,
                "sticky": False,
                "next": {"type": "ir.actions.client", "tag": "reload"},
            },
        }


class ProductCustomMarginLineMixin(models.AbstractModel):
    """Campos editables y cálculo bidireccional por línea de compra o factura."""

    _name = "product.custom.margin.line.mixin"
    _description = "Cálculo de costo, ganancia, precio de venta, IVA y precio final"

    margin_unit_cost_usd = fields.Float(
        string="Costo unitario (USD)",
        digits=AMOUNT_DIGITS,
        default=0.0,
        help="Costo neto por unidad del producto en USD (moneda de la compañía).\n"
        "Se propone desde el precio de la línea con descuento y sin impuestos, "
        "pero puede editarlo. Este es el costo que se aplica a Inventario.",
    )
    margin_gain_percent = fields.Float(
        string="% de ganancia",
        digits=(16, 2),
        default=0.0,
        help="Margen financiero sobre el precio de venta (sin IVA).\n"
        "No es un recargo al costo.\n"
        "Precio de venta = Costo ajustado / (1 - % de ganancia / 100).\n"
        "Debe ser menor a 100 %.",
    )
    margin_sale_price_usd = fields.Float(
        string="Precio de venta",
        digits=AMOUNT_DIGITS,
        default=0.0,
        help="Precio de venta unitario en USD sin IVA, redondeado a la moneda.\n"
        "Es el precio de lista que se aplica al producto y que el POS toma como base "
        "antes de sumar el IVA.",
    )
    margin_tax_percent = fields.Float(
        string="IVA (%)",
        digits=(16, 2),
        default=0.0,
        help="Porcentaje de IVA de venta aplicable al producto en la compañía.\n"
        "Al aplicar se asigna al producto el impuesto de venta equivalente con IVA "
        "excluido (el POS suma este IVA sobre el precio de venta).",
    )
    margin_tax_amount_usd = fields.Float(
        string="IVA (USD)",
        digits=AMOUNT_DIGITS,
        default=0.0,
        help="Monto unitario del IVA de venta en USD: Precio de venta × IVA %.",
    )
    margin_final_price_usd = fields.Float(
        string="Precio final",
        digits=AMOUNT_DIGITS,
        default=0.0,
        help="Precio final unitario que paga el cliente: Precio de venta + IVA.\n"
        "Si lo modifica, se recalcula el precio de venta y el % de ganancia.",
    )
    margin_onchange_guard = fields.Char(
        store=False,
        copy=False,
        readonly=True,
        help="Campo técnico no almacenado para evitar onchanges recursivos.",
    )
    margin_global_discount_original = fields.Float(
        string="Descuento original de línea (%)",
        digits=(16, 2),
        default=0.0,
        copy=True,
        readonly=True,
        help="Descuento de línea anterior a la aplicación del descuento global. "
        "Permite recalcular y restaurar sin acumular descuentos.",
    )
    margin_global_discount_applied_percent = fields.Float(
        string="Descuento global aplicado en la línea (%)",
        digits=(16, 2),
        default=0.0,
        copy=True,
        readonly=True,
        help="Porcentaje de descuento global aplicado a esta línea (0 si no tiene).",
    )

    # ------------------------------------------------------------------
    # Métodos que implementa cada modelo concreto
    # ------------------------------------------------------------------
    def _margin_get_company(self):
        """Devuelve la compañía del documento (implementado en cada modelo)."""
        raise NotImplementedError

    def _margin_get_rates(self):
        """Devuelve ``(tasa_binance, tasa_bcv)`` del documento."""
        raise NotImplementedError

    def _get_margin_default_cost_usd(self):
        """Costo unitario USD sugerido desde el precio del documento."""
        raise NotImplementedError

    def _margin_get_sync_context(self):
        """Contexto interno para escrituras de recálculo sin reentrada."""
        return {"product_custom_margin_line_sync": True}

    def _margin_global_discount_precision(self):
        """Precisión decimal del campo Descuento de Odoo."""
        return self.env["decimal.precision"].precision_get("Discount") or 2

    @api.model
    def _margin_combine_discounts(self, original, global_percent):
        """Combina descuento de línea y global de forma multiplicativa."""
        precision = self.env["decimal.precision"].precision_get("Discount") or 2
        original = max(original or 0.0, 0.0)
        global_percent = max(global_percent or 0.0, 0.0)
        combined = 100.0 * (1.0 - (1.0 - original / 100.0) * (1.0 - global_percent / 100.0))
        return float_round(combined, precision_digits=precision)

    def _margin_global_discount_base(self):
        """Calcula la base neta de la línea tras el descuento original y antes del global."""
        self.ensure_one()
        if self._margin_global_discount_applicable():
            applied = self.margin_global_discount_applied_percent or 0.0
            subtotal = self.price_subtotal or 0.0
            factor = 1.0 - applied / 100.0
            if applied > 0 and factor > 0:
                subtotal = subtotal / factor
            return subtotal
        return 0.0

    def _margin_global_discount_applicable(self):
        """Indica si la línea es una línea de producto elegible (cada modelo lo concreta)."""
        return bool(self.product_id)

    def _margin_apply_global_percent(self, global_percent):
        """Aplica el descuento global a la línea conservando el descuento original."""
        precision = self._margin_global_discount_precision()
        for line in self:
            applied = line.margin_global_discount_applied_percent or 0.0
            if applied > 0:
                original = line.margin_global_discount_original or 0.0
            else:
                original = line.discount or 0.0
            original = float_round(original, precision_digits=precision)
            global_percent = float_round(global_percent or 0.0, precision_digits=precision)
            combined = line._margin_combine_discounts(original, global_percent)
            line.with_context(**{CTX_GLOBAL_SYNC: True}).write(
                {
                    "discount": combined,
                    "margin_global_discount_original": original,
                    "margin_global_discount_applied_percent": global_percent,
                }
            )

    def _margin_restore_global_discount(self):
        """Restaura el descuento original de la línea y quita la marca de global."""
        precision = self._margin_global_discount_precision()
        for line in self:
            if (line.margin_global_discount_applied_percent or 0.0) <= 0:
                continue
            original = float_round(
                line.margin_global_discount_original or 0.0, precision_digits=precision
            )
            line.with_context(**{CTX_GLOBAL_SYNC: True}).write(
                {
                    "discount": original,
                    "margin_global_discount_applied_percent": 0.0,
                }
            )

    def _margin_reapply_global_discount_if_needed(self, vals):
        """Reaplica el global si otro proceso o el usuario reescribió el descuento de línea.

        Odoo puede recalcular el descuento de línea al cambiar producto, cantidad o
        proveedor. Si la línea tiene un descuento global aplicado, el nuevo valor se
        toma como descuento original y se vuelve a combinar con el global.
        """
        recalc_fields = {
            "discount",
            "product_id",
            "product_qty",
            "quantity",
            "price_unit",
            "tax_ids",
            "product_uom_id",
            "currency_id",
        }
        if not (recalc_fields & set(vals)):
            return
        precision = self._margin_global_discount_precision()
        for line in self:
            applied = line.margin_global_discount_applied_percent or 0.0
            if applied <= 0:
                continue
            original = line.margin_global_discount_original or 0.0
            expected = line._margin_combine_discounts(original, applied)
            if float_compare(line.discount or 0.0, expected, precision_digits=precision) == 0:
                continue
            new_original = float_round(line.discount or 0.0, precision_digits=precision)
            combined = line._margin_combine_discounts(new_original, applied)
            line.with_context(**{CTX_GLOBAL_SYNC: True}).write(
                {
                    "discount": combined,
                    "margin_global_discount_original": new_original,
                }
            )

    def _get_margin_default_tax_percent(self):
        """Porcentaje de IVA de venta del producto para la compañía del documento."""
        self.ensure_one()
        company = self._margin_get_company()
        product = self.product_id
        if not company or not product:
            return 0.0
        taxes = product.taxes_id.filtered(
            lambda tax: (
                tax.type_tax_use == "sale"
                and tax.company_id == company
                and tax.amount_type == "percent"
            )
        )
        return sum(taxes.mapped("amount")) if taxes else 0.0

    def _get_margin_default_gain_percent(self):
        """Ganancia (%) actual del producto, usada al agregar una línea nueva."""
        self.ensure_one()
        product = self.product_id
        if product and "margin_percent" in product._fields:
            return product.margin_percent or 0.0
        return 0.0

    # ------------------------------------------------------------------
    # Cálculos
    # ------------------------------------------------------------------
    def _margin_round(self, value):
        """Redondea un importe a la precisión de la moneda de la compañía."""
        company = self._margin_get_company()
        currency = company.currency_id if company else self.env.company.currency_id
        return currency.round(value or 0.0)

    def _margin_adjusted_cost(self):
        """Costo unitario ajustado por la brecha Binance/BCV."""
        binance_rate, bcv_rate = self._margin_get_rates()
        if not bcv_rate or bcv_rate <= 0:
            return 0.0
        return (self.margin_unit_cost_usd or 0.0) * (binance_rate or 0.0) / bcv_rate

    @api.model
    def _margin_gain_from_sale(self, sale_price, adjusted_cost):
        """Margen financiero (%) obtenido para un precio de venta dado."""
        if not sale_price or sale_price <= 0 or not adjusted_cost or adjusted_cost <= 0:
            return 0.0
        return (sale_price - adjusted_cost) / sale_price * 100.0

    def _margin_recalc_from_gain(self):
        """Recalcula precio de venta, IVA y precio final desde costo y % ganancia."""
        for line in self:
            adjusted = line._margin_adjusted_cost()
            gain = line.margin_gain_percent or 0.0
            sale_price = 0.0
            if adjusted > 0 and gain < 100:
                sale_price = line._margin_round(adjusted / (1.0 - gain / 100.0))
            line.margin_sale_price_usd = sale_price
            tax_amount = line._margin_round(sale_price * (line.margin_tax_percent or 0.0) / 100.0)
            line.margin_tax_amount_usd = tax_amount
            line.margin_final_price_usd = line._margin_round(sale_price + tax_amount)

    def _margin_recalc_from_sale(self):
        """Recalcula ganancia, IVA y precio final desde el precio de venta."""
        for line in self:
            sale_price = line._margin_round(line.margin_sale_price_usd)
            line.margin_sale_price_usd = sale_price
            line.margin_gain_percent = line._margin_gain_from_sale(
                sale_price, line._margin_adjusted_cost()
            )
            tax_amount = line._margin_round(sale_price * (line.margin_tax_percent or 0.0) / 100.0)
            line.margin_tax_amount_usd = tax_amount
            line.margin_final_price_usd = line._margin_round(sale_price + tax_amount)

    def _margin_recalc_from_tax_percent(self):
        """Recalcula el monto de IVA y el precio final desde el % de IVA."""
        for line in self:
            sale_price = line._margin_round(line.margin_sale_price_usd)
            line.margin_sale_price_usd = sale_price
            tax_amount = line._margin_round(sale_price * (line.margin_tax_percent or 0.0) / 100.0)
            line.margin_tax_amount_usd = tax_amount
            line.margin_final_price_usd = line._margin_round(sale_price + tax_amount)

    def _margin_recalc_from_tax_amount(self):
        """Recalcula el % de IVA y el precio final desde el monto de IVA."""
        for line in self:
            sale_price = line._margin_round(line.margin_sale_price_usd)
            tax_amount = line._margin_round(line.margin_tax_amount_usd)
            line.margin_sale_price_usd = sale_price
            line.margin_tax_amount_usd = tax_amount
            line.margin_tax_percent = tax_amount / sale_price * 100.0 if sale_price > 0 else 0.0
            line.margin_final_price_usd = line._margin_round(sale_price + tax_amount)

    def _margin_recalc_from_final(self):
        """Recalcula precio de venta, IVA y ganancia desde el precio final.

        Mantiene el % de IVA: Precio de venta = Precio final / (1 + IVA % / 100).
        Luego recalcula el % de ganancia frente al costo ajustado.
        """
        for line in self:
            final_price = line._margin_round(line.margin_final_price_usd)
            tax_percent = line.margin_tax_percent or 0.0
            divisor = 1.0 + tax_percent / 100.0
            sale_price = line._margin_round(final_price / divisor) if divisor > 0 else final_price
            line.margin_final_price_usd = final_price
            line.margin_sale_price_usd = sale_price
            line.margin_tax_amount_usd = line._margin_round(final_price - sale_price)
            line.margin_gain_percent = line._margin_gain_from_sale(
                sale_price, line._margin_adjusted_cost()
            )

    def _margin_onchange_dispatch(self, source):
        """Ejecuta el recálculo del campo editado una sola vez por onchange.

        Odoo 19 reejecuta los onchange de los campos derivados que cambiaron; el
        guard evita que el precio de venta, IVA o precio final se recalienten
        entre sí y degraden la ganancia o el % de IVA.
        """
        for line in self:
            if line.margin_onchange_guard:
                continue
            line.margin_onchange_guard = "1"
            line._margin_apply_explicit({source}, is_new=False)

    def _margin_apply_explicit(self, explicit, is_new=False):
        """Aplica el recálculo según los campos editados explícitamente."""
        if "margin_final_price_usd" in explicit:
            self._margin_recalc_from_final()
            return
        if "margin_sale_price_usd" in explicit:
            self._margin_recalc_from_sale()
            return
        base_changed = bool(explicit & {"margin_unit_cost_usd", "margin_gain_percent"})
        if base_changed or (is_new and not explicit):
            self._margin_recalc_from_gain()
        elif (
            is_new
            and explicit
            and not (explicit & {"margin_sale_price_usd", "margin_final_price_usd"})
        ):
            self._margin_recalc_from_gain()
        if "margin_tax_amount_usd" in explicit:
            self._margin_recalc_from_tax_amount()
        elif "margin_tax_percent" in explicit and not base_changed:
            self._margin_recalc_from_tax_percent()

    def _margin_initialize_line(self, vals):
        """Inicializa una línea nueva con los valores explícitos o sugeridos."""
        explicit = MARGIN_LINE_FIELDS & set(vals)
        if MARGIN_LINE_FIELDS.issubset(vals):
            return
        if "margin_unit_cost_usd" not in vals:
            self.margin_unit_cost_usd = self._get_margin_default_cost_usd()
        if "margin_tax_percent" not in vals:
            self.margin_tax_percent = self._get_margin_default_tax_percent()
        if not (
            explicit & {"margin_gain_percent", "margin_sale_price_usd", "margin_final_price_usd"}
        ):
            self.margin_gain_percent = self._get_margin_default_gain_percent()
        self._margin_apply_explicit(explicit, is_new=True)

    def _margin_apply_write_defaults(self, vals, explicit, has_trigger, product_changed):
        """Completa costo, IVA y ganancia sugeridos tras un cambio de datos."""
        if not has_trigger:
            return
        if "margin_unit_cost_usd" not in vals:
            self.margin_unit_cost_usd = self._get_margin_default_cost_usd()
        if not product_changed:
            return
        if "margin_tax_percent" not in vals:
            self.margin_tax_percent = self._get_margin_default_tax_percent()
        price_fields = {
            "margin_gain_percent",
            "margin_sale_price_usd",
            "margin_final_price_usd",
            "margin_tax_amount_usd",
        }
        if not (explicit & price_fields):
            self.margin_gain_percent = self._get_margin_default_gain_percent()

    def _margin_recalc_after_write(self, explicit, has_trigger, discount_only=False):
        """Aplica el recálculo que corresponde a los campos escritos por ORM.

        Si solo cambia el descuento de compra, se recalcula el costo y se
        conserva el precio de venta; la ganancia se ajusta automáticamente con
        ``_margin_recalc_from_sale``.
        """
        margin_base_explicit = bool(explicit & {"margin_unit_cost_usd", "margin_gain_percent"})
        base_changed = margin_base_explicit or (has_trigger and not discount_only)
        price_explicit = bool(explicit & {"margin_sale_price_usd", "margin_final_price_usd"})
        if base_changed and not price_explicit:
            self._margin_recalc_from_gain()
        if "margin_final_price_usd" in explicit:
            self._margin_recalc_from_final()
            return
        if "margin_sale_price_usd" in explicit:
            self._margin_recalc_from_sale()
            return
        if discount_only and not margin_base_explicit and not price_explicit:
            self._margin_recalc_from_sale()
        if "margin_tax_amount_usd" in explicit:
            self._margin_recalc_from_tax_amount()
        elif "margin_tax_percent" in explicit:
            self._margin_recalc_from_tax_percent()

    def _margin_after_write(self, vals, trigger_fields, product_changed):
        """Recalcula una línea existente tras cambiar precio, producto o márgenes."""
        explicit = MARGIN_LINE_FIELDS & set(vals)
        changed_fields = set(vals)
        has_trigger = bool(trigger_fields & changed_fields)
        if not explicit and not has_trigger:
            return
        if MARGIN_LINE_FIELDS.issubset(vals):
            # El formulario envía el conjunto completo ya coherente tras el onchange.
            return
        discount_only = (
            "discount" in changed_fields
            and not ((trigger_fields - {"discount"}) & changed_fields)
            and not product_changed
        )
        lines = self.with_context(**self._margin_get_sync_context())
        for line in lines:
            line._margin_apply_write_defaults(vals, explicit, has_trigger, product_changed)
            line._margin_recalc_after_write(explicit, has_trigger, discount_only=discount_only)

    # ------------------------------------------------------------------
    # Validaciones
    # ------------------------------------------------------------------
    @api.constrains(
        "margin_gain_percent",
        "margin_tax_percent",
        "margin_unit_cost_usd",
        "margin_sale_price_usd",
        "margin_tax_amount_usd",
        "margin_final_price_usd",
    )
    def _check_margin_line_values(self):
        """Valida ganancia menor a 100 % y valores no negativos por línea."""
        for line in self:
            if line.margin_gain_percent >= 100:
                raise ValidationError(
                    _(
                        "El porcentaje de ganancia debe ser menor a 100 % para poder "
                        "calcular el precio de venta."
                    )
                )
            if line.margin_tax_percent < 0:
                raise ValidationError(_("El porcentaje de IVA no puede ser negativo."))
            if any(
                value < 0
                for value in (
                    line.margin_unit_cost_usd,
                    line.margin_sale_price_usd,
                    line.margin_tax_amount_usd,
                    line.margin_final_price_usd,
                )
            ):
                raise ValidationError(
                    _(
                        "El costo, el precio de venta, el IVA y el precio final no "
                        "pueden ser negativos."
                    )
                )
