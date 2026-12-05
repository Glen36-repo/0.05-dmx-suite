// Override page (v3 "Busk"): play a panel of buttons and faders over the running show, or edit the panels.
// Buttons act on press and let go (latches toggle on press); faders send their value.
// v10: any button or fader can also send MIDI (its `midi:` messages, in order); type "midi" sends MIDI only.
import { openWheel } from "../colourwheel.js";
import { api, attempt, cmd, get, toast } from "../api.js";
import { $, el } from "../dom.js";
import { gearPicker, loadGear } from "../gearpick.js";
import { t } from "../i18n.js";
import { onShow } from "../nav.js";
import { live, onCatalogue, onState, refreshCatalogue } from "../state.js";

const TYPES = ["colour", "flash", "solo", "effect", "go", "fader", "haze", "midi", "flashfx"];
const FLASH_FX = ["colour_hit", "flash_decay", "blinder_hit", "blinder", "strobe", "blackout", "freeze"]; // v12.1: off the Autopilot page
const MIDI_KINDS = ["note", "cc", "pc"];
let panelKey = null;
let ports = []; // MIDI outputs set up in Setup: [{alias, name, connected}]
const midiOpen = new Set(); // widgets whose MIDI part is shown in the editor
let lastWarn = { text: "", at: -Infinity };
let file = null; // panels.yaml as data (editing)
let saved = "";
let colours = {};

function current() {
  const panels = live.cat.panels || {};
  if (panelKey && panels[panelKey]) return panelKey;
  const show = live.state?.now.show;
  return show && panels[show] ? show : panels.default ? "default" : Object.keys(panels)[0] || null;
}

// ---------------------------------------------------------------- playing

function renderPlay() {
  const panels = live.cat.panels || {};
  panelKey = current();
  const pick = $("#panel-pick");
  pick.replaceChildren(...Object.entries(panels).map(([k, p]) => el("option", { value: k, selected: k === panelKey }, p.name)));
  pick.classList.toggle("hidden", !panelKey); // no empty dropdown
  $("#override-release").classList.toggle("hidden", !panelKey);
  const box = $("#override");
  if (!panelKey) {
    // a clear first step instead of "tick Edit panels"
    return box.replaceChildren(el("div", { class: "empty-state" },
      el("p", { text: t("override.empty_title") }), el("p", { class: "muted", text: t("override.empty_help") }),
      el("button", { class: "primary big", id: "override-start", onclick: async () => {
        const cb = $("#override-edit");
        cb.checked = true;
        $("#override-editor").classList.remove("hidden");
        await openEditor();
        $("#panel-name")?.focus();
      } }, t("override.empty_go"))));
  }
  box.replaceChildren(...panels[panelKey].widgets.map((w) => {
    // one request at a time per widget: the server is threaded, so a quick tap could otherwise land let-go first
    let queue = Promise.resolve();
    const send = (down, value) => (queue = queue.then(() => sendNow(down, value)));
    const sendNow = async (down, value) => {
      const r = await cmd("override", { panel: panelKey, widget: w.id, down, value });
      // MIDI port not plugged in: say so (the lighting part still ran), not on every fader step
      if (r?.warning && (r.warning !== lastWarn.text || performance.now() - lastWarn.at > 3000)) {
        lastWarn = { text: r.warning, at: performance.now() };
        toast(r.warning, true);
      }
    };
    if (w.type === "fader") {
      const inp = el("input", { type: "range", min: 0, max: 100, value: 50, "aria-label": w.label });
      let last = 0;
      inp.addEventListener("input", () => {
        const now = performance.now();
        if (now - last > 40) { last = now; send(true, inp.value / 100); }
      });
      inp.addEventListener("change", () => send(true, inp.value / 100));
      return el("div", { class: "pad-tile fader-tile", "data-widget": w.id }, el("span", { class: "label", text: w.label }), inp,
        w.midi ? el("span", { class: "kind", text: t("override.sends_midi") }) : null);
    }
    const kind = t("override.type_" + w.type) + (w.mode === "flash" && w.type === "colour" ? " · " + t("override.held") : "")
      + (w.type === "midi" && w.mode === "latch" ? " · " + t("override.latch") : "")
      + (w.midi && w.type !== "midi" ? " · " + t("override.sends_midi") : "");
    const b = el("button", { class: `pad-tile ${w.type}`, "data-widget": w.id }, el("span", { class: "label", text: w.label }),
      el("span", { class: "kind", text: kind }));
    b.addEventListener("pointerdown", (e) => { e.preventDefault(); b.setPointerCapture(e.pointerId); send(true); });
    b.addEventListener("pointerup", () => send(false));
    b.addEventListener("pointercancel", () => send(false));
    return b;
  }));
}

