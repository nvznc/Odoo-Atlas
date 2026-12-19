# Custom Margin — Compras, Inventario y POS (Venezuela)

Módulo para **Odoo CE 19** que lleva el margen financiero del producto al flujo de
compras. Permite capturar la tasa Binance USDT, tomar la tasa BCV desde Odoo y
calcular el precio de venta en USD para el POS venezolano, actualizando el costo
en Inventario y el precio de venta en Producto.

| Elemento | Valor |
|---|---|
| Nombre técnico | `product_custom_margin` |
| Versión | `19.0.2.0.0` |
| Licencia | LGPL-3 |
| Dependencias | `product`, `purchase`, `purchase_stock` |
| Dependencias opcionales | `currency_rate_bcv`, `pos_bcv_multi_currency`, `pos_ve_fiscal` (no son necesarias para instalar) |
| Repositorio | <https://github.com/nvznc/Odoo-Atlas> |

## 1. Fórmula

```text
Costo ajustado = Costo unitario USD × Tasa Binance USDT (Bs/USDT) / Tasa BCV (Bs/USD)
Precio venta   = Costo ajustado / (1 − Ganancia financiera / 100)
```

La ganancia es un **margen financiero sobre el precio de venta**, no un recargo
lineal sobre el costo. Es la misma convención del campo **Ganancia (%)** del
producto:

```text
Ganancia (%) = (Precio de venta − Costo) / Precio de venta × 100
```

Ejemplo con la línea de la orden de compra de referencia:

| Dato | Valor |
|---|---:|
| Precio unitario de compra | 1,9066 USD |
| Descuento de la línea | 3 % |
| Costo neto para inventario | **1,849402 USD** |
| Tasa Binance manual | 300 Bs/USDT |
| Tasa BCV | 200 Bs/USD |
| Ganancia financiera | 30 % |
| Costo ajustado | 1,849402 × 300 / 200 = 2,774103 USD |
| Precio de venta sin IVA | 2,774103 / 0,70 = **3,963004 USD** |
| Precio de lista guardado | **3,96 USD** (redondeado a la moneda) |
| Equivalente en Bs a tasa BCV | 3,963004 × 200 = **792,60 Bs** |

El precio de lista se guarda **sin IVA**. Con el impuesto de venta del 16 %
configurado como excluido, el POS suma el IVA y cobra 4,59 USD (3,96 × 1,16)
equivalentes a 918,72 Bs a la tasa BCV de 200. El IVA no forma parte del margen.

### Ganancia del producto vs. ganancia de la compra

En la compra se conserva la ganancia financiera escrita por el usuario (30 % en
el ejemplo). En el producto, **Ganancia (%)** queda en el margen efectivo
resultante entre el costo real y el precio de lista:

```text
(3,96 − 1,849402) / 3,96 × 100 = 53,30 %
```

Ese 53,30 % incluye el efecto cambiario (Binance/BCV) y el margen financiero del
30 %. Es el valor coherente con la definición del campo del producto: si luego
se edita manualmente el costo o la ganancia en la ficha, el addon recalcula el
precio con la fórmula costo / (1 − ganancia).

## 2. Qué agrega

### Orden de compra

* Grupo **Cálculo de venta en Bs (Venezuela)**:
  * **Tasa Binance USDT (Bs)** — manual, por documento.
  * **Ganancia financiera (%)** — margen sobre el precio de venta.
  * **Tasa BCV (Bs/USD)** — se completa con la última tasa VEF/VES guardada en
    `res.currency.rate`; es editable y tiene el botón **Recargar BCV**.
  * Fecha y origen de la tasa BCV (`BCV` o `Manual`).
* Columnas por línea: **Costo unitario (USD)**, **Precio venta (USD)** y
  **Precio venta (Bs)** (opcional).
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
* Columnas **Precio venta (USD)** y **Precio venta (Bs)** como vista previa.
* Botón **Aplicar costo y precio** en facturas en borrador (aplica sin validar).
* Al validar la factura (`Confirm` / `action_post`) se actualizan el costo en
  Inventario y el precio de venta en Producto.
* Las notas de crédito de proveedor (`in_refund`) no modifican costo ni precio.

Las facturas de cliente y otros asientos no muestran estos campos ni se ven
afectados.

