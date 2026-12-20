// Fixtures page: the patch (where each light sits), fixture types (channel maps, wheel and gobo
// slots, Open Fixture Library import/export) and the rig settings. Saves go through the store
// (checked, backed up, undoable) and apply live.
import { AddressMaps, routingRows, sourceOptions, universesOf } from "../addrmap.js";
import { api, attempt, cmd, get, toast } from "../api.js";
import { $, $$, el, remember, setOptions } from "../dom.js";
import { t } from "../i18n.js";
import { onLeave, onShow } from "../nav.js";
import { LIGHT_CURVES, OUTPUT_CURVES, curveGraph, curveName } from "../curves.js";
import { autoPatch, clashes as clashPatch, footprintOf } from "../patch.js";
import { picker } from "../picker.js";
import { live, onCatalogue, refreshCatalogue } from "../state.js";

const KINDS = ["head", "bar", "wash", "kick", "haze"];
const SUBS = ["", "head", "bar", "wash", "kick"];
const ROLES = ["dimmer", "dimmer_fine", "red", "green", "blue", "white", "amber", "uv", "pan", "pan_fine", "tilt", "tilt_fine",
  "pt_speed", "colour_wheel", "gobo", "strobe", "zoom", "zoom_fine", "focus", "focus_fine", "frost", "prism", "haze", "haze_fan", "fixed",
  "red_fine", "green_fine", "blue_fine", "white_fine", "amber_fine", "uv_fine"]; // v10: 16-bit colour
const EMIT = ["red", "green", "blue", "white", "amber", "uv"];
const INVERTIBLE = ["pan", "tilt", "zoom", "focus", "frost", "pt_speed"];
const DRIVERS = ["node", "usb_dmx_open", "usb_dmx_pro", "artnet", "sacn", "log", "null"];

let doc = null; // fixtures.yaml as data
let saved = "";
let tab = "patch";
let typeKey = null;
let rigName = null;
let rig = null;
let rigSaved = "";
let testFixture = null;

// ---------------------------------------------------------------- helpers

const footprint = (type) => footprintOf(doc.types, type);
const clashes = (rows) => clashPatch(rows, doc.types);

function dirty() {
  const d = JSON.stringify(doc) !== saved;
  $("#fx-state").textContent = d ? t("shows.unsaved") : "";
  return d;
}

function num(value, oninput, attrs = {}) {
  return el("input", { type: "number", value: value ?? "", class: "num", ...attrs, oninput: (e) => oninput(e.target.value === "" ? undefined : +e.target.value) });
}

function select(options, value, onChange) {
  return el("select", { onchange: (e) => onChange(e.target.value) },
    ...options.map((o) => (Array.isArray(o) ? o : [o, o])).map(([v, label]) => el("option", { value: v, selected: v === value }, label)));
}

// ---------------------------------------------------------------- patch

// v7: universes, addresses and groups are edited here, the one place for them (clash checks, the address
// map with live values and the routing table below); Layout only arranges the stage
const range = (f) => (f.address ? `${f.address}-${f.address + footprint(f.type) - 1}` : "");
let extraGroups = []; // made with "+ New group", not on a light yet

// v10: a curve dropdown (a custom curve shows as Custom and stays unless another is picked)
function curveSelect(names, value, onChange, extra = []) {
  const custom = Array.isArray(value);
  const opts = [...extra, ...names.map((n) => [n, curveName(n, t)]), ...(custom ? [["__custom", curveName(value, t)]] : [])];
  return select(opts, custom ? "__custom" : value ?? (extra.length ? "" : "linear"), (v) => { if (v !== "__custom") onChange(v); });
}

function setOr(obj, k, v, dflt) {
  if (v === undefined || v === "" || v === dflt) delete obj[k]; else obj[k] = v;
}

const fineType = (ty) => {
  const ch = (ty.channels || []).map((c) => (typeof c === "string" ? { role: c } : c));
  const em = ch.filter((c) => EMIT.includes(c.role));
  const colour = em.length && em.every((c) => ch.some((f) => f.role === c.role + "_fine" && f.pixel === c.pixel));
  const px = new Set(em.map((c) => c.pixel ?? -1)).size;
  return colour || (ch.some((c) => c.role === "dimmer_fine") && px <= 1);
};

let curveTools = () => []; // Match / Fade test buttons (set by the v10 Match wizard and Fade test page)
export function setCurveTools(fn) { curveTools = fn; }

function allGroups() {
  return [...new Set([...doc.fixtures.flatMap((f) => f.groups || []), ...extraGroups])].sort();
}

function groupPicker(f) {
  const groups = allGroups();
  const p = picker({ items: groups.map((g) => ({ id: g, label: g })), value: f.groups || [], label: t("fixtures.groups_of", { id: f.id }),
    onChange: (ids) => { if (ids.length) f.groups = ids; else delete f.groups; dirty(); checkGroups(); },
    extra: { label: t("fixtures.new_group"), onClick: () => newGroup(f) } });
  p.dataset.groups = f.id;
  return p;
}

function newGroup(f) {
  const name = (prompt(t("groups.name_placeholder")) || "").trim();
  if (!name) return;
  if (!/^[A-Za-z0-9_-]+$/.test(name) || name === "all" || doc.fixtures.some((x) => x.id === name)) return toast(t("fixtures.bad_group", { name }), true);
  if (!allGroups().includes(name)) extraGroups.push(name);
  f.groups = [...new Set([...(f.groups || []), name])];
  renderPatch();
}

