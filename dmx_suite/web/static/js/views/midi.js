// MIDI page (v15: one list): every input by device with a status dot and what it Does (a multi-select of every
// action), the "Heard, not named yet" box (name it, give it a device and Does, Add / Ignore), the Seen list's groups
// folded below, and the live monitor. The Does column replaces v3's MIDI learn row and Mapping table.
import { api, attempt, get, toast } from "../api.js";
import { $, el } from "../dom.js";
import { doesPicker, setPresets } from "../doespicker.js";
import { t } from "../i18n.js";
import { init as initKit } from "./kit.js";
import { onMidi, onState } from "../state.js";
import { onLeave, onShow } from "../nav.js";
import { live } from "../state.js";

let channel = "";
let paused = false;

function addRows(rows) {
  const body = $("#monitor");
  for (const r of rows) {
    if (channel && String(r.channel) !== channel) continue;
    const ms = String(Math.floor((r.time * 1000) % 1000)).padStart(3, "0");
    const time = new Date(r.time * 1000).toLocaleTimeString("en-AU", { hour12: false }) + "." + ms;
    body.prepend(el("tr", {},
      el("td", { text: time, style: r.colour ? `box-shadow: inset 4px 0 0 ${r.colour}` : "" }), // v12: Seen list group colour
      el("td", { text: r.port }), el("td", { text: r.channel }), el("td", { text: r.type }),
      el("td", { text: r.number }), el("td", { text: r.value }),
      el("td", { class: "input-name", text: r.input || "" }),
      el("td", { class: r.result === "unmapped" ? "unmapped" : "hit", text: r.result })));
  }
  while (body.childElementCount > 300) body.lastChild.remove();
}

async function loadMap() {
  const [ins, pres] = await Promise.all([get("/api/inputs"), get("/api/presets").catch(() => ({}))]);
  inputs = ins;
  setPresets(pres);
  renderInputs();
  pollHeard();
}

// ---------------------------------------------------------------- named inputs and devices (v3.1)

let inputs = { devices: [], inputs: [], profiles: [] };
const ROLES = ["kick", "snare", "tom", "cymbal", "count_in", "activity", "darkness"]; // darkness: a CC pedal (v6)
const NAME = /^[a-z0-9][a-z0-9_-]{0,39}$/;

let deviceFilter = "";
const isCC = (i) => i.type === "control_change" || i.type === "osc";
const saveDoes = (id, does) => attempt(() => api("POST", "/api/midi/does", { input: id, does }), t("midi.does_saved")).then(reload);

function renderInputs() {
  const byId = Object.fromEntries(inputs.inputs.map((i) => [i.id, i]));
  $("#inp-filter").replaceChildren(el("option", { value: "" }, t("midi.all_devices")),
    ...inputs.devices.map((d) => el("option", { value: d.id, selected: d.id === deviceFilter || undefined }, d.name)));
  $("#inputs").replaceChildren(...inputs.devices.filter((d) => !deviceFilter || d.id === deviceFilter).map((d) => el("section", {
    class: "ap-card device", "data-device": d.id },
    el("div", { class: "row wrap" }, el("b", { text: d.name }),
      ...(d.channel ? [el("span", { class: "chip", text: t("midi.channel", { n: d.channel }) })] : []),
      ...(d.port ? [el("span", { class: "chip", text: d.port })] : []),
      el("span", { class: "muted", text: t("midi.n_inputs", { n: d.inputs.length }) }),
      el("span", { class: "grow" }),
      el("button", { class: "mini", onclick: () => newInput(d.id) }, t("midi.add_input")),
      el("button", { class: "mini", onclick: () => attempt(() => api("POST", "/api/store/device", { action: "export", device: d.id }), t("midi.device_exported")) }, t("midi.save_profile")),
      el("button", { class: "mini danger-text", title: t("midi.delete_device"), onclick: async () => {
        if (confirm(t("midi.confirm_delete_device", { name: d.name }))) await attempt(() => api("POST", "/api/store/device", { action: "delete", device: d.id }), t("midi.deleted")).then(reload);
      } }, "✕")),
    el("table", { class: "map inputs" },
      el("thead", {}, el("tr", {}, ...["", t("midi.col_name"), t("midi.col_message"), t("midi.col_device"), t("midi.col_does"), "", ""].map((h) => el("th", { text: h })))),
      el("tbody", {}, ...d.inputs.map((iid) => inputRow(byId[iid], d)))))));
  $("#profile-pick").replaceChildren(el("option", { value: "" }, t("midi.load_profile")),
    ...inputs.profiles.map((p) => el("option", { value: p.id }, `${p.name} (${p.inputs})`)));
}

