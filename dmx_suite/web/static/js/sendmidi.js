// v18 Send MIDI: the rows editor for the Does item `send_midi` (one row per message: Type, Port, Ch, Number,
// Value or "pass" (the incoming velocity / value), Delay after the press), with + Add, ✕, drag to reorder and Test.
// Edits entry.params.messages in place; the Does picker saves when it closes.
import { api, attempt, get } from "./api.js";
import { el } from "./dom.js";
import { gearPicker, loadGear, sendLabel } from "./gearpick.js";
import { t } from "./i18n.js";
import { live } from "./state.js";

let ports = []; // [{alias, name, connected}] from the rig's MIDI outputs

export async function loadPorts() {
  const [st] = await Promise.all([get("/api/monitor/status").catch(() => null), loadGear(true)]);
  ports = st?.midi_out_ports || [];
}

// the tile's "does" line: Send MIDI ×3 → HX
export function sendMidiSummary(params) {
  const msgs = params?.messages || [];
  const names = [...new Set(msgs.map((m) => (m.send ? sendLabel(m.send).split(":")[0] : m.port)).filter(Boolean))]; // v21: gear name
  return t("does.send_midi_summary", { n: msgs.length, ports: names.join(", ") || "—" });
}

const newMessage = () => ({ type: "cc", port: ports[0]?.alias || "", channel: 1, number: 40, value: 127 });

export function sendMidiRows(entry) {
  entry.params.messages ||= [newMessage()];
  const box = el("div", { class: "send-midi" });
  let dragFrom = null;
  const num = (m, key, lo, hi, label) => el("input", { type: "number", class: "num mini", min: lo, max: hi, step: 1, value: m[key] ?? "",
    "aria-label": label, title: label, "data-key": key, onchange: (e) => { if (e.target.value === "") delete m[key]; else m[key] = Math.round(+e.target.value); } });
  const draw = () => {
    const list = entry.params.messages;
    const typeSel = (m) => el("select", { "data-key": "type", "aria-label": t("sendmidi.type"), onchange: (e) => {
      const v = e.target.value;
      if (v === "send") { for (const k of Object.keys(m)) if (k !== "delay_ms") delete m[k]; m.send = ""; draw(); return; }
      if (m.send !== undefined) { delete m.send; Object.assign(m, { port: ports[0]?.alias || "", channel: 1, number: 0 }); }
      m.type = v;
      if (m.type === "pc") { delete m.value; delete m.off; } else if (m.value === undefined) m.value = m.type === "note" ? 100 : 127;
      if (m.type !== "cc") delete m.off;
      draw();
    } }, ...["note", "cc", "pc", "send"].map((k) => el("option", { value: k, selected: (m.send !== undefined ? "send" : m.type) === k || undefined },
      t(k === "send" ? "override.midi_send" : "override.midi_" + k))));
    box.replaceChildren(...list.map((m, i) => {
      if (m.send !== undefined) { // v21: a stored gear message (+ its delay)
        return el("div", { class: "send-midi-row", "data-row": i },
          el("span", { class: "drag-handle", text: "⋮⋮" }), typeSel(m), gearPicker(m),
          el("label", { class: "field-inline" }, el("span", { class: "muted", text: t("sendmidi.delay") }), num(m, "delay_ms", 0, 2000, t("sendmidi.delay"))),
          el("button", { type: "button", class: "mini danger-text", "aria-label": t("midi.remove"), onclick: () => { list.splice(i, 1); draw(); } }, "✕"));
      }
      const portOpts = ports.map((p) => p.alias);
      if (m.port && !portOpts.includes(m.port)) portOpts.push(m.port);
      const value = m.type === "pc" ? "" : el("span", { class: "row" },
        m.value === "pass" ? el("span", { class: "chip", text: t("sendmidi.pass") }) : num(m, "value", 0, 127, t(m.type === "note" ? "override.midi_velocity" : "override.midi_on")),
        el("label", { class: "check", title: t("sendmidi.pass_tip") }, el("input", { type: "checkbox", "data-pass": i, checked: m.value === "pass" || undefined,
          onchange: (e) => { m.value = e.target.checked ? "pass" : m.type === "note" ? 100 : 127; draw(); } }), t("sendmidi.pass")));
      const row = el("div", { class: "send-midi-row", "data-row": i, draggable: "true" },
        el("span", { class: "drag-handle", title: t("sendmidi.drag"), text: "⋮⋮" }),
        typeSel(m),
        el("select", { "data-key": "port", "aria-label": t("override.midi_port"), onchange: (e) => { m.port = e.target.value; } },
          ...(portOpts.length ? [] : [el("option", { value: "" }, t("sendmidi.no_ports"))]),
          ...portOpts.map((p) => el("option", { value: p, selected: p === m.port || undefined }, p))),
        num(m, "channel", 1, 16, t("override.midi_channel")),
        num(m, "number", 0, 127, t(m.type === "note" ? "override.midi_note" : m.type === "pc" ? "override.midi_program" : "override.midi_controller")),
        value,
        el("label", { class: "field-inline" }, el("span", { class: "muted", text: t("sendmidi.delay") }), num(m, "delay_ms", 0, 2000, t("sendmidi.delay"))),
        el("button", { type: "button", class: "mini danger-text", "aria-label": t("midi.remove"), onclick: () => { list.splice(i, 1); draw(); } }, "✕"));
      row.addEventListener("dragstart", (e) => { dragFrom = i; e.dataTransfer?.setData("text/plain", String(i)); });
      row.addEventListener("dragover", (e) => { if (dragFrom !== null) e.preventDefault(); });
      row.addEventListener("drop", (e) => {
        e.preventDefault();
        if (dragFrom === null || dragFrom === i) return;
        list.splice(i, 0, ...list.splice(dragFrom, 1));
        dragFrom = null;
        draw();
      });
      return row;
    }), el("div", { class: "row" },
      el("button", { type: "button", class: "mini", "data-act": "add-msg", disabled: list.length >= 16 || undefined,
        onclick: () => { list.push(newMessage()); draw(); } }, t("sendmidi.add")),
      el("button", { type: "button", class: "mini", "data-act": "test-msgs", disabled: live.state?.gig_lock || undefined,
        onclick: () => attempt(() => api("POST", "/api/midi/send_test", { messages: list }), t("sendmidi.test_sent")) }, t("sendmidi.test"))));
  };
  const fill = () => { for (const m of entry.params.messages) if (m.send === undefined && !m.port && ports[0]) m.port = ports[0].alias; draw(); };
  if (!ports.length) loadPorts().then(fill);
  fill();
  return box;
}