// a group left with no lights isn't deleted quietly: say so, with what uses it (saving is then refused if anything does)
let groupsSaved = new Set();
async function checkGroups() {
  const now = new Set(doc.fixtures.flatMap((f) => f.groups || []));
  const gone = [...groupsSaved].filter((g) => !now.has(g));
  const box = $("#fx-groups-empty");
  if (!gone.length) { box.replaceChildren(); return; }
  const lines = await Promise.all(gone.map(async (g) => {
    const used = (await get(`/api/groups/used/${encodeURIComponent(g)}`).catch(() => ({ used: [] }))).used;
    return el("div", { "data-empty-group": g, text: used.length ? t("fixtures.group_empty_used", { name: g, used: used.join(", ") })
      : t("fixtures.group_empty", { name: g }) });
  }));
  box.replaceChildren(...lines);
}

// typing in a universe or address: refresh only what depends on the numbers, so the field keeps focus
function patchChanged() {
  const bad = clashes(doc.fixtures);
  $$("#fx-patch tr").forEach((tr) => {
    const f = doc.fixtures[+tr.dataset.row];
    if (!f) return;
    tr.classList.toggle("error", bad.has(f.id));
    tr.querySelector("[data-range]").textContent = range(f);
  });
  $("#fx-clash").textContent = bad.size ? t("fixtures.clash", { ids: [...bad].join(", ") }) : "";
  $("#fx-patch-save").disabled = bad.size > 0;
  dirty();
  renderAddresses();
}

function renderPatch() {
  const rows = doc.fixtures;
  const bad = clashes(rows);
  const typeNames = Object.entries(doc.types).map(([k, ty]) => [k, ty.name || k]);
  $("#fx-patch").replaceChildren(...rows.map((f, i) => el("tr", { class: bad.has(f.id) ? "error" : "", "data-id": f.id, "data-row": i },
    el("td", {}, el("input", { value: f.id, class: "narrow", oninput: (e) => { f.id = e.target.value.trim(); dirty(); } })),
    el("td", {}, select(typeNames, f.type, (v) => { f.type = v; renderPatch(); })),
    el("td", {}, el("input", { type: "number", class: "num", min: 0, max: 15, value: f.universe ?? 0, "data-uni": f.id,
      "aria-label": t("layout.aria_universe", { id: f.id }), oninput: (e) => { f.universe = +e.target.value || 0; patchChanged(); } })),
    el("td", {}, el("input", { type: "number", class: "num", min: 1, max: 512, value: f.address || "", "data-address": f.id,
      "aria-label": t("layout.aria_address", { id: f.id }), oninput: (e) => { f.address = +e.target.value || 0; patchChanged(); } })),
    el("td", { class: "muted", "data-range": f.id, text: range(f) }),
    el("td", {}, groupPicker(f)),
    el("td", {}, select(SUBS.map((s) => [s, s || t("fixtures.sub_kind")]), f.sub || "", (v) => { if (v) f.sub = v; else delete f.sub; dirty(); })),
    el("td", { class: "tools" },
      el("button", { title: t("fixtures.find_tip"), class: live.state?.setup.find === f.id ? "sel" : "", onclick: () => cmd("find", { fixture: live.state?.setup.find === f.id ? null : f.id }) }, t("fixtures.find")),
      el("button", { class: "danger-text", title: t("fixtures.remove_tip"), onclick: () => removeFixture(f, i) }, "✕")))));
  $("#fx-clash").textContent = bad.size ? t("fixtures.clash", { ids: [...bad].join(", ") }) : "";
  $("#fx-patch-save").disabled = bad.size > 0;
  dirty();
  checkGroups();
  renderAddresses();
}

// ---------------------------------------------------------------- address map (collapsible) and routing

let maps = null;
let routing = null;
let routingTimer = null;
const addrOpen = () => $("#fx-addr").open && $("#page-fixtures").classList.contains("on") && tab === "patch";
const carriers = (u) => (routing?.rows || []).filter((r) => r.universe === u).map((r) => r.interface);

function renderAddresses() {
  if (!doc || !maps || !$("#fx-addr").open) return;
  maps.render(doc, universesOf(doc, live.cat));
  maps.watch(addrOpen());
}

async function loadRouting() {
  try { routing = await get("/api/routing"); } catch { return; }
  $("#fx-routing").replaceChildren(...routingRows(routing));
  $("#fx-routing-problems").replaceChildren(...routing.problems.map((p) => el("li", { text: p })));
  const us = universesOf(doc, live.cat);
  // #71: in place, and not while its list is open (this runs every second)
  setOptions($("#fx-out"), sourceOptions(routing, us, maps.out, carriers).map((o) => [o.value, o.textContent]), maps.out || "");
}

function addrShown() {
  clearInterval(routingTimer);
  if (!addrOpen()) { maps?.stop(); return; }
  renderAddresses();
  loadRouting();
  routingTimer = setInterval(() => (addrOpen() ? loadRouting() : null), 1000);
}

async function removeFixture(f, i) {
  if (!saved.includes(`"id":"${f.id}"`)) { // not saved yet: just drop the row
    doc.fixtures.splice(i, 1);
    return renderPatch();
  }
  if (!confirm(t("fixtures.confirm_remove", { id: f.id }))) return;
  const said = (r) => { // v26 A1: say which MIDI map entries lost it too
    const midi = (r?.notes || []).filter((n) => n.startsWith("midi/"));
    return midi.length ? t("fixtures.removed_midi", { id: f.id, list: midi.join("; ") }) : t("fixtures.removed", { id: f.id });
  };
  if (await attempt(() => api("POST", "/api/store/fixture/remove", { id: f.id }), said)) await load();
}

