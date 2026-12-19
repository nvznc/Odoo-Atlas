# Custom Margin — Compras, Inventario y POS (Venezuela)

Módulo para **Odoo CE 19** que lleva el margen financiero del producto al flujo de
compras. Permite capturar la tasa Binance USDT manual, tomar la tasa BCV desde
Odoo y calcular el **precio final de venta con IVA incluido** en USD para el POS
venezolano, actualizando el costo en Inventario y el precio final en Producto.

| Elemento | Valor |
|---|---|
| Nombre técnico | `product_custom_margin` |
| Versión | `19.0.3.0.0` |
| Licencia | LGPL-3 |
| Dependencias | `product`, `purchase`, `purchase_stock` |
| Dependencias opcionales | `currency_rate_bcv`, `pos_bcv_multi_currency`, `pos_ve_fiscal` (no son necesarias para instalar) |
| Repositorio | <https://github.com/nvznc/Odoo-Atlas> |

## 1. Fórmula

```text
Costo ajustado = Costo unitario USD × Tasa Binance USDT (Bs/USDT) / Tasa BCV (Bs/USD)
Precio final   = Costo ajustado / (1 − Ganancia financiera / 100)
```

La ganancia es un **margen financiero sobre el precio final**, no un recargo
lineal sobre el costo. Es la misma convención del campo **Ganancia (%)** del
producto:

```text
Ganancia (%) = (Precio final − Costo) / Precio final × 100
```

El precio calculado es el **precio final que paga el cliente, con el IVA de venta
incluido**. El costo se toma neto de IVA.

### Ejemplo solicitado: costo 5 USD, ganancia 30 %

```text
Costo ajustado = 5,00 USD (Binance = BCV)
Precio final   = 5,00 / (1 − 0,30) = 5,00 / 0,70 = 7,142857...
Precio de lista guardado = 7,14 USD (redondeado a 2 decimales)
```

El POS cobra **7,14 USD finales** por unidad; no suma otro 16 % encima. Con IVA
16 % incluido, la base neta es 7,14 / 1,16 ≈ 6,16 USD y el IVA incluido es
≈ 0,98 USD. En bolívares se cobra 7,14 × tasa BCV.

### Ejemplo con la línea de la orden de compra de referencia

| Dato | Valor |
|---|---:|
| Precio unitario de compra | 1,9066 USD |
| Descuento de la línea | 3 % |
| Costo neto para inventario | **1,849402 USD** |
| Tasa Binance manual | 300 Bs/USDT |
| Tasa BCV | 200 Bs/USD |
| Ganancia financiera | 30 % |
| Costo ajustado | 1,849402 × 300 / 200 = 2,774103 USD |
| Precio final (con IVA incluido) | 2,774103 / 0,70 = **3,963004 USD** |
| Precio de lista guardado | **3,96 USD** (redondeado a la moneda) |
| Equivalente en Bs a tasa BCV | 3,963004 × 200 = **792,60 Bs** |

### Ganancia del producto vs. ganancia de la compra

En la compra se conserva la ganancia financiera escrita por el usuario (30 % en
el ejemplo). En el producto, **Ganancia (%)** queda en el margen efectivo
resultante entre el costo real y el precio final de lista:

```text
(3,96 − 1,849402) / 3,96 × 100 = 53,30 %
```

Ese 53,30 % incluye el efecto cambiario (Binance/BCV) y el margen financiero del
30 %. Si luego se edita manualmente el costo o la ganancia en la ficha del
producto, el addon recalcula el precio con costo / (1 − ganancia), manteniendo la
convención de margen financiero.

## 2. Qué agrega

### Orden de compra

* Grupo **Cálculo de venta en Bs (Venezuela)**:
  * **Tasa Binance USDT (Bs)** — manual, por documento; escribir el promedio P2P
    de compra de USDT de Binance.
  * **Ganancia financiera (%)** — margen sobre el precio final.
  * **Tasa BCV (Bs/USD)** — se completa con la última tasa VEF/VES guardada en
    `res.currency.rate`; es editable y tiene el botón **Recargar BCV**.
  * Fecha y origen de la tasa BCV (`BCV` o `Manual`).
* Columnas por línea: **Costo unitario (USD)**, **Precio final (USD)** y
  **Precio final (Bs)** (opcional).
