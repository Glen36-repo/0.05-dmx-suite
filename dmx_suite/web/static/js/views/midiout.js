// v21 MIDI page › Outputs: one card per piece of MIDI out gear (name, profile, port, channel, online), its stored
// messages as tiles (tap = Test send; lit when sent, with the count tonight and when last sent). The side panel edits
// the gear (port, channel, profile, colour), its messages through the profile's helper form (live preview "02C → PC 5")
// or raw parts, Learn, where each message is used, and the profile editor (copy a built-in, edit, export / import).
// Under gig lock the tiles still send; editing is refused.
import { api, attempt, get, toast } from "../api.js";
import { $, el } from "../dom.js";
import { loadGear } from "../gearpick.js";
import { t } from "../i18n.js";
import { light } from "../miditiles.js";
import { onMidi, onState, live } from "../state.js";
import { onLeave, onShow } from "../nav.js";

const NAME = /^[a-z0-9][a-z0-9_-]{0,39}$/;
let view = { gear: [], warnings: [], profiles: [], convert: 0 };
let ports = [];
let sel = null; // {gear, message?} (message "" = the gear's form; "__new" = a new message)
let profileEdit = null; // {id, text, examples?, error?}
let timer = null;
const counts = {}; // "gear.msg" -> count last drawn (a tile lights when it goes up)

const locked = () => !!(view.locked || live.state?.gig_lock); // either: the view is fetched fresh, the state may lag
const gearOf = (id) => view.gear.find((g) => g.id === id);
const profileOf = (id) => view.profiles.find((p) => p.id === (id || "generic"));
const ago = (ts) => {
  if (!ts) return t("midi.never");
  const s = Math.max(0, Date.now() / 1000 - ts);
  return s < 5 ? t("midi.now") : s < 60 ? t("midi.secs_ago", { n: Math.round(s) }) : t("midi.mins_ago", { n: Math.round(s / 60) });
};
const act = (body, ok) => attempt(() => api("POST", "/api/midi_out", body), ok);

async function load(redrawPanel = false) {
  const [v, st] = await Promise.all([get("/api/midi_out").catch(() => null), get("/api/monitor/status").catch(() => null)]);
  if (!v) return;
  view = v;
  ports = st?.midi_out_ports || [];
  loadGear(true);
  renderCards();
  if (redrawPanel) panel();
}

// ---------------------------------------------------------------- cards and tiles

function tile(g, m) {
  const ref = `${g.id}.${m.id}`;
  const tl = el("div", { class: `tile out-tile${sel?.gear === g.id && sel?.message === m.id ? " selected" : ""}`, "data-msg": ref,
    "data-n": String(m.count || 0), role: "button", tabindex: "0", title: t("midiout.tap_to_send"),
    onclick: () => act({ action: "send", gear: g.id, message: m.id }, (r) => r.result).then(() => load()),
    onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); tl.click(); } } },
  el("span", { class: "tile-msg", text: m.label || "" }), el("span", { class: "tile-n", text: m.count ? String(m.count) : "" }),
  el("b", { class: "tile-name", text: m.name }),
  el("span", { class: "tile-does", text: m.count ? t("midiout.last_sent", { ago: ago(m.last) }) : t("midiout.not_sent") }),
  el("button", { type: "button", class: "mini out-edit", "data-edit": ref, "aria-label": t("midiout.edit_message", { name: m.name }),
    onclick: (e) => { e.stopPropagation(); select(g.id, m.id); } }, "✎"));
  return tl;
}

