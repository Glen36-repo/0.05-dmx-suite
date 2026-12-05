// 3D view (v13): simple solid models per kind of light, true to size and place (place3d), and props.
// Stage frame in metres, z up: x stage left -> right as the audience sees it, y downstage -> upstage.
// Each light is a THREE.Group with `userData` = {id, kind, lenses: [Mesh], pan: Object3D, tilt: Object3D, ...}.
// Lenses start dark; decode.js / main.js colour them every frame (emissive), so nothing glows that shouldn't (rule 4).
import * as THREE from "../vendor/three.module.min.js";
import { keep } from "./dispose.js";

const DEG = Math.PI / 180;
const BODY = keep(new THREE.MeshStandardMaterial({ color: 0x24242c, roughness: 0.8, metalness: 0.2 }));
const DARK = keep(new THREE.MeshStandardMaterial({ color: 0x15151a, roughness: 0.9 }));
const PROP = keep(new THREE.MeshStandardMaterial({ color: 0x3a3a42, roughness: 0.95 }));

export function lensMaterial() {
  return new THREE.MeshStandardMaterial({ color: 0x050505, emissive: 0x000000, roughness: 0.4, metalness: 0 });
}

function lensDisc(r, depth = 0.01) {
  const m = new THREE.Mesh(new THREE.CylinderGeometry(r, r, depth, 24), lensMaterial());
  m.userData.lens = true;
  return m;
}

// a moving head in its own frame (stagegeo.py): z = the yoke axis out of the base; pan turns about z, tilt turns
// the beam from z toward x (about y), so at tilt zero the beam leaves along +z. Calibration / approxPose then
// place this frame in the room.
function headModel(size) {
  const [w, , h] = size;
  const g = new THREE.Group();
  const base = new THREE.Mesh(new THREE.BoxGeometry(w, w * 0.8, h * 0.25), BODY);
  base.position.z = h * 0.125;
  g.add(base);
  // v14: the front of the base (head frame +x: where pan 0.5 with the beam tilted out points) - an arrow on top and
  // a small "display" face, so the model can be checked against the real light by eye
  const tri = new THREE.Shape();
  tri.moveTo(w * 0.45, 0); tri.lineTo(w * 0.05, w * 0.22); tri.lineTo(w * 0.05, -w * 0.22); tri.closePath();
  const arrow = new THREE.Mesh(new THREE.ShapeGeometry(tri), new THREE.MeshBasicMaterial({ color: 0xffb020, side: THREE.DoubleSide }));
  arrow.position.z = h * 0.25 + 0.002;
  arrow.userData.front = true;
  g.add(arrow);
  const display = new THREE.Mesh(new THREE.BoxGeometry(0.004, w * 0.4, h * 0.14), new THREE.MeshBasicMaterial({ color: 0x5aa0ff }));
  display.position.set(w / 2 + 0.002, 0, h * 0.125);
  display.userData.display = true;
  g.add(display);
  const pan = new THREE.Group(); // turns with pan, about z
  pan.position.z = h * 0.25;
  g.add(pan);
  for (const s of [-1, 1]) {
    const arm = new THREE.Mesh(new THREE.BoxGeometry(w * 0.3, w * 0.12, h * 0.6), BODY);
    arm.position.set(0, s * w * 0.45, h * 0.3);
    pan.add(arm);
  }
  const tilt = new THREE.Group(); // turns with tilt, about y (the yoke's arms)
  tilt.position.z = h * 0.5;
  pan.add(tilt);
  const head = new THREE.Mesh(new THREE.CylinderGeometry(w * 0.32, w * 0.36, h * 0.45, 20), BODY);
  head.rotation.x = Math.PI / 2; // cylinder axis y -> z
  tilt.add(head);
  const lens = lensDisc(w * 0.28);
  lens.rotation.x = Math.PI / 2;
  lens.position.z = h * 0.23;
  tilt.add(lens);
  return { group: g, pan, tilt, lenses: [lens], head: true };
}

function barModel(size, pixels) {
  const [len, d, h] = size;
  const g = new THREE.Group();
  const body = new THREE.Mesh(new THREE.BoxGeometry(len, d, h), BODY);
  body.position.z = h / 2;
  g.add(body);
  const n = Math.max(1, pixels || 1);
  const seg = len / n;
  const lenses = [];
  for (let i = 0; i < n; i++) {
    const lens = new THREE.Mesh(new THREE.BoxGeometry(seg * 0.82, 0.006, h * 0.7), lensMaterial());
    lens.position.set(-len / 2 + seg * (i + 0.5), -d / 2 - 0.003, h / 2);
    lens.userData.lens = true;
    g.add(lens);
    lenses.push(lens);
  }
  // v14: pixel 1 marked with a small dot in Setup mode, to check the direction against the real bar
  const dot = new THREE.Mesh(new THREE.SphereGeometry(Math.min(0.025, seg * 0.2), 12, 8), new THREE.MeshBasicMaterial({ color: 0xffffff }));
  dot.position.set(-len / 2 + seg * 0.5, -d / 2 - 0.03, h / 2);
  dot.userData.px1 = true;
  dot.visible = false;
  g.add(dot);
  return { group: g, lenses };
}

