# Custom Margin — Compras, Inventario y POS (Venezuela)

Módulo para **Odoo CE 19** que lleva el margen financiero del producto al flujo de
compras. La tasa Binance manual y la tasa BCV se capturan en la cabecera del
documento; el cálculo es **por línea de producto**: costo unitario, % de
ganancia, precio de venta, IVA (porcentaje y monto) y precio final, todos
editables y con recálculo automático.

| Elemento | Valor |
|---|---|
| Nombre técnico | `product_custom_margin` |
| Versión | `19.0.9.0.1` |
| Licencia | LGPL-3 |
| Dependencias | `product`, `purchase`, `purchase_stock` |
| Dependencias opcionales | `currency_rate_bcv`, `pos_bcv_multi_currency`, `pos_ve_fiscal` (no son necesarias para instalar) |
| Repositorio | <https://github.com/nvznc/Odoo-Atlas> |

## 1. Fórmula por línea

```text
Costo ajustado = Costo unitario USD × Tasa Binance USDT (Bs/USDT) / Tasa BCV (Bs/USD)
Precio de venta = Costo ajustado / (1 − % de ganancia / 100)      (sin IVA)
IVA (USD)       = Precio de venta × IVA % / 100
Precio final    = Precio de venta + IVA
```

* La ganancia es un **margen financiero sobre el precio de venta sin IVA**, no un
  recargo lineal sobre el costo.
* El **Precio de venta** se redondea a la precisión de la moneda (USD, 2
  decimales). El monto de IVA y el **Precio final** también se redondean a la
  moneda.
* El **Precio final** es el precio que paga el cliente: precio de venta más IVA.
  El POS suma el IVA del producto sobre el precio de lista y cobra el precio
  final.
* El **% de ganancia** de la línea es independiente para cada producto; no hay
  una ganancia general para toda la orden o factura.

### Ejemplo: costo 5 USD, ganancia 30 %, IVA 16 %

| Campo | Valor |
|---|---:|
| Costo unitario | 5,00 USD |
| Binance = BCV (factor 1) | 100 / 100 |
| % de ganancia | 30,00 % |
| Precio de venta | 5,00 / 0,70 = **7,14 USD** |
| IVA (%) | 16,00 % |
| IVA (USD) | 7,14 × 16 % = **1,14 USD** |
| Precio final | 7,14 + 1,14 = **8,28 USD** |

En el producto se guarda costo 5,00 USD, precio de lista 7,14 USD (sin IVA) y el
impuesto de venta 16 % excluido. El POS cobra 8,28 USD (7,14 + 1,14 de IVA) y en
bolívares 8,28 × tasa BCV.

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
| Precio de venta | 2,774103 / 0,70 = **3,96 USD** |
| IVA 16 % | 0,63 USD |
| Precio final | **4,59 USD** |
| Equivalente en Bs a tasa BCV | 4,59 × 200 = **918,00 Bs** |

## 2. Campos por línea (orden en la lista)

Cada línea de la orden de compra y de la factura de proveedor tiene estos campos
editables, en este orden:

1. **Costo unitario (USD)**
2. **% de ganancia**
3. **Precio de venta**
4. **IVA (%)**
5. **IVA (USD)** (monto del IVA)
6. **Precio final**
7. **% desc. línea** (campo `discount` de Odoo, visible al final)
8. **Precio final (Bs)** (opcional, oculto por defecto)

### Comportamiento al editar

| El usuario edita | Resultado automático |
|---|---|
| **Costo unitario** | Mantiene el % de ganancia; recalcula precio de venta, IVA y precio final |
| **% de ganancia** | Recalcula precio de venta, IVA y precio final |
| **Precio de venta** | Recalcula % de ganancia, IVA y precio final |
| **% desc. línea** | Solo recalcula el **Costo unitario** (`precio de compra × (1 − descuento / 100)`); mantiene el **Precio de venta**, el IVA y el Precio final, y ajusta automáticamente el **% de ganancia** |
| **IVA (%)** | Mantiene precio de venta y ganancia; recalcula monto de IVA y precio final |
| **IVA (USD)** | Mantiene precio de venta y ganancia; recalcula % de IVA y precio final |
| **Precio final** | Mantiene el % de IVA; recalcula precio de venta = Precio final / (1 + IVA % / 100), monto de IVA y **% de ganancia** |

