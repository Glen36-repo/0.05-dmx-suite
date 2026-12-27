// Setup page: find a light, channel tester, devices, nodes, addresses, theme, update check.
import { api, attempt, cmd, get, toast } from "../api.js";
import { $, $$, applyMotion, busy, el, remember, setOptions } from "../dom.js";
import { t } from "../i18n.js";
import { onLeave, onShow } from "../nav.js";
import { live, onCatalogue, onState } from "../state.js";
import { askUnsaved } from "./files.js";

// ---------------------------------------------------------------- updates

let updateSig = "";
function renderUpdate(u) {
  const sig = JSON.stringify(u ?? null);
  if (sig === updateSig) return;
  updateSig = sig;
  const v = u?.latest, ready = u?.can_install && u.state === "idle";
  for (const b of [$("#update-chip"), $("#update-install")]) {
    b.classList.toggle("hidden", !ready);
    b.textContent = v ? t("setup.update_to", { v }) : "";
    b.onclick = installUpdate;
  }
  const says = u?.error || (u?.state === "downloading" ? t("setup.update_downloading", { v }) : u?.state === "installing" ? t("setup.update_installing") : "");
  if (!says) return;
  toast(says, !!u.error);
  $("#update-result").textContent = says;
}
onState((s) => renderUpdate(s.update));

async function installUpdate() {
  if (!confirm(t("setup.update_confirm", { v: live.state.update.latest }))) return;
  const unsaved = await askUnsaved();
  if (unsaved) attempt(() => api("POST", "/api/update/install", unsaved));
}

// ---------------------------------------------------------------- devices plugged in (v4)

let foundKey = "";

// #71: a field changed on screen but not saved yet (an alias typed, a universe picked): its row isn't redrawn
const fieldValue = (x) => (x.type === "checkbox" ? String(x.checked) : x.value);
const unsavedFields = (box) => [...box.querySelectorAll("[data-saved]")].some((x) => fieldValue(x) !== x.dataset.saved);
const markSaved = (...xs) => xs.forEach((x) => { x.dataset.saved = fieldValue(x); });

export async function loadFound(force = false) {
  let v;
  try { v = await get("/api/devices/list"); } catch { return; }
  // #71: keyed on the device list only; node telemetry in the same answer changes every poll
  const key = JSON.stringify([v.scanning, v.devices, v.missing]);
  if (key === foundKey && !force) return;
  const box = $("#found");
  if (busy(box) || busy($("#found-missing")) || unsavedFields(box)) return; // in use: the next poll redraws
  foundKey = key;
  const useCell = (d) => {
    if (d.kind === "serial") {
      return el("select", { "data-use": d.id },
        el("option", { value: "", selected: !d.use }, t("setup.use_none")),
        ...[...Array(16).keys()].map((u) => el("option", { value: u, selected: d.use?.universe === u }, t("setup.use_universe", { u }))));
    }
    return el("label", { class: "check" }, el("input", { type: "checkbox", "data-use": d.id, checked: !!d.use }),
      t(d.kind === "midi_in" ? "setup.use_midi_in" : "setup.use_midi_out"));
  };
  box.replaceChildren(...(v.scanning ? v.devices : []).map((d) => {
    const alias = el("input", { value: d.alias || "", placeholder: d.name, "data-alias": d.id, class: "mini" });
    const use = useCell(d);
    const useField = use.tagName === "SELECT" ? use : use.querySelector("input");
    markSaved(alias, useField);
    const save = el("button", { class: "mini", onclick: async () => {
      const body = { id: d.id, alias: alias.value.trim() || null };
      if (d.kind === "serial") { body.use = use.value !== ""; if (body.use) body.universe = +use.value; }
      else body.use = useField.checked;
      if (await attempt(() => api("POST", "/api/devices/set", body), t("setup.device_saved", { name: body.alias || d.name }))) {
        markSaved(alias, useField);
        alias.blur();
        loadFound(true);
      }
    } }, t("common.save"));
    // v18: Send test on a MIDI out (note on now, off 300 ms later; channel / note editable)
    const test = d.kind === "midi_out" ? (() => {
      const ch = el("input", { type: "number", class: "num mini", min: 1, max: 16, value: 1, "aria-label": t("setup.test_channel"), title: t("setup.test_channel") });
      const note = el("input", { type: "number", class: "num mini", min: 0, max: 127, value: 60, "aria-label": t("setup.test_note"), title: t("setup.test_note") });
      return el("span", { class: "row" }, ch, note, el("button", { class: "mini", "data-send-test": d.id, onclick: () => attempt(
        () => api("POST", "/api/monitor/send", { port: d.port, type: "note_on", channel: +ch.value || 1, number: +note.value || 0, value: 100 }),
        (r) => t("setup.test_sent", { port: r.port })) }, t("setup.send_test")));
    })() : "";
    return el("tr", { "data-device": d.id },
      el("td", { text: d.name, title: [d.product, d.manufacturer, d.vid_pid, d.port].filter(Boolean).join(" · ") }),
      el("td", { class: "muted", text: d.id + (d.stable ? "" : ` (${t("setup.unstable")})`) }),
      el("td", {}, alias), el("td", {}, use), el("td", {}, save, test));
  }));
  if (!v.scanning) box.replaceChildren(el("tr", {}, el("td", { colspan: 5, class: "muted", text: t("setup.no_scan") })));
  // a missing device: pick a plugged-in one of the same sort to take over (works under gig lock)
  const sameSort = (m) => v.devices.filter((d) => (m.midi_in ? d.kind === "midi_in" : m.midi_out ? d.kind === "midi_out" : d.kind === "serial"));
  $("#found-missing").replaceChildren(...v.missing.map((m) => {
    const pick = el("select", { "data-replace": m.device }, el("option", { value: "" }, t("setup.use_instead")),
      ...sameSort(m).map((d) => el("option", { value: d.id }, d.alias ? `${d.alias} (${d.name})` : d.name)));
    pick.onchange = async () => {
      if (pick.value && await attempt(() => api("POST", "/api/devices/replace", { missing: m.device, use: pick.value }),
        t("setup.replaced_device", { name: m.alias || m.label }))) loadFound(true);
    };
    return el("li", { "data-missing": m.device }, t("setup.missing", { name: m.alias || m.label, label: m.label }), " ", pick);
  }));
}

