"""Instantáneas inmutables de versiones publicadas de formatos."""

from __future__ import annotations

from odoo import api, fields, models


class AtlasReportVersion(models.Model):
    """Versión publicada de un formato, con su especificación y XML compilado."""

    _name = "atlas.report.version"
    _description = "Versión de formato de Atlas Formatos"
    _order = "template_id, version desc, id desc"

    template_id = fields.Many2one(
        "atlas.report.template",
        string="Formato",
        required=True,
        ondelete="cascade",
        readonly=True,
        index=True,
    )
    company_id = fields.Many2one(
        "res.company",
        string="Compañía",
        required=True,
        readonly=True,
        index=True,
    )
    version = fields.Integer(string="Versión", required=True, readonly=True)
    name = fields.Char(string="Nombre", readonly=True)
    title = fields.Char(string="Título", readonly=True)
    spec = fields.Json(string="Especificación", required=True, readonly=True)
    compiled_arch = fields.Text(string="Plantilla compilada", readonly=True)
    compiled_hash = fields.Char(string="Hash", readonly=True, index=True)
    paperformat_id = fields.Many2one(
        "report.paperformat",
        string="Formato de papel",
        readonly=True,
    )
    note = fields.Char(string="Nota de publicación", readonly=True)
    render_ok = fields.Boolean(string="Render validado", readonly=True, default=False)
    render_message = fields.Text(string="Resultado del render", readonly=True)
    created_by_id = fields.Many2one(
        "res.users",
        string="Publicado por",
        default=lambda self: self.env.user,
        required=True,
        readonly=True,
    )
    created_at = fields.Datetime(
        string="Publicado el",
        default=fields.Datetime.now,
        required=True,
        readonly=True,
    )

    _version_unique = models.Constraint(
        "UNIQUE(template_id, version)",
        "La versión del formato debe ser única para cada plantilla.",
    )

    @api.depends("version", "name")
    def _compute_display_name(self) -> None:
        """Muestra el nombre y la versión en campos relacionales."""
        for record in self:
            record.display_name = f"{record.name or ''} · v{record.version}"
