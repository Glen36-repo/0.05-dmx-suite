// 3D view Setup › Moving heads tab (v26 B2, #87 option A): one card per moving head, everything on it saved at once
// (no Save button; backed up; refused under gig lock by the store):
//   header   id, fixture type, badge Not set / Approximate / Matched / Axis set / Calibrated
//   Mounted  Upright / Hung / Side picture buttons (Side then L / R) - the rig `mount:` the wizard, beam match and
//            Axis set use (one setting). On a matched / calibrated head it asks first: the match is cleared (v14).
//   Facing   a dial (audience at the bottom, the arrow = the front of the base), a degrees field, -45 / +45; wraps
//            0-359. On a matched / calibrated head it asks first (the server clears the match: it was for the old
//            facing).
//   X / Y / Height (m), Match beam (2 marks) and Full wizard (v24 Set up head) as optional buttons.
// Under the cards: Mirror mh_a -> mh_b for each pair (_a/_b, _l/_r, _1/_4, _2/_3): mirrored x and facing, same mount,
// y and height. Nothing here needs the wizard.
// v26.1 (artboard A): header row (id, type, badge pill), Mounted, the facing row (60 px dial, "Front of base faces ·
// audience = 0°", −45 / field / +45), X m / Y m / Height m with the labels above, 44 px buttons. Full wizard and Match
// beam open inside the card (placeInCard), replacing its body until Done / Cancel - never over the 3D view. Clear
// and Save as stand (a head set by the wizard) are on the card too.
import { api, toast } from "../api.js";
import { clearCalibration } from "../clearcal.js";
import { el } from "../dom.js";
import { t } from "../i18n.js";
import { badgeOf } from "./match.js";

// v26.1: a wizard / match panel goes inside its head's card; Setup opens on the Moving heads tab when it isn't
export function placeInCard(view, id, panel) {
  const find = () => document.querySelector(`#v3d-heads-tab [data-hc="${id}"] [data-hc-host]`);
  let host = find();
  if (!host) {
    view.setSetup?.(true);
    view.setTab?.("heads");
    host = find();
  }
  if (!host) return false;
  host.replaceChildren(panel);
  return true;
}

const MOUNTS = ["upright", "hung", "side"];
export const wrap360 = (v) => ((Math.round(+v || 0) % 360) + 360) % 360;
const r3 = (v) => Math.round((+v || 0) * 1000) / 1000;

// the card's badge: Not set (no mount yet) / Approximate / Matched / Axis set / Calibrated
export function headBadge(place) {
  if (place?.calibrated) return badgeOf(place);
  return place?.mount_set ? "approximate" : "not_set";
}

export const isMovingHead = (view, f) => {
  const ty = f && view.data?.types?.[f.type];
  return !!ty && ty.style === "head" && !ty.colour_only;
};

const PAIRS = [["_a", "_b"], ["_l", "_r"], ["_1", "_4"], ["_2", "_3"]];
export function headPairs(ids) {
  const out = [];
  for (const id of ids) {
    for (const [a, b] of PAIRS) {
      if (id.endsWith(a) && ids.includes(id.slice(0, -a.length) + b)) out.push([id, id.slice(0, -a.length) + b]);
    }
  }
  return out;
}

// a facing dial: audience at the bottom (blue bar), the arrow is the front of the base (0 = toward the audience,
// + = turned to stage right, which is screen left seen from above with the audience at the bottom)
function dial(face) {
  const ns = "http://www.w3.org/2000/svg";
  const mk = (tag, attrs) => { const n = document.createElementNS(ns, tag); for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v); return n; };
  const svg = mk("svg", { width: "60", height: "60", viewBox: "0 0 60 60", role: "img", class: "hc-dial",
    "aria-label": t("hc.dial_label", { deg: face }) });
  const g = mk("g", { transform: `rotate(${face} 30 30)`, "data-dial-arrow": String(face) });
  g.append(mk("path", { d: "M30 30 L30 50", stroke: "currentColor", "stroke-width": "3", "stroke-linecap": "round", class: "hc-arrow" }),
    mk("path", { d: "M25 45 L30 51 L35 45", fill: "none", stroke: "currentColor", "stroke-width": "3", "stroke-linecap": "round", class: "hc-arrow" }));
  svg.append(mk("circle", { cx: "30", cy: "30", r: "26", class: "hc-dial-face" }),
    mk("path", { d: "M18 57h24", class: "hc-audience", "stroke-width": "3", "stroke-linecap": "round" }), g,
    mk("circle", { cx: "30", cy: "30", r: "3.5", class: "hc-hub" }));
  return svg;
}

