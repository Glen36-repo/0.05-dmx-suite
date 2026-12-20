// Autopilot page (v3.4 "Ride page"): ride the auto show live. Autopilot, mood and hold along the top; Move FX,
// Flash FX, Colour FX and (v7) the palette bank across; ride faders below (v11: no drum FX); the
// haze controls stay alongside (separate: the auto show never touches haze). Big touch targets.
// "Learn" makes any control MIDI/OSC-learnable: tap it, then hit a pad or press a pedal.
import { api, attempt, cmd, get, toast } from "../api.js";
import { $, el } from "../dom.js";
import { StageView } from "../stageview.js";
import { t } from "../i18n.js";
import { infoButton } from "../info.js";
import { go, onLeave, onShow } from "../nav.js";
import { picker } from "../picker.js";
import { review } from "./review.js";
import { live, onCatalogue, onState } from "../state.js";

let fx = null; // /api/fx
let grid = null;
let learning = false;
let excluding = false; // Exclude mode: a tap on a type leaves it out of the autopilot (or puts it back)
const HOLD_MS = 600; // v8: long-press (or right-click) a type opens its settings panel
let bank = ""; // fader tab: "" = everything, or move / colour
const FADERS = ["speed", "fade", "fan", "size", "shift"];
const CLASSES = ["head", "wash", "pixel", "strobe", "effect"];

function act(action, params = {}, level) {
  if (learning) {
    learning = false;
    $("#ride-learn").classList.remove("sel");
    return attempt(() => api("POST", "/api/autopilot/learn", { action, params }), (r) => r.message);
  }
  return attempt(() => api("POST", "/api/autopilot/action", { action, ...params, ...(level !== undefined ? { level } : {}) }));
}

function fxTitle(item) {
  return `${item.label} · ${t("autopilot.busy", { n: Math.round(item.busy * 100) })}` + (item.excluded ? ` · ${t("autopilot.excluded_tip")}` : "")
    + ` · ${t("fxp.hold_tip")}`;
}

// v8: the priority badge (0-5) on a tile, its own touch target; a tap steps 1 -> 5 -> 1 (never to 0)
function badge(item, b, key) {
  const p = el("span", { class: "prio", role: "button", tabindex: 0, "data-prio": String(item.priority ?? 3),
                         "aria-label": t("fxp.badge_tip", { n: item.priority ?? 3 }), title: t("fxp.badge_tip", { n: item.priority ?? 3 }) },
    String(item.priority ?? 3));
  const step = async (e) => {
    e.preventDefault();
    e.stopPropagation();
    if (live.state?.gig_lock) return toast(t("fxp.locked"), true);
    try {
      const r = await api("POST", "/api/autopilot/fx", { action: "priority", ...key });
      item.priority = r.priority;
      item.excluded = r.priority === 0;
      p.textContent = p.dataset.prio = String(r.priority);
      p.title = t("fxp.badge_tip", { n: r.priority });
      b.classList.toggle("excluded", item.excluded);
    } catch (err) { toast(err.message, true); }
  };
  for (const ev of ["pointerdown", "pointerup"]) p.addEventListener(ev, (e) => e.stopPropagation()); // no long-press, no play
  p.addEventListener("click", step);
  p.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") step(e); });
  const dot = el("span", { class: "ovr" + (item.overridden ? "" : " hidden"), title: t("fxp.changed") });
  b.append(dot, p);
  return b;
}

// a type button: tap plays it (or, in Exclude mode, leaves it out / puts it back); hold or right-click for its settings
// v22 item 6: L / M / H on Move FX, Colour FX and palette tiles - which Autopilot sets it plays in (lit = on). Each
// letter is its own touch target (like the priority badge): a tap toggles that set and saves at once, never plays the
// tile. Same setting as the Moods ticks in the settings panel. Shown read-only under gig lock.
function moodRow(item, save) {
  const row = el("span", { class: "tags fx-moods" });
  const draw = () => row.replaceChildren(...MOODS.map((m) => {
    const on = (item.moods || []).includes(m);
    const name = t("autopilot.mood_" + m);
    const s = el("span", { class: on ? "lit" : "", "data-mood": m, role: "button", tabindex: 0,
      "aria-pressed": on ? "true" : "false", "aria-disabled": live.state?.gig_lock ? "true" : "false",
      "aria-label": t(on ? "autopilot.mood_tap_off" : "autopilot.mood_tap_on", { mood: name }),
      title: t(on ? "autopilot.mood_tap_off" : "autopilot.mood_tap_on", { mood: name }), text: name.charAt(0) });
    const tap = async (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (live.state?.gig_lock) return toast(t("fxp.locked"), true);
      const was = [...(item.moods || [])];
      const want = MOODS.filter((x) => (x === m ? !on : was.includes(x)));
      item.moods = want; // shown at once; put back if the laptop says no
      draw();
      try {
        await save(want);
        toast(t("autopilot.moods_saved", { name: item.label || item.name, moods: want.map((x) => t("autopilot.mood_" + x)).join(" ") || t("autopilot.moods_none") }));
      } catch (err) {
        item.moods = was;
        draw();
        toast(err.message, true);
      }
    };
    for (const ev of ["pointerdown", "pointerup"]) s.addEventListener(ev, (e) => e.stopPropagation()); // no long-press, no play
    s.addEventListener("click", tap);
    s.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") tap(e); });
    return s;
  }));
  draw();
  return row;
}

// bug run 09/12/2026 B3: where a shape Move FX's size comes from: Master, its own metres, or As before (ignores Master)
export function sizeSourceText(size) {
  if (!size || size === "none") return "";
  if (size === "master") return t("master.src_master");
  if (size === "as_before") return t("master.src_as_before");
  return t("master.src_own", { m: (+size).toFixed(1) });
}
function sizeSource(item) {
  const txt = item.bank === "move" ? sizeSourceText(item.size) : "";
  if (!txt) return null;
  const kind = item.size === "master" || item.size === "as_before" ? item.size : "own";
  return el("span", { class: "fx-size", "data-size": kind, text: txt, title: t(kind === "master" ? "master.src_master_tip" : "master.src_ignores_tip") });
}

function fxButton(item, onClick, b = null, toggle = toggleExcluded, key = { item: item.id }) {
  b = b || el("button", { class: "ride-fx" + (item.excluded ? " excluded" : ""), "data-fx": item.id, title: fxTitle(item) },
    el("span", { class: "lbl", text: item.label }),
    sizeSource(item),
    item.bank === "move" || item.bank === "colour"
      ? moodRow(item, (moods) => api("POST", "/api/autopilot/fx", { action: "moods", items: [item.id], moods })) : null);
  badge(item, b, key);
  let timer = null, held = false;
  const cancel = () => { clearTimeout(timer); timer = null; };
  b.addEventListener("pointerdown", (e) => {
    if (e.button > 0) return;
    held = false;
    cancel();
    timer = setTimeout(() => { held = true; timer = null; navigator.vibrate?.(15); openPanel(key); }, HOLD_MS);
  });
  for (const ev of ["pointerup", "pointerleave", "pointercancel"]) b.addEventListener(ev, cancel);
  b.addEventListener("contextmenu", (e) => { e.preventDefault(); if (!held) openPanel(key); }); // right-click; a long touch mustn't open the browser's menu
  b.addEventListener("click", (e) => {
    if (held) { held = false; e.preventDefault(); return; } // the long-press already did its job
    if (excluding && !learning) return toggle(item, b);
    onClick();
  });
  return b;
}

// ---------------------------------------------------------------- v8 FX settings panel

const num0 = (v) => (v === "" || v === null || v === undefined ? null : +v);

let panelPoints = []; // v8: the rig's saved points, for point settings

// an ordered list of points: add from a dropdown, move up / down, remove (Point tour, per head lists)
function pointList(value, onChange, max = 0) {
  const box = el("div", { class: "fxp-plist" });
  let list = [...(value || [])];
  const draw = () => {
    const add = el("select", { "aria-label": t("fxp.add_point") }, el("option", { value: "" }, t("fxp.add_point")),
      ...panelPoints.map((n) => el("option", { value: n }, n)));
    add.onchange = () => { if (add.value) { list = max === 1 ? [add.value] : [...list, add.value]; onChange(list); draw(); } };
    box.replaceChildren(...list.map((n, i) => el("span", { class: "chip", "data-name": n }, n,
      el("button", { type: "button", class: "link", title: t("fxp.up"), disabled: i === 0 || undefined,
                     onclick: () => { [list[i - 1], list[i]] = [list[i], list[i - 1]]; onChange(list); draw(); } }, "▲"),
      el("button", { type: "button", class: "link", title: t("fxp.remove"),
                     onclick: () => { list.splice(i, 1); onChange(list); draw(); } }, "✕"))),
    max && list.length >= max ? null : add);
  };
  draw();
  return box;
}

