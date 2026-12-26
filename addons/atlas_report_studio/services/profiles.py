"""Perfiles certificados de formato para Atlas Formatos.

Cada perfil declara el contrato de datos de un reporte de Odoo 19: variantes,
secciones permitidas, etiquetas editables, opciones y pruebas de seleccion.
El compilador solo puede emitir XML QWeb a partir de estos contratos; el
usuario nunca introduce QWeb, Python, JavaScript ni CSS libre.
"""

from __future__ import annotations

import re
from copy import deepcopy
from typing import Any

from odoo.exceptions import UserError, ValidationError

MODULE = "atlas_report_studio"
HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

FONT_FAMILIES: dict[str, str] = {
    "sans": "'Helvetica Neue', Helvetica, Arial, sans-serif",
    "serif": "Georgia, 'Times New Roman', serif",
    "mono": "'Courier New', Courier, monospace",
}

DEFAULT_STYLE: dict[str, Any] = {
    "accent_color": "#0f766e",
    "text_color": "#111827",
    "muted_color": "#6b7280",
    "border_color": "#d1d5db",
    "font_family": "sans",
    "font_size": 10,
    "compact": False,
}

THEME_PROFILE_CODE = "theme.generic"
THEME_EXCLUDED_MARKERS = (
    "label",
    "barcode",
    "badge",
    "package",
    "overview",
    "reference",
    "hash_integrity",
    "preview",
    "original_vendor_bill",
)


def report_xmlid(report: Any) -> str:
    """Devuelve el XML ID externo de una acción de reporte, si existe."""
    return (report.get_external_id() or {}).get(report.id) or ""


def is_theme_eligible_action(report: Any) -> bool:
    """Indica si un reporte documental instalado admite el modo tema por CSS."""
    if report.report_type not in ("qweb-pdf", "qweb-html"):
        return False
    if not report.binding_model_id or not report.model:
        return False
    if (report.name or "").startswith("Atlas Formatos ("):
        return False
    haystack = f"{report.report_name or ''} {report_xmlid(report)}".lower()
    return not any(marker in haystack for marker in THEME_EXCLUDED_MARKERS)


CUSTOM_SECTION: dict[str, Any] = {
    "key": "custom",
    "label": "Texto adicional",
    "help": "Texto libre al final del documento.",
    "options": (
        {
            "key": "text",
            "label": "Texto",
            "type": "textarea",
            "default": "",
            "max_length": 1200,
        },
    ),
}

LINE_OPTIONS: tuple[dict[str, Any], ...] = (
    {
        "key": "show_sku",
        "label": "Mostrar código de producto",
        "type": "bool",
        "default": True,
    },
    {
        "key": "show_discount",
        "label": "Mostrar columna de descuento",
        "type": "bool",
        "default": True,
    },
    {
        "key": "show_taxes",
        "label": "Mostrar columna de impuestos",
        "type": "bool",
        "default": True,
    },
)


def esc(value: Any) -> str:
    """Escapa texto para usarlo como contenido XML."""
    text = "" if value is None else str(value)
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _as_bool(value: Any, name: str) -> bool:
    """Valida un booleano del esquema."""
    if not isinstance(value, bool):
        raise ValidationError(f"El campo {name!r} debe ser verdadero o falso.")
    return value


def _as_text(value: Any, name: str, max_length: int) -> str:
    """Valida un texto del esquema y limita su longitud."""
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValidationError(f"El campo {name!r} debe ser texto.")
    clean = value.strip()
    if len(clean) > max_length:
        raise ValidationError(f"El campo {name!r} supera el máximo de {max_length} caracteres.")
    return clean


STYLE_COLOR_KEYS = ("accent_color", "text_color", "muted_color", "border_color")


def _normalize_style_colors(raw: dict[str, Any], style: dict[str, Any]) -> None:
    """Valida y aplica los colores hexadecimales del estilo."""
    for key in STYLE_COLOR_KEYS:
        if key not in raw:
            continue
        value = raw[key]
        if not isinstance(value, str) or not HEX_COLOR_RE.match(value):
            raise ValidationError(f"El color {key!r} debe tener formato hexadecimal #RRGGBB.")
        style[key] = value.lower()


def _normalize_style_font(raw: dict[str, Any], style: dict[str, Any]) -> None:
    """Valida y aplica tipografía, tamaño y modo compacto."""
    if "font_family" in raw:
        if raw["font_family"] not in FONT_FAMILIES:
            raise ValidationError("La tipografía seleccionada no está permitida.")
        style["font_family"] = raw["font_family"]
    if "font_size" in raw:
        size = raw["font_size"]
        if isinstance(size, bool) or not isinstance(size, int) or not 8 <= size <= 16:
            raise ValidationError("El tamaño de letra debe ser un entero entre 8 y 16.")
        style["font_size"] = size
    if "compact" in raw:
        style["compact"] = _as_bool(raw["compact"], "compact")


def normalize_style(raw: Any) -> dict[str, Any]:
    """Valida y completa el bloque de estilo."""
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ValidationError("El estilo del formato debe ser un objeto.")
    style = deepcopy(DEFAULT_STYLE)
    _normalize_style_colors(raw, style)
    _normalize_style_font(raw, style)
    return style


class ReportProfile:
    """Contrato base de un formato certificado."""

    code: str = ""
    name: str = ""
    area: str = ""
    model: str = ""
    source_report_names: tuple[str, ...] = ()
    variants: tuple[dict[str, str], ...] = ()
    sections: tuple[dict[str, Any], ...] = ()
    labels: dict[str, tuple[str, str]] = {}
    client_side: bool = False
    theme_only: bool = False
    multi_doc: bool = False
    context_data: bool = False
    totals_template: str = "account.document_tax_totals"
    include_custom_section: bool = True

    def __init__(self, variant_code: str, spec: dict[str, Any]) -> None:
        """Asocia el perfil a una variante y a una especificación concreta."""
        self.variant_code = variant_code
        self.spec = spec
        self.variant = self.get_variant(variant_code)

    # ------------------------------------------------------------------
    # Metadatos y normalizacion
    # ------------------------------------------------------------------
    def get_variant(self, variant_code: str) -> dict[str, str]:
        """Devuelve la variante declarada o falla si no existe."""
        for variant in self.variants:
            if variant["code"] == variant_code:
                return variant
        raise ValidationError(
            f"La variante {variant_code!r} no existe en el formato {self.code!r}."
        )

    def get_variant_label(self, env: Any, variant_code: str) -> str:
        """Etiqueta visible de la variante para la interfaz y la ficha."""
        return self.get_variant(variant_code)["label"]

    def get_section(self, section_key: str) -> dict[str, Any]:
        """Devuelve la definición de una sección."""
        for section in self.sections:
            if section["key"] == section_key:
                return section
        raise ValidationError(f"La sección {section_key!r} no está permitida.")

    def _all_sections(self) -> tuple[dict[str, Any], ...]:
        """Incluye la sección común de texto adicional."""
        if not self.include_custom_section:
            return self.sections
        return (*self.sections, CUSTOM_SECTION)

    def _label_metadata(self) -> list[dict[str, str]]:
        """Convierte el mapa de etiquetas a una lista para la interfaz."""
        return [
            {"key": key, "label": label, "default": default}
            for key, (label, default) in self.labels.items()
        ]

    def default_spec(self, variant_code: str) -> dict[str, Any]:
        """Construye una especificación válida con los valores del perfil."""
        variant = self.get_variant(variant_code)
        sections = []
        for section in self._all_sections():
            options = {}
            for option in section.get("options", ()):
                options[option["key"]] = deepcopy(option.get("default"))
            sections.append(
                {
                    "key": section["key"],
                    "enabled": bool(section.get("enabled", True)),
                    "options": options,
                }
            )
        return {
            "schema": 1,
            "title": variant["title"],
            "style": normalize_style({}),
            "labels": {key: default for key, (_label, default) in self.labels.items()},
            "sections": sections,
        }

    def normalize_spec(self, raw: Any) -> dict[str, Any]:
        """Valida la especificación y devuelve una versión canónica."""
        if not isinstance(raw, dict):
            raise ValidationError("La especificación del formato debe ser un objeto JSON.")
        if raw.get("schema", 1) != 1:
            raise ValidationError("La versión de esquema del formato no está soportada.")
        title = _as_text(raw.get("title"), "title", 120) or self.variant["title"]
        return {
            "schema": 1,
            "title": title,
            "style": normalize_style(raw.get("style")),
            "labels": self._normalize_labels(raw.get("labels")),
            "sections": self._normalize_sections(raw.get("sections")),
        }

    def _normalize_labels(self, labels_raw: Any) -> dict[str, str]:
        """Valida las etiquetas personalizadas y completa sus valores por defecto."""
        if labels_raw is None:
            labels_raw = {}
        if not isinstance(labels_raw, dict):
            raise ValidationError("Las etiquetas del formato deben ser un objeto.")
        labels = {key: default for key, (_label, default) in self.labels.items()}
        for key, value in labels_raw.items():
            if key in self.labels:
                labels[key] = _as_text(value, f"labels.{key}", 160)
        return labels

    def _normalize_option(
        self, section_key: str, option_def: dict[str, Any], options_raw: dict[str, Any]
    ) -> Any:
        """Valida el valor de una opción de sección según su tipo declarado."""
        option_key = option_def["key"]
        option_name = f"sections.{section_key}.options.{option_key}"
        value = options_raw.get(option_key, option_def.get("default"))
        kind = option_def["type"]
        if kind == "bool":
            return _as_bool(value, option_name)
        if kind == "text":
            return _as_text(value, option_name, option_def.get("max_length", 160))
        if kind == "textarea":
            return _as_text(value, option_name, option_def.get("max_length", 1200))
        raise ValidationError(f"Tipo de opción no soportado en {section_key!r}: {kind!r}.")

    def _normalize_section(
        self,
        entry: Any,
        allowed: dict[str, dict[str, Any]],
        seen: set[str],
    ) -> dict[str, Any]:
        """Valida una sección, su habilitación y sus opciones."""
        if not isinstance(entry, dict):
            raise ValidationError("Cada sección debe ser un objeto.")
        key = entry.get("key")
        if key not in allowed:
            raise ValidationError(f"La sección {key!r} no está permitida en este formato.")
        if key in seen:
            raise ValidationError(f"La sección {key!r} está repetida.")
        seen.add(key)
        section_def = allowed[key]
        enabled = _as_bool(entry.get("enabled", True), f"sections.{key}.enabled")
        options_raw = entry.get("options") or {}
        if not isinstance(options_raw, dict):
            raise ValidationError(f"Las opciones de la sección {key!r} deben ser un objeto.")
        options = {
            option_def["key"]: self._normalize_option(key, option_def, options_raw)
            for option_def in section_def.get("options", ())
        }
        return {"key": key, "enabled": enabled, "options": options}

    def _normalize_sections(self, sections_raw: Any) -> list[dict[str, Any]]:
        """Valida el orden de secciones y agrega las omitidas como deshabilitadas."""
        if sections_raw is None:
            sections_raw = []
        if not isinstance(sections_raw, list):
            raise ValidationError("Las secciones del formato deben ser una lista.")
        allowed = {section["key"]: section for section in self._all_sections()}
        seen: set[str] = set()
        sections = [self._normalize_section(entry, allowed, seen) for entry in sections_raw]
        for section in self._all_sections():
            if section["key"] not in seen:
                options = {
                    option["key"]: deepcopy(option.get("default"))
                    for option in section.get("options", ())
                }
                sections.append({"key": section["key"], "enabled": False, "options": options})
        return sections

    def metadata(self) -> dict[str, Any]:
        """Describe el perfil para la interfaz del editor."""
        return {
            "code": self.code,
            "name": self.name,
            "area": self.area,
            "model": self.model,
            "client_side": self.client_side,
            "theme_mode": bool(self.theme_only),
            "multi_doc": bool(self.multi_doc),
            "context_data": bool(self.context_data),
            "dynamic_variants": False,
            "has_pdf": not self.client_side,
            "variants": [dict(variant) for variant in self.variants],
            "sections": [
                {
                    "key": section["key"],
                    "label": section["label"],
                    "help": section.get("help", ""),
                    "options": [deepcopy(option) for option in section.get("options", ())],
                }
                for section in self._all_sections()
            ],
            "labels": self._label_metadata(),
        }

    # ------------------------------------------------------------------
    # Disponibilidad, acciones y registros
    # ------------------------------------------------------------------
    def source_actions(self, env: Any) -> Any:
        """Devuelve las acciones de reporte originales instaladas para el perfil."""
        if not self.source_report_names:
            return env["ir.actions.report"].sudo().browse()
        return (
            env["ir.actions.report"]
            .sudo()
            .search([("report_name", "in", list(self.source_report_names))], order="id")
        )

    def is_available(self, env: Any) -> bool:
        """Indica si el módulo que provee el perfil está instalado."""
        return bool(self.source_actions(env))

    def get_base_action(self, env: Any) -> Any:
        """Devuelve una acción original para copiar ajustes de impresión."""
        action = self.source_actions(env)[:1]
        if not action:
            raise UserError(
                f"El formato {self.name!r} no tiene una acción de reporte disponible. "
                "Instale el módulo correspondiente."
            )
        return action

    def get_source_report_name(self, env: Any, variant_code: str) -> str:
        """Nombre técnico de plantilla usado al probar una variante."""
        actions = self.source_actions(env)
        if not actions:
            raise UserError(f"No hay acciones de reporte disponibles para {self.name!r}.")
        return actions[0].report_name

    def matches(self, doc: Any, source_report_name: str, variant_code: str) -> bool:
        """Indica si un documento corresponde a la variante y acción originales."""
        raise NotImplementedError

    def document_matches_variant(self, doc: Any, variant_code: str) -> bool:
        """Indica si un documento corresponde a la variante para vista previa."""
        return self.matches(doc, "", variant_code)

    def get_documents(self, env: Any, company: Any, variant_code: str, limit: int = 100) -> Any:
        """Devuelve documentos de ejemplo para la vista previa."""
        raise NotImplementedError

    def render_preview_html(self, env: Any, template: Any, res_id: int | None = None) -> str:
        """Vista previa HTML para perfiles del lado cliente (POS)."""
        raise UserError("Este formato no tiene vista previa HTML directa.")

    # ------------------------------------------------------------------
    # Utilidades de plantilla
    # ------------------------------------------------------------------
    def _section(self, key: str) -> dict[str, Any] | None:
        for section in self.spec.get("sections", []):
            if section["key"] == key:
                return section
        return None

    def _enabled(self, key: str) -> bool:
        section = self._section(key)
        return bool(section and section.get("enabled"))

    def _options(self, key: str) -> dict[str, Any]:
        section = self._section(key) or {}
        return section.get("options") or {}

    def _label(self, key: str, auto: str) -> str:
        """Devuelve la etiqueta personalizada o el texto automático."""
        value = (self.spec.get("labels") or {}).get(key, "")
        return value.strip() or auto

    def _title(self) -> str:
        return (self.spec.get("title") or self.variant["title"]).strip()

    def render_body(self) -> str:
        """Genera el cuerpo QWeb del documento a partir de las secciones."""
        parts: list[str] = []
        for section in self.spec.get("sections", []):
            if not section.get("enabled"):
                continue
            key = section["key"]
            content = self.render_section(key, section.get("options") or {})
            if content:
                parts.append(f'<div class="atlas-section atlas-section-{key}">{content}</div>')
        return "\n".join(parts)

    def render_section(self, key: str, options: dict[str, Any]) -> str:
        """Genera una sección concreta; las subclases sobreescriben este método."""
        if key == "custom":
            return self._custom_xml(options)
        return ""

    def render_header_setup(self) -> str:
        """Variables QWeb que se pasan al layout externo de Odoo."""
        return ""

    def _header_xml(self) -> str:
        """Cabecera visual del documento con título, número y estado."""
        title = esc(self._title())
        draft = esc(self._label("draft", "BORRADOR"))
        cancelled = esc(self._label("cancelled", "CANCELADO"))
        return f"""
<div class="atlas-header">
  <table class="atlas-header-table"><tr>
    <td class="atlas-header-main">
      <div class="atlas-title">{title}</div>
      <div class="atlas-doc-name"><span t-out="o.name or o.display_name"/></div>
    </td>
    <td class="atlas-header-side">
      <div t-if="'state' in o._fields and o.state == 'draft'" class="atlas-badge">{draft}</div>
      <div t-if="'state' in o._fields and o.state in ('cancel', 'canceled')"
           class="atlas-badge atlas-badge-cancel">{cancelled}</div>
    </td>
  </tr></table>
</div>
"""

    def _contact_xml(self, partner_expr: str) -> str:
        """Bloque de contacto y dato fiscal del partner indicado."""
        return f"""
<div t-field="{partner_expr}"
     t-options='{{"widget": "contact", "fields": ["address", "name", "phone"],
                  "no_marker": True, "phone_icons": True}}'/>
<div t-if="{partner_expr}.vat" class="atlas-vat">
  <t t-out="o.company_id.account_fiscal_country_id.vat_label or 'ID fiscal'"/>:
  <span t-field="{partner_expr}.vat"/>
</div>
"""

    def _parties_xml(
        self,
        primary_label: str,
        secondary_label: str = "",
        secondary_expr: str = "",
        secondary_condition: str = "",
    ) -> str:
        """Tabla de partes del documento: cliente/proveedor y dirección secundaria."""
        primary = f"""
<td class="atlas-party"
    t-att-style="'width: 48%;' if ({secondary_condition}) else 'width: 100%;'">
  <div class="atlas-kicker">{esc(primary_label)}</div>
  {self._contact_xml("o.partner_id")}
</td>"""
        if not secondary_expr:
            return f'<table class="atlas-parties"><tr>{primary}</tr></table>'
        secondary = f"""
<td t-if="{secondary_condition}" class="atlas-party atlas-party-secondary" style="width: 48%;">
  <div class="atlas-kicker">{esc(secondary_label)}</div>
  {self._contact_xml(secondary_expr)}
</td>"""
        return f'<table class="atlas-parties"><tr>{primary}{secondary}</tr></table>'

    def _meta_xml(self, cells: list[tuple[str, str]]) -> str:
        """Rejilla de datos de cabecera del documento."""
        rendered = []
        for label, value_xml in cells:
            rendered.append(
                '<td class="atlas-meta-cell">'
                f'<div class="atlas-meta-label">{esc(label)}</div>'
                f'<div class="atlas-meta-value">{value_xml}</div>'
                "</td>"
            )
        return '<table class="atlas-meta"><tr>' + "".join(rendered) + "</tr></table>"

    def _text_value(self, expr: str) -> str:
        """Valor de texto escapado o guion cuando está vacío."""
        return f'<span t-if="{expr}" t-out="{expr}"/><span t-else="" class="atlas-empty">—</span>'

    def _date_value(self, expr: str) -> str:
        """Valor de fecha con formato local o guion cuando está vacío."""
        return (
            f'<span t-if="{expr}" t-field="{expr}" t-options=\'{{"widget": "date"}}\'/>'
            '<span t-else="" class="atlas-empty">—</span>'
        )

    def _totals_xml(
        self, *, words: bool = False, global_discount_condition: str | None = None
    ) -> str:
        """Tabla de totales con el widget estándar de impuestos de Odoo."""
        total_label = esc(self._label("total", "Total"))
        words_xml = ""
        if words:
            words_xml = (
                '<div class="atlas-words" '
                't-if="o.company_id.display_invoice_amount_total_words and o.amount_total_words">'
                "<strong>Total en letras:</strong> "
                '<span t-field="o.amount_total_words"/></div>'
            )
        discount_xml = ""
        if global_discount_condition is not None:
            condition = (
                "'margin_global_discount_applied_value' in o._fields "
                f"and ({global_discount_condition}) "
                "and o.margin_global_discount_applied_value"
            )
            discount_xml = f"""
  <t t-if="{esc(condition)}">
    <table class="table table-borderless atlas-global-discount">
      <tbody>
        <tr>
          <td>
            <span>Descuento global</span>
            <t t-if="o.margin_global_discount_applied_type == 'percent'">
              (<t t-out="o.margin_global_discount_applied_value"/>%)
            </t>
          </td>
          <td class="text-end">
            <span t-out="-o.margin_global_discount_amount"
                  t-options='{{"widget": "monetary", "display_currency": o.currency_id}}'/>
          </td>
        </tr>
      </tbody>
    </table>
  </t>"""
        return f"""
<div class="atlas-totals-wrap">
  {discount_xml}
  <table class="table table-borderless atlas-totals">
    <t t-if="o.tax_totals">
      <t t-call="{self.totals_template}">
        <t t-set="tax_totals" t-value="o.tax_totals"/>
        <t t-set="currency" t-value="o.currency_id"/>
      </t>
    </t>
    <t t-else="">
      <tr class="o_total">
        <td><strong>{total_label}</strong></td>
        <td class="text-end"><strong t-field="o.amount_total"
            t-options='{{"widget": "monetary", "display_currency": o.currency_id}}'/></td>
      </tr>
    </t>
  </table>
  {words_xml}
</div>
"""

    def _custom_xml(self, options: dict[str, Any]) -> str:
        """Texto libre escapado; los saltos de línea se conservan con CSS."""
        text = options.get("text") or ""
        if not text.strip():
            return ""
        return f'<div class="atlas-custom-text">{esc(text)}</div>'

    def _line_colspan(self, show_discount: bool, show_taxes: bool) -> int:
        return 3 + int(show_discount) + int(show_taxes)