* Botón **Aplicar costo y precio** en la cabecera: actualiza Inventario y
  Producto con los datos actuales de la orden.
* Al confirmar/aprobar la orden se aplica automáticamente si la tasa Binance y
  la tasa BCV son mayores a cero. Si faltan, la compra se confirma normalmente
  sin tocar el producto.

### Factura de proveedor

* Los mismos campos de tasas y ganancia en la cabecera. Si la factura se crea
  desde una orden de compra, se heredan las tasas y la ganancia de esa orden.
* Columna editable **Costo unitario (USD)** por línea: se calcula desde el
  precio de la factura con descuento, sin impuestos, convertido a USD y a la
  unidad del producto. Se puede sobrescribir antes de validar (también en una
  factura nueva); si después se cambia el precio, el descuento o el producto, el
  costo se recalcula y se puede volver a sobrescribir.
* Columnas **Precio final (USD)** y **Precio final (Bs)** como vista previa.
* Botón **Aplicar costo y precio** en facturas en borrador (aplica sin validar).
* Al validar la factura (`Confirm` / `action_post`) se actualizan el costo en
  Inventario y el precio final en Producto.
* **Reversión controlada:** al pasar una factura validada a borrador,
  cancelarla, cancelar un borrador al que se aplicó el botón o eliminar un
  borrador aplicado, se restauran el costo, el precio final, la ganancia y el
  impuesto de venta anteriores del producto. La reversión solo se permite si el
  producto conserva exactamente los valores aplicados por esa factura; si otro
  proceso lo modificó después, Odoo bloquea la operación con un mensaje
  explicativo para evitar perder cambios recientes.
* Las notas de crédito de proveedor (`in_refund`) no modifican costo ni precio.

Las facturas de cliente y otros asientos no muestran estos campos ni se ven
afectados.

## 3. Qué se actualiza en el producto

* **Inventario → Costo (`product.product.standard_price`)**: costo neto unitario
  en USD, en la compañía del documento. Se escribe sin el contexto
  `disable_auto_revaluation`, por lo que Odoo registra el historial de valoración
  (`product.value`) cuando corresponde.
* **Producto → Precio de venta (`product.template.list_price`)**: precio final
  calculado (con IVA incluido), redondeado a la precisión de la moneda.
* **Producto → Ganancia (%) (`product.template.margin_percent`)**: margen
  efectivo resultante.
* **Impuesto de venta del producto para la compañía del documento**:
  * Si el producto ya usa un impuesto de venta con IVA incluido, se mantiene.
  * Si usa un único impuesto porcentual excluido (por ejemplo, IVA 16 %), el
    addon reutiliza o crea un impuesto equivalente **con IVA incluido**
    (`price_include_override = tax_included`) y lo asigna al producto en lugar
    del excluido para esa compañía. El impuesto excluido original no se borra:
    deja de estar asignado a ese producto.
  * Los impuestos de venta de otras compañías del mismo producto no se tocan.
  * Si el producto no tiene impuesto de venta en la compañía, no se agrega
    ninguno y el precio final no incluye IVA.
  * Si el producto tiene varios impuestos de venta en la compañía o uno no
    porcentual, se lanza un error explicativo y no se aplica el cálculo.
* Si un mismo producto aparece en varias líneas del documento, se usa su costo
  promedio ponderado por cantidad.
* **Historial de aplicación (`product.custom.margin.log`):** guarda por factura
  y producto el costo, precio final, ganancia e impuestos de venta de la
  compañía anteriores y aplicados. Solo lo usa internamente el flujo de
  reversión controlada; los usuarios contables pueden consultarlo y los
  administradores contables tienen CRUD, con regla por compañía.
* Productos con impuesto de compra incluido en el precio: el costo se toma del
  subtotal neto de la línea (sin el impuesto incluido).
* Cantidades en otra unidad de medida (empaque, docena, etc.): el costo se
  convierte a la unidad base del producto.

## 4. Configuración recomendada (Venezuela)

### 4.1 Compañía y monedas

| Ajuste | Valor recomendado |
|---|---|
| Moneda de la compañía | **USD** |
| Moneda BCV | **VEF** activa |
| `account_price_include` de la compañía | Puede seguir **`tax_excluded`**; el addon usa el override `tax_included` en el impuesto del producto |
| Tasa BCV | Última tasa VEF en `res.currency.rate`, actualizada con `currency_rate_bcv` o manual |