function pointsInput(p, id) { // point (one), points (ordered list) or head_points (a list per moving head)
  const has = p.value !== undefined && p.value !== null && JSON.stringify(p.value) !== JSON.stringify(p.default);
  const box = el("div", { id, class: "fxp-points", "data-key": p.key, "data-kind": p.kind });
  let val = has ? JSON.parse(JSON.stringify(p.value)) : null;
  const put = () => { box.dataset.value = val === null || (Array.isArray(val) && !val.length) || (val && typeof val === "object" && !Array.isArray(val) && !Object.keys(val).length) ? "" : JSON.stringify(val); };
  if (p.kind === "point") {
    const sel = el("select", {}, el("option", { value: "" }, t("fxp.default", { v: p.default ?? t("fxp.none") })),
      ...panelPoints.map((n) => el("option", { value: n }, n)));
    sel.value = val || "";
    sel.onchange = () => { val = sel.value || null; put(); };
    box.append(sel);
  } else if (p.kind === "points") {
    box.append(pointList(val || [], (l) => { val = l; put(); }));
  } else {
    val = val || {};
    const heads = (live.cat?.fixtures || []).filter((f) => f.moves).map((f) => f.id);
    for (const h of heads) {
      box.append(el("div", { class: "fxp-head-row" }, el("span", { class: "muted", text: h }),
        pointList(val[h] || [], (l) => { if (l.length) val[h] = l; else delete val[h]; put(); })));
    }
  }
  put();
  return box;
}

function paramInput(p) {
  const id = `fxp-p-${p.key}`;
  if (["point", "points", "head_points"].includes(p.kind)) {
    return el("div", { class: "fxp-field wide", title: p.help || "" }, el("span", { text: p.label }), pointsInput(p, id));
  }
  const has = p.value !== undefined && JSON.stringify(p.value) !== JSON.stringify(p.default);
  let inp;
  if (p.kind === "bool") {
    inp = el("select", { id }, el("option", { value: "" }, t("fxp.default", { v: p.default ? t("fxp.on") : t("fxp.off") })),
      el("option", { value: "true" }, t("fxp.on")), el("option", { value: "false" }, t("fxp.off")));
    inp.value = has ? String(!!p.value) : "";
  } else if (p.kind === "choice") {
    inp = el("select", { id }, el("option", { value: "" }, t("fxp.default", { v: p.default ?? "" })),
      ...(p.choices || []).map((c) => el("option", { value: c }, c)));
    inp.value = has ? p.value : "";
  } else if (p.kind === "choices") { // v10: tick several (e.g. the directions a Cycle goes through), kept in order
    const pickd = new Set(has ? p.value : p.default || []);
    inp = el("input", { id, type: "hidden" });
    const put = () => { const l = (p.choices || []).filter((c) => pickd.has(c));
      inp.value = JSON.stringify(l) === JSON.stringify(p.default) ? "" : l.join(","); };
    const ticks = (p.choices || []).map((c) => el("label", { class: "tick" },
      el("input", { type: "checkbox", checked: pickd.has(c) || undefined, "data-choice": c,
                    onchange: (e) => { if (e.target.checked) pickd.add(c); else pickd.delete(c); put(); } }), c.replaceAll("_", " ")));
    put();
    inp.dataset.key = p.key;
    inp.dataset.kind = p.kind;
    return el("div", { class: "fxp-field wide", title: p.help || "" }, el("span", { text: p.label }), el("span", { class: "fxp-ticks" }, ...ticks), inp);
  } else if (["number", "int", "angle"].includes(p.kind)) {
    inp = el("input", { id, type: "number", step: p.kind === "int" ? 1 : "any", placeholder: p.default ?? "",
                        ...(p.lo !== undefined ? { min: p.lo } : {}), ...(p.hi !== undefined ? { max: p.hi } : {}) });
    inp.value = has ? p.value : "";
  } else {
    inp = el("input", { id, placeholder: p.default ?? "" });
    inp.value = has ? p.value : "";
  }
  inp.dataset.key = p.key;
  inp.dataset.kind = p.kind;
  return el("label", { class: "fxp-field", for: id, title: p.help || "" }, el("span", { text: p.label }), inp);
}

function readParams(d) {
  const out = {};
  for (const inp of d.querySelectorAll("[data-key]")) {
    if (inp.classList.contains("fxp-points")) { // v8 point settings keep their value as JSON
      if (inp.dataset.value) out[inp.dataset.key] = JSON.parse(inp.dataset.value);
      continue;
    }
    const v = inp.value;
    if (v === "") continue;
    const k = inp.dataset.kind;
    out[inp.dataset.key] = k === "bool" ? v === "true" : ["number", "int", "angle"].includes(k) ? +v : v;
  }
  return out;
}

let panelKey = null;

