/**
 * Arrastre por puntero para Atlas Studio.
 *
 * Sustituye el drag nativo de HTML5 por una sesión basada en Pointer Events:
 * umbral de activación, fantasma con seguimiento suavizado, autoscroll en los
 * bordes, resaltado del contenedor de destino, cancelación con Escape y
 * supresión del clic posterior al soltar. Los eventos nativos siguen
 * escuchándose en los componentes para compatibilidad con pruebas y teclado.
 */

import { resolveDropTarget } from "./studio_arch";

const START_THRESHOLD = 5;
const EDGE_SIZE = 68;
const MAX_SCROLL_SPEED = 22;
const FOLLOW_RATIO = 0.34;
const GHOST_OFFSET_X = 18;
const GHOST_OFFSET_Y = 14;

/**
 * Caja de la línea indicadora a partir de la caja del nodo destino.
 * @param {string} position
 * @param {{left: number, top: number, width: number, height: number}} rect
 * @param {"x"|"y"} axis
 * @returns {{left: number, top: number, width: number, height: number}}
 */
export function computeDropLine(position, rect, axis) {
    const thickness = 3;
    if (axis === "x") {
        const left = position === "after" ? rect.left + rect.width - 1 : rect.left;
        return { left, top: rect.top, width: thickness, height: Math.max(rect.height, 26) };
    }
    if (position === "inside") {
        return {
            left: rect.left + 6,
            top: rect.top + rect.height - thickness,
            width: Math.max(rect.width - 12, 26),
            height: thickness,
        };
    }
    const top = position === "before" ? rect.top : rect.top + rect.height - thickness;
    return { left: rect.left, top, width: Math.max(rect.width, 26), height: thickness };
}

function clamp(value, min, max) {
    return Math.min(Math.max(value, min), max);
}

function nodeElementFromPoint(clientX, clientY) {
    const hit = document.elementFromPoint(clientX, clientY);
    if (!(hit instanceof Element)) {
        return null;
    }
    const marked = hit.closest("[data-atlas-node]");
    if (marked) {
        return marked;
    }
    const cell = hit.closest(".o_cell, .o_data_cell");
    const field = cell?.querySelector("[data-atlas-node]");
    return field || null;
}

/**
 * Elemento marcado más cercano al puntero. Evita que el destino parpadee
 * cuando el cursor cae en el espacio entre dos campos.
 * @param {Element} viewport
 * @param {number} clientX
 * @param {number} clientY
 * @param {number} maxDistance
 * @returns {Element|null}
 */
function nearestNodeElement(viewport, clientX, clientY, maxDistance = 96) {
    let best = null;
    let bestDistance = maxDistance;
    for (const element of viewport.querySelectorAll("[data-atlas-node]")) {
        const rect = element.getBoundingClientRect();
        if (!rect.width && !rect.height) {
            continue;
        }
        const dx = Math.max(rect.left - clientX, 0, clientX - rect.right);
        const dy = Math.max(rect.top - clientY, 0, clientY - rect.bottom);
        const distance = Math.hypot(dx, dy);
        if (distance < bestDistance) {
            best = element;
            bestDistance = distance;
        }
    }
    return best;
}

/**
 * Destino de inserción para un punto de la pantalla.
 * @param {object} studio
 * @param {Element|null} viewport
 * @param {number} clientX
 * @param {number} clientY
 * @param {Element|null} [hintElement] Elemento del evento, si se conoce.
 * @returns {object|null} Destino con `line` y, de forma transitoria, `element`.
 */
