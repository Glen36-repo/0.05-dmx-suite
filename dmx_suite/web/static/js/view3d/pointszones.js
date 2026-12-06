// 3D view Points & zones (v22.1): add, aim at and delete stage points and room zones in the room, straight after
// Axis set / Beam match, without the Calibrate page. The toolbar's Points & zones button opens the panel.
// Add point: click the floor, a wall or a prop, then name it (every calibrated head can aim there). Go aims the
// calibrated heads at a point. Add zone: Box (click two opposite corners on the floor) or Circle (click the centre,
// then the edge), from / to heights in metres, then a name; beams then never pass through it (rule 8).
// Every write goes through the same API as the Calibrate page (stage points: /api/store/point; room zones:
// /api/calibration room_zone / room_zone_delete), so both pages show the same list. Refused under gig lock.
// v24 Aim (was the toolbar's Aim button): tick calibrated heads (none ticked to start; heads selected in Setup are
// pre-ticked when the panel opens; the ticks last the session), then a click on the floor / a wall / a prop aims
// only the ticked heads there (/api/aim); Shift-click saves the spot as a stage point.
// v26 B3 (#88, layout P1): show-wide points (points.yaml, every rig): the list (colour dot by tag, name, tag), + Add
// (click the floor, name it), Starter set; the selected point's card (X / Y / Height, Test: all heads here, Fine-tune
// per head saved to `fine`, the "inside a zone" warning); zones with a type (Keep out / Black / Allowed), + Draw zone;
// Safe park on blackout; the migration report. Markers drag on the floor (Setup's Points & zones tab too).
import * as THREE from "../vendor/three.module.min.js";
import { disposeTree } from "./dispose.js";
import { api, attempt, toast } from "../api.js";
import { el } from "../dom.js";
import { t } from "../i18n.js";

const NAME = /^[a-z0-9][a-z0-9_-]{0,39}$/;
const r3 = (v) => Math.round(v * 1000) / 1000;
export const slug = (s) => String(s || "").trim().toLowerCase().replace(/[^a-z0-9_-]+/g, "_").replace(/^[_-]+/, "").slice(0, 40);

// a room zone from two floor clicks: a box between opposite corners, or a circle (centre, then a point on the edge)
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

