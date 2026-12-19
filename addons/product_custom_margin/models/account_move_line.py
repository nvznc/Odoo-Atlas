from odoo import api, fields, models

from .margin_mixin import AMOUNT_DIGITS

# Cambios en estos campos recalculan el costo sugerido de la línea de factura.
_COST_TRIGGER_FIELDS = {
    "price_unit",
    "discount",
    "product_id",
    "product_uom_id",
    "quantity",
    "tax_ids",
    "currency_id",
    "move_id",
}


class AccountMoveLine(models.Model):
    """Costo editable y vista previa del precio de venta en facturas de proveedor."""

    _inherit = "account.move.line"

    margin_unit_cost_usd = fields.Float(
        string="Costo unitario (USD)",
        digits=AMOUNT_DIGITS,
        store=True,
        readonly=False,
        copy=False,
        help="Costo neto por unidad en la unidad del producto, en USD (sin IVA):\n"
        "precio de la línea con descuento, convertido a la moneda de la compañía.\n"
        "Puede sobrescribirlo antes de validar la factura; al validarla se copia "
        "al costo del producto en Inventario y se recalcula su precio de venta.",
    )
    margin_sale_price_usd = fields.Float(
        string="Precio final (USD)",
        digits=AMOUNT_DIGITS,
        compute="_compute_margin_sale_prices",
        help="Precio de venta final unitario con IVA incluido, calculado con las "
        "tasas y la ganancia financiera de la cabecera de la factura.",
    )
    margin_sale_price_bs = fields.Float(
        string="Precio final (Bs)",
        digits=AMOUNT_DIGITS,
        compute="_compute_margin_sale_prices",
        help="Precio de venta final unitario en bolívares (con IVA incluido) a la "
        "tasa BCV de la factura.",
    )

    def _get_margin_unit_cost_usd_value(self):
        """Costo neto por unidad en USD a partir del precio de la factura."""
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

    @api.onchange(
        "price_unit",
        "discount",
        "product_id",
        "product_uom_id",
        "quantity",
        "tax_ids",
        "currency_id",
    )
    def _onchange_margin_unit_cost_usd(self):
        """Recalcula el costo sugerido al cambiar precio, producto o impuestos."""
        for line in self:
            line.margin_unit_cost_usd = line._get_margin_unit_cost_usd_value()

    @api.model_create_multi
    def create(self, vals_list):
        """Crea líneas calculando el costo sugerido si no se envió explícitamente."""
        missing_cost = [
            "margin_unit_cost_usd" not in vals or vals.get("margin_unit_cost_usd") is None
            for vals in vals_list
        ]
        lines = super().create(vals_list)
        for line, compute_cost in zip(lines, missing_cost, strict=True):
            if compute_cost:
                line.write({"margin_unit_cost_usd": line._get_margin_unit_cost_usd_value()})
        return lines

    def write(self, vals):
        """Recalcula el costo sugerido si cambia el precio y no se envió un costo."""
        recompute = "margin_unit_cost_usd" not in vals and bool(_COST_TRIGGER_FIELDS & set(vals))
        res = super().write(vals)
        if recompute:
            for line in self:
                line.write({"margin_unit_cost_usd": line._get_margin_unit_cost_usd_value()})
        return res

    def _get_margin_quantity_in_product_uom(self):
        """Cantidad facturada expresada en la unidad de medida del producto."""
        self.ensure_one()
        if not self.product_id or not self.quantity:
            return 0.0
        line_uom = self.product_uom_id or self.product_id.uom_id
        return line_uom._compute_quantity(self.quantity, self.product_id.uom_id, round=False)

    @api.depends(
        "margin_unit_cost_usd",
        "display_type",
        "move_id.move_type",
        "move_id.margin_binance_rate",
        "move_id.margin_bcv_rate",
        "move_id.margin_percent",
    )
    def _compute_margin_sale_prices(self):
        """Calcula el precio de venta en USD y Bs para cada línea de factura."""
        for line in self:
            move = line.move_id
            cost = line.margin_unit_cost_usd
            if (
                cost > 0
                and move
                and move.move_type == "in_invoice"
                and line.display_type == "product"
                and move._margin_can_apply()
            ):
                sale_price = move._margin_sale_price_from_cost(
                    cost,
                    move.margin_binance_rate,
                    move.margin_bcv_rate,
                    move.margin_percent,
                )
                line.margin_sale_price_usd = sale_price
                line.margin_sale_price_bs = sale_price * move.margin_bcv_rate
            else:
                line.margin_sale_price_usd = 0.0
                line.margin_sale_price_bs = 0.0
