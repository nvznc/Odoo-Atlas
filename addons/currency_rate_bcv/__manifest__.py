{
    "name": "BCV Currency Rate",
    "version": "19.0.1.1.0",
    "summary": "Actualiza las tasas oficiales VEF y EUR desde bcv.org.ve",
    "description": """
Actualiza las tasas de cambio oficiales del Banco Central de Venezuela (BCV)
para las monedas VEF y EUR, usando USD como moneda base de la compañía.

El euro se guarda con el valor publicado por el BCV (bolívares por euro).
Incluye un botón de actualización manual y un cron definido dentro del
módulo, inactivo por defecto. No sobrescribe las tasas marcadas como manuales.
""",
    "author": "Custom",
    "category": "Accounting/Localizations",
    "license": "LGPL-3",
    "depends": ["base", "account"],
    "data": [
        "data/ir_cron.xml",
        "views/res_currency_rate_views.xml",
        "views/res_config_settings_views.xml",
    ],
    "installable": True,
    "application": False,
}
