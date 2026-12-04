// MIDI page › Seen (v12): one row for every distinct MIDI / OSC message ever heard - device, type, channel, number,
// first / last seen, hits, last value and what it's mapped to - grouped and colour-coded. Tag a row (name, role,
// map it to an action in one step), put rows in a group, clear rows (never a mapping), filter and sort. Groups have
// a colour and auto-group rules; the colour shows on the Drum page and in the MIDI monitor too. Under gig lock the
// list keeps counting but can't be changed.
import { api, attempt, get, toast } from "../api.js";
import { $, el, remember } from "../dom.js";
import { t } from "../i18n.js";
import { onLeave, onShow } from "../nav.js";
import { live } from "../state.js";

let view = null;
let timer = null;
let lastSeen = {}; // row id -> last time drawn (a row that moved on flashes)
const chosen = new Set(); // rows ticked for Set group
let tagging = null; // row id with the Tag form open
let editingGroup = null; // group id with its editor open
const folded = new Set(remember.get("seen.folded", [])); // v12.1: collapsed group headers (this browser)
const TYPES = ["note", "control_change", "program_change", "osc"];

const filters = () => ({
  device: $("#seen-device").value.trim(), channel: $("#seen-channel").value, type: $("#seen-type").value,
  group: $("#seen-group").value, state: $("#seen-state").value, sort: $("#seen-sort").value,
});

async function poll() {
  const q = new URLSearchParams(Object.entries(filters()).filter(([, v]) => v));
  const v = await get("/api/midi/seen?" + q).catch(() => null);
  if (!v) return;
  view = v;
  if (!tagging && !editingGroup) draw(); // a form is open: don't redraw under the typing
}

const ago = (ts) => {
  const s = Math.max(0, Date.now() / 1000 - ts);
  return s < 60 ? `${Math.round(s)} s` : s < 3600 ? `${Math.round(s / 60)} min` : `${Math.round(s / 3600)} h`;
};
const what = (r) => (r.type === "osc" ? `OSC ${r.address}` : `${t("seen.type_" + r.type)} ${r.number}${r.note ? " " + r.note : ""}`);

async function act(body, ok) {
  const r = await attempt(() => api("POST", "/api/midi/seen", body), ok);
  if (r) poll();
  return r;
}

function tagForm(r) {
  const name = el("input", { id: "seen-tag-name", value: r.tag?.name || "", placeholder: t("seen.tag_name"), "aria-label": t("seen.tag_name"), maxlength: 40 });
  // v12.1: the roles the save accepts, from the server (one list); a CC-only role only for a CC / OSC row
  const cc = r.type === "control_change" || r.type === "osc";
  const roles = ["", ...(view.roles || []).filter((x) => cc || !(view.cc_roles || []).includes(x))];
  const role = el("select", { id: "seen-tag-role", "aria-label": t("seen.role") }, ...roles.map((x) => el("option", { value: x, selected: x === (r.tag?.role || "") || undefined },
    x ? t("seen.role_" + x) : t("seen.role_none"))));
  const a = live.cat?.actions || [];
  const actions = (Array.isArray(a) ? [...a] : Object.keys(a)).sort();
  const map = el("select", { id: "seen-tag-map", "aria-label": t("seen.map") }, el("option", { value: "" }, t("seen.map_none")), ...actions.map((a) => el("option", { value: a }, a)));
  const group = el("select", { id: "seen-tag-group", "aria-label": t("seen.group_tip") }, el("option", { value: "" }, t("seen.group_rules")),
    ...Object.values(view.groups).filter((g) => g.id !== "unknown").map((g) => el("option", { value: g.id, selected: (r.hand && g.id === r.group) || undefined }, g.name)));
  return el("div", { class: "row wrap seen-tag" }, name, role, map, group,
    el("button", { class: "primary", id: "seen-tag-save", onclick: async () => {
      tagging = null;
      await act({ action: "tag", id: r.id, name: name.value, role: role.value, map: map.value, group: group.value }, t("seen.tagged"));
    } }, t("seen.tag_save")),
    el("button", { onclick: () => { tagging = null; draw(); } }, t("seen.cancel")));
}

// v21: "Save as output message": the row's message stored on a MIDI out gear (picked by number from a prompt)
async function saveAsOutput(r) {
  const v = await get("/api/midi_out").catch(() => null);
  const gear = v?.gear || [];
  if (!gear.length) return toast(t("seen.save_out_no_gear"), true);
  const pick = gear.length === 1 ? gear[0] : gear[(+prompt(t("seen.save_out_pick", { list: gear.map((g, i) => `${i + 1}. ${g.name}`).join("\n") })) || 0) - 1];
  if (!pick) return;
  const name = (prompt(t("seen.save_out_name"), r.tag?.name || what(r)) || "").trim();
  if (!name) return;
  const id = name.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 40) || "message";
  await attempt(() => api("POST", "/api/midi_out", { action: "from_seen", id: r.id, gear: pick.id, message: id, name }), t("seen.save_out_done", { gear: pick.name, name }));
}

