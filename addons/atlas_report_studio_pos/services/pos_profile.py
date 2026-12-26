"""Perfil certificado del ticket POS no fiscal."""

from __future__ import annotations

import re
from typing import Any

from odoo.addons.atlas_report_studio.services.profiles import (
    DEFAULT_STYLE,
    FONT_FAMILIES,
    ReportProfile,
    register_profile,
)
from odoo.exceptions import ValidationError

HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

POS_RECEIPT_OBJECTS = (
    {
        "key": "receipt",
        "label": "Recibo",
        "group": "Información",
        "default": "Recibo",
        "sample_key": "order_ref",
    },
    {
        "key": "date",
        "label": "Fecha",
        "group": "Información",
        "default": "Fecha",
        "sample_key": "date",
    },
    {
        "key": "cashier",
        "label": "Atendido por",
        "group": "Información",
        "default": "Atendido por",
        "sample_key": "cashier",
    },
    {
        "key": "pos_config",
        "label": "Punto de venta",
        "group": "Información",
        "default": "Punto de venta",
        "sample_key": "config_name",
    },
    {
        "key": "product",
        "label": "Producto",
        "group": "Detalle de productos",
        "default": "Producto",
        "sample_key": "",
    },
    {
        "key": "amount",
        "label": "Importe",
        "group": "Detalle de productos",
        "default": "Importe",
        "sample_key": "",
    },
    {
        "key": "subtotal",
        "label": "Subtotal",
        "group": "Totales",
        "default": "Subtotal",
        "sample_key": "subtotal",
    },
    {
        "key": "tax",
        "label": "Impuesto",
        "group": "Totales",
        "default": "IVA 16%",
        "sample_key": "tax_label",
    },
    {
        "key": "total",
        "label": "Total",
        "group": "Totales",
        "default": "Total",
        "sample_key": "total",
    },
    {
        "key": "change",
        "label": "Cambio",
        "group": "Pagos",
        "default": "Cambio",
        "sample_key": "change",
    },
)
POS_RECEIPT_OBJECT_MAP = {item["key"]: item for item in POS_RECEIPT_OBJECTS}
POS_OBJECT_TEXT_MAX = 80
POS_OBJECT_OFFSET_LIMIT = 120


def _normalize_pos_objects(raw: Any) -> dict[str, dict[str, Any]]:
    """Valida las etiquetas visuales del ticket POS y sus desplazamientos."""
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ValidationError("Los objetos del ticket POS deben ser un objeto.")
    objects: dict[str, dict[str, Any]] = {}
    for meta in POS_RECEIPT_OBJECTS:
        key = meta["key"]
        entry = raw.get(key) or {}
        if not isinstance(entry, dict):
            raise ValidationError(f"El objeto {key!r} del ticket POS debe ser un objeto.")
        text = entry.get("text", meta["default"])
        if not isinstance(text, str):
            raise ValidationError(f"El texto del objeto {key!r} debe ser texto.")
        text = text.strip()
        if len(text) > POS_OBJECT_TEXT_MAX:
            raise ValidationError(
                f"El texto del objeto {key!r} supera el máximo de {POS_OBJECT_TEXT_MAX} caracteres."
            )
        visible = entry.get("visible", True)
        if not isinstance(visible, bool):
            raise ValidationError(f"La visibilidad del objeto {key!r} debe ser booleana.")
        offsets: dict[str, int] = {}
        for axis in ("offset_x", "offset_y"):
            value = entry.get(axis, 0)
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or not -POS_OBJECT_OFFSET_LIMIT <= value <= POS_OBJECT_OFFSET_LIMIT
            ):
                raise ValidationError(
                    f"El desplazamiento {axis!r} del objeto {key!r} debe ser un entero entre "
                    f"-{POS_OBJECT_OFFSET_LIMIT} y {POS_OBJECT_OFFSET_LIMIT}."
                )
            offsets[axis] = value
        objects[key] = {
            "text": text,
            "visible": visible,
            "offset_x": offsets["offset_x"],
            "offset_y": offsets["offset_y"],
        }
    return objects