function addFixtures() {
  const type = $("#fx-add-type").value;
  const n = Math.max(1, Math.min(64, +$("#fx-add-count").value || 1));
  const base = ($("#fx-add-id").value.trim() || type).toLowerCase().replace(/[^a-z0-9_]+/g, "_");
  const ids = new Set(doc.fixtures.map((f) => f.id));
  const fresh = [];
  for (let k = 1; fresh.length < n; k++) {
    const id = n === 1 && !ids.has(base) ? base : `${base}_${k}`;
    if (!ids.has(id)) { ids.add(id); fresh.push({ id, type, universe: 0, address: 0 }); }
  }
  doc.fixtures.push(...fresh);
  autoPatch(doc.fixtures, doc.types, false);
  renderPatch();
}

async function savePatch() {
  if (await attempt(() => api("PUT", "/api/store/patch", { fixtures: doc.fixtures }), t("fixtures.patch_saved"))) {
    saved = JSON.stringify(doc);
    groupsSaved = new Set(doc.fixtures.flatMap((f) => f.groups || []));
    extraGroups = [];
    await refreshCatalogue();
    renderPatch();
  }
}

// ---------------------------------------------------------------- types

function renderTypes() {
  const keys = Object.keys(doc.types);
  if (!typeKey || !doc.types[typeKey]) typeKey = keys[0] || null;
  $("#fx-type-pick").replaceChildren(...keys.map((k) => el("option", { value: k, selected: k === typeKey }, `${doc.types[k].name || k} (${k})`)));
  const ty = doc.types[typeKey];
  const box = $("#fx-type");
  if (!ty) return box.replaceChildren(el("p", { class: "muted", text: t("fixtures.no_types") }));
  ty.channels ||= [];
  const chan = (c) => (typeof c === "string" ? { role: c } : c);
  const set = (i, k, v) => {
    const c = { ...chan(ty.channels[i]) };
    if (v === undefined || v === "" || v === false || (k === "default" && v === 0)) delete c[k];
    else c[k] = v;
    ty.channels[i] = Object.keys(c).length === 1 ? c.role : c;
    renderTypes();
  };
  const field = (label, control) => el("label", { class: "field" }, el("span", { text: label }), control);
  const usedBy = doc.fixtures.filter((f) => f.type === typeKey);
  testFixture = usedBy.some((f) => f.id === testFixture) ? testFixture : usedBy[0]?.id || null;
  // v15: three compact cards above the Channels table (Type / Movement and layout / Intensity curve, moved from Rig)
  const card = (id, title, ...rows) => el("section", { class: "ap-card fx-card", id }, el("h3", { text: title }), ...rows);
  const lookSet = (k, v, dflt) => { ty.look = { ...(ty.look || {}) }; setOr(ty.look, k, v, dflt); if (!Object.keys(ty.look).length) delete ty.look; dirty(); };
  const out = ty.output_curve || "linear", fine = fineType(ty);
  const size3d = el("input", { class: "fx-size3d", value: (ty.size_m || []).join(" × "), placeholder: t("fixtures.size_m_ph"),
    onchange: (e) => {
      const v = e.target.value.split(/[x×,\s]+/).filter(Boolean).map(Number);
      if (!e.target.value.trim()) delete ty.size_m;
      else if (v.length === 3 && v.every((n) => n > 0)) ty.size_m = v;
      else return toast(t("fixtures.size_m_bad"), true);
      dirty();
    } });
  box.replaceChildren(
    el("div", { class: "fx-cards" },
      card("fx-type-card", t("fixtures.card_type"),
        field(t("fixtures.type_name"), el("input", { value: ty.name || "", oninput: (e) => { ty.name = e.target.value; dirty(); } })),
        field(t("fixtures.kind"), select(KINDS, ty.kind, (v) => { ty.kind = v; renderTypes(); })),
        field(t("fixtures.sub"), select(SUBS.map((s) => [s, s || t("fixtures.sub_kind")]), ty.sub || "", (v) => { if (v) ty.sub = v; else delete ty.sub; dirty(); })),
        ...(ty.kind === "haze" ? [field(t("fixtures.haze_channels"), select([["1ch", t("hazetab.mmode_1ch")], ["2ch", t("hazetab.mmode_2ch")]], // G1
          ty.channels.some((c) => chan(c).role === "haze_fan") ? "2ch" : "1ch", (v) => {
            const hz = ty.channels.find((c) => chan(c).role === "haze") || "haze";
            ty.channels = v === "2ch" ? [hz, "haze_fan"] : [hz];
            if (v === "1ch") delete ty.fan_dmx;
            dirty(); renderTypes();
          }))] : []),
        field(t("fixtures.colour_mix"), select([["auto", t("fixtures.mix_auto")], ["off", t("fixtures.mix_off")]], ty.colour_mix || "auto", (v) => { ty.colour_mix = v; renderTypes(); })),
        field(t("fixtures.colour_only"), el("input", { type: "checkbox", checked: !!ty.colour_only, onchange: (e) => { if (e.target.checked) ty.colour_only = true; else delete ty.colour_only; dirty(); } })),
        field(t("fixtures.verified"), el("input", { type: "checkbox", checked: !!ty.verified, onchange: (e) => { ty.verified = e.target.checked; dirty(); } }))),
      card("fx-move-card", t("fixtures.card_move"),
        field(t("fixtures.pan_range"), num(ty.pan_range, (v) => { if (v === undefined) delete ty.pan_range; else ty.pan_range = v; dirty(); }, { step: 1 })),
        field(t("fixtures.tilt_range"), num(ty.tilt_range, (v) => { if (v === undefined) delete ty.tilt_range; else ty.tilt_range = v; dirty(); }, { step: 1 })),
        // v10: how lights of this type are drawn on the layout (each light can override it on the Layout page)
        field(t("fixtures.look_cell"), select([["square", t("layout.cell_square")], ["circle", t("layout.cell_circle")]], ty.look?.cell || "square", (v) => lookSet("cell", v, "square"))),
        field(t("fixtures.look_size"), num(ty.look?.size, (v) => lookSet("size", v, 1), { min: 0.5, max: 3, step: 0.05 })),
        field(t("fixtures.size_m"), size3d), // v13 3D keys
        field(t("fixtures.beam_deg"), num(ty.beam_deg, (v) => { if (v === undefined) delete ty.beam_deg; else ty.beam_deg = v; dirty(); }, { min: 0, max: 180, step: 1 }))),
      // v10 intensity curves; v12 7.1: curves and minimum on save at once (not with Save type); v15: moved here from Rig
      card("fx-curve-card", t("curves.card"),
        field(t("curves.output"), el("div", { class: "row" },
          curveSelect(OUTPUT_CURVES, ty.output_curve, (v) => saveTypeCurve(typeKey, "output_curve", v)), curveGraph(out, ty.light_curve || "linear", null, 32))),
        field(t("curves.light"), curveSelect(LIGHT_CURVES, ty.light_curve, (v) => saveTypeCurve(typeKey, "light_curve", v))),
        field(t("curves.min_on"), el("input", { type: "number", value: ty.min_on ?? "", class: "num", min: 0, max: 50, step: 0.5,
          onchange: (e) => saveTypeCurve(typeKey, "min_on", e.target.value === "" ? 0 : +e.target.value) })),
        field(t("curves.resolution"), el("span", { "data-fine": fine ? "16" : "8", text: fine ? t("curves.bits_16") : t("curves.bits_8") })),
        field(t("curves.fixture_mode"), el("input", { value: ty.fixture_curve_mode || "", placeholder: t("curves.fixture_mode_ph"),
          oninput: (e) => { setOr(ty, "fixture_curve_mode", e.target.value.trim(), ""); dirty(); } })),
        el("div", { class: "row wrap tools" }, ...curveTools(typeKey, ty, load)),
        el("p", { class: "warn-text", "data-warn8": "1", text: !fine && !(typeof out === "string" && out === "linear") ? t("curves.warn_8bit") : "" }))),
    el("h3", { text: t("fixtures.channels", { n: ty.channels.length }) }),
    el("div", { class: "row wrap" }, el("span", { class: "muted", text: t("fixtures.test_on") }),
      select([["", "-"], ...usedBy.map((f) => [f.id, f.id])], testFixture || "", (v) => { testFixture = v || null; renderTypes(); })),
    el("table", { class: "grid-table" },
      el("thead", {}, el("tr", {}, ...["#", t("fixtures.role"), t("fixtures.default"), t("fixtures.pixel"), t("fixtures.invert"), t("fixtures.test"), ""].map((h) => el("th", { text: h })))),
      el("tbody", {}, ...ty.channels.map((raw, i) => {
        const c = chan(raw);
        return el("tr", {},
          el("td", { class: "muted", text: i + 1 }),
          el("td", {}, select(ROLES, c.role, (v) => set(i, "role", v))),
          el("td", {}, num(c.default, (v) => set(i, "default", v), { min: 0, max: 255 })),
          el("td", {}, (EMIT.includes(c.role) || EMIT.includes(c.role.replace(/_fine$/, ""))) ? num(c.pixel === undefined ? undefined : c.pixel + 1, (v) => set(i, "pixel", v === undefined ? undefined : v - 1), { min: 1 }) : ""),
          el("td", {}, INVERTIBLE.includes(c.role) ? el("input", { type: "checkbox", checked: !!c.invert, onchange: (e) => set(i, "invert", e.target.checked) }) : ""),
          el("td", {}, testFixture ? testSlider(i) : ""),
          el("td", { class: "tools" },
            el("button", { disabled: i === 0, onclick: () => { ty.channels.splice(i - 1, 0, ...ty.channels.splice(i, 1)); renderTypes(); } }, "↑"),
            el("button", { class: "danger-text", onclick: () => { ty.channels.splice(i, 1); renderTypes(); } }, "✕")));
      }))),
    el("div", { class: "row wrap" }, el("button", { onclick: () => { ty.channels.push("dimmer"); renderTypes(); } }, t("fixtures.add_channel"))),
    slotTable(ty, "wheel", t("fixtures.wheel"), true),
    slotTable(ty, "gobos", t("fixtures.gobos"), false));
  dirty();
}