// v19: a board needs no setup; its name is optional (the MAC end until named), a receiver's universe a picker
const macEnd = (mac) => (mac || "").slice(-5);
const assign = (n, name, universe) => {
  toast(t("setup.naming"));
  return attempt(() => api("POST", "/api/nodes/assign", { mac: n.mac, name, universe }),
    (r) => t(r.confirmed ? "setup.named" : "setup.named_unconfirmed", { name: name || macEnd(n.mac) }));
};
function renameNode(n) {
  const name = prompt(t("setup.node_name_prompt", { mac: n.mac }), n.name || "");
  if (name !== null) assign(n, name.trim(), n.universe ?? 0);
}
function receiverUniverse(n) {
  return el("select", { "data-universe": n.mac, "aria-label": t("setup.col_universe"), onchange: (e) => assign(n, n.name || "", +e.target.value) },
    ...[...Array(16).keys()].map((u) => el("option", { value: u, selected: (n.universe ?? 0) === u || undefined }, t("setup.use_universe", { u }))));
}
const forgetNode = (n) => confirm(t("setup.forget_confirm", { name: n.name || n.mac }))
  && attempt(() => api("POST", "/api/nodes/forget", { mac: n.mac }), t("setup.forgotten", { name: n.name || n.mac }));

// v18: where a MIDI node's DIN OUT takes MIDI from (the laptop through the node, the other MIDI nodes, both, off)
function dinOut(n) {
  const old = n.din_out == null; // firmware 0.3: only plays the other MIDI nodes
  const sel = el("select", { "data-din-out": n.mac, disabled: old || undefined, "aria-label": t("setup.din_out"),
    title: old ? t("setup.din_out_old") : t("setup.din_out_counts", { sent: n.midi_out_sent ?? 0, dropped: n.midi_out_dropped ?? 0 }),
    onchange: () => attempt(() => api("POST", "/api/devices/set", { id: `node:${n.mac}`, din_out: sel.value }), t("setup.din_out_saved", { name: n.name || n.mac })) },
  ...["both", "laptop", "nodes", "off"].map((x) => el("option", { value: x, selected: x === (n.rig_din_out || "both") || undefined }, t("setup.din_" + x))));
  return sel;
}

// a dead node or receiver, and a spare switched on: the spare takes its name and universe
async function replaceNode(n, spares) {
  const pick = spares.length === 1 ? spares[0].mac : prompt(t("setup.replace_pick", { macs: spares.map((s) => s.mac).join(", ") }), spares[0].mac);
  if (!pick || !confirm(t("setup.replace_confirm", { name: n.name, mac: pick }))) return;
  toast(t("setup.naming"));
  attempt(() => api("POST", "/api/nodes/replace", { old: n.mac, new: pick }),
    (r) => t(r.confirmed ? "setup.replaced" : "setup.replaced_unconfirmed", { name: r.name }));
}

