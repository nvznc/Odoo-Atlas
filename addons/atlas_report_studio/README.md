# Atlas Formatos

Editor visual y seguro de formatos documentales para **Odoo 19 Community**.
Permite diseñar la presentación de facturas, notas de crédito, presupuestos,
órdenes de venta, solicitudes de cotización y órdenes de compra con vista previa
real, versionado, publicación y rollback, sin escribir QWeb ni código.

- **Versión:** `19.0.1.0.0`
- **Licencia:** LGPL-3
- **Dependencias:** `web`
- **Repositorio:** <https://github.com/nvznc/Odoo-Atlas>

No contiene código, XML, assets ni nombres internos de Odoo Enterprise.

---

## 1. Instalación

1. Copie `atlas_report_studio` dentro de un directorio de addons
   (`addons_path`).
2. Actualice la lista de aplicaciones y busque **Atlas Formatos**.
3. Instale el módulo.
4. Asigne el grupo **Atlas Formatos / Diseñador** a los usuarios que deban
   crear o publicar formatos (Ajustes → Usuarios → pestaña de permisos).

Por consola:

```bash
odoo-bin server -c odoo.conf -d MI_BASE -i atlas_report_studio --stop-after-init
```

El addon principal no depende de Contabilidad, Ventas ni Compras. Los perfiles
certificados se habilitan automáticamente cuando el módulo de origen está
instalado. El perfil de ticket POS se instala con el addon puente
`atlas_report_studio_pos`.

## 2. Acceso

- Menú **Atlas Formatos → Editor de formatos**.
- Menú **Atlas Formatos → Formatos** para la lista y ficha técnica.
- Menú **Atlas Formatos → Auditoría** para el historial de cambios.
- Desde la ficha de un formato: **Abrir editor**, **Publicar**, **Archivar** y
  **Reactivar**.

## 3. Perfiles certificados

| Perfil | Variantes | Acción original | Notas |
|---|---|---|---|
| `account.invoice` | Factura de cliente, factura de proveedor, nota de crédito de cliente, nota de crédito de proveedor | `account.report_invoice_with_payments`, `account.report_invoice` | Conserva totales de impuestos, pagos, saldo pendiente, notas legales y descuento global de `product_custom_margin` |
| `sale.order` | Presupuesto, orden de venta, factura proforma | `sale.report_saleorder`, `sale.report_saleorder_pro_forma` | Presupuesto y orden se distinguen por estado; la proforma por su acción propia |
| `purchase.order` | Solicitud de cotización (RFQ), orden de compra | `purchase.report_purchaseorder` | RFQ para borrador/enviada/por aprobar; OC para el resto |
| `purchase.quotation` | RFQ corto sin precios | `purchase.report_purchasequotation` | Descripción, fecha esperada y cantidad |
| `pos.receipt` | Ticket POS no fiscal | Componente OWL `point_of_sale.OrderReceipt` | Se instala con `atlas_report_studio_pos`; ver su README |

Cada perfil declara un **contrato de datos**: variantes, secciones permitidas,
etiquetas editables, opciones y reglas de selección. El editor solo puede
ordenar, activar o desactivar secciones de ese contrato y editar textos y
estilos validados.

### 3.1 Resolución en producción

- El addon intercepta el render QWeb de `ir.actions.report` y, si existe un
  formato publicado para la compañía, perfil y variante del documento, usa la
  vista QWeb publicada.
- Si no hay formato publicado, el formato está archivado o el lote mezcla
  variantes distintas, se usa el reporte original de Odoo sin cambios.
- No se modifican acciones de reporte ni vistas del núcleo.
- Editar un formato publicado guarda el borrador de trabajo sin afectar la
  versión que se imprime en producción. Los cambios se aplican al publicar.
- Cada publicación crea una versión inmutable con spec, plantilla compilada,
  hash, autor y resultado del render de prueba.

## 4. Editor

- **Panel izquierdo:** formatos de la compañía y creación de un borrador nuevo
  por perfil y variante.
- **Centro:** vista previa HTML con un documento real de la compañía. El botón
  **PDF** abre la generación PDF con la vista de trabajo. Si la variante aún no
  tiene documentos, se muestra un aviso y no se permite publicar.
- **Panel derecho:**
  - **Diseño:** nombre interno, prioridad, formato de papel, título, colores,
    tipografía, tamaño y tablas compactas.
  - **Secciones:** activar/desactivar, subir/bajar y opciones por sección
    (código de producto, descuento, impuestos, texto adicional, firma).
  - **Textos:** etiquetas visibles con valor automático de respaldo.
  - **Catálogo:** reportes documentales instalados; los certificados se marcan
    como editables y el resto queda identificado como no certificado.
