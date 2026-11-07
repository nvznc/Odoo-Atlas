/**
 * Catálogo y utilidades de los botones de cabecera (smart buttons).
 *
 * Los botones viven dentro de `div[name='button_box']` y se muestran en el
 * lienzo mediante una barra propia de Studio. Estas funciones son puras para
 * poder reutilizarlas desde el diálogo, el servicio y los componentes OWL.
 */

/** Iconos de FontAwesome 4 disponibles en Odoo. */
export const BUTTON_ICONS = Object.freeze([
    { icon: "fa-rocket", label: "Cohete" },
    { icon: "fa-cube", label: "Cubo" },
    { icon: "fa-cubes", label: "Módulos" },
    { icon: "fa-file-text-o", label: "Documento" },
    { icon: "fa-files-o", label: "Documentos" },
    { icon: "fa-folder-open-o", label: "Carpeta" },
    { icon: "fa-clipboard", label: "Portapapeles" },
    { icon: "fa-book", label: "Libro" },
    { icon: "fa-newspaper-o", label: "Noticias" },
    { icon: "fa-shopping-cart", label: "Carrito" },
    { icon: "fa-shopping-bag", label: "Bolsa" },
    { icon: "fa-truck", label: "Camión" },
    { icon: "fa-industry", label: "Industria" },
    { icon: "fa-building-o", label: "Edificio" },
    { icon: "fa-home", label: "Casa" },
    { icon: "fa-briefcase", label: "Maletín" },
    { icon: "fa-money", label: "Dinero" },
    { icon: "fa-eur", label: "Euro" },
    { icon: "fa-usd", label: "Dólar" },
    { icon: "fa-credit-card", label: "Tarjeta" },
    { icon: "fa-calculator", label: "Calculadora" },
    { icon: "fa-percent", label: "Porcentaje" },
    { icon: "fa-bar-chart", label: "Gráfico de barras" },
    { icon: "fa-line-chart", label: "Gráfico de líneas" },
    { icon: "fa-pie-chart", label: "Gráfico circular" },
    { icon: "fa-tasks", label: "Tareas" },
    { icon: "fa-check-square-o", label: "Completado" },
    { icon: "fa-list-ul", label: "Lista" },
    { icon: "fa-table", label: "Tabla" },
    { icon: "fa-tags", label: "Etiquetas" },
    { icon: "fa-tag", label: "Etiqueta" },
    { icon: "fa-link", label: "Enlace" },
    { icon: "fa-paperclip", label: "Adjunto" },
    { icon: "fa-calendar", label: "Calendario" },
    { icon: "fa-clock-o", label: "Reloj" },
    { icon: "fa-users", label: "Usuarios" },
    { icon: "fa-user", label: "Usuario" },
    { icon: "fa-user-circle-o", label: "Avatar" },
    { icon: "fa-envelope-o", label: "Correo" },
    { icon: "fa-phone", label: "Teléfono" },
    { icon: "fa-comments-o", label: "Comentarios" },
    { icon: "fa-bell-o", label: "Campana" },
    { icon: "fa-globe", label: "Globo" },
    { icon: "fa-map-marker", label: "Ubicación" },
    { icon: "fa-flag", label: "Bandera" },
    { icon: "fa-star", label: "Estrella" },
    { icon: "fa-heart", label: "Corazón" },
    { icon: "fa-thumbs-up", label: "Me gusta" },
    { icon: "fa-lightbulb-o", label: "Idea" },
    { icon: "fa-flask", label: "Laboratorio" },
    { icon: "fa-medkit", label: "Botiquín" },
    { icon: "fa-hospital-o", label: "Hospital" },
    { icon: "fa-graduation-cap", label: "Educación" },
    { icon: "fa-wrench", label: "Herramienta" },
    { icon: "fa-cogs", label: "Engranajes" },
    { icon: "fa-cog", label: "Ajuste" },
    { icon: "fa-exchange", label: "Intercambio" },
    { icon: "fa-refresh", label: "Actualizar" },
    { icon: "fa-search", label: "Buscar" },
    { icon: "fa-print", label: "Imprimir" },
    { icon: "fa-download", label: "Descargar" },
    { icon: "fa-upload", label: "Subir" },
    { icon: "fa-cloud", label: "Nube" },
    { icon: "fa-database", label: "Base de datos" },
    { icon: "fa-server", label: "Servidor" },
    { icon: "fa-magic", label: "Magia" },
    { icon: "fa-bolt", label: "Rayo" },
    { icon: "fa-fire", label: "Fuego" },
    { icon: "fa-camera", label: "Cámara" },
    { icon: "fa-picture-o", label: "Imagen" },
    { icon: "fa-barcode", label: "Código de barras" },
    { icon: "fa-qrcode", label: "Código QR" },
    { icon: "fa-ticket", label: "Entrada" },
    { icon: "fa-gift", label: "Regalo" },
    { icon: "fa-eye", label: "Ojo" },
    { icon: "fa-lock", label: "Candado" },
    { icon: "fa-key", label: "Llave" },
]);

/** Aspectos visuales del botón y la clase Bootstrap que los representa. */
export const BUTTON_ASPECTS = Object.freeze([
    { value: "default", label: "Clásico", className: "" },
    { value: "primary", label: "Destacado", className: "btn-primary" },
    { value: "success", label: "Positivo", className: "btn-success" },
    { value: "warning", label: "Atención", className: "btn-warning" },
    { value: "link", label: "Discreto", className: "btn-link" },
]);