async function openPanel(key) {
  let it;
  try {
    [it, panelPoints] = await Promise.all([api("POST", "/api/autopilot/fx", { action: "get", ...key }),
      get("/api/points").then((r) => r.points.map((x) => x.name)).catch(() => [])]);
  } catch (err) { return toast(err.message, true); }
  panelKey = key;
  const d = $("#fx-panel");
  const locked = !!live.state?.gig_lock;
  const pal = !!key.palette;
  const dk = it.darkness === "follow" || it.darkness === "exempt" ? it.darkness : "reduced";
  const dkLabels = { follow: t("fxp.dark_follow"), exempt: t("fxp.dark_exempt"), reduced: t("fxp.dark_reduced") };
  const dkSel = el("select", { id: "fxp-dark" }, ...Object.entries(dkLabels).map(([v, label]) => el("option", { value: v }, label)));
  dkSel.value = dk;
  const dkVal = el("input", { id: "fxp-dark-val", type: "range", min: 0, max: 100, step: 5, value: dk === "reduced" ? Math.round(+it.darkness * 100) : 50,
                              "aria-label": t("fxp.dark_share") });
  const dkOut = el("span", { class: "muted", text: dkVal.value + " %" });
  dkVal.oninput = () => (dkOut.textContent = dkVal.value + " %");
  const showVal = () => { dkVal.closest("label").classList.toggle("hidden", dkSel.value !== "reduced"); };
  dkSel.onchange = showVal;
  const prio = el("select", { id: "fxp-prio" }, ...[0, 1, 2, 3, 4, 5].map((n) => el("option", { value: n }, n === 0 ? t("fxp.prio_0") : String(n))));
  prio.value = String(it.priority ?? 3);
  const moods = el("span", { class: "fxp-moods" }, ...MOODS.map((m) => el("label", { class: "check" },
    el("input", { type: "checkbox", "data-mood": m, checked: (it.moods || []).includes(m) || undefined }),
    el("span", { text: t("autopilot.mood_" + m) }))));
  const minS = el("input", { id: "fxp-min", type: "number", min: 2, max: 3600, step: 1, value: it.min_s ?? "", placeholder: t("fxp.any") });
  const maxS = el("input", { id: "fxp-max", type: "number", min: 2, max: 3600, step: 1, value: it.max_s ?? "", placeholder: t("fxp.any") });
  const name = it.variant ? el("input", { id: "fxp-name", value: it.label }) : null;
  const params = pal ? [] : (it.params || []).map(paramInput);
  const btn = (id, label, onclick, cls = "") => el("button", { type: "button", id, class: cls, onclick }, label);
  // v12 Colour FX: palette cycling (how the colour slots move through the palette) and lamp fades (filament)
  const pc = it.palette_cycle, pcDef = it.palette_cycle_default || {};
  const chk = (id, on) => el("input", { type: "checkbox", id, checked: on || undefined });
  const cyc = pc ? {
    cycle: chk("fxp-cycle", pc.cycle), lock: chk("fxp-lock", pc.lock_primary),
    random: el("input", { id: "fxp-random", type: "range", min: 0, max: 100, step: 5, value: pc.random_pct, "aria-label": t("fxp.random") }),
    every: el("select", { id: "fxp-every" }, ...["cycle", "beats", "bars"].map((v) => el("option", { value: v, selected: v === pc.every || undefined }, t("fxp.every_" + v)))),
    n: el("input", { id: "fxp-every-n", type: "number", min: 1, max: 64, step: 1, value: pc.every_n, class: "num" }),
  } : null;
  const randomOut = cyc ? el("span", { class: "muted", text: cyc.random.value + " %" }) : null;
  if (cyc) {
    cyc.random.oninput = () => (randomOut.textContent = cyc.random.value + " %");
    const showN = () => cyc.n.classList.toggle("hidden", cyc.every.value === "cycle");
    cyc.every.onchange = showN;
    showN();
  }
  const fil = it.filament;
  const lamp = pc ? {
    on: chk("fxp-fil", !!fil), warm: chk("fxp-warm", fil?.warm_dim),
    rise: el("input", { id: "fxp-rise", type: "number", min: 0, max: 10000, step: 10, value: fil?.rise_ms ?? 120, class: "num" }),
    fall: el("input", { id: "fxp-fall", type: "number", min: 0, max: 10000, step: 10, value: fil?.fall_ms ?? 450, class: "num" }),
  } : null;
  // v22 Move FX size: Master (greyed, follows the Master size), Override (metres), As before (old shows), no size
  const si = it.size_info;
  let sizeKind = si?.kind;
  const sizeIn = si && si.kind !== "none" ? el("input", { id: "fxp-size", type: "number", min: 0.5, max: 10, step: 0.1, class: "num",
    placeholder: si.master_m, value: si.kind === "override" ? si.size_m : "" }) : null;
  const sizeTag = si ? el("span", { id: "fxp-size-tag", class: "tag" }) : null;
  const useMaster = sizeIn ? btn("fxp-use-master", t("master.use"), () => { sizeKind = "master"; sizeIn.value = ""; drawSize(); }) : null;
  const drawSize = () => {
    if (!si) return;
    if (si.kind === "none") { sizeTag.textContent = t("master.no_size"); return; }
    if (sizeIn.value !== "") sizeKind = "override";
    else if (sizeKind === "override") sizeKind = "master";
    sizeTag.textContent = sizeKind === "as_before" ? t("master.as_before", { m: si.as_before_m })
      : sizeKind === "override" ? (sizeIn.value !== "" ? sizeSourceText(+sizeIn.value) : t("master.override"))
        : t("master.master_tag", { m: si.master_m });
    sizeTag.dataset.kind = sizeKind;
    sizeIn.classList.toggle("muted", sizeKind !== "override");
    useMaster.classList.toggle("hidden", sizeKind === "master");
  };
  if (sizeIn) sizeIn.addEventListener("input", drawSize);
  const save = async () => {
    const ov = {};
    if (sizeIn) { // only an override or "as before" is stored; Master is the default
      if (sizeKind === "override" && sizeIn.value !== "") ov.size = Math.min(10, Math.max(0.5, +sizeIn.value));
      else if (sizeKind === "as_before") ov.size = "as_before";
    }
    const p = +prio.value;
    if (p !== 3) ov.priority = p;
    if (dkSel.value === "exempt") ov.darkness = "exempt";
    else if (dkSel.value === "reduced") ov.darkness = +dkVal.value / 100;
    if (!pal) {
      const ms = MOODS.filter((m) => moods.querySelector(`[data-mood=${m}]`).checked);
      if (!ms.length) return toast(t("fxp.need_mood"), true);
      if (ms.join() !== (it.default_moods || MOODS).join()) ov.moods = ms;
      if (num0(minS.value) !== null) ov.min_s = num0(minS.value);
      if (num0(maxS.value) !== null) ov.max_s = num0(maxS.value);
      const ps = readParams(d.querySelector(".fxp-params"));
      if (Object.keys(ps).length) ov.params = ps;
      if (cyc) { // only what differs from the rig's default is saved
        const now = { cycle: cyc.cycle.checked, lock_primary: cyc.lock.checked, random_pct: +cyc.random.value, every: cyc.every.value,
                      every_n: Math.max(1, Math.min(64, Math.round(+cyc.n.value || 4))) };
        const diff = Object.fromEntries(Object.entries(now).filter(([k, v]) => v !== pcDef[k]));
        if (Object.keys(diff).length) ov.palette_cycle = diff;
      }
      if (lamp) {
        const spec = { rise_ms: +lamp.rise.value || 0, fall_ms: +lamp.fall.value || 0, warm_dim: lamp.warm.checked };
        const same = fil && spec.rise_ms === fil.rise_ms && spec.fall_ms === fil.fall_ms && spec.warm_dim === !!fil.warm_dim;
        if (!lamp.on.checked) { if (it.filament_default) ov.filament = false; }
        else if (!(same && it.filament_default && !it.overrides?.filament)) ov.filament = spec;
      }
      if (name && name.value.trim()) ov.name = name.value.trim();
    }
    let pm = null; // v12: a palette's moods are saved with the palette (palettes.yaml), not the rig
    if (pal) {
      pm = MOODS.filter((m) => moods.querySelector(`[data-mood=${m}]`).checked);
      if (!pm.length) return toast(t("fxp.need_mood"), true);
      if (pm.join() === (it.moods || []).join()) pm = null;
    }
    const r = await attempt(() => api("POST", "/api/autopilot/fx", { action: "save", ...key, overrides: ov }), t("fxp.saved", { name: it.label }));
    if (r && pm) await attempt(() => api("POST", "/api/palettes/moods", { palettes: [key.palette], moods: pm }));
    if (r) { d.close(); load(); }
  };
  const children = [
    el("h3", {}, name ? t("fxp.title_variant") : it.label, infoButton("autopilot.fx_settings")),
    name ? el("label", { class: "fxp-field" }, el("span", { text: t("fxp.name") }), name) : null,
    locked ? el("p", { class: "muted", text: t("fxp.locked") }) : null,
    el("h4", { text: t("fxp.darkness") }),
    el("div", { class: "fxp-row" }, el("label", { class: "fxp-field" }, el("span", { text: t("fxp.darkness_mode") }), dkSel),
      el("label", { class: "fxp-field" }, el("span", { text: t("fxp.dark_share") }), dkVal, dkOut)),
    cyc ? el("h4", { text: t("fxp.palette_cycle") }, infoButton("autopilot.palette_cycle")) : null,
    cyc ? el("div", { class: "fxp-row" },
      el("label", { class: "check" }, cyc.cycle, el("span", { text: t("fxp.cycle") })),
      el("label", { class: "check" }, cyc.lock, el("span", { text: t("fxp.lock_primary") })),
      el("label", { class: "fxp-field" }, el("span", { text: t("fxp.random") }), cyc.random, randomOut),
      el("label", { class: "fxp-field" }, el("span", { text: t("fxp.every") }), cyc.every, cyc.n)) : null,
    lamp ? el("h4", { text: t("fxp.lamp") }) : null,
    lamp ? el("div", { class: "fxp-row" },
      el("label", { class: "check" }, lamp.on, el("span", { text: t("fxp.lamp_on") })),
      el("label", { class: "fxp-field" }, el("span", { text: t("fxp.rise") }), lamp.rise),
      el("label", { class: "fxp-field" }, el("span", { text: t("fxp.fall") }), lamp.fall),
      el("label", { class: "check" }, lamp.warm, el("span", { text: t("fxp.warm_dim") }))) : null,
    si ? el("h4", { text: t("master.size_heading") }, infoButton("autopilot.master")) : null,
    si ? el("div", { class: "fxp-row fxp-size" }, sizeIn ? el("label", { class: "fxp-field" }, el("span", { text: t("master.size_m") }), sizeIn) : null,
      sizeTag, useMaster, si.approx && sizeIn ? el("span", { class: "muted", text: t("master.approx") }) : null) : null,
    params.length ? el("h4", { text: t("fxp.params") }) : null,
    params.length ? el("div", { class: "fxp-params fxp-row" }, ...params) : el("div", { class: "fxp-params" }),
    el("h4", { text: t("fxp.autopilot") }),
    el("div", { class: "fxp-row" }, el("label", { class: "fxp-field" }, el("span", { text: t("fxp.priority") }), prio),
      el("div", { class: "fxp-field" }, el("span", { text: t(pal ? "fxp.palette_moods" : "fxp.moods") }), moods),
      pal ? null : el("label", { class: "fxp-field" }, el("span", { text: t("fxp.min_s") }), minS),
      pal ? null : el("label", { class: "fxp-field" }, el("span", { text: t("fxp.max_s") }), maxS)),
    el("div", { class: "row wrap fxp-buttons" },
      btn("fxp-save", t("fxp.save"), save, "primary"),
      btn("fxp-preview", t("fxp.preview"), () => attempt(() => api("POST", "/api/autopilot/fx", { action: "preview", ...key }), (r) => r.message)),
      btn("fxp-reset", t("fxp.reset"), async () => {
        if (await attempt(() => api("POST", "/api/autopilot/fx", { action: "reset", ...key }), t("fxp.reset_done", { name: it.label }))) { d.close(); load(); }
      }),
      pal ? null : btn("fxp-dup", t("fxp.duplicate"), async () => {
        const r = await attempt(() => api("POST", "/api/autopilot/fx", { action: "duplicate", ...key }), (x) => t("fxp.duplicated", { name: x.item.label }));
        if (r) { await load(); openPanel({ item: r.id }); }
      }),
      it.variant ? btn("fxp-delete", t("fxp.delete"), async () => {
        if (!confirm(t("fxp.delete_confirm", { name: it.label }))) return;
        if (await attempt(() => api("POST", "/api/autopilot/fx", { action: "delete", ...key }), t("fxp.deleted", { name: it.label }))) { d.close(); load(); }
      }, "danger-text") : null,
      btn("fxp-close", t("fxp.close"), () => d.close())),
  ].filter(Boolean);
  d.replaceChildren(...children);
  showVal();
  drawSize();
  if (locked) { // gig lock: read-only, no Preview
    d.querySelectorAll("input, select, .fxp-plist button").forEach((x) => (x.disabled = true));
    for (const id of ["fxp-save", "fxp-preview", "fxp-reset", "fxp-dup", "fxp-delete"]) { const b = d.querySelector("#" + id); if (b) b.disabled = true; }
  }
  if (!d.open) d.showModal();
}