- **Historial:** lista versiones publicadas y permite cargar una versión
  anterior en el borrador de trabajo. La versión en producción no cambia hasta
  publicar de nuevo.

## 5. Seguridad

- Grupo **Atlas Formatos / Diseñador** para todas las operaciones del editor.
- ACL y reglas de registro por compañía en formatos, versiones y auditoría.
- Especificación JSON validada contra un esquema por perfil. El usuario no
  introduce QWeb, Python, JavaScript, HTML ni CSS libre.
- Colores limitados a `#RRGGBB`, tipografías en lista blanca, tamaños y
  longitudes acotados. Todo texto de usuario se escapa en el XML compilado.
- El XML generado se valida con `lxml` y se rechazan directivas `t-raw`, `t-js`
  y `t-call-assets`.
- Los importes, impuestos, totales y textos legales siempre provienen de campos
  computados de Odoo.
- Auditoría inmutable de creación, edición, publicación, archivo, reactivación,
  carga de versión, duplicado y borrado.
- Campos generados y estructurales protegidos contra escritura directa.
- Las vistas y acciones técnicas generadas no están enlazadas a menús ni
  acciones de ventana; no aparecen en los menús de impresión.

## 6. Pruebas

```bash
# Suite completa de Atlas Formatos y su puente POS
odoo-bin server -c odoo.conf -d MI_BASE \
  --test-enable --test-tags=/atlas_report_studio,/atlas_report_studio_pos \
  --stop-after-init --log-level=test

# Solo el addon principal (sin la prueba de navegador)
odoo-bin server -c odoo.conf -d MI_BASE \
  --test-enable --test-tags=/atlas_report_studio,-atlas_report_ui \
  --stop-after-init --log-level=test

# Prueba de humo UI con Edge/Chrome (requiere websocket-client)
ODOO_BROWSER_BIN=/usr/bin/chromium \
odoo-bin server -c odoo.conf -d MI_BASE \
  --test-enable --test-tags=/atlas_report_studio:TestAtlasReportUI \
  --http-port=8199 --gevent-port=8198 --dev=assets \
  --stop-after-init --log-level=test
```

La suite se ejecuta en CI con `account`, `sale_management`, `purchase_stock`,
`point_of_sale` y `product_custom_margin` instalados. Cubre:

- compilador, normalización, límites y escape de textos;
- seguridad, ACL, reglas por compañía y auditoría;
- publicación, versiones, rollback, archivo, prioridad, aislamiento por
  compañía, duplicado y limpieza de artefactos;
- render real de cada variante contable, ventas y compras;
- regresión de filas de descuento global de `product_custom_margin`;
- perfil POS: especificación, entrega al POS, prioridad, archivo y vista previa.

La prueba `TestAtlasReportUI` (etiqueta `atlas_report_ui`) abre el editor en un
navegador real, verifica la vista previa y publica desde la interfaz. Se excluye
del CI estándar porque requiere Chrome/Chromium, igual que `atlas_studio_ui`.

## 7. Despliegue en producción

1. Respalde la base de datos y el filestore.
2. Copie `atlas_report_studio` (y `atlas_report_studio_pos` si usa POS) al
   `addons_path`.
3. Ejecute la instalación o actualización en una base temporal y valide los
   renders.
4. Detenga Odoo, aplique `-u atlas_report_studio,atlas_report_studio_pos` o
   instale desde Aplicaciones, y reinicie.
5. Verifique en el editor la vista previa y el PDF de cada formato publicado.

Rollback funcional: archive el formato desde el editor o la ficha; el sistema
vuelve inmediatamente al reporte original. Rollback de código: restaurar la
versión anterior del addon; las tablas propias quedan aisladas y no alteran el
resto de Odoo.

## 8. Limitaciones conocidas

- **Fase 5:** los reportes no certificados del catálogo (remisiones, recepción,
  inventario, pagos, estados de cuenta, producción, etiquetas, etc.) no se
  rediseñan todavía; se listan en el catálogo y se puede implementar su perfil
  certificado o modo tema por iteración.
- Los formatos certificados no reproducen todas las variantes de localización
  de Odoo; si necesita una variante legal específica de país, debe certificarse
  su perfil con pruebas de regresión.
- El ticket POS usa ajustes seguros sobre el recibo OWL (cabecera, pie, color y
  sello de Odoo); no reemplaza el cuerpo central del recibo para no romper los
  nodos que heredan `pos_bcv_multi_currency`, `pos_ve_fiscal` u otros addons.
- La impresión fiscal TFHKA no se modifica desde este editor.
- La generación PDF depende de `wkhtmltopdf` configurado en Odoo; en modo test
  Odoo puede devolver HTML en lugar de PDF.
