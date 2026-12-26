"""Modelo principal de formatos documentales de Atlas Formatos."""

from __future__ import annotations

from typing import Any

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from ..services.compiler import compile_spec
from ..services.profiles import (
    MODULE,
    THEME_PROFILE_CODE,
    available_profiles,
    bind_profile,
    get_profile,
    is_theme_eligible_action,
    profile_for_source,
)

DESIGNER_GROUP = "atlas_report_studio.group_report_designer"
STRUCTURAL_FIELDS = frozenset({"profile", "variant", "company_id"})
GENERATED_FIELDS = frozenset(
    {
        "state",
        "version",
        "working_arch",
        "working_hash",
        "published_hash",
        "published_spec",
        "published_at",
        "published_by_id",
        "preview_view_id",
        "preview_action_id",
        "published_view_id",
        "published_action_id",
    }
)


class AtlasReportTemplate(models.Model):
    """Formato visual asociado a un perfil, variante y compañía."""

    _name = "atlas.report.template"
    _description = "Formato de documento de Atlas Formatos"
    _order = "company_id, profile, variant, priority desc, id desc"
    _rec_name = "name"

    name = fields.Char(string="Nombre", required=True)
    company_id = fields.Many2one(
        "res.company",
        string="Compañía",
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )
    profile = fields.Char(string="Perfil", required=True, index=True, readonly=True)
    variant = fields.Char(string="Variante", required=True, index=True, readonly=True)
    state = fields.Selection(
        [("draft", "Borrador"), ("published", "Publicado"), ("archived", "Archivado")],
        string="Estado",
        default="draft",
        required=True,
        readonly=True,
        index=True,
    )
    active = fields.Boolean(string="Activo", default=True)
    priority = fields.Integer(
        string="Prioridad",
        default=10,
        required=True,
        help="Si hay varios formatos publicados para la misma variante y compañía, "
        "se usa el de mayor prioridad.",
    )
    spec = fields.Json(
        string="Especificación",
        required=True,
        default=dict,
        help="Diseño declarativo validado por el compilador del perfil.",
    )
    paperformat_id = fields.Many2one(
        "report.paperformat",
        string="Formato de papel",
        help="Déjelo vacío para usar el formato de papel del reporte original.",
    )
    description = fields.Text(string="Notas internas")
    version = fields.Integer(string="Versión publicada", default=0, readonly=True, copy=False)
    working_arch = fields.Text(string="Plantilla de trabajo", readonly=True, copy=False)
    working_hash = fields.Char(string="Hash de trabajo", readonly=True, copy=False)
    published_arch = fields.Text(string="Plantilla publicada", readonly=True, copy=False)
    published_spec = fields.Json(string="Especificación publicada", readonly=True, copy=False)
    published_hash = fields.Char(string="Hash publicado", readonly=True, copy=False)
    published_at = fields.Datetime(string="Publicado el", readonly=True, copy=False)
    published_by_id = fields.Many2one(
        "res.users", string="Publicado por", readonly=True, copy=False
    )
    preview_view_id = fields.Many2one(
        "ir.ui.view",
        string="Vista de vista previa",
        readonly=True,
        copy=False,
        ondelete="set null",
    )
    preview_action_id = fields.Many2one(
        "ir.actions.report",
        string="Acción de vista previa",
        readonly=True,
        copy=False,
        ondelete="set null",
    )
    published_view_id = fields.Many2one(
        "ir.ui.view",
        string="Vista publicada",
        readonly=True,
        copy=False,
        ondelete="set null",
    )
    published_action_id = fields.Many2one(
        "ir.actions.report",
        string="Acción publicada",
        readonly=True,
        copy=False,
        ondelete="set null",
    )
    version_ids = fields.One2many(
        "atlas.report.version", "template_id", string="Versiones", readonly=True
    )
    version_count = fields.Integer(string="N.º de versiones", compute="_compute_counts")
    audit_count = fields.Integer(string="N.º de eventos", compute="_compute_counts")
    profile_label = fields.Char(string="Tipo de formato", compute="_compute_labels")
    variant_label = fields.Char(string="Variante visible", compute="_compute_labels")
    area = fields.Char(string="Área", compute="_compute_labels")
    state_label = fields.Char(string="Estado visible", compute="_compute_labels")
    has_unpublished_changes = fields.Boolean(
        string="Cambios sin publicar", compute="_compute_has_unpublished_changes"
    )
    is_client_side = fields.Boolean(string="Formato cliente", compute="_compute_labels")

    # ------------------------------------------------------------------
    # Cálculos
    # ------------------------------------------------------------------
    @api.depends("version_ids")
    def _compute_counts(self) -> None:
        """Cuenta versiones publicadas y eventos de auditoría."""
        Audit = self.env["atlas.report.audit.log"]
        for record in self:
            record.version_count = len(record.version_ids)
            record.audit_count = Audit.search_count([("template_id", "=", record.id)])

    @api.depends("profile", "variant", "state", "version")
    def _compute_labels(self) -> None:
        """Etiquetas legibles del perfil, variante y estado."""
        base_labels = {
            "draft": "Borrador",
            "archived": "Archivado",
        }
        for record in self:
            labels = dict(base_labels)
            labels["published"] = f"Publicado v{record.version}"
            try:
                profile = get_profile(record.profile)
            except UserError:
                record.profile_label = record.profile
                record.variant_label = record.variant
                record.area = ""
                record.state_label = labels.get(record.state, record.state)
                record.is_client_side = False
                continue
            try:
                variant_label = profile.get_variant_label(self.env, record.variant)
            except ValidationError:
                variant_label = record.variant
            record.profile_label = profile.name
            record.variant_label = variant_label
            record.area = profile.area
            record.state_label = labels.get(record.state, record.state)
            record.is_client_side = bool(profile.client_side)

    @api.depends("state", "working_hash", "published_hash")
    def _compute_has_unpublished_changes(self) -> None:
        """Indica si un formato publicado tiene cambios en borrador."""
        for record in self:
            record.has_unpublished_changes = bool(
                record.state == "published"
                and record.working_hash
                and record.working_hash != record.published_hash
            )

    # ------------------------------------------------------------------
    # Utilidades internas
    # ------------------------------------------------------------------
    def _require_designer(self) -> None:
        """Exige el grupo diseñador para operaciones del editor."""
        if not self.env.su and not self.env.user.has_group(DESIGNER_GROUP):
            raise AccessError("Se requiere el grupo Atlas Formatos / Diseñador.")

    def _internal_write(self, vals: dict[str, Any]) -> Any:
        """Escritura interna que no dispara recompilación ni auditoría."""
        return self.with_context(atlas_report_internal=True).sudo().write(vals)

    def _xmlid_name(self, kind: str, target: str) -> str:
        """Nombre de XML ID estable para artefactos generados."""
        return f"atlas_{kind}_{target}_{self.id}"

    def _xmlid_full(self, kind: str, target: str) -> str:
        """XML ID completo de un artefacto generado."""
        return f"{MODULE}.{self._xmlid_name(kind, target)}"

    def _ensure_xmlid(self, name: str, model: str, res_id: int) -> Any:
        """Crea o actualiza un XML ID del módulo para un artefacto generado."""
        IMD = self.env["ir.model.data"].sudo().with_context(atlas_report_internal=True)
        xmlid = IMD.search([("module", "=", MODULE), ("name", "=", name)], limit=1)
        if xmlid:
            if xmlid.model != model or xmlid.res_id != res_id:
                xmlid.write({"model": model, "res_id": res_id})
            return xmlid
        xmlid = IMD.create(
            {
                "module": MODULE,
                "name": name,
                "model": model,
                "res_id": res_id,
                "noupdate": True,
            }
        )
        self.env.registry.clear_cache()
        return xmlid

    def _ensure_view(self, kind: str, current: Any, arch: str) -> Any:
        """Crea o actualiza una vista QWeb generada (preview o publicada)."""
        View = self.env["ir.ui.view"].sudo().with_context(atlas_report_internal=True)
        values = {
            "name": f"Atlas Formatos {kind}: {self.name}",
            "type": "qweb",
            "key": f"{MODULE}.{kind}.template_{self.id}",
            "arch": arch,
            "active": True,
        }
        if current and current.exists():
            view = current.sudo()
            view.write(values)
        else:
            view = View.create(values)
        self._ensure_xmlid(self._xmlid_name(kind, "view"), "ir.ui.view", view.id)
        return view

    def _ensure_action(self, kind: str, current: Any, view: Any, profile: Any) -> Any:
        """Crea o actualiza la acción técnica que renderiza una vista generada."""
        Action = self.env["ir.actions.report"].sudo().with_context(atlas_report_internal=True)
        base = profile.get_base_action(self.env)
        values = {
            "name": f"Atlas Formatos ({kind}): {self.name}",
            "model": profile.model,
            "report_type": base.report_type or "qweb-pdf",
            "report_name": self._xmlid_full(kind, "view"),
            "report_file": self._xmlid_full(kind, "view"),
            "print_report_name": base.print_report_name,
            "paperformat_id": self.paperformat_id.id or base.paperformat_id.id or False,
            "attachment": False,
            "attachment_use": False,
            "binding_model_id": False,
            "binding_type": "report",
            "domain": False,
            "group_ids": [(5, 0, 0)],
        }
        if current and current.exists():
            action = current.sudo()
            action.write(values)
        else:
            action = Action.create(values)
        self._ensure_xmlid(self._xmlid_name(kind, "action"), "ir.actions.report", action.id)
        return action

    def _ensure_theme_action(self, kind: str, current: Any) -> Any:
        """Crea o actualiza una acción técnica que apunta al reporte original."""
        Action = self.env["ir.actions.report"].sudo().with_context(atlas_report_internal=True)
        original = (
            self.env["ir.actions.report"]
            .sudo()
            .search([("report_name", "=", self.variant)], order="id", limit=1)
        )
        if not original:
            raise UserError(
                "El reporte original del tema no está instalado. Instale el módulo "
                "correspondiente o elimine el tema."
            )
        values = {
            "name": f"Atlas Formatos ({kind}): {self.name}",
            "model": original.model,
            "report_type": original.report_type or "qweb-pdf",
            "report_name": original.report_name,
            "report_file": original.report_file or original.report_name,
            "print_report_name": original.print_report_name,
            "paperformat_id": self.paperformat_id.id or original.paperformat_id.id or False,
            "attachment": False,
            "attachment_use": False,
            "binding_model_id": False,
            "binding_type": "report",
            "domain": False,
            "group_ids": [(5, 0, 0)],
        }
        if current and current.exists():
            action = current.sudo()
            action.write(values)
        else:
            action = Action.create(values)
        self._ensure_xmlid(self._xmlid_name(kind, "action"), "ir.actions.report", action.id)
        return action

    def _sync_preview_artifacts(self) -> None:
        """Mantiene sincronizada la vista o acción técnica de vista previa."""
        self.ensure_one()
        protected = self.with_context(atlas_report_internal=True).sudo()
        profile = get_profile(self.profile)
        if profile.client_side:
            protected.write({"preview_view_id": False, "preview_action_id": False})
            return
        if profile.theme_only:
            action = self._ensure_theme_action("preview", self.preview_action_id)
            protected.write({"preview_view_id": False, "preview_action_id": action.id})
            self.invalidate_recordset(["preview_view_id", "preview_action_id"])
            return
        view = self._ensure_view("preview", self.preview_view_id, self.working_arch)
        action = self._ensure_action("preview", self.preview_action_id, view, profile)
        protected.write({"preview_view_id": view.id, "preview_action_id": action.id})
        self.invalidate_recordset(["preview_view_id", "preview_action_id"])

    def _sync_published_artifacts(self) -> None:
        """Crea o actualiza la vista o acción técnica publicada."""
        self.ensure_one()
        profile = get_profile(self.profile)
        if profile.client_side:
            return
        if profile.theme_only:
            action = self._ensure_theme_action("published", self.published_action_id)
            self.with_context(atlas_report_internal=True).sudo().write(
                {"published_view_id": False, "published_action_id": action.id}
            )
            self.invalidate_recordset(["published_view_id", "published_action_id"])
            return
        view = self._ensure_view("published", self.published_view_id, self.working_arch)
        action = self._ensure_action("published", self.published_action_id, view, profile)
        self.with_context(atlas_report_internal=True).sudo().write(
            {"published_view_id": view.id, "published_action_id": action.id}
        )
        self.invalidate_recordset(["published_view_id", "published_action_id"])

    def _cleanup_artifacts(self) -> None:
        """Elimina vistas, acciones y XML IDs generados al borrar el formato."""
        self.ensure_one()
        IMD = self.env["ir.model.data"].sudo()
        names = [
            self._xmlid_name(kind, target)
            for kind in ("preview", "published")
            for target in ("view", "action")
        ]
        xmlids = IMD.search([("module", "=", MODULE), ("name", "in", names)])
        for kind in ("preview", "published"):
            action = self[f"{kind}_action_id"].sudo().exists()
            view = self[f"{kind}_view_id"].sudo().exists()
            if action:
                action.unlink()
            if view:
                view.unlink()
        if xmlids:
            xmlids.unlink()

    def _filter_by_company(self, recordset: Any) -> Any:
        """Filtra registros por la compañía del formato."""
        if "company_id" in recordset._fields:
            return recordset.filtered(lambda doc: doc.company_id == self.company_id)
        return recordset

    # ------------------------------------------------------------------
    # ORM
    # ------------------------------------------------------------------
    @api.model
    def _validate_profile_variant(self, profile: Any, variant_code: str) -> None:
        """Valida que el perfil y la variante puedan usarse juntos."""
        if not profile.theme_only:
            profile.get_variant(variant_code)
            return
        if not variant_code:
            raise ValidationError("Seleccione el reporte al que aplicará el tema.")
        if profile_for_source(variant_code):
            raise UserError(
                "Este reporte ya tiene un formato certificado. Use el editor certificado "
                "en lugar de un tema visual."
            )
        action = (
            self.env["ir.actions.report"]
            .sudo()
            .search([("report_name", "=", variant_code)], order="id", limit=1)
        )
        if not action:
            raise ValidationError("El reporte seleccionado no existe o no está instalado.")
        if not is_theme_eligible_action(action):
            raise UserError(
                "Este reporte no admite tema visual: es una etiqueta, un código, un "
                "documento técnico o un reporte reservado."
            )

    @api.model_create_multi
    def create(self, vals_list: list[dict[str, Any]]) -> Any:
        """Crea formatos validando perfil, variante y especificación."""
        prepared: list[dict[str, Any]] = []
        for vals in vals_list:
            vals = dict(vals)
            profile_code = vals.get("profile")
            variant_code = vals.get("variant")
            if not profile_code or not variant_code:
                raise ValidationError("Debe indicar el perfil y la variante del formato.")
            profile = get_profile(profile_code)
            self._validate_profile_variant(profile, variant_code)
            variant = profile.get_variant(variant_code)
            variant_label = (
                profile.get_variant_label(self.env, variant_code)
                if profile.theme_only
                else variant["label"]
            )
            vals.setdefault("company_id", self.env.company.id)
            if not vals.get("name"):
                vals["name"] = f"{variant_label} · {profile.name}"
            raw_spec = vals.get("spec") or profile.default_spec(variant_code)
            normalized, arch, arch_hash = compile_spec(profile_code, variant_code, raw_spec)
            vals.update(
                {
                    "spec": normalized,
                    "state": "draft",
                    "active": True,
                    "version": 0,
                    "working_arch": arch,
                    "working_hash": arch_hash,
                    "published_arch": "",
                    "published_spec": False,
                    "published_hash": "",
                }
            )
            prepared.append(vals)
        records = super().create(prepared)
        for record in records:
            record._sync_preview_artifacts()
            self.env["atlas.report.audit.log"].log_event(
                "create", template=record, after_hash=record.working_hash
            )
        return records

    def write(self, vals: dict[str, Any]) -> bool:
        """Actualiza un formato, recompilando si cambia la especificación."""
        if self.env.context.get("atlas_report_internal"):
            return super().write(vals)
        protected = STRUCTURAL_FIELDS.intersection(vals)
        if protected and not self.env.su:
            raise UserError(
                "El perfil, la variante y la compañía no se pueden modificar. "
                "Cree un formato nuevo si necesita otro tipo."
            )
        generated = GENERATED_FIELDS.intersection(vals)
        if generated and not self.env.su:
            raise AccessError("Los campos generados del formato son de solo lectura.")
        recompile = any(key in vals for key in ("spec", "paperformat_id", "name"))
        if not recompile:
            return super().write(vals)
        before = {record.id: record.working_hash for record in self}
        prepared: list[tuple[Any, dict[str, Any]]] = []
        for record in self:
            profile = get_profile(record.profile)
            raw_spec = vals["spec"] if "spec" in vals else record.spec
            normalized, arch, arch_hash = compile_spec(
                record.profile,
                record.variant,
                raw_spec or profile.default_spec(record.variant),
            )
            record_vals = dict(vals)
            record_vals.update(
                {"spec": normalized, "working_arch": arch, "working_hash": arch_hash}
            )
            prepared.append((record, record_vals))
        for record, record_vals in prepared:
            super(AtlasReportTemplate, record).write(record_vals)
        for record in self:
            record._sync_preview_artifacts()
            if record.working_hash != before.get(record.id):
                self.env["atlas.report.audit.log"].log_event(
                    "update",
                    template=record,
                    version=record.version,
                    before_hash=before.get(record.id) or "",
                    after_hash=record.working_hash,
                )
        return True

    def unlink(self) -> bool:
        """Elimina formatos no publicados y todos sus artefactos generados."""
        if not self.env.su:
            self._require_designer()
        published = self.filtered(lambda record: record.state == "published")
        if published:
            raise UserError("Archive el formato antes de eliminarlo.")
        for record in self:
            self.env["atlas.report.audit.log"].log_event(
                "delete",
                template=record,
                version=record.version,
                before_hash=record.working_hash,
                details={"state": record.state},
            )
            record._cleanup_artifacts()
        return super().unlink()

    # ------------------------------------------------------------------
    # Resolución de render
    # ------------------------------------------------------------------
    @api.model
    def _resolve_theme_profile(self, report_name: str, docs: Any) -> tuple[Any, str] | None:
        """Resuelve un tema visual solo si el reporte no es certificado y es elegible."""
        action = (
            self.env["ir.actions.report"]
            .sudo()
            .search([("report_name", "=", report_name)], order="id", limit=1)
        )
        if not action or not is_theme_eligible_action(action):
            return None
        companies = {
            doc.company_id.id if "company_id" in doc._fields and doc.company_id else False
            for doc in docs
        }
        if len(companies) != 1:
            return None
        return get_profile(THEME_PROFILE_CODE), report_name

    @api.model
    def _resolve_certified_variant(self, profile: Any, report_name: str, docs: Any) -> str | None:
        """Devuelve la variante común del lote o None si no hay una sola variante."""
        first_variant = None
        for doc in docs:
            variant = None
            for candidate in profile.variants:
                if profile.matches(doc, report_name, candidate["code"]):
                    variant = candidate["code"]
                    break
            if not variant or (first_variant and variant != first_variant):
                return None
            first_variant = variant
        return first_variant

    @api.model
    def _resolve_for_render(self, report_name: str, docs: Any) -> tuple[Any, str] | None:
        """Devuelve (plantilla publicada, reporte original) si aplica un formato o tema."""
        if not docs:
            return None
        profile = profile_for_source(report_name)
        if profile:
            if not profile.is_available(self.env):
                return None
            variant_code = self._resolve_certified_variant(profile, report_name, docs)
            if not variant_code:
                return None
        else:
            theme = self._resolve_theme_profile(report_name, docs)
            if not theme:
                return None
            profile, variant_code = theme
        company = getattr(docs[0], "company_id", False) or self.env.company
        template = self.sudo().search(
            [
                ("company_id", "=", company.id),
                ("profile", "=", profile.code),
                ("variant", "=", variant_code),
                ("state", "=", "published"),
                ("active", "=", True),
            ],
            order="priority desc, id desc",
            limit=1,
        )
        if not template or not template.published_action_id:
            return None
        return template, report_name

    # ------------------------------------------------------------------
    # Acciones del editor
    # ------------------------------------------------------------------
    def _test_document(self, profile: Any, test_res_id: int | None) -> Any:
        """Obtiene y valida el documento real para probar la publicación."""
        if profile.theme_only:
            action = (
                self.env["ir.actions.report"]
                .sudo()
                .search([("report_name", "=", self.variant)], order="id", limit=1)
            )
            if not action:
                raise UserError("El reporte original del tema no está instalado.")
            model_name = action.model
        else:
            model_name = profile.model
        Document = self.env[model_name].sudo()
        if test_res_id:
            try:
                doc = Document.browse(int(test_res_id)).exists()
            except (TypeError, ValueError) as error:
                raise UserError("El identificador del documento de prueba es inválido.") from error
            if not doc:
                raise UserError("El documento de prueba seleccionado ya no existe.")
            if "company_id" in doc._fields and doc.company_id != self.company_id:
                raise UserError("El documento de prueba pertenece a otra compañía.")
            if not profile.document_matches_variant(doc, self.variant):
                raise UserError(
                    "El documento seleccionado no corresponde a la variante del formato."
                )
            return doc
        documents = profile.get_documents(self.env, self.company_id, self.variant, limit=1)
        if not documents:
            raise UserError(
                "No hay documentos de esta variante en la compañía. Cree uno o "
                "seleccione un documento real para probar el formato antes de publicar."
            )
        return documents[0]

    def action_publish(self, test_res_id: int | None = None, note: str | None = None) -> dict:
        """Publica la especificación de trabajo como una nueva versión inmutable."""
        self.ensure_one()
        self._require_designer()
        if self.state == "archived":
            raise UserError("Reactive el formato antes de publicarlo.")
        if self.state == "published" and self.working_hash == self.published_hash:
            raise UserError("No hay cambios pendientes por publicar.")
        profile = get_profile(self.profile)
        if not profile.is_available(self.env):
            raise UserError(f"El módulo que provee el formato {profile.name!r} no está instalado.")
        before_hash = self.published_hash or ""
        version_number = max(self.version_ids.mapped("version") or [0]) + 1
        render_message = "Perfil cliente validado estructuralmente (sin QWeb)."
        clean_note = (note or "").strip()[:160]
        tested_doc = None
        source = ""
        if not profile.client_side:
            tested_doc = self._test_document(profile, test_res_id)
            source = (
                self.variant
                if profile.theme_only
                else profile.get_source_report_name(self.env, self.variant)
            )
            render_message = f"HTML de prueba generado con {tested_doc._name}({tested_doc.id})."
        try:
            with self.env.cr.savepoint():
                if not profile.client_side:
                    self._sync_published_artifacts()
                    action = self.published_action_id.sudo()
                    report_env = self.env["ir.actions.report"].with_context(
                        atlas_report_no_dispatch=True,
                        atlas_report_source=source,
                        atlas_report_publish_test=True,
                    )
                    if profile.theme_only:
                        report_env = report_env.with_context(
                            atlas_report_theme_css=self.working_arch
                        )
                    test_data = {"atlas_report_test": True}
                    if profile.context_data:
                        test_data = self.env["ir.actions.report"]._atlas_context_data(
                            self, source, [tested_doc.id], test_data
                        )
                    html, _kind = report_env._render_qweb_html(
                        action.id, [tested_doc.id], data=test_data
                    )
                    if not html:
                        raise UserError("El render de prueba no produjo contenido.")
                self.env["atlas.report.version"].sudo().create(
                    {
                        "template_id": self.id,
                        "company_id": self.company_id.id,
                        "version": version_number,
                        "name": self.name,
                        "title": self.spec.get("title", ""),
                        "spec": self.spec,
                        "compiled_arch": self.working_arch,
                        "compiled_hash": self.working_hash,
                        "paperformat_id": self.paperformat_id.id or False,
                        "note": clean_note,
                        "render_ok": True,
                        "render_message": render_message,
                    }
                )
                self._internal_write(
                    {
                        "state": "published",
                        "active": True,
                        "version": version_number,
                        "published_arch": self.working_arch,
                        "published_spec": self.spec,
                        "published_hash": self.working_hash,
                        "published_at": fields.Datetime.now(),
                        "published_by_id": self.env.user.id,
                    }
                )
        except Exception as error:  # noqa: BLE001 - se reporta cualquier fallo de render
            raise UserError(f"No se pudo publicar el formato: {error}") from error
        self.invalidate_recordset()
        self.env["atlas.report.audit.log"].log_event(
            "publish",
            template=self,
            version=version_number,
            before_hash=before_hash,
            after_hash=self.working_hash,
            details={"note": clean_note, "render_message": render_message},
        )
        return self._editor_payload()

    def action_publish_from_form(self) -> bool:
        """Botón de formulario: publica usando el documento más reciente."""
        for record in self:
            record.action_publish()
        return True

    def action_archive(self) -> bool:
        """Archiva un formato para que deje de resolverse en producción."""
        for record in self:
            record._require_designer()
            if record.state == "archived":
                continue
            before_hash = record.published_hash or ""
            record._internal_write({"state": "archived", "active": False})
            record.invalidate_recordset()
            self.env["atlas.report.audit.log"].log_event(
                "archive", template=record, version=record.version, before_hash=before_hash
            )
        return True

    def action_unarchive(self) -> bool:
        """Reactiva un formato archivado conservando su última versión publicada."""
        for record in self:
            record._require_designer()
            if record.state != "archived":
                continue
            new_state = "published" if record.version > 0 else "draft"
            record._internal_write({"state": new_state, "active": True})
            record.invalidate_recordset()
            self.env["atlas.report.audit.log"].log_event(
                "unarchive", template=record, version=record.version
            )
        return True

    def action_load_version(self, version_id: int) -> dict:
        """Carga una versión histórica como borrador de trabajo sin publicar."""
        self.ensure_one()
        self._require_designer()
        if self.state == "archived":
            raise UserError("Reactive el formato antes de cargar una versión.")
        version = self.env["atlas.report.version"].sudo().browse(int(version_id)).exists()
        if not version or version.template_id != self:
            raise UserError("La versión seleccionada no pertenece a este formato.")
        before_hash = self.working_hash
        self.write(
            {
                "spec": version.spec,
                "paperformat_id": version.paperformat_id.id or False,
            }
        )
        self.env["atlas.report.audit.log"].log_event(
            "load_version",
            template=self,
            version=version.version,
            before_hash=before_hash,
            after_hash=self.working_hash,
            details={"loaded_version": version.version},
        )
        return self._editor_payload()

    def action_duplicate(self) -> dict:
        """Duplica el formato actual como borrador nuevo."""
        self.ensure_one()
        self._require_designer()
        new_record = self.create(
            {
                "name": f"{self.name} (copia)",
                "company_id": self.company_id.id,
                "profile": self.profile,
                "variant": self.variant,
                "priority": self.priority,
                "paperformat_id": self.paperformat_id.id or False,
                "spec": self.spec,
                "description": self.description,
            }
        )
        self.env["atlas.report.audit.log"].log_event(
            "duplicate",
            template=new_record,
            before_hash=self.working_hash,
            after_hash=new_record.working_hash,
            details={"source_id": self.id},
        )
        return new_record._editor_payload()

    def action_open_editor(self) -> dict:
        """Abre el editor visual sobre este formato."""
        self.ensure_one()
        self._require_designer()
        if self.state == "archived":
            raise UserError("Reactive el formato archivado antes de abrirlo en el editor.")
        return {
            "type": "ir.actions.client",
            "tag": "atlas_report_studio.editor",
            "name": "Editor de formatos",
            "params": {"template_id": self.id},
        }

    # ------------------------------------------------------------------
    # API del editor
    # ------------------------------------------------------------------
    def _editor_info(self) -> dict[str, Any]:
        """Resumen serializable de un formato para la interfaz OWL."""
        self.ensure_one()
        self._compute_labels()
        self._compute_has_unpublished_changes()
        return {
            "id": self.id,
            "name": self.name,
            "profile": self.profile,
            "variant": self.variant,
            "profile_label": self.profile_label,
            "variant_label": self.variant_label,
            "area": self.area,
            "state": self.state,
            "state_label": self.state_label,
            "version": self.version,
            "priority": self.priority,
            "paperformat_id": self.paperformat_id.id or False,
            "paperformat_name": self.paperformat_id.display_name or "",
            "has_unpublished_changes": self.has_unpublished_changes,
            "client_side": self.is_client_side,
            "description": self.description or "",
            "updated": fields.Datetime.to_string(self.write_date) if self.write_date else "",
        }

    def _editor_records(self) -> list[dict[str, Any]]:
        """Documentos reales disponibles para la vista previa."""
        self.ensure_one()
        profile = get_profile(self.profile)
        documents = profile.get_documents(self.env, self.company_id, self.variant, limit=50)
        return [{"id": doc.id, "name": doc.display_name or f"#{doc.id}"} for doc in documents]

    def _editor_payload(self) -> dict[str, Any]:
        """Información completa del formato para el editor visual."""
        self.ensure_one()
        profile = get_profile(self.profile)
        normalized, _arch, _hash = compile_spec(self.profile, self.variant, self.spec)
        info = self._editor_info()
        info.update(
            {
                "spec": normalized,
                "working_hash": self.working_hash or "",
                "records": self._editor_records(),
                "client_side": bool(profile.client_side),
                "theme_mode": bool(profile.theme_only),
                "preview_ref": self._xmlid_full("preview", "action")
                if self.preview_action_id
                else False,
                "published_ref": self._xmlid_full("published", "action")
                if self.published_action_id
                else False,
                "has_compiled_preview": bool(self.preview_view_id),
            }
        )
        return info

    @api.model
    def editor_bootstrap(self, template_id: int | None = None) -> dict[str, Any]:
        """Carga catálogo, plantillas y formato seleccionado para el editor."""
        if not self.env.su:
            self._require_designer()
        available = available_profiles(self.env)
        available_codes = {profile.code for profile in available}
        profiles = [profile.metadata() for profile in available]
        templates = self.search([("company_id", "=", self.env.company.id)]).filtered(
            lambda record: record.profile in available_codes
        )
        selected = self.browse()
        if template_id:
            candidate = templates.filtered(lambda rec: rec.id == int(template_id))
            if candidate:
                selected = candidate[:1]
        if not selected and templates:
            selected = templates[:1]
        catalog = []
        certified_sources = [
            source
            for available in available_profiles(self.env)
            for source in available.source_report_names
        ]
        reports = (
            self.env["ir.actions.report"]
            .sudo()
            .search(
                [
                    ("report_type", "in", ["qweb-pdf", "qweb-html"]),
                    "|",
                    ("binding_model_id", "!=", False),
                    ("report_name", "in", certified_sources),
                ],
                order="name, id",
            )
        )
        for report in reports:
            if (report.report_name or "").startswith(f"{MODULE}."):
                continue
            profile = profile_for_source(report.report_name)
            catalog.append(
                {
                    "name": report.name,
                    "model": report.model,
                    "report_type": report.report_type,
                    "report_name": report.report_name,
                    "profile_label": profile.name if profile else "",
                    "certified": bool(profile),
                    "theme_available": bool(not profile and is_theme_eligible_action(report)),
                }
            )
        paperformats = [
            {"id": paperformat.id, "name": paperformat.name}
            for paperformat in self.env["report.paperformat"].sudo().search([], order="name")
        ]
        return {
            "company_id": self.env.company.id,
            "company_name": self.env.company.name,
            "profiles": profiles,
            "templates": [record._editor_info() for record in templates],
            "selected": selected._editor_payload() if selected else None,
            "catalog": catalog,
            "paperformats": paperformats,
        }

    @api.model
    def editor_create(
        self, profile_code: str, variant_code: str, name: str | None = None
    ) -> dict[str, Any]:
        """Crea un formato nuevo con la especificación por defecto del perfil."""
        if not self.env.su and not self.env.user.has_group(DESIGNER_GROUP):
            raise AccessError("Se requiere el grupo Atlas Formatos / Diseñador.")
        profile = get_profile(profile_code)
        if not profile.is_available(self.env):
            raise UserError(f"El módulo que provee el formato {profile.name!r} no está instalado.")
        self._validate_profile_variant(profile, variant_code)
        variant = profile.get_variant(variant_code)
        variant_label = (
            profile.get_variant_label(self.env, variant_code)
            if profile.theme_only
            else variant["label"]
        )
        record = self.create(
            {
                "name": (name or "").strip() or f"{variant_label} · {profile.name}",
                "profile": profile_code,
                "variant": variant_code,
                "company_id": self.env.company.id,
                "priority": 10,
                "spec": profile.default_spec(variant_code),
            }
        )
        return record._editor_payload()

    def _settings_vals(self, settings: Any) -> dict[str, Any]:
        """Valida y traduce los ajustes generales del editor a valores ORM."""
        if settings is None:
            settings = {}
        if not isinstance(settings, dict):
            raise ValidationError("Los ajustes generales del formato deben ser un objeto.")
        vals: dict[str, Any] = {}
        if "name" in settings:
            clean_name = str(settings.get("name") or "").strip()
            if not clean_name:
                raise ValidationError("El nombre interno del formato es obligatorio.")
            vals["name"] = clean_name[:200]
        if "priority" in settings:
            try:
                priority = int(settings.get("priority"))
            except (TypeError, ValueError) as error:
                raise ValidationError("La prioridad debe ser un número entero.") from error
            if not 0 <= priority <= 9999:
                raise ValidationError("La prioridad debe estar entre 0 y 9999.")
            vals["priority"] = priority
        if "paperformat_id" in settings:
            vals["paperformat_id"] = self._validated_paperformat(settings.get("paperformat_id"))
        return vals

    def _validated_paperformat(self, paperformat_id: Any) -> int | bool:
        """Comprueba que el formato de papel exista o devuelve False."""
        if not paperformat_id:
            return False
        paperformat = self.env["report.paperformat"].sudo().browse(int(paperformat_id)).exists()
        if not paperformat:
            raise ValidationError("El formato de papel seleccionado no existe.")
        return paperformat.id

    def editor_save(
        self,
        spec: dict[str, Any],
        settings: dict[str, Any] | None = None,
        expected_hash: str | None = None,
    ) -> dict[str, Any]:
        """Guarda la especificación, ajustes generales y devuelve el estado actualizado."""
        self.ensure_one()
        self._require_designer()
        if self.state == "archived":
            raise UserError("Reactive el formato antes de editarlo.")
        if expected_hash is not None and expected_hash != (self.working_hash or ""):
            raise UserError(
                "El formato fue modificado por otro usuario. Recargue el editor antes de guardar."
            )
        vals = self._settings_vals(settings)
        vals["spec"] = spec
        self.write(vals)
        self.invalidate_recordset()
        return self._editor_payload()

    def get_versions(self) -> list[dict[str, Any]]:
        """Lista el historial de versiones publicadas del formato."""
        self.ensure_one()
        self._require_designer()
        versions = []
        for version in self.version_ids.sorted(lambda item: item.version, reverse=True):
            versions.append(
                {
                    "id": version.id,
                    "version": version.version,
                    "name": version.name,
                    "title": version.title,
                    "note": version.note or "",
                    "render_ok": version.render_ok,
                    "render_message": version.render_message or "",
                    "created_at": fields.Datetime.to_string(version.created_at)
                    if version.created_at
                    else "",
                    "created_by": version.created_by_id.name or "",
                    "paperformat_id": version.paperformat_id.id or False,
                    "is_current": bool(
                        version.version == self.version
                        and version.compiled_hash == self.published_hash
                    ),
                }
            )
        return versions

    def get_visual_preview_html(self, res_id: int | None = None) -> str:
        """Vista previa HTML para perfiles del lado cliente, como POS."""
        self.ensure_one()
        self._require_designer()
        profile = get_profile(self.profile)
        if not profile.client_side:
            raise UserError("Este perfil usa la vista previa de reporte estándar.")
        normalized, _arch, _hash = compile_spec(self.profile, self.variant, self.spec)
        bound = bind_profile(self.profile, self.variant, normalized)
        return bound.render_preview_html(self.env, self, res_id)
