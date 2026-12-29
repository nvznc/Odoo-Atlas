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
        "move_id",
    }
)


class AccountMoveLine(models.Model):
    """Costo, ganancia, precio de venta, IVA y precio final por línea de factura."""

    _name = "account.move.line"
    _inherit = ["account.move.line", "product.custom.margin.line.mixin"]

    margin_final_price_bs = fields.Float(
        string="Precio final (Bs)",
        digits=AMOUNT_DIGITS,
        compute="_compute_margin_final_price_bs",
        help="Precio final unitario en bolívares a la tasa BCV de la factura.",
    )

    def _margin_get_company(self):
        """Compañía de la factura."""
        self.ensure_one()
        return self.move_id.company_id or self.env.company

    def _margin_global_discount_applicable(self):
        """La línea de factura es elegible solo en facturas de proveedor tipo producto."""
        self.ensure_one()
        return bool(
            self.move_id.move_type == "in_invoice"
            and self.display_type == "product"
            and self.product_id
        )

    def _margin_get_rates(self):
        """Tasas Binance y BCV de la cabecera de la factura."""
        self.ensure_one()
        move = self.move_id
        return move.margin_binance_rate or 0.0, move.margin_bcv_rate or 0.0

    def _get_margin_default_cost_usd(self):
        """Costo neto por unidad en USD sugerido desde el precio de la factura."""
        self.ensure_one()
        move = self.move_id
        if (
            not move
            or move.move_type != "in_invoice"
            or self.display_type != "product"
            or not self.product_id
        ):
            return 0.0
        if self.quantity and self.tax_ids.filtered("price_include"):
            # Si el impuesto de compra está incluido en el precio, el subtotal
            # de la línea ya es el neto sin impuestos.
            price = (self.price_subtotal or 0.0) / self.quantity
        else:
            price = (self.price_unit or 0.0) * (1.0 - (self.discount or 0.0) / 100.0)
        company = self.company_id or move.company_id or self.env.company
        currency = self.currency_id or company.currency_id
        if currency != company.currency_id:
            rate_date = move.invoice_date or move.date or fields.Date.context_today(self)
            price = currency._convert(price, company.currency_id, company, rate_date, round=False)
        product = self.product_id
        line_uom = self.product_uom_id or product.uom_id
        if line_uom and product.uom_id and line_uom != product.uom_id:
            price = line_uom._compute_price(price, product.uom_id)
        return price

    def _get_margin_quantity_in_product_uom(self):
        """Cantidad facturada expresada en la unidad de medida del producto."""
        self.ensure_one()
        if not self.product_id or not self.quantity:
            return 0.0
        line_uom = self.product_uom_id or self.product_id.uom_id
        return line_uom._compute_quantity(self.quantity, self.product_id.uom_id, round=False)

    @api.depends("margin_final_price_usd", "move_id.margin_bcv_rate")
    def _compute_margin_final_price_bs(self):
        """Convierte el precio final a bolívares con la tasa BCV de la factura."""
        for line in self:
            line.margin_final_price_bs = (line.margin_final_price_usd or 0.0) * (
                line.move_id.margin_bcv_rate or 0.0
            )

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
    def _onchange_margin_move_inputs(self):
        """Al cambiar datos de la línea recalcula el costo sugerido y el precio."""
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
        """Al cambiar el costo mantiene la ganancia y recalcula el precio."""
        self._margin_onchange_dispatch("margin_unit_cost_usd")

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
                ("margin_tax_percent" in vals or "margin_tax_amount_usd" in vals)
                and line.move_id.move_type == "in_invoice"
                and line.display_type == "product"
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
        product_changed = "product_id" in vals
        res = super().write(vals)
        if self.env.context.get(CTX_LINE_SYNC):
            return res
        if not self.env.context.get(CTX_GLOBAL_SYNC):
            self._margin_reapply_global_discount_if_needed(vals)
        self._margin_after_write(vals, TRIGGER_FIELDS, product_changed)
        if (
            ("margin_tax_percent" in vals or "margin_tax_amount_usd" in vals)
            and "tax_ids" not in vals
            and not self.env.context.get(CTX_GLOBAL_SYNC)
        ):
            for line in self.filtered(
                lambda rec: (
                    rec.product_id
                    and rec.display_type == "product"
                    and rec.move_id.move_type == "in_invoice"
                )
            ):
                taxes = line._get_margin_purchase_taxes_for_percent()
                if taxes != line.tax_ids:
                    line.with_context(**{CTX_LINE_SYNC: True}).write(
                        {"tax_ids": [Command.set(taxes.ids)]}
                    )
        return res
