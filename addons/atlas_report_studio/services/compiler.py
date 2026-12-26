"""Compilador seguro de especificaciones JSON a plantillas QWeb.

El compilador solo emite XML a partir de los fragmentos certificados del perfil.
Las especificaciones de usuario aportan textos, colores validados, orden y
visibilidad de secciones; nunca se insertan como QWeb, CSS o JavaScript libre.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from lxml import etree
from odoo.exceptions import ValidationError

from .profiles import FONT_FAMILIES, bind_profile

COMPILER_VERSION = 1
_FORBIDDEN_QWEB = ("t-raw", "t-js", "t-call-assets")


def _sha256(value: str) -> str:
    """Calcula el hash SHA-256 de un texto."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def normalize_spec(profile_code: str, variant_code: str, raw_spec: Any) -> dict[str, Any]:
    """Valida una especificación contra el perfil y devuelve su forma canónica."""
    profile = bind_profile(profile_code, variant_code, {})
    return profile.normalize_spec(raw_spec)


def compile_spec(
    profile_code: str, variant_code: str, raw_spec: Any
) -> tuple[dict[str, Any], str, str]:
    """Compila una especificación y devuelve (spec normalizada, arch, hash)."""
    profile = bind_profile(profile_code, variant_code, {})
    normalized = profile.normalize_spec(raw_spec)
    bound = bind_profile(profile_code, variant_code, normalized)
    if bound.client_side:
        arch = _compile_client_side(profile_code, variant_code, normalized)
    elif bound.theme_only:
        arch = _compile_theme_css(bound)
    else:
        arch = _build_qweb(bound)
        _validate_qweb(arch)
    return normalized, arch, _sha256(arch)


def _compile_client_side(profile_code: str, variant_code: str, normalized: dict[str, Any]) -> str:
    """Serializa el layout POS de forma canónica para enviarlo al cliente."""
    payload = {
        "compiler": COMPILER_VERSION,
        "profile": profile_code,
        "variant": variant_code,
        "spec": normalized,
    }
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _compile_theme_css(profile: Any) -> str:
    """Genera el CSS de un tema visual a partir de valores validados."""
    style = profile.spec["style"]
    options = profile._options("theme")
    accent = style["accent_color"]
    text = style["text_color"]
    muted = style["muted_color"]
    border = style["border_color"]
    font = FONT_FAMILIES[style["font_family"]]
    size = int(style["font_size"])
    rules = [
        f"body {{ font-family: {font} !important; color: {text} !important; "
        f"font-size: {size}pt; }}",
    ]
    if options.get("accent_headings", True):
        rules.append(
            "h1, h2, h3, h4, h5, h6, .o_report_layout_standard h2, "
            f".o_report_layout_standard h3 {{ color: {accent} !important; }}"
        )
        rules.append(f"a {{ color: {accent} !important; }}")
    if options.get("uppercase_titles"):
        rules.append(
            "h1, h2, h3, h4 { text-transform: uppercase !important; letter-spacing: 0.3px; }"
        )
    if options.get("styled_tables", True):
        rules.append(
            "table.table thead th, table.o_main_table thead th, "
            ".o_main_table thead > tr > th, table thead th { "
            f"background-color: {accent} !important; color: #ffffff !important; "
            f"border-color: {accent} !important; }}"
        )
        rules.append(
            "table.table thead th *, table.o_main_table thead th *, "
            "table thead th * { color: #ffffff !important; }"
        )
    rules.append(
        "table.table td, table.table th, table.o_main_table td, "
        f".o_main_table th {{ border-color: {border} !important; }}"
    )
    if options.get("highlight_totals", True):
        rules.append(
            ".o_total, tr.o_total > td, .o_total_table tr.o_total td, "
            ".o_total_table tr.o_total th { "
            f"border-color: {accent} !important; background-color: #f8fafc !important; }}"
        )
        rules.append(
            ".o_total td, .o_total span, .o_total strong, "
            ".o_total_table tr.o_total td { "
            f"color: {accent} !important; }}"
        )
        rules.append(f".oe_subtotal_footer_separator {{ border-color: {accent} !important; }}")
    if style["compact"]:
        rules.append(
            ".table td, .table th, .o_main_table td, .o_main_table th { "
            "padding-top: 3px !important; padding-bottom: 3px !important; }"
        )
    rules.append(f".text-muted, .text-secondary {{ color: {muted} !important; }}")
    return "\n".join(rules)


def _build_multi_doc_qweb(profile: Any, css: str) -> str:
    """Envuelve un perfil multi-documento en una sola página con layout externo."""
    body = profile.render_multi_doc_body()
    return f"""<t t-call="web.html_container">
    <t t-set="o" t-value="docs[:1]"/>
    <t t-set="company" t-value="docs[:1].company_id"/>
    <t t-set="forced_vat" t-value="0"/>
    <t t-call="web.external_layout">
        <div class="page atlas-doc">
            <style type="text/css">{css}</style>
            {body}
        </div>
    </t>
</t>"""