function card(g) {
  const prof = profileOf(g.profile);
  const head = el("div", { class: "row card-head" },
    el("span", { class: `dot inline ${g.online ? "ok" : "bad"}`, title: t(g.online ? "midiout.online" : "midiout.offline") }),
    el("b", { text: g.name, style: g.colour ? `border-bottom: 3px solid ${g.colour}` : "" }),
    el("span", { class: "chip", text: prof ? prof.name : g.profile }),
    ...(prof && prof.check ? [el("span", { class: "chip warn-text", title: t("midiout.check_tip"), text: t("midiout.check") })] : []),
    el("span", { class: "chip", text: t("midiout.port_ch", { port: g.port, n: g.channel }) }),
    ...(g.online ? [] : [el("span", { class: "warn-text", text: t("midiout.port_missing", { port: g.port }) })]),
    el("span", { class: "grow" }),
    el("button", { class: "mini", "data-gear-edit": g.id, onclick: () => select(g.id, "") }, t("midiout.edit_gear")));
  const body = el("div", { class: "tiles" }, ...g.messages.map((m) => tile(g, m)),
    ...(locked() ? [] : [el("button", { type: "button", class: "tile ghost", "data-new-msg": g.id, onclick: () => select(g.id, "__new") }, t("midiout.add_message"))]));
  return el("section", { class: "ap-card device out-card", "data-gear": g.id }, head, body);
}

function renderCards() {
  // redraw-ok: gear cards (buttons and counts), no fields (#71)
  const box = $("#outputs");
  if (!box) return;
  const lit = [];
  for (const g of view.gear) {
    for (const m of g.messages) {
      const ref = `${g.id}.${m.id}`;
      if (counts[ref] !== undefined && (m.count || 0) > counts[ref]) lit.push(ref);
      counts[ref] = m.count || 0;
    }
  }
  box.replaceChildren(...(view.gear.length ? view.gear.map(card) : [el("p", { class: "muted", text: t("midiout.empty") })]));
  for (const ref of lit) light(box.querySelector(`.tile[data-msg="${CSS.escape(ref)}"]`), { type: "program_change", value: 127 });
  $("#out-warn").replaceChildren(...(view.warnings || []).map((w) => el("div", { class: "warn-text", text: w })));
  const conv = $("#out-convert");
  conv.classList.toggle("hidden", !view.convert || locked());
  conv.textContent = t("midiout.convert", { n: view.convert || 0 });
  $("#gear-new").disabled = locked() || undefined;
  const ln = live.state?.midi_out_learning;
  $("#out-learn").textContent = ln ? t("midiout.learning", { ref: ln }) : "";
}

// ---------------------------------------------------------------- side panel

function select(gear, message) {
  sel = gear ? { gear, message } : null;
  profileEdit = null;
  for (const x of document.querySelectorAll("#outputs .tile.selected")) x.classList.remove("selected");
  if (gear && message) document.querySelector(`#outputs .tile[data-msg="${CSS.escape(`${gear}.${message}`)}"]`)?.classList.add("selected");
  panel();
}

const field = (label, input) => el("label", { class: "field" }, el("span", { text: label }), input);
const close = () => el("button", { class: "mini", id: "out-close", "aria-label": t("midi.close"), onclick: () => select(null) }, "✕");

function panel() {
  // redraw-ok: the 3 s load() redraws the panel only with redrawPanel (after a user action) (#71)
  const box = $("#out-panel");
  if (!box) return;
  if (profileEdit) return profilePanel(box);
  const g = sel && (sel.gear === "__new" ? { id: "", name: "", port: ports[0]?.alias || "", channel: 1, profile: "generic", colour: "", messages: [] } : gearOf(sel.gear));
  if (!g) { sel = null; return box.replaceChildren(el("p", { class: "muted", text: t("midiout.panel_hint") })); }
  if (sel.message) return messagePanel(box, g);
  return gearPanel(box, g);
}

