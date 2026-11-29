// v9: the stage in metres on a LightGrid (Layout and Live): stage outline, room zones, stage points, where the
// calibrated heads are, and their beams from there to the floor. Attached to a grid rather than built into it,
// so the v8 grid code stays as it is: its own <g> over the lights, its own pointer handling (stopped before the
// grid's), and the grid's beam drawing wrapped for calibrated heads.
//
// Metres to cells: the middle of the stage sits on the stage centrelines (v8), upstage up the screen, 4 cells a
// metre (stagegeo.toCells). Set the centrelines on the middle of the stage for the picture to line up.
//
// opts.edit: drag stage points (saved; the heads follow while dragging) and move room zones (saved).
// grid.stageFollow = true (Live page): a drag on the stage sets the Follow target.
import { api, toast } from "./api.js";
import { svg } from "./dom.js";
import { beamEnd, toCells, toMetres } from "./stagegeo.js";
import { refreshCatalogue } from "./state.js";

const C = 24; // svg units per cell (grid.js)

export function attachStage(grid, opts = {}) {
  const st = { g: null, edit: !!opts.edit, show: opts.show ?? true, lastSend: 0 };
  grid.stageLayer = st;
  grid.stageFollow = false;

  const stage = () => grid.cat?.stage || null;
  const centre = () => grid.centreNow();
  const cell = (x, y) => toCells(stage(), centre(), x, y);

  function draw() {
    if (!grid.root) return;
    if (!st.g) st.g = svg("g", { class: "stage-layer" });
    // above the lights (points stay grabbable), zones grabbed by their edge so lights inside stay selectable
    if (st.g.parentNode !== grid.root) grid.root.insertBefore(st.g, grid.gArrow || null);
    st.g.replaceChildren();
    const s = stage();
    if (!s || !st.show) return;
    const [ax, ay] = cell(-s.width / 2, s.depth), [bx, by] = cell(s.width / 2, 0);
    st.g.append(svg("rect", { class: "st-outline", x: ax * C, y: ay * C, width: (bx - ax) * C, height: (by - ay) * C }));
    for (const z of s.room_zones || []) {
      const circle = z.shape === "circle"; // v10: an upright cylinder (centre, radius)
      const xs = circle ? [z.centre[0] - z.radius, z.centre[0] + z.radius] : z.x, ys = circle ? [z.centre[1] - z.radius, z.centre[1] + z.radius] : z.y;
      const [zx0, zy0] = cell(xs[0], ys[1]), [zx1, zy1] = cell(xs[1], ys[0]);
      const geo = (cls, attrs) => (circle
        ? svg("ellipse", { class: cls, ...attrs, cx: ((zx0 + zx1) / 2) * C, cy: ((zy0 + zy1) / 2) * C, rx: ((zx1 - zx0) / 2) * C, ry: ((zy1 - zy0) / 2) * C })
        : svg("rect", { class: cls, ...attrs, x: zx0 * C, y: zy0 * C, width: (zx1 - zx0) * C, height: (zy1 - zy0) * C }));
      const r = geo(`st-zone${z.black ? " black" : ""}`, { "data-zone": z.name });
      st.g.append(r, svg("text", { class: "st-label", x: zx0 * C + 4, y: zy0 * C + 14 }, z.name));
      if (st.edit) { // a wide invisible outline to grab (the inside stays free for picking lights)
        const hit = geo("st-zone-hit", { "data-zone-hit": z.name });
        st.g.append(hit);
        dragZone(hit, z, [r, hit]);
      }
    }
    for (const [name, at] of Object.entries(s.points || {})) {
      const [px, py] = cell(at[0], at[1]);
      const m = svg("g", { class: "st-point", "data-stage-point": name, transform: `translate(${px * C} ${py * C})` },
        svg("circle", { r: 7 }), svg("text", { class: "st-label", x: 10, y: 4 }, name));
      st.g.append(m);
      if (st.edit) dragPoint(m, name, at);
    }
    for (const [fid, p] of Object.entries(s.heads || {})) {
      const [hx, hy] = cell(p.pos[0], p.pos[1]);
      st.g.append(svg("path", { class: "st-head", "data-stage-head": fid, d: `M${hx * C} ${hy * C - 8}l8 8l-8 8l-8 -8z` }),
        svg("text", { class: "st-label", x: hx * C + 10, y: hy * C - 6 }, `${fid} ${p.pos[2].toFixed(1)} m`));
    }
  }

  // pointer helpers: the grid's own handler never sees these presses
  const metresAt = (ev) => {
    const [cx, cy] = grid.toCells(ev);
    return toMetres(stage(), centre(), cx, cy);
  };

  function dragPoint(m, name, at) {
    m.addEventListener("pointerdown", (ev) => {
      ev.stopPropagation();
      ev.preventDefault();
      m.setPointerCapture(ev.pointerId);
      let to = null;
      const move = (e) => {
        to = metresAt(e);
        const [px, py] = cell(to[0], to[1]);
        m.setAttribute("transform", `translate(${px * C} ${py * C})`);
        const now = performance.now();
        if (now - st.lastSend > 120) { // the heads follow (refused quietly while a show runs)
          st.lastSend = now;
          api("POST", "/api/aim", { fixture: "all", x: to[0], y: to[1], z: at[2] }).catch(() => {});
        }
      };
      const up = async () => {
        m.removeEventListener("pointermove", move);
        m.removeEventListener("pointerup", up);
        if (!to) return;
        try {
          await api("POST", "/api/store/point", { action: "store", name, value: { at: [round(to[0]), round(to[1]), at[2]] } });
          await refreshCatalogue();
        } catch (e) { toast(e.message, true); }
      };
      m.addEventListener("pointermove", move);
      m.addEventListener("pointerup", up);
    });
  }

  function dragZone(r, z, shapes = [r]) {
    r.addEventListener("pointerdown", (ev) => {
      ev.stopPropagation();
      ev.preventDefault();
      r.setPointerCapture(ev.pointerId);
      const circle = z.shape === "circle", ax = circle ? "cx" : "x", ay = circle ? "cy" : "y";
      const start = metresAt(ev), x0 = +r.getAttribute(ax), y0 = +r.getAttribute(ay);
      let d = null;
      const move = (e) => {
        const now = metresAt(e);
        d = [now[0] - start[0], now[1] - start[1]];
        for (const s of shapes) {
          s.setAttribute(ax, x0 + d[0] * 4 * C);
          s.setAttribute(ay, y0 - d[1] * 4 * C);
        }
      };
      const up = async () => {
        r.removeEventListener("pointermove", move);
        r.removeEventListener("pointerup", up);
        if (!d) return;
        const zone = circle
          ? { name: z.name, shape: "circle", centre: [round(z.centre[0] + d[0]), round(z.centre[1] + d[1])], radius: z.radius, z: z.z, black: !!z.black }
          : { name: z.name, x: z.x.map((v) => round(v + d[0])), y: z.y.map((v) => round(v + d[1])), z: z.z, black: !!z.black };
        try {
          await api("POST", "/api/calibration", { action: "room_zone", old_name: z.name, zone });
          await refreshCatalogue();
        } catch (e) { toast(e.message, true); }
      };
      r.addEventListener("pointermove", move);
      r.addEventListener("pointerup", up);
    });
  }

  // Follow (Live page): drag anywhere on the stage to move the Follow target
  function bindFollow() {
    if (!grid.root || grid.root.dataset.followBound) return;
    grid.root.dataset.followBound = "1";
    let on = false;
    const send = (ev, force = false) => {
      const now = performance.now();
      if (!force && now - st.lastSend < 80) return;
      st.lastSend = now;
      const [x, y] = metresAt(ev);
      api("POST", "/api/follow", { x: round(x), y: round(y), z: 0 }).catch((e) => toast(e.message, true));
    };
    grid.root.addEventListener("pointerdown", (ev) => {
      if (!grid.stageFollow || !stage()) return;
      ev.stopPropagation();
      ev.preventDefault();
      on = true;
      grid.root.setPointerCapture(ev.pointerId);
      send(ev, true);
    }, { capture: true });
    grid.root.addEventListener("pointermove", (ev) => { if (on && grid.stageFollow) { ev.stopPropagation(); send(ev); } }, { capture: true });
    grid.root.addEventListener("pointerup", (ev) => { if (on) { ev.stopPropagation(); send(ev, true); on = false; } }, { capture: true });
  }

  // wrap the grid: redraw after it rebuilds or its centre moves; calibrated heads' beams from where they are
  const build = grid.build.bind(grid);
  grid.build = (...a) => { build(...a); draw(); bindFollow(); };
  const drawCentre = grid.drawCentre.bind(grid);
  grid.drawCentre = () => { drawCentre(); draw(); };
  const drawBeam = grid.drawBeam.bind(grid);
  grid.drawBeam = (f, line, on) => {
    const pose = stage()?.heads?.[f.id];
    if (!pose || !st.show) return drawBeam(f, line, on);
    const [hx, hy] = cell(pose.pos[0], pose.pos[1]);
    const end = beamEnd(pose, f.pan, f.tilt);
    const [ex, ey] = cell(end[0], end[1]);
    line.setAttribute("x1", hx * C);
    line.setAttribute("y1", hy * C);
    line.setAttribute("x2", ex * C);
    line.setAttribute("y2", ey * C);
    line.setAttribute("stroke", on ? f.colour : "var(--muted)");
    line.classList.toggle("dark", !on);
    line.dataset.stage = "1";
  };
  st.setShow = (on) => { st.show = !!on; draw(); };
  st.draw = draw;
  return st;
}

function round(v) { return Math.round(v * 100) / 100; }
