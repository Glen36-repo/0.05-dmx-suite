// Perform › Masters (v12): every master control in one place - Grand master (brightness only, rule 6), Drum flash
// level, the group subs (one per kind of light the rig has: head, bar, wash, kick ...) and Speed, each with a level
// readout and a reset; All to 100 %. Same commands and MIDI actions as before (they moved here from Live), and like
// every Perform control they keep working under gig lock. Live shows a compact Grand readout that opens this page.
import { cmd } from "../api.js";
import { $, el } from "../dom.js";
import { t } from "../i18n.js";
import { onCatalogue, onState } from "../state.js";

const RESET = { grand: 1, flash_level: 1, speed: 0.5 }; // speed: the middle of the fader = as set (x1)
let subs = [];

function fader(label, key, send) {
  const out = el("output", { class: "fader-v" });
  const inp = el("input", { type: "range", min: 0, max: 100, step: 1, "data-key": key, "aria-label": label });
  let last = 0;
  inp.addEventListener("input", () => {
    out.textContent = key === "speed" ? speedText(inp.value / 100) : inp.value + "%";
    const now = performance.now();
    if (now - last > 40) { last = now; send(inp.value / 100); } // at most 25 a second
  });
  inp.addEventListener("change", () => send(inp.value / 100)); // and always the final value
  inp.addEventListener("pointerdown", (e) => {
    inp.dataset.busy = "1";
    inp.setPointerCapture?.(e.pointerId); // the release comes here even if the finger slides off
  });
  for (const ev of ["pointerup", "pointercancel", "lostpointercapture", "blur"]) inp.addEventListener(ev, () => delete inp.dataset.busy);
  const reset = el("button", { type: "button", class: "mini", "data-reset": key, title: t("masters.reset_tip", { name: label }),
    onclick: () => { const v = RESET[key] ?? 1; inp.value = Math.round(v * 100); send(v); } }, key === "speed" ? "×1" : "100%");
  return el("div", { class: "fader" }, el("label", {}, el("span", { text: label }), out), inp, reset);
}

const speedOf = (v) => 4 ** (2 * v - 1); // middle = as set
const speedText = (v) => `×${speedOf(v).toFixed(2)}`;

function build(cat) {
  subs = cat?.subs?.length ? cat.subs : ["head", "bar", "wash", "kick"];
  const sends = [
    fader(t("live.grand"), "grand", (v) => cmd("grand", { level: v })),
    fader(t("live.flash_level"), "flash_level", (v) => cmd("flash_level", { level: v })),
    ...subs.map((k) => fader(t("live.sub_" + k), "sub:" + k, (v) => cmd("sub", { kind: k, level: v }))),
    fader(t("live.speed"), "speed", (v) => cmd("speed", { value: speedOf(v) })),
  ];
  $("#faders").replaceChildren(...sends);
}

function render(s) {
  document.querySelectorAll("#faders input").forEach((inp) => {
    if (inp.dataset.busy || document.activeElement === inp) return; // don't fight the finger
    const k = inp.dataset.key;
    const v = k === "speed" ? (Math.log(s.tempo?.speed || 1) / Math.log(4) + 1) / 2 : k.startsWith("sub:") ? s.subs?.[k.slice(4)] : s[k];
    if (v !== undefined) {
      inp.value = Math.round(v * 100);
      inp.previousSibling.lastChild.textContent = k === "speed" ? `×${(s.tempo?.speed || 1).toFixed(2)}` : inp.value + "%";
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
}
