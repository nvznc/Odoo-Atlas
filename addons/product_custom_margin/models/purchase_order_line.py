from odoo import api, fields, models

from .margin_mixin import AMOUNT_DIGITS


class PurchaseOrderLine(models.Model):
    """Vista previa del costo neto y del precio de venta calculado."""

    _inherit = "purchase.order.line"

    margin_unit_cost_usd = fields.Float(
        string="Costo unitario (USD)",
        digits=AMOUNT_DIGITS,
        compute="_compute_margin_amounts",
        help="Costo neto por unidad en la unidad del producto, en USD:\n"
        "precio de la línea con descuento, sin impuestos y convertido a la "
        "moneda de la compañía.",
    )
    margin_sale_price_usd = fields.Float(
        string="Precio final (USD)",
        digits=AMOUNT_DIGITS,
        compute="_compute_margin_amounts",
        help="Precio de venta final unitario con IVA incluido, calculado con las "
        "tasas y la ganancia financiera de la cabecera de la orden.",
    )
    margin_sale_price_bs = fields.Float(
        string="Precio final (Bs)",
        digits=AMOUNT_DIGITS,
        compute="_compute_margin_amounts",
        help="Precio de venta final unitario en bolívares (con IVA incluido) a la "
        "tasa BCV del documento.",
    )

    def _get_margin_unit_cost_usd(self):
        """Costo neto por unidad del producto en USD (sin impuestos)."""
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

    @api.depends(
        "price_unit",
        "price_subtotal",
        "discount",
        "tax_ids",
        "product_qty",
        "product_uom_id",
        "product_id",
        "currency_id",
        "display_type",
        "order_id.currency_id",
        "order_id.date_order",
        "order_id.company_id",
        "order_id.margin_binance_rate",
        "order_id.margin_bcv_rate",
        "order_id.margin_percent",
    )
    def _compute_margin_amounts(self):
        """Calcula el costo neto y el precio de venta de cada línea."""
        for line in self:
            order = line.order_id
            cost = line._get_margin_unit_cost_usd()
            line.margin_unit_cost_usd = cost
            if cost > 0 and order and order._margin_can_apply():
                sale_price = order._margin_sale_price_from_cost(
                    cost,
                    order.margin_binance_rate,
                    order.margin_bcv_rate,
                    order.margin_percent,
                )
                line.margin_sale_price_usd = sale_price
                line.margin_sale_price_bs = sale_price * order.margin_bcv_rate
            else:
                line.margin_sale_price_usd = 0.0
                line.margin_sale_price_bs = 0.0