Notas:

* El addon lee la tasa BCV directamente de `res.currency.rate` (no depende de
  `currency_rate_bcv`). Prefiere **VEF** activa y acepta **VES** si es la moneda
  activa.
* `pos_ve_fiscal` exige que la moneda BCV del POS se llame exactamente **VEF**.
  Verifique que la versión de `currency_rate_bcv` desplegada actualice VEF.
* Si la tasa BCV no se actualiza, use **Contabilidad → Configuración → Divisas →
  Actualizar ahora** (botón de `currency_rate_bcv`) o cárguela manualmente; luego
  pulse **Recargar BCV** en la orden o factura. El cron de BCV viene inactivo por
  defecto en `currency_rate_bcv`.
* La tasa Binance es manual y no se consulta por internet: se escribe en cada
  documento el promedio P2P de compra de USDT.

### 4.2 Punto de venta

| Ajuste | Valor recomendado |
|---|---|
| Diario de ventas / moneda del POS | **USD** (el POS de `pos_bcv_multi_currency` trabaja en USD y muestra/cobra Bs) |
| Listas de precios del POS | En USD (o sin lista de precios; el POS de DIGITEL no usa lista) |
| Pestaña BCV del POS | `bcv_enabled` activo, `bcv_currency_id = VEF` |
| Métodos de pago | Asignar moneda; los métodos VEF con diario VEF y los USD con diario USD |
| Control de caja Bs | Método de efectivo Bs con diario `cash` en VEF y cuentas de pérdida/ganancia |
| `pos_ve_fiscal` | Dispositivo fiscal asignado al POS; mapear el impuesto **IVA 16 % incluido** como Tasa 1 con modo **incluido** y configurar la Tasa 1 de la impresora como incluida |

El addon **no escribe precios en bolívares en el producto**: actualiza
`list_price` en USD (precio final con IVA incluido) y `pos_bcv_multi_currency`
convierte el total a Bs con la tasa BCV congelada de la sesión/pedido al cobrar.
Si el POS ya está abierto, recargue los datos del POS o abra una sesión nueva
para ver los precios nuevos; las líneas ya agregadas a un pedido conservan su
precio.

### 4.3 Producto

* Tipo **Bienes**, **Rastrear inventario** activo, casillas **Ventas**,
  **Punto de venta** y **Compras** marcadas (como en la ficha de referencia).
* Impuesto de venta inicial: **16 % excluido**, un solo impuesto por producto
  para la compañía. Al aplicar una compra o factura, el addon lo convierte en
  **16 % incluido** en ese producto. La ficha muestra el precio final y el
  desglose como impuestos excluidos (base neta + IVA incluido).
* Para que la emisión fiscal siga cuadrando, mantenga un solo impuesto de venta
  por producto y cree/actualice el mapeo fiscal del nuevo impuesto incluido.
* **Precio de venta** y **Costo** son los campos estándar de Odoo; no se crean
  campos paralelos.
* Método de costeo recomendado: **Precio estándar** (`standard`), que es el que
  usan las compañías de las bases revisadas. Con **AVCO** o **FIFO** Odoo
  recalcula `standard_price` desde la valoración de inventario y puede
  sobrescribir el costo capturado; el precio final calculado sí se mantiene,
  pero revise la política de costeo antes de usar el addon con esos métodos.

### 4.4 Orden de compra de referencia

Con los datos de la captura (6 líneas, moneda USD, impuesto de compra 16 %,
descuento 3 %), el costo neto de la línea de ejemplo es 1,849402 USD; al
escribir la tasa Binance y la ganancia, la tasa BCV se completa sola y las
columnas de precio final muestran el resultado antes de aplicar.

## 5. Compatibilidad con los addons venezolanos

* **`currency_rate_bcv`**: el addon lee `res.currency.rate.company_rate` de la
  última tasa VEF/VES con fecha menor o igual a la fecha del documento y
  compañía raíz, igual que `pos_bcv_multi_currency`. No modifica tasas.
* **`pos_bcv_multi_currency`**: no se modifica. El precio final actualizado en
  `product.template.list_price` es el que carga el POS en USD (con IVA incluido
  en el impuesto del producto) y convierte a Bs.
