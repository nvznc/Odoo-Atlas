# Puente Windows (nativo, sin Python en la estación)

El puente es un ejecutable nativo de Windows (`PosVeFiscalBridge.exe`,
compilado para .NET Framework 4.8, que ya viene incluido en Windows 10/11).
No requiere instalar Python, .NET SDK, `pip` ni dependencias en la estación:
solo se copia la carpeta `connector/` y se edita `config.json`.

El proceso exige Bearer token, rechaza peticiones con cabecera `Origin`
(navegadores), valida la IP cliente (`allowed_clients`) y acepta únicamente
operaciones tipadas. Odoo es el único cliente HTTP.

## Modos de despliegue

- **Misma PC (loopback):** `host: "127.0.0.1"`, `allowed_clients: []`. Solo
  acepta conexiones locales.
- **Estación de caja separada del servidor Odoo (LAN/VPN):** el puente corre
  en la PC de la estación (donde están el COM de la HKA-80 y la cola Xprinter)
  y el servidor Odoo lo llama por su IP. En la estación:
  `host: "0.0.0.0"` (o la IP LAN de la estación) y
  `allowed_clients: ["192.168.0.244"]` (IP del servidor Odoo; ajuste la suya).
  En Odoo el perfil de impresora usa `bridge_url: http://<IP_DE_LA_ESTACION>:8765`.
  Abrir en la estación solo el puerto 8765 desde el servidor (el instalador
  crea la regla de firewall automáticamente si se pasa `-ServerIp`).
  El token viaja en HTTP: use una LAN de confianza o VPN, nunca exponer el
  puerto a Internet.

## Instalación en la estación (recomendada)

No requiere Python. Requiere una sesión de PowerShell **como administrador**
para registrar el servicio y la regla de firewall.

1. Copiar la carpeta `connector/` a una ruta local de la estación, por
   ejemplo `C:\pos_ve_fiscal_bridge`. Los archivos necesarios son
   `PosVeFiscalBridge.exe`, `config.example.json`, `install_bridge.ps1` y
   `run_bridge.ps1` (la carpeta `windows/src` solo hace falta para desarrollar
   o recompilar).
2. Copiar `config.example.json` a `config.json` dentro de la carpeta de la
   estación y editar:
   - `allowed_com_ports`: agregar el puerto COM real, por ejemplo `["COM3"]`.
   - `allowed_windows_printers`: nombre de la cola Xprinter que muestra
     `Get-Printer` en la estación, por ejemplo `["Xprinter XP-80C"]`.
   - `host` y `allowed_clients` según el modo (loopback o LAN).
   - Mantener inicialmente `simulation_mode: true`,
     `allow_fiscal_operations: false` y `allow_thermal_printing: false`.

   Si el servicio se ejecuta como `LocalSystem`, la cola Xprinter debe estar
   instalada para toda la PC (no solo para el usuario que inicia sesión) y el
   servicio Print Spooler debe estar activo. Para 80 mm usar
   `thermal_paper_width = 80` en el perfil de Odoo y confirmar que el driver
   acepta trabajos `RAW`.
3. Abrir PowerShell como administrador en la carpeta y ejecutar:

   ```powershell
   .\install_bridge.ps1 -ServerIp 192.168.0.244 -NewToken
   ```

   - `-ServerIp` fija `host: "0.0.0.0"`, `allowed_clients` con esa IP y crea
     la regla de firewall `Odoo fiscal bridge` solo para esa IP.
   - `-NewToken` genera un token aleatorio de 43 caracteres, lo guarda en
     `config.json` y lo muestra en pantalla. **Copie ese token en Odoo**:
     Punto de Venta → Fiscal Venezuela → Impresoras → perfil HKA →
     **Token del puente**.
   - Registra el servicio `OdooVeFiscalBridge` con inicio automático,
     recuperación ante fallos y lo inicia.
   - Si la estación es la misma PC del servidor use `host: "127.0.0.1"` y
     ejecute `.\install_bridge.ps1 -NewToken` sin `-ServerIp`.
   - Para probar sin instalar servicio: `.\install_bridge.ps1 -ServerIp ... -NewToken -NoService`
     y luego `.\run_bridge.ps1` en consola.

