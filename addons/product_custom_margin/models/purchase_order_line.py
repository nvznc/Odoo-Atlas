from odoo import Command, api, fields, models

from .margin_mixin import AMOUNT_DIGITS, CTX_GLOBAL_SYNC

CTX_LINE_SYNC = "product_custom_margin_line_sync"
TRIGGER_FIELDS = frozenset(
    {
        "product_id",
        "price_unit",
        "discount",
        "tax_ids",
        "product_uom_id",
        "currency_id",
        "order_id",
    }
)


class PurchaseOrderLine(models.Model):
    """Costo, ganancia, precio de venta, IVA y precio final editables por línea."""

    _name = "purchase.order.line"
    _inherit = ["purchase.order.line", "product.custom.margin.line.mixin"]

    margin_final_price_bs = fields.Float(
        string="Precio final (Bs)",
        digits=AMOUNT_DIGITS,
        compute="_compute_margin_final_price_bs",
        help="Precio final unitario en bolívares a la tasa BCV de la orden.",
    )

    def _margin_get_company(self):
        """Compañía de la orden de compra."""
        self.ensure_one()
        return self.order_id.company_id or self.env.company

    def _margin_global_discount_applicable(self):
        """La línea de compra es elegible si es de producto y no es sección/nota."""
        self.ensure_one()
        return bool(not self.display_type and self.product_id)

    def _margin_get_rates(self):
        """Tasas Binance y BCV de la cabecera de la orden."""
        self.ensure_one()
        order = self.order_id
        return order.margin_binance_rate or 0.0, order.margin_bcv_rate or 0.0

    def _get_margin_default_cost_usd(self):
        """Costo neto por unidad en USD sugerido desde el precio de la línea."""
        self.ensure_one()
        if self.display_type or not self.product_id:
            return 0.0
        if self.product_qty and self.tax_ids.filtered("price_include"):
            # Si el impuesto de compra está incluido en el precio, el subtotal
            # de la línea ya es el neto sin impuestos.
            price = (self.price_subtotal or 0.0) / self.product_qty
        else:
            price = (self.price_unit or 0.0) * (1.0 - (self.discount or 0.0) / 100.0)
        order = self.order_id
        company = order.company_id or self.env.company
        currency = self.currency_id or company.currency_id
        if currency != company.currency_id:
            rate_date = (
                order.date_order.date() if order.date_order else fields.Date.context_today(self)
            )
            price = currency._convert(price, company.currency_id, company, rate_date, round=False)
        product = self.product_id
        line_uom = self.product_uom_id or product.uom_id
        if line_uom and product.uom_id and line_uom != product.uom_id:
            price = line_uom._compute_price(price, product.uom_id)
        return price

    def _get_margin_quantity_in_product_uom(self):
        """Cantidad de la línea expresada en la unidad de medida del producto."""
        self.ensure_one()
        if not self.product_id or not self.product_qty:
            return 0.0
        line_uom = self.product_uom_id or self.product_id.uom_id
        return line_uom._compute_quantity(self.product_qty, self.product_id.uom_id, round=False)

    def _margin_price_unit_from_cost(self, cost_usd):
        """Calcula el precio unitario bruto de compra correspondiente al costo neto."""
        self.ensure_one()
        if self.display_type or not self.product_id:
            return 0.0
        company = self._margin_get_company()
        currency = self.currency_id or company.currency_id
        price = max(cost_usd or 0.0, 0.0)
        order = self.order_id
        if currency and company and currency != company.currency_id:
            rate_date = (
                order.date_order.date() if order.date_order else fields.Date.context_today(self)
            )
            price = company.currency_id._convert(price, currency, company, rate_date, round=False)
        product = self.product_id
        line_uom = self.product_uom_id or product.uom_id
        if line_uom and product.uom_id and line_uom != product.uom_id:
            price = product.uom_id._compute_price(price, line_uom)
        included_taxes = self.tax_ids.filtered("price_include")
        if included_taxes:
            # Se usa una cantidad grande para que el redondeo de la moneda no
            # distorsione la proporción entre el importe bruto y el neto.
            tax_res = included_taxes.compute_all(
                1.0,
                currency=currency,
                quantity=10000.0,
                product=product,
                partner=order.partner_id,
            )
            total_included = tax_res.get("total_included") or 0.0
            total_excluded = tax_res.get("total_excluded") or 0.0
            if total_excluded > 0:
                price *= total_included / total_excluded
        discount = max(self.discount or 0.0, 0.0)
        if discount >= 100.0:
            discount = 99.999999
        if discount:
            price /= 1.0 - discount / 100.0
        return price

    @api.depends("margin_final_price_usd", "order_id.margin_bcv_rate")
    def _compute_margin_final_price_bs(self):
        """Convierte el precio final a bolívares con la tasa BCV de la orden."""
        for line in self:
            line.margin_final_price_bs = (line.margin_final_price_usd or 0.0) * (
                line.order_id.margin_bcv_rate or 0.0
            )

    def _prepare_account_move_line(self, move=False):
        """Traslada costo, ganancia, IVA y descuento global a la factura."""
        res = super()._prepare_account_move_line(move=move)
        if not self.display_type and self.product_id:
            res.update(
                {
                    "margin_unit_cost_usd": self.margin_unit_cost_usd,
                    "margin_gain_percent": self.margin_gain_percent,
                    "margin_tax_percent": self.margin_tax_percent,
                    "margin_global_discount_original": self.margin_global_discount_original,
                    "margin_global_discount_applied_percent": (
                        self.margin_global_discount_applied_percent
                    ),
                    "margin_global_discount2_applied_percent": (
                        self.margin_global_discount2_applied_percent
                    ),
                    "margin_global_discount_base_cost_usd": (
                        self.margin_global_discount_base_cost_usd
                    ),
                    "margin_global_discount_base_sale_price_usd": (
                        self.margin_global_discount_base_sale_price_usd
                    ),
                    "margin_global_discount_base_saved": self.margin_global_discount_base_saved,
                }
            )
        return res

    # ------------------------------------------------------------------
    # Onchange: defaults y cálculo bidireccional en el formulario
    # ------------------------------------------------------------------
    @api.onchange("product_id")
    def _onchange_margin_product(self):
        """Al cambiar el producto toma costo, ganancia e IVA sugeridos del producto."""
        for line in self:
            line.margin_onchange_guard = "1"
            line.margin_unit_cost_usd = line._get_margin_default_cost_usd()
            line.margin_gain_percent = line._get_margin_default_gain_percent()
            line.margin_tax_percent = line._get_margin_default_tax_percent()
            line._margin_recalc_from_gain()

    @api.onchange("price_unit", "tax_ids", "product_uom_id", "currency_id")
    def _onchange_margin_purchase_inputs(self):
        """Al cambiar datos de compra recalcula el costo sugerido y el precio."""
        for line in self:
            line.margin_onchange_guard = "1"
            line.margin_unit_cost_usd = line._get_margin_default_cost_usd()
            line._margin_recalc_from_gain()

    @api.onchange("discount")
    def _onchange_margin_discount(self):
        """El % de descuento solo cambia el costo; conserva el precio de venta."""
        for line in self:
            if line.margin_onchange_guard:
                # El descuento llegó como efecto de otro onchange (producto/precio):
                # se recalcula el precio desde la ganancia, no se conserva uno previo.
                line.margin_unit_cost_usd = line._get_margin_default_cost_usd()
                line._margin_recalc_from_gain()
                continue
            line.margin_onchange_guard = "1"
            line.margin_unit_cost_usd = line._get_margin_default_cost_usd()
            if line.margin_sale_price_usd:
                line._margin_recalc_from_sale()
            else:
                line._margin_recalc_from_gain()

    @api.onchange("margin_unit_cost_usd")
    def _onchange_margin_cost(self):
        """Al cambiar el costo mantiene la ganancia, recalcula el precio y sincroniza compra."""
        for line in self:
            line._margin_onchange_dispatch("margin_unit_cost_usd")
            if line.product_id and not line.display_type:
                new_price = line._margin_price_unit_from_cost(line.margin_unit_cost_usd)
                line.price_unit = new_price
                line.technical_price_unit = new_price

    @api.onchange("margin_gain_percent")
    def _onchange_margin_gain(self):
        """Al cambiar el % de ganancia recalcula precio de venta, IVA y final."""
        self._margin_onchange_dispatch("margin_gain_percent")

    @api.onchange("margin_sale_price_usd")
    def _onchange_margin_sale_price(self):
        """Al cambiar el precio de venta recalcula ganancia, IVA y precio final."""
        self._margin_onchange_dispatch("margin_sale_price_usd")

    @api.onchange("margin_tax_percent")
    def _onchange_margin_tax_percent(self):
        """Al cambiar el % de IVA recalcula IVA, precio final e impuesto de compra."""
        self._margin_onchange_dispatch("margin_tax_percent")
        self._margin_sync_purchase_taxes_from_tax_percent()

    @api.onchange("margin_tax_amount_usd")
    def _onchange_margin_tax_amount(self):
        """Al cambiar el monto de IVA recalcula % IVA, precio final e impuesto de compra."""
        self._margin_onchange_dispatch("margin_tax_amount_usd")
        self._margin_sync_purchase_taxes_from_tax_percent()

    @api.onchange("margin_final_price_usd")
    def _onchange_margin_final_price(self):
        """Al cambiar el precio final recalcula precio de venta y % de ganancia."""
        self._margin_onchange_dispatch("margin_final_price_usd")

    # ------------------------------------------------------------------
    # ORM: inicialización y recálculo en create / write
    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        """Crea líneas inicializando los campos de margen si no se enviaron."""
        lines = super().create(vals_list)
        init_lines = lines.with_context(**{CTX_LINE_SYNC: True})
        for line, vals in zip(init_lines, vals_list, strict=True):
            line._margin_initialize_line(vals)
            if (
                "margin_unit_cost_usd" in vals
                and not vals.get("price_unit")
                and not line.display_type
                and line.product_id
            ):
                price = line._margin_price_unit_from_cost(line.margin_unit_cost_usd)
                line.write({"price_unit": price, "technical_price_unit": price})
            if (
                ("margin_tax_percent" in vals or "margin_tax_amount_usd" in vals)
                and not line.display_type
                and line.product_id
                and line._margin_create_should_sync_purchase_taxes(vals)
            ):
                taxes = line._get_margin_purchase_taxes_for_percent()
                if taxes != line.tax_ids:
                    line.with_context(**{CTX_LINE_SYNC: True}).write(
                        {"tax_ids": [Command.set(taxes.ids)]}
                    )
        return lines

    def write(self, vals):
        """Recalcula los campos de margen cuando cambian entradas o se editan."""
        if (
            "margin_unit_cost_usd" in vals
            and "price_unit" not in vals
            and not self.env.context.get(CTX_LINE_SYNC)
            and not self.env.context.get(CTX_GLOBAL_SYNC)
        ):
            priced_lines = self.filtered(lambda line: line.product_id and not line.display_type)
            if len(priced_lines) > 1:
                prices = {
                    line.id: line._margin_price_unit_from_cost(vals["margin_unit_cost_usd"])
                    for line in priced_lines
                }
                if len({round(price, 8) for price in prices.values()}) > 1:
                    result = True
                    for line in self:
                        line_vals = dict(vals)
                        if line.id in prices:
                            line_vals["price_unit"] = prices[line.id]
                            line_vals["technical_price_unit"] = prices[line.id]
                        result = line.write(line_vals) and result
                    return result
                price = next(iter(prices.values()))
                vals = {**vals, "price_unit": price, "technical_price_unit": price}
            elif priced_lines:
                price = priced_lines._margin_price_unit_from_cost(vals["margin_unit_cost_usd"])
                vals = {**vals, "price_unit": price, "technical_price_unit": price}
        product_changed = "product_id" in vals
        res = super().write(vals)
        if self.env.context.get(CTX_LINE_SYNC):
            return res
        if not self.env.context.get(CTX_GLOBAL_SYNC):
            self._margin_reapply_global_discount_if_needed(vals)
        self._margin_after_write(vals, TRIGGER_FIELDS, product_changed)
        self._margin_sync_purchase_taxes_from_write(vals)
        return res

    def _margin_sync_purchase_taxes_from_write(self, vals):
        """Sincroniza los impuestos de compra al escribir IVA en la línea."""
        if not (
            ("margin_tax_percent" in vals or "margin_tax_amount_usd" in vals)
            and "tax_ids" not in vals
            and not self.env.context.get(CTX_GLOBAL_SYNC)
        ):
            return
        for line in self.filtered(lambda rec: rec.product_id and not rec.display_type):
            taxes = line._get_margin_purchase_taxes_for_percent()
            if taxes != line.tax_ids:
                line.with_context(**{CTX_LINE_SYNC: True}).write(
                    {"tax_ids": [Command.set(taxes.ids)]}
                )