function renderHeld(s) {
  if (!$("#page-override").classList.contains("on")) return; // v23: no DOM work for a hidden page
  const held = new Set(s.override?.held || []);
  for (const b of document.querySelectorAll("#override [data-widget]")) b.classList.toggle("on", held.has(`${panelKey}/${b.dataset.widget}`));
}

// ---------------------------------------------------------------- editing

async function openEditor() {
  $("#override-editor").dataset.ready = "";
  file = await get("/api/store/panels");
  file.panels ||= {};
  colours = (await get("/api/effects")).colours;
  await loadPorts();
  saved = JSON.stringify(file);
  if (!panelKey || !file.panels[panelKey]) panelKey = Object.keys(file.panels)[0] || null;
  renderEditor();
  $("#override-editor").dataset.ready = "1"; // loaded: typing now won't be overwritten
}

function panel() {
  return panelKey ? file.panels[panelKey] : null;
}

function renderEditor() {
  const p = panel();
  $("#panel-key").value = panelKey || "";
  $("#panel-name").value = p?.name || "";
  $("#panel-fade").value = p?.release_fade_s ?? "";
  $("#panels-save").classList.toggle("sel", JSON.stringify(file) !== saved);
  $("#override-state").textContent = JSON.stringify(file) !== saved ? t("shows.unsaved") : "";
  if (!p) return $("#widgets-edit").replaceChildren(el("p", { class: "muted", text: t("override.no_panels") }));
  p.widgets ||= [];
  $("#widgets-edit").replaceChildren(...p.widgets.map((w, i) => el("li", { "data-widget": w.id },
    el("span", { class: "chip", text: t("override.type_" + w.type) }),
    el("input", { value: w.label || "", placeholder: t("override.label"), oninput: (e) => { w.label = e.target.value; dirty(); } }),
    ...widgetFields(w),
    w.type === "midi" ? null : el("button", { type: "button", class: `midi-toggle${midiOpen.has(w.id) ? " sel" : ""}`,
      "aria-expanded": String(midiOpen.has(w.id)),
      onclick: () => { midiOpen.has(w.id) ? midiOpen.delete(w.id) : midiOpen.add(w.id); renderEditor(); } },
    t("override.midi_part", { n: asList(w.midi).length })),
    el("span", { class: "tools" },
      el("button", { disabled: i === 0, onclick: () => { p.widgets.splice(i - 1, 0, ...p.widgets.splice(i, 1)); renderEditor(); } }, "↑"),
      el("button", { disabled: i === p.widgets.length - 1, onclick: () => { p.widgets.splice(i + 1, 0, ...p.widgets.splice(i, 1)); renderEditor(); } }, "↓"),
      el("button", { class: "danger-text", onclick: () => { p.widgets.splice(i, 1); renderEditor(); } }, "✕")),
    w.type === "midi" || midiOpen.has(w.id) ? midiEditor(w) : null)));
}

// ---------------------------------------------------------------- MIDI part (v10)

async function loadPorts() {
  const [st] = await Promise.all([get("/api/monitor/status").catch(() => null), loadGear(true)]);
  ports = st?.midi_out_ports || [];
}

function asList(m) {
  return !m ? [] : Array.isArray(m) ? m : [m];
}

function portInfo(name) {
  const k = (name || "").toLowerCase();
  return ports.find((p) => p.alias.toLowerCase() === k || p.name.toLowerCase() === k);
}