4. Verificar en la estación:
   - Estado del servicio: `Get-Service OdooVeFiscalBridge`
   - Log: `bridge.log` junto a `config.json` (se rota a 5 MB).
   - Autoprueba sin hardware ni COM: `.\PosVeFiscalBridge.exe --self-test`
5. Desde el servidor Odoo:
   `Test-NetConnection <IP_ESTACION> -Port 8765` y luego el botón
   **Probar puente (no imprime)** del perfil HKA.

### Operación diaria

- El servicio arranca con Windows y no necesita sesión iniciada ni ventana
  abierta. Se ejecuta como `LocalSystem`; si la cola Xprinter o el COM
  requieren otra cuenta, cambie la cuenta del servicio en `services.msc`.
- Para ejecutar en consola (pruebas): detener el servicio con
  `Stop-Service OdooVeFiscalBridge` y ejecutar `.\run_bridge.ps1`.
- Para cambiar configuración: editar `config.json` y ejecutar
  `Restart-Service OdooVeFiscalBridge`.
- Para desinstalar: `.\install_bridge.ps1 -Uninstall` (conserva
  `config.json`, `bridge.log` y la cola de trabajos).

### Activación real

Tras validar cableado, COM, modelo, firmware, tasas y configuración de la
impresora, el responsable de la empresa debe editar `config.json` y cambiar
explícitamente `simulation_mode: false`, `allow_fiscal_operations` y/o
`allow_thermal_printing` según corresponda, y reiniciar el servicio. Para
habilitar ambos documentos en la misma estación, `allow_thermal_printing` debe
ser `true` y la cola debe figurar en `allowed_windows_printers`; en Odoo el
mismo perfil debe tener `thermal_printer_name`, ancho `80 mm` y la compañía
debe permitir el ticket no fiscal. No se debe activar una factura fiscal de
prueba en una máquina productiva. Antes de usar Reporte Z, confirmar el flujo
de cierre y el permiso del gerente.

## Configuración (`config.json`)

| Clave | Uso |
|---|---|
| `host` | `127.0.0.1` (loopback), `0.0.0.0` (todas las interfaces) o IP LAN de la estación. IPs públicas se rechazan. |
| `port` | Puerto HTTP, por defecto 8765. |
| `token` | Secreto compartido con Odoo (`Authorization: Bearer`). Debe cambiarse del valor de ejemplo. |
| `database` | Ruta de la cola durable. Relativa al directorio de `config.json`. Si termina en `.sqlite3` se usa `.json` (cola JSON atómica; no toca una base SQLite antigua). |
| `simulation_mode` | `true` (inicial): no abre COM ni imprime; devuelve resultado simulado. |
| `allow_fiscal_operations` | Habilita facturas y reportes X/Z reales. |
| `allow_thermal_printing` | Habilita tickets no fiscales en la cola Windows. |
| `allowed_com_ports` | Lista de puertos COM permitidos, p. ej. `["COM3"]`. |
| `allowed_windows_printers` | Nombres de colas Windows permitidas para tickets térmicos; se ignoran mayúsculas/minúsculas y espacios en los extremos. |
| `allowed_clients` | IPs IPv4 de los clientes HTTP permitidos (la IP del servidor Odoo). Vacío solo es válido si `host` es loopback. |
| `allowed_hosts` | Opcional: nombres de `Host` adicionales (además de IPs literales y localhost). |

La cola de trabajos (`bridge_jobs.json`) se escribe de forma atómica
(archivo temporal + `fsync` + reemplazo) y guarda la huella SHA-256 del
payload. Si el servicio se reinicia mientras transmite, el trabajo pasa a
`unknown` y no se repite automáticamente.

