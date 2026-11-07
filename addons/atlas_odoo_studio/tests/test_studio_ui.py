from __future__ import annotations

from odoo.tests import HttpCase, tagged
from odoo.tests.common import new_test_user

EDITOR_URL = "/odoo/action-atlas_odoo_studio.action_studio_editor"

# Utilidades compartidas por las pruebas ejecutadas en el navegador real.
JS_HELPERS = """
    const fail = (message) => {
        throw new Error(`[ATLAS_UI] ${message}`);
    };
    const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
    const waitFor = async (predicate, message, timeout = 30000) => {
        const deadline = Date.now() + timeout;
        while (Date.now() < deadline) {
            const value = predicate();
            if (value) {
                return value;
            }
            await sleep(100);
        }
        return fail(message);
    };
    const dragEvent = (type, dataTransfer, extra = {}) =>
        new DragEvent(type, {
            bubbles: true,
            cancelable: true,
            dataTransfer,
            ...extra,
        });
"""


@tagged("post_install", "-at_install", "atlas_studio", "atlas_studio_ui")
class TestStudioUI(HttpCase):
    """Pruebas de humo del editor OWL en un navegador real."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.designer = new_test_user(
            cls.env,
            login="atlas_ui",
            password="atlas_ui",
            groups=(
                "base.group_user,base.group_partner_manager,atlas_odoo_studio.group_studio_designer"
            ),
        )

    def _browser_js(self, url_path: str, code: str, success_signal: str) -> None:
        self.browser_js(
            url_path,
            code,
            login=self.designer.login,
            timeout=120,
            success_signal=success_signal,
        )

    def test_editor_renders_preview_and_properties(self):
        """El editor muestra la vista previa y permite inspeccionar un campo."""
        code = f"""
            (async () => {{
                {JS_HELPERS}
                try {{
                    const root = await waitFor(() => {{
                        const alert = document.querySelector(".o_atlas_alert");
                        if (alert) {{
                            throw new Error(alert.textContent.trim());
                        }}
                        const studio = document.querySelector(".o_atlas_studio");
                        if (!studio) {{
                            return null;
                        }}
                        const hasPreview = studio.querySelector(".o_atlas_preview_form");
                        const hasFields = studio.querySelectorAll(
                            ".o_atlas_field_list .o_atlas_field"
                        ).length;
                        const hasWidgets = studio.querySelectorAll(
                            ".o_atlas_preview [data-atlas-field]"
                        ).length;
                        return hasPreview && hasFields && hasWidgets ? studio : null;
                    }}, "el editor no mostro la vista previa");

                    const field = root.querySelector(".o_atlas_preview [data-atlas-field]");
                    const fieldName = field.dataset.atlasField;
                    field.click();
                    const props = await waitFor(
                        () => root.querySelector(".o_atlas_props"),
                        "falta el panel de propiedades"
                    );
                    if (!props.textContent.includes(fieldName)) {{
                        fail("el panel de propiedades no identifica el campo");
                    }}

                    const [previewTab, structureTab] = root.querySelectorAll(".o_atlas_mode");
                    structureTab.click();
                    await waitFor(
                        () => root.querySelector(".o_atlas_tree .o_atlas_node"),
                        "falta el arbol de estructura"
                    );
                    previewTab.click();
                    await waitFor(
                        () => root.querySelector(".o_atlas_preview"),
                        "no se volvio a la vista previa"
                    );

                    console.log("[ATLAS_UI] OK");
                }} catch (error) {{
                    console.error(error.message || String(error));
                }}
            }})();
        """
        self._browser_js(EDITOR_URL, code, "[ATLAS_UI] OK")

    def test_drag_field_from_palette_into_form(self):
        """Arrastrar un campo de la paleta lo inserta en la vista previa."""
        code = f"""
            (async () => {{
                {JS_HELPERS}
                try {{
                    const root = await waitFor(() => {{
                        const alert = document.querySelector(".o_atlas_alert");
                        if (alert) {{
                            throw new Error(alert.textContent.trim());
                        }}
                        const studio = document.querySelector(".o_atlas_studio");
                        if (!studio) {{
                            return null;
                        }}
                        const hasWidgets = studio.querySelectorAll(
                            ".o_atlas_preview [data-atlas-field]"
                        ).length;
                        return hasWidgets ? studio : null;
                    }}, "el editor no mostro campos en la vista");

                    const countFields = () =>
                        root.querySelectorAll(".o_atlas_preview [data-atlas-field]").length;
                    const before = countFields();

                    const used = new Set(
                        [...root.querySelectorAll(".o_atlas_preview [data-atlas-field]")].map(
                            (element) => element.dataset.atlasField
                        )
                    );
                    const palette = [
                        ...root.querySelectorAll(".o_atlas_field_list [data-atlas-field]")
                    ].filter((element) => !used.has(element.dataset.atlasField));
                    // El usuario de prueba no tiene acceso a campos contables;
                    // usamos un campo de contacto sencillo y legible.
                    const source =
                        palette.find((element) =>
                            ["barcode", "comment", "ref", "active"].includes(
                                element.dataset.atlasField
                            )
                        ) || palette[0];
                    if (!source) {{
                        fail("no hay campos libres en la paleta");
                    }}

                    const target = root.querySelector(".o_atlas_preview [data-atlas-field]");
                    const box = target.getBoundingClientRect();
                    const point = {{ clientX: box.left + 12, clientY: box.bottom - 2 }};
                    const dataTransfer = new DataTransfer();

                    source.dispatchEvent(dragEvent("dragstart", dataTransfer));
                    target.dispatchEvent(dragEvent("dragover", dataTransfer, point));
                    await waitFor(
                        () => root.querySelector(".o_atlas_drop_line"),
                        "no aparecio el indicador de insercion"
                    );
                    target.dispatchEvent(dragEvent("drop", dataTransfer, point));

                    await waitFor(
                        () => countFields() === before + 1,
                        "el campo arrastrado no se inserto"
                    );
                    const operationsTab = [...root.querySelectorAll(".o_atlas_tab")].find(
                        (element) => element.textContent.trim() === "Operaciones"
                    );
                    operationsTab.click();
                    await waitFor(
                        () => root.querySelector(".o_atlas_operation"),
                        "no se registro la operacion"
                    );

                    const undo = root.querySelector('.o_atlas_topbar [title="Deshacer"]');
                    undo.click();
                    await waitFor(
                        () => countFields() === before,
                        "deshacer no restauro la vista"
                    );

                    console.log("[ATLAS_UI] OK");
                }} catch (error) {{
                    console.error(error.message || String(error));
                }}
            }})();
        """
        self._browser_js(EDITOR_URL, code, "[ATLAS_UI] OK")

    def test_move_existing_field_with_drag(self):
        """Arrastrar un campo ya presente lo reordena sin duplicarlo."""
        code = f"""
            (async () => {{
                {JS_HELPERS}
                try {{
                    const root = await waitFor(() => {{
                        const alert = document.querySelector(".o_atlas_alert");
                        if (alert) {{
                            throw new Error(alert.textContent.trim());
                        }}
                        const studio = document.querySelector(".o_atlas_studio");
                        const fields = studio
                            ? studio.querySelectorAll(
                                  ".o_atlas_preview [data-atlas-field]"
                              )
                            : [];
                        return fields.length > 1 ? studio : null;
                    }}, "el editor no mostro suficientes campos");

                    const order = () =>
                        [...root.querySelectorAll(".o_atlas_preview [data-atlas-field]")]
                            .map((element) => element.dataset.atlasField)
                            .join(",");
                    const initial = order();
                    const total = root.querySelectorAll(
                        ".o_atlas_preview [data-atlas-field]"
                    ).length;

                    const [source, target] = root.querySelectorAll(
                        ".o_atlas_preview [data-atlas-field]"
                    );
                    const box = target.getBoundingClientRect();
                    const point = {{ clientX: box.left + 12, clientY: box.bottom - 2 }};
                    const dataTransfer = new DataTransfer();

                    source.dispatchEvent(dragEvent("dragstart", dataTransfer));
                    target.dispatchEvent(dragEvent("dragover", dataTransfer, point));
                    target.dispatchEvent(dragEvent("drop", dataTransfer, point));

                    await waitFor(() => order() !== initial, "el orden de los campos no cambio");
                    if (
                        root.querySelectorAll(".o_atlas_preview [data-atlas-field]").length
                        !== total
                    ) {{
                        fail("el arrastre duplico el campo en lugar de moverlo");
                    }}
                    const operationsTab = [...root.querySelectorAll(".o_atlas_tab")].find(
                        (element) => element.textContent.trim() === "Operaciones"
                    );
                    operationsTab.click();
                    const operations = await waitFor(
                        () => {{
                            const items = root.querySelectorAll(".o_atlas_operation");
                            return items.length >= 2 ? items : null;
                        }},
                        "el movimiento no genero dos operaciones"
                    );
                    if (operations.length !== 2) {{
                        fail("se esperaban exactamente dos operaciones para mover el campo");
                    }}

                    console.log("[ATLAS_UI] OK");
                }} catch (error) {{
                    console.error(error.message || String(error));
                }}
            }})();
        """
        self._browser_js(EDITOR_URL, code, "[ATLAS_UI] OK")

    def test_systray_opens_editor(self):
        code = f"""
            (async () => {{
                {JS_HELPERS}
                try {{
                    const button = await waitFor(
                        () => document.querySelector(".o_atlas_systray"),
                        "el boton del systray no esta visible para el disenador"
                    );
                    button.click();
                    await waitFor(() => {{
                        const alert = document.querySelector(".o_atlas_alert");
                        if (alert) {{
                            throw new Error(alert.textContent.trim());
                        }}
                        const root = document.querySelector(".o_atlas_studio");
                        if (!root) {{
                            return null;
                        }}
                        return root.querySelector(".o_atlas_preview_form") ? root : null;
                    }}, "el editor no se abrio desde el systray");
                    console.log("[ATLAS_SYSTRAY] OK");
                }} catch (error) {{
                    console.error(error.message || String(error));
                }}
            }})();
        """
        self._browser_js("/odoo", code, "[ATLAS_SYSTRAY] OK")

    def test_real_list_and_kanban_previews(self):
        """Las pestañas Lista y Kanban usan los renderers reales de Odoo."""
        code = f"""
            (async () => {{
                {JS_HELPERS}
                const viewTab = (label) =>
                    [...document.querySelectorAll(".o_atlas_view_tabs button")].find(
                        (element) => element.textContent.trim() === label
                    );
                try {{
                    await waitFor(() => {{
                        const alert = document.querySelector(".o_atlas_alert");
                        if (alert) {{
                            throw new Error(alert.textContent.trim());
                        }}
                        return document.querySelector(
                            ".o_atlas_real_form_host .o_form_renderer"
                        );
                    }}, "el editor no abrio el formulario inicial");

                    const listTab = await waitFor(
                        () => viewTab("Lista"),
                        "no esta disponible la pestaña Lista"
                    );
                    listTab.click();
                    const list = await waitFor(() => {{
                        const alert = document.querySelector(".o_atlas_alert");
                        if (alert) {{
                            throw new Error(alert.textContent.trim());
                        }}
                        const renderer = document.querySelector(
                            ".o_atlas_real_list_host .o_list_renderer"
                        );
                        return renderer &&
                            renderer.querySelector("tbody tr.o_data_row")
                            ? renderer
                            : null;
                    }}, "la lista real no se renderizo");
                    const header = list.querySelector("thead th[data-atlas-field]");
                    if (!header?.dataset.atlasPath) {{
                        fail("las columnas de la lista no estan marcadas");
                    }}
                    const headerPath = header.dataset.atlasPath;
                    header.click();
                    await waitFor(
                        () =>
                            document.querySelector(".o_atlas_selection_path")
                                ?.textContent === headerPath,
                        "la cabecera de la lista no selecciono su campo"
                    );

                    const kanbanTab = await waitFor(
                        () => viewTab("Kanban"),
                        "no esta disponible la pestaña Kanban"
                    );
                    kanbanTab.click();
                    const kanban = await waitFor(() => {{
                        const alert = document.querySelector(".o_atlas_alert");
                        if (alert) {{
                            throw new Error(alert.textContent.trim());
                        }}
                        const renderer = document.querySelector(
                            ".o_atlas_real_kanban_host .o_kanban_renderer"
                        );
                        return renderer &&
                            renderer.querySelector(
                                ".o_kanban_record [data-atlas-field]"
                            )
                            ? renderer
                            : null;
                    }}, "el kanban real no se renderizo");
                    const cardField = kanban.querySelector(
                        ".o_kanban_record [data-atlas-field]"
                    );
                    const fieldPath = cardField.dataset.atlasPath;
                    cardField.click();
                    await waitFor(
                        () =>
                            document.querySelector(".o_atlas_selection_path")
                                ?.textContent === fieldPath,
                        "el campo del kanban no selecciono su nodo"
                    );

                    console.log("[ATLAS_VIEWS] OK");
                }} catch (error) {{
                    console.error(error.message || String(error));
                }}
            }})();
        """
        self._browser_js(EDITOR_URL, code, "[ATLAS_VIEWS] OK")

    def test_reorder_list_column_with_drag(self):
        """Arrastrar una cabecera de la lista real reordena su columna."""
        code = f"""
            (async () => {{
                {JS_HELPERS}
                try {{
                    await waitFor(
                        () => document.querySelector(
                            ".o_atlas_real_form_host .o_form_renderer"
                        ),
                        "el editor no abrio el formulario inicial"
                    );
                    const listTab = await waitFor(
                        () =>
                            [...document.querySelectorAll(
                                ".o_atlas_view_tabs button"
                            )].find(
                                (element) =>
                                    element.textContent.trim() === "Lista"
                            ),
                        "no esta disponible la pestaña Lista"
                    );
                    listTab.click();
                    const list = await waitFor(() => {{
                        const alert = document.querySelector(".o_atlas_alert");
                        if (alert) {{
                            throw new Error(alert.textContent.trim());
                        }}
                        const renderer = document.querySelector(
                            ".o_atlas_real_list_host .o_list_renderer"
                        );
                        return renderer &&
                            renderer.querySelectorAll(
                                "thead th[data-name]"
                            ).length > 2
                            ? renderer
                            : null;
                    }}, "la lista real no mostro suficientes columnas");

                    const order = () =>
                        [...document.querySelectorAll(
                            ".o_list_renderer thead th[data-name]"
                        )]
                            .map((element) => element.dataset.name)
                            .join(",");
                    const initial = order();
                    const headers = [
                        ...document.querySelectorAll(
                            ".o_list_renderer thead th[data-name]"
                        )
                    ];
                    const source = headers[1];
                    const target = headers[headers.length - 1];
                    const handle = source.querySelector(
                        ":scope > .o_atlas_drag_handle"
                    );
                    if (!handle) {{
                        fail("la cabecera de la lista no tiene asa de arrastre");
                    }}
                    const box = target.getBoundingClientRect();
                    const point = {{
                        clientX: box.left + 12,
                        clientY: box.bottom - 2,
                    }};
                    const dataTransfer = new DataTransfer();

                    handle.dispatchEvent(dragEvent("dragstart", dataTransfer));
                    target.dispatchEvent(
                        dragEvent("dragover", dataTransfer, point)
                    );
                    await waitFor(
                        () => document.querySelector(".o_atlas_drop_line"),
                        "no aparecio el indicador de insercion"
                    );
                    target.dispatchEvent(
                        dragEvent("drop", dataTransfer, point)
                    );
                    await waitFor(
                        () => order() !== initial,
                        "el orden de las columnas no cambio"
                    );

                    const operationsTab = [
                        ...document.querySelectorAll(".o_atlas_tab")
                    ].find(
                        (element) => element.textContent.trim() === "Operaciones"
                    );
                    operationsTab.click();
                    await waitFor(
                        () =>
                            document.querySelectorAll(".o_atlas_operation")
                                .length >= 2,
                        "el movimiento no genero dos operaciones"
                    );

                    console.log("[ATLAS_LIST_DRAG] OK");
                }} catch (error) {{
                    console.error(error.message || String(error));
                }}
            }})();
        """
        self._browser_js(EDITOR_URL, code, "[ATLAS_LIST_DRAG] OK")

    def test_reorder_kanban_field_with_drag(self):
        """Arrastrar un campo del kanban real lo mueve dentro de la tarjeta."""
        code = f"""
            (async () => {{
                {JS_HELPERS}
                try {{
                    await waitFor(
                        () => document.querySelector(
                            ".o_atlas_real_form_host .o_form_renderer"
                        ),
                        "el editor no abrio el formulario inicial"
                    );
                    const kanbanTab = await waitFor(
                        () =>
                            [...document.querySelectorAll(
                                ".o_atlas_view_tabs button"
                            )].find(
                                (element) =>
                                    element.textContent.trim() === "Kanban"
                            ),
                        "no esta disponible la pestaña Kanban"
                    );
                    kanbanTab.click();
                    const kanban = await waitFor(() => {{
                        const alert = document.querySelector(".o_atlas_alert");
                        if (alert) {{
                            throw new Error(alert.textContent.trim());
                        }}
                        const renderer = document.querySelector(
                            ".o_atlas_real_kanban_host .o_kanban_renderer"
                        );
                        if (!renderer) {{
                            return null;
                        }}
                        // Los campos de la tarjeta dependen de los datos (p. ej.
                        // `email` solo se pinta si el contacto tiene correo).
                        // Buscamos una tarjeta con al menos dos campos
                        // arrastrables en lugar de asumir nombres concretos.
                        return [...renderer.querySelectorAll(
                            ".o_kanban_record"
                        )].some(
                            (record) =>
                                record.querySelectorAll(
                                    ":scope [data-atlas-field] > .o_atlas_drag_handle"
                                ).length >= 2
                        )
                            ? renderer
                            : null;
                    }}, "el kanban real no mostro campos arrastrables");
                    const card = [...kanban.querySelectorAll(
                        ".o_kanban_record"
                    )].find(
                        (record) =>
                            record.querySelectorAll(
                                ":scope [data-atlas-field] > .o_atlas_drag_handle"
                            ).length >= 2
                    );
                    const cardFields = [
                        ...card.querySelectorAll(
                            "[data-atlas-field] > .o_atlas_drag_handle"
                        ),
                    ].map((handle) => handle.parentElement);
                    const source = cardFields[0];
                    const target = cardFields[cardFields.length - 1];
                    const handle = source.querySelector(
                        ":scope > .o_atlas_drag_handle"
                    );
                    if (!handle) {{
                        fail("el campo del kanban no tiene asa de arrastre");
                    }}
                    const targetPath = target.dataset.atlasPath;
                    const box = target.getBoundingClientRect();
                    const point = {{
                        clientX: box.left + 12,
                        clientY: box.bottom - 2,
                    }};
                    const dataTransfer = new DataTransfer();

                    handle.dispatchEvent(dragEvent("dragstart", dataTransfer));
                    target.dispatchEvent(
                        dragEvent("dragover", dataTransfer, point)
                    );
                    await waitFor(
                        () => document.querySelector(".o_atlas_drop_line"),
                        "no aparecio el indicador de insercion"
                    );
                    // Odoo puede repintar las tarjetas mientras se arrastra.
                    await sleep(400);
                    const dropTarget = [
                        ...document.querySelectorAll("[data-atlas-path]")
                    ].find(
                        (element) =>
                            element.dataset.atlasPath === targetPath &&
                            element.isConnected
                    );
                    if (!dropTarget) {{
                        fail("el destino del kanban desaparecio durante el arrastre");
                    }}
                    dropTarget.dispatchEvent(
                        dragEvent("drop", dataTransfer, point)
                    );

                    const operationsTab = [
                        ...document.querySelectorAll(".o_atlas_tab")
                    ].find(
                        (element) => element.textContent.trim() === "Operaciones"
                    );
                    operationsTab.click();
                    await waitFor(
                        () =>
                            document.querySelectorAll(".o_atlas_operation")
                                .length >= 2,
                        "el movimiento del kanban no genero operaciones"
                    );
                    const operations = [
                        ...document.querySelectorAll(".o_atlas_operation")
                    ].map((element) => element.innerText);
                    if (
                        !operations.some((text) => text.includes("remove_node")) ||
                        !operations.some((text) => text.includes("add_node"))
                    ) {{
                        fail("el movimiento no se registro como eliminacion e insercion");
                    }}

                    console.log("[ATLAS_KANBAN_DRAG] OK");
                }} catch (error) {{
                    console.error(error.message || String(error));
                }}
            }})();
        """
        self._browser_js(EDITOR_URL, code, "[ATLAS_KANBAN_DRAG] OK")

    def test_add_header_button_from_readonly_bar(self):
        """El «+» crea un smart button y los existentes son de solo lectura."""
        code = f"""
            (async () => {{
                {JS_HELPERS}
                try {{
                    const root = await waitFor(() => {{
                        const alert = document.querySelector(".o_atlas_alert");
                        if (alert) {{
                            throw new Error(alert.textContent.trim());
                        }}
                        const studio = document.querySelector(".o_atlas_studio");
                        if (!studio) {{
                            return null;
                        }}
                        return studio.querySelector(
                            ".o_atlas_real_form_host .o_form_renderer"
                        ) && studio.querySelector(".o_atlas_header_bar")
                            ? studio
                            : null;
                    }}, "el editor no mostro la barra de botones de cabecera");

                    const add = root.querySelector(".o_atlas_header_add");
                    if (!add) {{
                        fail("la barra de cabecera no tiene el boton +");
                    }}
                    add.click();
                    const dialog = await waitFor(
                        () => document.querySelector(".o_atlas_header_button_dialog"),
                        "no se abrio el dialogo de boton nuevo"
                    );

                    const label = dialog.querySelector(
                        'input[placeholder="Ej. Operaciones"]'
                    );
                    label.value = "Operaciones";
                    label.dispatchEvent(new Event("input", {{ bubbles: true }}));

                    const selects = dialog.querySelectorAll("select");
                    if (selects.length < 2) {{
                        fail("el dialogo no muestra el selector de campo relacional");
                    }}
                    const fieldSelect = selects[selects.length - 1];
                    const option = [...fieldSelect.options].find(
                        (item) => item.value === "country_id"
                    );
                    if (!option) {{
                        fail("el modelo de prueba no ofrece un campo relacional");
                    }}
                    fieldSelect.value = "country_id";
                    fieldSelect.dispatchEvent(new Event("change", {{ bubbles: true }}));

                    const confirm = [...dialog.querySelectorAll(".modal-footer button")].find(
                        (element) => element.textContent.includes("Añadir botón")
                    );
                    if (!confirm) {{
                        fail("falta el boton de confirmacion del dialogo");
                    }}
                    // Owl repinta el atributo `disabled` en el siguiente ciclo.
                    await waitFor(
                        () => !confirm.disabled,
                        "el dialogo no habilito el boton de confirmar"
                    );
                    confirm.click();

                    const created = await waitFor(
                        () => {{
                            const buttons = [
                                ...root.querySelectorAll(
                                    ".o_atlas_header_bar_buttons .o_atlas_header_button"
                                )
                            ];
                            return buttons.find((element) =>
                                element.textContent.includes("Operaciones")
                            );
                        }},
                        "el boton nuevo no aparecio en la barra de cabecera"
                    );
                    // Se inserta el primero para que Odoo no lo esconda en
                    // el desplegable «Más» de la cabecera real.
                    const barButtons = [
                        ...root.querySelectorAll(
                            ".o_atlas_header_bar_buttons .o_atlas_header_button"
                        )
                    ];
                    if (barButtons[0] !== created) {{
                        fail("el boton nuevo no quedo el primero de la cabecera");
                    }}
                    created.click();
                    await waitFor(
                        () => root.querySelector(".o_atlas_header_button_card"),
                        "el panel no muestra la ficha de solo lectura del boton"
                    );
                    if (
                        [...root.querySelectorAll(
                            ".o_atlas_header_button_card_actions button"
                        )].some((element) =>
                            element.textContent.includes("Mostrar entre los primeros")
                        )
                    ) {{
                        fail("un boton que ya es el primero no debe ofrecer moverlo");
                    }}
                    const props = root.querySelector(".o_atlas_props");
                    if (props.querySelector(".o_atlas_form")) {{
                        fail("un boton existente no debe mostrar el formulario editable");
                    }}

                    const operationsTab = [...root.querySelectorAll(".o_atlas_tab")].find(
                        (element) => element.textContent.trim() === "Operaciones"
                    );
                    operationsTab.click();
                    await waitFor(
                        () => root.querySelector(".o_atlas_operation"),
                        "la creacion del boton no genero una operacion"
                    );

                    // Un botón creado desde Studio se puede eliminar.
                    const propertiesTab = [...root.querySelectorAll(".o_atlas_tab")].find(
                        (element) => element.textContent.trim() === "Propiedades"
                    );
                    propertiesTab.click();
                    const remove = await waitFor(
                        () => [...root.querySelectorAll(
                            ".o_atlas_header_button_card_actions button"
                        )].find((element) =>
                            element.textContent.includes("Eliminar botón")
                        ),
                        "el boton creado no ofrece la accion de eliminar"
                    );
                    remove.click();
                    await waitFor(
                        () => !root.querySelector(".o_atlas_header_bar_buttons")
                            ?.textContent.includes("Operaciones") &&
                            !root.querySelector(".o_atlas_header_button_card"),
                        "el boton creado no se elimino de la barra"
                    );
                    operationsTab.click();
                    await waitFor(
                        () => !root.querySelector(".o_atlas_operation"),
                        "la operacion del boton eliminado sigue presente"
                    );

                    console.log("[ATLAS_HEADER] OK");
                }} catch (error) {{
                    console.error(error.message || String(error));
                }}
            }})();
        """
        self._browser_js(EDITOR_URL, code, "[ATLAS_HEADER] OK")

    def test_new_record_does_not_pass_sentinel_res_id(self):
        """Abrir Studio desde /new no envía el centinela "new" al renderer."""
        code = f"""
            (async () => {{
                {JS_HELPERS}
                try {{
                    const button = await waitFor(
                        () => document.querySelector(".o_atlas_systray"),
                        "el boton del systray no esta visible para el disenador"
                    );
                    button.click();
                    const root = await waitFor(() => {{
                        const alert = document.querySelector(".o_atlas_alert");
                        if (alert) {{
                            throw new Error(alert.textContent.trim());
                        }}
                        const studio = document.querySelector(".o_atlas_studio");
                        return studio &&
                            studio.querySelector(
                                ".o_atlas_real_form_host .o_form_renderer"
                            )
                            ? studio
                            : null;
                    }}, "el editor no abrio la vista previa de un registro nuevo");
                    if (!root.querySelector(".o_atlas_preview_form")) {{
                        fail("el formulario nuevo no se renderizo");
                    }}
                    console.log("[ATLAS_NEW] OK");
                }} catch (error) {{
                    console.error(error.message || String(error));
                }}
            }})();
        """
        self._browser_js("/odoo/res.partner/new", code, "[ATLAS_NEW] OK")
