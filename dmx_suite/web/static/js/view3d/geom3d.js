// 3D view geometry (v13 Part D), no three.js and no DOM (tested in Node against stagegeo.py): where a beam goes
// (stagegeo.js, the same code as the 2D beam layer), where it meets the room (floor, back wall, ceiling, prop tops),
// the pool it makes there, head travel toward its DMX pan / tilt, the view's haze model, and the room-zone test.
import { beam } from "../stagegeo.js";

export { beam };

const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const add = (a, b, k = 1) => [a[0] + b[0] * k, a[1] + b[1] * k, a[2] + b[2] * k];
const len = (a) => Math.hypot(a[0], a[1], a[2]);
const unit = (a) => { const l = len(a) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };

// the room's surfaces as planes {normal, offset, name}: floor z = 0, ceiling z = h, back wall y = depth
export function roomPlanes(stage, room) {
  const out = [{ normal: [0, 0, 1], offset: 0, name: "floor" }];
  if ((room?.walls || "back") !== "none") out.push({ normal: [0, -1, 0], offset: -stage.depth, name: "wall" });
  out.push({ normal: [0, 0, -1], offset: -(room?.ceiling || 3), name: "ceiling" });
  return out;
}

// the first surface the beam meets: {point, normal, name, dist} or null (it leaves the room)
export function surfaceHit(pos, dir, planes, props = [], maxLen = 30) {
  let best = null;
  for (const p of planes) {
    const den = dot(p.normal, dir);
    if (den >= -1e-9) continue; // only surfaces facing the beam
    const s = (p.offset - dot(p.normal, pos)) / den;
    if (s > 1e-6 && s < maxLen && (!best || s < best.dist)) best = { point: add(pos, dir, s), normal: p.normal, name: p.name, dist: s };
  }
  for (const pr of props) { // a prop's top (a flat lid at its height, within its footprint)
    const top = pr.at[2] + pr.size[2];
    if (dir[2] >= -1e-9 || pos[2] <= top) continue;
    const s = (top - pos[2]) / dir[2];
    const q = add(pos, dir, s);
    if (Math.abs(q[0] - pr.at[0]) <= pr.size[0] / 2 && Math.abs(q[1] - pr.at[1]) <= pr.size[1] / 2 && (!best || s < best.dist)) {
      best = { point: q, normal: [0, 0, 1], name: "prop:" + pr.name, dist: s };
    }
  }
  return best;
}

// the floor hit only (stagegeo.beam_hit with the floor plane)
export function floorHit(pose, pan, tilt) {
  const d = beam(pose, pan, tilt);
  if (Math.abs(d[2]) < 1e-9) return null;
  const s = -pose.pos[2] / d[2];
  return s > 0 ? add(pose.pos, d, s) : null;
}

// a pool: the beam cone (half angle) cut by a plane - centre, radius across, radius along (stretched at shallow
// angles), and the along-axis in the plane
export function pool(dir, hit, beamDeg) {
  const half = (beamDeg * Math.PI) / 360;
  const r = hit.dist * Math.tan(half);
  const cosI = Math.max(0.08, Math.abs(dot(dir, hit.normal)));
  const along = unit(add(dir, hit.normal, -dot(dir, hit.normal))); // the beam's direction projected on the plane
  const ok = len(add(dir, hit.normal, -dot(dir, hit.normal))) > 1e-6;
  return { centre: hit.point, across: r, along: r / cosI, axis: ok ? along : null, normal: hit.normal };
}

// head travel (Real travel): move `cur` toward `want` (0-1 of the range) at the type's full-travel time scaled by
// the pt_speed channel (speed 1 = fastest; slowest = 10x the full-travel time)
export function travel(cur, want, dt, fullS, speed = 1) {
  if (cur === undefined || cur === null) return want;
  const s = Math.max(0.05, fullS * (1 + 9 * (1 - Math.min(1, Math.max(0, speed)))));
  const step = dt / s;
  return Math.abs(want - cur) <= step ? want : cur + Math.sign(want - cur) * step;
}

// the view's haze (picture only, never the machine - rule 5): rises while the machine puts out haze (rate by its
// level), decays over about 3 minutes
export function hazeStep(h, machineLevel, dt) {
  const rise = 0.06 * machineLevel * dt; // full output fills the room in ~15-20 s
  const decay = h * (1 - Math.exp(-dt / 180));
  return Math.min(1, Math.max(0, h + rise - decay));
}

// does the segment a -> b pass through a room zone (box or upright cylinder)? (stagegeo.segment_hits_box)
export function segmentHitsZone(a, b, z) {
  if (z.shape === "circle") {
    // the rig's circle is {centre, radius} (room_zone_dict); x / y spans still work (older callers)
    const cx = z.centre ? z.centre[0] : (z.x[0] + z.x[1]) / 2, cy = z.centre ? z.centre[1] : (z.y[0] + z.y[1]) / 2;
    const r = z.radius ?? (z.x[1] - z.x[0]) / 2;
    for (let i = 0; i <= 64; i++) {
      const p = add(a, [b[0] - a[0], b[1] - a[1], b[2] - a[2]], i / 64);
      if ((p[0] - cx) ** 2 + (p[1] - cy) ** 2 <= r * r && p[2] >= z.z[0] && p[2] <= z.z[1]) return true;
    }
    return false;
  }
  let t0 = 0, t1 = 1;
  const d = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
  const lo = [z.x[0], z.y[0], z.z[0]], hi = [z.x[1], z.y[1], z.z[1]];
  for (let i = 0; i < 3; i++) {
    if (Math.abs(d[i]) < 1e-12) {
      if (a[i] < lo[i] || a[i] > hi[i]) return false;
    } else {
      let ta = (lo[i] - a[i]) / d[i], tb = (hi[i] - a[i]) / d[i];
      if (ta > tb) [ta, tb] = [tb, ta];
      t0 = Math.max(t0, ta);
      t1 = Math.min(t1, tb);
      if (t0 > t1) return false;
    }
  }
  return true;
}

// many beam end points at once for the tests: [{pose, pan, tilt}] -> [[x, y, z] | null]
export function floorHits(items) {
  return items.map(({ pose, pan, tilt }) => floorHit(pose, pan, tilt));
}

export function pools(items) {
  return items.map(({ pose, pan, tilt, deg, planes }) => {
    const d = beam(pose, pan, tilt);
    const h = surfaceHit(pose.pos, d, planes);
    return h ? pool(d, h, deg) : null;
  });
}
