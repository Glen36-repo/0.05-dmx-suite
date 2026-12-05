// v10: the exclusion zone editor, shared by the Heads pads (v7 head zones, % of a head's pan / tilt range) and the
// room zones (v9, metres on the stage drawing in Calibrate heads > Room zones).
//
// Tools: Select (default), Add rectangle, Add circle. Only an Add tool draws; in Select a press on empty space
// just deselects, so a missed handle never makes a zone. Handles: a rectangle has 4 corners + 4 edges; a circle
// is moved by its middle and sized by one radius handle. Handles are at least 24 px on screen whatever the
// zone's size, and the cursor / highlight shows what a drag will do. Arrow keys move the selected zone,
// Shift + arrows resize it, Delete removes it (with Undo).
//
// Every change saves itself (rate-limited: a drag saves when it ends) and goes on a client-side Undo / Redo
// stack; the app keeps a backup of every save as for any other edit. Gig lock: read-only.
//
// Inside the editor a zone is {name, shape: rect | circle, x0, x1, y0, y1 (its bounds), black, scope, z0, z1}:
// x / y are pan / tilt % (y up) for heads, across / upstage metres for room zones (z0 / z1: height). A circle
// fills its bounds (an ellipse on a head's pad; a room circle is an upright cylinder, so always round).
import { holdToast, toast } from "./api.js";
import { el, svg } from "./dom.js";
import { t } from "./i18n.js";

const HANDLE = 26; // px on screen (>= 24 whatever the zone's size)
const HIT = 16; // px: a press this close to a handle grabs it
const HANDLES = { nw: [0, 1], n: [null, 1], ne: [1, 1], e: [1, null], se: [1, 0], s: [null, 0], sw: [0, 0], w: [0, null] };
const clone = (v) => JSON.parse(JSON.stringify(v));
const r2 = (v, k) => Math.round(v * k) / k;

// ---------------------------------------------------------------- file format <-> editor

export function fromFile(kind, z) {
  const base = { name: z.name, black: !!z.black, scope: z.scope || "head" };
  if (kind === "room") {
    base.z0 = z.z[0];
    base.z1 = z.z[1];
    if (z.shape === "circle") {
      const [cx, cy] = z.centre, r = z.radius;
      return { ...base, shape: "circle", x0: cx - r, x1: cx + r, y0: cy - r, y1: cy + r };
    }
    return { ...base, shape: "rect", x0: z.x[0], x1: z.x[1], y0: z.y[0], y1: z.y[1] };
  }
  if (z.shape === "rect") return { ...base, shape: "rect", x0: z.pan[0], x1: z.pan[1], y0: z.tilt[0], y1: z.tilt[1] };
  const [cx, cy] = z.centre, [rx, ry] = z.radius;
  return { ...base, shape: "circle", x0: cx - rx, x1: cx + rx, y0: cy - ry, y1: cy + ry };
}

export function toFile(kind, z) {
  const out = { name: z.name };
  if (kind === "room") {
    const k = 100;
    if (z.shape === "circle") {
      Object.assign(out, { shape: "circle", centre: [r2((z.x0 + z.x1) / 2, k), r2((z.y0 + z.y1) / 2, k)],
        radius: Math.max(0.05, r2((z.x1 - z.x0) / 2, k)) });
    } else Object.assign(out, { x: [r2(z.x0, k), r2(z.x1, k)], y: [r2(z.y0, k), r2(z.y1, k)] });
    out.z = [r2(z.z0, k), r2(z.z1, k)];
    if (z.black) out.black = true;
    return out;
  }
  const k = 100, c = (v) => Math.min(100, Math.max(0, r2(v, k)));
  if (z.shape === "rect") Object.assign(out, { shape: "rect", pan: [c(z.x0), c(z.x1)], tilt: [c(z.y0), c(z.y1)] });
  else {
    Object.assign(out, { shape: "ellipse", centre: [c((z.x0 + z.x1) / 2), c((z.y0 + z.y1) / 2)],
      radius: [Math.max(0.5, c((z.x1 - z.x0) / 2)), Math.max(0.5, c((z.y1 - z.y0) / 2))] });
  }
  if (z.black) out.black = true;
  if (z.scope && z.scope !== "head") out.scope = z.scope;
  return out;
}

export function inside(z, x, y) {
  if (z.shape === "rect") return x > z.x0 && x < z.x1 && y > z.y0 && y < z.y1;
  const cx = (z.x0 + z.x1) / 2, cy = (z.y0 + z.y1) / 2, rx = (z.x1 - z.x0) / 2, ry = (z.y1 - z.y0) / 2;
  return rx > 0 && ry > 0 && ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 < 1;
}

// ---------------------------------------------------------------- the editor

/**
 * opts: {kind: "head" | "room", toolbar: element, save: async ({key: [file zones]}) => truthy,
 *        locked: () => bool, scopeKeys(key, scope) -> [keys], copyTargets(key) -> [{key, label}],
 *        label(key) -> string, onChange(key)}
 */