function render(s) {
  if (!$("#page-setup").classList.contains("on")) return; // v23: no DOM work for a hidden page (state comes 10x a second)
  const mo = $("#node-midi-out"); // v19: until a change is saved, the state that arrives is the old one
  const on = s.node_midi_out !== false;
  if (mo.dataset.want === undefined || mo.dataset.want === String(on)) {
    delete mo.dataset.want;
    mo.checked = on;
  }
  mo.disabled = !!s.gig_lock;
  $$("#find [data-find]").forEach((b) => b.classList.toggle("sel", s.setup.find === b.dataset.find));
  const devices = $("#devices");
  const devKey = JSON.stringify(s.devices.map((d) => [d.name, d.kind, d.state, d.detail]));
  if (devices.dataset.key !== devKey) { // v23: rebuilt only when a row changes
    devices.dataset.key = devKey;
    devices.replaceChildren(...s.devices.map((d) => el("tr", {},
      el("td", { text: d.name }), el("td", { text: d.kind }),
      el("td", {}, el("span", { class: "dot inline " + d.state }), d.state), el("td", { text: d.detail }))));
  }
  // #71: rows are rebuilt only when their structure changes (and never while a picker in them is in use); live
  // telemetry (state, signal, DIN OUT counts) is patched into the cells in place
  const spares = s.nodes.filter((n) => n.mac && n.state !== "offline" && !n.name); // switched on, not named yet
  const key = JSON.stringify([s.node_setup?.at, s.nodes.map((n) => [n.mac, n.name, n.type, n.fw, n.state === "offline", n.driver?.driver,
    n.mac ? null : n.state, n.din_out == null, n.rig_din_out, n.universe, n.remembered, n.unsaved, n.on_usb, n.old_fw]),
  spares.length, !!s.gig_lock]);
  const nodes = $("#nodes");
  if (nodes.dataset.key !== key && !busy(nodes)) {
    nodes.dataset.key = key;
    drawNodes(s, nodes, spares);
  }
  for (const n of s.nodes) if (n.mac) patchNode(nodes.querySelector(`tr[data-node="${CSS.escape(n.mac)}"]`), n);
  const setup = s.node_setup || {};
  $("#node-setup").textContent = setup.at ? t("setup.node_setup", { fw: setup.fw || "?", n: Object.keys(setup.fallbacks || {}).length }) : "";
}

const stateDot = (n) => "dot inline " + (n.state === "offline" ? "bad" : ["weak", "late"].includes(n.state) ? "warn" : "ok");
const signal = (n) => (n.rssi != null ? n.rssi + " dBm" : "-") + (n.loss_pct != null ? ` · ${n.loss_pct}%` : "");

// #71: the live cells of a node row, in place (the row and its pickers stay)
function patchNode(tr, n) {
  if (!tr) return;
  const st = tr.querySelector("[data-cell=state]");
  if (st) {
    const dot = st.querySelector(".dot");
    if (dot && dot.className !== stateDot(n)) dot.className = stateDot(n);
    if (st.lastChild?.nodeType === Node.TEXT_NODE && st.lastChild.textContent !== n.state) st.lastChild.textContent = n.state;
    st.title = n.state === "late" ? t("setup.node_late_tip") : "";
  }
  const sig = tr.querySelector("[data-cell=signal]");
  if (sig && sig.textContent !== signal(n)) sig.textContent = signal(n);
  const din = tr.querySelector("[data-din-out]");
  if (din && n.din_out != null) {
    const tip = t("setup.din_out_counts", { sent: n.midi_out_sent ?? 0, dropped: n.midi_out_dropped ?? 0 });
    if (din.title !== tip) din.title = tip;
  }
}

