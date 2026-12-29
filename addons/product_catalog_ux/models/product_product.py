from odoo import api, fields, models


class ProductProduct(models.Model):
    """Agrega el precio con los impuestos de venta al producto."""

    _inherit = "product.product"

    price_with_tax = fields.Float(
        string="Precio con impuesto",
        compute="_compute_price_with_tax",
        digits="Product Price",
        help="Precio de venta del producto con sus impuestos de venta incluidos.",
    )

    @api.depends(
        "lst_price",
        "product_tmpl_id.list_price",
        "product_tmpl_id.taxes_id",
        "product_tmpl_id.taxes_id.amount",
        "product_tmpl_id.taxes_id.amount_type",
        "product_tmpl_id.taxes_id.price_include_override",
        "product_tmpl_id.taxes_id.company_id",
        "product_tmpl_id.company_id",
    )
    @api.depends_context("company", "uom")
    def _compute_price_with_tax(self):
        for product in self:
            product.price_with_tax = product.product_tmpl_id._get_price_with_tax(product.lst_price)
