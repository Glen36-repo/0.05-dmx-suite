// 3D view live light (v13 Part C): the frame feed (/api/frames3d: every universe after the rule layer - the bytes
// the outputs get), decoded per light (decode.js) and drawn: each lens / pixel segment glows in its output colour
// through the v10 display chain (display gain as on the Live page), black = dark (rule 4 visible); washes and bars
// tint the surface they face; strobe flashes (or a steady 50 % with a badge when Reduce flashing is on); the status
// strip says what's on (MASTER / DRUM / BLACKOUT, grand master, haze, what's playing, fps, feed age).
// Colours are eased one frame behind so 30 fps drawing looks smooth; a drum hit comes in at once.
import * as THREE from "../vendor/three.module.min.js";
import { cmd, get } from "../api.js";
import { el, remember } from "../dom.js";
import { t } from "../i18n.js";
import { decodeAll, universes } from "./decode.js";
import { disposeTree, keep } from "./dispose.js";

const SPILL = keep(new THREE.CircleGeometry(1, 32));

function spillFor(view, g) {
  const st = g.userData.style;
  if (!["bar", "wash", "par", "kick"].includes(st)) return null;
  const m = new THREE.Mesh(SPILL, new THREE.MeshBasicMaterial({ color: 0x000000, transparent: true, opacity: 1, blending: THREE.AdditiveBlending,
    depthWrite: false }));
  const p = g.userData.place;
  const f = (p.face || 0) * Math.PI / 180;
  const ahead = st === "bar" ? 0.6 : 1.0;
  m.position.set(p.at[0] - Math.sin(f) * ahead, p.at[1] - Math.cos(f) * ahead, 0.004); // the floor in front
  const r = st === "bar" ? 1.1 : st === "kick" ? 0.6 : 1.3;
  m.scale.set(r, r * 0.7, 1);
  m.rotation.z = -f;
  m.userData.spill = g.userData.id;
  view.stageScene.scene.add(m);
  return m;
}

export function install(view) {
  const live = { cur: {}, prev: {}, at: 0, recv: 0, fps: 0, seq: 0, info: null };
  view.live = live;
  view.state.reduce_flash ??= matchMedia("(pointer: coarse)").matches; // on by default for phones
  let es = null;
  let spills = new Map();
  let drawn = 0, fpsAt = performance.now();

  const connect = () => {
    es?.close();
    es = new EventSource(`/api/frames3d?rate=${view.state.rate || 20}`);
    es.onmessage = (ev) => {
      const d = JSON.parse(ev.data);
      if (!view.data) return;
      if (d.files_rev !== undefined && d.files_rev !== view.data.files_rev && !live.reloading) {
        live.reloading = true; // the show files changed: places, types or props may have
        view.loadStatic().finally(() => { live.reloading = false; spills.forEach((m) => { disposeTree(m); m?.removeFromParent(); }); spills = new Map(); });
      }
      live.prev = live.cur;
      live.cur = decodeAll(view.data, universes(d.u));
      live.raw = d;
      live.at = performance.now();
      live.recv = d.t;
      live.seq = d.seq;
      live.info = d;
      for (const fn of view.hooks.frame) fn(view, d);
    };
    es.onerror = () => {}; // EventSource reconnects by itself
  };
  view.closeFeed = () => es?.close();
  window.addEventListener("pagehide", () => es?.close()); // closing the window stops its feed at once

  const colour = new THREE.Color();
  const mix = (a, b, k) => (a === undefined ? b : a + (b - a) * k);
  const gain = () => 2 ** (Number(remember.get("sim.gain", 0)) || 0);

  view.hooks.static.push(() => { if (!es) connect(); });
  view.hooks.tick.push((v, dt, now) => {
    const k = Math.min(1, (now - live.at) / 50); // ease toward the newest frame over ~one feed step
    const g2 = gain();
    for (const [id, g] of view.stageScene.lights) {
      const s = live.cur[id], p = live.prev[id] || s;
      const lenses = g.userData.lenses;
      if (!s || !lenses.length) continue;
      let flash = 1;
      if (s.strobe) flash = view.state.reduce_flash ? 0.5 : (Math.floor((now / 1000) * s.strobe * 2) % 2 === 0 ? 1 : 0);
      g.userData.strobing = !!s.strobe;
      const cols = s.pixels ? s.pixels : [s];
      const prevCols = p?.pixels ? p.pixels : [p || s];
      let sum = [0, 0, 0];
      lenses.forEach((lens, i) => {
        const c = cols[Math.min(i, cols.length - 1)], q = prevCols[Math.min(i, prevCols.length - 1)] || c;
        const rgb = c.rgb.map((x, j) => mix(q.rgb?.[j], x, k) * flash * g2);
        sum = sum.map((x, j) => x + rgb[j] / lenses.length);
        colour.setRGB(rgb[0], rgb[1], rgb[2], THREE.LinearSRGBColorSpace);
        lens.material.emissive.copy(colour);
        lens.material.emissiveIntensity = 1.6;
      });
      g.userData.rgb = sum; // for beams / pools (Part D)
      if (!spills.has(id)) spills.set(id, spillFor(view, g));
      const sp = spills.get(id);
      if (sp) {
        colour.setRGB(sum[0] * 0.12, sum[1] * 0.12, sum[2] * 0.12, THREE.LinearSRGBColorSpace);
        sp.material.color.copy(colour);
      }
    }
    drawn++;
    if (now - fpsAt > 1000) { live.fps = Math.round((drawn * 1000) / (now - fpsAt)); drawn = 0; fpsAt = now; }
    status(view, live);
  });

  view.reloadStatic = async () => { view.data = await get("/api/view3d"); };
}

