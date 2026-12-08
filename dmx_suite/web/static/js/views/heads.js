// Heads page: aim moving heads with a drag pad (fine mode for small moves) and store where they
// point as named head points for this rig (v3.1), with a description, tags and a rough stage place.
// Focus mode steps through the heads one at a time for a point; the re-focus walk goes through
// every point, head by head, at load-in.
// v8: big pads; pan / tilt limit sliders under each (an arrow sends the head to that limit); saved points
// as crosshairs on the pad. Pad layers, bottom to top: out-of-limits shading, v7 zones, crosshairs, the
// live dot (v9 adds its own layers above).
// v26 C2 (#89): the page is for live control. Compact head cards in a grid with a state chip (Show / Held by you /
// Limited) and Release, mount · status read-only (set up in 3D), room directions round the pad, "Beam is near",
// Go to point buttons, the labelled Coarse / Fine / Angle readout, Clear and Calibrate under ⋯, and a group toolbar
// (All to, Fan, Converge, Mirror pairs, Release all, Zones). The extent sliders are unchanged.
import { api, attempt, cmd, get, holdToast, toast } from "../api.js";
import { $, el, svg } from "../dom.js";
import { clearCalibration } from "../clearcal.js";
import { applyFlip, flipped, miniView, up, updateMini } from "../headmount.js";
import { beam } from "../stagegeo.js";
import { t } from "../i18n.js";
import { onShow } from "../nav.js";
import { open3d } from "../open3d.js";
import { padReadout } from "../padreadout.js";
import { live, onCatalogue, onState, refreshCatalogue } from "../state.js";
import { createZoneEditor, inside as zoneInside } from "../zoneedit.js";

let points = [];
// v7 exclusion zones, edited with the v10 zone editor (zoneedit.js): per head, in % of pan / tilt
let zed = null; // the zone editor
let zoning = false; // Zones mode: the pads edit zones instead of aiming
let built = ""; // v10: what the pads were built for (a catalogue refresh after a zone save keeps them)
let focus = null; // {point, heads: [...], i, walk: [points...]}
let fine = false;
const NAME = /^[a-z0-9][a-z0-9_-]{0,39}$/;
let limits = {}; // v8: head id -> {pan: [lo, hi], tilt: [lo, hi]} 0-1 (the rig's head_limits)
let sel = null; // v8: the selected slider arrow {fid, axis, end} or crosshair {fid, point}, for arrow keys
const locked = () => !!live.state?.gig_lock;
const running = () => !!live.state?.autopilot?.on || live.state?.now?.mode === "show";
const clamp01 = (v) => Math.min(1, Math.max(0, v));
const axisName = (axis) => (axis === "pan" ? t("heads.limit_pan") : t("heads.limit_tilt"));
let lastLock = null;
let xhHeld = null; // the head whose crosshair is being dragged: a redraw would drop the drag (CI: a late points load)
let xhStale = false; // a redraw skipped while dragging: do it on release

function degrees(fx, axis, v) {
  const range = fx[axis + "_range"];
  return range ? ` ${Math.round(v * range)}°` : "";
}

