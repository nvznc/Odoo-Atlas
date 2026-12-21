from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class PosPaymentMethod(models.Model):
    _inherit = "pos.payment.method"

    ve_fiscal_payment_code = fields.Integer(
        string="Código de pago TFHKA",
        default=0,
        help=(
            "Código 01–19 para moneda nacional. Código 20–24 para divisas, "
            "documentados para HKA-80 con Flag 50=01 e IGTF. Esta entrega "
            "bloquea facturas fiscales con pagos divisa hasta integrar su contabilidad. "
            "0 = sin mapeo."
        ),
    )

    @api.constrains("ve_fiscal_payment_code", "currency_id")
    def _check_ve_fiscal_payment_code(self):
        for method in self:
            code = method.ve_fiscal_payment_code
            if code < 0 or code > 24:
                raise ValidationError(_("El código de pago TFHKA debe estar entre 0 y 24."))
            if not code:
                continue
            if code >= 20 and method.currency_id and method.currency_id.name == "VEF":
                raise ValidationError(
                    _("Los códigos TFHKA 20–24 son para pagos en divisas, no VEF.")
                )
            if code < 20 and method.currency_id and method.currency_id.name != "VEF":
                raise ValidationError(_("Los códigos TFHKA 01–19 son para moneda nacional VEF."))

    @api.model
    def _load_pos_data_fields(self, config):
        fields_list = super()._load_pos_data_fields(config)
        if "ve_fiscal_payment_code" not in fields_list:
            fields_list.append("ve_fiscal_payment_code")
        return fields_list
