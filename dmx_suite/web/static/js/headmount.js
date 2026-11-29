// v9: the Heads page pad follows how a head is mounted, and each calibrated head gets a small top / side view.
// A hung head (from its calibration, else the manual Mount setting) has its pad turned upside down, so dragging
// towards the top of the pad moves its tilt the way an upright head's would (the usual "hung heads tilt the
// other way"). Heads with no mount known are left exactly as before.
import { el, svg } from "./dom.js";
import { t } from "./i18n.js";
import { beamEnd } from "./stagegeo.js";
import { live } from "./state.js";

const poseOf = (fid) => live.cat?.stage?.heads?.[fid] || null;
const mountOf = (fid) => poseOf(fid)?.mount || live.cat?.mounts?.[fid] || null;

export const flipped = (fid) => mountOf(fid) === "hung";

// how a head is mounted, shown on its pad: a calibrated head shows the mount its calibration found (it can't be
// changed here: re-calibrate), any other head a Mount menu (Floor, Hung, Side left / right), kept in the rig
export function mountControl(fid, set) {
  const pose = poseOf(fid);
  if (pose) {
    return el("span", { class: "head-mount muted", "data-head-mount": fid, title: t("heads.mount_cal_tip") },
      t("heads.mount_is", { mount: t(`cal.mount_${pose.mount}`) }));
  }
  const cur = live.cat?.mounts?.[fid] || "";
  return el("label", { class: "head-mount" }, el("span", { class: "muted", text: t("heads.mount") }),
    el("select", { "data-head-mount": fid, "aria-label": t("cal.mount_manual", { head: fid }), onchange: (e) => set(fid, e.target.value) },
      ...["", "upright", "hung", "side_l", "side_r"].map((m) => el("option", { value: m, selected: cur === m,
        text: m ? t(`cal.mount_${m}`) : t("cal.mount_unknown") }))));
}

// 0-1 "up the pad" under the pointer, for the head this pad belongs to (flipped for a hung head)
export function up(area, ev) {
  const r = area.getBoundingClientRect();
  const y = (ev.clientY - r.top) / r.height;
  const fid = area.closest("[data-pad]")?.dataset.pad;
  return fid && flipped(fid) ? y : 1 - y;
}

export function applyFlip(area, fid) {
  area.classList.toggle("flip", flipped(fid));
  area.dataset.mount = mountOf(fid) || "";
}

// a small top view (across x back) and side view (back x up) of a calibrated head and its beam to the floor
export function miniView(fid) {
  const pose = poseOf(fid), st = live.cat?.stage;
  if (!pose || !st) return null;
  const W = st.width + 2, D = st.depth + 2, H = Math.max(4, pose.pos[2] + 1);
  const top = svg("svg", { class: "mini-top", x: 0, y: 0, width: 100, height: 80, viewBox: `${-W / 2} ${-D + 1} ${W} ${D}`, "aria-hidden": "true" },
    svg("rect", { class: "mv-stage", x: -st.width / 2, y: -st.depth, width: st.width, height: st.depth }),
    svg("line", { class: "mv-beam", "data-mv": "top" }), svg("circle", { class: "mv-head", cx: pose.pos[0], cy: -pose.pos[1], r: 0.18 }));
  const side = svg("svg", { class: "mini-side", x: 100, y: 0, width: 100, height: 80, viewBox: `-1 ${-H} ${D} ${H + 0.2}`, "aria-hidden": "true" },
    svg("line", { class: "mv-floor", x1: -1, y1: 0, x2: D, y2: 0 }),
    svg("line", { class: "mv-beam", "data-mv": "side" }), svg("circle", { class: "mv-head", cx: pose.pos[1], cy: -pose.pos[2], r: 0.18 }));
  return svg("svg", { class: "mini-view", "data-mini": fid, viewBox: "0 0 200 80", role: "img" },
    top, side);
}

export function updateMini(fid, pan, tilt) {
  const pose = poseOf(fid);
  const m = document.querySelector(`[data-mini="${CSS.escape(fid)}"]`);
  if (!pose || !m || pan === undefined) return;
  const e = beamEnd(pose, pan, tilt, 8);
  const t = m.querySelector('[data-mv="top"]'), s = m.querySelector('[data-mv="side"]');
  t.setAttribute("x1", pose.pos[0]); t.setAttribute("y1", -pose.pos[1]); t.setAttribute("x2", e[0]); t.setAttribute("y2", -e[1]);
  s.setAttribute("x1", pose.pos[1]); s.setAttribute("y1", -pose.pos[2]); s.setAttribute("x2", e[1]); s.setAttribute("y2", -e[2]);
}
