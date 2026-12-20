// Live page: the rig's lights, shows and sets, setlist (v12.1: haze moved to Perform › Haze).
import { cmd } from "../api.js";
import { $, $$, busy, el, remember } from "../dom.js";
import { fillGrid } from "../btngrid.js";
import { sceneTile } from "../scenetile.js";
import { sim } from "../grid.js";
import { StageView } from "../stageview.js";
import { t } from "../i18n.js";
import { go, onShow } from "../nav.js";
import { live, onCatalogue, onState } from "../state.js";

let grid;
let view; // v12.1: the shared stage view (same component as the Autopilot page)

// the stage view folds away to bring shows, scenes and the setlist up (folded by default on a phone)
function stageFold(folded) {
  $("#live-grid").classList.toggle("folded", folded);
  const b = $("#stage-fold");
  b.textContent = t(folded ? "live.stage_show" : "live.stage_hide");
  b.setAttribute("aria-expanded", String(!folded));
  remember.set("live.stage_folded", folded);
}

function buildCatalogue(cat) {
  if (!grid) {
    view = new StageView($("#live-grid"), { centre: remember.get("live.centrelines", false),
      // lights held by Override buttons, and (H) heads held by Test / aim
      marks: (s) => [...Object.keys(s.override?.lights || {}), ...(s.held_heads || []).map((h) => h.id)] });
    grid = view.grid;
  }
  view.build(cat);
  // v10 simulator display (this screen only): display gain (stops), glow strength (v15: Dark room gone)
  const gn = $("#sim-gain"), gl = $("#sim-glow"), gv = $("#sim-gain-v");
  const showGain = () => { gv.textContent = (sim.gain > 0 ? "+" : "") + sim.gain.toFixed(1); };
  gn.value = String(sim.gain);
  gl.value = String(sim.glow);
  showGain();
  gn.oninput = () => { remember.set("sim.gain", Number(gn.value)); showGain(); grid.refreshSim(); };
  gl.oninput = () => { remember.set("sim.glow", Number(gl.value)); grid.refreshSim(); };
  const cl = $("#live-centre"); // v8: the stage centrelines on the live view (off by default)
  cl.checked = grid.showCentre;
  cl.onchange = () => { grid.setCentreLines(cl.checked); remember.set("live.centrelines", cl.checked); };

  // Shows, Scenes, then starter / generated ones (folded away): aligned grids in a saved order
  const gen = new Set(cat.generated || []);
  const showItem = ([k, s]) => ({ id: `show:${k}`, label: s.name, attrs: { "data-show": k }, onclick: () => cmd("show", { show: k }) });
  const sceneItem = ([k, s]) => ({ id: `scene:${k}`, label: "▸ " + s, attrs: { "data-scene": k }, onclick: () => cmd("scene", { scene: k }) });
  const shows = Object.entries(cat.shows).map(showItem), scenes = Object.entries(cat.scenes).map(sceneItem);
  fillGrid($("#shows"), "shows", shows.filter((i) => !gen.has(i.id)));
  const tiles = Object.entries(cat.scenes).map(([k, n]) => ({ id: `scene:${k}`, label: n,
    make: () => sceneTile(k, n, { tapPlays: true, extraTitle: t("live.drag_tip") }) })); // v10: scene tiles
  fillGrid($("#scenes"), "scenes", tiles.filter((i) => !gen.has(i.id)));
  fillGrid($("#generated"), "generated", [...shows, ...scenes].filter((i) => gen.has(i.id)));
  $("#generated-section").classList.toggle("hidden", !gen.size);
  $("#sets").dataset.sets = "";
  $("#setlist").replaceChildren(...Object.entries(cat.setlists).map(([k, s]) => el("option", { value: k }, s.name)));

  // v12: the master faders moved to Perform › Masters (masters.js); Live keeps a Grand readout
}

