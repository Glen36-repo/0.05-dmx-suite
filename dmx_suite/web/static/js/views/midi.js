// MIDI page (v15: one list): every input by device with a status dot and what it Does (a multi-select of every
// action), the "Heard, not named yet" box (name it, give it a device and Does, Add / Ignore), the Seen list's groups
// folded below, and the live monitor. The Does column replaces v3's MIDI learn row and Mapping table.
import { api, attempt, get, toast } from "../api.js";
import { $, el, remember } from "../dom.js";
import { doesLabel, doesPicker, setPresets, summary } from "../doespicker.js";
import { bankOf, countText, drumKit, grid, light, pedalBoard } from "../miditiles.js";
import { loadPorts } from "../sendmidi.js";
import { t } from "../i18n.js";
import { init as initKit } from "./kit.js";
import { init as initOutputs } from "./midiout.js";
import { onMidi, onState } from "../state.js";
import { onLeave, onShow } from "../nav.js";
import { live } from "../state.js";

let channel = "";
let paused = false;

function addMonitorRows(rows) {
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
  const [ins, pres] = await Promise.all([get("/api/inputs"), get("/api/presets").catch(() => ({})), loadPorts()]);
  inputs = ins;
  setPresets(pres);
  renderInputs();
  pollHeard();
}

// ---------------------------------------------------------------- v16: device cards of tiles, one side panel

let inputs = { devices: [], inputs: [], profiles: [] };
const ROLES = ["kick", "snare", "tom", "cymbal", "count_in", "activity", "darkness"]; // darkness: a CC pedal (v6)
const NAME = /^[a-z0-9][a-z0-9_-]{0,39}$/;
let selected = null; // the input in the side panel
const heardAt = {}; // input id -> when the page last saw it (the panel's counts stay current between fetches)
const bankShown = {}; // device id -> the pedal-board bank on screen
const sortOf = (d) => remember.get(`midi.sort.${d.id}`, "auto"); // auto = the layout's own order; number; name
const byName = (a, b) => a.name.localeCompare(b.name, "en-AU", { numeric: true });
let listening = null; // {device, added} from the live state
const locked = () => !!live.state?.gig_lock;
const isCC = (i) => i.type === "control_change" || i.type === "osc";
const saveDoes = (id, does) => attempt(() => api("POST", "/api/midi/does", { input: id, does }), t("midi.does_saved")).then(reload);
const msgText = (i) => (i.type === "program_change" ? `PC ${i.number}` : i.type === "control_change" ? `CC ${i.number}`
  : i.type === "osc" ? `OSC ${i.address}` : `${t("midi.note_short")} ${(i.notes || [])[0] ?? ""}`);
const doesText = (i) => ((i.does || []).length ? summary(i.does) : "—");
const byId = () => Object.fromEntries(inputs.inputs.map((i) => [i.id, i]));

function tile(i) {
  const cc = isCC(i);
  const tl = el("button", { type: "button", class: `tile${cc ? " cc" : ""}${(i.does || []).length ? " does" : ""}${selected === i.id ? " selected" : ""}`,
    "data-input": i.id, "data-n": String(i.count_tonight || 0), onclick: () => select(i.id) },
  el("span", { class: "tile-msg", text: msgText(i) }), el("span", { class: "tile-n", text: countText(i.count_tonight || 0, cc) }),
  el("b", { class: "tile-name", text: i.name }), el("span", { class: "tile-does", text: doesText(i) }),
  ...(cc ? [el("span", { class: "tile-bar" }, el("i"))] : []));
  return tl;
}