def _build_context_qweb(profile: Any, css: str) -> str:
    """Envuelve un perfil de datos de reporte sin bucle de documentos."""
    body = profile.render_context_body()
    return f"""<t t-call="web.html_container">
    <t t-set="o" t-value="env.company"/>
    <t t-set="company" t-value="env.company"/>
    <t t-set="forced_vat" t-value="0"/>
    <t t-call="web.external_layout">
        <div class="page atlas-doc">
            <style type="text/css">{css}</style>
            {body}
        </div>
    </t>
</t>"""


def _build_qweb(profile: Any) -> str:
    """Envuelve el cuerpo del perfil con el layout externo estándar de Odoo."""
    spec = profile.spec
    css = _build_css(spec["style"])
    if profile.multi_doc:
        return _build_multi_doc_qweb(profile, css)
    if profile.context_data:
        return _build_context_qweb(profile, css)
    body = profile.render_body()
    header_setup = profile.render_header_setup()
    return f"""<t t-call="web.html_container">
    <t t-foreach="docs" t-as="o">
        <t t-set="lang" t-value="env.lang"/>
        <t t-if="'partner_id' in o._fields and o.partner_id and o.partner_id.lang">
            <t t-set="lang" t-value="o.partner_id.lang"/>
        </t>
        <t t-set="o" t-value="o.with_context(lang=lang)"/>
        <t t-set="company" t-value="o.company_id"/>
        <t t-set="forced_vat"
           t-value="o.fiscal_position_id.foreign_vat if 'fiscal_position_id' in o._fields else 0"/>
        <t t-call="web.external_layout" t-lang="lang">
            {header_setup}
            <div class="page atlas-doc">
                <style type="text/css">{css}</style>
                {body}
            </div>
        </t>
    </t>
</t>"""


def _validate_qweb(arch: str) -> None:
    """Verifica que el XML generado sea bien formado y no use directivas prohibidas."""
    try:
        etree.fromstring(arch.encode("utf-8"))
    except etree.XMLSyntaxError as error:
        raise ValidationError(f"El formato generó un XML inválido: {error}") from error
    lowered = arch.lower()
    for directive in _FORBIDDEN_QWEB:
        if f"{directive}=" in lowered:
            raise ValidationError(f"El formato contiene una directiva no permitida: {directive}.")


