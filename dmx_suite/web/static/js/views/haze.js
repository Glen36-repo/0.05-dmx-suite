// Haze (v12.1): the HAZE button in the top bar and Perform › Haze - every haze control in one place.
// HAZE button: yellow while haze is active; the box shows the Auto countdown to the next pulse (then the pulse's
// on-time left), the manual level, boost / rest / warm-up time or OFF. Tap = on in the default mode / off;
// long-press or right-click = quick menu (Auto presets, Less / More, Open Haze tab).
// Haze page (G12, 20/12/2026, design D: docs/design/haze-page-D.html): HAZE and FAN desk faders on the left (HAZE =
// the level of the mode in use, FAN = the fan level for a 2-ch machine, dashed at its minimum); a timeline strip
// (next-pulse countdown, the last 5 min of pulses and fan, the next pulse dashed, output and fan now); four mode
// tiles (Off / Manual / Auto pulse / Boost, held); the preset row (presets, Less / More, Pulse now, save / update /
// manage); three settings cards (Auto pulse, Fan for 2 ch, Machine & safety with More machine settings…), saved as
// soon as a field changes (backed up; refused under gig lock). Tiles, faders, presets, Less / More, Pulse now and
// Boost are performance controls (they work under gig lock). Only the haze controller is touched: scenes, shows and
// the Autopilot never set haze (rule 5). Vary and Follow mood were removed (G12).
import { api, attempt, cmd, toast } from "../api.js";
import { $, el } from "../dom.js";
import { keyMenu } from "../keymenu.js";
import { t } from "../i18n.js";
import { go, onShow } from "../nav.js";
import { live, onState } from "../state.js";

// [key, unit, min, max, step] per settings block
const BLOCKS = {
  auto: [["pulse_level", "pct", 0, 100, 1], ["pulse_on_s", "s", 0.1, 60, 0.1], ["pulse_every_s", "s", 0.2, 3600, 1]],
  // G1: a 2-ch machine's fan (shown only for 2 ch)
  fan: [["fan.mode", "fanmode"], ["fan.level", "pct", 0, 100, 1], ["fan.run_on_s", "s", 0, 600, 0.5], ["fan.idle", "pct", 0, 100, 1]],
  protect: [["max_on_s", "s", 1, 600, 1], ["rest_s", "s", 0, 600, 1], ["auto_off_min", "min", 0, 600, 1],
    ["pause_between", "bool"], ["pause_blackout", "bool"], ["pause_standby", "bool"]],
};
// More machine settings… (inside the Machine & safety card)
const MORE = [["start_delay_s", "s", 0, 600, 1], ["min_gap_s", "s", 0, 600, 1], ["warm_up_s", "s", 0, 1800, 5],
  ["boost_level", "pct", 0, 100, 1], ["boost_s", "s", 0, 120, 0.5], ["boost_cooldown_s", "s", 0, 600, 1],
  ["machine", "machine"], ["machine_type", "mtype"], ["machine_mode", "mmode"], ["min_useful", "pct", 0, 100, 1],
  ["fan.min", "pct", 0, 100, 1], ["test_level", "pct", 0, 100, 1], ["level", "pct", 0, 100, 1], ["default_mode", "mode"]];
