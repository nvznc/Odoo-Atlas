from odoo import models
from odoo.tools import float_is_zero

from .product_template import CTX_NO_PRICE_SYNC, CTX_SYNC


class ProductProduct(models.Model):
    """Aplica costo y precio de venta desde compras y sincroniza variantes."""

    _inherit = "product.product"

    def _apply_margin_cost_and_price(self, cost_usd, sale_price_usd):
        """Fija costo y precio de venta en una sola operación coherente.

        Se usa desde compras y facturas de proveedor. El costo se guarda en la
        variante (moneda de la compañía) y el precio de venta en la plantilla,
        redondeado a la precisión de la moneda. La ganancia de la plantilla se
        actualiza al margen efectivo resultante para que el producto siga siendo
        coherente con su costo y su precio.
        """
        self.ensure_one()
        template = self.product_tmpl_id.with_company(self.env.company)
        currency = template.currency_id
        price = currency.round(sale_price_usd or 0.0)
        effective_margin = template._margin_from_price(cost_usd, price)
        sync_context = {CTX_SYNC: True}
        self.with_context(**sync_context).sudo().write({"standard_price": cost_usd or 0.0})
        template_vals = {"list_price": price}
        if effective_margin is not None:
            template_vals["margin_percent"] = effective_margin
        template.with_context(**sync_context).sudo().write(template_vals)
        return price

    def write(self, vals):
        """Mantiene sincronizado el precio cuando se edita el costo de una variante.

        El costo (``standard_price``) vive en la variante, no en la plantilla, por
        lo que el motor del producto (``product.template``) no lo ve. Este hook
        cubre la edición del costo desde el formulario/lista de variantes.

        Se ignora el costo que el inventario recalcula solo (valoración AVCO/FIFO,
        recepciones, ajustes): en ese caso el precio de venta no debe moverse.
        """
        res = super().write(vals)
        if (
            "standard_price" in vals
            and "list_price" not in vals
            and not self.env.context.get(CTX_SYNC)
            and not self.env.context.get(CTX_NO_PRICE_SYNC)
        ):
            for product in self:
                template = product.product_tmpl_id
                # Con varias variantes el precio de venta es común a todas:
                # se administra desde la plantilla del producto.
                if not template or len(template.product_variant_ids) != 1:
                    continue
                price = template._price_from_margin(
                    product.standard_price,
                    template.margin_percent,
                )
                if price is None:
                    continue
                price = template._round_price(price, template.currency_id)
                if float_is_zero(price - template.list_price, precision_digits=6):
                    continue
                template.write({"list_price": price})
        return res
