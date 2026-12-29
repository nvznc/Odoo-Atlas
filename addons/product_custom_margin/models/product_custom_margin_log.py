from odoo import Command, _, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_compare

from .margin_mixin import AMOUNT_DIGITS, GLOBAL_DISCOUNT_TYPES, RATE_DIGITS
from .product_template import CTX_SYNC


class ProductCustomMarginLog(models.Model):
    """Estado anterior y aplicado de un producto al validar una factura.

    Permite revertir de forma controlada el costo, el precio final y el impuesto
    de venta de la compañía cuando la factura de proveedor vuelve a borrador,
    se cancela o se elimina en borrador, siempre que el producto no haya sido
    modificado después por otro proceso.
    """

    _name = "product.custom.margin.log"
    _description = "Historial de costo y precio aplicados desde facturas de proveedor"
    _order = "id desc"

    move_id = fields.Many2one(
        "account.move",
        string="Factura de proveedor",
        required=True,
        ondelete="cascade",
        index=True,
    )
    product_id = fields.Many2one(
        "product.product",
        string="Producto",
        required=True,
        ondelete="cascade",
        index=True,
    )
    company_id = fields.Many2one(
        "res.company",
        string="Compañía",
        required=True,
        ondelete="cascade",
    )
    old_standard_price = fields.Float(string="Costo anterior", digits=AMOUNT_DIGITS)
    new_standard_price = fields.Float(string="Costo aplicado", digits=AMOUNT_DIGITS)
    old_list_price = fields.Float(string="Precio anterior", digits=AMOUNT_DIGITS)
    new_list_price = fields.Float(string="Precio aplicado", digits=AMOUNT_DIGITS)
    old_margin_percent = fields.Float(string="Ganancia anterior (%)", digits=(16, 2))
    new_margin_percent = fields.Float(string="Ganancia aplicada (%)", digits=(16, 2))
    old_company_tax_ids = fields.Many2many(
        "account.tax",
        "pcm_margin_log_old_tax_rel",
        "log_id",
        "tax_id",
        string="Impuestos de venta anteriores (compañía)",
    )
    new_company_tax_ids = fields.Many2many(
        "account.tax",
        "pcm_margin_log_new_tax_rel",
        "log_id",
        "tax_id",
        string="Impuestos de venta aplicados (compañía)",
    )
    state = fields.Selection(
        selection=[("applied", "Aplicado"), ("reverted", "Revertido")],
        string="Estado",
        default="applied",
        required=True,
        index=True,
    )
    applied_at = fields.Datetime(string="Aplicado el", default=fields.Datetime.now)
    reverted_at = fields.Datetime(string="Revertido el", readonly=True)
    applied_by_id = fields.Many2one(
        "res.users",
        string="Aplicado por",
        readonly=True,
        ondelete="set null",
    )
    reverted_by_id = fields.Many2one(
        "res.users",
        string="Revertido por",
        readonly=True,
        ondelete="set null",
    )
    global_discount_type = fields.Selection(
        selection=GLOBAL_DISCOUNT_TYPES,
        string="Tipo de descuento global",
        readonly=True,
    )
    global_discount_value = fields.Float(
        string="Descuento global aplicado",
        digits=(16, 2),
        readonly=True,
    )
    global_discount_amount = fields.Float(
        string="Monto del descuento global",
        digits=AMOUNT_DIGITS,
        readonly=True,
    )
    binance_rate = fields.Float(
        string="Tasa Binance usada",
        digits=RATE_DIGITS,
        readonly=True,
    )
    bcv_rate = fields.Float(
        string="Tasa BCV usada",
        digits=RATE_DIGITS,
        readonly=True,
    )
    reason = fields.Char(string="Motivo del descuento", readonly=True)
    global_discount2_type = fields.Selection(
        selection=GLOBAL_DISCOUNT_TYPES,
        string="Tipo de descuento global 2",
        readonly=True,
    )
    global_discount2_value = fields.Float(
        string="Descuento global 2 aplicado",
        digits=(16, 2),
        readonly=True,
    )
    global_discount2_amount = fields.Float(
        string="Monto del descuento global 2",
        digits=AMOUNT_DIGITS,
        readonly=True,
    )
    global_discount2_reason = fields.Char(string="Motivo del descuento global 2", readonly=True)

    def _current_state_for_log(self):
        """Devuelve el estado actual del producto para la compañía del registro."""
        self.ensure_one()
        product = self.product_id.with_company(self.company_id).sudo()
        template = product.product_tmpl_id.with_company(self.company_id).sudo()
        company_taxes = template.taxes_id.filtered(
            lambda tax: tax.type_tax_use == "sale" and tax.company_id == self.company_id
        )
        return {
            "standard_price": product.standard_price,
            "list_price": template.list_price,
            "margin_percent": template.margin_percent,
            "tax_ids": set(company_taxes.ids),
        }

    def _matches_applied_state(self):
        """Indica si el producto conserva exactamente lo aplicado por la factura."""
        self.ensure_one()
        state = self._current_state_for_log()
        template = self.product_id.with_company(self.company_id).sudo().product_tmpl_id
        currency = template.currency_id
        return bool(
            float_compare(state["standard_price"], self.new_standard_price, precision_digits=6) == 0
            and currency.compare_amounts(state["list_price"], self.new_list_price) == 0
            and float_compare(state["margin_percent"], self.new_margin_percent, precision_digits=2)
            == 0
            and state["tax_ids"] == set(self.new_company_tax_ids.ids)
        )

    def _check_can_revert(self):
        """Bloquea la reversión si algún producto cambió después de aplicar."""
        conflicts = self.filtered(
            lambda log: log.state == "applied" and not log._matches_applied_state()
        )
        if not conflicts:
            return
        details = "\n".join(
            f"- {log.product_id.display_name} ({log.move_id.display_name})" for log in conflicts
        )
        raise UserError(
            _(
                "No se puede revertir automáticamente el costo y el precio porque "
                "estos productos cambiaron después de aplicar la factura:\n"
                "%(details)s\n\n"
                "Ajuste el producto manualmente o use una nota de crédito.",
                details=details,
            )
        )

    def _revert(self):
        """Restaura costo, precio final, ganancia e impuestos anteriores."""
        logs = self.filtered(lambda log: log.state == "applied")
        for log in logs:
            product = log.product_id.with_company(log.company_id).sudo()
            template = product.product_tmpl_id.with_company(log.company_id).sudo()
            other_taxes = template.taxes_id.filtered(
                lambda tax, company=log.company_id: (
                    not (tax.type_tax_use == "sale" and tax.company_id == company)
                )
            )
            restored_tax_ids = sorted(set(other_taxes.ids) | set(log.old_company_tax_ids.ids))
            sync_context = {CTX_SYNC: True}
            product.with_context(**sync_context).write({"standard_price": log.old_standard_price})
            template.with_context(**sync_context).write(
                {
                    "list_price": log.old_list_price,
                    "margin_percent": log.old_margin_percent,
                    "taxes_id": [Command.set(restored_tax_ids)],
                }
            )
            log.write(
                {
                    "state": "reverted",
                    "reverted_at": fields.Datetime.now(),
                    "reverted_by_id": self.env.user.id,
                }
            )
        return True
