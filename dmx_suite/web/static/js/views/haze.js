// Haze (v12.1): the HAZE button in the top bar and Perform › Haze - every haze control in one place.
// HAZE button: yellow while haze is active; the box shows the Auto countdown to the next pulse (then the pulse's
// on-time left), the manual level, boost / rest / warm-up time or OFF. Tap = on in the default mode / off;
// long-press or right-click = quick menu (Auto presets, Less / More, Open Haze tab).
// Haze tab: Auto presets along the top (one tap; Less / More; Save current as / Update preset; manage), Live (mode,
// level fader, Pulse now, Boost, status), then the settings - Auto, Boost, Machine protection, Linking, Machine -
// each with a one-line ⓘ, saved as soon as it changes (backed up; refused under gig lock). Presets, Less / More,
// mode, Pulse now and Boost are performance controls (they work under gig lock). Only the haze controller is
// touched: scenes, shows and the Autopilot never set haze (rule 5).
import { api, attempt, cmd, toast } from "../api.js";
import { paint, scale } from "../deskfader.js";
import { $, el } from "../dom.js";
import { keyMenu } from "../keymenu.js";
import { t } from "../i18n.js";
import { go, onShow } from "../nav.js";
import { live, onState } from "../state.js";

// [key, unit, min, max, step] per settings block
const BLOCKS = {
  auto: [["pulse_level", "pct", 0, 100, 1], ["pulse_on_s", "s", 0.1, 60, 0.1], ["pulse_every_s", "s", 0.2, 3600, 1],
    ["variation_pct", "pct", 0, 90, 1], ["start_delay_s", "s", 0, 600, 1]],
  boost: [["boost_level", "pct", 0, 100, 1], ["boost_s", "s", 0, 120, 0.5], ["boost_cooldown_s", "s", 0, 600, 1]],
  protect: [["max_on_s", "s", 1, 600, 1], ["rest_s", "s", 0, 600, 1], ["min_gap_s", "s", 0, 600, 1],
    ["warm_up_s", "s", 0, 1800, 5], ["auto_off_min", "min", 0, 600, 1]],
  link: [["mood_link", "bool"], ["mood_every.low", "x", 0.2, 5, 0.05], ["mood_every.mid", "x", 0.2, 5, 0.05],
    ["mood_every.high", "x", 0.2, 5, 0.05], ["pause_between", "bool"], ["pause_blackout", "bool"], ["pause_standby", "bool"]],
  machine: [["machine", "machine"], ["machine_type", "mtype"], ["machine_mode", "mmode"], ["min_useful", "pct", 0, 100, 1],
    ["test_level", "pct", 0, 100, 1], ["level", "pct", 0, 100, 1], ["default_mode", "mode"]],
  // G1: a 2-ch machine's fan (shown only for 2 ch)
  fan: [["fan.mode", "fanmode"], ["fan.level", "pct", 0, 100, 1], ["fan.min", "pct", 0, 100, 1],
    ["fan.run_on_s", "s", 0, 600, 0.5], ["fan.idle", "pct", 0, 100, 1]],
};
const UNIT = { pct: "haze.u_pct", s: "haze.u_s", min: "haze.u_min", x: "hazetab.u_x" };
const timers = {};
let built = false;

const mmss = (s) => {
  s = Math.max(0, Math.ceil(s));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};

// ---------------------------------------------------------------- the HAZE button

export function buttonText(h) {
  if (!h || !h.enabled) return t("hazetab.state_off");
  if (h.warm_left_s != null && h.mode !== "off") return t("hazetab.state_warm", { t: mmss(h.warm_left_s) });
  if (h.boosting) return h.boost_left_s != null ? t("hazetab.state_boost_t", { t: mmss(h.boost_left_s) }) : t("hazetab.state_boost");
  if (h.rest_left_s != null) return t("hazetab.state_rest", { t: mmss(h.rest_left_s) });
  if (h.mode === "pulse") {
    if (h.pulse_left_s != null) return t("hazetab.state_on", { t: mmss(h.pulse_left_s) });
    return h.next_pulse_s != null ? mmss(h.next_pulse_s) : t("hazetab.state_auto");
  }
  if (h.mode === "manual") return `${Math.round((h.settings?.level ?? h.level * 100))} %`;
  return t("hazetab.state_off");
}

