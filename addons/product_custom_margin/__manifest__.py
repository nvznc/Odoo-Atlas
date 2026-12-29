{
    "name": "Custom Margin - Compras, Inventario y POS (Venezuela)",
    "version": "19.0.9.0.1",
    "category": "Purchases/Purchases",
    "summary": "Costo editable y cálculo por línea de ganancia, precio de venta, IVA "
    "y precio final; descuento de línea y descuento global de compra.",
    "description": """
Custom Margin - Compras, Inventario y POS (Venezuela)
=====================================================

Extiende el margen financiero de productos al flujo de compras:

* En la orden de compra y en la factura de proveedor captura la tasa Binance
  USDT manual (promedio P2P) y toma la tasa BCV desde las tasas de Odoo
  (VEF/VES) en la cabecera del documento.
* El cálculo es por línea de producto, no general para el documento. El orden
  visible de columnas es: Producto, Cantidad, Costo unitario (USD), % de
  ganancia, Precio de venta, IVA (%), IVA (USD), Precio final y % de descuento
  al final. Todos los campos de cálculo son editables.
* El % de descuento de compra solo afecta el Costo unitario (regla de compras
  Venezuela): mantiene el Precio de venta y recalcula automáticamente el % de
  ganancia.
* Descuento global de compra en órdenes de compra y facturas de proveedor:
  porcentaje o monto fijo antes de IVA, con botones Aplicar descuento global y
  Quitar descuento. Se combina de forma multiplicativa con el descuento de línea
  (10 % + 10 % = 19 %), es idempotente y restaura el descuento original al
  quitarlo.
* Segundo descuento global de compra (por ejemplo pronto pago y descuento en
  divisas), debajo del primero, con los mismos tipos porcentaje o monto fijo y
  botones propios Aplicar descuento global 2 y Quitar descuento 2. Los
  descuentos sucesivos son multiplicativos: 40 % + 4 % equivalen a 42,4 %, no a
  44 %. Se puede aplicar o quitar cualquiera de los dos sin borrar el otro; el
  monto fijo se reparte secuencialmente (global 1 y luego global 2 sobre la base
  restante). La confirmación/validación se bloquea si cualquiera queda
  pendiente. Al aplicar o quitar los descuentos globales se conserva aparte el
  costo y el precio de venta escritos en el formulario: quitar ambos restaura
  exactamente esos valores originales (no un resultado de fórmula) y el precio
  de venta no se modifica al aplicar los descuentos.
* Al confirmar/validar se actualizan costo, precio de venta e IVA del producto;
  la factura creada desde la orden hereda ambos descuentos sin duplicarlos y
  `product.supplierinfo` conserva el descuento original de línea. El PDF muestra
  las filas Descuento global y Descuento global 2, y la columna final se llama
  % desc. línea. La auditoría de la factura registra ambos descuentos.
* Fórmulas por línea::

      Costo ajustado = Costo unitario USD * Tasa Binance / Tasa BCV
      Precio venta   = Costo ajustado / (1 - % de ganancia / 100)
      IVA (USD)      = Precio venta * IVA % / 100
      Precio final   = Precio venta + IVA

  Ejemplo: costo 5 USD, Binance = BCV, ganancia 30 %, IVA 16 % ->
  Precio de venta 7,14 USD; IVA 1,14 USD; Precio final 8,28 USD.
* Si modifica el Precio final, se recalcula el Precio de venta (manteniendo
  el IVA %) y se ajusta automáticamente el % de ganancia. Si modifica el
  Precio de venta, se ajusta el % de ganancia. Si modifica costo, ganancia o
  IVA, se recalculan los importes dependientes.
* El Costo unitario (USD) escrito en la línea de compra sincroniza el precio
  unitario de Odoo (price_unit) y recalcula Subtotal, IVA y Total general de la
  orden, aunque el producto se haya creado sin costo o el precio esté en cero.
* El IVA (%) y el IVA (USD) escritos en la línea sincronizan los impuestos de
  compra (tax_ids): IVA 0 deja la línea sin impuesto y baja el IVA y el Total
  general; una tasa mayor usa el impuesto de compra de la compañía con esa
  tasa. Aplica a órdenes de compra y facturas directas de proveedor.
* El precio unitario de Odoo (price_unit) y el Importe (price_subtotal) quedan
  como columnas opcionales ocultas por defecto; se pueden mostrar u ocultar
  desde el filtro de campos de la lista.
* Al aplicar (botón o automáticamente al confirmar la orden / validar la
  factura) se actualizan el costo del producto, su precio de venta sin IVA y
  su impuesto de venta con IVA excluido a la tasa indicada. El POS suma el IVA
  y cobra el Precio final. Al pasar una factura a borrador o cancelarla se
  revierte de forma controlada si el producto no cambió después.

No depende de point_of_sale, currency_rate_bcv ni pos_ve_fiscal. Lee la tasa
BCV guardada en res.currency.rate (VEF o VES) y escribe el precio de venta en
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
        "views/report_templates.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": False,
    "auto_install": False,
}