class AccountInvoiceProfile(ReportProfile):
    """Facturas, facturas de proveedor y notas de crédito/débito."""

    code = "account.invoice"
    name = "Facturas y notas (Contabilidad)"
    area = "Contabilidad"
    model = "account.move"
    source_report_names = (
        "account.report_invoice_with_payments",
        "account.report_invoice",
    )
    variants = (
        {"code": "out_invoice", "label": "Factura de cliente", "title": "Factura"},
        {
            "code": "in_invoice",
            "label": "Factura de proveedor",
            "title": "Factura de proveedor",
        },
        {
            "code": "out_refund",
            "label": "Nota de crédito de cliente",
            "title": "Nota de crédito",
        },
        {
            "code": "in_refund",
            "label": "Nota de crédito de proveedor",
            "title": "Nota de crédito de proveedor",
        },
    )
    labels = {
        "partner": ("Cliente / Proveedor", ""),
        "shipping": ("Dirección de envío", ""),
        "date": ("Fecha", ""),
        "due_date": ("Vencimiento", ""),
        "reference": ("Referencia", ""),
        "origin": ("Origen", ""),
        "description": ("Descripción", ""),
        "quantity": ("Cantidad", ""),
        "unit_price": ("Precio unitario", ""),
        "discount": ("Desc. %", ""),
        "taxes": ("Impuestos", ""),
        "amount": ("Importe", ""),
        "subtotal": ("Subtotal", ""),
        "total": ("Total", "Total"),
        "payments": ("Pagos", ""),
        "paid_on": ("Pagado el", ""),
        "reversed_on": ("Revertido el", ""),
        "amount_due": ("Saldo pendiente", ""),
        "notes": ("Notas", ""),
        "draft": ("Estado borrador", ""),
        "cancelled": ("Estado cancelado", ""),
    }
    sections = (
        {"key": "header", "label": "Cabecera", "help": "Título, número y estado."},
        {"key": "parties", "label": "Cliente / Proveedor", "help": "Datos del socio."},
        {
            "key": "meta",
            "label": "Datos del documento",
            "help": "Fecha, vencimiento y referencias.",
        },
        {
            "key": "lines",
            "label": "Detalle de líneas",
            "help": "Tabla de productos, cantidades, impuestos e importes.",
            "options": LINE_OPTIONS,
        },
        {"key": "totals", "label": "Totales", "help": "Subtotales, impuestos y total."},
        {"key": "payments", "label": "Pagos", "help": "Pagos aplicados y saldo pendiente."},
        {"key": "notes", "label": "Notas y condiciones", "help": "Notas fiscales y de pago."},
    )

    def _is_vendor(self) -> bool:
        return self.variant_code in ("in_invoice", "in_refund")

    def matches(self, doc: Any, source_report_name: str, variant_code: str) -> bool:
        """Una variante de contabilidad coincide por el tipo de movimiento."""
        return source_report_name in self.source_report_names and doc.move_type == variant_code

    def document_matches_variant(self, doc: Any, variant_code: str) -> bool:
        """Coincidencia por tipo de movimiento para vista previa."""
        return doc.move_type == variant_code

    def get_documents(self, env: Any, company: Any, variant_code: str, limit: int = 100) -> Any:
        """Busca movimientos contables de la variante en la compañía."""
        return (
            env["account.move"]
            .sudo()
            .search(
                [
                    ("company_id", "=", company.id),
                    ("move_type", "=", variant_code),
                ],
                order="id desc",
                limit=limit,
            )
        )

    def get_source_report_name(self, env: Any, variant_code: str) -> str:
        """Usa la variante con pagos cuando está instalada para probar el máximo."""
        actions = self.source_actions(env)
        for action in actions:
            if action.report_name == "account.report_invoice_with_payments":
                return action.report_name
        return super().get_source_report_name(env, variant_code)

    def render_section(self, key: str, options: dict[str, Any]) -> str:
        """Genera cada sección del formato de facturas y notas."""
        if key == "header":
            return self._header_xml()
        if key == "parties":
            primary = self._label("partner", "Proveedor" if self._is_vendor() else "Cliente")
            return self._parties_xml(
                primary_label=primary,
                secondary_label=self._label("shipping", "Enviar a"),
                secondary_expr="o.partner_shipping_id",
                secondary_condition=(
                    "o.partner_shipping_id and o.partner_shipping_id != o.partner_id"
                ),
            )
        if key == "meta":
            cells = [
                (self._label("date", "Fecha"), self._date_value("o.invoice_date")),
                (self._label("due_date", "Vencimiento"), self._date_value("o.invoice_date_due")),
                (
                    self._label("reference", "Referencia"),
                    self._text_value("o.ref or o.name"),
                ),
                (self._label("origin", "Origen"), self._text_value("o.invoice_origin")),
            ]
            return self._meta_xml(cells)
        if key == "lines":
            return self._lines_xml(options)
        if key == "totals":
            return self._totals_xml(
                words=True, global_discount_condition="o.move_type == 'in_invoice'"
            )
        if key == "payments":
            return self._payments_xml()
        if key == "notes":
            return self._notes_xml()
        return super().render_section(key, options)

    def _lines_xml(self, options: dict[str, Any]) -> str:
        """Tabla de líneas del movimiento contable."""
        show_sku = bool(options.get("show_sku"))
        show_discount = bool(options.get("show_discount"))
        show_taxes = bool(options.get("show_taxes"))
        description = esc(self._label("description", "Descripción"))
        quantity = esc(self._label("quantity", "Cantidad"))
        unit_price = esc(self._label("unit_price", "Precio unitario"))
        discount = esc(self._label("discount", "Desc. %"))
        taxes = esc(self._label("taxes", "Impuestos"))
        amount = esc(self._label("amount", "Importe"))
        empty = esc(self._label("no_lines", "Sin líneas para mostrar."))
        sku_xml = ""
        if show_sku:
            sku_xml = (
                '<span t-if="line.product_id and line.product_id.default_code" '
                'class="atlas-sku">[<t t-out="line.product_id.default_code"/>]</span> '
            )
        return f"""
<t t-set="atlas_lines" t-value="o.invoice_line_ids"/>
<t t-set="atlas_product_lines"
   t-value="atlas_lines.filtered(lambda l: l.display_type == 'product')"/>
<t t-set="atlas_show_discount"
   t-value="{str(show_discount).lower()} and any(l.discount for l in atlas_product_lines)"/>
<t t-set="atlas_show_taxes"
   t-value="{str(show_taxes).lower()} and any(l.tax_ids for l in atlas_product_lines)"/>
<t t-set="atlas_colspan"
   t-value="3 + (1 if atlas_show_discount else 0) + (1 if atlas_show_taxes else 0)"/>
<table class="table atlas-lines">
  <thead>
    <tr>
      <th class="text-start">{description}</th>
      <th class="text-end">{quantity}</th>
      <th class="text-end">{unit_price}</th>
      <th t-if="atlas_show_discount" class="text-end">{discount}</th>
      <th t-if="atlas_show_taxes" class="text-end">{taxes}</th>
      <th class="text-end">{amount}</th>
    </tr>
  </thead>
  <tbody>
    <tr t-if="not atlas_lines">
      <td t-att-colspan="atlas_colspan" class="text-center atlas-empty">{empty}</td>
    </tr>
    <t t-foreach="atlas_lines" t-as="line">
      <tr t-if="line.display_type in ('line_section', 'line_subsection')"
          class="atlas-line-section">
        <td t-att-colspan="atlas_colspan">
          <span t-field="line.name" t-options='{{"widget": "text"}}'/>
        </td>
      </tr>
      <tr t-elif="line.display_type == 'line_note'" class="atlas-line-note">
        <td t-att-colspan="atlas_colspan">
          <span t-field="line.name" t-options='{{"widget": "text"}}'/>
        </td>
      </tr>
      <tr t-else="" class="atlas-line">
        <td class="atlas-line-desc">{sku_xml}<span t-field="line.name"
            t-options='{{"widget": "text"}}'/></td>
        <td class="text-end text-nowrap">
          <span t-field="line.quantity"/>
          <span t-field="line.product_uom_id" groups="uom.group_uom"/>
        </td>
        <td class="text-end text-nowrap"><span t-field="line.price_unit"/></td>
        <td t-if="atlas_show_discount" class="text-end text-nowrap">
          <span t-field="line.discount"/>%
        </td>
        <td t-if="atlas_show_taxes" class="text-end">
          <span t-out="', '.join([(t.tax_label or t.name) for t in line.tax_ids])"/>
        </td>
        <td class="text-end text-nowrap">
          <span t-if="o.company_price_include == 'tax_included'" t-field="line.price_total"
                t-options='{{"widget": "monetary", "display_currency": o.currency_id}}'/>
          <span t-else="" t-field="line.price_subtotal"
                t-options='{{"widget": "monetary", "display_currency": o.currency_id}}'/>
        </td>
      </tr>
    </t>
  </tbody>
</table>
"""

    def _payments_xml(self) -> str:
        """Pagos aplicados y saldo pendiente para la variante con pagos."""
        title = esc(self._label("payments", "Pagos"))
        paid = esc(self._label("paid_on", "Pagado el"))
        reversed_label = esc(self._label("reversed_on", "Revertido el"))
        due = esc(self._label("amount_due", "Saldo pendiente"))
        return f"""
<t t-set="atlas_payments"
   t-value="o.sudo().invoice_payments_widget.get('content', [])
            if o.sudo().invoice_payments_widget else []"/>
<div class="atlas-payments"
     t-if="env.context.get('atlas_report_source', 'account.report_invoice_with_payments')
           == 'account.report_invoice_with_payments' and atlas_payments">
  <div class="atlas-section-title">{title}</div>
  <table class="table table-borderless atlas-payments-table">
    <tbody>
      <tr t-foreach="atlas_payments" t-as="payment">
        <td>
          <t t-if="payment['is_refund']">{reversed_label} </t>
          <t t-else="">{paid} </t>
          <span t-out="payment['date']" t-options='{{"widget": "date"}}'/>
        </td>
        <td class="text-end">
          <span t-out="payment['amount']"
                t-options='{{"widget": "monetary", "display_currency": o.currency_id}}'/>
        </td>
      </tr>
      <tr class="atlas-due-row">
        <td><strong>{due}</strong></td>
        <td class="text-end"><strong t-field="o.amount_residual"
            t-options='{{"widget": "monetary", "display_currency": o.currency_id}}'/></td>
      </tr>
    </tbody>
  </table>
</div>
"""

    def _notes_xml(self) -> str:
        """Notas de posición fiscal, notas legales y término de pago."""
        title = esc(self._label("notes", "Notas"))
        return f"""
<div class="atlas-notes">
  <div class="atlas-section-title">{title}</div>
  <div t-if="not is_html_empty(o.fiscal_position_id.note)" class="atlas-note">
    <span t-field="o.fiscal_position_id.note"/>
  </div>
  <div t-if="not is_html_empty(o.taxes_legal_notes)" class="atlas-note">
    <span t-field="o.taxes_legal_notes"/>
  </div>
  <div t-if="o.invoice_payment_term_id and o.invoice_payment_term_id.note"
       class="atlas-note">
    <span t-field="o.invoice_payment_term_id.note"/>
  </div>
</div>
"""


class SaleOrderProfile(ReportProfile):
    """Presupuestos, ordenes de venta y facturas proforma."""

    code = "sale.order"
    name = "Presupuestos y ordenes de venta"
    area = "Ventas"
    model = "sale.order"
    source_report_names = ("sale.report_saleorder", "sale.report_saleorder_pro_forma")
    variants = (
        {"code": "quotation", "label": "Presupuesto", "title": "Presupuesto"},
        {"code": "order", "label": "Orden de venta", "title": "Orden de venta"},
        {"code": "proforma", "label": "Factura proforma", "title": "Factura proforma"},
    )
    labels = {
        "partner": ("Cliente", "Cliente"),
        "shipping": ("Dirección de envío", "Enviar a"),
        "date": ("Fecha", "Fecha"),
        "validity": ("Validez", "Válido hasta"),
        "reference": ("Referencia del cliente", "Su referencia"),
        "salesperson": ("Asesor comercial", "Asesor"),
        "description": ("Descripción", "Descripción"),
        "quantity": ("Cantidad", "Cantidad"),
        "unit_price": ("Precio unitario", "Precio unitario"),
        "discount": ("Descuento", "Desc. %"),
        "taxes": ("Impuestos", "Impuestos"),
        "amount": ("Importe", "Importe"),
        "total": ("Total", "Total"),
        "terms": ("Términos y condiciones", "Términos y condiciones"),
        "signature": ("Firma", "Aceptación del cliente"),
        "draft": ("Estado borrador", "BORRADOR"),
        "cancelled": ("Estado cancelado", "CANCELADO"),
    }
    sections = (
        {"key": "header", "label": "Cabecera", "help": "Título, número y estado."},
        {"key": "parties", "label": "Cliente", "help": "Datos del cliente y envío."},
        {"key": "meta", "label": "Datos del presupuesto", "help": "Fecha, validez y asesor."},
        {
            "key": "lines",
            "label": "Detalle de líneas",
            "help": "Productos, cantidades, precios e impuestos.",
            "options": LINE_OPTIONS,
        },
        {"key": "totals", "label": "Totales", "help": "Subtotales, impuestos y total."},
        {
            "key": "terms",
            "label": "Términos y condiciones",
            "help": "Notas del pedido y posición fiscal.",
        },
        {
            "key": "signature",
            "label": "Firma",
            "help": "Línea de aceptación del cliente.",
            "options": (
                {
                    "key": "show_acceptance",
                    "label": "Mostrar línea de aceptación",
                    "type": "bool",
                    "default": True,
                },
            ),
        },
    )

    def matches(self, doc: Any, source_report_name: str, variant_code: str) -> bool:
        """La proforma depende de la acción; presupuesto/orden dependen del estado."""
        if source_report_name == "sale.report_saleorder_pro_forma":
            return variant_code == "proforma"
        if source_report_name != "sale.report_saleorder":
            return False
        expected = "quotation" if doc.state in ("draft", "sent") else "order"
        return variant_code == expected

    def document_matches_variant(self, doc: Any, variant_code: str) -> bool:
        """Coincidencia de variante para vista previa y prueba de publicación."""
        if variant_code == "proforma":
            return doc.state in ("draft", "sent")
        if variant_code == "quotation":
            return doc.state in ("draft", "sent")
        return doc.state not in ("draft", "sent")

    def get_documents(self, env: Any, company: Any, variant_code: str, limit: int = 100) -> Any:
        """Busca pedidos de venta que correspondan a la variante."""
        domain: list[Any] = [("company_id", "=", company.id)]
        if variant_code in ("quotation", "proforma"):
            domain.append(("state", "in", ["draft", "sent"]))
        else:
            domain.append(("state", "not in", ["draft", "sent"]))
        return env["sale.order"].sudo().search(domain, order="id desc", limit=limit)

    def get_source_report_name(self, env: Any, variant_code: str) -> str:
        """La proforma usa su acción propia; el resto, el reporte de ventas."""
        if variant_code == "proforma":
            return "sale.report_saleorder_pro_forma"
        return "sale.report_saleorder"

    def render_section(self, key: str, options: dict[str, Any]) -> str:
        """Genera cada sección del formato de ventas."""
        if key == "header":
            return self._header_xml()
        if key == "parties":
            return self._parties_xml(
                primary_label=self._label("partner", "Cliente"),
                secondary_label=self._label("shipping", "Enviar a"),
                secondary_expr="o.partner_shipping_id",
                secondary_condition=(
                    "o.partner_shipping_id and o.partner_shipping_id != o.partner_id"
                ),
            )
        if key == "meta":
            cells = [
                (self._label("date", "Fecha"), self._date_value("o.date_order")),
                (self._label("validity", "Validez"), self._date_value("o.validity_date")),
                (
                    self._label("reference", "Su referencia"),
                    self._text_value("o.client_order_ref"),
                ),
                (
                    self._label("salesperson", "Asesor"),
                    self._text_value("o.user_id.name"),
                ),
            ]
            return self._meta_xml(cells)
        if key == "lines":
            return self._lines_xml(options)
        if key == "totals":
            return self._totals_xml()
        if key == "terms":
            return self._terms_xml()
        if key == "signature":
            return self._signature_xml(options)
        return super().render_section(key, options)

    def _lines_xml(self, options: dict[str, Any]) -> str:
        """Tabla de líneas del pedido de venta."""
        show_sku = bool(options.get("show_sku"))
        show_discount = bool(options.get("show_discount"))
        show_taxes = bool(options.get("show_taxes"))
        description = esc(self._label("description", "Descripción"))
        quantity = esc(self._label("quantity", "Cantidad"))
        unit_price = esc(self._label("unit_price", "Precio unitario"))
        discount = esc(self._label("discount", "Desc. %"))
        taxes = esc(self._label("taxes", "Impuestos"))
        amount = esc(self._label("amount", "Importe"))
        empty = esc(self._label("no_lines", "Sin líneas para mostrar."))
        sku_xml = ""
        if show_sku:
            sku_xml = (
                '<span t-if="line.product_id and line.product_id.default_code" '
                'class="atlas-sku">[<t t-out="line.product_id.default_code"/>]</span> '
            )
        return f"""
<t t-set="atlas_lines" t-value="o._get_order_lines_to_report()"/>
<t t-set="atlas_product_lines"
   t-value="atlas_lines.filtered(lambda l: l.display_type == 'product')"/>
<t t-set="atlas_show_discount"
   t-value="{str(show_discount).lower()} and any(l.discount for l in atlas_product_lines)"/>
<t t-set="atlas_show_taxes"
   t-value="{str(show_taxes).lower()} and any(l.tax_ids for l in atlas_product_lines)"/>
<t t-set="atlas_colspan"
   t-value="3 + (1 if atlas_show_discount else 0) + (1 if atlas_show_taxes else 0)"/>
<table class="table atlas-lines">
  <thead>
    <tr>
      <th class="text-start">{description}</th>
      <th class="text-end">{quantity}</th>
      <th class="text-end">{unit_price}</th>
      <th t-if="atlas_show_discount" class="text-end">{discount}</th>
      <th t-if="atlas_show_taxes" class="text-end">{taxes}</th>
      <th class="text-end">{amount}</th>
    </tr>
  </thead>
  <tbody>
    <tr t-if="not atlas_lines">
      <td t-att-colspan="atlas_colspan" class="text-center atlas-empty">{empty}</td>
    </tr>
    <t t-foreach="atlas_lines" t-as="line">
      <tr t-if="line.display_type in ('line_section', 'line_subsection')"
          class="atlas-line-section">
        <td t-att-colspan="atlas_colspan">
          <span t-field="line.name" t-options='{{"widget": "text"}}'/>
        </td>
      </tr>
      <tr t-elif="line.display_type == 'line_note'" class="atlas-line-note">
        <td t-att-colspan="atlas_colspan">
          <span t-field="line.name" t-options='{{"widget": "text"}}'/>
        </td>
      </tr>
      <tr t-else="" class="atlas-line">
        <td class="atlas-line-desc">{sku_xml}<span t-field="line.name"
            t-options='{{"widget": "text"}}'/></td>
        <td class="text-end text-nowrap">
          <span t-field="line.product_uom_qty"/>
          <span t-field="line.product_uom_id" groups="uom.group_uom"/>
        </td>
        <td class="text-end text-nowrap"><span t-field="line.price_unit"/></td>
        <td t-if="atlas_show_discount" class="text-end text-nowrap">
          <span t-field="line.discount"/>%
        </td>
        <td t-if="atlas_show_taxes" class="text-end">
          <span t-out="', '.join([(t.tax_label or t.name) for t in line.tax_ids])"/>
        </td>
        <td class="text-end text-nowrap">
          <span t-if="o.company_price_include == 'tax_included'" t-field="line.price_total"
                t-options='{{"widget": "monetary", "display_currency": o.currency_id}}'/>
          <span t-else="" t-field="line.price_subtotal"
                t-options='{{"widget": "monetary", "display_currency": o.currency_id}}'/>
        </td>
      </tr>
    </t>
  </tbody>
</table>
"""

    def _terms_xml(self) -> str:
        """Condiciones del pedido, término de pago y posición fiscal."""
        title = esc(self._label("terms", "Términos y condiciones"))
        return f"""
<div class="atlas-notes">
  <div class="atlas-section-title">{title}</div>
  <div t-if="not is_html_empty(o.note)" class="atlas-note">
    <span t-field="o.note"/>
  </div>
  <div t-if="not is_html_empty(o.payment_term_id.note)" class="atlas-note">
    <span t-field="o.payment_term_id.note"/>
  </div>
  <div t-if="o.fiscal_position_id and not is_html_empty(o.fiscal_position_id.note)"
       class="atlas-note">
    <span t-field="o.fiscal_position_id.note"/>
  </div>
</div>
"""

    def _signature_xml(self, options: dict[str, Any]) -> str:
        """Firma registrada y línea de aceptación del cliente."""
        if self.variant_code == "order" and not self._enabled("signature"):
            return ""
        label = esc(self._label("signature", "Aceptación del cliente"))
        show_line = bool(options.get("show_acceptance"))
        signed = """
<div class="atlas-signed" t-if="o.signature and env.context.get('sale_include_signature')">
  <div class="atlas-signed-label"><strong>Firma registrada</strong></div>
  <img t-att-src="image_data_uri(o.signature)" class="atlas-signature-image"/>
  <div t-if="o.signed_by" class="atlas-signed-by"><span t-field="o.signed_by"/></div>
</div>
"""
        line = ""
        if show_line:
            line = f"""
<table class="atlas-signatures">
  <tr>
    <td style="width: 48%;">
      <div class="atlas-signature-line"></div>
      <div class="atlas-signature-caption">{label}</div>
    </td>
    <td style="width: 4%;"></td>
    <td style="width: 48%;">
      <div class="atlas-signature-line"></div>
      <div class="atlas-signature-caption">Asesor comercial</div>
    </td>
  </tr>
</table>
"""
        return signed + line


