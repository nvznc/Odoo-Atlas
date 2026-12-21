from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class ResCompany(models.Model):
    _inherit = "res.company"

    ve_fiscal_enabled = fields.Boolean(
        string="Usa impresora fiscal TFHKA en POS",
        default=False,
        help=(
            "Activa la selección de factura fiscal TFHKA en las cajas POS "
            "que tengan un dispositivo fiscal configurado."
        ),
    )
    ve_fiscal_allow_thermal_ticket = fields.Boolean(
        string="Permitir ticket POS no fiscal",
        default=False,
        help=(
            "Permite escoger el ticket no fiscal de la Xprinter en lugar "
            "del documento fiscal. No sustituye una factura fiscal cuando "
            "esta sea legalmente requerida."
        ),
    )

    @api.constrains("ve_fiscal_enabled", "currency_id")
    def _check_ve_fiscal_company_currency(self):
        for company in self:
            if company.ve_fiscal_enabled and company.currency_id.name != "USD":
                raise ValidationError(
                    _("La moneda base de la compañía debe ser USD para la emisión POS en Bs.")
                )