function testSlider(i) {
  const f = doc.fixtures.find((x) => x.id === testFixture);
  const inp = el("input", { type: "range", min: 0, max: 255, value: 0, class: "mini", "aria-label": t("fixtures.test") });
  const send = (v) => cmd("chan", { channel: f.address + i, value: v, universe: +f.universe || 0 });
  inp.addEventListener("input", () => send(+inp.value));
  inp.addEventListener("dblclick", () => { inp.value = 0; send(null); });
  return inp;
}

function slotTable(ty, key, title, colours) {
  const slots = ty[key] || {};
  const rows = Object.entries(slots).map(([name, v]) => {
    const value = typeof v === "object" ? v.value : v;
    const colour = typeof v === "object" ? v.colour : undefined;
    const write = (n, val, col) => {
      const next = {};
      for (const [k, x] of Object.entries(ty[key] || {})) {
        if (k !== name) next[k] = x;
        else if (n) next[n] = colours && col ? { value: val, colour: col } : val;
      }
      if (Object.keys(next).length) ty[key] = next; else delete ty[key];
      renderTypes();
    };
    return el("tr", {},
      el("td", {}, el("input", { value: name, class: "narrow", onchange: (e) => write(e.target.value.trim().toLowerCase().replace(/[^a-z0-9_]+/g, "_"), value, colour) })),
      el("td", {}, num(value, (val) => write(name, val ?? 0, colour), { min: 0, max: 255 })),
      colours ? el("td", {}, el("input", { type: "color", value: colour || "#ffffff", onchange: (e) => write(name, value, e.target.value) })) : el("td"),
      el("td", {}, el("button", { class: "danger-text", onclick: () => write(null) }, "✕")));
  });
  return el("div", {},
    el("h3", { text: title }),
    el("table", { class: "grid-table" }, el("tbody", {}, ...rows)),
    el("button", { onclick: () => {
      ty[key] = { ...(ty[key] || {}) };
      let n = 1;
      while (ty[key][`slot${n}`] !== undefined) n++;
      ty[key][`slot${n}`] = colours ? { value: 0, colour: "#ffffff" } : 0;
      renderTypes();
    } }, t("fixtures.add_slot")));
}

