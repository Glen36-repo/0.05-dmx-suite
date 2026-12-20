// 3D view Points & zones (v22.1): add, aim at and delete stage points and room zones in the room, straight after
// Axis set / Beam match, without the Calibrate page.
// Every write goes through the same API as the Calibrate page (stage points: /api/store/point; room zones:
// /api/calibration room_zone / room_zone_delete), so both pages show the same list. Refused under gig lock.
// v24 Aim (was the toolbar's Aim button): tick calibrated heads (none ticked to start; heads selected in Setup are
// pre-ticked when the tab opens; the ticks last the session), then a click on the floor / a wall / a prop aims
// only the ticked heads there (/api/aim); Shift-click saves the spot as a stage point.
// v26 B3 (#88): show-wide points (points.yaml, every rig), zone types (Keep out / Black / Allowed), Safe park on
// blackout, the migration report. Markers drag on the floor.
// v26.1 (layout P1, docs/v26.1-brief.md item 6): one panel, in Setup's Points & zones tab only (the toolbar button
// opens Setup on this tab; the floating panel is gone; under gig lock the tab is read-only). In P1's order:
//   Points      a header that stays at the top (+ Add, Starter set), 36 px rows (dot by tag, name, tag)
//   the card    name, tag, X / Y / Height, the note, Test: all heads here, Fine-tune, ⋯ › Delete (asks first)
//   Zones       + Draw zone (⋯ › Draw a circle): drag a rectangle on the floor, then drag the height handle on its
//               top face (0.1 m steps, 0-2.2 m to start), Enter saves and asks for a name; rows: square by type,
//               name, "Keep out · 1.0–2.0 m high", the type; From / To only while drawing or for the selected zone
//   then        Safe park on blackout, the Migration report (folded), Aim by clicking (folded, v24 Aim)
// v26.1 item 7: the selected point draws a dashed preview beam from each head with a pose (coloured by head; red
// and stopping short when the head can't reach it inside its limits), following the marker while it's dragged
// (/api/points/show preview). Nothing moves until Test.
import * as THREE from "../vendor/three.module.min.js";
import { disposeTree } from "./dispose.js";
import { api, attempt, toast } from "../api.js";
import { el } from "../dom.js";
import { t } from "../i18n.js";

const NAME = /^[a-z0-9][a-z0-9_-]{0,39}$/;
const r3 = (v) => Math.round(v * 1000) / 1000;
const snap01 = (v) => Math.round(v * 10) / 10;
export const slug = (s) => String(s || "").trim().toLowerCase().replace(/[^a-z0-9_-]+/g, "_").replace(/^[_-]+/, "").slice(0, 40);
export const HEAD_COLOURS = ["#4cc2ff", "#ff7ad9", "#ffd23a", "#7dff8a", "#b28cff", "#ff9b4c"];
export const DRAW_HEIGHT = [0, 2.2]; // a new zone's band (m)

// a room zone from two floor points: a box between opposite corners, or a circle (centre, then a point on the edge)
export function zoneFrom(shape, a, b, lo, hi, name) {
  const z = [r3(Math.min(lo, hi)), r3(Math.max(lo, hi))];
  if (shape === "circle") {
    return { name, shape: "circle", centre: [r3(a[0]), r3(a[1])], radius: r3(Math.max(0.05, Math.hypot(b[0] - a[0], b[1] - a[1]))), z };
  }
  const span = (p, q) => { const s = [r3(Math.min(p, q)), r3(Math.max(p, q))]; if (s[1] - s[0] < 0.05) s[1] = r3(s[0] + 0.05); return s; };
  return { name, x: span(a[0], b[0]), y: span(a[1], b[1]), z };
}

const TICKS_KEY = "v3d.pz.aim";
function loadTicks() {
  try { return JSON.parse(sessionStorage.getItem(TICKS_KEY) || "[]"); } catch { return []; }
}
const zoneType = (z) => z.type || (z.black ? "black" : "keep_out");
const m1 = (v) => (+v).toFixed(1);