function setBadge(b, n) {
  const p = b.querySelector(".prio");
  if (p) { p.textContent = p.dataset.prio = String(n); p.title = t("fxp.badge_tip", { n }); }
}

async function toggleExcluded(item, b) {
  const want = !item.excluded;
  item.excluded = want; // shown at once; put back if the laptop says no
  b.classList.toggle("excluded", want);
  b.title = fxTitle(item);
  try {
    await api("POST", "/api/autopilot/exclude", { item: item.id, excluded: want });
    const now = (await api("POST", "/api/autopilot/fx", { action: "get", item: item.id })).priority; // put back: its old priority
    item.priority = now;
    setBadge(b, now);
    toast(t(want ? "autopilot.excluded_toast" : "autopilot.included_toast", { name: item.label }));
  } catch (err) {
    item.excluded = !want;
    b.classList.toggle("excluded", !want);
    b.title = fxTitle(item);
    toast(err.message, true);
  }
}

// v7 palette bank: a tile per palette (swatches + the moods it plays in, v12); green = playing, red = left out
const MOODS = ["low", "mid", "high"];
function palTitle(p) {
  return p.name + (p.excluded ? ` · ${t("autopilot.excluded_tip")}` : "");
}
function palTile(key, p) {
  // v15: Colour FX tile width; swatch strip, the name on one line (full name in the tooltip), then L M H lit for the
  // sets it plays in (v22: each letter toggles its set)
  const b = el("button", { class: "ride-fx ride-pal-tile" + (p.excluded ? " excluded" : ""), "data-palette": key, title: palTitle(p) },
    el("span", { class: "pal-sw" }, ...p.swatches.map((c) => el("i", { style: `background:${c}` }))),
    el("span", { class: "pal-name", text: p.name }),
    moodRow(p, (ms) => api("POST", "/api/palettes/moods", { palettes: [key], moods: ms })));
  return fxButton(p, () => act("autopilot_palette", { palette: key }), b, (item, btn) => togglePalette(key, item, btn), { palette: key });
}
async function togglePalette(key, p, b) {
  const want = !p.excluded;
  p.excluded = want;
  b.classList.toggle("excluded", want);
  b.title = palTitle(p);
  try {
    await api("POST", "/api/autopilot/palette", { palette: key, excluded: want });
    const now = (await api("POST", "/api/autopilot/fx", { action: "get", palette: key })).priority;
    p.priority = now;
    setBadge(b, now);
    toast(t(want ? "autopilot.excluded_toast" : "autopilot.included_toast", { name: p.name }));
  } catch (err) {
    p.excluded = !want;
    b.classList.toggle("excluded", !want);
    b.title = palTitle(p);
    toast(err.message, true);
  }
}

function setExcluding(on) {
  excluding = on;
  $("#ride-exclude").classList.toggle("on", on);
  $("#ride-exclude").textContent = t(on ? "autopilot.exclude_done" : "autopilot.exclude");
  $("#page-autopilot").classList.toggle("excluding", on);
  if (on) toast(t("autopilot.exclude_help"));
}

async function load() {
  fx = await get("/api/fx");
  render();
  loadWhy();
  loadSettings();
}

function render() {
  if (!fx) return;
  const ok = fx.items.filter((i) => i.available);
  const pick = live.state?.ride?.pick || fx.pick;
  const byBank = (b) => ok.filter((i) => i.bank === b);
  $("#ride-move").replaceChildren(
    el("button", { class: "ride-fx" + (!pick.move ? " sel" : ""), "data-fx": "", onclick: () => act("autopilot_fx", { bank: "move", item: "" }) }, t("autopilot.no_move")),
    ...byBank("move").map((i) => fxButton(i, () => act("autopilot_fx", { bank: "move", item: i.id }))));
  $("#ride-colour").replaceChildren(...byBank("colour").map((i) => fxButton(i, () => act("autopilot_fx", { bank: "colour", item: i.id }))));
  $("#ride-palettes").replaceChildren(...Object.entries(fx.palettes).map(([k, p]) => palTile(k, p)));
  $("#ride-tabs").replaceChildren(...["", "move", "colour"].map((b) => el("button", {
    class: b === bank ? "on" : "", onclick: () => { bank = b; render(); } }, b ? t("autopilot.bank_" + b) : t("autopilot.all_banks"))));
  $("#ride-faders").replaceChildren(...FADERS.map((k) => {
    const src = bank ? pick.bank_feel?.[bank] || { speed: 1, fade: 0.5, fan: 0.5, size: 0.5, shift: 0 } : pick.feel;
    const v = k === "speed" ? (Math.log(src.speed) / Math.log(4) + 1) / 2 : src[k];
    const inp = el("input", { type: "range", min: 0, max: 1, step: 0.01, value: v, "aria-label": t("autopilot.fader_" + k) });
    let last = 0;
    inp.addEventListener("input", () => {
      const now = performance.now();
      if (now - last < 120) return;
      last = now;
      act("feel_" + k, bank ? { bank } : {}, +inp.value);
    });
    inp.addEventListener("pointerdown", (e) => { if (learning) { e.preventDefault(); act("feel_" + k, bank ? { bank } : {}); } });
    return el("label", { class: "ride-fader" }, el("span", { text: t("autopilot.fader_" + k) }), inp);
  }));
  renderLights();
  update(live.state);
}

function renderLights() {
  const rig = fx.rig;
  const rows = [];
  for (const c of CLASSES) for (const f of rig.classes[c] || []) rows.push([f, c]);
  for (const f of rig.excluded) rows.push([f, null]);
  $("#ride-lights").replaceChildren(...rows.map(([f, c]) => el("li", {},
    el("b", { text: f }),
    el("select", { "aria-label": t("a11y.light_class", { id: f }), onchange: (e) => saveClass(f, e.target.value) },
      ...CLASSES.map((x) => el("option", { value: x, selected: x === c || undefined }, t("autopilot.class_" + x))),
      el("option", { value: "exclude", selected: c === null || undefined }, t("autopilot.class_exclude"))))));
}

async function saveClass(fid, value) {
  const rig = fx.rig;
  const classes = {};
  const exclude = rig.excluded.filter((f) => f !== fid);
  if (value === "exclude") exclude.push(fid);
  else classes[fid] = value;
  const r = await attempt(() => api("POST", "/api/store/auto", { classes, exclude }), t("autopilot.lights_saved"));
  if (r) load();
}

async function loadWhy() {
  // redraw-ok: a list of text rows, no fields (#71)
  const r = await get("/api/autopilot?n=12");
  $("#ride-why").replaceChildren(...r.log.slice().reverse().map((d) => el("li", {
    title: t("autopilot.why_open"), onclick: () => { if (d.look.scene) return; review.jump = d.look; go("review"); } },
    el("span", { class: "muted", text: new Date(d.time * 1000).toLocaleTimeString("en-AU", { hour12: false }) }),
    el("b", { text: d.look.scene ? t("between.scene_look", { scene: live.cat?.scenes?.[d.look.scene] || d.look.scene })
      : [d.look.move, d.look.colour].filter(Boolean).join(" + ") + " · " + d.look.palette }),
    el("span", { text: t("autopilot.why_line", { why: d.why, mood: t("autopilot.mood_" + d.mood), energy: Math.round(d.energy * 100) }) }))));
}

let lastDecision = null;

// ---------------------------------------------------------------- v7 layer timing: countdown and lock per layer
const LAYERS = ["move", "colour", "palette", "darkness"];