export function headCards(view, { locked, after }) {
  const fixtures = (view.data?.fixtures || []).filter((f) => isMovingHead(view, f));
  if (!fixtures.length) return [el("p", { class: "muted", "data-hc-none": "", text: t("hc.none") })];
  const why = locked ? t("match.gig_lock") : "";
  const dis = locked || undefined;
  async function place(id, change, msg = t("v3d.saved")) {
    try {
      await api("POST", "/api/view3d/place", { positions: { [id]: change } });
      toast(msg);
      await after();
    } catch (e) { toast(e.message, true); }
  }
  function mountOf(p) { return p.mount_set || (p.calibrated ? p.mount : null) || null; }
  function setMount(f, m) {
    const p = f.place, cur = mountOf(p);
    if (cur === m) return;
    if (p.calibrated && !confirm(t("match.mount_clears"))) return;
    place(f.id, { mount: m, pose: m === "hung" ? "hung" : "upright" });
  }
  function setFace(f, v) {
    const p = f.place, face = wrap360(v);
    if (face === wrap360(p.face)) return;
    if (p.calibrated && !confirm(t("hc.face_clears"))) return;
    place(f.id, { face });
  }
  function setAt(f, i, v) {
    if (!Number.isFinite(+v)) return;
    const at = [...(f.place.at || [0, 0, 0])];
    at[i] = i === 2 ? Math.max(0, r3(v)) : r3(v);
    place(f.id, { at });
  }
  const num = (value, on, attrs) => el("input", { type: "number", class: "num", step: "0.05", value: r3(value), disabled: dis,
    onchange: (e) => on(+e.target.value), ...attrs });

  const cards = fixtures.map((f) => {
    const p = f.place, mount = mountOf(p), badge = headBadge(p), face = wrap360(p.face);
    const ty = view.data.types[f.type] || {};
    const side = mount === "side_l" || mount === "side_r";
    const mbtn = (m) => {
      const on = m === "side" ? side : mount === m;
      return el("button", { type: "button", class: "mount-btn hc-mount" + (on ? " on" : ""), "data-hc-mount": m,
        "aria-pressed": String(on), disabled: dis, title: why || t("match.mount_" + (m === "side" ? "side_l" : m) + "_tip"),
        onclick: () => setMount(f, m === "side" ? (side ? mount : "side_l") : m) },
      el("span", { class: "mount-pic", "data-pic": m === "side" ? "side_l" : m }), el("span", { text: t("hc.mount_" + m) }));
    };
    const header = el("div", { class: "row hc-head" }, el("strong", { text: f.id }), el("span", { class: "muted grow", text: ty.name || f.type }),
      el("span", { class: "badge pill", "data-badge": badge, "data-hc-badge": badge, text: t(badge === "not_set" ? "hc.badge_not_set" : "match.badge_" + badge) }));
    const busy = view.axis?.head === f.id ? view.axis : view.match?.head === f.id ? view.match : null;
    if (busy) { // the wizard / beam match fills the card until Done / Cancel
      return el("div", { class: "hz-block hc-card hc-busy", "data-hc": f.id }, header,
        el("div", { class: "hc-host", "data-hc-host": f.id }, busy.build()));
    }
    // #101 / #103: a pose shared with another head, or a 3D place that disagrees with the calibration (server text)
    const warns = (view.data.pose_warnings || []).filter((w) => new RegExp(`(^|[ (])${f.id}([ :,)]|$)`).test(w));
    return el("div", { class: "hz-block hc-card", "data-hc": f.id }, header,
      ...warns.map((w) => el("p", { class: "warn hc-warn", "data-hc-warn": f.id, text: w })),
      el("div", { class: "hc-label muted", text: t("hc.mounted") }),
      el("div", { class: "mount-row hc-mounts" }, ...MOUNTS.map(mbtn)),
      side ? el("div", { class: "row hc-side" }, ...["side_l", "side_r"].map((m) => el("button", { type: "button", class: "mini" + (mount === m ? " on" : ""),
        "data-hc-side": m, "aria-pressed": String(mount === m), disabled: dis, onclick: () => setMount(f, m) }, t("match.mount_" + m)))) : null,
      el("div", { class: "hc-facing" }, dial(face),
        el("div", { class: "hc-facing-body" },
          el("div", { class: "muted hc-label", text: t("hc.facing_help") }),
          el("div", { class: "hc-turn" },
            el("button", { type: "button", "data-hc-turn": "-45", disabled: dis, "aria-label": t("hc.turn_left"), onclick: () => setFace(f, face - 45) }, "−45"),
            el("input", { type: "number", class: "num", "data-hc-face": f.id, step: "5", value: face, disabled: dis, "aria-label": t("hc.facing"),
              onchange: (e) => setFace(f, e.target.value) }),
            el("span", { text: "°" }),
            el("button", { type: "button", "data-hc-turn": "+45", disabled: dis, "aria-label": t("hc.turn_right"), onclick: () => setFace(f, face + 45) }, "+45")))),
      el("div", { class: "hc-xyz" },
        ...["x", "y", "z"].map((k, i) => el("label", { class: "v3d-cell" }, el("span", { class: "muted", text: t("hc.f_" + k) }),
          num((p.at || [0, 0, 0])[i], (v) => setAt(f, i, v), { "data-hc-at": k, ...(k === "z" ? { min: "0" } : {}) })))),
      el("div", { class: "hc-actions" },
        el("button", { type: "button", "data-hc-match": f.id, disabled: locked || !mount || undefined,
          title: !mount ? t("match.no_mount") : why, onclick: () => view.match?.start(f.id) }, t("hc.match")),
        el("button", { type: "button", class: "ghost", "data-hc-wizard": f.id, disabled: dis, title: why,
          onclick: () => { view.select?.([f.id], false); view.axis?.open?.(f.id); } }, t("hc.wizard"))),
      p.calibrated || p.source === "axis" ? el("div", { class: "row wrap hc-more" },
        p.source === "axis" ? el("button", { type: "button", class: "mini", "data-stand": "save", "data-hc-stand": f.id, disabled: dis,
          onclick: () => view.axis?.saveStand?.(f.id) }, t("axis.stand_save")) : null,
        p.calibrated ? el("button", { type: "button", class: "mini danger-text", "data-hc-clear": f.id, disabled: dis,
          onclick: () => clearCalibration([f.id], after) }, t("hc.clear")) : null) : null);
  });

  const pairs = headPairs(fixtures.map((f) => f.id));
  const mirrors = pairs.map(([a, b]) => el("button", { type: "button", class: "hc-mirror", "data-hc-mirror": `${a}>${b}`, disabled: dis, title: why,
    onclick: () => mirror(a, b) }, t("hc.mirror", { a, b })));
  async function mirror(a, b) {
    const fa = fixtures.find((f) => f.id === a), fb = fixtures.find((f) => f.id === b);
    const pa = fa.place, pb = fb.place;
    const m = { side_l: "side_r", side_r: "side_l" }[mountOf(pa)] || mountOf(pa); // a side mount mirrors to the other side
    if (pb.calibrated && !confirm(t("hc.mirror_clears", { b }))) return;
    const at = pa.at || [0, 0, 0];
    const change = { at: [r3(-at[0]), r3(at[1]), r3(at[2])], face: wrap360(-(+pa.face || 0)) };
    if (m) Object.assign(change, { mount: m, pose: m === "hung" ? "hung" : "upright" });
    await place(b, change, t("hc.mirrored", { a, b }));
  }
  return [...cards, ...mirrors, el("p", { class: "muted hc-note", text: t("hc.saves") })];
}
