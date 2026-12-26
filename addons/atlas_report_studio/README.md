# Atlas Formatos

Editor visual y seguro de formatos documentales para **Odoo 19 Community**.
Permite diseñar la presentación de facturas, notas de crédito, presupuestos,
órdenes de venta, solicitudes de cotización y órdenes de compra con vista previa
real, versionado, publicación y rollback, sin escribir QWeb ni código.

- **Versión:** `19.0.1.11.0`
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
| `stock.delivery` | Remisión / nota de entrega, comprobante de recepción | `stock.report_deliveryslip` | Variantes por tipo de operación (salida/entrada); cantidades, lote/serie en entregas validadas, backorders y firmas |
| `stock.picking` | Operaciones de picking | `stock.report_picking` | Productos, demanda, hecho, ubicaciones origen/destino e instrucciones |
| `stock.return` | Comprobante de devolución | `stock.report_return_document` | Dirección de devolución, código de barras e instrucciones editables para el paquete |
| `stock.inventory` | Conteo de inventario (multi-documento) | `stock.report_inventory` | Varios quantos en una página agrupados por ubicación; lote, paquete, cantidad opcional, SKU y firmas |
| `point_of_sale.sale_details` | Detalle de ventas POS (datos calculados) | `point_of_sale.report_saledetails` | Sesión, resumen, productos por categoría, impuestos, pagos, descuentos y facturas |
| `account.payment` | Recibo de pago (cobro), recibo de pago (egreso) | `account.report_payment_receipt` | Importe destacado, método, diario, concepto y facturas conciliadas |
| `account.statement` | Estado de cuenta bancario, estado de cuenta de caja | `account.report_statement` | Diario, cuenta, saldos inicial/final y movimientos con importe y contraparte |
| `mrp.production` | Orden de fabricación | `mrp.report_mrporder` | Producto y cantidades, código de barras, componentes por consumir/consumidos y operaciones con duraciones |
| `mrp.workorder` | Orden de trabajo | `mrp.report_mrp_workorder` | Operación, orden de fabricación, centro de trabajo, producto, duraciones, código de barras de la orden y componentes |
| `mrp.bom` | Lista de materiales (BoM Overview) | `mrp.report_bom_structure` | Datos calculados; cabecera, resumen de LdM y líneas planas de componentes, operaciones y subproductos con nivel, cantidad, UdM, costo y disponibilidad |
| `mrp.mo_overview` | Resumen de fabricación (MO Overview) | `mrp.report_mo_overview` | Datos calculados; cabecera, costos MO/LdM/reales, componentes, operaciones, subproductos y desglose de costos |
| `pos.receipt` | Ticket POS no fiscal | Componente OWL `point_of_sale.OrderReceipt` | Se instala con `atlas_report_studio_pos`; ver su README |
| `theme.generic` | Tema visual por CSS | Cualquier reporte documental no certificado y elegible | Conserva intacta la plantilla QWeb original y todas sus herencias |

Cada perfil declara un **contrato de datos**: variantes, secciones permitidas,
etiquetas editables, opciones y reglas de selección. El editor solo puede
ordenar, activar o desactivar secciones de ese contrato y editar textos y
estilos validados.

Los perfiles `multi_doc` (conteo de inventario) reciben todos los documentos en
una sola página. Los perfiles `context_data` (detalle de ventas POS, lista de
materiales BoM Overview y resumen de fabricación MO Overview) consumen las
claves calculadas por el modelo de reporte original en lugar de iterar
registros. Para ellos el despachador expone
la lista calculada en `atlas_docs` (además de las claves de primer nivel, como
`products` o `payments`), porque `docs` queda reservado por el render estándar
de la acción técnica. `pos.receipt` es el ticket OWL del POS;
`point_of_sale.sale_details` es el detalle de ventas QWeb certificado.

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

### 3.2 Modo tema visual (Fase 5)

Los reportes documentales instalados que no tienen perfil certificado —por
ejemplo WIP u otros reportes documentales sin certificar— se pueden personalizar
con un **tema visual por CSS**:

- El reporte original se sigue renderizando con su plantilla QWeb intacta, de
  modo que todas las herencias y xpath de Odoo y de otros addons siguen
  funcionando.
- El compilador genera un CSS con valores validados (colores hexadecimales,
  tipografía de lista blanca, tamaño y opciones booleanas) y el render lo inyecta
  antes de `</head>` en el HTML final, tanto en HTML como en PDF.
- Opciones del tema: colorear títulos y enlaces, cabeceras de tablas con color
  de acento, resaltar totales, títulos en mayúsculas y tablas compactas.
- Se puede crear desde **Catálogo → Crear tema**, desde **Nuevo → Tema visual
  para reportes**, con vista previa, versionado, publicación, rollback,
  prioridad, archivo y borrado igual que un formato certificado.
- No se ofrece para reportes certificados (esos usan su editor completo), ni
  para etiquetas, códigos de barras, badges, paquetes, reportes de
  hash/integridad, documentación técnica (overview/reference),
  previsualizaciones técnicas ni el reporte de factura original de proveedor.
- La variante del tema es el `report_name` del reporte original. El formato de
  papel se puede sobrescribir con el campo **Formato de papel**.

## 4. Editor

- **Menú dinámico tipo Report Builder:** barra de menú contextual con
  **Archivo, Inicio, Insertar, Formato, Datos, Vista** y una pestaña contextual
  **Sección: <nombre>** cuando hay una sección seleccionada. Cada pestaña
  muestra una cinta (ribbon) de comandos calculada según el perfil, el estado
  del borrador y la selección: publicar, guardar, duplicar, PDF, versiones,
  actualizar vista previa, alternar tablas compactas, mostrar/ocultar paneles,
  subir/bajar u ocultar la sección activa.
