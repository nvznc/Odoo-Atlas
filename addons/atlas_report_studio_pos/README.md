# Atlas Formatos - Punto de venta

Puente entre **Atlas Formatos** y el **Punto de Venta** de Odoo 19 Community
para el ticket POS no fiscal.

- **Versión:** `19.0.1.0.0`
- **Licencia:** LGPL-3
- **Dependencias:** `atlas_report_studio`, `point_of_sale`
- **Repositorio:** <https://github.com/nvznc/Odoo-Atlas>

No contiene código, XML, assets ni nombres internos de Odoo Enterprise.

## 1. Instalación

1. Instale primero `atlas_report_studio`.
2. Copie `atlas_report_studio_pos` al `addons_path`.
3. Actualice la lista de aplicaciones e instale **Atlas Formatos - Punto de
   venta**.

```bash
odoo-bin server -c odoo.conf -d MI_BASE \
  -i atlas_report_studio,atlas_report_studio_pos --stop-after-init
```

## 2. Configuración

1. Abra **Atlas Formatos → Editor de formatos** y cree un formato del perfil
   **Ticket de punto de venta (no fiscal)**.
2. Ajuste cabecera (título y subtítulo), pie, visibilidad de «Powered by Odoo»
   y color de acento. La vista previa usa datos de ejemplo.
3. Pulse **Publicar**.
4. Opcionalmente, en **Punto de venta → Configuración → Formato de ticket POS
   (Atlas)** seleccione el formato. Si se deja vacío, se usa el formato
   publicado de mayor prioridad de la compañía.
5. Recargue los datos del POS o abra una sesión nueva para descargar el layout.

## 3. Funcionamiento

- El POS consulta `pos.config.get_atlas_receipt_layout` al cargar los datos del
  servidor. El layout publicado se guarda en `localStorage` por punto de venta
  para conservar el formato si el POS queda sin conexión.
- El layout solo contiene opciones validadas: textos, booleanos y color
  hexadecimal.
- La extensión OWL de `point_of_sale.OrderReceipt` agrega cabecera antes de
  `ReceiptHeader`, pie después de `after-footer`, borde superior de acento y
  oculta el sello de Odoo si se configura.
- No se reemplaza el cuerpo central del recibo. Los nodos que heredan
  `pos_bcv_multi_currency` (totales y pagos en Bs) y `pos_ve_fiscal` (recibo no
  fiscal y modo térmico) siguen presentes.
- **La emisión fiscal TFHKA no se toca.** El editor aplica al ticket no fiscal,
  a la vista previa HTML y al render del recibo OWL usado por la impresión no
  fiscal.

## 4. Pruebas

```bash
odoo-bin server -c odoo.conf -d MI_BASE \
  --test-enable --test-tags=/atlas_report_studio_pos \
  --stop-after-init --log-level=test
```

Cubre disponibilidad del perfil en el editor, publicación y entrega del layout,
edición sin publicar, selección explícita por POS, prioridad, archivo,
desactivación de secciones, límites de texto y escape de la vista previa.

## 5. Limitaciones conocidas

- Es un perfil de **ajustes seguros**: no permite rediseñar libremente la tabla
  de líneas ni los totales del recibo POS. Un rediseño completo requeriría un
  renderer OWL propio y la adaptación coordinada de `pos_bcv_multi_currency`,
  `pos_ve_fiscal` y cualquier otro addon que herede `OrderReceipt`.
- Los cambios publicados se aplican al recargar datos del POS; las pantallas ya
  abiertas mantienen el layout cargado hasta el siguiente inicio de sesión o
  recarga.
- La vista previa del editor es una representación HTML con datos de ejemplo;
  el recibo definitivo lo renderiza Odoo POS en el navegador.
