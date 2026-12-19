// Drum page (v11, Perform › Drum): everything drum-related. DRUM on / off (rule 2: drum hits flash the drum
// lights; MASTER off = no flash), flash time, fade tail, lights left out of DRUM mode (tick-box picker),
// test buttons that send a hit through the same MIDI route as the real pad, the notes heard, and the Drum Kit
// (kit.js, moved here from the MIDI page). Settings are rig edits (store: checked, backed up, gig-locked).
import { api, attempt, get } from "../api.js";
import { $, el } from "../dom.js";
import { t } from "../i18n.js";
import { onLeave, onShow } from "../nav.js";
import { lightItems, picker } from "../picker.js";
import { live as state } from "../state.js";

let view = null;
let timer = null;
let shownExclude = "";

const vel = () => +$("#drum-vel").value || 110;

async function save(settings) {
  const r = await attempt(() => api("POST", "/api/drum", { action: "settings", settings }));
  if (r) { view = r; draw(); }
}

async function hit(body) {
  const r = await attempt(() => api("POST", "/api/drum", { action: "hit", velocity: vel(), ...body }));
  if (r) $("#drum-test-result").textContent = r.result;
}

function drawExclude() {
  // redraw-ok: rebuilt only when the saved exclude list changes (the picker saves on close) (#71)
  const key = JSON.stringify([view.settings.exclude, state.cat?.fixtures?.length]);
  if (key === shownExclude) return;
  shownExclude = key;
  const { items, groups } = lightItems(state.cat?.fixtures, state.cat?.groups || {});
  const was = JSON.stringify(view.settings.exclude);
  const p = picker({ items: items.filter((i) => i.id !== "all"), groups, value: view.settings.exclude, label: t("drum.exclude") });
  p.id = "drum-exclude-picker";
  p.addEventListener("toggle", () => { // saved once the picker closes
    if (p.open || JSON.stringify(p.value) === was) return;
    save({ exclude: p.value });
  });
  $("#drum-exclude").replaceChildren(p);
}

function drawTests() {
  // redraw-ok: test-hit buttons only (#71)
  const pads = view.pads || [];
  $("#drum-tests").replaceChildren(
    el("button", { class: "drum-hit all", "data-hit": "", onclick: () => hit({}) }, t("drum.hit_all")),
    ...pads.map((p) => el("button", {
      class: "drum-hit", "data-hit": p.input || `note:${p.notes[0]}`,
      title: t("drum.hit_tip", { lights: p.fixtures.join(", ") || "-", notes: p.notes.join(" ") || "-" }),
      onclick: () => hit(p.input ? { input: p.input } : { note: p.notes[0], channel: p.channel }),
    }, p.name)));
}

// G2: between songs, one input hitting alone for > 10 s (possible ghost notes / crosstalk): amber on its test button,
// a box with Ignore (adds it to Between songs › Ignore inputs; works under gig lock, backed up)
function drawGhosts(s) {
  // redraw-ok: rebuilt only when the ghost list changes (dataset.key) (#71)
  const ghosts = s?.autopilot?.between_detail?.ghosts || [];
  const ids = new Set(ghosts.map((g) => g.input));
  document.querySelectorAll("#drum-tests [data-hit]").forEach((b) => b.classList.toggle("maybe-ghost", ids.has(b.dataset.hit)));
  const key = JSON.stringify(ghosts.map((g) => [g.input, g.hits]));
  const box = $("#drum-ghosts");
  if (box.dataset.key === key) return;
  box.dataset.key = key;
  box.classList.toggle("hidden", !ghosts.length);
  box.replaceChildren(...ghosts.map((g) => el("div", { class: "row wrap" },
    el("span", { text: t("drum.ghost", { name: g.name || g.input, hits: g.hits, s: Math.round(g.since_s), v: g.velocity }) }),
    el("button", { type: "button", title: t("drum.ghost_ignore_tip"), onclick: () => ignoreGhost(g.input) }, t("drum.ghost_ignore")))));
}

async function ignoreGhost(input) {
  const r = await attempt(() => api("POST", "/api/autopilot/action", { action: "between_ignore", input }));
  if (r) $("#drum-test-result").textContent = r.result || "";
}

function drawLive() {
  // redraw-ok: the notes-heard list, text only (#71)
  const s = state.state;
  drawGhosts(s);
  const on = !!view.drum;
  $("#drum-toggle").classList.toggle("on", on);
  $("#drum-toggle").setAttribute("aria-pressed", on);
  $("#drum-toggle").disabled = !view.available;
  $("#drum-state").textContent = !view.available ? t("drum.unavailable")
    : !(s?.master ?? view.master) ? t("drum.master_off") : on ? t("drum.on") : t("drum.off");
  $("#drum-heard").replaceChildren(...(view.heard || []).slice().reverse().map((h) => el("li", { style: h.colour ? `box-shadow: inset 4px 0 0 ${h.colour}` : "" },
    el("span", { class: "muted", text: new Date(h.time * 1000).toLocaleTimeString("en-AU", { hour12: false }) }),
    el("b", { text: `${h.note} ${h.name || ""}` }), el("span", { text: `${h.input || ""} · vel ${h.velocity}${h.port === "test" ? " · test" : ""}` }),
    el("span", { class: "muted", text: h.result }))));
}

function draw() {
  if (!view) return;
  const st = view.settings;
  if (document.activeElement !== $("#drum-flash-ms")) $("#drum-flash-ms").value = st.flash_ms;
  if (document.activeElement !== $("#drum-tail-ms")) $("#drum-tail-ms").value = st.tail_ms;
  $("#drum-tail").checked = st.tail;
  $("#drum-tail-ms").disabled = !st.tail;
  $("#drum-lights").textContent = t("drum.lights", { n: view.drum_lights.length, excluded: view.excluded.join(", ") || t("picker.none") });
  drawExclude();
  drawTests();
  drawLive();
}

async function load() {
  view = await get("/api/drum").catch(() => null);
  draw();
}

async function poll() {
  const v = await get("/api/drum").catch(() => null);
  if (!v) return;
  const changed = JSON.stringify([v.settings, v.pads, v.available]) !== JSON.stringify([view?.settings, view?.pads, view?.available]);
  view = v;
  if (changed) draw(); else drawLive();
}

export function init() {
  $("#drum-toggle").onclick = async () => {
    const r = await attempt(() => api("POST", "/api/drum", { action: "set", on: !view?.drum }));
    if (r) { view = r; drawLive(); }
  };
  $("#drum-flash-ms").onchange = (e) => save({ flash_ms: +e.target.value });
  $("#drum-tail").onchange = (e) => save({ tail: e.target.checked });
  $("#drum-tail-ms").onchange = (e) => save({ tail_ms: +e.target.value });
  const showVel = () => { $("#drum-vel-v").textContent = vel(); };
  $("#drum-vel").oninput = showVel;
  showVel();
  onShow("drum", () => { shownExclude = ""; load(); clearInterval(timer); timer = setInterval(poll, 400); });
  onLeave("drum", () => clearInterval(timer));
}