class PurchaseOrderProfile(ReportProfile):
    """Solicitudes de cotizacion (RFQ) y ordenes de compra."""

    code = "purchase.order"
    name = "Solicitudes de cotización y órdenes de compra"
    area = "Compras"
    model = "purchase.order"
    source_report_names = ("purchase.report_purchaseorder",)
    variants = (
        {
            "code": "rfq",
            "label": "Solicitud de cotización (RFQ)",
            "title": "Solicitud de cotización",
        },
        {"code": "po", "label": "Orden de compra", "title": "Orden de compra"},
    )
    labels = {
        "partner": ("Proveedor", "Proveedor"),
        "shipping": ("Dirección de entrega", "Entregar en"),
        "date": ("Fecha", "Fecha"),
        "expected": ("Entrega esperada", "Entrega esperada"),
        "reference": ("Referencia del proveedor", "Su referencia"),
        "buyer": ("Comprador", "Comprador"),
        "description": ("Descripción", "Descripción"),
        "quantity": ("Cantidad", "Cantidad"),
        "unit_price": ("Precio unitario", "Precio unitario"),
        "discount": ("Descuento", "Desc. %"),
        "taxes": ("Impuestos", "Impuestos"),
        "amount": ("Importe", "Importe"),
        "total": ("Total", "Total"),
        "terms": ("Condiciones", "Condiciones"),
        "draft": ("Estado borrador", "BORRADOR"),
        "cancelled": ("Estado cancelado", "CANCELADO"),
    }
    sections = (
        {"key": "header", "label": "Cabecera", "help": "Título, número y estado."},
        {"key": "parties", "label": "Proveedor", "help": "Datos del proveedor y entrega."},
        {
            "key": "meta",
            "label": "Datos de compra",
            "help": "Fecha, entrega, referencia y comprador.",
        },
        {
            "key": "lines",
            "label": "Detalle de líneas",
            "help": "Productos, cantidades, precios e impuestos.",
            "options": LINE_OPTIONS,
        },
        {"key": "totals", "label": "Totales", "help": "Subtotales, impuestos y total."},
        {"key": "terms", "label": "Condiciones", "help": "Notas y término de pago."},
    )

    def matches(self, doc: Any, source_report_name: str, variant_code: str) -> bool:
        """RFQ para borrador/enviada/aprobación pendiente; OC para el resto."""
        if source_report_name != "purchase.report_purchaseorder":
            return False
        expected = "rfq" if doc.state in ("draft", "sent", "to approve") else "po"
        return variant_code == expected

    def document_matches_variant(self, doc: Any, variant_code: str) -> bool:
        """Coincidencia de variante para vista previa y prueba de publicación."""
        is_rfq = doc.state in ("draft", "sent", "to approve")
        return (variant_code == "rfq") == is_rfq

    def get_documents(self, env: Any, company: Any, variant_code: str, limit: int = 100) -> Any:
        """Busca órdenes de compra que correspondan a la variante."""
        domain: list[Any] = [("company_id", "=", company.id)]
        if variant_code == "rfq":
            domain.append(("state", "in", ["draft", "sent", "to approve"]))
        else:
            domain.append(("state", "not in", ["draft", "sent", "to approve"]))
        return env["purchase.order"].sudo().search(domain, order="id desc", limit=limit)

    def render_section(self, key: str, options: dict[str, Any]) -> str:
        """Genera cada sección del formato de compras."""
        if key == "header":
            return self._header_xml()
        if key == "parties":
            return self._parties_xml(
                primary_label=self._label("partner", "Proveedor"),
                secondary_label=self._label("shipping", "Entregar en"),
                secondary_expr="o.dest_address_id",
                secondary_condition="o.dest_address_id",
            )
        if key == "meta":
            cells = [
                (self._label("date", "Fecha"), self._date_value("o.date_order")),
                (
                    self._label("expected", "Entrega esperada"),
                    self._date_value("o.date_planned"),
                ),
                (
                    self._label("reference", "Su referencia"),
                    self._text_value("o.partner_ref"),
                ),
                (self._label("buyer", "Comprador"), self._text_value("o.user_id.name")),
            ]
            return self._meta_xml(cells)
        if key == "lines":
            return self._lines_xml(options)
        if key == "totals":
            return self._totals_xml(global_discount_condition="True")
        if key == "terms":
            return self._terms_xml()
        return super().render_section(key, options)

    def _lines_xml(self, options: dict[str, Any]) -> str:
        """Tabla de líneas de la orden de compra."""
        show_sku = bool(options.get("show_sku"))
        show_discount = bool(options.get("show_discount"))
        show_taxes = bool(options.get("show_taxes"))
        description = esc(self._label("description", "Descripción"))
        quantity = esc(self._label("quantity", "Cantidad"))
        unit_price = esc(self._label("unit_price", "Precio unitario"))
        discount = esc(self._label("discount", "Desc. %"))
        taxes = esc(self._label("taxes", "Impuestos"))
        amount = esc(self._label("amount", "Importe"))
        empty = esc(self._label("no_lines", "Sin líneas para mostrar."))
        sku_xml = ""
        if show_sku:
            sku_xml = (
                '<span t-if="line.product_id and line.product_id.default_code" '
                'class="atlas-sku">[<t t-out="line.product_id.default_code"/>]</span> '
            )
        return f"""
<t t-set="atlas_lines"
   t-value="o.order_line.filtered(lambda l: l.display_type or l.product_qty != 0)"/>
<t t-set="atlas_product_lines"
   t-value="atlas_lines.filtered(lambda l: not l.display_type)"/>
<t t-set="atlas_show_discount"
   t-value="{str(show_discount).lower()} and any(l.discount for l in atlas_product_lines)"/>
<t t-set="atlas_show_taxes"
   t-value="{str(show_taxes).lower()} and any(l.tax_ids for l in atlas_product_lines)"/>
<t t-set="atlas_colspan"
   t-value="3 + (1 if atlas_show_discount else 0) + (1 if atlas_show_taxes else 0)"/>
<table class="table atlas-lines">
  <thead>
    <tr>
      <th class="text-start">{description}</th>
      <th class="text-end">{quantity}</th>
      <th class="text-end">{unit_price}</th>
      <th t-if="atlas_show_discount" class="text-end">{discount}</th>
      <th t-if="atlas_show_taxes" class="text-end">{taxes}</th>
      <th class="text-end">{amount}</th>
    </tr>
  </thead>
  <tbody>
    <tr t-if="not atlas_lines">
      <td t-att-colspan="atlas_colspan" class="text-center atlas-empty">{empty}</td>
    </tr>
    <t t-foreach="atlas_lines" t-as="line">
      <tr t-if="line.display_type in ('line_section', 'line_subsection')"
          class="atlas-line-section">
        <td t-att-colspan="atlas_colspan">
          <span t-field="line.name" t-options='{{"widget": "text"}}'/>
        </td>
      </tr>
      <tr t-elif="line.display_type == 'line_note'" class="atlas-line-note">
        <td t-att-colspan="atlas_colspan">
          <span t-field="line.name" t-options='{{"widget": "text"}}'/>
        </td>
      </tr>
      <tr t-else="" class="atlas-line">
        <td class="atlas-line-desc">{sku_xml}<span t-field="line.name"
            t-options='{{"widget": "text"}}'/></td>
        <td class="text-end text-nowrap">
          <span t-field="line.product_qty"/>
          <span t-field="line.product_uom_id" groups="uom.group_uom"/>
        </td>
        <td class="text-end text-nowrap"><span t-field="line.price_unit"/></td>
        <td t-if="atlas_show_discount" class="text-end text-nowrap">
          <span t-field="line.discount"/>%
        </td>
        <td t-if="atlas_show_taxes" class="text-end">
          <span t-out="', '.join([(t.tax_label or t.name) for t in line.tax_ids])"/>
        </td>
        <td class="text-end text-nowrap">
          <span t-field="line.price_subtotal"
                t-options='{{"widget": "monetary", "display_currency": o.currency_id}}'/>
        </td>
      </tr>
    </t>
  </tbody>
</table>
"""

    def _terms_xml(self) -> str:
        """Notas, término de pago y posición fiscal de la compra."""
        title = esc(self._label("terms", "Condiciones"))
        return f"""
<div class="atlas-notes">
  <div class="atlas-section-title">{title}</div>
  <div t-if="not is_html_empty(o.note)" class="atlas-note">
    <span t-field="o.note"/>
  </div>
  <div t-if="o.payment_term_id" class="atlas-note">
    <strong>Término de pago:</strong> <span t-field="o.payment_term_id"/>
  </div>
  <div t-if="o.payment_term_id and not is_html_empty(o.payment_term_id.note)"
       class="atlas-note">
    <span t-field="o.payment_term_id.note"/>
  </div>
  <div t-if="o.fiscal_position_id and not is_html_empty(o.fiscal_position_id.note)"
       class="atlas-note">
    <span t-field="o.fiscal_position_id.note"/>
  </div>
</div>
"""


class PurchaseQuotationProfile(ReportProfile):
    """Formato corto de solicitud de cotizacion de compras."""

    code = "purchase.quotation"
    name = "Solicitud de cotización corta (Compras)"
    area = "Compras"
    model = "purchase.order"
    source_report_names = ("purchase.report_purchasequotation",)
    variants = (
        {
            "code": "short",
            "label": "RFQ corto (sin precios)",
            "title": "Solicitud de cotización",
        },
    )
    labels = {
        "partner": ("Proveedor", "Proveedor"),
        "shipping": ("Dirección de entrega", "Entregar en"),
        "date": ("Fecha", "Fecha"),
        "expected": ("Entrega esperada", "Entrega esperada"),
        "reference": ("Referencia del proveedor", "Su referencia"),
        "buyer": ("Comprador", "Comprador"),
        "description": ("Descripción", "Descripción"),
        "quantity": ("Cantidad", "Cantidad"),
        "draft": ("Estado borrador", "BORRADOR"),
        "cancelled": ("Estado cancelado", "CANCELADO"),
    }
    sections = (
        {"key": "header", "label": "Cabecera", "help": "Título, número y estado."},
        {"key": "parties", "label": "Proveedor", "help": "Datos del proveedor y entrega."},
        {
            "key": "meta",
            "label": "Datos de compra",
            "help": "Fecha, entrega, referencia y comprador.",
        },
        {
            "key": "lines",
            "label": "Detalle de líneas",
            "help": "Descripción, fecha esperada y cantidad (sin precios).",
            "options": (
                {
                    "key": "show_sku",
                    "label": "Mostrar código de producto",
                    "type": "bool",
                    "default": True,
                },
            ),
        },
    )

    def matches(self, doc: Any, source_report_name: str, variant_code: str) -> bool:
        """El formato corto aplica a cualquier RFQ de la acción corta."""
        return source_report_name == "purchase.report_purchasequotation" and variant_code == "short"

    def document_matches_variant(self, doc: Any, variant_code: str) -> bool:
        """La variante corta admite solicitudes en borrador, enviadas o por aprobar."""
        return variant_code == "short" and doc.state in ("draft", "sent", "to approve")

    def get_documents(self, env: Any, company: Any, variant_code: str, limit: int = 100) -> Any:
        """Busca solicitudes de cotización de la compañía."""
        return (
            env["purchase.order"]
            .sudo()
            .search(
                [
                    ("company_id", "=", company.id),
                    ("state", "in", ["draft", "sent", "to approve"]),
                ],
                order="id desc",
                limit=limit,
            )
        )

    def render_section(self, key: str, options: dict[str, Any]) -> str:
        """Genera las secciones del formato corto de RFQ."""
        if key == "header":
            return self._header_xml()
        if key == "parties":
            return self._parties_xml(
                primary_label=self._label("partner", "Proveedor"),
                secondary_label=self._label("shipping", "Entregar en"),
                secondary_expr="o.dest_address_id",
                secondary_condition="o.dest_address_id",
            )
        if key == "meta":
            cells = [
                (self._label("date", "Fecha"), self._date_value("o.date_order")),
                (
                    self._label("expected", "Entrega esperada"),
                    self._date_value("o.date_planned"),
                ),
                (
                    self._label("reference", "Su referencia"),
                    self._text_value("o.partner_ref"),
                ),
                (self._label("buyer", "Comprador"), self._text_value("o.user_id.name")),
            ]
            return self._meta_xml(cells)
        if key == "lines":
            return self._lines_xml(options)
        return super().render_section(key, options)

    def _lines_xml(self, options: dict[str, Any]) -> str:
        """Tabla corta: descripción, fecha esperada y cantidad."""
        show_sku = bool(options.get("show_sku"))
        description = esc(self._label("description", "Descripción"))
        expected = esc(self._label("expected", "Entrega esperada"))
        quantity = esc(self._label("quantity", "Cantidad"))
        empty = esc(self._label("no_lines", "Sin líneas para mostrar."))
        sku_xml = ""
        if show_sku:
            sku_xml = (
                '<span t-if="line.product_id and line.product_id.default_code" '
                'class="atlas-sku">[<t t-out="line.product_id.default_code"/>]</span> '
            )
        return f"""
<t t-set="atlas_lines"
   t-value="o.order_line.filtered(lambda l: l.display_type or l.product_qty != 0)"/>
<table class="table atlas-lines atlas-lines-short">
  <thead>
    <tr>
      <th class="text-start">{description}</th>
      <th class="text-center">{expected}</th>
      <th class="text-end">{quantity}</th>
    </tr>
  </thead>
  <tbody>
    <tr t-if="not atlas_lines">
      <td colspan="3" class="text-center atlas-empty">{empty}</td>
    </tr>
    <t t-foreach="atlas_lines" t-as="line">
      <tr t-if="line.display_type in ('line_section', 'line_subsection')"
          class="atlas-line-section">
        <td colspan="3"><span t-field="line.name" t-options='{{"widget": "text"}}'/></td>
      </tr>
      <tr t-elif="line.display_type == 'line_note'" class="atlas-line-note">
        <td colspan="3"><span t-field="line.name" t-options='{{"widget": "text"}}'/></td>
      </tr>
      <tr t-else="" class="atlas-line">
        <td class="atlas-line-desc">{sku_xml}<span t-field="line.name"
            t-options='{{"widget": "text"}}'/></td>
        <td class="text-center"><span t-if="line.date_planned" t-field="line.date_planned"
            t-options='{{"widget": "date"}}'/><span t-else="" class="atlas-empty">—</span></td>
        <td class="text-end text-nowrap">
          <span t-field="line.product_qty"/>
          <span t-field="line.product_uom_id" groups="uom.group_uom"/>
        </td>
      </tr>
    </t>
  </tbody>
</table>
"""


