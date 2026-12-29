{
    "name": "Product Catalog UX - Precio con impuesto y busqueda POS",
    "version": "19.0.1.1.0",
    "category": "Productivity/Productivity",
    "summary": (
        "Muestra Precio y Precio con impuesto en la vista previa de productos "
        "(Inventario, Compras y POS), busqueda POS por palabras en cualquier orden "
        "y boton Consulta de precio en el POS."
    ),
    "description": """
Product Catalog UX
==================

Mejoras de catalogo para Odoo 19:

* Agrega el campo calculado ``price_with_tax`` en ``product.template`` y
  ``product.product`` (precio de venta con los impuestos de venta del producto).
* Muestra ``Precio con impuesto`` debajo de ``Precio`` en las tarjetas kanban
  de productos usadas por Inventario, Compras y Punto de Venta, sin modificar
  la descripcion ni la linea ``A la mano``.
* En el POS, la busqueda de productos divide la consulta en palabras
  normalizadas y encuentra los productos que contienen todas las palabras en
  cualquier orden. Por ejemplo, ``shell 10w40``, ``aceite 10w40`` o
  ``aceite sintetico`` encuentran ``ACEITE SHELL HX7 10W40 SINTETICO 1L``.
* Agrega en la barra superior del POS el boton ``Consulta de precio``, que abre
  un popup con busqueda flexible, precio sin IVA y precio con IVA de cada
  producto, y un boton ``Agregar`` para anadirlo al pedido actual.
""",
    "author": "Odoo Atlas",
    "website": "https://github.com/nvznc/Odoo-Atlas",
    "license": "LGPL-3",
    "depends": ["product", "stock", "purchase", "point_of_sale"],
    "data": [
        "views/product_views.xml",
    ],
    "assets": {
        "point_of_sale._assets_pos": [
            "product_catalog_ux/static/src/**/*",
        ],
        "web.assets_unit_tests": [
            "product_catalog_ux/static/tests/**/*.test.js",
        ],
    },
    "installable": True,
    "application": False,
    "auto_install": False,
}