function render(s) {
  // redraw-ok: set and step buttons, rebuilt only when the show / set / steps change (#71)
  const cat = live.cat;
  if (!cat || !$("#page-live").classList.contains("on")) return; // v23: no DOM work while another page shows
  $("#preview").textContent = s.preview_s != null ? t("live.previewing", { s: Math.ceil(s.preview_s) }) : "";
  $$("#page-live [data-show]").forEach((b) => b.classList.toggle("sel", s.now.show === b.dataset.show));
  $$("#page-live [data-scene]").forEach((b) => b.classList.toggle("sel", s.now.mode === "scene" && s.now.scene === b.dataset.scene));
  const sets = $("#sets");
  const show = s.now.show && cat.shows[s.now.show];
  const want = show ? show.sets.join("|") : "";
  if (sets.dataset.sets !== want) {
    sets.dataset.sets = want;
    sets.replaceChildren(...(show ? show.sets.map((k) => el("button", { "data-set": k, onclick: () => cmd("set", { set: k }) }, k.toUpperCase())) : []));
  }
  $$("#sets [data-set]").forEach((b) => b.classList.toggle("sel", s.now.set === b.dataset.set));

  // the playing set's steps: tap one to jump to it
  const steps = show && s.now.set ? show.steps?.[s.now.set] || [] : [];
  const list = $("#steps");
  const key = `${s.now.show}|${s.now.set}|${steps.length}`;
  if (list.dataset.key !== key) {
    list.dataset.key = key;
    list.replaceChildren(...steps.map((st, i) => el("li", {}, el("button", { class: "link", "data-step": i, onclick: () => cmd("step", { step: i }) },
      st.name + (st.repeats ? ` ×${st.repeats}` : st.hold_beats ? ` · ${st.hold_beats} ${t("live.beats")}` : st.hold_s ? ` · ${st.hold_s} s` : "")))));
  }
  $$("#steps [data-step]").forEach((b) => b.parentElement.classList.toggle("cur", +b.dataset.step === s.now.step_index));
  const info = [];
  if (s.now.repeat) info.push(t("live.repeat", { n: s.now.repeat[0], of: s.now.repeat[1] }));
  if (s.now.time_left_s != null) info.push(t("live.time_left", { s: Math.ceil(s.now.time_left_s) }));
  $("#step-info").textContent = info.join(" · ");

  const sl = s.now.setlist && cat.setlists[s.now.setlist];
  const sendBtn = $("#setlist-send-live"); // v21: the setlist's gear messages on / off (only when its songs send any)
  sendBtn.classList.toggle("hidden", !sl?.sends);
  if (sl?.sends) {
    sendBtn.textContent = t(sl.send_gear ? "live.send_gear_on" : "live.send_gear_off");
    sendBtn.classList.toggle("sel", !!sl.send_gear);
    sendBtn.onclick = () => cmd("setlist_send", { setlist: s.now.setlist, on: !sl.send_gear });
  }
  const songs = $("#songs");
  const songsKey = JSON.stringify([s.now.setlist, sl ? sl.songs : null]);
  if (songs.dataset.key !== songsKey) { // v23: rebuilt only when the setlist changes; the current song moves in place
    songs.dataset.key = songsKey;
    songs.replaceChildren(...(sl ? sl.songs.map((n, i) =>
      el("li", {}, el("button", { class: "link", onclick: () => cmd("song", { song: i }) }, n))) : []));
  }
  [...songs.children].forEach((li, i) => li.classList.toggle("cur", i === s.now.song));

  renderHeld(s.held_heads || []);
  if (s.grand !== undefined) $("#grand-readout").textContent = t("live.grand_readout", { n: Math.round(s.grand * 100) }); // v12


  view.update(s);
}

// H: heads held by Test / aim (they keep that position over the show / Autopilot): tap one to let it go
function renderHeld(held) {
  const box = $("#live-held");
  const key = held.map((h) => `${h.id}:${h.releases_in_s == null ? "-" : Math.ceil(h.releases_in_s / 5)}`).join(",");
  if (box.dataset.key === key || busy(box)) return; // never swap a badge out from under a press (#71)
  box.dataset.key = key;
  box.classList.toggle("hidden", !held.length);
  box.replaceChildren(...(held.length ? [
    el("span", { class: "muted", text: t("held.title") }),
    ...held.map((h) => el("button", { type: "button", class: "mini held-badge", "data-held": h.id, title: t("held.tap_release"),
      onclick: () => cmd("release_positions", { heads: [h.id] }) },
      t(h.releases_in_s == null ? "held.badge" : "held.badge_in", { head: h.id, s: Math.ceil(h.releases_in_s) }))),
    held.length > 1 ? el("button", { type: "button", class: "mini", id: "live-held-all",
      onclick: () => cmd("release_positions", {}) }, t("held.release_all")) : null] : []));
}

export function init() {
  stageFold(remember.get("live.stage_folded", matchMedia("(max-width: 760px)").matches));
  $("#stage-fold").onclick = () => stageFold(!$("#live-grid").classList.contains("folded"));
  $("#grand-readout").onclick = () => go("masters"); // v12: the faders are on Perform › Masters
  $("#tap").onclick = () => cmd("tap");
  $("#bpm-set").onclick = () => { const v = +$("#bpm").value; if (v) cmd("tempo", { bpm: v }); };
  $("#setlist-go").onclick = () => cmd("setlist", { setlist: $("#setlist").value });
  onCatalogue(buildCatalogue);
  onState(render);
  onShow("live", () => live.state && render(live.state));
}