function card(d) {
  const all = byId();
  const list = d.inputs.map((id) => all[id]).filter(Boolean);
  const lst = listening?.device === d.id;
  const head = el("div", { class: "row card-head" }, el("b", { text: d.name }),
    ...(d.channel ? [el("span", { class: "chip", text: t("midi.channel", { n: d.channel }) })] : []),
    ...(lst ? [el("span", { class: "badge listening", text: t("midi.listening_tag") }), el("span", { class: "muted", text: t("midi.listening_hint") })]
      : [el("span", { class: "muted", text: t("midi.n_inputs", { n: list.length }) })]),
    ...loopsOn(d).map((lp) => el("span", { class: "badge warn", "data-loop-badge": lp.to, title: loopText(lp), text: t("midi.loop_tag") })),
    el("span", { class: "grow" }));
  const sort = sortOf(d);
  head.append(el("select", { class: "mini card-sort", "data-sort": d.id, "aria-label": t("midi.sort"), title: t("midi.sort"),
    onchange: (e) => { remember.set(`midi.sort.${d.id}`, e.target.value); renderInputs(); } },
  ...["auto", "number", "name"].map((x) => el("option", { value: x, selected: x === sort || undefined }, t("midi.sort_" + x)))));
  const order = (l) => (sort === "name" ? [...l].sort(byName) : sort === "number" ? grid(l) : l);
  let body;
  if (d.layout === "pedal_board") {
    const pb = pedalBoard(list);
    pb.pcs = order(pb.pcs);
    const bank = pb.banks.includes(bankShown[d.id]) ? bankShown[d.id] : pb.banks[0];
    bankShown[d.id] = bank;
    if (pb.banks.length > 1) {
      head.append(el("span", { class: "seg-row bank-seg" }, ...pb.banks.map((b) => el("button", { type: "button", class: b === bank ? "on" : "",
        "data-bank": b, onclick: () => { bankShown[d.id] = b; renderInputs(); } }, t("midi.bank", { n: b })))));
    }
    body = el("div", { class: "pedal-board" }, el("div", { class: "pedals" }, ...pb.pcs.filter((i) => bankOf(i) === bank).map(tile)),
      el("div", { class: "expr" }, ...pb.ccs.map(tile)));
  } else if (d.layout === "drum_kit" && sort === "auto") {
    const kit = drumKit(list);
    body = el("div", { class: "kit" }, el("div", { class: "tiles" }, ...kit.top.map(tile)), el("div", { class: "tiles" }, ...kit.bottom.map(tile)));
  } else {
    body = el("div", { class: "tiles" }, ...(sort === "name" ? [...list].sort(byName) : grid(list)).map(tile));
  }
  if (lst) body.append(el("div", { class: "tile ghost", text: t("midi.hit_a_pad") }));
  if (!d.kit) body.append(el("div", { class: "tile ghost drop-ghost", text: t("midi.drop_here") })); // shows while a heard row is dragged
  if (!d.kit) {
    head.append(lst
      ? el("button", { class: "mini primary", "data-listen-done": d.id, onclick: () => api("POST", "/api/midi/listen", { stop: true }).catch(() => {}) }, t("midi.done"))
      : el("button", { class: "mini", "data-listen": d.id, disabled: locked() || undefined,
        onclick: () => attempt(() => api("POST", "/api/midi/listen", { device: d.id })) }, t("midi.listen")));
  }
  head.append(deviceMenu(d));
  const c = el("section", { class: `ap-card device${lst ? " listening" : ""}`, "data-device": d.id }, head, body);
  if (!d.kit) { // a heard row dropped here becomes a tile on this device
    c.addEventListener("dragover", (e) => { if (dragging && !locked()) { e.preventDefault(); c.classList.add("drop"); } });
    c.addEventListener("dragleave", () => c.classList.remove("drop"));
    c.addEventListener("drop", (e) => { e.preventDefault(); c.classList.remove("drop"); if (dragging) addRows([dragging], d.name); });
  }
  return c;
}

