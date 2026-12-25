"""Auditoría inmutable de cambios del editor de formatos."""

from __future__ import annotations

from typing import Any

from odoo import api, fields, models
from odoo.exceptions import AccessError

DESIGNER_GROUP = "atlas_report_studio.group_report_designer"


class AtlasReportAuditLog(models.Model):
    """Registro inmutable de acciones realizadas sobre formatos."""

    _name = "atlas.report.audit.log"
    _description = "Auditoría de Atlas Formatos"
    _order = "timestamp desc, id desc"

    timestamp = fields.Datetime(
        string="Fecha", default=fields.Datetime.now, required=True, readonly=True
    )
    user_id = fields.Many2one(
        "res.users",
        string="Usuario",
        default=lambda self: self.env.user,
        required=True,
        readonly=True,
    )
    company_id = fields.Many2one(
        "res.company",
        string="Compañía",
        default=lambda self: self.env.company,
        required=True,
        readonly=True,
        index=True,
    )
    action = fields.Selection(
        [
            ("create", "Crear"),
            ("update", "Editar"),
            ("duplicate", "Duplicar"),
            ("publish", "Publicar"),
            ("archive", "Archivar"),
            ("unarchive", "Reactivar"),
            ("load_version", "Cargar versión"),
            ("delete", "Eliminar"),
        ],
        string="Acción",
        required=True,
        readonly=True,
    )
    template_id = fields.Many2one(
        "atlas.report.template",
        string="Formato",
        ondelete="set null",
        readonly=True,
        index=True,
    )
    template_name = fields.Char(string="Nombre del formato", readonly=True)
    version = fields.Integer(string="Versión", readonly=True)
    before_hash = fields.Char(string="Hash anterior", readonly=True)
    after_hash = fields.Char(string="Hash nuevo", readonly=True)
    details = fields.Json(string="Detalle", readonly=True)

    @api.model
    def log_event(
        self,
        action: str,
        *,
        template: Any = None,
        template_name: str = "",
        version: int = 0,
        before_hash: str = "",
        after_hash: str = "",
        details: dict[str, Any] | None = None,
    ) -> AtlasReportAuditLog:
        """Crea un registro de auditoría; solo diseñadores o código interno."""
        if not self.env.su and not self.env.user.has_group(DESIGNER_GROUP):
            raise AccessError("No tiene permisos para escribir la auditoría de formatos.")
        company = template.company_id if template else self.env.company
        return self.sudo().create(
            {
                "action": action,
                "company_id": company.id,
                "template_id": template.id if template else False,
                "template_name": template.name if template else template_name,
                "version": version,
                "before_hash": before_hash,
                "after_hash": after_hash,
                "details": details or {},
            }
        )