## 3. Qué se actualiza en el producto

* **Inventario → Costo (`product.product.standard_price`)**: costo neto unitario
  en USD, en la compañía del documento. Se escribe sin el contexto
  `disable_auto_revaluation`, por lo que Odoo registra el historial de valoración
  (`product.value`) cuando corresponde.
* **Producto → Precio de venta (`product.template.list_price`)**: precio
  calculado, redondeado a la precisión de la moneda de la compañía.
* **Producto → Ganancia (%) (`product.template.margin_percent`)**: margen
  efectivo resultante.
* Si un mismo producto aparece en varias líneas del documento, se usa su costo
  promedio ponderado por cantidad.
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
| `account_price_include` de la compañía | **`tax_excluded`** (precios sin IVA) |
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
  documento. Indique internamente si usa precio de compra (ask), venta (bid) o
  promedio P2P.

### 4.2 Punto de venta

| Ajuste | Valor recomendado |
|---|---|
| Diario de ventas / moneda del POS | **USD** (el POS de `pos_bcv_multi_currency` trabaja en USD y muestra/cobra Bs) |
| Listas de precios del POS | En USD (o sin lista de precios; el POS de DIGITEL no usa lista) |
| Pestaña BCV del POS | `bcv_enabled` activo, `bcv_currency_id = VEF` |
| Métodos de pago | Asignar moneda; los métodos VEF con diario VEF y los USD con diario USD |
| Control de caja Bs | Método de efectivo Bs con diario `cash` en VEF y cuentas de pérdida/ganancia |
| `pos_ve_fiscal` | Dispositivo fiscal asignado al POS, impuesto 16 % mapeado como Tasa 1 **excluded** y bridged configurado |

El addon **no escribe precios en bolívares en el producto**: actualiza
`list_price` en USD y `pos_bcv_multi_currency` convierte el total a Bs con la
tasa BCV congelada de la sesión/pedido al cobrar. Si el POS ya está abierto,
recargue los datos del POS o abra una sesión nueva para ver los precios nuevos;
las líneas ya agregadas a un pedido conservan su precio.

### 4.3 Producto

* Tipo **Bienes**, **Rastrear inventario** activo, casillas **Ventas**,
  **Punto de venta** y **Compras** marcadas (como en la ficha de referencia).
* Impuesto de venta: **16 % excluido** (un solo impuesto por producto para no
  romper la emisión fiscal de `pos_ve_fiscal`). El texto de Odoo
  `(= $1,16 impuestos incluidos)` junto al precio indica el total con IVA; el
  precio de lista sigue siendo la base sin IVA.
* **Precio de venta** y **Costo** son los campos estándar de Odoo; no se crean
  campos paralelos.
* Método de costeo recomendado: **Precio estándar** (`standard`), que es el que
  usan las compañías de las bases revisadas. Con **AVCO** o **FIFO** Odoo
  recalcula `standard_price` desde la valoración de inventario y puede
  sobrescribir el costo capturado; el precio de venta calculado sí se mantiene,
  pero revise la política de costeo antes de usar el addon con esos métodos.

### 4.4 Orden de compra de referencia

Con los datos de la captura (6 líneas, moneda USD, impuesto de compra 16 %,
descuento 3 %), el costo neto de la línea de ejemplo es 1,849402 USD; al
escribir la tasa Binance y la ganancia, la tasa BCV se completa sola y las
columnas de precio muestran el resultado antes de aplicar.

## 5. Compatibilidad con los addons venezolanos

* **`currency_rate_bcv`**: el addon lee `res.currency.rate.company_rate` de la
  última tasa VEF/VES con fecha menor o igual a la fecha del documento y
  compañía raíz, igual que `pos_bcv_multi_currency`. No modifica tasas.
* **`pos_bcv_multi_currency`**: no se modifica. El precio actualizado en
  `product.template.list_price` es el que carga el POS en USD y convierte a Bs.
* **`pos_ve_fiscal`**: no se modifica ni se declara dependencia. El addon no
  toca impuestos, métodos de pago, sesiones ni el puente fiscal. Mantenga el
  impuesto 16 % excluido y un solo impuesto por línea para que la prevalidación
  fiscal siga cuadrando.