class StockDeliveryProfile(ReportProfile):
    """Remisiones/notas de entrega y comprobantes de recepción de inventario."""

    code = "stock.delivery"
    name = "Remisiones y recepciones (Inventario)"
    area = "Inventario"
    model = "stock.picking"
    source_report_names = ("stock.report_deliveryslip",)
    variants = (
        {"code": "delivery", "label": "Remisión / nota de entrega", "title": "Nota de entrega"},
        {
            "code": "receipt",
            "label": "Comprobante de recepción",
            "title": "Comprobante de recepción",
        },
    )
    labels = {
        "partner": ("Cliente / Proveedor", ""),
        "origin": ("Origen", ""),
        "shipping_date": ("Fecha de envío", ""),
        "operator": ("Operador", ""),
        "warehouse": ("Almacén", ""),
        "product": ("Producto", ""),
        "ordered": ("Solicitado", ""),
        "delivered": ("Entregado", ""),
        "lot": ("Lote / Serie", ""),
        "quantity": ("Cantidad", ""),
        "no_lines": ("Sin productos", "Sin productos para mostrar."),
        "backorders": ("Cantidades pendientes por entregar", ""),
        "received_by": ("Recibido por", ""),
        "shipped_by": ("Despachado por", ""),
        "draft": ("Estado borrador", "BORRADOR"),
        "cancelled": ("Estado cancelado", "CANCELADO"),
    }
    sections = (
        {"key": "header", "label": "Cabecera", "help": "Título, número y estado."},
        {"key": "parties", "label": "Cliente / Proveedor", "help": "Datos del contacto."},
        {
            "key": "meta",
            "label": "Datos del traslado",
            "help": "Origen, fecha, operador y almacén.",
        },
        {
            "key": "lines",
            "label": "Detalle de productos",
            "help": "Cantidades solicitadas/entregadas o líneas entregadas con lote.",
            "options": (
                {
                    "key": "show_sku",
                    "label": "Mostrar código de producto",
                    "type": "bool",
                    "default": True,
                },
                {
                    "key": "show_lots",
                    "label": "Mostrar lote/serie en líneas entregadas",
                    "type": "bool",
                    "default": True,
                },
            ),
        },
        {
            "key": "backorder",
            "label": "Cantidades pendientes",
            "help": "Tabla de entregas pendientes (backorders).",
            "options": (
                {
                    "key": "show_sku",
                    "label": "Mostrar código de producto",
                    "type": "bool",
                    "default": True,
                },
            ),
        },
        {"key": "signature", "label": "Firmas", "help": "Líneas de recibido y despachado."},
    )
    _CODE_BY_VARIANT = {"delivery": "outgoing", "receipt": "incoming"}

    def _picking_code(self, variant_code: str) -> str | None:
        return self._CODE_BY_VARIANT.get(variant_code)

    def matches(self, doc: Any, source_report_name: str, variant_code: str) -> bool:
        """La variante depende del tipo de operación del picking."""
        code = self._picking_code(variant_code)
        return bool(
            code
            and source_report_name == "stock.report_deliveryslip"
            and doc.picking_type_id.code == code
        )

    def document_matches_variant(self, doc: Any, variant_code: str) -> bool:
        """Coincidencia por código de tipo de operación para vista previa."""
        return doc.picking_type_id.code == self._picking_code(variant_code)

    def get_documents(self, env: Any, company: Any, variant_code: str, limit: int = 100) -> Any:
        """Devuelve los pickings de salida o entrada de la compañía."""
        code = self._picking_code(variant_code)
        if not code:
            return env["stock.picking"].sudo().browse()
        return (
            env["stock.picking"]
            .sudo()
            .search(
                [
                    ("company_id", "=", company.id),
                    ("picking_type_id.code", "=", code),
                ],
                order="id desc",
                limit=limit,
            )
        )

    def render_section(self, key: str, options: dict[str, Any]) -> str:
        """Genera cada sección de remisión o recepción."""
        if key == "header":
            return self._header_xml()
        if key == "parties":
            default = "Proveedor" if self.variant_code == "receipt" else "Cliente"
            return self._parties_xml(primary_label=self._label("partner", default))
        if key == "meta":
            return self._meta_xml(self._meta_cells())
        if key == "lines":
            return self._lines_xml(options)
        if key == "backorder":
            return self._backorder_xml(options)
        if key == "signature":
            return self._signature_xml()
        return super().render_section(key, options)

    def _meta_cells(self) -> list[tuple[str, str]]:
        date_xml = (
            '<span t-if="o.state == \'done\' and o.date_done" t-field="o.date_done" '
            't-options=\'{"widget": "date"}\'/>'
            '<span t-elif="o.scheduled_date" t-field="o.scheduled_date" '
            't-options=\'{"widget": "date"}\'/>'
            '<span t-else="" class="atlas-empty">—</span>'
        )
        return [
            (self._label("origin", "Origen"), self._text_value("o.origin")),
            (self._label("shipping_date", "Fecha de envío"), date_xml),
            (self._label("operator", "Operador"), self._text_value("o.user_id.name")),
            (
                self._label("warehouse", "Almacén"),
                self._text_value("o.picking_type_id.warehouse_id.name"),
            ),
        ]

    def _sku_xml(self, record_var: str) -> str:
        return (
            f'<span t-if="{record_var}.product_id.default_code" class="atlas-sku">'
            f'[<t t-out="{record_var}.product_id.default_code"/>]</span> '
        )

    def _lines_xml(self, options: dict[str, Any]) -> str:
        product = esc(self._label("product", "Producto"))
        ordered = esc(self._label("ordered", "Solicitado"))
        delivered = esc(self._label("delivered", "Entregado"))
        lot = esc(self._label("lot", "Lote / Serie"))
        quantity = esc(self._label("quantity", "Cantidad"))
        empty = esc(self._label("no_lines", "Sin productos para mostrar."))
        sku = self._sku_xml("move") if options.get("show_sku") else ""
        sku_line = self._sku_xml("move_line") if options.get("show_sku") else ""
        lot_th = f'<th class="text-end">{lot}</th>' if options.get("show_lots") else ""
        lot_td = ""
        if options.get("show_lots"):
            lot_td = (
                '<td class="text-end">'
                '<span t-if="move_line.lot_id" t-field="move_line.lot_id.name"/>'
                '<span t-elif="move_line.lot_name" t-out="move_line.lot_name"/>'
                "</td>"
            )
        return f"""
<t t-set="atlas_pending" t-value="o.state != 'done'"/>
<t t-if="atlas_pending">
  <t t-set="atlas_lines" t-value="o.move_ids.filtered(lambda m: m.product_uom_qty)"/>
  <table class="table atlas-lines">
    <thead><tr>
      <th class="text-start">{product}</th>
      <th class="text-end">{ordered}</th>
      <th class="text-end">{delivered}</th>
    </tr></thead>
    <tbody>
      <tr t-if="not atlas_lines">
        <td colspan="3" class="text-center atlas-empty">{empty}</td>
      </tr>
      <tr t-foreach="atlas_lines" t-as="move">
        <td>{sku}<span t-out="move.product_id.name"/>
          <t t-if="move.description_picking and move.description_picking != move.product_id.name">
            <div t-if="move.description_picking != move.product_id.display_name"
                 class="atlas-note">
              <span t-out="move.description_picking" t-options='{{"widget": "text"}}'/>
            </div>
          </t>
        </td>
        <td class="text-end text-nowrap">
          <span t-field="move.product_uom_qty"/>
          <span t-field="move.product_uom" groups="uom.group_uom"/>
        </td>
        <td class="text-end text-nowrap">
          <span t-field="move.quantity"/>
          <span t-field="move.product_uom" groups="uom.group_uom"/>
        </td>
      </tr>
    </tbody>
  </table>
</t>
<t t-else="">
  <t t-set="atlas_lines" t-value="o.move_line_ids"/>
  <table class="table atlas-lines">
    <thead><tr>
      <th class="text-start">{product}</th>
      {lot_th}
      <th class="text-end">{quantity}</th>
    </tr></thead>
    <tbody>
      <tr t-if="not atlas_lines">
        <td colspan="3" class="text-center atlas-empty">{empty}</td>
      </tr>
      <tr t-foreach="atlas_lines" t-as="move_line">
        <td>{sku_line}<span t-out="move_line.product_id.name"/></td>
        {lot_td}
        <td class="text-end text-nowrap">
          <span t-field="move_line.quantity"/>
          <span t-field="move_line.product_uom_id" groups="uom.group_uom"/>
        </td>
      </tr>
    </tbody>
  </table>
</t>
"""

    def _backorder_xml(self, options: dict[str, Any]) -> str:
        product = esc(self._label("product", "Producto"))
        quantity = esc(self._label("quantity", "Cantidad"))
        title = esc(self._label("backorders", "Cantidades pendientes por entregar"))
        sku = self._sku_xml("move") if options.get("show_sku") else ""
        return f"""
<t t-set="atlas_backorders"
   t-value="o.backorder_ids.filtered(lambda x: x.state not in ('done', 'cancel'))"/>
<t t-set="atlas_backorder_lines"
   t-value="atlas_backorders.mapped('move_ids').filtered(lambda m: m.product_uom_qty)"/>
<div t-if="atlas_backorder_lines">
  <div class="atlas-section-title">{title}</div>
  <table class="table atlas-lines">
    <thead><tr>
      <th class="text-start">{product}</th>
      <th class="text-end">{quantity}</th>
    </tr></thead>
    <tbody>
      <tr t-foreach="atlas_backorder_lines" t-as="move">
        <td>{sku}<span t-out="move.product_id.name"/></td>
        <td class="text-end text-nowrap">
          <span t-field="move.product_uom_qty"/>
          <span t-field="move.product_uom" groups="uom.group_uom"/>
        </td>
      </tr>
    </tbody>
  </table>
</div>
"""

    def _signature_xml(self) -> str:
        received = esc(self._label("received_by", "Recibido por"))
        shipped = esc(self._label("shipped_by", "Despachado por"))
        return f"""
<table class="atlas-signatures">
  <tr>
    <td style="width: 48%;">
      <div class="atlas-signature-line"></div>
      <div class="atlas-signature-caption">{received}</div>
    </td>
    <td style="width: 4%;"></td>
    <td style="width: 48%;">
      <div class="atlas-signature-line"></div>
      <div class="atlas-signature-caption">{shipped}</div>
    </td>
  </tr>
</table>
"""


class StockPickingProfile(ReportProfile):
    """Operaciones de picking (lista de movimientos y ubicaciones)."""

    code = "stock.picking"
    name = "Operaciones de picking (Inventario)"
    area = "Inventario"
    model = "stock.picking"
    source_report_names = ("stock.report_picking",)
    variants = (
        {
            "code": "operations",
            "label": "Operaciones de picking",
            "title": "Operaciones de picking",
        },
    )
    labels = {
        "partner": ("Cliente / Contacto", "Cliente / Contacto"),
        "warehouse": ("Almacén", "Almacén"),
        "origin": ("Origen", "Origen"),
        "date": ("Fecha", "Fecha"),
        "operator": ("Operador", "Operador"),
        "state": ("Estado", "Estado"),
        "product": ("Producto", "Producto"),
        "demand": ("Demanda", "Demanda"),
        "done": ("Hecho", "Hecho"),
        "from": ("Desde", "Desde"),
        "to": ("Hasta", "Hasta"),
        "instructions": ("Instrucciones", "Instrucciones"),
        "no_lines": ("Sin movimientos", "Sin movimientos para mostrar."),
        "draft": ("Estado borrador", "BORRADOR"),
        "cancelled": ("Estado cancelado", "CANCELADO"),
    }
    sections = (
        {"key": "header", "label": "Cabecera", "help": "Título, número y estado."},
        {
            "key": "parties",
            "label": "Contacto y almacén",
            "help": "Contacto y almacén del picking.",
        },
        {
            "key": "meta",
            "label": "Datos de la operación",
            "help": "Origen, fecha, operador y estado.",
        },
        {
            "key": "lines",
            "label": "Movimientos",
            "help": "Productos, cantidades y ubicaciones de origen/destino.",
            "options": (
                {
                    "key": "show_sku",
                    "label": "Mostrar código de producto",
                    "type": "bool",
                    "default": True,
                },
                {
                    "key": "show_demand",
                    "label": "Mostrar columna Demanda",
                    "type": "bool",
                    "default": True,
                },
                {
                    "key": "show_locations",
                    "label": "Mostrar ubicaciones Desde/Hasta",
                    "type": "bool",
                    "default": True,
                },
            ),
        },
        {"key": "instructions", "label": "Instrucciones", "help": "Instrucciones de la operación."},
    )

    def matches(self, doc: Any, source_report_name: str, variant_code: str) -> bool:
        """Coincide con la acción de operaciones de picking."""
        return source_report_name == "stock.report_picking" and variant_code == "operations"

    def document_matches_variant(self, doc: Any, variant_code: str) -> bool:
        """Cualquier picking corresponde a la variante de operaciones."""
        return variant_code == "operations"

    def get_documents(self, env: Any, company: Any, variant_code: str, limit: int = 100) -> Any:
        """Devuelve los pickings de la compañía para la vista previa."""
        return (
            env["stock.picking"]
            .sudo()
            .search([("company_id", "=", company.id)], order="id desc", limit=limit)
        )

    def render_section(self, key: str, options: dict[str, Any]) -> str:
        """Genera cada sección de operaciones de picking."""
        if key == "header":
            return self._header_xml()
        if key == "parties":
            return self._parties_xml()
        if key == "meta":
            return self._meta_xml(self._meta_cells())
        if key == "lines":
            return self._lines_xml(options)
        if key == "instructions":
            return self._instructions_xml()
        return super().render_section(key, options)

    def _parties_xml(self) -> str:
        partner_label = esc(self._label("partner", "Cliente / Contacto"))
        warehouse_label = esc(self._label("warehouse", "Almacén"))
        primary = f"""
<td class="atlas-party"
    t-att-style="'width: 48%;' if o.picking_type_id.warehouse_id else 'width: 100%;'">
  <div class="atlas-kicker">{partner_label}</div>
  {self._contact_xml("o.partner_id")}
</td>"""
        secondary = f"""
<td t-if="o.picking_type_id.warehouse_id"
    class="atlas-party atlas-party-secondary" style="width: 48%;">
  <div class="atlas-kicker">{warehouse_label}</div>
  <div t-if="o.picking_type_id.warehouse_id.partner_id">
    {self._contact_xml("o.picking_type_id.warehouse_id.partner_id")}
  </div>
  <div t-else="" class="atlas-note">
    <span t-out="o.picking_type_id.warehouse_id.name"/>
  </div>
</td>"""
        return f'<table class="atlas-parties"><tr>{primary}{secondary}</tr></table>'

    def _meta_cells(self) -> list[tuple[str, str]]:
        date_xml = (
            '<span t-if="o.state == \'done\' and o.date_done" t-field="o.date_done" '
            't-options=\'{"widget": "date"}\'/>'
            '<span t-elif="o.scheduled_date" t-field="o.scheduled_date" '
            't-options=\'{"widget": "date"}\'/>'
            '<span t-else="" class="atlas-empty">—</span>'
        )
        return [
            (self._label("origin", "Origen"), self._text_value("o.origin")),
            (self._label("date", "Fecha"), date_xml),
            (self._label("operator", "Operador"), self._text_value("o.user_id.name")),
            (self._label("state", "Estado"), '<span t-field="o.state"/>'),
        ]

    def _lines_xml(self, options: dict[str, Any]) -> str:
        product = esc(self._label("product", "Producto"))
        demand = esc(self._label("demand", "Demanda"))
        done = esc(self._label("done", "Hecho"))
        origin = esc(self._label("from", "Desde"))
        destination = esc(self._label("to", "Hasta"))
        empty = esc(self._label("no_lines", "Sin movimientos para mostrar."))
        sku = self._sku_xml("move") if options.get("show_sku") else ""
        demand_th = f'<th class="text-end">{demand}</th>' if options.get("show_demand") else ""
        demand_td = ""
        if options.get("show_demand"):
            demand_td = (
                '<td class="text-end text-nowrap">'
                '<span t-field="move.product_uom_qty"/>'
                '<span t-field="move.product_uom" groups="uom.group_uom"/>'
                "</td>"
            )
        location_th = ""
        location_td = ""
        colspan = 2 + int(bool(options.get("show_demand")))
        if options.get("show_locations"):
            location_th = (
                f'<th class="text-start">{origin}</th><th class="text-start">{destination}</th>'
            )
            location_td = (
                '<td><span t-out="move.location_id.display_name"/></td>'
                '<td><span t-out="move.location_dest_id.display_name"/></td>'
            )
            colspan += 2
        return f"""
<t t-set="atlas_lines"
   t-value="o.move_ids.filtered(lambda m: m.product_uom_qty or m.quantity)"/>
<table class="table atlas-lines">
  <thead><tr>
    <th class="text-start">{product}</th>
    {demand_th}
    <th class="text-end">{done}</th>
    {location_th}
  </tr></thead>
  <tbody>
    <tr t-if="not atlas_lines">
      <td colspan="{colspan}" class="text-center atlas-empty">{empty}</td>
    </tr>
    <tr t-foreach="atlas_lines" t-as="move">
      <td>{sku}<span t-out="move.product_id.name"/>
        <t t-if="move.description_picking and move.description_picking != move.product_id.name">
          <div t-if="move.description_picking != move.product_id.display_name"
               class="atlas-note">
            <span t-out="move.description_picking" t-options='{{"widget": "text"}}'/>
          </div>
        </t>
      </td>
      {demand_td}
      <td class="text-end text-nowrap">
        <span t-field="move.quantity"/>
        <span t-field="move.product_uom" groups="uom.group_uom"/>
      </td>
      {location_td}
    </tr>
  </tbody>
</table>
"""

    def _sku_xml(self, record_var: str) -> str:
        return (
            f'<span t-if="{record_var}.product_id.default_code" class="atlas-sku">'
            f'[<t t-out="{record_var}.product_id.default_code"/>]</span> '
        )

    def _instructions_xml(self) -> str:
        title = esc(self._label("instructions", "Instrucciones"))
        return f"""
<div t-if="o.picking_warning_text">
  <div class="atlas-section-title">{title}</div>
  <div class="atlas-note"><span t-field="o.picking_warning_text"/></div>
</div>
"""


