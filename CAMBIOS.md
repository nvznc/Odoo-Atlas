# Registro de cambios — Odoo Atlas / BCV

Documento de traspaso para otras sesiones de trabajo. Resume qué se cambió, por qué,
cómo se probó, cómo se desplegó y cómo se subió a GitHub.

- **Fecha:** 2026-10-26
- **Repositorio:** <https://github.com/nvznc/Odoo-Atlas>
- **Remoto SSH:** `git@github.com:nvznc/Odoo-Atlas.git`
- **Rama:** `main`
- **Commit anterior:** `c5bd9ea` (`Cambio nombre de path y .ini`)
- **Producción:** Odoo `19.0-20261015`, base de datos `odoo`
- **Estado:** addon `atlas_odoo_studio` listo para instalación limpia; suite `43/43`
  OK y auditoría independiente **APTO CON CAMBIOS** para instalación limpia.

> Nota: `.env`, `backups/`, credenciales y archivos de datos **no** están en GitHub.
> El detalle técnico de la auditoría está en `AUDIT_DEPLOY_20261023.md`.

---

## 1. Resumen ejecutivo

Se completaron los 8 pasos de la auditoría de los addons `currency_rate_bcv` y
`pos_bcv_multi_currency`, se agregó el cálculo del vuelto en bolívares en la pantalla de
pago del POS, se desplegó todo en producción y se subió el proyecto a GitHub.

- **Auditoría:** 14/14 tests OK, Ruff sin errores, upgrade de ensayo y de producción OK.
- **Seguridad:** contraseña de PostgreSQL rotada y guardada en `.env` local con permisos `600`.
- **POS:** se muestra `Change Bs` con el vuelto convertido por la tasa BCV.
- **Incidente:** una primera versión del template del POS rompió la pantalla de pago; se
  corrigió el selector XPath y se desplegó la versión `19.0.1.0.2`.
- **GitHub:** 4 commits de código en `main` (incluido el commit inicial del repositorio).

---

## 2. Repositorio y uso de GitHub

### 2.1 Datos del repositorio

| Elemento | Valor |
|---|---|
| Repositorio canónico | `github.com/nvznc/Odoo-Atlas` |
| URL SSH | `git@github.com:nvznc/Odoo-Atlas.git` |
| Rama de trabajo | `main` |
| Commit inicial remoto | `9ff4aca` — `Initial commit` |
| Último commit de código | `f397f6f` — `Fix POS payment status template inheritance` |
| Archivos en el primer push | 49 (incluye `README.md` del repo inicial) |

GitHub redirigía desde el nombre en minúsculas `nvznc/odoo-atlas` hacia
`nvznc/Odoo-Atlas`. Por eso el remoto local se dejó apuntando a la URL canónica:

```bash
git remote -v
# origin  git@github.com:nvznc/Odoo-Atlas.git (fetch)
# origin  git@github.com:nvznc/Odoo-Atlas.git (push)
```

### 2.2 Historial de commits de código

| Commit | Fecha (UTC-4) | Mensaje | Alcance |
|---|---|---|---|
| `9ff4aca` | 2026-10-23 01:00:41 | `Initial commit` | README y `.gitignore` iniciales del repo |
| `169a35f` | 2026-10-23 01:48:13 | `Implement BCV audit improvements and deployment tooling` | 48 archivos, +2929 / -209 |
| `24e08bf` | 2026-10-23 02:18:56 | `Show BCV change amount on POS payment screen` | 2 archivos, +11 / -1 |
| `f397f6f` | 2026-10-23 02:33:18 | `Fix POS payment status template inheritance` | 2 archivos, +2 / -2 |

### 2.3 Cómo se subió

1. Se verificó la clave SSH contra GitHub y se comprobó que el repo remoto existía.
2. Se inicializó git en `/home/anthony/odoo` y se agregó `origin`.
3. Se hizo `fetch` del commit inicial y `reset --mixed origin/main` para partir del
   historial remoto sin perder los archivos locales.
4. Se restauró el `README.md` remoto.
5. Se reemplazó el `.gitignore` por una versión compacta y segura.
6. Se revisó que `.env`, `backups/` y cachés quedaran fuera del stage.
7. Se ejecutó un escaneo de secretos sobre los archivos staged.
8. Se hizo commit y `git push -u origin main` por SSH.
9. Se verificó que `HEAD` local y `origin/main` coincidieran y que no hubiera `.env`
   ni `backups/` en el árbol remoto.

No fue necesario usar `sudo` para la operación de GitHub.

### 2.4 Cómo revisar los cambios desde otra sesión

```bash
cd /home/anthony/odoo

git status
git log --oneline --decorate --graph -10
git show --stat 169a35f
git show 24e08bf
git show f397f6f
git diff 9ff4aca..HEAD
```

Archivos de referencia:

- `CAMBIOS.md` (este documento)
- `AUDIT_DEPLOY_20261023.md` (auditoría, despliegue y rollback detallados)

### 2.5 Protección de secretos

El `.gitignore` local ignora, entre otros:

```gitignore
.env
backups/
.ruff_cache/
.pytest_cache/
*.dump
*.tar.gz
*.zip
```

Nota importante: el `.gitignore` que traía el repo inicial incluía el patrón `lib/`, que
habría excluido `addons/currency_rate_bcv/lib/`. Se reemplazó por una versión que no usa
ese patrón, para que `bcv.py` y los certificados públicos sí se versionen.

Verificación realizada antes del push:

- `.env` ignorado.
- `backups/` ignorado.
- Sin claves privadas ni tokens en los archivos staged.
- Sin archivos de datos pesados en el commit.

---

## 3. Entorno y versiones

| Elemento | Valor |
|---|---|
| Odoo | `19.0-20261015` |
| Contenedores | `odoo` y `odoo-db` (PostgreSQL 17) |
| BD producción | `odoo` |
| BD de pruebas conservadas | `odoo_pos_test`, `odoo_prod_rehearsal` |
| Addons | `./addons` montado en `/mnt/extra-addons` |
| Puerto | `8069` (`ODOO_BIND_IP`, por defecto `0.0.0.0`) |
| `currency_rate_bcv` | `19.0.1.0.0` |
| `pos_bcv_multi_currency` | `19.0.1.0.2` |

Las bases temporales `odoo_audit_test` y `odoo_audit_rehearsal` se crearon para pruebas y
luego se eliminaron.

---

## 4. Cambios de auditoría — commit `169a35f`

### 4.1 Workflow con subagentes

Se usaron 5 subagentes con archivos de propiedad disjunta:

| Subagente | Alcance | Resultado |
|---|---|---|
| A | `currency_rate_bcv/lib/bcv.py` | Parseo `Decimal`, `BCVError`, `BCVRate`, fecha opcional, SSL/timeout |
| B | Tasa BCV, company y settings | Separación de responsabilidades, errores específicos, helpers |
| C | `pos_session.py` | Reutilización del core en apertura, helpers de caja/diferencias |
| D | Config, pagos, order y currency POS | Validaciones core preservadas, helpers de pagos/tasas |
| E | Tooling, CI, compose y tests | Ruff, pre-commit, CI, `.env.example`, tests reforzados |

Los reportes se revisaron, se resolvieron conflictos de integración y se corrigieron los
hallazgos de Ruff antes de continuar.

### 4.2 Cambios funcionales

- `currency_rate_bcv/lib/bcv.py`
  - `_parse_decimal` admite `1.234,56`, `884.7496`, `1,234.56` y separadores mixtos.
  - Devuelve `Decimal` y lanza `BCVError` ante valores inválidos.
  - `_parse_date` devuelve `None` si no hay fecha válida.
  - Sin capturas genéricas de excepciones.
- `currency_rate_bcv/models/res_currency_rate.py`
  - `_update_bcv_rate` dividido en helpers: validación, fetch, persistencia y mensaje.
  - Contrato público de `action_update_bcv_rate` y `_cron_update_bcv_rate` intacto.
- `pos_bcv_multi_currency/models/pos_session.py`
  - `set_opening_control` reutiliza el core mediante `super()` y agrega el cuarto argumento BCV.
  - Helpers para caja, pagos y diferencias por diario.
  - `_post_statement_difference` conserva un helper propio para el caso `cash_control = False`.
- `pos_bcv_multi_currency/models/pos_config.py`
  - `_check_currencies` delega en el core usando `config.new({...})`.
  - Se añadió un test que demuestra que las validaciones core siguen activas.
- `pos_bcv_multi_currency/models/pos_payment.py` y `pos_order.py`
  - Helpers de tasa/importe, `RATE_EPSILON`, serialización y conversión a BCV.
- `pos_bcv_multi_currency/models/res_currency.py`
  - Dominio de monedas del POS corregido.

### 4.3 Tooling y seguridad

- `pyproject.toml`: Ruff `py312`, línea 100, reglas `E,W,F,I,UP,B,BLE,C4,C90,D`.
- `.pre-commit-config.yaml`: hooks de Ruff.
- `.github/workflows/ci.yml`: lint y tests de Odoo.
- `.gitignore`: exclusión de `.env`, backups y cachés.
- `.env.example`: plantilla sin credenciales reales.
- `docker-compose.yml`:
  - `POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:?define POSTGRES_PASSWORD en .env}`.
  - `PASSWORD: ${POSTGRES_PASSWORD:?...}` para Odoo.
  - `ports: "${ODOO_BIND_IP:-0.0.0.0}:8069:8069"` para no romper el acceso LAN del POS.
- Tests:
  - `currency_rate_bcv`: 12 tests.
  - `pos_bcv_multi_currency`: 8 tests.
  - Total: **14/14 OK**.

### 4.4 Lista completa de archivos del commit `169a35f`

<details>
<summary>Ver lista completa (48 archivos)</summary>

```text
A   .env.example
A   .github/workflows/ci.yml
M   .gitignore
A   .pre-commit-config.yaml
A   AUDIT_DEPLOY_20261023.md
A   addons/currency_rate_bcv/__init__.py
A   addons/currency_rate_bcv/__manifest__.py
A   addons/currency_rate_bcv/data/ir_cron.xml
A   addons/currency_rate_bcv/lib/__init__.py
A   addons/currency_rate_bcv/lib/bcv.py
A   addons/currency_rate_bcv/lib/certs/SectigoPublicServerAuthenticationCADVR36.pem
A   addons/currency_rate_bcv/lib/certs/SectigoPublicServerAuthenticationRootR46.pem
A   addons/currency_rate_bcv/models/__init__.py
A   addons/currency_rate_bcv/models/res_company.py
A   addons/currency_rate_bcv/models/res_config_settings.py
A   addons/currency_rate_bcv/models/res_currency_rate.py
A   addons/currency_rate_bcv/tests/__init__.py
A   addons/currency_rate_bcv/tests/test_bcv.py
A   addons/currency_rate_bcv/views/res_config_settings_views.xml
A   addons/currency_rate_bcv/views/res_currency_rate_views.xml
A   addons/pos_bcv_multi_currency/__init__.py
A   addons/pos_bcv_multi_currency/__manifest__.py
A   addons/pos_bcv_multi_currency/models/__init__.py
A   addons/pos_bcv_multi_currency/models/pos_config.py
A   addons/pos_bcv_multi_currency/models/pos_order.py
A   addons/pos_bcv_multi_currency/models/pos_payment.py
A   addons/pos_bcv_multi_currency/models/pos_payment_method.py
A   addons/pos_bcv_multi_currency/models/pos_session.py
A   addons/pos_bcv_multi_currency/models/res_currency.py
A   addons/pos_bcv_multi_currency/static/src/app/components/order_display/order_display.xml
A   addons/pos_bcv_multi_currency/static/src/app/components/popups/closing_popup/closing_popup.js
A   addons/pos_bcv_multi_currency/static/src/app/components/popups/closing_popup/closing_popup.xml
A   addons/pos_bcv_multi_currency/static/src/app/components/popups/opening_control_popup/opening_control_popup.js
A   addons/pos_bcv_multi_currency/static/src/app/components/popups/opening_control_popup/opening_control_popup.xml
A   addons/pos_bcv_multi_currency/static/src/app/models/pos_order.js
A   addons/pos_bcv_multi_currency/static/src/app/models/pos_payment.js
A   addons/pos_bcv_multi_currency/static/src/app/screens/payment_screen/payment_screen.js
A   addons/pos_bcv_multi_currency/static/src/app/screens/payment_screen/payment_screen.xml
A   addons/pos_bcv_multi_currency/static/src/app/screens/receipt_screen/order_receipt.xml
A   addons/pos_bcv_multi_currency/tests/__init__.py
A   addons/pos_bcv_multi_currency/tests/test_pos_bcv.py
A   addons/pos_bcv_multi_currency/views/pos_config_views.xml
A   addons/pos_bcv_multi_currency/views/pos_order_views.xml
A   addons/pos_bcv_multi_currency/views/pos_payment_method_views.xml
A   addons/pos_bcv_multi_currency/views/pos_payment_views.xml
A   addons/pos_bcv_multi_currency/views/pos_session_views.xml
A   docker-compose.yml
A   pyproject.toml
```

</details>

---

## 5. Cambios en la pantalla de pago del POS

### 5.1 Funcionalidad agregada — commit `24e08bf`

Se agregó el vuelto en bolívares debajo del estado `Change` de la pantalla de pago.

- Componente intervenido: `point_of_sale.PaymentScreenStatus`.
- Dato mostrado: `order.bcvChangeDisplay`, que calcula `order.change * bcvRate` y lo
  formatea en la moneda BCV.
- Versión del módulo: `19.0.1.0.1`.
- Archivos:
  - `addons/pos_bcv_multi_currency/__manifest__.py`
  - `addons/pos_bcv_multi_currency/static/src/app/screens/payment_screen/payment_screen.xml`

### 5.2 Incidente y corrección — commit `f397f6f`

La primera implementación usaba:

```xml
<xpath expr="//section[hasclass('paymentlines-container')]" position="inside">
```

Ese selector fallaba en el navegador porque la sección del template core define su clase
con `t-attf-class`, no con `class`. `hasclass` solo inspecciona el atributo `class`, así que
OWL no encontraba el nodo y lanzaba:

```text
Error: Element '<xpath ...>' cannot be located in element tree
```

El resultado era una pantalla de pago en blanco después de cobrar.

La corrección usa una clase literal del template core:

```xml
<xpath expr="//div[hasclass('payment-status-container')]" position="after">
    <div t-if="order.hasBcv and order.payment_ids.length and !isRemaining"
        class="payment-status-bcv d-flex justify-content-between align-items-baseline text-muted fs-4 pt-1 pe-5 me-5">
        <span>Change Bs</span>
        <span class="fw-bold" t-out="order.bcvChangeDisplay"/>
    </div>
</xpath>
```

- Se validó que `div.payment-status-container` existe con `class` literal.
- Se validó que el nuevo bundle incluye la extensión y la clase `payment-status-bcv`.
- Versión del módulo: `19.0.1.0.2`.
- Bundle servido en producción: `/web/assets/9f12006/point_of_sale._assets_pos.min.js`.

### 5.3 Acción requerida en terminales POS

Después de desplegar, hay que **cerrar las pestañas del POS y hacer recarga forzada**
(`Ctrl+Shift+R`) o limpiar la caché del sitio para que el navegador cargue el bundle
nuevo. Si el POS sigue abierto con el bundle anterior, el error puede persistir aunque el
servidor ya esté corregido.

---

## 6. Pruebas y validación

| Validación | Resultado |
|---|---|
| Ruff (`ruff check`, `ruff format --check`) | 0 errores, 21 archivos formateados |
| Compilación Python host y contenedor | OK |
| XML de templates POS | OK |
| Selector XPath contra template core | 1 coincidencia (`SELECTOR_OK`) |
| Tests Odoo en BD de prueba | **14/14 OK, 0 fallos** |
| Upgrade en BD de ensayo | OK |
| Upgrade en producción | OK |
| Bundle POS en producción | incluye `payment-status-bcv` y la extensión |
| HTTP producción | 200 |
| Contraseña antigua de PostgreSQL por red | rechazada |
| Contraseña nueva de PostgreSQL por red | aceptada |

Evidencia local (puede desaparecer si se reinicia el sistema, porque está en `/tmp`):

- `/tmp/odoo_test2.log` — tests iniciales 14/14.
- `/tmp/odoo_fix_test.log` — tests después del cambio POS 14/14.
- `/tmp/odoo_rehearsal.log` — upgrade de ensayo.
- `/tmp/prod_upgrade.log` — upgrade inicial de producción.
- `/tmp/prod_fix_upgrade.log` — upgrade de la versión `19.0.1.0.1`.
- `/tmp/prod_fix2_upgrade.log` — upgrade de la versión `19.0.1.0.2`.

---

## 7. Despliegue en producción

### 7.1 Secuencia general

1. Backup de la BD y del filestore.
2. Creación de `.env` con contraseña fuerte y permisos `600`.
3. Parada de Odoo.
4. Rotación de la contraseña del rol PostgreSQL `odoo`.
5. Upgrade de módulos con un contenedor temporal.
6. Recreación/arranque de contenedores.
7. Verificación de módulos, HTTP, logs y bundle del POS.

### 7.2 Comandos usados

Upgrade de auditoría:

```bash
docker compose stop odoo
docker compose run --rm --no-deps odoo odoo -d odoo \
  --http-port=8072 --stop-after-init \
  -u currency_rate_bcv,pos_bcv_multi_currency
docker compose up -d --force-recreate db
docker compose up -d --force-recreate odoo
```

Upgrade del cambio POS:

```bash
docker compose stop odoo
docker compose run --rm --no-deps odoo odoo -d odoo \
  --http-port=8072 --stop-after-init \
  -u pos_bcv_multi_currency
docker compose up -d odoo
```

### 7.3 Credenciales y configuración

- `.env` contiene `POSTGRES_USER`, `POSTGRES_DB`, `POSTGRES_PASSWORD` y `ODOO_BIND_IP`.
- `.env` tiene permisos `600` y **no** está en GitHub.
- La contraseña de PostgreSQL fue rotada; la anterior ya no funciona por red.
- `pg_hba.conf` mantiene `trust` para `127.0.0.1` dentro del contenedor de PostgreSQL
  (comportamiento estándar de la imagen). Las conexiones externas usan `scram-sha-256`.
- El rol `odoo` sigue siendo superusuario. Es una mejora pendiente, no un bloqueo.
- `ODOO_BIND_IP=0.0.0.0` se mantuvo para no romper el acceso LAN del POS. Si se pone
  detrás de un proxy inverso, cambiar a `127.0.0.1`.

---

## 8. Backups y rollback

### 8.1 Backups disponibles

| Archivo | Tamaño | Contenido |
|---|---:|---|
| `backups/audit_baseline_20261023-004226.tar.gz` | 22K | Código y compose previos a la auditoría |
| `backups/prod_pre_deploy_20261023-010622.dump` | 5.9M | BD de producción previa al deploy |
| `backups/filestore_prod_pre_deploy_20261023-010622.tar.gz` | 19M | Filestore previo al deploy |
| `backups/prod_pre_fix_20261023-021647.dump` | 5.9M | BD previa al cambio POS |

Los backups contienen datos sensibles y están ignorados por git.

### 8.2 Rollback de código

```bash
cd /home/anthony/odoo
mkdir -p /tmp/rollback
tar -xzf backups/audit_baseline_20261023-004226.tar.gz -C /tmp/rollback
cp -a /tmp/rollback/addons/. addons/
docker compose up -d --force-recreate odoo
```

Esto conserva el `.env`, la contraseña nueva y el compose endurecido.

Si se restaura también el `docker-compose.yml` baseline, hay que volver la contraseña de
PostgreSQL a `odoo` o adaptar el compose al `.env` actual.

Para revertir **solo** el cambio de la pantalla de pago (sin tocar la auditoría):

```bash
cd /home/anthony/odoo
git revert --no-edit f397f6f 24e08bf
docker compose stop odoo
docker compose run --rm --no-deps odoo odoo -d odoo \
  --http-port=8072 --stop-after-init -u pos_bcv_multi_currency
docker compose up -d odoo
```

También se puede usar el backup `backups/prod_pre_fix_20261023-021647.dump` si se necesita
volver la BD al estado previo a ese cambio.

### 8.3 Rollback de base de datos

```bash
cd /home/anthony/odoo
docker compose stop odoo
docker exec odoo-db dropdb -U odoo --if-exists odoo
docker exec odoo-db createdb -U odoo odoo
docker exec -i odoo-db pg_restore -U odoo -d odoo < backups/prod_pre_deploy_20261023-010622.dump
docker compose up -d --force-recreate odoo
```

### 8.4 Rollback de filestore

Solo si fuese necesario:

```bash
docker run --rm \
  -v odoo_odoo-data:/var/lib/odoo \
  -v "$PWD/backups":/backup \
  alpine sh -c 'tar -xzf /backup/filestore_prod_pre_deploy_20261023-010622.tar.gz -C /var/lib/odoo'
```

Después de cualquier rollback, verificar:

```bash
docker compose ps
docker compose logs --tail=100 odoo
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:8069/web/database/selector
```

---

## 9. Estado actual y pendientes

### 9.1 Estado actual

- Producción `odoo` operativa.
- `pos_bcv_multi_currency` en `19.0.1.0.4`.
- `currency_rate_bcv` en `19.0.1.0.0`.
- Último commit de código en GitHub: `265aa2d`.
- `pos_preparation_display_atlas` está instalado en producción (`odoo`, versión
  `19.0.1.0.0`) y en la base de prueba.
- El bundle del POS con la corrección es `/web/assets/9f12006/point_of_sale._assets_pos.min.js`.
- Los tests de Python del módulo de preparación están en 10/10 y los de
  `pos_bcv_multi_currency` en 8/8.
- Pantalla de producción creada: `Cocina`, para los POS `Restaurante` y `Bar`, con
  las categorías de comida y excluyendo `Bebidas` y `Cafes y Tes`.

### 9.2 Acciones pendientes / recomendadas

1. En cada terminal POS: cerrar pestañas y hacer recarga forzada para cargar el bundle nuevo.
2. Verificar en el POS que al overpagar en Bs aparece `Change Bs` con el monto correcto.
3. Opcional: migrar el rol PostgreSQL `odoo` a un rol de mínimo privilegio.
4. Opcional: ejecutar y validar el workflow de GitHub Actions en el repo remoto.
5. Opcional: cambiar `ODOO_BIND_IP` a `127.0.0.1` si Odoo queda detrás de un proxy inverso.
6. Mantener los backups fuera de git y con acceso restringido.

---

## 10. Referencias rápidas

- Documento de auditoría y despliegue: `AUDIT_DEPLOY_20261023.md`
- Configuración de Ruff: `pyproject.toml`
- CI: `.github/workflows/ci.yml`
- Pre-commit: `.pre-commit-config.yaml`
- Variables de entorno de ejemplo: `.env.example`
- Compose: `docker-compose.yml`
- Repositorio: <https://github.com/nvznc/Odoo-Atlas>

---

## 11. Módulo POS Preparation Display (2026-10-23)

Se agregó el addon local `addons/pos_preparation_display_atlas` (`19.0.1.0.0`,
licencia `LGPL-3`) como implementación propia para Odoo 19 Community. No contiene
código de Odoo Enterprise.

### 11.1 Funcionalidad

- Pantalla de cocina autenticada en `/pos_preparation_display/web?display_id=...`.
- Pantalla pública de estado en `/pos-order-tracking?access_token=...`.
- Columnas públicas: `Preparando`, `Casi Listo` y `Listo`.
- Etapas por defecto: `Preparando`, `Listo` (penúltima) y `Completado`.
- Avance manual por pedido, reinicio, completado, marque de líneas y reinicio global.
- Temporizador por etapa, resaltado por `alert_timer`, notas, atributos, combos,
  cantidades canceladas y auto-limpieza de la pantalla pública.
- Activación por POS en Ajustes (`pos_prep_display_enabled`).
- Filtro de categorías por pantalla; vacío significa todas las categorías.
- Pedidos impagos: en POS no restaurante se envían durante `sync_from_ui`; en
  restaurante al usar “Enviar a cocina”. Los pedidos pagados también se envían.
- Sincronización en vivo por `pos.bus.mixin` (`LOAD_ORDERS` y `NEW_ORDERS`).
- Botones “Preparation Screen” y “Order Status Screen” en el formulario y kanban.
- Reglas multi-compañía y constraint `unique(pos_order_id)` en `pos.prep.order`.
- Cron diario que elimina preparaciones antiguas cerradas o completadas.

### 11.2 Archivos principales

- `__manifest__.py`, `models/`, `controllers/main.py`, `views/`, `security/`.
- `static/src/kitchen/`: pantalla de cocina.
- `static/src/status/`: pantalla pública.
- `static/src/pos/`: integración con el POS y categorías de preparación.
- `tests/test_preparation_display.py`: 10 tests.

### 11.3 Pruebas realizadas

- Base clonada `odoo_prep_display_test`; producción **no** fue modificada.
- Backup previo: `backups/odoo_before_prep_display_20261023_052237.dump`.
- Instalación y upgrades correctos.
- `10/10` tests OK (`--test-tags=/pos_preparation_display_atlas`).
- Verificación HTTP: cocina `200`, pública `200`, JSON `200`, token inválido `404`.
- Assets de cocina, estado y POS generados y validados con `node --check`.
- Se confirmó que el bundle del POS carga `prep_display_enabled`, las categorías y
  la pantalla `pos.prep.display`.
- Prueba real en Firefox headless con WebDriver sobre la base de prueba:
  - cocina renderizada con pedido, tabs, etapas, líneas y botones;
  - temporizador actualizado cada segundo;
  - `Avanzar`, `Completar` y `Reiniciar` actualizan etapa, tabs y tarjeta;
  - marcar/desmarcar línea persiste al recargar y `Reiniciar` la restaura;
  - `Reiniciar todo` deja la pantalla vacía y actualiza la pantalla pública;
  - la pantalla pública muestra solo `Preparando`, `Casi Listo` y `Listo`, y
    recibe el cambio por bus sin recargar la página.