function layerChip(k) {
  return el("button", { class: "chip layer-chip", "data-layer": k, title: t("layers.lock_tip"),
    onclick: () => act("autopilot_lock", { layer: k }) },
  el("span", { text: t("layers." + k) }), el("b", { class: "layer-next" }));
}

function drawLayers(ap) {
  // redraw-ok: built once (empty box), then patched in place (#71)
  const box = $("#ap-layers");
  if (!box.children.length) box.replaceChildren(...LAYERS.map(layerChip));
  for (const k of LAYERS) {
    const l = ap.layers?.[k] || {};
    const b = box.querySelector(`[data-layer=${k}]`);
    b.classList.toggle("locked", !!l.locked);
    b.setAttribute("aria-pressed", l.locked ? "true" : "false");
    b.querySelector(".layer-next").textContent = l.locked ? t("layers.locked")
      : l.on ? t("layers.on_" + l.on) : l.next_s != null ? t("layers.in", { s: Math.round(l.next_s) }) : "";
  }
}

// ---------------------------------------------------------------- v7 settings panel (saved to the rig)
const SCHED = ["every_s", "every_looks", "song", "set"];
let apCfg = null;

function field(label, input) {
  return el("label", { class: "ap-field" }, el("span", { text: label }), input);
}
function num(value, min, max, step, aria) {
  return el("input", { type: "number", class: "num", min, max, step, value: value ?? "", "aria-label": aria });
}

function layerRow(k, lay) {
  const mode = "every_s" in lay ? "every_s" : "every_looks" in lay ? "every_looks" : lay.on;
  const sel = el("select", { "data-sched": k, "aria-label": t("layers.schedule", { layer: t("layers." + k) }) },
    ...SCHED.map((m) => el("option", { value: m, selected: m === mode || undefined }, t("layers.sched_" + m))));
  const val = num(lay.every_s ?? lay.every_looks ?? "", 0.1, 3600, 0.1, t("layers.value"));
  val.dataset.val = k;
  const spread = num(lay.spread ?? 25, 0, 50, 1, t("layers.spread"));
  spread.dataset.spread = k;
  const sync = () => { val.disabled = sel.value === "song" || sel.value === "set"; };
  sel.addEventListener("change", sync);
  sync();
  return el("tr", { class: "ap-layer-row" }, el("th", { scope: "row", text: t("layers." + k) }), el("td", {}, sel),
    el("td", {}, val), el("td", {}, spread)); // v15: one table row per layer
}

// v7 Between songs: the settings that were rig-YAML only, and a scene as the between-songs / walk look
let apDefaults = null;
let inputs = [];
function lookSelect(id, look, aria = null) {
  const scenes = Object.entries(live.cat?.scenes || {}).filter(([k]) => !k.startsWith("preset:"));
  const sel = el("select", { id, "aria-label": aria || t("between." + id.replace("bt-", "")) },
    el("option", { value: "", selected: !look?.scene || undefined }, t("between.generated")),
    ...scenes.map(([k, name]) => el("option", { value: k, selected: look?.scene === k || undefined }, name)));
  sel.addEventListener("change", () => { // Generated opens its builder; a scene puts it away
    const box = $(`#bt-build-${id.slice(3)}`);
    if (!box) return;
    box.classList.toggle("hidden", !!sel.value);
    box.open = !sel.value;
  });
  return sel;
}

// v10 Between songs builder: Generated opens a small builder from the bank tiles (Colour FX, Palette, Move FX,
// Feel speed and fade) with a Static / Moving switch: Static = the Static palette Colour FX with the heads
// parked on the kit; Moving = the chosen FX. Saved as the `look` pick; only FX this rig can run are offered.
const built = {}; // which ("look" | "walk_on" | "walk_off") -> {pick, mode, dirty}
const BETWEEN_WHICH = { look: "between", walk_on: "walk_on", walk_off: "walk_off" };
const previewWhich = (which) => BETWEEN_WHICH[which] || "between"; // v27 standby slots preview as a between look
const speedToV = (s) => (Math.log(s) / Math.log(4) + 1) / 2; // 0.25-4, the middle = x1 (as the Feel faders)
const vToSpeed = (v) => Math.round(4 ** (2 * v - 1) * 100) / 100;

function canRun(id) {
  return !!fx?.items.some((i) => i.id === id && i.available && !i.of);
}
function staticMove() {
  return canRun("kit") ? "kit" : null; // heads parked on the kit (a rig without heads: nothing to park)
}
function initBuilt(which, cur, def) {
  const src = cur && !cur.scene ? cur : def || {};
  const pick = { colour: src.colour ?? "static", palette: src.palette || "warm", move: src.move ?? null,
    feel: { speed: src.feel?.speed ?? 1, fade: src.feel?.fade ?? 0.5 } };
  const mode = pick.colour === "static" && pick.move === staticMove() ? "static" : "moving";
  // what Moving starts from when the saved look is static: the FX the rig can run
  const firstOk = (bank, want) => (canRun(want) ? want : fx?.items.find((i) => i.bank === bank && i.available && !i.of)?.id || null);
  const moving = mode === "moving" ? { colour: pick.colour, move: pick.move }
    : { colour: firstOk("colour", "colour_fade"), move: firstOk("move", "swim") };
  built[which] = { pick, mode, moving, dirty: false };
}

function builtLook(which) {
  const b = built[which];
  const p = { ...b.pick, feel: { ...b.pick.feel } };
  if (b.mode === "static") Object.assign(p, { colour: "static", move: staticMove() });
  else Object.assign(p, b.moving);
  return p;
}

function tile(label, on, attrs, onclick) {
  return el("button", { type: "button", class: "ride-fx" + (on ? " sel" : ""), title: label, "aria-pressed": on ? "true" : "false", ...attrs, onclick },
    el("span", { class: "lbl", text: label }));
}