function buildCatalogue(cat) {
  const heads = $("#heads");
  limits = Object.fromEntries(Object.entries(cat.head_limits || {}).map(([k, v]) => [k, { pan: [...v.pan], tilt: [...v.tilt] }]));
  const sig = JSON.stringify([cat.fixtures.filter((x) => x.moves).map((x) => [x.id, x.type_key, x.pan_range, x.tilt_range, flipped(x.id)]),
    cat.stage?.heads || null]);
  if (sig === built && heads.childElementCount) { // same heads: keep the pads (a zone or limit save mid-edit)
    for (const fx of cat.fixtures.filter((x) => x.moves)) limits[fx.id] ||= { pan: [0, 1], tilt: [0, 1] };
    drawLimits();
    drawCrosshairs();
    return;
  }
  built = sig;
  heads.replaceChildren();
  for (const fx of cat.fixtures.filter((x) => x.moves)) {
    limits[fx.id] ||= { pan: [0, 1], tilt: [0, 1] };
    const pt = el("div", { class: "pt" });
    // layers, bottom to top: out-of-limits shading, zones, crosshairs, the live dot
    const lsvg = svg("svg", { class: "limits", viewBox: "0 0 100 100", preserveAspectRatio: "none", "aria-hidden": "true" });
    const zsvg = svg("svg", { class: "zones", "aria-hidden": "true" }); // v10: drawn in px by the zone editor
    const xh = el("div", { class: "crosshairs" });
    const area = el("div", { class: "area", role: "slider", "aria-label": t("heads.pad_label", { id: fx.id }) }, lsvg, zsvg, xh, pt);
    const status = el("span", { class: "muted head-status" });
    const side = el("div", { class: "zone-side", "data-zone-side": fx.id }); // v10: the head's zone list beside the pad
    heads.append(el("div", { class: "pad head-card", "data-pad": fx.id },
      el("div", { class: "head-row" }, el("b", { text: fx.id }), status, el("span", { class: "head-meta", text: headMeta(cat, fx.id) }),
        el("span", { class: "grow" }), miniView(fx.id), // v9: top / side view
        el("span", { class: "state-chip", "data-state": "show", text: t("heads.state_show") }),
        el("button", { "data-release": fx.id, hidden: true, onclick: () => cmd("position", { fixture: fx.id, release: true }) }, t("heads.release")),
        moreMenu(fx)),
      el("div", { class: "pad-body" }, el("div", { class: "pad-main" }, padFrame(fx, area), padInfo(fx), rangeSlider(fx, "pan"), rangeSlider(fx, "tilt"),
        padReadout({ fid: fx.id, onState, table: true, angle: (axis, ro) => angleText(fx, axis, ro) })), side))); // v22 readout, v26 labelled
    zoneSurface(fx, area, zsvg, side);
    applyFlip(area, fx.id); // v9: a hung head's pad is upside down, so up on the pad is up as for the others
    let dragging = false, last = 0, start = null;
    const send = (ev, force = false) => {
      const now = performance.now();
      if (!force && now - last < 40) return; // at most 25 a second
      last = now;
      const r = area.getBoundingClientRect();
      let pan = (ev.clientX - r.left) / r.width, tilt = up(area, ev);
      if (fine && start) { // fine: a tenth of the movement from where the drag began
        pan = start.pan + (pan - start.x) / 10;
        tilt = start.tilt + (tilt - start.y) / 10;
      }
      const lim = limits[fx.id]; // the head can't be dragged outside its limits (the output clamps anyway, rule 8)
      cmd("position", { fixture: fx.id, pan: Math.min(lim.pan[1], Math.max(lim.pan[0], pan)),
                        tilt: Math.min(lim.tilt[1], Math.max(lim.tilt[0], tilt)) });
    };
    area.addEventListener("pointerdown", (ev) => {
      if (zoning || ev.target.closest(".xh")) return; // Zones mode: drawing, not aiming; a crosshair has its own
      dragging = true;
      area.setPointerCapture(ev.pointerId);
      const r = area.getBoundingClientRect();
      const f = live.state.fixtures.find((x) => x.id === fx.id) || { pan: 0.5, tilt: 0.5 };
      start = { x: (ev.clientX - r.left) / r.width, y: up(area, ev), pan: f.pan, tilt: f.tilt };
      if (!fine) send(ev, true);
    });
    area.addEventListener("pointermove", (ev) => dragging && send(ev));
    area.addEventListener("pointerup", (ev) => { if (dragging) send(ev, true); dragging = false; });
  }
  drawLimits();
  drawCrosshairs();
}

// ---------------------------------------------------------------- v26 card parts

const poseOf = (fid) => live.cat?.stage?.heads?.[fid] || null;
const MOUNT_WORD = { upright: "heads.mount_upright", hung: "heads.mount_hung", side_l: "heads.mount_side", side_r: "heads.mount_side" };

function headMeta(cat, fid) { // "Upright · Approximate" (read-only: set up in 3D)
  const info = cat.head_info?.[fid] || {};
  return [info.mount ? t(MOUNT_WORD[info.mount] || "heads.mount_upright") : t("heads.mount_unknown"),
    t("heads.badge_" + (info.badge || "not_set"))].join(" · ");
}

// Clear calibration and Calibrate live under ⋯ (Clear has the v22 confirm and Undo)
function moreMenu(fx) {
  const menu = el("div", { class: "more-menu", role: "menu", hidden: true },
    el("button", { role: "menuitem", class: "clear-pose danger-text", "data-clear": fx.id, title: t("clear.tip"),
      onclick: () => { menu.hidden = true; return locked() ? toast(t("clear.gig_lock"), true) : clearCalibration([fx.id], refreshCatalogue); } },
    t("heads.more_clear")),
    el("button", { role: "menuitem", "data-calibrate": fx.id, onclick: () => { menu.hidden = true; open3d("1", { setup: "heads", head: fx.id }); } },
      t("heads.more_calibrate")));
  const btn = el("button", { class: "more", "data-more": fx.id, "aria-haspopup": "menu", "aria-label": t("heads.more_label", { id: fx.id }),
    onclick: (ev) => { ev.stopPropagation(); menu.hidden = !menu.hidden; btn.setAttribute("aria-expanded", String(!menu.hidden)); } }, "⋯");
  document.addEventListener("click", (ev) => { if (!menu.hidden && !menu.contains(ev.target)) menu.hidden = true; });
  return el("span", { class: "more-wrap" }, btn, menu);
}