- Corrección de reactividad Owl: los componentes que consumen el estado de los
  servicios usan `useState(service.state)`, de modo que las mutaciones del estado
  notifican y vuelven a renderizar. También se añadió secuencia de carga para
  ignorar respuestas antiguas.
- Flujo real del POS Restaurante en la base de prueba:
  - pedido creado en mesa `T101` y `Enviar` lo registró en la pantalla de cocina
    y en la TV **antes de cobrar**;
  - el pedido pagado conservó una sola preparación (sin duplicados);
  - otro pedido en `T102` se creó, envió y cobró correctamente;
  - desde cocina, `Avanzar` movió `T102` a `Listo` en la TV y `Completar` lo
    retiró de la pantalla pública.
- Se corrigió `pos_config.js`: `preparationCategories` debe contener IDs de
  categorías, no registros. Sin esta corrección el POS no detectaba cambios de
  líneas y no mostraba el botón `Enviar`.

Comando de upgrade/pruebas usado:

```bash
docker exec odoo sh -lc 'odoo -d odoo_prep_display_test -u pos_preparation_display_atlas \
  --test-enable --stop-after-init --http-port=8070 \
  --addons-path=/mnt/extra-addons,/usr/lib/python3/dist-packages/odoo/addons \
  --db_host=db --db_port=5432 --db_user="$USER" --db_password="$PASSWORD" \
  --log-level=test --test-tags=/pos_preparation_display_atlas 2>&1 | tail -120'
```

### 11.4 Pendientes

1. Abrir la pantalla de cocina y la TV en los equipos definitivos y validar tamaños,
   sonido y red local.
2. Recargar todas las terminales POS para que carguen los assets nuevos del módulo.
3. El addon y sus correcciones se consolidaron en commits locales y se publican
   en `origin/main` (`cbb6e7b`, `ab20c2f`, `4467a98`, `d562107`, `dbbe042`,
   `c671be9` y el commit de documentación/calidad).

### 11.5 Despliegue en producción (2026-10-23)

- Backup previo a la instalación:
  - `backups/odoo_before_prep_display_prod_20261023_233133.dump`
  - `backups/filestore_odoo_before_prep_display_prod_20261023_233133.tar.gz`
- Instalación con contenedor temporal y Odoo detenido:
  `odoo -d odoo -i pos_preparation_display_atlas --stop-after-init --http-port=8072`.
- Resultado: módulo `installed`, 0 errores en el log.
- Se fijó `--db-filter=^odoo$` en `docker-compose.yml` para que la pantalla pública
  abra sin selector de base y las bases de prueba no se expongan por el puerto `8069`.
- Pantalla `Cocina` (id `1`) con etapas `Preparando`, `Listo` y `Completado`.
- Categorías incluidas: `Pastas`, `Salsas`, `Entradas`, `Ensaladas`, `Sopas y Cremas`,
  `Arroces`, `Carnes y Aves`, `Pescados y Mariscos` y `Entradas y Acompañantes`.
  Se excluyen `Bebidas` y `Cafes y Tes`.
- Verificación HTTP:
  - pantalla pública con token válido y sin cabecera de base de datos: `200`;
  - assets de la pantalla pública: `200`;
  - cocina sin sesión: `303` (redirección a login);
  - token inválido: `404`;
  - JSON público: columnas vacías y etiquetas correctas;
  - selector de base de datos: solo aparece `odoo`.
- El token público no se escribe en este documento; se consulta en la ficha de la
  pantalla de preparación.

### 11.6 Traducción de interfaz y botón Volver (2026-10-24)

- Versión del módulo: `19.0.1.0.1`.
- Se tradujeron al español los textos visibles del módulo: acción y menú
  `Pantallas de preparación`, formulario, kanban, búsqueda, ajustes de POS,
  etiquetas de campos, ayudas, nombres de reglas, cron y mensajes de validación.
- Se mantuvo en español la pantalla de cocina y se cambió `pers.` por `personas`.
- Se agregó el botón `← Volver a Odoo` en la cabecera de la pantalla de
  preparación. Usa el historial del navegador y, si no hay página anterior,
  abre `/odoo`.
- Backup previo al upgrade:
  `backups/odoo_before_i18n_20261024_002102.dump`.
- Validación en base de prueba:
  - tests del módulo: `10/10 OK`;
  - formulario con etiquetas en español;
  - botón Volver devuelve a `/odoo/action-507/4` desde la pantalla de cocina;
  - capturas: `/tmp/opencode/prep_form_test.png` y `/tmp/opencode/kitchen_test.png`.
- Upgrade de producción: módulo `installed` en `19.0.1.0.1`, 0 errores.
- Verificación en producción: login `200`, pantalla pública `200`, menú y acción
  `Pantallas de preparación`, campos visibles en español.
- Validación física: el usuario recargó la pantalla de preparación y la TV y
  confirmó que todo funciona.

### 11.7 Mesas combinadas en preparación (2026-10-24)

- Incidencia: una orden sobre las mesas `1` y `2` mostraba solo `Mesa 2` en la
  pantalla de preparación.
- Causa: `_get_table_label` solo revisaba el `parent_id` de la mesa del pedido.
  Cuando la mesa `2` era la principal y la `1` la hija, no se incluían las hijas.
- Corrección: se recorren recursivamente las mesas hijas de la misma planta y se
  muestra la principal seguida de sus descendientes, separadas por ` y `.
  Ejemplos: `2 y 1` si se arrastra la mesa 1 a la 2; `1 y 2` si es al revés.
- La lógica es compartida por preparación y pantalla pública, por lo que la TV
  también muestra las mesas combinadas.
- Versión del módulo: `19.0.1.0.2`.
- Tests: `11/11 OK`, incluida la combinación directa, inversa y anidada.
- Producción actualizada y verificada en cocina y TV: las órdenes de prueba
  mostraron `2 y 1`; la relación actual es mesa `1` hija de mesa `2`.
- Comensales: la pantalla usa `pos_order.customer_count`, que Odoo suma al
  combinar las órdenes; se verificó un total de `8` en la orden 13. No se suman
  los asientos de las mesas para evitar duplicar.
- Sin cambios de esquema; se reutiliza el backup previo
  `backups/odoo_before_i18n_20261024_002102.dump`.

### 11.8 Documentación y calidad (2026-10-24)

- Se agregó el [README del addon](addons/pos_preparation_display_atlas/README.md)
  con requisitos, funcionalidad, instalación, configuración, URLs, pruebas y
  comportamiento de mesas combinadas y comensales.
- Se actualizó el README raíz para enlazar la documentación del addon.
- Se revisó el código con `ruff check`, `ruff format --check` y `compileall`.
- Se refactorizó internamente `_process_preparation_changes` en funciones más
  pequeñas, sin cambios funcionales, para cumplir la complejidad máxima del CI.
- Se documentaron clases y métodos públicos del addon.
- Tests posteriores a la refactorización: `11/11 OK`.

---

## 12. Módulo POS Kitchen Direct Print (jIotBox) (2026-10-25)

Se agregó el addon local `addons/pos_kitchen_direct_print` (`19.0.1.0.0`,
licencia `LGPL-3`) como implementación clean-room para Odoo 19 Community. No
contiene código del módulo OPL-1 `c_direct_pos_kitchen` ni requiere Odoo IoT Box.

### 12.1 Funcionalidad

- Nuevo tipo de impresora de preparación `Direct print (jIotBox)`.
- URL del agente jIotBox validada y normalizada en el servidor:
  HTTP/HTTPS, sin credenciales, sin query string/fragmento, longitud limitada,
  IPv6 entre corchetes y HTTPS por defecto.
- Las comandas se renderizan como imagen JPEG en el navegador y se envían al
  endpoint local `/hw_proxy/default_printer_action` del jIotBox.
- `JiotBoxPrinter` extiende `HWPrinter` y usa `fetch` para soportar
  `targetAddressSpace`/LNA; timeout de 15 segundos y errores estructurados.
- URL opcional para tickets de cliente en `pos.config`; si jIotBox y Epson están
  configurados, jIotBox tiene prioridad y la UI lo advierte.
- No se realizan llamadas de red desde el servidor Odoo: el navegador del POS
  habla directamente con el agente local.

### 12.2 Archivos principales

- `__manifest__.py`, `models/jiotbox_url.py`, `models/pos_printer.py`,
  `models/pos_config.py`, `models/res_config_settings.py`.
- `views/pos_printer_views.xml`, `views/pos_config_views.xml`,
  `views/res_config_settings_views.xml`.
- `static/src/app/utils/printer/jiotbox_printer.js`,
  `static/src/app/services/pos_store_patch.js`.
- `tests/test_jiotbox_url.py`, `tests/test_pos_printer.py`.
- `README.rst` con instalación, configuración, arquitectura, seguridad y
  limitaciones.

### 12.3 Pruebas realizadas

- Base desechable creada desde cero e instalación de `pos_kitchen_direct_print`.
- Tests dirigidos: `27/27 OK` (`0 failed, 0 error(s)`), incluyendo 16 pruebas de
  normalización de URL, 6 de `pos.printer` y 5 de `pos.config`.
- `ruff check` y `ruff format --check`: OK, 10 archivos.
- `compileall`: OK.
- XML de las 3 vistas: bien formado.
- `node --check` sobre los 2 archivos JS: OK.
- La base desechable se eliminó después de las pruebas.

Comando usado:

```bash
docker exec odoo bash -lc 'odoo -d odoo_jiotbox_final3 \
  -i pos_kitchen_direct_print \
  --test-enable --test-tags=/pos_kitchen_direct_print \
  --stop-after-init --no-http --http-port=8073 \
  --db_host="$HOST" --db_port="$PORT" --db_user="$USER" \
  --db_password="$PASSWORD" --log-level=test'
```

### 12.4 Producción y CI

- Verificado en la base de producción `odoo`: el módulo está `installed` en
  `19.0.1.0.0`; las vistas de impresoras, POS y ajustes están creadas.
- Se agregó el módulo al job `odoo-tests` de `.github/workflows/ci.yml`, de modo
  que el CI instala y ejecuta sus tests junto con los addons BCV.
- Se actualizó el README raíz con el enlace al addon y a esta sección.

### 12.5 Pendientes

1. Validar la impresión real con el jIotBox y la impresora USB/local definitivos,
   incluyendo HTTPS autofirmado, CORS y el comportamiento de LNA.
2. Confirmar el contrato de `base path` de jIotBox; actualmente se documenta que
   requiere un reverse proxy que enrute el prefijo.
3. Añadir tests JS (QUnit/Hoot) para normalización de URL, timeout, mapeo de
   errores, `createPrinter` y la prioridad Epson/jIotBox.
4. Definir si se permite HTTP y cualquier host, o si se restringe a HTTPS y
   rangos de red privados.
5. Extraer la normalización duplicada de `create`/`write` en un helper común.

---

## 13. Mejoras de cierre y reporte BCV (2026-10-25)

Se completaron los cambios locales de `addons/pos_bcv_multi_currency` y se
publicaron en el commit `265aa2d` (`Add BCV closing cash breakdown and session
report`). La versión del addon quedó en `19.0.1.0.4`. No se modificó la tasa, el
flujo de cobro ni la validación de pagos existente; los cambios separan y
presentan la información de cierre y del reporte de sesión.

### 13.1 Funcionalidad

- El cierre de sesión separa la caja principal de la caja en bolívares.
- `get_closing_control_data` devuelve la moneda real de cada método, los pagos
  esperados, la apertura y los movimientos filtrados por diario.
- El popup de cierre muestra la caja Bs, permite contar bolívares, calcula su
  diferencia y convierte las diferencias de métodos bancarios en Bs a la moneda
  de la compañía antes de enviarlas al backend.
- Los métodos no efectivo se muestran en la moneda configurada para el método,
  no en la moneda de la sesión.
- El reporte de detalles de sesión agrega la sección `Pagos en Bs`, con tasa,
  fecha de tasa, desglose por método y total en bolívares.
- El reporte identifica la sesión cuando se consolidan varias sesiones.
- Se agregó el backup local `addons/pos_bcv_multi_currency_oldd/` a `.gitignore`
  para evitar que se versione por error.

### 13.2 Archivos principales

- `models/pos_session.py`: datos de cierre, cajas por diario y conversión a Bs.
- `models/report_sale_details.py`: nuevo desglose BCV del reporte de sesión.
- `views/report_saledetails_bcv.xml`: plantilla de `Pagos en Bs`.
- `static/src/app/components/popups/closing_popup/closing_popup.js` y `.xml`:
  conteo, diferencias y visualización de la caja Bs.
- `tests/test_pos_bcv.py`: prueba de cierre con caja USD, caja Bs y tarjeta Bs;
  prueba del reporte de sesión.
- `__manifest__.py` y `models/__init__.py`: versión `19.0.1.0.4` y registro del
  nuevo modelo/vista.
- `.gitignore`: exclusión del backup `_oldd`.

### 13.3 Pruebas realizadas

- `ruff check .` y `ruff format --check .`: OK, 62 archivos.
- `compileall` del addon: OK.
- XML de las vistas: bien formado.
- `node --check` del popup JS: OK.
- Base desechable `odoo_bcv_audit` creada desde cero; instalación de
  `currency_rate_bcv,pos_bcv_multi_currency` y actualización posterior: OK.
- Tests dirigidos: `8/8 OK` (`0 failed, 0 error(s)`), incluyendo el nuevo test de
  `get_closing_control_data`.
- `git diff --check`: sin errores.

Comando usado:

```bash
docker exec odoo bash -lc 'odoo -d odoo_bcv_audit \
  -u pos_bcv_multi_currency \
  --test-enable --test-tags=/pos_bcv_multi_currency \
  --stop-after-init --no-http --http-port=8074 \
  --db_host="$HOST" --db_port="$PORT" --db_user="$USER" \
  --db_password="$PASSWORD" --log-level=test'
```

### 13.4 Producción y CI

- Las bases `odoo` y `odoo_pos_test` ya tenían `pos_bcv_multi_currency` en
  `19.0.1.0.4`; no se requiere un upgrade adicional por este cambio.
- El workflow de CI ya instala `pos_bcv_multi_currency` y ejecutará sus tests en
  el próximo push a `main`.
- El cambio se publica junto con la documentación; no se incluyó el backup
  `_oldd` en Git.

### 13.5 Pendientes

1. Añadir pruebas JS (QUnit/Hoot) para el conteo y las diferencias de la caja Bs
   en el popup de cierre.
2. Cubrir con un test el caso de varias sesiones con monedas BCV distintas; el
   reporte usa la primera moneda para el formato global.
3. Recargar las terminales POS si se reemplaza el bundle en producción.

---

## 14. Addon Atlas-Odoo-Studio (2026-10-26)

Se incorpora el addon `atlas_odoo_studio`, una implementación clean-room de un
editor visual para Odoo 19 Community. El alcance es el MVP P0: modelos y campos
manuales, extensiones de vistas, menús/acciones, permisos por grupo diseñador,
auditoría y editor OWL. No contiene código, XML, assets ni nombres internos de
Odoo Enterprise.

### 14.1 Alcance funcional

- Creación y borrado de modelos manuales con prefijo `x_sr_`, campo `x_name`,
  vista form/list, acción, menú y ACL.
- Creación de campos manuales con lista blanca de tipos: char, text, html,
  integer, float, monetary, boolean, date, datetime, selection, many2one,
  one2many, many2many y binary.
- Validación de nombres, relaciones, selecciones, moneda, dominio y política
  `on_delete`.
- Edición de vistas mediante operaciones `add_node`, `set_attribute`,
  `remove_node` y extensión generada por compañía.
- Editor OWL con árbol de arquitectura, selección de nodos, pestaña XML, panel
  de atributos, previsualización, guardado y rollback.
- Auditoría de creación, modificación y borrado de artefactos.
- Licencia LGPL-3 incluida en el addon.

### 14.2 Modelos y servicios principales

- `models/studio_customization.py`: personalización por modelo, tipo de vista,
  vista base y compañía; protege campos generados/estructurales.
- `models/studio_operation.py`: operaciones aplicadas a una personalización.
- `models/studio_audit_log.py`: historial auditable con compañía y usuario.
- `models/studio_customization.py` y `models/base.py`: integración con caché de
  vistas y dominio de herencia.
- `services/studio_metadata_service.py`: fachada de modelos/campos/ACL/menús.
- `services/studio_field_service.py`: creación y validación de campos.
- `services/studio_view_service.py`: compilación y guardado de extensiones.
- `static/src/js/studio_action.js` y `studio_action.xml`: editor OWL.
- `static/src/js/studio_service.js`: estado reactivo y RPC.
- `static/src/js/studio_systray.js`: acceso desde el systray para diseñadores.

### 14.3 Seguridad y auditoría aplicada

Se corrigieron los hallazgos de la auditoría independiente:

- **S1 — contexto falsificable:** se eliminó el bypass por `studio_internal`; la
  protección usa `self.env.su` y `PROTECTED_FIELDS`/`STRUCTURAL_FIELDS`.
- **S2 — auditoría pública:** `log_event` es `@api.private` y exige el grupo
  diseñador.
- **S3 — extensiones globales:** las claves de vista incluyen `company_id`; el
  dominio de herencia filtra por compañía y contempla `key=False`.
- **S4 — aislamiento multi-compañía:** los modelos generados reciben
  `x_company_id` obligatorio, regla global `x_company_id in company_ids`,
  defaults por compañía, hook `res.company.create` y pruebas de aislamiento.
  `x_company_id` es un campo de sistema no borrable.
- **S5 — directivas QWeb:** se rechazan todas las directivas `t-*` en nodos y
  atributos.
- **S6 — URL/XSS:** allowlist de esquemas `http`, `https`, `mailto` y `tel`.
- **S7 — campos anidados:** validación recursiva de nodos y campos.
- **S8 — dominios:** validación con `safe_eval`, límite de longitud y tipo
  lista/tupla; test de dominio válido e inválido.
- **S10 — propiedad de metadatos:** `studio_company_id` en `ir.model` e
  `ir.model.fields`; creación/borrado bloqueado entre compañías y campos de
  sistema `x_name`/`x_company_id` protegidos.
- **S11 — claves estructurales:** no se pueden editar directamente desde RPC.
- **S12 — CI:** el workflow instala el addon y excluye la suite UI que requiere
  Chrome.
- **S13-S16:** quedan como deuda de calidad/refactor, sin bloqueante funcional
  para instalación limpia.

Compatibilidad con datos previos:

- Las bases de vista antiguas `atlas_odoo_studio.view_*` siguen visibles.
- Las extensiones antiguas vinculadas a una personalización de la compañía se
  siguen aplicando y, al volver a guardar, migran a la clave nueva con
  `company_id`.
- No se añadió migración automática para modelos `x_sr_*` creados antes de esta
  versión; ver pendientes.

### 14.4 Correcciones de UI y vistas

- Se corrigió el bug por el que seleccionar un nodo actualizaba el estado pero
  no repintaba: `studio.state` se creaba con `reactive()` sin callback y
  `useService` devolvía el servicio plano. Los componentes ahora usan
  `useState(this.studio.state)` y getters locales.
- Se corrigió el fallo de los tests de vistas: las vistas base generadas usaban
  la clave antigua y quedaban excluidas por el filtro multi-compañía. Ahora se
  crean como `atlas_odoo_studio.{company_id}.view_...` y el dominio incluye
  `key=False`.
- La prueba UI se reescribió con IIFE async, polling y verificación de pestaña
  XML, panel de atributos y clase de nodo seleccionado.

### 14.5 Pruebas y validación

- Suite completa del addon: **43/43 OK**, incluyendo tests de metadatos, vistas,
  seguridad, auditoría y dos pruebas UI con Chrome headless.
- Ruff: `All checks passed!`, 18 archivos formateados.
- XML y JavaScript validados durante el desarrollo.
- Auditoría independiente final: **APTO CON CAMBIOS para instalación limpia**.
  Sin bloqueantes para una base nueva; los pendientes son de upgrade/legacy y
  deuda de calidad.

Comandos de referencia:

```bash
docker compose exec -T odoo bash -lc 'odoo server --http-port=8070 \
  -d atlas_studio_test --db_host="$HOST" --db_port="$PORT" \
  --db_user="$USER" --db_password="$PASSWORD" -u atlas_odoo_studio \
  --test-enable --test-tags /atlas_odoo_studio --stop-after-init \
  --log-level=test'

docker compose exec -T odoo bash -lc 'cd /tmp/ruffcfg && \
  /var/lib/odoo/.local/bin/ruff check atlas_odoo_studio && \
  /var/lib/odoo/.local/bin/ruff format --check atlas_odoo_studio'
```

### 14.6 CI

`.github/workflows/ci.yml` ahora instala `atlas_odoo_studio` junto con los addons
BCV/impresión y excluye `atlas_studio_ui` del job estándar:

```yaml
-i currency_rate_bcv,pos_bcv_multi_currency,pos_kitchen_direct_print,atlas_odoo_studio
--test-tags=-atlas_studio_ui
```

La suite UI queda disponible para ejecución local con Chrome/Chromium y
`websocket-client`.

### 14.7 Archivos incorporados

- `addons/atlas_odoo_studio/` (modelos, servicios, seguridad, datos, vistas,
  estáticos, tests y licencia).
- `scripts/studio_dag.py`: orquestador DAG de subagentes usado durante el
  desarrollo.
- `.opencode/agent/studio-*.md`: definiciones de subagentes de análisis,
  arquitectura y auditoría.
- `.github/workflows/ci.yml`: instalación del addon y exclusión de UI.
- `.gitignore`: exclusión de `var/`.
- `CAMBIOS.md` y `README.md`: documentación del addon y del flujo de trabajo.

### 14.8 Publicación

Se actualizó la copia local con `git pull --rebase --autostash` hasta el commit
remoto `c5bd9ea` antes de crear el commit de este addon. El remoto canónico es
`git@github.com:nvznc/Odoo-Atlas.git`; el nombre
`github.com/nvnznc/odoo-atlas` no existe en GitHub, por lo que se usa el remoto
canónico existente.

### 14.9 Pendientes

1. **Alta, solo upgrade:** migrar modelos `x_sr_*` existentes antes de esta
   versión para añadir `x_company_id`, defaults, regla y backfill de compañía.
2. **Media:** tratar personalizaciones legacy con `company_id` nulo.
3. **Media:** definir allowlist de modelos editables y política para campos
   legacy sin `studio_company_id`.
4. **Media:** cerrar S13-S16 (refactor de métodos largos, validaciones mutables
   y cobertura adicional).
5. Añadir un `README.md` específico del addon con instalación y capturas
   (**resuelto** en la sección 15).

---

## 15. Addon Atlas-Odoo-Studio — previsualización real, arrastrar y soltar y smart buttons (2026-11-07)

Actualización funcional del addon `atlas_odoo_studio` sobre la versión publicada
el 2026-10-26. El repositorio contenía el MVP; en esta iteración se incorpora el
trabajo posterior del editor: previsualización con los renderers reales de
Odoo, arrastrar y soltar, creación de campos y modelos desde el lienzo, soporte
de vistas de búsqueda y gestión de los botones de cabecera del formulario.

- **Fecha:** 2026-11-07
- **Rama:** `main`
- **Alcance:** 12 archivos modificados (**+4609 / −672**) y 10 archivos nuevos,
  todos dentro de `addons/atlas_odoo_studio/`.
- **Estado:** suite del addon **56/56 OK** (20 metadatos + 22 vistas + 5 acción de
  smart buttons + 9 UI con navegador real).

### 15.1 Resumen ejecutivo

1. El editor ya no depende de una previsualización aproximada: compila el XML
   con los renderers reales de Odoo (`form`, `list`, `kanban`), mantiene una
   previsualización propia de respaldo y añade un modo **Estructura**.
2. Se implementó **arrastrar y soltar** por eventos de puntero: tipos de campo
   desde la paleta, campos existentes, reordenación de columnas de lista y de
   campos de kanban, con indicador de inserción y validación de destinos.
3. Se añadieron diálogos para **crear campos** y **crear modelos (Apps)** desde
   el propio editor, con nombres técnicos, selección, relaciones, widgets y
   vista previa del XML.
4. Se añadió soporte de **vistas de búsqueda** además de formulario, lista y
   kanban.
5. Se añadió la barra de **botones de cabecera**: todos los smart buttons en
   solo lectura, creación de botones nuevos ligados a un campo relacional y
   eliminación/reordenación de los creados por Studio.
6. Se corrigieron varios defectos de integración con Odoo 19 CE: caché de
   vistas, arch combinado con la propia extensión, metadatos de campos
   recién creados y el centinela `new` de las URL de registro nuevo.

### 15.2 Arquitectura del cliente (nuevos módulos OWL)

El editor se separó en módulos pequeños en `static/src/js/`:

| Archivo | Responsabilidad |
|---|---|
| `studio_arch.js` | Parser/serializador de XML, XPath absoluto, marcado de nodos (`data-atlas-node`), `applyOperation`, planificación de inserciones/movimientos, modelo del árbol, valores formateados. |
| `studio_preview.js` / `.xml` | Componentes de previsualización propia (form, lista, kanban), render real de Odoo, árbol de estructura, lienzo, indicador de caída y barra de botones de cabecera. |
| `studio_dnd.js` | Arrastre por puntero: fantasma, cálculo del destino y de la línea de inserción, arrastre desde la paleta y de nodos existentes. |
| `studio_fields.js` | Catálogo de tipos de campo, plantillas de la paleta, nombres técnicos únicos, selección y sugerencias de widget. |
| `studio_buttons.js` | Catálogo de iconos y aspectos, lectura/escritura de smart buttons, marcadores de botones creados por Studio y formato de valores `statinfo`. |
| `studio_new_field_dialog.js` / `.xml` | Diálogo de creación de campos con vista previa del XML. |
| `studio_header_button_dialog.js` / `.xml` | Diálogo de creación de botones de cabecera. |
| `studio_action.js` / `.xml` | Editor principal: barra superior, panel de campos/modelos, lienzo, pestañas Propiedades/Operaciones/XML y ficha de botones. |
| `studio_service.js` | Estado reactivo, carga/servido de datos, operaciones, historial, guardado, valores de previsualización y acciones de botones. |
| `studio_systray.js` / `.xml` | Acceso desde el systray con modelo, vista, `resId` y contexto del registro actual. |

