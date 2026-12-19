{
    "name": "Custom Margin - Compras, Inventario y POS (Venezuela)",
    "version": "19.0.2.0.0",
    "category": "Purchases/Purchases",
    "summary": "Costo de compras a Inventario y precio de venta en USD con tasas "
    "Binance/BCV y margen financiero, listo para POS.",
    "description": """
Custom Margin - Compras, Inventario y POS (Venezuela)
=====================================================

Extiende el margen financiero de productos al flujo de compras:

* En la orden de compra y en la factura de proveedor captura la tasa Binance
  USDT (manual), toma la tasa BCV desde las tasas de Odoo (VEF/VES) y aplica
  una ganancia financiera sobre el precio de venta.
* Calcula el precio de venta en USD (sin IVA) con la fórmula::

      Costo ajustado = Costo USD * Tasa Binance / Tasa BCV
      Precio venta   = Costo ajustado / (1 - Ganancia / 100)

* En la factura de proveedor permite editar el costo unitario neto en USD.
  Al validarla (o con el botón Aplicar costo y precio) actualiza el costo del
  producto en Inventario y su precio de venta en Producto para el POS.
* En la orden de compra muestra la vista previa por línea, permite aplicar el
  cálculo con un botón y lo aplica automáticamente al confirmar la orden si
  las tasas están completas.

La ganancia es un margen financiero sobre el precio de venta, no un recargo
lineal sobre el costo. El IVA no se incluye en el costo ni en el precio de
venta calculado: Odoo lo agrega según el impuesto del producto.

No depende de point_of_sale, currency_rate_bcv ni pos_ve_fiscal. Lee la tasa
BCV guardada en res.currency.rate (VEF o VES) y escribe el precio de lista en
USD que el POS venezolano convierte a bolívares.
    """,
    "author": "Odoo Atlas",
    "website": "https://github.com/nvznc/Odoo-Atlas",
    "license": "LGPL-3",
    "depends": ["product", "purchase", "purchase_stock"],
    "data": [
        "views/product_views.xml",
        "views/purchase_views.xml",
        "views/account_move_views.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": False,
    "auto_install": False,
}