* El **Costo unitario (USD)** escrito en la línea sincroniza el precio unitario
  de Odoo (`price_unit`) y recalcula Subtotal, IVA y Total general de la OC y
  su factura, aunque el producto se haya creado sin costo o el precio esté en
  cero (desde `19.0.7.0.0`).
* El **IVA (%)** y el **IVA (USD)** escritos en la línea sincronizan los
  impuestos de compra (`tax_ids`): IVA 0 deja la línea sin impuesto de compra y
  una tasa mayor usa el impuesto de compra porcentual de la compañía con esa
  tasa. Aplica a órdenes de compra y facturas directas de proveedor (desde
  `19.0.7.0.0`).

Regla de descuento en compras (Venezuela): el **% de descuento** solo reduce el
**Costo unitario**; no reduce ni recalcula el **Precio de venta**. Ejemplo con
costo 5,00 USD, precio de venta 7,14 USD, IVA 16 % y ganancia 30 %: al aplicar
10 % de descuento el costo pasa a 4,50 USD, el precio de venta sigue en 7,14 USD,
el IVA sigue en 1,14 USD, el precio final sigue en 8,28 USD y la ganancia sube a
36,97 %. Si el descuento se captura al crear la línea (antes de fijar un precio
de venta), el costo sugerido ya nace con el descuento y el precio de venta se
calcula con la ganancia indicada.

* Al agregar un producto, el **Costo unitario** se propone desde el precio de
  compra con descuento, sin impuestos y en USD; el **% de ganancia** se propone
  desde la Ganancia (%) actual del producto; el **IVA (%)** se propone desde el
  impuesto de venta porcentual del producto para la compañía.
* El costo, la ganancia, el precio de venta, el IVA y el precio final quedan
  guardados en la línea; al aplicar se usan exactamente esos valores.
* Si se muestra y edita el **Precio unitario** de Odoo (`price_unit`), el Costo
  unitario se recalcula desde ese precio y se mantiene la ganancia de la línea.
* Si se cambia una tasa Binance o BCV en la cabecera, cada línea recalcula su
  precio de venta con su propio % de ganancia y luego su IVA y precio final.
* Validaciones: % de ganancia menor a 100 %, tasas no negativas, IVA no negativo
  y costo/precios/IVA no negativos.

### Descuentos globales de compra

* Disponibles en la **orden de compra** (borrador/enviada) y en la **factura de
  proveedor** (borrador). No aplican a notas de crédito ni a facturas de
  cliente.
* En el lado izquierdo del pie de totales (enfrente del monto total) se muestran
  dos bloques independientes: **Descuento global 1** y **Descuento global 2 de
  compra**. Cada uno admite **Porcentaje** o **Monto fijo** y tiene sus botones
  propios **Aplicar descuento global** / **Quitar descuento** (y
  **Aplicar descuento global 2** / **Quitar descuento 2**). El monto fijo se
  expresa en la moneda del documento y **antes de IVA**.
* Los descuentos sucesivos son **multiplicativos**: `40 % + 4 % = 42,4 %`, no
  `44 %`. Se puede aplicar o quitar cualquiera de los dos sin borrar el otro.
  En monto fijo el global 1 se reparte sobre la base posterior al descuento de
  línea y el global 2 sobre la base restante después del global 1.
