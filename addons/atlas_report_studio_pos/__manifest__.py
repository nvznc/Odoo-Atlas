{
    "name": "Atlas Formatos - Punto de venta",
    "version": "19.0.1.1.0",
    "category": "Sales/Point of Sale",
    "summary": "Perfil de ticket POS no fiscal para Atlas Formatos",
    "description": """
Integra Atlas Formatos con el Punto de Venta de Odoo 19 Community.

Permite personalizar el ticket POS no fiscal mediante ajustes seguros sobre el
recibo OWL de Odoo: cabecera, pie, color de acento, color de texto, tipografia,
tamano y visibilidad del sello de Odoo. La configuracion activa se entrega al
POS con respaldo local para funcionar sin conexion y los layouts antiguos se
normalizan al cargarse.

El documento fiscal TFHKA queda excluido del layout: solo se personaliza el
ticket no fiscal, su vista previa y el recibo OWL no fiscal. No modifica la
emision fiscal TFHKA ni el formato legal de la impresora fiscal.
""",
    "author": "Odoo Atlas",
    "website": "https://github.com/nvznc/Odoo-Atlas",
    "license": "LGPL-3",
    "depends": ["atlas_report_studio", "point_of_sale"],
    "data": [
        "views/pos_config_views.xml",
        "views/pos_preview_templates.xml",
    ],
    "assets": {
        "point_of_sale._assets_pos": [
            "atlas_report_studio_pos/static/src/pos/**/*",
        ],
    },
    "installable": True,
    "application": False,
    "auto_install": False,
}