export function computeDropTargetAt(studio, viewport, clientX, clientY, hintElement = null) {
    const state = studio.state;
    const root = state.preview?.root;
    if (!viewport || !root || state.canvasMode !== "preview") {
        return null;
    }
    const hit = document.elementFromPoint(clientX, clientY);
    let element = null;
    // Los eventos nativos de respaldo traen el nodo bajo el cursor con el
    // propio evento; usarlo evita depender de `elementFromPoint` con
    // coordenadas sintéticas, elementos superpuestos o destinos desplazados
    // fuera del área visible (columnas de una lista con scroll horizontal).
    if (hintElement instanceof Element && viewport.contains(hintElement)) {
        element = hintElement.closest("[data-atlas-node]");
    }
    if (!element) {
        if (hit instanceof Element && !viewport.contains(hit)) {
            return null;
        }
        element = nodeElementFromPoint(clientX, clientY);
    }
    if (!element) {
        element = nearestNodeElement(viewport, clientX, clientY);
    }
    const path = element?.dataset.atlasNode || root.path;
    const node = state.nodeIndex[path] || root;
    const axis = state.previewKind === "list" ? "x" : "y";
    const box = (element || viewport).getBoundingClientRect();
    const drop = resolveDropTarget(node, box, { x: clientX, y: clientY }, axis);
    // En kanban los campos viven dentro de la plantilla de tarjeta; soltar
    // sobre la raíz solo añadiría un campo declarativo invisible.
    if (
        state.previewKind === "kanban" &&
        drop?.position === "inside" &&
        node.depth === 0
    ) {
        return null;
    }
    if (!drop || !studio.canDropOn(drop)) {
        return null;
    }
    const frame = viewport.getBoundingClientRect();
    const rect = {
        left: box.left - frame.left + viewport.scrollLeft,
        top: box.top - frame.top + viewport.scrollTop,
        width: box.width,
        height: box.height,
    };
    return {
        ...drop,
        line: computeDropLine(drop.position, rect, axis),
        element,
    };
}

function findScrollParent(element, viewport) {
    let current = element instanceof Element ? element : null;
    while (current && current !== viewport) {
        const style = window.getComputedStyle(current);
        const overflow = `${style.overflowY} ${style.overflowX}`;
        if (/(auto|scroll)/.test(overflow)) {
            const canScrollY = current.scrollHeight > current.clientHeight + 1;
            const canScrollX = current.scrollWidth > current.clientWidth + 1;
            if (canScrollY || canScrollX) {
                return current;
            }
        }
        current = current.parentElement;
    }
    return viewport;
}

function scrollSpeed(distance) {
    return 2 + (clamp(distance, 0, EDGE_SIZE) / EDGE_SIZE) * (MAX_SCROLL_SPEED - 2);
}

/**
 * Desplaza suavemente el contenedor cuando el puntero se acerca a un borde.
 * @param {Element} scroller
 * @param {number} clientX
 * @param {number} clientY
 */
function autoScroll(scroller, clientX, clientY) {
    if (!scroller) {
        return;
    }
    const rect = scroller.getBoundingClientRect();
    if (clientX < rect.left || clientX > rect.right || clientY < rect.top || clientY > rect.bottom) {
        return;
    }
    if (clientY < rect.top + EDGE_SIZE && scroller.scrollTop > 0) {
        scroller.scrollTop -= scrollSpeed(rect.top + EDGE_SIZE - clientY);
    } else if (
        clientY > rect.bottom - EDGE_SIZE &&
        scroller.scrollTop + scroller.clientHeight < scroller.scrollHeight
    ) {
        scroller.scrollTop += scrollSpeed(clientY - (rect.bottom - EDGE_SIZE));
    }
    if (clientX < rect.left + EDGE_SIZE && scroller.scrollLeft > 0) {
        scroller.scrollLeft -= scrollSpeed(rect.left + EDGE_SIZE - clientX);
    } else if (
        clientX > rect.right - EDGE_SIZE &&
        scroller.scrollLeft + scroller.clientWidth < scroller.scrollWidth
    ) {
        scroller.scrollLeft += scrollSpeed(clientX - (rect.right - EDGE_SIZE));
    }
}

function createGhost(data) {
    const ghost = document.createElement("div");
    ghost.className = "o_atlas_drag_ghost";
    if (data.tone === "new") {
        ghost.classList.add("o_atlas_drag_ghost_new");
    }

    const icon = document.createElement("span");
    icon.className = "o_atlas_drag_ghost_icon";
    const glyph = document.createElement("i");
    glyph.className = `fa ${data.icon || "fa-cube"}`;
    icon.appendChild(glyph);

    const body = document.createElement("span");
    body.className = "o_atlas_drag_ghost_body";
    const label = document.createElement("span");
    label.className = "o_atlas_drag_ghost_label";
    label.textContent = data.label || "Campo";
    const meta = document.createElement("span");
    meta.className = "o_atlas_drag_ghost_meta";
    meta.textContent = data.meta || "";
    body.append(label, meta);

    ghost.append(icon, body);

    if (data.tone === "new") {
        const badge = document.createElement("span");
        badge.className = "o_atlas_drag_ghost_badge";
        badge.textContent = "Nuevo";
        ghost.appendChild(badge);
    }

    const hint = document.createElement("span");
    hint.className = "o_atlas_drag_ghost_hint";
    hint.textContent = "Suelta para insertar";
    ghost.appendChild(hint);

    document.body.appendChild(ghost);
    return ghost;
}

