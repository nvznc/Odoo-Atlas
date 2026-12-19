from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

# Precisión de las tasas de cambio y de los importes de costo/precio calculados.
RATE_DIGITS = (12, 6)
AMOUNT_DIGITS = (16, 6)
# El POS venezolano exige VEF; se acepta VES como alternativa en instalaciones
# que solo tengan activa esa moneda.
BCV_CURRENCY_CODES = ("VEF", "VES")


class ProductCustomMarginMixin(models.AbstractModel):
    """Tasas de cambio y margen financiero compartidos por compras y facturas."""

    _name = "product.custom.margin.mixin"
    _description = "Tasas y margen financiero para compras y facturas (Venezuela)"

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
    margin_percent = fields.Float(
        string="Ganancia financiera (%)",
        digits=(16, 2),
        default=0.0,
        copy=True,
        help="Margen financiero sobre el precio final de venta (con IVA incluido).\n"
        "No es un recargo al costo.\n"
        "Precio final = Costo ajustado / (1 - Ganancia / 100).\n"
        "Debe ser menor a 100 %.",
    )

    # ------------------------------------------------------------------
    # Validaciones
    # ------------------------------------------------------------------
    @api.constrains("margin_binance_rate", "margin_bcv_rate", "margin_percent")
    def _check_margin_values(self):
        """Rechaza tasas negativas y una ganancia financiera de 100 % o más."""
        for record in self:
            if record.margin_binance_rate < 0 or record.margin_bcv_rate < 0:
                raise ValidationError(_("Las tasas Binance y BCV no pueden ser negativas."))
            if record.margin_percent >= 100:
                raise ValidationError(
                    _(
                        "La ganancia financiera debe ser menor a 100 % para poder "
                        "calcular el precio de venta."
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
        """Indica si el documento tiene todo lo necesario para calcular precios."""
        self.ensure_one()
        return bool(
            self.company_id
            and self.company_id.currency_id.name == "USD"
            and self.margin_binance_rate > 0
            and self.margin_bcv_rate > 0
            and self.margin_percent < 100
        )

    def _check_margin_inputs_ready(self):
        """Valida las entradas del cálculo y lanza un error explicativo."""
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
        if self.margin_percent >= 100:
            missing.append(_("Ganancia financiera menor a 100 %"))
        if missing:
            raise UserError(_("Complete los datos del cálculo de venta: %s.") % ", ".join(missing))

    @api.model
    def _margin_sale_price_from_cost(self, cost_usd, binance_rate, bcv_rate, margin_percent):
        """Calcula el precio final de venta (con IVA incluido) en USD.

        Fórmula:
            Costo ajustado = Costo USD * Tasa Binance / Tasa BCV
            Precio final   = Costo ajustado / (1 - Ganancia / 100)

        Al aplicarlo, el producto queda con ese precio de lista y con su impuesto
        de venta configurado como IVA incluido para que el POS cobre ese precio
        final. Devuelve ``0.0`` si la tasa BCV no es válida.
        """
        if not bcv_rate or bcv_rate <= 0:
            return 0.0
        adjusted_cost = (cost_usd or 0.0) * (binance_rate or 0.0) / bcv_rate
        price = self.env["product.template"]._price_from_margin(
            adjusted_cost, margin_percent or 0.0
        )
        return price or 0.0

    def _margin_group_product_costs(self, entries):
        """Agrupa ``(producto, cantidad, costo)`` por producto con costo promedio."""
        buckets = {}
        for product, quantity, cost in entries:
            if not product or not quantity or quantity <= 0 or not cost or cost <= 0:
                continue
            bucket = buckets.setdefault(
                product.id,
                {"product": product, "value": 0.0, "quantity": 0.0},
            )
            bucket["value"] += cost * quantity
            bucket["quantity"] += quantity
        return [
            (bucket["product"], bucket["value"] / bucket["quantity"]) for bucket in buckets.values()
        ]

    def _margin_apply_product_costs(self, entries, grouped=None):
        """Actualiza costo y precio final de los productos indicados.

        ``entries`` es una lista de tuplas ``(producto, cantidad, costo_unitario)``.
        Si un producto aparece varias veces se usa su costo promedio ponderado por
        cantidad. ``grouped`` permite reutilizar la agrupación ya calculada.
        Devuelve la cantidad de productos actualizados.
        """
        self.ensure_one()
        grouped = grouped if grouped is not None else self._margin_group_product_costs(entries)
        updated = 0
        for product, cost in grouped:
            sale_price = self._margin_sale_price_from_cost(
                cost,
                self.margin_binance_rate,
                self.margin_bcv_rate,
                self.margin_percent,
            )
            product = product.with_company(self.company_id)
            product._apply_margin_cost_and_price(cost, sale_price)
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