// the pad in room directions: up, the audience at the bottom, and stage L / R from the head's pose
function padFrame(fx, area) {
  const lab = (dir, text) => el("span", { class: "dir", "data-dir": dir, "aria-hidden": "true", text });
  const kids = [area, lab("up", t("heads.dir_up")), lab("down", t("heads.dir_audience"))];
  const pose = poseOf(fx.id);
  if (pose) {
    const tz = pose.tilt_zero ?? 0.5; // a tilt that brings the beam down (the other side of tilt zero goes up)
    const tl = [tz + 0.2, tz - 0.2].sort((a, b) => beam(pose, 0.5, a)[2] - beam(pose, 0.5, b)[2])[0];
    const d = beam(pose, 0.6, tl)[0] - beam(pose, 0.4, tl)[0]; // +x is stage left
    if (Math.abs(d) > 1e-3) kids.push(lab("left", t(d > 0 ? "heads.dir_stage_r" : "heads.dir_stage_l")),
      lab("right", t(d > 0 ? "heads.dir_stage_l" : "heads.dir_stage_r")));
  }
  return el("div", { class: "pad-frame" }, ...kids);
}

function padInfo(fx) {
  return el("div", { class: "pad-info row wrap" },
    el("span", { class: "beam-near muted", "data-near": fx.id, text: t("heads.beam_near", { point: "—" }) }),
    el("span", { class: "goto row wrap", "data-goto-for": fx.id }));
}

// Go to: the points that hold this head (show-wide stage points arrive with v26 Part B)
function drawGoto() {
  for (const box of document.querySelectorAll("#heads [data-goto-for]")) {
    const fid = box.dataset.gotoFor;
    box.replaceChildren(el("span", { class: "muted", text: t("heads.go_to") }),
      ...points.map((p) => [p, pointFor(p, fid)]).filter(([, x]) => x).map(([p, { v }]) =>
        el("button", { class: "mini chip-btn", "data-goto": p.name, onclick: () => cmd("position", { fixture: fid, pan: v.pan, tilt: v.tilt }) }, p.name)));
  }
  const sel = $("#heads-all-to");
  if (sel && !sel.matches(":focus")) {
    const was = sel.value;
    sel.replaceChildren(...points.map((p) => el("option", { value: p.name, selected: p.name === was || undefined }, p.name)));
  }
}

// the nearest stage point (metres) to a head's beam, for heads with a pose
function nearest(fid, pan, tilt) {
  const pose = poseOf(fid), pts = live.cat?.stage?.points || {};
  if (!pose) return null;
  const d = beam(pose, pan, tilt);
  let best = null;
  for (const [name, at] of Object.entries(pts)) {
    if (!at) continue;
    const v = [at[0] - pose.pos[0], at[1] - pose.pos[1], at[2] - pose.pos[2]];
    const s = v[0] * d[0] + v[1] * d[1] + v[2] * d[2];
    if (s <= 0) continue; // behind the head
    const off = Math.hypot(v[0] - d[0] * s, v[1] - d[1] * s, v[2] - d[2] * s);
    if (off <= 1.5 && (!best || off < best.off)) best = { name, off };
  }
  return best?.name || null;
}

// the live angle: from the front (pan, + towards stage left) and below level (tilt) on a head with a pose
function angleText(fx, axis, ro) {
  const pose = poseOf(fx.id);
  if (!pose || !ro.out) return `${ro.deg[axis] > 0 ? "+" : ""}${ro.deg[axis]}°`;
  const d = beam(pose, ro.out.pan, ro.out.tilt);
  if (axis === "pan") {
    const a = Math.round(Math.atan2(d[0], -d[1]) * 180 / Math.PI);
    return t("heads.angle_front", { deg: `${a > 0 ? "+" : ""}${a}` });
  }
  return t("heads.angle_down", { deg: Math.round(Math.asin(Math.max(-1, Math.min(1, -d[2]))) * 180 / Math.PI) });
}

// ---------------------------------------------------------------- v26 group toolbar

const headIds = () => movingHeads().map((f) => f.id)
  .sort((a, b) => (live.cat.layout?.[a]?.x ?? 0) - (live.cat.layout?.[b]?.x ?? 0) || a.localeCompare(b)); // stage left to right
const mid = (fid, axis) => { const l = limits[fid]?.[axis] || [0, 1]; return (l[0] + l[1]) / 2; };

function fan() {
  const ids = headIds(), n = ids.length;
  ids.forEach((fid, i) => {
    const l = limits[fid]?.pan || [0, 1], f = liveOf(fid);
    const at = n > 1 ? 0.2 + (0.6 * i) / (n - 1) : 0.5; // the middle 60 % of each head's pan extent
    cmd("position", { fixture: fid, pan: l[0] + (l[1] - l[0]) * at, tilt: f.tilt });
  });
}

