// Small DOM helpers shared by every view.
export const $ = (s, root = document) => root.querySelector(s);
export const $$ = (s, root = document) => [...root.querySelectorAll(s)];

export function el(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "text") e.textContent = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const k of kids) if (k !== null && k !== undefined) e.append(k);
  return e;
}

const SVGNS = "http://www.w3.org/2000/svg";
export function svg(tag, attrs = {}, ...kids) {
  const e = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) if (v !== undefined && v !== null) e.setAttribute(k, v);
  for (const k of kids) e.append(k);
  return e;
}

// Per-screen conveniences (collapsed menu, zoom). Never needed for anything to work.
export const remember = {
  get(key, fallback) {
    try {
      const v = localStorage.getItem("dmx." + key);
      return v === null ? fallback : JSON.parse(v);
    } catch {
      return fallback;
    }
  },
  set(key, value) {
    try {
      localStorage.setItem("dmx." + key, JSON.stringify(value));
    } catch {}
  },
};

// Motion on this screen (Setup › Appearance): auto follows the device's "reduce motion"; reduce / full override it
export function applyMotion(m = remember.get("motion", "auto")) {
  document.body.classList.toggle("reduce-motion", m === "reduce");
  document.body.classList.toggle("motion-full", m === "full");
}

export function reducedMotion() {
  const m = remember.get("motion", "auto");
  return m === "reduce" || (m === "auto" && matchMedia("(prefers-reduced-motion: reduce)").matches);
}

// ---------------------------------------------------------------- #71: never replace a control while it's in use
// A timed or state-driven redraw that replaces an open <select> closes its list (WebView2 / Chromium) and loses what
// was picked or typed. Every such redraw checks busy(box) first and waits (the next tick redraws), and puts options
// into a select with setOptions(), which leaves it alone when nothing changed.

const HELD_MS = 10000; // a select pressed this recently counts as open, even if it never took focus
let pressed = null; // { el, at }
if (typeof document !== "undefined") {
  document.addEventListener("pointerdown", (e) => {
    const s = e.target?.closest?.("select");
    pressed = s ? { el: s, at: performance.now() } : null;
  }, true);
  const done = (e) => { if (pressed && e.target === pressed.el) pressed = null; };
  document.addEventListener("change", done, true);
  document.addEventListener("focusout", done, true);
}

const EDITING = /^(SELECT|INPUT|TEXTAREA)$/;
const NOT_EDITING = new Set(["checkbox", "radio", "button", "submit", "reset"]); // nothing to lose if redrawn

// True while a select, input or textarea inside `box` has focus, or a select in it was pressed in the last 10 s.
export function busy(box) {
  if (!box) return false;
  const a = document.activeElement;
  if (a && a !== document.body && box.contains(a) && ((EDITING.test(a.tagName) && !(a.tagName === "INPUT" && NOT_EDITING.has(a.type)))
    || a.isContentEditable)) return true;
  return !!(pressed && pressed.el.isConnected && box.contains(pressed.el) && performance.now() - pressed.at < HELD_MS);
}

// Put `[[value, label], ...]` in a select (and pick `value`) only when the list differs from what it holds, and never
// while it's busy. True when it wrote anything.
export function setOptions(select, options, value) {
  if (!select || busy(select)) return false;
  const want = options.map((o) => (Array.isArray(o) ? [String(o[0]), String(o[1] ?? o[0])] : [String(o), String(o)]));
  const have = [...select.options].map((o) => [o.value, o.textContent]);
  let wrote = false;
  if (want.length !== have.length || want.some(([v, l], i) => v !== have[i][0] || l !== have[i][1])) {
    select.replaceChildren(...want.map(([v, l]) => el("option", { value: v }, l)));
    wrote = true;
  }
  if (value !== undefined && value !== null && select.value !== String(value)) {
    select.value = String(value);
    wrote = true;
  }
  return wrote;
}
