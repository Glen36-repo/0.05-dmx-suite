// v21: pick a stored MIDI out message by name (gear → message), for the Override MIDI editor and Send MIDI rows.
// A part {send: "hx.blink"} is a gear message; the gear list comes from /api/midi_out (cached, refreshed on demand).
import { get } from "./api.js";
import { el } from "./dom.js";
import { t } from "./i18n.js";

let gear = null; // [{id, name, messages: [{id, name}]}]

export async function loadGear(force = false) {
  if (gear && !force) return gear;
  const v = await get("/api/midi_out").catch(() => null);
  gear = v?.gear || [];
  return gear;
}

export const haveGear = () => !!gear?.length;

// the label for a part {send: "hx.blink"}: "HX Stomp: 02C Blink Bass"
export function sendLabel(ref) {
  const [gid, mid] = String(ref || "").split(".");
  const g = (gear || []).find((x) => x.id === gid);
  const m = g?.messages.find((x) => x.id === mid);
  return g && m ? `${g.name}: ${m.name}` : ref;
}

// two selects that set part.send = "gear.message"; onChange after each pick
export function gearPicker(part, onChange = () => {}) {
  const list = gear || [];
  let [gid, mid] = String(part.send || "").split(".");
  if (!list.some((g) => g.id === gid)) gid = list[0]?.id || "";
  const g = list.find((x) => x.id === gid);
  if (g && !g.messages.some((m) => m.id === mid)) mid = g.messages[0]?.id || "";
  if (gid && mid) part.send = `${gid}.${mid}`;
  const box = el("span", { class: "row gear-pick" });
  const draw = () => {
    const cur = list.find((x) => x.id === gid);
    box.replaceChildren(
      el("select", { "data-key": "gear", "aria-label": t("midiout.gear"), onchange: (e) => {
        gid = e.target.value;
        mid = list.find((x) => x.id === gid)?.messages[0]?.id || "";
        part.send = gid && mid ? `${gid}.${mid}` : "";
        draw();
        onChange();
      } }, ...(list.length ? list.map((x) => el("option", { value: x.id, selected: x.id === gid || undefined }, x.name))
        : [el("option", { value: "" }, t("midiout.no_gear"))])),
      el("select", { "data-key": "message", "aria-label": t("midiout.message"), onchange: (e) => {
        mid = e.target.value;
        part.send = `${gid}.${mid}`;
        onChange();
      } }, ...(cur?.messages.length ? cur.messages.map((m) => el("option", { value: m.id, selected: m.id === mid || undefined }, m.name))
        : [el("option", { value: "" }, t("midiout.no_messages"))])));
  };
  draw();
  return box;
}