function inputRow(i, d) {
  if (!i) return null;
  const does = i.does || [];
  const flash = does.find((x) => x.id === "flash");
  const menu = el("details", { class: "picker row-more" }, el("summary", { class: "picker-summary", "aria-label": t("midi.more") }, "⋯"),
    el("div", { class: "picker-body" },
      el("button", { onclick: () => editInput(i) }, t("midi.edit")),
      ...(i.type === "note" ? [el("button", { onclick: () => calibrate(i) }, t("midi.calibrate")),
        el("button", { onclick: () => attempt(() => api("POST", "/api/midi/learn_input", { input: i.id, add: true }), (r) => r.message) }, t("midi.add_note"))] : [])));
  return el("tr", { "data-input": i.id },
    el("td", {}, el("span", { class: `dot inline ${does.length ? "ok" : "sim"}`, "data-status": does.length ? "does" : "nothing",
      title: t(does.length ? "midi.legend_does" : "midi.legend_nothing") })),
    el("td", {}, el("b", { text: i.name })),
    el("td", { class: "muted", text: i.describe }),
    el("td", {}, el("span", { class: "chip", text: d.name })),
    el("td", {}, doesPicker({ items: inputs.does_items || [], value: does, cc: isCC(i), onDone: (v) => saveDoes(i.id, v) })),
    el("td", { class: "muted detail", text: flash ? (flash.params?.fixtures || []).join(", ") : "" }),
    el("td", { class: "tools" },
      el("button", { class: "mini", onclick: () => attempt(() => api("POST", "/api/midi/learn_input", { input: i.id }), (r) => r.message) }, t("midi.learn_input")),
      menu,
      el("button", { class: "mini danger-text", title: t("midi.delete_input"), onclick: async () => {
        const used = (await get(`/api/inputs/used/${encodeURIComponent(i.id)}`)).used;
        if (used.length) return toast(t("midi.input_used", { name: i.name, where: used.join(", ") }), true);
        if (confirm(t("midi.confirm_delete_input", { name: i.name }))) await attempt(() => api("POST", "/api/store/input", { action: "delete", name: i.id }), t("midi.deleted")).then(reload);
      } }, "✕")));
}

// ---------------------------------------------------------------- Heard, not named yet (the Seen list's unnamed rows)

let heardTimer = null;
const heardRows = new Map(); // row id -> its <tr> (kept so typing isn't redrawn away)
const ago = (ts) => { const s = Math.max(0, Date.now() / 1000 - ts); return s < 5 ? t("midi.now") : s < 60 ? t("midi.secs_ago", { n: Math.round(s) }) : t("midi.mins_ago", { n: Math.round(s / 60) }); };
const heardWhat = (r) => (r.type === "osc" ? `OSC ${r.address}` : `${t("seen.type_" + r.type)} ${r.number} ${t("midi.ch_short", { n: r.channel })}`);

function heardRow(r, locked) {
  const name = el("input", { class: "narrow", placeholder: t("midi.col_name"), "aria-label": t("midi.col_name"), maxlength: 40 });
  const near = inputs.devices.find((d) => d.channel === r.channel)?.id; // the device on its channel first
  const dev = el("select", { "aria-label": t("midi.col_device") }, ...inputs.devices.map((d) => el("option", { value: d.name, selected: d.id === near || undefined }, d.name)),
    el("option", { value: "__new" }, t("midi.new_device")));
  dev.onchange = () => { if (dev.value !== "__new") return; const n = (prompt(t("midi.new_device_name")) || "").trim(); if (n) dev.prepend(el("option", { value: n, selected: true }, n)); else dev.selectedIndex = 0; };
  let does = [];
  const pick = doesPicker({ items: inputs.does_items || [], value: [], cc: r.type === "control_change" || r.type === "osc", onDone: (v) => { does = v; } });
  const tr = el("tr", { "data-heard": r.id },
    el("td", {}, el("span", { class: "dot inline warn" })), el("td", { text: heardWhat(r) }),
    el("td", { class: "muted heard-n" }), el("td", {}, name), el("td", {}, dev), el("td", {}, pick),
    el("td", { class: "tools" },
      el("button", { class: "mini primary", "data-act": "add", disabled: locked || undefined, onclick: async () => {
        if (!name.value.trim()) return toast(t("midi.name_it"), true);
        if (await attempt(() => api("POST", "/api/midi/seen", { action: "add", id: r.id, name: name.value.trim(), device: dev.value, does }), t("midi.added", { name: name.value.trim() }))) {
          heardRows.get(r.id)?.remove();
          heardRows.delete(r.id);
          loadMap();
        }
      } }, t("midi.add")),
      el("button", { class: "mini", "data-act": "ignore", disabled: locked || undefined, onclick: async () => {
        if (await attempt(() => api("POST", "/api/midi/seen", { action: "ignore", id: r.id }))) { heardRows.get(r.id)?.remove(); heardRows.delete(r.id); }
      } }, t("midi.ignore"))));
  return tr;
}