function deviceMenu(d) {
  const item = (txt, fn, attrs = {}) => el("button", { onclick: () => { m.open = false; fn(); }, ...attrs }, txt);
  const m = el("details", { class: "picker row-more" }, el("summary", { class: "picker-summary", "aria-label": t("midi.more") }, "⋯"),
    el("div", { class: "picker-body" },
      ...(d.kit ? [el("p", { class: "muted", text: t("midi.kit_on_drum_page") })] : [
        item(t("midi.rename_device"), () => putDevice(d, (v) => { const n = prompt(t("midi.rename_device"), d.name); if (n) v.name = n.trim(); else return false; })),
        el("label", { class: "field" }, el("span", { text: t("midi.layout") }), el("select", { "data-layout": d.id,
          onchange: (e) => putDevice(d, (v) => { v.layout = e.target.value; }) },
        ...["grid", "pedal_board", "drum_kit"].map((x) => el("option", { value: x, selected: x === d.layout || undefined }, LAYOUT_TEXT[x]())))),
        item(t("midi.save_profile"), () => attempt(() => api("POST", "/api/store/device", { action: "export", device: d.id }), t("midi.device_exported"))),
        item(t("midi.add_input_hand"), () => newInput(d.id)),
        item(t("midi.delete_device"), async () => {
          if (confirm(t("midi.confirm_delete_device", { name: d.name }))) await attempt(() => api("POST", "/api/store/device", { action: "delete", device: d.id }), t("midi.deleted")).then(reload);
        }, { class: "danger-text" })])));
  return m;
}
const LAYOUT_TEXT = { grid: () => t("midi.layout_grid"), pedal_board: () => t("midi.layout_pedal"), drum_kit: () => t("midi.layout_kit") };

async function putDevice(d, change) { // only the device's own settings; its inputs stay as they are
  const v = {};
  if (change(v) === false) return;
  await attempt(() => api("POST", "/api/store/device", { action: "update", device: d.id, value: v }), t("midi.does_saved")).then(reload);
}

// #72: MIDI node ports in a thru loop ("0.05 MIDI FCB1010" -> "FCB1010")
const nodeOf = (port) => String(port || "").replace(/^0\.05 MIDI /i, "");
const loopText = (lp) => t("midi.loop", { from: nodeOf(lp.from), to: nodeOf(lp.to), n: lp.count });
const loopsOn = (d) => (inputs.loops || []).filter((lp) => d.port && lp.to.toLowerCase().includes(d.port.toLowerCase()));

function renderInputs() {
  // redraw-ok: from a timer only on a gig lock or Listen change, which must redraw the read-only panel (#71)
  const loops = (inputs.loops || []).map((lp) => el("div", { class: "midi-loop", "data-loop": lp.to, text: loopText(lp) }));
  $("#inputs").replaceChildren(...loops, ...inputs.devices.map(card), ...rawCard());
  $("#profile-pick").replaceChildren(el("option", { value: "" }, t("midi.load_profile")),
    ...inputs.profiles.map((p) => el("option", { value: p.id }, `${p.name} (${p.inputs})`)));
  panel();
}

// v26 A1 (#85): raw (unnamed) MIDI map entries, each its own row: Convert to an input, Edit (a flash's lights), Delete
const rawMsg = (k) => (k.type === "osc" ? `OSC ${k.address}` : `${t("seen.type_" + k.type)} ${k.number} ${t("midi.ch_short", { n: k.channel })}`);
const rawDo = (action, r, extra = {}) => attempt(() => api("POST", "/api/midi/raw", { action, key: r.key, ...extra }), (x) => x.done).then(reload);

