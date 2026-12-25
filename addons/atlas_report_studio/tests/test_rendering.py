"""Pruebas de render de formatos de ventas, compras y compatibilidad Atlas."""

from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import AtlasReportCommon


@tagged("post_install", "-at_install")
class TestAtlasReportRendering(AtlasReportCommon):
    """Cubre perfiles de ventas, compras, secciones y regresiones de addons Atlas."""

    def test_sale_quotation_order_and_proforma_variants(self):
        """Presupuesto, orden de venta y proforma usan su variante y acción correctas."""
        quote = self._make_sale_order(confirm=False)
        order = self._make_sale_order(confirm=True)
        quotation_template = self._make_template(
            "sale.order", "quotation", title="PRESUPUESTO ATLAS"
        )
        quotation_template.action_publish(test_res_id=quote.id)
        html_quote = self._render_html("sale.action_report_saleorder", quote)
        self.assertIn("PRESUPUESTO ATLAS", html_quote)
        self.assertIn(quote.name, html_quote)
        self.assertIn(self.partner_a.name, html_quote)
        self.assertIn("Servicio Atlas", html_quote)
        self.assertIn("Aceptación del cliente", html_quote)
        self.assertIn("Válido hasta", html_quote)
        # La orden confirmada no debe usar la plantilla de presupuesto.
        html_order_core = self._render_html("sale.action_report_saleorder", order)
        self.assertNotIn("PRESUPUESTO ATLAS", html_order_core)
        # La proforma tiene su propia acción y no debe usar la de presupuesto.
        html_proforma_core = self._render_html("sale.action_report_pro_forma_invoice", quote)
        self.assertNotIn("PRESUPUESTO ATLAS", html_proforma_core)
        proforma_template = self._make_template("sale.order", "proforma", title="PROFORMA ATLAS")
        proforma_template.action_publish(test_res_id=quote.id)
        html_proforma = self._render_html("sale.action_report_pro_forma_invoice", quote)
        self.assertIn("PROFORMA ATLAS", html_proforma)
        self.assertNotIn("PRESUPUESTO ATLAS", html_proforma)
        self.assertIn("PRESUPUESTO ATLAS", self._render_html("sale.action_report_saleorder", quote))
        order_template = self._make_template("sale.order", "order", title="ORDEN VENTA ATLAS")
        order_template.action_publish(test_res_id=order.id)
        html_order = self._render_html("sale.action_report_saleorder", order)
        self.assertIn("ORDEN VENTA ATLAS", html_order)
        self.assertNotIn("PRESUPUESTO ATLAS", html_order)
        self.assertIn("ORDEN VENTA ATLAS", self._render_html("sale.action_report_saleorder", order))
        self.assertIn("PRESUPUESTO ATLAS", self._render_html("sale.action_report_saleorder", quote))

    def test_purchase_rfq_order_and_short_quotation(self):
        """RFQ, orden de compra y RFQ corto respetan estado y acción original."""
        rfq = self._make_purchase_order(confirm=False)
        order = self._make_purchase_order(confirm=True)
        rfq_template = self._make_template("purchase.order", "rfq", title="RFQ ATLAS")
        rfq_template.action_publish(test_res_id=rfq.id)
        html_rfq = self._render_html("purchase.action_report_purchase_order", rfq)
        self.assertIn("RFQ ATLAS", html_rfq)
        self.assertIn(rfq.name, html_rfq)
        self.assertIn(self.partner_a.name, html_rfq)
        self.assertIn("Servicio Atlas", html_rfq)
        self.assertIn("Comprador", html_rfq)
        # La orden confirmada vuelve al formato original mientras no tenga plantilla propia.
        self.assertNotIn(
            "RFQ ATLAS", self._render_html("purchase.action_report_purchase_order", order)
        )
        po_template = self._make_template("purchase.order", "po", title="ORDEN COMPRA ATLAS")
        po_template.action_publish(test_res_id=order.id)
        self.assertIn(
            "ORDEN COMPRA ATLAS",
            self._render_html("purchase.action_report_purchase_order", order),
        )
        self.assertIn("RFQ ATLAS", self._render_html("purchase.action_report_purchase_order", rfq))
        short_template = self._make_template("purchase.quotation", "short", title="RFQ CORTO ATLAS")
        short_template.action_publish(test_res_id=rfq.id)
        html_short = self._render_html("purchase.report_purchase_quotation", rfq)
        self.assertIn("RFQ CORTO ATLAS", html_short)
        self.assertIn("Servicio Atlas", html_short)
        self.assertNotIn("Precio unitario", html_short)
        # La acción larga no se ve afectada por la plantilla corta.
        self.assertNotIn(
            "RFQ CORTO ATLAS", self._render_html("purchase.action_report_purchase_order", rfq)
        )

    def test_sections_reorder_disable_and_compile(self):
        """Desactivar secciones y cambiar opciones se refleja en el HTML publicado."""
        invoice = self._make_invoice("out_invoice", discount=5.0)
        spec = self._default_spec("account.invoice", "out_invoice", "FACTURA SECCIONES")
        for section in spec["sections"]:
            if section["key"] == "meta":
                section["enabled"] = False
            if section["key"] == "custom":
                section["enabled"] = True
                section["options"]["text"] = "Pie personalizado Atlas\nSegunda línea"
            if section["key"] == "lines":
                section["options"]["show_discount"] = False
                section["options"]["show_taxes"] = False
                section["options"]["show_sku"] = False
        spec["labels"]["partner"] = "Cliente especial"
        spec["style"]["accent_color"] = "#123abc"
        template = self._make_template("account.invoice", "out_invoice", spec=spec)
        template.action_publish(test_res_id=invoice.id)
        html = self._render_html("account.account_invoices", invoice)
        self.assertIn("Cliente especial", html)
        self.assertIn("#123abc", html)
        self.assertIn("Pie personalizado Atlas", html)
        self.assertIn("Segunda línea", html)
        self.assertIn("FACTURA SECCIONES", html)
        self.assertIn("atlas-section-custom", html)
        self.assertNotIn("atlas-section-meta", html)
        self.assertNotIn("Desc. %", html)
        self.assertNotIn("ATLAS-SERV", html)
        self.assertIn("Servicio Atlas", html)

    def test_all_invoice_variants_render_tax_totals_and_lines(self):
        """Las cuatro variantes contables renderizan totales y líneas reales."""
        for move_type in ("out_invoice", "in_invoice", "out_refund", "in_refund"):
            doc = self._make_invoice(move_type)
            template = self._make_template(
                "account.invoice", move_type, title=f"DOC ATLAS {move_type}"
            )
            template.action_publish(test_res_id=doc.id)
            html = self._render_html("account.account_invoices", doc)
            self.assertIn(f"DOC ATLAS {move_type}", html)
            self.assertIn(doc.name, html)
            self.assertIn("Servicio Atlas", html)
            self.assertIn("Total", html)

    def test_global_discount_from_product_custom_margin_is_preserved(self):
        """Las filas de descuento global de product_custom_margin siguen presentes."""
        if "margin_global_discount_applied_value" not in self.env["purchase.order"]._fields:
            self.skipTest("product_custom_margin no está instalado en esta base.")
        rfq = self._make_purchase_order(confirm=False)
        rfq.write(
            {
                "margin_global_discount_type": "percent",
                "margin_global_discount_value": 10.0,
                "margin_global_discount_reason": "Prueba Atlas",
            }
        )
        rfq.action_apply_global_discount()
        self.assertTrue(rfq.margin_global_discount_applied_value)
        template = self._make_template("purchase.order", "rfq", title="RFQ DESCUENTO ATLAS")
        template.action_publish(test_res_id=rfq.id)
        html = self._render_html("purchase.action_report_purchase_order", rfq)
        self.assertIn("RFQ DESCUENTO ATLAS", html)
        self.assertIn("Descuento global", html)
        self.assertIn("10.0", html)
        # Factura de proveedor: el mismo bloque debe mostrarse si hay descuento aplicado.
        bill = self._make_invoice("in_invoice", post=False)
        bill.write(
            {
                "margin_global_discount_applied_type": "percent",
                "margin_global_discount_applied_value": 10.0,
            }
        )
        bill_template = self._make_template(
            "account.invoice", "in_invoice", title="FACTURA PROVEEDOR DESCUENTO"
        )
        bill_template.action_publish(test_res_id=bill.id)
        bill_html = self._render_html("account.account_invoices_without_payment", bill)
        self.assertIn("FACTURA PROVEEDOR DESCUENTO", bill_html)
        self.assertIn("Descuento global", bill_html)
        # La factura de cliente no muestra la fila de descuento de compras.
        customer_invoice = self._make_invoice("out_invoice")
        customer_template = self._make_template(
            "account.invoice", "out_invoice", title="FACTURA CLIENTE SIN DESCUENTO"
        )
        customer_template.action_publish(test_res_id=customer_invoice.id)
        customer_html = self._render_html("account.account_invoices", customer_invoice)
        self.assertNotIn("Descuento global", customer_html)

    def test_publish_requires_existing_documents(self):
        """Publicar una variante sin documentos reales produce error de usuario."""
        template = self._make_template("sale.order", "quotation")
        with self.assertRaises(UserError):
            template.action_publish()
        self.assertEqual(template.state, "draft")
        self.assertFalse(template.published_action_id)

    def test_archive_makes_template_unavailable_for_invoices(self):
        """Un formato archivado no se resuelve y el reporte original sigue operativo."""
        invoice = self._make_invoice("out_invoice")
        template = self._make_template("account.invoice", "out_invoice", title="FACTURA ARCHIVO")
        template.action_publish(test_res_id=invoice.id)
        self.assertIn("FACTURA ARCHIVO", self._render_html("account.account_invoices", invoice))
        template.action_archive()
        html = self._render_html("account.account_invoices", invoice)
        self.assertNotIn("FACTURA ARCHIVO", html)
        self.assertIn(invoice.name, html)
