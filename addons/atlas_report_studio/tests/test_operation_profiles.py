"""Pruebas de los perfiles certificados de inventario y recibos de pago."""

from odoo.tests import tagged

from .common import AtlasReportCommon

DELIVERY_ACTION = "stock.action_report_delivery"
PICKING_ACTION = "stock.action_report_picking"
RETURN_ACTION = "stock.return_label_report"
PAYMENT_ACTION = "account.action_report_payment_receipt"
STATEMENT_ACTION = "account.action_report_account_statement"


@tagged("post_install", "-at_install")
class TestAtlasReportOperations(AtlasReportCommon):
    """Cubre remisión, recepción, operaciones de picking y recibo de pago."""

    def _make_payment(self, payment_type="inbound", amount=123.45, memo="Pago de prueba Atlas"):
        """Crea un pago en borrador del tipo indicado."""
        return self.env["account.payment"].create(
            {
                "partner_id": self.partner_a.id,
                "amount": amount,
                "payment_type": payment_type,
                "journal_id": self.company_data["default_journal_bank"].id,
                "memo": memo,
            }
        )

    def test_stock_delivery_and_receipt_variants(self):
        """Remisión y recepción usan la misma acción con variantes por tipo de operación."""
        delivery = self._make_picking("outgoing", confirm=False)
        receipt = self._make_picking("incoming", confirm=False)
        delivery_template = self._make_template(
            "stock.delivery", "delivery", title="NOTA ENTREGA ATLAS"
        )
        receipt_template = self._make_template("stock.delivery", "receipt", title="RECEPCION ATLAS")
        delivery_template.action_publish(test_res_id=delivery.id)
        receipt_template.action_publish(test_res_id=receipt.id)
        delivery_html = self._render_html(DELIVERY_ACTION, delivery)
        self.assertIn("NOTA ENTREGA ATLAS", delivery_html)
        self.assertNotIn("RECEPCION ATLAS", delivery_html)
        self.assertIn(delivery.name, delivery_html)
        self.assertIn(self.partner_a.name, delivery_html)
        self.assertIn("Producto Almacén Atlas", delivery_html)
        self.assertIn("ATLAS-ALM", delivery_html)
        self.assertIn("Solicitado", delivery_html)
        self.assertIn("Entregado", delivery_html)
        self.assertIn("Recibido por", delivery_html)
        self.assertIn("Despachado por", delivery_html)
        receipt_html = self._render_html(DELIVERY_ACTION, receipt)
        self.assertIn("RECEPCION ATLAS", receipt_html)
        self.assertNotIn("NOTA ENTREGA ATLAS", receipt_html)
        self.assertIn(receipt.name, receipt_html)
        self.assertIn("Proveedor", receipt_html)

    def test_stock_delivery_done_uses_delivered_lines_and_lot_column(self):
        """Un picking validado muestra las líneas entregadas y la columna de lote/serie."""
        done_picking = self._make_picking("outgoing", done=True, quantity=2.0)
        self.assertEqual(done_picking.state, "done")
        template = self._make_template(
            "stock.delivery", "delivery", title="REMISION VALIDADA ATLAS"
        )
        template.action_publish(test_res_id=done_picking.id)
        html = self._render_html(DELIVERY_ACTION, done_picking)
        self.assertIn("REMISION VALIDADA ATLAS", html)
        self.assertIn(done_picking.name, html)
        self.assertIn("Producto Almacén Atlas", html)
        self.assertIn("Lote / Serie", html)
        self.assertNotIn("Solicitado", html)
        self.assertIn("2.00", html)

    def test_stock_delivery_options_disable_lots_and_parties(self):
        """Las opciones del perfil permiten ocultar lote, partes y agregar texto."""
        picking = self._make_picking("outgoing", confirm=True)
        spec = self._default_spec("stock.delivery", "delivery", "REMISION OPCIONES")
        for section in spec["sections"]:
            if section["key"] == "parties":
                section["enabled"] = False
            elif section["key"] == "lines":
                section["options"]["show_lots"] = False
                section["options"]["show_sku"] = False
            elif section["key"] == "custom":
                section["enabled"] = True
                section["options"]["text"] = "Mercancía despachada según orden."
        template = self._make_template("stock.delivery", "delivery", spec=spec)
        template.action_publish(test_res_id=picking.id)
        html = self._render_html(DELIVERY_ACTION, picking)
        self.assertIn("REMISION OPCIONES", html)
        self.assertIn("Mercancía despachada según orden.", html)
        self.assertNotIn("atlas-section-parties", html)
        self.assertNotIn("ATLAS-ALM", html)

    def test_stock_picking_operations_profile_and_options(self):
        """El perfil de operaciones de picking muestra movimientos y ubicaciones."""
        picking = self._make_picking("outgoing", confirm=True)
        template = self._make_template("stock.picking", "operations", title="PICKING ATLAS")
        template.action_publish(test_res_id=picking.id)
        html = self._render_html(PICKING_ACTION, picking)
        self.assertIn("PICKING ATLAS", html)
        self.assertIn(picking.name, html)
        self.assertIn(self.partner_a.name, html)
        self.assertIn("Producto Almacén Atlas", html)
        self.assertIn("Demanda", html)
        self.assertIn("Hecho", html)
        self.assertIn("Desde", html)
        self.assertIn("Hasta", html)
        quiet_spec = self._default_spec("stock.picking", "operations", "PICKING SIMPLE")
        for section in quiet_spec["sections"]:
            if section["key"] == "lines":
                section["options"]["show_demand"] = False
                section["options"]["show_locations"] = False
                section["options"]["show_sku"] = False
            elif section["key"] == "custom":
                section["enabled"] = True
                section["options"]["text"] = "Preparado por almacén Atlas."
        quiet = self._make_template("stock.picking", "operations", spec=quiet_spec, priority=50)
        quiet.action_publish(test_res_id=picking.id)
        html = self._render_html(PICKING_ACTION, picking)
        self.assertIn("PICKING SIMPLE", html)
        self.assertIn("Preparado por almacén Atlas.", html)
        self.assertNotIn("Demanda", html)
        self.assertNotIn("Desde", html)
        self.assertNotIn("ATLAS-ALM", html)

    def test_payment_receipt_inbound_and_outbound_variants(self):
        """El recibo de pago distingue cobros y egresos y conserva importes y conciliaciones."""
        inbound = self._make_payment("inbound", amount=123.45, memo="Cobro cliente Atlas")
        outbound = self._make_payment("outbound", amount=250.0, memo="Pago proveedor Atlas")
        inbound_template = self._make_template(
            "account.payment", "inbound", title="RECIBO COBRO ATLAS"
        )
        outbound_template = self._make_template(
            "account.payment", "outbound", title="COMPROBANTE EGRESO ATLAS"
        )
        inbound_template.action_publish(test_res_id=inbound.id)
        outbound_template.action_publish(test_res_id=outbound.id)
        inbound_html = self._render_html(PAYMENT_ACTION, inbound)
        self.assertIn("RECIBO COBRO ATLAS", inbound_html)
        self.assertNotIn("COMPROBANTE EGRESO ATLAS", inbound_html)
        self.assertIn(self.partner_a.name, inbound_html)
        self.assertIn("123.45", inbound_html)
        self.assertIn("Cobro cliente Atlas", inbound_html)
        self.assertIn("Cliente", inbound_html)
        self.assertNotIn("Facturas conciliadas", inbound_html)
        outbound_html = self._render_html(PAYMENT_ACTION, outbound)
        self.assertIn("COMPROBANTE EGRESO ATLAS", outbound_html)
        self.assertNotIn("RECIBO COBRO ATLAS", outbound_html)
        self.assertIn(self.partner_a.name, outbound_html)
        self.assertIn("250.00", outbound_html)
        self.assertIn("Pago proveedor Atlas", outbound_html)
        self.assertIn("Proveedor", outbound_html)

    def _make_statement(self):
        """Crea un estado de cuenta bancario con dos movimientos."""
        statement = self.env["account.bank.statement"].create(
            {
                "name": "EST/ATLAS/001",
                "date": "2026-12-25",
                "balance_start": 1000.0,
                "balance_end_real": 1450.5,
                "journal_id": self.company_data["default_journal_bank"].id,
            }
        )
        self.env["account.bank.statement.line"].create(
            {
                "statement_id": statement.id,
                "date": "2026-12-25",
                "payment_ref": "Depósito cliente Atlas",
                "partner_id": self.partner_a.id,
                "amount": 500.5,
            }
        )
        self.env["account.bank.statement.line"].create(
            {
                "statement_id": statement.id,
                "date": "2026-12-25",
                "payment_ref": "Comisión bancaria Atlas",
                "amount": -50.0,
            }
        )
        return statement

    def test_account_statement_profile(self):
        """El estado de cuenta certificado muestra diario, saldos y movimientos."""
        statement = self._make_statement()
        template = self._make_template("account.statement", "bank", title="ESTADO CUENTA ATLAS")
        template.action_publish(test_res_id=statement.id)
        html = self._render_html(STATEMENT_ACTION, statement)
        self.assertIn("ESTADO CUENTA ATLAS", html)
        self.assertIn(statement.name, html)
        self.assertIn(statement.journal_id.display_name, html)
        self.assertIn("Saldo inicial", html)
        self.assertIn("Saldo final", html)
        self.assertIn("Depósito cliente Atlas", html)
        self.assertIn("Comisión bancaria Atlas", html)
        self.assertIn(self.partner_a.name, html)
        self.assertIn("text-danger", html)
        self.assertIn("atlas-statement-summary", html)

    def test_stock_return_profile(self):
        """El comprobante de devolución muestra dirección, código de barras e instrucciones."""
        picking = self._make_picking("incoming", confirm=True)
        template = self._make_template("stock.return", "return", title="DEVOLUCION ATLAS")
        template.action_publish(test_res_id=picking.id)
        html = self._render_html(RETURN_ACTION, picking)
        self.assertIn("DEVOLUCION ATLAS", html)
        self.assertIn(picking.name, html)
        self.assertIn(self.partner_a.name, html)
        self.assertIn("Dirección de devolución", html)
        self.assertIn("Coloque este documento dentro de su paquete de devolución.", html)
        self.assertIn("atlas-barcode", html)
        spec = self._default_spec("stock.return", "return", "DEVOLUCION SIMPLE")
        for section in spec["sections"]:
            if section["key"] == "instructions":
                section["options"]["text"] = "Incluya la factura original en el paquete."
            elif section["key"] == "barcode":
                section["enabled"] = False
        simple = self._make_template("stock.return", "return", spec=spec, priority=50)
        simple.action_publish(test_res_id=picking.id)
        html = self._render_html(RETURN_ACTION, picking)
        self.assertIn("DEVOLUCION SIMPLE", html)
        self.assertIn("Incluya la factura original en el paquete.", html)
        self.assertNotIn('class="atlas-barcode"', html)

    def _make_bom_for_overview(self):
        """Crea una lista de materiales con un componente para BoM Overview."""
        if "mrp.bom" not in self.env:
            self.skipTest("mrp no está instalado en esta base.")
        finished = (
            self.env["product.product"]
            .sudo()
            .create(
                {
                    "name": "Mueble BoM Atlas",
                    "type": "consu",
                    "is_storable": True,
                    "default_code": "MUEBLE-BOM",
                }
            )
        )
        return (
            self.env["mrp.bom"]
            .sudo()
            .create(
                {
                    "product_tmpl_id": finished.product_tmpl_id.id,
                    "product_qty": 2.0,
                    "bom_line_ids": [
                        (
                            0,
                            0,
                            {
                                "product_id": self.stock_product.id,
                                "product_qty": 3.0,
                            },
                        )
                    ],
                }
            )
        )

    def test_mrp_bom_overview_profile_and_options(self):
        """El BoM Overview certificado usa los datos calculados de la lista de materiales."""
        bom = self._make_bom_for_overview()
        template = self._make_template("mrp.bom", "overview", title="LISTA MATERIALES ATLAS")
        template.action_publish(test_res_id=bom.id)
        html = self._render_html("mrp.action_report_bom_structure", bom)
        self.assertIn("LISTA MATERIALES ATLAS", html)
        self.assertIn("Mueble BoM Atlas", html)
        self.assertIn("Producto Almacén Atlas", html)
        self.assertIn("ATLAS-ALM", html)
        self.assertIn("Cantidad", html)
        self.assertIn("Costo LdM", html)
        self.assertIn("Disponibilidad", html)
        self.assertIn("Nivel", html)
        spec = self._default_spec("mrp.bom", "overview", "LISTA SIMPLE")
        for section in spec["sections"]:
            if section["key"] in ("header", "summary"):
                section["enabled"] = False
            elif section["key"] == "custom":
                section["enabled"] = True
                section["options"]["text"] = "Lista revisada por planificación."
        simple = self._make_template("mrp.bom", "overview", spec=spec, priority=50)
        simple.action_publish(test_res_id=bom.id)
        html = self._render_html("mrp.action_report_bom_structure", bom)
        self.assertIn("Lista revisada por planificación.", html)
        self.assertNotIn("LISTA MATERIALES ATLAS", html)
        self.assertNotIn("Código de LdM", html)
        self.assertNotIn("Mueble BoM Atlas", html)
        self.assertIn("Producto Almacén Atlas", html)

    def _make_mo_overview_production(self):
        """Crea una orden de fabricación confirmada con componente y operación."""
        if "mrp.production" not in self.env:
            self.skipTest("mrp no está instalado en esta base.")
        finished = (
            self.env["product.product"]
            .sudo()
            .create(
                {
                    "name": "Estante Atlas",
                    "type": "consu",
                    "is_storable": True,
                    "default_code": "ESTANTE-ATLAS",
                }
            )
        )
        workcenter = self.env["mrp.workcenter"].sudo().create({"name": "Centro Resumen Atlas"})
        bom = (
            self.env["mrp.bom"]
            .sudo()
            .create(
                {
                    "product_tmpl_id": finished.product_tmpl_id.id,
                    "product_qty": 1.0,
                    "bom_line_ids": [
                        (
                            0,
                            0,
                            {
                                "product_id": self.stock_product.id,
                                "product_qty": 3.0,
                            },
                        )
                    ],
                }
            )
        )
        self.env["mrp.routing.workcenter"].sudo().create(
            {
                "name": "Ensamble Resumen Atlas",
                "workcenter_id": workcenter.id,
                "time_cycle_manual": 30.0,
                "bom_id": bom.id,
            }
        )
        production = (
            self.env["mrp.production"]
            .sudo()
            .create(
                {
                    "product_id": finished.id,
                    "product_qty": 2.0,
                    "bom_id": bom.id,
                    "origin": "SO-MO-ATLAS",
                }
            )
        )
        production.action_confirm()
        return production

    def test_mrp_mo_overview_profile_and_options(self):
        """El resumen de fabricación usa los datos calculados del reporte original."""
        production = self._make_mo_overview_production()
        template = self._make_template(
            "mrp.mo_overview", "overview", title="RESUMEN FABRICACION ATLAS"
        )
        template.action_publish(test_res_id=production.id)
        html = self._render_html("mrp.action_report_mrp_mo_overview", production)
        self.assertIn("RESUMEN FABRICACION ATLAS", html)
        self.assertIn(production.name, html)
        self.assertIn("Estante Atlas", html)
        self.assertIn("Producto Almacén Atlas", html)
        self.assertIn("Ensamble Resumen Atlas", html)
        self.assertIn("Costo MO", html)
        self.assertIn("Costo real", html)
        self.assertIn("Recepción", html)
        self.assertIn("Componentes", html)
        self.assertIn("Operaciones", html)
        self.assertIn("Subproductos", html)
        self.assertIn("Desglose de costos", html)
        self.assertIn("atlas-section-components", html)
        self.assertIn("atlas-section-operations", html)
        spec = self._default_spec("mrp.mo_overview", "overview", "RESUMEN SIMPLE")
        for section in spec["sections"]:
            if section["key"] in (
                "summary",
                "operations",
                "byproducts",
                "cost_breakdown",
            ):
                section["enabled"] = False
            elif section["key"] == "custom":
                section["enabled"] = True
                section["options"]["text"] = "Resumen validado por planificación."
        simple = self._make_template("mrp.mo_overview", "overview", spec=spec, priority=50)
        simple.action_publish(test_res_id=production.id)
        html = self._render_html("mrp.action_report_mrp_mo_overview", production)
        self.assertIn("RESUMEN SIMPLE", html)
        self.assertIn("Resumen validado por planificación.", html)
        self.assertIn("Producto Almacén Atlas", html)
        self.assertNotIn("RESUMEN FABRICACION ATLAS", html)
        self.assertNotIn("atlas-section-summary", html)
        self.assertNotIn("Ensamble Resumen Atlas", html)
        self.assertNotIn("Subproductos", html)
        self.assertNotIn("Desglose de costos", html)

    def _make_pos_session_with_sale(self):
        """Crea una sesión POS abierta con una venta pagada en efectivo."""
        if "pos.session" not in self.env:
            self.skipTest("point_of_sale no está instalado en esta base.")
        bank = self.company_data["default_journal_bank"]
        cash_journal = (
            self.env["account.journal"]
            .sudo()
            .create(
                {
                    "name": "Caja POS Atlas",
                    "code": "CSPA",
                    "type": "cash",
                    "company_id": self.company.id,
                    "default_account_id": bank.default_account_id.id,
                }
            )
        )
        method = (
            self.env["pos.payment.method"]
            .sudo()
            .create({"name": "Efectivo POS Atlas", "journal_id": cash_journal.id})
        )
        config = (
            self.env["pos.config"]
            .sudo()
            .create(
                {
                    "name": "POS Atlas Pruebas",
                    "payment_method_ids": [(6, 0, [method.id])],
                }
            )
        )
        session = (
            self.env["pos.session"].sudo().create({"config_id": config.id, "user_id": self.env.uid})
        )
        session.set_opening_control(0.0, "")
        product = (
            self.env["product.product"]
            .sudo()
            .create(
                {
                    "name": "Café POS Atlas",
                    "list_price": 12.5,
                    "available_in_pos": True,
                    "taxes_id": [(5, 0, 0)],
                }
            )
        )
        order = (
            self.env["pos.order"]
            .sudo()
            .create(
                {
                    "session_id": session.id,
                    "amount_total": 25.0,
                    "amount_paid": 25.0,
                    "amount_tax": 0.0,
                    "amount_return": 0.0,
                    "state": "paid",
                    "lines": [
                        (
                            0,
                            0,
                            {
                                "product_id": product.id,
                                "qty": 2.0,
                                "price_unit": 12.5,
                                "price_subtotal": 25.0,
                                "price_subtotal_incl": 25.0,
                            },
                        )
                    ],
                }
            )
        )
        self.env["pos.payment"].sudo().create(
            {
                "pos_order_id": order.id,
                "payment_method_id": method.id,
                "amount": 25.0,
            }
        )
        return session

    def test_pos_sales_details_profile_and_options(self):
        """El detalle de ventas POS usa los datos calculados del reporte original."""
        session = self._make_pos_session_with_sale()
        template = self._make_template(
            "point_of_sale.sale_details", "details", title="DETALLE VENTAS ATLAS"
        )
        template.action_publish(test_res_id=session.id)
        html = self._render_html("point_of_sale.sale_details_report", session)
        self.assertIn("DETALLE VENTAS ATLAS", html)
        self.assertIn("POS Atlas Pruebas", html)
        self.assertIn("Café POS Atlas", html)
        self.assertIn("Efectivo POS Atlas", html)
        self.assertIn("Total cobrado", html)
        self.assertIn("Ventas por producto", html)
        self.assertIn("atlas-section-products", html)
        self.assertIn("atlas-section-payments", html)
        self.assertIn("Sin facturas en la sesión.", html)
        spec = self._default_spec("point_of_sale.sale_details", "details", "DETALLE POS SIMPLE")
        for section in spec["sections"]:
            if section["key"] in ("products", "taxes", "payments", "discounts", "invoices"):
                section["enabled"] = False
            elif section["key"] == "custom":
                section["enabled"] = True
                section["options"]["text"] = "Corte de caja verificado por auditoría."
        simple = self._make_template(
            "point_of_sale.sale_details", "details", spec=spec, priority=50
        )
        simple.action_publish(test_res_id=session.id)
        html = self._render_html("point_of_sale.sale_details_report", session)
        self.assertIn("DETALLE POS SIMPLE", html)
        self.assertIn("Corte de caja verificado por auditoría.", html)
        self.assertIn("Total cobrado", html)
        self.assertNotIn("Ventas por producto", html)
        self.assertNotIn("Efectivo POS Atlas", html)
        self.assertNotIn("Sin impuestos en la sesión.", html)

    def _make_count_quants(self):
        """Crea dos quantos con inventario aplicado en el almacén de la compañía."""
        warehouse = self._get_warehouse()
        other = (
            self.env["product.product"]
            .sudo()
            .create(
                {
                    "name": "Cable Atlas",
                    "type": "consu",
                    "is_storable": True,
                    "default_code": "CABLE-ATL",
                }
            )
        )
        quants = self.env["stock.quant"].sudo()
        for product, quantity in ((self.stock_product, 7.0), (other, 3.0)):
            quant = (
                self.env["stock.quant"]
                .sudo()
                .create(
                    {
                        "product_id": product.id,
                        "location_id": warehouse.lot_stock_id.id,
                        "inventory_quantity": quantity,
                    }
                )
            )
            quant.action_apply_inventory()
            quants |= quant
        return quants

    def test_inventory_count_sheet_profile_and_options(self):
        """El conteo de inventario agrupa por ubicación y permite mostrar cantidad."""
        quants = self._make_count_quants()
        warehouse = self._get_warehouse()
        template = self._make_template("stock.inventory", "count", title="CONTEO INVENTARIO ATLAS")
        template.action_publish(test_res_id=quants[0].id)
        html = self._render_html("stock.action_report_inventory", quants)
        self.assertIn("CONTEO INVENTARIO ATLAS", html)
        self.assertIn(warehouse.lot_stock_id.complete_name, html)
        self.assertIn("Producto Almacén Atlas", html)
        self.assertIn("Cable Atlas", html)
        self.assertIn("ATLAS-ALM", html)
        self.assertIn("CABLE-ATL", html)
        self.assertIn("Lote / Serie", html)
        self.assertIn("Paquete", html)
        self.assertIn("Contado por", html)
        self.assertIn("Revisado por", html)
        self.assertNotIn("atlas-qty-cell", html)
        spec = self._default_spec("stock.inventory", "count", "CONTEO CON CANTIDAD")
        for section in spec["sections"]:
            if section["key"] == "lines":
                section["options"]["show_quantity"] = True
                section["options"]["show_lot"] = False
                section["options"]["show_package"] = False
            elif section["key"] == "custom":
                section["enabled"] = True
                section["options"]["text"] = "Conteo físico verificado en almacén."
        with_quantity = self._make_template("stock.inventory", "count", spec=spec, priority=50)
        with_quantity.action_publish(test_res_id=quants[0].id)
        html = self._render_html("stock.action_report_inventory", quants)
        self.assertIn("CONTEO CON CANTIDAD", html)
        self.assertIn("Conteo físico verificado en almacén.", html)
        self.assertIn("atlas-qty-cell", html)
        self.assertNotIn("Lote / Serie", html)
        self.assertNotIn("Paquete", html)

    def _make_workorder(self):
        """Crea una orden de fabricación con operación y devuelve su orden de trabajo."""
        if "mrp.workorder" not in self.env:
            self.skipTest("mrp no está instalado en esta base.")
        finished = (
            self.env["product.product"]
            .sudo()
            .create(
                {
                    "name": "Silla Atlas",
                    "type": "consu",
                    "is_storable": True,
                    "default_code": "SILLA-ATLAS",
                }
            )
        )
        workcenter = self.env["mrp.workcenter"].sudo().create({"name": "Centro Atlas"})
        bom = (
            self.env["mrp.bom"]
            .sudo()
            .create(
                {
                    "product_tmpl_id": finished.product_tmpl_id.id,
                    "product_qty": 1.0,
                    "bom_line_ids": [
                        (
                            0,
                            0,
                            {
                                "product_id": self.stock_product.id,
                                "product_qty": 4.0,
                            },
                        )
                    ],
                }
            )
        )
        self.env["mrp.routing.workcenter"].sudo().create(
            {
                "name": "Ensamble Atlas",
                "workcenter_id": workcenter.id,
                "time_cycle_manual": 25.0,
                "bom_id": bom.id,
            }
        )
        production = (
            self.env["mrp.production"]
            .sudo()
            .create(
                {
                    "product_id": finished.id,
                    "product_qty": 2.0,
                    "bom_id": bom.id,
                    "origin": "SO-WO-ATLAS",
                }
            )
        )
        production.action_confirm()
        return production.workorder_ids[:1]

    def test_mrp_workorder_profile_and_options(self):
        """La orden de trabajo muestra operación, producto, duraciones y componentes."""
        workorder = self._make_workorder()
        self.assertTrue(workorder)
        template = self._make_template("mrp.workorder", "workorder", title="ORDEN TRABAJO ATLAS")
        template.action_publish(test_res_id=workorder.id)
        html = self._render_html("mrp.action_report_workorder", workorder)
        self.assertIn("ORDEN TRABAJO ATLAS", html)
        self.assertIn(workorder.name, html)
        self.assertIn(workorder.production_id.name, html)
        self.assertIn("Centro Atlas", html)
        self.assertIn("Silla Atlas", html)
        self.assertIn("Duración esperada (min)", html)
        self.assertIn("Producto Almacén Atlas", html)
        self.assertIn("ATLAS-ALM", html)
        self.assertIn('class="atlas-barcode"', html)
        spec = self._default_spec("mrp.workorder", "workorder", "TRABAJO SIMPLE")
        for section in spec["sections"]:
            if section["key"] in ("barcode", "durations"):
                section["enabled"] = False
            elif section["key"] == "components":
                section["options"]["show_sku"] = False
            elif section["key"] == "custom":
                section["enabled"] = True
                section["options"]["text"] = "Operación verificada por calidad."
        simple = self._make_template("mrp.workorder", "workorder", spec=spec, priority=50)
        simple.action_publish(test_res_id=workorder.id)
        html = self._render_html("mrp.action_report_workorder", workorder)
        self.assertIn("TRABAJO SIMPLE", html)
        self.assertIn("Operación verificada por calidad.", html)
        self.assertNotIn('class="atlas-barcode"', html)
        self.assertNotIn("Duración esperada (min)", html)
        self.assertNotIn("ATLAS-ALM", html)

    def _make_production(self):
        """Crea una orden de fabricación confirmada con un componente."""
        if "mrp.production" not in self.env:
            self.skipTest("mrp no está instalado en esta base.")
        finished = (
            self.env["product.product"]
            .sudo()
            .create(
                {
                    "name": "Mesa Atlas",
                    "type": "consu",
                    "is_storable": True,
                    "default_code": "MESA-ATLAS",
                }
            )
        )
        bom = (
            self.env["mrp.bom"]
            .sudo()
            .create(
                {
                    "product_tmpl_id": finished.product_tmpl_id.id,
                    "product_qty": 1.0,
                    "bom_line_ids": [
                        (
                            0,
                            0,
                            {
                                "product_id": self.stock_product.id,
                                "product_qty": 2.0,
                            },
                        )
                    ],
                }
            )
        )
        production = (
            self.env["mrp.production"]
            .sudo()
            .create(
                {
                    "product_id": finished.id,
                    "product_qty": 4.0,
                    "bom_id": bom.id,
                    "origin": "SO-MRP-ATLAS",
                }
            )
        )
        production.action_confirm()
        return production

    def test_mrp_production_profile_and_options(self):
        """La orden de fabricación muestra producto, componentes, código y opciones."""
        production = self._make_production()
        template = self._make_template(
            "mrp.production", "manufacturing", title="ORDEN FABRICACION ATLAS"
        )
        template.action_publish(test_res_id=production.id)
        html = self._render_html("mrp.action_report_production_order", production)
        self.assertIn("ORDEN FABRICACION ATLAS", html)
        self.assertIn(production.name, html)
        self.assertIn("Mesa Atlas", html)
        self.assertIn("Producto Almacén Atlas", html)
        self.assertIn("ATLAS-ALM", html)
        self.assertIn("Por consumir", html)
        self.assertIn("Componentes", html)
        self.assertIn('class="atlas-barcode"', html)
        spec = self._default_spec("mrp.production", "manufacturing", "ORDEN SIMPLE")
        for section in spec["sections"]:
            if section["key"] == "barcode":
                section["enabled"] = False
            elif section["key"] == "components":
                section["options"]["show_sku"] = False
            elif section["key"] == "custom":
                section["enabled"] = True
                section["options"]["text"] = "Fabricado por el equipo Atlas."
        simple = self._make_template("mrp.production", "manufacturing", spec=spec, priority=50)
        simple.action_publish(test_res_id=production.id)
        html = self._render_html("mrp.action_report_production_order", production)
        self.assertIn("ORDEN SIMPLE", html)
        self.assertIn("Fabricado por el equipo Atlas.", html)
        self.assertNotIn('class="atlas-barcode"', html)
        self.assertNotIn("ATLAS-ALM", html)

    def test_new_profiles_are_certified_and_not_offered_as_theme(self):
        """Los nuevos perfiles aparecen certificados en el catálogo y sin opción de tema."""
        data = self.env["atlas.report.template"].editor_bootstrap()
        codes = {profile["code"] for profile in data["profiles"]}
        self.assertTrue(
            {
                "stock.delivery",
                "stock.picking",
                "stock.return",
                "stock.inventory",
                "account.payment",
                "account.statement",
            }.issubset(codes)
        )
        catalog = {item["report_name"]: item for item in data["catalog"]}
        for report_name in (
            "stock.report_deliveryslip",
            "stock.report_picking",
            "stock.report_return_document",
            "stock.report_inventory",
            "account.report_payment_receipt",
        ):
            item = catalog[report_name]
            self.assertTrue(item["certified"], report_name)
            self.assertFalse(item["theme_available"], report_name)
        if "mrp.production" in self.env:
            self.assertIn("mrp.production", codes)
            mrp_item = catalog["mrp.report_mrporder"]
            self.assertTrue(mrp_item["certified"])
            self.assertFalse(mrp_item["theme_available"])
        if "mrp.workorder" in self.env:
            self.assertIn("mrp.workorder", codes)
            workorder_item = catalog["mrp.report_mrp_workorder"]
            self.assertTrue(workorder_item["certified"])
            self.assertFalse(workorder_item["theme_available"])
        if "mrp.bom" in self.env:
            self.assertIn("mrp.bom", codes)
            bom_item = catalog["mrp.report_bom_structure"]
            self.assertTrue(bom_item["certified"])
            self.assertFalse(bom_item["theme_available"])
        if "mrp.production" in self.env:
            self.assertIn("mrp.mo_overview", codes)
            mo_item = catalog["mrp.report_mo_overview"]
            self.assertTrue(mo_item["certified"])
            self.assertFalse(mo_item["theme_available"])
        if "pos.session" in self.env:
            self.assertIn("point_of_sale.sale_details", codes)
            pos_item = catalog["point_of_sale.report_saledetails"]
            self.assertTrue(pos_item["certified"])
            self.assertFalse(pos_item["theme_available"])