### 15.3 Previsualización real y arch base

Cambios en `services/studio_view_service.py`:

- Nuevo `_load_view_payload()`: carga el arch **combinado sin la propia
  extensión de Atlas**. Odoo CE no implementa el contexto
  `studio_exclude_view_id` de Enterprise, así que la extensión se desactiva
  temporalmente dentro de la misma transacción, se calcula el arch y se
  restaura.
- `get_editor_data()` devuelve ahora:
  - `view_id` de la vista base,
  - `view_fields`: todos los campos del modelo con los atributos que usa el
    compilador de vistas,
  - `related_models`: metadatos de los modelos relacionados, completados para
    los x2many con subvista en línea.
- Esto permite que el renderer real compile el arch base **más** las
  operaciones pendientes de Atlas sin recibir referencias de campos sin
  metadatos ni aplicar dos veces la extensión guardada.

En el cliente:

- Las operaciones se aplican sobre una copia del arch; el resultado marcado se
  entrega al renderer real y el documento limpio se conserva para calcular
  rutas y operaciones.
- Se pueden ocultar los nodos `chatter` y los atributos `invisible` /
  `column_invisible` desde la barra del lienzo.
- Los valores de la previsualización se rellenan con `search_read` (muestra) o
  con el registro abierto; `resId` se normaliza para no enviar `"new"`.

### 15.4 Arrastrar y soltar

`studio_dnd.js` implementa el arrastre con eventos de puntero (ratón, lápiz y
táctil):

- Tipos de campo de la paleta → contenedor válido del lienzo.
- Campos existentes del panel izquierdo → formulario o vista actual.
- Movimiento de un campo ya colocado: `remove_node` + `add_node` con una sola
  entrada de historial.
- Reordenación de columnas de lista arrastrando cabeceras.
- Reordenación de campos de kanban.
- Cálculo de la posición (`before`, `after`, `inside`), línea indicadora y
  rechazo de destinos no válidos (hojas, nodos raíz, contenedores prohibidos).
- Deshacer/rehacer cubre todas las operaciones generadas.

### 15.5 Crear campos y modelos

- Diálogo de campo: etiqueta, nombre técnico `x_*` único, tipo (incluye
  selección y relaciones), relación y `on_delete`, opciones de selección,
  moneda, widget, requerido y solo lectura.
- El campo se crea en el servidor y el editor se recarga sin perder la
  personalización.
- Diálogo de modelo (App): `x_sr_*`, `x_name`, vistas form/list, acción, menú,
  ACL y `x_company_id` con regla y defaults multi-compañía.
- En `services/studio_field_service.py`, `get_fields()` y `_field_info()`
  devuelven ahora `selection` y `store`. Sin las opciones, el renderer real no
  podía pintar un campo de selección recién creado.

### 15.6 Vistas de búsqueda

`get_bootstrap()` incluye el tipo `search` y el editor lo trata como vista
editable y previsualizable, además de `form`, `list` y `kanban`.

### 15.7 Botones de cabecera (smart buttons)

Barra propia `o_atlas_header_bar` (no se activa el `ControlPanel` de Odoo):

- Lista **todos** los botones de `div[name='button_box']`, aunque en el
  formulario real Odoo los envíe al desplegable «Más».
- Los botones existentes son de **solo lectura**: no ejecutan su acción ni se
  modifican; al seleccionarlos se muestra una ficha informativa con candado.
- Botón **«+»** a la izquierda para crear un botón nuevo con:
  - etiqueta,
  - icono (catálogo con buscador),
  - campo relacional agrupado por modelo y tipo,
  - aspecto (clásico, primario, éxito, aviso, enlace),
  - vista previa.
- XML generado:

  ```xml
  <button class="oe_stat_button o_atlas_studio_button o_atlas_studio_button_bXXXX"
          type="object" name="atlas_open_related_record"
          icon="fa-tags" args="['combo_ids']">
      <field name="combo_ids" widget="statinfo" string="Etiqueta"/>
  </button>
  ```

- El botón se inserta **antes del primer botón** del `button_box`; si no existe
  el contenedor, se crea `div.oe_button_box` dentro de la hoja. Así Odoo no lo
  esconde en «Más».
- Los botones creados se reconocen por las clases
  `o_atlas_studio_button` y `o_atlas_studio_button_<marcador>`; los creados
  antes del marcador se reconocen por `name="atlas_open_related_record"`,
  campo y etiqueta.
- Acciones sobre botones creados:
  - **Eliminar botón**: quita la operación `add_node` que lo creó (con
    `snapshot()` para deshacer); si no se localiza, genera `remove_node`.
  - **Mostrar entre los primeros**: reescribe la operación para anclar el botón
    antes del primer botón original.
- Los botones originales siguen bloqueados.

Acción de servidor (`models/base.py`):

```python
def atlas_open_related_record(self, field_name: str): ...
```

- `many2one` → `ir.actions.act_window` al formulario del registro.
- `one2many` / `many2many` → lista con dominio `[("id", "in", ids)]`.
- Campo inexistente, no relacional o vacío → `UserError`.

### 15.8 Otros cambios de backend

- `models/base.py`: docstring y acción `atlas_open_related_record`; se mantiene
  la ampliación de la clave de caché de vistas.
- `models/studio_audit_log.py`: el código interno con `sudo` puede auditar en
  otra compañía (`self.env.su`); los usuarios normales siguen obligados al grupo
  diseñador.
- `services/studio_field_service.py`: `selection` y `store` en la
  serialización de campos.
- `services/studio_view_service.py`: `_load_view_payload()`, `view_fields`,
  `related_models` y `view_id` en `get_editor_data()`.
- `static/src/js/studio_systray.js`: propaga `resId` y contexto del registro
  actual y evita enviar `"new"` al renderer.

### 15.9 Pruebas

| Suite | Pruebas | Estado |
|---|---|---|
| `TestStudioMetadata` | 20 | OK |
| `TestStudioViews` | 22 | OK |
| `TestStudioHeaderButtonAction` | 5 | OK |
| `TestStudioUI` (navegador real) | 9 | OK |
| **Total** | **56** | **0 fallos** |

Comandos usados (Windows, con Edge headless):

```powershell
$env:ODOO_BROWSER_BIN="C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
python odoo-bin -c odoo.conf -d odoo --test-tags=/atlas_odoo_studio `
  --http-port=8199 --gevent-port=8198 --stop-after-init --log-level=test --dev=assets
```

Validaciones adicionales: `node --check` de todos los JS, parseo de los XML,
compilación de `studio.scss` con `sass` y `py_compile` de los tests.

### 15.10 Documentación

- Se añade `addons/atlas_odoo_studio/README.md` con instalación, acceso,
  funcionalidad, seguridad, pruebas y limitaciones (pendiente 14.9.5 resuelto).
- Se actualiza la ficha del addon en `README.md` del repositorio.
- Esta sección documenta el delta completo respecto de la sección 14.

### 15.11 Limitaciones conocidas

1. Odoo pinta un número limitado de smart buttons y envía el resto al
   desplegable «Más». Los botones nuevos se insertan primero; los creados antes
   de esta versión pueden requerir «Mostrar entre los primeros» o recrearse.
2. El widget `statinfo` no declara soporte para `many2many`: Odoo emite un aviso
   informativo (`The widget statinfo don't support the type many2many`) y pinta
   el recuento; el botón funciona igualmente.
3. La previsualización real depende de los metadatos de `get_editor_data`; está
   validada en Odoo 19 Community, no en Enterprise.
4. La suite UI queda fuera del CI estándar porque requiere un navegador.

### 15.12 Publicación

Los cambios se publican en `main` con un commit que incluye el addon
sincronizado y la documentación (`README.md` del addon, `CAMBIOS.md` y
`README.md` del repositorio). El directorio local de trabajo no era un
repositorio git; se clonó el remoto, se copió el addon y se verificó que no se
incluyeran `__pycache__`, bases de datos ni credenciales.

---

## 16. Addon Custom Margin de compras, inventario y POS (2026-12-19)

Se amplía `product_custom_margin` (antes solo margen del producto) para cubrir
el flujo de compras en Venezuela: costo de compra a Inventario y precio de venta
en USD listo para el POS, usando tasa Binance manual, tasa BCV y ganancia
financiera.

### 16.1 Funcionalidad

- **Orden de compra**: campos de cabecera `margin_binance_rate` (manual),
  `margin_bcv_rate` (se completa desde `res.currency.rate`, editable y con botón
  Recargar BCV), fecha y origen de la tasa BCV y `margin_percent`. Por línea se
  muestran costo neto USD, precio de venta USD y precio de venta Bs.
- **Cálculo**:
  `Costo ajustado = Costo USD × Binance / BCV`;
  `Precio venta = Costo ajustado / (1 − Ganancia / 100)`, con margen financiero
  sobre el precio de venta y redondeo a la moneda de la compañía.
- **Aplicación**: botón **Aplicar costo y precio** en la orden; aplicación
  automática al confirmar/aprobar si las tasas están completas. En la factura de
  proveedor se heredan las tasas de la orden, el costo unitario es editable en
  borrador, hay botón de aplicación manual y se aplica automáticamente al
  validar (`account.move._post`).
- **Producto**: escribe `standard_price` en la variante (por compañía),
  `list_price` en la plantilla (USD sin IVA) y `margin_percent` efectivo. Usa
  promedio ponderado si el mismo producto aparece en varias líneas.
- **Compatibilidad**: sin dependencia dura de `currency_rate_bcv`,
  `pos_bcv_multi_currency` ni `pos_ve_fiscal`; lee la tasa BCV guardada
  (prefiere VEF, acepta VES) y no modifica esos addons.
- **Correcciones al margen de producto existente**: se evita la degradación de
  la ganancia por redondeo al editar el costo (25,00 → 24,99), se salta la
  inicialización en productos multi-variante (antes podía asignar 100 %) y se
  ignora el costo de plantilla en multi-variante para no mover el precio con un
  costo no guardado.

### 16.2 Archivos principales

- `addons/product_custom_margin/models/margin_mixin.py`: tasas, lectura BCV,
  validaciones, fórmula y aplicación a productos.
- `addons/product_custom_margin/models/purchase_order.py` y
  `purchase_order_line.py`: cabecera, botón, confirmación, herencia a factura y
  vista previa por línea.
- `addons/product_custom_margin/models/account_move.py` y
  `account_move_line.py`: costo editable, botón en borrador y aplicación al
  validar.
- `addons/product_custom_margin/views/purchase_views.xml` y
  `account_move_views.xml`.
- `addons/product_custom_margin/tests/test_purchase_margin.py`: 19 pruebas
  nuevas.
- `addons/product_custom_margin/README.md`: fórmula, configuración venezolana,
  compatibilidad, instalación, pruebas y limitaciones.
- `README.md` raíz y `.github/workflows/ci.yml`.

### 16.3 Decisiones de cálculo y configuración

- La ganancia es margen financiero sobre el precio de venta
  (`/(1 − Ganancia/100)`), coherente con el campo **Ganancia (%)** existente.
  No es un recargo lineal ni una división literal por el porcentaje.
- El costo es el neto de la línea: precio con descuento, sin IVA (o subtotal
  neto si el impuesto de compra está incluido), convertido a USD y a la unidad
  del producto.
- El precio de venta se guarda **sin IVA**. La configuración recomendada es
  compañía USD, `account_price_include = tax_excluded`, moneda VEF activa,
  impuesto de venta 16 % excluido y POS con `bcv_enabled`, `bcv_currency_id =
  VEF` y diario/listas en USD según `pos_bcv_multi_currency`.
- El efecto cambiario se refleja en el margen efectivo del producto
  (`Ganancia (%)`), mientras que la orden/factura conserva la ganancia
  financiera escrita por el usuario.

### 16.4 Pruebas realizadas

- Base temporal `odoo_margin_test`, creada con `pg_dump`/`pg_restore` de una
  copia aislada de `odoo_atlas` (sin tocar la base activa del 8070).
- Upgrade de `product_custom_margin` de `19.0.1.1.0` a `19.0.2.0.0` y suite
  `--test-tags /product_custom_margin`: **43 pruebas, 0 fallos, 0 errores**
  (`24` de margen de producto y `19` de compras/facturas).
- Validación de vistas compiladas con `get_views` para `purchase.order` y
  `account.move`: los campos y botones nuevos están presentes.
- `ruff check addons/product_custom_margin` y
  `ruff format --check addons/product_custom_margin`: OK.
- Parseo XML y `compileall` del addon: OK.

### 16.5 Producción y CI

- El workflow de CI instala y prueba `product_custom_margin` junto con los
  addons BCV/POS existentes (`--test-tags=...,/product_custom_margin`).
- La instancia activa del 8070 (`odoo_atlas`) no se modificó durante el
  desarrollo porque el servicio `odoo-atlas-19.0` requiere permisos de
  administrador para reiniciarse. Para aplicarla: copiar esta versión de
  `product_custom_margin` a `C:\Users\Antho\Downloads\odoo_atlas\addons`,
  ejecutar `-u product_custom_margin` con el servicio detenido y volver a
  iniciar el servicio.
- En la PC destino: copiar `product_custom_margin` al `addons_path`, ejecutar
  `-u product_custom_margin` y reiniciar Odoo. No requiere instalar
  `point_of_sale` en el 8070.
- En la instalación principal `C:\odoo\addons\currency_rate_bcv` está la
  versión VEF/EUR `19.0.1.1.0`, mientras que la copia del repositorio sigue
  siendo la versión VES anterior; este cambio no la modifica y el addon de
  márgenes lee ambas monedas.

### 16.6 Pendientes y decisiones a confirmar

1. Confirmar que la ganancia financiera deseada es margen sobre precio de venta
   (`/(1 − m/100)`) y no recargo sobre costo (`×(1 + m/100)`).
2. Confirmar el lado de la tasa Binance (compra/venta/promedio P2P) y que el
   margen se calcula antes de IVA.
3. Confirmar método de costeo **Precio estándar** en las categorías de producto;
   con AVCO/FIFO Odoo puede recalcular el costo desde la valoración.
4. Definir si se requiere reversión automática de costo/precio al pasar una
   factura validada a borrador o cancelarla (hoy no se revierte).
5. Si se agrupan varias órdenes en una sola factura, la cabecera toma las tasas
   de la primera orden; validar si se requiere una factura por orden.
6. Sincronizar en el repositorio la versión VEF/EUR de `currency_rate_bcv`
   desplegada en `C:\odoo\addons` si se desea que el CI reproduzca producción.

---

## 17. Precio final con IVA incluido y preparación para producción (2026-12-19)

Ajuste solicitado tras confirmar el negocio:

1. La ganancia financiera es margen sobre el precio final:
   `Costo 5 USD, ganancia 30 % -> 5 / 0,70 = 7,1428 -> precio final 7,14 USD`.
2. El precio calculado debe ser el **precio final que paga el cliente con IVA
   incluido** (no 7,14 + 16 % = 8,29).
3. La tasa Binance es el **promedio P2P de compra de USDT** en bolívares,
   escrita manualmente en cada documento.
4. Todas las categorías usan costeo **Precio estándar**.
5. Si se requiere, revertir el efecto al pasar una factura validada a borrador
   (decisión confirmada: sí; ver pendiente de implementación en 17.6).

### 17.1 Cambio implementado (versión `19.0.3.0.0`)

- La fórmula no cambia en su aritmética, pero su resultado ahora se interpreta y
  guarda como **precio final con IVA incluido**:
  `Precio final = Costo ajustado / (1 − Ganancia / 100)`.
- Al aplicar costo y precio a un producto, si su impuesto de venta de la
  compañía es un único impuesto porcentual excluido (por ejemplo IVA 16 %), el
  addon reutiliza o crea un impuesto equivalente con
  `price_include_override = tax_included` (nombre `IVA 16% incluido`) y lo
  asigna al producto en lugar del excluido para esa compañía. El impuesto
  excluido original se conserva para otros productos.
- Los impuestos de venta de otras compañías del producto no se modifican.
- Si el producto ya tiene un impuesto incluido o exento 0 %, se mantiene.
- Si el producto no tiene impuesto de venta en la compañía, no se agrega
  ninguno y el precio final no incluye IVA.
- Si hay varios impuestos de venta de la compañía o uno no porcentual, se lanza
  `UserError` y no se actualiza el producto.
- Columnas y textos actualizados a **Precio final (USD)** y **Precio final
  (Bs)** en orden de compra y factura de proveedor.
- Pruebas nuevas: costo 5 USD con IVA de venta 16 % y ganancia 30 % da
  `list_price = 7,14`, impuesto del producto con `price_include=True`, el POS
  cobra 7,14 (base 6,1552 + IVA 0,9848), reaplicar reutiliza el mismo impuesto,
  factura directa produce el mismo resultado y varios impuestos de venta son
  rechazados sin cambios en el producto.
- **Reversión controlada implementada** con el modelo
  `product.custom.margin.log` y ACL/regla por compañía:
  - Al pasar a borrador, cancelar o eliminar una factura en borrador con
    aplicación manual, se restauran `standard_price`, `list_price`,
    `margin_percent` y los impuestos de venta de la compañía del producto.
  - Antes de revertir se verifica que el producto conserve exactamente costo,
    precio, ganancia e impuestos aplicados por esa factura. Si cambió por otro
    proceso, se lanza `UserError` y no se permite la operación.
  - Reaplicar en borrador o validar una factura ya aplicada actualiza el
    resultado sin duplicar el historial ni perder el estado anterior original.
  - La reversión restaura el maestro de producto; no deshace asientos contables
    ni regularizaciones históricas de valoración.

### 17.2 Configuración para producción

- Compañía con moneda **USD**; moneda **VEF** activa; `account_price_include`
  puede permanecer en `tax_excluded` porque el impuesto del producto usa el
  override `tax_included`.
- Tasa Binance manual: promedio P2P de **compra** de USDT en Bs.
- Tasa BCV: actualizar `currency_rate_bcv` (o cargar manualmente) y pulsar
  **Recargar BCV** en la orden/factura.
- POS: `bcv_enabled`, `bcv_currency_id = VEF`, diario y listas en USD; recargar
  datos del POS o abrir sesión nueva tras cambiar precios.
- `pos_ve_fiscal`: el nuevo impuesto `IVA 16% incluido` debe mapearse a Tasa 1
  con `tax_mode = included` y la Tasa 1 física de la impresora debe quedar
  configurada como **incluida**. Si aún hay productos con el impuesto excluido
  anterior, unificar el criterio fiscal antes de emitir facturas fiscales.
- Productos: un solo impuesto de venta porcentual por compañía; método de costeo
  Precio estándar en todas las categorías.

### 17.3 Pruebas realizadas

- Base temporal aislada `odoo_margin_test` desde `odoo_atlas` (8070 sin
  modificar): upgrade a `19.0.3.0.0` y
  `--test-tags /product_custom_margin`: **50 pruebas, 0 fallos, 0 errores**
  (`24` de margen de producto y `26` de compras/facturas).
- Reversión cubierta por pruebas: borrador/cancelación de factura validada,
  botón en borrador + validación + borrador, cancelar/eliminar borrador aplicado
  y bloqueo con `UserError` cuando el producto cambió después.
- Ruff check y Ruff format check del addon: OK.
- Validación XML de vistas y CSV de seguridad: OK.

### 17.4 Despliegue en 8070 y paquete para la otra PC

- Script listo para ejecutar como administrador:
  `C:\Users\Antho\Downloads\odoo_atlas\instance\update_product_custom_margin.ps1`.
  Copia el addon del repositorio, detiene `odoo-atlas-19.0`, ejecuta
  `-u product_custom_margin` sobre `odoo_atlas`, reinicia el servicio y
  restaura la versión anterior si la actualización falla.
- Al cierre de esta sección la base `odoo_atlas` seguía en `19.0.1.1.0`. Desde
  la sesión de desarrollo no se pudo elevar: sin administrador el servicio
  devuelve acceso denegado y el intento con UAC fue cancelado. Ejecute el
  script como administrador (o los comandos manuales del README del addon)
  para aplicar `19.0.3.0.0` en el 8070.
- Paquete para la otra PC: `C:\Users\Antho\Downloads\product_custom_margin_19.0.3.0.0.zip`
  (descomprimir en `C:\odoo\addons`, ejecutar `-u product_custom_margin` si ya
  está instalado o instalarlo desde Aplicaciones, y reiniciar Odoo).

### 17.5 Pendientes / decisiones abiertas

1. Confirmar si el negocio acepta que el margen del 30 % se calcule sobre el
   precio final con IVA incluido (7,14) aunque el margen contable sobre la base
   neta sea menor (el IVA recaudado no es ingreso).
2. Configurar y probar el mapeo fiscal incluido en la impresora TFHKA antes de
   emitir facturas fiscales en producción.
3. En cargas masivas o concurrencia extrema, revisar si la reversión bloqueada
   por cambio posterior del producto requiere un flujo de aprobación gerencial;
   hoy se resuelve ajustando manualmente el producto o con nota de crédito.

---

## 18. Cálculo por línea, campos editables y filtrado de columnas (2026-12-19)

Nuevo ajuste solicitado: la ganancia deja de ser general para el documento y
pasa a cada línea de producto; todos los campos del cálculo son editables y se
pueden ocultar/mostrar columnas de Odoo con el filtrado de campos.

### 18.1 Cambios funcionales (versión `19.0.4.0.0`)

- **Sin ganancia general en cabecera:** se elimina `margin_percent` de la
  cabecera de orden/factura. La cabecera conserva solo Tasa Binance, Tasa BCV,
  fecha/origen BCV y botón Recargar BCV.
- **Campos por línea** (`purchase.order.line` y `account.move.line`, mediante
  el mixin abstracto `product.custom.margin.line.mixin`):
  1. `margin_unit_cost_usd` — Costo unitario (USD), editable.
  2. `margin_gain_percent` — % de ganancia, editable.
  3. `margin_sale_price_usd` — Precio de venta (sin IVA), editable.
  4. `margin_tax_percent` — IVA (%), editable.
  5. `margin_tax_amount_usd` — IVA (USD), editable.
  6. `margin_final_price_usd` — Precio final (venta + IVA), editable.
  7. `margin_final_price_bs` — Precio final (Bs), calculado, opcional oculto.
- **Fórmulas por línea**:
  `Costo ajustado = Costo unitario * Binance / BCV`;
  `Precio de venta = Costo ajustado / (1 - % ganancia / 100)`;
  `IVA USD = Precio de venta * IVA % / 100`;
  `Precio final = Precio de venta + IVA USD`. Los importes se redondean a la
  moneda de la compañía (USD).
- **Ejemplo validado:** costo 5 USD, Binance = BCV, ganancia 30 %, IVA 16 % →
  Precio de venta 7,14 USD, IVA 1,14 USD, Precio final 8,28 USD.
- **Edición bidireccional**:
  - Costo → mantiene ganancia y recalcula venta, IVA y final.
  - % ganancia → recalcula venta, IVA y final.
  - Precio de venta → recalcula % ganancia, IVA y final.
  - IVA % → recalcula monto de IVA y final.
  - IVA monto → recalcula % IVA y final.
  - Precio final → mantiene IVA %, recalcula Precio de venta = final / (1 + IVA
    % / 100), monto de IVA y **% de ganancia**.
- **Protección de onchanges recursivos:** Odoo 19 reejecuta onchange de campos
  derivados; se agregó el campo técnico no almacenado `margin_onchange_guard`
  para que el recálculo ocurra una sola vez y no degrade ganancia/IVA por
  redondeos sucesivos.
- **Valores por defecto al agregar producto:** costo desde el precio de compra
  neto; % ganancia desde la Ganancia (%) del producto; IVA % desde el impuesto
  de venta porcentual del producto en la compañía.
- **Cambio de tasas en cabecera:** recalcula cada línea desde su costo y su
  propio % de ganancia (por onchange y por `write` ORM).
- **Heredación orden → factura:** `_prepare_account_move_line` traslada costo,
  % ganancia e IVA % de cada línea de compra a la factura; la cabecera traslada
  las tasas.

### 18.2 Columnas y filtrado de campos

- En la lista embebida de `purchase.order` y en `invoice_line_ids` de
  `account.move`, las columnas propias se insertan en el orden solicitado
  después de Producto/Cantidad/UdM:
  Costo unitario, % de ganancia, Precio de venta, IVA (%), IVA (USD), Precio
  final y Precio final (Bs) opcional oculto.
- **Precio unitario** (`price_unit`), **Impuestos** (`tax_ids`), **Descuento** e
  **Importe** (`price_subtotal`) quedan con `optional="hide"`: ocultos por
  defecto y disponibles para mostrar/ocultar con el filtro de campos
  (columnas opcionales) de Odoo. Todas las columnas propias usan
  `optional="show"` (excepto Bs con `optional="hide"`).
- Se actualizan también la lista y el formulario independientes de líneas de
  compra.

### 18.3 Aplicación al producto, IVA y reversión

- Se retira la conversión a IVA incluido de la versión 19.0.3.0.0: el precio de
  venta aplicado al producto es **sin IVA** y el impuesto de venta de la
  compañía se reemplaza por uno equivalente **con IVA excluido** a la tasa
  IVA % de la línea.
- Se reutiliza un impuesto existente de la compañía con la misma tasa y
  `price_include` falso; si no existe, se crea copiando el impuesto actual del
  producto o el impuesto de venta por defecto de la compañía con
  `price_include_override = tax_excluded` y nombre `IVA X%`.
- Un producto que venía con IVA incluido (versión 19.0.3.0.0) se convierte al
  impuesto excluido equivalente; el POS vuelve a sumar el IVA y cobra el Precio
  final (7,14 + 16 % = 8,28).
- Los impuestos de otras compañías no se modifican. Si el producto no tiene
  impuesto de venta en la compañía y la línea tiene IVA 0 %, no se agrega
  impuesto.
- Se mantiene la reversión controlada con `product.custom.margin.log`: al pasar
  a borrador, cancelar o eliminar un borrador aplicado se restauran costo,
  precio de venta (sin IVA), ganancia e impuestos de venta de la compañía; si el
  producto cambió después, se bloquea con `UserError`.
