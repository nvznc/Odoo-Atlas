"""Prueba de humo del editor OWL en un navegador real (fuera del CI estándar)."""

from __future__ import annotations

from odoo.exceptions import UserError
from odoo.tests import HttpCase, tagged
from odoo.tests.common import new_test_user

from ..services.profiles import get_profile

EDITOR_URL = "/odoo/action-atlas_report_studio.action_atlas_report_editor"

JS_HELPERS = """
    const fail = (message) => {
        throw new Error(`[ATLAS_REPORT_UI] ${message}`);
    };
    const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
    const waitFor = async (predicate, message, timeout = 60000) => {
        const deadline = Date.now() + timeout;
        while (Date.now() < deadline) {
            const value = predicate();
            if (value) {
                return value;
            }
            await sleep(150);
        }
        return fail(message);
    };
"""


@tagged("post_install", "-at_install", "atlas_report_ui")
class TestAtlasReportUI(HttpCase):
    """Carga el editor, valida la vista previa real y publica desde el navegador."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.designer = new_test_user(
            cls.env,
            login="atlas_report_ui",
            password="atlas_report_ui",
            groups=(
                "base.group_user,atlas_report_studio.group_report_designer,"
                "sales_team.group_sale_manager"
            ),
            company_id=cls.env.company.id,
            company_ids=[(6, 0, [cls.env.company.id])],
        )
        partner = cls.env["res.partner"].sudo().create({"name": "Cliente UI Atlas"})
        product = (
            cls.env["product.product"]
            .sudo()
            .create(
                {
                    "name": "Servicio UI Atlas",
                    "type": "service",
                    "list_price": 50.0,
                    "sale_ok": True,
                }
            )
        )
        cls.order = (
            cls.env["sale.order"]
            .sudo()
            .create(
                {
                    "partner_id": partner.id,
                    "order_line": [
                        (
                            0,
                            0,
                            {
                                "product_id": product.id,
                                "name": "Servicio UI Atlas",
                                "product_uom_qty": 1.0,
                                "price_unit": 50.0,
                            },
                        )
                    ],
                }
            )
        )
        spec = get_profile("sale.order").default_spec("quotation")
        spec["title"] = "UI PRESUPUESTO ATLAS"
        cls.template = (
            cls.env["atlas.report.template"]
            .sudo()
            .create(
                {
                    "name": "Presupuesto UI",
                    "profile": "sale.order",
                    "variant": "quotation",
                    "company_id": cls.env.company.id,
                    "priority": 10,
                    "spec": spec,
                }
            )
        )

    def test_editor_loads_preview_and_publishes(self):
        """El editor renderiza OWL, muestra la vista previa y publica la versión 1."""
        code = f"""
            (async () => {{
                {JS_HELPERS}
                try {{
                    const root = await waitFor(() => {{
                        const alert = document.querySelector(".o_atlas_rs_alert");
                        if (alert) {{
                            throw new Error(alert.textContent.trim());
                        }}
                        const editor = document.querySelector(".o_atlas_report_studio");
                        if (!editor) {{
                            return null;
                        }}
                        const item = editor.querySelector(".o_atlas_rs_template_item");
                        const frame = editor.querySelector(".o_atlas_rs_iframe");
                        return item && frame ? editor : null;
                    }}, "el editor no cargó la plantilla y la vista previa");

                    const menuTabs = [...root.querySelectorAll(".o_atlas_rs_menu_tab")];
                    const menuLabels = menuTabs.map((tab) => tab.textContent.trim());
                    for (const expected of [
                        "Archivo",
                        "Inicio",
                        "Insertar",
                        "Formato",
                        "Datos",
                        "Vista",
                    ]) {{
                        if (!menuLabels.includes(expected)) {{
                            fail(`no se encontró el menú dinámico ${{expected}}`);
                        }}
                    }}
                    const explorerNodes = root.querySelectorAll(".o_atlas_rs_explorer_node");
                    if (explorerNodes.length < 5) {{
                        fail("el explorador del formato no mostró sus nodos");
                    }}
                    const dataMenu = menuTabs.find((tab) => tab.textContent.trim() === "Datos");
                    dataMenu.click();
                    await waitFor(() => {{
                        const commands = [...root.querySelectorAll(".o_atlas_rs_ribbon_cmd")];
                        return commands.some((cmd) => cmd.textContent.includes("Exportar PDF"));
                    }}, "el menú Datos no mostró sus comandos");
                    const homeMenu = [...root.querySelectorAll(".o_atlas_rs_menu_tab")].find(
                        (tab) => tab.textContent.trim() === "Inicio"
                    );
                    homeMenu.click();
                    await waitFor(() => {{
                        const commands = [...root.querySelectorAll(".o_atlas_rs_ribbon_cmd")];
                        return commands.some((cmd) => cmd.textContent.includes("Actualizar"));
                    }}, "el menú Inicio no mostró sus comandos");

                    const iframe = root.querySelector(".o_atlas_rs_iframe");
                    await waitFor(() => {{
                        const doc = iframe.contentDocument;
                        return (
                            doc &&
                            doc.body &&
                            doc.body.textContent.includes("UI PRESUPUESTO ATLAS")
                        );
                    }}, "la vista previa no mostró el título del formato");

                    const tabs = [...root.querySelectorAll(".o_atlas_rs_tab")];
                    const sectionsTab = tabs.find((tab) => tab.textContent.trim() === "Secciones");
                    if (!sectionsTab) {{
                        fail("no se encontró la pestaña Secciones");
                    }}
                    sectionsTab.click();
                    await waitFor(
                        () => root.querySelectorAll(".o_atlas_rs_section_card").length > 0,
                        "no se mostraron las secciones"
                    );

                    const textsTab = tabs.find((tab) => tab.textContent.trim() === "Textos");
                    if (!textsTab) {{
                        fail("no se encontró la pestaña Textos");
                    }}
                    textsTab.click();
                    await waitFor(
                        () => root.querySelectorAll(".o_atlas_rs_label_row").length > 0,
                        "no se mostraron las etiquetas"
                    );

                    const actionButtons = root.querySelectorAll(
                        ".o_atlas_rs_topbar_actions button"
                    );
                    const publishButton = [...actionButtons].find((button) =>
                        button.textContent.includes("Publicar")
                    );
                    if (!publishButton || publishButton.disabled) {{
                        fail("el botón Publicar no está disponible");
                    }}
                    publishButton.click();
                    await waitFor(() => {{
                        const badges = root.querySelector(".o_atlas_rs_topbar_badges");
                        return badges && badges.textContent.includes("Publicado v1");
                    }}, "el formato no se publicó en el editor");
                    console.log("[ATLAS_REPORT_UI] OK");
                }} catch (error) {{
                    console.error(error.message || String(error));
                }}
            }})();
        """
        self.browser_js(
            EDITOR_URL,
            code,
            login=self.designer.login,
            timeout=180,
            success_signal="[ATLAS_REPORT_UI] OK",
        )
        self.assertEqual(self.template.state, "published")
        self.assertEqual(self.template.version, 1)

    def test_create_theme_from_catalog(self):
        """El catálogo permite crear un tema visual para un reporte no certificado."""
        code = f"""
            (async () => {{
                {JS_HELPERS}
                try {{
                    const root = await waitFor(() => {{
                        const alert = document.querySelector(".o_atlas_rs_alert");
                        if (alert) {{
                            throw new Error(alert.textContent.trim());
                        }}
                        const editor = document.querySelector(".o_atlas_report_studio");
                        const tabs = editor?.querySelectorAll(".o_atlas_rs_tab");
                        return editor && tabs && tabs.length ? editor : null;
                    }}, "el editor no cargó");

                    const catalogTab = [...root.querySelectorAll(".o_atlas_rs_tab")]
                        .find((tab) => tab.textContent.trim() === "Catálogo");
                    if (!catalogTab) {{
                        fail("no se encontró la pestaña Catálogo");
                    }}
                    catalogTab.click();
                    const row = await waitFor(() => {{
                        const rows = [...root.querySelectorAll(".o_atlas_rs_catalog_row")];
                        return rows.find((item) =>
                            item.textContent.includes("sale.report_saleorder_raw")
                        );
                    }}, "no se encontró un reporte no certificado elegible en el catálogo");
                    const button = [...row.querySelectorAll("button")]
                        .find((item) => item.textContent.includes("Crear tema"));
                    if (!button) {{
                        fail("el reporte no certificado no ofrece Crear tema");
                    }}
                    button.click();
                    await waitFor(() => {{
                        const title = root.querySelector(".o_atlas_rs_topbar_name");
                        const meta = root.querySelector(".o_atlas_rs_topbar_meta");
                        return (
                            title &&
                            title.textContent.startsWith("Tema ·") &&
                            meta &&
                            meta.textContent.includes("Tema visual para reportes")
                        );
                    }}, "el editor no abrió el tema recién creado");
                    await waitFor(() => {{
                        const frame = root.querySelector(".o_atlas_rs_iframe");
                        const doc = frame && frame.contentDocument;
                        return (
                            doc &&
                            doc.getElementById("atlas-report-theme") &&
                            doc.body &&
                            doc.body.textContent.includes("Cliente UI Atlas")
                        );
                    }}, "la vista previa del tema no inyectó el CSS sobre el reporte original");
                    const sectionsTab = [...root.querySelectorAll(".o_atlas_rs_tab")]
                        .find((tab) => tab.textContent.trim() === "Secciones");
                    sectionsTab.click();
                    await waitFor(() => {{
                        const cards = root.querySelectorAll(".o_atlas_rs_section_card");
                        return (
                            cards.length > 0 &&
                            cards[0].textContent.includes("Opciones del tema")
                        );
                    }}, "el tema no mostró sus opciones de sección");
                    console.log("[ATLAS_REPORT_UI] OK");
                }} catch (error) {{
                    console.error(error.message || String(error));
                }}
            }})();
        """
        self.browser_js(
            EDITOR_URL,
            code,
            login=self.designer.login,
            timeout=180,
            success_signal="[ATLAS_REPORT_UI] OK",
        )
        theme = self.env["atlas.report.template"].search(
            [("profile", "=", "theme.generic"), ("variant", "=", "sale.report_saleorder_raw")],
            limit=1,
        )
        self.assertTrue(theme)
        self.assertEqual(theme.state, "draft")

    def test_pos_preview_label_selection_and_editing(self):
        """Permite seleccionar, editar, mover y eliminar una etiqueta POS."""
        if "pos.order" not in self.env:
            self.skipTest("point_of_sale no está instalado en esta base.")
        try:
            profile = get_profile("pos.receipt")
        except UserError:
            self.skipTest("El puente atlas_report_studio_pos no está disponible.")
        spec = profile.default_spec("receipt")
        for section in spec["sections"]:
            if section["key"] == "header":
                section["enabled"] = True
                section["options"]["title_text"] = "POS UI ATLAS"
        template = (
            self.env["atlas.report.template"]
            .sudo()
            .create(
                {
                    "name": "Ticket POS UI",
                    "profile": "pos.receipt",
                    "variant": "receipt",
                    "company_id": self.env.company.id,
                    "priority": 500,
                    "spec": spec,
                }
            )
        )
        code = f"""
            (async () => {{
                {JS_HELPERS}
                try {{
                    const root = await waitFor(() => {{
                        const alert = document.querySelector(".o_atlas_rs_alert");
                        if (alert) {{
                            throw new Error(alert.textContent.trim());
                        }}
                        const editor = document.querySelector(".o_atlas_report_studio");
                        const frame = editor?.querySelector(".o_atlas_rs_pos_iframe");
                        const doc = frame?.contentDocument;
                        const label = doc?.querySelector('[data-atlas-object="receipt"]');
                        return label ? editor : null;
                    }}, "la vista previa POS no cargó sus etiquetas interactivas");
                    const frame = root.querySelector(".o_atlas_rs_pos_iframe");
                    const doc = frame.contentDocument;
                    const label = doc.querySelector('[data-atlas-object="receipt"]');
                    const rect = label.getBoundingClientRect();
                    label.dispatchEvent(
                        new MouseEvent("mousedown", {{
                            bubbles: true,
                            cancelable: true,
                            button: 0,
                            clientX: rect.left + 2,
                            clientY: rect.top + 2,
                        }})
                    );
                    doc.dispatchEvent(new MouseEvent("mouseup", {{ bubbles: true }}));
                    const textInput = await waitFor(
                        () => root.querySelector("#atlas-object-text"),
                        "no se abrió el inspector de la etiqueta seleccionada"
                    );
                    if (textInput.value !== "Recibo") {{
                        fail(`texto inicial inesperado: ${{textInput.value}}`);
                    }}
                    textInput.value = "COMPROBANTE UI";
                    textInput.dispatchEvent(new Event("input", {{ bubbles: true }}));
                    await waitFor(
                        () =>
                            doc.querySelector('[data-atlas-object="receipt"]').textContent ===
                            "COMPROBANTE UI",
                        "la edición de texto no se reflejó en la vista previa"
                    );
                    const objectTab = await waitFor(
                        () =>
                            [...root.querySelectorAll(".o_atlas_rs_menu_tab")].find((tab) =>
                                tab.textContent.trim().startsWith("Etiqueta:")
                            ),
                        "no apareció la pestaña contextual de etiqueta"
                    );
                    objectTab.click();
                    const rightButton = await waitFor(
                        () =>
                            [...root.querySelectorAll(".o_atlas_rs_ribbon_cmd")].find((button) =>
                                button.textContent.includes("Derecha")
                            ),
                        "no aparecieron los comandos para mover la etiqueta"
                    );
                    rightButton.click();
                    await waitFor(() => {{
                        const style = doc.querySelector('[data-atlas-object="receipt"]').style;
                        return style.transform.includes("4px");
                    }}, "el comando Derecha no movió la etiqueta");
                    const movedLabel = doc.querySelector('[data-atlas-object="receipt"]');
                    const movedRect = movedLabel.getBoundingClientRect();
                    movedLabel.dispatchEvent(
                        new MouseEvent("mousedown", {{
                            bubbles: true,
                            cancelable: true,
                            button: 0,
                            clientX: movedRect.left + 2,
                            clientY: movedRect.top + 2,
                        }})
                    );
                    doc.dispatchEvent(
                        new MouseEvent("mousemove", {{
                            bubbles: true,
                            clientX: movedRect.left + 12,
                            clientY: movedRect.top + 7,
                        }})
                    );
                    doc.dispatchEvent(new MouseEvent("mouseup", {{ bubbles: true }}));
                    await waitFor(() => {{
                        const style = doc.querySelector('[data-atlas-object="receipt"]').style;
                        return style.transform.includes("14px") && style.transform.includes("5px");
                    }}, "arrastrar la etiqueta no actualizó su posición");
                    const removeButton = await waitFor(
                        () =>
                            [...root.querySelectorAll(".o_atlas_rs_ribbon_cmd")].find(
                                (button) => button.textContent.trim() === "Eliminar"
                            ),
                        "no apareció el comando Eliminar"
                    );
                    removeButton.click();
                    await waitFor(
                        () =>
                            doc.querySelector('[data-atlas-object="receipt"]').style.display ===
                            "none",
                        "Eliminar no ocultó la etiqueta"
                    );
                    const saveButton = await waitFor(() => {{
                        const buttons = [
                            ...root.querySelectorAll(".o_atlas_rs_topbar_actions button"),
                        ];
                        const button = buttons.find((item) =>
                            item.textContent.includes("Guardar")
                        );
                        return button && !button.disabled ? button : null;
                    }}, "Guardar no está disponible tras editar la etiqueta");
                    saveButton.click();
                    await waitFor(
                        () => {{
                            const buttons = [
                                ...root.querySelectorAll(".o_atlas_rs_topbar_actions button"),
                            ];
                            const button = buttons.find((item) =>
                                item.textContent.includes("Guardar")
                            );
                            return button && button.disabled;
                        }},
                        "no se guardaron los cambios de la etiqueta"
                    );
                    console.log("[ATLAS_REPORT_UI] OK");
                }} catch (error) {{
                    console.error(error.message || String(error));
                }}
            }})();
        """
        self.browser_js(
            EDITOR_URL,
            code,
            login=self.designer.login,
            timeout=180,
            success_signal="[ATLAS_REPORT_UI] OK",
        )
        template.invalidate_recordset()
        objects = template.spec["objects"]
        self.assertEqual(objects["receipt"]["text"], "COMPROBANTE UI")
        self.assertEqual(objects["receipt"]["offset_x"], 14)
        self.assertEqual(objects["receipt"]["offset_y"], 5)
        self.assertFalse(objects["receipt"]["visible"])
