// 3D view extras (v13 Part F): more windows (/3d?view=2 ...; each keeps its own camera), Always on top (desktop app),
// Reopen with the app, slow auto-orbit, Reduce flashing, feed rate, Screenshot (PNG of the view as shown, with an
// optional rig / look caption), and the window's side of Claude's snapshot_3d / open_3d (requests on the feed).
import * as THREE from "../vendor/three.module.min.js";
import { api, toast } from "../api.js";
import { el } from "../dom.js";
import { t } from "../i18n.js";
import { PRESETS } from "./camera.js";
import { textSprite } from "./scene.js";

// v22 Axis set gizmo at a head: X red (stage right), Y green (the way the Y touch asks), Z blue (up; v22.1: down
// for a hung head, the way its Z touch points), each tip labelled in its colour (the panel uses the same colours);
// the head's floor X and Y lines (dashed, through the point under it); its height as a level line on the walls.
export const AXIS_COLOURS = { x: "#e5484d", y: "#30a46c", z: "#3e63dd", down: "#3e63dd" };
export function axisGizmo(pos, { yDir = -1, zDir = 1, stage = { width: 6, depth: 4 } } = {}) {
  const g = new THREE.Group();
  g.userData.gizmo = true;
  const o = new THREE.Vector3(...pos);
  for (const [axis, dir] of [["x", [1, 0, 0]], ["y", [0, yDir, 0]], ["z", [0, 0, zDir]]]) {
    const col = new THREE.Color(AXIS_COLOURS[axis]).getHex();
    const arrow = new THREE.ArrowHelper(new THREE.Vector3(...dir), o, 0.8, col, 0.18, 0.1);
    arrow.line.geometry.userData.shared = arrow.cone.geometry.userData.shared = true; // three's own, used by every arrow
    g.add(arrow);
    const lab = textSprite(axis.toUpperCase(), AXIS_COLOURS[axis]);
    lab.position.set(pos[0] + dir[0] * 1.0, pos[1] + dir[1] * 1.0, pos[2] + dir[2] * 1.0);
    lab.userData.gizmoLabel = axis;
    g.add(lab);
  }
  const dashed = (a, b, col) => {
    const geo = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(...a), new THREE.Vector3(...b)]);
    const line = new THREE.Line(geo, new THREE.LineDashedMaterial({ color: col, dashSize: 0.15, gapSize: 0.1 }));
    line.computeLineDistances();
    g.add(line);
  };
  const w = stage.width / 2, d = stage.depth;
  dashed([-w, pos[1], 0.005], [w, pos[1], 0.005], 0xe5484d); // floor X line through the point under the head
  dashed([pos[0], -1.5, 0.005], [pos[0], d, 0.005], 0x30a46c); // floor Y line
  dashed([-w, d - 0.005, pos[2]], [w, d - 0.005, pos[2]], 0xcccccc); // level line: back wall
  dashed([w - 0.005, 0, pos[2]], [w - 0.005, d, pos[2]], 0xcccccc); // and the side walls
  dashed([-w + 0.005, 0, pos[2]], [-w + 0.005, d, pos[2]], 0xcccccc);
  return g;
}

const VIEW = new URLSearchParams(location.search).get("view") || "1";

// the picture as it is now (optionally a camera preset and size), as a data URL; the view is put back afterwards
export function capture(view, { camera = "", width = 0, height = 0, caption = false } = {}) {
  const r = view.renderer;
  const before = view.camera.state();
  const size = { w: r.domElement.width, h: r.domElement.height, pr: r.getPixelRatio() };
  if (camera && PRESETS.includes(camera)) view.camera.go(camera);
  if (width && height) {
    r.setPixelRatio(1);
    r.setSize(width, height, false);
    view.cam3.aspect = width / height;
    view.cam3.updateProjectionMatrix();
  }
  for (const fn of view.hooks.tick) fn(view, 0, performance.now()); // the latest frame on every light
  r.render(view.stageScene.scene, view.cam3);
  let url = r.domElement.toDataURL("image/png");
  if (caption) {
    const c = document.createElement("canvas");
    c.width = r.domElement.width;
    c.height = r.domElement.height;
    const ctx = c.getContext("2d");
    ctx.drawImage(r.domElement, 0, 0);
    const text = [view.data.rig, view.live?.info?.describe].filter(Boolean).join(" · ");
    ctx.font = `600 ${Math.round(c.height / 32)}px system-ui, sans-serif`;
    ctx.fillStyle = "rgba(0,0,0,0.6)";
    ctx.fillRect(0, c.height - c.height / 18, c.width, c.height / 18);
    ctx.fillStyle = "#e8e8f0";
    ctx.fillText(text, 12, c.height - c.height / 18 / 3);
    url = c.toDataURL("image/png");
  }
  if (width && height) {
    r.setPixelRatio(size.pr);
    view.resize();
  }
  if (camera) view.camera.restore(before);
  return url;
}