function lookBuilder(which, look) {
  const box = el("details", { class: "bt-build" + (look?.scene ? " hidden" : ""), id: `bt-build-${which}`, "data-which": which });
  const label = (bank, id) => fx.items.find((i) => i.bank === bank && i.id === id)?.label || id;
  const sumText = () => { // "Moving · Colour chase · Swim · Cool", the look in one line while the builder is folded
    const p = builtLook(which);
    const move = !p.move ? t("between.build_no_move") : p.move === "kit" ? t("between.build_kit") : label("move", p.move);
    return [t(built[which].mode === "static" ? "between.build_static" : "between.build_moving"), ...(built[which].mode === "moving" ? [label("colour", p.colour), move] : []),
      fx.palettes[p.palette]?.name || p.palette].join(" · ");
  };
  const draw = () => {
    const b = built[which];
    const touch = (fn) => () => { fn(); b.dirty = true; draw(); };
    const items = (bank) => fx.items.filter((i) => i.bank === bank && i.available && !i.of);
    const seg = el("span", { class: "seg-row", role: "group", "aria-label": t("between.build_mode") },
      ...["static", "moving"].map((m) => el("button", { type: "button", class: b.mode === m ? "on" : "", "data-mode": m,
        "aria-pressed": b.mode === m ? "true" : "false", onclick: touch(() => { b.mode = m; }) }, t(m === "static" ? "between.build_static" : "between.build_moving"))));
    const colour = el("div", { class: "ride-col", "data-bank": "colour" }, ...items("colour").map((i) =>
      tile(i.label, b.moving.colour === i.id, { "data-fx": i.id }, touch(() => { b.moving.colour = i.id; }))));
    const kit = canRun("kit");
    const move = el("div", { class: "ride-col", "data-bank": "move" },
      tile(t("between.build_no_move"), !b.moving.move, { "data-fx": "" }, touch(() => { b.moving.move = null; })),
      ...(kit ? [tile(t("between.build_kit"), b.moving.move === "kit", { "data-fx": "kit" }, touch(() => { b.moving.move = "kit"; }))] : []),
      ...items("move").filter((i) => i.id !== "kit").map((i) =>
        tile(i.label, b.moving.move === i.id, { "data-fx": i.id }, touch(() => { b.moving.move = i.id; }))));
    const pals = el("div", { class: "ride-col ride-pals", "data-bank": "palette" }, ...Object.entries(fx.palettes).map(([k, p]) => {
      const x = tile(p.name, b.pick.palette === k, { "data-palette": k }, touch(() => { b.pick.palette = k; }));
      x.classList.add("ride-pal-tile");
      x.prepend(el("span", { class: "pal-sw" }, ...p.swatches.map((c) => el("i", { style: `background:${c}` }))));
      return x;
    }));
    const fader = (k, v, out) => {
      const name = k === "speed" ? t("between.build_speed") : t("between.build_fade");
      const inp = el("input", { type: "range", min: 0, max: 1, step: 0.01, value: v, "data-feel": k, "aria-label": name });
      inp.addEventListener("input", () => { b.pick.feel[k] = out(+inp.value); b.dirty = true; });
      return el("label", { class: "ride-fader" }, el("span", { text: name }), inp);
    };
    const preview = el("button", { type: "button", class: "bt-preview", onclick: () => attempt(() => api("POST", "/api/autopilot/between_preview",
      { which: previewWhich(which), look: builtLook(which) }), (r) => r.message) }, t("between.build_preview"));
    const moving = b.mode === "moving";
    box.replaceChildren(
      el("summary", { class: "bt-sum" }, el("span", { text: t("between.build_edit") }), " ", el("b", { text: sumText() })),
      el("div", { class: "row wrap" }, seg, el("span", { class: "muted", text: t(moving ? "between.build_moving_help" : "between.build_static_help") }), preview),
      moving ? el("h4", { text: t("between.build_colour") }) : null, moving ? colour : null,
      el("h4", { text: t("between.build_palette") }), pals,
      moving ? el("h4", { text: t("between.build_move") }) : null, moving ? move : null,
      el("h4", { text: t("between.build_feel") }),
      el("div", { class: "ride-faders" }, fader("speed", speedToV(b.pick.feel.speed), vToSpeed), fader("fade", b.pick.feel.fade, (v) => v)));
  };
  draw();
  return box;
}
function betweenSection() {
  const b = apCfg.between;
  const opt = (v, cur) => el("option", { value: v, selected: v === cur || undefined }, t("between.start_" + v));
  const ignore = picker({
    items: inputs.map((i) => ({ id: i.id, label: i.name || i.id, group: i.device })),
    groups: [...new Map(inputs.map((i) => [i.device, { id: i.device, label: i.device_name || i.device }])).values()],
    value: b.ignore || [], label: t("between.ignore"), all: t("between.ignore_all") });
  ignore.id = "bt-ignore";
  const lookRow = (w, name) => {
    const cur = w === "look" ? b.look : apCfg[w];
    initBuilt(w, cur, apDefaults?.[w]);
    return el("div", { class: "bt-look-row" }, el("div", { class: "row wrap" }, field(name, lookSelect("bt-" + w, cur))),
      lookBuilder(w, cur));
  };
  // v15: one card, the fields in a two-column grid, the between-songs look picker inside it; walk-on / walk-off after
  const card = el("section", { class: "ap-card", id: "ap-between-card" },
    el("h3", { text: t("between.title") }),
    el("div", { class: "bt-grid" },
      fieldId(t("between.gap_s"), num(b.gap_s, 1, 120, 0.5, t("between.gap_s")), "bt-gap"),
      fieldId(t("between.min_song_s"), num(b.min_song_s, 0, 600, 1, t("between.min_song_s")), "bt-min-song"),
      field(t("between.start"), el("select", { id: "bt-start" }, opt("first_hit", b.start), opt("count_in", b.start))),
      fieldId(t("between.count_in"), num(b.count_in, 2, 8, 1, t("between.count_in")), "bt-count"),
      fieldId(t("between.fade_in"), num(b.fade_in, 0, 30, 0.1, t("between.fade_in")), "bt-fade-in"),
      fieldId(t("between.fade_out"), num(b.fade_out, 0, 30, 0.1, t("between.fade_out")), "bt-fade-out"),
      fieldId(t("between.activity_floor"), num(b.activity_floor ?? 20, 0, 127, 1, t("between.activity_floor")), "bt-act-floor"), // G2
      fieldId(t("between.song_start_hits"), num(b.song_start_hits ?? 4, 2, 16, 1, t("between.song_start_hits")), "bt-start-hits"),
      field(t("between.ignore"), ignore)),
    el("p", { class: "muted", text: t("between.ghost_help") }),
    el("p", { class: "muted", text: t("between.fade_help") }),
    el("p", { class: "muted", text: t("between.scene_help") }),
    lookRow("look", t("between.look")));
  return { card, walks: [lookRow("walk_on", t("between.walk_on")), lookRow("walk_off", t("between.walk_off"))] };
}
// v27 STANDBY settings: the same picker (scene list + Generated builder) as the between-songs look, one per slot
export async function momentPicker(which, look, aria) {
  if (!fx) fx = await get("/api/fx");
  initBuilt(which, look, null);
  return { select: lookSelect("bt-" + which, look, aria), builder: lookBuilder(which, look) };
}
export function momentLook(which, cur) {
  const v = $("#bt-" + which)?.value;
  if (v) return { scene: v };
  return built[which]?.dirty || cur?.scene || !cur ? builtLook(which) : cur;
}

// G2: what last reset the between-songs gap timer (so a ghost pad can be spotted), seconds left of the gap
function drawBetweenReset(ap) {
  const d = ap.between_detail, r = d?.last_activity;
  const show = !!(ap.on && d && d.state !== "off" && r);
  $("#ap-between-reset").classList.toggle("hidden", !show);
  if (!show) return;
  const parts = [t("between.reset_by", { name: r.name || r.input, v: r.velocity, ago: Math.round(r.ago_s) })];
  if (d.state === "song" && d.gap_left_s != null) parts.push(t("between.gap_left", { s: Math.round(d.gap_left_s) }));
  if (d.ghosts?.length) parts.push(t("between.ghosts", { names: d.ghosts.map((g) => g.name || g.input).join(", ") }));
  $("#ap-between-reset").textContent = parts.join(" · ");
}

function fieldId(label, input, id) {
  input.id = id;
  return field(label, input);
}
function readBetween() {
  const v = (id) => $(id).value;
  const opt = (id) => (v(id) === "" ? null : +v(id));
  // a scene; or the builder's look when it was touched or the saved look was a scene (v10); else unchanged
  const look = (id, cur) => {
    const w = id.slice(4);
    if (v(id)) return { scene: v(id) };
    return built[w]?.dirty || cur?.scene ? builtLook(w) : undefined;
  };
  const out = {
    between: { gap_s: +v("#bt-gap"), min_song_s: +v("#bt-min-song"), start: v("#bt-start"),
      count_in: +v("#bt-count"), fade_in: opt("#bt-fade-in"), fade_out: opt("#bt-fade-out"), ignore: $("#bt-ignore").value,
      activity_floor: +v("#bt-act-floor"), song_start_hits: +v("#bt-start-hits") }, // G2
  };
  const bl = look("#bt-look", apCfg.between.look);
  if (bl) out.between.look = bl;
  for (const k of ["walk_on", "walk_off"]) {
    const l = look(`#bt-${k}`, apCfg[k]);
    if (l) out[k] = l;
  }
  return out;
}

function renderSettings() {
  if (!apCfg) return;
  const timing = el("span", { class: "seg-row", id: "ap-timing" }, ...["together", "staggered"].map((m) => el("button", {
    type: "button", class: apCfg.timing === m ? "on" : "", "data-timing": m,
    onclick: (e) => { $("#ap-timing").querySelectorAll("button").forEach((b) => b.classList.toggle("on", b === e.currentTarget)); } },
  t("layers.timing_" + m))));
  const body = $("#ap-settings-body");
  const between = betweenSection();
  // v15: Layers and Between songs as two cards; same values, same save
  const layers = el("section", { class: "ap-card", id: "ap-layers-card" },
    el("div", { class: "row ap-card-head" }, el("h3", { class: "grow", text: t("layers.title") }), timing),
    el("table", { class: "grid-table ap-layers-table" },
      el("thead", {}, el("tr", {}, ...[t("layers.layer"), t("layers.changes"), t("layers.value"), t("layers.spread")].map((h) => el("th", { text: h })))),
      el("tbody", {}, ...LAYERS.map((k) => layerRow(k, apCfg.layers[k])))),
    el("p", { class: "muted", text: t("layers.help") }),
    // H: a head held by Test / aim lets go after this long with no new aim (0 = never)
    el("div", { class: "row wrap" }, fieldId(t("apset.hold_release_s"),
      num(apCfg.hold_release_s ?? 60, 0, 3600, 5, t("apset.hold_release_s")), "ap-hold-release")),
    el("p", { class: "muted", text: t("apset.hold_release_help") }));
  body.replaceChildren(
    el("div", { class: "ap-set-cards" }, layers, between.card),
    ...between.walks,
    el("div", { class: "row" }, el("button", { id: "ap-settings-save", class: "primary", onclick: saveSettings }, t("common.save"))));
}