function rawCard() {
  const rows = inputs.raw || [];
  if (!rows.length) return [];
  const off = locked() || undefined;
  return [el("section", { class: "ap-card device raw-maps", "data-raw-maps": "" },
    el("div", { class: "row card-head" }, el("b", { text: t("midi.raw_title") }),
      el("span", { class: "muted", text: t("midi.raw_help") }), el("span", { class: "grow" })),
    el("table", { class: "raw-rows" }, el("tbody", {}, ...rows.map((r) => el("tr", { "data-raw": rawMsg(r.key) },
      el("td", {}, el("b", { text: t("midi.raw_row", { msg: rawMsg(r.key), does: r.label }) }),
        ...(r.also.length ? [el("span", { class: "badge warn raw-dup", text: t(r.action === "flash" ? "midi.raw_also_flash" : "midi.raw_also", { names: r.also.join(", ") }) })] : [])),
      el("td", { class: "row wrap" },
        el("button", { class: "mini primary", "data-raw-convert": "", disabled: off, title: t("midi.raw_convert_tip"),
          onclick: () => rawDo("convert", r) }, t("midi.raw_convert")),
        ...(r.action === "flash" ? [el("button", { class: "mini", "data-raw-edit": "", disabled: off, onclick: () => {
          const v = prompt(t("midi.raw_edit_prompt"), r.fixtures.join(", "));
          if (v !== null) rawDo("fixtures", r, { fixtures: v });
        } }, t("midi.raw_edit"))] : []),
        el("button", { class: "mini danger-text", "data-raw-delete": "", disabled: off, onclick: () => {
          if (confirm(t("midi.raw_confirm_delete", { msg: rawMsg(r.key) }))) rawDo("delete", r);
        } }, t("midi.raw_delete"))))))))];
}

// a pedal-board pedal in a bank not on screen: show its bank (true if the cards were redrawn)
function showBank(i) {
  const d = i && i.type === "program_change" && inputs.devices.find((x) => x.id === i.device);
  if (d?.layout !== "pedal_board" || bankShown[d.id] === bankOf(i)) return false;
  bankShown[d.id] = bankOf(i);
  renderInputs();
  return true;
}

function select(id) {
  selected = id;
  if (showBank(byId()[id])) return;
  for (const x of document.querySelectorAll("#inputs .tile.selected")) x.classList.remove("selected");
  document.querySelector(`#inputs .tile[data-input="${CSS.escape(id || "")}"]`)?.classList.add("selected");
  panel();
}

// the input's file entry, rebuilt from the row (as the v15 editor saved it), with changes on top
function inputValue(i, over = {}) {
  const v = { name: i.name, type: i.type };
  if (i.type === "osc") v.address = i.address;
  else if (i.type === "note") v.notes = i.notes; else v.number = i.number;
  const dev = inputs.devices.find((d) => d.id === i.device) || {};
  if (i.type !== "osc" && i.channel != null && i.channel !== dev.channel) v.channel = i.channel;
  for (const k of ["roles", "curve", "colour"]) if (i[k] && (!Array.isArray(i[k]) || i[k].length)) v[k] = i[k];
  if (i.shared) v.shared = true;
  if (i.velocity && (i.velocity[0] !== 0 || i.velocity[1] !== 127)) v.velocity = i.velocity;
  if (i.port && i.port !== dev.port) v.port = i.port;
  return { ...v, ...over };
}
const putInput = (i, device, over) => attempt(() => api("POST", "/api/store/input", { action: "put", device, name: i.id, value: inputValue(i, over) }),
  t("midi.input_saved", { name: over.name || i.name })).then(reload);

