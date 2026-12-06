// v9: calibrate moving heads (Heads page > Calibrate heads). Stage, tape marks, aim each head at each mark,
// solve (where each head is and how it's mounted), check (every head to one mark), save; plus a quick re-cal
// from 2 marks. The maths runs in the app (/api/calibration); this page only steps through it.
// The aim pad here is its own small pad (drag, Fine, arrow keys) so the Heads page code stays as it is.
import { api, cmd, toast } from "../api.js";
import { $, el, svg } from "../dom.js";
import { t } from "../i18n.js";
import { clearCalibration } from "../clearcal.js";
import { padReadout } from "../padreadout.js";
import { live, onState } from "../state.js";
import { createZoneEditor } from "../zoneedit.js";

let st = null; // last status from the app
let padSend = null; // v22: the aim pad's sender (the readout moves the same dot)
let step = "stage"; // stage | marks | aim | solve | points | zones | quick
let head = null; // head being aimed
let mark = null; // mark being aimed at
let fine = false;
let pos = {}; // head id -> [pan, tilt] as sent
let draft = null; // marks being edited: [{name, x, y, z}]
let raised = { of: null, up: "2", x: "0", h: "1.8", y: null };
let opened = false; // v22.1: the first open goes straight to Stage points when heads are already calibrated // v10: the above-mark / back-wall boxes, kept across redraws
const STEPS = ["stage", "marks", "aim", "solve", "points", "zones", "quick"];
const clamp01 = (v) => Math.min(1, Math.max(0, v));

async function call(action, args = {}) {
  try {
    st = await api("POST", "/api/calibration", { action, ...args });
    pos = { ...pos, ...Object.fromEntries(Object.entries(st.held || {}).map(([k, v]) => [k, [...v]])) };
    render();
    return st;
  } catch (e) {
    toast(e.message, true);
    return null;
  }
}

async function open() {
  const fold = $("#other-cal"); // v24: the wizard sits in Heads > Other calibration methods
  if (fold) fold.open = true;
  $("#calibrate").classList.remove("hidden");
  $("#cal-open").classList.add("hidden");
  draft = null;
  raised.y = null; // the back wall starts at the stage depth each time
  await call("status");
  if (!st) return;
  if (!opened && savedHeads().length && !Object.keys(st.aims || {}).length) step = "points"; // v22.1: Axis set / Beam match
  else if (!Object.keys(st.marks).length && ["stage", "marks"].includes(step)) step = st.stage ? "marks" : "stage";
  opened = true;
  render();
}

async function close() {
  await call("close");
  $("#calibrate").classList.add("hidden");
  $("#cal-open").classList.remove("hidden");
}

function render() {
  const box = $("#cal-body");
  if (!st || !box) return;
  $$steps();
  const parts = [];
  if (st.blocked) parts.push(el("p", { class: "warn", text: st.blocked }));
  const saved = savedHeads();
  if (saved.length && ["stage", "marks", "aim", "solve"].includes(step)) { // v22.1: no need for the wizard
    const go = (s) => { step = s; render(); };
    parts.push(el("div", { class: "row wrap cal-already", id: "cal-already" },
      el("span", { class: "muted", text: t("cal.already", { heads: saved.map((h) => `${h.id} (${t("match.badge_" + badgeOf(h.saved))})`).join(", ") }) }),
      el("button", { id: "cal-go-points", onclick: () => go("points") }, t("cal.go_points")),
      el("button", { id: "cal-go-zones", onclick: () => go("zones") }, t("cal.go_zones"))));
  }
  parts.push({ stage: stageStep, marks: marksStep, aim: aimStep, solve: solveStep, points: pointsStep, zones: zonesStep, quick: quickStep }[step]());
  parts.push(stepNav());
  box.replaceChildren(...parts);
}

// v14 / v22: how a saved head was set (the badge): the wizard, a beam match, Axis set (or a stand + Axis set), or
// approximate (a position edited by hand, or a Copy to pair)
const BADGE = { match: "matched", edited: "approximate", approx: "approximate", axis: "axis", stand: "approximate" };
const badgeOf = (saved) => BADGE[saved?.source] || "calibrated";
const savedHeads = () => (st?.heads || []).filter((h) => h.saved);

