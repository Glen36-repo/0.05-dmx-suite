// v15 Looks (Autopilot page, replaces Presets). Playing now: a chip per layer with a padlock (locked = kept on
// Re-roll unlocked) and More like this. Saved looks: tap one to hold it (the Autopilot stops changing the look until
// you exit), tap the playing one again to exit; ⋯ = Update with now, Rename, Save as a scene, Add to setlist,
// Delete; + Save this look. Moments: Walk-on, Walk-off, Between songs with what they play and Edit. The banner says
// whether the Autopilot is choosing (green) or a look is held (amber, with Hold mode and Back). Holding and exiting
// are performance controls (gig lock is fine); saving, renaming and deleting are store edits.
import { api, attempt, get, toast } from "../api.js";
import { $, busy, el } from "../dom.js";
import { t } from "../i18n.js";
import { onShow } from "../nav.js";
import { live, onState } from "../state.js";
import { stateText } from "./apkey.js";
import { standbyTile } from "./standby.js";

const LAYERS = ["move", "colour", "palette", "feel"];
const LAYER_TEXT = { move: () => t("looks.layer_move"), colour: () => t("looks.layer_colour"), palette: () => t("looks.layer_palette"),
  feel: () => t("looks.layer_feel") };
const HOLD_TEXT = { exit: () => t("looks.hold_exit"), song: () => t("looks.hold_song") };
const locks = new Set(); // kept on Re-roll unlocked (this screen)
let fx = null, presets = {}, cfg = null;
let menuFor = null;

