from odoo import Command, fields
from odoo.addons.purchase_stock.tests.common import PurchaseTestCommon
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, tagged


@tagged("post_install", "-at_install")
class TestPurchaseCustomMargin(PurchaseTestCommon):
    """Pruebas del cálculo de venta desde compras y facturas de proveedor."""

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
        return self.env["purchase.order"].create(
            {
                "partner_id": self.vendor.id,
                "currency_id": self.company.currency_id.id,
                "margin_binance_rate": binance,
                "margin_bcv_rate": bcv,
                "margin_percent": margin,
                "order_line": [Command.create(line) for line in lines],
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
            "margin_percent": margin,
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
                            }
                        )
                    ],
                }
            )
        )
        if post:
            bill.action_post()
        return bill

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
                "name": "IVA venta 16% prueba (Custom Margin)",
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

    # ------------------------------------------------------------------
    # Cálculo en la orden de compra
    # ------------------------------------------------------------------
    def test_final_price_includes_tax_5_usd_30_percent(self):
        """Costo 5 USD y 30 % de ganancia dan un precio final de 7,14 con IVA."""
        product, old_tax = self._create_taxed_product()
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
        self.assertAlmostEqual(line.margin_sale_price_usd, 7.1428571429, places=6)
        self.assertAlmostEqual(line.margin_sale_price_bs, 714.2857142857, places=4)
        order.action_apply_margin_cost_and_price()

        product.invalidate_recordset()
        self.assertAlmostEqual(product.standard_price, 5.0, places=4)
        self.assertAlmostEqual(product.list_price, 7.14, places=2)
        self.assertAlmostEqual(product.margin_percent, (7.14 - 5.0) / 7.14 * 100.0, places=2)

        sale_taxes = product.taxes_id.filtered(
            lambda tax: tax.company_id == self.company and tax.type_tax_use == "sale"
        )
        self.assertEqual(len(sale_taxes), 1)
        self.assertNotEqual(sale_taxes, old_tax)
        self.assertNotIn(old_tax, product.taxes_id)
        self.assertTrue(sale_taxes.price_include)
        self.assertEqual(sale_taxes.price_include_override, "tax_included")
        self.assertAlmostEqual(sale_taxes.amount, 16.0, places=2)

        # El POS cobra 7,14 USD por unidad: el IVA ya está incluido.
        tax_result = sale_taxes.compute_all(7.14, self.company.currency_id, 1.0)
        self.assertAlmostEqual(tax_result["total_included"], 7.14, places=2)
        self.assertAlmostEqual(tax_result["total_excluded"], 7.14 / 1.16, places=2)

        # Reaplicar reutiliza el mismo impuesto incluido (no crea duplicados).
        order.action_apply_margin_cost_and_price()
        product.invalidate_recordset()
        sale_taxes_again = product.taxes_id.filtered(
            lambda tax: tax.company_id == self.company and tax.type_tax_use == "sale"
        )
        self.assertEqual(sale_taxes_again, sale_taxes)
        duplicated = self.env["account.tax"].search_count(
            [
                ("company_id", "=", self.company.id),
                ("type_tax_use", "=", "sale"),
                ("amount", "=", 16.0),
                ("price_include_override", "=", "tax_included"),
            ]
        )
        self.assertEqual(duplicated, 1)

    def test_bill_final_price_includes_tax(self):
        """Validar la factura deja el precio final con IVA incluido listo para POS."""
        product, old_tax = self._create_taxed_product("Producto factura con IVA")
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
        self.assertEqual(bill.state, "posted")
        product.invalidate_recordset()
        self.assertAlmostEqual(product.standard_price, 5.0, places=4)
        self.assertAlmostEqual(product.list_price, 7.14, places=2)
        self.assertNotIn(old_tax, product.taxes_id)
        self.assertTrue(
            product.taxes_id.filtered(
                lambda tax: tax.company_id == self.company and tax.price_include
            )
        )

    def test_final_price_rejects_multiple_sale_taxes(self):
        """No aplica el precio si el producto tiene varios impuestos de venta."""
        product, old_tax = self._create_taxed_product("Producto con dos impuestos")
        second_tax = old_tax.copy(
            {
                "name": "IVA venta 8% prueba (Custom Margin)",
                "amount": 8.0,
                "price_include_override": "tax_excluded",
            }
        )
        product.taxes_id = [Command.link(second_tax.id)]
        order = self._create_margin_po(
            product=product,
            price_unit=5.0,
            discount=0.0,
            quantity=1.0,
            binance=100.0,
            bcv=100.0,
            margin=30.0,
        )
        with self.assertRaises(UserError):
            order.action_apply_margin_cost_and_price()
        product.invalidate_recordset()
        self.assertAlmostEqual(product.standard_price, 0.0, places=4)
        self.assertAlmostEqual(product.list_price, 1.0, places=2)
        self.assertIn(old_tax, product.taxes_id)

    def test_purchase_line_preview_formula(self):
        """Costo neto con descuento y precio con Binance/BCV y margen financiero."""
        order = self._create_margin_po()
        line = order.order_line
        self.assertAlmostEqual(line.margin_unit_cost_usd, 1.849402, places=5)
        self.assertAlmostEqual(line.margin_sale_price_usd, 3.9630042857, places=5)
        self.assertAlmostEqual(line.margin_sale_price_bs, 792.6008571429, places=4)

    def test_purchase_form_preview_updates_with_rates(self):
        """El formulario muestra y recalcula la vista previa al cambiar tasas."""
        with Form(self.env["purchase.order"]) as order_form:
            order_form.partner_id = self.vendor
            order_form.margin_binance_rate = 300.0
            order_form.margin_bcv_rate = 200.0
            order_form.margin_percent = 30.0
            with order_form.order_line.new() as line_form:
                line_form.product_id = self.margin_product
                line_form.product_qty = 12.0
                line_form.price_unit = 1.9066
                line_form.discount = 3.0
                line_form.tax_ids.clear()
                self.assertAlmostEqual(line_form.margin_sale_price_usd, 3.963004, places=4)
            order_form.margin_binance_rate = 600.0
            with order_form.order_line.edit(0) as line_form:
                self.assertAlmostEqual(line_form.margin_sale_price_usd, 7.926008, places=4)
            order = order_form.save()
        self.assertAlmostEqual(order.order_line.margin_sale_price_usd, 7.926008, places=4)

    def test_purchase_apply_button_updates_product(self):
        """El botón aplica costo a Inventario y precio de venta al Producto."""
        order = self._create_margin_po()
        result = order.action_apply_margin_cost_and_price()
        self.assertEqual(result["tag"], "display_notification")
        self.assertEqual(result["params"]["type"], "success")
        product = self.margin_product
        product.invalidate_recordset()
        self.assertAlmostEqual(product.standard_price, 1.849402, places=5)
        self.assertAlmostEqual(product.list_price, 3.96, places=2)
        expected_margin = (3.96 - 1.849402) / 3.96 * 100.0
        self.assertAlmostEqual(product.margin_percent, expected_margin, places=2)

        # Reaplicar es idempotente.
        order.action_apply_margin_cost_and_price()
        product.invalidate_recordset()
        self.assertAlmostEqual(product.standard_price, 1.849402, places=5)
        self.assertAlmostEqual(product.list_price, 3.96, places=2)

    def test_purchase_confirm_auto_applies(self):
        """Al confirmar la orden se actualizan costo y precio automáticamente."""
        order = self._create_margin_po()
        order.button_confirm()
        self.assertEqual(order.state, "purchase")
        self.margin_product.invalidate_recordset()
        self.assertAlmostEqual(self.margin_product.standard_price, 1.849402, places=5)
        self.assertAlmostEqual(self.margin_product.list_price, 3.96, places=2)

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
        self.assertAlmostEqual(line.margin_sale_price_usd, 1.0, places=6)
        order.action_apply_margin_cost_and_price()
        self.margin_product.invalidate_recordset()
        self.assertAlmostEqual(self.margin_product.standard_price, 1.0, places=4)
        self.assertAlmostEqual(self.margin_product.list_price, 1.0, places=2)

    def test_purchase_duplicate_product_uses_weighted_average(self):
        """Dos líneas del mismo producto usan el costo promedio ponderado."""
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
        self.assertAlmostEqual(line.margin_sale_price_usd, 16.0, places=4)
        self.assertAlmostEqual(line.margin_sale_price_bs, 12000.0, places=2)
        bill.action_post()
        self.assertEqual(bill.state, "posted")
        self.margin_product.invalidate_recordset()
        self.assertAlmostEqual(self.margin_product.standard_price, 10.0, places=4)
        self.assertAlmostEqual(self.margin_product.list_price, 16.0, places=2)
        self.assertAlmostEqual(self.margin_product.margin_percent, 37.5, places=2)

    def test_bill_form_preview_and_edit_cost(self):
        """En el formulario de factura se previsualiza y se edita el costo."""
        with Form(
            self.env["account.move"].with_context(default_move_type="in_invoice")
        ) as bill_form:
            bill_form.partner_id = self.vendor
            bill_form.invoice_date = fields.Date.context_today(self)
            bill_form.margin_binance_rate = 900.0
            bill_form.margin_bcv_rate = 750.0
            bill_form.margin_percent = 25.0
            with bill_form.invoice_line_ids.new() as line_form:
                line_form.product_id = self.margin_product
                line_form.quantity = 2.0
                line_form.price_unit = 10.0
                line_form.tax_ids.clear()
                self.assertAlmostEqual(line_form.margin_unit_cost_usd, 10.0, places=4)
                self.assertAlmostEqual(line_form.margin_sale_price_usd, 16.0, places=4)
                line_form.margin_unit_cost_usd = 12.0
                self.assertAlmostEqual(line_form.margin_sale_price_usd, 19.2, places=4)
            bill = bill_form.save()
        self.assertAlmostEqual(bill.invoice_line_ids.margin_unit_cost_usd, 12.0, places=4)
        bill.action_post()
        self.margin_product.invalidate_recordset()
        self.assertAlmostEqual(self.margin_product.standard_price, 12.0, places=4)
        self.assertAlmostEqual(self.margin_product.list_price, 19.2, places=2)

    def test_bill_tax_included_uses_net_cost(self):
        """Si el IVA de compra está incluido, el costo de inventario es el neto."""
        base_tax = self.company.account_purchase_tax_id
        if not base_tax:
            self.skipTest("La compañía de prueba no tiene impuesto de compra")
        tax = base_tax.copy(
            {
                "name": "IVA compra incluido (prueba)",
                "amount": 16.0,
                "price_include_override": "tax_included",
            }
        )
        bill = self._create_direct_bill(
            price_unit=11.6,
            quantity=2.0,
            taxes=tax,
            binance=900.0,
            bcv=750.0,
            margin=25.0,
        )
        line = bill.invoice_line_ids
        self.assertAlmostEqual(line.price_subtotal, 20.0, places=2)
        self.assertAlmostEqual(line.margin_unit_cost_usd, 10.0, places=2)
        bill.action_post()
        self.margin_product.invalidate_recordset()
        self.assertAlmostEqual(self.margin_product.standard_price, 10.0, places=4)
        self.assertAlmostEqual(self.margin_product.list_price, 16.0, places=2)

    def test_bill_manual_cost_override(self):
        """El costo editable de la línea de factura manda sobre el precio facturado."""
        bill = self._create_direct_bill()
        bill.invoice_line_ids.write({"margin_unit_cost_usd": 12.0})
        self.assertAlmostEqual(bill.invoice_line_ids.margin_sale_price_usd, 19.2, places=4)
        bill.action_post()
        self.margin_product.invalidate_recordset()
        self.assertAlmostEqual(self.margin_product.standard_price, 12.0, places=4)
        self.assertAlmostEqual(self.margin_product.list_price, 19.2, places=2)

    def test_bill_draft_button_applies_without_posting(self):
        """El botón de la factura en borrador aplica sin validar la factura."""
        bill = self._create_direct_bill()
        result = bill.action_apply_margin_cost_and_price()
        self.assertEqual(result["params"]["type"], "success")
        self.assertEqual(bill.state, "draft")
        self.margin_product.invalidate_recordset()
        self.assertAlmostEqual(self.margin_product.standard_price, 10.0, places=4)
        self.assertAlmostEqual(self.margin_product.list_price, 16.0, places=2)

    def test_bill_from_purchase_inherits_rates_and_recalculates(self):
        """La factura creada desde la OC hereda tasas y aplica el costo real."""
        order = self._create_margin_po()
        order.button_confirm()
        self.margin_product.invalidate_recordset()
        self.assertAlmostEqual(self.margin_product.list_price, 3.96, places=2)

        bill = self.env["account.move"].browse(order.action_create_invoice()["res_id"])
        bill.invoice_date = fields.Date.context_today(self)
        self.assertAlmostEqual(bill.margin_binance_rate, 300.0, places=4)
        self.assertAlmostEqual(bill.margin_bcv_rate, 200.0, places=4)
        self.assertAlmostEqual(bill.margin_percent, 30.0, places=2)
        bill_line = bill.invoice_line_ids
        self.assertAlmostEqual(bill_line.margin_unit_cost_usd, 1.849402, places=5)
        self.assertAlmostEqual(bill_line.margin_sale_price_usd, 3.9630042857, places=4)

        # El costo real de la factura cambia: 2.00 USD sin descuento.
        bill_line.write({"price_unit": 2.0, "discount": 0.0})
        bill.action_post()
        self.margin_product.invalidate_recordset()
        self.assertAlmostEqual(self.margin_product.standard_price, 2.0, places=4)
        self.assertAlmostEqual(self.margin_product.list_price, 4.29, places=2)

    def test_bill_uses_rate_snapshot_edited_before_post(self):
        """Una tasa cambiada en el borrador se usa al validar la factura."""
        bill = self._create_direct_bill(binance=900.0, bcv=750.0, margin=25.0)
        bill.write({"margin_binance_rate": 960.0, "margin_bcv_rate": 800.0})
        self.assertAlmostEqual(bill.invoice_line_ids.margin_sale_price_usd, 16.0, places=4)
        bill.action_post()
        self.margin_product.invalidate_recordset()
        self.assertAlmostEqual(self.margin_product.standard_price, 10.0, places=4)
        self.assertAlmostEqual(self.margin_product.list_price, 16.0, places=2)

    def test_bill_without_rates_posts_without_touching_product(self):
        """Una factura de proveedor normal sin tasas se valida sin cambios."""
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
    # Reversión controlada al pasar a borrador / cancelar
    # ------------------------------------------------------------------
    def _assert_product_state(self, product, cost, list_price, company_tax):
        product.invalidate_recordset()
        self.assertAlmostEqual(product.standard_price, cost, places=4)
        self.assertAlmostEqual(product.list_price, list_price, places=2)
        company_taxes = product.taxes_id.filtered(
            lambda tax: tax.type_tax_use == "sale" and tax.company_id == self.company
        )
        self.assertEqual(company_taxes, company_tax)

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
        product.invalidate_recordset()
        applied_tax = product.taxes_id.filtered(
            lambda tax: tax.type_tax_use == "sale" and tax.company_id == self.company
        )
        self.assertNotEqual(applied_tax, old_tax)
        self.assertTrue(applied_tax.price_include)
        self._assert_product_state(product, 5.0, 7.14, applied_tax)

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
        product.invalidate_recordset()
        self.assertEqual(bill.state, "posted")
        self._assert_product_state(product, 5.0, 7.14, applied_tax)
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
        """La ganancia financiera debe ser menor a 100 %."""
        with self.assertRaises(ValidationError):
            self._create_margin_po(margin=100.0)
        with self.assertRaises(ValidationError):
            self._create_direct_bill(binance=0.0, bcv=0.0, margin=100.0)

    def test_negative_rates_are_rejected(self):
        """Las tasas Binance y BCV no pueden ser negativas."""
        with self.assertRaises(ValidationError):
            self._create_margin_po(binance=-1.0)
        with self.assertRaises(ValidationError):
            self._create_margin_po(bcv=-1.0)
