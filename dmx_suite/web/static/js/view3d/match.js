// 3D view beam match (v14 Part C): set a moving head's orientation from two marks, in the 3D window.
// Setup panel (a moving head selected): the Mount picker (Upright / Hung / Side left / Side right - never guessed),
// Facing, the head's badge (Matched / Calibrated / Approximate) and Match beam / Re-match. The match panel: jog the
// real head (pad, arrow keys, Shift = fine), click the spot in the room (snaps to stage points, calibration marks
// and the centreline within 15 cm; or type x / y / z, or a suggested spot), set it as mark 1, then mark 2; Solve
// shows the miss per mark (15 cm or under = good) with the virtual beams; Add a third mark or Redo; Test (click
// anywhere: the head goes there); Save. Refused without a mount, while a show / the Autopilot runs, under gig lock.
import * as THREE from "../vendor/three.module.min.js";
import { api, cmd, toast } from "../api.js";
import { el } from "../dom.js";
import { t } from "../i18n.js";
import { padReadout } from "../padreadout.js";
import { disposeTree } from "./dispose.js";

const MOUNTS = ["upright", "hung", "side_l", "side_r"];
const SNAP_M = 0.15;
const clamp01 = (v) => Math.min(1, Math.max(0, v));

export function badgeOf(place) {
  if (!place?.calibrated) return place?.approximate ? "approximate" : null;
  return { match: "matched", axis: "axis", edited: "approximate", stand: "approximate", approx: "approximate" }[place.source]
    || "calibrated";
}

