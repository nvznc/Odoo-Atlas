/**
 * Utilidades puras del editor de vistas.
 *
 * Este módulo concentra el trabajo con el arch XML (rutas XPath estables,
 * modelo de previsualización, serialización de nodos) y las reglas de
 * resolución de destinos de arrastre. No importa OWL ni servicios de Odoo,
 * de modo que puede probarse con Node.js fuera del navegador.
 */

/** Etiquetas que pueden recibir nodos hijos mediante arrastre. */
export const CONTAINER_TAGS = Object.freeze([
    "form",
    "sheet",
    "group",
    "page",
    "div",
    "header",
    "footer",
    "list",
    "kanban",
]);

/** Etiquetas que nunca deben recibir hijos (se inserta antes o después). */
export const LEAF_TAGS = Object.freeze([
    "newline",
    "separator",
    "label",
    "button",
    "a",
    "span",
    "strong",
    "b",
    "i",
    "img",
    "br",
    "th",
    "td",
]);

export const CONTAINER_TAG_SET = new Set(CONTAINER_TAGS);
export const LEAF_TAG_SET = new Set(LEAF_TAGS);

const KIND_BY_TAG = {
    form: "form",
    sheet: "sheet",
    group: "group",
    field: "field",
    notebook: "notebook",
    page: "page",
    separator: "separator",
    newline: "newline",
    label: "label",
    header: "header",
    footer: "footer",
    list: "list",
    kanban: "kanban",
    button: "button",
    div: "block",
    span: "block",
    p: "block",
    h1: "block",
    h2: "block",
    h3: "block",
    h4: "block",
    h5: "block",
    h6: "block",
    t: "template",
};

/** Tipos de campo que se muestran con una casilla en la vista previa. */
const BOOLEAN_TYPES = new Set(["boolean"]);

/** Tipos numéricos con dos decimales en la vista previa. */
const DECIMAL_TYPES = new Set(["float", "monetary"]);

export function kindForTag(tag) {
    return KIND_BY_TAG[String(tag || "").toLowerCase()] || "generic";
}

/**
 * Normaliza el id de un registro para el renderer real.
 *
 * Odoo usa ``"new"`` como centinela en las URLs de registros nuevos. El
 * FormRenderer solo acepta un entero positivo o ``false``; si recibe el
 * centinela intenta leer un id inválido y lanza ``Invalid ids list: new``.
 * @param {*} value
 * @returns {number|false}
 */
export function normalizeResId(value) {
    if (typeof value !== "number" && typeof value !== "string") {
        return false;
    }
    const id = Number(value);
    return Number.isInteger(id) && id > 0 ? id : false;
}

/** Prefijo de las clases que conectan un nodo del arch con su DOM real. */
export const MARKER_PREFIX = "o_atlas_node_";

/** Etiquetas que no necesitan marcador (se localizan por su selector propio). */
const UNMARKED_TAGS = new Set(["form", "sheet", "header", "footer", "notebook", "chatter"]);

/**
 * Clona un arch y añade una clase única a cada nodo representable.
 *
 * Odoo conserva `class` en campos, grupos, divs y botones al compilar la
 * vista, de modo que después podemos volver del DOM al XPath del editor. Los
 * nodos singletons (form, sheet, header, notebook) se resuelven por selector.
 * @param {Document} doc
 * @returns {{doc: Document, markerByPath: Map<string, string>, pathByMarker: Map<string, string>}}
 */
export function markArch(doc) {
    const marked = doc.cloneNode(true);
    const markerByPath = new Map();
    const pathByMarker = new Map();
    let sequence = 0;
    for (const element of Array.from(marked.querySelectorAll("*"))) {
        const tag = element.tagName.toLowerCase();
        if (UNMARKED_TAGS.has(tag) || tag === "attribute") {
            continue;
        }
        const path = absolutePath(element);
        const marker = `${MARKER_PREFIX}${++sequence}`;
        const current = element.getAttribute("class");
        element.setAttribute("class", current ? `${current} ${marker}` : marker);
        markerByPath.set(path, marker);
        pathByMarker.set(marker, path);
    }
    return { doc: marked, markerByPath, pathByMarker };
}

/**
 * Elimina todas las etiquetas con el nombre indicado (por ejemplo, chatter).
 * @param {Document} doc
 * @param {string} tag
 */
export function removeTag(doc, tag) {
    for (const element of Array.from(doc.querySelectorAll(tag))) {
        element.remove();
    }
}