* Al aplicar se materializa en el campo `discount` de cada línea de producto:
  * Se combina de forma **multiplicativa** con el descuento de línea:
    `efectivo = 100 × (1 − (1 − d_línea/100) × (1 − g1/100) × (1 − g2/100))`.
    Ejemplo: 10 % de línea + 10 % global = **19 %** (no 20 %).
  * Se guarda el descuento original de la línea y, aparte, los porcentajes
    aplicados de cada global, por lo que reaplicar el mismo global es
    idempotente y **Quitar descuento** restaura exactamente el descuento de
    línea original.
  * Se conservan aparte el **Costo unitario** y el **Precio de venta** escritos
    en el formulario: el costo baja con el factor global, el precio de venta no
    se modifica y, al quitar ambos globales, se restauran exactamente los
    valores originales (no un resultado de fórmula). El **% de ganancia** se
    recalcula automáticamente.
  * En monto fijo se reparte proporcional al neto de cada línea con un residuo de
    redondeo determinista en la última línea; puede existir una diferencia de
    céntimos por la precisión de 2 decimales de `discount`.
* Si hay un descuento escrito sin aplicar (o pendiente tras cambiar líneas), se
  muestra **Descuento global pendiente** y se bloquea la confirmación/validación
  hasta pulsar Aplicar o Quitar. Con cualquiera de los dos globales pendiente se
  bloquea la confirmación de la OC y la validación de la factura.
* La factura creada desde una orden hereda los descuentos globales ya aplicados
  en las líneas y la cabecera (ambos, con sus bases originales) sin volver a
  aplicarlos. En la factura pueden cambiarse o quitarse mientras esté en
  borrador.
* Parámetro opcional `product_custom_margin.max_global_discount_percent`: limita
  el porcentaje global efectivo para usuarios que no sean gerentes de compras ni
  de contabilidad. Vacío o `0` significa sin límite. Aplica a ambos globales.
* Validaciones: porcentaje global de 0 a menos de 100 %, monto fijo mayor a cero
  y menor a la base neta de las líneas, valores no negativos.
* El PDF de la orden de compra y de la factura de proveedor muestra las filas
  **Descuento global** y **Descuento global 2** con su monto antes de la base
  imponible cuando aplica.
* Al confirmar la orden, Odoo guarda en `product.supplierinfo` el descuento
  **original** de la línea, no el combinado con los globales.

## 3. Ocultar o mostrar columnas (filtrado de campos)

En la lista de productos de la orden de compra y de la factura de proveedor:

* **Precio unitario** (el campo original de Odoo, `price_unit`), **Impuestos** e
  **Importe** (`price_subtotal`) quedan como columnas **opcionales ocultas por
  defecto**.
* **% desc. línea** queda visible por defecto al final, después de **Precio
  final**. El descuento global no agrega una columna por línea: se controla en el
  bloque de totales.
* Las columnas opcionales se pueden **mostrar u ocultar** desde el icono de
  filtrado/columnas opcionales del encabezado de la tabla (el mismo que usa Odoo
  para las columnas opcionales). La selección se recuerda por usuario.
* Por defecto se ven, en este orden: **Producto, Cantidad, Costo unitario,
  % de ganancia, Precio de venta, IVA (%), IVA (USD), Precio final y
  % desc. línea**. **Precio final (Bs)** está oculto y también se puede activar.
* En la factura de proveedor se mantiene el mismo orden y filtrado. Las columnas
  de margen solo aparecen en facturas de proveedor (`in_invoice`).

## 4. Cabecera del documento

Solo quedan en la cabecera las tasas generales del documento:

* **Tasa Binance USDT (Bs)** — manual, por documento; escribir el promedio P2P
  de compra de USDT de Binance.
* **Tasa BCV (Bs/USD)** — se completa con la última tasa VEF/VES guardada en
  `res.currency.rate`; editable y con botón **Recargar BCV**.
