"""Integración del formato de ticket POS con la configuración del punto de venta."""

from __future__ import annotations

from typing import Any

from odoo import fields, models

from ..services.pos_profile import build_pos_client_payload


class PosConfig(models.Model):
    """Agrega la selección de formato de ticket y su entrega al cliente POS."""

    _inherit = "pos.config"

    atlas_receipt_template_id = fields.Many2one(
        "atlas.report.template",
        string="Formato de ticket (Atlas)",
        domain="[('profile', '=', 'pos.receipt'), ('company_id', '=', company_id), "
        "('state', '!=', 'archived')]",
        ondelete="set null",
        help="Si se deja vacío se usa el formato publicado de mayor prioridad de la compañía.",
    )

    def _atlas_get_receipt_template(self) -> Any:
        """Devuelve el formato POS publicado que aplica a este punto de venta."""
        self.ensure_one()
        Template = self.env["atlas.report.template"].sudo()
        domain = [
            ("company_id", "=", self.company_id.id),
            ("profile", "=", "pos.receipt"),
            ("state", "=", "published"),
            ("active", "=", True),
        ]
        chosen = self.atlas_receipt_template_id.sudo()
        if (
            chosen
            and chosen.state == "published"
            and chosen.active
            and chosen.company_id == self.company_id
            and chosen.profile == "pos.receipt"
        ):
            return chosen
        return Template.search(domain, order="priority desc, id desc", limit=1)

    def get_atlas_receipt_layout(self) -> dict[str, Any]:
        """Contrato de diseño que consume el POS; usa la versión publicada vigente."""
        self.ensure_one()
        template = self._atlas_get_receipt_template()
        if not template or not template.published_spec:
            return {"enabled": False}
        payload = build_pos_client_payload(template.published_spec)
        payload.update({"template_id": template.id, "version": template.version})
        return payload
