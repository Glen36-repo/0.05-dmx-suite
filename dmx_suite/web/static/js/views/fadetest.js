// v10 fade test (item 8): a 0 -> 100 % -> 0 ramp or 10 / 25 / 50 / 75 / 100 % steps on a fixture or every
// fixture of a type, with the simulated swatch beside each light and the curves in use with the point moving
// along them. Opened from the Rig page's curves table (Fade test). The app runs it (/api/fadetest).
import { api, toast } from "../api.js";
import { el } from "../dom.js";
import { curveGraph, withGain } from "../curves.js";
import { sim } from "../grid.js";
import { t } from "../i18n.js";
import { live, onState } from "../state.js";

let opts = { type: null, fixture: null, mode: "ramp", seconds: 8 };
let running = false;

function dialog() {
  let d = document.getElementById("fade-dialog");
  if (!d) {
    d = el("dialog", { id: "fade-dialog", class: "wizard-dialog curve-dialog" });
    document.body.append(d);
  }
  return d;
}

async function call(body) {
  try { return await api("POST", "/api/fadetest", body); } catch (e) { toast(e.message, true); return null; }
}

function fixturesOf() {
  const fx = live.cat?.fixtures || [];
  return fx.filter((f) => f.kind !== "haze" && (opts.fixture ? f.id === opts.fixture : f.type_key === opts.type));
}

function render() {
  const d = dialog();
  const all = (live.cat?.fixtures || []).filter((f) => f.type_key === opts.type);
  const pick = el("select", { id: "fade-fixture", onchange: (e) => { opts.fixture = e.target.value || null; render(); } },
    el("option", { value: "" }, t("fade.all_of_type")), ...all.map((f) => el("option", { value: f.id, selected: f.id === opts.fixture }, f.id)));
  const mode = el("select", { id: "fade-mode", onchange: (e) => { opts.mode = e.target.value; } },
    ...["ramp", "steps"].map((m) => el("option", { value: m, selected: m === opts.mode }, t(`fade.${m}`))));
  const secs = el("input", { type: "number", id: "fade-seconds", min: 1, max: 120, step: 1, value: opts.seconds,
    oninput: (e) => { opts.seconds = +e.target.value || 8; } });
  d.replaceChildren(el("div", { class: "wizard" },
    el("h2", { text: t("fade.title", { name: opts.typeName || opts.type }) }),
    el("p", { class: "muted", text: t("fade.help") }),
    el("div", { class: "row wrap" },
      el("label", { class: "field" }, el("span", { text: t("fade.fixture") }), pick),
      el("label", { class: "field" }, el("span", { text: t("fade.mode") }), mode),
      el("label", { class: "field" }, el("span", { text: t("fade.seconds") }), secs)),
    el("div", { class: "row fade-body" },
      el("div", { id: "fade-swatches", class: "fade-swatches" }),
      el("div", { class: "fade-curves" }, el("div", { id: "fade-graph" }), el("p", { id: "fade-now", class: "muted small" }))),
    el("div", { class: "row wizard-nav" },
      el("button", { type: "button", class: "primary", id: "fade-start", onclick: start }, t(running ? "fade.restart" : "fade.start")),
      el("button", { type: "button", id: "fade-stop", disabled: !running, onclick: stop }, t("fade.stop")),
      el("span", { class: "spacer" }),
      el("button", { type: "button", id: "fade-close", onclick: async () => { await stop(); d.close(); } }, t("match.close")))));
  if (!d.open) d.showModal();
  update(live.state);
}

async function start() {
  const r = await call({ action: "start", fixture: opts.fixture, type: opts.fixture ? null : opts.type, mode: opts.mode, seconds: opts.seconds });
  if (r) { running = true; render(); }
}

async function stop() {
  if (!running) return;
  await call({ action: "stop" });
  running = false;
  render();
}

function update(s) {
  // redraw-ok: colour swatches and a graph, no fields (#71)
  const d = document.getElementById("fade-dialog");
  if (!d || !d.open || !s) return;
  const box = document.getElementById("fade-swatches");
  const byId = Object.fromEntries((s.fixtures || []).map((f) => [f.id, f]));
  box.replaceChildren(...fixturesOf().map((f) => {
    const v = byId[f.id] || {};
    const cols = v.pixels || [v.colour];
    return el("div", { class: "fade-row", "data-fixture": f.id }, el("span", { class: "fade-name", text: f.id }),
      el("span", { class: "fade-cells" }, ...cols.map((c) => el("span", { class: "fade-swatch", style: `background:${c && c !== "#000000" ? withGain(c, sim.gain) : "#000"}` }))));
  }));
  const ft = s.fade_test;
  const g = document.getElementById("fade-graph");
  if (ft && ft.level !== undefined) {
    running = true;
    g.replaceChildren(curveGraph(ft.output_curve, ft.light_curve, ft.level, 96));
    document.getElementById("fade-now").textContent = t("fade.now", { level: Math.round(ft.level * 100), dmx: (ft.output * 100).toFixed(1), light: (ft.light * 100).toFixed(1) });
  } else if (!g.firstChild) {
    g.replaceChildren(curveGraph("linear", null, null, 96));
  }
}

export function openFadeTest(o) {
  const f = (live.cat?.fixtures || []).find((x) => x.type_key === o.type);
  opts = { ...opts, fixture: null, ...o, typeName: o.typeName || f?.type || o.type };
  render();
}

export function init() {
  onState(update);
}