export function install(view) {
  const M = { st: null, head: null, spot: null, pos: [0.5, 0.5], testing: false, fine: false };
  view.match = M;
  const group = new THREE.Group();
  const clearGroup = () => { disposeTree(group); group.clear(); }; // v23: free the marks' GPU memory

  const fx = (id) => view.data?.fixtures.find((f) => f.id === id);
  const isHead = (id) => { const f = fx(id), ty = f && view.data.types[f.type]; return !!ty && ty.style === "head" && !ty.colour_only; };
  async function call(action, args = {}) {
    const r = await api("POST", "/api/calibration", { action, fixture: M.head, ...args });
    M.st = r.beam_match || null;
    return r;
  }
  const blocked = () => view.live?.info?.gig_lock ? t("match.gig_lock") : null;

  // ---------------------------------------------------------------- Setup panel: mount, facing, badge, match
  M.panel = (id) => {
    if (!isHead(id)) return [];
    const f = fx(id), p = f.place;
    const mount = p.mount_set || null; // the rig's mount: (the person's; null = not confirmed)
    const badge = badgeOf(p);
    const btn = (m) => el("button", { type: "button", class: "mount-btn" + (mount === m ? " on" : ""), "data-mount": m,
      "aria-pressed": mount === m ? "true" : "false", title: t("match.mount_" + m + "_tip"),
      onclick: () => setMount(id, m, p) }, el("span", { class: "mount-pic", "data-pic": m }), el("span", { text: t("match.mount_" + m) }));
    const why = !mount ? t("match.no_mount") : blocked();
    return [el("div", { class: "hz-block", "data-block": "match" },
      el("h3", {}, t("match.mount"), badge ? el("span", { class: "badge", "data-badge": badge, text: t("match.badge_" + badge) }) : null),
      el("div", { class: "mount-row" }, ...MOUNTS.map(btn)),
      el("p", { class: "muted", text: t("match.facing_help") }),
      el("button", { class: "primary", id: "v3d-match", disabled: why || undefined, title: why || "",
        onclick: () => start(id) }, t(p.calibrated ? "match.rematch" : "match.start")),
      why ? el("p", { class: "muted", "data-match-why": "", text: why }) : null)];
  };

  async function setMount(id, m, place) {
    if (place.calibrated && !confirm(t("match.mount_clears"))) return;
    try {
      await api("POST", "/api/calibration", { action: "mount", fixture: id, mount: m });
      await view.loadStatic();
      view.setup && view.select([id], false, false);
    } catch (e) { toast(e.message, true); }
  }

  // ---------------------------------------------------------------- the match panel
  async function start(id) {
    M.head = id; M.spot = null; M.testing = false;
    try { await call("beam_match_start"); } catch (e) { M.head = null; return toast(e.message, true); }
    render();
  }
  async function cancel() {
    try { await call("beam_match_cancel"); } catch { /* closing anyway */ }
    M.head = null; M.st = null; clearGroup();
    document.getElementById("v3d-match-panel")?.remove();
  }
  M.active = () => !!M.head;
  M.start = start; // v22.2: from Set up head's Other methods

  function snap(p) { // to stage points, calibration marks and the centreline (x = 0) within 15 cm
    const cands = [...Object.values(view.data.points || {}), ...Object.values(view.data.marks || {})];
    let best = null, bd = SNAP_M;
    for (const c of cands) {
      const d = Math.hypot(c[0] - p[0], c[1] - p[1], (c[2] || 0) - p[2]);
      if (d < bd) { bd = d; best = [c[0], c[1], c[2] || 0]; }
    }
    if (best) return best;
    return Math.abs(p[0]) < SNAP_M ? [0, p[1], p[2]] : p;
  }
  M.room = (pt) => { // a click in the room while matching
    if (!M.head || !pt) return;
    const p = snap([+pt.x.toFixed(3), +pt.y.toFixed(3), +Math.max(0, pt.z).toFixed(3)]);
    if (M.testing) return call("beam_match_test", { at: p }).catch((e) => toast(e.message, true));
    M.spot = p;
    render();
  };

  function send(force = false) {
    const now = performance.now();
    if (!force && now - (M.sent || 0) < 40) return;
    M.sent = now;
    cmd("position", { fixture: M.head, pan: M.pos[0], tilt: M.pos[1] });
    const o = document.getElementById("v3d-match-pt");
    if (o) o.textContent = `${(M.pos[0] * 100).toFixed(2)} % / ${(M.pos[1] * 100).toFixed(2)} %`;
  }
  const pad = () => jogPad(M, send);

  function suggestions() {
    const out = [["front", [0, 0, 0]]];
    const pts = view.data.points || {};
    const kick = view.data.fixtures.find((f) => f.kind === "kick");
    if (pts.kit) out.push(["kit", pts.kit]); else if (kick) out.push(["kit", [kick.place.at[0], kick.place.at[1], 0]]);
    for (const [n, at] of Object.entries(pts)) if (n !== "kit") out.push([n, at]);
    return out.map(([n, at]) => el("button", { class: "mini", "data-suggest": n, onclick: () => { M.spot = [at[0], at[1], at[2] || 0]; render(); } },
      n === "front" ? t("match.front") : n === "kit" ? t("match.kit") : n));
  }

  function drawCheck() {
    clearGroup();
    if (!view.stageScene.scene.children.includes(group)) view.stageScene.scene.add(group);
    const st = M.st;
    if (!st) return;
    for (const m of Object.values(st.marks)) {
      const s = new THREE.Mesh(new THREE.SphereGeometry(0.05, 12, 8), new THREE.MeshBasicMaterial({ color: 0xffffff }));
      s.position.set(...m.at);
      group.add(s);
    }
    const r = st.result;
    if (!r || !st.pos) return;
    Object.values(st.marks).forEach((m, i) => {
      const good = r.miss_cm[i] <= 15;
      const end = beamTo(r.pose, m.pan, m.tilt, m.at, st.pos);
      const geo = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(...st.pos), new THREE.Vector3(...end)]);
      group.add(new THREE.Line(geo, new THREE.LineBasicMaterial({ color: good ? 0x33d17a : 0xffb020 })));
    });
  }

  function render() {
    let box = document.getElementById("v3d-match-panel");
    if (!M.head) return box?.remove();
    const st = M.st || { marks: {} };
    const n = Object.keys(st.marks).length;
    const r = st.result;
    const next = Math.min(3, n + 1);
    const xyz = (M.spot || [0, 0, 0]).map((v, i) => el("input", { type: "number", step: 0.05, class: "num", value: v, "data-match-xyz": i,
      "aria-label": "xyz"[i], onchange: (e) => {
        M.spot = [...(M.spot || [0, 0, 0])];
        M.spot[i] = +e.target.value;
        const set = document.getElementById("v3d-match-set");
        if (set) set.disabled = false;
      } }));
    const marking = !r || n < 2;
    const body = [
      el("div", { class: "row" }, el("strong", { class: "grow", text: t("beammatch.title", { head: M.head }) }),
        el("button", { class: "mini", id: "v3d-match-cancel", onclick: cancel }, "✕")),
      el("p", { class: "muted", text: marking ? t("match.step_mark", { n: next }) : t("match.step_check") }),
      marking || n < 3 ? el("div", { class: "match-jog" }, pad(),
        el("div", {}, el("label", { class: "check" }, el("input", { type: "checkbox", checked: M.fine || undefined, onchange: (e) => { M.fine = e.target.checked; } }),
          el("span", { text: t("match.fine") })), el("div", { class: "muted", id: "v3d-match-pt" }),
        padReadout({ fid: M.head, send: (pan, tilt) => { M.pos = [pan, tilt]; send(true); document.querySelector("#v3d-match-panel .match-pad")?.place?.(); },
          disabled: blocked }))) : null,
      marking || n < 3 ? el("div", { class: "row wrap" }, ...suggestions()) : null,
      marking || n < 3 ? el("div", { class: "row wrap match-xyz" }, el("span", { class: "muted", text: t("match.spot") }), ...xyz) : null,
      marking || n < 3 ? el("button", { id: "v3d-match-set", disabled: !M.spot || undefined,
        onclick: () => call("beam_match_set", { mark: next, at: M.spot }).then(() => { M.spot = null; render(); drawCheck(); }).catch((e) => toast(e.message, true)) },
      t("match.set_mark", { n: next })) : null,
      n >= 2 ? el("button", { class: "primary", id: "v3d-match-solve", onclick: () => call("beam_match_solve").then(() => { render(); drawCheck(); }).catch((e) => toast(e.message, true)) }, t("match.solve")) : null,
    ];
    if (r) {
      body.push(el("div", { class: "match-result" + (r.good ? " good" : " warn"), "data-match-good": r.good ? "1" : "0" },
        ...r.miss_cm.map((cm, i) => el("div", { text: t("match.miss", { n: i + 1, cm }) })),
        r.pan_invert ? el("div", { class: "muted", text: t("match.pan_invert") }) : null,
        r.tilt_invert ? el("div", { class: "muted", text: t("match.tilt_invert") }) : null,
        r.message ? el("div", { "data-match-msg": "", text: r.message }) : null));
      body.push(el("div", { class: "row wrap" },
        !r.good && n < 3 ? el("span", { class: "muted", text: t("match.add_third") }) : null,
        el("button", { id: "v3d-match-redo", onclick: () => start(M.head) }, t("match.redo")),
        el("button", { id: "v3d-match-test", class: M.testing ? "on" : "", "aria-pressed": M.testing ? "true" : "false",
          onclick: () => { M.testing = !M.testing; render(); } }, t("match.test")),
        el("button", { class: "primary", id: "v3d-match-save", onclick: save }, t("beammatch.save"))));
    }
    const at = box ? { left: box.style.left, top: box.style.top } : { left: "12px", top: "56px" };
    box?.remove();
    box = el("div", { id: "v3d-match-panel", class: "v3d-match", role: "dialog" }, ...body.filter(Boolean));
    box.style.left = at.left; box.style.top = at.top;
    document.body.append(box);
  }

  async function save() {
    try {
      await call("beam_match_save");
      toast(t("beammatch.saved", { head: M.head }));
      M.head = null; M.st = null; clearGroup();
      document.getElementById("v3d-match-panel")?.remove();
      await view.loadStatic();
      view.pz?.nudge(); // v22.1: next, stage points and room zones
    } catch (e) { toast(e.message, true); }
  }
}

