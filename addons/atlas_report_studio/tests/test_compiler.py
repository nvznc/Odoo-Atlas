"""Pruebas unitarias del compilador seguro de formatos."""

from lxml import etree
from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, tagged

from ..services.compiler import compile_spec, normalize_spec
from ..services.profiles import get_profile


@tagged("post_install", "-at_install")
class TestAtlasReportCompiler(TransactionCase):
    """Valida perfiles, normalización, compilación y límites de seguridad."""

    def test_default_specs_are_valid_for_all_server_profiles(self):
        """Cada perfil de servidor genera una especificación y un XML válidos."""
        cases = [
            ("account.invoice", ["out_invoice", "in_invoice", "out_refund", "in_refund"]),
            ("sale.order", ["quotation", "order", "proforma"]),
            ("purchase.order", ["rfq", "po"]),
            ("purchase.quotation", ["short"]),
            ("stock.delivery", ["delivery", "receipt"]),
            ("stock.picking", ["operations"]),
            ("stock.return", ["return"]),
            ("stock.inventory", ["count"]),
            ("account.payment", ["inbound", "outbound"]),
            ("account.statement", ["bank", "cash"]),
            ("mrp.production", ["manufacturing"]),
            ("mrp.workorder", ["workorder"]),
            ("mrp.bom", ["overview"]),
            ("mrp.mo_overview", ["overview"]),
            ("point_of_sale.sale_details", ["details"]),
        ]
        for profile_code, variants in cases:
            profile = get_profile(profile_code)
            for variant in variants:
                spec = profile.default_spec(variant)
                normalized, arch, arch_hash = compile_spec(profile_code, variant, spec)
                self.assertEqual(normalized["schema"], 1)
                self.assertEqual(normalized["title"], profile.get_variant(variant)["title"])
                self.assertTrue(arch_hash)
                self.assertEqual(len(arch_hash), 64)
                etree.fromstring(arch.encode("utf-8"))
                self.assertNotIn("t-raw", arch)
                self.assertNotIn("t-js", arch)

    def test_invalid_color_is_rejected(self):
        """Los colores solo aceptan hexadecimal #RRGGBB."""
        profile = get_profile("account.invoice")
        spec = profile.default_spec("out_invoice")
        spec["style"]["accent_color"] = "red; background:url(javascript:alert(1))"
        with self.assertRaises(ValidationError):
            compile_spec("account.invoice", "out_invoice", spec)

    def test_invalid_font_is_rejected(self):
        """La tipografía debe pertenecer a la lista blanca."""
        profile = get_profile("sale.order")
        spec = profile.default_spec("quotation")
        spec["style"]["font_family"] = "Comic Sans; } body { display:none"
        with self.assertRaises(ValidationError):
            compile_spec("sale.order", "quotation", spec)

    def test_invalid_font_size_is_rejected(self):
        """El tamaño de letra debe estar entre 8 y 16."""
        profile = get_profile("purchase.order")
        spec = profile.default_spec("po")
        spec["style"]["font_size"] = 40
        with self.assertRaises(ValidationError):
            compile_spec("purchase.order", "po", spec)

    def test_unknown_section_is_rejected(self):
        """No se pueden inyectar secciones ajenas al contrato del perfil."""
        profile = get_profile("account.invoice")
        spec = profile.default_spec("out_invoice")
        spec["sections"].append({"key": "raw_html", "enabled": True, "options": {}})
        with self.assertRaises(ValidationError):
            compile_spec("account.invoice", "out_invoice", spec)

    def test_duplicate_section_is_rejected(self):
        """Una sección no puede aparecer dos veces."""
        profile = get_profile("account.invoice")
        spec = profile.default_spec("out_invoice")
        spec["sections"].append({"key": "header", "enabled": True, "options": {}})
        with self.assertRaises(ValidationError):
            compile_spec("account.invoice", "out_invoice", spec)

    def test_missing_sections_are_disabled(self):
        """Las secciones omitidas se agregan deshabilitadas para no activar bloques."""
        spec = normalize_spec(
            "account.invoice", "out_invoice", {"title": "Factura", "sections": []}
        )
        self.assertTrue(spec["sections"])
        self.assertTrue(all(not section["enabled"] for section in spec["sections"]))

    def test_labels_are_escaped_in_compiled_xml(self):
        """Las etiquetas de usuario se escapan y no se interpretan como XML/QWeb."""
        profile = get_profile("sale.order")
        spec = profile.default_spec("quotation")
        spec["labels"]["partner"] = "<script>alert(1)</script> & Cliente"
        normalized, arch, _arch_hash = compile_spec("sale.order", "quotation", spec)
        self.assertEqual(normalized["labels"]["partner"], "<script>alert(1)</script> & Cliente")
        self.assertNotIn("<script>alert(1)</script>", arch)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt; &amp; Cliente", arch)
        etree.fromstring(arch.encode("utf-8"))

    def test_custom_text_is_escaped(self):
        """El texto adicional se escapa y conserva saltos de línea como texto."""
        profile = get_profile("purchase.order")
        spec = profile.default_spec("rfq")
        for section in spec["sections"]:
            if section["key"] == "custom":
                section["options"]["text"] = "Línea 1\n<b>Línea 2</b> & más"
        _normalized, arch, _hash = compile_spec("purchase.order", "rfq", spec)
        self.assertNotIn("<b>Línea 2</b>", arch)
        self.assertIn("&lt;b&gt;Línea 2&lt;/b&gt; &amp; más", arch)

    def test_section_order_changes_compiled_xml(self):
        """El orden de las secciones define el orden del XML compilado."""
        profile = get_profile("account.invoice")
        spec = profile.default_spec("out_invoice")
        _norm, arch_a, hash_a = compile_spec("account.invoice", "out_invoice", spec)
        keys = [section["key"] for section in spec["sections"]]
        first = keys.index("parties")
        last = keys.index("notes")
        spec["sections"][first], spec["sections"][last] = (
            spec["sections"][last],
            spec["sections"][first],
        )
        _norm, arch_b, hash_b = compile_spec("account.invoice", "out_invoice", spec)
        self.assertNotEqual(hash_a, hash_b)
        self.assertLess(arch_a.index("atlas-section-parties"), arch_a.index("atlas-section-notes"))
        self.assertGreater(
            arch_b.index("atlas-section-parties"), arch_b.index("atlas-section-notes")
        )

    def test_unknown_profile_or_variant_is_rejected(self):
        """Perfil o variante inexistentes producen error de validación."""
        with self.assertRaises(UserError):
            compile_spec("no.existe", "x", {})
        with self.assertRaises(ValidationError):
            compile_spec("account.invoice", "variante_falsa", {"title": "X"})

    def test_too_long_title_is_rejected(self):
        """El título tiene un límite de longitud."""
        profile = get_profile("account.invoice")
        spec = profile.default_spec("out_invoice")
        spec["title"] = "X" * 200
        with self.assertRaises(ValidationError):
            compile_spec("account.invoice", "out_invoice", spec)
