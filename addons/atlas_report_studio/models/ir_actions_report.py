"""Resolución de formatos publicados y temas visuales al renderizar reportes QWeb."""

from __future__ import annotations

import re
from typing import Any

from odoo import models
from odoo.addons.atlas_report_studio.services.profiles import (
    MODULE,
    THEME_PROFILE_CODE,
    get_profile,
    profile_for_source,
)

GENERATED_ACTION_PREFIX = "Atlas Formatos ("
_HEAD_CLOSE_RE = re.compile(r"</head>", re.IGNORECASE)


class IrActionsReport(models.Model):
    """Intercepta el render QWeb para usar el formato o tema publicado que corresponda."""

    _inherit = "ir.actions.report"

    def _is_generated_atlas_action(self, report: Any) -> bool:
        """Detecta acciones técnicas creadas por Atlas Formatos."""
        return (report.report_name or "").startswith(f"{MODULE}.") or (
            report.name or ""
        ).startswith(GENERATED_ACTION_PREFIX)

    def _atlas_alternate_report(self, report_ref: Any, docids: Any) -> tuple[Any, str] | None:
        """Devuelve (plantilla publicada, reporte original) si aplica un formato o tema."""
        if self.env.context.get("atlas_report_no_dispatch") or not docids:
            return None
        report = self._get_report(report_ref)
        if self._is_generated_atlas_action(report):
            return None
        report_name = report.report_name or ""
        profile = profile_for_source(report_name)
        if profile and not profile.is_available(self.env):
            return None
        ids = [docids] if isinstance(docids, int) else list(docids)
        docs = self.env[report.model].sudo().browse(ids).exists()
        if not docs:
            return None
        return self.env["atlas.report.template"].sudo()._resolve_for_render(report_name, docs)

    def _template_for_generated_action(self, report: Any) -> tuple[Any, bool] | None:
        """Devuelve (plantilla, es_vista_previa) de una acción técnica generada."""
        template = (
            self.env["atlas.report.template"]
            .sudo()
            .search(
                [
                    "|",
                    ("preview_action_id", "=", report.id),
                    ("published_action_id", "=", report.id),
                ],
                limit=1,
            )
        )
        if not template:
            return None
        return template, template.preview_action_id.id == report.id

    def _theme_for_generated_action(self, report: Any) -> tuple[Any, str] | None:
        """Devuelve (plantilla de tema, CSS) cuando la acción técnica es de un tema."""
        generated = self._template_for_generated_action(report)
        if not generated:
            return None
        template, is_preview = generated
        if template.profile != THEME_PROFILE_CODE:
            return None
        return template, (template.working_arch if is_preview else template.published_arch) or ""

    def _atlas_context_data(self, template: Any, source: str, docids: Any, data: Any) -> Any:
        """Calcula los datos del modelo de reporte original para perfiles de contexto."""
        profile = get_profile(template.profile)
        if not profile.context_data:
            return data
        base_action = (
            self.env["ir.actions.report"]
            .sudo()
            .search([("report_name", "=", source)], order="id", limit=1)
        )
        if not base_action:
            return data
        ids = [docids] if isinstance(docids, int) else list(docids or [])
        values = self.env["ir.actions.report"]._get_rendering_context(base_action.sudo(), ids, data)
        if isinstance(values, dict):
            values["atlas_docs"] = values.get("docs") or []
        return values

    def _inject_theme_text(self, text: str, css: str) -> str:
        """Inserta el CSS del tema antes de </head> o al inicio del HTML."""
        style = f'<style type="text/css" id="atlas-report-theme">{css}</style>'
        if _HEAD_CLOSE_RE.search(text):
            return _HEAD_CLOSE_RE.sub(lambda _match: style + "</head>", text, count=1)
        return style + text

    def _inject_theme_css(self, result: Any, css: str) -> Any:
        """Inyecta el CSS del tema conservando el tipo de retorno de Odoo."""
        if not css:
            return result
        html, kind = result
        if isinstance(html, bytes):
            try:
                text = html.decode("utf-8")
            except UnicodeDecodeError:
                return result
            return self._inject_theme_text(text, css).encode("utf-8"), kind
        return self._inject_theme_text(str(html), css), kind

    def _render_qweb_html(self, report_ref, docids, data=None):
        """Usa el formato o tema publicado de la compañía o delega en el original."""
        if self.env.context.get("atlas_report_no_dispatch"):
            result = super()._render_qweb_html(report_ref, docids, data)
            css = self.env.context.get("atlas_report_theme_css")
            return self._inject_theme_css(result, css) if css else result
        alternate = self._atlas_alternate_report(report_ref, docids)
        if alternate:
            template, source = alternate
            values = {
                "atlas_report_source": source,
                "atlas_report_no_dispatch": True,
            }
            if template.profile == THEME_PROFILE_CODE:
                values["atlas_report_theme_css"] = template.published_arch or ""
            render_data = self._atlas_context_data(template, source, docids, data)
            return self.with_context(**values)._render_qweb_html(
                template.published_action_id.id, docids, render_data
            )
        report = self._get_report(report_ref)
        if self._is_generated_atlas_action(report):
            theme = self._theme_for_generated_action(report)
            if theme:
                _template, css = theme
                return self.with_context(
                    atlas_report_no_dispatch=True,
                    atlas_report_theme_css=css,
                )._render_qweb_html(report_ref, docids, data)
            generated = self._template_for_generated_action(report)
            if generated:
                template, _is_preview = generated
                profile = get_profile(template.profile)
                if profile.context_data:
                    source = profile.get_source_report_name(self.env, template.variant)
                    render_data = self._atlas_context_data(template, source, docids, data)
                    return self.with_context(atlas_report_no_dispatch=True)._render_qweb_html(
                        report_ref, docids, render_data
                    )
        return super()._render_qweb_html(report_ref, docids, data)

    def _render_qweb_pdf(self, report_ref, res_ids=None, data=None):
        """Redirige la generación PDF al formato o tema publicado cuando corresponde."""
        if self.env.context.get("atlas_report_no_dispatch"):
            return super()._render_qweb_pdf(report_ref, res_ids, data)
        alternate = self._atlas_alternate_report(report_ref, res_ids)
        if alternate:
            template, source = alternate
            values = {
                "atlas_report_source": source,
                "atlas_report_no_dispatch": True,
            }
            if template.profile == THEME_PROFILE_CODE:
                values["atlas_report_theme_css"] = template.published_arch or ""
            render_data = self._atlas_context_data(template, source, res_ids, data)
            return self.with_context(**values)._render_qweb_pdf(
                template.published_action_id.id, res_ids, render_data
            )
        report = self._get_report(report_ref)
        if self._is_generated_atlas_action(report):
            theme = self._theme_for_generated_action(report)
            if theme:
                _template, css = theme
                return self.with_context(
                    atlas_report_no_dispatch=True,
                    atlas_report_theme_css=css,
                )._render_qweb_pdf(report_ref, res_ids, data)
            generated = self._template_for_generated_action(report)
            if generated:
                template, _is_preview = generated
                profile = get_profile(template.profile)
                if profile.context_data:
                    source = profile.get_source_report_name(self.env, template.variant)
                    render_data = self._atlas_context_data(template, source, res_ids, data)
                    return self.with_context(atlas_report_no_dispatch=True)._render_qweb_pdf(
                        report_ref, res_ids, render_data
                    )
        return super()._render_qweb_pdf(report_ref, res_ids, data)