* **`product_custom_margin`**: este addon **es** la evolución de
  `product_custom_margin`; conserva el campo **Ganancia (%)** y su
  comportamiento en la ficha del producto.

## 6. Instalación y actualización

### Instancia 8070 (`odoo_atlas`)

La carpeta del addon está en
`C:\Users\Antho\Downloads\odoo_atlas\addons\product_custom_margin`. Para
actualizar desde esta versión:

```powershell
# Detener el servicio (PowerShell como administrador) o usar una copia de la base
Restart-Service odoo-atlas-19.0

& "C:\Program Files\Odoo 19.0.20261023\python\python.exe" `
  "C:\Program Files\Odoo 19.0.20261023\server\odoo-bin" `
  -c "C:\Users\Antho\Downloads\odoo_atlas\instance\odoo-atlas.conf" `
  -d odoo_atlas -u product_custom_margin --no-http --stop-after-init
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
   impuesto 16 % excluido, producto de bienes con inventario y POS).

## 7. Pruebas

Suite del addon: **43 pruebas** (`24` de margen de producto + `19` de compras y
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

Resultado esperado: `0 failed, 0 error(s) of 43 tests`.

Cobertura: fórmula y redondeo, descuento, conversión de UdM, promedio ponderado
de líneas duplicadas, aplicación manual y automática en orden de compra, factura
directa y desde orden, costo editable en borrador, IVA de compra incluido,
tasa BCV por defecto desde `res.currency.rate`, validaciones de margen y tasas,
nota de crédito sin efecto, regresión del margen de producto, conservación de la
ganancia con precios bajos y productos con variantes.

## 8. Limitaciones y decisiones a confirmar

* La fórmula implementada usa `/(1 − Ganancia/100)` (margen financiero sobre
  precio). Si el negocio quisiera un recargo sobre el costo sería
  `×(1 + Ganancia/100)`, que es otro resultado.
* El IVA no se incluye en el costo ni en el precio calculado; el margen se mide
  sobre el precio neto sin IVA. Si el IVA de compra no fuera recuperable, el
  costo capturado debe incluir ese IVA manualmente.
* La tasa Binance es manual y no se consulta a Binance; la tasa BCV se lee de
  las tasas guardadas en Odoo.
* Al validar la factura se aplica el costo; pasar una factura a borrador o
  cancelarla **no revierte** automáticamente el costo ni el precio del producto.
  Use notas de crédito o un ajuste explícito.
* Si una factura agrupa varias órdenes de compra, la cabecera de la factura
  conserva las tasas de la primera orden agrupada; revise las tasas antes de
  validar o genere una factura por orden.
* `standard_price` es por compañía, pero `list_price` es un campo de la
  plantilla del producto y puede ser compartido entre compañías si el producto
  tiene `company_id = False`.
* En productos con **varias variantes**, la aplicación desde una compra actualiza
  el costo de la variante comprada y calcula el precio y la ganancia de la
  plantilla con ese costo; la edición manual de **Ganancia (%)** en la plantilla
  multi-variante no recalcula el precio automáticamente. Para esos productos se
  recomienda fijar el precio desde compras o administrar el margen por variante.
* No incluye flete, aranceles ni costos de aterrizaje (landed costs). El costo
  capturado corresponde a la mercadería neta de la línea.
* El precio de venta actualizado se refleja en el POS al recargar datos o abrir
  una sesión nueva; pedidos ya creados no se reprecian.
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
|   |-- margin_mixin.py          # tasas, margen y aplicación a productos
|   |-- product_template.py      # margen del producto (base existente)
|   |-- product_product.py       # costo, precio y sincronización
|   |-- purchase_order.py        # cabecera, botón, confirmación y herencia a factura
|   |-- purchase_order_line.py   # costo neto y previsualización por línea
|   |-- account_move.py          # botón en borrador y aplicación al validar
|   `-- account_move_line.py     # costo editable y previsualización
|-- views/
|   |-- product_views.xml
|   |-- purchase_views.xml
|   `-- account_move_views.xml
|-- migrations/19.0.1.1.0/       # inicialización histórica del margen
`-- tests/
    |-- test_product_margin.py
    `-- test_purchase_margin.py
```
