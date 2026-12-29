# Odoo-Atlas

Repositorio del proyecto Odoo Atlas.

## Documentación

- [Registro de cambios](CAMBIOS.md)
- [Auditoría, implementación y despliegue](AUDIT_DEPLOY_20261023.md)

## Addons

- `currency_rate_bcv`: tasas oficiales BCV (VEF/USD y EUR).
- `pos_bcv_multi_currency`: multi-moneda BCV en el POS (VEF).
- `pos_ve_fiscal`: emisión fiscal venezolana del POS (TFHKA) con puente local;
  código fuente sincronizado desde la instalación operativa (sin binarios ni
  configuración con credenciales).
- `pos_preparation_display_atlas`: pantalla de preparación y estado público de pedidos
  para Odoo 19 Community. Ver el [README del addon](addons/pos_preparation_display_atlas/README.md)
  y la sección 11 de [CAMBIOS.md](CAMBIOS.md#11-módulo-pos-preparation-display-2026-10-23).
- `product_catalog_ux`: mejoras de catálogo para Inventario, Compras y POS.
  Agrega el campo calculado `price_with_tax` y muestra `Precio` y
  `Precio con impuesto` en la vista previa (kanban) de productos de
  `product.template` (compartida por Inventario, Compras y POS) y de
  variantes `product.product`, sin tocar la descripción ni la línea
  `A la mano`. En el POS, la búsqueda de productos divide la consulta en
  palabras normalizadas y encuentra coincidencias en cualquier orden (por
  ejemplo `shell 10w40`, `aceite 10w40` o `aceite sintetico` encuentran
  `ACEITE SHELL HX7 10W40 SINTETICO 1L`). Además agrega en la barra superior
  del POS el botón `Consulta de precio`, que abre un popup con búsqueda
  flexible, precio sin IVA y con IVA, y botón `Agregar` para añadir el producto
  al pedido actual. Versión `19.0.1.1.0`, desplegada en producción el
  2026-12-26 con respaldo previo; ver el
  [README del addon](addons/product_catalog_ux/README.md), la sección 44 de
  [CAMBIOS.md](CAMBIOS.md#44-addon-product_catalog_ux-precio-con-impuesto-y-búsqueda-pos-flexible-2026-12-26)
  y la sección 45 de
  [CAMBIOS.md](CAMBIOS.md#45-botón-consulta-de-precio-en-el-pos-product_catalog_ux-1901110-2026-12-26).
- `Atlas-box`: Aplicación escrita en C# para capturar las impresoras conectadas via usb y virtualizarlas como IP
- `pos_kitchen_direct_print`: impresión directa de comandas y tickets del POS en
  impresoras locales/USB mediante jIotBox, sin IoT Box. Ver el
  [README del addon](addons/pos_kitchen_direct_print/README.rst) y la sección 12
  de [CAMBIOS.md](CAMBIOS.md#12-módulo-pos-kitchen-direct-print-jiotbox-2026-10-25).
- `atlas_odoo_studio`: editor visual clean-room para modelos, campos, vistas,
  menús y permisos en Odoo 19 Community, con previsualización real, arrastrar y
  soltar y gestión de botones de cabecera. Ver el
  [README del addon](addons/atlas_odoo_studio/README.md) y la sección 15 de
  [CAMBIOS.md](CAMBIOS.md#15-addon-atlas-odoo-studio--previsualización-real-arrastrar-y-soltar-y-smart-buttons-2026-11-07).
- `atlas_report_studio`: editor visual y seguro de formatos documentales para
  Odoo 19 Community (facturas, notas de crédito, presupuestos, órdenes de venta,
  RFQ y órdenes de compra, remisiones/recepciones, devoluciones, operaciones de
  picking, recibos de pago, estados de cuenta, órdenes de fabricación, órdenes
  de trabajo, listas de materiales BoM Overview, resúmenes de fabricación MO
  Overview, conteos de inventario y detalle de ventas POS), con vista previa,
  versionado, publicación, rollback, auditoría y modo tema visual por CSS para
  reportes no certificados. Ver el
  [README del addon](addons/atlas_report_studio/README.md) y las secciones 24 a
  37 de
  [CAMBIOS.md](CAMBIOS.md#37-atlas-formatos-corrección-de-compilación-owl-del-recibo-pos-2026-12-26).
- `atlas_report_studio_pos`: puente de Atlas Formatos con el Punto de Venta para
  el ticket POS no fiscal, con paridad visual de color, tipografía y tamaño en
  el recibo OWL, aislamiento fiscal, entrega del layout al POS y respaldo
  offline. Ver el [README del addon](addons/atlas_report_studio_pos/README.md).
- `product_custom_margin`: margen financiero del producto y cálculo por línea
  de compras/facturas (costo unitario, % de ganancia, precio de venta, IVA y
  precio final, todos editables); actualiza costo en Inventario, precio de venta
  sin IVA e IVA excluido en Producto para el POS. El costo unitario USD
  sincroniza el precio de compra y recalcula Subtotal, IVA y Total general de la
  OC y su factura; el IVA (%) de la línea sincroniza los impuestos de compra en
  órdenes y facturas directas (IVA 0 deja la línea sin IVA). Incluye descuento
  global de compra (porcentaje o monto fijo) y un segundo descuento global
  multiplicativo (`40 % + 4 % = 42,4 %`, no `44 %`) en órdenes y facturas de
  proveedor, aplicable y reversible por separado.
  Ver el [README del addon](addons/product_custom_margin/README.md) y la sección
  38 de
  [CAMBIOS.md](CAMBIOS.md#38-sincronización-de-costo-unitario-y-iva-de-compra-con-totales-de-oc-y-factura-2026-12-23).
  Versiones `19.0.8.0.0` (segundo descuento global, sección 41) y `19.0.9.0.0`
  (restauración exacta del costo y precio de venta escritos, más prueba de
  `P00059` con `40 + 4 = 42,4 %` → `232,51`; sección 42) desplegadas en
  producción el 2026-12-25 con respaldo previo. La versión `19.0.9.0.1`
  (sección 43) evita el encabezado repetido en Solicitud de cotización y Orden
  de compra cuando el almacén comparte contacto o dirección con la compañía. La versión `19.0.7.0.0` se desplegó el 2026-12-24 (sección 39), y la
  OC `P00054` fue verificada contra la factura física del proveedor y coincide
  en líneas y totales (`218,46 / 33,94 / 252,40`), sin cambios de código; ver
  sección 40 de [CAMBIOS.md](CAMBIOS.md).
