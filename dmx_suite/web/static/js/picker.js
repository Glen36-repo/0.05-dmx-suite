// Tick-box picker (v7): a dropdown listing items (lights, groups, inputs) with a tick each, grouped
// (Moving heads / Pixel bars / Pars / Kick …, or a device), with All / None and a tick per group.
// Closed, it shows a summary: "All lights", "4 bars, kick", "None". Used by Autopilot › Between songs
// (ignore inputs), Fixtures › Groups and the drum flash targets.
//
//   picker({ items: [{id, label, group}], groups: [{id, label, count?: (n) => "4 bars"}],
//            value: [ids], onChange: (ids) => …, label: "Flash targets", all: "All lights",
//            extra: {label: "+ New group", onClick} })
// returns the element; el.value is the ticked ids (in item order), el.set(ids) changes them.
import { el } from "./dom.js";
import { t } from "./i18n.js";

// one picker open at a time; an outside tap or Escape closes it
const opened = () => [...document.querySelectorAll("details.picker[open]")];
document.addEventListener("pointerdown", (e) => {
  for (const p of opened()) if (!p.contains(e.target)) p.open = false;
});
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape") return;
  for (const p of opened()) { p.open = false; p.querySelector("summary")?.focus(); }
});

// Bug run 09/12/2026 B2: an open list floats (position: fixed) beside its summary, so a table's scroll box
// (overflow: auto clips both ways) can't cut it off. Down when there's room, else up; kept attached on resize and
// on any scroll while open, closed once the summary scrolls out of sight. The phone bottom sheet and the in-place
// list inside the Does list (.does-target) keep their CSS.
const PHONE = "(max-width: 760px), (pointer: coarse) and (max-width: 1100px)";
const GAP = 4, EDGE = 8, MIN_H = 200;
const floating = new Map(); // body -> listener cleanup

function place(summary, body) {
  const r = summary.getBoundingClientRect();
  const vw = document.documentElement.clientWidth, vh = window.innerHeight;
  const clip = clipOf(summary);
  if (r.bottom <= clip.top || r.top >= clip.bottom || r.right <= clip.left || r.left >= clip.right) return false;
  const at = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); // under the sticky top bar?
  if (at && !summary.contains(at) && !body.contains(at) && !summary.parentElement.contains(at)) return false;
  body.style.maxHeight = "none";
  body.style.maxWidth = `${vw - 2 * EDGE}px`;
  body.style.minWidth = `${Math.min(r.width, vw - 2 * EDGE)}px`;
  const want = body.scrollHeight + 2;
  const below = vh - r.bottom - GAP - EDGE, above = r.top - GAP - EDGE;
  const down = want <= below || below >= above;
  const room = Math.max(MIN_H, down ? below : above);
  const h = Math.min(want, room);
  body.style.maxHeight = `${room}px`;
  body.style.top = `${down ? r.bottom + GAP : Math.max(EDGE, r.top - GAP - h)}px`;
  const w = body.offsetWidth;
  body.style.left = `${Math.max(EDGE, Math.min(r.left, vw - EDGE - w))}px`;
  body.dataset.dir = down ? "down" : "up";
  return true;
}

// the visible box the summary can be seen in: the viewport cut by every scrolling ancestor
function clipOf(node) {
  let top = 0, left = 0, bottom = window.innerHeight, right = document.documentElement.clientWidth;
  for (let p = node.parentElement; p && p !== document.body; p = p.parentElement) {
    const cs = getComputedStyle(p);
    if (!/(auto|scroll|hidden)/.test(cs.overflow + cs.overflowX + cs.overflowY)) continue;
    const b = p.getBoundingClientRect();
    top = Math.max(top, b.top); left = Math.max(left, b.left); bottom = Math.min(bottom, b.bottom); right = Math.min(right, b.right);
  }
  return { top, left, bottom, right };
}

// an ancestor with a transform / filter / containment would make position: fixed relative to it: keep it in place
function fixedWorks(node) {
  for (let p = node.parentElement; p && p !== document.documentElement; p = p.parentElement) {
    const cs = getComputedStyle(p);
    if (cs.transform !== "none" || cs.filter !== "none" || cs.perspective !== "none" || /paint|layout|strict|content/.test(cs.contain)
      || /transform|filter/.test(cs.willChange)) return false;
  }
  return true;
}

function float(root, summary, body) {
  if (floating.has(body) || matchMedia(PHONE).matches || root.closest(".does-target") || !fixedWorks(root)) return;
  body.classList.add("floating");
  const again = (e) => {
    if (e && e.type === "scroll" && body.contains(e.target)) return; // the list's own scroll
    if (!root.open) return unfloat(body);
    if (!place(summary, body)) root.open = false; // scrolled out of sight: close cleanly
  };
  window.addEventListener("resize", again);
  document.addEventListener("scroll", again, true);
  floating.set(body, () => { window.removeEventListener("resize", again); document.removeEventListener("scroll", again, true); });
  if (!place(summary, body)) root.open = false;
}

function unfloat(body) {
  floating.get(body)?.();
  floating.delete(body);
  body.classList.remove("floating");
  for (const k of ["top", "left", "maxHeight", "maxWidth", "minWidth"]) body.style[k] = "";
  delete body.dataset.dir;
}