function gearPanel(box, g) {
  // redraw-ok: only through panel() after a user action (#71)
  const ro = locked();
  const isNew = sel.gear === "__new";
  const id = el("input", { id: "gear-id", value: g.id, disabled: !isNew || ro || undefined, placeholder: t("midiout.id_ph") });
  const name = el("input", { id: "gear-name", value: g.name, disabled: ro || undefined });
  const portList = ports.map((p) => p.alias);
  if (g.port && !portList.includes(g.port)) portList.push(g.port);
  const port = el("select", { id: "gear-port", disabled: ro || undefined },
    ...(portList.length ? portList.map((p) => el("option", { value: p, selected: p === g.port || undefined }, p)) : [el("option", { value: "" }, t("sendmidi.no_ports"))]));
  const ch = el("input", { id: "gear-channel", type: "number", min: 1, max: 16, value: g.channel, class: "narrow", disabled: ro || undefined });
  const prof = el("select", { id: "gear-profile", disabled: ro || undefined, onchange: () => drawProfile() },
    ...view.profiles.map((p) => el("option", { value: p.id, selected: p.id === g.profile || undefined }, p.name + (p.source === "builtin" ? "" : ` (${t(p.source === "user" ? "midiout.src_user" : "midiout.src_show")})`))));
  const colour = el("input", { id: "gear-colour", type: "color", value: g.colour || "#808080", disabled: ro || undefined });
  const profBox = el("div", { class: "field" });
  const drawProfile = () => {
    const p = profileOf(prof.value);
    profBox.replaceChildren(el("span", { text: t("midiout.profile") }),
      el("span", { class: p?.check ? "warn-text" : "muted", text: p?.check ? t("midiout.check_tip") : t("midiout.confirmed", { note: p?.confirmed || "" }) }),
      el("div", { class: "row wrap" },
        el("button", { class: "mini", disabled: ro || undefined, "data-act": "profile-edit", onclick: () => openProfile(p, p?.read_only) },
          t(p?.read_only ? "midiout.profile_copy" : "midiout.profile_edit")),
        el("button", { class: "mini", "data-act": "profile-new", disabled: ro || undefined, onclick: () => openProfile(null, true) }, t("midiout.profile_new")),
        el("button", { class: "mini", "data-act": "profile-export", onclick: () => exportProfile(p?.id) }, t("midiout.profile_export")),
        el("label", { class: "mini btn-like" }, t("midiout.profile_import"), el("input", { type: "file", accept: ".yaml,.yml", class: "hidden", disabled: ro || undefined,
          onchange: (e) => importProfile(e.target.files?.[0]) }))));
  };
  drawProfile();
  const save = async () => {
    const gid = isNew ? id.value.trim() : g.id;
    if (!NAME.test(gid)) return toast(t("midi.bad_id"), true);
    const v = { name: name.value.trim() || gid, port: port.value, channel: Math.round(+ch.value) || 1, profile: prof.value };
    if (colour.value !== "#808080") v.colour = colour.value;
    if (await act({ action: "put_gear", gear: gid, value: v }, t("midiout.gear_saved", { name: v.name }))) {
      sel = null; // saved: the panel closes (on a phone it covers the tiles)
      await load(true);
    }
  };
  box.replaceChildren(
    el("div", { class: "row" }, el("b", { class: "grow", text: isNew ? t("midiout.new_gear") : g.name }), close()),
    field(t("midiout.id"), id), field(t("midi.col_name"), name), field(t("override.midi_port"), port),
    field(t("override.midi_channel"), ch), field(t("midiout.profile"), prof), field(t("midiout.colour"), colour), profBox,
    ...(ro ? [el("p", { class: "muted", text: t("midiout.locked") })] : [el("div", { class: "row wrap" },
      el("button", { class: "primary", id: "gear-save", onclick: save }, t("common.save")),
      ...(isNew ? [] : [
        el("button", { class: "mini", id: "gear-rename", onclick: async () => {
          const n = (prompt(t("midiout.rename_id"), g.id) || "").trim();
          if (n && n !== g.id && await act({ action: "rename", old: g.id, new: n }, t("midiout.renamed"))) { sel = { gear: n, message: "" }; load(true); }
        } }, t("midiout.rename")),
        el("button", { class: "mini danger-text", id: "gear-delete", onclick: async () => {
          if (confirm(t("midiout.confirm_delete_gear", { name: g.name })) && await act({ action: "delete_gear", gear: g.id }, t("midi.deleted"))) { select(null); load(); }
        } }, t("midi.remove"))]))]),
    ...(isNew ? [] : [el("div", { class: "field" }, el("span", { text: t("midiout.messages") }),
      el("ol", { class: "out-order" }, ...g.messages.map((m, i) => el("li", { "data-order": m.id },
        el("a", { href: "#", onclick: (e) => { e.preventDefault(); select(g.id, m.id); } }, m.name),
        ...(ro ? [] : [
          el("button", { class: "mini", "aria-label": t("midiout.up"), disabled: i === 0 || undefined, onclick: () => reorder(g, i, -1) }, "↑"),
          el("button", { class: "mini", "aria-label": t("midiout.down"), disabled: i === g.messages.length - 1 || undefined, onclick: () => reorder(g, i, 1) }, "↓")])))))]));
}

