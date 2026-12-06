// Perform › Masters (v12; v12.1 mixing-desk layout): one vertical fader per master side by side - Grand master first
// (wider, highlighted; brightness only, rule 6), then Drum flash level, the group subs (one per kind of light the rig
// has: head, bar, wash, kick ...) and Speed. Level above each fader, name below, reset under the name; All to 100 %
// top right. Faders fill the page height (at least 300 px on a laptop) and the strip scrolls sideways when the window
// is too narrow (faders never shrink below a finger's width). Drag / touch, mouse wheel or arrow keys nudge 1 %
// (Shift 10 %), double-click = 100 % (Speed: x1). Same commands and MIDI actions as before; like every Perform
// control they keep working under gig lock. Live shows a compact Grand readout that opens this page.
import { cmd } from "../api.js";
import { paint, scale } from "../deskfader.js";
import { $, el } from "../dom.js";
import { t } from "../i18n.js";
import { onShow } from "../nav.js";
import { live, onCatalogue, onState } from "../state.js";

const RESET = { grand: 1, flash_level: 1, speed: 0.5 }; // speed: the middle of the fader = as set (x1)
let subs = [];

const speedOf = (v) => 4 ** (2 * v - 1); // middle = as set
const speedText = (v) => `×${speedOf(v).toFixed(2)}`;
const label = (key, v) => (key === "speed" ? speedText(v / 100) : v + "%");

function fader(name, key, send, grand = false) {
  const out = el("output", { class: "desk-level" });
  // a native range turned upright (writing-mode): touch, mouse and keys all work, and top = 100 %
  const inp = el("input", { type: "range", min: 0, max: 100, step: 1, value: Math.round((RESET[key] ?? 1) * 100), "data-key": key,
    "aria-label": name, "aria-orientation": "vertical", class: "desk-fader" });
  let last = 0;
  const show = () => { out.textContent = label(key, +inp.value); paint(inp); };
  const set = (v, final = true) => {
    inp.value = String(Math.max(0, Math.min(100, Math.round(v))));
    show();
    const now = performance.now();
    if (final || now - last > 40) { last = now; send(+inp.value / 100); } // at most 25 a second while moving
  };
  inp.addEventListener("input", () => set(+inp.value, false));
  inp.addEventListener("change", () => set(+inp.value)); // and always the final value
  inp.addEventListener("keydown", (e) => { // 1 % a press, Shift = 10 %
    const d = { ArrowUp: 1, ArrowRight: 1, ArrowDown: -1, ArrowLeft: -1, PageUp: 10, PageDown: -10 }[e.key];
    if (d === undefined) return;
    e.preventDefault();
    set(+inp.value + d * (e.shiftKey && Math.abs(d) === 1 ? 10 : 1));
  });
  inp.addEventListener("wheel", (e) => { e.preventDefault(); set(+inp.value + (e.deltaY < 0 ? 1 : -1) * (e.shiftKey ? 10 : 1)); }, { passive: false });
  inp.addEventListener("dblclick", () => set((RESET[key] ?? 1) * 100));
  inp.addEventListener("pointerdown", (e) => {
    inp.dataset.busy = "1";
    inp.setPointerCapture?.(e.pointerId); // the release comes here even if the finger slides off
  });
  for (const ev of ["pointerup", "pointercancel", "lostpointercapture", "blur"]) inp.addEventListener(ev, () => delete inp.dataset.busy);
  const reset = el("button", { type: "button", class: "mini", "data-reset": key, title: t("masters.reset_tip", { name }),
    onclick: () => set((RESET[key] ?? 1) * 100) }, key === "speed" ? "×1" : "100%");
  show();
  return el("div", { class: "desk-strip" + (grand ? " grand" : ""), "data-strip": key },
    out, el("div", { class: "desk-track" }, scale(key === "speed" ? ["×4", "×1", "×¼"] : undefined), inp), el("span", { class: "desk-name", text: name }), reset);
}

function build(cat) {
  subs = cat?.subs?.length ? cat.subs : ["head", "bar", "wash", "kick"];
  $("#faders").replaceChildren(
    fader(t("live.grand"), "grand", (v) => cmd("grand", { level: v }), true),
    fader(t("live.flash_level"), "flash_level", (v) => cmd("flash_level", { level: v })),
    ...subs.map((k) => fader(t("live.sub_" + k), "sub:" + k, (v) => cmd("sub", { kind: k, level: v }))),
    fader(t("live.speed"), "speed", (v) => cmd("speed", { value: speedOf(v) })));
}

function render(s) {
  if (!$("#page-masters").classList.contains("on")) return; // v23: no DOM work for a hidden page
  document.querySelectorAll("#faders input").forEach((inp) => {
    if (inp.dataset.busy || document.activeElement === inp) return; // don't fight the finger
    const k = inp.dataset.key;
    const v = k === "speed" ? (Math.log(s.tempo?.speed || 1) / Math.log(4) + 1) / 2 : k.startsWith("sub:") ? s.subs?.[k.slice(4)] : s[k];
    if (v !== undefined) {
      inp.value = Math.round(v * 100);
      paint(inp);
      inp.closest(".desk-strip").querySelector(".desk-level").textContent = k === "speed" ? `×${(s.tempo?.speed || 1).toFixed(2)}` : inp.value + "%";
    }
  });
}

export function init() {
  $("#masters-all").onclick = () => { // grand, drum flash and every sub to 100 % (speed stays)
    cmd("grand", { level: 1 });
    cmd("flash_level", { level: 1 });
    for (const k of subs) cmd("sub", { kind: k, level: 1 });
  };
  onCatalogue(build);
  onState(render);
  onShow("masters", () => live.state && render(live.state));
}