export function install(view) {
  const P = { mode: null, shape: "box", draw: null, ticks: new Set(loadTicks()), sel: null, zsel: null, fine: false,
    aimOpen: false, preview: null };
  view.pz = P;

  const locked = () => !!(P.lock ?? view.live?.info?.gig_lock);
  const calibrated = () => (view.data?.fixtures || []).filter((f) => f.place?.calibrated).map((f) => f.id);
  const show = () => view.data?.points_show || { points: [], zones: [], heads: {}, warnings: [] };
  // heads that can aim at a point by themselves (calibrated / matched, or approximate once the mount is set)
  const posed = () => Object.entries(show().heads || {}).filter(([, v]) => v !== "none").map(([k]) => k);
  const shown = () => !!(view.setup?.setup && view.setup.tab === "pz");
  const hostEl = () => (shown() ? document.getElementById("v3d-pz-host") : null);
  P.shown = shown;
  P.active = () => shown() && !!P.mode;
  const saveTicks = () => { try { sessionStorage.setItem(TICKS_KEY, JSON.stringify([...P.ticks])); } catch { /* private mode */ } };
  const aimable = () => [...new Set([...calibrated(), ...posed()])];
  const aimHeads = () => aimable().filter((id) => P.ticks.has(id)); // only the ticked heads, never the rest
  function tick(ids, on) {
    for (const id of ids) if (on) P.ticks.add(id); else P.ticks.delete(id);
    saveTicks();
    render();
  }

  function setMode(m) {
    P.mode = P.mode === m ? null : m;
    P.draw = null;
    drawDraft();
    render();
  }
  async function reload() {
    await view.loadStatic();
    render();
  }

  // ---------------------------------------------------------------- 3D: the selected ring, preview beams, the draft
  const scene = () => view.stageScene?.scene;
  const drop = (o) => { if (o) { disposeTree(o); o.parent?.remove(o); } return null; };
  let selMark = null, beams = null, draft = null, handle = null;
  function drawSelected(at) { // v26: a ring round the selected point
    selMark = drop(selMark);
    if (!at || !scene()) return;
    selMark = new THREE.Mesh(new THREE.TorusGeometry(0.16, 0.025, 8, 32), new THREE.MeshBasicMaterial({ color: 0xffb224 }));
    selMark.position.set(at[0], at[1], (at[2] || 0) + 0.02);
    selMark.userData.pzSelected = true;
    scene().add(selMark);
  }
  const headColour = (fid) => {
    const ids = Object.keys(show().heads || {}).sort();
    return HEAD_COLOURS[Math.max(0, ids.indexOf(fid)) % HEAD_COLOURS.length];
  };
  function drawBeams(aims) { // item 7: dashed, coloured by head; red when the head can't reach the point
    beams = drop(beams);
    if (!aims || !scene()) return;
    beams = new THREE.Group();
    beams.userData.pzBeams = true;
    for (const [fid, a] of Object.entries(aims)) {
      if (!a.from || !a.end) continue; // a head on saved angles only: no pose to draw it from
      const geo = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(...a.from), new THREE.Vector3(...a.end)]);
      const line = new THREE.Line(geo, new THREE.LineDashedMaterial({ color: a.reachable ? headColour(fid) : 0xff4040,
        dashSize: 0.12, gapSize: 0.08, depthTest: false, transparent: true }));
      line.computeLineDistances();
      line.renderOrder = 9;
      line.userData = { pzBeam: fid, end: a.end, reachable: a.reachable };
      beams.add(line);
    }
    scene().add(beams);
  }
  P.beams = () => (beams ? beams.children.map((l) => ({ head: l.userData.pzBeam, end: l.userData.end, reachable: l.userData.reachable })) : []);

  function drawDraft() { // the zone being drawn, with its height handle on the top face
    draft = drop(draft);
    handle = null;
    const d = P.draw;
    if (!d || !scene()) return;
    const z = zoneFrom(d.shape, d.a, d.b, d.lo, d.hi, "draft");
    const h = Math.max(0.01, z.z[1] - z.z[0]);
    const geo = z.shape === "circle" ? new THREE.CylinderGeometry(z.radius, z.radius, h, 32, 1, true) : new THREE.BoxGeometry(z.x[1] - z.x[0], z.y[1] - z.y[0], h);
    if (z.shape === "circle") geo.rotateX(Math.PI / 2);
    const box = new THREE.LineSegments(new THREE.EdgesGeometry(geo), new THREE.LineBasicMaterial({ color: 0xffb224 }));
    geo.dispose();
    const cx = z.shape === "circle" ? z.centre[0] : (z.x[0] + z.x[1]) / 2, cy = z.shape === "circle" ? z.centre[1] : (z.y[0] + z.y[1]) / 2;
    box.position.set(cx, cy, z.z[0] + h / 2);
    draft = new THREE.Group();
    draft.userData.pzDraft = true;
    draft.add(box);
    if (d.phase === "height") {
      handle = new THREE.Mesh(new THREE.SphereGeometry(0.11, 16, 10), new THREE.MeshBasicMaterial({ color: 0xffb224, depthTest: false }));
      handle.position.set(cx, cy, z.z[1]);
      handle.renderOrder = 12;
      handle.userData.pzHandle = true;
      const stem = new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(cx, cy, z.z[0]), new THREE.Vector3(cx, cy, z.z[1])]),
        new THREE.LineDashedMaterial({ color: 0xffb224, dashSize: 0.06, gapSize: 0.05 }));
      stem.computeLineDistances();
      draft.add(handle, stem);
    }
    scene().add(draft);
  }
  P.handle = () => (handle ? handle.getWorldPosition(new THREE.Vector3()).toArray() : null); // tests: where to grab

  // ---------------------------------------------------------------- pointer (setup.js passes the events)
  // + Draw zone: down / move / up drag the floor rectangle, then the height handle; true = the event is ours
  P.down = (e) => {
    if (!shown() || P.mode !== "zone" || locked()) return false;
    if (P.draw?.phase === "height" && handle && view.rayAt) {
      if (view.rayAt(e).distanceToPoint(handle.position) < 0.18) { P.draw.grab = "height"; return true; }
    }
    const f = view.floorAt(e);
    if (!f) return false;
    const at = [r3(f.x), r3(f.y)];
    const [lo, hi] = P.draw ? [P.draw.lo, P.draw.hi] : DRAW_HEIGHT;
    P.draw = { shape: P.shape, a: at, b: at, lo, hi, phase: "drag", grab: "floor" };
    drawDraft();
    return true;
  };
  P.move = (e) => {
    const d = P.draw;
    if (!d?.grab) return false;
    if (d.grab === "floor") {
      const f = view.floorAt(e);
      if (f) { d.b = [r3(f.x), r3(f.y)]; drawDraft(); }
      return true;
    }
    // the height handle: where the pointer's ray meets the upright plane through the handle, facing the camera
    const ray = view.rayAt(e);
    const at = handle ? handle.position.clone() : new THREE.Vector3();
    const n = view.cam3.getWorldDirection(new THREE.Vector3()).setZ(0);
    if (n.lengthSq() < 1e-6) n.set(0, 1, 0);
    const hit = ray.intersectPlane(new THREE.Plane().setFromNormalAndCoplanarPoint(n.normalize(), at), new THREE.Vector3());
    if (hit) {
      d.hi = Math.max(snap01(d.lo + 0.1), Math.min(10, snap01(hit.z)));
      drawDraft();
      const hi = document.getElementById("v3d-pz-hi");
      if (hi) hi.value = m1(d.hi);
    }
    return true;
  };
  P.up = () => {
    const d = P.draw;
    if (!d?.grab) return false;
    if (d.grab === "floor") {
      const small = d.shape === "circle" ? Math.hypot(d.b[0] - d.a[0], d.b[1] - d.a[1]) < 0.1
        : Math.abs(d.b[0] - d.a[0]) < 0.1 || Math.abs(d.b[1] - d.a[1]) < 0.1;
      if (small) { P.draw = null; drawDraft(); render(); return true; }
      d.phase = "height";
    }
    d.grab = null;
    drawDraft();
    render();
    return true;
  };
  P.drawing = () => !!P.draw?.grab;
  async function saveDraw() {
    const d = P.draw;
    if (!d || d.phase !== "height") return;
    if (!(d.hi > d.lo)) return toast(t("pz.heights_bad"), true);
    const name = (prompt(t("pz.zone_name")) || "").trim();
    if (!name) return;
    const zone = zoneFrom(d.shape, d.a, d.b, d.lo, d.hi, name);
    if (await attempt(() => api("POST", "/api/calibration", { action: "room_zone", zone }), t("pz.zone_saved", { name }))) {
      P.draw = null; P.mode = null; P.zsel = name;
      drawDraft();
      await reload();
    }
  }
  P.saveDraw = saveDraw;
  document.addEventListener("keydown", (e) => {
    if (!shown() || !P.draw || e.target.closest?.("input, select, textarea")) return;
    if (e.key === "Enter" && P.draw.phase === "height") { e.preventDefault(); saveDraw(); }
    if (e.key === "Escape") { e.preventDefault(); P.draw = null; drawDraft(); render(); }
  });

  // a point marker picked / dragged in the room (setup.js)
  P.pick = (name) => { if (!shown()) return; P.sel = name; P.zsel = null; P.fine = false; render(); };
  let pending = null, busy = false;
  P.dragging = (name, at) => { // the ring and the preview beams follow the marker
    if (!shown()) return;
    if (P.sel !== name) { P.sel = name; render(); }
    drawSelected(at);
    pending = at;
    if (busy) return;
    busy = true;
    (async () => {
      while (pending) {
        const spot = pending;
        pending = null;
        try { drawBeams((await api("POST", "/api/points/show", { action: "preview", at: spot })).aims); } catch { /* gig lock: none */ }
      }
      busy = false;
    })();
  };

  // a click in the room while adding / aiming (setup.js passes the pointer event)
  P.room = async (e) => {
    if (!P.active() || P.mode === "zone") return;
    if (locked()) return toast(t("pz.locked"), true);
    if (P.mode === "aim") return aimAt(e);
    const p = view.pickRoom(e);
    if (!p) return;
    const label = (prompt(t("v3d.point_name")) || "").trim();
    const name = slug(label);
    if (!name) return;
    if (!NAME.test(name)) return toast(t("cal.point_name_bad"), true);
    const at = [r3(p.x), r3(p.y), r3(Math.max(0, p.z))];
    if (await attempt(() => api("POST", "/api/store/point", { action: "store", name, value: { at, name: label } }), t("v3d.point_saved", { name }))) {
      P.mode = null;
      P.sel = name;
      await reload();
    }
  };

  async function aimAt(e) { // v24: aim the ticked heads; Shift-click = save a stage point
    const p = view.pickRoom(e);
    if (!p) return;
    const at = [r3(p.x), r3(p.y), r3(Math.max(0, p.z))];
    if (e.shiftKey) {
      const name = slug(prompt(t("v3d.point_name")));
      if (!name) return;
      if (!NAME.test(name)) return toast(t("cal.point_name_bad"), true);
      if (await attempt(() => api("POST", "/api/store/point", { action: "store", name, value: { at } }), t("v3d.point_saved", { name }))) await reload();
      return;
    }
    const heads = aimHeads();
    if (!heads.length) return toast(t("pz.aim_none"), true);
    await attempt(() => api("POST", "/api/aim", { fixtures: heads, x: at[0], y: at[1], z: at[2] }), t("pz.aimed_n", { n: heads.length }));
  }

  async function go(name) { // every head to its own aim (pose / approximate + fine) or its fallback, held
    await attempt(() => api("POST", "/api/points/show", { action: "test", id: name }), t("pz.aimed", { name }));
  }
  async function pointAction(body, msg) {
    if (await attempt(() => api("POST", "/api/points/show", body), msg)) await reload();
  }
  async function movePoint(name, at) {
    if (await attempt(() => api("POST", "/api/store/point", { action: "store", name, value: { at } }), t("v3d.point_moved"))) await reload();
  }
  async function saveZone(z, change, msg = t("pz.zone_saved", { name: z.name })) {
    const zone = { ...z, ...change };
    delete zone.black;
    if (await attempt(() => api("POST", "/api/calibration", { action: "room_zone", zone, old_name: z.name }), msg)) await reload();
  }
  async function safePark(on) {
    if (await attempt(() => api("POST", "/api/calibration", { action: "safe_park", on }), t(on ? "pz.safe_on" : "pz.safe_off"))) await reload();
  }
  async function delPoint(name) {
    if (!confirm(t("pz.point_delete_q", { name }))) return;
    if (await attempt(() => api("POST", "/api/store/point", { action: "delete", name }), t("pz.deleted", { name }))) await reload();
  }
  async function delZone(name) {
    if (!confirm(t("pz.zone_delete_q", { name }))) return;
    if (await attempt(() => api("POST", "/api/calibration", { action: "room_zone_delete", name }), t("pz.deleted", { name }))) await reload();
  }

  const zoneText = (z) => t("pz.zone_sum", { type: t("pz.type_" + zoneType(z)), lo: m1(z.z[0]), hi: m1(z.z[1]) });
  const more = (id, label, ...items) => el("details", { class: "pz-more", id },
    el("summary", { class: "mini", "aria-label": label, title: label, text: "⋯" }), el("div", { class: "v3d-menu" }, ...items));

  // ---------------------------------------------------------------- the panel
  function pointCard(pt, lock, canMove) {
    if (!pt) return null;
    const at = pt.at || [0, 0, 0];
    const warn = (show().warnings || []).filter((w) => w.startsWith(`point ${pt.id} `));
    const cant = Object.entries(pt.aims || {}).filter(([, a]) => a.reachable === false).map(([fid]) => fid);
    const xyz = ["x", "y", "z"].map((k, i) => el("label", { class: "v3d-cell" }, el("span", { class: "muted", text: t("pz.f_" + k) }),
      el("input", { type: "number", class: "num", step: "0.05", value: r3(at[i]), "data-pz-xyz": k, disabled: lock || undefined,
        onchange: (e) => { const v = [...at]; v[i] = +e.target.value; if (Number.isFinite(v[i])) movePoint(pt.id, v); } })));
    const fineRows = P.fine ? posed().map((fid) => {
      const f = pt.fine?.[fid] || [0, 0];
      const jog = (axis, d, label) => el("button", { class: "mini", "data-pz-fine": `${fid}:${axis}:${d > 0 ? "+" : "-"}`,
        disabled: lock || undefined, onclick: () => pointAction({ action: "fine", id: pt.id, head: fid, [axis]: d }, t("pz.fine_saved", { head: fid })) }, label);
      return el("div", { class: "row wrap pz-fine-row", "data-pz-fine-head": fid }, el("strong", { text: fid }),
        jog("pan", -0.002, "◀"), jog("pan", 0.002, "▶"), jog("tilt", -0.002, "▼"), jog("tilt", 0.002, "▲"),
        el("span", { class: "muted", text: t("pz.fine_now", { pan: (f[0] * 100).toFixed(1), tilt: (f[1] * 100).toFixed(1) }) }));
    }) : [];
    return el("div", { class: "hz-block pz-card", id: "v3d-pz-card", "data-pz-card": pt.id },
      el("div", { class: "row" }, el("span", { class: "pz-dot", style: `background:${pt.colour}` }), el("strong", { class: "grow", text: pt.name }),
        el("span", { class: "muted", text: (pt.tags || []).join(", ") })),
      pt.at ? el("div", { class: "hc-xyz" }, ...xyz) : el("p", { class: "muted", text: t("pz.no_place") }),
      pt.note ? el("p", { class: "muted pz-note", "data-pz-note": pt.id, text: pt.note }) : null,
      ...warn.map((w) => el("p", { class: "warn", "data-pz-warn": pt.id, text: w })),
      ...cant.map((fid) => el("p", { class: "warn", "data-pz-cant": fid, text: t("pz.cant_reach", { head: fid }) })),
      el("div", { class: "row pz-card-actions" },
        el("button", { class: "primary grow", id: "v3d-pz-test", disabled: lock || !canMove || undefined, title: canMove ? t("pz.test_tip") : t("pz.test_none"),
          onclick: () => go(pt.id) }, t("pz.test")),
        el("button", { id: "v3d-pz-fine", class: P.fine ? "on" : "", "aria-pressed": String(P.fine), disabled: !pt.at || undefined,
          onclick: () => { P.fine = !P.fine; render(); } }, t("pz.fine")),
        more("v3d-pz-point-more", t("pz.more"),
          el("button", { class: "danger-text", "data-pz-del-point": pt.id, disabled: lock || undefined, onclick: () => delPoint(pt.id) }, t("pz.delete")))),
      ...fineRows,
      P.fine && !fineRows.length ? el("p", { class: "muted", text: t("pz.fine_none") }) : null);
  }

  function heightFields(lo, hi, on) { // From / To: only while drawing or for the selected zone
    const f = (id, label, v, k) => el("label", { class: "v3d-cell" }, el("span", { class: "muted", text: label }),
      el("input", { id, type: "number", step: "0.1", min: "0", class: "num", value: m1(v), onchange: (e) => on(k, +e.target.value) }));
    return el("div", { class: "v3d-pair pz-heights" }, f("v3d-pz-lo", t("pz.from_m"), lo, 0), f("v3d-pz-hi", t("pz.to_m"), hi, 1));
  }

  function render() {
    const host = hostEl();
    document.getElementById("v3d-pz")?.classList.toggle("on", !!host);
    if (!host) { // the tab closed: nothing of ours stays in the room
      if (P.draw) { P.draw = null; drawDraft(); }
      P.mode = null;
      drawSelected(null);
      drawBeams(null);
      return;
    }
    const heads = aimable(), lock = locked();
    const sp = show();
    const points = sp.points || [];
    if (P.sel && !points.some((p) => p.id === P.sel)) P.sel = null;
    const sel = points.find((p) => p.id === P.sel) || null;
    drawSelected(sel?.at || null);
    drawBeams(sel?.aims || null);
    const zones = sp.zones || view.data?.room_zones || [];
    if (P.zsel && !zones.some((z) => z.name === P.zsel)) P.zsel = null;
    const canMove = (pt) => Object.keys(pt?.aims || {}).length > 0;
    const drawHelp = P.mode === "zone" ? t(!P.draw ? (P.shape === "circle" ? "pz.help_draw_circle" : "pz.help_draw") : P.draw.phase === "height" ? "pz.help_height" : "pz.help_draw") : null;
    const help = P.mode === "point" ? t("pz.help_point") : drawHelp;
    const mig = sp.migration;
    const body = [
      // 1. Points: the header stays at the top while the list scrolls
      el("div", { class: "row pz-sticky", id: "v3d-pz-points-head" }, el("h3", { class: "grow", text: t("pz.points") }),
        el("button", { id: "v3d-pz-add-point", class: P.mode === "point" ? "on" : "primary", disabled: lock || undefined,
          "aria-pressed": String(P.mode === "point"), onclick: () => setMode("point") }, t(P.mode === "point" ? "pz.adding" : "pz.add_point")),
        el("button", { id: "v3d-pz-starter", disabled: lock || undefined, title: t("pz.starter_tip"),
          onclick: () => pointAction({ action: "starter" }, t("pz.starter_done")) }, t("pz.starter"))),
      P.mode === "point" ? el("p", { class: "pz-help", id: "v3d-pz-help", text: help }) : null,
      // G10 (#100): points that ended up on one place - put them back from a backup where they were apart
      sp.restore_places ? el("div", { class: "row wrap warn", id: "v3d-pz-restore" },
        el("span", { class: "grow", text: t("pz.restore_places_q", { names: Object.keys(sp.restore_places.points).join(", ") }) }),
        el("button", { id: "v3d-pz-restore-btn", disabled: lock || undefined, onclick: () => {
          if (confirm(t("pz.restore_places_confirm", { id: sp.restore_places.id }))) {
            pointAction({ action: "restore_places", backup: sp.restore_places.id }, t("pz.restore_places_done"));
          }
        } }, t("pz.restore_places", { id: sp.restore_places.id }))) : null,
      // 2. the list
      points.length ? el("div", { class: "pz-list", id: "v3d-pz-points", role: "listbox", "aria-label": t("pz.points") },
        ...points.map((pt) => el("div", { class: "pz-row" + (pt.id === P.sel ? " on" : ""), "data-pz-point": pt.id, role: "option",
          "aria-selected": String(pt.id === P.sel) },
        el("button", { class: "pz-pick", "data-pz-pick": pt.id, onclick: () => { P.sel = P.sel === pt.id ? null : pt.id; P.zsel = null; P.fine = false; render(); } },
          el("span", { class: "pz-dot", style: `background:${pt.colour}` }), el("span", { class: "grow pz-name", text: pt.name }),
          el("span", { class: "muted", text: pt.shared ? (pt.tags || [])[0] || "" : t("pz.legacy") })))))
        : el("p", { class: "muted", text: t("pz.no_points") }),
      // 3. the selected point
      pointCard(sel, lock, canMove(sel)),
      // 4. Zones
      el("div", { class: "row pz-zones-head" }, el("h3", { class: "grow", text: t("pz.zones") }),
        el("button", { id: "v3d-pz-add-zone", class: P.mode === "zone" ? "on" : "primary", disabled: lock || undefined,
          "aria-pressed": String(P.mode === "zone"), onclick: () => { P.shape = "box"; setMode("zone"); } }, t(P.mode === "zone" ? "pz.drawing" : "pz.add_zone")),
        more("v3d-pz-zone-more", t("pz.more"),
          el("button", { id: "v3d-pz-circle", disabled: lock || undefined, onclick: (e) => {
            e.target.closest("details").open = false;
            P.shape = "circle"; P.mode = null; setMode("zone");
          } }, t("pz.draw_circle")))),
      // 5. drawing: the help, From / To, Save / Cancel
      P.mode === "zone" ? el("div", { class: "pz-drawing", id: "v3d-pz-drawing" },
        el("p", { class: "pz-help", id: "v3d-pz-help", text: help }),
        heightFields(P.draw ? P.draw.lo : DRAW_HEIGHT[0], P.draw ? P.draw.hi : DRAW_HEIGHT[1], (k, v) => {
          if (!Number.isFinite(v)) return;
          if (!P.draw) P.draw = { shape: P.shape, a: null, b: null, lo: DRAW_HEIGHT[0], hi: DRAW_HEIGHT[1], phase: "none" };
          P.draw[k ? "hi" : "lo"] = Math.max(0, snap01(v));
          if (P.draw.a) drawDraft();
        }),
        el("div", { class: "row" },
          el("button", { class: "primary", id: "v3d-pz-zone-save", disabled: P.draw?.phase !== "height" || undefined, onclick: saveDraw }, t("pz.zone_save")),
          el("button", { id: "v3d-pz-zone-cancel", onclick: () => setMode("zone") }, t("pz.cancel")))) : null,
      zones.length ? el("div", { class: "pz-list", id: "v3d-pz-zones" }, ...zones.map((z) => {
        const on = z.name === P.zsel;
        return el("div", { class: "pz-zone" + (on ? " on" : ""), "data-pz-zone": z.name, "data-type": zoneType(z) },
          el("div", { class: "row" },
            el("button", { class: "pz-pick", "data-pz-zone-pick": z.name, "aria-pressed": String(on), onclick: () => { P.zsel = on ? null : z.name; render(); } },
              el("span", { class: "pz-sq" }),
              el("span", { class: "grow pz-zone-text" }, el("span", { class: "pz-name", text: z.name }), el("span", { class: "muted", text: zoneText(z) }))),
            el("select", { "data-pz-zone-type": z.name, "aria-label": t("pz.zone_type", { name: z.name }), disabled: lock || undefined,
              onchange: (e) => saveZone(z, { type: e.target.value }) },
            ...["keep_out", "black", "allowed"].map((k) => el("option", { value: k, selected: zoneType(z) === k || undefined }, t("pz.type_" + k))))),
          on && P.mode !== "zone" ? el("div", { class: "pz-zone-edit" },
            heightFields(z.z[0], z.z[1], (k, v) => {
              if (!Number.isFinite(v)) return;
              const band = [...z.z];
              band[k] = Math.max(0, v);
              if (band[1] <= band[0]) return toast(t("pz.heights_bad"), true);
              saveZone(z, { z: band });
            }),
            el("button", { class: "mini danger-text", "data-pz-del-zone": z.name, disabled: lock || undefined, onclick: () => delZone(z.name) }, t("pz.delete"))) : null);
      })) : el("p", { class: "muted", text: t("pz.no_zones") }),
      // 6. Safe park, the migration report
      el("label", { class: "check" }, el("input", { type: "checkbox", id: "v3d-pz-safe", checked: sp.safe_park || undefined, disabled: lock || undefined,
        onchange: (e) => safePark(e.target.checked) }), el("span", { text: t("pz.safe_park") })),
      mig ? el("details", { id: "v3d-pz-report" }, el("summary", { text: t("pz.report", { date: mig.date || "" }) }),
        el("ul", {}, ...(mig.report || []).map((line) => el("li", { text: line })))) : null,
      !mig && (sp.legacy || []).length ? el("div", { class: "row wrap", id: "v3d-pz-legacy" },
        el("span", { class: "muted grow", text: t("pz.legacy_help", { n: sp.legacy.length }) }),
        el("button", { id: "v3d-pz-migrate", disabled: lock || undefined, onclick: () => {
          if (confirm(t("pz.migrate_q"))) pointAction({ action: "migrate" }, t("pz.migrated"));
        } }, t("pz.migrate"))) : null,
      // 7. Aim by clicking (v24 Aim mode), folded
      el("details", { id: "v3d-pz-aim-sec", class: "pz-aim-sec", open: P.aimOpen || P.mode === "aim" || undefined,
        ontoggle: (e) => { P.aimOpen = e.target.open; } },
      el("summary", { text: t("pz.aim_section") }),
      heads.length ? el("p", { class: "muted", text: t("pz.heads", { n: heads.length, heads: heads.join(", ") }) })
        : el("p", { class: "warn", id: "v3d-pz-need", text: t("pz.need_heads") }),
      el("button", { id: "v3d-pz-aim", class: P.mode === "aim" ? "on" : "primary", disabled: lock || !heads.length || undefined,
        title: !heads.length ? t("pz.need_heads") : lock ? t("pz.locked") : t("pz.aim_tip"),
        "aria-pressed": String(P.mode === "aim"), onclick: () => setMode("aim") }, t(P.mode === "aim" ? "pz.aiming" : "pz.aim")),
      P.mode === "aim" ? el("div", { class: "row wrap pz-aim-heads", id: "v3d-pz-aim-heads" },
        el("span", { class: "muted", text: t("pz.aim_heads") }),
        ...heads.map((id) => el("label", { class: "check", "data-pz-aim-head": id },
          el("input", { type: "checkbox", value: id, checked: P.ticks.has(id) || undefined, onchange: (e) => tick([id], e.target.checked) }),
          el("span", { text: id }))),
        el("button", { class: "mini", id: "v3d-pz-aim-all", onclick: () => tick(heads, true) }, t("pz.all")),
        el("button", { class: "mini", id: "v3d-pz-aim-none", onclick: () => tick(heads, false) }, t("pz.none"))) : null,
      P.mode === "aim" ? el("p", { class: "pz-help", id: "v3d-pz-help", text: t(aimHeads().length ? "pz.help_aim" : "pz.help_aim_none") }) : null),
    ];
    host.replaceChildren(el("div", { id: "v3d-pz-panel", class: "v3d-pz in-tab", role: "region", "aria-label": t("pz.title") }, ...body.filter(Boolean)));
  }
  P.render = render;

  function preTick() { // v24: heads selected in Setup are pre-ticked for Aim
    const cal = new Set(aimable());
    const sel = (view.selected?.() || []).filter((id) => cal.has(id));
    if (sel.length) { P.ticks = new Set(sel); saveTicks(); }
  }
  P.preTick = preTick;
  // the toolbar's Points & zones button: Setup on this tab (or Setup off when it's showing)
  function toggle(on = !shown()) {
    if (on) {
      view.setSetup?.(true);
      view.setTab?.("pz");
    } else if (shown()) view.setSetup?.(false);
    render();
  }
  P.toggle = toggle;
  P.nudge = () => { // after an Axis set / Beam match save: point at the next step
    const b = document.getElementById("v3d-pz");
    if (!b) return;
    b.classList.add("nudge");
    setTimeout(() => b.classList.remove("nudge"), 6000);
  };

  view.hooks.state.push(() => {
    const box = document.getElementById("v3d-extra");
    if (box && !document.getElementById("v3d-pz")) {
      box.append(el("button", { id: "v3d-pz", class: "toggle", title: t("pz.tip"), onclick: () => toggle() }, t("pz.button")));
    }
  });
  view.hooks.frame.push((v, d) => { // gig lock on / off: the adds, the drawing and Aim mode stop
    const lock = !!d.gig_lock;
    if (P.lock === lock) return;
    P.lock = lock;
    if (lock) { P.mode = null; P.draw = null; drawDraft(); }
    if (shown()) render();
  });
}