/**
 * Interpreta un arch y devuelve su documento XML.
 * @param {string} arch
 * @returns {Document}
 */
export function parseArch(arch) {
    const doc = new DOMParser().parseFromString(arch || "", "application/xml");
    const error = doc.querySelector("parsererror");
    if (error) {
        throw new Error(error.textContent || "XML inválido");
    }
    return doc;
}

/**
 * Serializa un documento XML de vuelta a texto.
 * @param {Document|Element} node
 * @returns {string}
 */
export function serializeArch(node) {
    return new XMLSerializer().serializeToString(node);
}

/**
 * Índice del elemento entre sus hermanos con la misma etiqueta (base 1).
 * @param {Element} element
 * @returns {number}
 */
export function elementIndex(element) {
    let index = 1;
    let sibling = element.previousElementSibling;
    while (sibling) {
        if (sibling.tagName === element.tagName) {
            index++;
        }
        sibling = sibling.previousElementSibling;
    }
    return index;
}

/**
 * Ruta XPath absoluta y estable de un elemento dentro de su documento.
 * @param {Element} element
 * @returns {string}
 */
export function absolutePath(element) {
    if (!element || element.nodeType !== Node.ELEMENT_NODE) {
        return "";
    }
    const parts = [];
    let current = element;
    while (current && current.nodeType === Node.ELEMENT_NODE) {
        parts.unshift(`${current.tagName}[${elementIndex(current)}]`);
        current = current.parentElement;
    }
    return `/${parts.join("/")}`;
}

/**
 * Localiza un elemento a partir de su ruta absoluta.
 *
 * Resuelve la ruta recorriendo el árbol en lugar de evaluar XPath: el formato
 * `etiqueta[índice]` es el mismo que usa Odoo en las extensiones de vistas,
 * pero así no depende de `document.evaluate` (no disponible en todos los
 * entornos de prueba).
 * @param {Document|Element} root
 * @param {string} path
 * @returns {Element|null}
 */
export function findElement(root, path) {
    if (!path) {
        return null;
    }
    const doc = root.nodeType === Node.DOCUMENT_NODE ? root : root.ownerDocument;
    const segments = splitPath(path);
    if (!segments.length || !doc || !doc.documentElement) {
        return null;
    }
    let current = doc.documentElement;
    if (segmentTag(segments[0]) !== current.tagName) {
        return null;
    }
    for (const segment of segments.slice(1)) {
        const tag = segmentTag(segment);
        const index = segmentIndex(segment);
        let count = 0;
        let next = null;
        for (const child of Array.from(current.children)) {
            if (child.tagName === tag) {
                count++;
                if (count === index) {
                    next = child;
                    break;
                }
            }
        }
        if (!next) {
            return null;
        }
        current = next;
    }
    return current;
}

/**
 * Divide una ruta en segmentos `etiqueta[índice]`.
 * @param {string} path
 * @returns {string[]}
 */
export function splitPath(path) {
    return String(path || "")
        .split("/")
        .filter(Boolean);
}

function segmentTag(segment) {
    return String(segment || "").replace(/\[\d+\]$/, "");
}

function segmentIndex(segment) {
    const match = String(segment || "").match(/\[(\d+)\]$/);
    return match ? Number(match[1]) : 0;
}

/**
 * Indica si `path` es igual o descendiente de `ancestor`.
 * @param {string} path
 * @param {string} ancestor
 * @returns {boolean}
 */
export function isSameOrDescendant(path, ancestor) {
    const segments = splitPath(path);
    const parent = splitPath(ancestor);
    if (parent.length > segments.length) {
        return false;
    }
    return parent.every((segment, position) => segments[position] === segment);
}

/**
 * Recalcula una ruta después de eliminar un nodo.
 *
 * Las rutas se construyen con el índice del elemento entre sus hermanos de la
 * misma etiqueta, por lo que solo cambian cuando el nodo eliminado es un
 * hermano anterior con la misma etiqueta. Devuelve `null` si el objetivo
 * desaparece junto con el nodo eliminado.
 * @param {string} targetPath
 * @param {string} removedPath
 * @returns {string|null}
 */