function newMessage(w) {
  const port = ports[0]?.alias || "";
  return w.type === "fader" ? { type: "cc", port, channel: 1, number: 7, min: 0, max: 127 }
    : { type: "note", port, channel: 1, number: 60, value: 100 };
}

function numberField(m, key, lo, hi, label, blankNone) {
  return el("label", { class: "field-inline" }, el("span", { text: label }),
    el("input", { type: "number", min: lo, max: hi, step: 1, class: "narrow", "data-key": key,
      value: m[key] ?? "",
      placeholder: blankNone ? t("override.midi_none") : "",
      onchange: (e) => {
        if (e.target.value === "") { if (blankNone) m[key] = null; else delete m[key]; } else m[key] = Math.round(+e.target.value);
        dirty();
      } }));
}

function midiEditor(w) {
  const list = asList(w.midi);
  w.midi = list;
  const fader = w.type === "fader";
  const locked = !!live.state?.gig_lock;
  const rows = list.map((m, i) => {
    if (!fader && m.send !== undefined) { // v21: a stored gear message, picked by name
      return el("div", { class: "midi-msg", "data-index": i },
        select(MIDI_KINDS.concat("send").map((k) => [k, t(k === "send" ? "override.midi_send" : "override.midi_" + k)]), "send", (v) => {
          if (v === "send") return;
          for (const k of Object.keys(m)) delete m[k];
          Object.assign(m, { type: v, port: ports[0]?.alias || "", channel: 1, number: v === "pc" ? 0 : 60 }, v === "pc" ? {} : { value: v === "note" ? 100 : 127 });
        }),
        gearPicker(m, dirty),
        el("button", { type: "button", class: "midi-test", disabled: locked || undefined, title: locked ? t("override.midi_test_locked") : "",
          onclick: () => attempt(() => api("POST", "/api/override/midi_test", { midi: m, fader }), (r) => r.port) }, t("override.midi_test")),
        el("button", { type: "button", class: "danger-text", onclick: () => { list.splice(i, 1); if (!list.length && w.type !== "midi") delete w.midi; renderEditor(); } }, "✕"));
    }
    const info = portInfo(m.port);
    const portOpts = ports.map((p) => [p.alias, p.alias + (p.connected ? "" : " " + t("override.midi_unplugged_tag"))]);
    if (m.port && !info) portOpts.push([m.port, m.port]);
    const kinds = fader ? ["cc"] : MIDI_KINDS.concat("send");
    const fields = [
      select(kinds.map((k) => [k, t(k === "send" ? "override.midi_send" : "override.midi_" + k)]), m.type, (v) => {
        if (v === "send") { for (const k of Object.keys(m)) delete m[k]; m.send = ""; return; } // v21: pick a gear message
        m.type = v;
        if (v === "pc") { delete m.value; delete m.off; }
        if (v === "note") { delete m.off; m.value ??= 100; }
        if (v === "cc" && !fader) { m.value ??= 127; m.off ??= 0; }
      }),
      select(portOpts, m.port, (v) => (m.port = v || ""), t("override.midi_port")),
      numberField(m, "channel", 1, 16, t("override.midi_channel")),
      numberField(m, "number", 0, 127, t(m.type === "note" ? "override.midi_note" : m.type === "pc" ? "override.midi_program" : "override.midi_controller")),
    ];
    if (fader) fields.push(numberField(m, "min", 0, 127, t("override.midi_min")), numberField(m, "max", 0, 127, t("override.midi_max")));
    else if (m.type === "note") fields.push(numberField(m, "value", 0, 127, t("override.midi_velocity")));
    else if (m.type === "cc") fields.push(numberField(m, "value", 0, 127, t("override.midi_on")), numberField(m, "off", 0, 127, t("override.midi_off"), true));
    const warn = !ports.length ? t("override.midi_no_outputs") : info && !info.connected ? t("override.midi_unplugged", { port: m.port }) : "";
    return el("div", { class: "midi-msg", "data-index": i }, ...fields,
      el("button", { type: "button", class: "midi-test", disabled: locked || undefined, title: locked ? t("override.midi_test_locked") : "",
        onclick: async () => {
          await attempt(() => api("POST", "/api/override/midi_test", { midi: m, fader }), (r) => t("override.midi_test_sent", { port: r.port }));
          loadPorts().then(renderEditor);
        } }, t("override.midi_test")),
      el("button", { type: "button", class: "danger-text", onclick: () => { list.splice(i, 1); if (!list.length && w.type !== "midi") delete w.midi; renderEditor(); } }, "✕"),
      warn ? el("span", { class: "warn-text midi-warn", text: warn }) : null);
  });
  return el("div", { class: "midi-part" },
    el("p", { class: "muted", text: t(fader ? "override.midi_help_fader" : "override.midi_help") }),
    ...rows,
    el("button", { type: "button", class: "midi-add", onclick: () => { w.midi = list; list.push(newMessage(w)); renderEditor(); } }, t("override.midi_add")));
}