- **Botón Aplicar costo y precio:** se mantiene. Los campos de la línea son
  editables y guardan el cálculo, pero no actualizan el maestro de producto
  hasta pulsar el botón, confirmar la orden o validar la factura. El botón
  permite aplicar y revisar el producto antes de confirmar/validar y reaplicar
  tras cambiar tasas; la aplicación automática al confirmar/validar sigue
  activa.

### 18.4 Pruebas realizadas

- Base temporal aislada `odoo_margin_test` desde `odoo_atlas`: upgrade de
  `product_custom_margin` a `19.0.4.0.0` y
  `--test-tags /product_custom_margin`: **60 pruebas, 0 fallos, 0 errores**
  (`24` de margen de producto y `36` de compras/facturas).
- Cubre: cálculo por línea con IVA 16 % (5 → venta 7,14, IVA 1,14, final 8,28),
  ganancia distinta por producto, edición de cada campo por ORM y Form,
  edición de precio final con ajuste de ganancia, cambio de tasas en cabecera,
  orden y atributos `optional` de columnas en vistas compiladas, herencia
  orden → factura, IVA de compra incluido, conversión de impuesto incluido
  previo a excluido, validaciones, reversión controlada y regresión del margen
  de producto.
- Ruff check y Ruff format check: OK. XML, CSV y compileall: OK.
- CI de GitHub se ejecuta al publicar este cambio.

### 18.5 Archivos modificados

- `models/margin_mixin.py`: mixin de cabecera (sin `margin_percent`) y nuevo
  mixin de línea con campos, cálculos, guard de onchange y validaciones.
- `models/purchase_order_line.py`, `models/account_move_line.py`: heredan el
  mixin de línea, onchange, create/write, herencia a factura y precio final Bs.
- `models/purchase_order.py`, `models/account_move.py`: entradas por línea,
  cambio de tasas por onchange/ORM y ajuste de mensajes.
- `models/product_product.py`: reemplazo por impuesto excluido a la tasa de la
  línea y aplicación de precio de venta sin IVA.
- `views/purchase_views.xml`, `views/account_move_views.xml`: nuevos campos,
  orden, atributos opcionales y textos.
- `tests/test_purchase_margin.py`: suite reescrita para el cálculo por línea.
- `__manifest__.py`: versión `19.0.4.0.0` y descripción.
- `README.md` del addon, `README.md` raíz, `CAMBIOS.md`.

---

## 19. Orden de columnas y descuento solo sobre el costo unitario (2026-12-21)

Ajuste solicitado sobre la línea de compra/factura:

- Orden visible de columnas: **Producto, Cantidad, Costo unitario (USD),
  % de ganancia, Precio de venta, % de descuento, IVA (%), IVA (USD), Precio
  final**.
- El **% de descuento** de compras solo debe afectar el **Costo unitario**, no el
  **Precio de venta**.

### 19.1 Cambios funcionales (versión `19.0.5.0.0`)

- **Orden de columnas**:
  - En `purchase.order` (lista embebida de `order_line`) se insertan Costo
    unitario, % de ganancia y Precio de venta después de la cantidad/UdM; el
    campo `discount` de Odoo queda visible con etiqueta `% de descuento` entre
    Precio de venta e IVA; después de `discount` se insertan IVA (%), IVA (USD),
    Precio final y Precio final (Bs) opcional oculto.
  - En `account.move` (`invoice_line_ids`) se aplica el mismo orden visible.
  - `price_unit`, `tax_ids` y `price_subtotal` siguen con `optional="hide"`
    (ocultos por defecto y disponibles en el filtro de columnas opcionales).
  - La lista independiente `purchase_order_line_tree` también muestra
    Costo unitario, % de ganancia, Precio de venta, % de descuento, IVA (%),
    IVA (USD), Precio final y Precio final (Bs).
- **Descuento solo al costo unitario**:
  - Nuevo onchange específico de `discount` en `purchase.order.line` y
    `account.move.line`: actualiza `margin_unit_cost_usd` con
    `precio_unitario × (1 − descuento / 100)` y luego ejecuta
    `_margin_recalc_from_sale()`; el Precio de venta, IVA y Precio final se
    conservan y el % de ganancia se ajusta automáticamente.
  - Si el descuento llega como efecto del onchange de producto/precio, se
    recalcula el precio desde la ganancia (no se conserva un precio previo).
  - Por ORM (`write({'discount': ...})`), `_margin_after_write` detecta
    `discount_only` y aplica el mismo criterio: recalcula costo y conserva el
    precio de venta, ajustando la ganancia.
  - Si se crea la línea con descuento antes de fijar precio de venta, el costo
    sugerido nace con el descuento y el precio de venta se calcula con la
    ganancia indicada.
  - Si se edita el **Precio de venta** o el **Precio final**, la ganancia se
    sigue recalculando como antes.
- **Ejemplo validado**: costo 5,00 USD, precio de venta 7,14 USD, IVA 16 %,
  ganancia 30 %; al aplicar 10 % de descuento: costo 4,50 USD, precio de venta
  7,14 USD, IVA 1,14 USD, precio final 8,28 USD, ganancia 36,97 %. Con 20 % de
  descuento: costo 4,00 USD, precio de venta 7,14 USD, ganancia 43,98 %.

### 19.2 Pruebas realizadas

- Base temporal aislada `odoo_margin_test` desde `odoo_atlas`: upgrade a
  `19.0.5.0.0` y `--test-tags /product_custom_margin`: **63 pruebas, 0 fallos,
  0 errores** (`24` de margen de producto + `39` de compras/facturas).
- Nuevas pruebas: descuento por ORM en orden (10 %, 20 %, 0 %), descuento en
  formulario de orden, descuento en factura con actualización de producto,
  orden visible de columnas y atributos `optional` en vistas compiladas de
  compras y facturas (incluyendo `discount` visible entre Precio de venta e
  IVA).
- Ruff check, Ruff format check, XML y compileall: OK.
- CI de GitHub se ejecuta al publicar este cambio.

### 19.3 Archivos modificados

- `models/margin_mixin.py`: recálculo `discount_only` en `_margin_after_write` y
  `_margin_recalc_after_write`.
- `models/purchase_order_line.py` y `models/account_move_line.py`: onchange
  separado de `discount`.
- `views/purchase_views.xml` y `views/account_move_views.xml`: reordenamiento de
  columnas, `% de descuento` visible y columnas IVA/precio final después de
  descuento.
- `__manifest__.py`: versión `19.0.5.0.0` y descripción.
- `tests/test_purchase_margin.py`: pruebas de descuento y de orden de columnas.
- `README.md` del addon, `README.md` raíz y `CAMBIOS.md`.

---

## 20. Mover la columna de descuento al final de la línea (2026-12-21)

Ajuste solicitado: cambiar únicamente la posición de la columna **% de
descuento** para que quede al final.

### 20.1 Cambio realizado (versión `19.0.5.0.1`)

- Orden visible final de columnas en la línea de compra y factura de proveedor:

  ```text
  Producto, Cantidad, Costo unitario (USD), % de ganancia, Precio de venta,
  IVA (%), IVA (USD), Precio final, % de descuento
  ```

- En `purchase_views.xml` y `account_move_views.xml`, las columnas propias de
  IVA y precio final se insertan junto con costo, ganancia y precio de venta
  después de la cantidad/UdM; el campo `discount` original de Odoo queda
  después de Precio final (y de Precio final Bs, que es opcional oculto).
- En `purchase_order_line_tree` el campo `discount` se movió al final del bloque
  de columnas propias.
- No se modificó ninguna fórmula ni comportamiento: el descuento sigue
  afectando solo el Costo unitario y manteniendo el Precio de venta.
- `price_unit`, `tax_ids` y `price_subtotal` siguen ocultos por defecto y
  disponibles en el filtro de columnas opcionales.

### 20.2 Pruebas realizadas

- Base temporal aislada `odoo_margin_test` desde `odoo_atlas`: upgrade a
  `19.0.5.0.1` y `--test-tags /product_custom_margin`: **63 pruebas, 0 fallos,
  0 errores**.
- Las pruebas de vistas compiladas validan el orden visible con `discount` al
  final en `purchase.order` y `account.move`.
- Ruff check, Ruff format check, XML y compileall: OK.
- CI de GitHub se ejecuta al publicar este cambio.

### 20.3 Archivos modificados

- `views/purchase_views.xml`, `views/account_move_views.xml`.
- `tests/test_purchase_margin.py`.
- `__manifest__.py`: versión `19.0.5.0.1` y descripción.
- `README.md` del addon, `README.md` raíz y `CAMBIOS.md`.

---

## 21. Descuento global de compra (2026-12-21)

Réplica para compras de la funcionalidad de `ant_invoice_discount` (descuento
global de factura), integrada con `product_custom_margin`.

### 21.1 Cambios funcionales (versión `19.0.6.0.0`)

- **Cabecera de orden de compra y factura de proveedor**:
  - Campos `margin_global_discount_type` (Porcentaje / Monto fijo),
    `margin_global_discount_value`, monto calculado
    `margin_global_discount_amount`, motivo opcional, tipo/valor aplicado y
    indicador `margin_global_discount_is_pending`.
  - Bloque **Descuento global de compra** en la zona de totales con botones
    **Aplicar descuento global** y **Quitar descuento**. Editable solo en orden
    en borrador/enviada o factura de proveedor en borrador.
  - La confirmación de la orden y la validación de la factura se bloquean si hay
    un descuento global pendiente de aplicar o quitar.
- **Cálculo y aplicación**:
  - Porcentaje (0 a menos de 100 %) o monto fijo antes de IVA en moneda del
    documento (mayor a cero y menor a la base neta). El monto fijo se reparte
    proporcional al neto de cada línea con residuo determinista.
  - Se materializa en el campo `discount` de cada línea de producto combinado
    de forma multiplicativa: 10 % de línea + 10 % global = 19 %.
  - Se guarda el descuento original de cada línea
    (`margin_global_discount_original`) y el porcentaje global aplicado
    (`margin_global_discount_applied_percent`): reaplicar es idempotente,
    cambiar el global recalcula desde el original y **Quitar descuento** restaura
    el descuento original.
  - Baja base, IVA de compra y total; reduce el Costo unitario, conserva el
    Precio de venta y recalcula la ganancia. La valoración de inventario y los
    reportes de Odoo quedan alineados porque el descuento vive en las líneas.
  - Si Odoo reescribe el descuento de línea (producto/cantidad/proveedor) o el
    usuario lo cambia con el global activo, se toma como nuevo descuento original
    y se vuelve a combinar.
  - Al confirmar la orden no se guarda el descuento combinado en
    `product.supplierinfo`: se conserva el descuento original.
  - La factura creada desde la orden hereda el descuento global ya aplicado y no
    lo aplica dos veces; en borrador puede cambiarse o quitarse.
- **Auditoría y vistas**:
  - `product.custom.margin.log` guarda además usuario que aplica/revierte, tipo,
    valor y monto del descuento global, tasas Binance/BCV y motivo.
  - Columna final renombrada a `% desc. línea`; sin columna extra por línea.
  - Plantillas PDF de orden de compra y factura de proveedor muestran la fila
    informativa **Descuento global**.
  - Parámetro opcional `product_custom_margin.max_global_discount_percent` para
    limitar el porcentaje global a usuarios que no sean gerentes de compras ni
    contabilidad.
- **Compatibilidad**: no se modificaron `currency_rate_bcv`,
  `pos_bcv_multi_currency` ni `pos_ve_fiscal` para esta función; el descuento de
  compras no afecta POS ni fiscalidad.

### 21.2 Pruebas realizadas

- Base temporal aislada `odoo_margin_test` desde `odoo_atlas`: upgrade a
  `19.0.6.0.0` y `--test-tags /product_custom_margin`: **74 pruebas, 0 fallos,
  0 errores** (`24` de margen de producto + `50` de compras/facturas).
- Nuevas pruebas: porcentaje global en orden (costo, precio de venta, ganancia,
  IVA, subtotales); combinación multiplicativa, idempotencia, cambio de valor y
  restauración; monto fijo con reparto y redondeo; formulario de compra,
  bloqueo al confirmar, aplicación y descuento original en `supplierinfo`; IVA
  de compra reducido en factura; validación con pendiente y auditoría del log;
  herencia orden → factura sin doble aplicación; reaplicación tras reescribir el
  descuento de línea; validaciones y estados; límite por parámetro para usuarios
  no gerentes; campos/botones en vistas y plantillas PDF.
- Ruff check y Ruff format check: OK. XML, CSV y compileall: OK.
- CI de GitHub se ejecuta al publicar este cambio.

### 21.3 Archivos modificados

- `models/margin_mixin.py`: campos, validaciones, reparto, aplicación/quitado,
  límite opcional, pendiente y campos por línea de descuento global.
- `models/purchase_order.py`: líneas elegibles, bloqueo, herencia a factura y
  `supplierinfo` con descuento original.
- `models/purchase_order_line.py`: copia a factura y reaplicación del global.
- `models/account_move.py`: líneas elegibles, bloqueo al validar, auditoría en
  el log y cálculo de pendiente/monto.
- `models/account_move_line.py`: elegibilidad, copia y reaplicación.
- `models/product_custom_margin_log.py`: campos de auditoría del descuento.
- `views/purchase_views.xml`, `views/account_move_views.xml`,
  `views/report_templates.xml`.
- `tests/test_purchase_margin.py`, `__manifest__.py` (versión `19.0.6.0.0`).
- `README.md` del addon, `README.md` raíz y `CAMBIOS.md`.

---

## 22. Sincronización de addons VEF/EUR al repositorio (2026-12-21)

- `currency_rate_bcv` actualizado a `19.0.1.1.0` (VEF/USD y EUR) desde la copia
  operativa de `C:\odoo\addons`, con pruebas de EUR/VEF.
- `pos_bcv_multi_currency` sincronizado con la nomenclatura **VEF** (`base.VEF`,
  `isVef()`, pruebas VEF) que exige `pos_ve_fiscal`.
