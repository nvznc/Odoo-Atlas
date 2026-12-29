from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError

from .account_move_line import CTX_LINE_SYNC


class AccountMove(models.Model):
    """Aplica costo y precio final al validar facturas de proveedor."""

    _name = "account.move"
    _inherit = ["account.move", "product.custom.margin.mixin"]

    def _get_margin_rate_date(self):
        """Usa la fecha de la factura para buscar la tasa BCV vigente."""
        self.ensure_one()
        return self.invoice_date or self.date or fields.Date.context_today(self)

    def _margin_global_discount_applies_to_document(self):
        """El descuento global solo aplica a facturas de proveedor."""
        return self.move_type == "in_invoice"

    def _margin_get_global_discount_lines(self):
        """Líneas de producto de la factura de proveedor elegibles para descuento global."""
        self.ensure_one()
        return self.invoice_line_ids.filtered(
            lambda line: line.display_type == "product" and line.product_id
        )

    def _margin_check_global_discount_editable(self):
        """El descuento global solo se aplica o quita en factura de proveedor en borrador."""
        self.ensure_one()
        if self.move_type != "in_invoice" or self.state != "draft":
            raise UserError(
                _(
                    "El descuento global solo se puede aplicar o quitar en una factura "
                    "de proveedor en borrador."
                )
            )

    @api.depends(
        "margin_global_discount_type",
        "margin_global_discount_value",
        "invoice_line_ids.price_subtotal",
        "invoice_line_ids.discount",
        "invoice_line_ids.margin_global_discount_applied_percent",
        "invoice_line_ids.margin_global_discount2_applied_percent",
        "invoice_line_ids.display_type",
        "invoice_line_ids.product_id",
    )
    def _compute_margin_global_discount_amount(self):
        """Recalcula el monto estimado cuando cambian líneas o el valor global."""
        return super()._compute_margin_global_discount_amount()

    @api.depends(
        "margin_global_discount_type",
        "margin_global_discount_value",
        "margin_global_discount_applied_type",
        "margin_global_discount_applied_value",
        "invoice_line_ids.price_subtotal",
        "invoice_line_ids.margin_global_discount_applied_percent",
        "invoice_line_ids.margin_global_discount2_applied_percent",
        "invoice_line_ids.display_type",
        "invoice_line_ids.product_id",
    )
    def _compute_margin_global_discount_is_pending(self):
        """Recalcula si el descuento global quedó pendiente de aplicar."""
        return super()._compute_margin_global_discount_is_pending()

    @api.depends(
        "margin_global_discount2_type",
        "margin_global_discount2_value",
        "invoice_line_ids.price_subtotal",
        "invoice_line_ids.discount",
        "invoice_line_ids.margin_global_discount_applied_percent",
        "invoice_line_ids.margin_global_discount2_applied_percent",
        "invoice_line_ids.display_type",
        "invoice_line_ids.product_id",
    )
    def _compute_margin_global_discount2_amount(self):
        """Recalcula el monto estimado del segundo descuento global."""
        return super()._compute_margin_global_discount2_amount()

    @api.depends(
        "margin_global_discount2_type",
        "margin_global_discount2_value",
        "margin_global_discount2_applied_type",
        "margin_global_discount2_applied_value",
        "invoice_line_ids.price_subtotal",
        "invoice_line_ids.margin_global_discount_applied_percent",
        "invoice_line_ids.margin_global_discount2_applied_percent",
        "invoice_line_ids.display_type",
        "invoice_line_ids.product_id",
    )
    def _compute_margin_global_discount2_is_pending(self):
        """Recalcula si el segundo descuento global quedó pendiente de aplicar."""
        return super()._compute_margin_global_discount2_is_pending()

    @api.onchange("margin_binance_rate", "margin_bcv_rate")
    def _onchange_margin_rates(self):
        """Al cambiar las tasas recalcula el precio de cada línea con su ganancia."""
        for move in self:
            for line in move.invoice_line_ids:
                if line.display_type == "product" and line.product_id:
                    line._margin_recalc_from_gain()

    def write(self, vals):
        """Al cambiar las tasas por ORM recalcula las líneas de la factura."""
        res = super().write(vals)
        if not self.env.context.get("product_custom_margin_header_sync") and {
            "margin_binance_rate",
            "margin_bcv_rate",
        } & set(vals):
            moves = self.with_context(product_custom_margin_header_sync=True)
            for move in moves:
                for line in move.invoice_line_ids:
                    if line.display_type == "product" and line.product_id:
                        line.with_context(**{CTX_LINE_SYNC: True})._margin_recalc_from_gain()
        return res

    def _margin_get_cost_entries(self):
        """Devuelve los valores de margen de cada línea de producto."""
        self.ensure_one()
        entries = []
        for line in self.invoice_line_ids:
            if line.display_type != "product" or not line.product_id:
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

    def _get_margin_product_state(self, product):
        """Estado del producto en la compañía para auditar y poder revertir."""
        product = product.with_company(self.company_id).sudo()
        template = product.product_tmpl_id.with_company(self.company_id).sudo()
        company_taxes = template.taxes_id.filtered(
            lambda tax: tax.type_tax_use == "sale" and tax.company_id == self.company_id
        )
        return {
            "standard_price": product.standard_price,
            "list_price": template.list_price,
            "margin_percent": template.margin_percent,
            "tax_ids": company_taxes.ids,
        }

    def _set_margin_logs(self, grouped, old_states):
        """Registra o actualiza el estado anterior y aplicado por producto."""
        Log = self.env["product.custom.margin.log"].sudo()
        for group in grouped:
            product = group["product"]
            new_state = self._get_margin_product_state(product)
            old_state = old_states[product.id]
            log = Log.search(
                [
                    ("move_id", "=", self.id),
                    ("product_id", "=", product.id),
                    ("company_id", "=", self.company_id.id),
                ],
                limit=1,
            )
            new_vals = {
                "new_standard_price": new_state["standard_price"],
                "new_list_price": new_state["list_price"],
                "new_margin_percent": new_state["margin_percent"],
                "new_company_tax_ids": [Command.set(new_state["tax_ids"])],
                "state": "applied",
                "applied_by_id": self.env.user.id,
                "global_discount_type": self.margin_global_discount_applied_type or False,
                "global_discount_value": self.margin_global_discount_applied_value or 0.0,
                "global_discount_amount": (
                    self.margin_global_discount_amount
                    if self.margin_global_discount_applied_value
                    else 0.0
                ),
                "global_discount2_type": self.margin_global_discount2_applied_type or False,
                "global_discount2_value": self.margin_global_discount2_applied_value or 0.0,
                "global_discount2_amount": (
                    self.margin_global_discount2_amount
                    if self.margin_global_discount2_applied_value
                    else 0.0
                ),
                "global_discount2_reason": self.margin_global_discount2_reason or False,
                "binance_rate": self.margin_binance_rate or 0.0,
                "bcv_rate": self.margin_bcv_rate or 0.0,
                "reason": self.margin_global_discount_reason or False,
            }
            if log and log.state == "applied":
                # Reaplicación en borrador o al validar: conserva el estado
                # anterior original y actualiza el resultado aplicado.
                log.write(new_vals)
                continue
            vals = {
                **new_vals,
                "old_standard_price": old_state["standard_price"],
                "old_list_price": old_state["list_price"],
                "old_margin_percent": old_state["margin_percent"],
                "old_company_tax_ids": [Command.set(old_state["tax_ids"])],
                "applied_at": fields.Datetime.now(),
                "reverted_at": False,
            }
            if log:
                log.write(vals)
            else:
                Log.create(
                    {
                        **vals,
                        "move_id": self.id,
                        "product_id": product.id,
                        "company_id": self.company_id.id,
                    }
                )

    def _apply_margin_cost_and_price(self, raise_on_missing=False):
        """Actualiza costo de inventario y precio final de los productos.

        Se ejecuta automáticamente al publicar la factura o con el botón en
        borrador. Con ``raise_on_missing=False`` no interrumpe la validación si
        la factura no usa el cálculo. Devuelve la cantidad de productos
        actualizados.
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
        entries = self._margin_get_cost_entries()
        grouped = self._margin_group_product_costs(entries)
        old_states = {
            group["product"].id: self._get_margin_product_state(group["product"])
            for group in grouped
        }
        updated = self._margin_apply_product_costs(entries, grouped=grouped)
        if grouped:
            self._set_margin_logs(grouped, old_states)
        if raise_on_missing and not updated:
            raise UserError(
                _(
                    "No hay líneas de producto con cantidad, costo y precio de venta "
                    "mayores a cero para actualizar."
                )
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
                "Se actualizaron el costo de inventario y el precio final de "
                "%(count)s producto(s).",
                count=updated,
            )
        )

    def _post(self, soft=True):
        """Al publicar una factura de proveedor aplica el costo y el precio final."""
        self.filtered(
            lambda item: item.move_type == "in_invoice"
        )._margin_check_global_discount_pending()
        posted = super()._post(soft=soft)
        for move in posted.filtered(
            lambda item: item.move_type == "in_invoice" and item.state == "posted"
        ):
            move._apply_margin_cost_and_price(raise_on_missing=False)
        return posted

    def _get_margin_logs_to_revert(self, states):
        """Devuelve los logs aplicados por facturas de proveedor en ciertos estados."""
        moves = self.filtered(lambda move: move.move_type == "in_invoice" and move.state in states)
        Log = self.env["product.custom.margin.log"].sudo()
        if not moves:
            return Log.browse()
        return Log.search([("move_id", "in", moves.ids), ("state", "=", "applied")])

    def button_draft(self):
        """Al pasar una factura validada a borrador revierte el producto."""
        logs = self._get_margin_logs_to_revert(("posted",))
        logs._check_can_revert()
        result = super().button_draft()
        logs._revert()
        return result

    def button_cancel(self):
        """Al cancelar una factura revierte el producto si seguía aplicado."""
        logs = self._get_margin_logs_to_revert(("posted", "draft"))
        logs._check_can_revert()
        result = super().button_cancel()
        logs._revert()
        return result

    def unlink(self):
        """Al eliminar una factura en borrador revierte lo aplicado por el botón."""
        logs = self._get_margin_logs_to_revert(("posted", "draft", "cancel"))
        logs._check_can_revert()
        logs._revert()
        return super().unlink()
