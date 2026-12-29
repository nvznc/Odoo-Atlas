from odoo import api, fields, models


class ProductTemplate(models.Model):
    """Calcula y expone el precio de venta con los impuestos incluidos."""

    _inherit = "product.template"

    price_with_tax = fields.Float(
        string="Precio con impuesto",
        compute="_compute_price_with_tax",
        digits="Product Price",
        help="Precio de venta del producto con sus impuestos de venta incluidos.",
    )

    @api.depends(
        "list_price",
        "taxes_id",
        "taxes_id.amount",
        "taxes_id.amount_type",
        "taxes_id.price_include_override",
        "taxes_id.company_id",
        "company_id",
    )
    @api.depends_context("company")
    def _compute_price_with_tax(self):
        for template in self:
            template.price_with_tax = template._get_price_with_tax(template.list_price)

    def _get_price_with_tax(self, price=None):
        """Devuelve ``price`` con los impuestos de venta del producto incluidos.

        Se respetan los impuestos de la compania activa y la configuracion de
        impuestos incluidos en el precio. Si el producto no tiene impuestos de
        venta, el precio con impuesto es el mismo precio de venta.
        """
        self.ensure_one()
        if price is None:
            price = self.list_price
        taxes = self.taxes_id._filter_taxes_by_company(self.env.company)
        if not taxes:
            return price
        return taxes.compute_all(
            price,
            self.currency_id,
            quantity=1.0,
            product=self,
            partner=self.env["res.partner"],
        )["total_included"]
