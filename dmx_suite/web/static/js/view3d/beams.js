// 3D view heads and beams (v13 Part D): heads turn to their DMX pan / tilt (calibrated pose, or approximate from
// place3d - badged), slewing at the type's travel speed scaled by pt_speed (Real travel) or at once (Instant); soft
// additive cones from every lit head, wash and par, as visible as the view's haze; pools where beams meet the floor,
// back wall, ceiling or a prop; one GPU spotlight per head on High; a beam through a room zone is drawn red with a
// warning (rule 8 says it never should). The haze model is the picture's only (Auto from the machine, or Fixed).
import * as THREE from "../vendor/three.module.min.js";
import { disposeTree, keep } from "./dispose.js";
import { el } from "../dom.js";
import { t } from "../i18n.js";
import { beam, hazeStep, pool, roomPlanes, segmentHitsZone, surfaceHit, travel } from "./geom3d.js";

const DEG = Math.PI / 180;
const UP = new THREE.Vector3(0, 1, 0);

const CONE = (() => {
  const g = new THREE.ConeGeometry(1, 1, 40, 1, true);
  g.translate(0, -0.5, 0); // apex at the origin, opening toward -y
  g.rotateX(Math.PI); // ... toward +y
  return keep(g);
})();
const DISC = keep(new THREE.CircleGeometry(1, 40));
// v23: scratch objects for the frame loop (nothing allocated per light per frame)
const _wp = new THREE.Vector3();
const _wq = new THREE.Quaternion();
const _qi = new THREE.Quaternion();
const _d = new THREE.Vector3();
const _dir = new THREE.Vector3();
const _n = new THREE.Vector3();
const _ax = new THREE.Vector3();
const Z = new THREE.Vector3(0, 0, 1);

function beamMaterial() {
  return new THREE.ShaderMaterial({
    uniforms: { colour: { value: new THREE.Color(0, 0, 0) }, strength: { value: 0 } },
    vertexShader: `varying float vAlong; varying vec3 vN; varying vec3 vView;
      void main() { vAlong = position.y; vec4 mv = modelViewMatrix * vec4(position, 1.0);
        vN = normalize(normalMatrix * normal); vView = normalize(-mv.xyz); gl_Position = projectionMatrix * mv; }`,
    fragmentShader: `uniform vec3 colour; uniform float strength; varying float vAlong; varying vec3 vN; varying vec3 vView;
      void main() { float edge = pow(abs(dot(vN, vView)), 1.6); float fade = (1.0 - vAlong) * 0.85 + 0.15;
        gl_FragColor = vec4(colour * strength * edge * fade, 1.0); }`,
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide,
  });
}

function poolMaterial() {
  return new THREE.MeshBasicMaterial({ color: 0x000000, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
    polygonOffset: true, polygonOffsetFactor: -2 });
}

