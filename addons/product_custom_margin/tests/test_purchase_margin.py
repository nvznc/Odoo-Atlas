from lxml import etree
from odoo import Command, fields
from odoo.addons.purchase_stock.tests.common import PurchaseTestCommon
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, tagged

CUSTOM_COLUMNS = [
    "margin_unit_cost_usd",
    "margin_gain_percent",
    "margin_sale_price_usd",
    "margin_tax_percent",
    "margin_tax_amount_usd",
    "margin_final_price_usd",
    "discount",
]


@tagged("post_install", "-at_install")
class TestPurchaseCustomMargin(PurchaseTestCommon):
    """Pruebas del cálculo por línea en compras, facturas y reversión."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.margin_product = cls.env["product.product"].create(
            {
                "name": "Producto con margen de compra",
                "type": "consu",
                "is_storable": True,
                "uom_id": cls.uom.id,
                "purchase_ok": True,
                "sale_ok": True,
                "purchase_method": "purchase",
                "categ_id": cls.category_standard.id,
                "standard_price": 0.0,
                "list_price": 1.0,
                "taxes_id": [Command.clear()],
                "supplier_taxes_id": [Command.clear()],
            }
        )

    def _create_taxed_product(self, name="Producto con IVA 16"):
        base_tax = self.company.account_sale_tax_id or self.env["account.tax"].search(
            [
                ("company_id", "=", self.company.id),
                ("type_tax_use", "=", "sale"),
                ("amount_type", "=", "percent"),
            ],
            limit=1,
        )
        if not base_tax:
            self.skipTest("La compañía de prueba no tiene impuesto de venta")
        sale_tax = base_tax.copy(
            {
                "name": f"IVA venta 16% prueba ({name})",
                "amount": 16.0,
                "amount_type": "percent",
                "type_tax_use": "sale",
                "price_include_override": "tax_excluded",
                "company_id": self.company.id,
            }
        )
        product = self.env["product.product"].create(
            {
                "name": name,
                "type": "consu",
                "is_storable": True,
                "uom_id": self.uom.id,
                "purchase_ok": True,
                "sale_ok": True,
                "purchase_method": "purchase",
                "categ_id": self.category_standard.id,
                "standard_price": 0.0,
                "list_price": 1.0,
                "taxes_id": [Command.set(sale_tax.ids)],
                "supplier_taxes_id": [Command.clear()],
            }
        )
        return product, sale_tax

    def _create_purchase_tax(self, amount=16.0, name="IVA compra prueba (Custom Margin)"):
        base_tax = self.company.account_purchase_tax_id or self.env["account.tax"].search(
            [
                ("company_id", "=", self.company.id),
                ("type_tax_use", "=", "purchase"),
                ("amount_type", "=", "percent"),
            ],
            limit=1,
        )
        if not base_tax:
            self.skipTest("La compañía de prueba no tiene impuesto de compra")
        return base_tax.copy(
            {
                "name": name,
                "amount": amount,
                "amount_type": "percent",
                "type_tax_use": "purchase",
                "price_include_override": "tax_excluded",
                "company_id": self.company.id,
            }
        )

    def _create_margin_po(
        self,
        product=None,
        price_unit=1.9066,
        discount=3.0,
        quantity=12.0,
        binance=300.0,
        bcv=200.0,
        margin=30.0,
        uom=None,
        lines=None,
        apply_default_gain=True,
    ):
        product = product or self.margin_product
        if lines is None:
            lines = [
                {
                    "product_id": product.id,
                    "product_qty": quantity,
                    "product_uom_id": (uom or product.uom_id).id,
                    "price_unit": price_unit,
                    "discount": discount,
                    "tax_ids": [Command.clear()],
                }
            ]
        line_commands = []
        for raw_line in lines:
            line = dict(raw_line)
            if apply_default_gain:
                line.setdefault("margin_gain_percent", margin)
            line_commands.append(Command.create(line))
        return self.env["purchase.order"].create(
            {
                "partner_id": self.vendor.id,
                "currency_id": self.company.currency_id.id,
                "margin_binance_rate": binance,
                "margin_bcv_rate": bcv,
                "order_line": line_commands,
            }
        )

    def _create_direct_bill(
        self,
        product=None,
        price_unit=10.0,
        discount=0.0,
        quantity=2.0,
        binance=900.0,
        bcv=750.0,
        margin=25.0,
        post=False,
        move_type="in_invoice",
        omit_bcv=False,
        taxes=None,
    ):
        product = product or self.margin_product
        tax_command = [Command.set(taxes.ids)] if taxes else [Command.clear()]
        header = {
            "move_type": move_type,
            "partner_id": self.vendor.id,
            "invoice_date": fields.Date.context_today(self),
            "currency_id": self.company.currency_id.id,
            "margin_binance_rate": binance,
        }
        if not omit_bcv:
            header["margin_bcv_rate"] = bcv
        bill = (
            self.env["account.move"]
            .with_company(self.company)
            .create(
                {
                    **header,
                    "invoice_line_ids": [
                        Command.create(
                            {
                                "product_id": product.id,
                                "quantity": quantity,
                                "product_uom_id": product.uom_id.id,
                                "price_unit": price_unit,
                                "discount": discount,
                                "tax_ids": tax_command,
                                "margin_gain_percent": margin,
                            }
                        )
                    ],
                }
            )
        )
        if post:
            bill.action_post()
        return bill

    def _assert_product_state(self, product, cost, list_price, company_taxes):
        product.invalidate_recordset()
        self.assertAlmostEqual(product.standard_price, cost, places=4)
        self.assertAlmostEqual(product.list_price, list_price, places=2)
        taxes = product.taxes_id.filtered(
            lambda tax: tax.type_tax_use == "sale" and tax.company_id == self.company
        )
        self.assertEqual(taxes, company_taxes)

    # ------------------------------------------------------------------
    # Cálculo y edición por línea
    # ------------------------------------------------------------------
    def test_purchase_line_preview_formula(self):
        """Costo neto con descuento: ganancia 30 % produce precio de venta 3,96."""
        order = self._create_margin_po()
        line = order.order_line
        self.assertAlmostEqual(line.margin_unit_cost_usd, 1.849402, places=5)
        self.assertAlmostEqual(line.margin_gain_percent, 30.0, places=2)
        self.assertAlmostEqual(line.margin_sale_price_usd, 3.96, places=2)
        self.assertAlmostEqual(line.margin_tax_percent, 0.0, places=2)
        self.assertAlmostEqual(line.margin_tax_amount_usd, 0.0, places=2)
        self.assertAlmostEqual(line.margin_final_price_usd, 3.96, places=2)

    def test_line_breaks_down_iva_and_final_price(self):
        """Costo 5, ganancia 30 % e IVA 16 %: venta 7,14, IVA 1,14, final 8,28."""
        product, _sale_tax = self._create_taxed_product()
        order = self._create_margin_po(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
        )
        line = order.order_line
        self.assertAlmostEqual(line.margin_unit_cost_usd, 5.0, places=4)
        self.assertAlmostEqual(line.margin_gain_percent, 30.0, places=2)
        self.assertAlmostEqual(line.margin_sale_price_usd, 7.14, places=2)
        self.assertAlmostEqual(line.margin_tax_percent, 16.0, places=2)
        self.assertAlmostEqual(line.margin_tax_amount_usd, 1.14, places=2)
        self.assertAlmostEqual(line.margin_final_price_usd, 8.28, places=2)
        self.assertAlmostEqual(line.margin_final_price_bs, 828.0, places=2)

    def test_gain_is_per_line_not_general(self):
        """Cada línea usa su propia ganancia y actualiza su producto por separado."""
        product_a, _tax_a = self._create_taxed_product("Producto A")
        product_b, _tax_b = self._create_taxed_product("Producto B")
        order = self._create_margin_po(
            binance=100.0,
            bcv=100.0,
            lines=[
                {
                    "product_id": product_a.id,
                    "product_qty": 1.0,
                    "price_unit": 5.0,
                    "discount": 0.0,
                    "tax_ids": [Command.clear()],
                    "margin_gain_percent": 20.0,
                },
                {
                    "product_id": product_b.id,
                    "product_qty": 1.0,
                    "price_unit": 10.0,
                    "discount": 0.0,
                    "tax_ids": [Command.clear()],
                    "margin_gain_percent": 50.0,
                },
            ],
        )
        line_a, line_b = order.order_line
        self.assertAlmostEqual(line_a.margin_sale_price_usd, 6.25, places=2)
        self.assertAlmostEqual(line_a.margin_tax_amount_usd, 1.0, places=2)
        self.assertAlmostEqual(line_a.margin_final_price_usd, 7.25, places=2)
        self.assertAlmostEqual(line_b.margin_sale_price_usd, 20.0, places=2)
        self.assertAlmostEqual(line_b.margin_tax_amount_usd, 3.2, places=2)
        self.assertAlmostEqual(line_b.margin_final_price_usd, 23.2, places=2)
        order.action_apply_margin_cost_and_price()
        product_a.invalidate_recordset()
        product_b.invalidate_recordset()
        self.assertAlmostEqual(product_a.standard_price, 5.0, places=4)
        self.assertAlmostEqual(product_a.list_price, 6.25, places=2)
        self.assertAlmostEqual(product_a.margin_percent, 20.0, places=2)
        self.assertAlmostEqual(product_b.standard_price, 10.0, places=4)
        self.assertAlmostEqual(product_b.list_price, 20.0, places=2)
        self.assertAlmostEqual(product_b.margin_percent, 50.0, places=2)

    def test_new_line_gain_defaults_from_product(self):
        """Al agregar una línea nueva se propone la Ganancia (%) del producto."""
        product, _sale_tax = self._create_taxed_product("Producto con ganancia 40")
        product.margin_percent = 40.0
        order = self._create_margin_po(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            apply_default_gain=False,
            lines=[
                {
                    "product_id": product.id,
                    "product_qty": 1.0,
                    "price_unit": 5.0,
                    "discount": 0.0,
                    "tax_ids": [Command.clear()],
                }
            ],
        )
        line = order.order_line
        self.assertAlmostEqual(line.margin_gain_percent, 40.0, places=2)
        self.assertAlmostEqual(line.margin_sale_price_usd, 8.33, places=2)
        self.assertAlmostEqual(line.margin_tax_amount_usd, 1.33, places=2)
        self.assertAlmostEqual(line.margin_final_price_usd, 9.66, places=2)

    def test_edit_cost_keeps_gain_and_recalculates_sale(self):
        """Editar el costo conserva el % de ganancia y recalcula los importes."""
        product, _sale_tax = self._create_taxed_product()
        order = self._create_margin_po(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
        )
        line = order.order_line
        line.write({"margin_unit_cost_usd": 6.0})
        self.assertAlmostEqual(line.margin_gain_percent, 30.0, places=2)
        self.assertAlmostEqual(line.margin_sale_price_usd, 8.57, places=2)
        self.assertAlmostEqual(line.margin_tax_amount_usd, 1.37, places=2)
        self.assertAlmostEqual(line.margin_final_price_usd, 9.94, places=2)

    def test_edit_gain_recalculates_sale_tax_and_final(self):
        """Editar el % de ganancia recalcula precio de venta, IVA y precio final."""
        product, _sale_tax = self._create_taxed_product()
        order = self._create_margin_po(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
        )
        line = order.order_line
        line.write({"margin_gain_percent": 50.0})
        self.assertAlmostEqual(line.margin_sale_price_usd, 10.0, places=2)
        self.assertAlmostEqual(line.margin_tax_amount_usd, 1.6, places=2)
        self.assertAlmostEqual(line.margin_final_price_usd, 11.6, places=2)

    def test_edit_sale_price_adjusts_gain_and_final(self):
        """Editar el precio de venta ajusta el % de ganancia, IVA y precio final."""
        product, _sale_tax = self._create_taxed_product()
        order = self._create_margin_po(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
        )
        line = order.order_line
        line.write({"margin_sale_price_usd": 9.0})
        self.assertAlmostEqual(line.margin_gain_percent, 44.44, places=2)
        self.assertAlmostEqual(line.margin_tax_amount_usd, 1.44, places=2)
        self.assertAlmostEqual(line.margin_final_price_usd, 10.44, places=2)

    def test_edit_tax_percent_and_tax_amount(self):
        """Editar IVA % o monto recalcula el componente dependiente."""
        product, _sale_tax = self._create_taxed_product()
        order = self._create_margin_po(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
        )
        line = order.order_line
        line.write({"margin_tax_percent": 8.0})
        self.assertAlmostEqual(line.margin_tax_amount_usd, 0.57, places=2)
        self.assertAlmostEqual(line.margin_final_price_usd, 7.71, places=2)
        self.assertAlmostEqual(line.margin_gain_percent, 30.0, places=2)
        line.write({"margin_tax_amount_usd": 1.0})
        self.assertAlmostEqual(line.margin_tax_percent, 14.01, places=2)
        self.assertAlmostEqual(line.margin_final_price_usd, 8.14, places=2)
        self.assertAlmostEqual(line.margin_gain_percent, 30.0, places=2)

    def test_edit_price_unit_recalculates_default_cost(self):
        """Si se muestra y edita el Precio unitario, el costo se recalcula."""
        product, _sale_tax = self._create_taxed_product()
        order = self._create_margin_po(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
        )
        order.order_line.write({"price_unit": 3.0})
        line = order.order_line
        self.assertAlmostEqual(line.margin_unit_cost_usd, 3.0, places=4)
        self.assertAlmostEqual(line.margin_gain_percent, 30.0, places=2)
        self.assertAlmostEqual(line.margin_sale_price_usd, 4.29, places=2)
        self.assertAlmostEqual(line.margin_tax_amount_usd, 0.69, places=2)
        self.assertAlmostEqual(line.margin_final_price_usd, 4.98, places=2)

    def test_discount_only_recalculates_cost_and_adjusts_gain(self):
        """El % de descuento solo cambia el costo; conserva el precio de venta."""
        product, _sale_tax = self._create_taxed_product("Producto con descuento")
        order = self._create_margin_po(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
        )
        line = order.order_line
        line.write({"discount": 10.0})
        self.assertAlmostEqual(line.margin_unit_cost_usd, 4.5, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, 7.14, places=2)
        self.assertAlmostEqual(line.margin_gain_percent, 36.97, places=2)
        self.assertAlmostEqual(line.margin_tax_amount_usd, 1.14, places=2)
        self.assertAlmostEqual(line.margin_final_price_usd, 8.28, places=2)

        line.write({"discount": 20.0})
        self.assertAlmostEqual(line.margin_unit_cost_usd, 4.0, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, 7.14, places=2)
        self.assertAlmostEqual(line.margin_gain_percent, 43.98, places=2)
        self.assertAlmostEqual(line.margin_final_price_usd, 8.28, places=2)

        line.write({"discount": 0.0})
        self.assertAlmostEqual(line.margin_unit_cost_usd, 5.0, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, 7.14, places=2)
        self.assertAlmostEqual(line.margin_gain_percent, 29.97, places=2)
        self.assertAlmostEqual(line.margin_final_price_usd, 8.28, places=2)

    def test_discount_only_changes_cost_in_form(self):
        """En el formulario, editar descuento cambia el costo y no el precio de venta."""
        product, _sale_tax = self._create_taxed_product("Producto descuento formulario")
        with Form(self.env["purchase.order"]) as order_form:
            order_form.partner_id = self.vendor
            order_form.margin_binance_rate = 100.0
            order_form.margin_bcv_rate = 100.0
            with order_form.order_line.new() as line_form:
                line_form.product_id = product
                line_form.product_qty = 1.0
                line_form.price_unit = 5.0
                line_form.tax_ids.clear()
                line_form.margin_gain_percent = 30.0
                line_form.discount = 10.0
                self.assertAlmostEqual(line_form.margin_unit_cost_usd, 4.5, places=4)
                self.assertAlmostEqual(line_form.margin_sale_price_usd, 7.14, places=2)
                self.assertAlmostEqual(line_form.margin_gain_percent, 36.97, places=2)
                self.assertAlmostEqual(line_form.margin_tax_amount_usd, 1.14, places=2)
                self.assertAlmostEqual(line_form.margin_final_price_usd, 8.28, places=2)
                # Editar el precio de venta posteriormente sí ajusta la ganancia.
                line_form.margin_sale_price_usd = 8.0
                self.assertAlmostEqual(line_form.margin_gain_percent, 43.75, places=2)
                self.assertAlmostEqual(line_form.margin_tax_amount_usd, 1.28, places=2)
                self.assertAlmostEqual(line_form.margin_final_price_usd, 9.28, places=2)
            order = order_form.save()
        line = order.order_line
        self.assertAlmostEqual(line.margin_unit_cost_usd, 4.5, places=4)
        self.assertAlmostEqual(line.discount, 10.0, places=2)
        self.assertAlmostEqual(line.margin_sale_price_usd, 8.0, places=2)
        self.assertAlmostEqual(line.margin_gain_percent, 43.75, places=2)
        self.assertAlmostEqual(line.margin_final_price_usd, 9.28, places=2)

    def test_header_rate_change_recalculates_lines(self):
        """Cambiar la tasa Binance en la cabecera recalcula las líneas por ORM."""
        product, _sale_tax = self._create_taxed_product()
        order = self._create_margin_po(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
        )
        order.write({"margin_binance_rate": 200.0})
        line = order.order_line
        self.assertAlmostEqual(line.margin_gain_percent, 30.0, places=2)
        self.assertAlmostEqual(line.margin_sale_price_usd, 14.29, places=2)
        self.assertAlmostEqual(line.margin_tax_amount_usd, 2.29, places=2)
        self.assertAlmostEqual(line.margin_final_price_usd, 16.58, places=2)

    def test_purchase_form_defaults_and_edits(self):
        """El formulario propone valores, recalcula al cambiar tasas y permite editar."""
        product, _sale_tax = self._create_taxed_product()
        with Form(self.env["purchase.order"]) as order_form:
            order_form.partner_id = self.vendor
            order_form.margin_binance_rate = 100.0
            order_form.margin_bcv_rate = 100.0
            with order_form.order_line.new() as line_form:
                line_form.product_id = product
                line_form.product_qty = 1.0
                line_form.price_unit = 5.0
                line_form.tax_ids.clear()
                line_form.margin_gain_percent = 30.0
                self.assertAlmostEqual(line_form.margin_unit_cost_usd, 5.0, places=4)
                self.assertAlmostEqual(line_form.margin_sale_price_usd, 7.14, places=2)
                self.assertAlmostEqual(line_form.margin_tax_percent, 16.0, places=2)
                self.assertAlmostEqual(line_form.margin_tax_amount_usd, 1.14, places=2)
                self.assertAlmostEqual(line_form.margin_final_price_usd, 8.28, places=2)
            order_form.margin_binance_rate = 200.0
            with order_form.order_line.edit(0) as line_form:
                self.assertAlmostEqual(line_form.margin_sale_price_usd, 14.29, places=2)
                self.assertAlmostEqual(line_form.margin_final_price_usd, 16.58, places=2)
                line_form.margin_final_price_usd = 20.0
                self.assertAlmostEqual(line_form.margin_sale_price_usd, 17.24, places=2)
                self.assertAlmostEqual(line_form.margin_tax_amount_usd, 2.76, places=2)
                self.assertAlmostEqual(line_form.margin_gain_percent, 42.0, places=2)
            order = order_form.save()
        self.assertAlmostEqual(order.margin_binance_rate, 200.0, places=4)
        line = order.order_line
        self.assertAlmostEqual(line.margin_gain_percent, 42.0, places=2)
        self.assertAlmostEqual(line.margin_sale_price_usd, 17.24, places=2)
        self.assertAlmostEqual(line.margin_tax_percent, 16.0, places=2)
        self.assertAlmostEqual(line.margin_tax_amount_usd, 2.76, places=2)
        self.assertAlmostEqual(line.margin_final_price_usd, 20.0, places=2)

    # ------------------------------------------------------------------
    # Sincronización de costo e IVA con subtotal, IVA y total general
    # ------------------------------------------------------------------
    def test_cost_syncs_purchase_price_and_totals_form(self):
        """Costo USD en el formulario sincroniza price_unit, totales de OC y factura."""
        tax = self._create_purchase_tax(name="IVA compra 16% costo form")
        product, _sale_tax = self._create_taxed_product("Producto costo sincronizado form")
        product.supplier_taxes_id = [Command.set(tax.ids)]
        with Form(self.env["purchase.order"]) as order_form:
            order_form.partner_id = self.vendor
            order_form.margin_binance_rate = 100.0
            order_form.margin_bcv_rate = 100.0
            with order_form.order_line.new() as line_form:
                line_form.product_id = product
                line_form.product_qty = 2.0
                line_form.price_unit = 0.0
                self.assertEqual(line_form.tax_ids.ids, tax.ids)
                line_form.margin_unit_cost_usd = 9.73
                self.assertAlmostEqual(line_form.price_unit, 9.73, places=4)
                self.assertEqual(line_form.tax_ids.ids, tax.ids)
            order = order_form.save()
        line = order.order_line
        self.assertAlmostEqual(line.price_unit, 9.73, places=4)
        self.assertEqual(line.tax_ids.ids, tax.ids)
        self.assertAlmostEqual(order.amount_untaxed, 19.46, places=2)
        self.assertAlmostEqual(order.amount_tax, 3.11, places=2)
        self.assertAlmostEqual(order.amount_total, 22.57, places=2)

        order.button_confirm()
        self.assertEqual(order.state, "purchase")
        picking = order.picking_ids[:1]
        for move in picking.move_ids:
            move.quantity = move.product_uom_qty
            move.picked = True
        picking.with_context(skip_backorder=True).button_validate()
        order.action_create_invoice()
        bill = order.invoice_ids[:1]
        if not bill.invoice_date:
            bill.write({"invoice_date": fields.Date.context_today(self)})
        bill.action_post()
        self.assertEqual(bill.state, "posted")
        self.assertAlmostEqual(bill.amount_untaxed, 19.46, places=2)
        self.assertAlmostEqual(bill.amount_tax, 3.11, places=2)
        self.assertAlmostEqual(bill.amount_total, 22.57, places=2)
        self.assertEqual(bill.invoice_line_ids.tax_ids.ids, tax.ids)

    def test_cost_syncs_purchase_price_and_totals_orm(self):
        """Costo USD por ORM sincroniza price_unit y totales al editar y al crear."""
        tax = self._create_purchase_tax(name="IVA compra 16% costo orm")
        product, _sale_tax = self._create_taxed_product("Producto costo sincronizado orm")
        product.supplier_taxes_id = [Command.set(tax.ids)]
        order = self._create_margin_po(
            binance=100.0,
            bcv=100.0,
            margin=30.0,
            lines=[
                {
                    "product_id": product.id,
                    "product_qty": 2.0,
                    "product_uom_id": product.uom_id.id,
                    "price_unit": 0.0,
                    "discount": 0.0,
                    "tax_ids": [Command.set(tax.ids)],
                }
            ],
        )
        line = order.order_line
        self.assertAlmostEqual(order.amount_untaxed, 0.0, places=2)
        self.assertAlmostEqual(order.amount_total, 0.0, places=2)
        line.write({"margin_unit_cost_usd": 9.73})
        self.assertAlmostEqual(line.price_unit, 9.73, places=4)
        self.assertEqual(line.tax_ids.ids, tax.ids)
        self.assertAlmostEqual(order.amount_untaxed, 19.46, places=2)
        self.assertAlmostEqual(order.amount_tax, 3.11, places=2)
        self.assertAlmostEqual(order.amount_total, 22.57, places=2)

        created_order = self._create_margin_po(
            binance=100.0,
            bcv=100.0,
            margin=30.0,
            lines=[
                {
                    "product_id": product.id,
                    "product_qty": 2.0,
                    "product_uom_id": product.uom_id.id,
                    "price_unit": 0.0,
                    "discount": 0.0,
                    "tax_ids": [Command.set(tax.ids)],
                    "margin_unit_cost_usd": 9.73,
                }
            ],
        )
        created_line = created_order.order_line
        self.assertAlmostEqual(created_line.price_unit, 9.73, places=4)
        self.assertAlmostEqual(created_order.amount_untaxed, 19.46, places=2)
        self.assertAlmostEqual(created_order.amount_tax, 3.11, places=2)
        self.assertAlmostEqual(created_order.amount_total, 22.57, places=2)

    def test_cost_sync_applies_line_discount(self):
        """El costo USD se convierte a precio bruto respetando el % de descuento."""
        tax = self._create_purchase_tax(name="IVA compra 16% costo descuento")
        product, _sale_tax = self._create_taxed_product("Producto costo con descuento")
        product.supplier_taxes_id = [Command.set(tax.ids)]
        order = self._create_margin_po(
            binance=100.0,
            bcv=100.0,
            margin=30.0,
            lines=[
                {
                    "product_id": product.id,
                    "product_qty": 2.0,
                    "product_uom_id": product.uom_id.id,
                    "price_unit": 0.0,
                    "discount": 10.0,
                    "tax_ids": [Command.set(tax.ids)],
                    "margin_unit_cost_usd": 9.0,
                }
            ],
        )
        line = order.order_line
        self.assertAlmostEqual(line.price_unit, 10.0, places=4)
        self.assertAlmostEqual(line.price_subtotal, 18.0, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 9.0, places=4)
        self.assertAlmostEqual(order.amount_untaxed, 18.0, places=2)
        self.assertAlmostEqual(order.amount_tax, 2.88, places=2)
        self.assertAlmostEqual(order.amount_total, 20.88, places=2)

    def test_cost_sync_with_included_purchase_tax(self):
        """Costo USD con IVA de compra incluido genera precio bruto y neto correctos."""
        base_tax = self.company.account_purchase_tax_id or self.env["account.tax"].search(
            [
                ("company_id", "=", self.company.id),
                ("type_tax_use", "=", "purchase"),
                ("amount_type", "=", "percent"),
            ],
            limit=1,
        )
        if not base_tax:
            self.skipTest("La compañía de prueba no tiene impuesto de compra")
        tax = base_tax.copy(
            {
                "name": "IVA compra 16% incluido costo prueba",
                "amount": 16.0,
                "amount_type": "percent",
                "type_tax_use": "purchase",
                "price_include_override": "tax_included",
                "company_id": self.company.id,
            }
        )
        product, _sale_tax = self._create_taxed_product("Producto costo IVA incluido")
        product.supplier_taxes_id = [Command.set(tax.ids)]
        order = self._create_margin_po(
            binance=100.0,
            bcv=100.0,
            margin=30.0,
            lines=[
                {
                    "product_id": product.id,
                    "product_qty": 2.0,
                    "product_uom_id": product.uom_id.id,
                    "price_unit": 0.0,
                    "discount": 0.0,
                    "tax_ids": [Command.set(tax.ids)],
                    "margin_unit_cost_usd": 10.0,
                }
            ],
        )
        line = order.order_line
        self.assertAlmostEqual(line.price_unit, 11.6, places=4)
        self.assertAlmostEqual(line.price_subtotal, 20.0, places=2)
        self.assertAlmostEqual(order.amount_untaxed, 20.0, places=2)
        self.assertAlmostEqual(order.amount_tax, 3.2, places=2)
        self.assertAlmostEqual(order.amount_total, 23.2, places=2)
        line.write({"margin_unit_cost_usd": 20.0})
        self.assertAlmostEqual(line.price_unit, 23.2, places=4)
        self.assertAlmostEqual(order.amount_untaxed, 40.0, places=2)
        self.assertAlmostEqual(order.amount_tax, 6.4, places=2)
        self.assertAlmostEqual(order.amount_total, 46.4, places=2)

    def test_purchase_iva_percent_zero_syncs_tax_and_invoice_totals(self):
        """IVA 0 en la línea de OC baja impuesto y total de la OC y su factura."""
        tax = self._create_purchase_tax(name="IVA compra 16% iva cero oc")
        product, _sale_tax = self._create_taxed_product("Producto IVA cero OC")
        product.supplier_taxes_id = [Command.set(tax.ids)]
        with Form(self.env["purchase.order"]) as order_form:
            order_form.partner_id = self.vendor
            order_form.margin_binance_rate = 100.0
            order_form.margin_bcv_rate = 100.0
            with order_form.order_line.new() as line_form:
                line_form.product_id = product
                line_form.product_qty = 2.0
                line_form.price_unit = 9.73
                self.assertEqual(line_form.tax_ids.ids, tax.ids)
                line_form.margin_tax_percent = 0.0
                self.assertFalse(line_form.tax_ids)
                self.assertAlmostEqual(line_form.margin_tax_amount_usd, 0.0, places=2)
                self.assertAlmostEqual(
                    line_form.margin_final_price_usd, line_form.margin_sale_price_usd, places=2
                )
            order = order_form.save()
        line = order.order_line
        self.assertFalse(line.tax_ids)
        self.assertAlmostEqual(line.margin_tax_percent, 0.0, places=2)
        self.assertAlmostEqual(order.amount_untaxed, 19.46, places=2)
        self.assertAlmostEqual(order.amount_tax, 0.0, places=2)
        self.assertAlmostEqual(order.amount_total, 19.46, places=2)

        line.write({"margin_tax_percent": 16.0})
        self.assertEqual(line.tax_ids.ids, tax.ids)
        self.assertAlmostEqual(order.amount_tax, 3.11, places=2)
        self.assertAlmostEqual(order.amount_total, 22.57, places=2)
        line.write({"margin_tax_amount_usd": 0.0})
        self.assertAlmostEqual(line.margin_tax_percent, 0.0, places=2)
        self.assertFalse(line.tax_ids)
        self.assertAlmostEqual(order.amount_total, 19.46, places=2)

        order.button_confirm()
        self.assertEqual(order.state, "purchase")
        picking = order.picking_ids[:1]
        for move in picking.move_ids:
            move.quantity = move.product_uom_qty
            move.picked = True
        picking.with_context(skip_backorder=True).button_validate()
        order.action_create_invoice()
        bill = order.invoice_ids[:1]
        if not bill.invoice_date:
            bill.write({"invoice_date": fields.Date.context_today(self)})
        self.assertFalse(bill.invoice_line_ids.tax_ids)
        self.assertAlmostEqual(bill.amount_untaxed, 19.46, places=2)
        self.assertAlmostEqual(bill.amount_tax, 0.0, places=2)
        self.assertAlmostEqual(bill.amount_total, 19.46, places=2)
        bill.action_post()
        self.assertEqual(bill.state, "posted")
        self.assertAlmostEqual(bill.amount_untaxed, 19.46, places=2)
        self.assertAlmostEqual(bill.amount_tax, 0.0, places=2)
        self.assertAlmostEqual(bill.amount_total, 19.46, places=2)

    def test_invoice_from_order_totals_follow_line_iva_percent(self):
        """El bloque Subtotal/IVA/Total de la factura respeta el IVA por línea de la OC."""
        tax = self._create_purchase_tax(name="IVA compra 16% mixto")
        products = []
        for name in ("Producto mixto A", "Producto mixto B", "Producto mixto C"):
            product, _sale_tax = self._create_taxed_product(name)
            product.supplier_taxes_id = [Command.set(tax.ids)]
            products.append(product)
        order = self._create_margin_po(
            binance=100.0,
            bcv=100.0,
            lines=[
                {
                    "product_id": products[0].id,
                    "product_qty": 2.0,
                    "product_uom_id": products[0].uom_id.id,
                    "price_unit": 9.73,
                    "discount": 0.0,
                },
                {
                    "product_id": products[1].id,
                    "product_qty": 3.0,
                    "product_uom_id": products[1].uom_id.id,
                    "price_unit": 11.06,
                    "discount": 0.0,
                    "margin_tax_percent": 0.0,
                },
                {
                    "product_id": products[2].id,
                    "product_qty": 1.0,
                    "product_uom_id": products[2].uom_id.id,
                    "price_unit": 11.42,
                    "discount": 0.0,
                },
            ],
        )
        lines_by_product = {line.product_id: line for line in order.order_line}
        self.assertEqual(lines_by_product[products[0]].tax_ids.ids, tax.ids)
        self.assertFalse(lines_by_product[products[1]].tax_ids)
        self.assertEqual(lines_by_product[products[2]].tax_ids.ids, tax.ids)
        self.assertAlmostEqual(order.amount_untaxed, 64.06, places=2)
        self.assertAlmostEqual(order.amount_tax, 4.94, places=2)
        self.assertAlmostEqual(order.amount_total, 69.0, places=2)

        order.button_confirm()
        picking = order.picking_ids[:1]
        for move in picking.move_ids:
            move.quantity = move.product_uom_qty
            move.picked = True
        picking.with_context(skip_backorder=True).button_validate()
        order.action_create_invoice()
        bill = order.invoice_ids[:1]
        if not bill.invoice_date:
            bill.write({"invoice_date": fields.Date.context_today(self)})
        bill_lines_by_product = {line.product_id: line for line in bill.invoice_line_ids}
        self.assertEqual(bill_lines_by_product[products[0]].tax_ids.ids, tax.ids)
        self.assertFalse(bill_lines_by_product[products[1]].tax_ids)
        self.assertEqual(bill_lines_by_product[products[2]].tax_ids.ids, tax.ids)
        self.assertAlmostEqual(bill.amount_untaxed, 64.06, places=2)
        self.assertAlmostEqual(bill.amount_tax, 4.94, places=2)
        self.assertAlmostEqual(bill.amount_total, 69.0, places=2)
        bill.action_post()
        self.assertEqual(bill.state, "posted")
        self.assertAlmostEqual(bill.amount_untaxed, 64.06, places=2)
        self.assertAlmostEqual(bill.amount_tax, 4.94, places=2)
        self.assertAlmostEqual(bill.amount_total, 69.0, places=2)

    def test_direct_bill_iva_percent_zero_syncs_tax_and_totals(self):
        """IVA 0 en factura directa sincroniza tax_ids y totales por ORM y formulario."""
        tax = self._create_purchase_tax(name="IVA compra 16% iva cero factura")
        product, _sale_tax = self._create_taxed_product("Producto IVA cero factura")
        product.supplier_taxes_id = [Command.set(tax.ids)]
        bill = self._create_direct_bill(
            product=product,
            price_unit=9.73,
            discount=0.0,
            quantity=2.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
            taxes=tax,
        )
        line = bill.invoice_line_ids
        self.assertEqual(line.tax_ids.ids, tax.ids)
        self.assertAlmostEqual(bill.amount_untaxed, 19.46, places=2)
        self.assertAlmostEqual(bill.amount_tax, 3.11, places=2)
        self.assertAlmostEqual(bill.amount_total, 22.57, places=2)
        line.write({"margin_tax_percent": 0.0})
        self.assertFalse(line.tax_ids)
        self.assertAlmostEqual(bill.amount_tax, 0.0, places=2)
        self.assertAlmostEqual(bill.amount_total, 19.46, places=2)
        line.write({"margin_tax_percent": 16.0})
        self.assertEqual(line.tax_ids.ids, tax.ids)
        self.assertAlmostEqual(bill.amount_tax, 3.11, places=2)
        self.assertAlmostEqual(bill.amount_total, 22.57, places=2)
        line.write({"margin_tax_amount_usd": 0.0})
        self.assertFalse(line.tax_ids)
        self.assertAlmostEqual(bill.amount_total, 19.46, places=2)

        with Form(
            self.env["account.move"].with_context(default_move_type="in_invoice")
        ) as bill_form:
            bill_form.partner_id = self.vendor
            bill_form.invoice_date = fields.Date.context_today(self)
            bill_form.margin_binance_rate = 100.0
            bill_form.margin_bcv_rate = 100.0
            with bill_form.invoice_line_ids.new() as line_form:
                line_form.product_id = product
                line_form.quantity = 2.0
                line_form.price_unit = 9.73
                self.assertEqual(line_form.tax_ids.ids, tax.ids)
                line_form.margin_tax_percent = 0.0
                self.assertFalse(line_form.tax_ids)
            bill_form_new = bill_form.save()
        line_new = bill_form_new.invoice_line_ids
        self.assertFalse(line_new.tax_ids)
        self.assertAlmostEqual(bill_form_new.amount_untaxed, 19.46, places=2)
        self.assertAlmostEqual(bill_form_new.amount_tax, 0.0, places=2)
        self.assertAlmostEqual(bill_form_new.amount_total, 19.46, places=2)
        bill_form_new.action_post()
        self.assertEqual(bill_form_new.state, "posted")
        self.assertAlmostEqual(bill_form_new.amount_untaxed, 19.46, places=2)
        self.assertAlmostEqual(bill_form_new.amount_tax, 0.0, places=2)
        self.assertAlmostEqual(bill_form_new.amount_total, 19.46, places=2)

    def test_clear_tax_ids_in_form_is_respected(self):
        """Limpiar Impuestos en el formulario no lo revierte la sincronización de IVA (%)."""
        tax = self._create_purchase_tax(name="IVA compra 16% limpiar form")
        product, _sale_tax = self._create_taxed_product("Producto limpiar impuesto form")
        product.supplier_taxes_id = [Command.set(tax.ids)]
        with Form(self.env["purchase.order"]) as order_form:
            order_form.partner_id = self.vendor
            order_form.margin_binance_rate = 100.0
            order_form.margin_bcv_rate = 100.0
            with order_form.order_line.new() as line_form:
                line_form.product_id = product
                line_form.product_qty = 2.0
                line_form.price_unit = 9.73
                self.assertEqual(line_form.tax_ids.ids, tax.ids)
                line_form.tax_ids.clear()
                self.assertFalse(line_form.tax_ids)
            order = order_form.save()
        self.assertFalse(order.order_line.tax_ids)
        self.assertAlmostEqual(order.amount_untaxed, 19.46, places=2)
        self.assertAlmostEqual(order.amount_tax, 0.0, places=2)
        self.assertAlmostEqual(order.amount_total, 19.46, places=2)

        with Form(
            self.env["account.move"].with_context(default_move_type="in_invoice")
        ) as bill_form:
            bill_form.partner_id = self.vendor
            bill_form.invoice_date = fields.Date.context_today(self)
            bill_form.margin_binance_rate = 100.0
            bill_form.margin_bcv_rate = 100.0
            with bill_form.invoice_line_ids.new() as line_form:
                line_form.product_id = product
                line_form.quantity = 2.0
                line_form.price_unit = 9.73
                self.assertEqual(line_form.tax_ids.ids, tax.ids)
                line_form.tax_ids.clear()
                self.assertFalse(line_form.tax_ids)
            bill = bill_form.save()
        self.assertFalse(bill.invoice_line_ids.tax_ids)
        self.assertAlmostEqual(bill.amount_untaxed, 19.46, places=2)
        self.assertAlmostEqual(bill.amount_tax, 0.0, places=2)
        self.assertAlmostEqual(bill.amount_total, 19.46, places=2)

    # ------------------------------------------------------------------
    # Aplicación a productos desde la orden
    # ------------------------------------------------------------------
    def test_purchase_apply_button_updates_product_and_tax(self):
        """El botón aplica costo, precio de venta sin IVA e IVA excluido."""
        product, sale_tax = self._create_taxed_product()
        order = self._create_margin_po(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
        )
        result = order.action_apply_margin_cost_and_price()
        self.assertEqual(result["tag"], "display_notification")
        self.assertEqual(result["params"]["type"], "success")
        product.invalidate_recordset()
        self.assertAlmostEqual(product.standard_price, 5.0, places=4)
        self.assertAlmostEqual(product.list_price, 7.14, places=2)
        self.assertAlmostEqual(product.margin_percent, 29.97, places=2)
        self.assertEqual(
            product.taxes_id.filtered(lambda t: t.company_id == self.company), sale_tax
        )
        self.assertFalse(sale_tax.price_include)
        totals = sale_tax.compute_all(7.14, self.company.currency_id, 1.0)
        self.assertAlmostEqual(totals["total_included"], 8.28, places=2)
        # Reaplicar es idempotente.
        order.action_apply_margin_cost_and_price()
        product.invalidate_recordset()
        self.assertAlmostEqual(product.list_price, 7.14, places=2)

    def test_purchase_confirm_auto_applies(self):
        """Al confirmar la orden se actualizan costo, precio de venta e IVA."""
        product, sale_tax = self._create_taxed_product()
        order = self._create_margin_po(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
        )
        order.button_confirm()
        self.assertEqual(order.state, "purchase")
        product.invalidate_recordset()
        self.assertAlmostEqual(product.standard_price, 5.0, places=4)
        self.assertAlmostEqual(product.list_price, 7.14, places=2)
        self.assertEqual(
            product.taxes_id.filtered(
                lambda t: t.type_tax_use == "sale" and t.company_id == self.company
            ),
            sale_tax,
        )

    def test_purchase_confirm_without_rates_does_not_block(self):
        """Una compra normal sin tasas se confirma y no toca el producto."""
        order = self._create_margin_po(binance=0.0, bcv=200.0, margin=30.0)
        order.button_confirm()
        self.assertEqual(order.state, "purchase")
        self.margin_product.invalidate_recordset()
        self.assertAlmostEqual(self.margin_product.standard_price, 0.0, places=4)
        self.assertAlmostEqual(self.margin_product.list_price, 1.0, places=2)
        with self.assertRaises(UserError):
            order.action_apply_margin_cost_and_price()

    def test_purchase_uom_conversion(self):
        """El costo por empaque se convierte a la unidad base del producto."""
        order = self._create_margin_po(
            price_unit=6.0,
            discount=0.0,
            quantity=2.0,
            uom=self.uom_pack_of_6,
            binance=100.0,
            bcv=100.0,
            margin=0.0,
        )
        line = order.order_line
        self.assertAlmostEqual(line.margin_unit_cost_usd, 1.0, places=6)
        self.assertAlmostEqual(line.margin_sale_price_usd, 1.0, places=2)
        order.action_apply_margin_cost_and_price()
        self.margin_product.invalidate_recordset()
        self.assertAlmostEqual(self.margin_product.standard_price, 1.0, places=4)
        self.assertAlmostEqual(self.margin_product.list_price, 1.0, places=2)

    def test_purchase_duplicate_product_uses_weighted_average(self):
        """Dos líneas del mismo producto usan costo y precio ponderados."""
        order = self._create_margin_po(
            binance=100.0,
            bcv=100.0,
            margin=0.0,
            lines=[
                {
                    "product_id": self.margin_product.id,
                    "product_qty": 10.0,
                    "price_unit": 1.0,
                    "discount": 0.0,
                    "tax_ids": [Command.clear()],
                },
                {
                    "product_id": self.margin_product.id,
                    "product_qty": 30.0,
                    "price_unit": 2.0,
                    "discount": 0.0,
                    "tax_ids": [Command.clear()],
                },
            ],
        )
        order.action_apply_margin_cost_and_price()
        self.margin_product.invalidate_recordset()
        self.assertAlmostEqual(self.margin_product.standard_price, 1.75, places=4)
        self.assertAlmostEqual(self.margin_product.list_price, 1.75, places=2)

    # ------------------------------------------------------------------
    # Factura de proveedor
    # ------------------------------------------------------------------
    def test_direct_bill_post_updates_cost_and_price(self):
        """Validar la factura actualiza Inventario (costo) y Producto (precio)."""
        bill = self._create_direct_bill()
        line = bill.invoice_line_ids
        self.assertAlmostEqual(line.margin_unit_cost_usd, 10.0, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, 16.0, places=2)
        self.assertAlmostEqual(line.margin_final_price_usd, 16.0, places=2)
        bill.action_post()
        self.assertEqual(bill.state, "posted")
        self.margin_product.invalidate_recordset()
        self.assertAlmostEqual(self.margin_product.standard_price, 10.0, places=4)
        self.assertAlmostEqual(self.margin_product.list_price, 16.0, places=2)
        self.assertAlmostEqual(self.margin_product.margin_percent, 37.5, places=2)

    def test_bill_taxed_product_breakdown_and_post(self):
        """Factura con IVA 16 %: venta 7,14, IVA 1,14, final 8,28 y POS 8,28."""
        product, sale_tax = self._create_taxed_product("Producto factura con IVA")
        bill = self._create_direct_bill(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
            post=True,
        )
        line = bill.invoice_line_ids
        self.assertAlmostEqual(line.margin_sale_price_usd, 7.14, places=2)
        self.assertAlmostEqual(line.margin_tax_percent, 16.0, places=2)
        self.assertAlmostEqual(line.margin_tax_amount_usd, 1.14, places=2)
        self.assertAlmostEqual(line.margin_final_price_usd, 8.28, places=2)
        self.assertEqual(bill.state, "posted")
        product.invalidate_recordset()
        self.assertAlmostEqual(product.standard_price, 5.0, places=4)
        self.assertAlmostEqual(product.list_price, 7.14, places=2)
        self.assertEqual(
            product.taxes_id.filtered(
                lambda t: t.type_tax_use == "sale" and t.company_id == self.company
            ),
            sale_tax,
        )
        self.assertFalse(sale_tax.price_include)
        totals = sale_tax.compute_all(product.list_price, self.company.currency_id, 1.0)
        self.assertAlmostEqual(totals["total_included"], 8.28, places=2)

    def test_bill_final_price_edit_adjusts_gain_and_post(self):
        """Editar el precio final en la factura ajusta ganancia y producto."""
        product, sale_tax = self._create_taxed_product("Producto final editado")
        bill = self._create_direct_bill(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
        )
        line = bill.invoice_line_ids
        line.write({"margin_final_price_usd": 10.0})
        self.assertAlmostEqual(line.margin_sale_price_usd, 8.62, places=2)
        self.assertAlmostEqual(line.margin_tax_amount_usd, 1.38, places=2)
        self.assertAlmostEqual(line.margin_tax_percent, 16.0, places=2)
        self.assertAlmostEqual(line.margin_gain_percent, 42.0, places=2)
        bill.action_post()
        product.invalidate_recordset()
        self.assertAlmostEqual(product.standard_price, 5.0, places=4)
        self.assertAlmostEqual(product.list_price, 8.62, places=2)
        self.assertEqual(
            product.taxes_id.filtered(
                lambda t: t.type_tax_use == "sale" and t.company_id == self.company
            ),
            sale_tax,
        )
        totals = sale_tax.compute_all(8.62, self.company.currency_id, 1.0)
        self.assertAlmostEqual(totals["total_included"], 10.0, places=2)

    def test_bill_manual_cost_override(self):
        """El costo editable de la línea de factura recalcula el precio."""
        bill = self._create_direct_bill()
        bill.invoice_line_ids.write({"margin_unit_cost_usd": 12.0})
        self.assertAlmostEqual(bill.invoice_line_ids.margin_sale_price_usd, 19.2, places=2)
        bill.action_post()
        self.margin_product.invalidate_recordset()
        self.assertAlmostEqual(self.margin_product.standard_price, 12.0, places=4)
        self.assertAlmostEqual(self.margin_product.list_price, 19.2, places=2)

    def test_bill_form_preview_edit_cost_and_final(self):
        """En el formulario de factura se editan costo y precio final con recálculo."""
        with Form(
            self.env["account.move"].with_context(default_move_type="in_invoice")
        ) as bill_form:
            bill_form.partner_id = self.vendor
            bill_form.invoice_date = fields.Date.context_today(self)
            bill_form.margin_binance_rate = 900.0
            bill_form.margin_bcv_rate = 750.0
            with bill_form.invoice_line_ids.new() as line_form:
                line_form.product_id = self.margin_product
                line_form.quantity = 2.0
                line_form.price_unit = 10.0
                line_form.tax_ids.clear()
                line_form.margin_gain_percent = 25.0
                self.assertAlmostEqual(line_form.margin_unit_cost_usd, 10.0, places=4)
                self.assertAlmostEqual(line_form.margin_sale_price_usd, 16.0, places=2)
                line_form.margin_unit_cost_usd = 12.0
                self.assertAlmostEqual(line_form.margin_sale_price_usd, 19.2, places=2)
                line_form.margin_final_price_usd = 24.0
                self.assertAlmostEqual(line_form.margin_sale_price_usd, 24.0, places=2)
                self.assertAlmostEqual(line_form.margin_gain_percent, 40.0, places=2)
            bill = bill_form.save()
        line = bill.invoice_line_ids
        self.assertAlmostEqual(line.margin_unit_cost_usd, 12.0, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, 24.0, places=2)
        self.assertAlmostEqual(line.margin_gain_percent, 40.0, places=2)
        bill.action_post()
        self.margin_product.invalidate_recordset()
        self.assertAlmostEqual(self.margin_product.standard_price, 12.0, places=4)
        self.assertAlmostEqual(self.margin_product.list_price, 24.0, places=2)

    def test_bill_from_purchase_inherits_rates_and_line_values(self):
        """La factura desde la orden hereda tasas y valores de margen de la línea."""
        product, _sale_tax = self._create_taxed_product("Producto desde compra")
        order = self._create_margin_po(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
        )
        order.button_confirm()
        bill = self.env["account.move"].browse(order.action_create_invoice()["res_id"])
        bill.invoice_date = fields.Date.context_today(self)
        self.assertAlmostEqual(bill.margin_binance_rate, 100.0, places=4)
        self.assertAlmostEqual(bill.margin_bcv_rate, 100.0, places=4)
        bill_line = bill.invoice_line_ids
        self.assertAlmostEqual(bill_line.margin_unit_cost_usd, 5.0, places=4)
        self.assertAlmostEqual(bill_line.margin_gain_percent, 30.0, places=2)
        self.assertAlmostEqual(bill_line.margin_sale_price_usd, 7.14, places=2)
        self.assertAlmostEqual(bill_line.margin_tax_percent, 16.0, places=2)
        self.assertAlmostEqual(bill_line.margin_tax_amount_usd, 1.14, places=2)
        self.assertAlmostEqual(bill_line.margin_final_price_usd, 8.28, places=2)

        # El precio real de la factura cambia: se recalcula el costo y el precio.
        bill_line.write({"price_unit": 6.0, "discount": 0.0})
        self.assertAlmostEqual(bill_line.margin_unit_cost_usd, 6.0, places=4)
        self.assertAlmostEqual(bill_line.margin_gain_percent, 30.0, places=2)
        self.assertAlmostEqual(bill_line.margin_sale_price_usd, 8.57, places=2)
        self.assertAlmostEqual(bill_line.margin_tax_amount_usd, 1.37, places=2)
        self.assertAlmostEqual(bill_line.margin_final_price_usd, 9.94, places=2)
        bill.action_post()
        product.invalidate_recordset()
        self.assertAlmostEqual(product.standard_price, 6.0, places=4)
        self.assertAlmostEqual(product.list_price, 8.57, places=2)

    def test_bill_discount_only_changes_cost_and_keeps_sale(self):
        """En factura, el descuento solo afecta el costo; el precio de venta queda."""
        product, _sale_tax = self._create_taxed_product("Producto factura descuento")
        bill = self._create_direct_bill(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
        )
        line = bill.invoice_line_ids
        line.write({"discount": 10.0})
        self.assertAlmostEqual(line.margin_unit_cost_usd, 4.5, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, 7.14, places=2)
        self.assertAlmostEqual(line.margin_gain_percent, 36.97, places=2)
        self.assertAlmostEqual(line.margin_tax_amount_usd, 1.14, places=2)
        self.assertAlmostEqual(line.margin_final_price_usd, 8.28, places=2)
        bill.action_post()
        product.invalidate_recordset()
        self.assertAlmostEqual(product.standard_price, 4.5, places=4)
        self.assertAlmostEqual(product.list_price, 7.14, places=2)

    def test_bill_header_rate_change_recalculates_orm(self):
        """Cambiar una tasa en la cabecera por ORM recalcula la línea."""
        bill = self._create_direct_bill(
            price_unit=5.0, discount=0.0, quantity=1.0, binance=100.0, bcv=100.0, margin=30.0
        )
        bill.write({"margin_binance_rate": 200.0})
        line = bill.invoice_line_ids
        self.assertAlmostEqual(line.margin_gain_percent, 30.0, places=2)
        self.assertAlmostEqual(line.margin_sale_price_usd, 14.29, places=2)
        self.assertAlmostEqual(line.margin_final_price_usd, 14.29, places=2)
        bill.action_post()
        self.margin_product.invalidate_recordset()
        self.assertAlmostEqual(self.margin_product.list_price, 14.29, places=2)

    def test_bill_without_rates_posts_without_touching_product(self):
        """Una factura de proveedor sin tasas se valida sin cambios en producto."""
        bill = self._create_direct_bill(binance=0.0, bcv=0.0, margin=25.0)
        bill.action_post()
        self.assertEqual(bill.state, "posted")
        self.margin_product.invalidate_recordset()
        self.assertAlmostEqual(self.margin_product.standard_price, 0.0, places=4)
        self.assertAlmostEqual(self.margin_product.list_price, 1.0, places=2)

    def test_vendor_refund_does_not_update_product(self):
        """Una nota de crédito de proveedor no actualiza costo ni precio."""
        refund = self._create_direct_bill(move_type="in_refund", price_unit=10.0, quantity=1.0)
        self.assertAlmostEqual(refund.invoice_line_ids.margin_unit_cost_usd, 0.0, places=4)
        refund.action_post()
        self.margin_product.invalidate_recordset()
        self.assertAlmostEqual(self.margin_product.standard_price, 0.0, places=4)
        self.assertAlmostEqual(self.margin_product.list_price, 1.0, places=2)
        with self.assertRaises(UserError):
            refund.action_apply_margin_cost_and_price()

    # ------------------------------------------------------------------
    # Columnas opcionales y orden en las vistas
    # ------------------------------------------------------------------
    def test_purchase_list_column_filtering_and_order(self):
        """Columnas visibles en orden con descuento al final; Odoo oculto y filtrable."""
        arch = self.env["purchase.order"].get_views([(False, "form")])["views"]["form"]["arch"]
        root = etree.fromstring(arch.encode())
        line_list = root.xpath("//field[@name='order_line']")[0].find("list")
        list_fields = line_list.findall("field")
        fields_by_name = {field.get("name"): field for field in list_fields}
        for hidden_name in ("price_unit", "price_subtotal", "tax_ids"):
            self.assertEqual(fields_by_name[hidden_name].get("optional"), "hide")
        for name in CUSTOM_COLUMNS:
            self.assertEqual(fields_by_name[name].get("optional"), "show")
        self.assertEqual(fields_by_name["discount"].get("string"), "% desc. línea")
        expected_visible = [
            "product_id",
            "product_qty",
            "margin_unit_cost_usd",
            "margin_gain_percent",
            "margin_sale_price_usd",
            "margin_tax_percent",
            "margin_tax_amount_usd",
            "margin_final_price_usd",
            "discount",
        ]
        visible = [
            field.get("name")
            for field in list_fields
            if field.get("name") in expected_visible and field.get("optional") != "hide"
        ]
        self.assertEqual(visible, expected_visible)

    def test_account_move_list_column_filtering_and_order(self):
        """En facturas, columnas visibles en el mismo orden y columnas Odoo filtrables."""
        arch = self.env["account.move"].get_views([(False, "form")])["views"]["form"]["arch"]
        root = etree.fromstring(arch.encode())
        line_list = root.xpath("//field[@name='invoice_line_ids']")[0].find("list")
        list_fields = line_list.findall("field")
        fields_by_name = {field.get("name"): field for field in list_fields}
        for hidden_name in ("price_unit", "price_subtotal", "tax_ids"):
            self.assertEqual(fields_by_name[hidden_name].get("optional"), "hide")
        for name in CUSTOM_COLUMNS:
            self.assertEqual(fields_by_name[name].get("optional"), "show")
        self.assertEqual(fields_by_name["discount"].get("string"), "% desc. línea")
        expected_visible = [
            "product_id",
            "quantity",
            "margin_unit_cost_usd",
            "margin_gain_percent",
            "margin_sale_price_usd",
            "margin_tax_percent",
            "margin_tax_amount_usd",
            "margin_final_price_usd",
            "discount",
        ]
        visible = [
            field.get("name")
            for field in list_fields
            if field.get("name") in expected_visible and field.get("optional") != "hide"
        ]
        self.assertEqual(visible, expected_visible)

    # ------------------------------------------------------------------
    # Reversión controlada al pasar a borrador / cancelar
    # ------------------------------------------------------------------
    def test_bill_draft_and_cancel_revert_product(self):
        """Pasar a borrador o cancelar restaura costo, precio e impuesto previos."""
        product, old_tax = self._create_taxed_product("Producto rollback")
        bill = self._create_direct_bill(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
            post=True,
        )
        self._assert_product_state(product, 5.0, 7.14, old_tax)
        Log = self.env["product.custom.margin.log"].sudo()
        log = Log.search([("move_id", "=", bill.id)])
        self.assertEqual(len(log), 1)
        self.assertEqual(log.state, "applied")
        self.assertAlmostEqual(log.old_list_price, 1.0, places=2)
        self.assertAlmostEqual(log.new_list_price, 7.14, places=2)
        self.assertEqual(log.old_company_tax_ids, old_tax)

        bill.button_draft()
        self.assertEqual(bill.state, "draft")
        self._assert_product_state(product, 0.0, 1.0, old_tax)
        log.invalidate_recordset()
        self.assertEqual(log.state, "reverted")
        self.assertTrue(log.reverted_at)

        # Al volver a validar se reaplica y se reutiliza el mismo registro.
        bill.action_post()
        self.assertEqual(bill.state, "posted")
        self._assert_product_state(product, 5.0, 7.14, old_tax)
        log.invalidate_recordset()
        self.assertEqual(log.state, "applied")
        self.assertEqual(Log.search_count([("move_id", "=", bill.id)]), 1)

        bill.button_cancel()
        self.assertEqual(bill.state, "cancel")
        self._assert_product_state(product, 0.0, 1.0, old_tax)
        log.invalidate_recordset()
        self.assertEqual(log.state, "reverted")

    def test_draft_apply_post_and_reset_keeps_original_state(self):
        """Aplicar en borrador, validar y volver a borrador restaura el estado inicial."""
        product, old_tax = self._create_taxed_product("Producto borrador rollback")
        bill = self._create_direct_bill(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
        )
        bill.action_apply_margin_cost_and_price()
        product.invalidate_recordset()
        self.assertAlmostEqual(product.standard_price, 5.0, places=4)
        self.assertAlmostEqual(product.list_price, 7.14, places=2)

        bill.action_post()
        bill.button_draft()
        self._assert_product_state(product, 0.0, 1.0, old_tax)

    def test_draft_apply_cancel_and_unlink_revert_product(self):
        """Cancelar o eliminar una factura en borrador revierte lo aplicado."""
        product, old_tax = self._create_taxed_product("Producto borrador cancelado")
        bill = self._create_direct_bill(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
        )
        bill.action_apply_margin_cost_and_price()
        bill.button_cancel()
        self.assertEqual(bill.state, "cancel")
        self._assert_product_state(product, 0.0, 1.0, old_tax)

        draft_bill = self._create_direct_bill(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
        )
        draft_bill.action_apply_margin_cost_and_price()
        product.invalidate_recordset()
        self.assertAlmostEqual(product.list_price, 7.14, places=2)
        draft_bill.unlink()
        self.assertFalse(draft_bill.exists())
        self._assert_product_state(product, 0.0, 1.0, old_tax)

    def test_output_button_rolls_back_if_product_changed_after_posting(self):
        """No revierte ni permite borrador si otro proceso cambió el producto."""
        product, _old_tax = self._create_taxed_product("Producto con cambio posterior")
        bill = self._create_direct_bill(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
            post=True,
        )
        product.product_tmpl_id.write({"list_price": 8.0})
        with self.assertRaises(UserError):
            bill.button_draft()
        self.assertEqual(bill.state, "posted")
        product.invalidate_recordset()
        self.assertAlmostEqual(product.list_price, 8.0, places=2)
        log = self.env["product.custom.margin.log"].sudo().search([("move_id", "=", bill.id)])
        self.assertEqual(log.state, "applied")

    def test_bill_purchase_tax_included_uses_net_cost(self):
        """Si el IVA de compra está incluido, el costo de inventario es el neto."""
        base_tax = self.company.account_purchase_tax_id
        if not base_tax:
            self.skipTest("La compañía de prueba no tiene impuesto de compra")
        tax = base_tax.copy(
            {
                "name": "IVA compra incluido prueba (Custom Margin)",
                "amount": 16.0,
                "price_include_override": "tax_included",
            }
        )
        bill = self._create_direct_bill(
            price_unit=11.6,
            discount=0.0,
            quantity=2.0,
            taxes=tax,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
        )
        line = bill.invoice_line_ids
        self.assertAlmostEqual(line.price_subtotal, 20.0, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 10.0, places=2)
        self.assertAlmostEqual(line.margin_sale_price_usd, 14.29, places=2)
        self.assertAlmostEqual(line.margin_final_price_usd, 14.29, places=2)
        bill.action_post()
        self.margin_product.invalidate_recordset()
        self.assertAlmostEqual(self.margin_product.standard_price, 10.0, places=4)
        self.assertAlmostEqual(self.margin_product.list_price, 14.29, places=2)

    def test_included_sale_tax_from_previous_version_is_converted(self):
        """Un producto con IVA incluido previo pasa a IVA excluido al aplicar."""
        product, old_tax = self._create_taxed_product("Producto con IVA incluido previo")
        included_tax = old_tax.copy(
            {
                "name": "IVA 16% incluido previo (Custom Margin)",
                "price_include_override": "tax_included",
            }
        )
        product.taxes_id = [Command.set(included_tax.ids)]
        self.assertTrue(included_tax.price_include)
        order = self._create_margin_po(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
        )
        order.action_apply_margin_cost_and_price()
        product.invalidate_recordset()
        self._assert_product_state(product, 5.0, 7.14, old_tax)
        self.assertFalse(old_tax.price_include)
        totals = old_tax.compute_all(7.14, self.company.currency_id, 1.0)
        self.assertAlmostEqual(totals["total_included"], 8.28, places=2)

    # ------------------------------------------------------------------
    # Tasa BCV y validaciones
    # ------------------------------------------------------------------
    def test_default_bcv_rate_uses_latest_stored_rate(self):
        """La tasa BCV se toma de res.currency.rate (VEF) para la compañía."""
        vef = (
            self.env["res.currency"]
            .with_context(active_test=False)
            .search([("name", "=", "VEF")], limit=1)
        )
        if not vef:
            self.skipTest("La moneda VEF no existe en esta base")
        vef.active = True
        today = fields.Date.context_today(self)
        rate_vals = {
            "name": today,
            "currency_id": vef.id,
            "company_id": self.company.root_id.id,
            "company_rate": 200.0,
        }
        if "source" in self.env["res.currency.rate"]._fields:
            rate_vals["source"] = "bcv"
        self.env["res.currency.rate"].create(rate_vals)
        data = self.env["purchase.order"]._get_bcv_rate_data(self.company, today)
        self.assertAlmostEqual(data["rate"], 200.0, places=4)
        self.assertEqual(data["date"], today)
        if "source" in self.env["res.currency.rate"]._fields:
            self.assertEqual(data["source"], "bcv")
        defaults = (
            self.env["purchase.order"]
            .with_company(self.company)
            .default_get(["margin_bcv_rate", "margin_bcv_rate_date"])
        )
        self.assertAlmostEqual(defaults["margin_bcv_rate"], 200.0, places=4)
        self.assertEqual(defaults["margin_bcv_rate_date"], today)

    def test_margin_100_or_more_is_rejected(self):
        """La ganancia debe ser menor a 100 % en cualquier línea."""
        with self.assertRaises(ValidationError):
            self._create_margin_po(margin=100.0)
        with self.assertRaises(ValidationError):
            self._create_direct_bill(binance=0.0, bcv=0.0, margin=100.0)

    def test_negative_rates_and_line_values_are_rejected(self):
        """Tasas negativas y valores negativos de línea se rechazan."""
        with self.assertRaises(ValidationError):
            self._create_margin_po(binance=-1.0)
        with self.assertRaises(ValidationError):
            self._create_margin_po(bcv=-1.0)
        order = self._create_margin_po()
        with self.assertRaises(ValidationError):
            order.order_line.write({"margin_tax_percent": -1.0})
        with self.assertRaises(ValidationError):
            order.order_line.write({"margin_final_price_usd": -5.0})

    # ------------------------------------------------------------------
    # Descuento global de compra
    # ------------------------------------------------------------------
    def test_global_discount_percentage_on_purchase_order(self):
        """El porcentaje global baja base, IVA y costo, conserva la venta y ajusta ganancia."""
        product, _sale_tax = self._create_taxed_product("Producto global porcentaje")
        order = self._create_margin_po(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
        )
        self.assertFalse(order.margin_global_discount_is_pending)
        order.write(
            {
                "margin_global_discount_type": "percent",
                "margin_global_discount_value": 10.0,
                "margin_global_discount_reason": "Volumen",
            }
        )
        self.assertTrue(order.margin_global_discount_is_pending)
        self.assertAlmostEqual(order.margin_global_discount_amount, 0.5, places=2)
        result = order.action_apply_global_discount()
        self.assertEqual(result["tag"], "display_notification")
        line = order.order_line
        self.assertAlmostEqual(line.discount, 10.0, places=2)
        self.assertAlmostEqual(line.margin_global_discount_original, 0.0, places=2)
        self.assertAlmostEqual(line.margin_global_discount_applied_percent, 10.0, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 4.5, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, 7.14, places=2)
        self.assertAlmostEqual(line.margin_gain_percent, 36.97, places=2)
        self.assertAlmostEqual(line.margin_tax_amount_usd, 1.14, places=2)
        self.assertAlmostEqual(line.margin_final_price_usd, 8.28, places=2)
        self.assertAlmostEqual(line.price_subtotal, 4.5, places=2)
        self.assertAlmostEqual(order.amount_untaxed, 4.5, places=2)
        self.assertAlmostEqual(order.amount_total, 4.5, places=2)
        self.assertEqual(order.margin_global_discount_applied_type, "percent")
        self.assertAlmostEqual(order.margin_global_discount_applied_value, 10.0, places=2)
        self.assertFalse(order.margin_global_discount_is_pending)

    def test_global_discount_combines_idempotent_and_remove(self):
        """Combina de forma multiplicativa, no acumula al reaplicar y restaura al quitar."""
        product, _sale_tax = self._create_taxed_product("Producto global combinado")
        order = self._create_margin_po(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
        )
        line = order.order_line
        line.write({"discount": 10.0})
        self.assertAlmostEqual(line.margin_sale_price_usd, 7.14, places=2)
        order.write(
            {"margin_global_discount_type": "percent", "margin_global_discount_value": 10.0}
        )
        order.action_apply_global_discount()
        self.assertAlmostEqual(line.discount, 19.0, places=2)
        self.assertAlmostEqual(line.margin_global_discount_original, 10.0, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 4.05, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, 7.14, places=2)
        self.assertAlmostEqual(line.margin_gain_percent, 43.28, places=2)

        # Reaplicar el mismo porcentaje es idempotente (no compone 27,10 %).
        order.action_apply_global_discount()
        self.assertAlmostEqual(line.discount, 19.0, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 4.05, places=4)

        # Cambiar el global recalcula desde el descuento original de línea.
        order.write({"margin_global_discount_value": 15.0})
        self.assertTrue(order.margin_global_discount_is_pending)
        order.action_apply_global_discount()
        self.assertAlmostEqual(line.discount, 23.5, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 3.825, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, 7.14, places=2)
        self.assertAlmostEqual(line.margin_gain_percent, 46.43, places=2)

        order.action_remove_global_discount()
        self.assertAlmostEqual(line.discount, 10.0, places=2)
        self.assertAlmostEqual(line.margin_global_discount_applied_percent, 0.0, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 4.5, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, 7.14, places=2)
        self.assertAlmostEqual(line.margin_gain_percent, 36.97, places=2)
        self.assertAlmostEqual(order.margin_global_discount_value, 0.0, places=2)
        self.assertFalse(order.margin_global_discount_applied_value)
        self.assertFalse(order.margin_global_discount_is_pending)

    def test_global_discount_fixed_amount_distributes_and_rounds(self):
        """El monto fijo se reparte proporcional al neto con residuo determinista."""
        order = self._create_margin_po(
            binance=100.0,
            bcv=100.0,
            margin=0.0,
            lines=[
                {
                    "product_id": self.margin_product.id,
                    "product_qty": 10.0,
                    "price_unit": 10.0,
                    "discount": 0.0,
                    "tax_ids": [Command.clear()],
                },
                {
                    "product_id": self.margin_product.id,
                    "product_qty": 10.0,
                    "price_unit": 20.0,
                    "discount": 0.0,
                    "tax_ids": [Command.clear()],
                },
            ],
        )
        order.write({"margin_global_discount_type": "amount", "margin_global_discount_value": 40.0})
        self.assertAlmostEqual(order.margin_global_discount_amount, 40.0, places=2)
        order.action_apply_global_discount()
        line_a, line_b = order.order_line
        self.assertAlmostEqual(line_a.discount, 13.33, places=2)
        self.assertIn(round(line_b.discount, 2), (13.33, 13.34))
        self.assertAlmostEqual(line_a.margin_global_discount_original, 0.0, places=2)
        self.assertAlmostEqual(line_b.margin_global_discount_original, 0.0, places=2)
        total_discount = (line_a.price_unit * line_a.product_qty * line_a.discount / 100.0) + (
            line_b.price_unit * line_b.product_qty * line_b.discount / 100.0
        )
        self.assertAlmostEqual(total_discount, 40.0, delta=0.02)
        self.assertAlmostEqual(order.amount_untaxed, 260.0, delta=0.02)
        self.assertEqual(order.margin_global_discount_applied_type, "amount")

    def test_global_discount_on_purchase_form_confirm_and_supplierinfo(self):
        """Confirmar exige aplicar el global y no guarda el descuento combinado en el proveedor."""
        product, _sale_tax = self._create_taxed_product("Producto global proveedor")
        with Form(self.env["purchase.order"]) as order_form:
            order_form.partner_id = self.vendor
            order_form.margin_binance_rate = 100.0
            order_form.margin_bcv_rate = 100.0
            with order_form.order_line.new() as line_form:
                line_form.product_id = product
                line_form.product_qty = 1.0
                line_form.price_unit = 5.0
                line_form.tax_ids.clear()
                line_form.margin_gain_percent = 30.0
                line_form.discount = 5.0
            order_form.margin_global_discount_type = "percent"
            order_form.margin_global_discount_value = 10.0
            order_form.margin_global_discount_reason = "Negociación"
            self.assertTrue(order_form.margin_global_discount_is_pending)
            order = order_form.save()
        with self.assertRaises(UserError), self.env.cr.savepoint():
            order.button_confirm()
        self.assertNotEqual(order.state, "purchase")
        order.action_apply_global_discount()
        line = order.order_line
        self.assertAlmostEqual(line.discount, 14.5, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 5.0 * 0.855, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, 7.14, places=2)
        self.assertAlmostEqual(line.margin_gain_percent, 40.13, places=2)
        order.button_confirm()
        self.assertEqual(order.state, "purchase")
        product.invalidate_recordset()
        self.assertAlmostEqual(product.standard_price, 4.275, places=4)
        self.assertAlmostEqual(product.list_price, 7.14, places=2)
        sellers = product.seller_ids.filtered(lambda seller: seller.partner_id == self.vendor)
        self.assertTrue(sellers)
        self.assertAlmostEqual(sellers[0].discount, 5.0, places=2)

    def test_global_discount_on_bill_with_purchase_tax_reduces_iva(self):
        """En factura el descuento global reduce base e IVA de compra antes de impuestos."""
        base_tax = self.company.account_purchase_tax_id
        if not base_tax:
            self.skipTest("La compañía de prueba no tiene impuesto de compra")
        tax = base_tax.copy(
            {
                "name": "IVA compra 16% prueba (descuento global)",
                "amount": 16.0,
                "amount_type": "percent",
                "type_tax_use": "purchase",
                "price_include_override": "tax_excluded",
                "company_id": self.company.id,
            }
        )
        bill = self._create_direct_bill(
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
            taxes=tax,
        )
        self.assertAlmostEqual(bill.amount_untaxed, 5.0, places=2)
        self.assertAlmostEqual(bill.amount_tax, 0.8, places=2)
        bill.write({"margin_global_discount_type": "percent", "margin_global_discount_value": 10.0})
        bill.action_apply_global_discount()
        line = bill.invoice_line_ids
        self.assertAlmostEqual(line.discount, 10.0, places=2)
        self.assertAlmostEqual(line.price_subtotal, 4.5, places=2)
        self.assertAlmostEqual(bill.amount_untaxed, 4.5, places=2)
        self.assertAlmostEqual(bill.amount_tax, 0.72, places=2)
        self.assertAlmostEqual(bill.amount_total, 5.22, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 4.5, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, 7.14, places=2)

    def test_global_discount_on_bill_post_pending_and_log_audit(self):
        """Validar exige aplicar el global y el historial registra usuario, tasas y motivo."""
        product, _sale_tax = self._create_taxed_product("Producto global factura")
        bill = self._create_direct_bill(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
        )
        bill.write(
            {
                "margin_global_discount_type": "percent",
                "margin_global_discount_value": 10.0,
                "margin_global_discount_reason": "Pronto pago comercial",
            }
        )
        with self.assertRaises(UserError), self.env.cr.savepoint():
            bill.action_post()
        self.assertEqual(bill.state, "draft")
        bill.action_apply_global_discount()
        line = bill.invoice_line_ids
        self.assertAlmostEqual(line.discount, 10.0, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 4.5, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, 7.14, places=2)
        self.assertAlmostEqual(line.margin_gain_percent, 36.97, places=2)
        bill.action_post()
        self.assertEqual(bill.state, "posted")
        product.invalidate_recordset()
        self.assertAlmostEqual(product.standard_price, 4.5, places=4)
        self.assertAlmostEqual(product.list_price, 7.14, places=2)
        log = self.env["product.custom.margin.log"].sudo().search([("move_id", "=", bill.id)])
        self.assertEqual(len(log), 1)
        self.assertEqual(log.state, "applied")
        self.assertEqual(log.applied_by_id, self.env.user)
        self.assertEqual(log.global_discount_type, "percent")
        self.assertAlmostEqual(log.global_discount_value, 10.0, places=2)
        self.assertAlmostEqual(log.global_discount_amount, 0.5, places=2)
        self.assertAlmostEqual(log.binance_rate, 100.0, places=4)
        self.assertAlmostEqual(log.bcv_rate, 100.0, places=4)
        self.assertEqual(log.reason, "Pronto pago comercial")
        bill.button_draft()
        log.invalidate_recordset()
        self.assertEqual(log.state, "reverted")
        self.assertEqual(log.reverted_by_id, self.env.user)
        product.invalidate_recordset()
        self.assertAlmostEqual(product.standard_price, 0.0, places=4)
        self.assertAlmostEqual(product.list_price, 1.0, places=2)

    def test_global_discount_bill_from_order_is_not_applied_twice(self):
        """La factura hereda el global aplicado en la orden sin duplicarlo."""
        product, _sale_tax = self._create_taxed_product("Producto global herencia")
        order = self._create_margin_po(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
        )
        order.write(
            {"margin_global_discount_type": "percent", "margin_global_discount_value": 10.0}
        )
        order.action_apply_global_discount()
        order.button_confirm()
        bill = self.env["account.move"].browse(order.action_create_invoice()["res_id"])
        bill.invoice_date = fields.Date.context_today(self)
        self.assertEqual(bill.margin_global_discount_applied_type, "percent")
        self.assertAlmostEqual(bill.margin_global_discount_applied_value, 10.0, places=2)
        self.assertFalse(bill.margin_global_discount_is_pending)
        line = bill.invoice_line_ids
        self.assertAlmostEqual(line.discount, 10.0, places=2)
        self.assertAlmostEqual(line.margin_global_discount_original, 0.0, places=2)
        self.assertAlmostEqual(line.margin_global_discount_applied_percent, 10.0, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 4.5, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, 7.14, places=2)
        self.assertAlmostEqual(line.margin_gain_percent, 36.97, places=2)
        # Reaplicar en la factura no acumula el descuento.
        bill.action_apply_global_discount()
        self.assertAlmostEqual(line.discount, 10.0, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 4.5, places=4)
        # Cambiar el global en la factura recalcula desde el descuento original.
        bill.write({"margin_global_discount_value": 15.0})
        bill.action_apply_global_discount()
        self.assertAlmostEqual(line.discount, 15.0, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 4.25, places=4)

    def test_global_discount_reapplies_after_line_discount_rewrite(self):
        """Si el descuento de línea se reescribe, el global se vuelve a combinar."""
        product, _sale_tax = self._create_taxed_product("Producto global reescrito")
        order = self._create_margin_po(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
        )
        order.write(
            {"margin_global_discount_type": "percent", "margin_global_discount_value": 10.0}
        )
        order.action_apply_global_discount()
        line = order.order_line
        self.assertAlmostEqual(line.discount, 10.0, places=2)
        line.write({"discount": 5.0})
        self.assertAlmostEqual(line.margin_global_discount_original, 5.0, places=2)
        self.assertAlmostEqual(line.discount, 14.5, places=2)
        self.assertAlmostEqual(line.margin_global_discount_applied_percent, 10.0, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 4.275, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, 7.14, places=2)

    def test_global_discount_validations_and_states(self):
        """Rechaza valores inválidos, monto mayor a la base y cambios fuera de borrador."""
        product, _sale_tax = self._create_taxed_product("Producto global validaciones")
        order = self._create_margin_po(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
        )
        with self.assertRaises(ValidationError):
            order.write(
                {"margin_global_discount_type": "percent", "margin_global_discount_value": 100.0}
            )
        with self.assertRaises(ValidationError):
            order.write({"margin_global_discount_value": -1.0})
        with self.assertRaises(UserError):
            order.action_apply_global_discount()
        order.write({"margin_global_discount_type": "amount", "margin_global_discount_value": 5.0})
        with self.assertRaises(UserError):
            order.action_apply_global_discount()
        order.write(
            {"margin_global_discount_type": "percent", "margin_global_discount_value": 10.0}
        )
        order.action_apply_global_discount()
        order.button_confirm()
        with self.assertRaises(UserError):
            order.action_apply_global_discount()
        with self.assertRaises(UserError):
            order.action_remove_global_discount()

        bill = self._create_direct_bill(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
            post=True,
        )
        bill.write({"margin_global_discount_type": "percent", "margin_global_discount_value": 10.0})
        with self.assertRaises(UserError):
            bill.action_apply_global_discount()
        with self.assertRaises(UserError):
            bill.action_remove_global_discount()

    def test_global_discount_max_percent_parameter(self):
        """El parámetro opcional limita el porcentaje global a usuarios no gerentes."""
        product, _sale_tax = self._create_taxed_product("Producto global límite")
        order = self._create_margin_po(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
        )
        self.env["ir.config_parameter"].sudo().set_param(
            "product_custom_margin.max_global_discount_percent", "20"
        )
        limited_user = (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "Comprador limitado descuento global",
                    "login": "comprador_global_test",
                    "email": "comprador_global@example.com",
                    "group_ids": [
                        Command.set(
                            [
                                self.env.ref("base.group_user").id,
                                self.env.ref("purchase.group_purchase_user").id,
                            ]
                        )
                    ],
                }
            )
        )
        order.write(
            {"margin_global_discount_type": "percent", "margin_global_discount_value": 30.0}
        )
        with self.assertRaises(UserError):
            order.with_user(limited_user).action_apply_global_discount()
        self.assertAlmostEqual(order.order_line.discount, 0.0, places=2)
        # Un gerente de compras puede superar el límite.
        order.action_apply_global_discount()
        self.assertAlmostEqual(order.order_line.discount, 30.0, places=2)

    def test_global_discount_view_fields_and_report_templates(self):
        """Los campos y botones del global están en formularios y las plantillas de PDF."""
        purchase_arch = self.env["purchase.order"].get_views([(False, "form")])["views"]["form"][
            "arch"
        ]
        purchase_root = etree.fromstring(purchase_arch.encode())
        for field_name in (
            "margin_global_discount_type",
            "margin_global_discount_value",
            "margin_global_discount_amount",
            "margin_global_discount_is_pending",
        ):
            self.assertTrue(purchase_root.xpath(f"//field[@name='{field_name}']"))
        self.assertTrue(purchase_root.xpath("//button[@name='action_apply_global_discount']"))
        self.assertTrue(purchase_root.xpath("//button[@name='action_remove_global_discount']"))
        move_arch = self.env["account.move"].get_views([(False, "form")])["views"]["form"]["arch"]
        move_root = etree.fromstring(move_arch.encode())
        for field_name in (
            "margin_global_discount_type",
            "margin_global_discount_value",
            "margin_global_discount_amount",
            "margin_global_discount_is_pending",
        ):
            self.assertTrue(move_root.xpath(f"//field[@name='{field_name}']"))
        self.assertTrue(move_root.xpath("//button[@name='action_apply_global_discount']"))
        self.assertTrue(move_root.xpath("//button[@name='action_remove_global_discount']"))
        self.env.ref("product_custom_margin.report_purchaseorder_document_custom_margin")
        self.env.ref("product_custom_margin.report_invoice_document_custom_margin")

    # ------------------------------------------------------------------
    # Segundo descuento global (40 + 4 = 42,4 %)
    # ------------------------------------------------------------------
    def test_global_discount2_percentage_40_plus_4_is_multiplicative(self):
        """40 % + 4 % equivalen a 42,4 % (no 44 %) y se pueden quitar por separado."""
        order = self._create_margin_po(
            product=self.margin_product,
            price_unit=100.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=20.0,
        )
        line = order.order_line
        self.assertAlmostEqual(line.margin_sale_price_usd, 125.0, places=2)
        self.assertFalse(order.margin_global_discount_is_pending)
        self.assertFalse(order.margin_global_discount2_is_pending)
        order.write(
            {
                "margin_global_discount_type": "percent",
                "margin_global_discount_value": 40.0,
                "margin_global_discount_reason": "Pronto pago",
            }
        )
        self.assertTrue(order.margin_global_discount_is_pending)
        order.action_apply_global_discount()
        self.assertAlmostEqual(line.discount, 40.0, places=2)
        self.assertAlmostEqual(line.margin_global_discount_applied_percent, 40.0, places=2)
        self.assertAlmostEqual(line.margin_global_discount2_applied_percent, 0.0, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 60.0, places=4)
        self.assertFalse(order.margin_global_discount_is_pending)

        order.write(
            {
                "margin_global_discount2_type": "percent",
                "margin_global_discount2_value": 4.0,
                "margin_global_discount2_reason": "Divisas",
            }
        )
        self.assertTrue(order.margin_global_discount2_is_pending)
        self.assertFalse(order.margin_global_discount_is_pending)
        self.assertAlmostEqual(order.margin_global_discount2_amount, 2.4, places=2)
        result = order.action_apply_global_discount2()
        self.assertEqual(result["tag"], "display_notification")
        self.assertAlmostEqual(line.discount, 42.4, places=2)
        self.assertNotAlmostEqual(line.discount, 44.0, places=2)
        self.assertAlmostEqual(line.margin_global_discount_original, 0.0, places=2)
        self.assertAlmostEqual(line.margin_global_discount_applied_percent, 40.0, places=2)
        self.assertAlmostEqual(line.margin_global_discount2_applied_percent, 4.0, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 57.6, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, 125.0, places=2)
        self.assertAlmostEqual(line.margin_gain_percent, 53.92, places=2)
        self.assertAlmostEqual(line.price_subtotal, 57.6, places=2)
        self.assertAlmostEqual(order.amount_untaxed, 57.6, places=2)
        self.assertAlmostEqual(order.amount_total, 57.6, places=2)
        self.assertEqual(order.margin_global_discount2_applied_type, "percent")
        self.assertAlmostEqual(order.margin_global_discount2_applied_value, 4.0, places=2)
        self.assertFalse(order.margin_global_discount2_is_pending)
        self.assertAlmostEqual(order.margin_global_discount2_amount, 2.4, places=2)

        # Reaplicar el mismo porcentaje es idempotente (no acumula).
        order.action_apply_global_discount2()
        self.assertAlmostEqual(line.discount, 42.4, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 57.6, places=4)

        # Quitar el descuento 1 conserva el descuento 2 (4 %).
        order.action_remove_global_discount()
        self.assertAlmostEqual(line.discount, 4.0, places=2)
        self.assertAlmostEqual(line.margin_global_discount_applied_percent, 0.0, places=2)
        self.assertAlmostEqual(line.margin_global_discount2_applied_percent, 4.0, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 96.0, places=4)
        self.assertFalse(order.margin_global_discount_applied_value)
        self.assertAlmostEqual(order.margin_global_discount2_applied_value, 4.0, places=2)
        self.assertFalse(order.margin_global_discount_is_pending)
        self.assertFalse(order.margin_global_discount2_is_pending)

        # Reaplicar el descuento 1 conserva el descuento 2.
        order.write(
            {"margin_global_discount_type": "percent", "margin_global_discount_value": 40.0}
        )
        order.action_apply_global_discount()
        self.assertAlmostEqual(line.discount, 42.4, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 57.6, places=4)

        # Quitar el descuento 2 conserva el descuento 1 (40 %).
        order.action_remove_global_discount2()
        self.assertAlmostEqual(line.discount, 40.0, places=2)
        self.assertAlmostEqual(line.margin_global_discount_applied_percent, 40.0, places=2)
        self.assertAlmostEqual(line.margin_global_discount2_applied_percent, 0.0, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 60.0, places=4)
        self.assertAlmostEqual(order.margin_global_discount_applied_value, 40.0, places=2)
        self.assertFalse(order.margin_global_discount2_applied_value)
        self.assertFalse(order.margin_global_discount_is_pending)
        self.assertFalse(order.margin_global_discount2_is_pending)

        # Quitar ambos restaura el descuento original de la línea.
        order.action_remove_global_discount()
        self.assertAlmostEqual(line.discount, 0.0, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 100.0, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, 125.0, places=2)
        self.assertFalse(order.margin_global_discount_applied_value)
        self.assertFalse(order.margin_global_discount2_applied_value)

    def test_global_discount2_combines_line_discount_pending_and_supplierinfo(self):
        """Línea 10 % + global 40 % + global 4 % = 48,16 %; pendiente bloquea confirmar."""
        order = self._create_margin_po(
            product=self.margin_product,
            price_unit=100.0,
            discount=10.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=20.0,
        )
        line = order.order_line
        self.assertAlmostEqual(line.margin_sale_price_usd, 112.5, places=2)
        order.write(
            {"margin_global_discount_type": "percent", "margin_global_discount_value": 40.0}
        )
        order.action_apply_global_discount()
        order.write(
            {
                "margin_global_discount2_type": "percent",
                "margin_global_discount2_value": 4.0,
                "margin_global_discount2_reason": "Pronto pago + divisas",
            }
        )
        self.assertTrue(order.margin_global_discount2_is_pending)
        self.assertFalse(order.margin_global_discount_is_pending)
        with self.assertRaises(UserError), self.env.cr.savepoint():
            order.button_confirm()
        self.assertNotEqual(order.state, "purchase")
        order.action_apply_global_discount2()
        self.assertAlmostEqual(line.discount, 48.16, places=2)
        self.assertAlmostEqual(line.margin_global_discount_original, 10.0, places=2)
        self.assertAlmostEqual(line.margin_global_discount_applied_percent, 40.0, places=2)
        self.assertAlmostEqual(line.margin_global_discount2_applied_percent, 4.0, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 51.84, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, 112.5, places=2)
        self.assertAlmostEqual(line.margin_gain_percent, 53.92, places=2)
        self.assertAlmostEqual(order.amount_untaxed, 51.84, places=2)
        order.button_confirm()
        self.assertEqual(order.state, "purchase")
        self.margin_product.invalidate_recordset()
        self.assertAlmostEqual(self.margin_product.standard_price, 51.84, places=4)
        self.assertAlmostEqual(self.margin_product.list_price, 112.5, places=2)
        sellers = self.margin_product.seller_ids.filtered(
            lambda seller: seller.partner_id == self.vendor
        )
        self.assertTrue(sellers)
        self.assertAlmostEqual(sellers[0].discount, 10.0, places=2)

    def test_global_discount2_line_discount_rewrite_reapplies_both(self):
        """Si se reescribe el descuento de línea, ambos globales se vuelven a combinar."""
        order = self._create_margin_po(
            product=self.margin_product,
            price_unit=100.0,
            discount=10.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=20.0,
        )
        line = order.order_line
        order.write(
            {"margin_global_discount_type": "percent", "margin_global_discount_value": 40.0}
        )
        order.action_apply_global_discount()
        order.write(
            {"margin_global_discount2_type": "percent", "margin_global_discount2_value": 4.0}
        )
        order.action_apply_global_discount2()
        self.assertAlmostEqual(line.discount, 48.16, places=2)
        line.write({"discount": 5.0})
        self.assertAlmostEqual(line.margin_global_discount_original, 5.0, places=2)
        self.assertAlmostEqual(line.margin_global_discount_applied_percent, 40.0, places=2)
        self.assertAlmostEqual(line.margin_global_discount2_applied_percent, 4.0, places=2)
        # 1 - (1 - 5 %) * (1 - 40 %) * (1 - 4 %) = 45,28 %.
        self.assertAlmostEqual(line.discount, 45.28, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 54.72, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, 112.5, places=2)

    def test_global_discount2_fixed_amount_distributed_sequentially(self):
        """El monto fijo del global 2 se reparte sobre la base restante después del global 1."""
        order = self._create_margin_po(
            binance=100.0,
            bcv=100.0,
            margin=0.0,
            lines=[
                {
                    "product_id": self.margin_product.id,
                    "product_qty": 10.0,
                    "price_unit": 10.0,
                    "discount": 0.0,
                    "tax_ids": [Command.clear()],
                },
                {
                    "product_id": self.margin_product.id,
                    "product_qty": 10.0,
                    "price_unit": 20.0,
                    "discount": 0.0,
                    "tax_ids": [Command.clear()],
                },
            ],
        )
        line_a, line_b = order.order_line
        order.write(
            {"margin_global_discount_type": "amount", "margin_global_discount_value": 40.0}
        )
        self.assertAlmostEqual(order.margin_global_discount_amount, 40.0, places=2)
        order.action_apply_global_discount()
        self.assertAlmostEqual(line_a.discount, 13.33, places=2)
        self.assertIn(round(line_b.discount, 2), (13.33, 13.34))
        self.assertEqual(order.margin_global_discount_applied_type, "amount")
        self.assertFalse(order.margin_global_discount_is_pending)

        order.write(
            {
                "margin_global_discount2_type": "amount",
                "margin_global_discount2_value": 12.0,
            }
        )
        self.assertTrue(order.margin_global_discount2_is_pending)
        self.assertAlmostEqual(order.margin_global_discount2_amount, 12.0, places=2)
        order.action_apply_global_discount2()
        self.assertGreater(line_a.margin_global_discount2_applied_percent, 0.0)
        self.assertGreater(line_b.margin_global_discount2_applied_percent, 0.0)
        self.assertEqual(order.margin_global_discount2_applied_type, "amount")
        self.assertAlmostEqual(order.margin_global_discount2_applied_value, 12.0, places=2)
        self.assertFalse(order.margin_global_discount2_is_pending)
        total_discount = sum(
            line.price_unit * line.product_qty * line.discount / 100.0 for line in order.order_line
        )
        self.assertAlmostEqual(total_discount, 52.0, delta=0.06)
        self.assertAlmostEqual(order.amount_untaxed, 248.0, delta=0.06)

        # Quitar el global 1 conserva el monto fijo de 12 del global 2 sobre la base liberada.
        order.action_remove_global_discount()
        self.assertAlmostEqual(line_a.margin_global_discount_applied_percent, 0.0, places=2)
        self.assertAlmostEqual(line_b.margin_global_discount_applied_percent, 0.0, places=2)
        self.assertGreater(line_a.margin_global_discount2_applied_percent, 0.0)
        self.assertGreater(line_b.margin_global_discount2_applied_percent, 0.0)
        self.assertAlmostEqual(order.margin_global_discount2_applied_value, 12.0, places=2)
        self.assertFalse(order.margin_global_discount2_is_pending)
        total_discount = sum(
            line.price_unit * line.product_qty * line.discount / 100.0 for line in order.order_line
        )
        self.assertAlmostEqual(total_discount, 12.0, delta=0.06)
        self.assertAlmostEqual(order.amount_untaxed, 288.0, delta=0.06)

        # Reaplicar el global 1 redistribuye el monto fijo del global 2 sobre la nueva base.
        order.write(
            {"margin_global_discount_type": "amount", "margin_global_discount_value": 40.0}
        )
        order.action_apply_global_discount()
        total_discount = sum(
            line.price_unit * line.product_qty * line.discount / 100.0 for line in order.order_line
        )
        self.assertAlmostEqual(total_discount, 52.0, delta=0.06)
        self.assertAlmostEqual(order.amount_untaxed, 248.0, delta=0.06)

        # Si el global 1 deja una base menor al monto fijo del global 2, se rechaza sin cambios.
        order.write(
            {"margin_global_discount_type": "percent", "margin_global_discount_value": 99.9}
        )
        with self.assertRaises(UserError):
            order.action_apply_global_discount()
        self.assertEqual(order.margin_global_discount_applied_type, "amount")
        self.assertAlmostEqual(order.margin_global_discount_applied_value, 40.0, places=2)
        self.assertAlmostEqual(order.margin_global_discount2_applied_value, 12.0, places=2)
        total_discount = sum(
            line.price_unit * line.product_qty * line.discount / 100.0 for line in order.order_line
        )
        self.assertAlmostEqual(total_discount, 52.0, delta=0.06)

    def test_global_discount2_validations_pending_states_and_limit(self):
        """Valida valores del global 2, bloqueo de pendientes y cambios fuera de borrador."""
        order = self._create_margin_po(
            product=self.margin_product,
            price_unit=100.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=20.0,
        )
        line = order.order_line
        with self.assertRaises(ValidationError):
            order.write({"margin_global_discount2_value": -1.0})
        with self.assertRaises(ValidationError):
            order.write(
                {"margin_global_discount2_type": "percent", "margin_global_discount2_value": 100.0}
            )
        with self.assertRaises(UserError):
            order.action_apply_global_discount2()
        order.write(
            {"margin_global_discount2_type": "amount", "margin_global_discount2_value": 100.0}
        )
        with self.assertRaises(UserError):
            order.action_apply_global_discount2()
        order.write(
            {"margin_global_discount2_type": "percent", "margin_global_discount2_value": 4.0}
        )
        order.action_apply_global_discount2()
        self.assertAlmostEqual(line.discount, 4.0, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 96.0, places=4)

        # Cambiar el global 2 lo deja pendiente y bloquea la confirmación.
        order.write({"margin_global_discount2_value": 5.0})
        self.assertTrue(order.margin_global_discount2_is_pending)
        with self.assertRaises(UserError), self.env.cr.savepoint():
            order.button_confirm()
        self.assertNotEqual(order.state, "purchase")

        # Un global 1 pendiente también bloquea aunque el global 2 esté aplicado.
        order.write(
            {"margin_global_discount_type": "percent", "margin_global_discount_value": 40.0}
        )
        self.assertTrue(order.margin_global_discount_is_pending)
        with self.assertRaises(UserError), self.env.cr.savepoint():
            order.button_confirm()
        order.action_apply_global_discount()
        self.assertFalse(order.margin_global_discount_is_pending)
        self.assertTrue(order.margin_global_discount2_is_pending)
        with self.assertRaises(UserError), self.env.cr.savepoint():
            order.button_confirm()
        order.action_apply_global_discount2()
        self.assertAlmostEqual(line.discount, 43.0, places=2)
        self.assertFalse(order.margin_global_discount2_is_pending)
        order.button_confirm()
        self.assertEqual(order.state, "purchase")
        with self.assertRaises(UserError):
            order.action_apply_global_discount2()
        with self.assertRaises(UserError):
            order.action_remove_global_discount2()

        bill = self._create_direct_bill(
            product=self.margin_product,
            price_unit=100.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=20.0,
            post=True,
        )
        bill.write(
            {"margin_global_discount2_type": "percent", "margin_global_discount2_value": 4.0}
        )
        with self.assertRaises(UserError):
            bill.action_apply_global_discount2()
        with self.assertRaises(UserError):
            bill.action_remove_global_discount2()

        # El límite opcional de porcentaje también aplica al global 2.
        self.env["ir.config_parameter"].sudo().set_param(
            "product_custom_margin.max_global_discount_percent", "20"
        )
        limited_user = (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "Comprador limitado descuento global 2",
                    "login": "comprador_global2_test",
                    "email": "comprador_global2@example.com",
                    "group_ids": [
                        Command.set(
                            [
                                self.env.ref("base.group_user").id,
                                self.env.ref("purchase.group_purchase_user").id,
                            ]
                        )
                    ],
                }
            )
        )
        order2 = self._create_margin_po(
            product=self.margin_product,
            price_unit=100.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=20.0,
        )
        order2.write(
            {"margin_global_discount2_type": "percent", "margin_global_discount2_value": 30.0}
        )
        with self.assertRaises(UserError):
            order2.with_user(limited_user).action_apply_global_discount2()
        self.assertAlmostEqual(order2.order_line.discount, 0.0, places=2)
        order2.action_apply_global_discount2()
        self.assertAlmostEqual(order2.order_line.discount, 30.0, places=2)

    def test_global_discount2_bill_post_log_audit_and_revert(self):
        """En factura directa reduce base e IVA, registra ambos globales y revierte al borrador."""
        product, _sale_tax = self._create_taxed_product("Producto global 2 factura")
        tax = self._create_purchase_tax(16.0, "IVA compra 16% prueba (global 2)")
        bill = self._create_direct_bill(
            product=product,
            price_unit=100.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=20.0,
            taxes=tax,
        )
        self.assertAlmostEqual(bill.amount_untaxed, 100.0, places=2)
        self.assertAlmostEqual(bill.amount_tax, 16.0, places=2)
        bill.write(
            {
                "margin_global_discount_type": "percent",
                "margin_global_discount_value": 40.0,
                "margin_global_discount_reason": "Pronto pago comercial",
                "margin_global_discount2_type": "percent",
                "margin_global_discount2_value": 4.0,
                "margin_global_discount2_reason": "Descuento en divisas",
            }
        )
        with self.assertRaises(UserError), self.env.cr.savepoint():
            bill.action_post()
        self.assertEqual(bill.state, "draft")
        bill.action_apply_global_discount()
        with self.assertRaises(UserError), self.env.cr.savepoint():
            bill.action_post()
        self.assertEqual(bill.state, "draft")
        bill.action_apply_global_discount2()
        line = bill.invoice_line_ids
        self.assertAlmostEqual(line.discount, 42.4, places=2)
        self.assertAlmostEqual(line.margin_global_discount_applied_percent, 40.0, places=2)
        self.assertAlmostEqual(line.margin_global_discount2_applied_percent, 4.0, places=2)
        self.assertAlmostEqual(line.price_subtotal, 57.6, places=2)
        self.assertAlmostEqual(bill.amount_untaxed, 57.6, places=2)
        self.assertAlmostEqual(bill.amount_tax, 9.22, places=2)
        self.assertAlmostEqual(bill.amount_total, 66.82, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 57.6, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, 125.0, places=2)
        self.assertAlmostEqual(line.margin_gain_percent, 53.92, places=2)
        bill.action_post()
        self.assertEqual(bill.state, "posted")
        product.invalidate_recordset()
        self.assertAlmostEqual(product.standard_price, 57.6, places=4)
        self.assertAlmostEqual(product.list_price, 125.0, places=2)
        log = self.env["product.custom.margin.log"].sudo().search([("move_id", "=", bill.id)])
        self.assertEqual(len(log), 1)
        self.assertEqual(log.state, "applied")
        self.assertEqual(log.global_discount_type, "percent")
        self.assertAlmostEqual(log.global_discount_value, 40.0, places=2)
        self.assertAlmostEqual(log.global_discount_amount, 40.0, places=2)
        self.assertEqual(log.global_discount2_type, "percent")
        self.assertAlmostEqual(log.global_discount2_value, 4.0, places=2)
        self.assertAlmostEqual(log.global_discount2_amount, 2.4, places=2)
        self.assertEqual(log.global_discount2_reason, "Descuento en divisas")
        self.assertEqual(log.reason, "Pronto pago comercial")
        bill.button_draft()
        log.invalidate_recordset()
        self.assertEqual(log.state, "reverted")
        product.invalidate_recordset()
        self.assertAlmostEqual(product.standard_price, 0.0, places=4)
        self.assertAlmostEqual(product.list_price, 1.0, places=2)
        self.assertAlmostEqual(line.discount, 42.4, places=2)
        # En borrador se puede quitar el global 2 conservando el global 1.
        bill.action_remove_global_discount2()
        line.invalidate_recordset()
        self.assertAlmostEqual(line.discount, 40.0, places=2)
        self.assertAlmostEqual(line.margin_global_discount_applied_percent, 40.0, places=2)
        self.assertAlmostEqual(line.margin_global_discount2_applied_percent, 0.0, places=2)
        self.assertAlmostEqual(bill.margin_global_discount_applied_value, 40.0, places=2)
        self.assertFalse(bill.margin_global_discount2_applied_value)

    def test_global_discount2_bill_from_order_is_not_applied_twice(self):
        """La factura hereda ambos globales de la OC sin duplicarlos y permite quitarlos."""
        order = self._create_margin_po(
            product=self.margin_product,
            price_unit=100.0,
            discount=10.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=20.0,
        )
        order.write(
            {
                "margin_global_discount_type": "percent",
                "margin_global_discount_value": 40.0,
                "margin_global_discount_reason": "Pronto pago",
                "margin_global_discount2_type": "percent",
                "margin_global_discount2_value": 4.0,
                "margin_global_discount2_reason": "Divisas",
            }
        )
        order.action_apply_global_discount()
        order.action_apply_global_discount2()
        self.assertAlmostEqual(order.order_line.discount, 48.16, places=2)
        order.button_confirm()
        bill = self.env["account.move"].browse(order.action_create_invoice()["res_id"])
        bill.invoice_date = fields.Date.context_today(self)
        self.assertEqual(bill.margin_global_discount_applied_type, "percent")
        self.assertAlmostEqual(bill.margin_global_discount_applied_value, 40.0, places=2)
        self.assertEqual(bill.margin_global_discount2_applied_type, "percent")
        self.assertAlmostEqual(bill.margin_global_discount2_applied_value, 4.0, places=2)
        self.assertEqual(bill.margin_global_discount_reason, "Pronto pago")
        self.assertEqual(bill.margin_global_discount2_reason, "Divisas")
        self.assertFalse(bill.margin_global_discount_is_pending)
        self.assertFalse(bill.margin_global_discount2_is_pending)
        self.assertAlmostEqual(bill.margin_global_discount2_amount, 2.16, places=2)
        line = bill.invoice_line_ids
        self.assertAlmostEqual(line.discount, 48.16, places=2)
        self.assertAlmostEqual(line.margin_global_discount_original, 10.0, places=2)
        self.assertAlmostEqual(line.margin_global_discount_applied_percent, 40.0, places=2)
        self.assertAlmostEqual(line.margin_global_discount2_applied_percent, 4.0, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 51.84, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, 112.5, places=2)

        # Reaplicar en la factura no acumula el descuento.
        bill.action_apply_global_discount2()
        self.assertAlmostEqual(line.discount, 48.16, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 51.84, places=4)

        # Cambiar el global 2 en la factura recalcula desde el descuento original.
        bill.write({"margin_global_discount2_value": 5.0})
        self.assertTrue(bill.margin_global_discount2_is_pending)
        bill.action_apply_global_discount2()
        self.assertAlmostEqual(line.discount, 48.7, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 51.3, places=4)

        # Quitar el global 2 conserva el global 1 heredado (10 % + 40 % = 46 %).
        bill.action_remove_global_discount2()
        self.assertAlmostEqual(line.discount, 46.0, places=2)
        self.assertAlmostEqual(line.margin_global_discount_applied_percent, 40.0, places=2)
        self.assertAlmostEqual(line.margin_global_discount2_applied_percent, 0.0, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 54.0, places=4)
        self.assertAlmostEqual(bill.margin_global_discount_applied_value, 40.0, places=2)
        self.assertFalse(bill.margin_global_discount2_applied_value)

    def test_global_discount2_view_fields_and_report_templates(self):
        """El bloque global 2 aparece debajo del global 1 y en las plantillas de PDF."""
        purchase_arch = self.env["purchase.order"].get_views([(False, "form")])["views"]["form"][
            "arch"
        ]
        purchase_root = etree.fromstring(purchase_arch.encode())
        for field_name in (
            "margin_global_discount2_type",
            "margin_global_discount2_value",
            "margin_global_discount2_amount",
            "margin_global_discount2_is_pending",
            "margin_global_discount2_reason",
        ):
            self.assertTrue(purchase_root.xpath(f"//field[@name='{field_name}']"))
        self.assertTrue(purchase_root.xpath("//group[@name='custom_margin_global_discount']"))
        self.assertTrue(purchase_root.xpath("//group[@name='custom_margin_global_discount2']"))
        self.assertTrue(purchase_root.xpath("//button[@name='action_apply_global_discount2']"))
        self.assertTrue(purchase_root.xpath("//button[@name='action_remove_global_discount2']"))
        move_arch = self.env["account.move"].get_views([(False, "form")])["views"]["form"]["arch"]
        move_root = etree.fromstring(move_arch.encode())
        for field_name in (
            "margin_global_discount2_type",
            "margin_global_discount2_value",
            "margin_global_discount2_amount",
            "margin_global_discount2_is_pending",
            "margin_global_discount2_reason",
        ):
            self.assertTrue(move_root.xpath(f"//field[@name='{field_name}']"))
        self.assertTrue(move_root.xpath("//group[@name='custom_margin_global_discount']"))
        self.assertTrue(move_root.xpath("//group[@name='custom_margin_global_discount2']"))
        self.assertTrue(move_root.xpath("//button[@name='action_apply_global_discount2']"))
        self.assertTrue(move_root.xpath("//button[@name='action_remove_global_discount2']"))
        po_template = self.env.ref(
            "product_custom_margin.report_purchaseorder_document_custom_margin"
        )
        self.assertIn("Descuento global 2", po_template.arch)
        self.assertIn("margin_global_discount2_applied_value", po_template.arch)
        bill_template = self.env.ref(
            "product_custom_margin.report_invoice_document_custom_margin"
        )
        self.assertIn("Descuento global 2", bill_template.arch)
        self.assertIn("margin_global_discount2_applied_value", bill_template.arch)

    def test_global_discount2_restores_typed_cost_and_sale_price_on_bill(self):
        """En factura, aplicar/quitar 40+4 restaura costo y precio escritos, no una fórmula."""
        product, _sale_tax = self._create_taxed_product("Producto factura costo escrito")
        bill = self._create_direct_bill(
            product=product,
            price_unit=100.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=25.0,
        )
        line = bill.invoice_line_ids
        line.write({"margin_unit_cost_usd": 80.0})
        line.write({"margin_sale_price_usd": 150.0})
        self.assertAlmostEqual(line.price_unit, 100.0, places=4)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 80.0, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, 150.0, places=2)
        original_cost = line.margin_unit_cost_usd
        original_sale = line.margin_sale_price_usd
        original_gain = line.margin_gain_percent
        self.assertAlmostEqual(original_gain, 46.67, places=2)

        bill.write(
            {
                "margin_global_discount_type": "percent",
                "margin_global_discount_value": 40.0,
                "margin_global_discount2_type": "percent",
                "margin_global_discount2_value": 4.0,
            }
        )
        bill.action_apply_global_discount()
        bill.action_apply_global_discount2()
        self.assertAlmostEqual(line.discount, 42.4, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 46.08, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, original_sale, places=4)
        self.assertAlmostEqual(bill.amount_untaxed, 57.6, places=2)
        self.assertTrue(line.margin_global_discount_base_saved)
        self.assertAlmostEqual(line.margin_global_discount_base_cost_usd, 80.0, places=4)
        self.assertAlmostEqual(line.margin_global_discount_base_sale_price_usd, 150.0, places=2)

        # Quitar el global 1 dejando el global 2 y luego quitar el global 2.
        bill.action_remove_global_discount()
        self.assertAlmostEqual(line.discount, 4.0, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 80.0 * 0.96, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, original_sale, places=4)
        bill.action_remove_global_discount2()
        self.assertAlmostEqual(line.discount, 0.0, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, original_cost, places=6)
        self.assertAlmostEqual(line.margin_sale_price_usd, original_sale, places=6)
        self.assertAlmostEqual(line.margin_gain_percent, original_gain, places=2)
        self.assertAlmostEqual(bill.amount_untaxed, 100.0, places=2)
        self.assertFalse(line.margin_global_discount_base_saved)

        # Reaplicar y quitar en el orden inverso también restaura exactamente lo escrito.
        bill.write(
            {
                "margin_global_discount_type": "percent",
                "margin_global_discount_value": 40.0,
                "margin_global_discount2_type": "percent",
                "margin_global_discount2_value": 4.0,
            }
        )
        bill.action_apply_global_discount2()
        bill.action_apply_global_discount()
        self.assertAlmostEqual(line.margin_unit_cost_usd, 46.08, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, original_sale, places=4)
        bill.action_remove_global_discount2()
        self.assertAlmostEqual(line.margin_unit_cost_usd, 80.0 * 0.6, places=4)
        bill.action_remove_global_discount()
        self.assertAlmostEqual(line.margin_unit_cost_usd, original_cost, places=6)
        self.assertAlmostEqual(line.margin_sale_price_usd, original_sale, places=6)
        self.assertAlmostEqual(line.margin_gain_percent, original_gain, places=2)

    def test_global_discount2_typed_cost_and_sale_price_on_po_and_inherited_bill(self):
        """En OC con costo escrito distinto del price_unit y su factura se restaura lo escrito."""
        product, _sale_tax = self._create_taxed_product("Producto OC costo escrito")
        order = self._create_margin_po(
            product=product,
            price_unit=100.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=25.0,
        )
        line = order.order_line
        # Costo escrito en el formulario distinto del price_unit de la orden.
        line.write({"margin_unit_cost_usd": 80.0, "price_unit": 100.0})
        line.write({"margin_sale_price_usd": 150.0})
        original_gain = line.margin_gain_percent
        self.assertAlmostEqual(line.price_unit, 100.0, places=4)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 80.0, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, 150.0, places=2)
        self.assertAlmostEqual(original_gain, 46.67, places=2)

        order.write(
            {
                "margin_global_discount_type": "percent",
                "margin_global_discount_value": 40.0,
                "margin_global_discount2_type": "percent",
                "margin_global_discount2_value": 4.0,
            }
        )
        order.action_apply_global_discount()
        self.assertAlmostEqual(line.margin_unit_cost_usd, 80.0 * 0.6, places=4)
        order.action_apply_global_discount2()
        self.assertAlmostEqual(line.discount, 42.4, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 46.08, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, 150.0, places=2)
        self.assertAlmostEqual(order.amount_untaxed, 57.6, places=2)
        self.assertTrue(line.margin_global_discount_base_saved)
        self.assertAlmostEqual(line.margin_global_discount_base_cost_usd, 80.0, places=4)
        self.assertAlmostEqual(line.margin_global_discount_base_sale_price_usd, 150.0, places=2)

        # Quitar ambos en la OC en borrador restaura exactamente el costo y precio escritos.
        order.action_remove_global_discount2()
        self.assertAlmostEqual(line.discount, 40.0, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 80.0 * 0.6, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, 150.0, places=2)
        order.action_remove_global_discount()
        self.assertAlmostEqual(line.discount, 0.0, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 80.0, places=6)
        self.assertAlmostEqual(line.margin_sale_price_usd, 150.0, places=6)
        self.assertAlmostEqual(line.margin_gain_percent, original_gain, places=2)
        self.assertFalse(line.margin_global_discount_base_saved)

        # Reaplicar 40+4 en la OC y confirmar para heredar la base en la factura.
        order.write(
            {
                "margin_global_discount_type": "percent",
                "margin_global_discount_value": 40.0,
                "margin_global_discount2_type": "percent",
                "margin_global_discount2_value": 4.0,
            }
        )
        order.action_apply_global_discount()
        order.action_apply_global_discount2()
        self.assertAlmostEqual(line.discount, 42.4, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 46.08, places=4)
        self.assertAlmostEqual(line.margin_sale_price_usd, 150.0, places=2)
        order.button_confirm()
        bill = self.env["account.move"].browse(order.action_create_invoice()["res_id"])
        bill.invoice_date = fields.Date.context_today(self)
        bill_line = bill.invoice_line_ids
        self.assertTrue(bill_line.margin_global_discount_base_saved)
        self.assertAlmostEqual(bill_line.margin_global_discount_base_cost_usd, 80.0, places=4)
        self.assertAlmostEqual(bill_line.margin_global_discount_base_sale_price_usd, 150.0, places=2)
        self.assertAlmostEqual(bill_line.discount, 42.4, places=2)
        bill.action_remove_global_discount2()
        self.assertAlmostEqual(bill_line.discount, 40.0, places=2)
        self.assertAlmostEqual(bill_line.margin_unit_cost_usd, 80.0 * 0.6, places=4)
        self.assertAlmostEqual(bill_line.margin_sale_price_usd, 150.0, places=2)
        bill.action_remove_global_discount()
        self.assertAlmostEqual(bill_line.discount, 0.0, places=2)
        self.assertAlmostEqual(bill_line.margin_unit_cost_usd, 80.0, places=4)
        self.assertAlmostEqual(bill_line.margin_sale_price_usd, 150.0, places=2)
        self.assertAlmostEqual(bill_line.margin_gain_percent, original_gain, places=2)