async function converge() {
  const ids = headIds();
  const posed = ids.filter((fid) => poseOf(fid));
  const st = live.cat?.stage;
  if (posed.length && st && !locked()) {
    await attempt(() => api("POST", "/api/aim", { fixtures: posed, x: 0, y: st.depth / 2, z: 1 }));
  }
  const rest = ids.filter((fid) => !posed.includes(fid) || locked());
  if (!rest.length) return;
  const f = liveOf(rest[0]);
  for (const fid of rest) cmd("position", { fixture: fid, pan: f.pan, tilt: f.tilt });
}

function mirrorPairs() {
  const ids = headIds();
  for (let i = 0; i + 1 < ids.length; i += 2) {
    const a = liveOf(ids[i]);
    const m = mid(ids[i + 1], "pan");
    cmd("position", { fixture: ids[i + 1], pan: clamp01(2 * m - (a.pan - mid(ids[i], "pan") + m)), tilt: a.tilt });
  }
}

function allTo() {
  const p = points.find((x) => x.name === $("#heads-all-to").value);
  if (p) for (const fid of headIds()) { const at = pointFor(p, fid); if (at) cmd("position", { fixture: fid, pan: at.v.pan, tilt: at.v.tilt }); }
}

// ---------------------------------------------------------------- v8 limit sliders

const liveOf = (fid) => live.state?.fixtures?.find((x) => x.id === fid) || { pan: 0.5, tilt: 0.5 };

function rangeLabel(fx, axis) {
  const [lo, hi] = limits[fx.id][axis], range = fx[axis + "_range"];
  const deg = range ? ` · ${t("heads.extent_deg", { lo: Math.round(lo * range), hi: Math.round(hi * range), range: Math.round(range) })}` : "";
  // v26: no tilt limit and no room zone: nothing keeps this head's beam out of the audience
  const open = axis === "tilt" && lo <= 0 && hi >= 1 && !(live.cat?.stage?.room_zones || []).length ? ` · ${t("heads.no_audience_limit")}` : "";
  return `${axisName(axis)} ${Math.round(lo * 1000) / 10}–${Math.round(hi * 1000) / 10} %${deg}${open}`;
}

// two arrows (min / max) on a track; drag or click an arrow and the head goes to that limit
function rangeSlider(fx, axis) {
  const label = el("span", { class: "muted range-label" });
  const fill = el("div", { class: "fill" });
  const arrows = [0, 1].map((end) => el("button", { type: "button", class: "arrow", role: "slider", "data-end": String(end),
    "aria-label": t(end ? "heads.limit_max" : "heads.limit_min", { axis: axisName(axis), id: fx.id }),
    "aria-valuemin": "0", "aria-valuemax": "100" }, end ? "◀" : "▶"));
  const track = el("div", { class: "track" }, fill, ...arrows);
  const wrap = el("div", { class: "range", "data-axis": axis }, label, track);
  const show = () => {
    const [lo, hi] = limits[fx.id][axis];
    fill.style.left = lo * 100 + "%";
    fill.style.width = (hi - lo) * 100 + "%";
    arrows.forEach((a, i) => { const v = [lo, hi][i]; a.style.left = v * 100 + "%"; a.setAttribute("aria-valuenow", String(Math.round(v * 100))); });
    label.textContent = rangeLabel(fx, axis);
    arrows.forEach((a) => (a.disabled = locked()));
  };
  wrap.show = show;
  const go = (end) => { // the head to this limit, the other axis where it is
    const f = liveOf(fx.id), v = limits[fx.id][axis][end];
    cmd("position", { fixture: fx.id, pan: axis === "pan" ? v : f.pan, tilt: axis === "tilt" ? v : f.tilt });
  };
  const set = (end, v) => {
    const cur = limits[fx.id][axis], gap = 0.01;
    cur[end] = end ? Math.max(cur[0] + gap, clamp01(v)) : Math.min(cur[1] - gap, clamp01(v));
    show();
    drawLimits(fx.id);
    drawCrosshairs(fx.id);
    go(end);
  };
  arrows.forEach((a, end) => {
    let drag = false;
    a.addEventListener("pointerdown", (ev) => {
      if (locked()) return;
      ev.preventDefault();
      drag = true;
      a.setPointerCapture(ev.pointerId);
      a.focus();
      sel = { fid: fx.id, axis, end };
      go(end);
    });
    a.addEventListener("pointermove", (ev) => {
      if (!drag) return;
      const r = track.getBoundingClientRect();
      set(end, (ev.clientX - r.left) / r.width);
    });
    a.addEventListener("pointerup", () => { if (drag) { drag = false; saveLimits(fx.id); } });
    a.addEventListener("focus", () => { sel = { fid: fx.id, axis, end }; });
    a.addEventListener("keydown", (ev) => {
      const k = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[ev.key];
      if (!k || locked()) return;
      ev.preventDefault();
      set(end, limits[fx.id][axis][end] + k * (ev.shiftKey ? 0.001 : 0.01)); // Shift = fine
      saveSoon(fx.id);
    });
  });
  show();
  return wrap;
}