export function pathAfterRemoval(targetPath, removedPath) {
    const target = splitPath(targetPath);
    const removed = splitPath(removedPath);
    if (!target.length || !removed.length) {
        return targetPath;
    }
    if (isSameOrDescendant(targetPath, removedPath)) {
        return null;
    }
    if (removed.length > target.length) {
        return targetPath;
    }
    const level = removed.length - 1;
    const removedTag = segmentTag(removed[level]);
    const removedIndex = segmentIndex(removed[level]);
    const targetSegment = target[level];
    if (!targetSegment) {
        return targetPath;
    }
    if (segmentTag(targetSegment) !== removedTag) {
        return targetPath;
    }
    const targetIndex = segmentIndex(targetSegment);
    if (targetIndex <= removedIndex) {
        return targetPath;
    }
    const updated = target.slice();
    updated[level] = `${removedTag}[${targetIndex - 1}]`;
    return `/${updated.join("/")}`;
}

/**
 * Indica si un nodo puede recibir hijos por arrastre.
 * @param {object} node
 * @returns {boolean}
 */
export function canContainChildren(node) {
    if (!node || node.kind === "notebook" || node.kind === "field") {
        return false;
    }
    return CONTAINER_TAG_SET.has(node.tag);
}

/**
 * Indica si un nodo puede arrastrarse dentro de la previsualización.
 * @param {object} node
 * @returns {boolean}
 */
export function canBeDragged(node) {
    return Boolean(node && node.kind === "field" && !node.children.length);
}

/**
 * Ajusta una posición de inserción a la naturaleza del nodo destino.
 * @param {object|null} node
 * @param {string} position
 * @returns {{path: string, position: string}|null}
 */
export function normalizeInsertion(node, position) {
    if (!node) {
        return null;
    }
    const root = node.depth === 0;
    if (root) {
        return { path: node.path, position: "inside" };
    }
    if (position === "inside" && canContainChildren(node)) {
        return { path: node.path, position: "inside" };
    }
    if (position === "inside") {
        return { path: node.path, position: "after" };
    }
    return { path: node.path, position: position === "before" ? "before" : "after" };
}

/**
 * Resuelve el destino de un arrastre a partir del nodo bajo el puntero.
 *
 * Los contenedores aceptan el nodo dentro de ellos; el resto de nodos acepta
 * una inserción antes o después según la posición del puntero sobre su caja.
 * @param {object|null} node Nodo del modelo bajo el puntero.
 * @param {{left: number, top: number, width: number, height: number}|null} rect
 * @param {{x: number, y: number}} pointer
 * @param {"x"|"y"} axis
 * @returns {{path: string, position: string}|null}
 */
export function resolveDropTarget(node, rect, pointer, axis = "y") {
    if (!node) {
        return null;
    }
    if (canContainChildren(node)) {
        return { path: node.path, position: "inside" };
    }
    if (node.kind === "notebook" || node.kind === "template") {
        return null;
    }
    if (!rect) {
        return { path: node.path, position: "after" };
    }
    const size = axis === "x" ? rect.width : rect.height;
    const origin = axis === "x" ? rect.left : rect.top;
    const offset = axis === "x" ? pointer.x : pointer.y;
    const ratio = size > 0 ? (offset - origin) / size : 0.5;
    return { path: node.path, position: ratio > 0.5 ? "after" : "before" };
}

/**
 * Escapa un valor para usarlo dentro de un atributo XML.
 * @param {*} value
 * @returns {string}
 */