function drawNodes(s, nodes, spares) {
  // redraw-ok: render() calls it only when busy(#nodes) is false (#71)
  const chip = (cls, text, title) => el("span", { class: `chip ${cls}`, text, title: title || "" });
  nodes.replaceChildren(...s.nodes.map((n) => {
    if (!n.mac) { // an interface the old way (a rig `driver: node` entry with no answer yet, Art-Net ...)
      return el("tr", {}, el("td", { text: n.name }), el("td", { text: n.driver?.driver || "" }), el("td", { colspan: 5, text: n.state }));
    }
    const type = (n.type || "").toLowerCase();
    return el("tr", { "data-node": n.mac },
      el("td", { title: n.mac },
        n.name ? el("b", { text: n.name }) : el("span", { class: "muted", text: macEnd(n.mac) }), " ",
        n.on_usb ? chip("", t("setup.on_usb"), t("setup.radio_node_on_usb", { name: n.name || n.mac })) : "",
        n.unsaved ? chip("warn", t("setup.not_saved"), t("setup.not_saved_tip")) : "",
        n.old_fw ? chip("warn", t("setup.update_fw"), t("setup.update_fw_tip")) : ""),
      el("td", { text: type ? t("setup.type_" + type) : "-" }),
      el("td", { text: n.fw || "-" }),
      el("td", { "data-cell": "state", title: n.state === "late" ? t("setup.node_late_tip") : "" }, // v23: late = 3 missed beats, amber
        el("span", { class: stateDot(n) }), n.state),
      el("td", { "data-cell": "signal", text: signal(n) }),
      el("td", {}, type === "dmx_rx" ? receiverUniverse(n) : type === "midi" ? dinOut(n) : type === "dmx_tx" ? `U${n.universe ?? 0}` : ""),
      el("td", { class: "tools" },
        el("button", { class: "mini", onclick: () => attempt(() => api("POST", "/api/nodes/identify", { mac: n.mac }), t("setup.identifying", { name: n.name || macEnd(n.mac) })) }, t("setup.identify")),
        el("button", { class: "mini", "data-rename": n.mac, onclick: () => renameNode(n) }, t("setup.rename")),
        n.state === "offline" && spares.length ? el("button", { class: "mini", onclick: () => replaceNode(n, spares) }, t("setup.replace")) : "",
        n.remembered || n.state === "offline" ? el("button", { class: "mini danger-text", "data-forget": n.mac, disabled: s.gig_lock || undefined,
          title: s.gig_lock ? t("setup.forget_locked") : "", onclick: () => forgetNode(n) }, t("setup.forget")) : ""));
  }));
}

function initNodeMidiOut() { // v19: laptop MIDI out to the nodes on / off
  const mo = $("#node-midi-out");
  mo.onchange = async () => {
    mo.dataset.want = String(mo.checked);
    if (!await attempt(() => api("POST", "/api/nodes/midi_out", { on: mo.checked }), t(mo.checked ? "setup.node_midi_out_on" : "setup.node_midi_out_off"))) delete mo.dataset.want;
  };
}

// ---------------------------------------------------------------- access (PIN, phones)

let access = null;

function renderAccess(a) {
  access = a;
  const bits = [t(a.pin_set ? "access.pin_is_set" : "access.no_pin"), t(a.lan ? "access.lan_on" : "access.lan_off")];
  if (a.sessions) bits.push(t("access.sessions", { n: a.sessions }));
  $("#access-state").textContent = bits.join(" · ");
  $("#pin-old").classList.toggle("hidden", !a.pin_set);
  $("#pin-clear").classList.toggle("hidden", !a.pin_set);
  $("#access-lan").checked = a.lan;
  $("#access-lan").disabled = !a.pin_set || !a.local;
  $("#access-local").checked = a.pin_local;
  $("#access-local").disabled = !a.pin_set || !a.local;
  $("#access-hours").value = a.session_hours;
  for (const id of ["#pin-old", "#pin-new", "#pin-set", "#pin-clear", "#access-hours"]) $(id).disabled = !a.local;
  $("#lan-info").classList.toggle("hidden", !a.lan);
  const qr = $("#lan-qr");
  qr.replaceChildren();
  if (a.qr) qr.append(new DOMParser().parseFromString(a.qr, "image/svg+xml").documentElement);
  $("#lan-urls").replaceChildren(...a.urls.map((u) => el("li", {}, el("code", { text: u }))));
  $("#logout").classList.toggle("hidden", a.local && !a.pin_local);
}

async function loadAccess() {
  const a = await get("/api/access");
  if (!a.error) renderAccess(a);
}

async function changeAccess(body, ok) {
  const r = await attempt(() => api("POST", "/api/access", body), ok);
  if (r) renderAccess(r);
  else loadAccess();
  return r;
}