def _pos_object_style(obj: dict[str, Any]) -> str:
    """Devuelve el estilo seguro de un objeto para la vista previa."""
    if not obj.get("visible", True):
        return "display: none;"
    return (
        "display: inline-block; transform: translate("
        f"{int(obj.get('offset_x', 0))}px, {int(obj.get('offset_y', 0))}px);"
    )


def _safe_color(value: Any, fallback: str) -> str:
    """Devuelve un color hexadecimal validado o el valor por defecto."""
    if isinstance(value, str) and HEX_COLOR_RE.match(value):
        return value.lower()
    return fallback


def _safe_font_family(value: Any) -> str:
    """Devuelve una tipografía de la lista blanca."""
    if isinstance(value, str) and value in FONT_FAMILIES:
        return value
    return "sans"


def _safe_font_size(value: Any) -> int:
    """Devuelve un tamaño entero entre 8 y 16 o el valor por defecto."""
    if isinstance(value, int) and not isinstance(value, bool) and 8 <= value <= 16:
        return value
    return DEFAULT_STYLE["font_size"]


def _section_state(spec: dict[str, Any], key: str) -> tuple[bool, dict[str, Any]]:
    """Devuelve (habilitada, opciones) de una sección de la especificación."""
    for section in spec.get("sections", []):
        if section.get("key") == key:
            return bool(section.get("enabled")), section.get("options") or {}
    return False, {}


def build_pos_client_payload(spec: dict[str, Any]) -> dict[str, Any]:
    """Resume la especificación POS en el contrato que consume el cliente OWL."""
    style = spec.get("style") or {}
    header_enabled, header_options = _section_state(spec, "header")
    footer_enabled, footer_options = _section_state(spec, "footer")
    title_text = (header_options.get("title_text") or "").strip()
    subtitle_text = (header_options.get("subtitle_text") or "").strip()
    footer_text = (footer_options.get("footer_text") or "").strip()
    font_family = _safe_font_family(style.get("font_family"))
    objects_raw = spec.get("objects") if isinstance(spec.get("objects"), dict) else {}
    objects = _normalize_pos_objects(objects_raw)
    payload_objects = {}
    for key, obj in objects.items():
        meta = POS_RECEIPT_OBJECT_MAP[key]
        payload_objects[key] = {
            **obj,
            "key": key,
            "label": meta["label"],
            "group": meta["group"],
            "sample_key": meta["sample_key"],
            "style": _pos_object_style(obj),
        }
    return {
        "enabled": True,
        "header_enabled": bool(header_enabled and (title_text or subtitle_text)),
        "title_text": title_text,
        "subtitle_text": subtitle_text,
        "footer_enabled": bool(footer_enabled and footer_text),
        "footer_text": footer_text,
        "show_powered_by": bool(footer_options.get("show_powered_by", True)),
        "accent_color": _safe_color(style.get("accent_color"), DEFAULT_STYLE["accent_color"]),
        "text_color": _safe_color(style.get("text_color"), DEFAULT_STYLE["text_color"]),
        "font_family": font_family,
        "font_stack": FONT_FAMILIES[font_family],
        "font_size": _safe_font_size(style.get("font_size")),
        "objects": payload_objects,
    }