async function pollHeard() {
  const v = await get("/api/midi/seen?sort=last").catch(() => null);
  if (!v) return;
  const rows = v.rows.filter((r) => !r.named && !r.tag?.name && !r.tag?.input && !r.tag?.ignore && !r.muted);
  $("#heard-locked").classList.toggle("hidden", !v.locked);
  const body = $("#heard-rows");
  for (const [id, tr] of heardRows) if (!rows.some((r) => r.id === id)) { tr.remove(); heardRows.delete(id); }
  for (const r of rows) {
    let tr = heardRows.get(r.id);
    if (!tr) { tr = heardRow(r, v.locked); heardRows.set(r.id, tr); body.append(tr); }
    tr.querySelector(".heard-n").textContent = t("midi.heard_n", { n: r.count, ago: ago(r.last) });
    tr.querySelectorAll("[data-act]").forEach((b) => { b.disabled = !!v.locked; });
  }
  $("#heard-count").textContent = t("midi.heard_count", { n: rows.length });
  $("#heard").classList.toggle("empty", !rows.length);
}

async function reload(r) {
  if (r) await loadMap();
  return r;
}

function newInput(device) {
  const id = prompt(t("midi.new_input_id"));
  if (!id) return;
  if (!NAME.test(id)) return toast(t("midi.bad_id"), true);
  editInput({ id, name: id, device, type: "note", notes: [], roles: [] }, true);
}

function editInput(i, isNew = false) {
  const box = $("#input-edit");
  const name = el("input", { value: i.name || "", placeholder: t("midi.input_name") });
  const type = el("select", {}, ...["note", "program_change", "control_change", "osc"].map((x) => el("option", { value: x, selected: x === i.type || undefined }, t("midi.type_" + x))));
  const nums = el("input", { value: (i.notes || i.numbers || (i.number !== undefined ? [i.number] : [])).join(", "), placeholder: t("midi.numbers") });
  const address = el("input", { value: i.address || "", placeholder: "/osc/address" });
  const channel = el("input", { value: i.channel ?? "", placeholder: t("midi.channel_any"), class: "narrow" });
  const roles = ROLES.map((r) => el("label", { class: "chip" }, el("input", { type: "checkbox", value: r, checked: (i.roles || []).includes(r) || undefined }), t("midi.role_" + r)));
  const shared = el("input", { type: "checkbox", checked: i.shared || undefined });
  const colour = el("input", { type: "color", value: i.colour || "#808080" });
  const save = async () => {
    const v = { name: name.value.trim() || i.id, type: type.value };
    if (type.value === "osc") v.address = address.value.trim();
    else {
      const list = nums.value.split(/[\s,]+/).filter(Boolean).map(Number);
      if (type.value === "note") v.notes = list; else v.number = list[0];
      if (channel.value.trim()) v.channel = channel.value.trim() === "any" ? "any" : +channel.value;
    }
    const rs = roles.map((l) => $("input", l)).filter((x) => x.checked).map((x) => x.value);
    if (rs.length) v.roles = rs;
    if (shared.checked) v.shared = true;
    if (colour.value !== "#808080") v.colour = colour.value;
    if (i.curve) v.curve = i.curve;
    if (i.velocity && (i.velocity[0] !== 0 || i.velocity[1] !== 127)) v.velocity = i.velocity;
    if (i.port && i.port !== (inputs.devices.find((d) => d.id === i.device) || {}).port) v.port = i.port;
    const r = await attempt(() => api("POST", "/api/store/input", { action: "put", device: i.device, name: i.id, value: v }), t("midi.input_saved", { name: v.name }));
    if (r) { box.replaceChildren(); reload(r); }
  };
  box.replaceChildren(el("div", { class: "card" },
    el("b", { text: isNew ? t("midi.new_input") : i.id }),
    el("div", { class: "row wrap" }, name, type, nums, address, channel, colour),
    el("div", { class: "row wrap" }, ...roles, el("label", { class: "chip" }, shared, t("midi.shared"))),
    el("div", { class: "row" }, el("button", { class: "sel", onclick: save }, t("midi.save_input")), el("button", { onclick: () => box.replaceChildren() }, t("wheel.cancel")))));
}