export function install(view) {
  const P = { open: false, mode: null, corner: null, shape: "box", lo: "0", hi: "2.2", ticks: new Set(loadTicks()),
    sel: null, fine: false };
  view.pz = P;
  let marker = null;

  const locked = () => !!(P.lock ?? view.live?.info?.gig_lock);
  const calibrated = () => (view.data?.fixtures || []).filter((f) => f.place?.calibrated).map((f) => f.id);
  const show = () => view.data?.points_show || { points: [], zones: [], heads: {}, warnings: [] };
  // v26 B3: heads that can aim at a point by themselves (calibrated / matched, or approximate once the mount is set)
  const posed = () => Object.entries(show().heads || {}).filter(([, v]) => v !== "none").map(([k]) => k);
  // v26 B2: the panel lives in Setup's Points & zones tab when that tab is open; else the floating panel (the toolbar
  // button; it still shows, read-only, under gig lock when Setup is closed)
  const hostEl = () => (!P.open && view.setup?.setup && view.setup.tab === "pz" ? document.getElementById("v3d-pz-host") : null);
  const shown = () => P.open || !!hostEl();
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
    P.corner = null;
    drawMarker(null);
    render();
  }
  function drawMarker(at) {
    if (marker) { disposeTree(marker); view.stageScene.scene.remove(marker); }
    marker = null;
    if (!at) return;
    marker = new THREE.Mesh(new THREE.SphereGeometry(0.06, 12, 8), new THREE.MeshBasicMaterial({ color: 0xffb224 }));
    marker.position.set(at[0], at[1], 0.03);
    marker.userData.pzMarker = true;
    view.stageScene.scene.add(marker);
  }
  let selMark = null;
  function drawSelected(at) { // v26: a ring round the selected point
    if (selMark) { disposeTree(selMark); view.stageScene.scene.remove(selMark); }
    selMark = null;
    if (!at || !view.stageScene) return;
    selMark = new THREE.Mesh(new THREE.TorusGeometry(0.16, 0.025, 8, 32), new THREE.MeshBasicMaterial({ color: 0xffb224 }));
    selMark.position.set(at[0], at[1], (at[2] || 0) + 0.02);
    selMark.userData.pzSelected = true;
    view.stageScene.scene.add(selMark);
  }
  async function reload() {
    await view.loadStatic();
    render();
  }

  // a click in the room while adding (setup.js passes the pointer event)
  P.room = async (e) => {
    if (!P.active()) return;
    if (locked()) return toast(t("pz.locked"), true);
    if (P.mode === "aim") return aimAt(e);
    if (P.mode === "point") {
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
      return;
    }
    const f = view.floorAt(e);
    if (!f) return;
    const at = [f.x, f.y];
    if (!P.corner) {
      P.corner = at;
      drawMarker(at);
      return render();
    }
    const lo = Number(P.lo), hi = Number(P.hi);
    if (!Number.isFinite(lo) || !Number.isFinite(hi) || lo === hi) return toast(t("pz.heights_bad"), true);
    const name = (prompt(t("pz.zone_name")) || "").trim();
    if (!name) return;
    const zone = zoneFrom(P.shape, P.corner, at, lo, hi, name);
    P.corner = null;
    drawMarker(null);
    if (await attempt(() => api("POST", "/api/calibration", { action: "room_zone", zone }), t("pz.zone_saved", { name }))) {
      P.mode = null;
      await reload();
    } else render();
  };

  async function aimAt(e) { // v24 (moved from setup.js): aim the ticked heads; Shift-click = save a stage point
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

  async function go(name) { // v26: every head to its own aim (pose / approximate + fine) or its fallback, held
    await attempt(() => api("POST", "/api/points/show", { action: "test", id: name }), t("pz.aimed", { name }));
  }
  async function pointAction(body, msg) {
    if (await attempt(() => api("POST", "/api/points/show", body), msg)) await reload();
  }
  async function movePoint(name, at) {
    if (await attempt(() => api("POST", "/api/store/point", { action: "store", name, value: { at } }), t("v3d.point_moved"))) await reload();
  }
  async function zoneType(z, type) {
    const zone = { ...z, type };
    delete zone.black;
    if (await attempt(() => api("POST", "/api/calibration", { action: "room_zone", zone, old_name: z.name }), t("pz.zone_saved", { name: z.name }))) await reload();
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

  const zoneText = (z) => (z.shape === "circle"
    ? t("pz.zone_circle", { r: z.radius, lo: z.z[0], hi: z.z[1] })
    : t("pz.zone_box", { w: r3(z.x[1] - z.x[0]), d: r3(z.y[1] - z.y[0]), lo: z.z[0], hi: z.z[1] }));

  function pointCard(pt, lock, canMove) {
    if (!pt) return null;
    const at = pt.at || [0, 0, 0];
    const warn = (show().warnings || []).filter((w) => w.startsWith(`point ${pt.id} `));
    const xyz = ["x", "y", "z"].map((k, i) => el("label", { class: "hz-field" }, el("span", { text: t("pz.f_" + k) }),
      el("input", { type: "number", class: "num", step: "0.05", value: r3(at[i]), "data-pz-xyz": k, disabled: lock || undefined,
        onchange: (e) => { const v = [...at]; v[i] = +e.target.value; if (Number.isFinite(v[i])) movePoint(pt.id, v); } })));
    const fineRows = P.fine ? Object.entries(show().heads || {}).filter(([, v]) => v !== "none").map(([fid]) => {
      const f = pt.fine?.[fid] || [0, 0];
      const jog = (axis, d, label) => el("button", { class: "mini", "data-pz-fine": `${fid}:${axis}:${d > 0 ? "+" : "-"}`,
        disabled: lock || undefined, onclick: () => pointAction({ action: "fine", id: pt.id, head: fid, [axis]: d }, t("pz.fine_saved", { head: fid })) }, label);
      return el("div", { class: "row wrap pz-fine-row", "data-pz-fine-head": fid }, el("strong", { text: fid }),
        jog("pan", -0.002, "◀"), jog("pan", 0.002, "▶"), jog("tilt", -0.002, "▼"), jog("tilt", 0.002, "▲"),
        el("span", { class: "muted", text: t("pz.fine_now", { pan: (f[0] * 100).toFixed(1), tilt: (f[1] * 100).toFixed(1) }) }));
    }) : [];
    return el("div", { class: "hz-block pz-card", id: "v3d-pz-card", "data-pz-card": pt.id },
      el("div", { class: "row" }, el("strong", { class: "grow", text: pt.name }), el("span", { class: "muted", text: (pt.tags || []).join(", ") })),
      pt.at ? el("div", { class: "hc-xyz" }, ...xyz) : el("p", { class: "muted", text: t("pz.no_place") }),
      ...warn.map((w) => el("p", { class: "warn", "data-pz-warn": pt.id, text: w })),
      el("div", { class: "row wrap" },
        el("button", { class: "primary", id: "v3d-pz-test", disabled: lock || !canMove || undefined, title: canMove ? t("pz.test_tip") : t("pz.test_none"),
          onclick: () => go(pt.id) }, t("pz.test")),
        el("button", { id: "v3d-pz-fine", class: P.fine ? "on" : "", "aria-pressed": String(P.fine), disabled: !pt.at || undefined,
          onclick: () => { P.fine = !P.fine; render(); } }, t("pz.fine")),
        el("button", { class: "mini danger-text", "data-pz-del-point": pt.id, disabled: lock || undefined, onclick: () => delPoint(pt.id) }, t("pz.delete"))),
      ...fineRows,
      P.fine && !fineRows.length ? el("p", { class: "muted", text: t("pz.fine_none") }) : null);
  }

  function render() {
    let box = document.getElementById("v3d-pz-panel");
    const host = hostEl();
    document.getElementById("v3d-pz")?.classList.toggle("on", P.open || !!host);
    if (!P.open && !host) { box?.remove(); drawSelected(null); return; }
    const heads = aimable(), lock = locked();
    const sp = show();
    const points = sp.points || [];
    if (P.sel && !points.some((p) => p.id === P.sel)) P.sel = null;
    const sel = points.find((p) => p.id === P.sel) || null;
    drawSelected(sel?.at || null);
    const zones = sp.zones || view.data?.room_zones || [];
    const canMove = (pt) => Object.keys(pt?.aims || {}).length > 0;
    const help = P.mode === "aim" ? t(aimHeads().length ? "pz.help_aim" : "pz.help_aim_none")
      : P.mode === "point" ? t("pz.help_point")
      : P.mode === "zone" ? t(P.corner ? (P.shape === "circle" ? "pz.help_edge" : "pz.help_corner2") : (P.shape === "circle" ? "pz.help_centre" : "pz.help_corner1"))
        : null;
    const mig = sp.migration;
    const body = [
      host ? null : el("div", { class: "row" }, el("strong", { class: "grow", text: t("pz.title") }),
        el("button", { class: "mini", id: "v3d-pz-close", title: t("pz.close"), onclick: () => toggle(false) }, "✕")),
      heads.length ? el("p", { class: "muted", text: t("pz.heads", { n: heads.length, heads: heads.join(", ") }) })
        : el("p", { class: "warn", id: "v3d-pz-need", text: t("pz.need_heads") }),
      lock ? el("p", { class: "warn", text: t("pz.locked") }) : null,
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
      help ? el("p", { class: "pz-help", id: "v3d-pz-help", text: help }) : null,
      el("div", { class: "row" }, el("h3", { class: "grow", text: t("pz.points") }),
        el("button", { id: "v3d-pz-add-point", class: P.mode === "point" ? "on" : "primary", disabled: lock || undefined,
          "aria-pressed": String(P.mode === "point"), onclick: () => setMode("point") }, t(P.mode === "point" ? "pz.adding" : "pz.add_point")),
        el("button", { id: "v3d-pz-starter", disabled: lock || undefined, title: t("pz.starter_tip"),
          onclick: () => pointAction({ action: "starter" }, t("pz.starter_done")) }, t("pz.starter"))),
      points.length ? el("div", { class: "pz-list", id: "v3d-pz-points", role: "listbox", "aria-label": t("pz.points") },
        ...points.map((pt) => el("div", { class: "row pz-row" + (pt.id === P.sel ? " on" : ""), "data-pz-point": pt.id, role: "option",
          "aria-selected": String(pt.id === P.sel) },
        el("button", { class: "pz-pick grow", "data-pz-pick": pt.id, onclick: () => { P.sel = P.sel === pt.id ? null : pt.id; P.fine = false; render(); } },
          el("span", { class: "pz-dot", style: `background:${pt.colour}` }), el("span", { class: "grow", text: pt.name }),
          el("span", { class: "muted", text: pt.shared ? (pt.tags || [])[0] || "" : t("pz.legacy") })),
        el("button", { class: "mini", "data-pz-go": pt.id, disabled: lock || !canMove(pt) || undefined, title: t("pz.test_tip"), onclick: () => go(pt.id) }, t("pz.go")))))
        : el("p", { class: "muted", text: t("pz.no_points") }),
      pointCard(sel, lock, canMove(sel)),
      el("div", { class: "row" }, el("h3", { class: "grow", text: t("pz.zones") }),
        el("button", { id: "v3d-pz-add-zone", class: P.mode === "zone" ? "on" : "primary", disabled: lock || undefined,
          "aria-pressed": String(P.mode === "zone"), onclick: () => setMode("zone") }, t(P.mode === "zone" ? "pz.adding" : "pz.add_zone"))),
      zones.length ? el("div", { class: "pz-list", id: "v3d-pz-zones" }, ...zones.map((z) => el("div", { class: "row pz-zone", "data-pz-zone": z.name, "data-type": z.type || (z.black ? "black" : "keep_out") },
        el("span", { class: "pz-sq" }),
        el("span", { class: "grow" }, el("span", { text: z.name }), el("br"), el("span", { class: "muted", text: zoneText(z) })),
        el("select", { "data-pz-zone-type": z.name, "aria-label": t("pz.zone_type", { name: z.name }), disabled: lock || undefined,
          onchange: (e) => zoneType(z, e.target.value) },
        ...["keep_out", "black", "allowed"].map((k) => el("option", { value: k, selected: (z.type || (z.black ? "black" : "keep_out")) === k || undefined }, t("pz.type_" + k)))),
        el("button", { class: "mini danger-text", "data-pz-del-zone": z.name, disabled: lock || undefined, onclick: () => delZone(z.name) }, "✕"))))
        : el("p", { class: "muted", text: t("pz.no_zones") }),
      el("div", { class: "row wrap" },
        el("select", { id: "v3d-pz-shape", "aria-label": t("pz.shape"), onchange: (e) => { P.shape = e.target.value; P.corner = null; drawMarker(null); render(); } },
          ...["box", "circle"].map((s) => el("option", { value: s, selected: P.shape === s || undefined }, t("pz.shape_" + s)))),
        el("label", { class: "hz-field" }, el("span", { text: t("pz.from_m") }),
          el("input", { id: "v3d-pz-lo", type: "number", step: "0.1", value: P.lo, oninput: (e) => { P.lo = e.target.value; } })),
        el("label", { class: "hz-field" }, el("span", { text: t("pz.to_m") }),
          el("input", { id: "v3d-pz-hi", type: "number", step: "0.1", value: P.hi, oninput: (e) => { P.hi = e.target.value; } }))),
      el("label", { class: "check" }, el("input", { type: "checkbox", id: "v3d-pz-safe", checked: sp.safe_park || undefined, disabled: lock || undefined,
        onchange: (e) => safePark(e.target.checked) }), el("span", { text: t("pz.safe_park") })),
      mig ? el("details", { id: "v3d-pz-report" }, el("summary", { text: t("pz.report", { date: mig.date || "" }) }),
        el("ul", {}, ...(mig.report || []).map((line) => el("li", { text: line })))) : null,
      !mig && (sp.legacy || []).length ? el("div", { class: "row wrap", id: "v3d-pz-legacy" },
        el("span", { class: "muted grow", text: t("pz.legacy_help", { n: sp.legacy.length }) }),
        el("button", { id: "v3d-pz-migrate", disabled: lock || undefined, onclick: () => {
          if (confirm(t("pz.migrate_q"))) pointAction({ action: "migrate" }, t("pz.migrated"));
        } }, t("pz.migrate"))) : null,
    ];
    if (host) {
      box?.remove();
      host.replaceChildren(el("div", { id: "v3d-pz-panel", class: "v3d-pz in-tab", role: "region", "aria-label": t("pz.title") }, ...body.filter(Boolean)));
      return;
    }
    const at = box && !box.classList.contains("in-tab") ? { left: box.style.left, top: box.style.top } : { left: "12px", top: "56px" };
    box?.remove();
    box = el("div", { id: "v3d-pz-panel", class: "v3d-match v3d-pz", role: "dialog", "aria-label": t("pz.title") }, ...body.filter(Boolean));
    box.style.left = at.left; box.style.top = at.top;
    document.body.append(box);
  }
  P.render = render;

  function preTick() { // v24: heads selected in Setup are pre-ticked for Aim
    const cal = new Set(aimable());
    const sel = (view.selected?.() || []).filter((id) => cal.has(id));
    if (sel.length) { P.ticks = new Set(sel); saveTicks(); }
  }
  P.preTick = preTick;
  function toggle(on = !P.open) {
    if (on && !P.open) {
      preTick();
      if (view.setup?.setup && view.setup.tab === "pz") view.setTab?.("stage"); // v26: one Points & zones panel at a time
    }
    P.open = on;
    if (!on) { P.mode = null; P.corner = null; drawMarker(null); }
    render();
  }
  P.toggle = toggle;
  P.closeFloating = () => { // v26: Setup's tab took over
    if (!P.open) return;
    P.open = false;
    document.getElementById("v3d-pz-panel")?.remove();
  };
  P.nudge = () => { // after an Axis set / Beam match save: point at the next step
    const b = document.getElementById("v3d-pz");
    if (!b) return;
    b.classList.add("nudge");
    setTimeout(() => b.classList.remove("nudge"), 6000);
  };

  view.hooks.state.push((v) => {
    const box = document.getElementById("v3d-extra");
    if (box && !document.getElementById("v3d-pz")) {
      box.append(el("button", { id: "v3d-pz", class: "toggle", title: t("pz.tip"),
        onclick: () => toggle() }, t("pz.button")));
    }
  });
  view.hooks.frame.push((v, d) => { // gig lock on / off: the adds and deletes follow
    const lock = !!d.gig_lock;
    if (P.lock === lock) return;
    P.lock = lock;
    if (lock) { P.mode = null; P.corner = null; drawMarker(null); } // Aim mode too
    if (shown()) render();
  });
  view.hooks.static?.push?.(() => shown() && render());
}