// v22: a faint circle of diameter d (m) on the floor at the shape's centre while the Master size is moved
let outline = null, outlineTimer = null;
function sizeOutline(v, c) {
  const scene = v.stageScene?.scene;
  if (!scene) return;
  if (outline) { scene.remove(outline); outline.geometry.dispose(); }
  const r = Math.max(0.05, +c.d / 2), [x, y, z] = c.centre || [0, 2, 0];
  const pts = [];
  for (let i = 0; i < 96; i++) { const a = (i / 96) * Math.PI * 2; pts.push(new THREE.Vector3(x + r * Math.cos(a), y + r * Math.sin(a), z + 0.01)); }
  outline = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(pts),
    new THREE.LineBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.45 }));
  outline.userData.sizeOutline = +c.d;
  scene.add(outline);
  clearTimeout(outlineTimer);
  outlineTimer = setTimeout(() => { if (outline) { scene.remove(outline); outline.geometry.dispose(); outline = null; } }, (c.s || 2) * 1000);
}

export function install(view) {
  view.state.orbit ??= false;
  view.hooks.frame.push(async (v, d) => {
    for (const c of d.cmds || []) {
      if (c.cmd === "snapshot" && !document.hidden) { // every open window answers; the server takes the first
        try {
          const png = capture(v, { camera: c.camera, width: c.width, height: c.height });
          await api("POST", "/api/view3d/snapshot_result", { id: c.id, png });
        } catch (e) { console.warn("snapshot failed", e); }
      } else if (c.cmd === "camera" && (c.view || "1") === VIEW && PRESETS.includes(c.camera)) v.camera.go(c.camera);
      else if (c.cmd === "size_outline") sizeOutline(v, c); // v22: the Move FX Master size, for 2 s
    }
  });
  view.hooks.state.push((v) => {
    const box = document.getElementById("v3d-extra");
    if (!box || document.getElementById("v3d-more")) return;
    v.camera.autoOrbit = !!v.state.orbit;
    const desk = !!window.pywebview?.api;
    const check = (id, key, label, on) => el("label", { class: "check" }, el("input", { type: "checkbox", id, checked: v.state[key] || undefined,
      onchange: (e) => { v.state[key] = e.target.checked; on?.(e.target.checked); v.saveSoon(); } }), el("span", { text: t(label) }));
    const rate = el("select", { id: "v3d-rate", "aria-label": t("v3d.rate"), onchange: (e) => { v.state.rate = +e.target.value; v.saveSoon(); location.reload(); } },
      ...[10, 20, 40].map((n) => el("option", { value: n, selected: (v.state.rate || 20) === n || undefined }, t("v3d.rate_n", { n }))));
    const menu = el("div", { class: "v3d-menu" },
      check("v3d-orbit", "orbit", "v3d.orbit", (on) => { v.camera.autoOrbit = on; }),
      check("v3d-reduce", "reduce_flash", "v3d.reduce_flash"),
      desk ? check("v3d-ontop", "on_top", "v3d.on_top", (on) => window.pywebview.api.on_top_3d(VIEW, on)) : null,
      el("label", { class: "check" }, el("input", { type: "checkbox", id: "v3d-reopen", onchange: (e) => api("POST", "/api/view3d/window", { view: VIEW, state: {}, reopen: e.target.checked }).catch(() => {}) }),
        el("span", { text: t("v3d.reopen") })),
      check("v3d-caption", "caption", "v3d.caption"),
      el("label", { class: "hz-field" }, el("span", { text: t("v3d.rate") }), rate),
      el("button", { id: "v3d-new", onclick: () => newWindow() }, t("v3d.new_window")));
    fetch(`/api/view3d/window?view=${VIEW}`).then((r) => r.json()).then((w) => { const c = document.getElementById("v3d-reopen"); if (c) c.checked = !!w.reopen; }).catch(() => {});
    box.append(el("button", { id: "v3d-shot", title: t("v3d.screenshot_tip"), onclick: () => screenshot(v) }, t("v3d.screenshot")),
      el("details", { class: "v3d-drop", id: "v3d-more" }, el("summary", { text: t("v3d.more") }), menu));
  });
}

function newWindow() {
  const n = String((Number(VIEW) || 1) + 1); // the next view id
  if (window.pywebview?.api?.open_3d) return window.pywebview.api.open_3d(n);
  const w = window.open(`/3d?view=${n}`, `dmx3d-${n}`, "popup,width=1000,height=640");
  if (!w) toast(t("v3d.popup_blocked"), true);
}

function screenshot(v) {
  const url = capture(v, { caption: !!v.state.caption });
  const a = el("a", { href: url, download: `${v.data.rig || "rig"}-3d-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-")}.png` });
  document.body.append(a);
  a.click();
  a.remove();
  v.lastShot = url;
  toast(t("v3d.screenshot_saved"));
}
