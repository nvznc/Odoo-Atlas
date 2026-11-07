# Atlas-Odoo-Studio

Editor visual *clean-room* para Odoo 19 Community. Permite modificar modelos,
campos, vistas, menús y permisos sin escribir XML a mano, con previsualización
real de Odoo, arrastrar y soltar y un historial auditable de cada cambio.

- **Versión:** `19.0.1.0.0`
- **Licencia:** LGPL-3
- **Dependencias:** `web`
- **Repositorio:** <https://github.com/nvznc/Odoo-Atlas>

No contiene código, XML, assets ni nombres internos de Odoo Enterprise.

---

## 1. Instalación

1. Copia la carpeta `atlas_odoo_studio` dentro de un directorio de addons
   (`addons_path`).
2. Actualiza la lista de aplicaciones y busca **Atlas-Odoo-Studio**.
3. Instala el módulo.
4. Asigna el grupo **Atlas Studio / Diseñador** a los usuarios que deban usar el
   editor (Ajustes → Usuarios → pestaña de permisos).

También se puede instalar por consola:

```bash
odoo-bin -c odoo.conf -d MI_BASE -i atlas_odoo_studio --stop-after-init
```

## 2. Acceso

- Menú **Atlas Studio → Editor**.
- Botón de la barra superior (systray) visible solo para diseñadores. Abre el
  editor sobre el modelo, tipo de vista y registro actuales; desde una URL
  `/new` no propaga el centinela `new` al renderer.

## 3. Funcionalidad

### 3.1 Editor

- Selector de modelo (hasta 500 modelos no transitorios) y de tipo de vista:
  **Formulario, Lista, Kanban y Búsqueda**.
- Selector de vista base cuando el modelo tiene varias del mismo tipo.
- Barra superior con estado de guardado, versión de la personalización,
  deshacer, rehacer, recargar y guardar.
- Panel izquierdo con los campos del modelo, buscador, filtros «Todos / Sin usar»
  y creación de campos y modelos.
- Panel derecho con tres pestañas: **Propiedades**, **Operaciones** y **XML**.

### 3.2 Previsualización real

- La vista se compila con los renderers reales de Odoo (`form`, `list`,
  `kanban`) además de una previsualización propia de respaldo.
- Modo **Vista previa** y modo **Estructura** (árbol de nodos navegable).
- Interruptores de **campos ocultos** y **chatter**.
- Los valores de los campos se rellenan con una muestra real (`search_read`) y,
  si el editor se abrió sobre un registro, con los datos de ese registro.
- Cada nodo del XML recibe un marcador `data-atlas-node` para poder
  seleccionarlo haciendo clic en la propia vista.

### 3.3 Arrastrar y soltar

- Arrastrar un **tipo de campo** desde la paleta crea el campo donde se suelta.
- Arrastrar un **campo existente** desde el panel izquierdo lo inserta en la
  vista (una sola operación `add_node`).
- Mover un campo dentro de la vista genera las operaciones necesarias
  (`remove_node` + `add_node`) y se puede deshacer.
- Reordenar columnas de una **lista** arrastrando sus cabeceras.
- Reordenar campos de un **kanban** arrastrándolos.
- Indicador visual de inserción (antes / después / dentro) y validación de
  contenedores y hojas para no generar XML inválido.

### 3.4 Crear campos

El diálogo de campo permite:

- Etiqueta visible y nombre técnico (`x_` + slug único).
- Tipos: char, text, html, integer, float, monetary, boolean, date, datetime,
  selection, many2one, one2many, many2many y binary.
- Relación y política `on_delete` para campos relacionales.
- Opciones para campos de selección.
- Moneda para campos monetarios.
- Widget sugerido, requerido y solo lectura.
- Vista previa del XML del campo.

El campo se crea en el servidor con `studio.metadata.service.create_field` y el
editor se recarga conservando la personalización.

### 3.5 Crear modelos (Apps)

Formulario integrado para crear un modelo manual con:

- Nombre técnico `x_sr_*`, descripción y etiqueta.
- Campo `x_name`.
- Vistas `form` y `list`, acción de ventana y menú.
- ACL para el grupo diseñador.
- Campo `x_company_id` obligatorio, regla multi-compañía y defaults por
  compañía.

### 3.6 Botones de cabecera (smart buttons)

- Barra **«Botones de cabecera»** encima del lienzo con **todos** los smart
  buttons del `button_box`, incluidos los que Odoo esconde en el desplegable
  «Más».