* **`pos_ve_fiscal`**: no se modifica ni se declara dependencia. El addon no
  toca métodos de pago, sesiones ni el puente fiscal. **Sí cambia el impuesto de
  venta del producto** a su equivalente incluido; después debe revisar el mapeo
  fiscal: el impuesto incluido debe estar mapeado con `tax_mode = included` y la
  impresora debe tener la Tasa 1 programada como incluida. Si aún vende productos
  con el impuesto excluido anterior, unifique el criterio fiscal antes de emitir
  facturas fiscales.
* **`product_custom_margin`**: este addon **es** la evolución de
  `product_custom_margin`; conserva el campo **Ganancia (%)** y su
  comportamiento en la ficha del producto.

## 6. Instalación y actualización

### Instancia 8070 (`odoo_atlas`)

El script de instalación/actualización de esta PC está en
`C:\Users\Antho\Downloads\odoo_atlas\instance\update_product_custom_margin.ps1`.
Requiere PowerShell como administrador; copia el addon desde el repositorio,
detiene el servicio, actualiza la base y lo reinicia (revierte si falla).

También se puede hacer manualmente:

```powershell
# PowerShell como administrador
Stop-Service odoo-atlas-19.0

& "C:\Program Files\Odoo 19.0.20261023\python\python.exe" `
  "C:\Program Files\Odoo 19.0.20261023\server\odoo-bin" `
  -c "C:\Users\Antho\Downloads\odoo_atlas\instance\odoo-atlas.conf" `
  -d odoo_atlas -u product_custom_margin --no-http --stop-after-init `
  --logfile="C:\Users\Antho\Downloads\odoo_atlas\instance\logs\upgrade-product-custom-margin.log"

Start-Service odoo-atlas-19.0
```

La instancia 8070 no tiene instalados `point_of_sale`, `currency_rate_bcv` ni
`pos_bcv_multi_currency`; el addon funciona igual para compras e inventario y
la tasa BCV se completa con una tasa manual o con el botón **Recargar BCV**
cuando exista una tasa VEF/VES cargada.

### Otra PC con Odoo CE 19 (instalación principal)

1. Copiar la carpeta `product_custom_margin` en el `addons_path` de esa
   instalación (por ejemplo `C:\odoo\addons\product_custom_margin`).
2. Actualizar el módulo:

```powershell
& "C:\Program Files\Odoo 19.0.20261023\python\python.exe" `
  "C:\Program Files\Odoo 19.0.20261023\server\odoo-bin" `
  -c "C:\Program Files\Odoo 19.0.20261023\server\odoo.conf" `
  -d odoo -u product_custom_margin --no-http --stop-after-init
```

3. Reiniciar el servicio de Odoo (`Restart-Service odoo-server-19.0` como
   administrador) y recargar el navegador.
4. Verificar la configuración de la sección 4 (compañía USD, VEF activa,
   impuesto de venta único por producto, producto de bienes con inventario y POS)
   y el mapeo fiscal del impuesto incluido.

## 7. Pruebas

Suite del addon: **50 pruebas** (`24` de margen de producto + `26` de compras y
facturas). Se ejecutan sobre una base temporal, nunca sobre `odoo_atlas` en uso:

```powershell
& "C:\Program Files\Odoo 19.0.20261023\python\python.exe" `
  "C:\Program Files\Odoo 19.0.20261023\server\odoo-bin" `
  -c "C:\Users\Antho\Downloads\odoo_atlas\instance\odoo-atlas.conf" `
  -d odoo_margin_test --db-filter="^odoo_margin_test$" `
  --addons-path="C:\Program Files\Odoo 19.0.20261023\server\odoo\addons,C:\Users\Antho\source\repos\nvznc\Odoo-Atlas\addons" `
  -u product_custom_margin --test-enable --test-tags /product_custom_margin `
  --no-http --stop-after-init --log-level=test
