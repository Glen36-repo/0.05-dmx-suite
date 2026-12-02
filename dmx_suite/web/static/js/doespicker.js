// v15 MIDI page: the Does picker - a drop-down of everything an input can drive, with a search box at the top, the
// items grouped (Controls, Haze, Shows, Autopilot, Drums, Other) and more than one tickable. An item with a target
// (lights for a drum flash, a scene, a look, a drum for Tempo ...) shows its picker under it when ticked. Faders
// (grand master, Feel, trim ...) are offered only for a CC / OSC input. Closed, it shows what's ticked, or "nothing".
//
//   doesPicker({ items, value: [{id, params}], cc: bool, onDone: (value) => … })
// returns a <details class="picker does-picker">; onDone runs when it closes with something changed.
import { el } from "./dom.js";
import { t } from "./i18n.js";
import { lightItems, picker } from "./picker.js";
import { sendMidiRows, sendMidiSummary } from "./sendmidi.js";
import { live } from "./state.js";

const GROUPS = ["controls", "haze", "shows", "autopilot", "drums", "other"];
const GROUP_TEXT = { controls: () => t("does.group_controls"), haze: () => t("does.group_haze"), shows: () => t("does.group_shows"),
  autopilot: () => t("does.group_autopilot"), drums: () => t("does.group_drums"), other: () => t("does.group_other") };
let presets = {}; // saved looks, for Play / Hold look (filled by the page)
export function setPresets(p) { presets = p || {}; }

export const doesLabel = (id) => t("does." + id);

// what a target writes, and its choices (null = free text)
const TARGETS = {
  preset: ["preset", () => Object.entries(presets).map(([k, p]) => [k, p.name])],
  scene: ["scene", () => Object.entries(live.cat?.scenes || {}).filter(([k]) => !k.startsWith("preset:"))],
  show: ["show", () => Object.entries(live.cat?.shows || {}).map(([k, s]) => [k, s.name])],
  set: ["set", () => ["low", "mid", "high"].map((m) => [m, t("autopilot.mood_" + m)])],
  mood: ["mood", () => ["low", "mid", "high", "up", "down", "auto"].map((m) => [m, m])],
  layer: ["layer", () => ["move", "colour", "palette", "darkness"].map((m) => [m, m])],
  kind: ["kind", () => ["head", "bar", "wash", "kick"].map((m) => [m, t("live.sub_" + m)])],
  drum: ["drum", () => ["kick", "snare", "hat", "tom", "cymbal"].map((m) => [m, m])],
  palette: ["palette", null], haze_preset: ["preset", null], flash_fx: ["fx", null],
};

export function summary(value) {
  return value.length ? value.map((x) => (x.id === "send_midi" ? sendMidiSummary(x.params) : doesLabel(x.id))).join(", ") : t("does.nothing");
}

export function doesPicker({ items, value = [], cc = false, plus = false, onDone = () => {} }) {
  let cur = value.filter((x) => !x.from_kit || x.id).map((x) => ({ id: x.id, params: { ...(x.params || {}) } }));
  const start = JSON.stringify(cur);
  const sum = el("span", { class: "picker-text", text: plus ? "+" : summary(cur) }); // plus: a "+" button beside the chips (v16 panel)
  const d = el("details", { class: "picker does-picker" }, el("summary", { class: "picker-summary" }, sum));
  const search = el("input", { type: "search", class: "does-search", placeholder: t("does.search"), "aria-label": t("does.search") });
  const list = el("div", { class: "does-list" });
  const has = (id) => cur.find((x) => x.id === id);
  const target = (it, entry) => {
    if (!it.target) return null;
    if (it.target === "midi") return sendMidiRows(entry); // v18 Send MIDI
    if (it.target === "fixtures") {
      const { items: li, groups } = lightItems(live.cat?.fixtures, live.cat?.groups || {});
      return picker({ items: li, groups, value: entry.params.fixtures || [], label: t("midi.flash_targets"), all: t("picker.all_lights"),
        onChange: (ids) => { entry.params.fixtures = ids; } });
    }
    if (it.target === "params") {
      return el("input", { class: "does-params", value: Object.entries(entry.params).map(([k, v]) => `${k}=${v}`).join(" "),
        placeholder: t("midi.params_placeholder"), onchange: (e) => {
          entry.params = Object.fromEntries(e.target.value.split(/\s+/).filter((kv) => kv.includes("=")).map((kv) => {
            const [k, ...v] = kv.split("=");
            const s = v.join("=");
            return [k, /^\d+(\.\d+)?$/.test(s) ? +s : s];
          }));
        } });
    }
    const [key, choices] = TARGETS[it.target] || [it.target, null];
    const opts = choices ? choices() : null;
    if (!opts) {
      return el("input", { class: "does-params", value: entry.params[key] || "", placeholder: key, onchange: (e) => { entry.params[key] = e.target.value.trim(); } });
    }
    if (entry.params[key] === undefined && opts.length) entry.params[key] = opts[0][0];
    return el("select", { onchange: (e) => { entry.params[key] = e.target.value; } },
      ...opts.map(([v, label]) => el("option", { value: v, selected: entry.params[key] === v || undefined }, label)));
  };
  const draw = () => {
    const q = search.value.trim().toLowerCase();
    const shown = items.filter((it) => (cc || !it.continuous) && (!q || doesLabel(it.id).toLowerCase().includes(q)));
    list.replaceChildren(...GROUPS.flatMap((g) => {
      const mine = shown.filter((it) => it.group === g);
      if (!mine.length) return [];
      return [el("div", { class: "does-group", text: GROUP_TEXT[g]() }), ...mine.map((it) => {
        const entry = has(it.id);
        return el("div", { class: "does-item", "data-does": it.id },
          el("label", { class: "check" }, el("input", { type: "checkbox", checked: !!entry, onchange: (e) => {
            if (e.target.checked) cur.push({ id: it.id, params: {} });
            else cur = cur.filter((x) => x.id !== it.id);
            draw();
          } }), el("span", { text: doesLabel(it.id) })),
          ...(entry && it.target ? [el("div", { class: "does-target" }, target(it, entry))] : []));
      })];
    }));
  };
  search.addEventListener("input", draw);
  search.addEventListener("keydown", (e) => { if (e.key === "Escape") { d.open = false; } });
  d.append(el("div", { class: "picker-body does-panel" }, search, list, el("div", { class: "muted", text: t("does.tick_more") })));
  d.addEventListener("toggle", () => {
    if (d.open) { draw(); search.focus(); return; }
    if (!plus) sum.textContent = summary(cur);
    if (JSON.stringify(cur) !== start) onDone(cur);
  });
  return d;
}