function panel() {
  // redraw-ok: from a timer only through renderInputs (gig lock / Listen change) (#71)
  const box = $("#inp-panel");
  const i = byId()[selected];
  if (!i) {
    selected = null;
    return box.replaceChildren(el("div", { class: "legend-col" },
      el("span", { class: "legend" }, el("span", { class: "dot ok" }), el("span", { text: t("midi.legend_does") })),
      el("span", { class: "legend" }, el("span", { class: "dot sim" }), el("span", { text: t("midi.legend_nothing") })),
      el("span", { class: "legend" }, el("span", { class: "dot warn" }), el("span", { text: t("midi.legend_heard") }))),
    el("p", { class: "muted", text: t("midi.panel_hint") }));
  }
  const ro = locked();
  const dev = inputs.devices.find((d) => d.id === i.device) || {};
  const ago = (s) => (s == null ? t("midi.never") : s < 5 ? t("midi.now") : s < 60 ? t("midi.secs_ago", { n: Math.round(s) }) : t("midi.mins_ago", { n: Math.round(s / 60) }));
  const n = +(document.querySelector(`#inputs .tile[data-input="${CSS.escape(i.id)}"]`)?.dataset.n ?? (i.count_tonight || 0));
  const first = i.first_seen ? new Date(i.first_seen * 1000).toLocaleDateString("en-AU") : t("midi.never");
  const devSel = el("select", { id: "inp-device", disabled: ro || dev.kit || undefined, onchange: (e) => putInput(i, e.target.value, {}) },
    ...inputs.devices.filter((d) => !d.kit || d.id === i.device).map((d) => el("option", { value: d.id, selected: d.id === i.device || undefined }, d.name)));
  const chips = (i.does || []).map((x) => el("span", { class: "chip does-chip", "data-does": x.id },
    el("span", { text: x.id === "send_midi" ? summary([x]) // v18: Send MIDI ×3 → HX
      : x.params?.fixtures?.length ? `${doesLabel(x.id).replace(/\s*→.*$/, "")} → ${x.params.fixtures.join(", ")}` : doesLabel(x.id) }),
    ...(ro ? [] : [el("button", { class: "mini", "aria-label": t("midi.remove"), onclick: () => saveDoes(i.id, i.does.filter((y) => y !== x)) }, "✕")])));
  box.replaceChildren(
    el("div", { class: "row" }, el("b", { class: "grow", text: i.name }), el("span", { class: "chip", text: i.describe }),
      el("button", { class: "mini", id: "inp-close", "aria-label": t("midi.close"), onclick: () => select(null) }, "✕")),
    el("label", { class: "field" }, el("span", { text: t("midi.col_name") }), el("input", { id: "inp-name", value: i.name, disabled: ro || undefined,
      onchange: (e) => e.target.value.trim() && putInput(i, i.device, { name: e.target.value.trim() }) })),
    el("label", { class: "field" }, el("span", { text: t("midi.col_device") }), devSel),
    el("div", { class: "field" }, el("span", { text: t("midi.col_does") }), el("div", { class: "does-chips" }, ...chips,
      ...(ro ? [] : [doesPicker({ items: inputs.does_items || [], value: i.does || [], cc: isCC(i), plus: true, onDone: (v) => saveDoes(i.id, v) })]),
      ...((i.does || []).length ? [] : [el("span", { class: "muted", text: t("midi.nothing_yet") })]))),
    el("div", { class: "field" }, el("span", { text: t("midi.tonight") }), el("span", { id: "inp-tonight",
      text: `${n} · ${t("midi.last")} ${
        ago(heardAt[i.id] ? (Date.now() - heardAt[i.id]) / 1000 : i.last_heard_s)}` })),
    el("div", { class: "field" }, el("span", { text: t("midi.all_time") }), el("span", { id: "inp-total", text: `${(i.count_total || 0) + Math.max(0, n - (i.count_tonight || 0))} · ${t("midi.first_seen")} ${first}` })),
    ...(ro ? [] : [el("div", { class: "row wrap" },
      el("button", { class: "mini", id: "inp-learn", onclick: () => attempt(() => api("POST", "/api/midi/learn_input", { input: i.id }), (r) => r.message) }, t("midi.learn_press")),
      ...(i.type === "note" || i.type === "program_change" ? [el("button", { class: "mini", id: "inp-test", onclick: () => attempt(() => api("POST", "/api/midi/test_input", { input: i.id }), (r) => r.result) }, t("midi.test"))] : []),
      ...(i.type === "note" ? [el("button", { class: "mini", onclick: () => calibrate(i) }, t("midi.calibrate")),
        el("button", { class: "mini", onclick: () => attempt(() => api("POST", "/api/midi/learn_input", { input: i.id, add: true }), (r) => r.message) }, t("midi.add_note"))] : []),
      el("button", { class: "mini", id: "inp-move", disabled: dev.kit || undefined, onclick: () => devSel.focus() }, t("midi.move_to")),
      el("button", { class: "mini danger-text", id: "inp-remove", onclick: async () => {
        const used = (await get(`/api/inputs/used/${encodeURIComponent(i.id)}`)).used;
        if (used.length) return toast(t("midi.input_used", { name: i.name, where: used.join(", ") }), true);
        if (confirm(t("midi.confirm_delete_input", { name: i.name }))) { selected = null; await attempt(() => api("POST", "/api/store/input", { action: "delete", name: i.id }), t("midi.deleted")).then(reload); }
      } }, t("midi.remove")))]));
}

