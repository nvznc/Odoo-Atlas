# POS Venezuela — TFHKA / Xprinter

Addon para **Odoo 19 Community**. Integra:

- Factura fiscal en impresora **TFHKA HKA-80**.
- Ticket **no fiscal** en una Xprinter térmica de 80 mm.
- Reporte X y Reporte Z desde el menú de acciones del POS.
- Moneda contable USD y emisión en Bs usando la tasa congelada en la sesión
  por `pos_bcv_multi_currency` (`bcv_rate`, moneda `bcv_currency_id`/VEF).
- Auditoría de trabajos, idempotencia local y conciliación para resultados
  ambiguos.

Esta primera entrega no emite notas de crédito/débito, no reimprime documentos
de memoria de auditoría y no programa tasas/flags del equipo. No se debe
considerar un reemplazo de la configuración/fiscalización oficial de TFHKA ni
de la revisión del asesor tributario.

## Arquitectura

El POS (navegador) envía la operación al servidor Odoo. El servidor llama al
puente por HTTP; el navegador no recibe el token y no habla directamente con el
COM. El puente puede correr en el mismo servidor (`127.0.0.1`) o en la PC de la
estación de caja con las impresoras conectadas (IP LAN/VPN de la estación).

```text
POS del navegador → Servidor Odoo → puente Windows (estación)
                                        ├─ HKA-80 por COM, RS232 9600 8E1
                                        └─ Xprinter por cola RAW de Windows
```

El puente se entrega en `connector/` como ejecutable nativo de Windows
(`PosVeFiscalBridge.exe`, .NET Framework 4.8, sin Python en la estación). Usa
una cola durable local para impedir que el mismo identificador de trabajo
vuelva a transmitir una factura o un Z. Ante un timeout después de transmitir,
guarda `unknown`; no reenvía comandos fiscales automáticamente. Una
consulta/reconciliación usa S1 y no vuelve a imprimir. Para HKA-80 el puente
interpreta la respuesta S1 delimitada por líneas, conserva el número fiscal y
separa el contador de documentos no fiscales del contador Z. Solo confirma una
operación automáticamente con un número inicial válido y un avance exacto de
un documento. Si faltan lecturas iniciales o hay varios trabajos ambiguos,
bloquea nuevas operaciones fiscales y requiere conciliación manual auditada
desde **Trabajos y auditoría**, usando el comprobante físico.
Antes de transmitir, Odoo estima el total en Bs usando los precios codificados,
el mapeo de impuesto y la precisión del Flag 21; si difiere del total POS más
que la tolerancia configurada, bloquea la factura.

## Instalación del addon

1. Copiar `pos_ve_fiscal` a la ruta de addons, por ejemplo `C:\odoo\addons`.
2. Actualizar la lista de aplicaciones e instalar **POS Venezuela - Impresora
   Fiscal TFHKA**.
3. La compañía debe conservar USD como moneda base y VEF activa para los addons
   BCV existentes. La orden fiscal toma el `bcv_rate`/fecha guardados en la
   sesión/orden; no consulta una tasa nueva durante la emisión.
4. En **Contactos**, completar RIF/CI (`VAT`) y razón social. La factura fiscal
   requiere cliente con esos datos. El ticket Xprinter puede ir a consumidor
   final.

## Configuración TFHKA

1. En **Ajustes → Compañías → POS Venezuela**, habilitar el uso de impresora
   fiscal. Habilitar también el ticket no fiscal solo si la empresa lo permite.
2. En **Punto de Venta → Fiscal Venezuela → Impresoras**, crear el perfil:
   modelo HKA-80, serial, COM, Flag 21/50/63, cola Xprinter de Windows, ancho
   80 mm y parámetros del puente.
3. Confirmar físicamente tasas y flags usando el procedimiento oficial del
   fabricante. Marcar **Equipo fiscal verificado** solo después de comprobar
   modelo, serial, modo fiscal, tasas y comunicación. El addon no altera la
   programación de la memoria fiscal.
   El botón **Consultar estado/modelo (ENQ/SV, no imprime)** solo solicita
   estado e identificación; no emite una factura ni un reporte.
4. En **Mapeo de impuestos**, asignar cada `account.tax` a Exento o Tasa 1–4,
   con porcentaje y modo incluido/excluido coincidentes con la impresora.
   No se infieren tasas por nombre y no se usan porcentajes predeterminados.