// v12 7.1: one curve setting of a type, saved at once; the rest of the type's unsaved edits stay unsaved
async function saveTypeCurve(key, field, v) {
  setOr(doc.types[key], field, v, field === "min_on" ? 0 : "linear"); // at once, so a Save type meanwhile agrees
  const body = field === "min_on" ? { action: "set_min_on", type: key, value: v }
    : { type: key, which: field === "light_curve" ? "light" : "output", curve: v || "linear", scope: "type" };
  const r = await attempt(() => api("POST", "/api/curves", body), t("curves.saved", { type: doc.types[key]?.name || key }));
  if (r) {
    const fresh = (await get("/api/store/fixtures")).types[key] || {};
    const CURVE = ["output_curve", "light_curve", "light_curve_backup", "min_on"];
    const mine = doc.types[key];
    if (mine) {
      for (const f of CURVE) { if (fresh[f] === undefined) delete mine[f]; else mine[f] = fresh[f]; }
      // the saved copy takes the file's curve fields and keeps its other fields, in the edited copy's key order
      // (the unsaved check compares JSON text, and two quick saves can add the fields in a different order)
      const base = JSON.parse(saved);
      const old = base.types[key] || {};
      const keys = [...new Set([...Object.keys(mine), ...Object.keys(old)])];
      base.types[key] = Object.fromEntries(keys.map((f) => [f, CURVE.includes(f) ? fresh[f] : old[f]]).filter(([, v]) => v !== undefined));
      saved = JSON.stringify(base);
    }
    dirty(); // no redraw: the control already shows the value, and a redraw would drop what's being typed
  } else {
    renderTypes(); // refused: show what's saved
  }
}

async function saveType() {
  const key = typeKey;
  if (await attempt(() => api("PUT", `/api/store/fixtures/types/${encodeURIComponent(key)}`, { value: doc.types[key] }), t("fixtures.type_saved", { key }))) {
    const fresh = await get("/api/store/fixtures");
    doc.types[key] = fresh.types[key];
    saved = JSON.stringify({ ...JSON.parse(saved), types: { ...JSON.parse(saved).types, [key]: fresh.types[key] } });
    await refreshCatalogue();
    renderTypes();
  }
}

function newType() {
  const key = (prompt(t("fixtures.type_key_prompt")) || "").trim().toLowerCase().replace(/[^a-z0-9_-]+/g, "_");
  if (!key) return;
  if (doc.types[key]) return toast(t("fixtures.type_exists", { key }), true);
  doc.types[key] = { name: key, kind: "wash", colour_mix: "auto", verified: false, channels: ["dimmer", "red", "green", "blue"] };
  typeKey = key;
  renderTypes();
}

async function deleteType() {
  if (!typeKey || !confirm(t("fixtures.confirm_delete_type", { key: typeKey }))) return;
  if (doc.fixtures.some((f) => f.type === typeKey)) return toast(t("fixtures.type_in_use", { key: typeKey }), true);
  if (!JSON.parse(saved).types[typeKey]) { delete doc.types[typeKey]; typeKey = null; return renderTypes(); }
  if (await attempt(() => api("DELETE", `/api/store/fixtures/types/${encodeURIComponent(typeKey)}`), t("fixtures.type_deleted", { key: typeKey }))) await load();
}

async function importOfl(file) {
  if (!file) return;
  const text = await file.text();
  let r = await attempt(() => api("POST", "/api/ofl/import", { json: text }));
  if (!r) return;
  if (!r.entry) {
    const mode = prompt(t("fixtures.pick_mode", { modes: r.modes.join(", ") }), r.modes[0]);
    if (!mode) return;
    r = await attempt(() => api("POST", "/api/ofl/import", { json: text, mode }));
    if (!r?.entry) return;
  }
  const [key, entry] = Object.entries(r.entry)[0];
  let k = key;
  while (doc.types[k]) k += "_2";
  doc.types[k] = entry;
  typeKey = k;
  renderTypes();
  toast(r.warnings?.length ? t("fixtures.imported_warn", { key: k, n: r.warnings.length }) : t("fixtures.imported", { key: k }));
}

// ---------------------------------------------------------------- rig settings

let rigInfo = {}; // v15: every rig's file, for the tiles

