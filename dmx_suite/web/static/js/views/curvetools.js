// v10: the Rig page's curve tools per fixture type - Match (fit the light curve so the screen looks like the real
// light, item 6) and Fade test (item 8). The work is done by the app (/api/curves/match, /api/fadetest).
import { api, toast } from "../api.js";
import { el } from "../dom.js";
import { curveGraph, srgbEncode, withGain } from "../curves.js";
import { sim } from "../grid.js";
import { t } from "../i18n.js";
import { openFadeTest } from "./fadetest.js";
import { setCurveTools } from "./fixtures.js";

let st = null; // match wizard status
let slider = 0; // the swatch's light 0-1 for this step
let moved = false; // the slider was moved on this step (a skipped step stays skipped unless it's matched)
let busy = false; // a request is on its way: clicks wait (a double click must not move two steps or repeat one)
let onSaved = () => {};

function dialog(id) {
  let d = document.getElementById(id);
  if (!d) {
    d = el("dialog", { id, class: "wizard-dialog curve-dialog" });
    document.body.append(d);
  }
  return d;
}

async function call(body) {
  try {
    st = await api("POST", "/api/curves/match", body);
    return st;
  } catch (e) {
    toast(e.message, true);
    return null;
  }
}

const hex = (c, light) => { // the chosen colour at this light, as the simulator would draw it
  const ch = ["red", "green", "blue"].map((k) => Math.min(1, (c[k] || 0) + (c.white || 0)));
  const m = Math.max(...ch) || 1;
  return withGain("#" + ch.map((v) => Math.round(srgbEncode((v / m) * light) * 255).toString(16).padStart(2, "0")).join(""), sim.gain);
};

// slider position (0-1000) <-> light: square law so the bottom of the range has room to work
const toLight = (p) => (p / 1000) ** 2;
const toPos = (l) => Math.round(Math.sqrt(Math.max(0, l)) * 1000);

function renderMatch() {
  const d = dialog("match-dialog");
  if (!st || !st.active) { d.close?.(); return; }
  const i = st.step, n = st.steps.length;
  const have = st.values[String(i)];
  const skipped = (st.skipped || []).includes(i);
  slider = have ?? st.guess[i];
  moved = false;
  const keep = async () => { if (!skipped || moved) await call({ action: "set", step: i, value: slider }); };
  const once = (fn) => async () => { if (busy) return; busy = true; try { await fn(); } finally { busy = false; } renderMatch(); };
  const sw = el("div", { class: "match-swatch", style: `background:${hex(st.colour, slider)}` });
  const out = el("output", { text: `${(slider * 100).toFixed(1)} %` });
  const range = el("input", { type: "range", id: "match-slider", min: 0, max: 1000, step: 1, value: toPos(slider),
    oninput: (e) => { moved = true; slider = toLight(+e.target.value); sw.style.background = hex(st.colour, slider); out.textContent = `${(slider * 100).toFixed(1)} %`; } });
  const pts = Object.entries(st.values).map(([k, v]) => [st.dmx[+k], v]);
  d.replaceChildren(el("div", { class: "wizard" },
    el("h2", { text: t("match.title", { name: st.name }) }),
    el("p", { class: "muted", text: t("match.help", { fixture: st.fixture }) }),
    el("p", { id: "match-step", text: t("match.step", { i: i + 1, n, pct: st.steps[i], dmx: (st.dmx[i] * 100).toFixed(1) }) }),
    el("div", { class: "row match-row" }, sw, el("div", { class: "match-side" },
      el("label", { class: "field" }, el("span", { text: t("match.slider") }), range, out),
      curveGraph(st.light_curve, null, null, 72),
      el("p", { class: "muted small", text: t("match.matched", { n: pts.length, of: n })
        + ((st.skipped || []).length ? " · " + t("match.skipped_n", { n: st.skipped.length }) : "") }),
      skipped ? el("p", { class: "muted small", id: "match-skipped", text: t("match.this_skipped") }) : null)),
    el("div", { class: "row wizard-nav" },
      el("button", { type: "button", id: "match-back", disabled: i === 0, onclick: once(async () => { await keep(); await call({ action: "back" }); }) }, t("match.back")),
      el("span", { class: "spacer" }),
      // v12 7.2: Skip leaves this step out of the fit (a light that can't be judged at this level)
      el("button", { type: "button", id: "match-skip", title: t("match.skip_tip"), onclick: once(() => call({ action: "skip", step: i })) }, t("match.skip")),
      i < n - 1
        ? el("button", { type: "button", class: "primary", id: "match-next", onclick: once(async () => { await keep(); await call({ action: "next" }); }) }, t("match.next"))
        : el("button", { type: "button", class: "primary", id: "match-save", onclick: save }, t("match.save")),
      el("button", { type: "button", id: "match-close", onclick: close }, t("match.close")))));
  if (!d.open) d.showModal();
}

async function save() {
  if (!(st.skipped || []).includes(st.step) || moved) await call({ action: "set", step: st.step, value: slider });
  const r = await call({ action: "save" });
  if (r) {
    toast(t("match.saved", { name: r.name || "" }));
    dialog("match-dialog").close();
    onSaved();
  }
}

async function close() {
  await call({ action: "close" });
  dialog("match-dialog").close();
}

export async function openMatch(type, after = () => {}) {
  onSaved = after;
  const r = await call({ action: "start", type });
  if (r) renderMatch();
}

async function undo(type, after) {
  try {
    await api("POST", "/api/curves/match", { action: "undo", type });
    toast(t("match.undone"));
    after();
  } catch (e) { toast(e.message, true); }
}

// the Rig page's curve rows get Match, Undo (when there's an earlier curve) and Fade test
export function init() {
  setCurveTools((type, ty, reload) => [
    el("button", { class: "mini", "data-match": type, onclick: () => openMatch(type, reload) }, t("match.button")),
    ...(ty?.light_curve_backup !== undefined && ty?.light_curve_backup !== null
      ? [el("button", { class: "mini", "data-match-undo": type, title: t("match.undo_tip"), onclick: () => undo(type, reload) }, t("match.undo"))] : []),
    el("button", { class: "mini", "data-fadetest": type, onclick: () => openFadeTest({ type, typeName: ty?.name }) }, t("fade.button")),
  ]);
}
