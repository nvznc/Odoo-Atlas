from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestProductCatalogUx(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tax_16 = cls.env["account.tax"].create(
            {
                "name": "IVA 16% Prueba Catalogo UX",
                "amount": 16.0,
                "amount_type": "percent",
                "type_tax_use": "sale",
                "company_id": cls.env.company.id,
            }
        )
        cls.tax_exempt = cls.env["account.tax"].create(
            {
                "name": "Exento Prueba Catalogo UX",
                "amount": 0.0,
                "amount_type": "percent",
                "type_tax_use": "sale",
                "company_id": cls.env.company.id,
            }
        )
        cls.tax_included = cls.env["account.tax"].create(
            {
                "name": "IVA 16% Incluido Prueba Catalogo UX",
                "amount": 16.0,
                "amount_type": "percent",
                "type_tax_use": "sale",
                "price_include_override": "tax_included",
                "company_id": cls.env.company.id,
            }
        )

    def _create_product(self, name, list_price, taxes, **extra):
        vals = {
            "name": name,
            "list_price": list_price,
            "taxes_id": [(6, 0, taxes.ids)],
            "type": "consu",
            "is_storable": True,
        }
        vals.update(extra)
        return self.env["product.template"].create(vals)

    def test_price_with_tax_with_16_percent_tax(self):
        product = self._create_product("Producto con IVA 16", 100.0, self.tax_16)
        self.assertAlmostEqual(product.price_with_tax, 116.0, places=2)
        self.assertAlmostEqual(product.product_variant_id.price_with_tax, 116.0, places=2)

    def test_price_with_tax_exempt_and_without_tax(self):
        product_exempt = self._create_product("Producto exento", 12.0, self.tax_exempt)
        product_no_tax = self._create_product(
            "Producto sin impuesto", 12.0, self.env["account.tax"]
        )
        self.assertAlmostEqual(product_exempt.price_with_tax, 12.0, places=2)
        self.assertAlmostEqual(product_no_tax.price_with_tax, 12.0, places=2)

    def test_price_with_tax_price_included_tax(self):
        product = self._create_product("Producto IVA incluido", 116.0, self.tax_included)
        self.assertAlmostEqual(product.price_with_tax, 116.0, places=2)
        self.assertAlmostEqual(product.product_variant_id.price_with_tax, 116.0, places=2)

    def test_price_with_tax_variant_extra(self):
        attribute = self.env["product.attribute"].create({"name": "Prueba Catalogo UX"})
        value = self.env["product.attribute.value"].create(
            {"name": "Grande", "attribute_id": attribute.id, "default_extra_price": 10.0}
        )
        product = self._create_product(
            "Producto con variante",
            100.0,
            self.tax_16,
            attribute_line_ids=[
                (
                    0,
                    0,
                    {
                        "attribute_id": attribute.id,
                        "value_ids": [(6, 0, value.ids)],
                    },
                )
            ],
        )
        variant = product.product_variant_id
        self.assertAlmostEqual(variant.lst_price, 110.0, places=2)
        self.assertAlmostEqual(variant.price_with_tax, 127.6, places=2)

    def test_product_template_kanban_includes_both_prices_and_keeps_on_hand(self):
        arch = self.env["product.template"].get_view(view_type="kanban")["arch"]
        self.assertIn('name="list_price"', arch)
        self.assertIn('name="price_with_tax"', arch)
        self.assertIn("Precio con impuesto:", arch)
        self.assertIn('name="qty_available"', arch)
        self.assertIn('name="product_properties"', arch)
        # Precio -> Precio con impuesto -> A la mano -> propiedades
        self.assertLess(
            arch.index('name="list_price"'),
            arch.index('name="price_with_tax"'),
        )
        self.assertLess(
            arch.index('name="price_with_tax"'),
            arch.index('name="qty_available"'),
        )

    def test_product_product_kanban_includes_price_with_tax(self):
        arch = self.env["product.product"].get_view(view_type="kanban")["arch"]
        self.assertIn('name="lst_price"', arch)
        self.assertIn('name="price_with_tax"', arch)
        self.assertIn("Precio con impuesto:", arch)