async function reorder(g, i, d) {
  const order = g.messages.map((m) => m.id);
  order.splice(i + d, 0, ...order.splice(i, 1));
  if (await act({ action: "reorder", gear: g.id, order })) load(true);
}

function messagePanel(box, g) {
  // redraw-ok: only through panel() after a user action (#71)
  const ro = locked();
  const isNew = sel.message === "__new";
  const m = isNew ? { id: "", name: "", parts: [{ type: "pc", number: 0 }] } : g.messages.find((x) => x.id === sel.message);
  if (!m) { sel = { gear: g.id, message: "" }; return panel(); }
  const prof = profileOf(g.profile) || { helpers: [] };
  const draft = { helper: m.helper || (isNew && prof.helpers[0]?.id) || "", fields: { ...(m.fields || {}) }, parts: JSON.parse(JSON.stringify(m.parts || [])) };
  const id = el("input", { id: "msg-id", value: m.id, disabled: !isNew || ro || undefined, placeholder: t("midiout.id_ph") });
  const name = el("input", { id: "msg-name", value: m.name, disabled: ro || undefined });
  const mode = el("select", { id: "msg-mode", disabled: ro || undefined, onchange: () => { draft.helper = mode.value; drawForm(); } },
    ...prof.helpers.map((h) => el("option", { value: h.id, selected: h.id === draft.helper || undefined }, h.name)),
    el("option", { value: "", selected: !draft.helper || undefined }, t("midiout.raw")));
  const form = el("div", { class: "msg-form" });
  const preview = el("div", { class: "muted", id: "msg-preview" });
  let ticket = 0; // only the latest preview is shown (an older answer can arrive after a newer one)
  const showPreview = async () => {
    const mine = ++ticket;
    if (!draft.helper) return preview.replaceChildren();
    try {
      const r = await api("POST", "/api/midi_out", { action: "preview", profile: g.profile, helper: draft.helper, fields: { ...draft.fields } });
      if (mine !== ticket) return;
      preview.textContent = t("midiout.preview", { label: r.label, bytes: r.parts.map(partText).join(" · ") });
      preview.classList.remove("warn-text");
    } catch (e) {
      if (mine !== ticket) return;
      preview.textContent = String(e.message || e);
      preview.classList.add("warn-text");
    }
  };
  const drawForm = () => {
    const h = prof.helpers.find((x) => x.id === draft.helper);
    if (!h) return form.replaceChildren(rawRows(draft.parts, ro)), preview.replaceChildren();
    form.replaceChildren(...Object.entries(h.fields).map(([fname, spec]) => {
      if (draft.fields[fname] === undefined) draft.fields[fname] = Array.isArray(spec) ? spec[0] : +String(spec).split("-")[0];
      const input = Array.isArray(spec)
        ? el("select", { "data-field": fname, disabled: ro || undefined, onchange: (e) => { draft.fields[fname] = e.target.value; showPreview(); } },
          ...spec.map((c) => el("option", { value: c, selected: String(c) === String(draft.fields[fname]) || undefined }, c)))
        : el("input", { "data-field": fname, type: "number", class: "narrow", value: draft.fields[fname], disabled: ro || undefined,
          min: String(spec).split("-")[0], max: String(spec).split("-").slice(-1)[0],
          oninput: (e) => { draft.fields[fname] = Math.round(+e.target.value); showPreview(); } });
      return field(`${fname} (${Array.isArray(spec) ? spec.join(" / ") : spec})`, input);
    }));
    showPreview();
  };
  drawForm();
  const value = () => {
    const v = { name: name.value.trim() || id.value.trim() || m.id };
    if (draft.helper) { v.helper = draft.helper; v.fields = draft.fields; } else v.parts = draft.parts;
    return v;
  };
  const save = async () => {
    const mid = isNew ? id.value.trim() : m.id;
    if (!NAME.test(mid)) return toast(t("midi.bad_id"), true);
    if (await act({ action: "put_message", gear: g.id, message: mid, value: value() }, t("midiout.message_saved", { name: value().name }))) {
      sel = null;
      await load(true);
    }
  };
  const used = el("div", { class: "muted", id: "msg-used" });
  if (!isNew) act({ action: "used", gear: g.id, message: m.id }).then((r) => { if (r) used.textContent = r.used.length ? t("midiout.used_by", { where: r.used.join(", ") }) : t("midiout.unused"); });
  box.replaceChildren(
    el("div", { class: "row" }, el("b", { class: "grow", text: isNew ? t("midiout.new_message", { gear: g.name }) : `${g.name}: ${m.name}` }), close()),
    field(t("midiout.id"), id), field(t("midi.col_name"), name), field(t("midiout.helper"), mode), form, preview,
    ...(isNew ? [] : [el("div", { class: "field" }, el("span", { text: t("midiout.tonight") }),
      el("span", { text: `${m.count || 0} · ${t("midi.last")} ${ago(m.last)}` })), used]),
    el("div", { class: "row wrap" },
      el("button", { class: "mini", id: "msg-test", disabled: isNew || undefined, onclick: () => act({ action: "send", gear: g.id, message: m.id }, (r) => r.result).then(() => load()) }, t("midi.test")),
      ...(ro ? [] : [
        el("button", { class: "primary", id: "msg-save", onclick: save }, t("common.save")),
        el("button", { class: "mini", id: "msg-learn", onclick: async () => {
          const mid = isNew ? id.value.trim() : m.id;
          if (!NAME.test(mid)) return toast(t("midi.bad_id"), true);
          await act({ action: "learn", gear: g.id, message: mid }, (r) => r.message);
        } }, t("midi.learn_press")),
        ...(isNew ? [] : [
          el("button", { class: "mini", id: "msg-rename", onclick: async () => {
            const n = (prompt(t("midiout.rename_id"), m.id) || "").trim();
            if (n && n !== m.id && await act({ action: "rename", old: `${g.id}.${m.id}`, new: `${g.id}.${n}` }, t("midiout.renamed"))) { sel = { gear: g.id, message: n }; load(true); }
          } }, t("midiout.rename")),
          el("button", { class: "mini danger-text", id: "msg-delete", onclick: async () => {
            if (confirm(t("midiout.confirm_delete_message", { name: m.name })) && await act({ action: "delete_message", gear: g.id, message: m.id }, t("midi.deleted"))) { select(g.id, ""); load(); }
          } }, t("midi.remove"))])])));
}