* Fecha y origen de la tasa BCV (`BCV` o `Manual`).
* **Descuento global de compra**: tipo (porcentaje/monto fijo), valor, monto
  estimado, motivo opcional y botones Aplicar/Quitar en el lado izquierdo del
  pie de totales, enfrente del monto total.

El campo general de ganancia (%) de la cabecera fue eliminado: la ganancia vive
en cada línea de producto.

## 5. Aplicar los valores a Inventario y Producto

### Orden de compra

* Botón **Aplicar costo y precio** en la cabecera: aplica a los productos los
  valores actuales de cada línea (costo, precio de venta, % de ganancia, IVA %).
* Los botones **Aplicar descuento global** y **Quitar descuento** actualizan las
  líneas y su margen; el costo y precio resultantes se aplican al producto con
  **Aplicar costo y precio** o automáticamente al confirmar.
* Al confirmar/aprobar la orden se aplica automáticamente si Binance y BCV son
  mayores a cero. Si faltan, la compra se confirma normalmente sin tocar el
  producto.
* **¿Hace falta mantener el botón?** Sí, se mantiene porque permite aplicar y
  revisar el producto desde una cotización u orden en borrador antes de
  confirmarla, o reaplicar tras cambiar tasas. Al confirmar la orden el botón no
  es obligatorio porque la aplicación es automática.
* Las plantillas PDF de **Solicitud de cotización** y **Orden de compra** omiten
  el bloque de dirección de envío cuando el almacén comparte contacto o
  dirección con la compañía, para no repetir el encabezado (`19.0.9.0.1`).

### Factura de proveedor

* La factura creada desde una orden de compra hereda las tasas de la cabecera,
  los descuentos globales aplicados (ambos, con sus bases originales) y el
  costo, % de ganancia, IVA % y descuento de cada línea de compra sin aplicar
  dos veces los globales.
* Botón **Aplicar costo y precio** en facturas en borrador: aplica sin validar.
* Al validar la factura (`Confirm` / `action_post`) se aplica automáticamente.
* **Reversión controlada:** al pasar una factura validada a borrador, cancelarla,
  cancelar un borrador aplicado o eliminar un borrador aplicado, se restauran el
  costo, precio de venta, ganancia e impuesto de venta anteriores del producto.
  Solo se revierte si el producto conserva exactamente los valores aplicados por
  esa factura; si otro proceso lo modificó después, Odoo bloquea la operación con
  un mensaje explicativo.
* Las notas de crédito de proveedor (`in_refund`) no modifican costo ni precio.

Las facturas de cliente y otros asientos no muestran estos campos ni se ven
afectados.

## 6. Qué se actualiza en el producto

* **Inventario → Costo (`product.product.standard_price`)**: costo unitario
  neto en USD, en la compañía del documento. Se escribe sin el contexto
  `disable_auto_revaluation`, por lo que Odoo registra el historial de valoración
  (`product.value`) cuando corresponde.
* **Producto → Precio de venta (`product.template.list_price`)**: **Precio de
  venta sin IVA** de la línea, redondeado a la precisión de la moneda.
* **Producto → Ganancia (%) (`product.template.margin_percent`)**: margen
  efectivo resultante entre el costo aplicado y el precio de venta redondeado.
* **Impuesto de venta del producto para la compañía del documento**:
  * Se reemplazan los impuestos de venta de esa compañía por **un único
    impuesto porcentual con IVA excluido** a la tasa **IVA (%)** de la línea.
  * Se reutiliza el impuesto existente de la compañía con la misma tasa y
    `price_include` falso (por ejemplo, el IVA 16 % excluido actual).
  * Si no existe, se crea copiando el impuesto actual del producto o el impuesto
    de venta por defecto de la compañía, con `price_include_override =
    tax_excluded` y el nombre `IVA X%`.
  * Si un producto venía con un impuesto con IVA incluido, se le asigna el
    impuesto excluido equivalente. El POS vuelve a sumar el IVA sobre el precio
    de venta.
  * Los impuestos de venta de otras compañías del mismo producto no se tocan.
  * Si el producto no tiene impuesto de venta en la compañía y la línea tiene
    IVA 0 %, no se agrega impuesto.