export function escapeAttribute(value) {
    return String(value ?? "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
}

/**
 * Aplica una operación del editor sobre un documento XML.
 * @param {Document} doc
 * @param {{op_type: string, target_xpath: string, position?: string, node_xml?: string, attributes?: object}} operation
 */
export function applyOperation(doc, operation) {
    const target = findElement(doc, operation.target_xpath);
    if (!target) {
        throw new Error(`No se encontró el nodo para ${operation.target_xpath}`);
    }
    if (operation.op_type === "remove_node") {
        target.parentNode.removeChild(target);
        return;
    }
    if (operation.op_type === "set_attribute") {
        for (const [name, value] of Object.entries(operation.attributes || {})) {
            target.setAttribute(name, value);
        }
        return;
    }
    if (operation.op_type === "add_node") {
        const wrapper = parseArch(`<data>${operation.node_xml}</data>`);
        const nodes = Array.from(wrapper.documentElement.children);
        if (!nodes.length) {
            throw new Error("La operación no contiene nodos.");
        }
        if (operation.position === "inside") {
            for (const node of nodes) {
                target.appendChild(node);
            }
            return;
        }
        if (operation.position === "before") {
            for (const node of nodes) {
                target.parentNode.insertBefore(node, target);
            }
            return;
        }
        if (operation.position === "after") {
            const reference = target.nextSibling;
            for (const node of nodes) {
                target.parentNode.insertBefore(node, reference);
            }
            return;
        }
        if (operation.position === "replace") {
            for (const node of nodes) {
                target.parentNode.insertBefore(node, target);
            }
            target.parentNode.removeChild(target);
            return;
        }
        throw new Error(`Posición no soportada: ${operation.position}`);
    }
    throw new Error(`Operación no soportada: ${operation.op_type}`);
}

/**
 * Construye la operación que inserta un campo en la vista.
 * @param {object|null} node Nodo destino.
 * @param {string} fieldName
 * @param {string} position
 * @returns {{operations: object[], selection: {path: string, position: string}}|null}
 */
export function planInsertion(node, fieldName, position = "after") {
    const insertion = normalizeInsertion(node, position);
    if (!insertion || !fieldName) {
        return null;
    }
    return {
        operations: [
            {
                op_type: "add_node",
                target_xpath: insertion.path,
                position: insertion.position,
                node_xml: `<field name="${escapeAttribute(fieldName)}"/>`,
            },
        ],
        selection: insertion,
    };
}

/**
 * Construye las operaciones que mueven un campo dentro de la vista.
 *
 * El movimiento se expresa como una eliminación seguida de una inserción: la
 * ruta de destino se recalcula sobre el árbol sin el nodo de origen para que
 * ambos pasos sigan siendo válidos al reaplicarse sobre el arch base.
 * @param {Record<string, object>} nodeIndex
 * @param {Document} doc
 * @param {string} sourcePath
 * @param {object|null} targetNode
 * @param {string} position
 * @returns {{operations: object[], selection: {path: string, position: string}}|null}
 */
export function planMove(nodeIndex, doc, sourcePath, targetNode, position = "after") {
    const source = nodeIndex[sourcePath];
    if (!canBeDragged(source) || !targetNode) {
        return null;
    }
    if (isSameOrDescendant(targetNode.path, sourcePath)) {
        return null;
    }
    const insertion = normalizeInsertion(targetNode, position);
    const adjusted = insertion && pathAfterRemoval(insertion.path, sourcePath);
    if (!insertion || !adjusted) {
        return null;
    }
    const element = findElement(doc, sourcePath);
    if (!element) {
        return null;
    }
    return {
        operations: [
            { op_type: "remove_node", target_xpath: sourcePath, position: "replace" },
            {
                op_type: "add_node",
                target_xpath: adjusted,
                position: insertion.position,
                node_xml: fieldNodeXml(element),
            },
        ],
        selection: { path: adjusted, position: insertion.position },
    };
}

/**
 * Serializa un `<field>` para usarlo como `node_xml` de una operación.
 * Los hijos (subvistas en línea) se descartan: el servidor solo admite campos
 * del modelo principal dentro del XML de una operación.
 * @param {Element} element
 * @returns {string}
 */
export function fieldNodeXml(element) {
    const parts = ['<field'];
    for (const attribute of Array.from(element.attributes)) {
        parts.push(` ${attribute.name}="${escapeAttribute(attribute.value)}"`);
    }
    parts.push("/>");
    return parts.join("");
}

/**
 * Construye el nodo del modelo para un elemento del arch.
 * @param {Element} element
 * @param {object} context
 * @returns {object}
 */
function buildNode(element, context) {
    const path = absolutePath(element);
    const attrs = {};
    for (const attribute of Array.from(element.attributes)) {
        attrs[attribute.name] = attribute.value;
    }
    const tag = element.tagName.toLowerCase();
    const kind = kindForTag(tag);
    const node = {
        path,
        tag,
        kind,
        attrs,
        depth: context.depth,
        parentPath: context.parentPath,
        children: [],
        string: attrs.string || "",
        field: null,
        value: undefined,
    };
    if (kind === "field") {
        const meta = context.fields.get(attrs.name) || {
            name: attrs.name || "",
            string: attrs.name || "",
            ttype: "char",
        };
        node.field = meta;
        node.string = attrs.string || meta.string || attrs.name || "";
        node.value = context.record ? context.record[attrs.name] : undefined;
    } else if (kind === "page" || kind === "notebook" || kind === "separator" || kind === "label") {
        node.string = attrs.string || attrs.name || "";
    }
    context.depth += 1;
    for (const child of Array.from(element.children)) {
        node.children.push(
            buildNode(child, {
                ...context,
                depth: context.depth,
                parentPath: path,
            })
        );
    }
    context.index[path] = node;
    return node;
}

/**
 * Construye el modelo de previsualización de un arch.
 * @param {Document} doc
 * @param {{fields?: object[], record?: object, viewType?: string}} options
 * @returns {{root: object, index: Record<string, object>, viewType: string, kind: string}}
 */
export function buildNodeModel(doc, options = {}) {
    const fields = new Map((options.fields || []).map((field) => [field.name, field]));
    const context = {
        fields,
        record: options.record || {},
        index: {},
        depth: 0,
        parentPath: "",
    };
    const root = buildNode(doc.documentElement, context);
    const viewType = options.viewType || "form";
    const viewKinds = new Set(["form", "list", "kanban"]);
    const kind = viewKinds.has(root.tag)
        ? root.tag
        : viewKinds.has(viewType)
          ? viewType
          : "other";
    return { root, index: context.index, viewType, kind };
}

/**
 * Recorre el modelo en profundidad.
 * @param {object|null} node
 * @param {(node: object) => void} callback
 */
export function walkModel(node, callback) {
    if (!node) {
        return;
    }
    callback(node);
    for (const child of node.children) {
        walkModel(child, callback);
    }
}

/**
 * Busca un nodo del modelo por su ruta.
 * @param {object|null} node
 * @param {string} path
 * @returns {object|null}
 */
export function findModelNode(node, path) {
    if (!node) {
        return null;
    }
    if (node.path === path) {
        return node;
    }
    for (const child of node.children) {
        const found = findModelNode(child, path);
        if (found) {
            return found;
        }
    }
    return null;
}

/**
 * Nombres de campo usados dentro de un arch.
 * @param {object|null} root
 * @returns {Set<string>}
 */
export function collectFieldNames(root) {
    const names = new Set();
    walkModel(root, (node) => {
        if (node.kind === "field" && node.attrs.name) {
            names.add(node.attrs.name);
        }
    });
    return names;
}

function truncate(text, size = 90) {
    const value = String(text ?? "").replace(/\s+/g, " ").trim();
    return value.length > size ? `${value.slice(0, size - 1)}…` : value;
}

function stripHtml(value) {
    return String(value ?? "")
        .replace(/<br\s*\/?>/gi, " ")
        .replace(/<\/(p|div|li|h[1-6])>/gi, " ")
        .replace(/<[^>]+>/g, "")
        .replace(/&nbsp;/g, " ")
        .replace(/&amp;/g, "&")
        .replace(/&lt;/g, "<")
        .replace(/&gt;/g, ">")
        .replace(/&quot;/g, '"')
        .replace(/\s+/g, " ")
        .trim();
}

function formatNumber(value) {
    const number = Number(value);
    if (!Number.isFinite(number)) {
        return String(value ?? "");
    }
    return number.toLocaleString(undefined, {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
    });
}

/**
 * Normaliza el valor de un campo para mostrarlo en la vista previa.
 * @param {object} field
 * @param {*} value
 * @returns {{text: string, empty: boolean, checkbox?: boolean, checked?: boolean}}
 */
export function formatValue(field, value) {
    const ttype = field?.ttype || "char";
    if (value === null || value === undefined || value === "" || value === false) {
        if (BOOLEAN_TYPES.has(ttype)) {
            return { text: "", empty: false, checkbox: true, checked: false };
        }
        return { text: "", empty: true };
    }
    if (BOOLEAN_TYPES.has(ttype)) {
        return { text: "", empty: false, checkbox: true, checked: Boolean(value) };
    }
    if (Array.isArray(value)) {
        if (value.length === 2 && typeof value[0] === "number" && typeof value[1] === "string") {
            return { text: truncate(value[1]), empty: false };
        }
        if (value.length && Array.isArray(value[0])) {
            return { text: truncate(value.map((item) => item[1]).join(", ")), empty: false };
        }
        return { text: truncate(value.join(", ")), empty: false };
    }
    if (ttype === "html") {
        return { text: truncate(stripHtml(value)), empty: !stripHtml(value) };
    }
    if (typeof value === "object") {
        return { text: "", empty: true };
    }
    if (DECIMAL_TYPES.has(ttype)) {
        return { text: formatNumber(value), empty: false };
    }
    if (ttype === "selection" && Array.isArray(field?.selection)) {
        const hit = field.selection.find((option) =>
            Array.isArray(option) ? option[0] === value : option.value === value
        );
        const label = hit ? (Array.isArray(hit) ? hit[1] : hit.label) : value;
        return { text: truncate(label), empty: false };
    }
    return { text: truncate(value), empty: false };
}
