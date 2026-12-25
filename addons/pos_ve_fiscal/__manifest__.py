{
    "name": "POS Venezuela - Impresora Fiscal TFHKA",
    "version": "19.0.1.0.4",
    "category": "Sales/Point of Sale",
    "summary": "Emisión fiscal TFHKA y tickets térmicos no fiscales desde POS",
    "description": """
POS fiscal para Venezuela
=========================

Permite seleccionar desde el POS una factura fiscal TFHKA o un ticket
no fiscal en una impresora térmica Xprinter. Incluye reportes X/Z,
configuración por compañía/caja, perfiles HKA-80/HKA-112, mapeo de
impuestos y medios de pago, auditoría de trabajos y un puente local Windows.

La integración serial sigue el Manual TFHKA Venezuela V8.5.0. El puente
arranca en modo simulación y no emite documentos fiscales hasta configurarlo
explícitamente.
""",
    "author": "Custom",
    "license": "LGPL-3",
    "depends": [
        "point_of_sale",
        "account",
        "pos_bcv_multi_currency",
        "currency_rate_bcv",
    ],
    "data": [
        "security/groups.xml",
        "security/ir.model.access.csv",
        "security/rules.xml",
        "data/sequence.xml",
        "views/res_company_views.xml",
        "views/pos_config_views.xml",
        "views/pos_fiscal_device_views.xml",
        "views/pos_payment_method_views.xml",
        "views/pos_order_views.xml",
        "views/pos_fiscal_job_views.xml",
    ],
    "assets": {
        "point_of_sale._assets_pos": [
            "pos_ve_fiscal/static/src/app/**/*.js",
            "pos_ve_fiscal/static/src/app/**/*.xml",
        ],
    },
    "installable": True,
    "application": False,
}