// v12 7.2: Back / Next on every step (the step tabs above still jump anywhere; a step's own Save / Solve
// buttons still move on when they've done their work)
function stepNav() {
  const i = STEPS.indexOf(step);
  const go = (j) => { step = STEPS[j]; render(); };
  return el("div", { class: "row wizard-nav cal-nav" },
    el("button", { type: "button", id: "cal-back", disabled: i <= 0, onclick: () => go(i - 1) }, t("cal.back")),
    el("span", { class: "spacer" }),
    el("button", { type: "button", id: "cal-skip", disabled: i >= STEPS.length - 1, title: t("cal.skip_step_tip"), onclick: () => go(i + 1) }, t("cal.skip_step")));
}

function $$steps() {
  const bar = $("#cal-steps");
  bar.replaceChildren(...STEPS.map((s, i) => el("button", {
    class: s === step ? "toggle on" : "toggle", "data-step": s, "aria-pressed": String(s === step),
    onclick: () => { step = s; render(); } }, `${i + 1}. ${t(`cal.step_${s}`)}`)));
}

// ---------------------------------------------------------------- 1. stage

function stageStep() {
  const w = el("input", { type: "number", step: "0.1", min: "0.5", id: "cal-width", value: st.stage?.width ?? 6 });
  const d = el("input", { type: "number", step: "0.1", min: "0.5", id: "cal-depth", value: st.stage?.depth ?? 4 });
  return el("div", {},
    el("p", { class: "muted", text: t("cal.stage_help") }),
    frame(st.stage?.width ?? 6, st.stage?.depth ?? 4, st.marks),
    el("div", { class: "row wrap" },
      el("label", { class: "ap-field" }, el("span", { text: t("cal.width") }), w),
      el("label", { class: "ap-field" }, el("span", { text: t("cal.depth") }), d),
      el("button", { class: "primary", onclick: async () => {
        if (await call("stage", { width: +w.value, depth: +d.value })) { step = "marks"; render(); }
      } }, t("cal.next"))));
}

// top view of the stage: origin front-centre, x across, y upstage (drawn up the screen)
function frame(w, d, marks, heads = {}, zones = []) {
  const pad = 0.6, W = w + 2 * pad, H = d + 2 * pad + 1.5;
  const X = (x) => x + w / 2 + pad, Y = (y) => d + pad - y;
  const kids = [
    svg("rect", { x: pad, y: pad, width: w, height: d, class: "cal-stage" }),
    svg("line", { x1: X(0), y1: Y(0) + 0.25, x2: X(0), y2: Y(0) - 0.25, class: "cal-origin" }),
    svg("text", { x: X(0), y: Y(0) + 0.55, class: "cal-label", "text-anchor": "middle" }, t("cal.front")),
  ];
  for (const z of zones) { // v9 E: room zones, drawn clipped to the picture (the audience runs off the bottom)
    const y0 = Math.max(z.y[0], -1.4), y1 = Math.min(z.y[1], d + pad);
    if (y1 <= y0) continue;
    kids.push(svg("rect", { x: X(z.x[0]), y: Y(y1), width: z.x[1] - z.x[0], height: y1 - y0, class: `cal-zone${z.black ? " black" : ""}`, "data-zone": z.name }),
      svg("text", { x: X(z.x[0]) + 0.1, y: Y(y1) + 0.35, class: "cal-label" }, z.name));
  }
  for (const [k, m] of Object.entries(marks || {})) {
    const kind = markKind(m, d);
    const cx = X(m[0]), cy = Y(m[1]);
    // v10: a wall mark is a square, a mark above the floor a triangle, both labelled with their height
    kids.push(kind === "wall" ? svg("rect", { x: cx - 0.12, y: cy - 0.12, width: 0.24, height: 0.24, class: "cal-mark wall", "data-mark": k })
      : kind === "up" ? svg("polygon", { points: `${cx},${cy - 0.16} ${cx + 0.14},${cy + 0.1} ${cx - 0.14},${cy + 0.1}`, class: "cal-mark up", "data-mark": k })
        : svg("circle", { cx, cy, r: 0.12, class: "cal-mark", "data-mark": k }),
    svg("text", { x: cx + 0.18, y: cy - 0.12, class: "cal-label" }, kind === "floor" ? k : `${k} ↑${(+m[2]).toFixed(1)} m`));
  }
  for (const [k, p] of Object.entries(heads)) {
    kids.push(svg("rect", { x: X(p.pos[0]) - 0.15, y: Y(p.pos[1]) - 0.15, width: 0.3, height: 0.3, class: "cal-head" }),
      svg("text", { x: X(p.pos[0]) + 0.2, y: Y(p.pos[1]) + 0.1, class: "cal-label" }, `${k} ${p.pos[2].toFixed(1)} m`));
  }
  return svg("svg", { class: "cal-frame", viewBox: `0 ${-0.5} ${W} ${H}`, role: "img", "aria-label": t("cal.frame_label") }, ...kids);
}

