// 3D view scene (v13): the room (stage floor, audience floor, walls, ceiling - dark matt so light pools read),
// the lights at their true places (models.js), props, and the overlays (centrelines, calibration marks, stage
// points, room zones, head limit fans, light names, 1 m grid, axes). Static: rebuilt when the show files change.
// v14: Names (key N) holds only the light name sprites; the not-confirmed / approximate outlines are their own
// always-on group, so with Names off a light's state still shows as its outline colour.
import * as THREE from "../vendor/three.module.min.js";
import { disposeTree, keep } from "./dispose.js";
import { buildLight, buildProp } from "./models.js";

export { disposeTree };

export const OVERLAYS = ["names", "centrelines", "marks", "points", "zones", "limits", "grid", "axes"];
const OUTLINE = { unconfirmed: 0xffb020, approximate: 0x4aa3ff }; // v14: amber = not confirmed, blue = approximate
const FLOOR = keep(new THREE.MeshStandardMaterial({ color: 0x1a1a1f, roughness: 1 }));
const AUDIENCE = keep(new THREE.MeshStandardMaterial({ color: 0x0e0e12, roughness: 1 }));
const WALL = keep(new THREE.MeshStandardMaterial({ color: 0x141418, roughness: 1, side: THREE.DoubleSide }));

export function textSprite(text, colour = "#d8d8e0", h = 0.18) {
  const c = document.createElement("canvas");
  const ctx = c.getContext("2d");
  const px = 40;
  ctx.font = `600 ${px}px system-ui, sans-serif`;
  c.width = Math.ceil(ctx.measureText(text).width) + 16;
  c.height = px + 16;
  ctx.font = `600 ${px}px system-ui, sans-serif`;
  ctx.fillStyle = "rgba(0,0,0,0.55)";
  ctx.fillRect(0, 0, c.width, c.height);
  ctx.fillStyle = colour;
  ctx.textBaseline = "middle";
  ctx.fillText(text, 8, c.height / 2);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, depthTest: false, transparent: true }));
  s.scale.set((h * c.width) / c.height, h, 1);
  s.renderOrder = 10;
  s.geometry.userData.shared = true; // three's one quad, used by every sprite: disposeTree frees the label's texture only
  return s;
}

export const POINT_LABEL_H = 0.09; // v26.1 item 3 (a light name is 0.18)
const _v = new THREE.Vector3(), _w = new THREE.Vector3();

