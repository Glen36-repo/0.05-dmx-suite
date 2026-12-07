// 3D view camera (v13): orbit (drag), pan (right-drag / two fingers / Shift-drag), zoom (wheel / pinch), presets
// 1-6 (Audience, Front, Top, Side, Drummer, Free), double-click to centre on a light. The camera never goes under
// the floor. z is up (the stage frame).
import * as THREE from "../vendor/three.module.min.js";

export const PRESETS = ["audience", "front", "top", "side", "drummer", "free"];

// v26.1: the Audience camera stands where the audience is - inside the Audience keep-out zone (1-2 m high). Lift it
// above any zone it's in (to the zone's top + 0.4 m, up to 4 m), else step back behind it.
export function outsideZones(pos, zones) {
  let [x, y, z] = pos;
  const inside = (zn) => {
    if (!zn?.z) return false;
    const inZ = z >= zn.z[0] && z <= zn.z[1];
    if (zn.shape === "circle") return inZ && Math.hypot(x - zn.centre[0], y - zn.centre[1]) <= zn.radius;
    return inZ && x >= zn.x[0] && x <= zn.x[1] && y >= zn.y[0] && y <= zn.y[1];
  };
  for (let i = 0; i < 4; i++) {
    const zn = (zones || []).find(inside);
    if (!zn) break;
    if (zn.z[1] + 0.4 <= 4) z = zn.z[1] + 0.4;
    else y = (zn.shape === "circle" ? zn.centre[1] - zn.radius : zn.y[0]) - 0.5;
  }
  return [x, y, z];
}

export class CameraRig {
  constructor(camera, dom, stage, zones = () => []) {
    this.camera = camera;
    this.zones = zones; // v26.1: the Audience preset stays out of the zones
    this.dom = dom;
    this.stage = stage;
    this.target = new THREE.Vector3(0, stage.depth / 2, 1);
    this.sph = new THREE.Spherical(8, 1.2, 0); // radius, polar from +z, azimuth about z (our own convention)
    this.preset = "audience";
    this.free = null; // the last manual view
    this.onChange = () => {};
    this.enabled = true;
    this.autoOrbit = false;
    this._bind();
    this.go("audience");
  }

  // from camera position / target to our spherical (polar from +z)
  _fromPos(pos) {
    const d = pos.clone().sub(this.target);
    const r = Math.max(0.3, d.length());
    this.sph.radius = r;
    this.sph.phi = Math.acos(Math.min(1, Math.max(-1, d.z / r)));
    this.sph.theta = Math.atan2(d.y, d.x);
  }

  apply() {
    const s = this.sph;
    s.phi = Math.min(Math.PI - 0.05, Math.max(0.0005, s.phi));
    const p = new THREE.Vector3(Math.sin(s.phi) * Math.cos(s.theta), Math.sin(s.phi) * Math.sin(s.theta), Math.cos(s.phi))
      .multiplyScalar(s.radius).add(this.target);
    if (p.z < 0.05) p.z = 0.05; // never under the floor
    this.camera.position.copy(p);
    this.camera.up.set(0, 0, 1);
    if (s.phi < 0.01) this.camera.up.set(0, 1, 0); // straight down: upstage at the top (as the Layout page)
    this.camera.lookAt(this.target);
    this.onChange();
  }

  go(name) {
    const st = this.stage;
    const mid = st.depth / 2;
    const views = {
      audience: [[0, -6, 1.6], [0, mid, 1.2]], // eye height 1.6 m, 6 m in front of the stage, centred
      front: [[0, -Math.max(8, st.width * 1.1), 1.5], [0, mid, 1.5]],
      top: [[0, mid, Math.max(10, st.width * 1.4)], [0, mid, 0]],
      side: [[Math.max(9, st.width * 1.3), mid, 2], [0, mid, 1.2]],
      drummer: [[0, Math.min(st.depth, 2.9), 1.3], [0, -4, 1.0]], // from the kit looking out
    };
    if (name === "free") {
      if (this.free) { this.target.fromArray(this.free.target); this._fromPos(new THREE.Vector3(...this.free.pos)); }
    } else {
      let [pos, tgt] = views[name] || views.audience;
      if (name === "audience") pos = outsideZones(pos, this.zones());
      this.target.set(...tgt);
      this._fromPos(new THREE.Vector3(...pos));
    }
    this.preset = name;
    this.apply();
  }