function rowEl(r, locked) {
  const flash = lastSeen[r.id] !== undefined && lastSeen[r.id] !== r.last;
  lastSeen[r.id] = r.last;
  const tr = el("div", { class: "seen-row" + (flash ? " hit" : ""), "data-row": r.id, style: `box-shadow: inset 4px 0 0 ${r.colour}` },
    el("input", { type: "checkbox", class: "seen-pick", "aria-label": t("seen.pick", { what: what(r) }), checked: chosen.has(r.id) || undefined, disabled: locked || undefined,
      onchange: (e) => { if (e.target.checked) chosen.add(r.id); else chosen.delete(r.id); } }),
    el("span", { class: "seen-what" }, el("b", { text: what(r) }), el("span", { class: "muted", text: ` ${r.port} · ch ${r.channel}` })),
    el("span", { class: "seen-tag-chip", text: r.tag?.name ? `${r.tag.name}${r.tag.role ? " · " + r.tag.role : ""}` : "" }),
    el("span", { class: r.mapped ? "seen-to" : "seen-to unmapped", text: r.mapped ? (r.names || r.to) : t("seen.unmapped"),
      title: r.mapped ? r.to : "" }),
    el("span", { class: "muted seen-num", text: t("seen.hits", { n: r.count, v: r.value }) }),
    el("span", { class: "muted", text: t("seen.last", { ago: ago(r.last) }), title: t("seen.first", { at: new Date(r.first * 1000).toLocaleString("en-AU") }) }),
    el("button", { class: "mini", "data-tag": r.id, disabled: locked || undefined, onclick: () => { tagging = r.id; draw(); } }, t("seen.tag")),
    ...(["note", "control_change", "program_change"].includes(r.type) ? [el("button", { class: "mini", "data-save-out": r.id, disabled: locked || undefined,
      title: t("seen.save_out_tip"), onclick: () => saveAsOutput(r) }, t("seen.save_out"))] : []),
    el("button", { class: "mini", "data-clear": r.id, disabled: locked || undefined, title: t("seen.clear_tip"),
      onclick: () => act({ action: "clear", what: "row", id: r.id }) }, "✕"));
  return tagging === r.id ? el("div", {}, tr, tagForm(r)) : tr;
}

function groupEditor(g) {
  const name = el("input", { value: g.name, maxlength: 40, id: "seen-group-name", "aria-label": t("seen.group_name"), placeholder: t("seen.group_name") });
  const colour = el("input", { type: "color", value: g.colour, id: "seen-group-colour", "aria-label": t("seen.group_colour") });
  const rules = el("input", { class: "wide", id: "seen-group-rules", placeholder: t("seen.rules_ph"), "aria-label": t("seen.rules"),
    value: (g.rules || []).map((r) => Object.entries(r).map(([k, v]) => `${k}=${v}`).join(" ")).join("; ") });
  const parse = () => rules.value.split(";").map((x) => x.trim()).filter(Boolean).map((part) => Object.fromEntries(part.split(/\s+/).map((kv) => {
    const [k, v] = kv.split("=");
    return [k, ["channel", "low", "high"].includes(k) ? +v : v];
  })));
  return el("div", { class: "row wrap seen-group-edit" }, name, colour, rules,
    el("button", { class: "primary", id: "seen-group-save", onclick: async () => {
      let gid = g.id;
      if (gid === "new") { // v12.1: a new group never takes over an existing one's id
        const base = name.value.trim().toLowerCase().replace(/[^a-z0-9_-]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 36);
        if (!base) return toast(t("seen.group_name_needed"), true);
        gid = base;
        for (let n = 2; view.groups[gid]; n++) gid = `${base}_${n}`;
      }
      const rs = parse();
      if (rs.some((r) => Object.values(r).some((v) => v === undefined || Number.isNaN(v)))) return toast(t("seen.rules_bad"), true);
      // the editor stays open until the save works, so a refused save keeps what was typed (and says why)
      if (await act({ action: "save_group", group: gid, name: name.value, colour: colour.value, rules: rs }, t("seen.group_saved"))) {
        editingGroup = null;
        poll();
      }
    } }, t("seen.save")),
    g.id !== "new" ? el("button", { class: "danger-text", "data-delete-group": g.id, onclick: async () => {
      if (!confirm(t("seen.delete_confirm", { name: g.name }))) return;
      if (await act({ action: "delete_group", group: g.id }, t("seen.group_deleted"))) { editingGroup = null; poll(); }
    } }, t("seen.delete")) : null,
    el("button", { onclick: () => { editingGroup = null; draw(); } }, t("seen.cancel")));
}