function renderButton(h) {
  const b = $("#haze-btn");
  const active = !!h && (h.mode !== "off" || h.boosting || h.on);
  b.classList.toggle("on", active);
  $("#haze-btn-state").textContent = buttonText(h);
  const tip = [t("hazetab.button_tip")];
  if (h?.preset) tip.push(t("hazetab.preset_in_use", { name: h.preset }) + (h.modified ? " " + t("hazetab.modified") : ""));
  if (h?.auto_off_s != null) tip.push(t("hazetab.auto_off_in", { t: mmss(h.auto_off_s) }));
  b.title = tip.join("\n");
  if (!$("#haze-menu").classList.contains("hidden")) renderMenu(h);
}

let menuSig = "";
function renderMenu(h, force = false) {
  // redraw-ok: menu buttons only; rebuilt only when the presets change (#71)
  const presets = h?.presets || [];
  // v23: rebuilt only when the presets or the one in use change (an open menu was rebuilt 10 times a second)
  const sig = JSON.stringify([presets.map((p) => p.name), h?.preset]);
  if (!force && sig === menuSig && $("#haze-menu").childElementCount) return;
  menuSig = sig;
  $("#haze-menu").replaceChildren(
    el("div", { class: "hz-menu-presets" }, ...presets.map((p) => el("button", { role: "menuitem", class: h.preset === p.name ? "sel" : "",
      "data-hz-menu-preset": p.name, onclick: () => cmd("haze", { action: "preset", preset: p.name }) }, p.name))),
    el("div", { class: "row" },
      el("button", { role: "menuitem", "data-hz-menu": "less", onclick: () => cmd("haze", { action: "less" }) }, t("hazetab.less")),
      el("button", { role: "menuitem", "data-hz-menu": "more", onclick: () => cmd("haze", { action: "more" }) }, t("hazetab.more"))),
    el("button", { role: "menuitem", class: "link", "data-hz-menu": "open", onclick: () => { closeMenu(); go("haze"); } }, t("hazetab.open")));
}

let menu = null;
function closeMenu() { menu?.close(); }

function initButton() {
  menu = keyMenu("#haze-btn", "#haze-menu", () => cmd("haze", { action: "toggle" }), // tap = on in the default mode / off
    () => renderMenu(live.state?.haze));
}

// ---------------------------------------------------------------- the Haze tab

const getKey = (obj, key) => key.split(".").reduce((o, k) => (o == null ? undefined : o[k]), obj);

const fanEdits = {}; // G1: fan fields changed together go in one save (each save sends the whole fan block)

function save(key, value) {
  if (key.startsWith("fan.")) { fanEdits[key.slice(4)] = value; key = "fan"; }
  clearTimeout(timers[key]);
  timers[key] = setTimeout(async () => {
    const changes = {};
    if (key.startsWith("mood_every.")) changes.mood_every = { ...(live.state?.haze?.saved?.mood_every || {}), [key.slice(11)]: value };
    else if (key === "fan") {
      changes.fan = { ...(live.state?.haze?.saved?.fan || {}), ...fanEdits };
      for (const k of Object.keys(fanEdits)) delete fanEdits[k];
    } else changes[key] = value;
    let r;
    try {
      r = await api("POST", "/api/haze/settings", { changes, save: true });
    } catch (e) {
      // G4: an Auto pulse on for half its interval or more needs a yes first (the 18/12 gig ran 60 s every 60.2 s)
      if (/confirm_long_pulse/.test(e.message) && confirm(t("hazetab.long_pulse_confirm", { why: e.message }))) {
        r = await attempt(() => api("POST", "/api/haze/settings", { changes: { ...changes, confirm_long_pulse: true }, save: true }));
      } else toast(e.message, true);
    }
    if (r) toast(t("hazetab.saved"));
    else refresh(true); // refused (gig lock, a bad value): show what's set again
  }, 300);
}

async function machine(change) {
  const h = live.state?.haze;
  const r = await attempt(() => api("POST", "/api/haze/machine", { fixture: h?.machine_id, ...change }));
  if (r) toast(r.changed ? t("hazetab.machine_saved") : t("hazetab.saved"));
  refresh(true);
}

function hint(key) {
  return el("button", { type: "button", class: "hz-hint", title: t("hazetab.i_" + key.replace(".", "_")), "aria-label": t("hazetab.i_" + key.replace(".", "_")), tabindex: -1 }, "ⓘ");
}

