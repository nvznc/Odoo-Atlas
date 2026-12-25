"""Utilidades compartidas por las pruebas de Atlas Formatos."""

from __future__ import annotations

from odoo import fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon


class AtlasReportCommon(AccountTestInvoicingCommon):
    """Base con compañía contable, productos y documentos de ejemplo."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.company = cls.env.company
        # El usuario de pruebas debe poder usar el editor y los documentos de todos los perfiles.
        group_xmlids = (
            "atlas_report_studio.group_report_designer",
            "sales_team.group_sale_manager",
            "purchase.group_purchase_manager",
            "point_of_sale.group_pos_manager",
        )
        group_ids = []
        for xmlid in group_xmlids:
            group = cls.env.ref(xmlid, raise_if_not_found=False)
            if group:
                group_ids.append(group.id)
        if group_ids:
            cls.env.user.write({"group_ids": [(4, group_id) for group_id in group_ids]})
        sale_tax = cls.tax_sale_a
        purchase_tax = cls.tax_purchase_a
        cls.service_product = cls.env["product.product"].create(
            {
                "name": "Servicio Atlas",
                "type": "service",
                "list_price": 100.0,
                "standard_price": 60.0,
                "sale_ok": True,
                "purchase_ok": True,
                "taxes_id": [(6, 0, sale_tax.ids)],
                "supplier_taxes_id": [(6, 0, purchase_tax.ids)],
                "default_code": "ATLAS-SERV",
            }
        )

    # ------------------------------------------------------------------
    # Documentos
    # ------------------------------------------------------------------
    def _make_invoice(
        self,
        move_type: str = "out_invoice",
        *,
        partner=None,
        quantity: float = 2.0,
        price_unit: float = 100.0,
        discount: float = 0.0,
        origin: str | None = "SO-ATLAS-001",
        post: bool = True,
    ):
        """Crea un movimiento contable (publicado por defecto) para pruebas de formato."""
        partner = partner or self.partner_a
        is_purchase = move_type in ("in_invoice", "in_refund")
        tax = self.tax_purchase_a if is_purchase else self.tax_sale_a
        move = self.env["account.move"].create(
            {
                "move_type": move_type,
                "partner_id": partner.id,
                "invoice_date": fields.Date.today(),
                "invoice_date_due": fields.Date.today(),
                "ref": "REF-ATLAS",
                "invoice_origin": origin,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "product_id": self.service_product.id,
                            "name": "Servicio Atlas\nDetalle de prueba",
                            "quantity": quantity,
                            "price_unit": price_unit,
                            "discount": discount,
                            "tax_ids": [(6, 0, tax.ids)],
                        },
                    )
                ],
            }
        )
        if post:
            move.action_post()
        return move

    def _make_sale_order(self, *, confirm: bool = False):
        """Crea un presupuesto o una orden de venta confirmada."""
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner_a.id,
                "client_order_ref": "CLIENTE-REF-01",
                "order_line": [
                    (
                        0,
                        0,
                        {
                            "product_id": self.service_product.id,
                            "name": "Servicio Atlas",
                            "product_uom_qty": 2.0,
                            "price_unit": 100.0,
                        },
                    )
                ],
            }
        )
        if confirm:
            order.action_confirm()
        return order

    def _make_purchase_order(self, *, confirm: bool = False):
        """Crea una solicitud de cotización o una orden de compra confirmada."""
        order = self.env["purchase.order"].create(
            {
                "partner_id": self.partner_a.id,
                "partner_ref": "PROV-REF-01",
                "order_line": [
                    (
                        0,
                        0,
                        {
                            "product_id": self.service_product.id,
                            "name": "Servicio Atlas",
                            "product_qty": 5.0,
                            "price_unit": 50.0,
                            "date_planned": fields.Datetime.now(),
                            "tax_ids": [(6, 0, self.tax_purchase_a.ids)],
                        },
                    )
                ],
            }
        )
        if confirm:
            order.button_confirm()
        return order

    # ------------------------------------------------------------------
    # Plantillas
    # ------------------------------------------------------------------
    def _default_spec(self, profile_code: str, variant_code: str, title: str | None = None):
        """Devuelve una especificación por defecto, opcionalmente con otro título."""
        from ..services.profiles import get_profile

        profile = get_profile(profile_code)
        spec = profile.default_spec(variant_code)
        if title is not None:
            spec["title"] = title
        return spec

    def _make_template(
        self,
        profile_code: str,
        variant_code: str,
        *,
        name: str | None = None,
        title: str | None = None,
        priority: int = 10,
        company=None,
        spec: dict | None = None,
    ):
        """Crea una plantilla de formato en borrador."""
        from ..services.profiles import get_profile

        company = company or self.company
        profile = get_profile(profile_code)
        if spec is None:
            spec = self._default_spec(profile_code, variant_code, title)
        elif title is not None:
            spec = dict(spec)
            spec["title"] = title
        return self.env["atlas.report.template"].create(
            {
                "name": name or f"{profile.get_variant(variant_code)['label']} {profile.name}",
                "profile": profile_code,
                "variant": variant_code,
                "company_id": company.id,
                "priority": priority,
                "spec": spec,
            }
        )

    # ------------------------------------------------------------------
    # Render
    # ------------------------------------------------------------------
    def _render_html(self, report_ref, documents):
        """Renderiza un reporte QWeb y devuelve el HTML como texto."""
        html, _report_type = self.env["ir.actions.report"]._render_qweb_html(
            report_ref, documents.ids
        )
        if isinstance(html, bytes):
            return html.decode("utf-8")
        return str(html)