def _build_css(style: dict[str, Any]) -> str:
    """Construye el CSS embebido con valores previamente validados."""
    accent = style["accent_color"]
    text = style["text_color"]
    muted = style["muted_color"]
    border = style["border_color"]
    font = FONT_FAMILIES[style["font_family"]]
    size = int(style["font_size"])
    compact = bool(style["compact"])
    cell_pad = "4px 7px" if compact else "7px 9px"
    table_margin = "10px" if compact else "16px"
    return f"""
.atlas-doc {{ color: {text}; font-family: {font}; font-size: {size}pt; line-height: 1.35; }}
.atlas-doc .atlas-section {{ margin-bottom: {table_margin}; }}
.atlas-doc .atlas-header-table {{ width: 100%; border-collapse: collapse; }}
.atlas-doc .atlas-header-main {{ vertical-align: top; }}
.atlas-doc .atlas-header-side {{ width: 24%; text-align: right; vertical-align: top; }}
.atlas-doc .atlas-title {{
  color: {accent}; font-size: {size + 8}pt; font-weight: bold;
  line-height: 1.1; letter-spacing: 0.2px;
}}
.atlas-doc .atlas-doc-name {{ color: {muted}; font-size: {size + 1}pt; margin-top: 3px; }}
.atlas-doc .atlas-badge {{
  display: inline-block; padding: 3px 8px; border: 1px solid {accent};
  border-radius: 3px; color: {accent}; font-size: {max(size - 2, 8)}pt;
  font-weight: bold; letter-spacing: 0.4px;
}}
.atlas-doc .atlas-badge-cancel {{ border-color: {muted}; color: {muted}; }}
.atlas-doc .atlas-parties {{ width: 100%; border-collapse: collapse; }}
.atlas-doc .atlas-party {{
  vertical-align: top; padding: 9px 11px; border: 1px solid {border};
  border-top: 3px solid {accent}; background: #fbfcfd;
}}
.atlas-doc .atlas-party-secondary {{ border-top-color: {muted}; }}
.atlas-doc .atlas-kicker {{
  color: {muted}; font-size: {max(size - 2, 8)}pt; font-weight: bold;
  letter-spacing: 0.7px; text-transform: uppercase; margin-bottom: 5px;
}}
.atlas-doc .atlas-vat {{ color: {muted}; margin-top: 3px; }}
.atlas-doc .atlas-meta {{ width: 100%; border-collapse: collapse; }}
.atlas-doc .atlas-meta-cell {{
  width: 25%; vertical-align: top; padding: 6px 8px;
  border-top: 1px solid {border}; border-bottom: 1px solid {border};
}}
.atlas-doc .atlas-meta-label {{
  color: {muted}; font-size: {max(size - 2, 8)}pt; font-weight: bold;
  text-transform: uppercase; letter-spacing: 0.4px;
}}
.atlas-doc .atlas-meta-value {{ margin-top: 2px; }}
.atlas-doc table.atlas-lines {{ width: 100%; border-collapse: collapse; margin-top: 2px; }}
.atlas-doc table.atlas-lines thead {{ display: table-row-group; }}
.atlas-doc table.atlas-lines th {{
  background: {accent}; color: #ffffff; font-weight: bold; padding: {cell_pad};
  border: 1px solid {accent}; font-size: {max(size - 1, 8)}pt;
}}
.atlas-doc table.atlas-lines td {{
  padding: {cell_pad}; border-bottom: 1px solid {border};
  vertical-align: top;
}}
.atlas-doc table.atlas-lines tr.atlas-line-section td {{
  background: #f3f4f6; color: {text}; font-weight: bold;
  border-bottom: 1px solid {border}; padding-top: 10px;
}}
.atlas-doc table.atlas-lines tr.atlas-line-note td {{
  color: {muted}; font-style: italic; border-bottom: 1px solid {border};
}}
.atlas-doc .atlas-sku {{ color: {muted}; font-size: {max(size - 2, 8)}pt; }}
.atlas-doc .atlas-totals-wrap {{ width: 48%; margin-left: 52%; }}
.atlas-doc table.atlas-totals {{ width: 100%; border-collapse: collapse; }}
.atlas-doc table.atlas-totals td {{ padding: 4px 6px; border-bottom: 1px solid {border}; }}
.atlas-doc table.atlas-totals tr.o_total td {{
  border-top: 2px solid {accent}; border-bottom: 2px solid {accent};
  background: #f8fafc; font-size: {size + 2}pt; padding-top: 7px; padding-bottom: 7px;
}}
.atlas-doc .atlas-words {{ width: 48%; margin-left: 52%; color: {muted};
  font-size: {max(size - 2, 8)}pt; margin-top: 5px; }}
.atlas-doc .atlas-payments {{ width: 55%; margin-left: 45%; }}
.atlas-doc table.atlas-payments-table {{ width: 100%; border-collapse: collapse; }}
.atlas-doc table.atlas-payments-table td {{ padding: 4px 6px; border-bottom: 1px solid {border}; }}
.atlas-doc tr.atlas-due-row td {{ border-top: 2px solid {border}; }}
.atlas-doc .atlas-section-title {{
  color: {accent}; font-weight: bold; font-size: {size + 1}pt;
  margin-bottom: 5px; padding-bottom: 3px; border-bottom: 1px solid {border};
}}
.atlas-doc .atlas-note {{ margin-bottom: 5px; }}
.atlas-doc .atlas-amount-box {{
  width: 55%; margin-left: 45%; padding: 10px 12px; text-align: right;
  border: 1px solid {border}; border-top: 3px solid {accent}; background: #fbfcfd;
}}
.atlas-doc .atlas-amount-label {{
  color: {muted}; font-size: {max(size - 2, 8)}pt; font-weight: bold;
  text-transform: uppercase; letter-spacing: 0.4px;
}}
.atlas-doc .atlas-amount-value {{ color: {accent}; font-size: {size + 6}pt; font-weight: bold; }}
.atlas-doc .atlas-statement-summary {{ width: 70%; margin-left: 30%; border-collapse: collapse; }}
.atlas-doc .atlas-statement-summary td {{
  padding: 5px 7px; border-bottom: 1px solid {border};
}}
.atlas-doc .atlas-barcode {{ text-align: center; margin-top: 8px; }}
.atlas-doc .atlas-qty {{ color: {accent}; font-size: {size + 4}pt; font-weight: bold; }}
.atlas-doc .atlas-custom-text {{ white-space: pre-line; }}
.atlas-doc .atlas-empty {{ color: {muted}; }}
.atlas-doc .atlas-signature-image {{ max-height: 110px; max-width: 230px; }}
.atlas-doc .atlas-signed {{ margin-bottom: 12px; }}
.atlas-doc .atlas-signed-label, .atlas-doc .atlas-signed-by {{ color: {muted}; }}
.atlas-doc table.atlas-signatures {{ width: 100%; border-collapse: collapse; margin-top: 20px; }}
.atlas-doc .atlas-signature-line {{ border-top: 1px solid {text}; margin-top: 34px; }}
.atlas-doc .atlas-signature-caption {{ color: {muted}; font-size: {max(size - 2, 8)}pt;
  padding-top: 3px; }}
.atlas-doc tr {{ page-break-inside: avoid; }}
"""