export const partText = (p) => (p.type === "pc" ? `PC ${p.number}` : p.type === "cc" ? ([0, 32].includes(p.number) ? `CC${p.number} ${p.value}` : `CC ${p.number} = ${p.value}`) : `Note ${p.number}`);

// raw parts of a stored message (port / channel come from the gear; a channel here overrides it)
function rawRows(parts, ro) {
  // redraw-ok: only through panel() after a user action (#71)
  const box = el("div", { class: "send-midi" });
  const num = (p, key, lo, hi, label, blank) => el("input", { type: "number", class: "num mini", min: lo, max: hi, value: p[key] ?? "", "data-key": key,
    "aria-label": label, title: label, placeholder: blank || "", disabled: ro || undefined,
    onchange: (e) => { if (e.target.value === "") delete p[key]; else p[key] = Math.round(+e.target.value); } });
  const draw = () => box.replaceChildren(...parts.map((p, i) => el("div", { class: "send-midi-row", "data-row": i },
    el("select", { "data-key": "type", disabled: ro || undefined, onchange: (e) => {
      p.type = e.target.value;
      if (p.type === "pc") { delete p.value; delete p.off; } else p.value ??= p.type === "note" ? 100 : 127;
      if (p.type === "cc") p.off = null; else delete p.off;
      draw();
    } }, ...["pc", "cc", "note"].map((k) => el("option", { value: k, selected: k === p.type || undefined }, t("override.midi_" + k)))),
    num(p, "number", 0, 127, t(p.type === "note" ? "override.midi_note" : p.type === "pc" ? "override.midi_program" : "override.midi_controller")),
    ...(p.type === "pc" ? [] : [num(p, "value", 0, 127, t(p.type === "note" ? "override.midi_velocity" : "override.midi_on"))]),
    num(p, "channel", 1, 16, t("midiout.channel_override"), t("midiout.gear_ch")),
    el("label", { class: "field-inline" }, el("span", { class: "muted", text: t("sendmidi.delay") }), num(p, "delay_ms", 0, 2000, t("sendmidi.delay"))),
    ...(ro ? [] : [el("button", { type: "button", class: "mini danger-text", "aria-label": t("midi.remove"), onclick: () => { parts.splice(i, 1); draw(); } }, "✕")]))),
  ...(ro ? [] : [el("button", { type: "button", class: "mini", "data-act": "add-part", disabled: parts.length >= 16 || undefined,
    onclick: () => { parts.push({ type: "pc", number: 0 }); draw(); } }, t("sendmidi.add"))]));
  draw();
  return box;
}