// v14 Head trim: one Width and one Throw for every moving head, for the Autopilot's Move FX (a strip under Darkness).
// Live (sent at most every 60 ms), saved by the app a second after the last change; works under gig lock.
let trimTimer = null, trimHeld = false, trimSentAt = 0;
const fmtTrim = (v) => (v > 0 ? "+" : "") + Math.round(v);
const TRIM_QUIET_MS = 1500; // after a change here, the state feed's (older) values don't move the sliders back
function trimSend(change) {
  trimSentAt = performance.now();
  clearTimeout(trimTimer);
  trimTimer = setTimeout(() => api("POST", "/api/autopilot/trim", change).then((ht) => drawTrim(ht, true))
    .catch((e) => toast(e.message, true)), 60);
}
// ht: the trim from the state feed, or (reply = true) from our own POST's reply, which is always current
function drawTrim(ht, reply = false) {
  if (!ht) return;
  const quiet = !reply && (trimHeld || performance.now() - trimSentAt < TRIM_QUIET_MS);
  for (const k of ["width", "throw"]) {
    const inp = $(`#trim-${k}`);
    if (!inp) continue;
    if (!quiet) inp.value = ht[k];
    $(`#trim-${k}-v`).textContent = fmtTrim(quiet ? +inp.value : ht[k]);
  }
  $("#trim-clamp")?.classList.toggle("hidden", !(ht.clamping || []).length);
}
export const __drawTrimForTest = (ht) => drawTrim(ht); // tests: a state-feed frame arriving now

function initTrim() {
  for (const k of ["width", "throw"]) {
    const inp = $(`#trim-${k}`);
    inp.addEventListener("pointerdown", () => { trimHeld = true; });
    inp.addEventListener("pointerup", () => { trimHeld = false; });
    inp.addEventListener("input", () => { $(`#trim-${k}-v`).textContent = fmtTrim(+inp.value); trimSend({ [k]: +inp.value }); });
    inp.addEventListener("dblclick", () => { inp.value = 0; $(`#trim-${k}-v`).textContent = "0"; trimSend({ [k]: 0 }); });
  }
  $("#trim-reset").onclick = () => { for (const k of ["width", "throw"]) $(`#trim-${k}`).value = 0; trimSend({ width: 0, throw: 0 }); };
}

// v22 Move FX master size: one size in metres for every shape Move FX on Master (live, works under gig lock;
// saved by the app a second after the last change). Same quiet-feed pattern as the head trim.
let mmTimer = null, mmHeld = false, mmSentAt = 0;
function mmSend(change) {
  mmSentAt = performance.now();
  clearTimeout(mmTimer);
  mmTimer = setTimeout(() => api("POST", "/api/autopilot/move_master", change).then((mm) => drawMaster(mm, true))
    .catch((e) => toast(e.message, true)), 60);
}
function drawMaster(mm, reply = false) {
  if (!mm || !$("#mm-size")) return;
  const f = mm.following; // bug run 09/12/2026 B3: n of m shape Move FX follow Master; Put all on Master when some don't
  if (f) {
    $("#mm-following").textContent = t("master.following", { n: f.master, m: f.of });
    $("#mm-following").classList.toggle("warn", f.master < f.of);
    $("#mm-all").classList.toggle("hidden", f.master >= f.of);
  }
  const quiet = !reply && (mmHeld || performance.now() - mmSentAt < TRIM_QUIET_MS);
  if (!quiet) {
    $("#mm-size").value = mm.size_m;
    if (document.activeElement !== $("#mm-size-n")) $("#mm-size-n").value = mm.size_m;
    if (document.activeElement !== $("#mm-throw")) $("#mm-throw").value = mm.default_throw_m;
  }
}
async function setAllToMaster() {
  const moved = (fx.items || []).filter((i) => i.bank === "move" && i.size && !["master", "none"].includes(i.size));
  if (!moved.length) { toast(t("master.all_already")); return; }
  const list = moved.map((i) => `${i.label}: ${i.size === "as_before" ? t("master.as_before_short") : i.size + " m"}`).join("\n");
  if (!confirm(t("master.set_all_confirm", { n: moved.length }) + "\n\n" + list)) return;
  await attempt(() => api("POST", "/api/autopilot/fx", { action: "size", items: moved.map((i) => i.id), size: "master" }));
  await load();
}
function initMaster() {
  const sz = $("#mm-size"), num = $("#mm-size-n"), thr = $("#mm-throw");
  if (!sz) return;
  sz.addEventListener("pointerdown", () => { mmHeld = true; });
  sz.addEventListener("pointerup", () => { mmHeld = false; });
  sz.addEventListener("input", () => { num.value = sz.value; mmSend({ size_m: +sz.value }); });
  sz.addEventListener("dblclick", () => { sz.value = num.value = 3; mmSend({ size_m: 3 }); });
  num.addEventListener("change", () => { const v = Math.min(10, Math.max(0.5, +num.value || 3)); num.value = sz.value = v; mmSend({ size_m: v }); });
  thr.addEventListener("change", () => { const v = Math.min(30, Math.max(0.5, +thr.value || 5)); thr.value = v; mmSend({ default_throw_m: v }); });
  $("#mm-all").onclick = setAllToMaster;
}

function readLayers() {
  const out = {};
  for (const k of LAYERS) {
    const mode = $(`[data-sched=${k}]`).value;
    const v = +$(`[data-val=${k}]`).value;
    const lay = { spread: +$(`[data-spread=${k}]`).value || 0 };
    if (mode === "song" || mode === "set") lay.on = mode;
    else lay[mode] = v;
    out[k] = lay;
  }
  return out;
}

async function saveSettings() {
  const timing = $("#ap-timing button.on")?.dataset.timing || "together";
  const r = await attempt(() => api("POST", "/api/autopilot/settings", { changes: { timing, layers: readLayers(), ...readBetween(),
    hold_release_s: +($("#ap-hold-release")?.value ?? 60) } }),
    t("apset.saved"));
  if (r) { apCfg = r.config; renderSettings(); }
}

async function loadSettings() {
  const [r, ins] = await Promise.all([get("/api/autopilot?n=1"), get("/api/inputs")]);
  apCfg = r.config;
  apDefaults = r.defaults;
  inputs = ins.inputs || [];
  renderSettings();
}

// v6 Darkness: the slider sends at most every 60 ms; the server eases it in over the look's fade
let dkLast = 0, dkTimer = null, dkHeld = false;
function sendDarkness(v) {
  clearTimeout(dkTimer);
  const go = () => { dkLast = performance.now(); api("POST", "/api/darkness", { value: v }).catch(() => null); };
  if (performance.now() - dkLast > 60) go(); else dkTimer = setTimeout(go, 60);
}

let dkEditing = false; // a marker or Time at Max being changed here: don't redraw it under the finger
let dkSentAt = 0; // and not from a live frame made before our change landed
let dkLastDk = null;
function drawDarkness(dk) {
  if (!dk) return;
  dkLastDk = dk;
  const auto = dk.mode === "auto";
  $("#ride-darkness").classList.toggle("auto", auto);
  if (!dkHeld) $("#dk-slider").value = auto ? dk.now : dk.darkness;
  $("#dk-val").textContent = `${Math.round(auto ? dk.now : dk.darkness)} %`;
  $("#dk-src").textContent = (auto ? t("darkness.auto_src", { marker: t("darkness." + (dk.marker || "min")), share: Math.round(dk.share_at_max ?? 0) })
    : t("darkness.src_" + dk.source)) + (dk.cc ? ` · ${dk.cc.describe}` : "");
  document.querySelectorAll("#dk-mode [data-dkmode]").forEach((b) => b.classList.toggle("on", b.dataset.dkmode === dk.mode));
  $("#dk-mark-min").style.left = dk.min + "%";
  $("#dk-mark-max").style.left = dk.max + "%";
  if (!dkEditing && performance.now() - dkSentAt > 1500) {
    $("#dk-min").value = dk.min;
    $("#dk-max").value = dk.max;
    $("#dk-tam").value = dk.time_at_max;
  }
  $("#dk-min-v").textContent = `${Math.round(+$("#dk-min").value)} %`;
  $("#dk-max-v").textContent = `${Math.round(+$("#dk-max").value)} %`;
  $("#dk-note").textContent = dk.dropped ? t("darkness.dropped") : "";
  document.querySelectorAll("#ride-darkness [data-dkset]").forEach((b) => {
    const v = dk.set_darkness[b.dataset.dkset];
    b.textContent = t("darkness.set_btn", { set: t("autopilot.mood_" + b.dataset.dkset), v: v === null ? t("darkness.none") : `${v} %` });
  });
}