// v22: the jog pad, shared by Beam match and Axis set. S: {pos: [pan, tilt], fine}; send(force) sends S.pos.
// v24: onEnter (Set up head's Point step) runs on Enter while the pad has focus; Beam match passes nothing.
export function jogPad(S, send, { onEnter } = {}) {
  const dot = el("span", { class: "cal-dot" });
  const area = el("div", { class: "match-pad", tabindex: 0, role: "slider", "aria-label": t("match.pad") }, dot);
  const place = () => { dot.style.left = `${S.pos[0] * 100}%`; dot.style.top = `${(1 - S.pos[1]) * 100}%`; };
  let start = null;
  const at = (ev) => {
    const r = area.getBoundingClientRect();
    let pan = (ev.clientX - r.left) / r.width, tilt = 1 - (ev.clientY - r.top) / r.height;
    if (S.fine && start) { pan = start.p[0] + (pan - start.x) / 10; tilt = start.p[1] + (tilt - start.y) / 10; }
    return [clamp01(pan), clamp01(tilt)];
  };
  area.addEventListener("pointerdown", (ev) => {
    area.setPointerCapture(ev.pointerId);
    const r = area.getBoundingClientRect();
    start = { x: (ev.clientX - r.left) / r.width, y: 1 - (ev.clientY - r.top) / r.height, p: [...S.pos] };
    if (!S.fine) { S.pos = at(ev); place(); send(); }
  });
  area.addEventListener("pointermove", (ev) => { if (start) { S.pos = at(ev); place(); send(); } });
  area.addEventListener("pointerup", (ev) => { if (start) { S.pos = at(ev); place(); send(true); } start = null; });
  area.addEventListener("keydown", (ev) => { // arrow keys nudge (Shift = finer); Enter = onEnter
    if (ev.key === "Enter") { ev.preventDefault(); onEnter?.(); return; }
    const k = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }[ev.key];
    if (!k) return;
    ev.preventDefault();
    const s = ev.shiftKey ? 4 / 65535 : (S.fine ? 0.0005 : 0.003);
    S.pos = [clamp01(S.pos[0] + k[0] * s), clamp01(S.pos[1] + k[1] * s)];
    place();
    send(true);
  });
  area.place = place;
  place();
  return area;
}

// the solved beam for a mark's pan / tilt, drawn as far as the mark (stagegeo.beam, head frame -> stage frame)
function beamTo(pose, pan, tilt, mark, pos) {
  const phi = (pan - 0.5) * pose.pan_range * Math.PI / 180, th = (tilt - pose.tilt_zero) * pose.tilt_range * Math.PI / 180;
  const d = [Math.sin(th) * Math.cos(phi), Math.sin(th) * Math.sin(phi), Math.cos(th)];
  const r = pose.rot, ang = Math.hypot(...r);
  const q = ang < 1e-12 ? new THREE.Quaternion() : new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(...r.map((v) => v / ang)), ang);
  const v = new THREE.Vector3(...d).applyQuaternion(q);
  const len = Math.hypot(mark[0] - pos[0], mark[1] - pos[1], mark[2] - pos[2]);
  return [pos[0] + v.x * len, pos[1] + v.y * len, pos[2] + v.z * len];
}