  // a saved view (name, per rig) or the window's own last one
  state() {
    return { preset: this.preset, pos: this.camera.position.toArray().map((v) => +v.toFixed(3)), target: this.target.toArray().map((v) => +v.toFixed(3)) };
  }

  restore(st) {
    if (!st || !st.pos) return;
    this.target.fromArray(st.target);
    this._fromPos(new THREE.Vector3(...st.pos));
    this.preset = st.preset || "free";
    if (this.preset === "free") this.free = { pos: st.pos, target: st.target };
    this.apply();
  }

  centreOn(v) {
    this.target.copy(v);
    this.sph.radius = Math.min(this.sph.radius, 5);
    this._manual();
  }

  _manual() {
    this.preset = "free";
    this.free = { pos: this.camera.position.toArray(), target: this.target.toArray() };
    this.apply();
    this.free = { pos: this.camera.position.toArray(), target: this.target.toArray() };
  }

  tick(dt) {
    if (!this.autoOrbit) return;
    this.sph.theta += dt * 0.08; // a slow turn for a display screen
    this.apply();
  }

  _pan(dx, dy) {
    const k = this.sph.radius * 0.0018;
    const right = new THREE.Vector3().setFromMatrixColumn(this.camera.matrix, 0);
    const up = new THREE.Vector3().setFromMatrixColumn(this.camera.matrix, 1);
    this.target.addScaledVector(right, -dx * k).addScaledVector(up, dy * k);
    if (this.target.z < 0) this.target.z = 0;
  }

  _bind() {
    const el = this.dom;
    const ptrs = new Map();
    let last = null;
    let pinch = null;
    el.addEventListener("contextmenu", (e) => e.preventDefault());
    el.addEventListener("pointerdown", (e) => {
      if (!this.enabled || e.target !== el) return;
      ptrs.set(e.pointerId, { x: e.clientX, y: e.clientY });
      el.setPointerCapture(e.pointerId);
      last = { x: e.clientX, y: e.clientY, pan: e.button === 2 || e.shiftKey };
    });
    el.addEventListener("pointermove", (e) => {
      if (!ptrs.has(e.pointerId)) return;
      const prev = ptrs.get(e.pointerId);
      ptrs.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (ptrs.size === 2) { // two fingers: pinch = zoom, move = pan
        const [a, b] = [...ptrs.values()];
        const d = Math.hypot(a.x - b.x, a.y - b.y);
        if (pinch) {
          this.sph.radius = Math.min(60, Math.max(0.5, this.sph.radius * (pinch / d)));
          this._pan((e.clientX - prev.x) / 2, (e.clientY - prev.y) / 2);
        }
        pinch = d;
        this._manual();
        return;
      }
      if (!last) return;
      const dx = e.clientX - last.x, dy = e.clientY - last.y;
      last.x = e.clientX;
      last.y = e.clientY;
      if (last.pan) this._pan(dx, dy);
      else {
        this.sph.theta -= dx * 0.006;
        this.sph.phi -= dy * 0.006;
      }
      this._manual();
    });
    const up = (e) => { ptrs.delete(e.pointerId); if (ptrs.size < 2) pinch = null; if (!ptrs.size) last = null; };
    el.addEventListener("pointerup", up);
    el.addEventListener("pointercancel", up);
    el.addEventListener("wheel", (e) => {
      if (!this.enabled) return;
      e.preventDefault();
      this.sph.radius = Math.min(60, Math.max(0.5, this.sph.radius * (e.deltaY > 0 ? 1.1 : 1 / 1.1)));
      this._manual();
    }, { passive: false });
  }
}