/**
 * Sesión de arrastre activa. Solo puede existir una a la vez.
 */
class PointerDragSession {
    constructor({ event, studio, payload, sourceElement, ghost }) {
        this.studio = studio;
        this.payload = payload;
        this.sourceElement = sourceElement || null;
        this.ghostData = ghost || {};
        this.viewport = studio.canvasViewport || document.querySelector(".o_atlas_viewport");
        this.startX = event.clientX;
        this.startY = event.clientY;
        this.pointerX = event.clientX;
        this.pointerY = event.clientY;
        this.ghostX = event.clientX + GHOST_OFFSET_X;
        this.ghostY = event.clientY + GHOST_OFFSET_Y;
        this.lastX = event.clientX;
        this.active = false;
        this.destroyed = false;
        this.target = null;
        this.targetSignature = "";
        this.hoverElement = null;
        this.ghostElement = null;
        this.raf = null;
        this.pointerId = event.pointerId;

        this._onMove = this.handleMove.bind(this);
        this._onUp = this.handleUp.bind(this);
        this._onCancel = this.handleCancel.bind(this);
        this._onKey = this.handleKey.bind(this);
        this._tick = this.tick.bind(this);

        document.addEventListener("pointermove", this._onMove, { passive: false });
        document.addEventListener("pointerup", this._onUp);
        document.addEventListener("pointercancel", this._onCancel);
        window.addEventListener("keydown", this._onKey, true);
    }

    handleMove(event) {
        if (this.destroyed) {
            return;
        }
        if (event.pointerId !== undefined && this.pointerId !== undefined && event.pointerId !== this.pointerId) {
            return;
        }
        this.lastX = this.pointerX;
        this.pointerX = event.clientX;
        this.pointerY = event.clientY;
        if (!this.active) {
            const distance = Math.hypot(this.pointerX - this.startX, this.pointerY - this.startY);
            if (distance < START_THRESHOLD) {
                return;
            }
            this.activate();
        }
        event.preventDefault();
    }

    activate() {
        this.active = true;
        if (this.payload.kind === "newField") {
            this.studio.startDragPayload({
                kind: "newField",
                template: this.payload.template,
                field: {
                    name: "",
                    string: this.ghostData.label || "Nuevo campo",
                    ttype: this.payload.template?.ttype || "char",
                },
            });
        } else if (this.payload.kind === "palette") {
            this.studio.startDragPayload({
                kind: "palette",
                field: this.payload.field,
            });
        } else {
            this.studio.startDragPayload({
                kind: "node",
                path: this.payload.path,
                field: this.payload.field,
            });
        }
        document.body.classList.add("o_atlas_pointer_drag");
        window.getSelection()?.removeAllRanges?.();
        if (this.sourceElement instanceof Element) {
            this.sourceElement.classList.add("o_atlas_drag_source");
        }
        this.ghostElement = createGhost(this.ghostData);
        this.ghostElement.style.transform = `translate3d(${this.ghostX}px, ${this.ghostY}px, 0)`;
        this.ghostWidth = this.ghostElement.offsetWidth || 220;
        requestAnimationFrame(() => this.ghostElement?.classList.add("o_atlas_drag_ghost_ready"));
        this.raf = requestAnimationFrame(this._tick);
    }