5. En cada método de pago POS, indicar su ID TFHKA. Para HKA-80: IDs 01–19
   para moneda nacional y 20–24 solo para divisas. En el modelo HKA-112 el
   manual documenta únicamente IDs 01–16; este addon bloqueará pagos USD en
   ese perfil.
6. El Flag 50 es del equipo, no del método POS. Los perfiles permiten
   documentar Flag 50 e IGTF, pero esta entrega **bloquea facturas fiscales
   pagadas en USD/divisas**: los módulos BCV actuales no registran el IGTF en
   la contabilidad Odoo. Hasta definir una integración contable, use pagos en
   Bs para la HKA o seleccione el ticket Xprinter no fiscal. El 3% del manual
   es un ejemplo de 2022, no un valor por defecto del addon. Cuando Flag 50=01,
   el protocolo exige `199` al final; aun así, no se habilita el cobro fiscal
   en divisas en esta versión.

## Puente Windows (nativo, sin Python en la estación)

Requisitos en la PC del puente: Windows 10/11 con .NET Framework 4.8 (incluido
de fábrica). No se instala Python, runtime adicional, `pip` ni dependencias: el
puente es un único `PosVeFiscalBridge.exe` más `config.json`. El puente requiere
token, valida la IP del cliente (`allowed_clients`), mantiene una cola durable
local y acepta solo operaciones tipadas. No expone un endpoint de bytes serie
arbitrarios. En modo estación separada, el servidor Odoo debe poder alcanzar
`http://<IP_ESTACION>:8765` y el firewall de la estación debe permitir ese
puerto solo desde la IP del servidor; use LAN de confianza o VPN porque el
token viaja en HTTP.

1. Copiar `connector/` a una ruta local de la estación (por ejemplo
   `C:\pos_ve_fiscal_bridge`). Editar `config.json` (o copiar
   `config.example.json`): añadir el puerto COM real a `allowed_com_ports` y
   el nombre real de la cola Xprinter a `allowed_windows_printers`.
2. En PowerShell **como administrador**, dentro de la carpeta copiada:

   ```powershell
   .\install_bridge.ps1 -ServerIp <IP_SERVIDOR_ODOO> -NewToken
   ```

   El script fija `host: "0.0.0.0"`, `allowed_clients` con la IP del servidor,
   crea la regla de firewall solo para esa IP, genera un token aleatorio y lo
   muestra, registra el servicio `OdooVeFiscalBridge` con inicio automático y
   lo arranca. Si la estación es la misma PC del servidor, ejecutar
   `.\install_bridge.ps1 -NewToken` (loopback) y usar
   `bridge_url: http://127.0.0.1:8765`. Para prueba en consola sin registrar
   servicio: añadir `-NoService` y luego ejecutar `.\run_bridge.ps1`.
3. Copiar el token mostrado al campo **Token del puente local** del perfil HKA
   y poner en **URL del puente** `http://<IP_ESTACION>:8765` (o
   `http://127.0.0.1:8765` en loopback).
4. La configuración de ejemplo tiene `simulation_mode=true` y las operaciones
   reales deshabilitadas. El modo simulación no abre COM ni imprime. Verificar
   con `.\PosVeFiscalBridge.exe --self-test` y con el botón **Probar puente
   (no imprime)** del perfil HKA.
5. Antes de activar la operación real, verificar el modelo HKA, COM, parámetros
   seriales, tasa, impuestos, Flag 50 y cola térmica. Luego, y solo con
   autorización del responsable, editar `config.json` (`simulation_mode=false`
   y habilitar por separado `allow_fiscal_operations` y
   `allow_thermal_printing`) y ejecutar `Restart-Service OdooVeFiscalBridge`.
   Para desinstalar: `.\install_bridge.ps1 -Uninstall`.

### Ambas impresoras en la misma estación

La HKA-80 (COM) y la Xprinter de 80 mm (cola de Windows) se conectan a la
misma PC, que ejecuta **un solo puente** y **un solo `config.json`**. En Odoo
se usa **un solo perfil** `pos.fiscal.device` para esa estación:

- En el perfil: `thermal_printer_name` = nombre de la cola de Windows de la
  Xprinter (verifíquelo con `Get-Printer` en la estación), `thermal_paper_width`
  = `80 mm` y, si el modelo tiene cortador, `thermal_auto_cut`.
- En la compañía (**Ajustes → Compañías → POS Venezuela**): **Permitir ticket
  POS no fiscal** activado.
- En la estación (`config.json`): `allow_thermal_printing: true`,
  `simulation_mode: false`, y el nombre de la cola en
  `allowed_windows_printers` (se ignoran mayúsculas/minúsculas y espacios en
  los extremos). Mantener `allow_fiscal_operations: true` para la HKA-80.