async function loadRig(name) {
  rigName = name || rigName || live.cat.rig_name;
  const names = live.cat.rigs || [rigName];
  if (!names.includes(rigName)) rigName = live.cat.rig_name;
  const all = await Promise.all(names.map((n) => get(`/api/store/rig/${encodeURIComponent(n)}`).catch(() => ({}))));
  rigInfo = Object.fromEntries(names.map((n, i) => [n, all[i]]));
  rig = structuredClone(rigInfo[rigName]);
  renderRig();
  rigSaved = JSON.stringify(rig); // after renderRig fills in its empty blocks (haze, tempo, osc), so it isn't "unsaved"
  rigDirty();
}

const PROFILE_TEXT = { "0.05_band": () => t("fixtures.profile_short_band"), generic: () => t("fixtures.profile_short_generic") };
function rigSummary(r) {
  const ids = doc ? doc.fixtures.map((f) => f.id) : [];
  const n = r.fixtures && !r.fixtures.includes("all") ? r.fixtures.filter((x) => ids.includes(x)).length : ids.length;
  const o = (r.outputs || [])[0];
  const out = o ? [o.driver, o.port || o.host || ""].filter(Boolean).join(" ") : t("fixtures.no_output");
  const prof = typeof r.profile === "string" && PROFILE_TEXT[r.profile] ? PROFILE_TEXT[r.profile]() : t("fixtures.profile_custom");
  return t("fixtures.rig_summary", { n, out, profile: prof });
}

function renderTiles() {
  const running = live.cat.rig_name;
  $("#fx-rig-tiles").replaceChildren(...Object.entries(rigInfo).map(([n, r]) => el("div", {
    class: "rig-tile" + (n === running ? " running" : "") + (n === rigName ? " editing" : ""), "data-rig": n },
    el("div", { class: "row" }, el("b", { text: r.name || n }), ...(n === running ? [el("span", { class: "badge run", text: t("fixtures.running_badge") })] : [])),
    el("span", { class: "muted", text: rigSummary(r) }),
    el("div", { class: "row" },
      ...(n !== running ? [el("button", { class: "mini primary", "data-run": n, onclick: () => runRig(n) }, t("fixtures.use_rig"))] : []),
      ...(n !== rigName ? [el("button", { class: "mini", "data-edit": n, onclick: () => editRig(n) }, t("fixtures.edit_rig"))] : [])))),
  el("button", { class: "rig-tile rig-new", id: "fx-rig-new", onclick: newRig }, t("fixtures.new_rig")));
  $("#fx-rig-editing").textContent = rigInfo[rigName]?.name || rigName;
  $("#fx-rig-del").disabled = rigName === running;
}

async function editRig(n) {
  if (rig && JSON.stringify(rig) !== rigSaved && !confirm(t("fixtures.rig_discard"))) return;
  await loadRig(n);
}

async function runRig(n) {
  const r = await attempt(() => api("POST", "/api/control", { cmd: "rig", name: n }), t("fixtures.rig_running", { name: n }));
  if (r) { await refreshCatalogue(); await loadRig(rigName); }
}

const rigId = (s) => s.trim().toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 40);

async function copyRig(from, name) {
  const id = rigId(name);
  if (!id) return;
  if (rigInfo[id]) return toast(t("fixtures.rig_exists", { name: id }), true);
  const data = from ? structuredClone(rigInfo[from]) : { fixtures: ["all"], profile: "generic", outputs: [{ driver: "log", universe: 0 }] };
  data.name = name.trim();
  if (await attempt(() => api("PUT", `/api/store/rig/${encodeURIComponent(id)}`, { data }), t("fixtures.rig_saved", { name: id }))) {
    await refreshCatalogue();
    await loadRig(id);
  }
}

function newRig() {
  const name = prompt(t("fixtures.new_rig_name"));
  if (!name) return;
  copyRig(confirm(t("fixtures.new_rig_dup", { name: rigInfo[rigName]?.name || rigName })) ? rigName : null, name);
}

async function renameRig() {
  const name = prompt(t("fixtures.rename_rig_to"), rigInfo[rigName]?.name || rigName);
  const id = name && rigId(name);
  if (!id) return;
  if (id !== rigName && !(await attempt(() => api("POST", "/api/store/rig_rename", { old: rigName, new: id })))) return;
  rig.name = name.trim();
  rigName = id;
  await saveRig();
}

async function deleteRig() {
  if (!confirm(t("fixtures.delete_rig_confirm", { name: rigName }))) return;
  if (await attempt(() => api("DELETE", `/api/store/rig/${encodeURIComponent(rigName)}`), t("fixtures.rig_deleted", { name: rigName }))) {
    rigName = live.cat.rig_name;
    await refreshCatalogue();
    await loadRig(rigName);
  }
}

