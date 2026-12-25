"""Pruebas del ciclo de vida de formatos y resolución en el render."""

from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import AtlasReportCommon

INVOICE_ACTION = "account.account_invoices"


@tagged("post_install", "-at_install")
class TestAtlasReportLifecycle(AtlasReportCommon):
    """Publicación, versiones, rollback, prioridad, archivo y borrado."""

    def test_publish_customer_invoice_and_render_with_original_action(self):
        """Una factura publicada se renderiza desde la acción original de Odoo."""
        invoice = self._make_invoice("out_invoice")
        template = self._make_template("account.invoice", "out_invoice", title="FACTURA ATLAS")
        core_html = self._render_html(INVOICE_ACTION, invoice)
        self.assertNotIn("FACTURA ATLAS", core_html)
        payload = template.action_publish(test_res_id=invoice.id, note="Versión inicial")
        self.assertEqual(payload["state"], "published")
        self.assertEqual(payload["version"], 1)
        self.assertFalse(payload["has_unpublished_changes"])
        self.assertTrue(template.published_action_id)
        self.assertTrue(template.published_view_id)
        self.assertEqual(len(template.version_ids), 1)
        html = self._render_html(INVOICE_ACTION, invoice)
        self.assertIn("FACTURA ATLAS", html)
        self.assertIn(invoice.name, html)
        self.assertIn(self.partner_a.name, html)
        self.assertIn("Servicio Atlas", html)
        self.assertIn("ATLAS-SERV", html)
        version = template.version_ids
        self.assertTrue(version.render_ok)
        self.assertEqual(version.created_by_id, self.env.user)

    def test_dynamic_title_uses_original_document_name(self):
        """El título del formato y el número provienen del movimiento contable."""
        invoice = self._make_invoice("in_invoice")
        template = self._make_template(
            "account.invoice", "in_invoice", title="FACTURA PROVEEDOR ATLAS"
        )
        template.action_publish(test_res_id=invoice.id)
        html = self._render_html("account.account_invoices_without_payment", invoice)
        self.assertIn("FACTURA PROVEEDOR ATLAS", html)
        self.assertIn(invoice.name, html)
        self.assertIn(self.company.vat or self.company.name, html)

    def test_published_template_serves_published_version_while_draft_changes(self):
        """Editar un formato publicado no cambia producción hasta publicar."""
        invoice = self._make_invoice("out_invoice")
        template = self._make_template("account.invoice", "out_invoice", title="FACTURA V1")
        template.action_publish(test_res_id=invoice.id)
        spec_v2 = self._default_spec("account.invoice", "out_invoice", "FACTURA V2")
        payload = template.editor_save(spec_v2)
        self.assertEqual(payload["state"], "published")
        self.assertEqual(payload["version"], 1)
        self.assertTrue(payload["has_unpublished_changes"])
        self.assertIn("FACTURA V1", self._render_html(INVOICE_ACTION, invoice))
        self.assertNotIn("FACTURA V2", self._render_html(INVOICE_ACTION, invoice))
        payload = template.action_publish(test_res_id=invoice.id, note="Versión 2")
        self.assertEqual(payload["version"], 2)
        self.assertFalse(payload["has_unpublished_changes"])
        self.assertIn("FACTURA V2", self._render_html(INVOICE_ACTION, invoice))
        self.assertNotIn("FACTURA V1", self._render_html(INVOICE_ACTION, invoice))

    def test_load_previous_version_as_draft_and_republish(self):
        """Cargar una versión histórica no toca producción hasta publicarla."""
        invoice = self._make_invoice("out_invoice")
        template = self._make_template("account.invoice", "out_invoice", title="FACTURA V1")
        template.action_publish(test_res_id=invoice.id)
        version_one = template.version_ids
        template.editor_save(self._default_spec("account.invoice", "out_invoice", "FACTURA V2"))
        template.action_publish(test_res_id=invoice.id)
        self.assertIn("FACTURA V2", self._render_html(INVOICE_ACTION, invoice))
        payload = template.action_load_version(version_one.id)
        self.assertEqual(payload["spec"]["title"], "FACTURA V1")
        self.assertEqual(payload["state"], "published")
        self.assertTrue(payload["has_unpublished_changes"])
        self.assertIn("FACTURA V2", self._render_html(INVOICE_ACTION, invoice))
        payload = template.action_publish(test_res_id=invoice.id, note="Rollback a V1")
        self.assertEqual(payload["version"], 3)
        self.assertIn("FACTURA V1", self._render_html(INVOICE_ACTION, invoice))
        self.assertNotIn("FACTURA V2", self._render_html(INVOICE_ACTION, invoice))

    def test_editor_save_detects_concurrent_change(self):
        """Un guardado con un hash de trabajo obsoleto se rechaza sin pisar cambios."""
        template = self._make_template("sale.order", "quotation", title="ORIGINAL")
        base_hash = template.working_hash
        first = self._default_spec("sale.order", "quotation", "PRIMERO")
        payload = template.editor_save(first, expected_hash=base_hash)
        self.assertEqual(payload["spec"]["title"], "PRIMERO")
        stale_hash = base_hash
        second = self._default_spec("sale.order", "quotation", "SEGUNDO")
        with self.assertRaises(UserError):
            template.editor_save(second, expected_hash=stale_hash)
        self.assertEqual(template.spec["title"], "PRIMERO")

    def test_publish_without_changes_is_rejected(self):
        """No se crea una versión nueva si no hay cambios pendientes."""
        invoice = self._make_invoice("out_invoice")
        template = self._make_template("account.invoice", "out_invoice")
        template.action_publish(test_res_id=invoice.id)
        with self.assertRaises(UserError):
            template.action_publish(test_res_id=invoice.id)

    def test_publish_requires_matching_document(self):
        """No se publica sin un documento real de la variante y compañía."""
        self._make_invoice("in_invoice")
        template = self._make_template("account.invoice", "out_invoice")
        with self.assertRaises(UserError):
            template.action_publish()
        wrong_doc = self.env["account.move"].search([("move_type", "=", "in_invoice")], limit=1)
        with self.assertRaises(UserError):
            template.action_publish(test_res_id=wrong_doc.id)
        self.assertEqual(template.state, "draft")
        self.assertFalse(template.version_ids)

    def test_publish_validation_failure_rolls_back_artifacts(self):
        """Un fallo de render en publicación no deja versión ni vista publicada."""
        invoice = self._make_invoice("out_invoice")
        template = self._make_template("account.invoice", "out_invoice", title="FACTURA V1")
        template.action_publish(test_res_id=invoice.id)
        template.editor_save(self._default_spec("account.invoice", "out_invoice", "FACTURA ROTA"))
        published_view = template.published_view_id
        old_arch = published_view.arch
        old_action = template.published_action_id
        original_sync = type(template)._sync_published_artifacts

        def broken_sync(record):
            original_sync(record)
            record.published_action_id.sudo().write({"report_name": "no.existe.plantilla"})

        with patch.object(type(template), "_sync_published_artifacts", broken_sync):
            with self.assertRaises(UserError):
                template.action_publish(test_res_id=invoice.id)
        template.invalidate_recordset()
        self.assertEqual(template.version_ids.mapped("version"), [1])
        self.assertEqual(template.published_action_id, old_action)
        self.assertEqual(template.published_view_id.arch, old_arch)
        self.assertEqual(
            template.published_action_id.sudo().report_name,
            f"atlas_report_studio.atlas_published_view_{template.id}",
        )
        # El título de producción sigue siendo el de la versión 1.
        self.assertIn("FACTURA V1", self._render_html(INVOICE_ACTION, invoice))

    def test_variants_do_not_cross_and_multi_document_batches_fall_back(self):
        """Cada variante usa su formato; lotes mezclados vuelven al reporte original."""
        invoice = self._make_invoice("out_invoice")
        refund = self._make_invoice("out_refund")
        invoice_template = self._make_template(
            "account.invoice", "out_invoice", title="FACTURA ATLAS"
        )
        invoice_template.action_publish(test_res_id=invoice.id)
        self.assertIn("FACTURA ATLAS", self._render_html(INVOICE_ACTION, invoice))
        self.assertNotIn("FACTURA ATLAS", self._render_html(INVOICE_ACTION, refund))
        refund_template = self._make_template(
            "account.invoice", "out_refund", title="NOTA CREDITO ATLAS"
        )
        refund_template.action_publish(test_res_id=refund.id)
        self.assertIn("NOTA CREDITO ATLAS", self._render_html(INVOICE_ACTION, refund))
        mixed = self._render_html(INVOICE_ACTION, invoice + refund)
        self.assertNotIn("FACTURA ATLAS", mixed)
        self.assertNotIn("NOTA CREDITO ATLAS", mixed)

    def test_archive_falls_back_and_unarchive_restores(self):
        """Archivar devuelve el formato original; reactivar restaura el publicado."""
        invoice = self._make_invoice("out_invoice")
        template = self._make_template("account.invoice", "out_invoice", title="FACTURA ATLAS")
        template.action_publish(test_res_id=invoice.id)
        self.assertIn("FACTURA ATLAS", self._render_html(INVOICE_ACTION, invoice))
        template.action_archive()
        self.assertEqual(template.state, "archived")
        self.assertFalse(template.active)
        self.assertNotIn("FACTURA ATLAS", self._render_html(INVOICE_ACTION, invoice))
        template.action_unarchive()
        self.assertEqual(template.state, "published")
        self.assertTrue(template.active)
        self.assertIn("FACTURA ATLAS", self._render_html(INVOICE_ACTION, invoice))

    def test_priority_and_company_isolation(self):
        """Gana la prioridad más alta dentro de la compañía del documento."""
        invoice = self._make_invoice("out_invoice")
        low = self._make_template(
            "account.invoice", "out_invoice", title="FACTURA PRIORIDAD BAJA", priority=10
        )
        high = self._make_template(
            "account.invoice", "out_invoice", title="FACTURA PRIORIDAD ALTA", priority=50
        )
        other_company = self.env["res.company"].create({"name": "Otra Compañía"})
        foreign = self._make_template(
            "account.invoice",
            "out_invoice",
            title="FACTURA OTRA COMPAÑIA",
            priority=999,
            company=other_company,
        )
        low.action_publish(test_res_id=invoice.id)
        high.action_publish(test_res_id=invoice.id)
        # La compañía ajena no tiene documentos en esta prueba: se fuerza su publicación
        # para comprobar que el resolutor nunca la elige para un documento de otra compañía.
        foreign._sync_published_artifacts()
        self.env["atlas.report.version"].sudo().create(
            {
                "template_id": foreign.id,
                "company_id": other_company.id,
                "version": 1,
                "name": foreign.name,
                "title": foreign.spec["title"],
                "spec": foreign.spec,
                "compiled_arch": foreign.working_arch,
                "compiled_hash": foreign.working_hash,
                "render_ok": True,
            }
        )
        foreign._internal_write(
            {
                "state": "published",
                "active": True,
                "version": 1,
                "published_arch": foreign.working_arch,
                "published_spec": foreign.spec,
                "published_hash": foreign.working_hash,
                "published_at": fields.Datetime.now(),
                "published_by_id": self.env.user.id,
            }
        )
        html = self._render_html(INVOICE_ACTION, invoice)
        self.assertIn("FACTURA PRIORIDAD ALTA", html)
        self.assertNotIn("FACTURA PRIORIDAD BAJA", html)
        self.assertNotIn("FACTURA OTRA COMPAÑIA", html)
        high.action_archive()
        html = self._render_html(INVOICE_ACTION, invoice)
        self.assertIn("FACTURA PRIORIDAD BAJA", html)
        self.assertNotIn("FACTURA OTRA COMPAÑIA", html)

    def test_duplicate_and_delete_clean_generated_artifacts(self):
        """Duplicar crea un borrador independiente y borrar limpia artefactos."""
        invoice = self._make_invoice("out_invoice")
        template = self._make_template("account.invoice", "out_invoice", title="FACTURA ORIGINAL")
        template.action_publish(test_res_id=invoice.id)
        payload = template.action_duplicate()
        duplicate = self.env["atlas.report.template"].browse(payload["id"])
        self.assertEqual(duplicate.state, "draft")
        self.assertEqual(duplicate.version, 0)
        self.assertEqual(duplicate.spec["title"], "FACTURA ORIGINAL")
        self.assertIn("copia", duplicate.name)
        self.assertNotEqual(duplicate.preview_view_id, template.preview_view_id)
        with self.assertRaises(UserError):
            template.unlink()
        preview_view = template.preview_view_id
        published_view = template.published_view_id
        published_action = template.published_action_id
        preview_action = template.preview_action_id
        template.action_archive()
        template.unlink()
        self.assertFalse(preview_view.exists())
        self.assertFalse(published_view.exists())
        self.assertFalse(published_action.exists())
        self.assertFalse(preview_action.exists())
        self.assertFalse(
            self.env["ir.model.data"]
            .sudo()
            .search(
                [
                    ("module", "=", "atlas_report_studio"),
                    ("name", "like", f"%_{template.id}"),
                ]
            )
        )
        # El reporte original sigue funcionando tras eliminar el formato.
        self.assertIn(invoice.name, self._render_html(INVOICE_ACTION, invoice))
        self.assertTrue(duplicate.exists())

    def test_editor_bootstrap_catalog_and_available_profiles(self):
        """El bootstrap incluye catálogo, perfiles disponibles y el formato creado."""
        template = self._make_template("sale.order", "quotation")
        data = self.env["atlas.report.template"].editor_bootstrap(template.id)
        self.assertEqual(data["selected"]["id"], template.id)
        codes = {profile["code"] for profile in data["profiles"]}
        self.assertTrue(
            {"account.invoice", "sale.order", "purchase.order", "purchase.quotation"}.issubset(
                codes
            )
        )
        certified = [item for item in data["catalog"] if item["certified"]]
        self.assertTrue(certified)
        self.assertTrue(any(item["report_name"] == "sale.report_saleorder" for item in certified))
        self.assertTrue(data["paperformats"])

    def test_brand_new_template_has_preview_artifacts_only(self):
        """Un borrador tiene vista previa, pero no acción publicada ni versión."""
        template = self._make_template("sale.order", "quotation")
        self.assertTrue(template.preview_view_id)
        self.assertTrue(template.preview_action_id)
        self.assertFalse(template.published_view_id)
        self.assertFalse(template.published_action_id)
        self.assertEqual(template.version, 0)
        payload = template._editor_payload()
        self.assertTrue(payload["preview_ref"].startswith("atlas_report_studio."))
        self.assertFalse(payload["published_ref"])
        self.assertTrue(payload["has_compiled_preview"])

    def test_preview_action_renders_working_draft_without_affecting_production(self):
        """La acción de vista previa usa el borrador; producción sigue en la versión publicada."""
        invoice = self._make_invoice("out_invoice")
        template = self._make_template(
            "account.invoice", "out_invoice", title="BORRADOR VISTA PREVIA"
        )
        preview_ref = template._editor_payload()["preview_ref"]
        preview_html = self._render_html(preview_ref, invoice)
        self.assertIn("BORRADOR VISTA PREVIA", preview_html)
        self.assertNotIn("BORRADOR VISTA PREVIA", self._render_html(INVOICE_ACTION, invoice))
        template.action_publish(test_res_id=invoice.id)
        template.editor_save(
            self._default_spec("account.invoice", "out_invoice", "SEGUNDO BORRADOR")
        )
        preview_ref = template._editor_payload()["preview_ref"]
        self.assertIn("SEGUNDO BORRADOR", self._render_html(preview_ref, invoice))
        self.assertIn("BORRADOR VISTA PREVIA", self._render_html(INVOICE_ACTION, invoice))
        self.assertNotIn("SEGUNDO BORRADOR", self._render_html(INVOICE_ACTION, invoice))
