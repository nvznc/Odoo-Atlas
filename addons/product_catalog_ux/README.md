# product_catalog_ux

Mejoras de catálogo para Odoo 19 (Inventario, Compras y Punto de Venta).

## Qué incluye

1. **Precio y Precio con impuesto en la vista previa de productos**
   - Campo calculado `price_with_tax` en `product.template` y `product.product`:
     precio de venta (`list_price` / `lst_price`) con los impuestos de venta
     del producto incluidos.
   - Respeta los impuestos de la compañía activa, productos exentos o sin
     impuesto (devuelve el mismo precio) y la configuración de impuesto
     incluido en el precio (`price_include_override`).
   - Hereda el kanban de `product.template` (compartido por las acciones de
     productos de Inventario, Compras y POS) para mostrar debajo de `Precio`:
     `Precio con impuesto: <valor>`, antes de `A la mano`. No modifica la
     descripción ni la línea `A la mano`.
   - Hereda también el kanban de variantes `product.product` y muestra ambos
     precios con el widget monetario.
   - El catálogo de productos dentro de una Orden de Compra
     (`product_kanban_catalog`) y el popup/tarjetas del POS quedan fuera del
     alcance; el popup del POS ya muestra precio sin/con impuesto.

2. **Búsqueda de productos del POS por palabras en cualquier orden**
   - La consulta se divide en palabras normalizadas (minúsculas, sin acentos,
     sin espacios sobrantes).
   - Un producto coincide si **todas** las palabras aparecen en su
     `searchString` (nombre, referencia, código de barras, atributos),
     sin importar el orden ni que sean contiguas.
   - Ejemplos que encuentran `ACEITE SHELL HX7 10W40 SINTETICO 1L`:
     `shell 10w40`, `aceite 10w40`, `aceite sintetico`, `SINTÉTICO aceite`.
   - Orden de resultados: primero los que contienen la frase completa en el
     nombre, luego los que tienen más palabras en el nombre, luego por
     posición de la primera palabra y nombre. Con una sola palabra se
     conserva la prioridad original del POS.
   - Implementado con `patch` sobre `PosStore.prototype.getProductsBySearchWord`
     en `static/src/app/services/pos_store_search.js` y la lógica pura en
     `static/src/app/utils/product_search.js`.

3. **Botón `Consulta de precio` en la barra superior del POS**
   - Se muestra en el navbar del POS (`.o_price_query_btn`) y abre el popup
     `Consulta de precio` con búsqueda flexible por las mismas reglas del
     punto 2.
   - Cada resultado muestra nombre, `Precio sin IVA` y `Precio con IVA`
     calculados con los impuestos del producto y, si el pedido actual los
     tiene, su lista de precios y posición fiscal. Sin lista de precios en el
     pedido se usa el precio de lista del producto.
   - El botón `Agregar` de cada resultado añade el producto al pedido actual
     (cantidad 1), cierra el popup y, si el producto tiene productos
     opcionales, abre el popup de opcionales del POS. Si el producto no se
     puede agregar, el popup permanece abierto y se notifica el error.
   - La búsqueda se limita a 50 resultados (con aviso de truncado) y omite
     productos excluidos o no disponibles en el POS.
   - Implementado en `static/src/app/utils/price_query.js`,
     `static/src/app/components/navbar/price_query_navbar.{js,xml}` y
     `static/src/app/components/popups/price_query_popup/price_query_popup.{js,xml,scss}`.

## Dependencias

`product`, `stock`, `purchase`, `point_of_sale`.

## Pruebas

- Python (`tests/test_product_catalog_ux.py`): IVA 16 %, exento/sin impuesto,
  impuesto incluido en el precio, extra de variante y cadenas de las vistas
  kanban de plantilla y variante (orden Precio → Precio con impuesto →
  A la mano).
- JavaScript/Hoot (`static/tests/product_search.test.js`): normalización de
  tokens, ejemplos `shell 10w40`, `aceite 10w40`, `aceite sintetico`,
  exigencias de todas las palabras, orden de resultados y llamada al método
  parcheado de `PosStore`.
- JavaScript/Hoot (`static/tests/price_query.test.js`, 5 pruebas): cálculo de
  precio sin/con impuesto (incluido en el precio y con lista de precios),
  búsqueda flexible, filtrado de productos no disponibles, truncado, popup con
  búsqueda/precios/mensajes de vacío y botón `Agregar` añadiendo el producto al
  pedido actual y cerrando el popup. En total, 13 pruebas Hoot (58 aserciones)
  entre búsqueda y consulta de precio.

Comandos usados en la base de prueba `motorboxes_sim_disbattery`:

```powershell
odoo-bin -c <conf> -d motorboxes_sim_disbattery -i product_catalog_ux --stop-after-init --no-http
odoo-bin -c <conf> -d motorboxes_sim_disbattery -u product_catalog_ux --stop-after-init --no-http
odoo-bin -c <conf> -d motorboxes_sim_disbattery --test-enable --test-tags "/product_catalog_ux,/product_custom_margin" --stop-after-init --no-http
odoo-bin -c <conf> -d motorboxes_sim_disbattery --test-tags "/web:WebSuite.test_unit_desktop[@product_catalog_ux]" --stop-after-init
```

El runner Hoot requiere `websocket-client` en Python y un usuario `admin`
con contraseña `admin` (el `WebSuite` estándar autentica así); en la base de
prueba se instaló `websocket-client` en un directorio temporal vía
`PYTHONPATH` y se usó temporalmente el usuario administrador con login
`admin`/`admin`, restaurando sus credenciales originales al terminar. Con
datos mock del POS que usan `en_US` también debe activarse temporalmente ese
idioma y desactivarlo al finalizar. El filtro Hoot debe ejecutarse sin `-u`
(con `-u` Odoo no carga las pruebas del módulo).

## Despliegue

Instalación limpia del addon (no modifica datos existentes):

```powershell
odoo-bin -c <odoo.conf> -d motorboxes -i product_catalog_ux --stop-after-init --no-http --logfile <log>
```

Actualización de una instalación existente (paso 2 → paso 3):

```powershell
odoo-bin -c <odoo.conf> -d motorboxes -u product_catalog_ux --stop-after-init --no-http --logfile <log>
```

Respaldo previo recomendado con `pg_dump -Fc` y verificación con
`pg_restore -l`. Para revertir: restaurar el respaldo (deteniendo el servicio)
o desinstalar el módulo; no hay campos almacenados ni datos migrados. El
servicio `odoo-server-19.0` recarga el registro automáticamente tras la
actualización. Versión `19.0.1.1.0` desplegada en producción el 2026-12-26
(respaldo `C:\odoo\backups\motorboxes_pre_catalog_ux_19.1.1.0_20261226_163515.dump`);
ver la sección 45 de `CAMBIOS.md`.