let saveTimer = null;
function saveSoon(fid) { clearTimeout(saveTimer); saveTimer = setTimeout(() => saveLimits(fid), 500); }

async function saveLimits(fid) {
  const lim = limits[fid], p = (v) => Math.round(v * 10000) / 100;
  const r = await attempt(() => api("POST", "/api/store/head_limits", { fixture: fid, pan: lim.pan.map(p), tilt: lim.tilt.map(p) }),
    t("heads.limits_saved", { id: fid }));
  if (!r) await refreshCatalogue(); // refused (gig lock): back to what the rig has
}

// shade everything outside the limits on the pad (pan left to right, tilt bottom to top)
function drawLimits(only = null) {
  // redraw-ok: SVG limit shading inside the pads (#71)
  for (const pad of document.querySelectorAll("#heads [data-pad]")) {
    const fid = pad.dataset.pad;
    if (only && fid !== only) continue;
    const lim = limits[fid];
    if (!lim) continue;
    const [p0, p1] = lim.pan.map((v) => v * 100), [t0, t1] = lim.tilt.map((v) => v * 100);
    const r = (x, y, w, h) => svg("rect", { class: "out", x, y, width: Math.max(0, w), height: Math.max(0, h) });
    pad.querySelector("svg.limits").replaceChildren(r(0, 0, p0, 100), r(p1, 0, 100 - p1, 100), r(p0, 0, p1 - p0, 100 - t1), r(p0, 100 - t0, p1 - p0, t0));
    pad.querySelectorAll(".range").forEach((x) => x.show?.());
  }
}

// ---------------------------------------------------------------- v8 points as crosshairs

function pointFor(p, fid) { return p.heads[fid] ? { v: p.heads[fid], star: false } : p.heads["*"] ? { v: p.heads["*"], star: true } : null; }

function problem(fid, v) { // outside the limits or inside a v7 zone: red, as in the points list
  const lim = limits[fid];
  if (lim && (v.pan < lim.pan[0] || v.pan > lim.pan[1] || v.tilt < lim.tilt[0] || v.tilt > lim.tilt[1])) return true;
  return !!zed && zed.zones(fid).some((z) => zoneInside(z, v.pan * 100, v.tilt * 100));
}

function drawCrosshairs(only = null) {
  for (const pad of document.querySelectorAll("#heads [data-pad]")) {
    const fid = pad.dataset.pad;
    if (only && fid !== only) continue;
    if (fid === xhHeld) { xhStale = true; continue; }
    const host = pad.querySelector(".crosshairs");
    if (!host) continue;
    host.replaceChildren(...points.map((p) => [p, pointFor(p, fid)]).filter(([, x]) => x).map(([p, { v, star }]) => {
      const x = el("div", { class: "xh" + (problem(fid, v) ? " bad" : "") + (star ? " star" : "") + (fromStage(p, fid) ? " stage" : ""), tabindex: 0, role: "button",
        "data-xh": p.name, title: `${p.name}${p.description ? ` · ${p.description}` : ""}`, "aria-label": t("heads.xh_tip", { name: p.name }),
        style: `left:${v.pan * 100}%;top:${(1 - v.tilt) * 100}%` }, el("span", { text: p.name }));
      crosshairEvents(x, fid, p, { ...v }, star, pad.querySelector(".area"));
      return x;
    }));
  }
}

// v9: a head that aims from a stage point (calibrated, point has `at`): its crosshair shows where it goes but
// can't be dragged - the stage point decides it (move the point itself, or re-calibrate)
const fromStage = (p, fid) => (p.stage_heads || []).includes(fid);

