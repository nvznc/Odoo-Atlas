from odoo import Command, _, models
from odoo.exceptions import UserError
from odoo.tools import float_is_zero

from .product_template import CTX_NO_PRICE_SYNC, CTX_SYNC


class ProductProduct(models.Model):
    """Aplica costo y precio de venta desde compras y sincroniza variantes."""

    _inherit = "product.product"

    def _get_included_sale_tax(self, company):
        """Devuelve el impuesto de venta con IVA incluido para ``company``.

        Si el producto ya usa un impuesto de venta incluido en esa compañía, lo
        reutiliza. Si usa un impuesto porcentual excluido, reutiliza (o crea) un
        impuesto equivalente con ``price_include_override = tax_included`` para
        que el precio de lista sea el precio final que paga el cliente.
        """
        self.ensure_one()
        template = self.product_tmpl_id
        company = company or self.env.company
        company_taxes = template.taxes_id.filtered(
            lambda tax: tax.type_tax_use == "sale" and tax.company_id == company
        )
        if not company_taxes:
            # Producto sin impuesto de venta en la compañía: no hay IVA que incluir.
            return self.env["account.tax"]
        if len(company_taxes) > 1:
            raise UserError(
                _(
                    "El producto %(product)s tiene varios impuestos de venta para la "
                    "compañía %(company)s. Deje un solo impuesto porcentual para poder "
                    "aplicar el precio final con IVA incluido.",
                    product=self.display_name,
                    company=company.display_name,
                )
            )
        current_tax = company_taxes
        if current_tax.amount_type != "percent":
            raise UserError(
                _(
                    "El impuesto de venta %(tax)s del producto %(product)s no es "
                    "porcentual; no se puede convertir a IVA incluido.",
                    tax=current_tax.display_name,
                    product=self.display_name,
                )
            )
        if current_tax.amount <= 0 or current_tax.price_include:
            return current_tax

        Tax = self.env["account.tax"].with_company(company).sudo()
        included_tax = Tax.search(
            [
                ("company_id", "=", company.id),
                ("type_tax_use", "=", "sale"),
                ("amount_type", "=", "percent"),
                ("amount", "=", current_tax.amount),
                ("price_include_override", "=", "tax_included"),
                ("active", "=", True),
            ],
            order="id",
            limit=1,
        )
        if not included_tax:
            included_tax = (
                current_tax.sudo()
                .with_company(company)
                .copy(
                    {
                        "name": _("IVA %(rate)s%% incluido", rate=f"{current_tax.amount:g}"),
                        "description": _("IVA incluido generado por Custom Margin"),
                        "price_include_override": "tax_included",
                    }
                )
            )
        return included_tax.with_env(self.env)

    def _apply_margin_cost_and_price(self, cost_usd, sale_price_usd):
        """Fija costo y precio final (con IVA incluido) de forma coherente.

        Se usa desde compras y facturas de proveedor. El costo se guarda en la
        variante (moneda de la compañía) y el precio final en la plantilla,
        redondeado a la precisión de la moneda. Si el producto usa un impuesto de
        venta excluido en la compañía, se le asigna un impuesto equivalente con
        IVA incluido para que el POS cobre exactamente ese precio final. La
        ganancia de la plantilla se actualiza al margen efectivo resultante.
        """
        self.ensure_one()
        company = self.env.company
        template = self.product_tmpl_id.with_company(company)
        currency = template.currency_id
        price = currency.round(sale_price_usd or 0.0)
        effective_margin = template._margin_from_price(cost_usd, price)

        template_vals = {"list_price": price}
        if effective_margin is not None:
            template_vals["margin_percent"] = effective_margin
        company_sale_taxes = template.taxes_id.filtered(
            lambda tax: tax.type_tax_use == "sale" and tax.company_id == company
        )
        included_tax = self._get_included_sale_tax(company)
        if company_sale_taxes and included_tax != company_sale_taxes:
            other_taxes = template.taxes_id - company_sale_taxes
            template_vals["taxes_id"] = [Command.set((other_taxes | included_tax).ids)]

        sync_context = {CTX_SYNC: True}
        self.with_context(**sync_context).sudo().write({"standard_price": cost_usd or 0.0})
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