function dirty() {
  $("#panels-save").classList.toggle("sel", JSON.stringify(file) !== saved);
  $("#override-state").textContent = JSON.stringify(file) !== saved ? t("shows.unsaved") : "";
}

function select(options, value, onChange, blank) {
  return el("select", { onchange: (e) => { onChange(e.target.value || undefined); renderEditor(); } },
    ...(blank ? [el("option", { value: "" }, blank)] : []),
    ...options.map(([v, label]) => el("option", { value: v, selected: v === value }, label)));
}

function widgetFields(w) {
  const fixtures = () => el("input", { list: "override-groups", value: (w.fixtures || []).join(", "), placeholder: t("override.fixtures"),
    onchange: (e) => { w.fixtures = e.target.value.split(",").map((x) => x.trim()).filter(Boolean); dirty(); } });
  const colourSel = () => {
    const custom = typeof w.colour === "string" && w.colour.startsWith("#") || (w.colour && typeof w.colour === "object");
    const opts = Object.keys(colours).map((c) => [c, c]);
    const sel = select(custom ? [["", t("override.custom_colour")], ...opts] : opts, custom ? "" : w.colour || "white", (v) => { if (v) w.colour = v; });
    const wheel = el("button", { type: "button", class: "sw wheel-btn", title: t("scenes.custom_colour"),
      style: custom && typeof w.colour === "string" ? `background:${w.colour}` : "",
      onclick: () => openWheel({ value: w.colour, fixtures: w.fixtures || [], names: colours,
        onPick: (c) => { w.colour = c; dirty(); renderEditor(); } }) }, "◐");
    return el("span", { class: "row" }, sel, wheel);
  };
  const scenes = Object.entries(live.cat.scenes).map(([k, n]) => [k, n]);
  switch (w.type) {
    case "colour":
      return [fixtures(), colourSel(), select([["latch", t("override.latch")], ["flash", t("override.held")]], w.mode || "latch", (v) => (w.mode = v))];
    case "flash":
      return [fixtures(), colourSel()];
    case "solo":
      return [fixtures()];
    case "effect":
      return [select(scenes, w.scene, (v) => (w.scene = v), t("scenes.choose"))];
    case "go": {
      const shows = Object.entries(live.cat.shows).map(([k, s]) => [`show:${k}`, s.name]);
      const sc = scenes.map(([k, n]) => [`scene:${k}`, "▸ " + n]);
      const now = w.scene ? `scene:${w.scene}` : w.show ? `show:${w.show}` : "";
      const out = [select([...shows, ...sc], now, (v) => {
        delete w.scene; delete w.show; delete w.set;
        if (v?.startsWith("scene:")) w.scene = v.slice(6);
        else if (v?.startsWith("show:")) w.show = v.slice(5);
      }, t("scenes.choose"))];
      if (w.show && live.cat.shows[w.show]) out.push(select(live.cat.shows[w.show].sets.map((s) => [s, s]), w.set, (v) => (v ? (w.set = v) : delete w.set), t("setlists.default_set")));
      return out;
    }
    case "fader":
      return [select([["grand", t("live.grand")], ["flash_level", t("live.flash_level")], ["speed", t("live.speed")],
        ...["head", "bar", "wash", "kick"].map((k) => [`sub:${k}`, t("live.sub_" + k)])], w.target, (v) => (w.target = v))];
    case "haze":
      return [select(["off", "manual", "pulse", "boost"].map((a) => [a, t("override.haze_" + a)]), w.action, (v) => (w.action = v))];
    case "flashfx":
      return [select(FLASH_FX.map((k) => [k, t("override.fx_" + k)]), w.action, (v) => (w.action = v))];
    case "midi":
      return [select([["held", t("override.held")], ["latch", t("override.latch")]], w.mode || "held", (v) => (w.mode = v))];
    default:
      return [];
  }
}

