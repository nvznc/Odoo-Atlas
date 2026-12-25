"""Pruebas de permisos, multi-compañía y auditoría de Atlas Formatos."""

from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged

from ..services.profiles import get_profile


@tagged("post_install", "-at_install")
class TestAtlasReportSecurity(TransactionCase):
    """Verifica grupo diseñador, reglas por compañía e inmutabilidad."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.company_a = cls.env.company
        cls.company_b = cls.env["res.company"].create({"name": "Compañía B Atlas"})
        group_user = cls.env.ref("base.group_user")
        group_designer = cls.env.ref("atlas_report_studio.group_report_designer")
        cls.user_plain = cls.env["res.users"].create(
            {
                "name": "Usuario normal Atlas",
                "login": "atlas_plain_user",
                "email": "plain@example.com",
                "company_id": cls.company_a.id,
                "company_ids": [(6, 0, [cls.company_a.id])],
                "group_ids": [(6, 0, [group_user.id])],
            }
        )
        cls.user_designer = cls.env["res.users"].create(
            {
                "name": "Diseñador Atlas",
                "login": "atlas_designer_user",
                "email": "designer@example.com",
                "company_id": cls.company_a.id,
                "company_ids": [(6, 0, [cls.company_a.id])],
                "group_ids": [(6, 0, [group_user.id, group_designer.id])],
            }
        )
        cls.template_a = cls.env["atlas.report.template"].create(
            {
                "name": "Factura A",
                "profile": "account.invoice",
                "variant": "out_invoice",
                "company_id": cls.company_a.id,
                "priority": 10,
                "spec": get_profile("account.invoice").default_spec("out_invoice"),
            }
        )
        cls.template_b = cls.env["atlas.report.template"].create(
            {
                "name": "Factura B",
                "profile": "account.invoice",
                "variant": "out_invoice",
                "company_id": cls.company_b.id,
                "priority": 99,
                "spec": get_profile("account.invoice").default_spec("out_invoice"),
            }
        )

    def test_plain_user_cannot_use_editor(self):
        """Un usuario interno sin el grupo diseñador no accede al editor."""
        with self.assertRaises(AccessError):
            self.env["atlas.report.template"].with_user(self.user_plain).editor_bootstrap()
        with self.assertRaises(AccessError):
            self.env["atlas.report.template"].with_user(self.user_plain).search([])

    def test_plain_user_cannot_write_audit_log(self):
        """La auditoría no es accesible ni escribible por usuarios normales."""
        Audit = self.env["atlas.report.audit.log"].with_user(self.user_plain)
        with self.assertRaises(AccessError):
            Audit.search([])
        with self.assertRaises(AccessError):
            Audit.log_event("update", template=self.template_a)

    def test_designer_sees_only_own_company(self):
        """El diseñador solo ve plantillas de las compañías permitidas."""
        visible = (
            self.env["atlas.report.template"]
            .with_user(self.user_designer)
            .search([("id", "in", [self.template_a.id, self.template_b.id])])
        )
        self.assertEqual(visible.ids, self.template_a.ids)

    def test_designer_can_bootstrap_and_save(self):
        """El diseñador autorizado puede abrir el editor y guardar un borrador."""
        Template = self.env["atlas.report.template"].with_user(self.user_designer)
        data = Template.editor_bootstrap(self.template_a.id)
        self.assertEqual(data["selected"]["id"], self.template_a.id)
        self.assertTrue(data["profiles"])
        spec = data["selected"]["spec"]
        spec["title"] = "Factura editada por diseñador"
        payload = Template.browse(self.template_a.id).editor_save(spec)
        self.assertEqual(payload["spec"]["title"], "Factura editada por diseñador")

    def test_designer_cannot_modify_generated_fields(self):
        """Los campos generados y estructurales están protegidos contra RPC directo."""
        template = self.template_a.with_user(self.user_designer)
        with self.assertRaises(AccessError):
            template.write({"working_hash": "falso"})
        with self.assertRaises(UserError):
            template.write({"profile": "sale.order"})

    def test_audit_log_is_read_only_for_designer(self):
        """El diseñador puede leer la auditoría pero no alterarla."""
        Audit = self.env["atlas.report.audit.log"].with_user(self.user_designer)
        log = Audit.search([("template_id", "=", self.template_a.id)], limit=1)
        self.assertTrue(log)
        with self.assertRaises(AccessError):
            log.write({"action": "delete"})
        with self.assertRaises(AccessError):
            log.unlink()

    def test_create_and_update_generate_audit_events(self):
        """Crear y guardar dejan eventos de auditoría con hashes."""
        Audit = self.env["atlas.report.audit.log"].sudo()
        events = Audit.search([("template_id", "=", self.template_a.id)], order="id")
        self.assertIn("create", events.mapped("action"))
        before = len(events)
        spec = get_profile("account.invoice").default_spec("out_invoice")
        spec["title"] = "Otro título"
        self.template_a.editor_save(spec)
        events = Audit.search([("template_id", "=", self.template_a.id)], order="id")
        self.assertEqual(len(events), before + 1)
        self.assertEqual(events[-1].action, "update")
        self.assertTrue(events[-1].before_hash)
        self.assertTrue(events[-1].after_hash)
        self.assertNotEqual(events[-1].before_hash, events[-1].after_hash)

    def test_cannot_create_for_unknown_profile(self):
        """No se crean plantillas con perfiles o variantes inexistentes."""
        with self.assertRaises(UserError):
            self.env["atlas.report.template"].create(
                {
                    "name": "Inválido",
                    "profile": "no.existe",
                    "variant": "x",
                    "company_id": self.company_a.id,
                }
            )