    tick() {
        if (this.destroyed) {
            return;
        }
        const targetX = this.pointerX + GHOST_OFFSET_X;
        const targetY = this.pointerY + GHOST_OFFSET_Y;
        this.ghostX += (targetX - this.ghostX) * FOLLOW_RATIO;
        this.ghostY += (targetY - this.ghostY) * FOLLOW_RATIO;
        const velocity = clamp((this.pointerX - this.lastX) * 0.35, -4.5, 4.5);
        if (this.ghostElement) {
            const width = this.ghostWidth || 220;
            const x = this.ghostX + width > window.innerWidth - 12 ? this.ghostX - width - 30 : this.ghostX;
            this.ghostElement.style.transform = `translate3d(${x}px, ${this.ghostY}px, 0) rotate(${velocity}deg)`;
        }

        const under = document.elementFromPoint(this.pointerX, this.pointerY);
        const viewport = this.studio.canvasViewport || this.viewport;
        const scroller = findScrollParent(under, viewport);
        autoScroll(viewport, this.pointerX, this.pointerY);
        if (scroller && scroller !== viewport) {
            autoScroll(scroller, this.pointerX, this.pointerY);
        }

        const target = computeDropTargetAt(this.studio, viewport, this.pointerX, this.pointerY);
        this.applyTarget(target);
        this.raf = requestAnimationFrame(this._tick);
    }

    applyTarget(target) {
        const line = target?.line;
        const signature = target
            ? `${target.path}|${target.position}|${line.left}|${line.top}|${line.width}|${line.height}`
            : "";
        if (signature !== this.targetSignature) {
            this.targetSignature = signature;
            this.target = target;
            const clean = target ? { ...target } : null;
            if (clean) {
                delete clean.element;
            }
            this.studio.setDropTarget(clean);
        }
        const hover = target?.element || null;
        if (hover !== this.hoverElement) {
            this.hoverElement?.classList.remove("o_atlas_drop_hover");
            hover?.classList.add("o_atlas_drop_hover");
            this.hoverElement = hover;
        }
        this.ghostElement?.classList.toggle("o_atlas_drag_ghost_invalid", !target);
    }

    handleUp() {
        this.finish(true);
    }

    handleCancel() {
        this.finish(false);
    }

    handleKey(event) {
        if (event.key === "Escape" && this.active) {
            event.preventDefault();
            event.stopPropagation();
            this.finish(false);
        }
    }

    finish(commit) {
        if (this.destroyed) {
            return;
        }
        const wasActive = this.active;
        this.destroyed = true;
        if (this.raf) {
            cancelAnimationFrame(this.raf);
            this.raf = null;
        }
        document.removeEventListener("pointermove", this._onMove);
        document.removeEventListener("pointerup", this._onUp);
        document.removeEventListener("pointercancel", this._onCancel);
        window.removeEventListener("keydown", this._onKey, true);
        document.body.classList.remove("o_atlas_pointer_drag");
        if (this.sourceElement instanceof Element) {
            this.sourceElement.classList.remove("o_atlas_drag_source");
        }
        this.hoverElement?.classList.remove("o_atlas_drop_hover");
        this.hoverElement = null;

        if (!wasActive) {
            this.destroyGhost(false);
            return;
        }

        const viewport = this.studio.canvasViewport || this.viewport;
        const target = commit
            ? computeDropTargetAt(this.studio, viewport, this.pointerX, this.pointerY)
            : null;
        if (commit && target) {
            const clean = { ...target };
            delete clean.element;
            this.studio.dropOn(clean);
            this.destroyGhost(true);
        } else {
            this.studio.endDrag();
            this.destroyGhost(false);
        }
        // Un arrastre real nunca debe disparar además el clic del origen
        // (insertaría el campo dos veces o abriría el diálogo por segunda vez).
        this.studio.markDragEnded?.();
    }

    destroyGhost(committed) {
        const ghost = this.ghostElement;
        this.ghostElement = null;
        if (!ghost) {
            return;
        }
        ghost.classList.remove("o_atlas_drag_ghost_ready");
        ghost.classList.add(
            committed ? "o_atlas_drag_ghost_dropped" : "o_atlas_drag_ghost_cancelled"
        );
        setTimeout(() => ghost.remove(), 220);
    }
}

/**
 * Inicia una sesión de arrastre por puntero.
 * @param {object} options
 * @param {PointerEvent} options.event
 * @param {object} options.studio
 * @param {{kind: string}} options.payload
 * @param {Element|null} [options.sourceElement]
 * @param {{label?: string, meta?: string, icon?: string, tone?: string}} [options.ghost]
 * @returns {PointerDragSession|null}
 */
export function beginPointerDrag({ event, studio, payload, sourceElement, ghost }) {
    if (!event || (event.pointerType === "mouse" && event.button !== 0)) {
        return null;
    }
    if (!payload || !studio?.state?.preview) {
        return null;
    }
    return new PointerDragSession({ event, studio, payload, sourceElement, ghost });
}