## Seguridad y protocolo

- HKA: RS232 9600, 8E1, paridad par y RTS/CTS configurable
  (`System.IO.Ports.SerialPort` nativo de .NET Framework).
- El puente solo acepta `invoice`, `report_x`, `report_z` y `thermal`; no
  ofrece un endpoint `raw` ni permite comandos de programación `PJ`, `PT` o
  `PC`.
- Además de `/v1/jobs/<id>/reconcile`, el endpoint autenticado
  `/v1/jobs/<id>/manual-reconcile` solo anota en la cola durable una factura
  unknown ya cotejada por un gerente con su comprobante; no accede al COM.
- Una clave idempotente repetida con el mismo payload devuelve el trabajo
  existente. Si se reinicia mientras transmite, el trabajo pasa a `unknown`;
  no se repite automáticamente.
- El payload térmico puede incluir `image_base64` (JPEG del recibo original de
  Odoo, sin desglose de IVA). El puente nativo lo convierte a imagen raster
  ESC/POS (`GS v 0`) para la impresora térmica; si no llega imagen, usa el
  generador de texto ESC/POS de respaldo. El límite del cuerpo HTTP del puente
  es de 2 MB para permitir el recibo renderizado.
- `report_x` usa `I0X`; `report_z` usa `I0Z`. Para HKA-80 el parser de S1
  interpreta los campos delimitados por LF: número fiscal, número no fiscal y
  contador Z no se confunden entre sí. El parser se validó con una respuesta
  real de HKA-80 firmware 02-02-06. HKA-112 conserva el formato documentado
  hasta verificarlo con una respuesta real.
- La factura se considera confirmada automáticamente solo cuando hay una
  lectura inicial válida y S1 muestra exactamente el siguiente número. Si hay
  varios trabajos fiscales ambiguos o falta la lectura inicial, el puente no
  atribuye el número más reciente a ningún trabajo; el gerente debe cotejar el
  comprobante en Odoo → Fiscal Venezuela → Trabajos y auditoría.
- El endpoint de conciliación manual solo registra el número y la evidencia
  entregados por el backend Odoo; no abre COM ni transmite comandos.
- Una operación fiscal nueva se bloquea mientras el puente conserva facturas
  o reportes Z `queued`, `sending` o `unknown`. Una clave idempotente repetida
  devuelve el trabajo existente. Si la cola no encuentra un trabajo, el
  resultado es ambiguo/no reintentable, nunca prueba de que no se imprimió.
- Si la cola Xprinter no existe o no se puede abrir, el trabajo queda `failed`
  reintentable; una falla después de iniciar el documento queda `unknown` y
  debe revisarse físicamente antes de reimprimir.
- La salida Xprinter es recibo no fiscal, no pulso de gaveta, no factura
  fiscal.

## Desarrollo y pruebas

El código fuente C# está en `windows/src/` y se compila sin SDK externo, con
el compilador de .NET Framework 4.8 incluido en Windows:

```powershell
.\windows\build_bridge.ps1
.\PosVeFiscalBridge.exe --self-test
powershell -NoProfile -ExecutionPolicy Bypass -File .\tests\test_native_bridge.ps1
```

- `--self-test`: verificaciones de protocolo TFHKA, LRC, ESC/POS, cola durable,
  recuperación tras reinicio, reglas de `config.json`, S1 HKA-80 y conciliación.
- `tests\test_native_bridge.ps1`: pruebas HTTP reales contra el ejecutable en
  simulación (autenticación, `Origin`, `Host`, `allowed_clients`, idempotencia,
  validaciones, ausencia de impresión/COM, rechazo de configuraciones
  inválidas).

La implementación Python (`bridge_server.py`, `tfhka_protocol.py`,
`install_bridge_python.ps1`, `run_bridge_python.ps1`) y su suite
`tests/test_protocol.py` se conservan solo como referencia de desarrollo;
la estación no las necesita.