function canModel(size, par) {
  const [w, , h] = size;
  const g = new THREE.Group();
  const stand = new THREE.Mesh(new THREE.BoxGeometry(w * 0.9, w * 0.6, 0.03), DARK);
  stand.position.z = 0.015;
  g.add(stand);
  const tiltG = new THREE.Group(); // lens tilted up by `tilt`
  tiltG.position.z = h * 0.5;
  g.add(tiltG);
  const can = new THREE.Mesh(new THREE.CylinderGeometry(w * 0.45, w * (par ? 0.4 : 0.5), h * (par ? 1.2 : 0.8), 20), BODY);
  tiltG.add(can); // along y: the front (lens) at -y
  const lens = lensDisc(w * 0.4);
  lens.position.y = -h * (par ? 0.6 : 0.4) - 0.006;
  tiltG.add(lens);
  return { group: g, lenses: [lens], tiltG };
}

function kickModel(size, logo) {
  const [dia, depth] = size;
  const g = new THREE.Group();
  const shell = new THREE.Mesh(new THREE.CylinderGeometry(dia / 2, dia / 2, depth, 32, 1, true), BODY);
  shell.position.z = dia / 2;
  g.add(shell);
  const mat = lensMaterial();
  if (logo) {
    new THREE.TextureLoader().load(logo, (tex) => { tex.colorSpace = THREE.SRGBColorSpace; mat.emissiveMap = tex; mat.needsUpdate = true; });
  }
  const head = new THREE.Mesh(new THREE.CircleGeometry(dia / 2, 32), mat); // the front head, facing the audience
  head.rotation.x = Math.PI / 2;
  head.position.set(0, -depth / 2 - 0.002, dia / 2);
  head.userData.lens = true;
  g.add(head);
  const back = new THREE.Mesh(new THREE.CircleGeometry(dia / 2, 32), DARK);
  back.rotation.x = -Math.PI / 2;
  back.position.set(0, depth / 2, dia / 2);
  g.add(back);
  return { group: g, lenses: [head] };
}

function hazeModel(size) {
  const g = new THREE.Group();
  const b = new THREE.Mesh(new THREE.BoxGeometry(...size), DARK);
  b.position.z = size[2] / 2;
  g.add(b);
  return { group: g, lenses: [] };
}

// pose a light's group: place, facing, and how it stands (place3d.pose). v14: a pixel bar's `flip` turns it end for
// end about its lens normal (the body with it, so the cable / label end follows): pixel 1 at the top of a standing
// bar, at the other end of a flat / hung one. The layout `reverse` flag isn't read here (it's for effects).
export function poseLight(group, p, size) {
  const [x, y, z] = p.at;
  group.position.set(x, y, z);
  group.rotation.set(0, 0, -(p.face || 0) * DEG); // face 0 = toward the audience (-y), + = turned to stage right (-x)
  const inner = group.children[0];
  if (!inner) return;
  const flip = !!p.flip;
  inner.rotation.set(0, 0, 0);
  inner.position.set(0, 0, 0);
  if (p.pose === "standing") { // a bar on end: pixel 1 at the bottom (top when flipped)
    inner.rotation.y = (flip ? 1 : -1) * Math.PI / 2;
    inner.position.z = size[0] / 2;
  } else if (p.pose === "hung") { // upside down from the hang point
    inner.rotation.y = flip ? 0 : Math.PI;
    if (flip) inner.position.z = -size[2];
  } else if (flip) { // floor / flat / stand: end for end, still the right way up
    inner.rotation.y = Math.PI;
    inner.position.z = size[2];
  }
}

// the head frame -> stage frame: calibrated heads use their calibration pose; the rest a guess (approxPose)
export function headPose(place, type) {
  if (place.calibrated && place.calib) return place.calib;
  return approxPose(place, type);
}

// v13: an uncalibrated head's pose from place3d + mount: the yoke axis up (upright) or down (hung), and pan 0.5
// with a positive tilt aims toward `face`. Returned as a rotation vector like the calibration's.
export function approxPose(place, type) {
  const f = (place.face || 0) * DEG;
  const fx = [-Math.sin(f), -Math.cos(f), 0]; // where the light faces (0 = the audience)
  const hung = place.mount === "hung" || place.pose === "hung";
  // v14: side mounts lie the yoke along x (side_l: +x, side_r: -x); the front then turns about it (0 = audience)
  const side = place.mount === "side_l" ? 1 : place.mount === "side_r" ? -1 : 0;
  const z = side ? [side, 0, 0] : hung ? [0, 0, -1] : [0, 0, 1];
  if (side) { fx[0] = 0; fx[1] = -Math.cos(f); fx[2] = Math.sin(f); }
  const y = [z[1] * fx[2] - z[2] * fx[1], z[2] * fx[0] - z[0] * fx[2], z[0] * fx[1] - z[1] * fx[0]];
  const m = new THREE.Matrix4().makeBasis(new THREE.Vector3(...fx), new THREE.Vector3(...y), new THREE.Vector3(...z));
  const q = new THREE.Quaternion().setFromRotationMatrix(m);
  const ang = 2 * Math.acos(Math.min(1, Math.max(-1, q.w)));
  const sn = Math.sqrt(Math.max(0, 1 - q.w * q.w));
  const axis = sn < 1e-9 ? [0, 0, 0] : [q.x / sn, q.y / sn, q.z / sn];
  const lensH = (type.size_m || [0.3, 0.3, 0.45])[2] * 0.75; // the beam leaves the head, not the floor
  const pos = [place.at[0] + z[0] * lensH, place.at[1] + z[1] * lensH, place.at[2] + z[2] * lensH];
  return { pos, rot: axis.map((a) => a * ang), tilt_zero: 0.5, pan_range: type.pan_range || 540,
    tilt_range: type.tilt_range || 270, approximate: true };
}