export function install(view) {
  view.state.travel ??= "real";
  view.state.haze ??= { mode: "auto", level: 50 };
  const B = { items: new Map(), haze: 0, warnings: new Set() };
  view.beams = B;

  view.hooks.static.push((v, data) => {
    for (const it of B.items.values()) {
      for (const m of [it.cone, it.pool, it.spot, it.spot?.target]) {
        disposeTree(m); // v23: the per-beam materials (CONE / DISC are shared and kept)
        m?.removeFromParent();
      }
      it.spot?.dispose();
    }
    B.items.clear();
    B.planes = roomPlanes(data.stage, data.room);
    B.props = (data.props || []).map((p) => ({ name: p.name, at: p.at, size: p.size }));
    const scene = v.stageScene.scene;
    for (const [id, g] of v.stageScene.lights) {
      const st = g.userData.style;
      if (!["head", "wash", "par"].includes(st)) continue;
      const cone = new THREE.Mesh(CONE, beamMaterial());
      const pl = new THREE.Mesh(DISC, poolMaterial());
      cone.visible = pl.visible = false;
      cone.userData.beam = id;
      pl.userData.pool = id;
      scene.add(cone, pl);
      B.items.set(id, { g, cone, pool: pl, pan: undefined, tilt: undefined, spot: null });
    }
    limitsOverlay(v, data);
  });
  view.hooks.state.push((v) => toolbarHaze(v)); // the toolbar is built after the first static load

  view.hooks.tick.push((v, dt) => {
    const info = v.live?.info;
    const hz = v.state.haze || {};
    B.haze = hz.mode === "fixed" ? (hz.level ?? 50) / 100 : hazeStep(B.haze, info?.haze?.level || 0, dt);
    const vis = v.level === "low" ? 0 : 0.04 + 0.96 * B.haze; // Low: lenses and pools only
    const high = v.level === "high";
    const zones = v.data?.room_zones || [];
    const warn = new Set();
    for (const [id, it] of B.items) {
      const g = it.g, ud = g.userData, s = v.live?.cur?.[id];
      const rgb = ud.rgb || [0, 0, 0];
      const lvl = Math.max(...rgb);
      let pos, dir;
      if (ud.pose && ud.pan) { // a head: pan / tilt from DMX, travel toward it
        const want = s && s.panModel !== undefined ? [s.panModel, s.tiltModel] : [0.5, ud.pose.tilt_zero ?? 0.5];
        const ms = ud.type.move_speed || { pan_s: 2.5, tilt_s: 1.5 };
        const real = v.state.travel !== "instant" && !ud.type.colour_only;
        it.pan = real ? travel(it.pan, want[0], dt, ms.pan_s, s?.speed ?? 1) : want[0];
        it.tilt = real ? travel(it.tilt, want[1], dt, ms.tilt_s, s?.speed ?? 1) : want[1];
        const p = ud.pose;
        ud.pan.rotation.z = (it.pan - 0.5) * p.pan_range * DEG;
        ud.tilt.rotation.y = (it.tilt - (p.tilt_zero ?? 0.5)) * p.tilt_range * DEG;
        pos = p.pos;
        dir = beam(p, it.pan, it.tilt);
        ud.aim = { pan: it.pan, tilt: it.tilt, moving: Math.abs(it.pan - want[0]) > 1e-3 || Math.abs(it.tilt - want[1]) > 1e-3 };
      } else { // a wash / par: along its lens
        const lens = ud.lenses[0];
        if (!lens) continue;
        lens.getWorldPosition(_wp);
        lens.getWorldQuaternion(_wq);
        _d.set(0, -1, 0).applyQuaternion(_wq);
        pos = _wp.toArray();
        dir = _d.toArray();
      }
      const hit = surfaceHit(pos, dir, B.planes, B.props, 30);
      const length = hit ? hit.dist : 12;
      const deg = ud.type.beam_deg || 20;
      const r = length * Math.tan((deg * DEG) / 2);
      it.cone.position.set(...pos);
      it.cone.quaternion.setFromUnitVectors(UP, _dir.set(dir[0], dir[1], dir[2]));
      it.cone.scale.set(Math.max(0.01, r), length, Math.max(0.01, r));
      const end = hit ? hit.point : pos.map((x, i) => x + dir[i] * length);
      const crosses = ud.pose && zones.some((z) => segmentHitsZone(pos, end, z));
      if (crosses && lvl > 0.002) warn.add(id);
      const col = crosses ? [1, 0.1, 0.1] : rgb;
      it.cone.material.uniforms.colour.value.setRGB(col[0], col[1], col[2], THREE.LinearSRGBColorSpace);
      it.cone.material.uniforms.strength.value = (crosses ? 0.6 : lvl > 0 ? 0.5 : 0) * vis;
      it.cone.visible = lvl > 0.002 && vis > 0;
      if (hit && lvl > 0.002) {
        const pz = pool(dir, hit, deg);
        it.pool.position.set(...pz.centre.map((x, i) => x + pz.normal[i] * 0.006));
        it.pool.quaternion.setFromUnitVectors(Z, _n.set(pz.normal[0], pz.normal[1], pz.normal[2]));
        if (pz.axis) { // stretch along the beam's direction on the surface
          const local = _ax.set(pz.axis[0], pz.axis[1], pz.axis[2]).applyQuaternion(_qi.copy(it.pool.quaternion).invert());
          it.pool.rotateZ(Math.atan2(local.y, local.x));
        }
        it.pool.scale.set(Math.max(0.02, pz.along), Math.max(0.02, pz.across), 1);
        const k = 0.9 / Math.max(0.6, 1 + 0.08 * hit.dist);
        it.pool.material.color.setRGB(rgb[0] * k, rgb[1] * k, rgb[2] * k, THREE.LinearSRGBColorSpace);
        it.pool.visible = true;
        it.pool.userData.surface = hit.name;
        it.pool.userData.centre = pz.centre;
      } else it.pool.visible = false;
      if (high && ud.pose && !it.spot) { // High: a real light per head (lights the props properly)
        it.spot = new THREE.SpotLight(0xffffff, 0, 30, (deg * DEG) / 2, 0.4, 1.5);
        v.stageScene.scene.add(it.spot, it.spot.target);
      }
      if (it.spot) {
        it.spot.visible = high;
        it.spot.position.set(...pos);
        it.spot.target.position.set(...end);
        it.spot.color.setRGB(rgb[0], rgb[1], rgb[2], THREE.LinearSRGBColorSpace);
        it.spot.intensity = high ? lvl * 30 : 0;
      }
    }
    B.warnings = warn;
    const badge = document.getElementById("v3d-zone-warn");
    if (warn.size && !badge) document.getElementById("v3d-badges").append(el("span", { class: "badge warn", id: "v3d-zone-warn", text: t("v3d.zone_warn") }));
    else if (!warn.size && badge) badge.remove();
    if (badge && warn.size) badge.title = [...warn].join(", ");
  });
}

