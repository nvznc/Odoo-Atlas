# Atlas Formatos - Punto de venta

Puente entre **Atlas Formatos** y el **Punto de Venta** de Odoo 19 Community
para el ticket POS no fiscal.

- **Versión:** `19.0.1.3.0`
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
2. Ajuste cabecera (título y subtítulo), pie, visibilidad de «Powered by Odoo»,
   color de acento, color de texto, tipografía y tamaño. La vista previa usa
   datos de ejemplo y el mismo contrato visual que el recibo OWL.
3. Pulse **Publicar**.
4. Opcionalmente, en **Punto de venta → Configuración → Formato de ticket POS
   (Atlas)** seleccione el formato. Si se deja vacío, se usa el formato
   publicado de mayor prioridad de la compañía.
5. Recargue los datos del POS o abra una sesión nueva para descargar el layout.

## 3. Funcionamiento

- El POS consulta `pos.config.get_atlas_receipt_layout` al cargar los datos del
  servidor. El layout publicado se guarda en `localStorage` por punto de venta
  para conservar el formato si el POS queda sin conexión.
- El layout solo contiene opciones validadas: textos, booleanos, colores
  hexadecimales, tipografía de lista blanca, `font_stack` derivado de esa lista
  y tamaño entero entre 8 y 16.
- La extensión OWL de `point_of_sale.OrderReceipt` aplica en el recibo:
  - borde superior con el color de acento;
  - color de texto, familia tipográfica y tamaño;
  - cabecera adicional antes de `ReceiptHeader`, con título en color de acento;
  - pie adicional después de `after-footer`;
  - ocultación del sello de Odoo si se configura.
- `receipt_layout.js` normaliza los layouts antes de usarlos: completa valores
  por defecto para layouts antiguos guardados en `localStorage` y descarta
  colores, tipografías, tamaños u objetos inválidos. La vista previa y el recibo
  OWL consumen el mismo `font_stack`, `font_size`, `text_color`, `accent_color`
  y `objects`.
- **Etiquetas del ticket (`objects`):** el perfil POS guarda para diez
  etiquetas del cuerpo (`receipt`, `date`, `cashier`, `pos_config`, `product`,
  `amount`, `subtotal`, `tax`, `total`, `change`) su texto, visibilidad y
  desplazamiento X/Y validado entre -120 y 120 px. La vista previa permite
  seleccionar, editar, arrastrar, mover, ocultar/eliminar y restablecer cada
  etiqueta. En el recibo OWL real se aplican texto, visibilidad y
  desplazamiento a las etiquetas equivalentes **Subtotal**, **Total** y
  **Cambio**; el resto de etiquetas de la maqueta de vista previa se conserva
  como contrato visual ampliable.
- La plantilla OWL del recibo usa expresiones JavaScript puras (`&&`, `!`) y
  los helpers `atlasReceiptStyle`, `atlasObjectText` y `atlasObjectStyle` del
  parche de `OrderReceipt`, evitando palabras clave Python (`not`, `and`) que
  OWL compila como JavaScript inválido.
- El editor mantiene una marca explícita de cambios pendientes
  (`draftRevision`) para que Guardar y Publicar se activen también al editar
  objetos anidados del spec.
- **Aislamiento fiscal:** `resolveReceiptLayout` devuelve `null` cuando
  `order.veFiscalOutput === "fiscal"`, por lo que el documento fiscal TFHKA no
  recibe los estilos de Atlas. El ticket térmico no fiscal
  (`order.veFiscalOutput === "thermal"`) sí puede usar el layout no fiscal.
- No se reemplaza el cuerpo central del recibo.

### 3.1 Matriz de compatibilidad OWL

| Addon | Herencia sobre `OrderReceipt` | Nodos que modifica | Efecto del layout Atlas |
|---|---|---|---|
| `point_of_sale` | Plantilla base | `.pos-receipt`, `ReceiptHeader`, `after-footer`, `footer-powered-by` | Estilos en raíz, cabecera/pie aditivos y sello |
| `pos_bcv_multi_currency` | `order_receipt.xml` extensión | Después de `receipt-total`, dentro de `paymentlines`, después de `receipt-change` | Intacto; no se reemplaza el cuerpo |
| `pos_ve_fiscal` | `order_receipt_patch.js` y `thermal_receipt.xml` | `doesAnyOrderlineHaveTaxLabel`, dentro de `.pos-receipt`, atributo de `.pos-receipt-taxes` | Intacto; el documento fiscal queda excluido y el térmico no fiscal permitido |
| `pos_kitchen_direct_print` | No hereda `OrderReceipt` | — | Sin cambios |

- **La emisión fiscal TFHKA no se toca.** El editor aplica solo al ticket no
  fiscal, a la vista previa HTML y al render OWL no fiscal; ningún archivo de
  `pos_ve_fiscal` ni `pos_bcv_multi_currency` se modifica.

## 4. Pruebas

```bash
odoo-bin server -c odoo.conf -d MI_BASE \
  --test-enable --test-tags=/atlas_report_studio_pos \
  --stop-after-init --log-level=test
```

Cubre disponibilidad del perfil en el editor, publicación y entrega del layout,
edición sin publicar, selección explícita por POS, prioridad, archivo,
desactivación de secciones, límites de texto, escape de la vista previa,
sanitización del payload (`font_stack`, tamaño, colores y `objects`), edición
directa de etiquetas en la vista previa (texto, arrastre, movimiento,
visibilidad y guardado), paridad tipográfica de la vista previa y contrato
estático de la plantilla OWL con aislamiento fiscal.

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
- El layout no reemplaza el cuerpo central del recibo ni rediseña líneas,
  impuestos, pagos o totales; eso queda para un renderer OWL propio coordinado
  con los addons que heredan `OrderReceipt`.
- El layout no se aplica al documento fiscal TFHKA (`veFiscalOutput ===
  "fiscal"`). El ticket térmico no fiscal sí puede personalizarse.
