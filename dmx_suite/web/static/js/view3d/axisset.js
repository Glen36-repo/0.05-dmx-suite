// 3D view Axis set (v22 Part B): set a moving head's orientation from three axis touches, no tape marks.
// Setup panel (a moving head selected): Axis set (beside Beam match), the stand picker (apply / Save as stand… /
// Rename / Delete) and Clear (back to head angles). The Axis set panel: the gizmo at the head (X red, Y green, Z blue,
// floor lines, level line); step tabs Z -> X -> Y (side mounts Z -> Y -> down) with done / to do; each step a one-line
// instruction, Floor line / Wall (X / Y), the jog pad + pan / tilt readout, and Set; Solve shows degrees and cm per
// touch (green / amber over 2 degrees, Re-touch), warnings, Test (click in the room), Save and Copy to pair.
// Touches are kept per head until Save, Cancel or Clear. Refused without a mount, while a show / the Autopilot runs,
// under gig lock (the app says why).
import { api, cmd, toast } from "../api.js";
import { el } from "../dom.js";
import { t } from "../i18n.js";
import { clearCalibration } from "../clearcal.js";
import { padReadout } from "../padreadout.js";
import { AXIS_COLOURS, axisGizmo } from "./extras.js";
import { jogPad } from "./match.js";

export function install(view) {
  const A = { st: null, head: null, step: null, ref: { x: "floor", y: "floor" }, pos: [0.5, 0.5], fine: false, testing: false, stands: {} };
  view.axis = A;
  let gizmo = null;

  const fx = (id) => view.data?.fixtures.find((f) => f.id === id);
  const isHead = (id) => { const f = fx(id), ty = f && view.data.types[f.type]; return !!ty && ty.style === "head" && !ty.colour_only; };
  const blocked = () => (view.live?.info?.gig_lock ? t("match.gig_lock") : null);
  async function call(action, args = {}) {
    const r = await api("POST", "/api/calibration", { action, fixture: A.head, ...args });
    A.st = r.axis_set || null;
    if (r.stands) A.stands = r.stands.stands || {};
    return r;
  }
  async function loadStands() {
    try { A.stands = (await api("POST", "/api/calibration", { action: "stands" })).stands.stands || {}; } catch { /* offline */ }
  }
  loadStands();

  // ---------------------------------------------------------------- Setup panel: Axis set, stands, Clear
  A.panel = (id) => {
    if (!isHead(id)) return [];
    const p = fx(id).place;
    const why = !p.mount_set ? t("match.no_mount") : blocked();
    const sel = el("select", { id: "v3d-stand", "aria-label": t("axis.stand") },
      el("option", { value: "" }, t("axis.stand_pick")), ...Object.keys(A.stands).map((n) => el("option", { value: n }, n)));
    const pick = () => document.getElementById("v3d-stand")?.value || ""; // the panel can be redrawn under us
    const standBtn = (key, fn, dis) => el("button", { class: "mini", "data-stand": key, disabled: dis || undefined, onclick: fn }, t("axis.stand_" + key));
    const after = () => view.loadStatic().then(() => view.setup && view.select([id], false, false));
    const stand = (action, args, msg) => api("POST", "/api/calibration", { action, ...args })
      .then((r) => { A.stands = r.stands?.stands || A.stands; (r.result?.warnings || []).forEach((w) => toast(w)); toast(msg); return after(); })
      .catch((e) => toast(e.message, true));
    return [el("div", { class: "hz-block", "data-block": "axis", "data-head": id },
      el("h3", {}, t("axis.title_short")),
      el("p", { class: "muted", text: t("axis.help") }),
      el("div", { class: "row wrap" },
        el("button", { class: "primary", id: "v3d-axis", disabled: why || undefined, title: why || "", onclick: () => start(id) },
          t(A.st?.touches?.[id] ? "axis.resume" : "axis.start")),
        el("button", { id: "v3d-clear", class: "danger", disabled: blocked() || undefined,
          onclick: () => clearCalibration([id], after) }, t("clear.button"))),
      el("div", { class: "row wrap stand-row" }, sel,
        standBtn("apply", () => pick() && stand("apply_stand", { fixture: id, stand: pick() }, t("axis.stand_applied", { stand: pick() })), blocked()),
        standBtn("save", () => { const n = prompt(t("axis.stand_name")); if (n) stand("save_stand", { fixture: id, name: n }, t("axis.stand_saved", { stand: n })); },
          blocked() || !p.calibrated),
        standBtn("rename", () => { const o = pick(), n = o && prompt(t("axis.stand_rename"), o); if (n) stand("rename_stand", { name: o, new_name: n }, t("v3d.saved")); }, blocked()),
        standBtn("delete", () => { const o = pick(); if (o && confirm(t("axis.stand_delete_q", { stand: o }))) stand("delete_stand", { name: o }, t("v3d.saved")); }, blocked())))];
  };

  // ---------------------------------------------------------------- the Axis set panel
  async function start(id) {
    A.head = id; A.testing = false;
    try { await call("axis_set_start", fx(id).place.source === "stand" ? { from: "stand" } : {}); } catch (e) { A.head = null; return toast(e.message, true); }
    const ro = A.st?.readout;
    if (ro) A.pos = [ro.out.pan, ro.out.tilt];
    A.step = (A.st.steps || []).find((s) => !A.st.touches?.[id]?.[s]) || A.st.steps?.[0];
    drawGizmo();
    render();
  }
  async function cancel() {
    try { await call("axis_set_cancel"); } catch { /* closing anyway */ }
    close();
  }
  function close() {
    A.head = null; A.st = null;
    if (gizmo) view.stageScene.scene.remove(gizmo);
    gizmo = null;
    document.getElementById("v3d-axis-panel")?.remove();
  }
  A.active = () => !!A.head;
  A.room = (pt) => { // Test: a click in the room
    if (!A.head || !A.testing || !pt) return;
    call("axis_set_test", { at: [+pt.x.toFixed(3), +pt.y.toFixed(3), +Math.max(0, pt.z).toFixed(3)] }).catch((e) => toast(e.message, true));
  };

  function drawGizmo() {
    if (gizmo) view.stageScene.scene.remove(gizmo);
    if (!A.st?.pos) return;
    gizmo = axisGizmo(A.st.pos, { yDir: A.st.y_dir, zDir: A.st.mount === "hung" ? -1 : 1, stage: view.data.stage || undefined });
    view.stageScene.scene.add(gizmo);
  }

  function send(force = false) {
    const now = performance.now();
    if (!force && now - (A.sent || 0) < 40) return;
    A.sent = now;
    cmd("position", { fixture: A.head, pan: A.pos[0], tilt: A.pos[1] });
  }
  const instruction = (step) => {
    const st = A.st, mount = st.mount;
    if (step === "z") return t("axis.do_z_" + (mount === "hung" ? "hung" : mount === "upright" ? "upright" : "side"));
    if (step === "down") return t("axis.do_down");
    const ref = A.ref[step];
    const dir = step === "x" ? t("axis.dir_x") : t(st.y_dir < 0 ? "axis.dir_audience" : "axis.dir_upstage");
    return t(ref === "wall" ? "axis.do_wall" : "axis.do_floor", { axis: step.toUpperCase(), dir });
  };

  async function touch() {
    const step = A.step;
    try {
      await call("axis_set_touch", { axis: step, ref: step === "x" || step === "y" ? A.ref[step] : step });
      const left = A.st.steps.filter((s) => !A.st.touches?.[A.head]?.[s]);
      A.step = left[0] || null;
      render();
    } catch (e) { toast(e.message, true); }
  }
  async function solve() {
    try { await call("axis_set_solve"); render(); } catch (e) { toast(e.message, true); }
  }
  async function save() {
    try {
      await call("axis_set_save");
      toast(t("axis.saved_next", { head: A.head }));
      close();
      await view.loadStatic();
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

  function render() {
    let box = document.getElementById("v3d-axis-panel");
    if (!A.head) return box?.remove();
    const st = A.st || { steps: [], touches: {} };
    const done = st.touches?.[A.head] || {};
    const tabs = el("div", { class: "row axis-tabs", role: "tablist" }, ...st.steps.map((s) => el("button", { role: "tab", class: "mini" + (A.step === s ? " on" : ""),
      "data-axis-tab": s, "data-done": done[s] ? "1" : "0", style: `--axis-col: ${AXIS_COLOURS[s]}`, "aria-selected": A.step === s ? "true" : "false", onclick: () => { A.step = s; render(); } },
    `${done[s] ? "✓ " : ""}${s === "down" ? t("axis.down") : s.toUpperCase()}`)));
    const body = [
      el("div", { class: "row" }, el("strong", { class: "grow", text: t("axis.title", { head: A.head }) }),
        el("button", { class: "mini", id: "v3d-axis-cancel", title: t("axis.cancel"), onclick: cancel }, "✕"),
        el("button", { class: "mini", id: "v3d-axis-hide", title: t("axis.hide"), onclick: () => box.remove() }, "–")),
      tabs,
    ];
    if (A.step) {
      const refRow = A.step === "x" || A.step === "y" ? el("div", { class: "row", role: "radiogroup" }, ...["floor", "wall"].map((r) => el("label", { class: "check" },
        el("input", { type: "radio", name: "axis-ref", value: r, "data-ref": r, checked: A.ref[A.step] === r || undefined, onchange: () => { A.ref[A.step] = r; render(); } }),
        el("span", { text: t("axis.ref_" + r) })))) : null;
      const chip = el("span", { class: "axis-chip", "data-axis-chip": A.step, style: `--axis-col: ${AXIS_COLOURS[A.step]}`,
        text: A.step === "down" ? t("axis.down") : A.step.toUpperCase() }); // v22.1: the gizmo arrow's colour
      body.push(el("p", { "data-axis-help": A.step }, chip, " ", instruction(A.step)), refRow,
        el("div", { class: "match-jog" }, jogPad(A, send),
          el("div", {}, el("label", { class: "check" }, el("input", { type: "checkbox", checked: A.fine || undefined, onchange: (e) => { A.fine = e.target.checked; } }),
            el("span", { text: t("match.fine") })),
          padReadout({ fid: A.head, send: (pan, tilt) => { A.pos = [pan, tilt]; send(true); document.querySelector("#v3d-axis-panel .match-pad")?.place?.(); },
            disabled: blocked }))),
        el("button", { class: "primary axis-set", id: "v3d-axis-set", style: `--axis-col: ${AXIS_COLOURS[A.step]}`, onclick: touch }, t("axis.set", { axis: A.step === "down" ? t("axis.down") : A.step.toUpperCase() })));
    }
    if (st.steps.length && Object.keys(done).length >= 2) body.push(el("button", { id: "v3d-axis-solve", class: A.step ? "" : "primary", onclick: solve }, t("axis.solve")));
    const r = st.result;
    if (r) {
      body.push(el("div", { class: "match-result" + (r.good ? " good" : " warn"), "data-axis-good": r.good ? "1" : "0" },
        ...Object.keys(r.error_deg).map((a) => el("div", { class: "row axis-err", "data-axis-row": a, style: `--axis-col: ${AXIS_COLOURS[a]}` },
          el("span", { class: "dot " + (r.square[a] ? "ok" : "warn") }),
          el("span", { class: "grow", text: t("axis.err", { axis: a === "down" ? t("axis.down") : a.toUpperCase(), deg: r.error_deg[a], cm: r.error_cm[a] }) }),
          r.square[a] ? null : el("button", { class: "mini", "data-retouch": a, onclick: () => { A.step = a; render(); } }, t("axis.retouch")))),
        r.pan_invert ? el("div", { class: "muted", text: t("match.pan_invert") }) : null,
        ...r.warnings.map((w) => el("div", { class: "muted", "data-axis-warn": "", text: w }))));
      const pair = el("select", { id: "v3d-axis-pair", "aria-label": t("axis.pair") },
        ...view.data.fixtures.filter((o) => o.id !== A.head && isHead(o.id)).map((o) => el("option", { value: o.id, selected: o.id === mirrorOf(A.head) || undefined }, o.id)));
      body.push(el("div", { class: "row wrap" },
        el("button", { id: "v3d-axis-test", class: A.testing ? "on" : "", "aria-pressed": A.testing ? "true" : "false",
          onclick: () => { A.testing = !A.testing; render(); } }, t("match.test")),
        el("button", { class: "primary", id: "v3d-axis-save", onclick: save }, t("axis.save"))),
      el("div", { class: "row wrap" }, el("span", { class: "muted", text: t("axis.pair") }), pair,
        el("button", { id: "v3d-axis-copy", onclick: () => pair.value && copyPair(pair.value) }, t("axis.copy_pair"))));
    }
    const at = box ? { left: box.style.left, top: box.style.top } : { left: "12px", top: "56px" };
    box?.remove();
    box = el("div", { id: "v3d-axis-panel", class: "v3d-match v3d-axis", role: "dialog", "aria-label": t("axis.title", { head: A.head }) }, ...body.filter(Boolean));
    box.style.left = at.left; box.style.top = at.top;
    document.body.append(box);
  }
}