class AccountPaymentProfile(ReportProfile):
    """Recibos de pago de cliente (cobro) y de proveedor (egreso)."""

    code = "account.payment"
    name = "Recibos de pago (Contabilidad)"
    area = "Contabilidad"
    model = "account.payment"
    source_report_names = ("account.report_payment_receipt",)
    variants = (
        {"code": "inbound", "label": "Recibo de pago (cobro)", "title": "Recibo de pago"},
        {
            "code": "outbound",
            "label": "Recibo de pago (egreso)",
            "title": "Comprobante de pago",
        },
    )
    labels = {
        "partner": ("Cliente / Proveedor", ""),
        "date": ("Fecha", "Fecha"),
        "method": ("Método de pago", "Método de pago"),
        "journal": ("Diario", "Diario"),
        "memo": ("Concepto", "Concepto"),
        "amount": ("Importe del pago", "Importe del pago"),
        "invoices": ("Facturas conciliadas", "Facturas conciliadas"),
        "document": ("Documento", "Documento"),
        "invoice_date": ("Fecha", "Fecha"),
        "reference": ("Referencia", "Referencia"),
        "total": ("Total", "Total"),
        "balance": ("Saldo pendiente", "Saldo pendiente"),
        "draft": ("Estado borrador", "BORRADOR"),
        "cancelled": ("Estado cancelado", "CANCELADO"),
    }
    sections = (
        {"key": "header", "label": "Cabecera", "help": "Título, número y estado."},
        {"key": "parties", "label": "Cliente / Proveedor", "help": "Datos del contacto."},
        {"key": "meta", "label": "Datos del pago", "help": "Fecha, método, diario y concepto."},
        {"key": "amount", "label": "Importe", "help": "Importe del pago en su moneda."},
        {
            "key": "invoices",
            "label": "Facturas conciliadas",
            "help": "Facturas o bills conciliadas.",
        },
    )

    def matches(self, doc: Any, source_report_name: str, variant_code: str) -> bool:
        """La variante coincide con el tipo de pago (cobro o egreso)."""
        return (
            source_report_name == "account.report_payment_receipt"
            and doc.payment_type == variant_code
        )

    def document_matches_variant(self, doc: Any, variant_code: str) -> bool:
        """Coincidencia por tipo de pago para vista previa y publicación."""
        return doc.payment_type == variant_code

    def get_documents(self, env: Any, company: Any, variant_code: str, limit: int = 100) -> Any:
        """Pagos de la compañía del tipo solicitado."""
        return (
            env["account.payment"]
            .sudo()
            .search(
                [
                    ("company_id", "=", company.id),
                    ("payment_type", "=", variant_code),
                ],
                order="id desc",
                limit=limit,
            )
        )

    def render_section(self, key: str, options: dict[str, Any]) -> str:
        """Genera cada sección del recibo de pago."""
        if key == "header":
            return self._header_xml()
        if key == "parties":
            default = "Cliente" if self.variant_code == "inbound" else "Proveedor"
            return self._parties_xml(primary_label=self._label("partner", default))
        if key == "meta":
            cells = [
                (self._label("date", "Fecha"), self._date_value("o.date")),
                (
                    self._label("method", "Método de pago"),
                    self._text_value("o.payment_method_line_id.name"),
                ),
                (
                    self._label("journal", "Diario"),
                    self._text_value("o.journal_id.name"),
                ),
                (
                    self._label("memo", "Concepto"),
                    self._text_value("o.memo or o.name"),
                ),
            ]
            return self._meta_xml(cells)
        if key == "amount":
            return self._amount_xml()
        if key == "invoices":
            return self._invoices_xml()
        return super().render_section(key, options)

    def _amount_xml(self) -> str:
        label = esc(self._label("amount", "Importe del pago"))
        return f"""
<div class="atlas-amount-box">
  <div class="atlas-amount-label">{label}</div>
  <div class="atlas-amount-value">
    <span t-field="o.amount"
          t-options='{{"widget": "monetary", "display_currency": o.currency_id}}'/>
  </div>
</div>
"""

    def _invoices_xml(self) -> str:
        title = esc(self._label("invoices", "Facturas conciliadas"))
        document = esc(self._label("document", "Documento"))
        invoice_date = esc(self._label("invoice_date", "Fecha"))
        reference = esc(self._label("reference", "Referencia"))
        total = esc(self._label("total", "Total"))
        balance = esc(self._label("balance", "Saldo pendiente"))
        return f"""
<t t-set="atlas_invoices"
   t-value="o.reconciled_invoice_ids or o.reconciled_bill_ids"/>
<div t-if="atlas_invoices">
  <div class="atlas-section-title">{title}</div>
  <table class="table atlas-lines">
    <thead><tr>
      <th class="text-start">{document}</th>
      <th class="text-start">{invoice_date}</th>
      <th class="text-start">{reference}</th>
      <th class="text-end">{total}</th>
      <th class="text-end">{balance}</th>
    </tr></thead>
    <tbody>
      <tr t-foreach="atlas_invoices" t-as="inv">
        <td><span t-field="inv.name"/></td>
        <td><span t-field="inv.invoice_date"/></td>
        <td><span t-out="inv.ref or ''"/></td>
        <td class="text-end text-nowrap">
          <span t-field="inv.amount_total"
                t-options='{{"widget": "monetary", "display_currency": inv.currency_id}}'/>
        </td>
        <td class="text-end text-nowrap">
          <span t-field="inv.amount_residual"
                t-options='{{"widget": "monetary", "display_currency": inv.currency_id}}'/>
        </td>
      </tr>
    </tbody>
  </table>
</div>
"""


class AccountStatementProfile(ReportProfile):
    """Estados de cuenta bancarios y de caja."""

    code = "account.statement"
    name = "Estados de cuenta (Contabilidad)"
    area = "Contabilidad"
    model = "account.bank.statement"
    source_report_names = ("account.report_statement",)
    variants = (
        {
            "code": "bank",
            "label": "Estado de cuenta bancario",
            "title": "Estado de cuenta bancario",
        },
        {
            "code": "cash",
            "label": "Estado de cuenta de caja",
            "title": "Estado de cuenta de caja",
        },
    )
    labels = {
        "journal": ("Diario", "Diario"),
        "bank_account": ("Cuenta bancaria", "Cuenta bancaria"),
        "journal_code": ("Código", "Código"),
        "date": ("Fecha", "Fecha"),
        "starting_balance": ("Saldo inicial", "Saldo inicial"),
        "ending_balance": ("Saldo final", "Saldo final"),
        "line_date": ("Fecha", "Fecha"),
        "reference": ("Referencia", "Referencia"),
        "counterpart": ("Contraparte", "Contraparte"),
        "account_number": ("Cuenta", "Cuenta"),
        "amount": ("Importe", "Importe"),
        "no_lines": ("Sin movimientos", "Sin movimientos para mostrar."),
    }
    sections = (
        {"key": "header", "label": "Cabecera", "help": "Título y nombre del estado."},
        {"key": "account", "label": "Datos del diario", "help": "Diario, cuenta, código y fecha."},
        {
            "key": "balances",
            "label": "Saldos",
            "help": "Saldo inicial y saldo final con sus fechas.",
        },
        {"key": "lines", "label": "Movimientos", "help": "Detalle de líneas del estado de cuenta."},
    )

    def matches(self, doc: Any, source_report_name: str, variant_code: str) -> bool:
        """La variante coincide con el tipo de diario (banco o caja)."""
        return (
            source_report_name == "account.report_statement"
            and bool(doc.journal_id)
            and doc.journal_id.type == variant_code
        )

    def document_matches_variant(self, doc: Any, variant_code: str) -> bool:
        """Coincidencia por tipo de diario para vista previa y publicación."""
        return bool(doc.journal_id) and doc.journal_id.type == variant_code

    def get_documents(self, env: Any, company: Any, variant_code: str, limit: int = 100) -> Any:
        """Estados de cuenta de la compañía para el tipo de diario indicado."""
        return (
            env["account.bank.statement"]
            .sudo()
            .search(
                [
                    ("company_id", "=", company.id),
                    ("journal_id.type", "=", variant_code),
                ],
                order="id desc",
                limit=limit,
            )
        )

    def render_section(self, key: str, options: dict[str, Any]) -> str:
        """Genera cada sección del estado de cuenta."""
        if key == "header":
            return self._header_xml()
        if key == "account":
            cells = [
                (self._label("journal", "Diario"), self._text_value("o.journal_id.display_name")),
                (
                    self._label("bank_account", "Cuenta bancaria"),
                    self._text_value("o.journal_id.bank_account_id.display_name"),
                ),
                (self._label("journal_code", "Código"), self._text_value("o.journal_id.code")),
                (self._label("date", "Fecha"), self._date_value("o.date")),
            ]
            return self._meta_xml(cells)
        if key == "balances":
            return self._balances_xml()
        if key == "lines":
            return self._lines_xml()
        return super().render_section(key, options)

    def _balances_xml(self) -> str:
        starting = esc(self._label("starting_balance", "Saldo inicial"))
        ending = esc(self._label("ending_balance", "Saldo final"))
        return f"""
<table class="atlas-statement-summary">
  <tr>
    <td><strong>{starting}</strong></td>
    <td>
      <span t-if="o.line_ids"
            t-out="o.line_ids.sorted(lambda line: line.date)[0].date"
            t-options='{{"widget": "date"}}'/>
      <span t-else="" class="atlas-empty">—</span>
    </td>
    <td class="text-end"><strong><span t-field="o.balance_start"/></strong></td>
  </tr>
  <tr>
    <td><strong>{ending}</strong></td>
    <td>
      <span t-if="o.line_ids"
            t-out="o.line_ids.sorted(lambda line: line.date)[-1].date"
            t-options='{{"widget": "date"}}'/>
      <span t-else="" class="atlas-empty">—</span>
    </td>
    <td class="text-end"><strong><span t-field="o.balance_end_real"/></strong></td>
  </tr>
</table>
"""

    def _lines_xml(self) -> str:
        line_date = esc(self._label("line_date", "Fecha"))
        reference = esc(self._label("reference", "Referencia"))
        counterpart = esc(self._label("counterpart", "Contraparte"))
        account_number = esc(self._label("account_number", "Cuenta"))
        amount = esc(self._label("amount", "Importe"))
        empty = esc(self._label("no_lines", "Sin movimientos para mostrar."))
        return f"""
<t t-set="atlas_lines" t-value="o.line_ids"/>
<table class="table atlas-lines">
  <thead><tr>
    <th class="text-start">{line_date}</th>
    <th class="text-start">{reference}</th>
    <th class="text-start">{counterpart}</th>
    <th class="text-start">{account_number}</th>
    <th class="text-end">{amount}</th>
  </tr></thead>
  <tbody>
    <tr t-if="not atlas_lines">
      <td colspan="5" class="text-center atlas-empty">{empty}</td>
    </tr>
    <tr t-foreach="atlas_lines" t-as="line">
      <td class="text-nowrap"><span t-field="line.date" t-options='{{"widget": "date"}}'/></td>
      <td><span t-field="line.payment_ref"/></td>
      <td>
        <span t-if="line.partner_id" t-out="line.partner_id.name"/>
        <span t-if="line.partner_bank_id and line.partner_bank_id.partner_id != line.partner_id"
              class="atlas-note">
          (<t t-out="line.partner_bank_id.partner_id.name"/>)
        </span>
      </td>
      <td>
        <span t-if="line.partner_bank_id or line.account_number"
              t-out="line.account_number or line.partner_bank_id.acc_number"/>
      </td>
      <td class="text-end text-nowrap">
        <span t-att-class="'text-danger' if line.amount &lt; 0 else ''"
              t-field="line.amount"/>
      </td>
    </tr>
  </tbody>
</table>
"""


class StockReturnProfile(ReportProfile):
    """Comprobante de devolución para paquetes de retorno."""

    code = "stock.return"
    name = "Comprobantes de devolución (Inventario)"
    area = "Inventario"
    model = "stock.picking"
    source_report_names = ("stock.report_return_document",)
    variants = (
        {
            "code": "return",
            "label": "Comprobante de devolución",
            "title": "Devolución",
        },
    )
    labels = {
        "return_address": ("Dirección de devolución", "Dirección de devolución"),
        "document": ("Documento", "Documento"),
        "origin": ("Origen", "Origen"),
        "date": ("Fecha", "Fecha"),
        "operator": ("Operador", "Operador"),
        "instructions": ("Instrucciones de devolución", "Instrucciones de devolución"),
        "barcode": ("Código de barras", "Código de barras"),
        "draft": ("Estado borrador", "BORRADOR"),
        "cancelled": ("Estado cancelado", "CANCELADO"),
    }
    default_instructions = (
        "Coloque este documento dentro de su paquete de devolución. "
        "El paquete debe enviarse a la dirección indicada."
    )
    sections = (
        {"key": "header", "label": "Cabecera", "help": "Título, número y estado."},
        {
            "key": "return_address",
            "label": "Dirección de devolución",
            "help": "Contacto de retorno.",
        },
        {
            "key": "meta",
            "label": "Datos de la devolución",
            "help": "Documento, origen, fecha y operador.",
        },
        {"key": "barcode", "label": "Código de barras", "help": "Código de barras del documento."},
        {
            "key": "instructions",
            "label": "Instrucciones de devolución",
            "help": "Texto para incluir dentro del paquete.",
            "options": (
                {
                    "key": "text",
                    "label": "Texto de instrucciones",
                    "type": "textarea",
                    "default": default_instructions,
                    "max_length": 600,
                },
            ),
        },
    )

    def matches(self, doc: Any, source_report_name: str, variant_code: str) -> bool:
        """Coincide con el reporte de comprobante de devolución."""
        return source_report_name == "stock.report_return_document" and variant_code == "return"

    def document_matches_variant(self, doc: Any, variant_code: str) -> bool:
        """Cualquier picking corresponde a la variante de devolución."""
        return variant_code == "return"

    def get_documents(self, env: Any, company: Any, variant_code: str, limit: int = 100) -> Any:
        """Devuelve los pickings de la compañía para la vista previa del comprobante."""
        return (
            env["stock.picking"]
            .sudo()
            .search([("company_id", "=", company.id)], order="id desc", limit=limit)
        )

    def render_section(self, key: str, options: dict[str, Any]) -> str:
        """Genera cada sección del comprobante de devolución."""
        if key == "header":
            return self._header_xml()
        if key == "return_address":
            return self._return_address_xml()
        if key == "meta":
            return self._meta_xml(self._meta_cells())
        if key == "barcode":
            return self._barcode_xml()
        if key == "instructions":
            return self._instructions_xml(options)
        return super().render_section(key, options)

    def _return_address_xml(self) -> str:
        label = esc(self._label("return_address", "Dirección de devolución"))
        partner_expr = (
            "(o if o.picking_type_code == 'incoming' else o.location_id.warehouse_id).partner_id"
        )
        return f"""
<table class="atlas-parties"><tr>
  <td class="atlas-party" style="width: 100%;">
    <div class="atlas-kicker">{label}</div>
    {self._contact_xml(partner_expr)}
  </td>
</tr></table>
"""

    def _meta_cells(self) -> list[tuple[str, str]]:
        date_xml = (
            '<span t-if="o.state == \'done\' and o.date_done" t-field="o.date_done" '
            't-options=\'{"widget": "date"}\'/>'
            '<span t-elif="o.scheduled_date" t-field="o.scheduled_date" '
            't-options=\'{"widget": "date"}\'/>'
            '<span t-else="" class="atlas-empty">—</span>'
        )
        return [
            (self._label("document", "Documento"), self._text_value("o.name")),
            (self._label("origin", "Origen"), self._text_value("o.origin")),
            (self._label("date", "Fecha"), date_xml),
            (self._label("operator", "Operador"), self._text_value("o.user_id.name")),
        ]

    def _barcode_xml(self) -> str:
        label = esc(self._label("barcode", "Código de barras"))
        return f"""
<div class="atlas-barcode">
  <div class="atlas-kicker">{label}</div>
  <span t-field="o.name"
        t-options='{{"widget": "barcode", "img_style": "width: 260px; height: 64px;"}}'/>
  <div class="atlas-note"><span t-out="o.name"/></div>
</div>
"""

    def _instructions_xml(self, options: dict[str, Any]) -> str:
        text = options.get("text") or self.default_instructions
        title = esc(self._label("instructions", "Instrucciones de devolución"))
        return f"""
<div class="atlas-return-instructions">
  <div class="atlas-section-title">{title}</div>
  <div class="atlas-custom-text">{esc(text)}</div>
</div>
"""


class MrpProductionProfile(ReportProfile):
    """Órdenes de fabricación con producto, cantidades, componentes y operaciones."""

    code = "mrp.production"
    name = "Órdenes de fabricación (Fabricación)"
    area = "Fabricación"
    model = "mrp.production"
    source_report_names = ("mrp.report_mrporder",)
    variants = (
        {
            "code": "manufacturing",
            "label": "Orden de fabricación",
            "title": "Orden de fabricación",
        },
    )
    labels = {
        "product": ("Producto a fabricar", "Producto a fabricar"),
        "description": ("Descripción", "Descripción"),
        "quantity": ("Cantidad a producir", "Cantidad a producir"),
        "producing": ("Cantidad en proceso", "Cantidad en proceso"),
        "origin": ("Origen", "Origen"),
        "responsible": ("Responsable", "Responsable"),
        "deadline": ("Fecha límite", "Fecha límite"),
        "state": ("Estado", "Estado"),
        "barcode": ("Código de barras", "Código de barras"),
        "components": ("Componentes", "Componentes"),
        "component": ("Componente", "Componente"),
        "to_consume": ("Por consumir", "Por consumir"),
        "consumed": ("Consumido", "Consumido"),
        "no_components": ("Sin componentes", "Sin componentes para mostrar."),
        "operations": ("Operaciones", "Operaciones"),
        "operation": ("Operación", "Operación"),
        "workcenter": ("Centro de trabajo", "Centro de trabajo"),
        "expected_duration": ("Duración esperada (min)", "Duración esperada (min)"),
        "actual_duration": ("Duración real (min)", "Duración real (min)"),
        "draft": ("Estado borrador", "BORRADOR"),
        "cancelled": ("Estado cancelado", "CANCELADO"),
    }
    sections = (
        {"key": "header", "label": "Cabecera", "help": "Título, número y estado."},
        {
            "key": "product",
            "label": "Producto y cantidades",
            "help": "Producto a fabricar, descripción y cantidades.",
        },
        {
            "key": "meta",
            "label": "Datos de la orden",
            "help": "Origen, responsable, fecha límite y estado.",
        },
        {"key": "barcode", "label": "Código de barras", "help": "Código de barras de la orden."},
        {
            "key": "components",
            "label": "Componentes",
            "help": "Materiales por consumir y consumidos.",
            "options": (
                {
                    "key": "show_sku",
                    "label": "Mostrar código de producto",
                    "type": "bool",
                    "default": True,
                },
            ),
        },
        {
            "key": "workorders",
            "label": "Operaciones",
            "help": "Operaciones, centros de trabajo y duraciones.",
        },
    )

    def matches(self, doc: Any, source_report_name: str, variant_code: str) -> bool:
        """Coincide con la acción de orden de fabricación."""
        return source_report_name == "mrp.report_mrporder" and variant_code == "manufacturing"

    def document_matches_variant(self, doc: Any, variant_code: str) -> bool:
        """Cualquier orden de fabricación corresponde a la variante."""
        return variant_code == "manufacturing"

    def get_documents(self, env: Any, company: Any, variant_code: str, limit: int = 100) -> Any:
        """Devuelve las órdenes de fabricación de la compañía."""
        return (
            env["mrp.production"]
            .sudo()
            .search([("company_id", "=", company.id)], order="id desc", limit=limit)
        )

    def render_section(self, key: str, options: dict[str, Any]) -> str:
        """Genera cada sección de la orden de fabricación."""
        if key == "header":
            return self._header_xml()
        if key == "product":
            return self._product_xml()
        if key == "meta":
            return self._meta_xml(self._meta_cells())
        if key == "barcode":
            return self._barcode_xml()
        if key == "components":
            return self._components_xml(options)
        if key == "workorders":
            return self._workorders_xml()
        return super().render_section(key, options)

    def _product_xml(self) -> str:
        product = esc(self._label("product", "Producto a fabricar"))
        description = esc(self._label("description", "Descripción"))
        quantity = esc(self._label("quantity", "Cantidad a producir"))
        producing = esc(self._label("producing", "Cantidad en proceso"))
        return f"""
<table class="atlas-parties"><tr>
  <td class="atlas-party" style="width: 48%;">
    <div class="atlas-kicker">{product}</div>
    <div class="atlas-qty"><span t-field="o.product_id.display_name"/></div>
    <div t-if="o.product_description_variants" class="atlas-note">
      <strong>{description}:</strong>
      <span t-field="o.product_description_variants"/>
    </div>
  </td>
  <td class="atlas-party atlas-party-secondary" style="width: 48%;">
    <div class="atlas-kicker">{quantity}</div>
    <div class="atlas-qty">
      <span t-field="o.product_qty"/>
      <span t-field="o.product_uom_id" groups="uom.group_uom"/>
    </div>
    <div t-if="o.qty_producing" class="atlas-note">
      <strong>{producing}:</strong>
      <span t-field="o.qty_producing"/>
      <span t-field="o.product_uom_id" groups="uom.group_uom"/>
    </div>
  </td>
</tr></table>
"""

    def _meta_cells(self) -> list[tuple[str, str]]:
        return [
            (self._label("origin", "Origen"), self._text_value("o.origin")),
            (
                self._label("responsible", "Responsable"),
                self._text_value("o.user_id.name"),
            ),
            (
                self._label("deadline", "Fecha límite"),
                self._date_value("o.date_deadline"),
            ),
            (self._label("state", "Estado"), '<span t-field="o.state"/>'),
        ]

    def _barcode_xml(self) -> str:
        label = esc(self._label("barcode", "Código de barras"))
        return f"""
<div class="atlas-barcode">
  <div class="atlas-kicker">{label}</div>
  <span t-field="o.name"
        t-options='{{"widget": "barcode", "img_style": "width: 260px; height: 64px;"}}'/>
  <div class="atlas-note"><span t-out="o.name"/></div>
</div>
"""

    def _components_xml(self, options: dict[str, Any]) -> str:
        title = esc(self._label("components", "Componentes"))
        component = esc(self._label("component", "Componente"))
        to_consume = esc(self._label("to_consume", "Por consumir"))
        consumed = esc(self._label("consumed", "Consumido"))
        empty = esc(self._label("no_components", "Sin componentes para mostrar."))
        sku = ""
        if options.get("show_sku"):
            sku = (
                '<span t-if="move.product_id.default_code" class="atlas-sku">'
                '[<t t-out="move.product_id.default_code"/>]</span> '
            )
        return f"""
<t t-set="atlas_components" t-value="o.move_raw_ids"/>
<t t-set="atlas_has_consumed"
   t-value="o.state in ('progress', 'to_close', 'done')"/>
<div class="atlas-section-title">{title}</div>
<table class="table atlas-lines">
  <thead><tr>
    <th class="text-start">{component}</th>
    <th class="text-end">{to_consume}</th>
    <th t-if="atlas_has_consumed" class="text-end">{consumed}</th>
  </tr></thead>
  <tbody>
    <tr t-if="not atlas_components">
      <td t-att-colspan="2 + (1 if atlas_has_consumed else 0)"
          class="text-center atlas-empty">{empty}</td>
    </tr>
    <tr t-foreach="atlas_components" t-as="move">
      <td>{sku}<span t-out="move.product_id.name"/></td>
      <td class="text-end text-nowrap">
        <span t-field="move.product_uom_qty"/>
        <span t-field="move.product_uom" groups="uom.group_uom"/>
      </td>
      <td t-if="atlas_has_consumed" class="text-end text-nowrap">
        <span t-field="move.quantity"/>
        <span t-field="move.product_uom" groups="uom.group_uom"/>
      </td>
    </tr>
  </tbody>
</table>
"""

    def _workorders_xml(self) -> str:
        title = esc(self._label("operations", "Operaciones"))
        operation = esc(self._label("operation", "Operación"))
        workcenter = esc(self._label("workcenter", "Centro de trabajo"))
        expected = esc(self._label("expected_duration", "Duración esperada (min)"))
        actual = esc(self._label("actual_duration", "Duración real (min)"))
        return f"""
<div t-if="o.workorder_ids" class="atlas-workorders">
  <div class="atlas-section-title">{title}</div>
  <table class="table atlas-lines">
    <thead><tr>
      <th class="text-start">{operation}</th>
      <th class="text-start">{workcenter}</th>
      <th class="text-end">{expected}</th>
      <th class="text-end">{actual}</th>
    </tr></thead>
    <tbody>
      <tr t-foreach="o.workorder_ids" t-as="workorder">
        <td><span t-field="workorder.name"/></td>
        <td><span t-field="workorder.workcenter_id.name"/></td>
        <td class="text-end text-nowrap"><span t-field="workorder.duration_expected"/></td>
        <td class="text-end text-nowrap"><span t-field="workorder.duration"/></td>
      </tr>
    </tbody>
  </table>
</div>
"""