- La caja POS debe tener asignado ese perfil. La URL del puente en Odoo es la
  IP de la estación (`http://<IP_ESTACION>:8765`); Odoo no se instala en la
  estación. No hace falta una segunda URL, token, perfil ni puente para la
  térmica.
- Antes de operar, probar la cola Xprinter desde Windows (impresión de prueba)
  y verificar que el servicio `OdooVeFiscalBridge` pueda abrirla. El botón
  **Probar puente (no imprime)** solo verifica HTTP/token.

Detalles de configuración, seguridad, operación del servicio y pruebas en
`connector/README.md`. El addon no ejecuta instaladores ni envía comandos a una
impresora durante su instalación. Las pruebas automáticas usan protocolo
simulado.

## Uso desde el POS

- En la pantalla de **métodos de pago**, antes de pulsar **Validar**, aparece el
  bloque **Documento a imprimir** con la opción **Factura fiscal TFHKA** y/o
  **Ticket no fiscal (impresora térmica)**, según la configuración disponible.
  La salida elegida queda marcada en la orden. Si el cajero pulsa Validar sin
  haber elegido antes, el POS muestra el mismo selector en un diálogo.
- Ambas salidas usan el mismo perfil y el mismo puente de la estación: la
  factura sale por la HKA-80 y el ticket no fiscal por la cola Xprinter de
  Windows (80 mm). El ticket térmico **no sustituye la factura fiscal**.
- El ticket térmico usa el **formato original del recibo de Odoo 19**
  (encabezado, cliente, productos, pagos, total, QR y pie de Odoo), renderizado
  como imagen y enviado al puente como ESC/POS raster. Para la salida térmica
  se oculta el desglose de **Subtotal/IVA** y se muestran únicamente los
  totales (`Total` y `Total Bs`). Si el POS no puede renderizar la imagen, el
  puente usa el formato de texto de respaldo.
- Tras sincronizar la orden pagada, se crea un único trabajo y se envía al
  puente. La factura fiscal imprime importes en Bs convertidos con la tasa
  guardada en esa orden; el ticket muestra USD, Bs y la tasa BCV.
- **Reimpresión de ticket térmico:** desde **Órdenes**, seleccionar una orden
  pagada emitida por la impresora térmica y pulsar **Imprimir recibo**. Se
  genera un nuevo trabajo térmico de reimpresión (sin emitir una nueva orden ni
  modificar el estado original) con el mismo recibo de Odoo sin Subtotal/IVA.
  La factura fiscal no se reimprime desde ese botón.
- Si se pierde la confirmación, el estado queda como desconocido y se ofrece
  conciliación. No se debe reintentar un trabajo desconocido ni un Reporte Z
  sin revisar la impresora.
- En el formulario **Trabajos y auditoría**, un gerente fiscal puede consultar
  S1 o registrar manualmente el número que aparece en el comprobante, con una
  nota de evidencia. La conciliación manual no transmite ni imprime. No certifica
  que los importes del comprobante sean contable o fiscalmente correctos.
- **Reporte X** está en Acciones del POS. **Reporte Z** requiere usuario
  gerente POS y confirmación explícita. Z cierra el día fiscal; no es el cierre
  de caja de Odoo.

## Pruebas y límites conocidos

Pruebas del puente nativo (sin Python ni hardware; simulación):

```powershell
.\connector\PosVeFiscalBridge.exe --self-test
powershell -NoProfile -ExecutionPolicy Bypass -File .\connector\tests\test_native_bridge.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\connector\windows\build_bridge.ps1
```

La suite Python de referencia (`py -m unittest discover -s connector\tests -v`)
se conserva para desarrollo. Las vistas se validaron contra los esquemas RNG de
Odoo 19; la instalación real en Odoo debe confirmarse en el servidor.

La respuesta S1 se interpreta con los offsets de protocolo directo de la tabla
45 del manual v8.5.0 para HKA-112. Para HKA-80 se validó el formato delimitado
por LF con una respuesta real de firmware 02-02-06: el último número fiscal,
el contador de documentos no fiscales y el contador Z son campos separados.
Confirme el perfil de cada equipo/firmware con TFHKA antes de producción. Esta
entrega no usa S2 para comparar el acumulado calculado dentro del equipo; el
cálculo local es una prevalidación, no reemplaza una prueba de aceptación con
el modelo y firmware reales.
