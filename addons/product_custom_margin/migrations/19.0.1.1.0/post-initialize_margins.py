from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Completa la ganancia de los productos existentes al actualizar el módulo."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    env["product.template"]._init_margin_percent()