function field([key, unit, min, max, step]) {
  const lbl = el("span", { text: t("hazetab.f_" + key.replace(".", "_")) });
  let input;
  if (unit === "bool") {
    input = el("input", { type: "checkbox", "data-hz": key, onchange: (e) => save(key, e.target.checked) });
  } else if (unit === "machine") {
    input = el("select", { "data-hz": key, onchange: (e) => save(key, e.target.value) });
  } else if (unit === "mtype" || unit === "mmode") { // G1: the machine's fixture type / 1ch or 2ch (a patch change)
    input = el("select", { "data-hz-machine": unit, onchange: (e) => machine(unit === "mtype" ? { type: e.target.value } : { mode: e.target.value }) },
      ...(unit === "mmode" ? ["1ch", "2ch"].map((m) => el("option", { value: m }, t("hazetab.mmode_" + m))) : []));
  } else if (unit === "fanmode") {
    input = el("select", { "data-hz": key, onchange: (e) => save(key, e.target.value) },
      ...["fixed", "follow", "pulse"].map((m) => el("option", { value: m }, t("hazetab.fan_" + m))));
  } else if (unit === "mode") {
    input = el("select", { "data-hz": key, onchange: (e) => save(key, e.target.value) },
      ...["off", "manual", "pulse"].map((m) => el("option", { value: m }, t("hazetab.mode_" + m))));
  } else {
    input = el("input", { type: "number", class: "num", min, max, step, "data-hz": key,
      onchange: (e) => {
        // G4: a value outside the field's range is refused, never clamped (an entry over 60 used to save as 60 s)
        const v = +e.target.value;
        if (key === "fan.idle" && e.target.value === "") { save(key, null); return; } // G1: empty = the machine's minimum
        if (e.target.value === "" || Number.isNaN(v) || v < min || v > max) {
          toast(t("hazetab.out_of_range", { min, max }), true);
          refresh(true);
          return;
        }
        save(key, v);
      } });
    input.addEventListener("wheel", (e) => { if (document.activeElement === input) { e.preventDefault(); input.blur(); } },
      { passive: false }); // G4: the mouse wheel never changes a focused setting
  }
  return el("label", { class: "hz-field" + (unit === "bool" ? " check" : "") }, lbl, input,
    UNIT[unit] ? el("span", { class: "muted", text: t(UNIT[unit]) }) : null, hint(key));
}

function build() {
  const modes = el("span", { class: "seg-row", id: "hz-modes" },
    ...["off", "manual", "pulse"].map((m) => el("button", { "data-hz-mode": m, onclick: () => cmd("haze", { action: m }) }, t("hazetab.mode_" + m))));
  const boost = el("button", { class: "hold perform", id: "hz-boost" }, t("haze.boost"));
  boost.addEventListener("pointerdown", (e) => { e.preventDefault(); boost.classList.add("on"); cmd("haze", { action: "boost" }); });
  const up = () => { if (boost.classList.contains("on")) { boost.classList.remove("on"); cmd("haze", { action: "release" }); } };
  boost.addEventListener("pointerup", up);
  boost.addEventListener("pointerleave", up);
  const level = el("input", { type: "range", min: 0, max: 100, step: 1, class: "desk-fader", id: "hz-level", "aria-label": t("hazetab.level"),
    "aria-orientation": "vertical" });
  let last = 0;
  level.addEventListener("input", () => {
    $("#hz-level-v").textContent = level.value + " %";
    paint(level);
    const now = performance.now();
    if (now - last > 60) { last = now; cmd("haze", { action: "level", level: level.value / 100 }); }
  });
  level.addEventListener("change", () => cmd("haze", { action: "level", level: level.value / 100 }));
  const liveBox = el("div", { class: "hz-live" },
    el("div", { class: "desk-strip hz-level-strip" }, el("output", { class: "desk-level", id: "hz-level-v" }),
      el("div", { class: "desk-track" }, scale(), level), el("span", { class: "desk-name", text: t("hazetab.level") })),
    el("div", { class: "hz-live-controls" },
      el("h3", {}, el("span", { text: t("hazetab.live") }), hint("live")), modes,
      el("div", { class: "row wrap" }, el("button", { id: "hz-pulse-now", onclick: () => cmd("haze", { action: "pulse_now" }) }, t("hazetab.pulse_now")), boost),
      el("dl", { class: "hz-status", id: "hz-status" })));
  const blocks = Object.entries(BLOCKS).map(([b, fields]) => {
    const head = el("h3", {}, el("span", { text: t("hazetab.b_" + b) }));
    if (b === "machine") head.append(el("button", { class: "mini", id: "hz-test", title: t("haze.test_tip"),
      onclick: () => attempt(() => api("POST", "/api/haze/test", { mode: "machine" }), t("hazetab.testing")) }, t("haze.test")));
    return el("div", { class: "hz-block", "data-block": b }, head, ...fields.map(field),
      b === "protect" ? el("p", { class: "muted", id: "hz-ontime" }) : null);
  });
  $("#hz-tab").replaceChildren(liveBox, el("div", { class: "hz-blocks" }, ...blocks));
  for (const b of document.querySelectorAll("#hz-modes [data-hz-mode]")) b.setAttribute("aria-pressed", "false");
  built = true;
}