function crosshairEvents(x, fid, p, v, star, area) {
  let drag = null;
  const move = (nv) => {
    v.pan = clamp01(nv.pan);
    v.tilt = clamp01(nv.tilt);
    x.style.left = v.pan * 100 + "%";
    x.style.top = (1 - v.tilt) * 100 + "%";
    x.classList.toggle("bad", problem(fid, v));
    cmd("position", { fixture: fid, pan: v.pan, tilt: v.tilt }); // the head follows, so you see where it lands
  };
  x.addEventListener("pointerdown", (ev) => {
    ev.preventDefault();
    ev.stopPropagation();
    x.focus();
    sel = { fid, point: p.name };
    if (locked() && running()) return toast(t("heads.xh_locked"), true); // mid-show: hands off the heads
    cmd("position", { fixture: fid, pan: v.pan, tilt: v.tilt }); // click: the head goes there
    if (locked() || fromStage(p, fid)) return; // gig lock: look, don't move points (v9: nor stage points)
    drag = { at: [ev.clientX, ev.clientY], moved: false };
    xhHeld = fid;
    x.setPointerCapture(ev.pointerId);
  });
  x.addEventListener("pointermove", (ev) => {
    if (!drag) return;
    if (!drag.moved && Math.hypot(ev.clientX - drag.at[0], ev.clientY - drag.at[1]) < 4) return;
    drag.moved = true;
    const r = area.getBoundingClientRect();
    move({ pan: (ev.clientX - r.left) / r.width, tilt: up(area, ev) });
  });
  const release = () => {
    const moved = drag?.moved;
    drag = null;
    if (xhHeld !== fid) return;
    xhHeld = null;
    const stale = xhStale;
    xhStale = false;
    if (moved) savePoint(fid, p, v, star); // its points reload redraws
    else if (stale) drawCrosshairs(fid);
  };
  x.addEventListener("pointerup", release);
  x.addEventListener("lostpointercapture", release);
  x.addEventListener("keydown", (ev) => {
    let d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }[ev.key];
    if (d && flipped(fid)) d = [d[0], -d[1]]; // v9: the pad is upside down for a hung head
    if (!d || locked() || fromStage(p, fid)) return;
    ev.preventDefault();
    const k = ev.shiftKey ? 0.001 : 0.005; // Shift = fine
    move({ pan: v.pan + d[0] * k, tilt: v.tilt + d[1] * k });
    clearTimeout(x.saveTimer);
    x.saveTimer = setTimeout(() => savePoint(fid, p, v, star), 600);
  });
}

async function savePoint(fid, p, v, star) {
  const val = { pan: +v.pan.toFixed(5), tilt: +v.tilt.toFixed(5) };
  // a point for every head ("*"): change it for all of them, or give this head its own
  const all = star && confirm(t("heads.xh_all_heads", { name: p.name, id: fid }));
  const heads = all || !star ? { [all ? "*" : fid]: val } : { [fid]: val };
  const r = await attempt(() => api("POST", "/api/store/point", { action: "store", name: p.name, value: { heads } }));
  if (r) {
    undoToast(t("heads.xh_saved", { name: p.name, id: all ? t("heads.all_heads") : fid }));
    await done(r);
  } else drawCrosshairs(fid);
}

function undoToast(msg) { // the toast with an Undo button (the store's undo: this change only)
  toast(msg);
  const box = $("#toast");
  box.append(" ", el("button", { class: "link", onclick: async () => {
    if (await attempt(() => api("POST", "/api/undo"), t("heads.undone"))) { await refreshCatalogue(); await loadPoints(); }
  } }, t("heads.undo")));
  holdToast(8000); // v23: Undo stays up long enough to press (the toast's own 2.5 s cut it short)
}

// ---------------------------------------------------------------- v7 exclusion zones (v10: the shared zone editor)

const movingHeads = () => (live.cat?.fixtures || []).filter((f) => f.moves);

function zoneEditor() {
  if (zed) return zed;
  zed = createZoneEditor({
    kind: "head",
    toolbar: $("#zone-tools"),
    locked,
    label: (k) => k,
    scopeKeys: (key, scope) => {
      const me = movingHeads().find((f) => f.id === key);
      return movingHeads().filter((f) => scope === "all" || (scope === "type" && me && f.type_key === me.type_key) || f.id === key).map((f) => f.id);
    },
    copyTargets: (key) => movingHeads().filter((f) => f.id !== key).map((f) => ({ key: f.id, label: f.id })),
    save: (changed) => api("POST", "/api/store/zone", { action: "set", zones: changed }),
    reload: () => loadZones(true),
    onChange: () => drawCrosshairs(),
  });
  return zed;
}

function zoneSurface(fx, area, overlay, panel) {
  const size = () => [area.clientWidth || 1, area.clientHeight || 1];
  zoneEditor().surface(fx.id, {
    area, overlay, panel,
    fromEvent: (ev) => {
      const r = area.getBoundingClientRect();
      return [Math.min(100, Math.max(0, ((ev.clientX - r.left) / r.width) * 100)), Math.min(100, Math.max(0, up(area, ev) * 100))];
    },
    toLocal: (x, y) => { const [w, h] = size(); return [(x / 100) * w, (1 - y / 100) * h]; },
    degrees: { x: fx.pan_range || null, y: fx.tilt_range || null },
    flipY: () => flipped(fx.id),
  });
}

async function loadZones(force = false) {
  const ed = zoneEditor(), since = ed.rev();
  const r = await get("/api/zones");
  if (!force && (ed.dirty() || ed.rev() !== since)) return; // edited meanwhile: what's on screen is newer
  const lists = Object.fromEntries(movingHeads().map((f) => [f.id, (r.zones || {})[f.id] || []]));
  ed.load(lists);
  drawCrosshairs();
}

