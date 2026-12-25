"""Pruebas del modo tema visual para reportes no certificados."""

from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from ..services.compiler import compile_spec
from ..services.profiles import (
    THEME_PROFILE_CODE,
    get_profile,
    is_theme_eligible_action,
)
from .common import AtlasReportCommon

PAYMENT_ACTION = "account.action_report_payment_receipt"
PAYMENT_REPORT = "account.report_payment_receipt"


@tagged("post_install", "-at_install")
class TestAtlasReportThemes(AtlasReportCommon):
    """Cubre creación, publicación, inyección CSS y aislamiento del modo tema."""

    def _make_payment(self):
        """Crea un pago en borrador apto para el recibo de pago estándar."""
        return self.env["account.payment"].create(
            {
                "partner_id": self.partner_a.id,
                "amount": 123.45,
                "payment_type": "inbound",
                "journal_id": self.company_data["default_journal_bank"].id,
                "memo": "Pago de prueba Atlas",
            }
        )

    def _make_theme(
        self,
        *,
        report_name: str = PAYMENT_REPORT,
        name: str = "Tema recibo de pago",
        accent: str = "#aa3366",
        priority: int = 10,
        options: dict | None = None,
    ):
        """Crea y guarda un tema visual con el acento y opciones indicados."""
        payload = self.env["atlas.report.template"].editor_create(
            THEME_PROFILE_CODE, report_name, name
        )
        template = self.env["atlas.report.template"].browse(payload["id"])
        spec = payload["spec"]
        spec["style"]["accent_color"] = accent
        if options:
            for section in spec["sections"]:
                if section["key"] == "theme":
                    section["options"].update(options)
        if priority != 10:
            template.write({"priority": priority})
        template.editor_save(spec)
        return template

    def test_theme_profile_metadata_and_catalog(self):
        """El perfil de tema aparece en el editor y el catálogo marca reportes elegibles."""
        data = self.env["atlas.report.template"].editor_bootstrap()
        profile = next(
            (item for item in data["profiles"] if item["code"] == THEME_PROFILE_CODE),
            None,
        )
        self.assertIsNotNone(profile)
        self.assertTrue(profile["theme_mode"])
        self.assertTrue(profile["dynamic_variants"])
        self.assertEqual(profile["labels"], [])
        self.assertEqual([section["key"] for section in profile["sections"]], ["theme"])
        catalog = {item["report_name"]: item for item in data["catalog"]}
        payment = catalog.get(PAYMENT_REPORT)
        self.assertIsNotNone(payment)
        self.assertFalse(payment["certified"])
        self.assertTrue(payment["theme_available"])
        sale = catalog.get("sale.report_saleorder")
        self.assertIsNotNone(sale)
        self.assertTrue(sale["certified"])
        self.assertFalse(sale["theme_available"])
        self.assertFalse(
            any(report_name.startswith("atlas_report_studio.") for report_name in catalog)
        )

    def test_theme_eligibility_rejects_labels_and_certified_reports(self):
        """Etiquetas, documentos técnicos y reportes certificados no admiten tema."""
        delivery = self.env.ref("stock.action_report_delivery")
        self.assertTrue(is_theme_eligible_action(delivery))
        payment = self.env.ref(PAYMENT_ACTION)
        self.assertTrue(is_theme_eligible_action(payment))
        label = self.env.ref("stock.label_product_product", raise_if_not_found=False)
        if label:
            self.assertFalse(is_theme_eligible_action(label))
        with self.assertRaises(UserError):
            self.env["atlas.report.template"].editor_create(
                THEME_PROFILE_CODE, "sale.report_saleorder", "Tema no permitido"
            )
        with self.assertRaises(UserError):
            self.env["atlas.report.template"].editor_create(
                THEME_PROFILE_CODE, "stock.report_package_barcode", "Tema no permitido"
            )
        with self.assertRaises(ValidationError):
            self.env["atlas.report.template"].editor_create(
                THEME_PROFILE_CODE, "reporte.inexistente", "Tema no permitido"
            )

    def test_theme_compiler_generates_css_without_free_input(self):
        """El compilador de tema genera CSS seguro y respeta las opciones."""
        profile = get_profile(THEME_PROFILE_CODE)
        spec = profile.default_spec(PAYMENT_REPORT)
        spec["style"]["accent_color"] = "#123456"
        spec["style"]["compact"] = True
        for section in spec["sections"]:
            if section["key"] == "theme":
                section["options"].update(
                    {
                        "styled_tables": False,
                        "accent_headings": False,
                        "highlight_totals": False,
                        "uppercase_titles": False,
                    }
                )
        normalized, arch, _hash = compile_spec(THEME_PROFILE_CODE, PAYMENT_REPORT, spec)
        self.assertEqual(normalized["style"]["accent_color"], "#123456")
        self.assertIn("font-family:", arch)
        self.assertIn("padding-top: 3px", arch)
        self.assertIn("border-color: #d1d5db", arch)
        # Con todas las opciones de acento desactivadas el acento no se usa.
        self.assertNotIn("#123456", arch)
        self.assertNotIn("table.table thead th", arch)
        self.assertNotIn("text-transform: uppercase", arch)
        self.assertNotIn("<", arch)
        for section in spec["sections"]:
            if section["key"] == "theme":
                section["options"]["accent_headings"] = True
                section["options"]["styled_tables"] = True
                section["options"]["highlight_totals"] = True
                section["options"]["uppercase_titles"] = True
        _normalized, arch_on, _hash_on = compile_spec(THEME_PROFILE_CODE, PAYMENT_REPORT, spec)
        self.assertIn("#123456", arch_on)
        self.assertIn("table.table thead th", arch_on)
        self.assertIn("text-transform: uppercase", arch_on)
        spec["style"]["accent_color"] = "red; } </style><script>alert(1)</script>"
        with self.assertRaises(ValidationError):
            compile_spec(THEME_PROFILE_CODE, PAYMENT_REPORT, spec)

    def test_theme_create_save_publish_and_render_original_report(self):
        """Publicar un tema inyecta CSS en el reporte original sin reemplazarlo."""
        payment = self._make_payment()
        baseline = self._render_html(PAYMENT_ACTION, payment)
        self.assertNotIn("atlas-report-theme", baseline)
        self.assertIn(self.partner_a.name, baseline)
        payload = self.env["atlas.report.template"].editor_create(
            THEME_PROFILE_CODE, PAYMENT_REPORT, "Tema recibo de pago"
        )
        template = self.env["atlas.report.template"].browse(payload["id"])
        self.assertTrue(payload["theme_mode"])
        self.assertFalse(payload["client_side"])
        self.assertTrue(payload["preview_ref"])
        self.assertFalse(template.preview_view_id)
        self.assertTrue(template.preview_action_id)
        self.assertFalse(template.published_action_id)
        self.assertTrue(template.preview_action_id.name.startswith("Atlas Formatos (preview)"))
        self.assertEqual(template.preview_action_id.report_name, PAYMENT_REPORT)
        self.assertTrue(payload["records"])
        spec = payload["spec"]
        spec["style"]["accent_color"] = "#aa3366"
        for section in spec["sections"]:
            if section["key"] == "theme":
                section["options"].update(
                    {
                        "styled_tables": True,
                        "accent_headings": True,
                        "highlight_totals": True,
                        "uppercase_titles": True,
                    }
                )
        payload = template.editor_save(spec)
        preview_html = self._render_html(payload["preview_ref"], payment)
        self.assertIn('id="atlas-report-theme"', preview_html)
        self.assertIn("#aa3366", preview_html)
        self.assertIn("text-transform: uppercase", preview_html)
        self.assertIn(self.partner_a.name, preview_html)
        # Antes de publicar, producción sigue siendo el reporte original.
        self.assertNotIn("atlas-report-theme", self._render_html(PAYMENT_ACTION, payment))
        payload = template.action_publish(test_res_id=payment.id, note="Tema v1")
        self.assertEqual(payload["state"], "published")
        self.assertEqual(payload["version"], 1)
        self.assertFalse(template.published_view_id)
        self.assertTrue(template.published_action_id)
        self.assertEqual(template.published_action_id.report_name, PAYMENT_REPORT)
        html = self._render_html(PAYMENT_ACTION, payment)
        self.assertIn('id="atlas-report-theme"', html)
        self.assertIn("#aa3366", html)
        self.assertIn(self.partner_a.name, html)
        self.assertIn("Payment Receipt", html)
        self.assertLess(html.find('id="atlas-report-theme"'), html.lower().find("</head>"))

    def test_theme_editing_does_not_affect_production_until_publish(self):
        """Editar un tema publicado cambia solo la vista previa hasta publicar."""
        payment = self._make_payment()
        template = self._make_theme(accent="#aa3366")
        template.action_publish(test_res_id=payment.id)
        spec = template.spec
        spec["style"]["accent_color"] = "#112233"
        payload = template.editor_save(spec)
        self.assertTrue(template.has_unpublished_changes)
        preview = self._render_html(payload["preview_ref"], payment)
        self.assertIn("#112233", preview)
        production = self._render_html(PAYMENT_ACTION, payment)
        self.assertIn("#aa3366", production)
        self.assertNotIn("#112233", production)
        template.action_publish(test_res_id=payment.id, note="Tema v2")
        production = self._render_html(PAYMENT_ACTION, payment)
        self.assertIn("#112233", production)
        self.assertNotIn("#aa3366", production)
        template.action_archive()
        archived = self._render_html(PAYMENT_ACTION, payment)
        self.assertNotIn("atlas-report-theme", archived)
        self.assertIn(self.partner_a.name, archived)
        template.action_unarchive()
        self.assertIn("#112233", self._render_html(PAYMENT_ACTION, payment))

    def test_theme_priority_and_fallback(self):
        """Entre temas publicados gana la prioridad y al archivar se usa el siguiente."""
        payment = self._make_payment()
        low = self._make_theme(name="Tema bajo", accent="#111111", priority=10)
        high = self._make_theme(name="Tema alto", accent="#222222", priority=50)
        low.action_publish(test_res_id=payment.id)
        high.action_publish(test_res_id=payment.id)
        html = self._render_html(PAYMENT_ACTION, payment)
        self.assertIn("#222222", html)
        self.assertNotIn("#111111", html)
        high.action_archive()
        html = self._render_html(PAYMENT_ACTION, payment)
        self.assertIn("#111111", html)
        self.assertNotIn("#222222", html)
        low.action_archive()
        self.assertNotIn("atlas-report-theme", self._render_html(PAYMENT_ACTION, payment))

    def test_theme_publish_requires_real_document(self):
        """No se publica un tema sin un documento real del modelo original."""
        template = self._make_theme()
        with self.assertRaises(UserError):
            template.action_publish()
        self.assertEqual(template.state, "draft")
        self.assertFalse(template.version_ids)

    def test_theme_duplicate_load_version_and_delete_clean_actions(self):
        """Duplicar, cargar versión y eliminar limpian las acciones técnicas del tema."""
        payment = self._make_payment()
        template = self._make_theme(accent="#aa3366")
        template.action_publish(test_res_id=payment.id)
        version_one = template.version_ids
        template.editor_save(
            {**template.spec, "style": {**template.spec["style"], "accent_color": "#445566"}}
        )
        template.action_publish(test_res_id=payment.id)
        payload = template.action_duplicate()
        duplicate = self.env["atlas.report.template"].browse(payload["id"])
        self.assertEqual(duplicate.state, "draft")
        self.assertEqual(duplicate.variant, PAYMENT_REPORT)
        self.assertTrue(duplicate.preview_action_id)
        self.assertFalse(duplicate.preview_view_id)
        payload = template.action_load_version(version_one.id)
        self.assertEqual(payload["spec"]["style"]["accent_color"], "#aa3366")
        self.assertIn("#445566", self._render_html(PAYMENT_ACTION, payment))
        template.action_publish(test_res_id=payment.id, note="Rollback tema")
        self.assertIn("#aa3366", self._render_html(PAYMENT_ACTION, payment))
        preview_action = template.preview_action_id
        published_action = template.published_action_id
        template.action_archive()
        template.unlink()
        self.assertFalse(preview_action.exists())
        self.assertFalse(published_action.exists())
        self.assertNotIn("atlas-report-theme", self._render_html(PAYMENT_ACTION, payment))
        self.assertTrue(duplicate.exists())
