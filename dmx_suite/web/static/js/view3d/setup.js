// 3D view setup and interaction (v13 Part E).
// Any time (gig lock too: it's the camera and a selection): click a light = select it (Ctrl / Shift adds), and the
// main window's Layout selection follows (and the other way round, through the server); hover = id, type, address,
// colour, pan / tilt; double-click a light or point = centre the camera on it.
// Setup (not under gig lock): the stage / room, every light's x / y / z, pose, face, tilt (drag on the floor snaps
// 5 cm, Shift = free; PageUp / PageDown = height; arrow keys nudge; several at once), helpers (Row, Mirror, Copy
// height, All bars standing), props, Confirm, Undo / Redo / Save / Revert, a tape-measure list for load-in.
// v24: aiming (and Shift-click = save a stage point) is Points & zones' Aim mode (pointszones.js); the toolbar's
// Aim button is gone. Follow: drag the target on the floor. Stage points drag on the floor;
// room zones get face handles to drag. Every write goes through the same API (and rules) as the 2D pages.
import * as THREE from "../vendor/three.module.min.js";
import { api, attempt, toast } from "../api.js";
import { el } from "../dom.js";
import { t } from "../i18n.js";
import { poseLight } from "./models.js";
import { headCards } from "./headcards.js";

// v26 B2: the Setup panel's tabs (remembered for the window's session); v26.1: Lights (everything that isn't a
// moving head) is its own tab, and the Stage tab is artboard A's three blocks
export const TABS = ["stage", "lights", "heads", "pz"];
const TAB_KEY = "v3d.setup.tab";
function loadTab() {
  try { const v = sessionStorage.getItem(TAB_KEY); return TABS.includes(v) ? v : "stage"; } catch { return "stage"; }
}

const POSES = ["floor", "stand", "standing", "flat", "hung", "upright", "kick"];
const PROP_KINDS = ["box", "cylinder", "person", "kit", "amp", "mic"];
const PAIRS = [["_l", "_r"], ["_a", "_b"], ["_1", "_4"], ["_2", "_3"]];
const isHead = (view, f) => { // v22.2: a moving head (not colour-only) - its mount / facing come from Set up head
  const ty = f && view.data?.types?.[f.type];
  return !!ty && ty.style === "head" && !ty.colour_only;
};
const snap = (v, free) => (free ? Math.round(v * 1000) / 1000 : Math.round(v * 20) / 20);

export function partner(id, ids) {
  for (const [a, b] of PAIRS) {
    if (id.endsWith(a) && ids.includes(id.slice(0, -a.length) + b)) return id.slice(0, -a.length) + b;
    if (id.endsWith(b) && ids.includes(id.slice(0, -b.length) + a)) return id.slice(0, -b.length) + a;
  }
  return null;
}