// v7 Auto: markers and Time at Max go live (and hold until the next set change, like the slider)
function sendAuto(changes) {
  dkSentAt = performance.now();
  return api("POST", "/api/darkness", changes).then((dk) => { dkSentAt = performance.now(); drawDarkness(dk); })
    .catch((err) => toast(err.message, true));
}
function storeSetDarkness(set, value) {
  const auto = dkLastDk?.mode === "auto";
  const v = auto ? { mode: "auto", min: +$("#dk-min").value, max: +$("#dk-max").value, time_at_max: +$("#dk-tam").value }
    : value; // a plain number = that set's Manual value
  return attempt(() => api("POST", "/api/darkness/set", { set, value: v }));
}

function drawGroove(ap) {
  // G9: song energy (against this song's groove, 60 % = the groove) beside mood energy; hits / s and the baseline;
  // G8: fill + crash triggers held back by the cooldown
  const g = ap.groove, se = ap.song_energy ?? 0;
  $("#ap-song-energy").style.width = Math.round(se * 100) + "%";
  $("#ap-song-energy").parentElement.setAttribute("aria-valuenow", Math.round(se * 100));
  $("#ap-song-energy").parentElement.classList.toggle("off", !ap.drum_mode);
  $("#ap-groove").classList.toggle("hidden", !ap.drum_mode || !g);
  if (!g) return;
  const parts = [t("groove.hits", { n: g.hits_s.toFixed(1) }),
    g.learned ? t("groove.baseline", { n: g.baseline.toFixed(1) }) : t("groove.learning")];
  if (g.fill_suppressed) parts.push(t("groove.suppressed", { n: g.fill_suppressed }));
  $("#ap-groove").textContent = parts.join(" · ");
}

function update(s) {
  if (!s || !fx || !$("#page-autopilot").classList.contains("on")) return;
  const ap = s.autopilot, pick = s.ride.pick;
  drawDarkness(ap.darkness);
  drawTrim(ap.head_trim); // v14
  drawMaster(ap.move_master); // v22
  $("#ap-toggle").classList.toggle("on", ap.on);
  $("#ap-toggle").textContent = t(ap.on ? "autopilot.autopilot_on" : "autopilot.autopilot_off");
  $("#ap-hold").classList.toggle("on", ap.hold);
  document.querySelectorAll("#ride-moods [data-mood]").forEach((b) => b.classList.toggle("sel",
    b.dataset.mood === "auto" ? !ap.mood_manual : ap.mood_manual && ap.mood === b.dataset.mood));
  $("#ap-energy").style.width = Math.round(ap.energy * 100) + "%";
  $("#ap-energy").parentElement.setAttribute("aria-valuenow", Math.round(ap.energy * 100));
  drawGroove(ap); // G8 / G9
  $("#ap-between").classList.toggle("hidden", !(ap.on && ap.between));
  const sw = $("#ap-between-on"); // v12.1: Between songs on / off, right of the energy bar
  sw.classList.toggle("on", !!ap.between_on);
  sw.setAttribute("aria-checked", ap.between_on ? "true" : "false");
  const dm = $("#ap-drum-mode"); // G7: Drum mode on / off (the kit drives tempo, songs, energy, fills)
  dm.classList.toggle("on", !!ap.drum_mode);
  dm.setAttribute("aria-checked", ap.drum_mode ? "true" : "false");
  const bl = $("#ap-between-look"); // G7: the Between look button (manual between songs), with Between songs on
  bl.classList.toggle("hidden", !ap.between_on);
  bl.classList.toggle("on", !!ap.between);
  bl.setAttribute("aria-pressed", ap.between ? "true" : "false");
  $("#ap-between").textContent = t("between.badge", { s: Math.round(ap.since_hit_s ?? 0) });
  drawBetweenReset(ap); // G2
  $("#ap-state").textContent = [t("autopilot.mood_now", { mood: t("autopilot.mood_" + ap.mood) }),
    ap.paused ? t("autopilot.paused") : ap.between ? t("autopilot.between", { s: Math.round(ap.since_hit_s ?? 0) })
      : ap.next_change_s != null ? t("autopilot.next_in", { s: Math.round(ap.next_change_s) }) : "",
    ap.crossfade?.running ? t("autopilot.crossfading", { s: ap.crossfade.left_s.toFixed(1) }) : "", // v10
    t("autopilot.priority_" + s.priority.top)].filter(Boolean).join(" · ");
  const lockedNow = s.gig_lock ? "true" : "false"; // v22: L / M / H read-only under gig lock
  document.querySelectorAll("#page-autopilot .fx-moods [data-mood]").forEach((x) => x.setAttribute("aria-disabled", lockedNow));
  const warn = (ap.warnings || []).join(" "); // v12: e.g. no palette set to play in this mood
  $("#ap-warn").textContent = warn;
  $("#ap-warn").classList.toggle("hidden", !warn);
  const now = ap.held_look ? pick : ap.pick || pick; // v15: a held look is what's playing
  // one green button per bank: the type running now ("No movement" when there's none)
  document.querySelectorAll("#ride-move [data-fx]").forEach((b) => b.classList.toggle("sel", b.dataset.fx === (now.move || "")));
  document.querySelectorAll("#ride-colour [data-fx]").forEach((b) => b.classList.toggle("sel", b.dataset.fx === now.colour));
  document.querySelectorAll("#ride-palettes [data-palette]").forEach((b) => b.classList.toggle("sel", b.dataset.palette === now.palette));
  drawLayers(ap);
  if (grid) grid.update(s);
  const lastT = ap.last?.time;
  if (lastT && lastT !== lastDecision) { lastDecision = lastT; loadWhy(); }
}

export function init() {
  $("#ap-toggle").onclick = () => act("autopilot", { state: "toggle" });
  $("#ap-hold").onclick = () => act("hold");
  $("#ap-between-on").onclick = () => act("between_toggle"); // v12.1: a performance control (works under gig lock)
  $("#ap-drum-mode").onclick = () => act("drum_mode_toggle"); // G7: a performance control (works under gig lock)
  $("#ap-between-look").onclick = () => act("between_look"); // G7: hold the between-songs look / end it
  $("#ap-next").onclick = () => act("look_next");
  $("#ap-prev").onclick = () => act("look_prev");
  document.querySelectorAll("#ride-moods [data-mood]").forEach((b) => (b.onclick = () => act("mood", { mood: b.dataset.mood })));
  $("#ride-learn").onclick = () => {
    learning = !learning;
    $("#ride-learn").classList.toggle("sel", learning);
    if (learning) toast(t("autopilot.learn_help"));
  };
  // v12.1: haze moved to Perform › Haze and the HAZE button
  onCatalogue((cat) => {
    grid = grid || new StageView($("#ride-grid")); // v12.1: the one stage view (Live uses it too)
    grid.build(cat);
  });
  onState(update);
  initTrim(); // v14
  initMaster(); // v22
  const dk = $("#dk-slider");
  dk.addEventListener("pointerdown", (e) => { if (learning) { e.preventDefault(); act("darkness", {}); return; } dkHeld = true; });
  dk.addEventListener("pointerup", () => { dkHeld = false; });
  dk.addEventListener("input", () => sendDarkness(+dk.value));
  document.querySelectorAll("#ride-darkness [data-dkset]").forEach((b) => (b.onclick = async () => {
    const r = await storeSetDarkness(b.dataset.dkset, +dk.value);
    if (r) toast(t(dkLastDk?.mode === "auto" ? "darkness.stored_auto" : "darkness.stored",
      { set: t("autopilot.mood_" + b.dataset.dkset), v: +dk.value }));
  }));
  document.querySelectorAll("#dk-mode [data-dkmode]").forEach((b) => (b.onclick = () => sendAuto({ mode: b.dataset.dkmode })));
  for (const [id, key] of [["#dk-min", "min"], ["#dk-max", "max"]]) {
    const inp = $(id);
    inp.addEventListener("pointerdown", () => { dkEditing = true; });
    inp.addEventListener("input", () => {
      dkEditing = true;
      const mn = +$("#dk-min").value, mx = +$("#dk-max").value;
      if (mn > mx) { if (key === "min") $("#dk-max").value = mn; else $("#dk-min").value = mx; } // markers can't cross
      $("#dk-min-v").textContent = `${$("#dk-min").value} %`;
      $("#dk-max-v").textContent = `${$("#dk-max").value} %`;
    });
    inp.addEventListener("change", async () => {
      await sendAuto({ min: +$("#dk-min").value, max: +$("#dk-max").value });
      dkEditing = false;
    });
  }
  $("#dk-tam").addEventListener("focus", () => { dkEditing = true; });
  $("#dk-tam").addEventListener("change", async () => { await sendAuto({ time_at_max: +$("#dk-tam").value }); dkEditing = false; });
  $("#ride-exclude").onclick = () => setExcluding(!excluding);
  onLeave("autopilot", () => { if (excluding) setExcluding(false); });
  onShow("autopilot", load);
}