export function summaryOf(items, groups, ticked, allText) {
  const on = new Set(ticked);
  const n = items.filter((i) => on.has(i.id)).length;
  if (!items.length || !n) return t("picker.none");
  if (n === items.length) return allText || t("picker.all");
  const parts = [];
  for (const g of groups) {
    const mine = items.filter((i) => i.group === g.id);
    const sel = mine.filter((i) => on.has(i.id));
    if (!sel.length) continue;
    if (sel.length === mine.length && mine.length > 1) parts.push(g.count ? g.count(sel.length) : `${sel.length} ${g.label.toLowerCase()}`);
    else parts.push(...sel.map((i) => i.label));
  }
  for (const i of items) if (on.has(i.id) && !groups.some((g) => g.id === i.group)) parts.push(i.label);
  return parts.join(", ");
}

export function picker({ items, groups = [], value = [], onChange = () => {}, label = "", all = "", extra = null }) {
  let ticked = items.filter((i) => value.includes(i.id)).map((i) => i.id);
  const text = el("span", { class: "picker-text" });
  const summary = el("summary", { class: "picker-summary", "aria-label": label || undefined }, text);
  const body = el("div", { class: "picker-body", role: "group", "aria-label": label || undefined });
  const root = el("details", { class: "picker" }, summary, body);
  const boxes = new Map(); // id -> checkbox
  const groupBoxes = new Map(); // group id -> checkbox

  function refresh() {
    const on = new Set(ticked);
    for (const [id, b] of boxes) b.checked = on.has(id);
    for (const [gid, b] of groupBoxes) {
      const mine = items.filter((i) => i.group === gid);
      const n = mine.filter((i) => on.has(i.id)).length;
      b.checked = n === mine.length && n > 0;
      b.indeterminate = n > 0 && n < mine.length;
    }
    text.textContent = summaryOf(items, groups, ticked, all);
    root.title = text.textContent;
  }
  function set(ids, fire = true) {
    const on = new Set(ids);
    ticked = items.filter((i) => on.has(i.id)).map((i) => i.id);
    refresh();
    if (fire) onChange([...ticked]);
  }
  const tick = (id, on) => set(on ? [...ticked, id] : ticked.filter((x) => x !== id));

  const row = (cls, box, words) => el("label", { class: cls }, box, el("span", { text: words }));
  const box = (onchange, data) => el("input", { type: "checkbox", onchange, ...data });

  body.append(el("div", { class: "picker-quick" },
    el("button", { type: "button", class: "mini", "data-pick": "all", onclick: () => set(items.map((i) => i.id)) }, t("picker.select_all")),
    el("button", { type: "button", class: "mini", "data-pick": "none", onclick: () => set([]) }, t("picker.select_none"))));
  const listed = new Set();
  for (const g of groups) {
    const mine = items.filter((i) => i.group === g.id);
    if (!mine.length) continue;
    const gb = box((e) => { const ids = mine.map((i) => i.id); set(e.target.checked ? [...ticked, ...ids] : ticked.filter((x) => !ids.includes(x))); },
      { "data-group": g.id });
    groupBoxes.set(g.id, gb);
    const sec = el("div", { class: "picker-group" }, row("picker-head", gb, g.label));
    for (const i of mine) {
      const b = box((e) => tick(i.id, e.target.checked), { "data-item": i.id });
      boxes.set(i.id, b);
      listed.add(i.id);
      sec.append(row("picker-item", b, i.label));
    }
    body.append(sec);
  }
  const loose = items.filter((i) => !listed.has(i.id));
  if (loose.length) {
    const sec = el("div", { class: "picker-group" });
    for (const i of loose) {
      const b = box((e) => tick(i.id, e.target.checked), { "data-item": i.id });
      boxes.set(i.id, b);
      sec.append(row("picker-item", b, i.label));
    }
    body.append(sec);
  }
  if (!items.length) body.append(el("p", { class: "muted", text: t("picker.empty") }));
  if (extra) body.append(el("button", { type: "button", class: "mini picker-extra", onclick: extra.onClick }, extra.label));

  root.addEventListener("toggle", () => {
    if (root.open) for (const p of opened()) if (p !== root && !p.contains(root)) p.open = false; // v15: not the picker it sits in
    if (root.open) float(root, summary, body); else unfloat(body);
  });
  refresh();
  Object.defineProperty(root, "value", { get: () => [...ticked] });
  root.set = (ids) => set(ids, false);
  return root;
}

// lights of the running rig grouped by kind, for pickers of fixtures (haze never: rule 5); with the
// catalogue's groups as their own section when `groups` is given (a target can name a group, as before)
const KIND_GROUPS = ["head", "bar", "wash", "kick"];
export function lightItems(fixtures, groups = null) {
  const items = (fixtures || []).filter((f) => f.kind !== "haze").map((f) => ({ id: f.id, label: f.id, group: f.kind }));
  const sections = KIND_GROUPS.map((k) => ({ id: k, label: t(`picker.kind_${k}`), count: (n) => t(`picker.count_${k}`, { n }) }));
  if (groups) {
    items.push(...["all", ...Object.keys(groups).sort()].map((g) => ({ id: g, label: g === "all" ? t("picker.all_lights") : g, group: "_groups" })));
    sections.push({ id: "_groups", label: t("picker.groups"), count: (n) => t("picker.count_groups", { n }) });
  }
  return { items, groups: sections };
}