export function createZoneEditor(opts) {
  const kind = opts.kind, room = kind === "room";
  const step = room ? 0.1 : 1; // arrow keys: 1 % / 10 cm (Shift + arrows: resize by the same)
  const minSize = room ? 0.1 : 1;
  const ed = { tool: "select", active: true };
  const surfaces = new Map(); // key -> {area, overlay, panel, fromEvent, toLocal, bounds, degrees}
  const state = {}; // key -> [zone]
  const saved = {}; // key -> JSON of the file zones last saved / loaded
  let sel = null; // {key, name}
  let undo = [], redo = [], pending = null;
  let saveTimer = null, saving = false, again = false;

  // ---- toolbar
  const toolBtn = (tool, label) => el("button", { type: "button", class: "toggle", "data-zone-tool": tool, "aria-pressed": "false",
    onclick: () => setTool(tool) }, label);
  const tools = [toolBtn("select", t("zones.tool_select")), toolBtn("rect", t("zones.tool_rect")), toolBtn("circle", t("zones.tool_circle"))];
  const undoBtn = el("button", { type: "button", "data-zone-undo": "", onclick: () => doUndo() }, t("zones.undo"));
  const redoBtn = el("button", { type: "button", "data-zone-redo": "", onclick: () => doRedo() }, t("zones.redo"));
  const status = el("span", { class: "muted zone-status", "data-zone-status": "saved", "aria-live": "polite" }, t("zones.saved_status"));
  opts.toolbar.replaceChildren(...tools, el("span", { class: "sep-v" }), undoBtn, redoBtn, status);

  function setStatus(s, msg) {
    status.dataset.zoneStatus = s;
    status.textContent = msg || t(`zones.${s}_status`);
  }

  function setTool(tool) {
    ed.tool = locked() ? "select" : tool;
    tools.forEach((b) => { const on = b.dataset.zoneTool === ed.tool; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); });
    for (const s of surfaces.values()) s.area.dataset.zoneTool = ed.tool;
  }

  const locked = () => !!opts.locked?.();

  function refreshButtons() {
    const lk = locked();
    tools.forEach((b) => (b.disabled = lk && b.dataset.zoneTool !== "select"));
    undoBtn.disabled = lk || !undo.length;
    redoBtn.disabled = lk || !redo.length;
    if (lk) setStatus("locked");
    else if (status.dataset.zoneStatus === "locked") setStatus("saved");
  }

  // ---- model helpers
  const list = (key) => (state[key] ||= []);
  const find = (key, name) => list(key).find((z) => z.name === name);
  const selected = () => (sel ? find(sel.key, sel.name) : null);
  const snapshot = () => clone(state);

  let rev = 0; // bumped on every change: a load asked for before it is stale
  function record(snap = snapshot()) { // before a change: one Undo step
    rev += 1;
    undo.push(snap);
    if (undo.length > 100) undo.shift();
    redo = [];
    pending = null;
  }

  function scopeKeys(key, scope) { return scope === "head" || room ? [key] : opts.scopeKeys(key, scope); }

  // write z (already changed on `key`) to every head in its scope; oldName / oldScope: drop the copies they had
  function spread(key, z, oldName = z.name, oldScope = z.scope) {
    if (room) return;
    if (oldScope !== "head") {
      for (const k of scopeKeys(key, oldScope)) {
        if (k === key) continue;
        state[k] = list(k).filter((x) => !(x.name === oldName && x.scope === oldScope));
      }
    }
    if (z.scope !== "head") {
      for (const k of scopeKeys(key, z.scope)) {
        if (k === key) continue;
        state[k] = [...list(k).filter((x) => x.name !== z.name), clone(z)];
      }
    }
  }

  function normal(z) { // bounds in order, at least the smallest size, inside the range; room circles round
    if (z.x0 > z.x1) [z.x0, z.x1] = [z.x1, z.x0];
    if (z.y0 > z.y1) [z.y0, z.y1] = [z.y1, z.y0];
    if (room && z.shape === "circle") {
      const cx = (z.x0 + z.x1) / 2, cy = (z.y0 + z.y1) / 2, r = Math.max(minSize / 2, (z.x1 - z.x0) / 2, (z.y1 - z.y0) / 2);
      Object.assign(z, { x0: cx - r, x1: cx + r, y0: cy - r, y1: cy + r });
    }
    if (z.x1 - z.x0 < minSize) z.x1 = z.x0 + minSize;
    if (z.y1 - z.y0 < minSize) z.y1 = z.y0 + minSize;
    if (!room) { // keep it on the pad (moved as a whole, so its size stays)
      for (const [a, b] of [["x0", "x1"], ["y0", "y1"]]) {
        const w = Math.min(100, z[b] - z[a]);
        if (z[a] < 0) { z[a] = 0; z[b] = w; }
        if (z[b] > 100) { z[b] = 100; z[a] = 100 - w; }
      }
    }
    return z;
  }

  function nextName(key) {
    const names = new Set(list(key).map((z) => z.name));
    for (let n = 1; ; n++) if (!names.has(t("zones.default_name", { n }))) return t("zones.default_name", { n });
  }

  // ---- saving
  function changedLists() {
    const out = {};
    for (const key of surfaces.keys()) {
      const files = list(key).map((z) => toFile(kind, z));
      if (JSON.stringify(files) !== saved[key]) out[key] = files;
    }
    return out;
  }

  let queued = false; // a save is waiting on its timer
  function saveSoon(ms = 250) {
    if (locked()) return;
    setStatus("saving");
    queued = true;
    clearTimeout(saveTimer);
    saveTimer = setTimeout(flush, ms);
  }

  async function flush() {
    queued = false;
    if (saving) { again = true; return; }
    const changed = changedLists();
    if (!Object.keys(changed).length) { if (!queued) setStatus("saved"); return; }
    saving = true;
    let ok = false;
    try {
      ok = !!(await opts.save(changed));
    } catch (e) {
      toast(e.message, true);
    }
    saving = false;
    if (ok) for (const [k, files] of Object.entries(changed)) saved[k] = JSON.stringify(files);
    if (again) { again = false; return flush(); }
    if (queued) return; // more to save: still "saving"
    if (ok) setStatus("saved");
    else { setStatus("failed"); opts.reload?.(); }
  }

  ed.flush = () => { clearTimeout(saveTimer); return flush(); };

  // ---- undo / redo
  function restore(snap) {
    rev += 1;
    for (const k of Object.keys(state)) if (!(k in snap)) state[k] = [];
    Object.assign(state, clone(snap));
    if (sel && !find(sel.key, sel.name)) sel = null;
    drawAll();
    saveSoon(0);
  }
  function doUndo() {
    if (locked() || !undo.length) return;
    redo.push(snapshot());
    restore(undo.pop());
  }
  function doRedo() {
    if (locked() || !redo.length) return;
    undo.push(snapshot());
    restore(redo.pop());
  }
  ed.undo = doUndo;
  ed.redo = doRedo;

  // ---- one change (handles, keys, fields, list): record, change, spread, draw, save
  function change(key, name, fn, { save = true, rec = true } = {}) {
    const z = find(key, name);
    if (!z || locked()) return null;
    rev += 1;
    if (rec) record();
    const oldName = z.name, oldScope = z.scope;
    fn(z);
    normal(z);
    spread(key, z, oldName, oldScope);
    if (sel && sel.key === key && sel.name === oldName) sel.name = z.name;
    drawAll();
    if (save) saveSoon();
    return z;
  }

  function remove(key, name) {
    const z = find(key, name);
    if (!z || locked()) return;
    record();
    state[key] = list(key).filter((x) => x !== z);
    if (z.scope !== "head") for (const k of scopeKeys(key, z.scope)) state[k] = list(k).filter((x) => !(x.name === name && x.scope === z.scope));
    if (sel?.key === key && sel.name === name) sel = null;
    drawAll();
    saveSoon(0);
    toast(t("zones.deleted", { name }));
    document.querySelector("#toast")?.append(" ", el("button", { class: "link", "data-zone-undo-toast": "", onclick: doUndo }, t("zones.undo")));
    holdToast(8000); // v23: Undo stays up long enough to press
  }

  function copyTo(key, name, targets) {
    const z = find(key, name);
    if (!z || locked() || !targets.length) return;
    record();
    for (const k of targets) state[k] = [...list(k).filter((x) => x.name !== z.name), { ...clone(z), scope: "head" }];
    drawAll();
    saveSoon(0);
    toast(t("zones.copied", { name, heads: targets.map((k) => opts.label?.(k) || k).join(", ") }));
  }

  function select(key, name) {
    const before = sel;
    sel = name === null ? null : { key, name };
    if (before?.key && before.key !== key) draw(before.key);
    draw(key);
    opts.onChange?.(key);
  }

  // ---- drawing (in px of each surface's overlay)
  function geom(s, z) {
    const [ax, ay] = s.toLocal(z.x0, z.y0), [bx, by] = s.toLocal(z.x1, z.y1);
    return { l: Math.min(ax, bx), r: Math.max(ax, bx), t: Math.min(ay, by), b: Math.max(ay, by), ax, ay, bx, by };
  }

  function handles(s, z) { // [{id, x, y (px), action}]
    const g = geom(s, z), out = [];
    if (z.shape === "circle") {
      const cx = (z.x0 + z.x1) / 2, cy = (z.y0 + z.y1) / 2, rx = (z.x1 - z.x0) / 2, ry = (z.y1 - z.y0) / 2;
      const [mx, my] = s.toLocal(cx, cy), [hx, hy] = s.toLocal(cx + rx * Math.SQRT1_2, cy - ry * Math.SQRT1_2);
      const far = Math.hypot(hx - mx, hy - my) < HANDLE ? HANDLE / Math.max(1, Math.hypot(hx - mx, hy - my)) : 1; // a tiny circle: radius handle out where it can be grabbed
      out.push({ id: "middle", x: mx, y: my, action: "move" },
        { id: "radius", x: mx + (hx - mx) * far, y: my + (hy - my) * far, action: "radius" });
      return out;
    }
    const small = g.r - g.l < 3 * HANDLE || g.b - g.t < 3 * HANDLE, pad = small ? HANDLE / 2 : 0; // small: handles just outside
    for (const [id, [fx, fy]] of Object.entries(HANDLES)) {
      const mx = fx === null ? (z.x0 + z.x1) / 2 : fx ? z.x1 : z.x0, my = fy === null ? (z.y0 + z.y1) / 2 : fy ? z.y1 : z.y0;
      let [x, y] = s.toLocal(mx, my);
      const cxp = (g.l + g.r) / 2, cyp = (g.t + g.b) / 2;
      const side = (v, c) => (Math.abs(v - c) < 0.5 ? 0 : Math.sign(v - c));
      if (pad) { x += side(x, cxp) * pad; y += side(y, cyp) * pad; }
      out.push({ id, x, y, action: "size", fx, fy });
    }
    return out;
  }

  function cursorFor(s, z, h) {
    if (!h) return "";
    if (h.action === "move") return "move";
    const g = geom(s, z), dx = Math.sign(Math.round(h.x - (g.l + g.r) / 2)), dy = Math.sign(Math.round(h.y - (g.t + g.b) / 2));
    if (h.action === "radius" || (dx && dy)) return dx * dy > 0 ? "nwse-resize" : "nesw-resize";
    return dx ? "ew-resize" : "ns-resize";
  }

  function shapeEl(s, z, cls) {
    const g = geom(s, z);
    const attrs = { class: cls, "data-zone": z.name, "data-shape": z.shape };
    const e = z.shape === "rect"
      ? svg("rect", { ...attrs, x: g.l, y: g.t, width: g.r - g.l, height: g.b - g.t })
      : svg("ellipse", { ...attrs, cx: (g.l + g.r) / 2, cy: (g.t + g.b) / 2, rx: (g.r - g.l) / 2, ry: (g.b - g.t) / 2 });
    e.append(Object.assign(svg("title"), { textContent: z.name + (z.black ? ` · ${t("zones.black_short")}` : "") }));
    return e;
  }

  function draw(key) {
    const s = surfaces.get(key);
    if (!s || !s.overlay.isConnected) return;
    const zs = list(key), cur = sel?.key === key ? find(key, sel.name) : null;
    const id = `zhatch-${String(key).replace(/[^A-Za-z0-9_-]/g, "_")}`;
    const kids = [svg("defs", {}, svg("pattern", { id, width: 6, height: 6, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" },
      svg("line", { x1: 0, y1: 0, x2: 0, y2: 6, class: "hatch" })))];
    for (const z of zs) {
      const e = shapeEl(s, z, "zone" + (z.black ? " black" : "") + (z === cur ? " sel" : ""));
      if (!z.black) e.setAttribute("fill", `url(#${id})`);
      kids.push(e);
      if (s.labels) {
        const g = geom(s, z);
        kids.push(svg("text", { class: "zone-label", x: g.l + 4, y: g.t + 14 }, z.name));
      }
    }
    if (cur && ed.active && !locked()) {
      for (const h of handles(s, cur)) {
        const hot = s.hot === h.id;
        const attrs = { class: `zone-handle h-${h.action}${hot ? " hot" : ""}`, "data-handle": h.id, style: `cursor:${cursorFor(s, cur, h)}` };
        kids.push(h.action === "size"
          ? svg("rect", { ...attrs, x: h.x - HANDLE / 2, y: h.y - HANDLE / 2, width: HANDLE, height: HANDLE, rx: 4 })
          : svg("circle", { ...attrs, cx: h.x, cy: h.y, r: HANDLE / 2 }));
      }
    }
    if (s.draft) kids.push(shapeEl(s, s.draft, "zone draft"));
    s.overlay.replaceChildren(...kids);
    panel(key);
  }

  function drawAll() { for (const k of surfaces.keys()) draw(k); refreshButtons(); }
  ed.draw = drawAll;

  // ---- pointer handling
  function hitTest(s, key, ev) {
    const [x, y] = s.fromEvent(ev), [lx, ly] = s.toLocal(x, y);
    const cur = sel?.key === key ? find(key, sel.name) : null;
    if (cur) {
      let best = null, bd = HIT;
      for (const h of handles(s, cur)) {
        const d = Math.max(Math.abs(h.x - lx), Math.abs(h.y - ly));
        if (d <= bd) { best = h; bd = d; }
      }
      if (best) return { zone: cur, handle: best, x, y };
      if (inside(cur, x, y)) return { zone: cur, handle: { id: "body", action: "move" }, x, y };
    }
    const zs = list(key);
    for (let i = zs.length - 1; i >= 0; i--) if (inside(zs[i], x, y)) return { zone: zs[i], handle: null, x, y };
    return { zone: null, handle: null, x, y };
  }

  function bind(key, s) {
    const { area } = s;
    let drag = null;
    area.addEventListener("pointerdown", (ev) => {
      if (!ed.active || ev.button > 0) return;
      ev.preventDefault();
      ev.stopPropagation();
      const hit = hitTest(s, key, ev);
      if ((ed.tool === "rect" || ed.tool === "circle") && !locked()) {
        drag = { mode: "draw", from: [hit.x, hit.y], px: [ev.clientX, ev.clientY], shape: ed.tool };
        area.setPointerCapture?.(ev.pointerId);
        return;
      }
      if (!hit.zone) { select(key, null); return; } // Select tool, empty space: deselect, never a new zone
      if (sel?.key !== key || sel.name !== hit.zone.name) select(key, hit.zone.name);
      if (locked()) return;
      drag = { mode: hit.handle?.action || "move", handle: hit.handle, from: [hit.x, hit.y], start: clone(hit.zone),
        snap: snapshot(), moved: false, name: hit.zone.name };
      area.setPointerCapture?.(ev.pointerId);
    });
    area.addEventListener("pointermove", (ev) => {
      if (!ed.active) return;
      if (!drag) { // hover: show what a press would do
        const hit = hitTest(s, key, ev);
        const hot = hit.handle?.id || null;
        area.style.cursor = ed.tool !== "select" && !locked() ? "crosshair" : hit.handle ? cursorFor(s, hit.zone, hit.handle) : hit.zone ? "pointer" : "default";
        if (hot !== (s.hot || null)) { s.hot = hot; draw(key); }
        return;
      }
      const [x, y] = s.fromEvent(ev);
      if (drag.mode === "draw") {
        const [fx, fy] = drag.from;
        let b = { x0: Math.min(fx, x), x1: Math.max(fx, x), y0: Math.min(fy, y), y1: Math.max(fy, y) };
        if (room && drag.shape === "circle") { const r = Math.max(Math.abs(x - fx), Math.abs(y - fy)) / 2; b = { x0: fx, x1: fx + 2 * r, y0: fy, y1: fy + 2 * r }; }
        s.draft = { name: "", shape: drag.shape, ...b };
        draw(key);
        return;
      }
      const dx = x - drag.from[0], dy = y - drag.from[1], st = drag.start;
      if (!drag.moved && Math.abs(dx) + Math.abs(dy) < (room ? 0.02 : 0.2)) return;
      if (!drag.moved) { record(drag.snap); drag.moved = true; }
      change(key, drag.name, (z) => {
        if (drag.mode === "move") Object.assign(z, { x0: st.x0 + dx, x1: st.x1 + dx, y0: st.y0 + dy, y1: st.y1 + dy });
        else if (drag.mode === "radius") {
          const cx = (st.x0 + st.x1) / 2, cy = (st.y0 + st.y1) / 2;
          const [mx, my] = s.toLocal(cx, cy), [px, py] = s.toLocal(x, y), [sx, sy] = s.toLocal(drag.from[0], drag.from[1]);
          const k = Math.max(0.02, Math.hypot(px - mx, py - my) / Math.max(1, Math.hypot(sx - mx, sy - my)));
          const rx = ((st.x1 - st.x0) / 2) * k, ry = ((st.y1 - st.y0) / 2) * k;
          Object.assign(z, { x0: cx - rx, x1: cx + rx, y0: cy - ry, y1: cy + ry });
        } else {
          const { fx, fy } = drag.handle;
          if (fx === 0) z.x0 = Math.min(st.x0 + dx, st.x1 - minSize);
          if (fx === 1) z.x1 = Math.max(st.x1 + dx, st.x0 + minSize);
          if (fy === 0) z.y0 = Math.min(st.y0 + dy, st.y1 - minSize);
          if (fy === 1) z.y1 = Math.max(st.y1 + dy, st.y0 + minSize);
        }
      }, { save: false, rec: false });
    });
    const end = (ev) => {
      if (!drag) return;
      const d = drag;
      drag = null;
      if (d.mode === "draw") {
        const tap = Math.hypot(ev.clientX - d.px[0], ev.clientY - d.px[1]) < 8;
        let z = s.draft;
        s.draft = null;
        const [fx, fy] = d.from, half = room ? 0.5 : 5;
        if (tap || !z) z = { shape: d.shape, x0: fx - half, x1: fx + half, y0: fy - half, y1: fy + half }; // a tap: a standard size here
        record();
        const nz = normal({ ...z, name: nextName(key), black: false, scope: "head", ...(room ? { z0: 0, z1: 2 } : {}) });
        list(key).push(nz);
        sel = { key, name: nz.name };
        setTool("select");
        drawAll();
        saveSoon(0);
        opts.onChange?.(key);
        return;
      }
      if (d.moved) saveSoon(); // a drag saves once, when it ends
    };
    area.addEventListener("pointerup", end);
    area.addEventListener("pointercancel", end);
    area.addEventListener("pointerleave", () => { if (s.hot && !drag) { s.hot = null; draw(key); } });
  }

  // ---- keys: arrows move, Shift + arrows resize, Delete removes; Ctrl+Z / Ctrl+Y
  function onKey(ev) {
    if (!ed.active || !document.contains(opts.toolbar) || opts.toolbar.offsetParent === null) return;
    const tag = ev.target?.tagName;
    if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") return;
    if ((ev.ctrlKey || ev.metaKey) && (ev.key === "z" || ev.key === "Z" || ev.key === "y")) {
      ev.preventDefault();
      ev.stopImmediatePropagation(); // the editor's own undo, not the files' (Files page)
      if (ev.key === "y" || ev.shiftKey) doRedo(); else doUndo();
      return;
    }
    const z = selected();
    if (!z || locked()) return;
    if (ev.key === "Delete" || ev.key === "Backspace") { ev.preventDefault(); remove(sel.key, sel.name); return; }
    if (ev.key === "Escape") { select(sel.key, null); return; }
    let d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }[ev.key];
    if (!d) return;
    ev.preventDefault();
    const s = surfaces.get(sel.key);
    if (s?.flipY?.()) d = [d[0], -d[1]]; // a hung head's pad is drawn upside down
    const k = step;
    change(sel.key, sel.name, (q) => {
      if (ev.shiftKey) { // resize: right / up grow, left / down shrink (a circle grows round its middle)
        if (q.shape === "circle") {
          const g = (d[0] + d[1]) * k / 2;
          Object.assign(q, { x0: q.x0 - g, x1: q.x1 + g, y0: q.y0 - g, y1: q.y1 + g });
        } else { q.x1 = Math.max(q.x0 + minSize, q.x1 + d[0] * k); q.y1 = Math.max(q.y0 + minSize, q.y1 + d[1] * k); }
      } else Object.assign(q, { x0: q.x0 + d[0] * k, x1: q.x1 + d[0] * k, y0: q.y0 + d[1] * k, y1: q.y1 + d[1] * k });
    }, { save: false });
    saveSoon(500);
  }
  document.addEventListener("keydown", onKey, true); // capture: before the page-wide Ctrl+Z (files.js)

  // ---- the panel beside each surface: zone list + the selected zone's values
  function num(label, value, onset, attrs = {}) {
    const inp = el("input", { type: "number", step: attrs.step || "0.1", value: String(value), "data-field": attrs.field, class: "narrow",
      disabled: locked() || undefined, "aria-label": label });
    inp.addEventListener("focus", () => { pending = snapshot(); });
    inp.addEventListener("input", () => {
      const v = parseFloat(inp.value);
      if (!Number.isFinite(v)) return;
      if (pending) record(pending);
      onset(v);
    });
    inp.addEventListener("change", () => saveSoon(0));
    return el("label", { class: "zone-field" }, el("span", { text: label }), inp);
  }

  function valueFields(key, z, s) {
    const set = (fn) => change(key, z.name, fn, { save: false, rec: false }) && (saveSoon(500), true);
    const u = room ? t("zones.unit_m") : "%";
    const deg = (axis) => (room ? null : s.degrees?.[axis] || null);
    const out = [];
    const pair = (lab, v, fn, field, axis) => {
      out.push(num(`${lab} (${u})`, r2(v, room ? 100 : 10), fn, { field }));
      const range = deg(axis);
      if (range) out.push(num(`${lab} (°)`, Math.round((v / 100) * range), (dv) => fn((dv / range) * 100), { field: field + "_deg", step: "1" }));
    };
    const ax = room ? t("zones.across") : t("zones.pan"), ay = room ? t("zones.back") : t("zones.tilt");
    if (z.shape === "rect") {
      pair(`${ax} ${t("zones.from")}`, z.x0, (v) => set((q) => { q.x0 = Math.min(v, q.x1 - minSize); }), "x0", "x");
      pair(`${ax} ${t("zones.to")}`, z.x1, (v) => set((q) => { q.x1 = Math.max(v, q.x0 + minSize); }), "x1", "x");
      pair(`${ay} ${t("zones.from")}`, z.y0, (v) => set((q) => { q.y0 = Math.min(v, q.y1 - minSize); }), "y0", "y");
      pair(`${ay} ${t("zones.to")}`, z.y1, (v) => set((q) => { q.y1 = Math.max(v, q.y0 + minSize); }), "y1", "y");
    } else {
      const cx = (z.x0 + z.x1) / 2, cy = (z.y0 + z.y1) / 2, rx = (z.x1 - z.x0) / 2, ry = (z.y1 - z.y0) / 2;
      pair(`${t("zones.centre")} ${ax}`, cx, (v) => set((q) => { const h = (q.x1 - q.x0) / 2; q.x0 = v - h; q.x1 = v + h; }), "cx", "x");
      pair(`${t("zones.centre")} ${ay}`, cy, (v) => set((q) => { const h = (q.y1 - q.y0) / 2; q.y0 = v - h; q.y1 = v + h; }), "cy", "y");
      if (room) pair(t("zones.radius"), rx, (v) => set((q) => { const c0 = (q.x0 + q.x1) / 2, c1 = (q.y0 + q.y1) / 2, r = Math.max(minSize / 2, v); Object.assign(q, { x0: c0 - r, x1: c0 + r, y0: c1 - r, y1: c1 + r }); }), "r", "x");
      else {
        pair(`${t("zones.radius")} ${ax}`, rx, (v) => set((q) => { const c0 = (q.x0 + q.x1) / 2, r = Math.max(minSize / 2, v); q.x0 = c0 - r; q.x1 = c0 + r; }), "rx", "x");
        pair(`${t("zones.radius")} ${ay}`, ry, (v) => set((q) => { const c1 = (q.y0 + q.y1) / 2, r = Math.max(minSize / 2, v); q.y0 = c1 - r; q.y1 = c1 + r; }), "ry", "y");
      }
    }
    if (room) {
      pair(`${t("zones.up")} ${t("zones.from")}`, z.z0, (v) => set((q) => { q.z0 = Math.min(v, q.z1 - minSize); }), "z0");
      pair(`${t("zones.up")} ${t("zones.to")}`, z.z1, (v) => set((q) => { q.z1 = Math.max(v, q.z0 + minSize); }), "z1");
    }
    return out;
  }

  function panel(key) {
    const s = surfaces.get(key);
    if (!s?.panel) return;
    const sig = JSON.stringify([list(key), sel?.key === key ? sel.name : null, locked(), (opts.copyTargets?.(key) || []).length]);
    if (sig === s.panelSig && s.panel.isConnected && s.panel.childElementCount) return; // nothing new: leave it be
    s.panelSig = sig;
    const active = document.activeElement;
    if (active && s.panel.contains(active) && active.tagName === "INPUT" && active.type === "number") { // typing: update the other fields only
      for (const inp of s.panel.querySelectorAll("input[data-field]")) {
        if (inp === active) continue;
        const z = selected();
        if (z) inp.value = fieldValue(z, inp.dataset.field, s);
      }
      return;
    }
    if (active && s.panel.contains(active) && active.tagName === "INPUT" && active.value !== active.defaultValue) { // a name being typed
      s.panelSig = null;
      return;
    }
    // anything else focused in the list (a name just changed, Black, scope): rebuilt, then focused again
    const refocus = active && s.panel.contains(active)
      ? ["data-zone-name", "data-zone-black", "data-zone-scope", "data-zone-shape"].find((a) => active.hasAttribute(a)) : null;
    const lk = locked(), cur = sel?.key === key ? find(key, sel.name) : null;
    const rows = list(key).map((z) => {
      const name = el("input", { value: z.name, maxlength: "40", size: "10", "data-zone-name": "", disabled: lk || undefined,
        "aria-label": t("zones.name") });
      name.addEventListener("change", () => {
        const v = name.value.trim();
        if (!v || (v !== z.name && find(key, v))) { toast(t(v ? "zones.name_taken" : "zones.need_name"), true); name.value = z.name; return; }
        name.defaultValue = v; // taken: the list can be redrawn round it
        if (v !== z.name) change(key, z.name, (q) => { q.name = v; });
      });
      const black = el("input", { type: "checkbox", "data-zone-black": "", checked: z.black || undefined, disabled: lk || undefined,
        title: t("zones.black") });
      black.addEventListener("change", () => change(key, z.name, (q) => { q.black = black.checked; }));
      const cells = [name, el("label", { class: "chip", title: t("zones.black") }, black, el("span", { text: t("zones.black_short") }))];
      if (!room) {
        const scope = el("select", { "data-zone-scope": "", disabled: lk || undefined, title: t("zones.scope") },
          ...["head", "type", "all"].map((v) => el("option", { value: v, selected: v === z.scope || undefined }, t(`zones.scope_${v}`))));
        scope.addEventListener("change", () => change(key, z.name, (q) => { q.scope = scope.value; }));
        cells.push(scope, copyMenu(key, z, lk));
      }
      cells.push(el("button", { type: "button", class: "danger-text", "data-zone-delete": "", disabled: lk || undefined,
        "aria-label": t("zones.delete"), onclick: () => remove(key, z.name) }, "✕"));
      const row = el("li", { class: "zone-row" + (z === cur ? " sel" : ""), "data-zone-row": z.name }, ...cells);
      row.addEventListener("pointerdown", (e) => { if (e.target === row) select(key, z.name); });
      row.addEventListener("focusin", () => { if (!(sel?.key === key && sel.name === z.name)) { sel = { key, name: z.name }; draw(key); } });
      return row;
    });
    const kids = [el("b", { text: t("zones.list_title") }),
      rows.length ? el("ul", { class: "zone-list" }, ...rows) : el("p", { class: "muted", text: t("zones.none") })];
    if (cur) {
      const shape = el("select", { "data-zone-shape": "", disabled: lk || undefined, title: t("zones.shape") },
        el("option", { value: "rect", selected: cur.shape === "rect" || undefined }, t("zones.rect")),
        el("option", { value: "circle", selected: cur.shape === "circle" || undefined }, t(room ? "zones.circle" : "zones.ellipse")));
      shape.addEventListener("change", () => change(key, cur.name, (q) => { q.shape = shape.value; })); // same bounds
      kids.push(el("div", { class: "zone-values row wrap", "data-zone-values": cur.name },
        el("label", { class: "zone-field" }, el("span", { text: t("zones.shape") }), shape), ...valueFields(key, cur, s)));
    }
    s.panel.replaceChildren(...kids);
    if (refocus && cur) {
      const row = refocus === "data-zone-shape" ? s.panel : [...s.panel.querySelectorAll("[data-zone-row]")].find((r) => r.dataset.zoneRow === cur.name);
      row?.querySelector(`[${refocus}]`)?.focus();
    }
  }

  function fieldValue(z, f, s) {
    const cx = (z.x0 + z.x1) / 2, cy = (z.y0 + z.y1) / 2, rx = (z.x1 - z.x0) / 2, ry = (z.y1 - z.y0) / 2;
    const deg = f.endsWith("_deg"), base = deg ? f.slice(0, -4) : f;
    const v = { x0: z.x0, x1: z.x1, y0: z.y0, y1: z.y1, cx, cy, rx, ry, r: rx, z0: z.z0, z1: z.z1 }[base];
    if (!deg) return String(r2(v, room ? 100 : 10));
    const axis = ["y0", "y1", "cy", "ry"].includes(base) ? "y" : "x", range = s.degrees?.[axis];
    return range ? String(Math.round((v / 100) * range)) : "";
  }

  function copyMenu(key, z, lk) {
    const targets = (opts.copyTargets?.(key) || []).filter((x) => x.key !== key);
    const s = surfaces.get(key), keep = s.copy?.zone === z.name ? s.copy : null; // open menu kept over a redraw
    const boxes = targets.map((x) => {
      const box = el("input", { type: "checkbox", value: x.key, "data-copy-target": x.key, checked: keep?.picked.has(x.key) || undefined });
      box.addEventListener("change", () => { if (s.copy?.zone === z.name) s.copy.picked[box.checked ? "add" : "delete"](x.key); });
      return el("label", { class: "chip" }, box, el("span", { text: x.label }));
    });
    const go = el("button", { type: "button", "data-zone-copy-go": "", onclick: () => {
      const picked = boxes.map((b) => b.querySelector("input")).filter((i) => i.checked).map((i) => i.value);
      s.copy = null;
      d.open = false;
      copyTo(key, z.name, picked);
    } }, t("zones.copy"));
    const d = el("details", { class: "zone-copy", "data-zone-copy": "", open: (keep && !lk) || undefined },
      el("summary", { text: t("zones.copy_to") }), el("div", { class: "zone-copy-body" }, ...boxes, go));
    d.addEventListener("toggle", () => {
      if (d.open && (lk || !targets.length)) { d.open = false; return; }
      if (d.open && s.copy?.zone !== z.name) s.copy = { zone: z.name, picked: new Set() };
      if (!d.open && s.copy?.zone === z.name && d.isConnected) s.copy = null;
    });
    if (lk || !targets.length) d.querySelector("summary").setAttribute("aria-disabled", "true");
    return d;
  }

  // ---- public
  /** register a surface: {area, overlay, panel, fromEvent(ev) -> [x, y], toLocal(x, y) -> [px, py], degrees, flipY, labels} */
  ed.surface = (key, s) => {
    const old = surfaces.get(key);
    surfaces.set(key, { ...s, hot: null, draft: null });
    if (!old || old.area !== s.area) bind(key, surfaces.get(key));
    s.area.dataset.zoneTool = ed.tool;
    draw(key);
  };
  ed.forget = (key) => surfaces.delete(key);
  /** zones from the app (file format); a key not given keeps what it has */
  ed.load = (lists, { reset = false } = {}) => {
    for (const [k, zs] of Object.entries(lists)) {
      const incoming = (zs || []).map((z) => fromFile(kind, z)), files = JSON.stringify(incoming.map((z) => toFile(kind, z)));
      saved[k] = files;
      if (JSON.stringify(list(k).map((z) => toFile(kind, z))) === files) continue; // what's on screen already
      state[k] = incoming;
    }
    if (reset) { undo = []; redo = []; }
    if (sel && !find(sel.key, sel.name)) sel = null;
    drawAll();
  };
  ed.dirty = () => saving || queued;
  ed.rev = () => rev;
  ed.zones = (key) => list(key);
  ed.selected = () => (sel ? { ...sel } : null);
  ed.select = select;
  ed.setActive = (on) => { ed.active = !!on; if (!on) { sel = null; setTool("select"); } drawAll(); };
  ed.refresh = refreshButtons;
  setTool("select");
  refreshButtons();
  return ed;
}