function presetBar(h) {
  const presets = h.presets || [];
  const box = $("#hz-presets");
  const sig = JSON.stringify([presets.map((p) => p.name), h.preset, h.modified, live.state?.gig_lock]);
  if (box.dataset.sig === sig) return;
  box.dataset.sig = sig;
  box.replaceChildren(...[
    ...presets.map((p) => el("button", { class: "hz-preset" + (h.preset === p.name ? " sel" : ""), "data-hz-preset": p.name,
      title: p.pulse_every_s ? t("hazetab.preset_tip", { level: p.pulse_level, on: p.pulse_on_s, every: p.pulse_every_s, v: p.variation_pct || 0 }) : `${p.level} %`,
      onclick: () => cmd("haze", { action: "preset", preset: p.name }) }, p.name)),
    el("span", { class: "hz-sep" }),
    el("button", { id: "hz-less", onclick: () => cmd("haze", { action: "less" }) }, t("hazetab.less")),
    el("button", { id: "hz-more", onclick: () => cmd("haze", { action: "more" }) }, t("hazetab.more")),
    h.modified ? el("span", { class: "badge", id: "hz-modified", text: t("hazetab.modified") }) : null,
    el("span", { class: "grow" }),
    el("button", { id: "hz-save-as", onclick: async () => {
      const name = (prompt(t("hazetab.save_as_prompt")) || "").trim();
      if (name) await attempt(() => api("POST", "/api/haze/preset", { name }), t("hazetab.saved"));
    } }, t("hazetab.save_as")),
    h.preset && presets.some((p) => p.name === h.preset && p.pulse_every_s) ? el("button", { id: "hz-update", onclick: () =>
      attempt(() => api("POST", "/api/haze/preset", { name: h.preset, update: true }), t("hazetab.saved")) }, t("hazetab.update")) : null,
    el("button", { id: "hz-manage", onclick: () => manage(h) }, t("hazetab.manage"))].filter(Boolean));
}

function manage(h) {
  const list = (h.presets || []).map((p) => ({ ...p }));
  const dlg = el("dialog", { class: "hz-manage", id: "hz-manage-dlg" });
  const draw = () => dlg.replaceChildren(el("h3", { text: t("hazetab.manage") }),
    el("ol", {}, ...list.map((p, i) => el("li", { "data-row": p.name },
      el("span", { class: "grow", text: p.name }),
      el("button", { class: "mini", disabled: i === 0 || undefined, "data-up": p.name, onclick: () => { list.splice(i - 1, 0, list.splice(i, 1)[0]); draw(); } }, "↑"),
      el("button", { class: "mini", disabled: i === list.length - 1 || undefined, onclick: () => { list.splice(i + 1, 0, list.splice(i, 1)[0]); draw(); } }, "↓"),
      el("button", { class: "mini", "data-rename": p.name, onclick: () => { const n = (prompt(t("hazetab.rename_prompt"), p.name) || "").trim(); if (n) { p.name = n; draw(); } } }, t("hazetab.rename")),
      el("button", { class: "mini danger-text", "data-delete": p.name, onclick: () => { list.splice(i, 1); draw(); } }, t("hazetab.delete"))))),
    el("div", { class: "row" },
      el("button", { class: "primary", id: "hz-manage-save", onclick: async () => {
        if (await attempt(() => api("POST", "/api/haze/settings", { changes: { presets: list }, save: true }), t("hazetab.saved"))) dlg.close();
      } }, t("common.save")),
      el("button", { onclick: () => dlg.close() }, t("seen.cancel"))));
  draw();
  dlg.addEventListener("close", () => dlg.remove());
  document.body.append(dlg);
  dlg.showModal();
}