```

Resultado esperado: `0 failed, 0 error(s) of 50 tests`.

Cobertura: fórmula y redondeo, descuento, conversión de UdM, promedio ponderado
de líneas duplicadas, aplicación manual y automática en orden de compra, factura
directa y desde orden, costo editable en borrador, IVA de compra incluido, tasa
BCV por defecto desde `res.currency.rate`, costo 5 USD con 30 % que produce un
precio final de 7,14 USD con IVA incluido, reemplazo de impuesto excluido por
incluido sin duplicar impuestos, validaciones de margen, tasas y múltiples
impuestos, nota de crédito sin efecto, regresión del margen de producto,
conservación de la ganancia con precios bajos, productos con variantes y
reversión controlada al pasar a borrador, cancelar, eliminar borradores y
bloqueo cuando el producto cambió después de la factura.

## 8. Limitaciones y decisiones confirmadas

* La fórmula implementada usa `/(1 − Ganancia/100)` (margen financiero sobre el
  precio final) y el resultado es el precio final con IVA incluido, según lo
  solicitado: costo 5 USD y ganancia 30 % → **7,14 USD finales**.
* Nota contable: al incluir el IVA dentro del precio final, el IVA recaudado no
  es ingreso de la empresa. El margen comercial sobre la base neta es menor que
  el porcentaje escrito sobre el precio final; el addon respeta la convención
  pedida (precio final = costo ajustado / (1 − ganancia)).
* La tasa Binance es manual (promedio P2P de compra) y no se consulta a
  Binance; la tasa BCV se lee de las tasas guardadas en Odoo.
* El costo capturado es la mercadería neta de IVA de la línea. Si el IVA de
  compra no fuera recuperable, debe incluirse manualmente en el costo.
* Reversión: pasar a borrador, cancelar o eliminar un borrador aplicado restaura
  costo, precio final, ganancia e impuesto anteriores del producto. Si el
  producto fue modificado después por otro proceso, la operación se bloquea con
  un error para no sobrescribir cambios recientes; en ese caso ajuste el
  producto manualmente o use una nota de crédito. La reversión restaura el
  maestro de producto; no deshace asientos contables ni regularizaciones de
  valoración históricas.
* Si una factura agrupa varias órdenes de compra, la cabecera de la factura
  conserva las tasas de la primera orden agrupada; revise las tasas antes de
  validar o genere una factura por orden.
* `standard_price` es por compañía, pero `list_price` es un campo de la
  plantilla del producto y puede ser compartido entre compañías si el producto
  tiene `company_id = False`.
* En productos con **varias variantes**, la aplicación desde una compra actualiza
  el costo de la variante comprada y calcula el precio final y la ganancia de la
  plantilla con ese costo; la edición manual de **Ganancia (%)** en la plantilla
  multi-variante no recalcula el precio automáticamente. Para esos productos se
  recomienda fijar el precio desde compras o administrar el margen por variante.
* El addon no define automáticamente el mapeo de impuestos de `pos_ve_fiscal`
  ni programa la impresora fiscal; debe configurarse el impuesto incluido como
  Tasa 1 incluida.
* No incluye flete, aranceles ni costos de aterrizaje (landed costs). El costo
  capturado corresponde a la mercadería neta de la línea.
* El precio actualizado se refleja en el POS al recargar datos o abrir una
  sesión nueva; pedidos ya creados no se reprecian.
* Cambiar `Binance/BCV` en una orden ya confirmada y volver a pulsar **Aplicar**
  recalcula el precio con las tasas actuales de esa orden; no modifica pedidos
  POS históricos.

## 9. Estructura

```text
product_custom_margin/
|-- __init__.py
|-- __manifest__.py
|-- LICENSE
|-- README.md
|-- models/
|   |-- __init__.py
|   |-- margin_mixin.py          # tasas, margen, validaciones y aplicación
|   |-- product_template.py      # margen del producto (base existente)
|   |-- product_product.py       # costo, precio final, impuesto incluido y sincronización
|   |-- purchase_order.py        # cabecera, botón, confirmación y herencia a factura
|   |-- purchase_order_line.py   # costo neto y previsualización por línea
|   |-- account_move.py          # botón, aplicación al validar y reversión
|   |-- account_move_line.py     # costo editable y previsualización
|   `-- product_custom_margin_log.py  # estado anterior/aplicado para reversión
|-- views/
|   |-- product_views.xml
|   |-- purchase_views.xml
|   `-- account_move_views.xml
|-- security/
|   |-- ir.model.access.csv
|   `-- product_custom_margin_security.xml
|-- migrations/19.0.1.1.0/       # inicialización histórica del margen
`-- tests/
    |-- test_product_margin.py
    `-- test_purchase_margin.py
```
