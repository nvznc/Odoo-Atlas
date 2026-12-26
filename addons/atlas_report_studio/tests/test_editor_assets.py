"""Pruebas de compilación de los assets del editor."""

from pathlib import Path

import sass
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestAtlasReportEditorAssets(TransactionCase):
    """Evita que un error SCSS deje el editor sin estilos en producción."""

    def test_editor_scss_compiles_without_css_fallback(self):
        """El SCSS del editor compila y genera los estilos de menú y explorador."""
        source = Path(__file__).resolve().parents[1] / "static/src/editor/report_editor.scss"
        css = sass.compile(string=source.read_text(encoding="utf-8"))
        self.assertIn(".o_atlas_report_studio .o_atlas_rs_menubar", css)
        self.assertIn(".o_atlas_report_studio .o_atlas_rs_explorer_node", css)
        self.assertIn(".o_atlas_report_studio .o_atlas_rs_ribbon", css)
        self.assertNotIn("css_error_message", css)
