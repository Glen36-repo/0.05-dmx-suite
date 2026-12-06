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
  const P = { open: false, mode: null, corner: null, shape: "box", lo: "0", hi: "2.2", ticks: new Set(loadTicks()) };
  view.pz = P;
  let marker = null;

  const locked = () => !!(P.lock ?? view.live?.info?.gig_lock);
  const calibrated = () => (view.data?.fixtures || []).filter((f) => f.place?.calibrated).map((f) => f.id);
  // v26 B2: the panel lives in Setup's Points & zones tab when that tab is open; else the floating panel (the toolbar
  // button; it still shows, read-only, under gig lock when Setup is closed)
  const hostEl = () => (!P.open && view.setup?.setup && view.setup.tab === "pz" ? document.getElementById("v3d-pz-host") : null);
  const shown = () => P.open || !!hostEl();
  P.active = () => shown() && !!P.mode;
  const saveTicks = () => { try { sessionStorage.setItem(TICKS_KEY, JSON.stringify([...P.ticks])); } catch { /* private mode */ } };
  const aimHeads = () => calibrated().filter((id) => P.ticks.has(id)); // only the ticked heads, never the rest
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
      const name = slug(prompt(t("v3d.point_name")));
      if (!name) return;
      if (!NAME.test(name)) return toast(t("cal.point_name_bad"), true);
      const at = [r3(p.x), r3(p.y), r3(Math.max(0, p.z))];
      if (await attempt(() => api("POST", "/api/store/point", { action: "store", name, value: { at } }), t("v3d.point_saved", { name }))) {
        P.mode = null;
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

  async function go(name, at) {
    const heads = calibrated();
    if (!heads.length) return toast(t("pz.need_heads"), true);
    await attempt(() => api("POST", "/api/aim", { fixtures: heads, x: at[0], y: at[1], z: at[2] ?? 0 }), t("pz.aimed", { name }));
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

  function render() {
    let box = document.getElementById("v3d-pz-panel");
    const host = hostEl();
    document.getElementById("v3d-pz")?.classList.toggle("on", P.open || !!host);
    if (!P.open && !host) { box?.remove(); return; }
    const heads = calibrated(), lock = locked();
    const points = Object.entries(view.data?.points || {});
    const zones = view.data?.room_zones || [];
    const help = P.mode === "aim" ? t(aimHeads().length ? "pz.help_aim" : "pz.help_aim_none")
      : P.mode === "point" ? t("pz.help_point")
      : P.mode === "zone" ? t(P.corner ? (P.shape === "circle" ? "pz.help_edge" : "pz.help_corner2") : (P.shape === "circle" ? "pz.help_centre" : "pz.help_corner1"))
        : null;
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
      el("h3", { text: t("pz.points") }),
      points.length ? el("div", { class: "pz-list", id: "v3d-pz-points" }, ...points.map(([name, at]) => el("div", { class: "row", "data-pz-point": name },
        el("span", { class: "grow", text: `${name} · ${at.map((v) => r3(v)).join(", ")} m` }),
        el("button", { class: "mini", "data-pz-go": name, disabled: !heads.length || undefined, onclick: () => go(name, at) }, t("pz.go")),
        el("button", { class: "mini danger-text", "data-pz-del-point": name, disabled: lock || undefined, onclick: () => delPoint(name) }, "✕"))))
        : el("p", { class: "muted", text: t("pz.no_points") }),
      el("button", { id: "v3d-pz-add-point", class: P.mode === "point" ? "on" : "primary", disabled: lock || undefined,
        "aria-pressed": String(P.mode === "point"), onclick: () => setMode("point") }, t(P.mode === "point" ? "pz.adding" : "pz.add_point")),
      el("h3", { text: t("pz.zones") }),
      zones.length ? el("div", { class: "pz-list", id: "v3d-pz-zones" }, ...zones.map((z) => el("div", { class: "row", "data-pz-zone": z.name },
        el("span", { class: "grow", text: `${z.name} · ${zoneText(z)}` }),
        el("button", { class: "mini danger-text", "data-pz-del-zone": z.name, disabled: lock || undefined, onclick: () => delZone(z.name) }, "✕"))))
        : el("p", { class: "muted", text: t("pz.no_zones") }),
      el("div", { class: "row wrap" },
        el("select", { id: "v3d-pz-shape", "aria-label": t("pz.shape"), onchange: (e) => { P.shape = e.target.value; P.corner = null; drawMarker(null); render(); } },
          ...["box", "circle"].map((s) => el("option", { value: s, selected: P.shape === s || undefined }, t("pz.shape_" + s)))),
        el("label", { class: "hz-field" }, el("span", { text: t("pz.from_m") }),
          el("input", { id: "v3d-pz-lo", type: "number", step: "0.1", value: P.lo, oninput: (e) => { P.lo = e.target.value; } })),
        el("label", { class: "hz-field" }, el("span", { text: t("pz.to_m") }),
          el("input", { id: "v3d-pz-hi", type: "number", step: "0.1", value: P.hi, oninput: (e) => { P.hi = e.target.value; } }))),
      el("button", { id: "v3d-pz-add-zone", class: P.mode === "zone" ? "on" : "primary", disabled: lock || undefined,
        "aria-pressed": String(P.mode === "zone"), onclick: () => setMode("zone") }, t(P.mode === "zone" ? "pz.adding" : "pz.add_zone")),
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
    const cal = new Set(calibrated());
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
