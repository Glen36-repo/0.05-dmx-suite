// 3D view Set up head (v22.2, v24: four steps): one panel for a moving head - replaces the v22 Axis set panel and
// the Setup panel's Mount block.
//   1 Place      From a stand... (fills place and mount, and which way pan turns, then on to Point); else x
//                (+ = stage left, the audience's right) and y, typed or a click on the floor under the head, and the
//                height (floor to the middle of the yoke)
//   2 Mount      Upright / Hung / Side left / Side right - ONE setting: the calibration mount and the 3D pose
//   3 Point      Z -> X -> Y (side mounts Z -> Y -> Down), coloured like the gizmo arrows: jog the beam along each
//                arrow and Set. X / Y anywhere along the arrow's line (the wall ahead or the floor line under it)
//                (Enter = Set while the pad has focus)
//   4 Check      Point at front centre (a target ring on the floor there) (the unsaved result), "did it land on your centre mark?" - Save waits for
//                Yes, because a mirrored X or a wrong mount fit the touches perfectly and only this shows them.
//                Test (click in the room), the per-touch errors, Copy to pair.
// The touches ride on the v22 Axis set session (axisset.py), so rule 8 applies to every jog and test. Off under gig
// lock. Beam match stays under Other methods (match.js); Clear and the stands as before.
import { api, cmd, toast } from "../api.js";
import { el } from "../dom.js";
import { t } from "../i18n.js";
import { clearCalibration } from "../clearcal.js";
import { padReadout } from "../padreadout.js";
import * as THREE from "../vendor/three.module.min.js";
import { disposeTree } from "./dispose.js";
import { AXIS_COLOURS, axisGizmo } from "./extras.js";
import { badgeOf, jogPad } from "./match.js";

const STEPS = ["place", "mount", "point", "check"];
const MOUNTS = ["upright", "hung", "side_l", "side_r"];
const r3 = (v) => Math.round(v * 1000) / 1000;
export const axisLabel = (a) => (a === "down" ? t("axis.down") : a.toUpperCase());

