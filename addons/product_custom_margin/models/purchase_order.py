from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .purchase_order_line import CTX_LINE_SYNC

CTX_HEADER_SYNC = "product_custom_margin_header_sync"


class PurchaseOrder(models.Model):
    """Calcula precio de venta por línea desde el costo de compra y las tasas."""

    _name = "purchase.order"
    _inherit = ["purchase.order", "product.custom.margin.mixin"]

    def _get_margin_rate_date(self):
        """Usa la fecha de la orden para buscar la tasa BCV vigente."""
        self.ensure_one()
        if self.date_order:
            return fields.Datetime.context_timestamp(self, self.date_order).date()
        return fields.Date.context_today(self)

    def _margin_get_cost_entries(self):
        """Devuelve los valores de margen de cada línea de producto."""
        self.ensure_one()
        entries = []
        for line in self.order_line:
            if line.display_type or not line.product_id:
                continue
            entries.append(
                {
                    "product": line.product_id,
                    "quantity": line._get_margin_quantity_in_product_uom(),
                    "cost": line.margin_unit_cost_usd,
                    "sale_price": line.margin_sale_price_usd,
                    "tax_percent": line.margin_tax_percent,
                }
            )
        return entries

    def _apply_margin_cost_and_price(self, raise_on_missing=False):
        """Actualiza inventario (costo) y producto (precio de venta e IVA).

        Si ``raise_on_missing`` es verdadero se validan las tasas y la moneda de
        compañía; si es falso (por ejemplo al confirmar una orden que no usa el
        cálculo) simplemente no hace nada. Devuelve la cantidad de productos
        actualizados.
        """
        self.ensure_one()
        if raise_on_missing:
            self._check_margin_inputs_ready()
        elif not self._margin_can_apply():
            return 0
        updated = self._margin_apply_product_costs(self._margin_get_cost_entries())
        if raise_on_missing and not updated:
            raise UserError(
                _(
                    "No hay líneas de producto con cantidad, costo y precio de venta "
                    "mayores a cero para actualizar."
                )
            )
        return updated

    def action_apply_margin_cost_and_price(self):
        """Botón del formulario: aplica costo y precio a los productos."""
        self.ensure_one()
        if self.state == "cancel":
            raise UserError(_("No se puede aplicar el cálculo a una orden cancelada."))
        updated = self._apply_margin_cost_and_price(raise_on_missing=True)
        return self._margin_notify(
            _(
                "Se actualizaron el costo de inventario y el precio de venta de "
                "%(count)s producto(s).",
                count=updated,
            )
        )

    def button_approve(self, force=False):
        """Al confirmar la orden aplica el cálculo si las tasas están completas."""
        result = super().button_approve(force=force)
        for order in self.filtered(lambda item: item.state == "purchase"):
            order._apply_margin_cost_and_price(raise_on_missing=False)
        return result

    def _prepare_invoice(self):
        """Hereda las tasas de la orden a la factura de proveedor."""
        invoice_vals = super()._prepare_invoice()
        invoice_vals.update(
            {
                "margin_binance_rate": self.margin_binance_rate,
                "margin_bcv_rate": self.margin_bcv_rate,
                "margin_bcv_rate_date": self.margin_bcv_rate_date,
                "margin_bcv_rate_source": self.margin_bcv_rate_source,
            }
        )
        return invoice_vals

    @api.onchange("margin_binance_rate", "margin_bcv_rate")
    def _onchange_margin_rates(self):
        """Al cambiar las tasas recalcula el precio de cada línea con su ganancia."""
        for order in self:
            for line in order.order_line:
                if line.product_id and not line.display_type:
                    line._margin_recalc_from_gain()

    def write(self, vals):
        """Al cambiar las tasas por ORM recalcula las líneas de la orden."""
        res = super().write(vals)
        if not self.env.context.get(CTX_HEADER_SYNC) and {
            "margin_binance_rate",
            "margin_bcv_rate",
        } & set(vals):
            orders = self.with_context(**{CTX_HEADER_SYNC: True})
            for order in orders:
                for line in order.order_line:
                    if line.product_id and not line.display_type:
                        line.with_context(**{CTX_LINE_SYNC: True})._margin_recalc_from_gain()
        return res
