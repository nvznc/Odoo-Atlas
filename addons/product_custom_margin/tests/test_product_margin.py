from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests import Form, TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestProductCustomMargin(TransactionCase):
    """Pruebas del margen financiero sobre el precio de venta."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        # Redondeo de moneda para comparar precios sin ruido de decimales.
        cls.product = cls.env["product.template"].create(
            {
                "name": "Producto de prueba",
            }
        )

    def _new_product(self, **vals):
        vals.setdefault("name", "Producto")
        return self.env["product.template"].create(vals)

    # ------------------------------------------------------------------
    # create
    # ------------------------------------------------------------------
    def test_create_cost_and_margin(self):
        product = self._new_product(standard_price=100.0, margin_percent=30.0)
        self.assertAlmostEqual(product.list_price, 142.86, places=2)
        self.assertAlmostEqual(product.margin_percent, 30.0, places=2)

    def test_price_is_rounded_to_two_decimals(self):
        # El precio calculado se guarda con la precisión de la moneda (2 decimales).
        product = self._new_product(standard_price=100.0, margin_percent=30.0)
        self.assertEqual(product.list_price, round(product.list_price, 2))
        self.assertAlmostEqual(product.list_price, 142.86, places=2)

    def test_create_cost_only_uses_zero_margin(self):
        product = self._new_product(standard_price=80.0)
        self.assertAlmostEqual(product.list_price, 80.0, places=2)

    def test_create_with_price_computes_margin(self):
        product = self._new_product(standard_price=100.0, list_price=150.0)
        self.assertAlmostEqual(product.list_price, 150.0, places=2)
        self.assertAlmostEqual(product.margin_percent, 33.33, places=2)

    def test_create_without_cost_keeps_default_price(self):
        product = self._new_product(margin_percent=25.0)
        self.assertAlmostEqual(product.list_price, 1.0, places=2)
        self.assertAlmostEqual(product.margin_percent, 25.0, places=2)

    # ------------------------------------------------------------------
    # write
    # ------------------------------------------------------------------
    def test_change_cost_keeps_margin(self):
        product = self._new_product(standard_price=100.0, margin_percent=30.0)
        product.write({"standard_price": 200.0})
        self.assertAlmostEqual(product.list_price, 285.71, places=2)
        self.assertAlmostEqual(product.margin_percent, 30.0, places=2)

    def test_change_margin_updates_price(self):
        product = self._new_product(standard_price=100.0, margin_percent=30.0)
        product.write({"margin_percent": 40.0})
        self.assertAlmostEqual(product.list_price, 166.67, places=2)

    def test_change_price_updates_margin(self):
        product = self._new_product(standard_price=100.0, margin_percent=30.0)
        product.write({"list_price": 200.0})
        self.assertAlmostEqual(product.margin_percent, 50.0, places=2)

    def test_zero_cost_does_not_reset_price(self):
        product = self._new_product(standard_price=100.0, margin_percent=30.0)
        price = product.list_price
        product.write({"standard_price": 0.0})
        self.assertAlmostEqual(product.list_price, price, places=2)

    def test_zero_cost_price_keeps_margin_at_zero(self):
        # Sin costo no se puede hablar de una ganancia del 100 %.
        product = self._new_product()
        product.write({"list_price": 150.0})
        self.assertAlmostEqual(product.list_price, 150.0, places=2)
        self.assertAlmostEqual(product.margin_percent, 0.0, places=2)

    def test_mass_edit_uses_each_cost(self):
        product_a = self._new_product(name="A", standard_price=100.0, margin_percent=0.0)
        product_b = self._new_product(name="B", standard_price=50.0, margin_percent=0.0)
        (product_a + product_b).write({"margin_percent": 50.0})
        self.assertAlmostEqual(product_a.list_price, 200.0, places=2)
        self.assertAlmostEqual(product_b.list_price, 100.0, places=2)

    def test_margin_100_is_rejected(self):
        product = self._new_product(standard_price=100.0)
        with self.assertRaises(ValidationError):
            product.write({"margin_percent": 100.0})

    # ------------------------------------------------------------------
    # inventario: la valoración automática no debe tocar el precio
    # ------------------------------------------------------------------
    def test_stock_revaluation_does_not_change_price(self):
        product = self._new_product(standard_price=100.0, margin_percent=30.0)
        price = product.list_price
        product.product_variant_id.with_context(disable_auto_revaluation=True).write(
            {
                "standard_price": 250.0,
            }
        )
        self.assertAlmostEqual(product.list_price, price, places=2)

    # ------------------------------------------------------------------
    # formulario (onchange)
    # ------------------------------------------------------------------
    def test_form_cost_then_margin(self):
        with Form(self.env["product.template"]) as form:
            form.name = "Producto formulario"
            form.standard_price = 100.0
            form.margin_percent = 30.0
            self.assertAlmostEqual(form.list_price, 142.86, places=2)
            product = form.save()
        self.assertAlmostEqual(product.list_price, 142.86, places=2)
        self.assertAlmostEqual(product.margin_percent, 30.0, places=2)

    def test_form_price_updates_margin(self):
        with Form(self.env["product.template"]) as form:
            form.name = "Producto formulario 2"
            form.standard_price = 100.0
            form.list_price = 150.0
            self.assertAlmostEqual(form.margin_percent, 33.33, places=2)
            product = form.save()
        self.assertAlmostEqual(product.margin_percent, 33.33, places=2)
        self.assertAlmostEqual(product.list_price, 150.0, places=2)

    def test_form_edit_cost_keeps_margin(self):
        product = self._new_product(standard_price=100.0, margin_percent=30.0)
        with Form(product) as form:
            form.standard_price = 200.0
            self.assertAlmostEqual(form.list_price, 285.71, places=2)
        self.assertAlmostEqual(product.list_price, 285.71, places=2)
        self.assertAlmostEqual(product.margin_percent, 30.0, places=2)

    # ------------------------------------------------------------------
    # la ganancia escrita no se "corrige" por el redondeo del precio
    # ------------------------------------------------------------------
    def test_form_margin_keeps_typed_value_after_rounding(self):
        # 20 / 0,75 = 26,666... -> 26,67. La ganancia debe seguir siendo 25,00.
        with Form(self.env["product.template"]) as form:
            form.name = "Producto redondeo"
            form.standard_price = 20.0
            form.margin_percent = 25.0
            self.assertAlmostEqual(form.list_price, 26.67, places=2)
            self.assertAlmostEqual(form.margin_percent, 25.0, places=2)
            product = form.save()
        self.assertAlmostEqual(product.list_price, 26.67, places=2)
        self.assertAlmostEqual(product.margin_percent, 25.0, places=2)

    def test_write_margin_with_rounded_price_keeps_margin(self):
        product = self._new_product(standard_price=20.0, margin_percent=0.0)
        product.write({"margin_percent": 25.0, "list_price": 26.67})
        self.assertAlmostEqual(product.margin_percent, 25.0, places=2)

    def test_create_with_rounded_price_keeps_margin(self):
        product = self._new_product(
            standard_price=20.0,
            margin_percent=25.0,
            list_price=26.67,
        )
        self.assertAlmostEqual(product.margin_percent, 25.0, places=2)
        self.assertAlmostEqual(product.list_price, 26.67, places=2)

    def test_price_change_still_updates_margin(self):
        # Un precio distinto al calculado sí debe recalcular la ganancia.
        product = self._new_product(standard_price=20.0, margin_percent=25.0)
        product.write({"list_price": 30.0})
        self.assertAlmostEqual(product.margin_percent, 33.33, places=2)

    # ------------------------------------------------------------------
    # regresiones: redondeo en precios bajos y productos con variantes
    # ------------------------------------------------------------------
    def test_form_low_price_cost_edit_keeps_margin(self):
        """Editar el costo con precio bajo no degrada la ganancia por redondeo."""
        product = self._new_product(standard_price=20.0, margin_percent=25.0)
        with Form(product) as form:
            form.standard_price = 20.5
            self.assertAlmostEqual(form.list_price, 27.33, places=2)
        self.assertAlmostEqual(product.standard_price, 20.5, places=2)
        self.assertAlmostEqual(product.list_price, 27.33, places=2)
        self.assertAlmostEqual(product.margin_percent, 25.0, places=2)

    def test_variant_low_price_cost_edit_keeps_margin(self):
        """Editar el costo de la variante única conserva la ganancia escrita."""
        product = self._new_product(standard_price=20.0, margin_percent=25.0)
        product.product_variant_id.write({"standard_price": 20.5})
        self.assertAlmostEqual(product.list_price, 27.33, places=2)
        self.assertAlmostEqual(product.margin_percent, 25.0, places=2)

    def _new_multi_variant_product(self):
        attribute = self.env["product.attribute"].create(
            {
                "name": "Talla prueba",
                "value_ids": [
                    Command.create({"name": "S"}),
                    Command.create({"name": "M"}),
                ],
            }
        )
        return self.env["product.template"].create(
            {
                "name": "Producto con variantes",
                "list_price": 20.0,
                "standard_price": 10.0,
                "attribute_line_ids": [
                    Command.create(
                        {
                            "attribute_id": attribute.id,
                            "value_ids": [Command.set(attribute.value_ids.ids)],
                        }
                    )
                ],
            }
        )

    def test_init_margin_skips_multi_variant_products(self):
        """La inicialización no asigna 100 % a productos con varias variantes."""
        product = self._new_multi_variant_product()
        product.margin_percent = 0.0
        self.env["product.template"]._init_margin_percent()
        self.assertAlmostEqual(product.margin_percent, 0.0, places=2)

    def test_multi_variant_template_cost_does_not_move_price(self):
        """Escribir costo en la plantilla multi-variante no usa un costo fantasma."""
        product = self._new_multi_variant_product()
        product.write({"margin_percent": 25.0, "list_price": 26.67})
        product.write({"standard_price": 50.0})
        self.assertAlmostEqual(product.list_price, 26.67, places=2)