class PosReceiptProfile(ReportProfile):
    """Ajustes seguros del ticket POS no fiscal sobre el recibo OWL de Odoo."""

    code = "pos.receipt"
    name = "Ticket de punto de venta (no fiscal)"
    area = "Punto de venta"
    model = "pos.order"
    source_report_names = ()
    variants = ({"code": "receipt", "label": "Ticket POS no fiscal", "title": "Ticket POS"},)
    labels: dict[str, tuple[str, str]] = {}
    client_side = True
    include_custom_section = False

    def default_spec(self, variant_code: str) -> dict[str, Any]:
        """Incluye los objetos visuales por defecto del ticket POS."""
        spec = super().default_spec(variant_code)
        spec["objects"] = _normalize_pos_objects({})
        return spec

    def normalize_spec(self, raw: Any) -> dict[str, Any]:
        """Normaliza y valida también las etiquetas visuales del ticket POS."""
        normalized = super().normalize_spec(raw)
        normalized["objects"] = _normalize_pos_objects(
            raw.get("objects") if isinstance(raw, dict) else None
        )
        return normalized

    sections = (
        {
            "key": "header",
            "label": "Cabecera del ticket",
            "help": "Texto que se imprime antes del encabezado estándar de Odoo.",
            "options": (
                {
                    "key": "title_text",
                    "label": "Título",
                    "type": "text",
                    "default": "",
                    "max_length": 80,
                },
                {
                    "key": "subtitle_text",
                    "label": "Subtítulo",
                    "type": "text",
                    "default": "",
                    "max_length": 120,
                },
            ),
        },
        {
            "key": "footer",
            "label": "Pie del ticket",
            "help": "Mensaje adicional al final del recibo y sello de Odoo.",
            "options": (
                {
                    "key": "footer_text",
                    "label": "Texto del pie",
                    "type": "textarea",
                    "default": "",
                    "max_length": 400,
                },
                {
                    "key": "show_powered_by",
                    "label": "Mostrar «Powered by Odoo»",
                    "type": "bool",
                    "default": True,
                },
            ),
        },
    )

    def is_available(self, env: Any) -> bool:
        """Disponible solo si point_of_sale está instalado."""
        try:
            env["pos.order"]
        except KeyError:
            return False
        return True

    def matches(self, doc: Any, source_report_name: str, variant_code: str) -> bool:
        """El ticket POS no participa en el despacho QWeb del servidor."""
        return False

    def document_matches_variant(self, doc: Any, variant_code: str) -> bool:
        """Cualquier pedido POS corresponde a la variante de ticket."""
        return variant_code == "receipt"

    def get_documents(self, env: Any, company: Any, variant_code: str, limit: int = 100) -> Any:
        """Pedidos POS de la compañía para la vista previa del editor."""
        return (
            env["pos.order"]
            .sudo()
            .search([("company_id", "=", company.id)], order="id desc", limit=limit)
        )

    def get_base_action(self, env: Any) -> Any:
        """El perfil POS no usa acciones QWeb del servidor."""
        raise NotImplementedError

    def _sample_values(self, env: Any, template: Any, layout: dict[str, Any]) -> dict[str, Any]:
        """Datos de ejemplo para la vista previa del ticket."""
        company = template.company_id
        symbol = company.currency_id.symbol or "$"
        lines = [
            {"name": "Café americano", "qty": "2", "price": "2.50", "subtotal": "5.00"},
            {"name": "Sándwich mixto", "qty": "1", "price": "4.75", "subtotal": "4.75"},
            {"name": "Jugo natural", "qty": "1", "price": "2.25", "subtotal": "2.25"},
        ]
        subtotal = 12.00
        tax = 1.92
        total = 13.92
        return {
            "company_name": company.name or "Mi empresa",
            "company_vat": company.vat or "",
            "config_name": template.name or "Punto de venta",
            "order_ref": "POS/00042",
            "cashier": "Cajera de ejemplo",
            "date": "25/12/2026 10:30",
            "lines": lines,
            "subtotal": f"{symbol} {subtotal:,.2f}",
            "tax_label": "IVA 16%",
            "tax": f"{symbol} {tax:,.2f}",
            "total": f"{symbol} {total:,.2f}",
            "payment_method": "Efectivo",
            "payment_amount": f"{symbol} {total:,.2f}",
            "change": f"{symbol} 1.08",
        }

    def render_preview_html(self, env: Any, template: Any, res_id: int | None = None) -> str:
        """Genera la vista previa HTML del ticket con los ajustes de trabajo."""
        payload = build_pos_client_payload(template.spec or {})
        sample = self._sample_values(env, template, payload)
        html = env["ir.qweb"]._render(
            "atlas_report_studio_pos.pos_preview",
            {"layout": payload, "sample": sample},
        )
        return str(html)


register_profile(PosReceiptProfile)