const UNIT = { pct: "haze.u_pct", s: "haze.u_s", min: "haze.u_min" };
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
    if (key === "fan") {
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

// a desk fader: the drawn fill and cap follow a native upright range laid over the track (touch, mouse, wheel, keys)
function fader(id, name, cls, send) {
  const inp = el("input", { type: "range", min: 0, max: 100, step: 1, id, "aria-label": name, "aria-orientation": "vertical" });
  const box = el("div", { class: "hz-fader " + cls, id: id + "-strip" },
    el("output", { id: id + "-v" }),
    el("div", { class: "hz-track" }, el("div", { class: "hz-min" }), el("div", { class: "hz-fill" }), el("div", { class: "hz-cap" }), inp),
    el("span", { class: "hz-name", text: name }), el("span", { class: "hz-sub", id: id + "-sub" }));
  let last = 0;
  inp.addEventListener("input", () => {
    drawFader(id, +inp.value);
    const now = performance.now();
    if (now - last > 60) { last = now; send(inp.value / 100); }
  });
  inp.addEventListener("change", () => send(inp.value / 100));
  return box;
}

function drawFader(id, pct, minPct = null) {
  const box = $(`#${id}-strip`);
  if (!box) return;
  $(`#${id}-v`).textContent = `${Math.round(pct)} %`;
  box.querySelector(".hz-fill").style.height = `${pct}%`;
  box.querySelector(".hz-cap").style.bottom = `${pct}%`;
  const m = box.querySelector(".hz-min");
  m.style.display = minPct == null ? "none" : "";
  if (minPct != null) m.style.height = `${minPct}%`;
}

function tile(mode, extra = {}) {
  return el("button", { type: "button", class: "hz-tile", "data-hz-mode": mode, "aria-pressed": "false", ...extra },
    el("span", { class: "t" }, el("span", { text: t("hazetab.tile_" + mode) }), el("span", { class: "badge-on", text: t("hazetab.on_badge") })),
    el("span", { class: "d", text: t("hazetab.tile_" + mode + "_d") }),
    el("span", { class: "n", "data-n": mode }), el("span", { class: "s", "data-s": mode }));
}

function build() {
  $("#hz-faders").replaceChildren(
    fader("hz-level", t("hazetab.fader_haze"), "haze", (v) => cmd("haze", { action: "level", level: v, target: "mode" })),
    fader("hz-fan", t("hazetab.fader_fan"), "fan", (v) => cmd("haze", { action: "fan_level", level: v })));
  const boost = tile("boost", { id: "hz-boost", class: "hz-tile hold perform" });
  boost.addEventListener("pointerdown", (e) => { e.preventDefault(); boost.classList.add("held"); cmd("haze", { action: "boost" }); });
  const up = () => { if (boost.classList.contains("held")) { boost.classList.remove("held"); cmd("haze", { action: "release" }); } };
  boost.addEventListener("pointerup", up);
  boost.addEventListener("pointerleave", up);
  $("#hz-modes").replaceChildren(
    ...["off", "manual", "pulse"].map((m) => tile(m, { onclick: () => cmd("haze", { action: m }) })), boost);
  $("#hz-timeline").replaceChildren(
    el("div", { class: "hz-next" }, el("span", { id: "hz-next-lbl", text: t("hazetab.next_pulse_in") }), el("b", { id: "hz-next" }, "–")),
    el("div", { class: "hz-tl" },
      el("div", { class: "hz-tl-scale" }, el("span", { text: t("hazetab.tl_last") }), el("span", { text: t("hazetab.tl_now") }),
        el("span", { text: t("hazetab.tl_next") })),
      el("div", { class: "hz-tl-bar", id: "hz-tl-bar", role: "img", "aria-label": t("hazetab.tl_aria") })),
    el("div", { class: "hz-tl-legend" },
      el("span", {}, t("hazetab.tl_output") + " ", el("b", { id: "hz-out-now" })),
      el("span", { id: "hz-fan-now-row" }, t("hazetab.tl_fan") + " ", el("b", { id: "hz-fan-now" })),
      el("span", {}, el("span", { class: "hz-key" }), " " + t("hazetab.tl_haze") + " ", el("span", { class: "hz-key fan" }), " " + t("hazetab.tl_fan_key"))),
    el("dl", { class: "hidden", id: "hz-status" }));
  const card = (b, fields, title) => el("div", { class: "hz-block", "data-block": b },
    el("h3", {}, el("span", { text: title }), hint("b_" + b)), ...fields.map(field));
  const more = el("details", { class: "hz-more", id: "hz-more-machine" },
    el("summary", { id: "hz-more-open", text: t("hazetab.more_machine") }),
    ...MORE.map(field),
    el("button", { class: "mini", id: "hz-test", title: t("haze.test_tip"),
      onclick: () => attempt(() => api("POST", "/api/haze/test", { mode: "machine" }), t("hazetab.testing")) }, t("haze.test")));
  const protect = card("protect", BLOCKS.protect, t("hazetab.b_protect"));
  protect.append(el("p", { class: "muted", id: "hz-ontime" }), more);
  $("#hz-tab").replaceChildren(card("auto", BLOCKS.auto, t("hazetab.b_auto")), card("fan", BLOCKS.fan, t("hazetab.b_fan")), protect);
  built = true;
}

// the timeline: the last 5 min of pulses (yellow) and fan above idle (cyan), now, and the next pulse (dashed)
function drawTimeline(h) {
  const hist = h.history || { window_s: 300, pulses: [], fan: [] };
  const back = hist.window_s || 300, ahead = 120, span = back + ahead;
  const x = (ago) => ((back - ago) / span) * 100; // seconds ago -> % from the left
  const bar = $("#hz-tl-bar");
  const parts = [...(hist.pulses || []).map(([s, e]) => el("div", { class: "p", style: `left:${x(s)}%;width:${Math.max(0.4, x(e) - x(s))}%` })),
    ...(hist.fan || []).map(([s, e]) => el("div", { class: "f", style: `left:${x(s)}%;width:${Math.max(0.4, x(e) - x(s))}%` }))];
  const nxt = h.mode === "pulse" && h.next_pulse_s != null && h.next_pulse_s > 0 && h.next_pulse_s < ahead ? h.next_pulse_s : null;
  if (nxt != null) {
    const w = ((hist.pulse_on_s || 1) / span) * 100;
    parts.push(el("div", { class: "p next", style: `left:${x(-nxt)}%;width:${Math.max(0.6, w)}%` }));
  }
  parts.push(el("div", { class: "now", style: `left:${x(0)}%` }));
  const sig = JSON.stringify([hist.pulses, hist.fan, nxt == null ? null : Math.round(nxt)]);
  if (bar.dataset.sig !== sig) { bar.dataset.sig = sig; bar.replaceChildren(...parts); }
  const pulsing = h.mode === "pulse" && h.pulse_left_s != null;
  // one line, as design D: the label says which countdown it is
  $("#hz-next-lbl").textContent = t(pulsing ? "hazetab.pulse_on_for" : "hazetab.next_pulse_in");
  $("#hz-next").textContent = h.mode !== "pulse" ? "–" : pulsing ? mmss(h.pulse_left_s) : mmss(h.next_pulse_s ?? 0);
  $("#hz-out-now").textContent = `${Math.round((h.level || 0) * 100)} %`;
  $("#hz-fan-now").textContent = `${Math.round(h.fan_pct ?? 0)} %`;
  $("#hz-fan-now-row").classList.toggle("hidden", h.machine_mode !== "2ch");
}

function drawTiles(h, set) {
  const fan = set.fan || {};
  const twoCh = h.machine_mode === "2ch";
  const fanTxt = twoCh ? " · " + t("hazetab.fan_" + (fan.mode || "fixed")) + ` ${Math.round(fan.level ?? 0)} %` : "";
  const pl = set.pulse_level ?? set.level ?? 0;
  const n = {
    off: "",
    manual: t("hazetab.tile_manual_n", { level: Math.round(set.level ?? 0) }) + fanTxt,
    pulse: t("hazetab.tile_pulse_n", { level: Math.round(pl), on: set.pulse_on_s ?? 0, every: set.pulse_every_s ?? 0 }),
    boost: t("hazetab.tile_boost_n", { level: Math.round(set.boost_level ?? 100), max: set.max_on_s ?? 0, rest: set.rest_s ?? 0 }),
  };
  const s = {
    off: "", manual: h.mode === "manual" ? buttonText(h) : "",
    pulse: h.mode === "pulse" ? (h.pulse_left_s != null ? t("hazetab.state_on", { t: mmss(h.pulse_left_s) })
      : t("hazetab.tile_next", { t: mmss(h.next_pulse_s ?? 0) })) : "",
    boost: h.boosting ? t("hazetab.state_boost") : h.boost_cooldown_s > 0 ? t("hazetab.tile_cooling", { t: mmss(h.boost_cooldown_s) })
      : t("hazetab.tile_ready"),
  };
  for (const b of document.querySelectorAll("#hz-modes [data-hz-mode]")) {
    const m = b.dataset.hzMode;
    const on = m === "boost" ? !!h.boosting : h.mode === m && !h.boosting;
    b.classList.toggle("on", on);
    b.setAttribute("aria-pressed", on ? "true" : "false");
    b.querySelector("[data-n]").textContent = n[m];
    const st = b.querySelector("[data-s]");
    st.textContent = s[m];
    st.classList.toggle("ready", m === "boost" && !h.boosting && !(h.boost_cooldown_s > 0));
  }
}

function presetBar(h) {
  const presets = h.presets || [];
  const box = $("#hz-presets");
  const sig = JSON.stringify([presets.map((p) => p.name), h.preset, h.modified, live.state?.gig_lock]);
  if (box.dataset.sig === sig) return;
  box.dataset.sig = sig;
  box.replaceChildren(...[
    el("span", { class: "lbl", text: t("hazetab.preset_label") }),
    ...presets.map((p) => el("button", { class: "hz-preset" + (h.preset === p.name ? " sel" : ""), "data-hz-preset": p.name,
      title: p.pulse_every_s ? t("hazetab.preset_tip", { level: p.pulse_level, on: p.pulse_on_s, every: p.pulse_every_s }) : `${p.level} %`,
      onclick: () => cmd("haze", { action: "preset", preset: p.name }) }, p.name)),
    el("span", { class: "hz-sep" }),
    el("button", { id: "hz-less", onclick: () => cmd("haze", { action: "less" }) }, t("hazetab.less")),
    el("button", { id: "hz-more", onclick: () => cmd("haze", { action: "more" }) }, t("hazetab.more")),
    el("button", { id: "hz-pulse-now", onclick: () => cmd("haze", { action: "pulse_now" }) }, t("hazetab.pulse_now")),
    h.modified ? el("span", { class: "badge", id: "hz-modified", text: t("hazetab.modified") }) : null,
    el("span", { class: "grow" }),
    el("button", { id: "hz-save-as", class: "hz-admin", onclick: async () => {
      const name = (prompt(t("hazetab.save_as_prompt")) || "").trim();
      if (name) await attempt(() => api("POST", "/api/haze/preset", { name }), t("hazetab.saved"));
    } }, t("hazetab.save_as")),
    h.preset && presets.some((p) => p.name === h.preset && p.pulse_every_s) ? el("button", { id: "hz-update", class: "hz-admin", onclick: () =>
      attempt(() => api("POST", "/api/haze/preset", { name: h.preset, update: true }), t("hazetab.saved")) }, t("hazetab.update")) : null,
    el("button", { id: "hz-manage", class: "hz-admin", onclick: () => manage(h) }, t("hazetab.manage"))].filter(Boolean));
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
  $("#hz-machine-line").textContent = h.machine_name
    ? [h.machine_name, t("hazetab.channels", { n: h.machine_channels }), h.machine_address].filter(Boolean).join(" · ") : t("hazetab.no_machine");
  $("#hz-duty").replaceChildren(t("hazetab.chip_duty") + " ", el("b", { text: `${Math.round(h.duty_10min_pct || 0)} %` }));
  $("#hz-today").replaceChildren(t("hazetab.chip_today") + " ", el("b", { text: mmss(h.today_s || 0) }));
  presetBar(h);
  const set = h.settings || {};
  const twoCh = h.machine_mode === "2ch";
  const mach = $("[data-hz=machine]");
  const ms = (h.machines || []).join("|");
  if (mach && mach.dataset.ms !== ms) {
    mach.dataset.ms = ms;
    mach.replaceChildren(el("option", { value: "" }, t("hazetab.machine_all")), ...(h.machines || []).map((m) => el("option", { value: m }, m)));
  }
  // G1: machine type / mode pickers and the fan card / fader (2 ch only)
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
  document.querySelector('#hz-tab [data-block="fan"]')?.classList.toggle("hidden", !twoCh);
  $("#hz-fan-strip").classList.toggle("hidden", !twoCh);
  document.querySelector('#hz-tab [data-hz="fan.min"]')?.closest(".hz-field")?.classList.toggle("hidden", !twoCh);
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
  drawTiles(h, set);
  // HAZE: the level of the mode in use (Auto: the pulse level; else the manual level); FAN: the fan level
  const lv = $("#hz-level");
  const lvPct = h.mode === "pulse" ? (set.pulse_level ?? set.level ?? 0) : (set.level ?? 0);
  if (document.activeElement !== lv) { lv.value = String(Math.round(lvPct)); drawFader("hz-level", lvPct); }
  $("#hz-level-sub").textContent = t(h.mode === "pulse" ? "hazetab.fader_pulse" : "hazetab.fader_manual");
  const fan = set.fan || {};
  const fv = $("#hz-fan");
  if (twoCh && document.activeElement !== fv) { fv.value = String(Math.round(fan.level ?? 0)); drawFader("hz-fan", fan.level ?? 0, fan.min ?? 0); }
  $("#hz-fan-sub").textContent = t("hazetab.fader_fan_min", { min: Math.round(fan.min ?? 0) });
  drawTimeline(h);
  // the status list (kept for Claude-free checks and screen readers; the strip and tiles show the same)
  const rows = [[t("hazetab.s_state"), buttonText(h) + (h.paused ? ` · ${t("hazetab.paused_" + h.paused)}` : "")],
    [t("hazetab.s_preset"), h.preset ? h.preset + (h.modified ? ` (${t("hazetab.modified")})` : "") : "–"],
    [t("hazetab.s_on_time"), t("hazetab.on_time", { session: mmss(h.on_time_s || 0), today: mmss(h.today_s || 0) })]];
  const status = $("#hz-status");
  const statusKey = JSON.stringify(rows);
  if (status.dataset.key !== statusKey) {
    status.dataset.key = statusKey;
    status.replaceChildren(...rows.flatMap(([a, b]) => [el("dt", { text: a }), el("dd", { text: b })]));
  }
  $("#hz-ontime").textContent = t("hazetab.on_time", { session: mmss(h.on_time_s || 0), today: mmss(h.today_s || 0) })
    + (h.paused ? ` · ${t("hazetab.paused_" + h.paused)}` : "");
}

export function init() {
  initButton();
  onState((s) => { renderButton(s.haze); refresh(); });
  onShow("haze", () => refresh(true));
}