const RELATIONAL_TYPES = new Set(["many2one", "one2many", "many2many"]);

/** Etiqueta legible del tipo relacional. */
export function relationalTypeLabel(ttype) {
    return (
        {
            many2one: "Many2one · un registro",
            one2many: "One2many · varios registros",
            many2many: "Many2many · varios registros",
        }[ttype] || ttype
    );
}

/** Indica si un campo puede alimentar un botón de cabecera. */
export function isRelationalField(field) {
    return Boolean(field && RELATIONAL_TYPES.has(field.ttype) && field.store !== false);
}

/**
 * Normaliza el icono de un botón para que siempre sea una clase `fa-*`.
 * @param {string} raw
 * @returns {string}
 */
export function normalizeIcon(raw) {
    const value = String(raw || "").trim();
    if (!value) {
        return "";
    }
    if (/^fa-[a-z0-9-]+$/i.test(value)) {
        return value;
    }
    const match = value.match(/\bfa-[a-z0-9-]+\b/i);
    return match ? match[0].toLowerCase() : "";
}

/** Extrae el icono declarado en el XML de un botón existente. */
export function iconFromElement(element) {
    if (!element) {
        return "";
    }
    const direct = normalizeIcon(element.getAttribute("icon"));
    if (direct) {
        return direct;
    }
    for (const node of [element, ...element.querySelectorAll("i")]) {
        for (const token of String(node.getAttribute("class") || "").split(/\s+/)) {
            const icon = normalizeIcon(token);
            if (icon) {
                return icon;
            }
        }
    }
    return "";
}

/** Aspecto declarado en un botón existente. */
export function aspectFromElement(element) {
    const classes = String(element?.getAttribute("class") || "").split(/\s+/);
    for (const aspect of BUTTON_ASPECTS) {
        if (aspect.className && classes.includes(aspect.className)) {
            return aspect.value;
        }
    }
    return "default";
}

/** Clase Bootstrap del aspecto solicitado. */
export function aspectClass(value) {
    return BUTTON_ASPECTS.find((aspect) => aspect.value === value)?.className || "";
}

/** Etiqueta legible del aspecto. */
export function aspectLabel(value) {
    return BUTTON_ASPECTS.find((aspect) => aspect.value === value)?.label || "Clásico";
}

function escapeAttribute(value) {
    return String(value ?? "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&apos;");
}

/**
 * XML de un smart button que abre los registros relacionados.
 * @param {{label: string, icon: string, fieldName: string, aspect?: string, marker?: string}} payload
 * @returns {string}
 */
export function smartButtonNodeXml({ label, icon, fieldName, aspect = "default", marker = "" }) {
    const classes = ["oe_stat_button"];
    const extra = aspectClass(aspect);
    if (extra) {
        classes.push(extra);
    }
    // Marcador que permite reconocer y eliminar los botones creados desde
    // Studio sin tocar los botones originales de la vista.
    classes.push("o_atlas_studio_button");
    if (marker) {
        classes.push(`o_atlas_studio_button_${marker.replace(/[^a-z0-9_-]/gi, "")}`);
    }
    const iconClass = normalizeIcon(icon) || "fa-cube";
    return (
        `<button class="${escapeAttribute(classes.join(" "))}" type="object" ` +
        `name="atlas_open_related_record" icon="${escapeAttribute(iconClass)}" ` +
        `args="['${escapeAttribute(fieldName)}']">` +
        `<field name="${escapeAttribute(fieldName)}" widget="statinfo" ` +
        `string="${escapeAttribute(label)}"/>` +
        `</button>`
    );
}

/**
 * Identificador único y corto para marcar un botón creado por Studio.
 * @returns {string}
 */
export function newButtonMarker() {
    return `b${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
}

/**
 * Extrae el marcador de un botón creado por Studio (o "" si no lo es).
 * @param {Element} element
 * @returns {{created: boolean, marker: string}}
 */
export function studioMarkerFromElement(element) {
    const classes = String(element?.getAttribute("class") || "").split(/\s+/);
    const markerClass = classes.find((token) =>
        token.startsWith("o_atlas_studio_button_")
    );
    return {
        created: classes.includes("o_atlas_studio_button"),
        marker: markerClass ? markerClass.slice("o_atlas_studio_button_".length) : "",
    };
}

/**
 * Texto del valor que muestra un botón de cabecera.
 * @param {string} ttype Tipo del campo relacionado.
 * @param {*} value Valor devuelto por `read` (ids, [id, nombre], número...).
 * @returns {string}
 */
export function formatStatValue(ttype, value) {
    if (ttype === "one2many" || ttype === "many2many") {
        const count = Array.isArray(value) ? value.length : Number(value || 0);
        return String(Number.isFinite(count) ? count : 0);
    }
    if (ttype === "many2one") {
        if (Array.isArray(value)) {
            return value[1] ? String(value[1]) : "";
        }
        if (value && typeof value === "object") {
            return value.display_name || "";
        }
        return value ? String(value) : "";
    }
    if (value === false || value === null || value === undefined || value === "") {
        return "";
    }
    if (ttype === "monetary" || ttype === "float") {
        const number = Number(value);
        if (Number.isFinite(number)) {
            return number.toLocaleString("es-ES", {
                minimumFractionDigits: 0,
                maximumFractionDigits: 2,
            });
        }
    }
    if (typeof value === "boolean") {
        return value ? "Sí" : "No";
    }
    return String(value);
}