function status(view, live) {
  const d = live.info;
  const box = document.getElementById("v3d-status");
  if (!d) {
    box.textContent = t("v3d.waiting");
    return;
  }
  const age = Math.max(0, Date.now() / 1000 - d.t);
  const sim = !!view.data?.simulator; // v26.1: the Simulator badge sits here, beside fps (it used to cover the toolbar)
  const held = d.held_heads || []; // H: heads held by Test / aim - tap one to let it go
  const sig = [d.master, d.drum, d.blackout, d.grand, d.haze?.level, d.describe, live.fps, Math.round(age * 10), sim, d.standby,
    held.map((h) => h.id).join(",")].join("|");
  if (box.dataset.sig === sig) return;
  box.dataset.sig = sig;
  const onoff = (on, key) => el("span", { class: on ? "" : "off", "data-st": key }, el("b", { text: t("v3d.st_" + key) }), ` ${t(on ? "v3d.on" : "v3d.off")}`);
  box.replaceChildren(
    d.standby ? el("span", { class: "standby", id: "v3d-standby", "data-st": "standby", text: t("standby.badge", { name: d.standby }) }) : "", // v27
    ...held.map((h) => el("button", { type: "button", class: "mini held-badge", "data-held": h.id, title: t("held.tap_release"),
      onclick: () => cmd("release_positions", { heads: [h.id] }) }, t("held.badge", { head: h.id }))),
    onoff(d.master, "master"), onoff(d.drum, "drum"),
    el("span", { "data-st": "blackout", class: d.blackout ? "off" : "" }, el("b", { text: t("v3d.st_blackout") }), ` ${t(d.blackout ? "v3d.on" : "v3d.off")}`),
    el("span", { text: t("v3d.st_grand", { n: Math.round(d.grand * 100) }) }),
    el("span", { text: t("v3d.st_haze", { n: Math.round((d.haze?.level || 0) * 100), mode: d.haze?.mode || "off" }) }),
    el("span", { class: "grow", text: d.describe || "" }),
    sim ? el("span", { class: "sim", id: "v3d-sim", text: t("v3d.simulator") }) : "",
    el("span", { text: t("v3d.st_fps", { n: live.fps }) }),
    el("span", { "data-st": "age", text: t("v3d.st_age", { ms: Math.round(age * 1000) }) }));
  if (!d.master || d.blackout) box.title = t(d.blackout ? "v3d.why_blackout" : "v3d.why_master");
  else box.title = "";
}