function newWidget(type) {
  const p = panel();
  const n = (p.widgets || []).filter((w) => w.type === type).length + 1;
  let id = `${type}${n}`;
  while (p.widgets.some((w) => w.id === id)) id += "x";
  const w = { id, type, label: `${t("override.type_" + type)} ${n}` };
  if (["colour", "flash", "solo"].includes(type)) w.fixtures = ["all"];
  if (type === "colour" || type === "flash") w.colour = Object.keys(colours)[0] || "white";
  if (type === "effect") w.scene = Object.keys(live.cat.scenes)[0];
  if (type === "go") w.show = Object.keys(live.cat.shows)[0];
  if (type === "fader") w.target = "grand";
  if (type === "haze") w.action = "boost";
  if (type === "flashfx") w.action = "blinder";
  if (type === "midi") { w.mode = "held"; w.midi = [newMessage(w)]; }
  p.widgets.push(w);
  renderEditor();
}

export function init() {
  $("#panel-pick").onchange = (e) => { panelKey = e.target.value; renderPlay(); if (file) renderEditor(); };
  $("#override-release").onclick = () => cmd("release_all", { fade_s: 0.5 });
  $("#override-edit").onchange = async (e) => {
    $("#override-editor").classList.toggle("hidden", !e.target.checked);
    if (e.target.checked) await openEditor();
  };
  $("#widget-type").replaceChildren(...TYPES.map((x) => el("option", { value: x }, t("override.type_" + x))));
  $("#widget-add").onclick = () => (panel() ? newWidget($("#widget-type").value) : toast(t("override.make_panel_first"), true));
  $("#panel-new").onclick = () => {
    const key = ($("#panel-key").value || "").toLowerCase().replace(/[^a-z0-9_-]+/g, "_") || `panel${Object.keys(file.panels).length + 1}`;
    if (file.panels[key]) return toast(t("override.panel_exists", { key }), true);
    file.panels[key] = { name: $("#panel-name").value || key, widgets: [] };
    panelKey = key;
    renderEditor();
  };
  $("#panel-del").onclick = () => {
    if (!panelKey || !confirm(t("override.confirm_delete", { name: panel().name || panelKey }))) return;
    delete file.panels[panelKey];
    panelKey = Object.keys(file.panels)[0] || null;
    renderEditor();
  };
  $("#panel-name").oninput = (e) => { if (panel()) { panel().name = e.target.value; dirty(); } };
  $("#panel-fade").onchange = (e) => {
    if (!panel()) return;
    if (e.target.value === "") delete panel().release_fade_s;
    else panel().release_fade_s = +e.target.value;
    dirty();
  };
  $("#panels-save").onclick = async () => {
    if (await attempt(() => api("PUT", "/api/store/panels", { data: file }), t("override.saved"))) {
      saved = JSON.stringify(file);
      await refreshCatalogue();
      renderEditor();
    }
  };
  const list = el("datalist", { id: "override-groups" });
  document.body.append(list);
  onCatalogue((cat) => {
    list.replaceChildren(...["all", ...Object.keys(cat.groups), ...cat.fixtures.map((f) => f.id)].map((v) => el("option", { value: v })));
    renderPlay();
  });
  onState(renderHeld);
  onShow("override", renderPlay);
  onShow("override", () => live.state && renderHeld(live.state));
}
