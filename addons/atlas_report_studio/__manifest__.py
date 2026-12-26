{
    "name": "Atlas Formatos",
    "version": "19.0.1.11.0",
    "category": "Productivity",
    "summary": "Editor visual y seguro de formatos documentales para Odoo 19 Community",
    "description": """
Atlas Formatos es un editor visual de formatos documentales para Odoo 19
Community. Permite disenar facturas, notas de credito, presupuestos, ordenes
de venta, solicitudes de cotizacion y ordenes de compra con vista previa real,
versionado, publicacion y rollback, sin escribir QWeb ni codigo.

Los formatos se compilan desde una especificacion JSON validada contra un
contrato de datos por tipo de documento. Los importes, impuestos y campos
legales siempre provienen de Odoo; el editor solo controla la presentacion.
Si no hay un formato publicado para la compania, se usa el reporte original.

Los reportes documentales no certificados del catalogo (remisiones, recepcion,
pagos, estados de cuenta, produccion, etc.) admiten un modo tema visual por CSS
que conserva intacta la plantilla original y todas sus herencias.

No contiene codigo, XML, assets ni nombres internos de Odoo Enterprise.
""",
    "author": "Odoo Atlas",
    "website": "https://github.com/nvznc/Odoo-Atlas",
    "license": "LGPL-3",
    "depends": ["web"],
    "data": [
        "security/atlas_report_security.xml",
        "security/ir.model.access.csv",
        "views/atlas_report_template_views.xml",
        "views/atlas_report_audit_log_views.xml",
        "views/atlas_report_actions.xml",
        "views/atlas_report_menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "atlas_report_studio/static/src/editor/**/*",
        ],
    },
    "installable": True,
    "application": True,
    "auto_install": False,
}