// the live feed's MIDI lines: light the input's tile (switching the pedal board to its bank) or the heard row
function lightUp(rows) {
  if (!$("#page-midi.on")) return; // no work while the page isn't showing
  const all = byId();
  for (const e of rows) {
    if (e.direction === "out") continue;
    for (const id of (e.ids || "").split(",").filter(Boolean)) {
      let tl = document.querySelector(`#inputs .tile[data-input="${CSS.escape(id)}"]`);
      const i = all[id];
      if (!tl && i) { // review 1: a pedal in a bank not shown: show that bank, select nothing
        const was = selected;
        selected = null;
        if (showBank(i)) tl = document.querySelector(`#inputs .tile[data-input="${CSS.escape(id)}"]`);
        else selected = was;
      }
      light(tl, e);
      heardAt[id] = Date.now();
      if (id === selected && tl && $("#inp-tonight")) $("#inp-tonight").textContent = `${tl.dataset.n} · ${t("midi.last")} ${t("midi.now")}`;
    }
    if (!e.ids) {
      const typ = e.type === "note_on" || e.type === "note_off" ? "note" : e.type;
      light(heardRows.get(`${e.port}|${typ}|${e.channel}|${e.number}`), e);
    }
  }
}

// ---------------------------------------------------------------- Heard, not named yet (at the bottom)

let heardTimer = null;
let dragging = null; // the heard row being dragged ({id, name})
const heardRows = new Map(); // row id -> its <tr> (kept so typing isn't redrawn away)
const ticked = new Set();
const ago = (ts) => { const s = Math.max(0, Date.now() / 1000 - ts); return s < 5 ? t("midi.now") : s < 60 ? t("midi.secs_ago", { n: Math.round(s) }) : t("midi.mins_ago", { n: Math.round(s / 60) }); };
const heardWhat = (r) => (r.type === "osc" ? `OSC ${r.address}` : `${t("seen.type_" + r.type)} ${r.number} ${t("midi.ch_short", { n: r.channel })}`);

const adding = new Set(); // v24 (#73): heard row ids on their way in (taken out of Heard at once, put back if refused)

async function addRows(rows, device) {
  if (!device) return toast(t("midi.pick_device"), true);
  rows = rows.filter((x) => !adding.has(x.id)); // a second press while the first is on its way does nothing
  if (!rows.length) return;
  const gone = rows.map((x) => { const tr = heardRows.get(x.id); return { x, tr, next: tr?.nextSibling || null, parent: tr?.parentNode || null }; });
  for (const { x, tr } of gone) {
    adding.add(x.id);
    tr?.querySelectorAll("button").forEach((b) => { b.disabled = true; });
    const btn = tr?.querySelector("[data-act=add]");
    if (btn) btn.textContent = t("midi.adding");
    tr?.remove(); ticked.delete(x.id);
  }
  updateTicked();
  const r = await attempt(() => api("POST", "/api/midi/seen", { action: "add_many", rows, device }), t("midi.added", { name: rows.map((x) => x.name).join(", ") }));
  for (const { x } of gone) adding.delete(x.id);
  if (!r) { // refused: the rows come back as they were
    for (const { x, tr, next, parent } of gone) {
      if (!tr) continue;
      tr.querySelectorAll("button").forEach((b) => { b.disabled = false; });
      const btn = tr.querySelector("[data-act=add]");
      if (btn) btn.textContent = t("midi.add");
      const box = parent || $("#heard-rows");
      if (next && next.parentNode === box) box.insertBefore(tr, next); else box.append(tr);
      heardRows.set(x.id, tr);
    }
    updateTicked();
    return;
  }
  for (const x of rows) heardRows.delete(x.id);
  updateTicked();
  selected = r.added[r.added.length - 1]?.input || null; // the new tile, open in the panel
  await loadMap();
  select(selected);
}