- **Explorador del formato:** árbol jerárquico dinámico en el panel izquierdo
  con el formato raíz, documento y datos, estilo, secciones (con estado
  visible/oculta), etiquetas, catálogo y versiones. Al seleccionar un nodo se
  sincronizan la cinta, el inspector y la sección contextual.
- **Panel izquierdo:** formatos de la compañía, creación de un borrador nuevo
  por perfil y variante y explorador del formato.
- **Centro:** vista previa HTML con un documento real de la compañía. El botón
  **PDF** abre la generación PDF con la vista de trabajo. Si la variante aún no
  tiene documentos, se muestra un aviso y no se permite publicar.
- **Edición directa en la vista previa POS:** al hacer clic en una etiqueta del
  ticket (Recibo, Fecha, Atendido por, Punto de venta, Producto, Importe,
  Subtotal, Impuesto, Total, Cambio) se selecciona sin sombrear el texto y se
  abre el inspector de la etiqueta. Desde la cinta contextual **Etiqueta:
  <texto>** o desde el inspector se puede editar el texto, arrastrar la
  etiqueta en la vista previa, moverla con los botones o con X/Y, ocultarla o
  eliminarla, restablecerla y deseleccionarla. El explorador muestra el grupo
  **Etiquetas del ticket** con cada etiqueta y su estado. Al hacer clic en la
  cabecera o el pie de la vista previa se selecciona la sección correspondiente.
- **Panel derecho:**
  - **Diseño:** nombre interno, prioridad, formato de papel, título, colores,
    tipografía, tamaño y tablas compactas.
  - **Secciones:** activar/desactivar, subir/bajar y opciones por sección
    (código de producto, descuento, impuestos, texto adicional, firma).
  - **Textos:** etiquetas visibles con valor automático de respaldo.
  - **Catálogo:** reportes documentales instalados; los certificados muestran su
    perfil, los no certificados elegibles ofrecen **Crear tema** y el resto
    (etiquetas, códigos, documentos técnicos) queda como no disponible.
    También incluye reportes certificados sin binding en el menú Imprimir, como
    el resumen de fabricación (MO Overview), para crear su formato desde el
    editor.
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
- En modo tema el CSS se construye solo con colores validados, tipografía de
  lista blanca, tamaños acotados y opciones booleanas; el texto del usuario
  nunca se inserta en el CSS.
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
- modo tema: elegibilidad del catálogo, CSS seguro, inyección HTML/PDF,
  borrador frente a producción, prioridad, archivo, duplicado, versiones y
  limpieza de acciones técnicas;
- perfiles de inventario y pagos: remisión/recepción por tipo de operación,
  entrega validada con lote/serie, opciones de columnas, picking operations,
  comprobante de devolución con código de barras, recibos de cobro/egreso y
  estados de cuenta bancarios con saldos y movimientos y órdenes de
  fabricación y órdenes de trabajo con componentes y operaciones, lista de
  materiales BoM Overview con datos calculados, resumen de fabricación MO
  Overview con datos calculados, conteo de inventario
  multi-documento con cantidad opcional y detalle de ventas POS con datos
  calculados;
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

- El **modo tema** personaliza colores, tipografía y densidad de tablas, pero
  no reordena secciones, no cambia textos ni etiquetas del reporte original y no
  rediseña su estructura. Para un rediseño completo se requiere un perfil
  certificado adicional.
- Etiquetas, códigos de barras, badges, paquetes, reportes de hash/integridad y
  documentación técnica quedan fuera del modo tema por no ser documentos de
  página completa.
- La remisión certificada y las operaciones de picking usan una tabla propia de
  productos/cantidades/ubicaciones; no replican las agrupaciones avanzadas de
  paquetes del reporte original de Odoo.
- El modo tema inyecta CSS en el HTML final; si un reporte de terceros no
  envuelve su salida en un documento HTML con `<head>`, el estilo se antepone al
  contenido y puede no aplicarse.
- Los perfiles de fabricación muestran los componentes y las operaciones
  registradas; la lista de materiales certificada usa la tabla plana de líneas
  que calcula BoM Overview (componentes, operaciones y subproductos con su
  nivel), sin árbol plegable interactivo ni etiquetas ZPL.
- El resumen de fabricación certificado usa layout externo de compañía y muestra
  cabecera, costos MO/LdM/reales, componentes con recepción, operaciones,
  subproductos y desglose de costos; no replica las columnas configurables del
  reporte original (replenishments, receipts, unit costs o costos comparativos)
  ni el árbol de reposiciones.
- El conteo de inventario usa el layout externo de compañía y una tabla propia
  agrupada por ubicación; no usa el layout interno ni los grupos de
  visibilidad por usuario del reporte original.
- El detalle de ventas POS certificado usa layout externo de compañía y muestra
  resumen, productos, impuestos, pagos, descuentos y facturas; no incluye las
  secciones de arqueo de caja, notas de apertura/cierre ni devoluciones del
  reporte interno original.
- Los formatos certificados no reproducen todas las variantes de localización
  de Odoo; si necesita una variante legal específica de país, debe certificarse
  su perfil con pruebas de regresión.
- El ticket POS usa ajustes seguros sobre el recibo OWL no fiscal (cabecera,
  pie, color de acento, color de texto, tipografía, tamaño y sello de Odoo);
  no reemplaza el cuerpo central del recibo para no romper los nodos que
  heredan `pos_bcv_multi_currency`, `pos_ve_fiscal` u otros addons.
- El layout POS no se aplica al documento fiscal TFHKA
  (`veFiscalOutput === "fiscal"`); el ticket térmico no fiscal sí puede
  personalizarse.
- La generación PDF depende de `wkhtmltopdf` configurado en Odoo; en modo test
  Odoo puede devolver HTML en lugar de PDF.