// ---------------------------------------------------------------- 2. marks

// floor, up (above the floor: ceiling, plumb line up from a floor mark) or wall (on the back wall, at or behind
// the stage depth)
function markKind(m, depth) {
  if (!(+m[2] > 0)) return "floor";
  return +m[1] >= depth - 0.01 ? "wall" : "up";
}

// v10: a small side view (from stage left: front to the back wall across, height up) so the heights read
function sideView(d, marks) {
  const list = Object.entries(marks || {});
  const back = Math.max(d, ...list.map(([, m]) => +m[1] || 0));
  const top = Math.max(3, ...list.map(([, m]) => (+m[2] || 0) + 0.5));
  const pad = 0.5, W = back + 2 * pad, H = top + 0.6;
  const X = (y) => y + pad, Y = (z) => top - z + 0.1;
  const kids = [
    svg("line", { x1: X(0), y1: Y(0), x2: X(back), y2: Y(0), class: "cal-floor" }),
    svg("line", { x1: X(d), y1: Y(0), x2: X(d), y2: Y(top), class: "cal-wall" }),
    svg("text", { x: X(0), y: Y(0) + 0.4, class: "cal-label", "text-anchor": "middle" }, t("cal.front")),
    svg("text", { x: X(d), y: Y(0) + 0.4, class: "cal-label", "text-anchor": "middle" }, t("cal.back_wall")),
  ];
  const spots = {}; // marks that line up from the side share one label
  for (const [k, m] of list) {
    const kind = markKind(m, d);
    kids.push(svg("circle", { cx: X(+m[1]), cy: Y(+m[2] || 0), r: 0.1, class: `cal-mark ${kind}`, "data-side": k }));
    (spots[`${(+m[1]).toFixed(2)}|${(+m[2] || 0).toFixed(2)}`] ||= { m, kind, names: [] }).names.push(k);
  }
  for (const { m, kind, names } of Object.values(spots)) {
    kids.push(svg("text", { x: X(+m[1]) + 0.15, y: Y(+m[2] || 0) - 0.1, class: "cal-label" },
      kind === "floor" ? names.join(", ") : `${names.join(", ")} ${(+m[2]).toFixed(1)} m`));
  }
  return svg("svg", { class: "cal-side", id: "cal-side", viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": t("cal.side_label") }, ...kids);
}

const marksDrawing = () => {
  const d = st.stage?.depth ?? 4;
  return [frame(st.stage?.width ?? 6, d, draftMarks()), sideView(d, draftMarks())];
};

// a free name: base, else base2, base3 ... (16 characters at most, as the app allows)
function freeName(base, taken) {
  for (let n = 1; ; n++) {
    const name = n === 1 ? base.slice(0, 16) : `${base.slice(0, 16 - String(n).length)}${n}`;
    if (!taken.has(name)) return name;
  }
}

const draftMarks = () => Object.fromEntries(draft.map((m) => [m.name, [m.x, m.y, m.z]]));
const dupNames = () => {
  const seen = {};
  for (const m of draft) seen[m.name.trim()] = (seen[m.name.trim()] || 0) + 1;
  return new Set(Object.keys(seen).filter((k) => seen[k] > 1));
};

// v10: typing in the table redraws only the drawing (the inputs keep focus); duplicate names block Save
function marksLive() {
  const box = $("#cal-marks-frame");
  if (box) box.replaceChildren(...marksDrawing());
  const dups = dupNames();
  document.querySelectorAll("#cal-body [data-mark-name]").forEach((inp) => {
    inp.classList.toggle("dup", dups.has(inp.value.trim()));
  });
  const warn = $("#cal-dup");
  if (warn) {
    warn.textContent = dups.size ? t("cal.dup_names", { names: [...dups].join(", ") }) : "";
    warn.classList.toggle("hidden", !dups.size);
  }
  const save = $("#cal-save-marks");
  if (save) save.disabled = dups.size > 0;
}

function marksStep() {
  draft ||= Object.entries(st.marks).map(([name, m]) => ({ name, x: m[0], y: m[1], z: m[2] }));
  const m5 = el("input", { type: "checkbox", id: "cal-m5" });
  const rows = draft.map((m, i) => el("tr", { "data-mark-row": String(i) },
    el("td", {}, el("input", { value: m.name, maxlength: "16", size: "4", "data-mark-name": String(i),
      oninput: (e) => { m.name = e.target.value; marksLive(); } })),
    ...["x", "y", "z"].map((k) => el("td", {}, el("input", { type: "number", step: "0.05", value: m[k], "data-mark-k": `${i}.${k}`,
      oninput: (e) => { m[k] = +e.target.value; marksLive(); } }))),
    el("td", {}, el("button", { "aria-label": t("cal.remove"), onclick: () => { draft.splice(i, 1); render(); } }, "×"))));
  const dups = dupNames();
  const out = el("div", {},
    el("p", { class: "muted", text: t("cal.marks_help") }),
    el("p", { class: "muted", text: t("cal.marks_reach_help") }),
    el("div", { id: "cal-marks-frame", class: "cal-drawings" }, ...marksDrawing()),
    el("div", { class: "row wrap" },
      el("button", { id: "cal-standard", onclick: async () => {
        draft = null;
        if (await call("marks", { standard: true, m5: m5.checked })) { step = "aim"; render(); }
      } }, t("cal.standard")),
      el("label", { class: "chip" }, m5, el("span", { text: t("cal.m5") }))),
    el("table", { class: "cal-marks" },
      el("thead", {}, el("tr", {}, ...["name", "x", "y", "z", ""].map((h) => el("th", { text: h ? t(`cal.col_${h}`) : "" })))),
      el("tbody", {}, ...rows)),
    el("p", { class: `warn${dups.size ? "" : " hidden"}`, id: "cal-dup", role: "alert",
      text: dups.size ? t("cal.dup_names", { names: [...dups].join(", ") }) : "" }),
    el("div", { class: "row wrap" },
      el("button", { onclick: () => { draft.push({ name: `M${draft.length + 1}`, x: 0, y: 1, z: 0 }); render(); } }, t("cal.add_mark"))),
    raisedMarks(),
    el("div", { class: "row wrap" },
      el("button", { class: "primary", id: "cal-save-marks", disabled: dups.size > 0, onclick: async () => {
        if (dupNames().size) return;
        if (await call("marks", { marks: draftMarks() })) { draft = null; step = "aim"; render(); }
      } }, t("cal.save_marks"))),
    st.can_refine ? el("p", { class: "muted", text: t("cal.refine_ok") }) : null);
  for (const inp of out.querySelectorAll("[data-mark-name]")) inp.classList.toggle("dup", dups.has(inp.value.trim()));
  return out;
}

// v10: marks off the floor without typing 3D by hand - above an existing mark (same x / y), or on the back wall
function raisedMarks() {
  const num = (id, key, label) => {
    const inp = el("input", { type: "number", step: "0.05", id, value: raised[key] ?? String(st.stage?.depth ?? 4),
      oninput: (e) => { raised[key] = e.target.value; } });
    return [inp, el("label", { class: "ap-field" }, el("span", { text: label }), inp)];
  };
  const of = el("select", { id: "cal-up-of", "aria-label": t("cal.up_of"), onchange: (e) => { raised.of = e.target.value; } },
    ...draft.filter((m) => m.name.trim()).map((m) => el("option", { value: m.name, text: m.name, selected: m.name === raised.of })));
  const [upH, upHf] = num("cal-up-h", "up", t("cal.height"));
  const [wx, wxf] = num("cal-wall-x", "x", t("cal.col_x"));
  const [wh, whf] = num("cal-wall-h", "h", t("cal.height"));
  const [wy, wyf] = num("cal-wall-y", "y", t("cal.wall_y"));
  const taken = () => new Set(draft.map((m) => m.name.trim()));
  return el("div", { class: "cal-raised" },
    el("div", { class: "row wrap" },
      el("b", { text: t("cal.above_mark") }),
      el("label", { class: "ap-field" }, el("span", { text: t("cal.up_of") }), of), upHf,
      el("button", { id: "cal-add-up", disabled: !of.options.length, onclick: () => {
        const base = draft.find((m) => m.name === of.value);
        if (!base || !(+upH.value > 0)) return toast(t("cal.height_bad"), true);
        draft.push({ name: freeName(`${base.name}-up`, taken()), x: base.x, y: base.y, z: +upH.value });
        render();
      } }, t("cal.add_above"))),
    el("div", { class: "row wrap" },
      el("b", { text: t("cal.on_wall") }), wxf, whf, wyf,
      el("button", { id: "cal-add-wall", onclick: () => {
        if (!(+wh.value > 0)) return toast(t("cal.height_bad"), true);
        const names = taken();
        let n = 1;
        while (names.has(`W${n}`)) n++;
        draft.push({ name: `W${n}`, x: +wx.value, y: +wy.value, z: +wh.value });
        render();
      } }, t("cal.add_wall"))));
}

// ---------------------------------------------------------------- 3. aim

function aimStep(action = "aim") {
  const heads = st.heads.map((h) => h.id);
  const marks = Object.keys(st.marks);
  if (!marks.length) return el("p", { class: "warn", text: t("cal.no_marks") });
  head ||= heads[0];
  mark = marks.includes(mark) ? mark : marks[0];
  const quick = action === "quick_aim";
  const aims = quick ? (st.quick?.aims || {}) : (st.aims || {});
  const skipped = quick ? {} : (st.skipped || {});
  const grid = el("table", { class: "cal-grid" },
    el("thead", {}, el("tr", {}, el("th"), ...marks.map((m) => el("th", { text: m })))),
    el("tbody", {}, ...heads.map((h) => el("tr", {}, el("th", { text: h }), ...marks.map((m) => {
      const done = !!aims[h]?.[m];
      const skip = !done && (skipped[h] || []).includes(m);
      const args = { head: h, mark: m };
      const label = done ? t("cal.cell_done", args) : skip ? t("cal.cell_skipped", args) : t("cal.cell_todo", args);
      return el("td", {}, el("button", {
        class: `cal-cell${done ? " done" : ""}${skip ? " skipped" : ""}${selected === `${h}|${m}` ? " on" : ""}`,
        "data-cell": `${h}|${m}`, "aria-label": label, title: skip ? label : null,
        onclick: () => pick(h, m, quick) }, done ? "✓" : skip ? t("cal.skipped") : "·"));
    })))));
  const p = pos[head] || [0.5, 0.5];
  const dot = el("div", { class: "pt", style: `left:${p[0] * 100}%;top:${(1 - p[1]) * 100}%` });
  const area = el("div", { class: "area", id: "cal-pad", tabindex: "0", role: "slider",
    "aria-label": t("cal.pad_label", { head, mark }) }, dot);
  padEvents(area, dot);
  const fineBtn = el("button", { class: fine ? "toggle on" : "toggle", "aria-pressed": String(fine),
    onclick: () => { fine = !fine; render(); } }, t("heads.fine"));
  const fx = st.heads.find((h) => h.id === head);
  return el("div", {},
    el("p", { class: "muted", text: t(action === "quick_aim" ? "cal.quick_help" : "cal.aim_help") }),
    fx && !fx.fine ? el("p", { class: "warn", text: t("cal.no_fine", { head }) }) : null,
    grid,
    el("div", { class: "pad cal-pad" },
      el("div", { class: "head-row" }, el("b", { text: `${head} → ${mark}` }), fineBtn,
        el("span", { class: "muted", id: "cal-pos", text: `${(p[0] * 100).toFixed(2)} % / ${(p[1] * 100).toFixed(2)} %` })),
      area,
      head ? padReadout({ fid: head, send: (pan, tilt) => padSend?.([pan, tilt], true), disabled: () => !!live.state?.gig_lock, onState }) : null),
    el("div", { class: "row wrap" },
      el("button", { class: "primary", id: "cal-aim", onclick: async () => {
        if (await call(action, { fixture: head, mark })) next(heads, marks, aims, skipped, quick);
      } }, t("cal.aim_here")),
      action === "aim" ? el("button", { onclick: () => call("skip", { fixture: head, mark }) }, t("cal.skip")) : null,
      action === "aim" ? el("button", { class: "primary", onclick: () => { step = "solve"; call("solve"); } }, t("cal.to_solve")) : null));
}

// v10: picking a cell sends every head with a saved aim at that mark to it, lit (the app does it in one go);
// the picked head goes to its own aim if it has one, else where it last was, and is the one the pad moves
// selects run one after another, and a cell shows as picked only once the app has moved the heads (so a pad
// drag or Aim here never races an earlier select that is still on its way)
let selQ = Promise.resolve();
let selected = null; // "head|mark" the app has confirmed
let picks = 0; // only the latest pick's answer counts

function pick(h, m, quick = false) {
  head = h;
  mark = m;
  selected = null;
  const n = ++picks;
  selQ = selQ.then(() => (n === picks ? call("select", { fixture: h, mark: m, ...(quick ? { quick: true } : {}),
    ...(pos[h] ? { pan: pos[h][0], tilt: pos[h][1] } : {}) }) : null)).then((r) => {
    if (r && n === picks) { selected = `${h}|${m}`; render(); }
  });
}

function next(heads, marks, aims, skipped = {}, quick = false) {
  // the next mark this head hasn't aimed at (or skipped), else the next head
  const todo = marks.find((m) => !aims[head]?.[m] && !(skipped[head] || []).includes(m) && m !== mark);
  if (todo) { pick(head, todo, quick); return; }
  const h = heads[heads.indexOf(head) + 1];
  if (h) pick(h, marks[0], quick);
}

function padEvents(area, dot) {
  let start = null, last = 0;
  const send = (p, force = false) => {
    pos[head] = p;
    dot.style.left = `${p[0] * 100}%`;
    dot.style.top = `${(1 - p[1]) * 100}%`;
    const out = $("#cal-pos");
    if (out) out.textContent = `${(p[0] * 100).toFixed(2)} % / ${(p[1] * 100).toFixed(2)} %`;
    const now = performance.now();
    if (!force && now - last < 40) return;
    last = now;
    cmd("position", { fixture: head, pan: p[0], tilt: p[1] });
  };
  padSend = send;
  const at = (ev) => {
    const r = area.getBoundingClientRect();
    let pan = (ev.clientX - r.left) / r.width, tilt = 1 - (ev.clientY - r.top) / r.height;
    if (fine && start) { // a tenth of the movement from where the drag began
      pan = start.p[0] + (pan - start.x) / 10;
      tilt = start.p[1] + (tilt - start.y) / 10;
    }
    return [clamp01(pan), clamp01(tilt)];
  };
  area.addEventListener("pointerdown", (ev) => {
    area.setPointerCapture(ev.pointerId);
    const r = area.getBoundingClientRect();
    start = { x: (ev.clientX - r.left) / r.width, y: 1 - (ev.clientY - r.top) / r.height, p: pos[head] || [0.5, 0.5] };
    if (!fine) send(at(ev));
  });
  area.addEventListener("pointermove", (ev) => { if (start) send(at(ev)); });
  area.addEventListener("pointerup", (ev) => { if (start) send(at(ev), true); start = null; });
  area.addEventListener("keydown", (ev) => { // arrow keys nudge (Shift = finer)
    const k = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }[ev.key];
    if (!k) return;
    ev.preventDefault();
    const stepSize = ev.shiftKey ? 1 / 65535 * 4 : (fine ? 0.0005 : 0.003);
    const p = pos[head] || [0.5, 0.5];
    send([clamp01(p[0] + k[0] * stepSize), clamp01(p[1] + k[1] * stepSize)], true);
  });
}

// ---------------------------------------------------------------- 4. solve, check, save

function solveStep() {
  const solved = st.solved || {};
  const poses = Object.fromEntries(Object.entries(solved).filter(([, r]) => r.pose).map(([k, r]) => [k, r.pose]));
  for (const h of st.heads) if (!poses[h.id] && h.saved) poses[h.id] = h.saved;
  const rows = Object.entries(solved).map(([fid, r]) => r.error
    ? el("div", { class: "cal-result warn", "data-head": fid }, el("b", { text: fid }), " ", r.error)
    : el("div", { class: "cal-result", "data-head": fid },
      el("b", { text: fid }), " ",
      el("span", { text: t("cal.result", { mount: t(`cal.mount_${r.mount}`), cm: r.error_cm, n: r.marks_used }) }),
      r.refined ? el("span", { class: "muted", text: ` ${t("cal.refined")}` }) : null,
      el("div", { class: "row wrap" }, ...Object.entries(r.marks).map(([m, cm]) => {
        const bad = r.flagged.includes(m);
        return el("button", { class: bad ? "cal-mark-err bad" : "cal-mark-err",
          title: bad ? t("cal.reaim_tip") : "", onclick: () => { step = "aim"; pick(fid, m); } },
        `${m}: ${cm} cm${bad ? ` · ${t("cal.reaim")}` : ""}`);
      })),
      ...r.warnings.map((w) => el("p", { class: "muted", text: w }))));
  const mounts = st.heads.filter((h) => !h.saved && !solved[h.id]?.pose).map((h) => el("label", { class: "ap-field" },
    el("span", { text: t("cal.mount_manual", { head: h.id }) }),
    el("select", { "data-mount": h.id, onchange: (e) => call("mount", { fixture: h.id, mount: e.target.value }) },
      ...["", "upright", "hung", "side_l", "side_r"].map((m) => el("option", { value: m, selected: (st.manual_mount?.[h.id] || "") === m,
        text: m ? t(`cal.mount_${m}`) : t("cal.mount_unknown") })))));
  const marks = Object.keys(st.marks);
  const chk = el("select", { id: "cal-check-mark" }, ...marks.map((m) => el("option", { value: m, text: m })));
  return el("div", {},
    el("div", { class: "row wrap" },
      el("button", { class: "primary", id: "cal-solve", onclick: () => call("solve") }, t("cal.solve"))),
    ...rows,
    // v14: how each saved head was set: the wizard (Calibrated), a beam match from the 3D window (Matched), or a
    // position edited by hand since (Approximate until matched again)
    el("div", { class: "row wrap", id: "cal-badges" }, ...st.heads.filter((h) => h.saved).map((h) => {
      const b = badgeOf(h.saved);
      return el("span", { class: "badge", "data-badge": b, "data-head": h.id, text: `${h.id}: ${t("match.badge_" + b)}` });
    })),
    mounts.length ? el("div", { class: "row wrap" }, ...mounts) : null,
    frame(st.stage?.width ?? 6, st.stage?.depth ?? 4, st.marks, poses),
    el("div", { class: "row wrap" },
      el("span", { text: t("cal.check") }), chk,
      el("button", { onclick: () => call("check", { mark: chk.value }) }, t("cal.check_go")),
      el("button", { class: "primary", id: "cal-save", disabled: !Object.values(solved).some((r) => r.pose),
        onclick: async () => { if (await call("save")) toast(t("cal.saved")); } }, t("common.save"))));
}

// ---------------------------------------------------------------- stage points

async function pointAction(action, args) {
  try {
    const r = await api("POST", "/api/store/point", { action, ...args });
    toast(r.spread_cm !== undefined ? t("cal.converted", { at: r.at.join(", "), cm: r.spread_cm }) : t("cal.point_saved", { at: r.at.join(", ") }));
    await call("status");
  } catch (e) {
    toast(e.message, true);
  }
}

function pointsStep() {
  const calibrated = st.heads.filter((h) => h.saved).map((h) => h.id);
  if (!calibrated.length) return el("p", { class: "warn", text: t("cal.points_need") });
  const list = el("table", { class: "cal-points" }, el("tbody", {}, ...st.points.map((p) => el("tr", { "data-point": p.name },
    el("th", { text: p.name }),
    el("td", { text: p.at ? t("cal.point_at", { at: p.at.join(", ") }) : t("cal.point_heads") }),
    el("td", {}, p.heads.length ? el("button", { "data-convert": p.name, onclick: () => pointAction("convert", { name: p.name }) },
      t(p.at ? "cal.reconvert" : "cal.convert")) : null)))));
  head = calibrated.includes(head) ? head : calibrated[0];
  const pick = el("select", { id: "cal-beam-head", onchange: (e) => { head = e.target.value; call("select", { fixture: head }); } },
    ...calibrated.map((h) => el("option", { value: h, selected: h === head, text: h })));
  const p = pos[head] || [0.5, 0.5];
  const dot = el("div", { class: "pt", style: `left:${p[0] * 100}%;top:${(1 - p[1]) * 100}%` });
  const area = el("div", { class: "area", id: "cal-pad", tabindex: "0", role: "slider", "aria-label": t("cal.beam_pad", { head }) }, dot);
  padEvents(area, dot);
  const name = el("input", { id: "cal-point-name", maxlength: "40", placeholder: t("cal.point_name") });
  const height = el("input", { id: "cal-point-height", type: "number", step: "0.1", value: "0" });
  return el("div", {},
    el("p", { class: "muted", text: t("cal.points_help") }),
    list,
    el("h3", { text: t("cal.from_beam") }),
    el("div", { class: "row wrap" }, pick,
      el("button", { onclick: () => call("select", { fixture: head }) }, t("cal.light_head"))),
    el("div", { class: "pad cal-pad" }, el("div", { class: "head-row" }, el("b", { text: head }),
      el("span", { class: "muted", id: "cal-pos", text: `${(p[0] * 100).toFixed(2)} % / ${(p[1] * 100).toFixed(2)} %` })), area),
    el("div", { class: "row wrap" }, name,
      el("label", { class: "ap-field" }, el("span", { text: t("cal.height") }), height),
      el("button", { class: "primary", id: "cal-from-beam", onclick: () => {
        if (!/^[a-z0-9][a-z0-9_-]{0,39}$/.test(name.value)) return toast(t("cal.point_name_bad"), true);
        pointAction("from_beam", { name: name.value, fixture: head, height: +height.value });
      } }, t("cal.save_point"))));
}

// ---------------------------------------------------------------- room zones and safe park (v9 E)

// v10: drawn and edited with the shared zone editor (zoneedit.js), in metres on the stage drawing. Its parts
// (toolbar, drawing, zone list) are kept between renders so a save never takes the focus away.
let rz = null; // {ed, toolbar, wrap, overlay, panel, frame}
let rzSig = "";

function roomEditor() {
  if (rz) return rz;
  const toolbar = el("div", { class: "row wrap zone-tools", id: "room-zone-tools" });
  const overlay = svg("svg", { class: "zones room-zones", "aria-hidden": "true" });
  const wrap = el("div", { class: "cal-zone-wrap", "data-room-zones": "" }, overlay);
  const panel = el("div", { class: "zone-side", "data-zone-side": "room" });
  const ed = createZoneEditor({
    kind: "room", toolbar, locked: () => !!live.state?.gig_lock,
    save: async (changed) => {
      st = await api("POST", "/api/calibration", { action: "room_zones", zones: changed.room, note: t("cal.zones_note") });
      return st;
    },
    reload: () => call("status"),
  });
  rz = { ed, toolbar, wrap, overlay, panel, frame: null };
  ed.surface("room", { area: wrap, overlay, panel, labels: true,
    fromEvent: (ev) => mapRoom().from(ev), toLocal: (x, y) => mapRoom().to(x, y) });
  return rz;
}

function mapRoom() { // metres <-> px on the stage drawing (frame(): viewBox 0 -0.5 W H, no letterbox: height auto)
  const w = st.stage?.width ?? 6, d = st.stage?.depth ?? 4, pad = 0.6, W = w + 2 * pad, H = d + 2 * pad + 1.5;
  const r = rz.wrap.getBoundingClientRect(), cw = rz.wrap.clientWidth || 1, ch = rz.wrap.clientHeight || 1;
  return {
    to: (x, y) => [((x + w / 2 + pad) / W) * cw, ((d + pad - y + 0.5) / H) * ch],
    from: (ev) => [((ev.clientX - r.left) / r.width) * W - w / 2 - pad, d + pad + 0.5 - ((ev.clientY - r.top) / r.height) * H],
  };
}

function zonesStep() {
  const w = st.stage?.width ?? 6, d = st.stage?.depth ?? 4;
  const r = roomEditor();
  const fr = frame(w, d, st.marks, {});
  if (r.frame) r.frame.replaceWith(fr); else r.wrap.prepend(fr);
  r.frame = fr;
  const sig = JSON.stringify(st.room_zones || []);
  if (sig !== rzSig && !r.ed.dirty()) { rzSig = sig; r.ed.load({ room: st.room_zones || [] }); }
  requestAnimationFrame(() => r.ed.draw()); // once the drawing has its size
  const park = el("input", { type: "checkbox", id: "cal-safe-park", checked: !!st.safe_park,
    onchange: (e) => call("safe_park", { on: e.target.checked }) });
  return el("div", {},
    el("p", { class: "muted", text: t("cal.zones_help") }),
    r.toolbar,
    el("div", { class: "zone-edit-row" }, r.wrap, r.panel),
    el("div", { class: "row wrap" },
      el("button", { id: "cal-audience", onclick: () => call("room_zone", { zone: {
        name: t("cal.audience_name"), x: [-(w / 2 + 2), w / 2 + 2], y: [-10, 0], z: [1.0, 2.0] } }) }, t("cal.add_audience"))),
    el("label", { class: "chip" }, park, el("span", { text: t("cal.safe_park") })),
    st.heads.some((h) => !h.saved) ? el("p", { class: "warn", text: t("cal.zones_uncal") }) : null);
}

// ---------------------------------------------------------------- quick re-cal

function quickStep() {
  if (!st.heads.some((h) => h.saved)) return el("p", { class: "warn", text: t("cal.quick_needs") });
  const r = st.quick?.result;
  return el("div", {},
    aimStep("quick_aim"),
    el("div", { class: "row wrap" },
      el("button", { id: "cal-quick-solve", onclick: () => call("quick_solve") }, t("cal.solve")),
      r ? el("span", { text: t("cal.quick_result", { x: r.moved.x, y: r.moved.y, turn: r.moved.turn, cm: r.error_cm }) }) : null,
      r ? el("button", { class: "primary", onclick: async () => { if (await call("quick_save")) toast(t("cal.saved")); } }, t("common.save")) : null));
}

export function init() {
  $("#cal-open")?.addEventListener("click", open);
  $("#cal-close")?.addEventListener("click", close);
  $("#cal-clear-all")?.addEventListener("click", () => clearCalibration("all", () => call("status"))); // v22
}