function heardRow(r) {
  // redraw-ok: builds a new row; its device chips are buttons (the row itself is never replaced by the poll) (#71)
  const sug = r.suggest || {};
  const name = el("input", { class: "narrow", value: sug.name || "", placeholder: t("midi.col_name"), "aria-label": t("midi.col_name"), maxlength: 40 });
  const tag = el("span", { class: "muted sug", text: sug.name ? t("midi.suggested") : "" });
  name.addEventListener("input", () => { tag.textContent = ""; });
  let device = sug.device_name || null;
  const chipsBox = el("span", { class: "dev-chips" });
  const drawChips = () => chipsBox.replaceChildren(...inputs.devices.filter((d) => !d.kit).map((d) => el("button", { type: "button",
    class: "chip-btn" + (d.name === device ? " on" : ""), "data-dev": d.id, onclick: () => { device = d.name; drawChips(); updateTicked(); } }, d.name)),
  el("button", { type: "button", class: "chip-btn", "data-dev": "__new", onclick: () => { const n = (prompt(t("midi.new_device_name")) || "").trim(); if (n) { device = n; drawChips(); } } }, t("midi.new_device")));
  drawChips();
  const box = el("input", { type: "checkbox", "aria-label": t("midi.tick"), onchange: (e) => { if (e.target.checked) ticked.add(r.id); else ticked.delete(r.id); updateTicked(); } });
  const tr = el("tr", { "data-heard": r.id, draggable: "true" },
    el("td", {}, box), el("td", {}, el("span", { class: "dot inline warn" })), el("td", { text: heardWhat(r) }),
    el("td", { class: "muted heard-n" }), el("td", {}, name, tag), el("td", {}, chipsBox),
    el("td", { class: "tools" },
      el("button", { class: "mini primary", "data-act": "add", onclick: () => addRows([{ id: r.id, name: name.value.trim() }], device) }, t("midi.add")),
      el("button", { class: "mini", "data-act": "ignore", onclick: async () => {
        if (await attempt(() => api("POST", "/api/midi/seen", { action: "ignore", id: r.id }))) { heardRows.get(r.id)?.remove(); heardRows.delete(r.id); ticked.delete(r.id); updateTicked(); }
      } }, t("midi.ignore"))));
  tr.addEventListener("dragstart", (e) => { dragging = { id: r.id, name: name.value.trim() }; e.dataTransfer?.setData("text/plain", r.id); document.body.classList.add("dragging-heard"); });
  tr.addEventListener("dragend", () => { dragging = null; document.body.classList.remove("dragging-heard"); });
  tr._row = () => ({ id: r.id, name: name.value.trim(), device });
  return tr;
}

function updateTicked() {
  const rows = [...ticked].map((id) => heardRows.get(id)?._row()).filter(Boolean);
  const dev = rows.find((x) => x.device)?.device;
  $("#heard-ticked").textContent = rows.length ? t("midi.n_ticked", { n: rows.length }) : "";
  const b = $("#heard-add-ticked");
  b.classList.toggle("hidden", !rows.length);
  b.textContent = t("midi.add_ticked", { device: dev || "…" });
  b.disabled = !dev || locked() || adding.size > 0;
  b.onclick = () => addRows(rows.map(({ id, name }) => ({ id, name })), dev);
}