function placeHead(group, place, type) {
  const p = headPose(place, type);
  const lensH = (type.size_m || [0.3, 0.3, 0.45])[2] * 0.75;
  const th = Math.hypot(...p.rot);
  const q = th < 1e-12 ? new THREE.Quaternion() : new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(...p.rot.map((v) => v / th)), th);
  group.quaternion.copy(q);
  // the head frame's origin is the beam origin (calibration `pos`): the model's tilt pivot sits there
  const off = new THREE.Vector3(0, 0, lensH).applyQuaternion(q);
  group.position.set(p.pos[0] - off.x, p.pos[1] - off.y, p.pos[2] - off.z);
}

export function buildLight(f, type) {
  const size = type.size_m || [0.3, 0.3, 0.3];
  const style = type.style;
  let m;
  if (style === "head" && !type.colour_only) m = headModel(size);
  else if (style === "head") m = headModel(size); // U'King: same shape, never moves
  else if (style === "bar") m = barModel(size, type.pixels);
  else if (style === "kick") m = kickModel(size, f.logo);
  else if (style === "haze") m = hazeModel(size);
  else m = canModel(size, style === "par");
  const outer = new THREE.Group();
  const inner = new THREE.Group();
  inner.add(m.group);
  outer.add(inner);
  if (m.head) placeHead(outer, f.place, type);
  else poseLight(outer, f.place, size);
  if (m.tiltG) m.tiltG.rotation.x = (f.place.tilt || 0) * DEG;
  outer.userData = { id: f.id, kind: f.kind, style, lenses: m.lenses, pan: m.pan || null, tilt: m.tilt || null, type, place: f.place,
    pose: m.head ? headPose(f.place, type) : null, moves: !!m.head && !type.colour_only };
  for (const o of [outer, ...outer.children]) o.traverse((c) => { c.userData.light = f.id; });
  return outer;
}

export function buildProp(p) {
  const [w, d, h] = p.size;
  const g = new THREE.Group();
  const add = (geo, x, y, z) => { const m = new THREE.Mesh(geo, PROP); m.position.set(x, y, z); g.add(m); return m; };
  if (p.kind === "cylinder") add(new THREE.CylinderGeometry(w / 2, w / 2, h, 24), 0, 0, h / 2).rotation.x = Math.PI / 2;
  else if (p.kind === "person") {
    add(new THREE.CylinderGeometry(w * 0.35, w * 0.3, h * 0.8, 12), 0, 0, h * 0.4).rotation.x = Math.PI / 2;
    add(new THREE.SphereGeometry(w * 0.22, 16, 12), 0, 0, h * 0.9);
  } else if (p.kind === "kit") {
    add(new THREE.CylinderGeometry(0.28, 0.28, 0.4, 20), 0, 0, 0.28).rotation.x = 0; // kick, along y
    for (const [x, y, r, z] of [[-0.45, -0.1, 0.18, 0.55], [0.4, -0.05, 0.2, 0.55], [0.6, 0.3, 0.22, 0.45]]) {
      const t = add(new THREE.CylinderGeometry(r, r, 0.25, 16), x, y, z);
      t.rotation.x = Math.PI / 2;
    }
    for (const [x, y] of [[-0.7, 0.2], [0.7, 0.4]]) add(new THREE.CylinderGeometry(0.22, 0.22, 0.01, 20), x, y, 1.1).rotation.x = Math.PI / 2;
    add(new THREE.BoxGeometry(0.4, 0.4, 0.5), 0, 0.6, 0.25); // throne
  } else if (p.kind === "mic") {
    add(new THREE.CylinderGeometry(0.01, 0.01, h, 8), 0, 0, h / 2).rotation.x = Math.PI / 2;
    add(new THREE.CylinderGeometry(w / 2, w / 2, 0.02, 16), 0, 0, 0.01).rotation.x = Math.PI / 2;
  } else add(new THREE.BoxGeometry(w, d, h), 0, 0, h / 2); // box, amp
  g.position.set(...p.at);
  g.rotation.z = -(p.face || 0) * DEG;
  g.userData = { prop: p.name };
  g.traverse((c) => { c.userData.prop = p.name; });
  return g;
}