function setZoning(on) {
  zoning = on;
  $("#zones-mode").classList.toggle("on", on);
  $("#zones-mode").setAttribute("aria-pressed", String(on));
  $("#heads").classList.toggle("zoning", on);
  $("#zone-tools").classList.toggle("hidden", !on);
  zoneEditor().setActive(on);
  if (on) toast(t("zones.help"));
}

async function loadPoints() {
  const r = await get("/api/points");
  points = r.points;
  drawCrosshairs();
  drawGoto();
  $("#point-problems").replaceChildren(...r.problems.map((p) => el("div", { class: "chip warn", text: p })));
  $("#point-list").replaceChildren(...points.map((p) => el("li", { "data-point": p.name },
    el("div", { class: "row wrap grow" },
      el("b", { text: p.name }), el("span", { class: "muted", text: p.description }),
      ...p.tags.map((tg) => el("span", { class: "chip", text: tg })),
      ...(p.stage && Object.keys(p.stage).length ? [el("span", { class: "chip", text: Object.values(p.stage).join(" · ") })] : []),
      ...(p.missing.length ? [el("span", { class: "chip warn", text: t("heads.missing", { heads: p.missing.join(", ") }) })] : [])),
    el("div", { class: "row wrap point-tools" },
      el("button", { onclick: () => aim(p) }, t("heads.go")),
      el("button", { onclick: () => editPoint(p) }, t("heads.edit_point")),
      el("button", { onclick: () => startFocus([p]) }, t("heads.focus")),
      el("button", { onclick: async () => {
        const to = prompt(t("heads.rename_to"), p.name);
        if (to && to !== p.name && NAME.test(to)) await attempt(() => api("POST", "/api/store/point", { action: "rename", name: p.name, new_name: to }), t("heads.saved", { name: to })).then(done);
      } }, t("heads.rename")),
      el("button", { class: "danger-text", onclick: async () => {
        if (confirm(t("heads.confirm_delete", { name: p.name }))) await attempt(() => api("POST", "/api/store/point", { action: "delete", name: p.name }), t("heads.deleted")).then(done);
      } }, "✕")))));
}

async function done(r) {
  if (r) {
    await refreshCatalogue();
    await loadPoints();
  }
  return r;
}

function aim(p) {
  for (const [fid, v] of Object.entries(p.heads)) cmd("position", { fixture: fid, pan: v.pan, tilt: v.tilt });
}

function editPoint(p) {
  $("#point-name").value = p.name;
  $("#point-desc").value = p.description;
  $("#point-tags").value = p.tags.join(", ");
  for (const k of ["x", "y", "z"]) $(`#point-${k}`).value = p.stage?.[k] || "";
  aim(p);
}

function form() {
  const stage = {};
  for (const k of ["x", "y", "z"]) if ($(`#point-${k}`).value) stage[k] = $(`#point-${k}`).value;
  return { description: $("#point-desc").value.trim(), tags: $("#point-tags").value.split(",").map((x) => x.trim()).filter(Boolean), stage };
}

async function store(heads) {
  const name = $("#point-name").value.trim();
  if (!NAME.test(name)) return toast(t("heads.need_name"), true);
  const held = live.state.fixtures.filter((f) => f.override && (!heads || heads.includes(f.id)));
  if (!held.length) return toast(t("heads.save_need"), true);
  const value = { ...form(), heads: Object.fromEntries(held.map((f) => [f.id, { pan: +f.pan.toFixed(5), tilt: +f.tilt.toFixed(5) }])) };
  return attempt(() => api("POST", "/api/store/point", { action: "store", name, value }), t("heads.saved", { name })).then(done);
}

// ---------------------------------------------------------------- focus mode and the re-focus walk

function startFocus(list) {
  const heads = (live.cat?.fixtures || []).filter((f) => f.moves).map((f) => f.id);
  if (!heads.length || !list.length) return;
  focus = { list, p: 0, heads, i: 0 };
  showFocus();
}

function showFocus() {
  const box = $("#focus");
  if (!focus) return box.classList.add("hidden");
  const p = focus.list[focus.p], fid = focus.heads[focus.i];
  box.classList.remove("hidden");
  editPoint(p);
  $("#point-name").value = p.name;
  for (const h of focus.heads) document.querySelector(`[data-pad="${CSS.escape(h)}"]`)?.classList.toggle("focus", h === fid);
  const v = p.heads[fid];
  if (v) cmd("position", { fixture: fid, pan: v.pan, tilt: v.tilt });
  box.replaceChildren(
    el("b", { text: t("heads.focus_on", { point: p.name, head: fid, n: focus.i + 1, of: focus.heads.length }) }),
    el("span", { class: "muted", text: p.description }),
    el("button", { class: "sel", onclick: async () => { if (await store([fid])) next(); } }, t("heads.focus_store")),
    el("button", { onclick: next }, t("heads.focus_skip")),
    // v12 7.2: Back to the previous head (or the last head of the previous point)
    el("button", { id: "focus-back", disabled: focus.p === 0 && focus.i === 0, onclick: back }, t("heads.focus_back")),
    el("button", { onclick: () => { focus = null; showFocus(); clearFocus(); } }, t("heads.focus_end")));
}