// ---------------------------------------------------------------- profiles

async function openProfile(p, copy) {
  let text = "id: my_profile\nname: My gear\nmaker: \"\"\nchannel: 1\nconfirmed: \"\"\nhelpers:\n  preset:\n    name: Preset\n    fields: {preset: 1-128}\n    pc: \"preset - 1\"\n    label: \"Preset {preset}\"\n";
  if (p) {
    const r = await get(`/api/midi_out/profile/${encodeURIComponent(p.id)}`).catch(() => null);
    if (r) text = r.text.replace(/^version:.*\n/m, "");
    if (copy) text = text.replace(/^id: .*$/m, `id: ${p.id}_copy`).replace(/^name: (.*)$/m, "name: $1 (copy)").replace(/^confirmed: .*$/m, 'confirmed: ""');
  }
  profileEdit = { text };
  panel();
}

function profilePanel(box) {
  // redraw-ok: only through panel() after a user action (#71)
  const area = el("textarea", { id: "profile-text", rows: 18, spellcheck: "false", class: "code", value: profileEdit.text,
    oninput: (e) => { profileEdit.text = e.target.value; } });
  area.value = profileEdit.text;
  const out = el("div", { id: "profile-check" }, ...(profileEdit.error ? [el("p", { class: "warn-text", text: profileEdit.error })] : []),
    ...(profileEdit.examples || []).map((x) => el("div", { class: x.error ? "warn-text" : "muted",
      text: x.error ? `${x.name}: ${x.error}` : t("midiout.preview", { label: `${x.name} ${x.label}`, bytes: x.parts.map(partText).join(" · ") }) })));
  const check = async () => {
    try {
      const r = await api("POST", "/api/midi_out", { action: "check_profile", value: profileEdit.text });
      Object.assign(profileEdit, { examples: r.examples, error: "" });
    } catch (e) { Object.assign(profileEdit, { examples: [], error: String(e.message || e) }); }
    panel();
  };
  box.replaceChildren(
    el("div", { class: "row" }, el("b", { class: "grow", text: t("midiout.profile_editor") }),
      el("button", { class: "mini", "aria-label": t("midi.close"), onclick: () => { profileEdit = null; panel(); } }, "✕")),
    el("p", { class: "muted", text: t("midiout.profile_help") }), area, out,
    el("div", { class: "row wrap" },
      el("button", { class: "mini", id: "profile-check-btn", onclick: check }, t("midiout.profile_check")),
      el("button", { class: "primary", id: "profile-save", disabled: locked() || undefined, onclick: async () => {
        if (await act({ action: "save_profile", value: profileEdit.text }, (r) => t("midiout.profile_saved", { id: r.profile }))) { profileEdit = null; load(true); }
      } }, t("common.save"))));
}