export class StageScene {
  constructor() {
    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0x050507);
    this.lights = new Map(); // id -> group (models.js userData)
    this.overlays = Object.fromEntries(OVERLAYS.map((k) => [k, new THREE.Group()]));
    this.room = new THREE.Group();
    this.props = new THREE.Group();
    this.rigGroup = new THREE.Group();
    this.outlines = new THREE.Group(); // v14: always shown (not an overlay)
    this.scene.add(this.room, this.props, this.rigGroup, this.outlines, ...Object.values(this.overlays));
    this.scene.add(new THREE.HemisphereLight(0x9098b0, 0x16161c, 0.7)); // enough to see the rig in the dark
    const key = new THREE.DirectionalLight(0xffffff, 0.25);
    key.position.set(-3, -8, 6);
    this.scene.add(key);
  }

  build(data, shown) {
    this.data = data;
    this._countKey = null; // v26.1: the overlays are rebuilt, the "+n" counts with them
    for (const g of [this.room, this.props, this.rigGroup, this.outlines, ...Object.values(this.overlays)]) {
      disposeTree(g); // v23: free the old models' and labels' GPU memory (shared materials are kept)
      g.clear();
    }
    this.lights.clear();
    const st = data.stage, room = data.room || {};
    const W = st.width, D = st.depth;
    const RW = Math.max(W, room.width || W + 2); // v26 B1: the room's own width (at least the stage's)
    // v26 B1: the stage floor runs x -W/2 .. +W/2 and y 0 (the front edge) .. D (origin front-centre)
    const floor = new THREE.Mesh(new THREE.PlaneGeometry(W, D), FLOOR);
    floor.position.set(0, D / 2, 0);
    floor.userData.surface = "floor";
    floor.userData.stageFloor = { x: [-W / 2, W / 2], y: [0, D] };
    const aud = new THREE.Mesh(new THREE.PlaneGeometry(RW, 12), AUDIENCE);
    aud.position.set(0, -6, -0.001);
    aud.userData.surface = "floor";
    this.room.add(floor, aud);
    const ceil = room.ceiling || 3;
    const walls = room.walls || "back";
    if (walls !== "none") {
      const back = new THREE.Mesh(new THREE.PlaneGeometry(RW, ceil), WALL);
      back.rotation.x = Math.PI / 2;
      back.position.set(0, D, ceil / 2);
      back.userData.surface = "wall";
      this.room.add(back);
    }
    if (walls === "back+sides") {
      for (const s of [-1, 1]) {
        const side = new THREE.Mesh(new THREE.PlaneGeometry(D + 6, ceil), WALL);
        side.rotation.set(Math.PI / 2, s * Math.PI / 2, 0);
        side.position.set(s * RW / 2, D / 2 - 3, ceil / 2);
        side.userData.surface = "wall";
        this.room.add(side);
      }
      const top = new THREE.Mesh(new THREE.PlaneGeometry(RW, D + 6), WALL);
      top.position.set(0, D / 2 - 3, ceil);
      top.rotation.x = Math.PI;
      top.userData.surface = "ceiling";
      this.room.add(top);
    }
    for (const f of data.fixtures) {
      const g = buildLight(f, data.types[f.type]);
      this.lights.set(f.id, g);
      this.rigGroup.add(g);
      const lab = textSprite(f.id + (f.place.approximate ? " ≈" : ""), f.place.confirmed ? "#d8d8e0" : "#ffb020");
      lab.position.set(f.place.at[0], f.place.at[1], f.place.at[2] + ((data.types[f.type].size_m || [0, 0, 0.3])[2] || 0.3) + 0.25);
      lab.userData.name = f.id;
      this.overlays.names.add(lab);
      const state = !f.place.confirmed && !f.place.haze ? "unconfirmed" : f.place.approximate ? "approximate" : null;
      if (state) { // v14: the light's state as an outline colour, whatever Names is set to
        const box = new THREE.BoxHelper(g, OUTLINE[state]);
        box.userData[state] = f.id;
        this.outlines.add(box);
      }
    }
    for (const p of data.props || []) this.props.add(buildProp(p));
    this._overlays(data);
    for (const k of OVERLAYS) this.overlays[k].visible = !!shown[k];
  }

  _overlays(data) {
    const st = data.stage;
    const line = (pts, colour, dashed = false) => {
      const geo = new THREE.BufferGeometry().setFromPoints(pts.map((p) => new THREE.Vector3(...p)));
      const mat = dashed ? new THREE.LineDashedMaterial({ color: colour, dashSize: 0.25, gapSize: 0.15 }) : new THREE.LineBasicMaterial({ color: colour });
      const l = new THREE.Line(geo, mat);
      if (dashed) l.computeLineDistances();
      return l;
    };
    this.overlays.centrelines.add(line([[0, -1, 0.005], [0, st.depth, 0.005]], 0x2f7bff, true),
      line([[-st.width / 2, st.depth / 2, 0.005], [st.width / 2, st.depth / 2, 0.005]], 0x2f7bff, true));
    const grid = new THREE.GridHelper(Math.ceil(Math.max(st.width, st.depth) / 2) * 2 + 4, Math.ceil(Math.max(st.width, st.depth) / 2) * 2 + 4, 0x2a2a34, 0x202028);
    grid.rotation.x = Math.PI / 2;
    grid.position.set(0, st.depth / 2, 0.002);
    this.overlays.grid.add(grid);
    this.overlays.axes.add(new THREE.AxesHelper(1));
    for (const [name, at] of Object.entries(data.marks || {})) {
      this.overlays.marks.add(line([[at[0] - 0.15, at[1], 0.01], [at[0] + 0.15, at[1], 0.01]], 0xffffff),
        line([[at[0], at[1] - 0.15, 0.01], [at[0], at[1] + 0.15, 0.01]], 0xffffff));
      const lab = textSprite(name);
      lab.position.set(at[0], at[1], 0.25);
      this.overlays.marks.add(lab);
    }
    const info = Object.fromEntries((data.points_show?.points || []).map((p) => [p.id, p])); // v26 B3: colour by tag, name
    for (const [name, at] of Object.entries(data.points || {})) {
      const colour = info[name]?.colour || "#33d17a";
      const s = new THREE.Mesh(new THREE.SphereGeometry(0.07, 12, 8), new THREE.MeshBasicMaterial({ color: new THREE.Color(colour) }));
      s.position.set(...at);
      s.userData.point = name;
      const lab = textSprite(info[name]?.name || name, colour, POINT_LABEL_H); // v26.1: half a light name's size
      lab.position.set(at[0], at[1], at[2] + 0.18);
      lab.userData.pointLabel = name;
      lab.userData.baseZ = at[2] + 0.18;
      this.overlays.points.add(s, lab);
    }
    for (const z of data.room_zones || []) {
      const [z0, z1] = z.z;
      const round = z.shape === "circle"; // v10 upright cylinder (v22.1: drawn here too; it used to break the view)
      const [x0, x1] = round ? [z.centre[0] - z.radius, z.centre[0] + z.radius] : z.x;
      const [y0, y1] = round ? [z.centre[1] - z.radius, z.centre[1] + z.radius] : z.y;
      const type = z.type || (z.black ? "black" : "keep_out"); // v26 B3: colour by type
      const audience = type === "keep_out" && (/audience/i.test(z.name || "") || y1 <= 0);
      const colour = type === "allowed" ? 0x33d17a : type === "black" ? 0x8a8a9a : audience ? 0xff4040 : 0xffa040;
      const geo = round ? new THREE.CylinderGeometry(z.radius, z.radius, z1 - z0, 32).rotateX(Math.PI / 2)
        : new THREE.BoxGeometry(x1 - x0, y1 - y0, z1 - z0);
      // v26.1: a zone is its edges and a footprint on the floor; the faint fill shows only while the Points & zones
      // tab is open and never with the camera inside the box (zoneFaces, every frame) - the Audience zone used to
      // turn the whole Audience view red
      const edges = new THREE.LineSegments(new THREE.EdgesGeometry(geo), new THREE.LineBasicMaterial({ color: audience ? 0xff3030 : colour }));
      geo.dispose();
      edges.position.set((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2);
      edges.userData.zoneEdges = z.name;
      edges.userData.zone = z.name;
      edges.userData.zoneType = type;
      // the fill: the footprint on the floor, faint (never the box's faces)
      const box = new THREE.Mesh(round ? new THREE.CircleGeometry(z.radius, 32) : new THREE.PlaneGeometry(x1 - x0, y1 - y0),
        new THREE.MeshBasicMaterial({ color: colour, transparent: true, opacity: 0.14, depthWrite: false, side: THREE.DoubleSide }));
      box.position.set((x0 + x1) / 2, (y0 + y1) / 2, 0.003);
      box.userData.zone = z.name;
      box.userData.zoneType = type;
      box.userData.zoneFill = true;
      box.userData.zoneBox = round ? { c: z.centre, r: z.radius, z: [z0, z1] } : { x: [x0, x1], y: [y0, y1], z: [z0, z1] };
      box.visible = false;
      const foot = round
        ? Array.from({ length: 33 }, (_, i) => [z.centre[0] + z.radius * Math.cos((i / 32) * 2 * Math.PI), z.centre[1] + z.radius * Math.sin((i / 32) * 2 * Math.PI), 0.004])
        : [[x0, y0, 0.004], [x1, y0, 0.004], [x1, y1, 0.004], [x0, y1, 0.004], [x0, y0, 0.004]];
      const footprint = line(foot, colour, true);
      footprint.userData.zoneFoot = z.name;
      this.overlays.zones.add(box, edges, footprint);
    }
  }

  // v26.1: the zones' faint fill - on only while `fill` (the Points & zones tab) and never for a zone the camera is in
  // v26.1 item 3: point labels never sit on a light name (light names win) or on each other. A point label that
  // overlaps moves up (twice at most), else hides and its count goes on the label it hit ("+2"). The selected
  // point's label is always shown, on top. Called every few frames (main.js).
  declutter(cam, w, h, selected = null) {
    const fovK = 2 * Math.tan(THREE.MathUtils.degToRad(cam.fov) / 2);
    const box = (s) => {
      s.getWorldPosition(_v);
      const d = cam.position.distanceTo(_v);
      _w.copy(_v).project(cam);
      if (_w.z > 1 || d < 1e-3) return null;
      const ph = (s.scale.y / (d * fovK)) * h, pw = (ph * s.scale.x) / s.scale.y;
      const x = ((_w.x + 1) / 2) * w, y = ((1 - _w.y) / 2) * h;
      return { x: x - pw / 2, y: y - ph / 2, r: x + pw / 2, b: y + ph / 2 };
    };
    const over = (a, b) => a.x < b.r && b.x < a.r && a.y < b.b && b.y < a.b;
    const placed = [];
    if (this.overlays.names.visible) {
      for (const s of this.overlays.names.children) { const b = s.visible !== false && box(s); if (b) placed.push(b); }
    }
    const labs = this.overlays.points.children.filter((c) => c.userData.pointLabel);
    labs.sort((a, b) => (b.userData.pointLabel === selected) - (a.userData.pointLabel === selected));
    const counts = new Map();
    for (const s of labs) {
      const sel = s.userData.pointLabel === selected;
      s.position.z = s.userData.baseZ;
      s.visible = true;
      s.renderOrder = sel ? 11 : 10;
      let b = box(s);
      if (!b) continue;
      for (let i = 0; !sel && i < 2 && placed.some((p) => over(b, p)); i++) {
        s.position.z += s.scale.y * 1.15;
        b = box(s) || b;
      }
      const hit = sel ? null : placed.find((p) => over(b, p));
      if (hit) {
        s.visible = false;
        if (hit.owner) counts.set(hit.owner, (counts.get(hit.owner) || 0) + 1);
        continue;
      }
      placed.push({ ...b, owner: s });
    }
    const key = [...counts].map(([s, n]) => `${s.userData.pointLabel}:${n}`).join(",");
    if (key !== this._countKey) {
      this._countKey = key;
      for (const c of this.overlays.points.children.filter((m) => m.userData.pointCount)) { disposeTree(c); this.overlays.points.remove(c); }
      for (const [s, n] of counts) {
        const c = textSprite(`+${n}`, "#d8d8e0", POINT_LABEL_H);
        c.userData.pointCount = s.userData.pointLabel;
        c.userData.of = s;
        this.overlays.points.add(c);
      }
    }
    const right = _w.setFromMatrixColumn(cam.matrixWorld, 0);
    for (const c of this.overlays.points.children) {
      if (!c.userData.pointCount) continue;
      const s = c.userData.of;
      c.position.copy(s.position).addScaledVector(right, (s.scale.x + c.scale.x) / 2 + 0.02);
      c.visible = s.visible;
    }
  }

  zoneFaces(cam, fill) {
    for (const m of this.overlays.zones.children) {
      if (!m.userData.zoneFill) continue;
      const b = m.userData.zoneBox;
      const inside = b.c ? Math.hypot(cam.x - b.c[0], cam.y - b.c[1]) <= b.r && cam.z >= b.z[0] && cam.z <= b.z[1]
        : cam.x >= b.x[0] && cam.x <= b.x[1] && cam.y >= b.y[0] && cam.y <= b.y[1] && cam.z >= b.z[0] && cam.z <= b.z[1];
      m.visible = !!fill && !inside;
    }
  }

  setOverlay(k, on) {
    this.overlays[k].visible = on;
  }
}