async function calibrate(i) {
  const box = $("#input-edit");
  const step = (level) => el("button", { onclick: async () => {
    if (!(await attempt(() => api("POST", "/api/midi/calibrate", { input: i.id, level, step: "start" })))) return;
    box.replaceChildren(el("div", { class: "card" }, el("b", { text: t("midi.calibrate_play", { name: i.name, level: t("midi.level_" + level) }) }),
      el("div", { class: "row" },
        el("button", { class: "sel", onclick: async () => {
          const r = await attempt(() => api("POST", "/api/midi/calibrate", { input: i.id, level, step: "done" }), (x) => t("midi.calibrated", { v: x.velocity, n: x.hits }));
          if (r) { i.curve = r.curve; calibrate(i); reload(r); }
        } }, t("midi.calibrate_done")),
        el("button", { onclick: () => { api("POST", "/api/midi/calibrate", { input: i.id, level, step: "cancel" }); box.replaceChildren(); } }, t("wheel.cancel")))));
  } }, t("midi.level_" + level) + (i.curve?.[level] ? ` (${i.curve[level]})` : ""));
  box.replaceChildren(el("div", { class: "card" }, el("b", { text: t("midi.calibrate_title", { name: i.name }) }),
    el("p", { class: "muted", text: t("midi.calibrate_help") }),
    el("div", { class: "row" }, step("quiet"), step("normal"), step("loud"), el("button", { onclick: () => box.replaceChildren() }, t("wheel.cancel")))));
}

export function init() {
  initKit(); // v6: Drum Kit section
  const filter = $("#midi-filter");
  filter.replaceChildren(el("option", { value: "" }, t("midi.all_channels")),
    ...[...Array(16)].map((_, i) => el("option", { value: i + 1 }, t("midi.channel", { n: i + 1 }))));
  filter.onchange = (e) => { channel = e.target.value; $("#monitor").replaceChildren(); };
  $("#midi-pause").onclick = async () => {
    if (await attempt(() => api("POST", "/api/midi/pause", {}))) paused = !paused;
    $("#midi-pause").classList.toggle("sel", paused);
    $("#midi-pause").textContent = t(paused ? "midi.resume" : "midi.pause");
  };
  $("#midi-clear").onclick = () => { attempt(() => api("POST", "/api/midi/clear", {})); $("#monitor").replaceChildren(); };
  $("#device-new").onclick = async () => {
    const id = (prompt(t("midi.new_device_id")) || "").trim().toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
    if (!id) return;
    if (!NAME.test(id)) return toast(t("midi.bad_id"), true);
    await attempt(() => api("POST", "/api/store/device", { action: "put", device: id, value: { name: id.replace(/_/g, " "), inputs: {} } }), t("midi.device_added")).then(reload);
  };
  $("#profile-pick").onchange = async (e) => {
    const id = e.target.value;
    if (!id) return;
    const as = prompt(t("midi.profile_as"), id);
    if (as && NAME.test(as)) await attempt(() => api("POST", "/api/store/device", { action: "load", profile: id, as }), t("midi.device_added")).then(reload);
    e.target.value = "";
  };
  $("#inp-filter").onchange = (e) => { deviceFilter = e.target.value; renderInputs(); };
  $("#heard-clear").onclick = () => attempt(() => api("POST", "/api/midi/seen", { action: "clear", what: "unmapped" })).then(pollHeard);
  onMidi(addRows);
  let wasLearning = null;
  onState((s) => {
    $("#learn-state").textContent = s.learning ? t("midi.learning", { action: s.learning }) : "";
    if (wasLearning && wasLearning.startsWith("input ") && !s.learning) setTimeout(loadMap, 300); // the input changed
    wasLearning = s.learning;
  });
  onShow("midi", () => { loadMap(); clearInterval(heardTimer); heardTimer = setInterval(pollHeard, 2000); });
  onLeave("midi", () => clearInterval(heardTimer));
}