function draw() {
  if (!view) return;
  const locked = view.locked;
  $("#seen-locked").classList.toggle("hidden", !locked);
  for (const id of ["seen-clear-all", "seen-clear-unmapped", "seen-set-group", "seen-new-group"]) $("#" + id).disabled = locked;
  const gsel = $("#seen-group");
  const keep = gsel.value;
  gsel.replaceChildren(el("option", { value: "" }, t("seen.all_groups")), ...Object.values(view.groups).map((g) => el("option", { value: g.id }, g.name)));
  gsel.value = keep;
  const tsel = $("#seen-to-group");
  const keepTo = tsel.value;
  tsel.replaceChildren(el("option", { value: "" }, t("seen.group_rules")),
    ...Object.values(view.groups).filter((g) => g.id !== "unknown").map((g) => el("option", { value: g.id }, g.name)));
  tsel.value = keepTo;
  $("#seen-count").textContent = t("seen.count", { n: view.rows.length, total: view.total });
  const byGroup = {};
  for (const r of view.rows) (byGroup[r.group] ||= []).push(r);
  const blocks = [];
  if (editingGroup === "new") blocks.push(groupEditor({ id: "new", name: "", colour: "#2f7bff", rules: [] }));
  for (const [gid, rows] of Object.entries(byGroup)) {
    const g = view.groups[gid] || view.groups.unknown;
    const muted = g.mute;
    const shut = folded.has(gid);
    blocks.push(el("div", { class: "seen-group" + (shut ? " folded" : ""), "data-group": gid },
      el("div", { class: "row seen-group-head" },
        el("button", { class: "mini seen-fold", "data-fold": gid, "aria-expanded": shut ? "false" : "true", title: t(shut ? "seen.unfold" : "seen.fold"),
          onclick: () => { if (folded.has(gid)) folded.delete(gid); else folded.add(gid); remember.set("seen.folded", [...folded]); draw(); } }, shut ? "▸" : "▾"),
        el("span", { class: "seen-chip", style: `background:${g.colour}` }),
        el("b", { text: g.name }),
        el("span", { class: "muted", text: t("seen.group_count", { n: rows.length, ago: ago(view.group_counts[gid]?.last || 0) }) }),
        el("span", { class: "grow" }),
        gid !== "unknown" ? el("button", { class: "mini", "data-mute": gid, disabled: locked || undefined,
          onclick: () => act({ action: "save_group", group: gid, mute: !muted }) }, t(muted ? "seen.show" : "seen.mute")) : null,
        gid !== "unknown" ? el("button", { class: "mini", "data-edit-group": gid, disabled: locked || undefined,
          onclick: () => { editingGroup = gid; draw(); } }, t("seen.edit")) : null,
        el("button", { class: "mini", "data-clear-group": gid, disabled: locked || undefined,
          onclick: () => act({ action: "clear", what: "group", group: gid }) }, t("seen.clear_group"))),
      editingGroup === gid ? groupEditor(g) : null,
      ...(muted || shut ? [] : rows.map((r) => rowEl(r, locked)))));
  }
  if (!view.rows.length) blocks.push(el("p", { class: "muted", text: t("seen.empty") }));
  $("#seen-list").replaceChildren(...blocks);
}

export function init() {
  $("#seen-channel").replaceChildren(el("option", { value: "" }, t("seen.any_channel")),
    ...Array.from({ length: 16 }, (_, i) => el("option", { value: i + 1 }, `ch ${i + 1}`)));
  $("#seen-type").replaceChildren(el("option", { value: "" }, t("seen.any_type")), ...TYPES.map((x) => el("option", { value: x }, t("seen.type_" + x))));
  $("#seen-state").replaceChildren(...["", "mapped", "unmapped", "tagged"].map((x) => el("option", { value: x }, t("seen.state_" + (x || "all")))));
  $("#seen-sort").replaceChildren(...["last", "number", "group"].map((x) => el("option", { value: x }, t("seen.sort_" + x))));
  for (const id of ["seen-channel", "seen-type", "seen-group", "seen-state", "seen-sort"]) $("#" + id).onchange = poll;
  $("#seen-device").oninput = poll;
  $("#seen-clear-all").onclick = () => confirm(t("seen.clear_all_confirm")) && act({ action: "clear", what: "all" });
  $("#seen-clear-unmapped").onclick = () => act({ action: "clear", what: "unmapped" });
  $("#seen-set-group").onclick = async () => {
    if (!chosen.size) return toast(t("seen.pick_rows"), true);
    if (await act({ action: "group", ids: [...chosen], group: $("#seen-to-group").value || null }, t("seen.grouped"))) chosen.clear();
  };
  $("#seen-new-group").onclick = () => { editingGroup = "new"; draw(); };
  onShow("midi", () => { lastSeen = {}; poll(); clearInterval(timer); timer = setInterval(poll, 1000); });
  onLeave("midi", () => clearInterval(timer));
}
