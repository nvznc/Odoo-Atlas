import { expect, test } from "@odoo/hoot";
import { PosStore } from "@point_of_sale/app/services/pos_store";
import {
    getProductSearchTokens,
    matchProductsBySearchTokens,
} from "@product_catalog_ux/app/utils/product_search";
import "@product_catalog_ux/app/services/pos_store_search";

function makeProduct(name, { default_code = "", barcode = "" } = {}) {
    const raw = [name, default_code, barcode].filter(Boolean).join(" ").toLowerCase();
    return {
        name,
        searchString: raw,
        normalizedName: name.toLowerCase(),
    };
}

const SHELL_HX7 = makeProduct("ACEITE SHELL HX7 10W40 SINTETICO 1L", { default_code: "HX710" });
const SHELL_20W50 = makeProduct("ACEITE SHELL 20W50 MINERAL 1L");
const DAUER = makeProduct("ACEITE DAUER DEXRON III LT");
const FILTRO_SHELL = makeProduct("FILTRO ACEITE SHELL");
const SHELL_CODIGO = makeProduct("ACEITE GENÉRICO", { default_code: "SHELL-REF" });
const PRODUCTS = [DAUER, SHELL_20W50, FILTRO_SHELL, SHELL_HX7, SHELL_CODIGO];

test("getProductSearchTokens normaliza mayusculas, acentos y espacios", () => {
    expect(getProductSearchTokens("  Aceite  SINTÉTICO  ")).toEqual(["aceite", "sintetico"]);
    expect(getProductSearchTokens("")).toEqual([]);
    expect(getProductSearchTokens("   ")).toEqual([]);
    expect(getProductSearchTokens(null)).toEqual([]);
});

test("busqueda por palabras en cualquier orden encuentra el producto", () => {
    for (const query of ["shell 10w40", "aceite 10w40", "10w40 shell", "SHELL HX7"]) {
        const results = matchProductsBySearchTokens(query, PRODUCTS);
        expect(results.map((p) => p.name)).toEqual(["ACEITE SHELL HX7 10W40 SINTETICO 1L"]);
    }
});

test("busqueda por palabras no contiguas y con acentos", () => {
    for (const query of ["aceite sintetico", "SINTÉTICO aceite", "sintetico 1l"]) {
        const results = matchProductsBySearchTokens(query, PRODUCTS);
        expect(results.map((p) => p.name)).toEqual(["ACEITE SHELL HX7 10W40 SINTETICO 1L"]);
    }
});

test("exige que todas las palabras esten presentes", () => {
    expect(matchProductsBySearchTokens("shell 10w40 mineral", PRODUCTS)).toEqual([]);
    expect(matchProductsBySearchTokens("dauer shell", PRODUCTS)).toEqual([]);
});

test("consulta vacia devuelve los productos en el orden original", () => {
    const results = matchProductsBySearchTokens("   ", PRODUCTS);
    expect(results.map((p) => p.name)).toEqual(PRODUCTS.map((p) => p.name));
});

test("varias coincidencias: primero la frase completa y luego por nombre", () => {
    const results = matchProductsBySearchTokens("aceite shell", PRODUCTS);
    expect(results.map((p) => p.name)).toEqual([
        "ACEITE SHELL 20W50 MINERAL 1L",
        "ACEITE SHELL HX7 10W40 SINTETICO 1L",
        "FILTRO ACEITE SHELL",
        "ACEITE GENÉRICO",
    ]);
});

test("una sola palabra conserva la prioridad del POS (nombre antes que codigo)", () => {
    const results = matchProductsBySearchTokens("shell", PRODUCTS);
    expect(results.map((p) => p.name)).toEqual([
        "ACEITE SHELL 20W50 MINERAL 1L",
        "ACEITE SHELL HX7 10W40 SINTETICO 1L",
        "FILTRO ACEITE SHELL",
        "ACEITE GENÉRICO",
    ]);
});

test("la busqueda del POS usa la coincidencia por palabras en cualquier orden", () => {
    const results = PosStore.prototype.getProductsBySearchWord("10w40 shell", PRODUCTS);
    expect(results.map((p) => p.name)).toEqual(["ACEITE SHELL HX7 10W40 SINTETICO 1L"]);
});
