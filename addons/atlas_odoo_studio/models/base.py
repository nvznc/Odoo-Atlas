from __future__ import annotations

from typing import Any

from odoo import _, api, models
from odoo.exceptions import UserError


class Base(models.AbstractModel):
    """Amplía la caché de vistas y expone la acción de los smart buttons."""

    _inherit = "base"

    @api.model
    def _get_view_cache_key(
        self,
        view_id: int | None = None,
        view_type: str = "form",
        **options: Any,
    ) -> tuple:
        """Incluye la vista excluida para no reutilizar una caché incorrecta."""
        key = super()._get_view_cache_key(view_id, view_type, **options)
        key = (*key, f"atlas_company:{self.env.company.id}")
        excluded_view_id = self.env.context.get("studio_exclude_view_id")
        if excluded_view_id:
            return (*key, f"studio_exclude_view_id:{excluded_view_id}")
        return key

    def atlas_open_related_record(self, field_name: str):
        """Abre los registros relacionados de un smart button de Studio.

        Odoo llama a este método desde los botones creados con
        ``type="object"``. Para un many2one abre el formulario del registro y
        para un x2many abre la lista limitada a los registros actuales.
        """
        self.ensure_one()
        if not isinstance(field_name, str) or field_name not in self._fields:
            raise UserError(_("El campo %s no existe en este modelo.", field_name))
        field = self._fields[field_name]
        if field.type not in ("many2one", "one2many", "many2many"):
            raise UserError(
                _("El campo %s no es una relación y no puede usarse en un botón.", field_name)
            )
        value = self[field_name]
        if field.type == "many2one":
            if not value:
                raise UserError(_("El registro no tiene asignado «%s».", field.string))
            return {
                "type": "ir.actions.act_window",
                "name": value.display_name,
                "res_model": field.comodel_name,
                "res_id": value.id,
                "view_mode": "form",
                "target": "current",
            }
        record_ids = value.ids
        if not record_ids:
            raise UserError(_("No hay registros relacionados en «%s».", field.string))
        return {
            "type": "ir.actions.act_window",
            "name": field.string,
            "res_model": field.comodel_name,
            "domain": [("id", "in", record_ids)],
            "view_mode": "list,form",
            "target": "current",
        }