class MrpWorkorderProfile(ReportProfile):
    """Órdenes de trabajo (operaciones) de una orden de fabricación."""

    code = "mrp.workorder"
    name = "Órdenes de trabajo (Fabricación)"
    area = "Fabricación"
    model = "mrp.workorder"
    source_report_names = ("mrp.report_mrp_workorder",)
    variants = (
        {
            "code": "workorder",
            "label": "Orden de trabajo",
            "title": "Orden de trabajo",
        },
    )
    labels = {
        "order": ("Orden de fabricación", "Orden de fabricación"),
        "workcenter": ("Centro de trabajo", "Centro de trabajo"),
        "responsible": ("Responsable", "Responsable"),
        "state": ("Estado", "Estado"),
        "product": ("Producto", "Producto"),
        "quantity": ("Cantidad a producir", "Cantidad a producir"),
        "description": ("Descripción", "Descripción"),
        "expected_duration": ("Duración esperada (min)", "Duración esperada (min)"),
        "actual_duration": ("Duración real (min)", "Duración real (min)"),
        "start_date": ("Inicio", "Inicio"),
        "finish_date": ("Fin", "Fin"),
        "barcode": ("Código de barras", "Código de barras"),
        "components": ("Componentes", "Componentes"),
        "component": ("Componente", "Componente"),
        "to_consume": ("Por consumir", "Por consumir"),
        "consumed": ("Consumido", "Consumido"),
        "no_components": ("Sin componentes", "Sin componentes para mostrar."),
        "draft": ("Estado borrador", "BORRADOR"),
        "cancelled": ("Estado cancelado", "CANCELADO"),
    }
    sections = (
        {"key": "header", "label": "Cabecera", "help": "Operación, número y estado."},
        {
            "key": "order_info",
            "label": "Datos de la operación",
            "help": "Orden de fabricación, centro de trabajo, responsable y estado.",
        },
        {
            "key": "product",
            "label": "Producto y cantidad",
            "help": "Producto y cantidad a producir.",
        },
        {"key": "durations", "label": "Duraciones", "help": "Duración esperada/real e inicio/fin."},
        {
            "key": "barcode",
            "label": "Código de barras",
            "help": "Código de barras de la orden de fabricación.",
        },
        {
            "key": "components",
            "label": "Componentes",
            "help": "Materiales de la orden de fabricación.",
            "options": (
                {
                    "key": "show_sku",
                    "label": "Mostrar código de producto",
                    "type": "bool",
                    "default": True,
                },
            ),
        },
    )

    def matches(self, doc: Any, source_report_name: str, variant_code: str) -> bool:
        """Coincide con la acción de orden de trabajo."""
        return source_report_name == "mrp.report_mrp_workorder" and variant_code == "workorder"

    def document_matches_variant(self, doc: Any, variant_code: str) -> bool:
        """Cualquier orden de trabajo corresponde a la variante."""
        return variant_code == "workorder"

    def get_documents(self, env: Any, company: Any, variant_code: str, limit: int = 100) -> Any:
        """Devuelve las órdenes de trabajo de la compañía."""
        return (
            env["mrp.workorder"]
            .sudo()
            .search(
                [("production_id.company_id", "=", company.id)],
                order="id desc",
                limit=limit,
            )
        )

    def render_section(self, key: str, options: dict[str, Any]) -> str:
        """Genera cada sección de la orden de trabajo."""
        if key == "header":
            return self._header_xml()
        if key == "order_info":
            return self._meta_xml(self._order_cells())
        if key == "product":
            return self._product_xml()
        if key == "durations":
            return self._meta_xml(self._duration_cells())
        if key == "barcode":
            return self._barcode_xml()
        if key == "components":
            return self._components_xml(options)
        return super().render_section(key, options)

    def _order_cells(self) -> list[tuple[str, str]]:
        return [
            (
                self._label("order", "Orden de fabricación"),
                self._text_value("o.production_id.name"),
            ),
            (
                self._label("workcenter", "Centro de trabajo"),
                self._text_value("o.workcenter_id.name"),
            ),
            (
                self._label("responsible", "Responsable"),
                self._text_value("o.production_id.user_id.name"),
            ),
            (self._label("state", "Estado"), '<span t-field="o.state"/>'),
        ]

    def _duration_cells(self) -> list[tuple[str, str]]:
        return [
            (
                self._label("expected_duration", "Duración esperada (min)"),
                '<span t-field="o.duration_expected"/>',
            ),
            (
                self._label("actual_duration", "Duración real (min)"),
                '<span t-field="o.duration"/>',
            ),
            (self._label("start_date", "Inicio"), self._date_value("o.date_start")),
            (self._label("finish_date", "Fin"), self._date_value("o.date_finished")),
        ]

    def _product_xml(self) -> str:
        product = esc(self._label("product", "Producto"))
        quantity = esc(self._label("quantity", "Cantidad a producir"))
        description = esc(self._label("description", "Descripción"))
        return f"""
<table class="atlas-parties"><tr>
  <td class="atlas-party" style="width: 48%;">
    <div class="atlas-kicker">{product}</div>
    <div class="atlas-qty"><span t-field="o.product_id.display_name"/></div>
    <div t-if="o.production_id.product_description_variants" class="atlas-note">
      <strong>{description}:</strong>
      <span t-field="o.production_id.product_description_variants"/>
    </div>
  </td>
  <td class="atlas-party atlas-party-secondary" style="width: 48%;">
    <div class="atlas-kicker">{quantity}</div>
    <div class="atlas-qty">
      <span t-field="o.qty_production"/>
      <span t-field="o.product_uom_id" groups="uom.group_uom"/>
    </div>
  </td>
</tr></table>
"""

    def _barcode_xml(self) -> str:
        label = esc(self._label("barcode", "Código de barras"))
        return f"""
<div class="atlas-barcode">
  <div class="atlas-kicker">{label}</div>
  <span t-field="o.production_id.name"
        t-options='{{"widget": "barcode", "img_style": "width: 260px; height: 64px;"}}'/>
  <div class="atlas-note"><span t-out="o.production_id.name"/></div>
</div>
"""

    def _components_xml(self, options: dict[str, Any]) -> str:
        title = esc(self._label("components", "Componentes"))
        component = esc(self._label("component", "Componente"))
        to_consume = esc(self._label("to_consume", "Por consumir"))
        consumed = esc(self._label("consumed", "Consumido"))
        empty = esc(self._label("no_components", "Sin componentes para mostrar."))
        sku = ""
        if options.get("show_sku"):
            sku = (
                '<span t-if="move.product_id.default_code" class="atlas-sku">'
                '[<t t-out="move.product_id.default_code"/>]</span> '
            )
        return f"""
<t t-set="atlas_components"
   t-value="o.move_raw_ids or o.production_id.move_raw_ids"/>
<t t-set="atlas_has_consumed" t-value="o.state in ('progress', 'done')"/>
<div class="atlas-section-title">{title}</div>
<table class="table atlas-lines">
  <thead><tr>
    <th class="text-start">{component}</th>
    <th class="text-end">{to_consume}</th>
    <th t-if="atlas_has_consumed" class="text-end">{consumed}</th>
  </tr></thead>
  <tbody>
    <tr t-if="not atlas_components">
      <td t-att-colspan="2 + (1 if atlas_has_consumed else 0)"
          class="text-center atlas-empty">{empty}</td>
    </tr>
    <tr t-foreach="atlas_components" t-as="move">
      <td>{sku}<span t-out="move.product_id.name"/></td>
      <td class="text-end text-nowrap">
        <span t-field="move.product_uom_qty"/>
        <span t-field="move.product_uom" groups="uom.group_uom"/>
      </td>
      <td t-if="atlas_has_consumed" class="text-end text-nowrap">
        <span t-field="move.quantity"/>
        <span t-field="move.product_uom" groups="uom.group_uom"/>
      </td>
    </tr>
  </tbody>
</table>
"""


class CountSheetProfile(ReportProfile):
    """Conteo de inventario multi-documento agrupado por ubicación."""

    code = "stock.inventory"
    name = "Conteos de inventario (Inventario)"
    area = "Inventario"
    model = "stock.quant"
    source_report_names = ("stock.report_inventory",)
    variants = (
        {
            "code": "count",
            "label": "Conteo de inventario",
            "title": "Conteo de inventario",
        },
    )
    labels = {
        "products": ("Productos", "Productos"),
        "product": ("Producto", "Producto"),
        "lot": ("Lote / Serie", "Lote / Serie"),
        "package": ("Paquete", "Paquete"),
        "quantity": ("Cantidad", "Cantidad"),
        "counted_by": ("Contado por", "Contado por"),
        "reviewed_by": ("Revisado por", "Revisado por"),
        "no_lines": ("Sin productos", "Sin productos para mostrar."),
    }
    sections = (
        {"key": "header", "label": "Cabecera", "help": "Título y número de productos."},
        {
            "key": "lines",
            "label": "Detalle por ubicación",
            "help": "Productos agrupados por ubicación, con lote, paquete y cantidad.",
            "options": (
                {
                    "key": "show_sku",
                    "label": "Mostrar código de producto",
                    "type": "bool",
                    "default": True,
                },
                {
                    "key": "show_lot",
                    "label": "Mostrar columna Lote / Serie",
                    "type": "bool",
                    "default": True,
                },
                {
                    "key": "show_package",
                    "label": "Mostrar columna Paquete",
                    "type": "bool",
                    "default": True,
                },
                {
                    "key": "show_quantity",
                    "label": "Mostrar cantidad del sistema (vacío = espacio para escribir)",
                    "type": "bool",
                    "default": False,
                },
            ),
        },
        {"key": "signature", "label": "Firmas", "help": "Líneas de contado y revisado."},
    )
    multi_doc = True

    def matches(self, doc: Any, source_report_name: str, variant_code: str) -> bool:
        """Coincide con la acción de conteo de inventario."""
        return source_report_name == "stock.report_inventory" and variant_code == "count"

    def document_matches_variant(self, doc: Any, variant_code: str) -> bool:
        """Cualquier quant corresponde al conteo de inventario."""
        return variant_code == "count"

    def get_documents(self, env: Any, company: Any, variant_code: str, limit: int = 100) -> Any:
        """Devuelve los cuants de la compañía para la vista previa."""
        return (
            env["stock.quant"]
            .sudo()
            .search(
                [("company_id", "=", company.id)],
                order="location_id, product_id, id",
                limit=limit,
            )
        )

    def render_multi_doc_body(self) -> str:
        """Genera el cuerpo único del conteo a partir de todos los documentos."""
        parts: list[str] = []
        for section in self.spec.get("sections", []):
            if not section.get("enabled"):
                continue
            key = section["key"]
            options = section.get("options") or {}
            if key == "header":
                content = self._multi_header_xml()
            elif key == "lines":
                content = self._multi_lines_xml(options)
            elif key == "signature":
                content = self._multi_signature_xml()
            elif key == "custom":
                content = self._custom_xml(options)
            else:
                content = ""
            if content:
                parts.append(f'<div class="atlas-section atlas-section-{key}">{content}</div>')
        return "\n".join(parts)

    def _multi_header_xml(self) -> str:
        title = esc(self._title())
        products = esc(self._label("products", "Productos"))
        return f"""
<div class="atlas-header">
  <table class="atlas-header-table"><tr>
    <td class="atlas-header-main">
      <div class="atlas-title">{title}</div>
      <div class="atlas-doc-name">{products}: <span t-out="len(docs)"/></div>
    </td>
  </tr></table>
</div>
"""

    def _multi_lines_xml(self, options: dict[str, Any]) -> str:
        product = esc(self._label("product", "Producto"))
        lot = esc(self._label("lot", "Lote / Serie"))
        package = esc(self._label("package", "Paquete"))
        quantity = esc(self._label("quantity", "Cantidad"))
        empty = esc(self._label("no_lines", "Sin productos para mostrar."))
        sku = ""
        if options.get("show_sku"):
            sku = (
                '<span t-if="quant.product_id.default_code" class="atlas-sku">'
                '[<t t-out="quant.product_id.default_code"/>]</span> '
            )
        lot_th = f'<th class="text-start">{lot}</th>' if options.get("show_lot") else ""
        lot_td = ""
        if options.get("show_lot"):
            lot_td = '<td><span t-if="quant.lot_id" t-out="quant.lot_id.name"/></td>'
        package_th = f'<th class="text-start">{package}</th>' if options.get("show_package") else ""
        package_td = ""
        if options.get("show_package"):
            package_td = '<td><span t-if="quant.package_id" t-out="quant.package_id.name"/></td>'
        if options.get("show_quantity"):
            quantity_td = (
                '<td class="text-end text-nowrap atlas-qty-cell">'
                '<span t-out="quant.quantity"/>'
                '<span t-field="quant.product_uom_id" groups="uom.group_uom"/>'
                "</td>"
            )
        else:
            quantity_td = '<td class="text-end"/>'
        colspan = 2 + int(bool(options.get("show_lot"))) + int(bool(options.get("show_package")))
        return f"""
<t t-set="atlas_locations" t-value="docs.mapped('location_id')"/>
<table class="table atlas-lines">
  <thead><tr>
    <th class="text-start">{product}</th>
    {lot_th}
    {package_th}
    <th class="text-end">{quantity}</th>
  </tr></thead>
  <tbody>
    <tr t-if="not docs">
      <td colspan="{colspan}" class="text-center atlas-empty">{empty}</td>
    </tr>
    <t t-foreach="atlas_locations" t-as="location">
      <tr class="atlas-line-section">
        <td t-att-colspan="{colspan}"><span t-out="location.complete_name"/></td>
      </tr>
      <tr t-foreach="docs.filtered(lambda q: q.location_id.id == location.id)" t-as="quant">
        <td>{sku}<span t-out="quant.product_id.name"/></td>
        {lot_td}
        {package_td}
        {quantity_td}
      </tr>
    </t>
  </tbody>
</table>
"""

    def _multi_signature_xml(self) -> str:
        counted = esc(self._label("counted_by", "Contado por"))
        reviewed = esc(self._label("reviewed_by", "Revisado por"))
        return f"""
<table class="atlas-signatures">
  <tr>
    <td style="width: 48%;">
      <div class="atlas-signature-line"></div>
      <div class="atlas-signature-caption">{counted}</div>
    </td>
    <td style="width: 4%;"></td>
    <td style="width: 48%;">
      <div class="atlas-signature-line"></div>
      <div class="atlas-signature-caption">{reviewed}</div>
    </td>
  </tr>
</table>
"""


