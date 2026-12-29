import { normalize } from "@web/core/l10n/utils";

/**
 * Divide una consulta de busqueda en palabras normalizadas (minusculas, sin
 * acentos y sin espacios sobrantes). El orden de las palabras no importa.
 *
 * @param {string} searchWord
 * @returns {string[]}
 */
export function getProductSearchTokens(searchWord) {
    return (normalize(searchWord || "") || "").split(/\s+/).filter(Boolean);
}

/**
 * Filtra y ordena productos exigiendo que TODAS las palabras de la consulta
 * esten presentes en `product.searchString`, sin importar el orden.
 *
 * Se conserva la prioridad original del POS cuando la consulta tiene una sola
 * palabra: primero los productos cuyo nombre contiene la palabra (empezando
 * por la aparicion mas temprana) y luego por nombre.
 *
 * Para varias palabras el orden es:
 * 1. Productos cuyo nombre contiene la frase completa en el orden escrito.
 * 2. Productos cuyo nombre contiene mas palabras de la consulta.
 * 3. Productos cuya primera palabra aparece antes en el nombre.
 * 4. Nombre normalizado y luego el orden original de la lista.
 *
 * @param {string} searchWord
 * @param {Iterable<object>} products
 * @returns {object[]}
 */
export function matchProductsBySearchTokens(searchWord, products) {
    const tokens = getProductSearchTokens(searchWord);
    if (!tokens.length) {
        return Array.from(products);
    }
    const phrase = tokens.join(" ");
    const matches = [];
    for (const product of products) {
        const searchStr = product.searchString || "";
        if (!tokens.every((token) => searchStr.includes(token))) {
            continue;
        }
        const normName = product.normalizedName || "";
        const phraseIndex = normName.indexOf(phrase);
        let nameTokenCount = 0;
        let firstTokenIndex = Number.MAX_SAFE_INTEGER;
        for (const token of tokens) {
            const index = normName.indexOf(token);
            if (index !== -1) {
                nameTokenCount += 1;
                firstTokenIndex = Math.min(firstTokenIndex, index);
            }
        }
        matches.push({
            product,
            phraseIndex,
            nameTokenCount,
            firstTokenIndex,
            name: normName,
        });
    }
    matches.sort((a, b) => {
        const aHasPhrase = a.phraseIndex !== -1;
        const bHasPhrase = b.phraseIndex !== -1;
        if (aHasPhrase !== bHasPhrase) {
            return aHasPhrase ? -1 : 1;
        }
        if (aHasPhrase && a.phraseIndex !== b.phraseIndex) {
            return a.phraseIndex - b.phraseIndex;
        }
        if (a.nameTokenCount !== b.nameTokenCount) {
            return b.nameTokenCount - a.nameTokenCount;
        }
        if (a.firstTokenIndex !== b.firstTokenIndex) {
            return a.firstTokenIndex - b.firstTokenIndex;
        }
        if (a.name === b.name) {
            return 0;
        }
        return a.name > b.name ? 1 : -1;
    });
    return matches.map((match) => match.product);
}