const act = (action, params = {}) => attempt(() => api("POST", "/api/autopilot/action", { action, ...params }));
const mmss = (s) => { s = Math.max(0, Math.round(s)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
const slug = (s) => s.trim().toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
const label = (id) => (fx?.items || []).find((i) => i.id === id)?.label || id || t("looks.no_move");
const palName = (k) => fx?.palettes?.[k]?.name || k;
const swatches = (k) => fx?.palettes?.[k]?.swatches || [];

function describe(look) {
  if (!look) return "";
  if (look.scene) return live.cat?.scenes?.[look.scene] || look.scene;
  return [label(look.move), label(look.colour), look.palette ? palName(look.palette) : ""].filter(Boolean).join(" · ");
}

function banner(a) {
  // redraw-ok: banner text and buttons, rebuilt only on a change (#71)
  const b = $("#look-banner");
  const held = a?.held_look;
  // v23: rebuilt only when its structure changes; the ticking times are updated in place, so Back and the hold
  // buttons aren't swapped out under a finger 10 times a second
  const sig = JSON.stringify([held ? 1 : 0, !!a?.on, a?.mood, a?.hold_mode, a?.held_name, !!a?.between, !!a?.hold,
    held ? cfg?.moods?.[a.mood] : null]);
  if (b.dataset.sig === sig) {
    if (held) { const el_ = $("#look-held-for"); if (el_) el_.textContent = ` · ${mmss(a.held_for_s || 0)} · `; }
    else { const el_ = $("#look-choosing"); if (el_) el_.textContent = a?.on ? t("looks.choosing", { s: Math.round(a.next_change_s ?? 0) }) : t("looks.off"); }
    return;
  }
  b.dataset.sig = sig;
  b.className = "look-banner " + (held ? "held" : a?.on ? "choosing" : "off");
  const key = el("div", { class: "look-key" }, el("b", { text: held ? t("looks.look") : t("apkey.name") }),
    el("span", { text: held ? a.held_name : stateText(a) }));
  if (!held) {
    const text = a?.on ? t("looks.choosing", { s: Math.round(a.next_change_s ?? 0) }) : t("looks.off");
    return b.replaceChildren(key, el("span", { class: "grow", id: "look-choosing", text }));
  }
  const lookS = Math.round(Number(cfg?.moods?.[a.mood] ?? 0));
  const mode = el("span", { class: "seg-row", id: "look-hold-mode" }, el("span", { class: "muted", text: t("looks.hold") }),
    ...["exit", "song", "look"].map((m) => el("button", { type: "button", class: a.hold_mode === m ? "on" : "", "data-mode": m,
      onclick: () => act("look_mode", { mode: m }) }, m === "look" ? t("looks.hold_look", { s: lookS }) : HOLD_TEXT[m]())));
  b.replaceChildren(key,
    el("span", { class: "grow" }, el("b", { text: t("looks.holding", { name: a.held_name }) }),
      el("span", { id: "look-held-for", text: ` · ${mmss(a.held_for_s || 0)} · ` }), el("span", { class: "muted", text: t(a.on ? "looks.paused" : "looks.paused_off") })),
    mode,
    el("button", { type: "button", class: "look-back", id: "look-back", onclick: () => act("look_exit") }, t(a.on ? "looks.back" : "looks.back_off")));
}

function chips(s) {
  // redraw-ok: lock chips (buttons) (#71)
  const a = s.autopilot, pick = (a?.held_look ? s.ride?.pick : a?.pick) || s.ride?.pick || {};
  const held = !!a?.held_look;
  const text = { move: label(pick.move), colour: label(pick.colour), palette: palName(pick.palette), feel: "" };
  $("#look-chips").replaceChildren(
    ...LAYERS.map((k) => el("button", { type: "button", class: "look-chip" + (locks.has(k) ? " locked" : ""), "data-layer": k,
      disabled: held || undefined, "aria-pressed": String(locks.has(k)),
      onclick: () => { if (locks.has(k)) locks.delete(k); else locks.add(k); chips(live.state); } },
    el("span", { class: "padlock", "aria-hidden": "true", text: locks.has(k) ? "🔒" : "🔓" }),
    el("span", { text: LAYER_TEXT[k]() + (text[k] ? ` · ${text[k]}` : "") }))),
    el("button", { type: "button", id: "look-reroll", class: "primary", disabled: held || undefined,
      onclick: () => attempt(() => api("POST", "/api/autopilot/reroll", { locks: [...locks] })) }, t("looks.reroll")),
    el("button", { type: "button", id: "look-more", disabled: held || undefined, onclick: more }, t("autopilot.more")));
}

async function more() {
  const r = await attempt(() => api("POST", "/api/autopilot/more", { n: 4 }));
  if (r) $("#ride-variations").replaceChildren(...r.picks.map((p, i) => el("button", {
    onclick: () => attempt(() => api("POST", "/api/autopilot/play", { pick: p })) }, t("autopilot.variation", { n: i + 1, palette: p.palette }))));
}

function tiles(a) {
  // redraw-ok: look tiles (buttons) (#71)
  const held = a?.held_look;
  $("#look-tiles").replaceChildren(...Object.entries(presets).map(([k, p]) => {
    const playing = held === k;
    return el("div", { class: "look-tile" + (playing ? " playing" : ""), "data-look": k },
      el("button", { type: "button", class: "look-hit", title: playing ? t("looks.tap_exit") : t("looks.tap_hold"),
        onclick: () => (playing ? act("look_exit") : act("look_hold", { preset: k })) },
      el("span", { class: "pal-sw" }, ...swatches(p.pick.palette).map((c) => el("i", { style: `background:${c}` }))),
      el("span", { class: "look-name" }, ...(playing ? [el("span", { text: "▶ " })] : []), el("span", { text: p.name }),
        ...(playing ? [el("span", { class: "badge playing", text: `${t("looks.playing")} ${mmss(a.held_for_s || 0)}` })] : [])),
      el("span", { class: "muted look-sub", text: playing ? t("looks.tap_exit") : [label(p.pick.move), label(p.pick.colour)].join(" · ") })),
      el("button", { type: "button", class: "look-more", "aria-label": t("looks.menu"), "aria-haspopup": "menu",
        onclick: (e) => openMenu(k, p, e.currentTarget) }, "⋯"));
  }),
  el("button", { type: "button", class: "look-tile look-add", id: "look-save", onclick: saveNow }, t("looks.save_now")));
}

function moments() {
  // redraw-ok: buttons only, no inputs; the state-driven caller (update) waits while one is pressed (busy, #71)
  if (!cfg) return;
  const edit = (id) => {
    const d = $("#ap-settings");
    d.open = true;
    $(id)?.scrollIntoView({ block: "center", behavior: "smooth" });
  };
  const tile = (name, look, which, id) => el("div", { class: "look-tile moment", "data-moment": which },
    el(which === "between" ? "div" : "button", { type: "button", class: "look-hit", ...(which === "between" ? {} : { onclick: () => act(which) }) },
      el("span", { class: "look-name", text: name }), el("span", { class: "muted look-sub", text: describe(look) })),
    el("button", { type: "button", class: "mini", "data-edit": which, onclick: () => edit(id) }, t("looks.edit")));
  $("#look-moments").replaceChildren(
    tile(t("between.walk_on"), cfg.walk_on, "walk_on", "#bt-walk_on"),
    tile(t("between.walk_off"), cfg.walk_off, "walk_off", "#bt-walk_off"),
    tile(t("between.title"), cfg.between?.look, "between", "#bt-look"),
    standbyTile()); // v27: STANDBY beside the other moments (tap = on / off, Edit = its settings)
}

// ---------------------------------------------------------------- the ⋯ menu and saving

function closeMenu() { $("#look-menu")?.remove(); menuFor = null; }

function openMenu(k, p, btn) {
  if (menuFor === k) return closeMenu();
  closeMenu();
  menuFor = k;
  const item = (id, text, fn, cls = "") => el("button", { role: "menuitem", class: cls, "data-act": id, onclick: async () => { closeMenu(); await fn(); } }, text);
  const lists = Object.entries(live.cat?.setlists || {});
  const m = el("div", { class: "haze-menu", id: "look-menu", role: "menu" },
    item("update", t("looks.update"), () => putPreset(k, { name: p.name, tags: p.tags })),
    item("rename", t("looks.rename"), async () => {
      const name = (prompt(t("looks.rename_to"), p.name) || "").trim();
      if (name && name !== p.name) await putPreset(k, { name, tags: p.tags, pick: p.pick });
    }),
    item("scene", t("looks.as_scene"), async () => {
      const id = slug(prompt(t("autopilot.capture_name"), k) || "");
      if (id) await attempt(() => api("POST", "/api/capture", { key: id, name: p.name, pick: p.pick }), t("autopilot.captured", { id }));
    }),
    ...lists.map(([sk, sl]) => item("setlist", t("looks.add_to", { name: sl.name }), () => addToSetlist(sk, k, p))),
    item("delete", t("looks.delete"), async () => {
      if (!confirm(t("looks.confirm_delete", { name: p.name }))) return;
      if (await attempt(() => api("POST", "/api/store/preset", { action: "delete", id: k }), t("looks.deleted"))) load();
    }, "danger-text"));
  document.body.append(m);
  const r = btn.getBoundingClientRect();
  const h = m.getBoundingClientRect().height; // opens upward when there's no room below (a tile near the bottom)
  m.style.top = `${r.bottom + 4 + h <= window.innerHeight - 8 ? r.bottom + 4 : Math.max(8, r.top - 4 - h)}px`;
  m.style.left = `${Math.max(8, Math.min(window.innerWidth - 280, r.right - 260))}px`;
}

async function putPreset(id, body) {
  if (await attempt(() => api("POST", "/api/store/preset", { id, ...body }), t("autopilot.preset_saved", { id }))) load();
}

async function saveNow() {
  const name = (prompt(t("autopilot.preset_name")) || "").trim();
  const id = slug(name);
  if (id) await putPreset(id, { name });
}

async function addToSetlist(sk, k, p) {
  const data = await attempt(() => get(`/api/store/setlist/${encodeURIComponent(sk)}`));
  if (!data) return;
  data.songs = [...(data.songs || []), { name: p.name, preset: k }];
  await attempt(() => api("PUT", `/api/store/setlist/${encodeURIComponent(sk)}`, { data }), t("looks.added", { name: data.name }));
}

// ---------------------------------------------------------------- live

let lastKey = "";
let lastSb = "";
function update(s) {
  if (!fx || !$("#page-autopilot.on")) return;
  const a = s.autopilot;
  banner(a);
  // redraw the chips and tiles only when what they show changes (the banner's timer ticks every frame)
  const key = JSON.stringify([a?.held_look, a?.held_for_s != null ? Math.floor(a.held_for_s) : null, a?.pick, s.ride?.pick, [...locks]]);
  if (key !== lastKey) {
    lastKey = key;
    chips(s);
    tiles(a);
  }
  const sb = s.standby; // v27: the STANDBY moment tile follows the key (on / slot / scene)
  const sbKey = JSON.stringify([sb?.standby, sb?.standby_slot, sb?.standby_scene, sb?.slots, sb?.default]);
  if (sbKey !== lastSb && !busy($("#look-moments"))) { // not mid-press (#71)
    lastSb = sbKey;
    moments();
  }
}

export async function load() {
  try {
    const [f, pr, ap] = await Promise.all([get("/api/fx"), get("/api/presets"), get("/api/autopilot?n=1")]);
    fx = f;
    presets = pr;
    cfg = ap.config;
  } catch (e) {
    toast(e.message, true);
    return;
  }
  lastKey = "";
  moments();
  if (live.state) update(live.state);
}

export function init() {
  onShow("autopilot", load);
  onState(update);
  document.addEventListener("pointerdown", (e) => { if (!e.target.closest("#look-menu, .look-more")) closeMenu(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeMenu(); });
}
