// The 3D view window (v13): its own page (/3d) and entry module - nothing of this (three.js included) loads in the
// main window. A viewer only: it never changes a frame or writes DMX, and works under gig lock (camera only).
// Parts: static scene + window (B), live light (C: live.js), heads and beams (D: beams.js), setup and interaction
// (E: setup.js), extras (F). The window remembers its camera, overlays, quality and haze per machine.
import * as THREE from "../vendor/three.module.min.js";
import { api, get, toast } from "../api.js";
import { el } from "../dom.js";
import { apply, load, t } from "../i18n.js";
import { CameraRig } from "./camera.js";
import { OVERLAYS, StageScene } from "./scene.js";
import { buildToolbar } from "./toolbar.js";

const params = new URLSearchParams(location.search);
const VIEW = params.get("view") || "1";
const PHONE = matchMedia("(pointer: coarse) and (max-width: 900px)").matches;
const FPS = { low: 20, medium: 30, high: 60 };
const DEFAULT_OVERLAYS = { centrelines: true, marks: false, points: true, zones: true, limits: false, names: true, grid: true, axes: false };

// v14: the v13 "labels" overlay is now "names" (a window saved with labels off comes back with Names off)
export function overlaysFrom(saved) {
  const o = { ...DEFAULT_OVERLAYS, ...(saved || {}) };
  if (saved && "labels" in saved && !("names" in saved)) o.names = !!saved.labels;
  delete o.labels;
  return o;
}

export class View {
  constructor() {
    this.hooks = { frame: [], static: [], tick: [], state: [] }; // later parts plug in here
    this.state = { overlays: { ...DEFAULT_OVERLAYS }, quality: PHONE ? "low" : "medium", camera: null, fullscreen: false,
      haze: { mode: "auto", level: 50 }, cameras: {} };
    this.frames = 0; // frames drawn (tests: a hidden window draws none)
    this.level = "medium"; // the level Auto has settled on
    this.data = null;
    this._slow = 0;
    this._clear = 0;
  }

  async boot() {
    await load();
    apply();
    document.title = t("v3d.title");
    const saved = await get(`/api/view3d/window?view=${encodeURIComponent(VIEW)}`).catch(() => null);
    if (saved?.state) this.state = { ...this.state, ...saved.state, overlays: overlaysFrom(saved.state.overlays) };
    if (PHONE && !saved?.state?.quality) this.state.quality = "low";
    const canvas = document.createElement("canvas");
    let gl = null;
    try {
      gl = params.get("nowebgl") ? null : canvas.getContext("webgl2", { antialias: true, preserveDrawingBuffer: true });
    } catch { gl = null; }
    if (!gl) return this.fallback();
    this.renderer = new THREE.WebGLRenderer({ canvas, context: gl, antialias: true, preserveDrawingBuffer: true });
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    document.getElementById("v3d-stage").append(canvas);
    canvas.addEventListener("webglcontextlost", (e) => { e.preventDefault(); this.stopped(); });
    this.stageScene = new StageScene();
    this.cam3 = new THREE.PerspectiveCamera(50, 1, 0.05, 200);
    await this.loadStatic();
    this.camera = new CameraRig(this.cam3, canvas, this.data.stage, () => this.data?.room_zones || []);
    this.camera.onChange = () => this.saveSoon();
    if (this.state.camera) this.camera.restore(this.state.camera);
    buildToolbar(this);
    this.setQuality(this.state.quality, false);
    window.addEventListener("resize", () => this.resize());
    this.resize();
    document.addEventListener("visibilitychange", () => { if (!document.hidden) this.loop(); });
    for (const fn of this.hooks.state) fn(this);
    this.last = performance.now();
    this.loop();
    document.body.classList.add("ready");
    window.__v3d = this; // tests and the screenshot tool reach the view here
    this.THREE = THREE; // v26.1: tests project points to the screen
  }

  async loadStatic() {
    this.data = await get("/api/view3d");
    if (this.data.room?.kick_logo) for (const f of this.data.fixtures) if (f.kind === "kick") f.logo = "/api/view3d/logo";
    this.stageScene.build(this.data, this.state.overlays);
    for (const fn of this.hooks.static) fn(this, this.data);
    this.badges();
  }

  badges() {
    const c = this.data.counts || {};
    const bits = [];
    if (c.not_confirmed) bits.push(el("span", { class: "badge warn", id: "v3d-unconfirmed", text: t("v3d.not_confirmed", { n: c.not_confirmed }) }));
    if (c.approximate) bits.push(el("span", { class: "badge", id: "v3d-approx", text: t("v3d.approximate", { n: c.approximate }) }));
    document.getElementById("v3d-badges").replaceChildren(...bits);
  }

  fallback() {
    const f = document.getElementById("v3d-fallback");
    f.replaceChildren(el("h2", { text: t("v3d.no_webgl") }), el("p", { text: t("v3d.no_webgl_help") }),
      el("a", { href: "/", class: "button primary", id: "v3d-2d" }, t("v3d.open_2d")));
    f.classList.remove("hidden");
    document.body.classList.add("ready", "v3d-nogl");
  }

  stopped() {
    this.dead = true;
    const f = document.getElementById("v3d-fallback");
    f.replaceChildren(el("h2", { text: t("v3d.stopped") }), el("button", { class: "primary", id: "v3d-reload", onclick: () => location.reload() }, t("v3d.reload")));
    f.classList.remove("hidden");
  }