- `pos_ve_fiscal` (`19.0.1.0.1`) incorporado al repositorio como código fuente
  (modelos, servicios, vistas, JS, connector y fuentes C#). Se excluyeron el
  ejecutable `PosVeFiscalBridge.exe`, `connector/config.json` con token y las
  cachés `__pycache__`.
- `pyproject.toml`: se agregó una excepción de lint para el código heredado de
  `pos_ve_fiscal` (docstrings/complejidad/estilos) sin alterar su lógica; el
  resto del repositorio mantiene las reglas de Ruff.
- Ruff check y format check sobre los addons sincronizados: OK.
- No se modificó la copia operativa `C:\odoo\addons` ni las bases de datos.

---

## 23. Ajuste visual del bloque de descuento global (2026-12-21)

Corrección de interfaz solicitada: el bloque **Descuento global de compra**
quedaba comprimido en la columna derecha junto al monto total y las etiquetas se
partían en varias líneas.

### 23.1 Cambio realizado (versión `19.0.6.0.1`)

- En la orden de compra, el bloque se movió al lado izquierdo del pie de
  totales, dentro de la columna de términos y condiciones y enfrente del monto
  total.
- En la factura de proveedor, el bloque se movió al lado izquierdo del bloque de
  totales de la pestaña de líneas, antes de las condiciones.
- Se mantienen todos los campos, botones, validaciones y comportamientos; solo
  cambia la ubicación en las vistas.

### 23.2 Pruebas realizadas

- Base temporal aislada `odoo_margin_test`: upgrade a `19.0.6.0.1` y
  `--test-tags /product_custom_margin`: **74 pruebas, 0 fallos, 0 errores**.
- Las pruebas de vistas compiladas siguen encontrando los campos y botones del
  descuento global en `purchase.order` y `account.move`.
- Ruff check, Ruff format check, XML y compileall: OK.
- CI de GitHub se ejecuta al publicar este cambio.

### 23.3 Archivos modificados

- `views/purchase_views.xml`, `views/account_move_views.xml`.
- `__manifest__.py`: versión `19.0.6.0.1`.
- `README.md` del addon, `README.md` raíz y `CAMBIOS.md`.

---

## 24. Addon Atlas Formatos: editor de formatos documentales (2026-12-25)

Se incorporan dos addons nuevos para Odoo 19 Community:

- `atlas_report_studio` (`19.0.1.0.0`): editor visual y seguro de formatos
  documentales.
- `atlas_report_studio_pos` (`19.0.1.0.0`): perfil de ticket POS no fiscal y
  entrega del layout al Punto de Venta.

El alcance acordado con el negocio fue: addon separado de `atlas_odoo_studio`,
solicitud de cotización de venta tratada como **Presupuesto**, POS limitado al
ticket no fiscal y vista previa/PDF sin tocar el formato fiscal TFHKA, y primera
entrega con el MVP certificado (POS, facturas, notas, presupuesto, OC y RFQ).

### 24.1 Funcionalidad

- Editor OWL en **Atlas Formatos → Editor de formatos** con catálogo de
  formatos por compañía, creación de borradores, vista previa HTML real con un
  documento seleccionado, descarga PDF de la vista de trabajo, historial de
  versiones y publicación.
- Perfiles certificados:
  - `account.invoice`: factura de cliente, factura de proveedor, nota de
    crédito de cliente y nota de crédito de proveedor; acciones con pagos y sin
    pagos.
  - `sale.order`: presupuesto, orden de venta y factura proforma.
  - `purchase.order`: solicitud de cotización (RFQ) y orden de compra.
  - `purchase.quotation`: RFQ corto sin precios.
  - `pos.receipt` (en `atlas_report_studio_pos`): ticket POS no fiscal.
- Secciones configurables: cabecera, partes, metadatos, líneas (SKU,
  descuento, impuestos), totales, pagos, notas, términos, firma y texto
  adicional. Orden, visibilidad y etiquetas son editables.
- Estilo validado: color de acento, texto, secundario, bordes, tipografía,
  tamaño y tablas compactas.
- Resolución en producción sin modificar acciones ni vistas del núcleo: se
  intercepta el render QWeb y se usa la vista publicada de la compañía, perfil
  y variante; si no hay formato, está archivado o el lote mezcla variantes, se
  usa el reporte original.
- Editar un formato publicado no cambia producción: el borrador de trabajo se
  guarda aparte y la versión publicada sigue activa hasta volver a publicar.
- Cada publicación crea una versión inmutable con spec, plantilla compilada,
  hash, autor, nota y resultado del render de prueba. Cargar una versión
  histórica reemplaza el borrador; publicarla crea una versión nueva.
- Catálogo de reportes documentales instalados: los certificados se marcan como
  editables y los no certificados quedan listados para la fase de temas.
- Perfil POS: cabecera, subtítulo, pie, sello de Odoo y color de acento sobre
  el recibo OWL de Odoo 19. El POS recibe el layout publicado por RPC y lo
  conserva en `localStorage` para uso offline. No se reemplaza el cuerpo del
  recibo ni se toca la emisión fiscal TFHKA.
- Compatibilidad conservada:
  - `product_custom_margin`: los formatos de OC y factura de proveedor incluyen
    la fila de descuento global cuando el módulo está instalado.
  - `pos_bcv_multi_currency` y `pos_ve_fiscal`: la extensión POS agrega nodos
    sin eliminar los que heredan esos addons.

### 24.2 Seguridad y arquitectura

- Un usuario sin el grupo **Atlas Formatos / Diseñador** no accede al editor ni
  a los formatos; ACL y reglas de registro por compañía para formatos,
  versiones y auditoría.
- Compilador propio: la especificación JSON se valida contra el contrato del
  perfil y se compila a XML QWeb con fragmentos certificados. El usuario no
  escribe QWeb, Python, JavaScript, HTML ni CSS libre.
- Colores hexadecimales, tipografías en lista blanca, tamaños y longitudes
  acotados; todos los textos se escapan. El XML se valida con `lxml` y se
  rechazan `t-raw`, `t-js` y `t-call-assets`.
- Campos generados y estructurales protegidos contra escritura directa.
- Auditoría inmutable de creación, edición, publicación, archivo, reactivación,
  carga de versión, duplicado y borrado.
- Guardado optimista por hash de trabajo: si otro usuario modificó el formato,
  el guardado obsoleto se rechaza.
- Publicación transaccional con savepoint: si el render de prueba falla no se
  crea versión ni se altera la vista publicada.
- Vistas y acciones técnicas generadas con XML ID del módulo, sin binding a
  menús ni acciones de ventana; se limpian al eliminar el formato.

### 24.3 Pruebas realizadas

- Base temporal aislada `odoo_report_test` con Odoo `19.0-20261023`,
  `account`, `sale_management`, `purchase_stock`, `point_of_sale`,
  `product_custom_margin`, `atlas_report_studio` y `atlas_report_studio_pos`:
  `--test-tags=/atlas_report_studio,/atlas_report_studio_pos,-atlas_report_ui`:
  **49 pruebas, 0 fallos, 0 errores** (42 del addon principal y 7 del puente
  POS).
- Cobertura: compilador y límites, seguridad y multi-compañía, ciclo de vida
  (publicar, versionar, rollback, archivar, prioridad, duplicar, borrar),
  render real de todas las variantes, secciones y estilos, regresión de
  descuento global de `product_custom_margin` y perfil POS.
- Prueba de humo UI `TestAtlasReportUI` en navegador real (etiqueta
  `atlas_report_ui`, excluida del CI estándar): **1 prueba, 0 fallos**; abre el
  editor, verifica la vista previa y publica desde la interfaz.
- Ruff `0.17.2`: check y format check OK. `node --check` de los tres archivos
  JavaScript, parseo de todos los XML y `compileall` OK.
- CI de GitHub actualizado para instalar los dos addons nuevos y ejecutar sus
  pruebas junto con los addons existentes.

### 24.4 Archivos incorporados y modificados

- `addons/atlas_report_studio/`: modelos, servicios de perfiles y compilador,
  seguridad, vistas, acciones, menús, editor OWL, pruebas, README y licencia.
- `addons/atlas_report_studio_pos/`: configuración POS, perfil del ticket,
  plantilla de vista previa, parches OWL, pruebas, README y licencia.
- `.github/workflows/ci.yml`: instalación de `sale_management`,
  `purchase_stock`, `atlas_report_studio`, `atlas_report_studio_pos` y nuevos
  test tags, excluyendo `atlas_report_ui`.
- `README.md` raíz: fichas de los dos addons nuevos.
- `CAMBIOS.md`: esta sección.

### 24.5 Pendientes y fase 5

1. Implementar el modo tema por herencia QWeb para los reportes no certificados
   del catálogo (remisiones, recepción, inventario, pagos, estados de cuenta,
   producción, etiquetas, etc.).
2. Evaluar un renderer OWL propio para rediseño completo del ticket POS,
   coordinado con `pos_bcv_multi_currency`, `pos_ve_fiscal` y los demás addons
   que heredan `point_of_sale.OrderReceipt`.
3. Certificar variantes legales por localización (por ejemplo, documentos
   fiscales venezolanos) con pruebas de regresión específicas.
4. Añadir más perfiles certificados según prioridad del negocio.

---

## 25. Atlas Formatos Fase 5: modo tema visual para reportes no certificados (2026-12-25)

Se amplía `atlas_report_studio` a la versión `19.0.1.1.0` con el **modo tema
visual** para los reportes documentales no certificados del catálogo. La
plantilla QWeb original no se reemplaza: se renderiza intacta y el CSS validado
del tema se inyecta en el HTML final antes de generar el PDF.

### 25.1 Funcionalidad

- Nuevo perfil `theme.generic` (**Tema visual para reportes**). Su variante es el
  `report_name` del reporte original; el modelo se obtiene de la acción de
  reporte instalada.
- El catálogo del editor ahora calcula `theme_available` por reporte:
  - certificados: muestran su perfil y no ofrecen tema;
  - no certificados elegibles: muestran **Crear tema** y también se pueden crear
    desde **Nuevo → Tema visual para reportes**;
  - etiquetas, códigos de barras, badges, reportes de hash/integridad,
    previsualizaciones técnicas y el reporte de factura original de proveedor
    quedan como **No disponible**.
- Opciones del tema:
  - colorear títulos y enlaces con el color de acento;
  - aplicar color de acento a cabeceras de tablas;
  - destacar la fila de totales;
  - títulos en mayúsculas;
  - tablas compactas, tipografía, tamaño de letra y colores de texto,
    secundario y bordes.
- El CSS del tema se inyecta antes de `</head>` en el HTML de los renders HTML y
  PDF. El reporte original conserva sus herencias, xpath, textos, importes,
  campos legales y textos de otros addons.
- Ciclo de vida completo reutilizado: vista previa con documento real, PDF de
  la vista de trabajo, guardado con bloqueo optimista, publicación con render
  de prueba, versiones inmutables, rollback mediante carga de versión,
  prioridad, archivo, reactivación, duplicado y borrado con limpieza.
- Las acciones técnicas del tema apuntan al `report_name` original con su
  formato de papel, nombre de impresión y modelo; no se enlazan a menús ni
  acciones de ventana.
- La vista previa y el PDF de la vista de trabajo inyectan el CSS del borrador
  de trabajo sin afectar la versión publicada.

### 25.2 Seguridad y arquitectura

- El CSS del tema se genera solo con colores hexadecimales validados,
  tipografías de lista blanca, tamaños acotados y opciones booleanas; no se
  inserta texto, HTML, QWeb ni CSS libre del usuario.
- No se permite crear un tema sobre un reporte con perfil certificado ni sobre
  reportes excluidos por etiqueta, código, badge, hash o previsualización.
- El despachador distingue acciones generadas por Atlas para evitar recursión y
  solo inyecta CSS cuando el contexto o la acción técnica corresponden a un tema
  publicado o a la vista previa de un tema.
- Los temas respetan compañía, prioridad, estado publicado y reglas de registro
  igual que los formatos certificados.

### 25.3 Pruebas realizadas

- Base temporal aislada `odoo_report_test` con Odoo `19.0-20261023`,
  `account`, `sale_management`, `purchase_stock`, `point_of_sale`,
  `product_custom_margin`, `atlas_report_studio` y `atlas_report_studio_pos`:
  `--test-tags=/atlas_report_studio,/atlas_report_studio_pos,-atlas_report_ui`:
  **57 pruebas, 0 fallos, 0 errores** (50 del addon principal y 7 del puente
  POS).
- Nuevas pruebas del modo tema: metadatos y catálogo, elegibilidad y rechazo de
  reportes certificados/etiquetas, compilador CSS seguro y opciones, creación,
  vista previa, publicación e inyección en HTML, borrador frente a producción,
  prioridad y fallback, publicación sin documentos, duplicado, versiones y
  limpieza de acciones técnicas.
- Pruebas de humo UI con Edge headless (etiqueta `atlas_report_ui`, excluida
  del CI estándar): **2 pruebas, 0 fallos**; la primera publica un presupuesto
  desde el editor y la segunda crea un tema desde el catálogo.
- Ruff check, Ruff format check, `node --check`, parseo XML y `compileall`: OK.
- CI de GitHub actualizado por herencia del workflow existente: las pruebas
  nuevas del addon se ejecutan con `/atlas_report_studio`.

### 25.4 Archivos modificados

- `addons/atlas_report_studio/__manifest__.py`: versión `19.0.1.1.0`.
- `addons/atlas_report_studio/services/profiles.py`: perfil `theme.generic`,
  elegibilidad de temas y etiquetas de variante.
- `addons/atlas_report_studio/services/compiler.py`: compilación de CSS de tema.
- `addons/atlas_report_studio/models/atlas_report_template.py`: validación,
  acciones técnicas de tema, resolución, bootstrap y payload del editor.
- `addons/atlas_report_studio/models/ir_actions_report.py`: despacho de temas e
  inyección de CSS en HTML/PDF y vistas previas.
- `addons/atlas_report_studio/static/src/editor/`: creación de temas desde
  catálogo y formulario nuevo, ayuda contextual y estados del catálogo.
- `addons/atlas_report_studio/tests/test_themes.py`, `test_ui.py`: nuevas
  pruebas de tema y UI.
- `addons/atlas_report_studio/README.md`, `README.md` raíz y `CAMBIOS.md`.

### 25.5 Pendientes

1. Evaluar perfiles certificados adicionales para documentos que requieran
   rediseño estructural (no solo tema): entrega/remisión, recepción, recibo de
   pago, etc.
2. Evaluar un renderer OWL propio para rediseño completo del ticket POS,
   coordinado con `pos_bcv_multi_currency`, `pos_ve_fiscal` y los demás addons
   que heredan `point_of_sale.OrderReceipt`.
3. Certificar variantes legales por localización con pruebas de regresión
   específicas.
4. El modo tema no reordena secciones ni cambia textos del reporte original;
   para eso se requiere un perfil certificado.

---

## 26. Atlas Formatos: perfiles certificados de inventario y recibos de pago (2026-12-25)

Se amplía `atlas_report_studio` a la versión `19.0.1.2.0` con tres perfiles
certificados nuevos para documentos de inventario y tesorería que antes solo
admitían modo tema.

### 26.1 Funcionalidad

- **`stock.delivery` — Remisiones y recepciones (Inventario):**
  - variantes `delivery` (**Remisión / nota de entrega**, picking de salida) y
    `receipt` (**Comprobante de recepción**, picking de entrada);
  - secciones: cabecera, cliente/proveedor, datos del traslado, detalle de
    productos, cantidades pendientes y firmas;
  - en pickings no validados muestra producto, cantidad solicitada y entregada;
  - en pickings validados muestra las líneas entregadas con lote/serie
    (opcional) y cantidad;
  - tabla de backorders pendientes y bloque de firmas recibido/despachado;
  - opciones: código de producto, lote/serie y código en backorders.
- **`stock.picking` — Operaciones de picking (Inventario):**
  - variante `operations` sobre `stock.report_picking`;
  - cabecera, contacto/almacén, datos de la operación (origen, fecha, operador,
    estado), movimientos con producto, demanda, hecho y ubicaciones
    desde/hasta, e instrucciones de la operación;
  - opciones: código de producto, columna Demanda y columnas Desde/Hasta.
- **`account.payment` — Recibos de pago (Contabilidad):**
  - variantes `inbound` (**Recibo de pago / cobro**) y `outbound`
    (**Comprobante de pago / egreso**) según `payment_type`;
  - cabecera, cliente/proveedor, datos del pago (fecha, método, diario,
    concepto), importe destacado en su moneda y tabla de facturas/bills
    conciliadas con total y saldo pendiente;
  - el nombre del documento usa `o.name or o.display_name` para borradores y
    el estado cancelado reconoce `cancel` y `canceled`.
- Los tres perfiles reutilizan el motor existente: compilador seguro, vista
  previa con documento real, PDF de trabajo, publicación transaccional con
  render de prueba, versiones inmutables, rollback, prioridad, archivo,
  duplicado, auditoría y aislamiento por compañía.
- El catálogo los muestra como certificados y deja de ofrecer modo tema para
  ellos.
- Se ampliaron las exclusiones del modo tema: además de etiquetas, códigos,
  badges, hash y previsualizaciones, quedan fuera paquetes (`package`),
  documentación técnica (`overview`, `reference`).
- El wrapper de plantillas certificadas ahora tolera modelos sin
  `fiscal_position_id` (picking, pago) y contactos opcionales sin `partner_id`.

### 26.2 Pruebas realizadas

- Base temporal aislada `odoo_report_test` con Odoo `19.0-20261023`,
  `account`, `sale_management`, `purchase_stock`, `point_of_sale`,
  `product_custom_margin`, `atlas_report_studio` y `atlas_report_studio_pos`:
  `--test-tags=/atlas_report_studio,/atlas_report_studio_pos,-atlas_report_ui`:
  **63 pruebas, 0 fallos, 0 errores** (56 del addon principal y 7 del puente
  POS).
- Nuevas pruebas: remisión y recepción por tipo de operación, entrega validada
  con lote/serie, opciones de columnas y texto adicional, picking operations con
  y sin ubicaciones/demanda, recibos de cobro y egreso, y catálogo certificado
  sin opción de tema.
- Pruebas del modo tema actualizadas para usar un reporte no certificado
  (`sale.report_saleorder_raw`) tras certificar `account.report_payment_receipt`.
- Pruebas de humo UI con Edge headless (etiqueta `atlas_report_ui`, excluida
  del CI estándar): **2 pruebas, 0 fallos**; publicación de presupuesto y
  creación de tema desde catálogo con verificación de CSS inyectado.
- Ruff check, Ruff format check, `node --check`, parseo XML y `compileall`: OK.
- CI de GitHub: workflow existente ejecuta las pruebas nuevas con
  `/atlas_report_studio`; resultado de la ejecución publicado en `main`.

### 26.3 Archivos modificados

- `addons/atlas_report_studio/__manifest__.py`: versión `19.0.1.2.0`.
- `addons/atlas_report_studio/services/profiles.py`: perfiles
  `StockDeliveryProfile`, `StockPickingProfile`, `AccountPaymentProfile`,
  exclusiones de tema y cabecera común.
- `addons/atlas_report_studio/services/compiler.py`: wrapper compatible con
  modelos sin `fiscal_position_id`/partner opcional y estilos de importe
  destacado.
- `addons/atlas_report_studio/tests/common.py`: helpers de almacén, picking y
  producto almacenable.
- `addons/atlas_report_studio/tests/test_operation_profiles.py`: pruebas nuevas.
- `addons/atlas_report_studio/tests/test_themes.py`, `test_ui.py`: fixtures y
  aserciones actualizadas.
- `addons/atlas_report_studio/README.md`, `README.md` raíz y `CAMBIOS.md`.

### 26.4 Pendientes

1. Evaluar perfiles certificados adicionales de mayor uso: estado de cuenta
   bancario, reporte de recepción, requisición de compra, orden de producción,
   reparación, gastos o partes de horas, según los módulos instalados en
   producción.
2. Evaluar un renderer OWL propio para rediseño completo del ticket POS,
   coordinado con `pos_bcv_multi_currency`, `pos_ve_fiscal` y los demás addons
   que heredan `point_of_sale.OrderReceipt`.
3. Certificar variantes legales por localización con pruebas de regresión
   específicas.
4. La remisión certificada y las operaciones de picking no replican las
   agrupaciones avanzadas de paquetes del reporte original de Odoo.

---

## 27. Atlas Formatos: estados de cuenta y comprobantes de devolución (2026-12-25)

Se amplía `atlas_report_studio` a la versión `19.0.1.3.0` con dos perfiles
certificados adicionales para documentos de contabilidad e inventario.

### 27.1 Funcionalidad

- **`account.statement` — Estados de cuenta (Contabilidad):**
  - variantes `bank` (**Estado de cuenta bancario**) y `cash` (**Estado de
    cuenta de caja**) según `journal_id.type`;
  - cabecera, datos del diario (diario, cuenta bancaria, código y fecha),
    resumen de saldo inicial/final con fechas de primer/último movimiento y
    tabla de movimientos con fecha, referencia, contraparte, banco relacionado,
    cuenta e importe;
  - los importes negativos se muestran en rojo (`text-danger`) y se conserva la
    cuenta y referencia de cada línea;
  - opciones de secciones y texto adicional.
- **`stock.return` — Comprobantes de devolución (Inventario):**
  - variante `return` sobre `stock.report_return_document`;
  - cabecera, dirección de devolución (proveedor para entradas o almacén para
    salidas), datos del documento (documento, origen, fecha, operador), código
    de barras del picking e instrucciones editables para incluir en el paquete;
  - el texto de instrucciones se puede personalizar por formato (hasta 600
    caracteres) o desactivar junto con el código de barras.
- Ambos perfiles usan el mismo motor seguro y el ciclo completo: vista previa
  con documento real, PDF de trabajo, publicación transaccional con render de
  prueba, versiones inmutables, rollback, prioridad, archivo, duplicado,
  auditoría y aislamiento por compañía.
- El catálogo los muestra como certificados; el estado de cuenta no aparece en
  el catálogo porque su acción original no está enlazada a un modelo, pero sí
  está disponible en el selector de perfiles del editor.
- Ajustes del wrapper común:
  - el idioma del documento ya no exige `partner_id` en todos los modelos
    (estados de cuenta no lo tienen);
  - la cabecera común solo evalúa `state` si el modelo tiene ese campo;
  - los estilos del documento incluyen el resumen de estado de cuenta y el
    bloque de código de barras.
- Estilos y plantillas seguros: el perfil de devolución usa una expresión de
  contacto válida de Odoo con `t-field` y el texto de instrucciones se escapa.

### 27.2 Pruebas realizadas

- Base temporal aislada `odoo_report_test` con Odoo `19.0-20261023`,
  `account`, `sale_management`, `purchase_stock`, `point_of_sale`,
  `product_custom_margin`, `atlas_report_studio` y `atlas_report_studio_pos`:
  `--test-tags=/atlas_report_studio,/atlas_report_studio_pos,-atlas_report_ui`:
  **65 pruebas, 0 fallos, 0 errores** (58 del addon principal y 7 del puente
  POS).
- Nuevas pruebas: compilación por defecto de todos los perfiles nuevos,
  creación/publicación/render de estado de cuenta bancario con saldos y
  movimientos positivos/negativos, comprobante de devolución con dirección,
  código de barras e instrucciones por defecto y personalizadas, y catálogo
  certificado sin opción de tema.
- Pruebas de humo UI con Edge headless (etiqueta `atlas_report_ui`, excluida
  del CI estándar): **2 pruebas, 0 fallos**.
- Ruff check, Ruff format check, `node --check`, parseo XML y `compileall`: OK.
- CI de GitHub: workflow existente ejecuta las pruebas nuevas con
  `/atlas_report_studio`.

### 27.3 Archivos modificados

- `addons/atlas_report_studio/__manifest__.py`: versión `19.0.1.3.0`.
- `addons/atlas_report_studio/services/profiles.py`: perfiles
  `AccountStatementProfile` y `StockReturnProfile`, cabecera tolerante a
  modelos sin `state`, textos y registro.
- `addons/atlas_report_studio/services/compiler.py`: idioma opcional sin
  `partner_id`, estilos de resumen de estado de cuenta y código de barras.
- `addons/atlas_report_studio/tests/test_operation_profiles.py`: casos de
  estado de cuenta y devolución.
- `addons/atlas_report_studio/tests/test_compiler.py`: variantes nuevas en la
  compilación por defecto.
- `addons/atlas_report_studio/README.md`, `README.md` raíz y `CAMBIOS.md`.

### 27.4 Pendientes

1. Evaluar perfiles certificados adicionales según los módulos instalados en
   producción: reporte de recepción, requisición de compra, orden de
   producción, reparación, gastos, partes de horas o detalle de ventas POS.
2. Evaluar un renderer OWL propio para rediseño completo del ticket POS,
   coordinado con `pos_bcv_multi_currency`, `pos_ve_fiscal` y los demás addons
   que heredan `point_of_sale.OrderReceipt`.
3. Certificar variantes legales por localización con pruebas de regresión
   específicas.
4. El estado de cuenta certificado usa el layout externo de compañía en lugar
   del layout interno del reporte original; si se requiere membrete interno,
   debe ajustarse el perfil.

---

## 28. Atlas Formatos: órdenes de fabricación (2026-12-25)

Se amplía `atlas_report_studio` a la versión `19.0.1.4.0` con el perfil
certificado de órdenes de fabricación para Odoo Fabricación (`mrp`), módulo
presente en la instalación principal de producción.

### 28.1 Funcionalidad

- **`mrp.production` — Órdenes de fabricación (Fabricación):**
  - variante `manufacturing` sobre `mrp.report_mrporder`;
  - secciones: cabecera, producto y cantidades, datos de la orden, código de
    barras, componentes y operaciones;
  - producto a fabricar y descripción de variantes, cantidad a producir y
    cantidad en proceso con su unidad de medida;
  - datos de origen, responsable, fecha límite y estado;
  - código de barras de la orden en formato de widget Odoo;
  - componentes desde `move_raw_ids` con producto, código de producto
    (opcional), cantidad por consumir y cantidad consumida cuando la orden está
    en proceso, por cerrar o terminada;
  - operaciones desde `workorder_ids` con operación, centro de trabajo, duración
    esperada y duración real;
  - secciones activables, etiquetas, estilos y texto adicional.
- El perfil reutiliza el motor seguro y el ciclo completo: vista previa con
  orden real, PDF de trabajo, publicación con render de prueba, versiones
  inmutables, rollback, prioridad, archivo, duplicado, auditoría y aislamiento
  por compañía.
- El catálogo lo muestra como certificado y deja de ofrecer modo tema para él.
- Ajustes de estilos: bloque de cantidad destacada (`atlas-qty`) para el
  resumen de producto/cantidad.
- Pruebas y CI:
  - CI instala `mrp` junto con los módulos existentes y ejecuta las pruebas del
    addon;
  - el usuario de pruebas recibe el grupo `mrp.group_mrp_manager` para crear
    órdenes y componentes;
  - las pruebas de MRP se omiten automáticamente si `mrp` no está instalado en
    una base concreta.

### 28.2 Pruebas realizadas

- Base temporal aislada `odoo_report_test` con Odoo `19.0-20261023`,
  `account`, `sale_management`, `purchase_stock`, `point_of_sale`, `mrp`,
  `product_custom_margin`, `atlas_report_studio` y `atlas_report_studio_pos`:
  `--test-tags=/atlas_report_studio,/atlas_report_studio_pos,-atlas_report_ui`:
  **66 pruebas, 0 fallos, 0 errores** (59 del addon principal y 7 del puente
  POS).
- Nueva prueba de orden de fabricación: creación de lista de materiales y orden
  confirmada, publicación, render con producto, componente, cantidades, código
  de barras y sección de componentes; segundo formato prioritario con código de
  barras desactivado, SKU oculto y texto adicional.
- Pruebas de humo UI con Edge headless (etiqueta `atlas_report_ui`, excluida
  del CI estándar): **2 pruebas, 0 fallos**.
- Ruff check, Ruff format check, `node --check`, parseo XML y `compileall`: OK.
- CI de GitHub: workflow actualizado con `mrp`; ejecución publicada en `main`.

### 28.3 Archivos modificados

- `addons/atlas_report_studio/__manifest__.py`: versión `19.0.1.4.0`.
- `addons/atlas_report_studio/services/profiles.py`: perfil
  `MrpProductionProfile` y registro.
- `addons/atlas_report_studio/services/compiler.py`: estilo `atlas-qty`.
- `addons/atlas_report_studio/tests/test_operation_profiles.py`: caso de orden
  de fabricación y catálogo.
- `addons/atlas_report_studio/tests/test_compiler.py`: variante MRP en
  compilación por defecto.
- `addons/atlas_report_studio/tests/common.py`: grupo de gerente MRP.
- `.github/workflows/ci.yml`: instalación de `mrp`.
- `addons/atlas_report_studio/README.md`, `README.md` raíz y `CAMBIOS.md`.

### 28.4 Pendientes

1. Evaluar perfiles certificados para otros documentos de módulos instalados
   en producción: operaciones de trabajo (Work Order), resumen MO, detalle de
   ventas POS, recepción, tareas/proyecto o partes de horas.
2. Evaluar un renderer OWL propio para rediseño completo del ticket POS,
   coordinado con `pos_bcv_multi_currency`, `pos_ve_fiscal` y los demás addons
   que heredan `point_of_sale.OrderReceipt`.
3. Certificar variantes legales por localización con pruebas de regresión
   específicas.
4. El perfil de orden de fabricación no incluye el desglose jerárquico de BoM
   Overview, etiquetas ZPL ni el reporte MO Overview.

---

## 29. Atlas Formatos: órdenes de trabajo (2026-12-25)

Se amplía `atlas_report_studio` a la versión `19.0.1.5.0` con el perfil
certificado de órdenes de trabajo de Fabricación (`mrp.workorder`).

### 29.1 Funcionalidad

- **`mrp.workorder` — Órdenes de trabajo (Fabricación):**
  - variante `workorder` sobre `mrp.report_mrp_workorder`;
  - secciones: cabecera, datos de la operación, producto y cantidad,
    duraciones, código de barras y componentes;
  - datos de la operación: orden de fabricación, centro de trabajo, responsable
    y estado;
  - producto, descripción de variantes de la orden de fabricación y cantidad a
    producir con su unidad de medida;
  - duraciones: duración esperada, duración real, inicio y fin;
  - código de barras de la orden de fabricación;
  - componentes desde `move_raw_ids` de la orden de trabajo o, si están vacíos,
    desde la orden de fabricación; muestra por consumir y consumido cuando la
    operación está en progreso o terminada, con SKU opcional;
  - secciones activables, etiquetas, estilos y texto adicional.
- El perfil usa el ciclo completo existente: vista previa con orden de trabajo
  real, PDF de trabajo, publicación con render de prueba, versiones inmutables,
  rollback, prioridad, archivo, duplicado, auditoría y aislamiento por compañía.
- El catálogo lo muestra como certificado y deja de ofrecer modo tema para
  `mrp.report_mrp_workorder`.
- Las pruebas de órdenes de trabajo se omiten automáticamente si `mrp` no está
  instalado.

### 29.2 Pruebas realizadas

- Base temporal aislada `odoo_report_test` con Odoo `19.0-20261023`,
  `account`, `sale_management`, `purchase_stock`, `mrp`, `point_of_sale`,
  `product_custom_margin`, `atlas_report_studio` y `atlas_report_studio_pos`:
  `--test-tags=/atlas_report_studio,/atlas_report_studio_pos,-atlas_report_ui`:
  **67 pruebas, 0 fallos, 0 errores** (60 del addon principal y 7 del puente
  POS).
- Nueva prueba de orden de trabajo: centro de trabajo, operación y lista de
  materiales con operación, orden confirmada, publicación, render con operación,
  orden de fabricación, centro, producto, duraciones, código de barras y
  componentes; segundo formato prioritario con código de barras y duraciones
  desactivados, SKU oculto y texto adicional.
- Pruebas de humo UI con Edge headless (etiqueta `atlas_report_ui`, excluida
  del CI estándar): **2 pruebas, 0 fallos**.
- Ruff check, Ruff format check, `node --check`, parseo XML y `compileall`: OK.
- CI de GitHub: workflow existente con `mrp` ejecuta las pruebas nuevas.

### 29.3 Archivos modificados

- `addons/atlas_report_studio/__manifest__.py`: versión `19.0.1.5.0`.
- `addons/atlas_report_studio/services/profiles.py`: perfil
  `MrpWorkorderProfile` y registro.
- `addons/atlas_report_studio/tests/test_operation_profiles.py`: caso de orden
  de trabajo y catálogo.
- `addons/atlas_report_studio/tests/test_compiler.py`: variante de orden de
  trabajo en compilación por defecto.
- `addons/atlas_report_studio/README.md`, `README.md` raíz y `CAMBIOS.md`.

### 29.4 Pendientes

1. Evaluar perfiles certificados para otros documentos de módulos instalados en
   producción: detalle de ventas POS, resumen MO, recepción, tareas/proyecto o
   partes de horas.
2. Evaluar un renderer OWL propio para rediseño completo del ticket POS,
   coordinado con `pos_bcv_multi_currency`, `pos_ve_fiscal` y los demás addons
   que heredan `point_of_sale.OrderReceipt`.
3. Certificar variantes legales por localización con pruebas de regresión
   específicas.
4. Las órdenes de trabajo no incluyen el desglose jerárquico de BoM Overview,
   etiquetas ZPL ni el reporte MO Overview.

---

## 30. Atlas Formatos: conteo de inventario multi-documento (2026-12-26)

Se amplía `atlas_report_studio` a la versión `19.0.1.6.0` con soporte de
perfiles multi-documento y el perfil certificado de conteo de inventario
(Count Sheet).

### 30.1 Funcionalidad

- **Soporte multi-documento en el compilador:**
  - nueva bandera `multi_doc` en perfiles;
  - el wrapper genera una sola página con `web.html_container` y
    `web.external_layout` para todos los documentos, en lugar de una página por
    registro;
  - el perfil recibe todos los documentos (`docs`) y construye su cuerpo con
    `render_multi_doc_body()`;
  - la vista previa, publicación, versiones, prioridad, archivo y rollback
    funcionan igual que en los perfiles de un documento.
- **`stock.inventory` — Conteos de inventario (Inventario):**
  - variante `count` sobre `stock.report_inventory`, modelo `stock.quant`;
  - cabecera con título y número de productos;
  - tabla única agrupada por ubicación (`location_id.complete_name`) con todos
    los quantos seleccionados;
  - columnas: producto con SKU opcional, lote/serie opcional, paquete opcional
    y cantidad;
  - por defecto la cantidad del sistema queda en blanco para escribir a mano,
    como en el conteo físico; la opción **Mostrar cantidad del sistema** activa
    la cantidad y la unidad de medida;
  - firmas de **Contado por** y **Revisado por**;
  - etiquetas, estilos y texto adicional.
- El catálogo muestra el conteo de inventario como certificado y deja de
  ofrecer modo tema para `stock.report_inventory`.
- La vista previa usa los quantos reales de la compañía (hasta 50 en el
  selector) y agrupa por ubicación.

### 30.2 Pruebas realizadas

- Base temporal aislada `odoo_report_test` con Odoo `19.0-20261023`,
  `account`, `sale_management`, `purchase_stock`, `mrp`, `point_of_sale`,
  `product_custom_margin`, `atlas_report_studio` y `atlas_report_studio_pos`:
  `--test-tags=/atlas_report_studio,/atlas_report_studio_pos,-atlas_report_ui`:
  **68 pruebas, 0 fallos, 0 errores** (61 del addon principal y 7 del puente
  POS).
- Nueva prueba de conteo de inventario: dos productos almacenables con
  inventario aplicado, publicación, render multi-documento en una tabla
  agrupada por ubicación, SKU, lote, paquete, firmas y cantidad oculta por
  defecto; segundo formato prioritario con cantidad visible, lote/paquete
  ocultos y texto adicional.
- Pruebas de humo UI con Edge headless (etiqueta `atlas_report_ui`, excluida
  del CI estándar): **2 pruebas, 0 fallos**.
- Ruff check, Ruff format check, `node --check`, parseo XML y `compileall`: OK.
- CI de GitHub: workflow existente ejecuta las pruebas nuevas del addon.

### 30.3 Archivos modificados

- `addons/atlas_report_studio/__manifest__.py`: versión `19.0.1.6.0`.
- `addons/atlas_report_studio/services/profiles.py`: bandera `multi_doc`,
  perfil `CountSheetProfile` y registro.
- `addons/atlas_report_studio/services/compiler.py`: wrapper y compilación
  multi-documento.
- `addons/atlas_report_studio/tests/test_operation_profiles.py`: caso de conteo
  de inventario y catálogo.
- `addons/atlas_report_studio/tests/test_compiler.py`: variante de conteo en
  compilación por defecto.
- `addons/atlas_report_studio/README.md`, `README.md` raíz y `CAMBIOS.md`.

### 30.4 Pendientes

1. Evaluar perfiles certificados para otros documentos de módulos instalados en
   producción: detalle de ventas POS, resumen MO, recepción, tareas/proyecto o
   partes de horas.
2. Evaluar un renderer OWL propio para rediseño completo del ticket POS,
   coordinado con `pos_bcv_multi_currency`, `pos_ve_fiscal` y los demás addons
   que heredan `point_of_sale.OrderReceipt`.
3. Certificar variantes legales por localización con pruebas de regresión
   específicas.
4. El conteo de inventario usa una tabla propia agrupada por ubicación con
   layout externo de compañía; no usa el layout interno ni los grupos de
   visibilidad por usuario del reporte original.

---

## 31. Atlas Formatos: detalle de ventas POS (2026-12-26)

Se amplía `atlas_report_studio` a la versión `19.0.1.7.0` con soporte de
perfiles basados en los datos calculados del modelo de reporte original y el
perfil certificado de detalle de ventas POS.

### 31.1 Funcionalidad

- **Soporte `context_data` en perfiles:**
  - el perfil no itera documentos por registro; consume las claves calculadas
    por el modelo de reporte original (`report.<report_name>._get_report_values`);
  - el compilador genera un wrapper sin bucle de documentos que fija compañía y
    layout externo;
  - el despachador calcula los datos del reporte original antes de renderizar
    la vista compilada, tanto en HTML, PDF, vista previa y render de prueba de
    publicación;
  - aplica a acciones originales y a acciones técnicas generadas por Atlas.
- **`point_of_sale.sale_details` — Detalles de ventas POS (Punto de venta):**
  - variante `details` sobre `point_of_sale.report_saledetails`, modelo
    `pos.session`;
  - cabecera con sesión, punto de venta y estado;
  - resumen con pedidos, total cobrado y descuentos;
  - productos agrupados por categoría con cantidad, unidad, importe y descuento
    por línea;
  - impuestos con base, importe y total;
  - pagos por método con total cobrado;
  - descuentos con número e importe;
  - facturas de la sesión con pedido, importe y total;
  - secciones activables, etiquetas, estilos y texto adicional.
- El catálogo muestra el detalle de ventas POS como certificado y deja de
  ofrecer modo tema para `point_of_sale.report_saledetails`.
- El importe se formatea con el símbolo, posición y precisión de la moneda
  calculada por el POS.
- Las pruebas crean una sesión POS real con diario de caja, método de pago,
  producto, pedido pagado y pago.

### 31.2 Pruebas realizadas

- Base temporal aislada `odoo_report_test` con Odoo `19.0-20261023`,
  `account`, `sale_management`, `purchase_stock`, `mrp`, `point_of_sale`,
  `product_custom_margin`, `atlas_report_studio` y
  `atlas_report_studio_pos`:
  `--test-tags=/atlas_report_studio,/atlas_report_studio_pos,-atlas_report_ui`:
  **69 pruebas, 0 fallos, 0 errores** (62 del addon principal y 7 del puente
  POS).
- Nueva prueba de detalle de ventas POS: sesión abierta con venta pagada en
  efectivo, publicación, render con cabecera, resumen, productos, pagos y
  sección de facturas vacía; segundo formato prioritario con secciones de
  productos/impuestos/pagos/descuentos/facturas desactivadas y texto adicional.
- Pruebas de humo UI con Edge headless (etiqueta `atlas_report_ui`, excluida
  del CI estándar): **2 pruebas, 0 fallos**.
- Ruff check, Ruff format check, `node --check`, parseo XML y `compileall`: OK.
- CI de GitHub: workflow existente con `point_of_sale` ejecuta las pruebas
  nuevas del addon.

### 31.3 Archivos modificados

- `addons/atlas_report_studio/__manifest__.py`: versión `19.0.1.7.0`.
- `addons/atlas_report_studio/services/profiles.py`: bandera `context_data`,
  perfil `PosSalesDetailsProfile` y registro.
- `addons/atlas_report_studio/services/compiler.py`: wrapper de perfiles de
  contexto.
- `addons/atlas_report_studio/models/ir_actions_report.py`: cálculo de datos del
  reporte original para acciones originales y técnicas, HTML y PDF.
- `addons/atlas_report_studio/models/atlas_report_template.py`: datos de prueba
  de contexto en el render de publicación.
- `addons/atlas_report_studio/tests/test_operation_profiles.py`: sesión POS,
  caso de detalle de ventas y catálogo.
- `addons/atlas_report_studio/tests/test_compiler.py`: variante de detalle POS
  en compilación por defecto.
- `addons/atlas_report_studio/README.md`, `README.md` raíz y `CAMBIOS.md`.

### 31.4 Pendientes

1. Evaluar perfiles certificados para otros documentos de módulos instalados en
   producción: BoM Overview, resumen MO, WIP, tareas/proyecto o partes de horas.
2. Evaluar un renderer OWL propio para rediseño completo del ticket POS,
   coordinado con `pos_bcv_multi_currency`, `pos_ve_fiscal` y los demás addons
   que heredan `point_of_sale.OrderReceipt`.
3. Certificar variantes legales por localización con pruebas de regresión
   específicas.
4. El detalle de ventas POS certificado usa layout externo de compañía y no
   incluye arqueo de caja, notas de apertura/cierre ni devoluciones del reporte
   interno original.

---

## 32. Atlas Formatos: lista de materiales BoM Overview (2026-12-26)

Se amplía `atlas_report_studio` a la versión `19.0.1.8.0` con el perfil
certificado de lista de materiales BoM Overview sobre los datos calculados del
reporte original de Fabricación.

### 32.1 Funcionalidad

- **Perfil `mrp.bom` — Lista de materiales (BoM Overview):**
  - variante `overview` sobre `mrp.report_bom_structure`, modelo `mrp.bom`;
  - cabecera con título, producto, cantidad, UdM y código de LdM;
  - resumen con código de LdM, producto y cantidad;
  - detalle plano de líneas con componente/operación, nivel, cantidad, UdM,
    costo de LdM formateado como importe monetario y disponibilidad;
  - secciones activables, etiquetas, estilos y texto adicional;
  - se alimenta de `data['lines']` que calcula BoM Overview (componentes,
    operaciones y subproductos con su nivel y costo).
- **Datos de contexto en acciones técnicas:**
  - `_atlas_context_data` expone la lista calculada del reporte original en
    `atlas_docs`, porque el render estándar de la acción técnica sobrescribe
    `docs` con los registros del modelo;
  - el perfil BoM Overview recorre `atlas_docs`; el detalle de ventas POS usa
    las claves de primer nivel (`products`, `payments`, etc.) y sigue igual;
  - aplica a render HTML/PDF, vista previa y render de prueba de publicación.
- El catálogo muestra la lista de materiales como certificada y deja de ofrecer
  modo tema para `mrp.report_bom_structure`.

### 32.2 Pruebas realizadas

- Base temporal aislada `odoo_report_test` con Odoo `19.0-20261023`,
  `account`, `sale_management`, `purchase_stock`, `mrp`, `point_of_sale`,
  `product_custom_margin`, `atlas_report_studio` y
  `atlas_report_studio_pos`:
  `--test-tags=/atlas_report_studio,/atlas_report_studio_pos,-atlas_report_ui`:
  **70 pruebas, 0 fallos, 0 errores** (63 del addon principal y 7 del puente
  POS).
- Nueva prueba de lista de materiales: LdM con producto terminado y componente,
  publicación, render con título, producto, componente, nivel, cantidad, costo,
  disponibilidad y código de LdM; segundo formato prioritario con cabecera y
  resumen desactivados, líneas activas y texto adicional.
- Pruebas de humo UI con Edge headless (etiqueta `atlas_report_ui`, excluida
  del CI estándar): **2 pruebas, 0 fallos**.
- Ruff check y format check: OK.
- `node --check`, parseo XML, `compileall` y YAML: OK.

### 32.3 Archivos modificados

- `addons/atlas_report_studio/__manifest__.py`: versión `19.0.1.8.0`.
- `addons/atlas_report_studio/services/profiles.py`: perfil
  `BomOverviewProfile` y registro.
- `addons/atlas_report_studio/models/ir_actions_report.py`: exposición de
  `atlas_docs` para perfiles de datos calculados.
- `addons/atlas_report_studio/tests/test_operation_profiles.py`: LdM de prueba,
  caso BoM Overview y catálogo.
- `addons/atlas_report_studio/tests/test_compiler.py`: variante BoM Overview en
  la compilación por defecto.
- `addons/atlas_report_studio/README.md`, `README.md` raíz y `CAMBIOS.md`.

### 32.4 Pendientes

1. Otros documentos de módulos instalados en producción: resumen MO, WIP,
   tareas/proyecto o partes de horas.
2. Evaluar un renderer OWL propio para rediseño completo del ticket POS,
   coordinado con `pos_bcv_multi_currency`, `pos_ve_fiscal` y los demás addons
   que heredan `point_of_sale.OrderReceipt`.
3. Certificar variantes legales por localización con pruebas de regresión
   específicas.
4. La lista de materiales certificada muestra la tabla plana calculada por BoM
   Overview, sin árbol plegable interactivo, etiquetas ZPL ni resumen MO.

---

## 33. Atlas Formatos: resumen de fabricación MO Overview (2026-12-26)

Se amplía `atlas_report_studio` a la versión `19.0.1.9.0` con el perfil
certificado de resumen de fabricación MO Overview sobre los datos calculados del
reporte original de Fabricación.

### 33.1 Funcionalidad

- **Perfil `mrp.mo_overview` — Resumen de fabricación (MO Overview):**
  - variante `overview` sobre `mrp.report_mo_overview`, modelo `mrp.production`;
  - cabecera con orden de fabricación, producto, cantidad, UdM y estado
    formateado por el reporte original;
  - resumen con costo MO, costo de LdM y costo real, formateados como importes
    monetarios con la moneda calculada;
  - componentes con cantidad, UdM, recepción y costos MO/real;
  - operaciones con duración, UdM y costos MO/real;
  - subproductos con cantidad, UdM y costos MO/real;
  - desglose de costos con costo unitario promedio por componente, operación y
    total;
  - secciones activables, etiquetas, estilos y texto adicional.
- **Catálogo del editor:**
  - el catálogo incluye también reportes certificados sin binding en el menú
    Imprimir, como MO Overview (`mrp.action_report_mrp_mo_overview`), además de
    los reportes con binding;
  - los reportes sin binding que no tienen perfil certificado no se exponen;
  - MO Overview aparece certificado y deja de ofrecer modo tema.
- El perfil usa `atlas_docs` para iterar los documentos calculados por el
  reporte original, reutilizando el soporte `context_data` de la sección 32.

### 33.2 Pruebas realizadas

- Base temporal aislada `odoo_report_test` con Odoo `19.0-20261023`,
  `account`, `sale_management`, `purchase_stock`, `mrp`, `point_of_sale`,
  `product_custom_margin`, `atlas_report_studio` y
  `atlas_report_studio_pos`:
  `--test-tags=/atlas_report_studio,/atlas_report_studio_pos,-atlas_report_ui`:
  **71 pruebas, 0 fallos, 0 errores** (64 del addon principal y 7 del puente
  POS).
- Nueva prueba de MO Overview: orden confirmada con componente y operación,
  publicación, render con título, orden, producto, componente, operación, costo
  MO, costo real, recepción, secciones de componentes/operaciones/subproductos y
  desglose de costos; segundo formato prioritario con resumen, operaciones,
  subproductos y desglose desactivados, componentes visibles y texto adicional.
- Pruebas de humo UI con Edge headless (etiqueta `atlas_report_ui`, excluida
  del CI estándar): **2 pruebas, 0 fallos**.
- Ruff check y format check: OK.
- `node --check`, parseo XML, JSON, YAML y `compileall`: OK.

### 33.3 Archivos modificados

- `addons/atlas_report_studio/__manifest__.py`: versión `19.0.1.9.0`.
- `addons/atlas_report_studio/services/profiles.py`: perfil `MoOverviewProfile`
  y registro.
- `addons/atlas_report_studio/models/atlas_report_template.py`: catálogo con
  reportes certificados sin binding.
- `addons/atlas_report_studio/tests/test_operation_profiles.py`: orden de
  fabricación con operación, caso MO Overview y catálogo.
- `addons/atlas_report_studio/tests/test_compiler.py`: variante MO Overview en
  la compilación por defecto.
- `addons/atlas_report_studio/README.md`, `README.md` raíz y `CAMBIOS.md`.

### 33.4 Pendientes

1. Otros documentos de módulos instalados en producción: WIP, tareas/proyecto o
   partes de horas.
2. Evaluar un renderer OWL propio para rediseño completo del ticket POS,
   coordinado con `pos_bcv_multi_currency`, `pos_ve_fiscal` y los demás addons
   que heredan `point_of_sale.OrderReceipt`.
3. Certificar variantes legales por localización con pruebas de regresión
   específicas.
4. El resumen de fabricación certificado no replica las columnas configurables
   del reporte original (replenishments, receipts, unit costs o costos
   comparativos) ni el árbol de reposiciones.

---

## 34. Atlas Formatos: paridad real del ticket POS no fiscal (2026-12-26)

Se amplía `atlas_report_studio_pos` a la versión `19.0.1.1.0` para que el
recibo OWL real use el mismo contrato visual que la vista previa, con
normalización de caché local y aislamiento del documento fiscal TFHKA.
`atlas_report_studio` se mantiene en `19.0.1.9.0`.

### 34.1 Funcionalidad

- **Contrato visual real del recibo OWL:**
  - `build_pos_client_payload` agrega `font_stack` derivado de la lista blanca
    de tipografías y valida color de acento, color de texto y tamaño entero
    entre 8 y 16;
  - la extensión OWL de `point_of_sale.OrderReceipt` aplica borde de acento,
    color de texto, tipografía y tamaño en la raíz del recibo, además de
    cabecera, pie y sello de Odoo ya existentes;
  - el título de cabecera usa el color de acento y tamaño aumentado;
  - la vista previa consume `font_stack`, `font_size`, `text_color` y
    `accent_color` del mismo payload, sin una segunda lógica de tipografía.
- **Normalización y caché offline:**
  - nuevo módulo JS `receipt_layout.js` con `normalizeReceiptLayout` y
    `resolveReceiptLayout`;
  - los layouts antiguos guardados en `localStorage` se completan con valores
    por defecto y los valores inválidos se reemplazan;
  - el POS guarda el layout normalizado en caché y el recibo vuelve a
    normalizar lo recuperado para tolerar copias antiguas.
- **Aislamiento fiscal:**
  - `resolveReceiptLayout` devuelve `null` cuando
    `order.veFiscalOutput === "fiscal"`;
  - el ticket térmico no fiscal (`veFiscalOutput === "thermal"`) sí puede usar
    el layout no fiscal;
  - no se modifica ningún archivo de `pos_ve_fiscal`,
    `pos_bcv_multi_currency` ni `pos_kitchen_direct_print`.
- **Matriz de compatibilidad OWL documentada** en el README del puente POS:
  - `point_of_sale`: plantilla base y nodos de extensión de Atlas;
  - `pos_bcv_multi_currency`: conserva sus nodos de totales/pagos en Bs;
  - `pos_ve_fiscal`: conserva su guardia de recibo térmico, su parche de
    etiquetas de impuesto y su alerta de estado fiscal;
  - `pos_kitchen_direct_print`: no hereda `OrderReceipt`.

### 34.2 Pruebas realizadas

- Base temporal aislada `odoo_report_test` con Odoo `19.0-20261023`,
  `account`, `sale_management`, `purchase_stock`, `mrp`, `point_of_sale`,
  `product_custom_margin`, `atlas_report_studio` y
  `atlas_report_studio_pos`:
  `--test-tags=/atlas_report_studio,/atlas_report_studio_pos,-atlas_report_ui`:
  **74 pruebas, 0 fallos, 0 errores** (64 del addon principal y 10 del puente
  POS).
- Nuevas pruebas POS:
  - sanitización del payload con colores inválidos, tipografía no permitida,
    tamaño fuera de rango y booleano como tamaño;
  - entrega de `font_stack` y defaults del layout;
  - vista previa con tipografía serif, tamaño 13, texto `#334455`, acento
    `#aabbcc` y título a 17;
  - contrato estático de la plantilla OWL y guardia fiscal en JS.
- Pruebas de humo UI con Edge headless (etiqueta `atlas_report_ui`, excluida
  del CI estándar): **2 pruebas, 0 fallos**.
- `node --check` de `receipt_layout.js`, `order_receipt_patch.js` y
  `pos_store_patch.js`: OK.
- Prueba manual con Node de `normalizeReceiptLayout` y `resolveReceiptLayout`:
  layout antiguo completado, valores inválidos reemplazados, layout fiscal
  descartado y layout térmico no fiscal permitido.
- Ruff check y format check, parseo XML, JSON, YAML y `compileall`: OK.

### 34.3 Archivos modificados

- `addons/atlas_report_studio_pos/__manifest__.py`: versión `19.0.1.1.0` y
  descripción actualizada.
- `addons/atlas_report_studio_pos/services/pos_profile.py`: `font_stack`,
  sanitización de colores/tipografía/tamaño y vista previa con el mismo
  contrato.
- `addons/atlas_report_studio_pos/static/src/pos/receipt_layout.js`: nuevo
  helper de normalización y resolución fiscal.
- `addons/atlas_report_studio_pos/static/src/pos/order_receipt_patch.js`: usa
  el helper y normaliza layouts de caché.
- `addons/atlas_report_studio_pos/static/src/pos/pos_store_patch.js`: guarda el
  layout normalizado en caché.
- `addons/atlas_report_studio_pos/static/src/pos/order_receipt_atlas.xml`:
  estilos de texto, tipografía, tamaño, acento y título.
- `addons/atlas_report_studio_pos/views/pos_preview_templates.xml`: paridad de
  tipografía, tamaño, colores y título con el recibo OWL.
- `addons/atlas_report_studio_pos/tests/test_pos_profile.py`: nuevas pruebas de
  payload, vista previa y contrato OWL/fiscal.
- `addons/atlas_report_studio_pos/README.md`,
  `addons/atlas_report_studio/README.md`, `README.md` raíz y `CAMBIOS.md`.

### 34.4 Pendientes

1. **Lote 35 condicionado:** evaluar un renderer OWL propio que reemplace el
   cuerpo del ticket no fiscal solo con inclusión aditiva y pruebas conjuntas
   con `pos_bcv_multi_currency`, `pos_ve_fiscal` y
   `pos_kitchen_direct_print`.
2. Otros documentos de módulos instalados en producción: WIP, tareas/proyecto o
   partes de horas.
3. Certificar variantes legales por localización con pruebas de regresión
   específicas.

---

## 35. Atlas Formatos: menú dinámico tipo Report Builder y corrección CSS del editor (2026-12-26)

Se amplía `atlas_report_studio` a la versión `19.0.1.10.0` con una interfaz de
editor tipo Crystal Reports / Digital Metaphors Report Builder: cinta dinámica
de comandos, pestañas contextuales y explorador jerárquico del formato. Además
se corrige el error de compilación SCSS que dejaba el editor sin estilos en
producción.

### 35.1 Corrección del CSS del editor

- **Causa raíz:** `report_editor.scss` usaba `width: min(460px, 92%)`. El
  compilador Sass de Odoo 19 la interpretaba como función Sass `min()` con
  unidades incompatibles (`%` y `px`), abortaba la compilación de
  `web.assets_web` y Odoo servía el CSS de respaldo con el mensaje
  `A css error occured, using an old style to render this page`.
- **Solución:** se reemplazó por `width: 92%; max-width: 460px;` y se agregó
  una prueba de compilación SCSS con `libsass` (`test_editor_assets.py`) que
  verifica que el bundle del editor compile y genere las reglas de menú,
  cinta y explorador sin `css_error_message`.
- En producción se regeneró el bundle de assets y el CSS resultante ya incluye
  `.o_atlas_report_studio`, `.o_atlas_rs_menubar`, `.o_atlas_rs_ribbon` y
  `.o_atlas_rs_explorer_node`.

### 35.2 Menú dinámico y explorador tipo Report Builder

- **Barra de menú dinámica:**
  - pestañas base: **Archivo, Inicio, Insertar, Formato, Datos, Vista**;
  - **Datos** solo aparece en formatos de servidor; en POS/tema se adapta el
    conjunto de comandos;
  - pestaña contextual **Sección: <nombre>** cuando hay una sección
    seleccionada.
- **Cinta (ribbon) dinámica:**
  - cada pestaña calcula sus grupos y comandos según el perfil, si el formato
    es POS/tema, el estado del borrador, si hay cambios sin guardar y la
    sección seleccionada;
  - comandos disponibles: Nuevo, Guardar, Duplicar, Publicar, PDF, Versiones,
    Actualizar vista previa, abrir pestañas de Diseño/Secciones/Textos/Catálogo,
    alternar tablas compactas, mostrar/ocultar explorador e inspector, subir,
    bajar, ocultar o mostrar la sección seleccionada;
  - los comandos deshabilitados reflejan el estado real del editor.
- **Explorador del formato:**
  - árbol jerárquico en el panel izquierdo con el formato raíz;
  - nodos dinámicos: Documento y datos, Estilo y tipografía, Secciones,
    cada sección con estado Visible/Oculta, Etiquetas y textos, Catálogo de
    reportes y Versiones publicadas;
  - al seleccionar un nodo se sincronizan la pestaña del inspector, la cinta
    activa, la sección contextual y el resaltado de la tarjeta de sección.
- **Panel de propiedades:** conserva las pestañas Diseño, Secciones, Textos y
  Catálogo; el inspector se puede ocultar o mostrar desde la cinta.
- **Estilos nuevos:** menubar, ribbon, grupos y comandos, contexto de sección,
  explorador con profundidades y estado activo, y tarjeta de sección
  seleccionada.

### 35.3 Pruebas realizadas

- Base temporal aislada `odoo_report_test` con Odoo `19.0-20261023`,
  `account`, `sale_management`, `purchase_stock`, `mrp`, `point_of_sale`,
  `product_custom_margin`, `atlas_report_studio` y
  `atlas_report_studio_pos`:
  `--test-tags=/atlas_report_studio,/atlas_report_studio_pos,-atlas_report_ui`:
  **75 pruebas, 0 fallos, 0 errores** (65 del addon principal y 10 del puente
  POS).
- Nueva prueba `test_editor_scss_compiles_without_css_fallback`: compila el
  SCSS del editor y valida los selectores de menú, ribbon y explorador.
- Pruebas de humo UI con Edge headless (etiqueta `atlas_report_ui`):
  **2 pruebas, 0 fallos**, ampliadas para verificar:
  - existencia de los menús dinámicos Archivo, Inicio, Insertar, Formato, Datos
    y Vista;
  - nodos del explorador del formato;
  - cambio de comandos al seleccionar Datos (Exportar PDF) y al volver a Inicio
    (Actualizar).
- `node --check` del editor, parseo XML, Ruff check/format y `compileall`: OK.
- Despliegue local: módulo actualizado en la base `odoo`, assets regenerados y
  servicio `odoo-server-19.0` reiniciado; CSS de producción verificado con las
  reglas nuevas y sin mensaje de error CSS.

### 35.4 Archivos modificados

- `addons/atlas_report_studio/__manifest__.py`: versión `19.0.1.10.0`.
- `addons/atlas_report_studio/static/src/editor/report_editor.scss`:
  corrección de `min()` incompatible y estilos de menú, ribbon y explorador.
- `addons/atlas_report_studio/static/src/editor/report_editor.js`: estado de
  menú/selección, pestañas y grupos dinámicos, comandos, explorador, sección
  contextual y sincronización con el inspector.
- `addons/atlas_report_studio/static/src/editor/report_editor.xml`: barra de
  menú, ribbon dinámico, explorador, tarjetas de sección seleccionables y
  panel de propiedades ocultable.
- `addons/atlas_report_studio/tests/test_editor_assets.py`: prueba de
  compilación SCSS.
- `addons/atlas_report_studio/tests/__init__.py`: registro de la prueba.
- `addons/atlas_report_studio/tests/test_ui.py`: verificaciones del menú
  dinámico y del explorador.
- `addons/atlas_report_studio/README.md`, `README.md` raíz y `CAMBIOS.md`.

### 35.5 Pendientes

1. Evaluar un renderer OWL propio para el cuerpo del ticket POS no fiscal,
   condicionado a pruebas conjuntas con `pos_bcv_multi_currency`,
   `pos_ve_fiscal` y `pos_kitchen_direct_print`.
2. Otros documentos de módulos instalados en producción: WIP, tareas/proyecto o
   partes de horas.
3. Certificar variantes legales por localización con pruebas de regresión
   específicas.
4. Evolucionar el explorador a edición directa de campos insertables sobre la
   vista previa (arrastrar/soltar) manteniendo el contrato de datos validado.

---

## 36. Atlas Formatos: edición directa de etiquetas en la vista previa POS (2026-12-26)

Se amplían `atlas_report_studio` a `19.0.1.11.0` y `atlas_report_studio_pos`
a `19.0.1.2.0` para que las etiquetas del ticket POS no fiscal se puedan
seleccionar, editar, mover, ocultar/eliminar y restablecer directamente desde
la vista previa, sin que el navegador solo sombree el texto.

### 36.1 Funcionalidad

- **Modelo de objetos del ticket POS (`objects` en el spec):**
  - diez etiquetas editables: `receipt`, `date`, `cashier`, `pos_config`,
    `product`, `amount`, `subtotal`, `tax`, `total` y `change`;
  - cada objeto guarda `text` (máx. 80), `visible`, `offset_x` y `offset_y`
    (enteros entre -120 y 120 px);
  - `PosReceiptProfile.normalize_spec` y `default_spec` validan y completan los
    objetos; el payload POS incluye `objects` con texto, visibilidad, grupo,
    etiqueta y `style` seguro.
- **Vista previa interactiva:**
  - las etiquetas del `pos_preview` llevan `data-atlas-object` y la cabecera/pie
    `data-atlas-section`;
  - al pulsar una etiqueta se evita la selección de texto, se marca con borde y
    se abre el inspector **Etiqueta seleccionada**;
  - se puede editar el texto en vivo, arrastrar la etiqueta dentro de la vista
    previa, moverla con X/Y o con los botones Subir/Bajar/Izq./Der., ocultarla
    o eliminarla con el check Visible y restablecerla;
  - la cinta contextual **Etiqueta: <texto>** agrega comandos Editar texto,
    Eliminar/Mostrar, Izquierda, Derecha, Arriba, Abajo, Restablecer y
    Deseleccionar;
  - el explorador agrega **Etiquetas del ticket** con cada etiqueta, su estado
    Visible/Oculta y acceso directo a su edición;
  - al hacer clic en la cabecera o el pie de la vista previa se selecciona la
    sección correspondiente.
- **Persistencia y recibo OWL real:**
  - los cambios de objetos se guardan en el borrador, se versionan y se
    publican con el formato;
  - el editor marca cambios pendientes en mutaciones anidadas mediante
    `draftRevision`, de modo que Guardar/Publicar se activan también al editar
    objetos;
  - el recibo OWL real aplica texto, visibilidad y desplazamiento a las
    etiquetas **Subtotal**, **Total** y **Cambio**; el resto de etiquetas de la
    maqueta de vista previa queda en el contrato `objects` ampliable;
  - `receipt_layout.js` normaliza también objetos de layouts antiguos en caché y
    mantiene el aislamiento del documento fiscal TFHKA.
- **Selector de etiquetas del inspector:** panel de objeto con texto, X/Y,
  casilla Visible, botones de movimiento y Restablecer; el panel de propiedades
  conserva sus pestañas Diseño, Secciones, Textos y Catálogo.

### 36.2 Pruebas realizadas

- Base temporal aislada `odoo_report_test` con Odoo `19.0-20261023`,
  `account`, `sale_management`, `purchase_stock`, `mrp`, `point_of_sale`,
  `product_custom_margin`, `atlas_report_studio` y
  `atlas_report_studio_pos`:
  `--test-tags=/atlas_report_studio,/atlas_report_studio_pos,-atlas_report_ui`:
  **76 pruebas, 0 fallos, 0 errores** (65 del addon principal y 11 del puente
  POS).
- Nueva prueba POS de objetos: texto, desplazamiento, visibilidad, payload,
  HTML de vista previa y rechazo de desplazamiento fuera de rango/texto
  demasiado largo.
- **3 pruebas de humo UI con Edge headless, 0 fallos**:
  - editor, menús dinámicos, explorador y vista previa de presupuesto;
  - creación de tema desde catálogo;
  - nueva prueba POS que selecciona la etiqueta Recibo, edita su texto a
    `COMPROBANTE UI`, mueve con el comando Derecha, arrastra la etiqueta,
    elimina/oculta, guarda y verifica en la base que persisten texto,
    `offset_x=14`, `offset_y=5` y `visible=False`.
- Prueba de compilación SCSS, `node --check`, XML, Ruff y `compileall`: OK.
- Despliegue local: módulos actualizados en la base `odoo`, assets regenerados,
  servicio `odoo-server-19.0` reiniciado y verificación de que el CSS/JS
  contienen las reglas y plantillas nuevas sin error CSS.

### 36.3 Archivos modificados

- `addons/atlas_report_studio/__manifest__.py`: versión `19.0.1.11.0`.
- `addons/atlas_report_studio/static/src/editor/report_editor.js`: estado de
  objeto, cinta contextual, inspector, interactividad de iframe, arrastre y
  `draftRevision`.
- `addons/atlas_report_studio/static/src/editor/report_editor.xml`: panel de
  etiqueta seleccionada y atributos de carga de la vista previa POS.
- `addons/atlas_report_studio/static/src/editor/report_editor.scss`: estilos
  del panel de objeto.
- `addons/atlas_report_studio/tests/test_ui.py`: tercera prueba UI de edición
  directa de etiquetas POS.
- `addons/atlas_report_studio_pos/__manifest__.py`: versión `19.0.1.2.0`.
- `addons/atlas_report_studio_pos/services/pos_profile.py`: objetos, validación
  y payload.
- `addons/atlas_report_studio_pos/views/pos_preview_templates.xml`: etiquetas y
  secciones interactivas.
- `addons/atlas_report_studio_pos/static/src/pos/order_receipt_atlas.xml`:
  etiquetas Subtotal/Total/Cambio enlazadas al layout.
- `addons/atlas_report_studio_pos/static/src/pos/receipt_layout.js`: defaults y
  normalización de objetos.
- `addons/atlas_report_studio_pos/tests/test_pos_profile.py`: pruebas de
  objetos y contrato OWL.
- `addons/atlas_report_studio/README.md`,
  `addons/atlas_report_studio_pos/README.md`, `README.md` raíz y `CAMBIOS.md`.

### 36.4 Pendientes

1. Llevar la edición directa de etiquetas al resto de etiquetas del cuerpo OWL
   real (Ticket, Served by, etc.) cuando se aborde el renderer OWL completo.
2. Renderer OWL propio para el cuerpo completo del ticket no fiscal con
   pruebas conjuntas de `pos_bcv_multi_currency`, `pos_ve_fiscal` y
   `pos_kitchen_direct_print`.
3. WIP, tareas/proyecto o partes de horas.
4. Variantes legales por localización con pruebas de regresión específicas.

---

## 37. Atlas Formatos: corrección de compilación OWL del recibo POS (2026-12-26)

Se corrige `atlas_report_studio_pos` en versión `19.0.1.3.0` para que la
plantilla OWL del recibo POS compile correctamente al reimprimir un ticket.

### 37.1 Causa y corrección

- **Error:** `OwlError: Failed to compile template "point_of_sale.OrderReceipt":
  missing ) after argument list`.
- **Causa raíz:** la plantilla `order_receipt_atlas.xml` usaba el operador
  Python `not` en `t-if` y una expresión ternaria larga en `t-att-style`. Odoo
  compila las plantillas OWL como JavaScript; `not` se transformó en una
  llamada `ctx['not']...` inválida y el estilo raíz quedó como una expresión
  frágil.
- **Corrección:**
  - se reemplazaron `not`/`and` por operadores JavaScript `!`/`&&` en el XML;
  - se añadieron los helpers `atlasReceiptStyle`, `atlasObjectText` y
    `atlasObjectStyle` en `order_receipt_patch.js`;
  - la plantilla usa `this.atlasReceiptStyle`, `this.atlasObjectText(...)` y
    `this.atlasObjectStyle(...)` para estilo raíz y etiquetas Subtotal, Total y
    Cambio;
  - la prueba estática del contrato OWL verifica los nuevos helpers y prohíbe
    `not`/`and` en la plantilla.
- La versión de `atlas_report_studio` se mantiene en `19.0.1.11.0`.

### 37.2 Pruebas realizadas

- Base temporal `odoo_report_test`:
  `--test-tags=/atlas_report_studio,/atlas_report_studio_pos,-atlas_report_ui`:
  **76 pruebas, 0 fallos, 0 errores** (65 del addon principal y 11 del puente
  POS).
- `node --check` de los JS del POS, XML, Ruff, `compileall` y prueba de
  compilación SCSS: OK.
- Despliegue local en la base `odoo`, regeneración de assets y verificación de
  que el bundle OWL de `point_of_sale` se recompila sin error al reimprimir el
  ticket no fiscal.

### 37.3 Archivos modificados

- `addons/atlas_report_studio_pos/__manifest__.py`: versión `19.0.1.3.0`.
- `addons/atlas_report_studio_pos/static/src/pos/order_receipt_atlas.xml`:
  expresiones JS válidas y helpers.
- `addons/atlas_report_studio_pos/static/src/pos/order_receipt_patch.js`:
  `atlasReceiptStyle`, `atlasObjectText`, `atlasObjectStyle`.
- `addons/atlas_report_studio_pos/tests/test_pos_profile.py`: contrato OWL
  actualizado y prohibición de operadores Python.
- `addons/atlas_report_studio_pos/README.md`, `README.md` raíz y `CAMBIOS.md`.

### 37.4 Pendientes

1. Renderer OWL propio para el cuerpo completo del ticket no fiscal.
2. WIP, tareas/proyecto o partes de horas.
3. Variantes legales por localización con pruebas de regresión específicas.

---

## 38. Sincronización de costo unitario e IVA de compra con totales de OC y factura (2026-12-23)

Corrección solicitada: al escribir el **Costo unitario (USD)** en una línea de
orden de compra de un producto creado sin costo (o con precio en cero), el
precio de compra (`price_unit`), el Subtotal, el IVA y el Total general no
cambiaban. Además, escribir **IVA (%)** o **IVA (USD)** en la línea no
modificaba los impuestos de compra (`tax_ids`) ni, por tanto, el IVA y el Total
general de la OC, de la factura derivada ni de la factura directa de proveedor.

### 38.1 Cambios realizados (versión `19.0.7.0.0`)

- `models/purchase_order_line.py`:
  - Nuevo `_margin_price_unit_from_cost`: convierte el costo neto en USD al
    precio unitario bruto de compra (`price_unit`), respetando moneda de la
    orden, unidad de medida, impuestos de compra incluidos en el precio y el
    `% de descuento` de la línea.
  - En el onchange de costo, en `create` (cuando `price_unit` viene vacío o en
    cero) y en `write` (cuando se escribe `margin_unit_cost_usd` sin
    `price_unit`), se sincronizan `price_unit` y `technical_price_unit`. Odoo
    recalcula así Subtotal, IVA y Total general de la OC y la factura derivada.
  - Onchange, `create` y `write` de `margin_tax_percent` o
    `margin_tax_amount_usd` sincronizan `tax_ids` de compra. En `write` no se
    toca si el llamador envía `tax_ids`; en `create` se respeta un `tax_ids`
    vacío explícito (por ejemplo, al limpiar Impuestos en el formulario) y se
    sincroniza cuando Odoo inyecta los impuestos por defecto de la orden.
- `models/account_move_line.py`: la misma sincronización de IVA (%) / IVA (USD)
  hacia `tax_ids` en facturas directas de proveedor, por formulario y ORM, solo
  en líneas de producto de facturas `in_invoice`.
- `models/margin_mixin.py`: helpers `_get_margin_purchase_taxes_for_percent`,
  `_margin_sync_purchase_taxes_from_tax_percent` y
  `_margin_create_should_sync_purchase_taxes`. Regla aplicada: IVA 0 deja la
  línea sin impuesto de compra; una tasa mayor busca el impuesto de compra
  porcentual de la compañía con la misma tasa (prefiere el actual o el del
  producto y conserva el actual si no existe). No se modifican las fórmulas de
  ganancia, precio de venta, precio final ni el descuento global.
- `__manifest__.py`: versión `19.0.7.0.0` y descripción actualizada.
- `tests/test_purchase_margin.py`: pruebas nuevas de costo hacia `price_unit` y
  totales en formulario y ORM (con descuento de línea e IVA de compra
  incluido), IVA 0 en OC por formulario y ORM, factura derivada de la OC,
  factura directa de proveedor, totales mixtos de la factura desde la OC y
  respeto al limpiar manualmente Impuestos en el formulario.

### 38.2 Pruebas realizadas

- Base de prueba `motorboxes_sim_disbattery` (no se tocó la producción
  `motorboxes`): upgrade a `19.0.7.0.0` y `--test-tags /product_custom_margin`:
  **82 pruebas, 0 fallos, 0 errores**.
- Prueba funcional del producto 34 en `motorboxes_sim_disbattery` con IVA 0 por
  formulario y ORM:
  - OC borrador/confirmada, factura derivada y factura directa:
    `Subtotal 19,46 / IVA 0,00 / Total 19,46`.
  - Volver a IVA 16 restaura `19,46 / 3,11 / 22,57`.
  - Limpiar Impuestos en el formulario sigue dejando `19,46 / 0,00 / 19,46`.
- Caso mixto OC -> factura (tres líneas, una con IVA 0): factura en borrador y
  publicada con `Subtotal 64,06 / IVA 4,94 (base 30,88) / Total 69,00`.
- Compilación Python (`py_compile`) de los archivos modificados: OK.

### 38.3 Archivos modificados

- `models/margin_mixin.py`, `models/purchase_order_line.py`,
  `models/account_move_line.py`.
- `tests/test_purchase_margin.py`.
- `__manifest__.py`: versión `19.0.7.0.0`.
- `README.md` y `CAMBIOS.md`.

### 38.4 Notas y pendientes

- La sincronización costo -> `price_unit` en **factura directa** no se incluyó
  en este cambio; solo se sincroniza el IVA de compra en facturas directas.
  Queda pendiente si se requiere.
- Al confirmar la OC o validar la factura con IVA 0, el producto actualiza su
  impuesto de venta a 0 % por el comportamiento existente del addon (el IVA (%)
  de la línea también es el IVA de venta del producto). Si se necesita IVA 0
  solo para la compra manteniendo la venta, habría que separar los campos.
- El despliegue en producción `motorboxes` se realizó el 2026-12-24 con
  autorización del usuario; el detalle y la corrección de `P00052` están en la
  sección 39.

---

## 39. Despliegue en producción de 19.0.7.0.0 y corrección de OC P00052 (2026-12-24)

### 39.1 Diagnóstico de P00052

- La OC `P00052` (id 52, proveedor `DISTRIBUIDORA PRASAN, C.A.`) tenía la línea
  de producto `FLETE` (id 342, producto 400) con `margin_unit_cost_usd = 3,81`,
  `margin_sale_price_usd = 4,42` y `margin_tax_percent = 0`, pero
  `price_unit = 0,00` y `tax_ids` con el impuesto de compra `16%` heredado de la
  versión anterior.
- El descuento de línea del 4 % de los filtros sí estaba aplicado:
  `4 × 10,11 × 0,96 + 2 × 48,95 × 0,96 = 132,8064 → 132,81`. Faltaba incluir el
  costo de FLETE (`3,81`) en el Subtotal y alinear su impuesto de compra con el
  IVA 0 %.
- Totales antes de la corrección: `132,81 / 21,25 / 154,06`.
- Totales esperados y finales: `136,62 / 21,25 / 157,87`.

### 39.2 Acciones realizadas

- Respaldo de producción con `pg_dump -Fc`:
  `C:\odoo\backups\motorboxes_pre_19.0.7.0.0_20261224_162855.dump`.
- Servicio `odoo-server-19.0` detenido; upgrade de `product_custom_margin` de
  `19.0.6.0.1` a `19.0.7.0.0` sobre la base `motorboxes`; servicio reiniciado.
- OC `P00052`: se ejecutó `button_draft()` (pasó de `cancel` a `draft`) y se
  escribió en la línea 342 `margin_unit_cost_usd = 3.81` y
  `margin_tax_percent = 0.0`, con lo que se sincronizó `price_unit = 3,81` y se
  limpiaron los impuestos de compra de la línea.
- La orden quedó en estado **borrador**, sin confirmar, para revisión y
  confirmación del usuario.

### 39.3 Verificación

- `ir_module_module`: `product_custom_margin` en `19.0.7.0.0`, estado
  `installed`.
- `P00052` en borrador: `amount_untaxed = 136,62`, `amount_tax = 21,25`,
  `amount_total = 157,87`.
- Línea 342: `price_unit = 3,81`, `price_subtotal = 3,81`, `price_tax = 0` y
  sin impuestos de compra asociados; las líneas 339 y 340 conservan su
  descuento del 4 % e impuesto de compra del 16 %.
- Servicio `odoo-server-19.0` en ejecución, puerto 8069 escuchando y
  `/web/login` respondió HTTP 200; sin errores en el log del upgrade.
- Logs del despliegue:
  `C:\odoo\backups\deploy_19.0.7.0.0_20261224.log`,
  `C:\odoo\backups\upgrade_product_custom_margin_20261224.log` y
  `C:\odoo\backups\fix_p00052_manual2_20261224.log`.

---

## 40. Verificación de la OC P00054 contra la factura física (2026-12-24)

Revisión solicitada: comprobar si `P00054` tenía un error real respecto a la
factura física del proveedor `DISTRIBUIDORA PRASAN, C.A.` y, si el origen estaba
en el addon, corregirlo en el addon y no solo en esa orden.

### 40.1 Resultado

- **No se encontró discrepancia real en `P00054`**: los importes de las nueve
  líneas y los totales del pie coinciden con la factura física escaneada
  (`Documento escaneado 26.pdf`, tasa BCV impresa `932,0864`).
- Factura física:
  - Base imponible: `US$ 218,46`
  - IVA 16 %: `US$ 33,94`
  - Total: `US$ 252,40`
  - Exento (FLETE): `US$ 6,36`, sin IVA.
- `P00054` en producción (`motorboxes`, estado borrador):
  - `amount_untaxed = 218,46`, `amount_tax = 33,94`,
    `amount_total = 252,40`.
  - Las nueve líneas tienen los mismos subtotales redondeados que la factura:
    `29,20 / 64,51 / 30,14 / 24,19 / 24,27 / 16,13 / 11,02 / 12,63 / 6,36`.
  - Ocho líneas de filtros con descuento del `4 %` e IVA de compra del `16 %`;
    línea `FLETE` (`id 353`, producto 400) con `price_unit = 6,36`,
    `discount = 0`, sin impuestos de compra y `margin_tax_percent = 0`.
- La diferencia de `0,03` entre la suma de los importes redondeados de las líneas
  (`218,45 / 33,92 / 252,37`) y el pie (`218,46 / 33,94 / 252,40`) **no es un
  error del addon**: la compañía usa
  `tax_calculation_rounding_method = round_globally`. Odoo calcula la base y el
  IVA sobre el importe agregado sin redondear
  (`212,099712 + 6,36 = 218,459712 → 218,46`;
  `212,099712 × 16 % = 33,93595392 → 33,94`). La propia factura física presenta
  esa misma diferencia entre sus importes de línea y su pie. Cambiar el método
  de redondeo de la compañía haría que Odoo dejara de coincidir con la factura,
  por lo que no se modificó.
- Los `price_unit` de `P00054` (`3,3799`, `6,7199`, `6,2799`, `6,2999`, etc.)
  corresponden al precio unitario en bolívares de la factura dividido entre la
  tasa BCV impresa `932,0864` y truncado a 4 decimales; no alteran los subtotales
  ni los totales en centavos y no provienen de una conversión del addon (el
  addon no realiza conversión de precios de compra desde bolívares).

### 40.2 Comprobación en base de prueba

- En `motorboxes_sim_disbattery` (sin tocar producción) se reprodujo `P00054`
  creando por formulario una OC con las mismas nueve líneas, cantidades,
  `price_unit`, descuentos, IVA 16 % en filtros y FLETE sin IVA.
- Resultado con `round_globally`: `218,46 / 33,94 / 252,40`; los subtotales por
  línea y el costo neto por línea coinciden con `P00054`. La prueba se ejecutó
  en una transacción revertida (`rollback`), sin dejar registros.
- No se modificó código, vistas, pruebas ni versión del addon
  (`product_custom_margin` permanece en `19.0.7.0.0`); tampoco se modificó
  `P00054` ni ningún dato de producción `motorboxes` durante esta revisión.

---

## 41. Segundo descuento global en producción (`19.0.8.0.0`, 2026-12-25)

Se implementó y desplegó en producción `motorboxes` el segundo descuento
global de compra, debajo del descuento global existente, para órdenes de compra
y facturas de proveedor. Los descuentos sucesivos son multiplicativos:
`40 % + 4 % = 1 - (1 - 0,40) * (1 - 0,04) = 42,4 %`, no `44 %`.

### 41.1 Implementación

- Cabecera (`models/margin_mixin.py`): nuevos campos
  `margin_global_discount2_type`, `margin_global_discount2_value`,
  `margin_global_discount2_amount`, `margin_global_discount2_applied_type`,
  `margin_global_discount2_applied_value`, `margin_global_discount2_is_pending`
  y `margin_global_discount2_reason`. Admiten porcentaje o monto fijo.
- Líneas (`models/margin_mixin.py`): nuevo campo
  `margin_global_discount2_applied_percent`. Se conserva
  `margin_global_discount_original` y se guardan por separado los porcentajes
  aplicados de ambos globales. El descuento materializado es
  `original × (1 − global1) × (1 − global2)`.
- Aplicar o quitar un global recalcula el descuento desde el original de la
  línea sin borrar el otro. El monto fijo se reparte secuencialmente: global 1
  sobre la base posterior al descuento de línea y global 2 sobre la base
  restante después del global 1. Si se aplica o quita el global 1 y el global 2
  está aplicado como monto fijo, el importe del global 2 se redistribuye sobre
  la nueva base restante; si el monto fijo del global 2 supera la base restante
  se rechaza la operación sin cambios.
- La confirmación de la OC y la validación de la factura se bloquean si
  cualquiera de los dos globales está pendiente. El parámetro opcional
  `product_custom_margin.max_global_discount_percent` también aplica al global 2.
- Herencia OC → factura (`models/purchase_order.py`,
  `models/purchase_order_line.py`): se copian ambos globales (cabecera y
  porcentajes aplicados en línea) sin aplicarlos dos veces.
  `product.supplierinfo` conserva el descuento original de línea si cualquiera
  de los dos globales está aplicado.
- Auditoría (`models/product_custom_margin_log.py`,
  `models/account_move.py`): el historial registra también
  `global_discount2_type`, `global_discount2_value`, `global_discount2_amount` y
  `global_discount2_reason`. La reversión de factura al borrador/cancelar sigue
  restaurando el producto y el log conserva ambos descuentos.
- Interfaz y PDF: bloque **Descuento global 2 de compra** debajo del global 1 en
  `views/purchase_views.xml` y `views/account_move_views.xml`, con botones
  `action_apply_global_discount2` y `action_remove_global_discount2`; fila
  **Descuento global 2** en `views/report_templates.xml` para OC y factura.
- `__manifest__.py`: versión `19.0.8.0.0`. No requirió migración de datos: los
  campos nuevos quedan en cero/False en los registros existentes y el descuento
  global 1 conserva su comportamiento.

### 41.2 Pruebas en base de prueba

- En `motorboxes_sim_disbattery` se ejecutó la suite completa con
  `-u product_custom_margin --test-enable --test-tags /product_custom_margin`:
  **90 pruebas, 0 fallos, 0 errores** (incluye 7 pruebas nuevas del global 2 en
  `tests/test_purchase_margin.py`):
  - `40 % + 4 % = 42,4 %` en OC, idempotencia y quitar cada global conservando
    el otro.
  - Línea 10 % + global 40 % + global 4 % = 48,16 %, pendiente bloquea
    confirmación y `supplierinfo` guarda 10 %.
  - Reescritura del descuento de línea recombina ambos globales.
  - Monto fijo secuencial en dos líneas, redistribución al quitar/reponer el
    global 1 y rechazo cuando el monto fijo del global 2 supera la base.
  - Validaciones, pendientes, estados no editables y límite para no gerentes.
  - Factura directa con IVA de compra: base e IVA bajan, validación bloqueada
    por pendientes, log con ambos descuentos y reversión al borrador.
  - Herencia OC → factura sin doble aplicación y cambio/quitado en factura.
  - Campos/botones en vistas y filas en plantillas PDF de OC y factura.

### 41.3 Respaldo y despliegue en producción

- Respaldo previo de producción:
  `C:\odoo\backups\motorboxes_pre_19.0.8.0.0_20261225_142113.dump`
  (`pg_dump -Fc`, 7.347.973 bytes, verificado con `pg_restore -l`).
- Se detuvo `odoo-server-19.0`, se actualizó `product_custom_margin` en
  `motorboxes` y se reinició el servicio.
- Logs: `C:\odoo\backups\deploy_19.0.8.0.0_20261225.log`,
  `C:\odoo\backups\upgrade_product_custom_margin_19.0.8.0.0_20261225.log`,
  `C:\odoo\backups\verify_global2_prod_20261225.log` y
  `C:\odoo\backups\deploy_19.0.8.0.0_status.txt` (`SUCCESS`).

### 41.4 Verificación en producción

- `ir_module_module`: `product_custom_margin` en `installed`, versión
  `19.0.8.0.0`.
- Servicio `odoo-server-19.0` en ejecución, puerto `8069` escuchando y
  `http://localhost:8069/web/login` respondió HTTP 200.
- Verificación funcional en `motorboxes` dentro de una transacción revertida
  (`rollback`): OC temporal con precio 100, global 1 `40 %` y global 2 `4 %` →
  descuento de línea `42,4 %` (no `44 %`), costo/subtotal/total `57,6`, ambos
  pendientes en `False`; al quitar el global 1 quedó `4 %`; al quitar el global
  2 quedó `0 %` y costo `100`. La transacción se revirtió y se comprobó que no
  quedaron OC, producto ni logs de la prueba.
- `P00054` conserva sus importes `218,46 / 33,94 / 252,40`.
- Reversibilidad: cada descuento global se puede quitar por separado desde la
  OC o factura en borrador; para revertir el despliegue completo se cuenta con
  el respaldo previo de base de datos y los logs del despliegue.

---

## 42. Restauración exacta de costo y precio escritos y prueba de P00059 (`19.0.9.0.0`, 2026-12-25)

### 42.1 Diagnóstico

- La prueba de `P00059` en la copia `motorboxes_p00059_test` confirmó que
  `40 % + 4 %` deja el total en **232,51** (coincide con el valor esperado) y que
  al quitar ambos descuentos las 38 líneas vuelven a `403,67` sin diferencias.
- Sin embargo, una prueba adicional con factura directa detectó un hueco: con
  `price_unit = 100`, costo editado `80` y precio de venta `150`, al aplicar
  `40 + 4` el costo pasaba a `57,6` (`100 × 0,576`, no `80 × 0,576 = 46,08`) y
  al quitar ambos volvía a `100`, no a `80`. La causa era que la aplicación y
  la restauración recalculaban desde `price_unit` / fórmulas en vez de conservar
  el costo y el precio de venta escritos en la línea. En `P00059` no se notaba
  porque en esa OC el costo escrito coincide con `price_unit`.
- También se observó que un precio de venta con más de dos decimales
  (`150,125`) se redondea a `150,13` al escribirlo, por la precisión de moneda
  existente en el cálculo de la línea; al aplicar/quitar globales ya no se
  agrega ningún redondeo adicional.

### 42.2 Corrección (versión `19.0.9.0.0`)

- Se agregaron campos de línea (en `purchase.order.line` y `account.move.line`
  vía `models/margin_mixin.py`):
  `margin_global_discount_base_cost_usd`,
  `margin_global_discount_base_sale_price_usd` y
  `margin_global_discount_base_saved`.
- Al aplicar cualquiera de los dos descuentos globales, la línea guarda el
  costo y el precio de venta escritos antes de los descuentos y calcula el
  costo aplicando solo el factor global (`(1 − g1) × (1 − g2)`). El precio de
  venta no se modifica al aplicar los descuentos. Al quitar el último global se
  restauran exactamente los valores guardados y se limpia la marca
  `margin_global_discount_base_saved`; si queda el otro global, se recalcula
  desde esa misma base conservando el descuento restante.
- Si el usuario edita costo o precio de venta mientras hay globales aplicados,
  `_margin_refresh_global_discount_base` actualiza la base guardada para que al
  quitar los globales se restaure lo último escrito.
- La factura heredada de OC copia también la base original en
  `purchase_order_line._prepare_account_move_line`, de modo que quitar
  descuentos en la factura restaura el costo/precio escritos en la OC.
- Se agregaron dos pruebas de regresión en `tests/test_purchase_margin.py`:
  factura directa con costo escrito distinto del `price_unit` (80 vs 100) y OC
  con factura heredada, verificando aplicación, quitado en ambos órdenes y
  restauración exacta del costo, precio de venta y % de ganancia.

### 42.3 Pruebas en base de prueba

- `motorboxes_sim_disbattery`, suite completa con
  `-u product_custom_margin --test-enable --test-tags /product_custom_margin`:
  **92 pruebas, 0 fallos, 0 errores**.
- `motorboxes_p00059_test` actualizada y probada con `rollback`:
  - `P00059` original: `403,67 / 0,00 / 403,67`.
  - Global 1 `40 %`: `242,20`.
  - Global 1 `40 %` + global 2 `4 %`: **`232,51`** exacto en cabecera.
  - Quitar global 2 deja `40 %` (`242,20`); quitar global 1 deja `0 %` y
    restaura `403,67` con **0 diferencias** en costo, precio de venta, ganancia,
    subtotal, descuento y `price_unit` en las 38 líneas.
  - Reaplicar y quitar en orden inverso (quitar 1 deja `4 % = 387,52`; luego
    quitar 2 restaura `403,67`) y aplicar en orden inverso (`4 %` y luego
    `40 %` → `232,51`) también restauran exactamente.
  - El caso de factura directa con costo escrito `80` y `price_unit = 100`
    ahora aplica `46,08` con `40 + 4` y al quitar ambos vuelve a `80` (no a
    `100`).
- Nota de redondeo: la cabecera de `P00059` con `40 + 4` queda en `232,51`
  (cálculo global de impuestos con `round_globally`), mientras la suma de
  `price_subtotal` redondeados por línea es `232,47`. Es el comportamiento
  estándar de Odoo con `round_globally`; `P00054` en producción muestra el mismo
  fenómeno (`218,46` en cabecera frente a `218,45` en la suma de subtotales de
  líneas). `_amount_all` recalcula `232,51` de forma estable.
- En la copia `motorboxes_p00059_test` se dejó `P00059` en borrador con
  `40 + 4` aplicado y total `232,51` como evidencia; la base de producción
  `motorboxes` no fue modificada por esta prueba.

### 42.4 Respaldo y despliegue en producción

- Respaldo previo de producción:
  `C:\odoo\backups\motorboxes_pre_19.0.9.0.0_20261225_144304.dump`
  (`pg_dump -Fc`, 7.356.896 bytes, verificado con `pg_restore -l`).
- Se detuvo `odoo-server-19.0`, se actualizó `product_custom_margin` en
  `motorboxes` a `19.0.9.0.0` y se reinició el servicio.
- Logs: `C:\odoo\backups\deploy_19.0.9.0.0_20261225.log`,
  `C:\odoo\backups\upgrade_product_custom_margin_19.0.9.0.0_20261225.log`,
  `C:\odoo\backups\verify_p00059_prod_20261225.log` y
  `C:\odoo\backups\deploy_19.0.9.0.0_status.txt` (`SUCCESS`).

### 42.5 Verificación en producción

- `ir_module_module`: `product_custom_margin` en `installed`, versión
  `19.0.9.0.0`; los tres campos nuevos existen en `purchase.order.line` y
  `account.move.line`.
- Servicio `odoo-server-19.0` en ejecución, puerto `8069` escuchando y
  `http://localhost:8069/web/login` respondió HTTP 200.
- Verificación funcional en `motorboxes` dentro de una transacción revertida
  (`rollback`): `P00059` con `40 %` → `242,20`, con `40 + 4 %` → **`232,51`**;
  al quitar ambos vuelve a `403,67` con **0 diferencias** en las 38 líneas
  (costo, precio de venta, ganancia, subtotal, descuento y `price_unit`); el
  camino inverso también restaura exactamente. La transacción se revirtió y se
  comprobó que `P00059` sigue en borrador con `403,67 / 0,00 / 403,67` y sin
  líneas con descuento ni base guardada.
- `P00054` conserva sus importes `218,46 / 33,94 / 252,40`, sin globales
  aplicados ni bases guardadas.
- Reversibilidad: cada descuento global se puede quitar por separado desde la
  OC o factura en borrador; para revertir el despliegue completo se cuenta con
  el respaldo previo de base de datos y los logs del despliegue.

### 42.6 Archivos modificados

- `models/margin_mixin.py`
- `models/purchase_order_line.py`
- `tests/test_purchase_margin.py`
- `__manifest__.py` (versión `19.0.9.0.0`)
- `CAMBIOS.md`
- `README.md`

## 43. Evitar encabezado repetido en Solicitud de cotización y Orden de compra (2026-12-25)

### 43.1 Causa

- `purchase_stock` hereda `purchase.report_purchasequotation_document` y
  `purchase.report_purchaseorder_document` y, cuando la orden no tiene
  `dest_address_id`, define `information_block` con la dirección del almacén
  (`picking_type_id.warehouse_id.name` y `warehouse_id.partner_id`).
- En `motorboxes` el almacén `WH` tenía el nombre por defecto `My Company` y su
  `partner_id` era el mismo de la compañía (`MOTORBOXES, C.A.`), por lo que el
  bloque "Dirección de envío" repetía nombre, dirección y teléfono ya impresos
  en el encabezado de `web.external_layout_standard`.

### 43.2 Solución

- Se agregaron las vistas heredadas
  `report_purchasequotation_document_hide_duplicate_shipping` (sobre
  `purchase_stock.report_purchasequotation_document`) y
  `report_purchaseorder_document_hide_duplicate_shipping` (sobre
  `purchase_stock.report_purchaseorder_document`) en
  `views/report_templates.xml`.
- El `t-set="information_block"` del bloque de respaldo de `purchase_stock` solo
  se ejecuta si el contacto del almacén es distinto al de la compañía y su
  dirección también es distinta. Si comparten contacto o dirección, el bloque
  no se imprime y el documento conserva únicamente el encabezado del layout.
- La dirección de entrega explícita (`dest_address_id`) no se modifica.

### 43.3 Despliegue y verificación

- Versión `19.0.9.0.1`; respaldo previo:
  `C:\odoo\backups\motorboxes_pre_19.0.9.0.1_20261225_145859.dump`.
- Actualización de `product_custom_margin` en `motorboxes` sin errores; el
  servicio `odoo-server-19.0` recargó el registro tras la señalización en base
  de datos.
- Prueba en la copia `motorboxes_report_test` y en producción (transacción
  revertida): `P00059` (Solicitud de cotización) y `P00054` (Orden de compra)
  muestran una sola vez `MOTORBOXES`, la dirección y el teléfono, sin el bloque
  "Dirección de envío". Al simular un almacén con dirección distinta, el bloque
  vuelve a mostrarse.
- Archivos modificados: `views/report_templates.xml`, `__manifest__.py`
  (versión `19.0.9.0.1`), `CAMBIOS.md`, `README.md`.

---

## 44. Addon `product_catalog_ux`: Precio con impuesto y búsqueda POS flexible (2026-12-26)

### 44.1 Solicitud y alcance

1. En la vista previa (kanban) de productos de Inventario, Compras y POS,
   mostrar `Precio` y `Precio con impuesto`; la captura de ejemplo muestra
   `ACEITE DAUER DEXRON III LT`, `Precio: $ 12,00` y `A la mano: 21,00`.
   La descripción y la línea `A la mano` no se modifican.
2. En el POS, que la búsqueda sea flexible por palabras en cualquier orden:
   `ACEITE SHELL HX7 10W40 SINTETICO 1L` debe encontrarse escribiendo
   `shell 10w40`, `aceite 10w40` o `aceite sintetico` (antes se exigía
   coincidencia contigua y en orden).

### 44.2 Decisión de diseño

- Se creó un addon nuevo independiente, `product_catalog_ux` (versión
  `19.0.1.0.0`), en `C:\odoo\addons\product_catalog_ux`, con dependencias
  `product`, `stock`, `purchase`, `point_of_sale`. No se mezcla con la lógica
  de márgenes de `product_custom_margin`, que no cambia de código ni de versión.
- La "vista previa" de la captura corresponde al kanban de `product.template`
  (vista 517 + herencia de `stock` 743), compartido por las acciones de
  productos de Inventario (282), POS (566) y Compras. Heredarlo cubre los tres
  módulos; también se hereda el kanban de variantes `product.product` (476).
- Quedan fuera de alcance el catálogo de productos dentro de una Orden de
  Compra (`product_kanban_catalog`) y las tarjetas/popup del POS; el popup del
  POS ya muestra precio sin/con impuesto.

### 44.3 Implementación

- `models/product_template.py`: campo calculado `price_with_tax` (Float,
  `digits="Product Price"`), con
  `taxes_id._filter_taxes_by_company(env.company).compute_all(price,
  currency, quantity=1.0, product=template)["total_included"]`. Respeta
  impuestos de la compañía activa, productos exentos o sin impuesto (devuelve
  el mismo precio) e impuestos incluidos en el precio.
- `models/product_product.py`: `price_with_tax` de la variante usando
  `lst_price` (incluye extra de variante) y la lógica de la plantilla.
- `views/product_views.xml`:
  - Herencia de `product.product_template_kanban_view`: inserta
    `<div class="o_product_kanban_price_with_tax">Precio con impuesto:
    <field name="price_with_tax" widget="monetary" .../></div>` después del
    `<span>` de `list_price` y antes de la línea `A la mano` (orden final:
    `Precio` → `Precio con impuesto` → `A la mano` → propiedades).
  - Herencia de `product.product_kanban_view`: agrega `currency_id` al kanban,
    convierte `lst_price` a widget monetario e inserta el mismo bloque después.
  - La etiqueta `Precio con impuesto:` es texto literal en la vista (empresa en
    español).
- `static/src/app/utils/product_search.js`: `getProductSearchTokens` normaliza
  la consulta (minúsculas, sin acentos, sin espacios sobrantes) y
  `matchProductsBySearchTokens` exige que todas las palabras estén en
  `product.searchString` sin importar orden ni contigüidad. Ordena primero los
  que contienen la frase completa en el nombre, luego por cantidad de palabras
  en el nombre, posición de la primera palabra y nombre; con una sola palabra
  conserva la prioridad original del POS.
- `static/src/app/services/pos_store_search.js`: `patch` sobre
  `PosStore.prototype.getProductsBySearchWord` para usar la búsqueda por tokens.
- `__manifest__.py`: assets en `point_of_sale._assets_pos` (código) y
  `web.assets_unit_tests` (prueba JS); `data`: `views/product_views.xml`.

### 44.4 Pruebas en base de prueba (`motorboxes_sim_disbattery`)

- Instalación y upgrade de `product_catalog_ux`: sin errores; las herencias de
  vistas de plantilla y variante compilan.
- Python (`tests/test_product_catalog_ux.py`, 6 métodos): IVA 16 % (100 → 116),
  exento/sin impuesto (12 → 12), impuesto incluido (116 → 116), extra de
  variante (110 con IVA → 127,6), cadena kanban de plantilla (orden Precio →
  Precio con impuesto → A la mano) y kanban de variante.
  Comando `--test-enable --test-tags "/product_catalog_ux,/product_custom_margin"`:
  **98 pruebas, 0 fallos, 0 errores** (`product_catalog_ux` 8 según estadística
  de Odoo; `product_custom_margin` 96, sin regresiones).
- JavaScript/Hoot (`static/tests/product_search.test.js`, 8 pruebas, 17
  aserciones): normalización de tokens, `shell 10w40`, `aceite 10w40`,
  mayúsculas/acentos y orden invertido, `aceite sintetico`, exigencia de todas
  las palabras, consulta vacía, orden de resultados, prioridad de una sola
  palabra y llamada real a `PosStore.prototype.getProductsBySearchWord`
  parcheado. Resultado: **Passed 8 tests (17 assertions)**, 0 fallos.
  Se ejecutó con el runner `WebSuite.test_unit_desktop` filtrando
  `[@product_catalog_ux/product_search]`; requirió `websocket-client` instalado
  en un directorio temporal vía `PYTHONPATH` y usar temporalmente un usuario
  `admin/admin` en la base de prueba, restaurando login y contraseña originales
  al terminar.
- Datos de prueba: `ACEITE DAUER DEXRON III LT` (id 74 en prueba, precio 7,92
  con IVA 16 % → 9,19) y `ACEITE SHELL HX7 10W40 SINTETICO 1L` (17,00 con IVA
  16 % → 19,72). En producción los impuestos de esos productos son distintos
  (ver 30.6).

### 44.5 Respaldo y despliegue en producción

- Respaldo previo de producción con `pg_dump -Fc`:
  `C:\odoo\backups\motorboxes_pre_product_catalog_ux_20261226_152339.dump`
  (7.389.699 bytes, verificado con `pg_restore -l`, 12.501 entradas de TOC).
- Instalación limpia del addon el 2026-12-26:
  `odoo-bin -c "C:\Program Files\Odoo 19.0.20261023\server\odoo.conf"
  -d motorboxes -i product_catalog_ux --stop-after-init --no-http`
  (código de salida 0, log
  `C:\odoo\backups\install_product_catalog_ux_20261226_152404.log`). El addon
  no tiene datos previos que migrar ni campos almacenados.
- El servicio `odoo-server-19.0` (puerto 8069) recargó el registro tras la
  señalización en base de datos; no fue necesario reiniciarlo.

### 44.6 Verificación en producción (`motorboxes`)

- `ir_module_module`: `product_catalog_ux` en estado `installed`, versión
  `19.0.1.0.0`; `product_custom_margin` sigue en `19.0.9.0.1` `installed`.
- Campos `price_with_tax` presentes en `product.template` y `product.product`.
- `ACEITE DAUER DEXRON III LT` (id 74): `list_price = 12,00`, impuesto
  `0% EXEMPT` → `price_with_tax = 12,00` (variante 12,00), igual que la captura.
  `ACEITE SHELL HX7 10W40 SINTETICO 1L` (id 38): `17,00` con `0% EXEMPT` →
  `17,00` en producción. `PEGATANKE TRANSPARENTE 34G` (id 10): `8,62` con IVA
  16 % → `10,00`.
- Vistas kanban compiladas en `es_VE`: contienen `list_price`/`lst_price`,
  `price_with_tax`, la etiqueta `Precio con impuesto:` y `qty_available`; el
  orden es `Precio` → `Precio con impuesto` → `A la mano`. La vista de
  variantes incluye `currency_id` y ambos precios con widget monetario.
- Bundle `point_of_sale._assets_pos`: incluye
  `/product_catalog_ux/static/src/app/services/pos_store_search.js` y
  `/product_catalog_ux/static/src/app/utils/product_search.js`.
- Las acciones de productos de Inventario (282) y POS (566) conservan
  `kanban` como primer modo de vista; Compras usa el mismo kanban de
  `product.template`.
- Servicio en ejecución: `GET http://localhost:8069/web/login?db=motorboxes`
  respondió HTTP 200 tras recargar el registro (`Reloading the model registry
  after database signaling`, `Registry loaded in 0.762s`), y
  `GET /product_catalog_ux/static/src/app/utils/product_search.js` respondió
  HTTP 200 con `matchProductsBySearchTokens`. Sin errores en el log del
  servicio por estos cambios.
- Script de verificación:
  `C:\Users\MOTORBOXES\AppData\Local\Temp\opencode\pcm_sim\verify_prod_catalog_ux.py`
  (solo lectura, termina con `rollback`).

### 44.7 Reversibilidad

- El addon no guarda datos: `price_with_tax` es calculado y no almacenado.
- Para desinstalarlo: `odoo-bin -c <odoo.conf> -d motorboxes --stop-after-init
  --no-http` con `-u product_catalog_ux` y desinstalación desde Aplicaciones,
  o eliminar el módulo; para revertir por completo el despliegue se restaura el
  respaldo previo `motorboxes_pre_product_catalog_ux_20261226_152339.dump`
  (deteniendo el servicio antes de restaurar) y se elimina la carpeta
  `C:\odoo\addons\product_catalog_ux`.
- En el POS, quitar el addon revierte la búsqueda a la coincidencia contigua
  original sin cambios de datos.

### 44.8 Archivos creados / modificados

- Nuevo addon `C:\odoo\addons\product_catalog_ux`:
  `__init__.py`, `__manifest__.py`, `README.md`,
  `models/__init__.py`, `models/product_template.py`,
  `models/product_product.py`, `views/product_views.xml`,
  `static/src/app/utils/product_search.js`,
  `static/src/app/services/pos_store_search.js`,
  `static/tests/product_search.test.js`,
  `tests/__init__.py`, `tests/test_product_catalog_ux.py`.
- Documentación: `CAMBIOS.md` (esta sección) y `README.md` (lista de addons).
  `product_custom_margin` no cambia de código ni de versión.

## 45. Botón `Consulta de precio` en el POS (`product_catalog_ux` 19.0.1.1.0, 2026-12-26)

### 45.1 Solicitud y alcance

- Agregar en la barra superior del POS un botón `Consulta de precio` que abra
  un popup de solo consulta con búsqueda flexible por palabras en cualquier
  orden, precio sin IVA y precio con IVA de cada resultado, y un botón
  `Agregar` para añadir el producto al pedido actual.
- La etiqueta `Consulta de precio` fue confirmada por el usuario. El usuario
  indicó que no usa listas de precios; si el pedido actual tiene lista de
  precios o posición fiscal, el popup las respeta; si no, muestra el precio de
  lista del producto.

### 45.2 Decisión de diseño e implementación

- Se mantiene el addon independiente `product_catalog_ux`, ahora versión
  `19.0.1.1.0`; `product_custom_margin` no cambia de código ni de versión.
- `static/src/app/components/navbar/price_query_navbar.xml`: hereda
  `point_of_sale.Navbar` (`t-inherit-mode="extension"`) e inserta el botón
  antes de `<Input>` (`xpath expr="//Input" position="before"`), visible con
  `t-if="pos.showSearchButton()"`, icono `fa fa-fw fa-tag`, texto `Consulta de
  precio` solo si `!ui.isSmall` y clase `.o_price_query_btn`. El botón abre el
  popup mediante `patch(Navbar.prototype, { openPriceQuery() { ... } })` en
  `price_query_navbar.js`.
- `static/src/app/utils/price_query.js`:
  - `searchPriceQueryProducts(pos, query, limit=50)` reutiliza la búsqueda
    flexible del POS (`pos.getProductsBySearchWord`, ya parcheada por el paso
    2) sobre los `product.template` del POS, aplica
    `pos.filterExcludedProducts`, limita a 50 resultados e informa
    `total`/`truncated`.
  - `getPriceQueryDetails(product, { pricelist, fiscalPosition })` usa
    `product.getComboTaxDetails` para combos y `product.getTaxDetails` para el
    resto, pasando la lista de precios y la posición fiscal del pedido si
    existen. Devuelve `total_excluded_currency`/`total_included_currency` (con
    respaldo en `total_excluded`/`total_included`).
- `price_query_popup.js` / `.xml` / `.scss`: `PriceQueryPopup` basado en
  `Dialog`, título `Consulta de precio`, foco automático en el buscador,
  estado reactivo `searchWord`, resultados y precios memoizados por consulta,
  formato con `pos.env.utils.formatCurrency`, precios `Precio sin IVA:` /
  `Precio con IVA:` (`.o_price_query_price_excl` /
  `.o_price_query_price_incl`), aviso de truncado, mensajes `Escriba para
  buscar un producto` y `No se encontraron productos`, y botón `Cerrar`.
  Cada resultado muestra `Agregar` (`.o_price_query_add`), que llama
  `pos.addLineToCurrentOrder({ product_tmpl_id: product }, {})`; si se crea la
  línea cierra el popup y, si el producto tiene productos opcionales, abre
  `OptionalProductPopup`. Si no hay línea no cierra; los errores se notifican
  como `danger`.
- `__manifest__.py`: versión `19.0.1.1.0`, descripción y resumen ampliados.
  El glob de assets `product_catalog_ux/static/src/**/*` ya incluye los nuevos
  archivos JS/XML/SCSS.

### 45.3 Pruebas en base de prueba (`motorboxes_sim_disbattery`)

- Hoot (`static/tests/price_query.test.js`, 5 pruebas nuevas, más las 8 de
  `product_search.test.js`): **13 pruebas, 58 aserciones, 0 fallos** con
  `--test-tags "/web:WebSuite.test_unit_desktop[@product_catalog_ux]"` (sin
  `-u`; con `-u` Odoo no carga las pruebas del módulo).
  - `getPriceQueryDetails`: 100 + 15 % → 100/115; 100 + 25 % → 100/125; con
    lista de precios fija de 3,00 → 3,00/3,75; impuesto incluido 300 con 15 %
    → 260,87/300,00.
  - `searchPriceQueryProducts`: consulta vacía, `chair wood` → `Wood chair` /
    `Free Product - Wood chair`, `included tax` → `Tax Included Product`,
    exclusión de producto especial y no disponible, y truncado con límite 1.
  - Popup: busca `included tax`, muestra `$ 260.87` sin IVA y `$ 300.00` con
    IVA, busca `chair wood` (2 resultados), avisa `No se encontraron
    productos` y cierra.
  - Agregar: inserta el producto 24 (`Tax Included Product`) como línea del
    pedido actual en cantidad 1 y cierra el popup; también se verificó desde
    el navbar real montado con `setupAndMountPosApp()`.
- Para ejecutar Hoot fue necesario activar temporalmente `en_US` en la base de
  prueba (los datos mock del POS usan `lang: "en_US"`) y usar temporalmente un
  usuario `admin/admin`; al terminar se restauraron `en_US` inactivo, el login
  `motorboxesca@gmail.com` y su hash original.
- Python (`--test-enable --test-tags "/product_catalog_ux,/product_custom_margin"`):
  **98 pruebas, 0 fallos, 0 errores** (sin regresiones en
  `product_custom_margin`).

### 45.4 Respaldo y despliegue en producción (`motorboxes`)

- Respaldo previo con `pg_dump -Fc`:
  `C:\odoo\backups\motorboxes_pre_catalog_ux_19.1.1.0_20261226_163515.dump`
  (7.386.723 bytes, 12.501 entradas TOC verificadas con `pg_restore -l` en
  `motorboxes_pre_catalog_ux_19.1.1.0_20261226_163515.toc.txt`).
- Versiones previas: `product_catalog_ux` `19.0.1.0.0` y
  `product_custom_margin` `19.0.9.0.1`, ambas `installed`.
- Actualización del 2026-12-26:
  `odoo-bin -c "C:\Program Files\Odoo 19.0.20261023\server\odoo.conf"
  -d motorboxes -u product_catalog_ux --stop-after-init --no-http
  --logfile C:\odoo\backups\upgrade_product_catalog_ux_19.0.1.1.0_20261226_163515.log`
  (código de salida 0; `Module product_catalog_ux loaded in 0.49s`, 99 módulos
  cargados, sin errores).
- El servicio `odoo-server-19.0` (puerto 8069) recargó el registro tras la
  señalización en base de datos (`Registry loaded in 0.345s`); no fue
  necesario reiniciarlo.

### 45.5 Verificación en producción

- `ir_module_module`: `product_catalog_ux` `installed` `19.0.1.1.0`;
  `product_custom_margin` sigue `installed` `19.0.9.0.1`.
- `ir.qweb._get_asset_content("point_of_sale._assets_pos")` incluye los 8
  archivos del addon: `price_query_navbar.js/.xml`,
  `price_query_popup.js/.xml/.scss`, `price_query.js`, `pos_store_search.js`
  y `product_search.js`.
- Precios verificados contra `compute_all` de impuestos:
  `ACEITE DAUER DEXRON III LT` (id 74) 12,00 con `0% EXEMPT` → 12,00/12,00;
  `ACEITE SHELL HX7 10W40 SINTETICO 1L` (id 38) 17,00 con `0% EXEMPT` →
  17,00/17,00; `PEGATANKE TRANSPARENTE 34G` (id 10) 8,62 con IVA 16 % →
  8,62/10,00. Los valores de `price_with_tax` siguen coincidiendo.
- `GET http://localhost:8069/web/login?db=motorboxes` respondió HTTP 200 tras
  la recarga; los archivos nuevos `price_query.js`, `price_query_popup.js` y
  `price_query_navbar.xml` respondieron HTTP 200; sin errores en el log del
  servicio por estos cambios.
- Script de verificación (solo lectura, termina con `rollback`):
  `C:\Users\MOTORBOXES\AppData\Local\Temp\opencode\pcm_sim\verify_prod_catalog_ux_1110.py`.

### 45.6 Reversibilidad

- El addon no agrega campos almacenados ni datos: la consulta de precio y sus
  precios se calculan en el POS. Para revertir el despliegue completo se
  detiene el servicio, se restaura el respaldo
  `motorboxes_pre_catalog_ux_19.1.1.0_20261226_163515.dump` y se elimina la
  carpeta `C:\odoo\addons\product_catalog_ux`; también puede desinstalarse el
  módulo desde Aplicaciones y retirar los archivos nuevos.
- La actualización solo cambia la versión registrada del módulo y las vistas
  ya heredadas del paso 1; no modifica datos de productos, impuestos, pedidos
  ni `product_custom_margin`.

### 45.7 Archivos creados / modificados

- Nuevos en `C:\odoo\addons\product_catalog_ux`:
  `static/src/app/utils/price_query.js`,
  `static/src/app/components/navbar/price_query_navbar.js`,
  `static/src/app/components/navbar/price_query_navbar.xml`,
  `static/src/app/components/popups/price_query_popup/price_query_popup.js`,
  `static/src/app/components/popups/price_query_popup/price_query_popup.xml`,
  `static/src/app/components/popups/price_query_popup/price_query_popup.scss`,
  `static/tests/price_query.test.js`.
- Modificados: `__manifest__.py`, `README.md` y `CAMBIOS.md` (esta sección
  y la lista de addons del `README.md` raíz).