class PosSalesDetailsProfile(ReportProfile):
    """Detalle de ventas POS por sesión usando los datos calculados por Odoo."""

    code = "point_of_sale.sale_details"
    name = "Detalles de ventas POS (Punto de venta)"
    area = "Punto de venta"
    model = "pos.session"
    source_report_names = ("point_of_sale.report_saledetails",)
    variants = (
        {
            "code": "details",
            "label": "Detalle de ventas POS",
            "title": "Detalle de ventas",
        },
    )
    labels = {
        "orders": ("Pedidos", "Pedidos"),
        "total_paid": ("Total cobrado", "Total cobrado"),
        "discounts": ("Descuentos", "Descuentos"),
        "discount_count": ("N.º de descuentos", "N.º de descuentos"),
        "discount_amount": ("Importe de descuentos", "Importe de descuentos"),
        "products": ("Ventas por producto", "Ventas por producto"),
        "product": ("Producto", "Producto"),
        "quantity": ("Cantidad", "Cantidad"),
        "amount": ("Importe", "Importe"),
        "discount": ("Descuento", "Descuento"),
        "total": ("Total", "Total"),
        "no_products": ("Sin productos vendidos", "Sin productos vendidos en la sesión."),
        "taxes": ("Impuestos", "Impuestos"),
        "tax": ("Impuesto", "Impuesto"),
        "base": ("Base", "Base"),
        "tax_amount": ("Importe", "Importe"),
        "no_taxes": ("Sin impuestos", "Sin impuestos en la sesión."),
        "payments": ("Pagos", "Pagos"),
        "payment_method": ("Método de pago", "Método de pago"),
        "no_payments": ("Sin pagos", "Sin pagos en la sesión."),
        "invoices": ("Facturas", "Facturas"),
        "invoice": ("Factura", "Factura"),
        "order_ref": ("Pedido", "Pedido"),
        "no_invoices": ("Sin facturas", "Sin facturas en la sesión."),
    }
    sections = (
        {"key": "header", "label": "Cabecera", "help": "Título, sesión y puntos de venta."},
        {"key": "summary", "label": "Resumen", "help": "Pedidos, total cobrado y descuentos."},
        {"key": "products", "label": "Productos", "help": "Detalle de productos vendidos."},
        {"key": "taxes", "label": "Impuestos", "help": "Impuestos calculados por el POS."},
        {"key": "payments", "label": "Pagos", "help": "Medios de pago y total cobrado."},
        {"key": "discounts", "label": "Descuentos", "help": "Cantidad e importe de descuentos."},
        {"key": "invoices", "label": "Facturas", "help": "Facturas generadas en la sesión."},
    )
    context_data = True

    def matches(self, doc: Any, source_report_name: str, variant_code: str) -> bool:
        """Coincide con el reporte de detalle de ventas POS."""
        return (
            source_report_name == "point_of_sale.report_saledetails" and variant_code == "details"
        )

    def document_matches_variant(self, doc: Any, variant_code: str) -> bool:
        """Cualquier sesión POS corresponde a la variante de detalle."""
        return variant_code == "details"

    def get_documents(self, env: Any, company: Any, variant_code: str, limit: int = 100) -> Any:
        """Devuelve las sesiones POS de la compañía para vista previa."""
        return (
            env["pos.session"]
            .sudo()
            .search(
                [("config_id.company_id", "=", company.id)],
                order="id desc",
                limit=limit,
            )
        )

    def _money_xml(self, expr: str) -> str:
        """Muestra un importe con el símbolo y precisión de la moneda del POS."""
        span = (
            '<span t-out="' + expr + "\" t-options=\"{'widget': 'float', "
            "'precision': atlas_currency['precision']}\"/>"
        )
        return (
            "<t t-if=\"atlas_currency['position']\">"
            + span
            + "<span t-out=\"atlas_currency['symbol']\"/></t>"
            '<t t-else=""><span t-out="atlas_currency[\'symbol\']"/>' + span + "</t>"
        )

    def render_context_body(self) -> str:
        """Genera las secciones usando los datos calculados del reporte POS."""
        parts = [
            '<t t-set="atlas_currency" '
            "t-value=\"currency or {'symbol': '', 'position': False, 'precision': 2}\"/>"
        ]
        renderers = {
            "header": self._header_section_xml,
            "summary": self._summary_xml,
            "products": self._products_xml,
            "taxes": self._taxes_xml,
            "payments": self._payments_xml,
            "discounts": self._discounts_xml,
            "invoices": self._invoices_xml,
        }
        for section in self.spec.get("sections", []):
            if not section.get("enabled"):
                continue
            key = section["key"]
            options = section.get("options") or {}
            if key == "custom":
                content = self._custom_xml(options)
            else:
                renderer = renderers.get(key)
                content = renderer() if renderer else ""
            if content:
                parts.append(f'<div class="atlas-section atlas-section-{key}">{content}</div>')
        return "\n".join(parts)

    def _header_section_xml(self) -> str:
        title = esc(self._title())
        return f"""
<div class="atlas-header">
  <table class="atlas-header-table"><tr>
    <td class="atlas-header-main">
      <div class="atlas-title">{title}</div>
      <div class="atlas-doc-name">
        <span t-if="session_name" t-out="session_name"/>
        <span t-else="" class="atlas-empty" t-out="state"/>
      </div>
      <div class="atlas-note" t-if="config_names">
        <t t-out="', '.join(config_names or [])"/>
      </div>
    </td>
  </tr></table>
</div>
"""

    def _summary_xml(self) -> str:
        orders = esc(self._label("orders", "Pedidos"))
        total_paid = esc(self._label("total_paid", "Total cobrado"))
        discounts = esc(self._label("discounts", "Descuentos"))
        return f"""
<table class="atlas-meta"><tr>
  <td class="atlas-meta-cell" style="width: 33%;">
    <div class="atlas-meta-label">{orders}</div>
    <div class="atlas-meta-value"><span t-out="nbr_orders"/></div>
  </td>
  <td class="atlas-meta-cell" style="width: 34%;">
    <div class="atlas-meta-label">{total_paid}</div>
    <div class="atlas-meta-value"><strong>{self._money_xml("total_paid")}</strong></div>
  </td>
  <td class="atlas-meta-cell" style="width: 33%;">
    <div class="atlas-meta-label">{discounts}</div>
    <div class="atlas-meta-value">{self._money_xml("(discount_amount or 0)")}</div>
  </td>
</tr></table>
"""

    def _products_xml(self) -> str:
        title = esc(self._label("products", "Ventas por producto"))
        product = esc(self._label("product", "Producto"))
        quantity = esc(self._label("quantity", "Cantidad"))
        amount = esc(self._label("amount", "Importe"))
        discount = esc(self._label("discount", "Descuento"))
        total = esc(self._label("total", "Total"))
        empty = esc(self._label("no_products", "Sin productos vendidos en la sesión."))
        return f"""
<t t-if="products">
  <div class="atlas-section-title">{title}</div>
  <table class="table atlas-lines">
    <thead><tr>
      <th class="text-start">{product}</th>
      <th class="text-end">{quantity}</th>
      <th class="text-end">{amount}</th>
    </tr></thead>
    <tbody>
      <t t-foreach="products" t-as="category">
        <tr class="atlas-line-section">
          <td colspan="3"><span t-out="category['name']"/></td>
        </tr>
        <tr t-foreach="category['products']" t-as="line">
          <td>
            <span t-out="line['product_name']"/>
            <span t-if="line['combo_products_label']" class="atlas-note">
              <t t-out="line['combo_products_label']"/>
            </span>
            <span t-if="line['discount']" class="atlas-note">
              · {discount}: <t t-out="line['discount']"/>%
            </span>
          </td>
          <td class="text-end text-nowrap">
            <span t-out="line['quantity']"/> <t t-out="line['uom']"/>
          </td>
          <td class="text-end text-nowrap">{self._money_xml("line['base_amount']")}</td>
        </tr>
      </t>
      <tr class="o_total">
        <td><strong>{total}</strong></td>
        <td class="text-end"><strong t-out="products_info['qty']"/></td>
        <td class="text-end"><strong>{self._money_xml("products_info['total']")}</strong></td>
      </tr>
    </tbody>
  </table>
</t>
<div t-else="" class="atlas-empty">{empty}</div>
"""

    def _taxes_xml(self) -> str:
        title = esc(self._label("taxes", "Impuestos"))
        tax_label = esc(self._label("tax", "Impuesto"))
        base = esc(self._label("base", "Base"))
        amount = esc(self._label("tax_amount", "Importe"))
        total = esc(self._label("total", "Total"))
        empty = esc(self._label("no_taxes", "Sin impuestos en la sesión."))
        return f"""
<t t-if="taxes">
  <div class="atlas-section-title">{title}</div>
  <table class="table atlas-lines">
    <thead><tr>
      <th class="text-start">{tax_label}</th>
      <th class="text-end">{base}</th>
      <th class="text-end">{amount}</th>
    </tr></thead>
    <tbody>
      <tr t-foreach="taxes" t-as="tax">
        <td><span t-out="tax['name']"/></td>
        <td class="text-end text-nowrap">{self._money_xml("tax['base_amount']")}</td>
        <td class="text-end text-nowrap">{self._money_xml("tax['tax_amount']")}</td>
      </tr>
      <tr class="o_total">
        <td><strong>{total}</strong></td>
        <td class="text-end"><strong>{self._money_xml("taxes_info['base_amount']")}</strong></td>
        <td class="text-end"><strong>{self._money_xml("taxes_info['tax_amount']")}</strong></td>
      </tr>
    </tbody>
  </table>
</t>
<div t-else="" class="atlas-empty">{empty}</div>
"""

    def _payments_xml(self) -> str:
        title = esc(self._label("payments", "Pagos"))
        method = esc(self._label("payment_method", "Método de pago"))
        total = esc(self._label("total", "Total"))
        empty = esc(self._label("no_payments", "Sin pagos en la sesión."))
        return f"""
<t t-if="payments">
  <div class="atlas-section-title">{title}</div>
  <table class="table atlas-lines">
    <thead><tr>
      <th class="text-start">{method}</th>
      <th class="text-end">{total}</th>
    </tr></thead>
    <tbody>
      <tr t-foreach="payments" t-as="payment">
        <td><span t-out="payment['name']"/></td>
        <td class="text-end text-nowrap">{self._money_xml("payment['total']")}</td>
      </tr>
      <tr class="o_total">
        <td><strong>{total}</strong></td>
        <td class="text-end"><strong>{self._money_xml("currency['total_paid']")}</strong></td>
      </tr>
    </tbody>
  </table>
</t>
<div t-else="" class="atlas-empty">{empty}</div>
"""

    def _discounts_xml(self) -> str:
        title = esc(self._label("discounts", "Descuentos"))
        count = esc(self._label("discount_count", "N.º de descuentos"))
        amount = esc(self._label("discount_amount", "Importe de descuentos"))
        return f"""
<div t-if="discount_number or discount_amount">
  <div class="atlas-section-title">{title}</div>
  <table class="atlas-meta"><tr>
    <td class="atlas-meta-cell" style="width: 50%;">
      <div class="atlas-meta-label">{count}</div>
      <div class="atlas-meta-value"><span t-out="discount_number"/></div>
    </td>
    <td class="atlas-meta-cell" style="width: 50%;">
      <div class="atlas-meta-label">{amount}</div>
      <div class="atlas-meta-value">{self._money_xml("discount_amount or 0")}</div>
    </td>
  </tr></table>
</div>
"""

    def _invoices_xml(self) -> str:
        title = esc(self._label("invoices", "Facturas"))
        invoice_label = esc(self._label("invoice", "Factura"))
        order_ref = esc(self._label("order_ref", "Pedido"))
        amount = esc(self._label("amount", "Importe"))
        total = esc(self._label("total", "Total"))
        empty = esc(self._label("no_invoices", "Sin facturas en la sesión."))
        return f"""
<t t-if="invoiceTotal">
  <div class="atlas-section-title">{title}</div>
  <table class="table atlas-lines">
    <thead><tr>
      <th class="text-start">{invoice_label}</th>
      <th class="text-start">{order_ref}</th>
      <th class="text-end">{amount}</th>
    </tr></thead>
    <tbody>
      <t t-foreach="invoiceList" t-as="invoice_session">
        <tr t-foreach="invoice_session['invoices']" t-as="invoice">
          <td><span t-out="invoice['name']"/></td>
          <td><span t-out="invoice['order_ref']"/></td>
          <td class="text-end text-nowrap">{self._money_xml("invoice['total']")}</td>
        </tr>
      </t>
      <tr class="o_total">
        <td colspan="2"><strong>{total}</strong></td>
        <td class="text-end"><strong>{self._money_xml("invoiceTotal")}</strong></td>
      </tr>
    </tbody>
  </table>
</t>
<div t-else="" class="atlas-empty">{empty}</div>
"""


class BomOverviewProfile(ReportProfile):
    """Lista de materiales (BoM Overview) a partir de los datos calculados de Odoo."""

    code = "mrp.bom"
    name = "Listas de materiales - BoM Overview (Fabricación)"
    area = "Fabricación"
    model = "mrp.bom"
    source_report_names = ("mrp.report_bom_structure",)
    variants = (
        {
            "code": "overview",
            "label": "Lista de materiales (BoM Overview)",
            "title": "Lista de materiales",
        },
    )
    labels = {
        "bom_code": ("Código de LdM", "Código de LdM"),
        "product": ("Producto", "Producto"),
        "quantity": ("Cantidad", "Cantidad"),
        "bom_cost": ("Costo LdM", "Costo LdM"),
        "component": ("Componente / operación", "Componente / operación"),
        "level": ("Nivel", "Nivel"),
        "uom": ("UdM", "UdM"),
        "availability": ("Disponibilidad", "Disponibilidad"),
        "no_lines": ("Sin líneas", "Sin líneas de lista de materiales."),
    }
    sections = (
        {"key": "header", "label": "Cabecera", "help": "Título, producto y cantidad producida."},
        {"key": "summary", "label": "Resumen", "help": "Código de LdM, producto y cantidad."},
        {
            "key": "lines",
            "label": "Detalle de LdM",
            "help": "Productos, operaciones, cantidades, costo y disponibilidad.",
        },
    )
    context_data = True

    def matches(self, doc: Any, source_report_name: str, variant_code: str) -> bool:
        """Coincide con el reporte BoM Overview."""
        return source_report_name == "mrp.report_bom_structure" and variant_code == "overview"

    def document_matches_variant(self, doc: Any, variant_code: str) -> bool:
        """Cualquier lista de materiales corresponde a la variante resumen."""
        return variant_code == "overview"

    def get_documents(self, env: Any, company: Any, variant_code: str, limit: int = 100) -> Any:
        """Devuelve las listas de materiales de la compañía para vista previa."""
        return (
            env["mrp.bom"]
            .sudo()
            .search([("company_id", "=", company.id)], order="id desc", limit=limit)
        )

    def render_context_body(self) -> str:
        """Genera las secciones usando la lista calculada de documentos BoM."""
        parts: list[str] = []
        renderers = {
            "header": self._header_section_xml,
            "summary": self._summary_xml,
            "lines": self._lines_xml,
        }
        for section in self.spec.get("sections", []):
            if not section.get("enabled"):
                continue
            key = section["key"]
            options = section.get("options") or {}
            if key == "custom":
                content = self._custom_xml(options)
            else:
                renderer = renderers.get(key)
                content = renderer() if renderer else ""
            if content:
                parts.append(f'<div class="atlas-section atlas-section-{key}">{content}</div>')
        return "\n".join(parts)

    def _header_section_xml(self) -> str:
        title = esc(self._title())
        product = esc(self._label("product", "Producto"))
        quantity = esc(self._label("quantity", "Cantidad"))
        return f"""
<t t-foreach="atlas_docs" t-as="data">
  <div class="atlas-header">
    <table class="atlas-header-table"><tr>
      <td class="atlas-header-main">
        <div class="atlas-title">{title}</div>
        <div class="atlas-doc-name"><span t-out="data.get('name', '')"/></div>
        <div class="atlas-note">
          {product}: <span t-out="data.get('name', '')"/> ·
          {quantity}: <span t-out="data.get('quantity', 0)"/>
          <span t-out="data.get('uom_name', '')"/>
        </div>
      </td>
      <td class="atlas-header-side">
        <span class="atlas-badge" t-if="data.get('bom_code')" t-out="data.get('bom_code')"/>
      </td>
    </tr></table>
  </div>
</t>
"""

    def _summary_xml(self) -> str:
        bom_code = esc(self._label("bom_code", "Código de LdM"))
        product = esc(self._label("product", "Producto"))
        quantity = esc(self._label("quantity", "Cantidad"))
        return f"""
<t t-foreach="atlas_docs" t-as="data">
  <table class="atlas-meta"><tr>
    <td class="atlas-meta-cell" style="width: 34%;">
      <div class="atlas-meta-label">{bom_code}</div>
      <div class="atlas-meta-value"><span t-out="data.get('bom_code') or '—'"/></div>
    </td>
    <td class="atlas-meta-cell" style="width: 33%;">
      <div class="atlas-meta-label">{product}</div>
      <div class="atlas-meta-value"><span t-out="data.get('name', '')"/></div>
    </td>
    <td class="atlas-meta-cell" style="width: 33%;">
      <div class="atlas-meta-label">{quantity}</div>
      <div class="atlas-meta-value">
        <span t-out="data.get('quantity', 0)"/> <span t-out="data.get('uom_name', '')"/>
      </div>
    </td>
  </tr></table>
</t>
"""

    def _lines_xml(self) -> str:
        component = esc(self._label("component", "Componente / operación"))
        level = esc(self._label("level", "Nivel"))
        quantity = esc(self._label("quantity", "Cantidad"))
        uom = esc(self._label("uom", "UdM"))
        bom_cost = esc(self._label("bom_cost", "Costo LdM"))
        availability = esc(self._label("availability", "Disponibilidad"))
        empty = esc(self._label("no_lines", "Sin líneas de lista de materiales."))
        monetary_opts = "{'widget': 'monetary', 'display_currency': data['currency']}"
        return f"""
<t t-foreach="atlas_docs" t-as="data">
  <t t-set="atlas_bom_lines" t-value="data.get('lines', [])"/>
  <table class="table atlas-lines">
    <thead><tr>
      <th class="text-start">{component}</th>
      <th class="text-center">{level}</th>
      <th class="text-end">{quantity}</th>
      <th class="text-start">{uom}</th>
      <th class="text-end">{bom_cost}</th>
      <th class="text-start">{availability}</th>
    </tr></thead>
    <tbody>
      <tr t-if="not atlas_bom_lines">
        <td colspan="6" class="text-center atlas-empty">{empty}</td>
      </tr>
      <tr t-foreach="atlas_bom_lines" t-as="line">
        <td><span t-out="line.get('name', '')"/></td>
        <td class="text-center"><span t-out="line.get('level', 0)"/></td>
        <td class="text-end text-nowrap"><span t-out="line.get('quantity', 0)"/></td>
        <td><span t-out="line.get('uom', '')"/></td>
        <td class="text-end text-nowrap">
          <span t-out="line.get('bom_cost', 0)"
                t-options="{monetary_opts}"/>
        </td>
        <td><span t-out="line.get('availability_display', '')"/></td>
      </tr>
    </tbody>
  </table>
</t>
"""