function clearFocus() {
  document.querySelectorAll(".pad.focus").forEach((x) => x.classList.remove("focus"));
}

function back() {
  if (!focus) return;
  if (focus.i > 0) focus.i -= 1;
  else if (focus.p > 0) { focus.p -= 1; focus.i = focus.heads.length - 1; }
  focus.list[focus.p] = points.find((x) => x.name === focus.list[focus.p].name) || focus.list[focus.p];
  showFocus();
}

function next() {
  if (!focus) return;
  focus.i += 1;
  if (focus.i >= focus.heads.length) {
    focus.i = 0;
    focus.p += 1;
    if (focus.p >= focus.list.length) {
      focus = null;
      clearFocus();
      toast(t("heads.focus_done"));
      return showFocus();
    }
    focus.list[focus.p] = points.find((x) => x.name === focus.list[focus.p].name) || focus.list[focus.p];
  }
  showFocus();
}

function render(s) {
  if (!$("#page-heads").classList.contains("on")) return; // v23: no DOM work for a hidden page
  const cat = live.cat;
  if (locked() !== lastLock) { lastLock = locked(); drawLimits(); zed?.draw(); } // gig lock: sliders off, zones read-only
  const driver = $("#heads-driver");
  if (driver) driver.textContent = s.autopilot?.on ? t("heads.driven_autopilot") : s.now?.mode === "show" ? t("heads.driven_show") : "";
  const held = s.zones_held || {};
  for (const f of s.fixtures) {
    const pad = document.querySelector(`[data-pad="${CSS.escape(f.id)}"]`);
    if (pad && f.pan !== undefined) {
      const pt = $(".pt", pad);
      pt.style.left = f.pan * 100 + "%";
      pt.style.top = (1 - f.tilt) * 100 + "%";
      pt.style.background = f.colour;
      pt.classList.toggle("dark", !f.colour || f.colour === "#000000"); // v10: still seen while dark (a black zone)
      const fx = cat?.fixtures.find((x) => x.id === f.id) || {};
      $(".muted", pad).textContent = t(f.override ? "heads.held" : "heads.show") + degrees(fx, "pan", f.pan) + degrees(fx, "tilt", f.tilt)
        + (held[f.id] ? ` · ${t("zones.at_edge", { name: held[f.id] })}` : "");
      // v26: the state chip (a limit or zone holding the head back wins: it's the one to notice) and Release
      const state = f.limited || held[f.id] ? "limited" : f.override ? "held" : "show";
      const chip = $(".state-chip", pad);
      if (chip.dataset.state !== state) { chip.dataset.state = state; chip.textContent = t("heads.state_" + state); }
      $("[data-release]", pad).hidden = !f.override;
      const near = $(".beam-near", pad);
      if (near) near.textContent = t("heads.beam_near", { point: nearest(f.id, f.pan, f.tilt) || "—" });
      pad.classList.toggle("zone-held", !!held[f.id]);
      updateMini(f.id, f.pan, f.tilt); // v9
    }
  }
}

export function init() {
  $("#heads-fan").onclick = fan;
  $("#heads-converge").onclick = converge;
  $("#heads-mirror").onclick = mirrorPairs;
  $("#heads-all-go").onclick = allTo;
  $("#heads-setup-3d").onclick = () => open3d("1", { setup: "heads" }); // v24: the main way to set up heads
  $("#point-store").onclick = () => store();
  $("#point-walk").onclick = () => startFocus([...points]);
  $("#fine").onclick = () => { fine = !fine; $("#fine").classList.toggle("sel", fine); };
  for (const [k, opts] of [["x", ["left", "centre", "right"]], ["y", ["front", "middle", "back"]], ["z", ["floor", "low", "mid", "high", "ceiling"]]]) {
    $(`#point-${k}`).replaceChildren(el("option", { value: "" }, t("heads.stage_" + k)), ...opts.map((o) => el("option", { value: o }, t("heads.place_" + o))));
  }
  onCatalogue((cat) => { buildCatalogue(cat); loadZones(); });
  onState(render);
  onShow("heads", () => { loadPoints(); loadZones(); if (live.state) render(live.state); });
  $("#zones-mode").onclick = () => setZoning(!zoning);
  window.addEventListener("resize", () => zed?.draw()); // the zones are drawn in px
}