  resize() {
    if (!this.renderer) return;
    const w = window.innerWidth, h = window.innerHeight;
    this.renderer.setSize(w, h, false);
    this.renderer.domElement.style.width = w + "px";
    this.renderer.domElement.style.height = h + "px";
    this.cam3.aspect = w / Math.max(1, h);
    this.cam3.updateProjectionMatrix();
    this.saveSoon();
  }

  setOverlay(k, on) {
    this.state.overlays[k] = on;
    this.stageScene.setOverlay(k, on);
    this.saveSoon();
  }

  setQuality(q, save = true) {
    this.state.quality = q;
    this.level = q === "auto" ? (this.level === "auto" ? "medium" : this.level || "medium") : q;
    this.applyLevel();
    if (save) this.saveSoon();
  }

  applyLevel() {
    const dpr = window.devicePixelRatio || 1;
    this.renderer.setPixelRatio(this.level === "low" ? 1 : this.level === "medium" ? Math.min(dpr, 1.5) : dpr);
    document.body.dataset.level = this.level;
    for (const fn of this.hooks.state) fn(this);
  }

  // Auto: drop a level when a frame takes > 25 ms for 2 s; climb back after 10 s clear
  autoQuality(ms, dt) {
    if (this.state.quality !== "auto") return;
    const order = ["low", "medium", "high"];
    const i = order.indexOf(this.level);
    if (ms > 25) { this._slow += dt; this._clear = 0; } else { this._clear += dt; this._slow = 0; }
    if (this._slow > 2 && i > 0) { this.level = order[i - 1]; this._slow = 0; this.applyLevel(); }
    if (this._clear > 10 && i < 2) { this.level = order[i + 1]; this._clear = 0; this.applyLevel(); }
  }

  toggleFull() {
    if (window.pywebview?.api?.full_3d) {
      window.pywebview.api.full_3d(VIEW);
      this.state.fullscreen = !this.state.fullscreen;
    } else if (document.fullscreenElement) document.exitFullscreen();
    else document.documentElement.requestFullscreen?.().catch(() => toast(t("v3d.full_refused"), true));
    this.saveSoon();
  }

  saveCamera() {
    const name = (prompt(t("v3d.save_view_prompt")) || "").trim();
    if (!name) return;
    const rig = this.data.rig;
    this.state.cameras = { ...(this.state.cameras || {}), [rig]: { ...((this.state.cameras || {})[rig] || {}), [name]: this.camera.state() } };
    this.saveSoon();
    toast(t("v3d.view_saved", { name }));
  }

  saveSoon() {
    clearTimeout(this._saveTimer);
    this._saveTimer = setTimeout(() => this.save(), 600);
  }

  save() {
    if (!this.camera) return;
    this.state.camera = this.camera.state();
    const win = { x: window.screenX, y: window.screenY, width: window.outerWidth, height: window.outerHeight };
    api("POST", "/api/view3d/window", { view: VIEW, state: { ...this.state, window: win } }).catch(() => {});
  }

  loop() {
    if (this._raf || this.dead) return;
    const step = (now) => {
      this._raf = null;
      if (document.hidden || this.dead) return; // drawing stops while hidden / minimised; resumes on show
      this._raf = requestAnimationFrame(step);
      const min = 1000 / (FPS[this.level] || 30) - 1;
      if (now - this.last < min) return;
      const dt = Math.min(0.25, (now - this.last) / 1000);
      this.last = now;
      const t0 = performance.now();
      this.camera.tick(dt);
      for (const fn of this.hooks.tick) fn(this, dt, now);
      this.stageScene.zoneFaces(this.cam3.position, this.setup?.setup && this.setup.tab === "pz"); // v26.1
      if (this.frames % 6 === 0) { // v26.1: point labels clear of the light names and of each other
        const sz = this.renderer.getSize(new THREE.Vector2());
        this.stageScene.declutter(this.cam3, sz.x, sz.y, this.pz?.shown?.() ? this.pz.sel : null);
      }
      this.renderer.render(this.stageScene.scene, this.cam3);
      this.frames++;
      this.autoQuality(performance.now() - t0, dt);
    };
    this._raf = requestAnimationFrame(step);
  }
}

// parts C-F register their hooks on import (each module adds to View.prototype / the hooks list)
export const view = new View();
const parts = ["./live.js", "./beams.js", "./setup.js", "./extras.js", "./match.js", "./headsetup.js", "./pointszones.js"]; // v14 beam match, v22.2 Set up head (was v22 Axis set), v22.1 Points & zones
Promise.all(parts.map((p) => import(p).then((m) => m.install?.(view)).catch((e) => {
  if (!String(e).includes("Failed to fetch dynamically imported module") && !String(e).includes("404")) console.error(e);
}))).then(() => view.boot()).then(() => {
  // v24: deep links (/3d?setup=heads&head=<id>); the desktop app sends the same to an open 3D window.
  // v26.1: /3d?setup=pz opens Setup on the Points & zones tab (the Calibrate heads wizard's last step links here)
  window.__v3dDeep = (q = {}) => {
    if (!view.stageScene) return null;
    if (q.setup === "pz") return view.pz?.toggle(true);
    return q.setup === "heads" ? view.axis?.deep(q.head || null) : null;
  };
  if (params.get("setup")) window.__v3dDeep({ setup: params.get("setup"), head: params.get("head") });
}).catch((e) => { console.error(e); view.stopped?.(); });
export { OVERLAYS };
