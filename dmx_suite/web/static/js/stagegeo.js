// v9: the moving-head model in the browser (a small port of dmx_suite/stagegeo.py) for the stage views:
// where a calibrated head's beam goes for a pan / tilt, where it meets the floor, and metres <-> grid cells.
// Stage frame (metres): origin front-centre at floor level; x stage left -> right, y downstage -> upstage, z up.

export const CELLS_PER_M = 4; // the layout grid: 25 cm cells (versions.CELLS_PER_M)

export function rotation(rv) {
  const th = Math.hypot(rv[0], rv[1], rv[2]);
  if (th < 1e-12) return [[1, 0, 0], [0, 1, 0], [0, 0, 1]];
  const [x, y, z] = rv.map((v) => v / th);
  const c = Math.cos(th), s = Math.sin(th), C = 1 - c;
  return [[c + x * x * C, x * y * C - z * s, x * z * C + y * s],
    [y * x * C + z * s, c + y * y * C, y * z * C - x * s],
    [z * x * C - y * s, z * y * C + x * s, c + z * z * C]];
}

const mv = (m, v) => m.map((r) => r[0] * v[0] + r[1] * v[1] + r[2] * v[2]);

// beam direction in the stage frame for pan / tilt 0-1 (pose: {pos, rot, tilt_zero, pan_range, tilt_range})
export function beam(pose, pan, tilt) {
  const phi = (pan - 0.5) * pose.pan_range * Math.PI / 180;
  const th = (tilt - (pose.tilt_zero ?? 0.5)) * pose.tilt_range * Math.PI / 180;
  const d = [Math.sin(th) * Math.cos(phi), Math.sin(th) * Math.sin(phi), Math.cos(th)];
  return mv(pose._m || (pose._m = rotation(pose.rot)), d);
}

// where the beam meets the level z = h (default the floor); null when it points away
export function hit(pose, pan, tilt, h = 0) {
  const d = beam(pose, pan, tilt);
  if (Math.abs(d[2]) < 1e-9) return null;
  const s = (h - pose.pos[2]) / d[2];
  if (s <= 0) return null;
  return [pose.pos[0] + d[0] * s, pose.pos[1] + d[1] * s, h];
}

// the visible beam: head to floor, or `len` metres along it when it never comes down
export function beamEnd(pose, pan, tilt, len = 12) {
  const f = hit(pose, pan, tilt, 0);
  if (f && Math.hypot(f[0] - pose.pos[0], f[1] - pose.pos[1], f[2] - pose.pos[2]) <= len) return f;
  const d = beam(pose, pan, tilt);
  return pose.pos.map((p, i) => p + d[i] * len);
}

// metres <-> layout grid cells: the middle of the stage on the centrelines (cx, cy), upstage up the screen
export function toCells(stage, centre, x, y) {
  return [centre.x + CELLS_PER_M * x, centre.y + CELLS_PER_M * (stage.depth / 2 - y)];
}

export function toMetres(stage, centre, cx, cy) {
  return [(cx - centre.x) / CELLS_PER_M, stage.depth / 2 - (cy - centre.y) / CELLS_PER_M];
}