function limitsOverlay(v, data) {
  const grp = v.stageScene.overlays.limits;
  for (const [id, g] of v.stageScene.lights) {
    const p = g.userData.pose;
    if (!p || g.userData.type.colour_only) continue;
    const lim = data.head_limits?.[id] || { pan: [0, 1], tilt: [0, 1] };
    const pts = [];
    for (let i = 0; i <= 24; i++) {
      const pan = lim.pan[0] + ((lim.pan[1] - lim.pan[0]) * i) / 24;
      const d = beam(p, pan, lim.tilt[1]);
      pts.push(new THREE.Vector3(...p.pos), new THREE.Vector3(...p.pos.map((x, j) => x + d[j] * 2.5)));
    }
    const lines = new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(pts),
      new THREE.LineBasicMaterial({ color: 0x6a7cff, transparent: true, opacity: 0.25 }));
    lines.userData.limits = id;
    grp.add(lines);
  }
}

function toolbarHaze(v) {
  const box = document.getElementById("v3d-extra");
  if (!box || document.getElementById("v3d-haze-mode")) return;
  const hz = v.state.haze;
  const slider = el("input", { type: "range", min: 0, max: 100, id: "v3d-haze-level", value: hz.level ?? 50, "aria-label": t("v3d.haze_level"),
    disabled: hz.mode !== "fixed" || undefined, oninput: (e) => { v.state.haze = { ...v.state.haze, level: +e.target.value }; v.saveSoon(); } });
  const mode = el("select", { id: "v3d-haze-mode", "aria-label": t("v3d.haze"), title: t("v3d.haze_tip"),
    onchange: (e) => { v.state.haze = { ...v.state.haze, mode: e.target.value }; slider.disabled = e.target.value !== "fixed"; v.saveSoon(); } },
  ...["auto", "fixed"].map((m) => el("option", { value: m, selected: hz.mode === m || undefined }, t("v3d.haze_" + m))));
  const travelSel = el("select", { id: "v3d-travel", "aria-label": t("v3d.travel"), title: t("v3d.travel_tip"),
    onchange: (e) => { v.state.travel = e.target.value; v.saveSoon(); } },
  ...["real", "instant"].map((m) => el("option", { value: m, selected: v.state.travel === m || undefined }, t("v3d.travel_" + m))));
  box.append(el("span", { class: "v3d-group" }, el("span", { class: "muted", text: t("v3d.haze") }), mode, slider), travelSel);
}