export function install(view) {
  const H = { head: null, step: "place", st: null, axis: null, pos: [0.5, 0.5], fine: false, testing: false, picking: false,
    checked: null, stands: {}, started: false };
  view.axis = H; // setup.js sends room clicks here (Test, the location pick)
  let gizmo = null;
  let target = null; // v24: the Check step's ring at front centre

  const fx = (id) => view.data?.fixtures.find((f) => f.id === id);
  const isHead = (id) => { const f = fx(id), ty = f && view.data.types[f.type]; return !!ty && ty.style === "head" && !ty.colour_only; };
  const blocked = () => (view.live?.info?.gig_lock ? t("match.gig_lock") : null);
  const place = () => fx(H.head)?.place || {};
  async function call(action, args = {}) {
    const r = await api("POST", "/api/calibration", { action, fixture: H.head, ...args });
    H.st = r.axis_set || null;
    if (r.stands) H.stands = r.stands.stands || {};
    return r;
  }
  async function loadStands() {
    try { H.stands = (await api("POST", "/api/calibration", { action: "stands" })).stands.stands || {}; } catch { /* offline */ }
  }
  loadStands();
  const reselect = () => view.setup && view.select([H.head], false, false);

  // ---------------------------------------------------------------- Setup panel: the head's block
  H.panel = (id) => {
    if (!isHead(id)) return [];
    const p = fx(id).place, badge = badgeOf(p);
    const after = () => view.loadStatic().then(() => view.setup && view.select([id], false, false));
    return [el("div", { class: "hz-block", "data-block": "headsetup", "data-head": id },
      el("h3", {}, t("hs.title_short"), badge ? el("span", { class: "badge", "data-badge": badge, text: t("match.badge_" + badge) }) : null),
      el("p", { class: "muted", text: t("hs.help") }),
      el("div", { class: "row wrap" },
        el("button", { class: "primary", id: "v3d-hs-open", disabled: blocked() || undefined, title: blocked() || "",
          onclick: () => open(id) }, t(H.head === id ? "hs.resume" : "hs.open")),
        p.source === "axis" ? el("button", { class: "mini", "data-stand": "save", disabled: blocked() || undefined,
          onclick: () => H.saveStand(id) }, t("axis.stand_save")) : null,
        el("button", { id: "v3d-clear", class: "danger", disabled: blocked() || undefined,
          onclick: () => clearCalibration([id], after) }, t("clear.button"))),
      el("details", { class: "hs-other", id: "v3d-hs-other" }, el("summary", { text: t("hs.other") }),
        el("p", { class: "muted", text: t("hs.other_help") }),
        el("button", { id: "v3d-match", disabled: blocked() || !p.mount_set || undefined,
          title: !p.mount_set ? t("match.no_mount") : blocked() || "", onclick: () => view.match?.start(id) },
        t(p.calibrated ? "match.rematch" : "match.start"))))];
  };

  // ---------------------------------------------------------------- open / close
  function open(id) {
    if (H.head && H.head !== id) close();
    H.head = id;
    const p = place();
    H.step = !p.mount_set ? "place" : (H.st?.touches?.[id] ? "point" : "place");
    H.checked = null; H.testing = false; H.picking = false;
    render();
    if (H.step === "point") startPoint();
  }
  async function cancel() {
    if (H.started) { try { await call("axis_set_cancel"); } catch { /* closing anyway */ } }
    close();
  }
  function close() {
    H.head = null; H.st = null; H.started = false; H.testing = false; H.picking = false;
    drawGizmo(null);
    drawTarget(false);
    document.getElementById("v3d-hs-panel")?.remove();
  }
  H.active = () => !!H.head;
  H.open = open; // v26 B2: the Moving heads card's Full wizard
  H.room = (pt) => { // a click in the room: the location pick, or Test
    if (!H.head || !pt) return;
    if (H.picking) { H.picking = false; return savePlace({ x: r3(pt.x), y: r3(pt.y) }); }
    if (H.testing) call("axis_set_test", { at: [r3(pt.x), r3(pt.y), r3(Math.max(0, pt.z))] }).catch((e) => toast(e.message, true));
  };
  Object.defineProperty(H, "listening", { get: () => H.testing || H.picking });

  // ---------------------------------------------------------------- steps 1-2: place and mount (saved at once)
  async function savePlace({ x, y, z }) {
    const at = [...(place().at || [0, 0, 0])];
    if (x !== undefined) at[0] = x;
    if (y !== undefined) at[1] = y;
    if (z !== undefined) at[2] = z;
    try {
      await api("POST", "/api/view3d/place", { positions: { [H.head]: { at } } });
      await view.loadStatic();
      reselect();
      render();
    } catch (e) { toast(e.message, true); }
  }
  async function setMount(m) {
    const p = place();
    if (p.mount_set === m) return go("point");
    if (p.calibrated && !confirm(t("match.mount_clears"))) return;
    try {
      await api("POST", "/api/view3d/place", { positions: { [H.head]: { mount: m, pose: m === "hung" ? "hung" : "upright" } } });
      H.started = false; // touches were for the old mount
      await view.loadStatic();
      reselect();
      go("point");
    } catch (e) { toast(e.message, true); }
  }
  async function applyStand(name) {
    try {
      const r = await api("POST", "/api/calibration", { action: "apply_stand", fixture: H.head, stand: name });
      (r.result?.warnings || []).forEach((w) => toast(w));
      toast(t("hs.stand_applied", { stand: name }));
      H.started = false;
      await view.loadStatic();
      reselect();
      go("point");
    } catch (e) { toast(e.message, true); }
  }

  // ---------------------------------------------------------------- step 3: point (the Axis set session)
  async function startPoint() {
    if (H.started && H.st?.head === H.head) return render();
    try {
      await call("axis_set_start", place().source === "stand" ? { from: "stand" } : {});
      H.started = true;
      const ro = H.st?.readout;
      if (ro) H.pos = [ro.out.pan, ro.out.tilt];
      H.axis = (H.st.steps || []).find((s) => !H.st.touches?.[H.head]?.[s]) || H.st.steps?.[0];
    } catch (e) { toast(e.message, true); H.step = "mount"; }
    drawGizmo(H.st);
    render();
  }
  function drawGizmo(st) {
    if (gizmo) { disposeTree(gizmo); view.stageScene.scene.remove(gizmo); }
    gizmo = null;
    if (!st?.pos) return;
    gizmo = axisGizmo(st.pos, { yDir: st.y_dir, zDir: st.mount === "hung" ? -1 : 1, stage: view.data.stage || undefined });
    view.stageScene.scene.add(gizmo);
  }
  function send(force = false) {
    const now = performance.now();
    if (!force && now - (H.sent || 0) < 40) return;
    H.sent = now;
    cmd("position", { fixture: H.head, pan: H.pos[0], tilt: H.pos[1] });
  }
  const instruction = (a) => {
    const mount = H.st?.mount;
    if (a === "z") return t("axis.do_z_" + (mount === "hung" ? "hung" : mount === "upright" ? "upright" : "side"));
    if (a === "down") return t("axis.do_down");
    return a === "x" ? t("hs.do_x") : t(H.st.y_dir < 0 ? "hs.do_y_audience" : "hs.do_y_upstage");
  };
  async function touch() {
    const a = H.axis;
    try {
      await call("axis_set_touch", { axis: a });
      const left = H.st.steps.filter((s) => !H.st.touches?.[H.head]?.[s]);
      H.axis = left[0] || null;
      if (!left.length || (H.st.pan_sign != null && left.length === 1 && left[0] !== "z")) await solve();
      else render();
    } catch (e) { toast(e.message, true); }
  }
  async function solve() {
    try {
      await call("axis_set_solve");
      H.checked = null;
      go("check");
    } catch (e) { toast(e.message, true); render(); }
  }

  // v24: a high-contrast ring and dot at front centre (axisset.FRONT_CENTRE = 0, 0, 0; the scene is z-up) while the
  // Check step has pointed there; freed with disposeTree on leaving the step, cancel, save and close
  function drawTarget(on) {
    if (on && target) return;
    if (target) { disposeTree(target); view.stageScene.scene.remove(target); target = null; }
    if (!on) return;
    const mat = () => new THREE.MeshBasicMaterial({ color: 0xffb020, side: THREE.DoubleSide, depthWrite: false, transparent: true });
    target = new THREE.Group();
    target.name = "hs-target";
    const ring = new THREE.Mesh(new THREE.RingGeometry(0.18, 0.24, 32), mat());
    ring.position.set(0, 0, 0.01);
    const dot = new THREE.Mesh(new THREE.CircleGeometry(0.04, 16), mat());
    dot.position.set(0, 0, 0.012);
    target.add(ring, dot);
    target.renderOrder = 10;
    view.stageScene.scene.add(target);
  }
  H.target = () => target; // for tests

  // ---------------------------------------------------------------- step 4: check and save
  async function checkFront() {
    try { await call("axis_set_check_front"); H.checked = "asked"; H.testing = false; render(); } catch (e) { toast(e.message, true); }
  }
  async function save() {
    try {
      await call("axis_set_save");
      toast(t("axis.saved_next", { head: H.head }));
      const id = H.head;
      close();
      await view.loadStatic();
      view.setup && view.select([id], false, false);
      view.pz?.nudge(); // v22.1: next, stage points and room zones
    } catch (e) { toast(e.message, true); }
  }
  async function copyPair(to) {
    try { await call("axis_set_copy_pair", { to }); toast(t("axis.copied", { to })); await view.loadStatic(); } catch (e) { toast(e.message, true); }
  }
  const mirrorOf = (id) => { // the other head of the same type nearest the mirrored place
    const f = fx(id), at = f.place.at;
    const others = view.data.fixtures.filter((o) => o.id !== id && o.type === f.type && isHead(o.id));
    others.sort((a, b) => Math.hypot(a.place.at[0] + at[0], a.place.at[1] - at[1]) - Math.hypot(b.place.at[0] + at[0], b.place.at[1] - at[1]));
    return others[0]?.id;
  };

  // ---------------------------------------------------------------- the panel
  function go(step) {
    if (step !== "check") H.checked = null;
    H.step = step;
    H.testing = false; H.picking = false;
    if (step === "point") return startPoint();
    render();
  }
  const done = (s) => {
    const p = place();
    if (s === "place") return !!p.confirmed || !!p.calibrated;
    if (s === "mount") return !!p.mount_set;
    if (s === "point") return !!H.st?.result || (!H.started && p.source === "axis");
    return p.source === "axis" && !H.started;
  };
  const num = (value, on, attrs = {}) => el("input", { type: "number", class: "num", step: "0.05", value: r3(+value || 0),
    onchange: (e) => on(+e.target.value), ...attrs });

  function standRow() { // v24: From a stand... at the top of Place (moved from Mount)
    if (!Object.keys(H.stands).length) return null;
    const sel = el("select", { id: "v3d-hs-stand", "aria-label": t("axis.stand") },
      el("option", { value: "" }, t("axis.stand_pick")), ...Object.keys(H.stands).map((n) => el("option", { value: n }, n)));
    return el("div", { class: "row wrap stand-row" }, el("span", { class: "muted", text: t("hs.from_stand") }), sel,
      el("button", { class: "mini", "data-stand": "apply", disabled: blocked() || undefined,
        onclick: () => sel.value && applyStand(sel.value) }, t("axis.stand_apply")),
      el("button", { class: "mini", "data-stand": "rename", disabled: blocked() || undefined, onclick: () => {
        const o = sel.value, n = o && prompt(t("axis.stand_rename"), o);
        if (n) stand("rename_stand", { name: o, new_name: n }, t("v3d.saved"));
      } }, t("axis.stand_rename")),
      el("button", { class: "mini", "data-stand": "delete", disabled: blocked() || undefined, onclick: () => {
        const o = sel.value;
        if (o && confirm(t("axis.stand_delete_q", { stand: o }))) stand("delete_stand", { name: o }, t("v3d.saved"));
      } }, t("axis.stand_delete")));
  }
  function stepPlace() {
    const at = place().at || [0, 0, 0];
    return [
      standRow(),
      el("p", { "data-hs-help": "place", text: t("hs.place_help") }),
      el("label", { class: "hz-field" }, el("span", { text: t("hs.x") }), num(at[0], (v) => savePlace({ x: v }), { id: "v3d-hs-x" })),
      el("label", { class: "hz-field" }, el("span", { text: t("hs.y") }), num(at[1], (v) => savePlace({ y: v }), { id: "v3d-hs-y" })),
      el("label", { class: "hz-field" }, el("span", { text: t("hs.height") }), num(at[2], (v) => savePlace({ z: v }), { id: "v3d-hs-z", min: "0" })),
      el("button", { id: "v3d-hs-pick", class: H.picking ? "on" : "", "aria-pressed": String(H.picking),
        onclick: () => { H.picking = !H.picking; render(); } }, t(H.picking ? "hs.picking" : "hs.pick")),
    ];
  }
  function stepMount() {
    const mount = place().mount_set || null;
    return [
      el("p", { "data-hs-help": "mount", text: t("hs.mount_help") }),
      el("div", { class: "mount-row" }, ...MOUNTS.map((m) => el("button", { type: "button", class: "mount-btn" + (mount === m ? " on" : ""),
        "data-mount": m, "aria-pressed": String(mount === m), title: t("match.mount_" + m + "_tip"), disabled: blocked() || undefined,
        onclick: () => setMount(m) }, el("span", { class: "mount-pic", "data-pic": m }), el("span", { text: t("match.mount_" + m) })))),
    ];
  }
  async function stand(action, args, msg) { // stand list upkeep: rename / delete / Save as stand
    try {
      const r = await api("POST", "/api/calibration", { action, ...args });
      H.stands = r.stands?.stands || H.stands;
      toast(msg);
      render();
      if (view.setup) reselect();
    } catch (e) { toast(e.message, true); }
  }
  H.saveStand = (id) => { // the Setup panel's "Save as stand…" (a head set by Axis set)
    const n = prompt(t("axis.stand_name"));
    if (n) stand("save_stand", { fixture: id, name: n }, t("axis.stand_saved", { stand: n }));
  };
  function stepPoint() {
    const st = H.st;
    if (!st || !H.started) return [el("p", { class: "muted", text: t("hs.starting") })];
    const touched = st.touches?.[H.head] || {};
    const tabs = el("div", { class: "row axis-tabs", role: "tablist" }, ...st.steps.map((s) => el("button", { role: "tab", class: "mini" + (H.axis === s ? " on" : ""),
      "data-axis-tab": s, "data-done": touched[s] ? "1" : "0", style: `--axis-col: ${AXIS_COLOURS[s]}`, "aria-selected": String(H.axis === s),
      onclick: () => { H.axis = s; render(); } }, `${touched[s] ? "✓ " : ""}${axisLabel(s)}`)));
    const out = [el("p", { class: "muted", text: t("hs.point_help") }), tabs];
    if (H.axis) {
      out.push(el("p", { "data-axis-help": H.axis }, el("span", { class: "axis-chip", "data-axis-chip": H.axis, style: `--axis-col: ${AXIS_COLOURS[H.axis]}`,
        text: axisLabel(H.axis) }), " ", instruction(H.axis)),
      el("div", { class: "match-jog" }, jogPad(H, send, { onEnter: () => !blocked() && H.axis && touch() }),
        el("div", {}, el("label", { class: "check" }, el("input", { type: "checkbox", checked: H.fine || undefined, onchange: (e) => { H.fine = e.target.checked; } }),
          el("span", { text: t("match.fine") })),
        padReadout({ fid: H.head, send: (pan, tilt) => { H.pos = [pan, tilt]; send(true); document.querySelector("#v3d-hs-panel .match-pad")?.place?.(); },
          disabled: blocked }))),
      el("button", { class: "primary axis-set", id: "v3d-axis-set", style: `--axis-col: ${AXIS_COLOURS[H.axis]}`, disabled: blocked() || undefined,
        onclick: touch }, t("axis.set", { axis: axisLabel(H.axis) })));
    }
    if (Object.keys(touched).length >= 2) out.push(el("button", { id: "v3d-axis-solve", class: H.axis ? "" : "primary", onclick: solve }, t("hs.solve")));
    return out;
  }
  function stepCheck() {
    const r = H.st?.result;
    if (!r) return [el("p", { class: "muted", text: t("hs.check_need") }), el("button", { onclick: () => go("point") }, t("hs.back_point"))];
    const out = [el("div", { class: "match-result" + (r.good ? " good" : " warn"), "data-axis-good": r.good ? "1" : "0" },
      ...Object.keys(r.error_deg).map((a) => el("div", { class: "row axis-err", "data-axis-row": a, style: `--axis-col: ${AXIS_COLOURS[a]}` },
        el("span", { class: "dot " + (r.square[a] ? "ok" : "warn") }),
        el("span", { class: "grow", text: t("axis.err", { axis: axisLabel(a), deg: r.error_deg[a], cm: r.error_cm[a] }) }),
        r.square[a] ? null : el("button", { class: "mini", "data-retouch": a, onclick: () => { H.axis = a; go("point"); } }, t("axis.retouch")))))];
    out.push(el("p", { "data-hs-help": "check", text: t("hs.check_help") }),
      el("button", { class: H.checked ? "" : "primary", id: "v3d-hs-front", disabled: blocked() || undefined, onclick: checkFront }, t("hs.front")));
    if (H.checked === "asked") {
      out.push(el("p", { class: "hs-q", text: t("hs.landed_q") }),
        el("div", { class: "row wrap" },
          el("button", { class: "primary", id: "v3d-hs-yes", onclick: () => { H.checked = "yes"; render(); } }, t("hs.landed_yes")),
          el("button", { id: "v3d-hs-no", onclick: () => { H.checked = "no"; render(); } }, t("hs.landed_no"))));
    }
    if (H.checked === "no") {
      out.push(el("div", { class: "hs-why", id: "v3d-hs-why" },
        el("p", { text: t("hs.why_mirror") }), el("button", { class: "mini", "data-hs-fix": "x", onclick: () => { H.axis = "x"; go("point"); } }, t("hs.retouch_x")),
        el("p", { text: t("hs.why_far") }),
        el("div", { class: "row wrap" },
          el("button", { class: "mini", "data-hs-fix": "mount", onclick: () => go("mount") }, t("hs.check_mount")),
          el("button", { class: "mini", "data-hs-fix": "z", onclick: () => { H.axis = "z"; go("point"); } }, t("hs.retouch_z")),
          el("button", { class: "mini", "data-hs-fix": "place", onclick: () => go("place") }, t("hs.check_loc")))));
    }
    const pair = el("select", { id: "v3d-axis-pair", "aria-label": t("axis.pair") },
      ...view.data.fixtures.filter((o) => o.id !== H.head && isHead(o.id)).map((o) => el("option", { value: o.id, selected: o.id === mirrorOf(H.head) || undefined }, o.id)));
    out.push(el("div", { class: "row wrap" },
      el("button", { id: "v3d-axis-test", class: H.testing ? "on" : "", "aria-pressed": String(H.testing), onclick: () => { H.testing = !H.testing; render(); } }, t("match.test")),
      el("button", { class: "primary", id: "v3d-axis-save", disabled: H.checked !== "yes" || blocked() || undefined,
        title: H.checked !== "yes" ? t("hs.save_wait") : "", onclick: save }, t("axis.save"))),
    el("div", { class: "row wrap" }, el("span", { class: "muted", text: t("axis.pair") }), pair,
      el("button", { id: "v3d-axis-copy", onclick: () => pair.value && copyPair(pair.value) }, t("axis.copy_pair"))));
    return out;
  }

  function render() {
    let box = document.getElementById("v3d-hs-panel");
    if (!H.head) return box?.remove();
    const i = STEPS.indexOf(H.step);
    const tabs = el("div", { class: "row hs-steps", role: "tablist" }, ...STEPS.map((s, j) => el("button", { role: "tab",
      class: "mini" + (s === H.step ? " on" : ""), "data-hs-step": s, "data-done": done(s) ? "1" : "0", "aria-selected": String(s === H.step),
      disabled: (j >= 2 && !place().mount_set) || undefined, onclick: () => go(s) }, `${done(s) ? "✓ " : ""}${j + 1}. ${t("hs.step_" + s)}`)));
    drawTarget(H.step === "check" && !!H.checked);
    const body = { place: stepPlace, mount: stepMount, point: stepPoint, check: stepCheck }[H.step]();
    const nav = el("div", { class: "row wizard-nav" },
      el("button", { id: "v3d-hs-back", disabled: i <= 0 || undefined, onclick: () => go(STEPS[i - 1]) }, t("hs.back")),
      el("span", { class: "spacer" }),
      i < 2 ? el("button", { id: "v3d-hs-next", class: "primary", disabled: (i === 1 && !place().mount_set) || undefined,
        onclick: () => go(STEPS[i + 1]) }, t("hs.next")) : null);
    const at = box ? { left: box.style.left, top: box.style.top } : { left: "12px", top: "56px" };
    box?.remove();
    box = el("div", { id: "v3d-hs-panel", class: "v3d-match v3d-axis v3d-hs", role: "dialog", "aria-label": t("hs.title", { head: H.head }) },
      el("div", { class: "row" }, el("strong", { class: "grow", text: t("hs.title", { head: H.head }) }),
        el("button", { class: "mini", id: "v3d-hs-cancel", title: t("hs.cancel"), onclick: cancel }, "✕"),
        el("button", { class: "mini", id: "v3d-hs-hide", title: t("hs.hide"), onclick: () => box.remove() }, "–")),
      blocked() ? el("p", { class: "warn", text: blocked() }) : null,
      tabs, ...body.filter(Boolean), nav);
    box.style.left = at.left; box.style.top = at.top;
    document.body.append(box);
  }
  H.render = render;
  // v24: the Heads page's "Set up heads in 3D" (/3d?setup=heads&head=<id>): Setup on and Set up head on that head,
  // or the first moving head with no saved setup (else the first moving head)
  H.deep = (want) => {
    const heads = (view.data?.fixtures || []).filter((f) => isHead(f.id));
    if (!heads.length) return null;
    const f = heads.find((h) => h.id === want) || heads.find((h) => !h.place?.calibrated) || heads[0];
    if (blocked()) { toast(blocked(), true); return null; }
    view.setSetup?.(true);
    view.setTab?.("stage"); // v26: the head's Set up head block is on the Stage tab with its light
    view.select([f.id]);
    open(f.id);
    return f.id;
  };
  view.hooks.static.push(() => { if (H.head && !fx(H.head)) close(); });
}