async function pollHeard() {
  const v = await get("/api/midi/seen?sort=last").catch(() => null);
  if (!v) return;
  const rows = v.rows.filter((r) => !r.named && !r.tag?.name && !r.tag?.input && !r.tag?.ignore && !r.muted && !r.echo_only);
  $("#heard-locked").classList.toggle("hidden", !v.locked);
  const body = $("#heard-rows");
  for (const [id, tr] of heardRows) if (!adding.has(id) && !rows.some((r) => r.id === id)) { tr.remove(); heardRows.delete(id); ticked.delete(id); }
  for (const r of rows) {
    if (adding.has(r.id)) continue; // v24 (#73): on its way in (out of the list until the server says)
    let tr = heardRows.get(r.id);
    if (!tr) { tr = heardRow(r); heardRows.set(r.id, tr); body.append(tr); }
    tr.querySelector(".heard-n").textContent = t("midi.heard_n", { n: r.tonight ?? r.count, ago: ago(r.last) });
    tr.querySelectorAll("[data-act=add], input[type=checkbox]").forEach((b) => { b.disabled = !!v.locked; });
    tr.draggable = !v.locked;
  }
  $("#heard-count").textContent = rows.length ? t("midi.heard_count", { n: rows.length }) : "";
  $("#heard").classList.toggle("empty", !rows.length);
  updateTicked();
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
  initOutputs(); // v21: MIDI out gear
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
  $("#heard-clear").onclick = () => attempt(() => api("POST", "/api/midi/seen", { action: "clear", what: "heard" })).then(pollHeard);
  $("#counts-reset").onclick = () => attempt(() => api("POST", "/api/midi/counts", { action: "reset" }), t("midi.counts_reset")).then(loadMap);
  onMidi((rows) => { addMonitorRows(rows); lightUp(rows); });
  let wasLearning = null, lastAdded = 0, wasLocked = null;
  onState((s) => {
    if (wasLocked !== null && wasLocked !== !!s.gig_lock && $("#page-midi.on")) renderInputs(); // Listen / panel follow gig lock
    wasLocked = !!s.gig_lock;
    $("#learn-state").textContent = s.learning ? t("midi.learning", { action: s.learning }) : "";
    if (wasLearning && wasLearning.startsWith("input ") && !s.learning) setTimeout(loadMap, 300); // the input changed
    wasLearning = s.learning;
    const ghosts = new Map((s.autopilot?.between_detail?.ghosts || []).map((g) => [g.input, g])); // G2: amber tile
    document.querySelectorAll("#inputs .tile[data-input]").forEach((tl) => {
      const g = ghosts.get(tl.dataset.input);
      tl.classList.toggle("maybe-ghost", !!g);
      if (g) tl.title = t("midi.maybe_ghost", { hits: g.hits, s: Math.round(g.since_s) });
      else if (tl.title) tl.removeAttribute("title");
    });
    if (s.midi_counts_since) {
      $("#counts-since").textContent = new Date(s.midi_counts_since * 1000).toLocaleTimeString("en-AU", { hour: "2-digit", minute: "2-digit", hour12: false });
    }
    const was = listening?.device;
    listening = s.midi_listening || null;
    const added = listening?.added?.length || 0;
    if ($("#page-midi.on") && (was !== listening?.device || added !== lastAdded)) {
      const fresh = added > lastAdded ? listening.added[added - 1] : null;
      lastAdded = added;
      loadMap().then(() => { if (fresh) select(fresh); }); // Listen: the last tile added is selected
    }
  });
  onShow("midi", () => { loadMap(); clearInterval(heardTimer); heardTimer = setInterval(pollHeard, 2000); });
  onLeave("midi", () => { clearInterval(heardTimer); api("POST", "/api/midi/listen", { stop: true }).catch(() => {}); }); // leaving ends Listen
}
