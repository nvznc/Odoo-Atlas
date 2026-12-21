from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

# Precisión de las tasas de cambio y de los importes de costo/precio calculados.
RATE_DIGITS = (12, 6)
AMOUNT_DIGITS = (16, 6)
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

    # ------------------------------------------------------------------
    # Validaciones
    # ------------------------------------------------------------------
    @api.constrains("margin_binance_rate", "margin_bcv_rate")
    def _check_margin_values(self):
        """Rechaza tasas Binance o BCV negativas."""
        for record in self:
            if record.margin_binance_rate < 0 or record.margin_bcv_rate < 0:
                raise ValidationError(_("Las tasas Binance y BCV no pueden ser negativas."))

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
