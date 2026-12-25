"""Pruebas del perfil de ticket POS no fiscal de Atlas Formatos."""

from odoo.addons.atlas_report_studio.tests.common import AtlasReportCommon
from odoo.exceptions import ValidationError
from odoo.tests import tagged

PROFILE = "pos.receipt"
VARIANT = "receipt"


@tagged("post_install", "-at_install")
class TestAtlasReportPosProfile(AtlasReportCommon):
    """Valida especificación, publicación, entrega al POS y vista previa."""

    def _make_pos_spec(
        self,
        *,
        title="¡Gracias por su compra!",
        subtitle="",
        footer="",
        powered=True,
        accent="#112233",
        header_enabled=True,
        footer_enabled=True,
    ):
        """Construye una especificación POS con los ajustes indicados."""
        spec = self._default_spec(PROFILE, VARIANT)
        spec["style"]["accent_color"] = accent
        for section in spec["sections"]:
            if section["key"] == "header":
                section["enabled"] = header_enabled
                section["options"]["title_text"] = title
                section["options"]["subtitle_text"] = subtitle
            if section["key"] == "footer":
                section["enabled"] = footer_enabled
                section["options"]["footer_text"] = footer
                section["options"]["show_powered_by"] = powered
        return spec

    def _make_pos_template(self, name="Ticket POS Atlas", **spec_kwargs):
        """Crea una plantilla POS en borrador."""
        return self._make_template(
            PROFILE, VARIANT, name=name, spec=self._make_pos_spec(**spec_kwargs)
        )

    def _make_pos_config(self, name="POS Atlas"):
        """Crea una configuración POS mínima para probar la entrega del layout."""
        return self.env["pos.config"].create(
            {
                "name": name,
                "company_id": self.company.id,
            }
        )

    def test_pos_profile_is_available_in_editor_bootstrap(self):
        """El perfil POS aparece en el catálogo del editor si point_of_sale está instalado."""
        data = self.env["atlas.report.template"].editor_bootstrap()
        profile = next((item for item in data["profiles"] if item["code"] == PROFILE), None)
        self.assertIsNotNone(profile)
        self.assertTrue(profile["client_side"])
        self.assertFalse(profile["has_pdf"])
        self.assertEqual(profile["variants"][0]["code"], VARIANT)
        section_keys = {section["key"] for section in profile["sections"]}
        self.assertEqual(section_keys, {"header", "footer"})
        self.assertFalse(
            any(
                (item["report_name"] or "").startswith("atlas_report_studio.")
                for item in data["catalog"]
            )
        )

    def test_pos_config_form_exposes_template_selector(self):
        """La ficha del punto de venta muestra el selector de formato Atlas."""
        view = self.env["pos.config"].get_view(view_type="form")
        self.assertIn("atlas_receipt_template_id", view["arch"])

    def test_pos_template_lifecycle_and_layout_delivery(self):
        """Publicar entrega el layout al POS; editar sin publicar no cambia producción."""
        template = self._make_pos_template(
            title="¡Gracias por su compra!",
            subtitle="RIF J-12345678-9",
            footer="Cambios y devoluciones dentro de 24 horas",
            powered=False,
            accent="#112233",
        )
        self.assertTrue(template._editor_payload()["client_side"])
        self.assertFalse(template.preview_view_id)
        self.assertFalse(template.preview_action_id)
        self.assertFalse(template.published_view_id)
        payload = template.action_publish(note="Ticket inicial")
        self.assertEqual(payload["state"], "published")
        self.assertEqual(payload["version"], 1)
        self.assertFalse(payload["has_unpublished_changes"])
        self.assertFalse(template.published_action_id)
        self.assertTrue(template.published_spec)
        config = self._make_pos_config()
        layout = config.get_atlas_receipt_layout()
        self.assertTrue(layout["enabled"])
        self.assertEqual(layout["template_id"], template.id)
        self.assertEqual(layout["version"], 1)
        self.assertTrue(layout["header_enabled"])
        self.assertEqual(layout["title_text"], "¡Gracias por su compra!")
        self.assertEqual(layout["subtitle_text"], "RIF J-12345678-9")
        self.assertTrue(layout["footer_enabled"])
        self.assertEqual(layout["footer_text"], "Cambios y devoluciones dentro de 24 horas")
        self.assertFalse(layout["show_powered_by"])
        self.assertEqual(layout["accent_color"], "#112233")
        # Edición sin publicar: el POS sigue recibiendo la versión publicada.
        draft_spec = self._make_pos_spec(title="TEXTO BORRADOR", footer="PIE BORRADOR")
        template.editor_save(draft_spec)
        self.assertTrue(template.has_unpublished_changes)
        self.assertEqual(config.get_atlas_receipt_layout()["title_text"], "¡Gracias por su compra!")
        template.action_publish(note="Ticket v2")
        layout = config.get_atlas_receipt_layout()
        self.assertEqual(layout["version"], 2)
        self.assertEqual(layout["title_text"], "TEXTO BORRADOR")
        self.assertEqual(layout["footer_text"], "PIE BORRADOR")

    def test_pos_explicit_selection_and_priority_fallback(self):
        """La selección explícita del POS prevalece sobre la prioridad global."""
        low = self._make_pos_template(name="Ticket A", title="TICKET A")
        low.priority = 5
        high = self._make_pos_template(name="Ticket B", title="TICKET B")
        high.priority = 100
        low.action_publish()
        high.action_publish()
        config = self._make_pos_config()
        self.assertEqual(config.get_atlas_receipt_layout()["template_id"], high.id)
        config.write({"atlas_receipt_template_id": low.id})
        self.assertEqual(config.get_atlas_receipt_layout()["template_id"], low.id)
        self.assertEqual(config.get_atlas_receipt_layout()["title_text"], "TICKET A")
        config.write({"atlas_receipt_template_id": False})
        self.assertEqual(config.get_atlas_receipt_layout()["template_id"], high.id)

    def test_pos_archive_returns_disabled_layout(self):
        """Archivar el único formato POS devuelve enabled=False al cliente."""
        template = self._make_pos_template(title="TICKET ARCHIVABLE")
        template.action_publish()
        config = self._make_pos_config()
        self.assertTrue(config.get_atlas_receipt_layout()["enabled"])
        template.action_archive()
        self.assertEqual(config.get_atlas_receipt_layout(), {"enabled": False})
        template.action_unarchive()
        self.assertTrue(config.get_atlas_receipt_layout()["enabled"])
        self.assertEqual(config.get_atlas_receipt_layout()["title_text"], "TICKET ARCHIVABLE")

    def test_pos_preview_html_contains_layout_and_escapes_text(self):
        """La vista previa usa el borrador de trabajo y escapa el texto del usuario."""
        template = self._make_pos_template(
            title="TICKET <b>SEGURO</b>",
            footer="Pie con <script>alert(1)</script>",
            accent="#0a7f5a",
        )
        html = template.get_visual_preview_html()
        self.assertIn("Vista previa de ejemplo", html)
        self.assertIn("TICKET &lt;b&gt;SEGURO&lt;/b&gt;", html)
        self.assertIn("Pie con &lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("#0a7f5a", html)
        self.assertIn("POS/00042", html)

    def test_pos_spec_validation_and_disabled_sections(self):
        """Límites de texto, secciones deshabilitadas y opciones por defecto."""
        template = self._make_template(PROFILE, VARIANT, name="Validación POS")
        spec = self._make_pos_spec(title="X" * 81)
        with self.assertRaises(ValidationError):
            template.editor_save(spec)
        spec = self._make_pos_spec(header_enabled=False, footer_enabled=False)
        template.editor_save(spec)
        template.action_publish()
        config = self._make_pos_config()
        layout = config.get_atlas_receipt_layout()
        self.assertFalse(layout["header_enabled"])
        self.assertFalse(layout["footer_enabled"])
        self.assertTrue(layout["show_powered_by"])
        spec = self._default_spec(PROFILE, VARIANT)
        spec["sections"].append({"key": "lines", "enabled": True, "options": {}})
        with self.assertRaises(ValidationError):
            template.editor_save(spec)
