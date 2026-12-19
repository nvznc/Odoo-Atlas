from odoo import _, fields, models
from odoo.exceptions import UserError


class PurchaseOrder(models.Model):
    """Calcula el precio de venta en USD desde el costo de compra y las tasas."""

    _name = "purchase.order"
    _inherit = ["purchase.order", "product.custom.margin.mixin"]

    def _get_margin_rate_date(self):
        """Usa la fecha de la orden para buscar la tasa BCV vigente."""
        self.ensure_one()
        if self.date_order:
            return fields.Datetime.context_timestamp(self, self.date_order).date()
        return fields.Date.context_today(self)

    def _margin_get_cost_entries(self):
        """Devuelve ``(producto, cantidad, costo_usd)`` por línea de producto."""
        self.ensure_one()
        entries = []
        for line in self.order_line:
            if line.display_type or not line.product_id:
                continue
            entries.append(
                (
                    line.product_id,
                    line._get_margin_quantity_in_product_uom(),
                    line.margin_unit_cost_usd,
                )
            )
        return entries

    def _apply_margin_cost_and_price(self, raise_on_missing=False):
        """Actualiza inventario (costo) y producto (precio de venta) de la orden.

        Si ``raise_on_missing`` es verdadero se valida que estén completas las
        tasas, la ganancia y la moneda de compañía; si es falso (por ejemplo al
        confirmar una orden que no usa el cálculo) simplemente no hace nada.
        Devuelve la cantidad de productos actualizados.
        """
        self.ensure_one()
        if raise_on_missing:
            self._check_margin_inputs_ready()
        elif not self._margin_can_apply():
            return 0
        updated = self._margin_apply_product_costs(self._margin_get_cost_entries())
        if raise_on_missing and not updated:
            raise UserError(
                _("No hay líneas de producto con cantidad y costo mayores a cero para actualizar.")
            )
        return updated

    def action_apply_margin_cost_and_price(self):
        """Botón del formulario: aplica costo y precio de venta a los productos."""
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
        """Hereda las tasas y la ganancia de la orden a la factura de proveedor."""
        invoice_vals = super()._prepare_invoice()
        invoice_vals.update(
            {
                "margin_binance_rate": self.margin_binance_rate,
                "margin_bcv_rate": self.margin_bcv_rate,
                "margin_bcv_rate_date": self.margin_bcv_rate_date,
                "margin_bcv_rate_source": self.margin_bcv_rate_source,
                "margin_percent": self.margin_percent,
            }
        )
        return invoice_vals