class MoOverviewProfile(ReportProfile):
    """Resumen de orden de fabricación con los datos calculados de Odoo."""

    code = "mrp.mo_overview"
    name = "Resumen de fabricación - MO Overview (Fabricación)"
    area = "Fabricación"
    model = "mrp.production"
    source_report_names = ("mrp.report_mo_overview",)
    variants = (
        {
            "code": "overview",
            "label": "Resumen de fabricación (MO Overview)",
            "title": "Resumen de fabricación",
        },
    )
    labels = {
        "product": ("Producto", "Producto"),
        "quantity": ("Cantidad", "Cantidad"),
        "uom": ("UdM", "UdM"),
        "state": ("Estado", "Estado"),
        "mo_cost": ("Costo MO", "Costo MO"),
        "bom_cost": ("Costo LdM", "Costo LdM"),
        "real_cost": ("Costo real", "Costo real"),
        "components": ("Componentes", "Componentes"),
        "component": ("Componente", "Componente"),
        "receipt": ("Recepción", "Recepción"),
        "operations": ("Operaciones", "Operaciones"),
        "operation": ("Operación", "Operación"),
        "duration": ("Duración", "Duración"),
        "byproducts": ("Subproductos", "Subproductos"),
        "byproduct": ("Subproducto", "Subproducto"),
        "cost_breakdown": ("Desglose de costos", "Desglose de costos"),
        "cost_component": ("Componente", "Componente"),
        "cost_operation": ("Operación", "Operación"),
        "cost_total": ("Total", "Total"),
        "no_components": ("Sin componentes", "Sin componentes registrados."),
        "no_operations": ("Sin operaciones", "Sin operaciones registradas."),
        "no_byproducts": ("Sin subproductos", "Sin subproductos registrados."),
        "no_cost_breakdown": (
            "Sin desglose",
            "Sin desglose de costos disponible.",
        ),
    }
    sections = (
        {
            "key": "header",
            "label": "Cabecera",
            "help": "Título, orden, producto, cantidad y estado.",
        },
        {
            "key": "summary",
            "label": "Resumen de costos",
            "help": "Costo MO, costo de LdM y costo real.",
        },
        {
            "key": "components",
            "label": "Componentes",
            "help": "Componentes, cantidades, recepción y costos.",
        },
        {
            "key": "operations",
            "label": "Operaciones",
            "help": "Operaciones, duraciones y costos.",
        },
        {
            "key": "byproducts",
            "label": "Subproductos",
            "help": "Subproductos, cantidades y costos.",
        },
        {
            "key": "cost_breakdown",
            "label": "Desglose de costos",
            "help": "Costo unitario promedio por producto terminado y subproducto.",
        },
    )
    context_data = True

    def matches(self, doc: Any, source_report_name: str, variant_code: str) -> bool:
        """Coincide con el reporte MO Overview."""
        return source_report_name == "mrp.report_mo_overview" and variant_code == "overview"

    def document_matches_variant(self, doc: Any, variant_code: str) -> bool:
        """Cualquier orden de fabricación corresponde a la variante resumen."""
        return variant_code == "overview"

    def get_documents(self, env: Any, company: Any, variant_code: str, limit: int = 100) -> Any:
        """Devuelve órdenes de fabricación de la compañía para vista previa."""
        return (
            env["mrp.production"]
            .sudo()
            .search([("company_id", "=", company.id)], order="id desc", limit=limit)
        )

    def _money_xml(self, expr: str) -> str:
        """Muestra un importe con la moneda calculada por el reporte original."""
        opts = "{'widget': 'monetary', 'display_currency': atlas_summary.get('currency')}"
        return f'<span t-out="{expr}" t-options="{opts}"/>'

    def render_context_body(self) -> str:
        """Genera las secciones usando los datos calculados de MO Overview."""
        parts: list[str] = []
        renderers = {
            "header": self._header_section_xml,
            "summary": self._summary_xml,
            "components": self._components_xml,
            "operations": self._operations_xml,
            "byproducts": self._byproducts_xml,
            "cost_breakdown": self._cost_breakdown_xml,
        }
        for section in self.spec.get("sections", []):
            if not section.get("enabled"):
                continue
            key = section["key"]
            options = section.get("options") or {}
            if key == "custom":
                content = self._custom_xml(options)
            else:
                renderer = renderers.get(key)
                content = renderer() if renderer else ""
            if content:
                parts.append(f'<div class="atlas-section atlas-section-{key}">{content}</div>')
        return "\n".join(parts)

    def _header_section_xml(self) -> str:
        title = esc(self._title())
        product = esc(self._label("product", "Producto"))
        quantity = esc(self._label("quantity", "Cantidad"))
        state = esc(self._label("state", "Estado"))
        return f"""
<t t-foreach="atlas_docs" t-as="data">
  <t t-set="atlas_summary" t-value="data.get('summary', {{}})"/>
  <div class="atlas-header">
    <table class="atlas-header-table"><tr>
      <td class="atlas-header-main">
        <div class="atlas-title">{title}</div>
        <div class="atlas-doc-name"><span t-out="data.get('name', '')"/></div>
        <div class="atlas-note">
          {product}: <span t-out="atlas_summary.get('name', '')"/> ·
          {quantity}: <span t-out="atlas_summary.get('quantity', 0)"/>
          <span t-out="atlas_summary.get('uom_name', '')"/>
        </div>
      </td>
      <td class="atlas-header-side">
        <div class="atlas-note">{state}</div>
        <t t-set="atlas_state"
           t-value="atlas_summary.get('formatted_state') or atlas_summary.get('state', '')"/>
        <span class="atlas-badge" t-if="atlas_state" t-out="atlas_state"/>
      </td>
    </tr></table>
  </div>
</t>
"""

    def _summary_xml(self) -> str:
        mo_cost = esc(self._label("mo_cost", "Costo MO"))
        bom_cost = esc(self._label("bom_cost", "Costo LdM"))
        real_cost = esc(self._label("real_cost", "Costo real"))
        return f"""
<t t-foreach="atlas_docs" t-as="data">
  <t t-set="atlas_summary" t-value="data.get('summary', {{}})"/>
  <table class="atlas-meta"><tr>
    <td class="atlas-meta-cell" style="width: 34%;">
      <div class="atlas-meta-label">{mo_cost}</div>
      <div class="atlas-meta-value">
        <strong>{self._money_xml("atlas_summary.get('mo_cost', 0)")}</strong>
      </div>
    </td>
    <td class="atlas-meta-cell" style="width: 33%;">
      <div class="atlas-meta-label">{bom_cost}</div>
      <div class="atlas-meta-value">{self._money_xml("atlas_summary.get('bom_cost', 0)")}</div>
    </td>
    <td class="atlas-meta-cell" style="width: 33%;">
      <div class="atlas-meta-label">{real_cost}</div>
      <div class="atlas-meta-value">{self._money_xml("atlas_summary.get('real_cost', 0)")}</div>
    </td>
  </tr></table>
</t>
"""

    def _components_xml(self) -> str:
        title = esc(self._label("components", "Componentes"))
        component = esc(self._label("component", "Componente"))
        quantity = esc(self._label("quantity", "Cantidad"))
        uom = esc(self._label("uom", "UdM"))
        receipt = esc(self._label("receipt", "Recepción"))
        mo_cost = esc(self._label("mo_cost", "Costo MO"))
        real_cost = esc(self._label("real_cost", "Costo real"))
        empty = esc(self._label("no_components", "Sin componentes registrados."))
        return f"""
<t t-foreach="atlas_docs" t-as="data">
  <t t-set="atlas_summary" t-value="data.get('summary', {{}})"/>
  <t t-set="atlas_components" t-value="data.get('components', [])"/>
  <div class="atlas-section-title">{title}</div>
  <table class="table atlas-lines">
    <thead><tr>
      <th class="text-start">{component}</th>
      <th class="text-end">{quantity}</th>
      <th class="text-start">{uom}</th>
      <th class="text-start">{receipt}</th>
      <th class="text-end">{mo_cost}</th>
      <th class="text-end">{real_cost}</th>
    </tr></thead>
    <tbody>
      <tr t-if="not atlas_components">
        <td colspan="6" class="text-center atlas-empty">{empty}</td>
      </tr>
      <tr t-foreach="atlas_components" t-as="entry">
        <t t-set="line" t-value="entry.get('summary', {{}})"/>
        <td><span t-out="line.get('name', '')"/></td>
        <td class="text-end text-nowrap"><span t-out="line.get('quantity', 0)"/></td>
        <td><span t-out="line.get('uom_name', '')"/></td>
        <td><span t-out="(line.get('receipt') or {{}}).get('display', '')"/></td>
        <td class="text-end text-nowrap">{self._money_xml("line.get('mo_cost', 0)")}</td>
        <td class="text-end text-nowrap">{self._money_xml("line.get('real_cost', 0)")}</td>
      </tr>
    </tbody>
  </table>
</t>
"""

    def _operations_xml(self) -> str:
        title = esc(self._label("operations", "Operaciones"))
        operation = esc(self._label("operation", "Operación"))
        duration = esc(self._label("duration", "Duración"))
        uom = esc(self._label("uom", "UdM"))
        mo_cost = esc(self._label("mo_cost", "Costo MO"))
        real_cost = esc(self._label("real_cost", "Costo real"))
        empty = esc(self._label("no_operations", "Sin operaciones registradas."))
        return f"""
<t t-foreach="atlas_docs" t-as="data">
  <t t-set="atlas_summary" t-value="data.get('summary', {{}})"/>
  <t t-set="atlas_operations" t-value="data.get('operations') or {{}}"/>
  <t t-set="atlas_operation_lines" t-value="atlas_operations.get('details') or []"/>
  <div class="atlas-section-title">{title}</div>
  <table class="table atlas-lines">
    <thead><tr>
      <th class="text-start">{operation}</th>
      <th class="text-end">{duration}</th>
      <th class="text-start">{uom}</th>
      <th class="text-end">{mo_cost}</th>
      <th class="text-end">{real_cost}</th>
    </tr></thead>
    <tbody>
      <tr t-if="not atlas_operation_lines">
        <td colspan="5" class="text-center atlas-empty">{empty}</td>
      </tr>
      <tr t-foreach="atlas_operation_lines" t-as="line">
        <td><span t-out="line.get('name', '')"/></td>
        <td class="text-end text-nowrap"><span t-out="line.get('quantity', 0)"/></td>
        <td><span t-out="line.get('uom_name', '')"/></td>
        <td class="text-end text-nowrap">{self._money_xml("line.get('mo_cost', 0)")}</td>
        <td class="text-end text-nowrap">{self._money_xml("line.get('real_cost', 0)")}</td>
      </tr>
    </tbody>
  </table>
</t>
"""

    def _byproducts_xml(self) -> str:
        title = esc(self._label("byproducts", "Subproductos"))
        byproduct = esc(self._label("byproduct", "Subproducto"))
        quantity = esc(self._label("quantity", "Cantidad"))
        uom = esc(self._label("uom", "UdM"))
        mo_cost = esc(self._label("mo_cost", "Costo MO"))
        real_cost = esc(self._label("real_cost", "Costo real"))
        empty = esc(self._label("no_byproducts", "Sin subproductos registrados."))
        return f"""
<t t-foreach="atlas_docs" t-as="data">
  <t t-set="atlas_summary" t-value="data.get('summary', {{}})"/>
  <t t-set="atlas_byproducts" t-value="data.get('byproducts') or {{}}"/>
  <t t-set="atlas_byproduct_lines" t-value="atlas_byproducts.get('details') or []"/>
  <div class="atlas-section-title">{title}</div>
  <table class="table atlas-lines">
    <thead><tr>
      <th class="text-start">{byproduct}</th>
      <th class="text-end">{quantity}</th>
      <th class="text-start">{uom}</th>
      <th class="text-end">{mo_cost}</th>
      <th class="text-end">{real_cost}</th>
    </tr></thead>
    <tbody>
      <tr t-if="not atlas_byproduct_lines">
        <td colspan="5" class="text-center atlas-empty">{empty}</td>
      </tr>
      <tr t-foreach="atlas_byproduct_lines" t-as="line">
        <td><span t-out="line.get('name', '')"/></td>
        <td class="text-end text-nowrap"><span t-out="line.get('quantity', 0)"/></td>
        <td><span t-out="line.get('uom_name', '')"/></td>
        <td class="text-end text-nowrap">{self._money_xml("line.get('mo_cost', 0)")}</td>
        <td class="text-end text-nowrap">{self._money_xml("line.get('real_cost', 0)")}</td>
      </tr>
    </tbody>
  </table>
</t>
"""

    def _cost_breakdown_xml(self) -> str:
        title = esc(self._label("cost_breakdown", "Desglose de costos"))
        product = esc(self._label("product", "Producto"))
        uom = esc(self._label("uom", "UdM"))
        cost_component = esc(self._label("cost_component", "Componente"))
        cost_operation = esc(self._label("cost_operation", "Operación"))
        cost_total = esc(self._label("cost_total", "Total"))
        empty = esc(self._label("no_cost_breakdown", "Sin desglose de costos disponible."))
        return f"""
<t t-foreach="atlas_docs" t-as="data">
  <t t-set="atlas_summary" t-value="data.get('summary', {{}})"/>
  <t t-set="atlas_breakdown" t-value="data.get('cost_breakdown') or []"/>
  <div class="atlas-section-title">{title}</div>
  <table class="table atlas-lines">
    <thead><tr>
      <th class="text-start">{product}</th>
      <th class="text-start">{uom}</th>
      <th class="text-end">{cost_component}</th>
      <th class="text-end">{cost_operation}</th>
      <th class="text-end">{cost_total}</th>
    </tr></thead>
    <tbody>
      <tr t-if="not atlas_breakdown">
        <td colspan="5" class="text-center atlas-empty">{empty}</td>
      </tr>
      <tr t-foreach="atlas_breakdown" t-as="line">
        <td><span t-out="line.get('name', '')"/></td>
        <td><span t-out="line.get('uom_name', '')"/></td>
        <td class="text-end text-nowrap">
          {self._money_xml("line.get('unit_avg_cost_component', 0)")}
        </td>
        <td class="text-end text-nowrap">
          {self._money_xml("line.get('unit_avg_cost_operation', 0)")}
        </td>
        <td class="text-end text-nowrap">
          {self._money_xml("line.get('unit_avg_total_cost', 0)")}
        </td>
      </tr>
    </tbody>
  </table>
</t>
"""


THEME_SECTION: dict[str, Any] = {
    "key": "theme",
    "label": "Opciones del tema",
    "help": "El tema aplica estilos sobre el reporte original sin reemplazar su estructura.",
    "options": (
        {
            "key": "accent_headings",
            "label": "Colorear títulos y enlaces con el color de acento",
            "type": "bool",
            "default": True,
        },
        {
            "key": "styled_tables",
            "label": "Aplicar color de acento a cabeceras de tablas",
            "type": "bool",
            "default": True,
        },
        {
            "key": "highlight_totals",
            "label": "Destacar la fila de totales",
            "type": "bool",
            "default": True,
        },
        {
            "key": "uppercase_titles",
            "label": "Títulos en mayúsculas",
            "type": "bool",
            "default": False,
        },
    ),
}


class GenericThemeProfile(ReportProfile):
    """Tema visual por CSS para reportes documentales no certificados.

    No reemplaza la plantilla QWeb: el reporte original se renderiza intacto
    (conservando sus herencias y xpath) y el CSS del tema se inyecta en el HTML
    final antes de generar el PDF. La variante es el ``report_name`` original.
    """

    code = THEME_PROFILE_CODE
    name = "Tema visual para reportes"
    area = "Temas"
    model = ""
    source_report_names = ()
    variants = ()
    labels: dict[str, tuple[str, str]] = {}
    client_side = False
    theme_only = True
    include_custom_section = False
    sections = (THEME_SECTION,)

    def get_variant(self, variant_code: str) -> dict[str, str]:
        """La variante de un tema es el nombre técnico del reporte original."""
        if not variant_code:
            raise ValidationError("Seleccione el reporte al que aplicará el tema.")
        return {"code": variant_code, "label": variant_code, "title": "Tema visual"}

    def metadata(self) -> dict[str, Any]:
        """Describe el perfil de tema para el editor."""
        data = super().metadata()
        data["dynamic_variants"] = True
        data["labels"] = []
        return data

    def is_available(self, env: Any) -> bool:
        """El perfil de tema siempre está disponible."""
        return True

    def get_variant_label(self, env: Any, variant_code: str) -> str:
        """Muestra el nombre visible de la acción de reporte original."""
        action = (
            env["ir.actions.report"]
            .sudo()
            .search([("report_name", "=", variant_code)], order="id", limit=1)
        )
        return (action.name or variant_code) if action else variant_code

    def matches(self, doc: Any, source_report_name: str, variant_code: str) -> bool:
        """El tema coincide con el reporte original completo, no por variante."""
        return variant_code == source_report_name

    def document_matches_variant(self, doc: Any, variant_code: str) -> bool:
        """Comprueba que el documento pertenezca al modelo del reporte original."""
        action = (
            doc.env["ir.actions.report"]
            .sudo()
            .search([("report_name", "=", variant_code)], order="id", limit=1)
        )
        return bool(action and doc._name == action.model)

    def get_documents(self, env: Any, company: Any, variant_code: str, limit: int = 100) -> Any:
        """Documentos del modelo del reporte original en la compañía."""
        action = (
            env["ir.actions.report"]
            .sudo()
            .search([("report_name", "=", variant_code)], order="id", limit=1)
        )
        if not action:
            return env["ir.actions.report"].sudo().browse()
        model = env[action.model].sudo()
        domain = [("company_id", "=", company.id)] if "company_id" in model._fields else []
        return model.search(domain, order="id desc", limit=limit)


PROFILE_CLASSES: tuple[type[ReportProfile], ...] = (
    AccountInvoiceProfile,
    SaleOrderProfile,
    PurchaseOrderProfile,
    PurchaseQuotationProfile,
    StockDeliveryProfile,
    StockPickingProfile,
    StockReturnProfile,
    CountSheetProfile,
    AccountPaymentProfile,
    AccountStatementProfile,
    MrpProductionProfile,
    MrpWorkorderProfile,
    BomOverviewProfile,
    MoOverviewProfile,
    PosSalesDetailsProfile,
    GenericThemeProfile,
)

PROFILES: dict[str, type[ReportProfile]] = {}


def register_profile(profile_class: type[ReportProfile]) -> None:
    """Registra la clase de un perfil; los addons puente lo llaman al importarse."""
    code = profile_class.code
    if not code:
        raise ValueError("El perfil debe declarar un código.")
    existing = PROFILES.get(code)
    if existing is not None and existing is not profile_class:
        raise ValueError(f"El perfil {code!r} ya está registrado.")
    PROFILES[code] = profile_class


def _prototype(profile_class: type[ReportProfile]) -> ReportProfile:
    """Crea una instancia de metadatos sin variante ni especificación activas."""
    return object.__new__(profile_class)


def get_profile(profile_code: str) -> ReportProfile:
    """Devuelve el prototipo de un perfil registrado o falla."""
    profile_class = PROFILES.get(profile_code)
    if profile_class is None:
        raise UserError(f"El tipo de formato {profile_code!r} no está disponible.")
    return _prototype(profile_class)


def bind_profile(profile_code: str, variant_code: str, spec: dict[str, Any]) -> ReportProfile:
    """Crea una instancia de perfil lista para compilar o renderizar."""
    profile_class = PROFILES.get(profile_code)
    if profile_class is None:
        raise UserError(f"El tipo de formato {profile_code!r} no está disponible.")
    return profile_class(variant_code, spec)


def available_profiles(env: Any) -> list[ReportProfile]:
    """Perfiles cuyo módulo de origen está instalado."""
    return [
        _prototype(profile_class)
        for profile_class in PROFILES.values()
        if _prototype(profile_class).is_available(env)
    ]


def profile_for_source(report_name: str) -> ReportProfile | None:
    """Perfil certificado que atiende una plantilla QWeb de Odoo."""
    for profile_class in PROFILES.values():
        if report_name in profile_class.source_report_names:
            return _prototype(profile_class)
    return None


def all_profiles() -> list[ReportProfile]:
    """Todos los perfiles registrados, incluidos los de addons puente."""
    return [_prototype(profile_class) for profile_class in PROFILES.values()]


for _profile_class in PROFILE_CLASSES:
    register_profile(_profile_class)