async function loadAddresses() {
  const a = await get("/api/addresses");
  $("#addr").replaceChildren(...a.rows.map((r) => el("tr", {},
    el("td", { text: r.id }), el("td", { text: r.type }), el("td", { text: r.universe }), el("td", { text: r.start }), el("td", { text: r.end }),
    el("td", { text: r.in_rig ? t("common.yes") : "-" }), el("td", { text: r.verified ? t("common.yes") : t("setup.not_checked") }))));
  $("#addrnotes").textContent = a.notes.join(" · ");
}

async function loadThemes() {
  const s = await get("/api/settings");
  $("#theme").replaceChildren(...Object.entries(s.themes).map(([k, v]) =>
    el("option", { value: k, selected: k === s.settings.theme }, v.name)));
  $("#density").value = s.settings.density || "compact";
  $("#startup").value = s.settings.startup || "autopilot_low";
  $("#motion").value = remember.get("motion", "auto");
}

export function init() {
  initNodeMidiOut();
  const chan = $("#chan"), val = $("#chanval");
  val.addEventListener("input", () => {
    $("#chanshow").textContent = val.value;
    if (chan.value) cmd("chan", { channel: +chan.value, value: +val.value, universe: +$("#chanuni").value });
  });
  $("#chan-off").onclick = () => chan.value && cmd("chan", { channel: +chan.value, value: null, universe: +$("#chanuni").value });
  $("#startup").onchange = (e) => attempt(() => api("POST", "/api/settings", { startup: e.target.value }), t("setup.startup_set"));
  $("#theme").onchange = async (e) => {
    if (await attempt(() => api("POST", "/api/settings", { theme: e.target.value }))) location.reload();
  };
  $("#density").onchange = async (e) => {
    const d = e.target.value;
    if (await attempt(() => api("POST", "/api/settings", { density: d }))) {
      document.body.classList.remove("density-compact", "density-comfortable");
      document.body.classList.add(`density-${d}`);
    }
  };
  $("#motion").onchange = (e) => { remember.set("motion", e.target.value); applyMotion(e.target.value); };
  $("#update-check").onclick = async () => {
    $("#update-result").textContent = t("setup.checking");
    const r = await get("/api/update");
    const out = $("#update-result");
    updateSig = ""; // draw what it found with the next state
    out.replaceChildren(r.message);
    if (r.newer && r.url) out.append(" ", el("a", { href: r.url, target: "_blank", rel: "noopener" }, t("setup.release_page")));
  };
  onCatalogue((cat) => $("#find").replaceChildren(...cat.fixtures.filter((x) => x.kind !== "haze").map((x) =>
    el("button", { "data-find": x.id, onclick: () => cmd("find", { fixture: live.state.setup.find === x.id ? null : x.id }) }, x.id))));
  $("#pin-set").onclick = async () => {
    const r = await changeAccess({ action: "set_pin", pin: $("#pin-new").value, old: $("#pin-old").value }, t("access.pin_saved"));
    if (r) $("#pin-new").value = $("#pin-old").value = "";
  };
  $("#pin-clear").onclick = async () => {
    if (!confirm(t("access.confirm_clear"))) return;
    const r = await changeAccess({ action: "clear_pin", old: $("#pin-old").value }, t("access.pin_removed"));
    if (r) $("#pin-old").value = "";
  };
  $("#access-lan").onchange = (e) => changeAccess({ action: "configure", lan: e.target.checked }, t(e.target.checked ? "access.lan_on" : "access.lan_off"));
  $("#access-local").onchange = (e) => changeAccess({ action: "configure", pin_local: e.target.checked });
  $("#access-hours").onchange = (e) => changeAccess({ action: "configure", session_hours: +e.target.value });
  $("#logout").onclick = async () => {
    await fetch("/api/logout", { method: "POST" });
    location.replace("/login");
  };
  $("#radio-move").onclick = async () => {
    const ch = +$("#radio-channel").value;
    if (!ch || !confirm(t("setup.radio_confirm", { ch }))) return;
    attempt(() => api("POST", "/api/nodes/channel", { channel: ch }), t("setup.radio_moved", { ch }));
  };
  $("#node-resend").onclick = () => attempt(() => api("POST", "/api/nodes/setup", {}), (r) => t("setup.node_setup", { fw: r.fw || "?", n: Object.keys(r.fallbacks || {}).length }));
  onState(render);
  let foundTimer = null;
  onShow("setup", () => {
    loadAddresses(); loadThemes(); loadAccess(); loadFound();
    if (live.state) render(live.state);
    clearInterval(foundTimer);
    foundTimer = setInterval(loadFound, 2000); // plug / unplug shows up
  });
  onLeave("setup", () => clearInterval(foundTimer));
}