* Si un mismo producto aparece en varias líneas del documento, se usan costo,
  precio de venta y % de IVA promedio ponderados por cantidad.
* Productos con impuesto de compra incluido en el precio: el costo se toma del
  subtotal neto de la línea (sin el impuesto incluido).
* Cantidades en otra unidad de medida (empaque, docena, etc.): el costo se
  convierte a la unidad base del producto.
* **Historial de aplicación (`product.custom.margin.log`)**: guarda por factura
  y producto el estado anterior y aplicado (costo, precio de venta, ganancia e
  impuestos de la compañía), además del usuario que aplicó/revirtió, tipo y valor
  de ambos descuentos globales, monto descontado, tasas Binance/BCV y motivo. Lo usa la
  reversión controlada; los usuarios contables pueden consultarlo y los
  administradores contables tienen CRUD, con regla por compañía.

## 7. Configuración recomendada (Venezuela)

### 7.1 Compañía y monedas

| Ajuste | Valor recomendado |
|---|---|
| Moneda de la compañía | **USD** |
| Moneda BCV | **VEF** activa |
| `account_price_include` de la compañía | **`tax_excluded`** (precio de venta sin IVA) |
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
* Límite opcional de descuento global: cree el parámetro de sistema
  `product_custom_margin.max_global_discount_percent` con el porcentaje máximo
  (por ejemplo `20`). Los usuarios sin `purchase.group_purchase_manager` ni
  `account.group_account_manager` no podrán aplicar un descuento global efectivo
  mayor; vacío o `0` desactiva el límite.

### 7.2 Punto de venta

| Ajuste | Valor recomendado |
|---|---|
| Diario de ventas / moneda del POS | **USD** (el POS de `pos_bcv_multi_currency` trabaja en USD y muestra/cobra Bs) |
| Listas de precios del POS | En USD (o sin lista de precios; el POS de DIGITEL no usa lista) |
| Pestaña BCV del POS | `bcv_enabled` activo, `bcv_currency_id = VEF` |
| Métodos de pago | Asignar moneda; los métodos VEF con diario VEF y los USD con diario USD |
| Control de caja Bs | Método de efectivo Bs con diario `cash` en VEF y cuentas de pérdida/ganancia |
| `pos_ve_fiscal` | Dispositivo fiscal asignado al POS; impuesto **IVA 16 % excluido** mapeado como Tasa 1 **excluded** y Tasa 1 física de la impresora configurada como **excluida** |

El addon **no escribe precios en bolívares en el producto**: actualiza el precio
de venta en USD sin IVA y `pos_bcv_multi_currency` convierte el total (con IVA)
a Bs con la tasa BCV congelada de la sesión/pedido al cobrar. Si el POS ya está
abierto, recargue los datos del POS o abra una sesión nueva para ver los precios
nuevos; las líneas ya agregadas a un pedido conservan su precio.

### 7.3 Producto

* Tipo **Bienes**, **Rastrear inventario** activo, casillas **Ventas**,
  **Punto de venta** y **Compras** marcadas (como en la ficha de referencia).
* Impuesto de venta inicial: **16 % excluido**. El addon reutiliza o crea el
  impuesto excluido equivalente a la tasa IVA (%) de la línea y deja un solo
  impuesto de venta para la compañía en el producto.
* **Precio de venta** y **Costo** son los campos estándar de Odoo; no se crean
  campos paralelos.
* Método de costeo recomendado: **Precio estándar** (`standard`). Con **AVCO** o
  **FIFO** Odoo recalcula `standard_price` desde la valoración de inventario y
  puede sobrescribir el costo capturado; el precio de venta calculado sí se
  mantiene, pero revise la política de costeo antes de usar el addon con esos
  métodos.

