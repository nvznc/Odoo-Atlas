import { expect, test } from "@odoo/hoot";
import { click, queryAll, waitFor, waitForNone } from "@odoo/hoot-dom";
import { contains } from "@web/../tests/web_test_helpers";
import {
    dialogActions,
    setupAndMountPosApp,
    setupPosEnv,
} from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { PriceQueryPopup } from "@product_catalog_ux/app/components/popups/price_query_popup/price_query_popup";
import {
    getPriceQueryDetails,
    searchPriceQueryProducts,
} from "@product_catalog_ux/app/utils/price_query";
import "@product_catalog_ux/app/services/pos_store_search";

definePosModels();

test("getPriceQueryDetails calcula precio sin impuesto y con impuesto", async () => {
    const store = await setupPosEnv();
    store.addNewOrder();

    // TEST: 100 + 15% => 100.00 sin IVA / 115.00 con IVA
    const testProduct = store.models["product.template"].get(5);
    const testDetails = getPriceQueryDetails(testProduct);
    expect(testDetails.priceWithoutTax).toBe(100);
    expect(testDetails.priceWithTax).toBe(115);
    expect(testDetails.taxes.length).toBe(1);

    // TEST 2: 100 + 25% => 100.00 sin IVA / 125.00 con IVA
    const test2Product = store.models["product.template"].get(6);
    const test2Details = getPriceQueryDetails(test2Product);
    expect(test2Details.priceWithoutTax).toBe(100);
    expect(test2Details.priceWithTax).toBe(125);

    // Con lista de precios fija de 3.00 (mock) se respeta la lista del pedido
    const pricelistDetails = getPriceQueryDetails(test2Product, {
        pricelist: store.models["product.pricelist"].get(1),
    });
    expect(pricelistDetails.priceWithoutTax).toBe(3);
    expect(pricelistDetails.priceWithTax).toBe(3.75);

    // Tax Included Product: 300 con 15% incluido => 260.87 sin IVA / 300.00 con IVA
    const taxIncludedProduct = store.models["product.template"].get(24);
    const taxIncludedDetails = getPriceQueryDetails(taxIncludedProduct);
    expect(taxIncludedDetails.priceWithTax).toBe(300);
    expect(Math.round(taxIncludedDetails.priceWithoutTax * 100) / 100).toBe(260.87);
});

test("searchPriceQueryProducts busca por palabras en cualquier orden y filtra productos no disponibles", async () => {
    const store = await setupPosEnv();
    store.addNewOrder();

    expect(searchPriceQueryProducts(store, "   ")).toEqual({
        products: [],
        total: 0,
        truncated: false,
    });

    const reversed = searchPriceQueryProducts(store, "chair wood");
    expect(reversed.products.map((p) => p.name)).toEqual([
        "Wood chair",
        "Free Product - Wood chair",
    ]);

    const flexible = searchPriceQueryProducts(store, "included tax");
    expect(flexible.products.map((p) => p.name)).toEqual(["Tax Included Product"]);
    expect(flexible.truncated).toBe(false);

    // Producto especial del POS (id 25) y producto no disponible en POS (Leather Belt)
    expect(searchPriceQueryProducts(store, "special product").products).toEqual([]);
    expect(searchPriceQueryProducts(store, "leather belt").products).toEqual([]);

    const allChairs = searchPriceQueryProducts(store, "chair");
    expect(allChairs.total).toBeGreaterThan(1);
    expect(allChairs.truncated).toBe(false);
    const limited = searchPriceQueryProducts(store, "chair", 1);
    expect(limited.products.length).toBe(1);
    expect(limited.total).toBe(allChairs.total);
    expect(limited.truncated).toBe(true);
});

test("el popup de Consulta de precio busca, muestra precios y avisa cuando no hay resultados", async () => {
    const store = await setupPosEnv();
    const order = store.addNewOrder();
    // Sin lista de precios en el pedido se muestra el precio de lista del producto
    order.pricelist_id = false;

    await dialogActions(
        () => store.dialog.add(PriceQueryPopup, {}),
        [
            async () => {
                await waitFor(".o_price_query_popup");
                expect(".o_price_query_empty").toHaveText("Escriba para buscar un producto");
            },
            async () => {
                await contains(".o_price_query_search").edit("included tax");
                await waitFor(".o_price_query_result");
                expect(".o_price_query_result").toHaveCount(1);
                expect(".o_price_query_name").toHaveText("Tax Included Product");
                expect(".o_price_query_price_excl").toHaveText("$ 260.87");
                expect(".o_price_query_price_incl").toHaveText("$ 300.00");
            },
            async () => {
                await contains(".o_price_query_search").edit("chair wood");
                await waitFor(".o_price_query_result");
                expect(".o_price_query_result").toHaveCount(2);
                expect(queryAll(".o_price_query_name").map((el) => el.textContent.trim())).toEqual([
                    "Wood chair",
                    "Free Product - Wood chair",
                ]);
            },
            async () => {
                await contains(".o_price_query_search").edit("special product");
                await waitFor(".o_price_query_no_results");
                expect(".o_price_query_no_results").toHaveText("No se encontraron productos");
            },
        ]
    );
});

test("Consulta de precio: Agregar anade el producto al pedido actual y cierra el popup", async () => {
    const store = await setupPosEnv();
    const order = store.addNewOrder();
    order.pricelist_id = false;

    await dialogActions(
        () => store.dialog.add(PriceQueryPopup, {}),
        [
            async () => {
                await contains(".o_price_query_search").edit("included tax");
                await waitFor(".o_price_query_result");
                expect(".o_price_query_result").toHaveCount(1);
            },
            async () => {
                await click(".o_price_query_add");
                await waitForNone(".o_price_query_popup");
            },
        ]
    );

    expect(order.lines.length).toBe(1);
    expect(order.lines[0].product_id.id).toBe(24);
    expect(order.lines[0].qty).toBe(1);
});

test("el navbar del POS muestra el boton Consulta de precio y abre el popup", async () => {
    const store = await setupAndMountPosApp();

    expect(".o_price_query_btn").toHaveCount(1);
    expect(".o_price_query_btn").toHaveText("Consulta de precio");
    expect(".o_price_query_btn i.fa-tag").toHaveCount(1);

    await contains(".o_price_query_btn").click();
    await waitFor(".o_price_query_popup");
    expect(".modal-title").toHaveText("Consulta de precio");
    expect(".o_price_query_empty").toHaveText("Escriba para buscar un producto");

    await contains(".o_price_query_search").edit("included tax");
    await waitFor(".o_price_query_result");
    expect(".o_price_query_result").toHaveCount(1);
    expect(".o_price_query_name").toHaveText("Tax Included Product");

    await click(".o_price_query_add");
    await waitForNone(".o_price_query_popup");
    expect(store.getOrder().lines.length).toBe(1);
    expect(store.getOrder().lines[0].product_id.id).toBe(24);
});