function refresh(force = false) {
  const h = live.state?.haze;
  if (!h || !$("#page-haze").classList.contains("on")) return;
  if (!built) build();
  $("#hz-rig").textContent = t("haze.rig", { rig: h.rig || "" });
  presetBar(h);
  const set = h.settings || {};
  const mach = $("[data-hz=machine]");
  const ms = (h.machines || []).join("|");
  if (mach && mach.dataset.ms !== ms) {
    mach.dataset.ms = ms;
    mach.replaceChildren(el("option", { value: "" }, t("hazetab.machine_all")), ...(h.machines || []).map((m) => el("option", { value: m }, m)));
  }
  // G1: machine type / mode pickers and the fan card (2 ch only)
  const mt = $("[data-hz-machine=mtype]");
  const tk = JSON.stringify(h.machine_types || []);
  if (mt && mt.dataset.k !== tk) {
    mt.dataset.k = tk;
    mt.replaceChildren(...(h.machine_types || []).map((x) => el("option", { value: x.key },
      `${x.name} (${t("hazetab.mmode_" + x.mode)})${x.builtin ? " ★" : ""}`)));
  }
  if (mt && document.activeElement !== mt) mt.value = h.machine_type || "";
  const mm = $("[data-hz-machine=mmode]");
  if (mm && document.activeElement !== mm) mm.value = h.machine_mode || "1ch";
  for (const x of [mt, mm]) if (x) x.disabled = !h.machine_id;
  document.querySelector('#hz-tab [data-block="fan"]')?.classList.toggle("hidden", h.machine_mode !== "2ch");
  for (const inp of document.querySelectorAll("#hz-tab [data-hz]")) {
    if (!force && document.activeElement === inp) continue; // don't overwrite what's being typed
    const k = inp.dataset.hz;
    let v = getKey(set, k);
    if (k === "test_level" && v == null) v = set.level;
    if (k === "pulse_level" && v == null) v = set.level;
    if (k === "fan.idle" && v == null) { inp.value = ""; inp.placeholder = t("hazetab.fan_idle_min"); continue; }
    if (inp.type === "checkbox") inp.checked = !!v;
    else if (v != null) inp.value = String(v);
  }
  document.querySelectorAll("#hz-modes [data-hz-mode]").forEach((b) => b.classList.toggle("on", b.dataset.hzMode === h.mode));
  const lv = $("#hz-level");
  if (document.activeElement !== lv) { lv.value = String(set.level ?? 0); paint(lv); $("#hz-level-v").textContent = `${Math.round(set.level ?? 0)} %`; }
  const rows = [[t("hazetab.s_state"), buttonText(h) + (h.paused ? ` · ${t("hazetab.paused_" + h.paused)}` : "")],
    [t("hazetab.s_next"), h.mode === "pulse" ? (h.pulse_left_s != null ? t("hazetab.state_on", { t: mmss(h.pulse_left_s) }) : mmss(h.next_pulse_s ?? 0)) : "–"],
    [t("hazetab.s_preset"), h.preset ? h.preset + (h.modified ? ` (${t("hazetab.modified")})` : "") : "–"],
    [t("hazetab.s_on_time"), t("hazetab.on_time", { session: mmss(h.on_time_s || 0), today: mmss(h.today_s || 0) })],
    [t("hazetab.s_since"), h.since_output_s == null ? "–" : h.since_output_s === 0 ? t("hazetab.now") : mmss(h.since_output_s)],
    [t("hazetab.s_duty"), t("hazetab.duty", { pct: Math.round(h.duty_10min_pct || 0) })], // G4
    ...(h.machine_mode === "2ch" ? [[t("hazetab.s_fan"), `${Math.round(h.fan_pct ?? 0)} %`]] : [])]; // G1
  const status = $("#hz-status");
  const statusKey = JSON.stringify(rows);
  if (status.dataset.key !== statusKey) { // v23: only when a value changes
    status.dataset.key = statusKey;
    status.replaceChildren(...rows.flatMap(([a, b]) => [el("dt", { text: a }), el("dd", { text: b })]));
  }
  $("#hz-ontime").textContent = t("hazetab.on_time", { session: mmss(h.on_time_s || 0), today: mmss(h.today_s || 0) });
}

export function init() {
  initButton();
  onState((s) => { renderButton(s.haze); refresh(); });
  onShow("haze", () => refresh(true));
}