### 7.4 Orden de compra de referencia

Con los datos de la captura (6 líneas, moneda USD, impuesto de compra 16 %,
descuento 3 %), el costo neto de la línea de ejemplo es 1,849402 USD; al
escribir la tasa Binance y el % de ganancia en la línea, la tasa BCV se completa
sola y las columnas muestran precio de venta, IVA y precio final antes de
aplicar.

## 8. Compatibilidad con los addons venezolanos

* **`currency_rate_bcv`**: el addon lee `res.currency.rate.company_rate` de la
  última tasa VEF/VES con fecha menor o igual a la fecha del documento y
  compañía raíz, igual que `pos_bcv_multi_currency`. No modifica tasas.
* **`pos_bcv_multi_currency`**: no se modifica. El precio de venta actualizado
  en `product.template.list_price` es el que carga el POS en USD y convierte a
  Bs; el POS suma el IVA del impuesto excluido del producto.
* **`pos_ve_fiscal`**: no se modifica ni se declara dependencia. El addon no
  toca métodos de pago, sesiones ni el puente fiscal. Como asigna al producto un
  impuesto de venta excluido a la tasa indicada, mantenga el mapeo fiscal de ese
  impuesto como `tax_mode = excluded` y la Tasa 1 de la impresora como excluida.
* **`product_custom_margin`**: este addon **es** la evolución de
  `product_custom_margin`; conserva el campo **Ganancia (%)** y su
  comportamiento en la ficha del producto.

## 9. Instalación y actualización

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
4. Verificar la configuración de la sección 7 (compañía USD, VEF activa,
   impuesto 16 % excluido, producto de bienes con inventario y POS).

## 10. Pruebas

