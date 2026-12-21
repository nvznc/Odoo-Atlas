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
- `product_custom_margin`: margen financiero del producto y cálculo por línea
  de compras/facturas (costo unitario, % de ganancia, precio de venta, IVA y
  precio final, todos editables); actualiza costo en Inventario, precio de venta
  sin IVA e IVA excluido en Producto para el POS. Incluye descuento global de
  compra (porcentaje o monto fijo) en órdenes y facturas de proveedor. Ver el
  [README del addon](addons/product_custom_margin/README.md) y la sección 23 de
  [CAMBIOS.md](CAMBIOS.md#23-ajuste-visual-del-bloque-de-descuento-global-2026-12-21).