export function install(view) {
  const S = { selected: new Set(), setup: false, draft: null, lastSeq: -1, tab: loadTab() };
  view.setup = S;
  const ray = new THREE.Raycaster();
  const floor = new THREE.Plane(new THREE.Vector3(0, 0, 1), 0);

  const ndc = (e) => {
    const r = view.renderer.domElement.getBoundingClientRect();
    return new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
  };
  const pickLight = (e) => {
    ray.setFromCamera(ndc(e), view.cam3);
    const hits = ray.intersectObjects([...view.stageScene.lights.values()], true);
    return hits.find((h) => h.object.userData.light)?.object.userData.light || null;
  };
  const pickRoom = (e) => { // where the click meets the floor, a wall or a prop
    ray.setFromCamera(ndc(e), view.cam3);
    const hits = ray.intersectObjects([view.stageScene.room, view.stageScene.props], true);
    if (hits[0]) return hits[0].point;
    const p = new THREE.Vector3();
    return ray.ray.intersectPlane(floor, p) ? p : null;
  };
  view.pickRoom = pickRoom; // v14: the beam match picks its marks with it
  const floorAt = (e) => {
    ray.setFromCamera(ndc(e), view.cam3);
    const p = new THREE.Vector3();
    return ray.ray.intersectPlane(floor, p) ? p : null;
  };
  view.floorAt = floorAt; // v22.1: Points & zones draws room zones on the floor
  view.rayAt = (e) => { ray.setFromCamera(ndc(e), view.cam3); return ray.ray.clone(); }; // v26.1: the zone height handle

  // ------------------------------------------------------------ selection (shared with the main window)
  const highlight = () => {
    for (const [id, g] of view.stageScene.lights) {
      g.traverse((m) => {
        if (m.isMesh && !m.userData.lens && m.material?.emissive && !m.userData.ownMat) {
          m.material = m.material.clone();
          m.userData.ownMat = true;
        }
        if (m.isMesh && !m.userData.lens && m.material?.emissive) m.material.emissive.setHex(S.selected.has(id) ? 0x2f5bff : 0x000000);
      });
    }
    renderPanel();
  };
  const select = (ids, add = false, send = true) => {
    if (!add) S.selected.clear();
    for (const id of ids) if (add && S.selected.has(id)) S.selected.delete(id); else S.selected.add(id);
    // v26.1: a moving head picked in the 3D view opens the Moving heads tab at its card (never a block on Stage /
    // Lights); another light picked while on Stage or Moving heads opens Lights
    const only = S.selected.size === 1 ? view.data.fixtures.find((f) => f.id === [...S.selected][0]) : null;
    if (S.setup && only && send) {
      if (isHead(view, only) && S.tab !== "heads") S.tab = "heads";
      else if (!isHead(view, only) && (S.tab === "stage" || S.tab === "heads")) S.tab = "lights";
    }
    highlight();
    if (S.setup && only && isHead(view, only) && S.tab === "heads") view.headCard?.(only.id);
    if (send) api("POST", "/api/view3d/select", { ids: [...S.selected], by: "3d" }).catch(() => {});
  };
  view.select = select;
  view.hooks.frame.push((v, d) => { // the main window picked something: follow it
    if (d.select_seq !== undefined && d.select_seq !== S.lastSeq) {
      const first = S.lastSeq === -1;
      S.lastSeq = d.select_seq;
      if (!first && d.by !== "3d") {
        select(d.selected || [], false, false);
        if (d.focus && view.stageScene.lights.get(d.focus)) view.camera.centreOn(view.stageScene.lights.get(d.focus).getWorldPosition(new THREE.Vector3()));
      }
    }
    lockState(d.gig_lock);
  });

  // ------------------------------------------------------------ pointer: click, hover, drags
  view.hooks.state.push((v) => {
    if (S.bound) return;
    S.bound = true;
    const cv = v.renderer.domElement;
    let down = null, drag = null;
    cv.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      down = { x: e.clientX, y: e.clientY, id: pickLight(e) };
      if (S.setup && S.tab === "pz" && v.pz?.down?.(e)) { drag = { pz: true }; v.camera.enabled = false; return; } // v26.1 Draw zone
      if (S.setup && S.tab === "lights" && down.id && S.selected.has(down.id) && !locked()) { // drag the selection on the floor
        drag = { start: floorAt(e), from: draftPlaces([...S.selected]) };
        v.camera.enabled = false;
      } else if (!S.setup || S.tab === "pz") { // v26 B3: markers drag in Setup's Points & zones tab too
        const pt = pickPoint(e);
        if (pt && !v.live?.info?.gig_lock) { drag = { point: pt }; v.camera.enabled = false; }
        else if (!S.setup && S.follow && !v.live?.info?.gig_lock) { drag = { follow: true }; v.camera.enabled = false; }
      }
    }, true);
    cv.addEventListener("pointermove", (e) => {
      if (drag?.pz) { v.pz.move(e); return; }
      if (drag?.from && drag.start) {
        const p = floorAt(e);
        if (!p) return;
        const dx = p.x - drag.start.x, dy = p.y - drag.start.y; // each light lands on the 5 cm grid (Shift: free)
        for (const [id, f] of Object.entries(drag.from)) setPlace(id, { at: [snap(f.at[0] + dx, e.shiftKey), snap(f.at[1] + dy, e.shiftKey), f.at[2]] }, false);
        return;
      }
      if (drag?.point) {
        const p = floorAt(e);
        if (p) {
          drag.to = p;
          const at = drag.point.userData.at; // v26.1: the selected ring and the preview beams follow
          v.pz?.dragging?.(drag.point.userData.point, [+p.x.toFixed(3), +p.y.toFixed(3), at[2]]);
        }
        return;
      }
      if (drag?.follow) {
        const p = floorAt(e);
        const now = performance.now();
        if (p && now - (drag.sent || 0) > 120) {
          drag.sent = now;
          api("POST", "/api/follow", { x: +p.x.toFixed(2), y: +p.y.toFixed(2), z: 0 }).catch((err) => toast(err.message, true));
        }
        return;
      }
      hover(e);
    });
    cv.addEventListener("pointerup", async (e) => {
      const moved = down && Math.hypot(e.clientX - down.x, e.clientY - down.y) > 4;
      v.camera.enabled = true;
      if (drag?.pz) { drag = null; down = null; v.pz.up(e); return; }
      if (drag?.point && !drag.to) v.pz?.pick?.(drag.point.userData.point); // v26.1: a click on a marker picks it
      if (drag?.from) { drag = null; down = null; await saveDraft(); return; } // v26.1: a drag saves on release
      if (drag?.point && drag.to) {
        const at = drag.point.userData.at;
        await attempt(() => api("POST", "/api/store/point", { action: "store", name: drag.point.userData.point,
          value: { at: [+drag.to.x.toFixed(3), +drag.to.y.toFixed(3), at[2]] } }), t("v3d.point_moved"));
      }
      const wasDrag = !!drag;
      drag = null;
      if (!down || moved || wasDrag) { down = null; return; }
      if (v.match?.active() && !down.id) v.match.room(pickRoom(e)); // v14: a mark / test spot for the beam match
      else if (v.axis?.active() && v.axis.listening && !down.id) v.axis.room(pickRoom(e)); // v22.2 Set up head: Test / location
      else if (v.pz?.active() && !down.id) await v.pz.room(e); // v22.1: Points & zones: add a point / zone corner
      else if (down.id) select([down.id], e.ctrlKey || e.metaKey || e.shiftKey);
      else if (!S.setup) select([]);
      down = null;
    });
    cv.addEventListener("dblclick", (e) => {
      const id = pickLight(e);
      const pt = pickPoint(e);
      const obj = id ? v.stageScene.lights.get(id) : pt;
      if (obj) v.camera.centreOn(obj.getWorldPosition(new THREE.Vector3()));
    });
    cv.addEventListener("pointerleave", () => document.getElementById("v3d-tip").classList.add("hidden"));
    document.addEventListener("keydown", keys);
    toolbarButtons(v);
  });

  const pickPoint = (e) => {
    if (!view.state.overlays.points) return null;
    ray.setFromCamera(ndc(e), view.cam3);
    const hits = ray.intersectObjects(view.stageScene.overlays.points.children.filter((m) => m.userData.point), false);
    if (hits[0]) hits[0].object.userData.at = hits[0].object.position.toArray();
    return hits[0]?.object || null;
  };

  function hover(e) {
    const tip = document.getElementById("v3d-tip");
    const id = pickLight(e);
    if (!id) return tip.classList.add("hidden");
    const f = view.data.fixtures.find((x) => x.id === id);
    const s = view.live?.cur?.[id] || {};
    const type = view.data.types[f.type];
    const lines = [`${id} · ${type.name}`, t("v3d.tip_address", { u: f.universe, a: f.address })];
    if (s.colour || s.pixels) lines.push(t("v3d.tip_colour", { c: s.colour || s.pixels.map((p) => p.colour).join(" ") }));
    if (s.pan !== undefined) lines.push(t("v3d.tip_pan", { p: Math.round(s.pan * 100), t: Math.round(s.tilt * 100) }));
    if (f.place.approximate) lines.push(t("v3d.tip_approx"));
    if (!f.place.confirmed && !f.place.haze) lines.push(t("v3d.tip_unconfirmed"));
    tip.textContent = lines.join("\n");
    tip.style.left = `${e.clientX + 14}px`;
    tip.style.top = `${e.clientY + 14}px`;
    tip.classList.remove("hidden");
  }

  // ------------------------------------------------------------ Setup: every edit saves at once (v26.1)
  // A drag on the floor moves the models live (S.draft) and saves on release; everything else saves straight away.
  // Undo is the app's (Ctrl+Z here, or the main window's Undo): each save is one backed-up change.
  const placeOf = (id) => S.draft?.[id] || view.data.fixtures.find((f) => f.id === id)?.place;
  const draftPlaces = (ids) => Object.fromEntries(ids.map((id) => [id, JSON.parse(JSON.stringify(placeOf(id)))]));
  const locked = () => !!view.live?.info?.gig_lock;
  function moveModel(id, cur, change) { // the model follows straight away; the save rebuilds it properly
    const g = view.stageScene.lights.get(id);
    const f = view.data.fixtures.find((x) => x.id === id);
    if (!g || !f || f.place.calibrated) return;
    const old = f.place.at;
    g.position.x += cur.at[0] - (g.userData.drawnAt || old)[0];
    g.position.y += cur.at[1] - (g.userData.drawnAt || old)[1];
    g.position.z += cur.at[2] - (g.userData.drawnAt || old)[2];
    g.userData.drawnAt = cur.at;
    if (("flip" in change || "pose" in change) && f.kind === "bar") { // v14: turn the bar over straight away
      poseLight(g, cur, view.data.types[f.type]?.size_m || [1, 0.1, 0.1]);
      g.userData.place = cur;
    }
  }
  function setPlace(id, change) { // live only (a drag); save() writes it
    const cur = { ...placeOf(id), ...change };
    S.draft = { ...(S.draft || {}), [id]: cur };
    moveModel(id, cur, change);
  }
  const wire = (p) => ({ at: p.at.map((v) => +(+v).toFixed(3)), pose: p.pose, face: +p.face || 0, tilt: +p.tilt || 0, flip: !!p.flip });
  async function saveChanges(changes, confirm = false) { // {id: change} -> one backed-up save
    if (locked()) { toast(t("v3d.locked"), true); S.draft = null; await view.loadStatic(); return false; }
    const positions = {};
    for (const [id, ch] of Object.entries(changes)) positions[id] = wire({ ...placeOf(id), ...ch });
    S.draft = null;
    const r = await attempt(() => api("POST", "/api/view3d/place", { positions, confirm }), t(confirm ? "v3d.confirmed" : "v3d.saved"));
    await view.loadStatic();
    renderPanel();
    return !!r;
  }
  view.savePlaces = saveChanges;
  async function saveDraft() { // a drag ended: save where the lights landed
    const d = S.draft;
    if (!d) return;
    const ch = Object.fromEntries(Object.entries(d).map(([id, p]) => [id, { at: p.at }]));
    await saveChanges(ch);
  }
  async function appUndo(redo = false) { // the app's undo / redo (the same as the main window's)
    const r = await attempt(() => api("POST", redo ? "/api/redo" : "/api/undo", {}), t(redo ? "v3d.redone" : "v3d.undone"));
    if (r) { await view.loadStatic(); renderPanel(); }
  }
  view.appUndo = appUndo;

  function keys(e) {
    if (!S.setup || e.target.closest?.("input, select, textarea")) return;
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); return appUndo(e.shiftKey); }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") { e.preventDefault(); return appUndo(true); }
    if (!S.selected.size || S.tab !== "lights") return;
    const step = e.shiftKey ? 0.01 : 0.05;
    const d = { ArrowLeft: [-step, 0, 0], ArrowRight: [step, 0, 0], ArrowUp: [0, step, 0], ArrowDown: [0, -step, 0],
      PageUp: [0, 0, step], PageDown: [0, 0, -step] }[e.key];
    if (!d) return;
    e.preventDefault();
    const ch = {};
    for (const id of S.selected) {
      const p = placeOf(id);
      ch[id] = { at: [p.at[0] + d[0], p.at[1] + d[1], Math.max(0, p.at[2] + d[2])] };
      setPlace(id, ch[id]);
    }
    clearTimeout(S.nudgeTimer); // a run of arrow presses is one save
    S.nudgeTimer = setTimeout(() => saveDraft(), 500);
  }

  // ------------------------------------------------------------ helpers
  const helpers = { // each returns {id: change} (saved at once) or null
    row: () => { // spread the selection evenly between two x values
      const ids = [...S.selected].sort((a, b) => placeOf(a).at[0] - placeOf(b).at[0]);
      if (ids.length < 2) return toast(t("v3d.need_two"), true);
      const v = prompt(t("v3d.row_prompt"), `${placeOf(ids[0]).at[0]} ${placeOf(ids.at(-1)).at[0]}`);
      const [a, b] = (v || "").split(/[\s,]+/).map(Number);
      if (!Number.isFinite(a) || !Number.isFinite(b)) return null;
      return Object.fromEntries(ids.map((id, i) => { const p = placeOf(id); return [id, { at: [a + ((b - a) * i) / (ids.length - 1), p.at[1], p.at[2]] }]; }));
    },
    mirror: () => { // pairs _l / _r, _a / _b, 1 <-> 4, 2 <-> 3 about the centreline
      const all = view.data.fixtures.map((f) => f.id);
      const ch = {};
      for (const id of S.selected) {
        const o = partner(id, all);
        if (!o) continue;
        const p = placeOf(id);
        ch[o] = { at: [-p.at[0], p.at[1], p.at[2]], pose: p.pose, face: -(p.face || 0), tilt: p.tilt || 0 };
      }
      if (!Object.keys(ch).length) { toast(t("v3d.no_pairs"), true); return null; }
      return ch;
    },
    height: () => { // copy the first selected light's height to the rest
      const ids = [...S.selected];
      if (ids.length < 2) return toast(t("v3d.need_two"), true);
      const z = placeOf(ids[0]).at[2];
      return Object.fromEntries(ids.slice(1).map((id) => { const p = placeOf(id); return [id, { at: [p.at[0], p.at[1], z] }]; }));
    },
    bars: () => Object.fromEntries(view.data.fixtures.filter((f) => f.kind === "bar").map((f) => [f.id, { pose: "standing" }])),
    flip: () => { // v14: turn the selected bars over (3D picture only)
      const bars = selectedBars();
      if (!bars.length) return toast(t("v3d.need_bar"), true);
      const on = !bars.every((id) => placeOf(id).flip);
      return Object.fromEntries(bars.map((id) => [id, { flip: on }]));
    },
  };
  async function helper(k) {
    const ch = helpers[k]();
    if (ch && Object.keys(ch).length) await saveChanges(ch);
  }
  function selectedBars() {
    return [...S.selected].filter((id) => view.data.fixtures.find((f) => f.id === id)?.kind === "bar");
  }
  function flipBox() { // v14: "Upside down" (standing) / "Reversed" (flat, hung) for the selected bars
    const bars = selectedBars();
    if (!bars.length || bars.length !== S.selected.size) return [];
    const standing = bars.every((id) => placeOf(id).pose === "standing");
    const on = bars.every((id) => placeOf(id).flip);
    return [el("label", { class: "check", title: t("v3d.flip_tip") },
      el("input", { type: "checkbox", "data-f": "flip", checked: on || undefined,
        onchange: (e) => saveChanges(Object.fromEntries(bars.map((id) => [id, { flip: e.target.checked }]))) }),
      el("span", { text: standing ? t("v3d.flip_standing") : t("v3d.flip_other") })),
    el("p", { class: "muted", "data-f": "flip-note", text: t("v3d.flip_note") })];
  }
  function showPx1(on) {
    for (const g of view.stageScene.lights.values()) g.traverse((c) => { if (c.userData.px1) c.visible = on; });
  }

  // ------------------------------------------------------------ the panel
  function field(label, input) { return el("label", { class: "hz-field" }, el("span", { text: label }), input); }
  function num(value, on, step = 0.05, attrs = {}) {
    return el("input", { type: "number", class: "num", step, value: (+value).toFixed(3).replace(/\.?0+$/, ""), onchange: (e) => on(+e.target.value), ...attrs });
  }
  function renderPanel() {
    const side = document.getElementById("v3d-side");
    side.classList.toggle("hidden", !S.setup);
    document.body.classList.toggle("v3d-side-on", S.setup); // v26.1: the toolbar ends at the panel's left edge
    showPx1(S.setup);
    document.getElementById("v3d-pz")?.classList.toggle("on", S.setup && S.tab === "pz");
    if (!S.setup) { view.pz?.render?.(); return; } // v26.1: the Points & zones drawing / beams go with the tab
    const lock = locked();
    // v26.1: under gig lock Setup opens read-only - the tabs work, every edit is disabled (a disabled fieldset)
    const body = (id, ...kids) => el("fieldset", { class: "v3d-tab-body", id, role: "tabpanel", disabled: lock || undefined }, ...kids);
    const head = [el("h2", { text: t("v3d.setup") }), tabBar(),
      lock ? el("p", { class: "warn v3d-readonly", id: "v3d-readonly", text: t("v3d.read_only") }) : null].filter(Boolean);
    if (S.tab === "heads") {
      side.replaceChildren(...head, body("v3d-heads-tab", ...headCards(view, { locked: lock, after: () => view.loadStatic() })));
      return;
    }
    if (S.tab === "pz") {
      side.replaceChildren(...head, body("v3d-pz-host"));
      view.pz?.render();
      return;
    }
    if (S.tab === "lights") {
      side.replaceChildren(...head, body("v3d-lights-tab", ...lightsTab()));
      return;
    }
    side.replaceChildren(...head, body("v3d-stage-tab", ...stageTab()));
  }

  // v26.1 artboard A: Stage (width / depth), Room (ceiling / room width, walls), Props and points
  function stageTab() {
    const room = view.data.room || {};
    const stage = view.data.stage;
    const pair = (...kids) => el("div", { class: "v3d-pair" }, ...kids);
    const cell = (label, input) => el("label", { class: "v3d-cell" }, el("span", { class: "muted", text: label }), input);
    return [
      el("div", { class: "hz-block", "data-block": "stage" }, el("h3", { text: t("v3d.block_stage") }),
        pair(cell(t("v3d.width_m"), num(stage.width, (v) => roomSave({ stage_width: v }), 0.1, { "data-room": "stage_width", min: "1", max: "50" })),
          cell(t("v3d.depth_m"), num(stage.depth, (v) => roomSave({ stage_depth: v }), 0.1, { "data-room": "stage_depth", min: "1", max: "50" }))),
        el("p", { class: "muted", "data-stage-note": "", text: t("v3d.stage_note") })),
      el("div", { class: "hz-block", "data-block": "room" }, el("h3", { text: t("v3d.block_room") }),
        pair(cell(t("v3d.ceiling"), num(room.ceiling || 3, (v) => roomSave({ ceiling: v }), 0.1, { "data-room": "ceiling" })),
          cell(t("v3d.room_width"), num(room.width || stage.width + 2, (v) => roomSave({ width: v }), 0.1, { "data-room": "width", min: "1" }))),
        field(t("v3d.walls"), el("select", { "data-room": "walls", onchange: (e) => roomSave({ walls: e.target.value }) },
          ...["back", "back+sides", "none"].map((w) => el("option", { value: w, selected: (room.walls || "back") === w || undefined }, t("v3d.walls_" + w.replace("+", "_"))))))),
      el("div", { class: "hz-block", "data-block": "props" }, el("h3", { text: t("v3d.block_props") }),
        el("div", { class: "row wrap" },
          el("select", { id: "v3d-prop-kind", "aria-label": t("v3d.prop_kind") }, ...PROP_KINDS.map((k) => el("option", { value: k }, t("v3d.prop_" + k)))),
          el("button", { id: "v3d-add-prop", onclick: addProp }, t("v3d.add_prop_btn")),
          el("button", { id: "v3d-stage-points", type: "button", onclick: () => setTab("pz") }, t("v3d.stage_points_go")),
          el("label", { class: "check" }, el("input", { type: "checkbox", id: "v3d-stage-centre", checked: view.state.overlays.centrelines || undefined,
            onchange: (e) => { view.setOverlay("centrelines", e.target.checked); const b = document.querySelector("[data-ov=centrelines]"); if (b) b.checked = e.target.checked; } }),
          el("span", { text: t("v3d.ov_centrelines") }))),
        ...(view.data.props || []).map((pr) => el("div", { class: "row v3d-prop", "data-prop": pr.name },
          el("span", { class: "grow", text: `${pr.name} (${t("v3d.prop_" + pr.kind)})` }),
          el("button", { class: "mini danger-text", "data-del-prop": pr.name, "aria-label": t("v3d.prop_delete", { name: pr.name }),
            onclick: () => attempt(() => api("POST", "/api/view3d/prop", { delete: pr.name }), t("v3d.saved")).then(() => view.loadStatic()) }, "✕")))),
    ];
  }

  // v26.1 Lights: everything that isn't a moving head - pick / select, x / y / height, pose, face, tilt, flip, the
  // helpers, Confirm all and the Tape list; every edit saves at once
  function lightsTab() {
    const lights = view.data.fixtures.filter((f) => !isHead(view, f) && !f.place.haze);
    const ids = [...S.selected].filter((id) => lights.some((f) => f.id === id));
    const sel = ids.length === 1 ? ids[0] : null;
    const f = sel && view.data.fixtures.find((x) => x.id === sel);
    const p = sel && placeOf(sel);
    const picker = el("select", { id: "v3d-light-pick", "aria-label": t("v3d.pick_a_light"),
      onchange: (e) => { if (e.target.value) select([e.target.value]); } },
    el("option", { value: "", selected: !sel || undefined }, ids.length > 1 ? t("v3d.pick_light", { n: ids.length }) : t("v3d.pick_a_light")),
    ...lights.map((x) => el("option", { value: x.id, selected: x.id === sel || undefined }, x.id)));
    const save1 = (change) => saveChanges({ [sel]: change });
    return [
      el("div", { class: "hz-block", "data-block": "light" },
        el("div", { class: "row" }, el("h3", { class: "grow", text: sel || t("v3d.pick_light", { n: ids.length }) }), picker),
        ...(f ? [
          f.place.calibrated ? el("p", { class: "muted", text: t("v3d.calibrated_edit") }) : null,
          el("div", { class: "hc-xyz" }, ...["x", "y", "z"].map((k, i) => el("label", { class: "v3d-cell" }, el("span", { class: "muted", text: t("v3d.c_" + k) }),
            num(p.at[i], (v) => { const at = [...p.at]; at[i] = i === 2 ? Math.max(0, v) : v; save1({ at }); }, 0.05, { "data-f": k })))),
          field(t("v3d.f_pose"), el("select", { "data-f": "pose", onchange: (e) => save1({ pose: e.target.value }) },
            ...POSES.map((x) => el("option", { value: x, selected: p.pose === x || undefined }, t("v3d.pose_" + x))))),
          field(t("v3d.f_face"), num(p.face || 0, (v) => save1({ face: v }), 5, { "data-f": "face" })),
          field(t("v3d.f_tilt"), num(p.tilt || 0, (v) => save1({ tilt: v }), 5, { "data-f": "tilt" })),
        ] : [el("p", { class: "muted", text: t("v3d.lights_help") })]),
        ...flipBox(),
        el("div", { class: "row wrap" }, ...Object.keys(helpers).map((k) => el("button", { class: "mini", "data-helper": k, onclick: () => helper(k) }, t("v3d.helper_" + k))))),
      el("div", { class: "row wrap v3d-setup-actions" },
        el("button", { id: "v3d-confirm", onclick: () => saveChanges({}, true) }, t("v3d.confirm")),
        el("button", { id: "v3d-tape", onclick: tape }, t("v3d.tape"))),
      el("p", { class: "muted", text: t("v3d.lights_saves") }),
    ];
  }
  function tabBar() {
    return el("div", { class: "v3d-tabs", role: "tablist", "aria-label": t("v3d.setup") }, ...TABS.map((k) => el("button", {
      type: "button", role: "tab", id: `v3d-tab-${k}`, "data-tab": k, class: S.tab === k ? "on" : "", "aria-selected": String(S.tab === k),
      onclick: () => setTab(k) }, t("v3d.tab_" + k))));
  }
  function setTab(k) {
    if (!TABS.includes(k)) return;
    S.tab = k;
    try { sessionStorage.setItem(TAB_KEY, k); } catch { /* private mode */ }
    if (k === "pz") { // its markers and zone boxes shown
      view.pz?.preTick?.();
      for (const ov of ["points", "zones"]) {
        if (!view.state.overlays[ov]) view.setOverlay(ov, true);
        const b = document.querySelector(`[data-ov=${ov}]`);
        if (b) b.checked = true;
      }
    }
    renderPanel();
    if (k !== "pz") view.pz?.render?.(); // the panel's own state (aim mode) follows
  }
  view.setTab = setTab;
  view.refreshSetup = () => { if (S.setup) renderPanel(); }; // v26.1: a wizard in a card closed
  view.hooks.static.push(() => { if (S.setup) renderPanel(); });

  async function roomSave(change) {
    if (await attempt(() => api("POST", "/api/view3d/room", { changes: change }), t("v3d.saved"))) await view.loadStatic();
    renderPanel();
  }
  async function addProp() {
    const kind = document.getElementById("v3d-prop-kind").value;
    const name = (prompt(t("v3d.prop_name"), t("v3d.prop_" + kind)) || "").trim();
    if (!name) return;
    const at = [0, view.data.stage.depth / 2, 0];
    if (await attempt(() => api("POST", "/api/view3d/prop", { prop: { name, kind, at } }), t("v3d.saved"))) await view.loadStatic();
    renderPanel();
  }
  function tape() { // a load-in list: light, x from centre, y from the stage front, height
    const rows = view.data.fixtures.filter((f) => !f.place.haze).map((f) => { const p = placeOf(f.id); return [f.id, p.at[0], p.at[1], p.at[2], p.pose]; });
    const w = window.open("", "_blank");
    if (!w) return toast(t("v3d.popup_blocked"), true);
    w.document.title = t("v3d.tape_title");
    const table = w.document.createElement("table");
    table.innerHTML = `<tr><th>${t("v3d.tape_light")}</th><th>${t("v3d.tape_x")}</th><th>${t("v3d.tape_y")}</th><th>${t("v3d.tape_z")}</th><th>${t("v3d.f_pose")}</th></tr>`;
    for (const r of rows) {
      const tr = w.document.createElement("tr");
      for (const c of [r[0], `${r[1] >= 0 ? "+" : ""}${(+r[1]).toFixed(2)} m`, `${(+r[2]).toFixed(2)} m`, `${(+r[3]).toFixed(2)} m`, t("v3d.pose_" + r[4])]) {
        const td = w.document.createElement("td");
        td.textContent = c;
        tr.append(td);
      }
      table.append(tr);
    }
    table.border = "1";
    table.cellPadding = "4";
    w.document.body.append(table);
    w.print?.();
  }

  // ------------------------------------------------------------ toolbar: Setup, Follow
  function lockState(lk) { // v26.1: under gig lock Setup still opens, read-only
    const b = document.getElementById("v3d-setup");
    if (b) b.title = lk ? t("v3d.read_only_tip") : t("v3d.setup_tip");
    if (S.lock === !!lk) return;
    S.lock = !!lk;
    if (S.setup) renderPanel();
  }
  // v26.1: the Moving heads tab at a head's card (scrolled to it, marked)
  view.headCard = (id) => {
    const card = document.querySelector(`#v3d-heads-tab [data-hc="${id}"]`);
    if (!card) return;
    document.querySelectorAll("#v3d-heads-tab .hc-card.on").forEach((c) => c.classList.remove("on"));
    card.classList.add("on");
    card.scrollIntoView({ block: "start" });
  };
  // v24: Setup on / off from code (the Heads page's "Set up heads in 3D" deep link)
  view.setSetup = (on) => {
    if (S.setup === !!on) return S.setup;
    S.setup = !!on;
    document.getElementById("v3d-setup")?.classList.toggle("on", S.setup);
    renderPanel();
    return S.setup;
  };
  view.selected = () => [...S.selected];
  function toolbarButtons(v) {
    const box = document.getElementById("v3d-extra");
    if (!box || document.getElementById("v3d-setup")) return;
    const setupBtn = el("button", { id: "v3d-setup", class: "toggle", title: t("v3d.setup_tip"), onclick: () => {
      S.setup = !S.setup;
      setupBtn.classList.toggle("on", S.setup);
      if (S.setup && window.innerWidth < 900) try { window.resizeBy(340, 0); } catch {} // the window widens for the panel
      renderPanel();
    } }, t("v3d.setup"));
    const follow = el("label", { class: "check", title: t("v3d.follow_tip") }, el("input", { type: "checkbox", id: "v3d-follow",
      onchange: (e) => { S.follow = e.target.checked; if (!S.follow) api("POST", "/api/follow", { clear: true }).catch(() => {}); } }), el("span", { text: t("v3d.follow") }));
    box.append(setupBtn, follow);
    lockState(v.live?.info?.gig_lock);
  }
}
