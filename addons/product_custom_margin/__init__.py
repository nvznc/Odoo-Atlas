from . import models


def post_init_hook(env):
    """Inicializa la ganancia de los productos que ya existían."""
    env["product.template"]._init_margin_percent()
