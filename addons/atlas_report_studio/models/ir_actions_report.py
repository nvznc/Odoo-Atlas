"""Resolución de formatos publicados al renderizar reportes QWeb de Odoo."""

from __future__ import annotations

from typing import Any

from odoo import models
from odoo.addons.atlas_report_studio.services.profiles import (
    MODULE,
    profile_for_source,
)


class IrActionsReport(models.Model):
    """Intercepta el render QWeb para usar el formato publicado que corresponda."""

    _inherit = "ir.actions.report"

    def _atlas_alternate_report(self, report_ref: Any, docids: Any) -> tuple[Any, str] | None:
        """Devuelve la acción publicada y la plantilla de origen si aplica."""
        if self.env.context.get("atlas_report_no_dispatch") or not docids:
            return None
        report = self._get_report(report_ref)
        report_name = report.report_name or ""
        if report_name.startswith(f"{MODULE}."):
            return None
        profile = profile_for_source(report_name)
        if not profile or not profile.is_available(self.env):
            return None
        ids = [docids] if isinstance(docids, int) else list(docids)
        docs = self.env[report.model].sudo().browse(ids).exists()
        if not docs:
            return None
        return self.env["atlas.report.template"].sudo()._resolve_for_render(report_name, docs)

    def _render_qweb_html(self, report_ref, docids, data=None):
        """Usa el formato publicado de la compañía o delega en el render original."""
        alternate = self._atlas_alternate_report(report_ref, docids)
        if not alternate:
            return super()._render_qweb_html(report_ref, docids, data)
        action, source = alternate
        env_record = self.with_context(
            atlas_report_source=source,
            atlas_report_no_dispatch=True,
        )
        return super(IrActionsReport, env_record)._render_qweb_html(action.id, docids, data)

    def _render_qweb_pdf(self, report_ref, res_ids=None, data=None):
        """Redirige la generación PDF al formato publicado cuando corresponde."""
        alternate = self._atlas_alternate_report(report_ref, res_ids)
        if not alternate:
            return super()._render_qweb_pdf(report_ref, res_ids, data)
        action, source = alternate
        env_record = self.with_context(
            atlas_report_source=source,
            atlas_report_no_dispatch=True,
        )
        return super(IrActionsReport, env_record)._render_qweb_pdf(action.id, res_ids, data)
