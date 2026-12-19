from odoo import _, fields, models
from odoo.exceptions import UserError


class AccountMove(models.Model):
    """Aplica costo y precio de venta al validar facturas de proveedor."""

    _name = "account.move"
    _inherit = ["account.move", "product.custom.margin.mixin"]

    def _get_margin_rate_date(self):
        """Usa la fecha de la factura para buscar la tasa BCV vigente."""
        self.ensure_one()
        return self.invoice_date or self.date or fields.Date.context_today(self)

    def _margin_get_cost_entries(self):
        """Devuelve ``(producto, cantidad, costo_usd)`` por línea de producto."""
        self.ensure_one()
        entries = []
        for line in self.invoice_line_ids:
            if line.display_type != "product" or not line.product_id:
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
        """Actualiza costo de inventario y precio de venta de los productos.

        Se ejecuta automáticamente al publicar la factura. Con
        ``raise_on_missing=False`` no interrumpe la validación si la factura no
        usa el cálculo (por ejemplo, una factura de servicios sin tasas).
        Devuelve la cantidad de productos actualizados.
        """
        self.ensure_one()
        if self.move_type != "in_invoice":
            if raise_on_missing:
                raise UserError(_("El cálculo de margen solo aplica a facturas de proveedor."))
            return 0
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
        """Botón de la factura en borrador: aplica costo y precio sin validarla."""
        self.ensure_one()
        if self.move_type != "in_invoice":
            raise UserError(_("El cálculo de margen solo aplica a facturas de proveedor."))
        if self.state != "draft":
            raise UserError(
                _(
                    "Solo se puede aplicar el costo y precio a una factura en borrador. "
                    "Al validar la factura se aplica automáticamente."
                )
            )
        updated = self._apply_margin_cost_and_price(raise_on_missing=True)
        return self._margin_notify(
            _(
                "Se actualizaron el costo de inventario y el precio de venta de "
                "%(count)s producto(s).",
                count=updated,
            )
        )

    def _post(self, soft=True):
        """Al publicar una factura de proveedor aplica el costo y el precio."""
        posted = super()._post(soft=soft)
        for move in posted.filtered(
            lambda item: item.move_type == "in_invoice" and item.state == "posted"
        ):
            move._apply_margin_cost_and_price(raise_on_missing=False)
        return posted
