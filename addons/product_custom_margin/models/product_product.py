from odoo import Command, _, models
from odoo.exceptions import UserError
from odoo.tools import float_is_zero

from .product_template import CTX_NO_PRICE_SYNC, CTX_SYNC


class ProductProduct(models.Model):
    """Aplica costo, precio de venta e IVA desde compras y sincroniza variantes."""

    _inherit = "product.product"

    def _get_excluded_sale_tax(self, company, tax_percent):
        """Devuelve el impuesto de venta con IVA excluido para la tasa indicada.

        Busca un impuesto de venta porcentual activo de la compañía con la misma
        tasa y ``price_include`` falso. Si no existe, crea uno copiando el
        impuesto actual del producto (o el impuesto de venta por defecto de la
        compañía) con ``price_include_override = tax_excluded``.
        """
        self.ensure_one()
        template = self.product_tmpl_id.with_company(company)
        rate = max(float(tax_percent or 0.0), 0.0)
        company_taxes = template.taxes_id.filtered(
            lambda tax: tax.type_tax_use == "sale" and tax.company_id == company
        )
        Tax = self.env["account.tax"].with_company(company).sudo()
        if not company_taxes and rate <= 0:
            # Producto sin IVA de venta en la compañía y tasa 0: no se agrega impuesto.
            return self.env["account.tax"]

        candidates = Tax.search(
            [
                ("company_id", "=", company.id),
                ("type_tax_use", "=", "sale"),
                ("amount_type", "=", "percent"),
                ("amount", "=", rate),
                ("active", "=", True),
            ],
            order="id",
        )
        for tax in candidates:
            if not tax.price_include:
                return tax.with_env(self.env)

        base_tax = company_taxes[:1] or company.account_sale_tax_id or candidates[:1]
        if not base_tax:
            base_tax = Tax.search(
                [
                    ("company_id", "=", company.id),
                    ("type_tax_use", "=", "sale"),
                    ("amount_type", "=", "percent"),
                ],
                order="id",
                limit=1,
            )
        if not base_tax:
            if rate <= 0:
                return self.env["account.tax"]
            raise UserError(
                _(
                    "No hay un impuesto de venta base en la compañía %(company)s para "
                    "crear el IVA del %(rate)s %%.",
                    company=company.display_name,
                    rate=f"{rate:g}",
                )
            )
        excluded_tax = (
            base_tax.sudo()
            .with_company(company)
            .copy(
                {
                    "name": _("IVA %(rate)s%%", rate=f"{rate:g}"),
                    "amount": rate,
                    "price_include_override": "tax_excluded",
                    "description": _("IVA de venta generado por Custom Margin"),
                    "active": True,
                }
            )
        )
        return excluded_tax.with_env(self.env)

    def _apply_margin_cost_and_price(self, cost_usd, sale_price_usd, tax_percent=0.0):
        """Fija costo, precio de venta (sin IVA) e IVA de venta del producto.

        El costo se guarda en la variante (moneda de la compañía) y el precio de
        venta sin IVA en la plantilla, redondeado a la precisión de la moneda.
        El impuesto de venta de la compañía se reemplaza por uno equivalente con
        IVA excluido a la tasa ``tax_percent``; los impuestos de otras compañías
        no se modifican. La ganancia de la plantilla se actualiza al margen
        efectivo resultante.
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
        excluded_tax = self._get_excluded_sale_tax(company, tax_percent)
        if excluded_tax and company_sale_taxes != excluded_tax:
            other_taxes = template.taxes_id.filtered(
                lambda tax: not (tax.type_tax_use == "sale" and tax.company_id == company)
            )
            template_vals["taxes_id"] = [Command.set((other_taxes | excluded_tax).ids)]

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