async function exportProfile(id) {
  if (!id) return;
  const r = await attempt(() => get(`/api/midi_out/profile/${encodeURIComponent(id)}`));
  if (!r) return;
  const url = URL.createObjectURL(new Blob([r.text], { type: "text/yaml" }));
  const a = el("a", { href: url, download: r.file });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000); // v23: free the download's memory
}

async function importProfile(file) {
  if (!file) return;
  const text = await file.text();
  if (await act({ action: "save_profile", value: text }, (r) => t("midiout.profile_saved", { id: r.profile }))) load(true);
}

// ---------------------------------------------------------------- page

export function init() {
  $("#gear-new").onclick = () => select("__new", "");
  $("#out-convert").onclick = async () => {
    const r = await act({ action: "convert_list" });
    if (!r?.found?.length) return;
    const list = r.found.map((f) => `${f.label} (${f.file}) → ${gearOf(f.gear)?.name || f.gear}`).join("\n");
    if (!confirm(t("midiout.convert_confirm", { list }))) return;
    if (await act({ action: "convert" }, (x) => t("midiout.converted", { n: x.converted, m: x.messages }))) load(true);
  };
  let learning = null, learned = "", wasLocked = null;
  onState((s) => {
    if (!$("#page-midi.on")) return;
    if (wasLocked !== null && wasLocked !== !!s.gig_lock) { view.locked = !!s.gig_lock; renderCards(); panel(); } // gig lock: read-only
    wasLocked = !!s.gig_lock;
    if (learning && !s.midi_out_learning && s.midi_out_learned && s.midi_out_learned !== learned) {
      if (s.midi_out_learned.startsWith("error")) toast(s.midi_out_learned, true);
      else { toast(t("midiout.learned", { ref: s.midi_out_learned })); const [g, m] = s.midi_out_learned.split("."); sel = { gear: g, message: m }; load(true); }
    }
    if (learning !== (s.midi_out_learning || null)) { learning = s.midi_out_learning || null; renderCards(); }
    learned = s.midi_out_learned || "";
  });
  let pending = null;
  onMidi((rows) => { // a send shows on Monitor as an out line: refresh the counts (and light the tile) soon after
    if (!$("#page-midi.on") || !rows.some((r) => r.direction === "out")) return;
    clearTimeout(pending);
    pending = setTimeout(() => load(), 150);
  });
  onShow("midi", () => { load(true); clearInterval(timer); timer = setInterval(() => load(), 3000); });
  onLeave("midi", () => { clearInterval(timer); if (live.state?.midi_out_learning) api("POST", "/api/midi_out", { action: "learn_cancel" }).catch(() => {}); });
}