const KIND_GROUPS = [["head", () => t("fixtures.kind_heads")], ["bar", () => t("fixtures.kind_bars")], ["wash", () => t("fixtures.kind_washes")]];
function renderRig() {
  if (!rig) return;
  renderTiles();
  const pct = (obj, k, dflt = 100) => num(obj[k] ?? dflt, (v) => { if (v === undefined) delete obj[k]; else obj[k] = v; rigDirty(); }, { min: 0, max: 100 });
  const secs = (obj, k, dflt) => num(obj[k] ?? dflt, (v) => { if (v === undefined) delete obj[k]; else obj[k] = v; rigDirty(); }, { min: 0, step: 0.1 });
  const field = (label, control) => el("label", { class: "field" }, el("span", { text: label }), control);
  const card = (id, title, ...rows) => el("section", { class: "ap-card fx-card", id }, el("h3", { text: title }), ...rows);
  const fx = doc ? doc.fixtures : [];
  const ids = fx.map((f) => f.id);
  const inRig = new Set(rig.fixtures && !rig.fixtures.includes("all") ? rig.fixtures : ids);
  rig.haze ||= {};
  rig.tempo ||= {};
  rig.osc ||= {};
  rig.sub_masters ||= {};
  const profile = typeof rig.profile === "string" ? rig.profile : "custom";
  const kindOf = (f) => doc.types[f.type]?.kind;
  const setLights = (next) => {
    rig.fixtures = ids.filter((x) => next.has(x));
    if (rig.fixtures.length === ids.length) rig.fixtures = ["all"];
    rigDirty();
    renderRig();
  };
  const chip = (f) => el("button", { type: "button", class: "opt-chip" + (inRig.has(f.id) ? " on" : ""), "data-light": f.id,
    "aria-pressed": String(inRig.has(f.id)), onclick: () => { const n = new Set(inRig); if (n.has(f.id)) n.delete(f.id); else n.add(f.id); setLights(n); } }, f.id);
  const groups = [...KIND_GROUPS.map(([k, label]) => [label(), fx.filter((f) => kindOf(f) === k)]),
    [t("fixtures.kind_other"), fx.filter((f) => !KIND_GROUPS.some(([k]) => k === kindOf(f)))]].filter(([, l]) => l.length);
  // the haze machine: the same setting as Perform › Haze › Machine (one value, two places); its address is in Patch
  const hazers = fx.filter((f) => kindOf(f) === "haze");
  const outs = (live.state?.devices || []).filter((d) => d.kind === "output");
  $("#fx-rig").replaceChildren(
    el("section", { class: "ap-card fx-card", id: "fx-rig-lights" },
      el("div", { class: "row" }, el("h3", { class: "grow", text: t("fixtures.in_rig") }),
        el("span", { class: "muted", text: t("fixtures.in_rig_count", { n: inRig.size, of: ids.length }) }),
        el("button", { class: "mini", "data-all": "1", onclick: () => setLights(new Set(ids)) }, t("picker.all")),
        el("button", { class: "mini", "data-none": "1", onclick: () => setLights(new Set()) }, t("picker.none"))),
      ...groups.map(([label, list]) => el("div", { class: "as-row" }, el("span", { class: "as-label", text: label }),
        el("div", { class: "chips" }, ...list.map(chip))))),
    el("div", { class: "fx-cards" },
      card("fx-rig-general", t("fixtures.card_general"),
        field(t("fixtures.profile"), profile === "custom" ? el("span", { class: "muted", text: t("fixtures.profile_custom") })
          : select([["0.05_band", t("fixtures.profile_band")], ["generic", t("fixtures.profile_generic")]], profile, (v) => { rig.profile = v; rigDirty(); })),
        field(t("fixtures.grand"), pct(rig, "grand_master")),
        field(t("fixtures.fade_s"), secs(rig, "fade_s", 0.3)),
        field(t("fixtures.change_fade_s"), secs(rig, "change_fade_s", 0))),
      card("fx-rig-levels", t("fixtures.card_levels"),
        ...["head", "bar", "wash", "kick"].map((k) => field(t("live.sub_" + k), pct(rig.sub_masters, k))),
        field(t("fixtures.flash_level"), pct(rig, "flash_level"))),
      card("fx-rig-haze", t("fixtures.haze"),
        field(t("fixtures.haze_machine"), select([["", t("fixtures.haze_machine_any")],
          ...hazers.map((f) => [f.id, t("fixtures.haze_machine_at", { id: f.id, u: f.universe ?? 0, ch: f.address ?? "-" })])],
        rig.haze.machine || "", (v) => { if (v) rig.haze.machine = v; else delete rig.haze.machine; rigDirty(); })),
        field(t("fixtures.haze_enabled"), el("input", { type: "checkbox", checked: rig.haze.enabled !== false, onchange: (e) => { rig.haze.enabled = e.target.checked; rigDirty(); } })),
        field(t("fixtures.haze_mode"), select(["off", "manual", "pulse"], rig.haze.default_mode === false ? "off" : rig.haze.default_mode || "off", (v) => { rig.haze.default_mode = v; rigDirty(); })),
        field(t("fixtures.haze_level"), pct(rig.haze, "level", 60)),
        field(t("fixtures.haze_boost"), pct(rig.haze, "boost_level", 100)),
        el("p", { class: "muted", text: t("fixtures.haze_machine_note") })),
      card("fx-rig-outputs", t("fixtures.outputs"),
        el("p", { class: "muted", text: t("fixtures.outputs_help") }),
        el("table", { class: "grid-table" }, el("tbody", {}, ...(rig.outputs || []).map((o, i) => el("tr", {},
          el("td", {}, select(DRIVERS, o.driver, (v) => { o.driver = v; rigDirty(); })),
          el("td", {}, el("input", { value: Object.entries(o).filter(([k]) => k !== "driver").map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v) : v}`).join(" "),
            placeholder: t("fixtures.output_settings"), class: "wide",
            onchange: (e) => {
              const next = { driver: o.driver };
              for (const part of e.target.value.split(/\s+/).filter(Boolean)) {
                const [k, ...rest] = part.split("=");
                const v = rest.join("=");
                try { next[k] = JSON.parse(v); } catch { next[k] = v; }
              }
              rig.outputs[i] = next;
              rigDirty();
            } })),
          el("td", {}, rigName === live.cat.rig_name && outs[i] ? el("span", { class: `dot ${outs[i].state}`, title: `${outs[i].name}: ${outs[i].detail}` }) : ""),
          el("td", {}, el("button", { class: "danger-text", onclick: () => { rig.outputs.splice(i, 1); renderRig(); rigDirty(); } }, "✕")))))),
        el("button", { onclick: () => { (rig.outputs ||= []).push({ driver: "log" }); renderRig(); rigDirty(); } }, t("fixtures.add_output"))),
      card("fx-rig-inputs", t("fixtures.inputs"),
        field(t("fixtures.midi_inputs"), el("input", { value: (rig.midi_inputs || []).join(", "), placeholder: t("fixtures.midi_inputs_placeholder"),
          onchange: (e) => { const v = e.target.value.split(",").map((x) => x.trim()).filter(Boolean); if (v.length) rig.midi_inputs = v; else delete rig.midi_inputs; rigDirty(); } })),
        field(t("fixtures.osc_port"), num(rig.osc.port, (v) => { if (v === undefined) delete rig.osc.port; else rig.osc.port = v; rigDirty(); }, { min: 1, max: 65535 }))),
      card("fx-rig-tempo", t("fixtures.tempo"),
        field(t("fixtures.tempo_source"), select(["drums", "tap", "midi_clock", "off"].map((s) => [s, t("tempo." + s)]), rig.tempo.source === "kick" ? "drums" : rig.tempo.source || "tap", (v) => { rig.tempo.source = v; rigDirty(); })),
        field(t("fixtures.kick_note"), num(rig.tempo.kick_note ?? 36, (v) => { rig.tempo.kick_note = v ?? 36; rigDirty(); }, { min: 0, max: 127 })),
        field(t("fixtures.tempo_timeout"), secs(rig.tempo, "timeout_s", 30)))),
    el("p", { class: "muted", id: "fx-rig-moved", text: t("fixtures.rig_moved") })); // curves → Fixture types; limits → Heads
  rigDirty();
}

function rigDirty() {
  const d = rig && JSON.stringify(rig) !== rigSaved;
  $("#fx-rig-state").textContent = d ? t("shows.unsaved") : "";
}

function clean(obj) {
  for (const k of ["haze", "tempo", "osc", "sub_masters"]) if (obj[k] && !Object.keys(obj[k]).length) delete obj[k];
  return obj;
}

async function saveRig() {
  const r = await attempt(() => api("PUT", `/api/store/rig/${encodeURIComponent(rigName)}`, { data: clean(structuredClone(rig)) }),
    (x) => [t("fixtures.rig_saved", { name: rigName }), ...(x.notes || [])].join(" · "));
  if (r) { await refreshCatalogue(); await loadRig(rigName); }
}

// ---------------------------------------------------------------- page

async function load() {
  doc = await get("/api/store/fixtures");
  doc.types ||= {};
  doc.fixtures ||= [];
  saved = JSON.stringify(doc);
  groupsSaved = new Set(doc.fixtures.flatMap((f) => f.groups || []));
  extraGroups = [];
  $("#fx-add-type").replaceChildren(...Object.entries(doc.types).map(([k, ty]) => el("option", { value: k }, ty.name || k)));
  renderPatch();
  renderTypes();
  await loadRig(rigName);
  document.body.dataset.fixturesReady = "1";
}

function showTab(name) {
  tab = name;
  $$("#fx-tabs [data-tab]").forEach((b) => b.classList.toggle("on", b.dataset.tab === name));
  for (const p of ["patch", "types", "rig"]) $(`#fx-tab-${p}`).classList.toggle("hidden", p !== name);
  addrShown();
}

export function init() {
  $$("#fx-tabs [data-tab]").forEach((b) => (b.onclick = () => showTab(b.dataset.tab)));
  $("#fx-add").onclick = addFixtures;
  $("#fx-auto").onclick = () => { autoPatch(doc.fixtures, doc.types, true); renderPatch(); };
  $("#fx-patch-save").onclick = savePatch;
  $("#fx-type-pick").onchange = (e) => { typeKey = e.target.value; renderTypes(); };
  $("#fx-type-new").onclick = newType;
  $("#fx-type-save").onclick = saveType;
  $("#fx-type-del").onclick = deleteType;
  $("#fx-ofl").onchange = (e) => { importOfl(e.target.files[0]); e.target.value = ""; };
  $("#fx-ofl-export").onclick = () => typeKey && (location.href = `/api/ofl/export/${encodeURIComponent(typeKey)}`);
  $("#fx-rig-save").onclick = saveRig;
  $("#fx-rig-dup").onclick = () => { const n = prompt(t("fixtures.new_rig_name"), `${rigInfo[rigName]?.name || rigName} copy`); if (n) copyRig(rigName, n); };
  $("#fx-rig-rename").onclick = renameRig;
  $("#fx-rig-del").onclick = deleteRig;
  onCatalogue(() => { if (doc && tab === "rig") renderRig(); });
  onShow("fixtures", () => { document.body.dataset.fixturesReady = ""; load(); showTab(tab); });
  // v7: the address map and routing (moved here from Layout), live while open
  maps = new AddressMaps($("#addr-maps"), { cat: () => live.cat });
  maps.out = remember.get("layout.out", "");
  $("#fx-addr").addEventListener("toggle", () => { remember.set("fixtures.addr_open", $("#fx-addr").open); addrShown(); });
  $("#fx-addr").open = remember.get("fixtures.addr_open", false);
  $("#fx-out").onchange = (e) => { maps.out = e.target.value; remember.set("layout.out", maps.out); maps.watch(addrOpen()); };
  $("#fx-print").onclick = () => { renderAddresses(); window.print(); };
  onLeave("fixtures", () => { clearInterval(routingTimer); maps.stop(); });
}