- Los botones existentes son de **solo lectura**: se pueden seleccionar e
  inspeccionar, pero no se ejecuta su acción ni se alteran sus atributos.
- Botón **«+»** para crear un botón nuevo:
  - etiqueta,
  - icono (catálogo con buscador),
  - campo relacional agrupado por modelo,
  - aspecto (clásico, primario, éxito, aviso, enlace),
  - vista previa del botón.
- El botón se genera como
  `<button type="object" name="atlas_open_related_record" args="['campo']">`
  con un `<field widget="statinfo">` dentro.
- Los botones nuevos se insertan **al principio** del `button_box` para que
  Odoo no los oculte en «Más».
- Los botones creados por Studio se marcan con las clases
  `o_atlas_studio_button` y `o_atlas_studio_button_<marcador>`:
  - se distinguen con el icono de varita,
  - se pueden **eliminar** (elimina la operación que los creó, con deshacer),
  - se pueden **reordenar** con «Mostrar entre los primeros».
- Los botones originales de la vista siguen bloqueados (icono de candado).

Acción de servidor `atlas_open_related_record` (en `base`):

- `many2one` → abre el formulario del registro relacionado.
- `one2many` / `many2many` → abre la lista filtrada por `[("id", "in", ids)]`.
- Campo inexistente, no relacional o vacío → error de usuario.

### 3.7 Operaciones e historial

Tipos de operación soportados: `add_node`, `set_attribute` y `remove_node`, con
posiciones `inside`, `before`, `after` y `replace`.

- Deshacer / rehacer sobre la lista de operaciones.
- Pestaña **Operaciones** con el detalle de cada cambio.
- Pestaña **XML** con el arch resultante.
- Guardado transaccional que crea o actualiza la vista de extensión de la
  compañía y su personalización (`studio_customization`).
- Rollback que desactiva la extensión sin borrar la vista base.

## 4. Seguridad

- Todas las operaciones RPC exigen el grupo **Atlas Studio / Diseñador**.
- Validación de XPath, nodos, atributos, directivas `t-*`, URLs y dominios en el
  servidor antes de guardar.
- Campos generados y estructurales protegidos (`PROTECTED_FIELDS`,
  `STRUCTURAL_FIELDS`).
- Aislamiento multi-compañía: personalizaciones, extensiones y modelos
  generados llevan `company_id`; las reglas y los defaults se crean junto al
  modelo.
- Auditoría (`studio_audit_log`) con usuario y compañía; el código interno con
  `sudo` puede auditar en nombre de otra compañía.

## 5. Pruebas

Etiquetas: `atlas_studio` (sin navegador) y `atlas_studio_ui` (requiere Chrome o
Chromium y `websocket-client`).

```bash
# Suite completa del addon
odoo-bin -c odoo.conf -d MI_BASE \
  --test-tags=/atlas_odoo_studio --stop-after-init --log-level=test

# Solo pruebas UI (Windows: define ODOO_BROWSER_BIN)
ODOO_BROWSER_BIN=/usr/bin/chromium \
odoo-bin -c odoo.conf -d MI_BASE \
  --test-tags=/atlas_odoo_studio:TestStudioUI \
  --http-port=8199 --gevent-port=8198 --stop-after-init --log-level=test
```

Cobertura:

- `test_studio_metadata.py`: modelos, campos, selección, dominios, `on_delete`,
  ACL, auditoría y aislamiento por compañía.
- `test_studio_views.py`: arch base, extensiones, operaciones, XPath inválido,
  nodos/atributos prohibidos, claves legacy, rollback y acción de smart buttons.
- `test_studio_ui.py`: render del editor, arrastrar y soltar en formulario,
  mover campos, listas y kanban, systray, registro nuevo y creación/eliminación
  de botones de cabecera.

## 6. Limitaciones conocidas

- Odoo pinta un número limitado de smart buttons y envía el resto al desplegable
  «Más». Los botones creados por Studio se insertan primero; los creados antes
  de esta versión pueden requerir «Mostrar entre los primeros».
- El widget `statinfo` no declara soporte para `many2many`: Odoo muestra un
  aviso informativo y pinta el recuento; el botón funciona igualmente.
- La previsualización real depende de los metadatos que devuelve
  `get_editor_data` (`view_fields` y `related_models`); está validada en Odoo 19
  Community.
- La suite UI se excluye del CI estándar porque necesita un navegador.
