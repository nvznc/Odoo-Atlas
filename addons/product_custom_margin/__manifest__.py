{
    "name": "Custom Margin - Compras, Inventario y POS (Venezuela)",
    "version": "19.0.3.0.0",
    "category": "Purchases/Purchases",
    "summary": "Costo de compras a Inventario y precio final con IVA incluido en USD "
    "con tasas Binance/BCV y margen financiero, listo para POS.",
    "description": """
Custom Margin - Compras, Inventario y POS (Venezuela)
=====================================================

Extiende el margen financiero de productos al flujo de compras:

* En la orden de compra y en la factura de proveedor captura la tasa Binance
  USDT manual (promedio P2P), toma la tasa BCV desde las tasas de Odoo
  (VEF/VES) y aplica una ganancia financiera sobre el precio final de venta.
* Calcula el precio final en USD (con IVA incluido) con la fórmula::

      Costo ajustado = Costo USD * Tasa Binance / Tasa BCV
      Precio final   = Costo ajustado / (1 - Ganancia / 100)

  Ejemplo: costo 5 USD, Binance = BCV, ganancia 30 % -> 5 / 0,70 = 7,1428
  -> precio final 7,14 USD (el cliente paga 7,14 USD con IVA incluido).
* Para que el POS cobre ese precio final, el impuesto de venta porcentual del
  producto para la compañía se reemplaza por uno equivalente configurado con
  IVA incluido (price_include_override = tax_included). Los impuestos de otras
  compañías no se modifican.
* En la factura de proveedor permite editar el costo unitario neto en USD.
  Al validarla (o con el botón Aplicar costo y precio) actualiza el costo del
  producto en Inventario y su precio final en Producto para el POS.
* En la orden de compra muestra la vista previa por línea, permite aplicar el
  cálculo con un botón y lo aplica automáticamente al confirmar la orden si
  las tasas están completas.

La ganancia es un margen financiero sobre el precio final (no un recargo
lineal sobre el costo). El costo se toma neto de IVA; el precio calculado es
el precio final que paga el cliente, con el IVA de venta incluido.

No depende de point_of_sale, currency_rate_bcv ni pos_ve_fiscal. Lee la tasa
BCV guardada en res.currency.rate (VEF o VES) y escribe el precio final en
USD que el POS venezolano convierte a bolívares.
    """,
    "author": "Odoo Atlas",
    "website": "https://github.com/nvznc/Odoo-Atlas",
    "license": "LGPL-3",
    "depends": ["product", "purchase", "purchase_stock"],
    "data": [
        "security/ir.model.access.csv",
        "security/product_custom_margin_security.xml",
        "views/product_views.xml",
        "views/purchase_views.xml",
        "views/account_move_views.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": False,
    "auto_install": False,
}