Suite del addon: **74 pruebas** (`24` de margen de producto + `50` de compras y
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

Resultado esperado: `0 failed, 0 error(s) of 74 tests`.

Cobertura: fórmula y redondeo por línea, desglose IVA/precio final, ganancia
independiente por producto, edición de costo/ganancia/precio de venta/
% desc. línea/IVA %/monto IVA/precio final con recálculo automático, descuento
que solo afecta el costo unitario manteniendo el precio de venta (por ORM y
formulario), edición vía formulario, columnas opcionales y orden visible en
compras y facturas, cambio de tasas en cabecera, conversión de UdM, promedio
ponderado de líneas duplicadas, aplicación manual y automática en orden y
factura, herencia orden → factura, IVA de compra incluido, impuesto de venta
incluido previo convertido a excluido, tasa BCV por defecto, validaciones,
reversión controlada, **descuento global porcentual y fijo, combinación
multiplicativa, idempotencia, quitar/restaurar, reparto y redondeo, bloqueo de
confirmación/validación con descuento pendiente, herencia orden → factura sin
doble aplicación, auditoría en el historial, reaplicación tras reescribir el
descuento de línea, campos/botones en vistas y plantillas PDF**, y regresión del
margen de producto.

## 11. Limitaciones y decisiones

* La ganancia se calcula como margen financiero sobre el **precio de venta sin
  IVA**: costo 5 USD y 30 % → precio de venta 7,14 USD; con IVA 16 % el precio
  final es 8,28 USD. El IVA recaudado no es ingreso de la empresa.
* La tasa Binance es manual (promedio P2P de compra) y no se consulta a
  Binance; la tasa BCV se lee de las tasas guardadas en Odoo.
* El costo capturado es la mercadería neta de IVA de la línea. Si el IVA de
  compra no fuera recuperable, debe incluirse manualmente en el costo.
* Al validar la factura se aplica el costo; al pasarla a borrador, cancelarla o
  eliminar un borrador aplicado se revierte de forma controlada. Si el producto
  fue modificado después por otro proceso, la operación se bloquea con un error;
  ajuste el producto manualmente o use una nota de crédito. La reversión restaura
  el maestro de producto; no deshace asientos contables ni regularizaciones
  históricas de valoración.
* Si una factura agrupa varias órdenes de compra, la cabecera de la factura
  conserva las tasas de la primera orden agrupada; revise las tasas antes de
  validar o genere una factura por orden. Cada línea conserva su descuento
  efectivo combinado.
* Los descuentos globales (1 y 2) solo se aplican o quitan en orden en
  borrador/enviada o factura de proveedor en borrador; al confirmar/validar se
  bloquean. No aplican a notas de crédito (`in_refund`) ni a facturas de cliente.
* En monto fijo se reparte por base neta de cada línea y se convierte a porcentaje
  por línea; por la precisión de 2 decimales de `discount` puede haber diferencias
  de céntimos respecto al monto fijo. Los descuentos se reparten
  secuencialmente (global 1 y luego global 2 sobre la base restante). El
  porcentaje debe ser menor a 100 % y el monto fijo menor a la base neta; no se
  permite dejar el documento en cero.
* Los descuentos globales se materializan en el `discount` de las líneas, por lo
  que los totales, impuestos, listas, portal, PDF, análisis de compras y
  valoración de inventario de Odoo lo reflejan automáticamente. El PDF añade las
  filas informativas **Descuento global** y **Descuento global 2**.
* Mientras algún global esté aplicado, el campo `% desc. línea` muestra el
  descuento combinado y una edición manual de ese campo se toma como nuevo
  descuento original y se vuelve a combinar con los globales. Para editar
  libremente el descuento de línea, pulse primero **Quitar descuento** y
  **Quitar descuento 2**.
* `standard_price` es por compañía, pero `list_price` es un campo de la
  plantilla del producto y puede ser compartido entre compañías si el producto
  tiene `company_id = False`.
* En productos con **varias variantes**, la aplicación desde una compra actualiza
  el costo de la variante comprada y calcula el precio de venta y la ganancia de
  la plantilla con ese costo; la edición manual de **Ganancia (%)** en la
  plantilla multi-variante no recalcula el precio automáticamente. Para esos
  productos se recomienda fijar el precio desde compras o administrar el margen
  por variante.
* No incluye flete, aranceles ni costos de aterrizaje (landed costs). El costo
  capturado corresponde a la mercadería neta de la línea.
* El precio actualizado se refleja en el POS al recargar datos o abrir una
  sesión nueva; pedidos ya creados no se reprecian.
* Cambiar `Binance/BCV` en una orden ya confirmada y volver a pulsar **Aplicar**
  recalcula el precio con las tasas actuales de esa orden; no modifica pedidos
  POS históricos.

## 12. Estructura

```text
product_custom_margin/
|-- __init__.py
|-- __manifest__.py
|-- LICENSE
|-- README.md
|-- models/
|   |-- __init__.py
|   |-- margin_mixin.py          # tasas, campos y cálculo bidireccional por línea
|   |-- product_template.py      # margen del producto (base existente)
|   |-- product_product.py       # costo, precio de venta, impuesto excluido y sincronización
|   |-- purchase_order.py        # cabecera, botón, confirmación, tasas y herencia a factura
|   |-- purchase_order_line.py   # cálculo por línea y herencia a factura
|   |-- account_move.py          # botón, aplicación al validar y reversión
|   |-- account_move_line.py     # cálculo por línea de factura
|   `-- product_custom_margin_log.py  # estado anterior/aplicado para reversión
|-- views/
|   |-- product_views.xml
|   |-- purchase_views.xml
|   |-- account_move_views.xml
|   `-- report_templates.xml      # fila Descuento global en PDF de OC y factura
|-- security/
|   |-- ir.model.access.csv
|   `-- product_custom_margin_security.xml
|-- migrations/19.0.1.1.0/       # inicialización histórica del margen
`-- tests/
    |-- test_product_margin.py
    `-- test_purchase_margin.py
```
