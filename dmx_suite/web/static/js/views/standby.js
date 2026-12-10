// v27: the STANDBY key in the top bar (built like AUTOPILOT / HAZE): name on top, the slot and time on under it
// (Break · 4:12). Magenta: a dim outline while off, solid while on. Tap = the default standby slot on / off;
// long-press or right-click = quick menu (the 4 slots, fades, Edit). DRUM shows hatched while STANDBY suspends it.
// Also the Moments tile on the Autopilot page and the STANDBY settings dialog (the between-songs look picker per slot).
// The key and the menu are performance controls (they work under gig lock); the settings are refused under it.
import { api, attempt, get } from "../api.js";
import { $, el } from "../dom.js";
import { t } from "../i18n.js";
import { keyMenu } from "../keymenu.js";
import { go } from "../nav.js";
import { live, onState } from "../state.js";
import { momentLook, momentPicker } from "./autopilot.js";

const mmss = (s) => { s = Math.max(0, Math.floor(s)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
const set = (body) => attempt(() => api("POST", "/api/standby", body));
let menu = null;

export function keyText(sb) {
  if (!sb?.standby) return t("standby.name");
  return `${t("standby.name")} · ${sb.standby_name} · ${mmss(sb.standby_for_s || 0)}`;
}

function render(s) {
  const sb = s.standby;
  const b = $("#standby-btn");
  if (!b || !sb) return;
  const on = !!sb.standby;
  b.classList.toggle("on", on);
  b.classList.toggle("needs-master", !!sb.standby_needs_master);
  b.setAttribute("aria-pressed", String(on));
  const state = !on ? "" : sb.standby_needs_master ? `${sb.standby_name} · ${t("standby.needs_master")}`
    : `${sb.standby_name} · ${mmss(sb.standby_for_s || 0)}`;
  const st = $("#standby-state");
  if (st.textContent !== state) st.textContent = state;
  st.classList.toggle("hidden", !on);
  b.setAttribute("aria-label", keyText(sb));
  b.title = sb.standby_needs_master ? t("standby.needs_master_tip") : on ? keyText(sb) : t("standby.tip");
  // DRUM keeps its on / off state and shows it's suspended (hatched) while STANDBY is on
  const drum = $("#drum");
  const susp = !!sb.drum_suspended;
  drum.classList.toggle("suspended", susp);
  drum.title = susp ? t("standby.drum_suspended") : t("top.drum_tip");
  if (menu?.isOpen()) renderMenu(sb);
}

let menuSig = "";
function renderMenu(sb, force = false) {
  // redraw-ok: menu buttons only; rebuilt only when what it shows changes (#71)
  const sig = JSON.stringify([sb?.slots, sb?.default, sb?.standby_slot, sb?.fade_in, sb?.fade_out]);
  if (!force && sig === menuSig && $("#standby-menu").childElementCount) return;
  menuSig = sig;
  const slot = (name, i) => {
    const n = i + 1;
    const playing = sb?.standby && sb.standby_slot === n;
    return el("button", { role: "menuitem", class: playing ? "sel" : "", "data-sb-slot": String(n),
      onclick: () => { menu.close(); set({ action: "set", on: true, slot: n }); } },
    el("span", { text: `${n}. ${name}` }),
    n === sb?.default ? el("span", { class: "muted sb-tag", text: ` ★ ${t("standby.menu_default")}` }) : "",
    playing ? el("span", { class: "sb-tag", text: ` ▶ ${t("standby.menu_playing")}` }) : "");
  };
  $("#standby-menu").replaceChildren(
    el("div", { class: "muted sb-menu-head", text: t("standby.menu_slots") }),
    ...(sb?.slots || []).map(slot),
    ...(sb?.standby ? [el("button", { role: "menuitem", "data-sb-menu": "off", onclick: () => { menu.close(); set({ action: "set", on: false }); } }, t("standby.menu_off"))] : []),
    el("div", { class: "muted sb-fades", "data-sb-menu": "fades", text: t("standby.menu_fades", { in: sb?.fade_in ?? 2, out: sb?.fade_out ?? 3 }) }),
    el("button", { role: "menuitem", class: "link", "data-sb-menu": "edit", onclick: () => { menu.close(); go("autopilot"); openSettings(); } }, t("standby.menu_edit")));
}

// ---------------------------------------------------------------- Moments tile (Autopilot page)

export function standbyTile(describe) {
  const sb = live.state?.standby;
  const on = !!sb?.standby;
  const name = sb?.slots?.[(sb?.default || 2) - 1] || "";
  const tile = el("div", { class: "look-tile moment standby" + (on ? " playing" : ""), "data-moment": "standby" },
    el("button", { type: "button", class: "look-hit", title: t("standby.tile_tap"), onclick: () => set({ action: "set" }) },
      el("span", { class: "look-name" }, ...(on ? [el("span", { text: "▶ " })] : []), el("span", { text: t("standby.tile") }),
        el("span", { class: "muted", text: ` · ${on ? sb.standby_name : name}` })),
      el("span", { class: "muted look-sub", text: on ? (sb.standby_scene || "") : describe ? describe() : "" })),
    el("button", { type: "button", class: "mini", "data-edit": "standby", onclick: () => openSettings() }, t("looks.edit")));
  return tile;
}

// ---------------------------------------------------------------- the settings dialog

function dialog() {
  let d = document.getElementById("standby-dialog");
  if (!d) {
    d = el("dialog", { id: "standby-dialog", class: "wizard-dialog standby-dialog", "aria-labelledby": "standby-dialog-title" });
    document.body.append(d);
  }
  return d;
}

export async function openSettings() {
  const r = await attempt(() => get("/api/standby"));
  if (!r) return;
  const c = r.config;
  const d = dialog();
  const locked = !!live.state?.gig_lock;
  const rows = [];
  for (let i = 0; i < c.slots.length; i++) {
    const n = i + 1, s = c.slots[i];
    const which = `standby_${n}`;
    const p = await momentPicker(which, s.look, t("standby.slot_look"));
    rows.push(el("fieldset", { class: "sb-slot", "data-slot": String(n) },
      el("legend", { text: t("standby.slot", { n }) }),
      el("div", { class: "row wrap" },
        el("label", { class: "field" }, el("span", { text: t("standby.slot_name") }),
          el("input", { type: "text", id: `sb-name-${n}`, value: s.name, maxlength: 40 })),
        el("label", { class: "field" }, el("span", { text: t("standby.slot_look") }), p.select),
        el("label", { class: "row sb-default" }, el("input", { type: "radio", name: "sb-default", value: String(n), checked: n === c.default || undefined }),
          el("span", { text: t("standby.default") }))),
      p.builder));
  }
  const num = (id, v) => el("input", { type: "number", id, min: 0, max: 30, step: 0.1, value: v });
  const opt = (v, cur, key) => el("option", { value: v, selected: v === cur || undefined }, t(`standby.${key}_${v}`));
  d.replaceChildren(
    el("h2", { id: "standby-dialog-title", text: t("standby.title") }),
    el("p", { class: "muted", text: t("standby.help") }),
    ...(locked ? [el("p", { class: "warn-text", id: "sb-locked", text: t("standby.locked") })] : []),
    ...rows,
    el("div", { class: "row wrap sb-opts" },
      el("label", { class: "field" }, el("span", { text: t("standby.fade_in") }), num("sb-fade-in", c.fade_in)),
      el("label", { class: "field" }, el("span", { text: t("standby.fade_out") }), num("sb-fade-out", c.fade_out)),
      el("label", { class: "field" }, el("span", { text: t("standby.on_exit") }),
        el("select", { id: "sb-on-exit" }, opt("resume", c.on_exit, "on_exit"), opt("next", c.on_exit, "on_exit"))),
      el("label", { class: "field" }, el("span", { text: t("standby.startup") }),
        el("select", { id: "sb-startup" }, opt("autopilot_low", c.startup, "startup"), opt("standby", c.startup, "startup")))),
    el("div", { class: "row" },
      el("button", { type: "button", class: "primary", id: "sb-save", disabled: locked || undefined, onclick: () => save(c) }, t("standby.save")),
      el("button", { type: "button", id: "sb-close", onclick: () => d.close() }, t("standby.close"))));
  if (!d.open) d.showModal();
}

async function save(c) {
  const slots = c.slots.map((s, i) => ({ name: $(`#sb-name-${i + 1}`).value.trim() || s.name, look: momentLook(`standby_${i + 1}`, s.look) }));
  const settings = { slots, default: +(document.querySelector("input[name=sb-default]:checked")?.value || c.default),
    fade_in: +$("#sb-fade-in").value, fade_out: +$("#sb-fade-out").value, on_exit: $("#sb-on-exit").value, startup: $("#sb-startup").value };
  const r = await attempt(() => api("POST", "/api/standby", { action: "settings", settings }), t("standby.saved"));
  if (r) dialog().close();
}

export function init() {
  menu = keyMenu("#standby-btn", "#standby-menu", () => set({ action: "set" }), () => renderMenu(live.state?.standby, true));
  onState(render);
}
