// Live page: the rig's lights, shows and sets, setlist, masters, haze.
import { api, cmd, toast } from "../api.js";
import { $, $$, el, remember } from "../dom.js";
import { fillGrid } from "../btngrid.js";
import { sceneTile } from "../scenetile.js";
import { sim } from "../grid.js";
import { StageView } from "../stageview.js";
import { initHazePanel, renderHazePanel } from "../hazepanel.js";
import { t } from "../i18n.js";
import { go } from "../nav.js";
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
      stage: { show: remember.get("live.stage", true) }, // v9: the stage in metres (calibrated rigs)
      marks: (s) => Object.keys(s.override?.lights || {}) }); // lights held by Override buttons
    grid = view.grid;
  }
  view.build(cat);
  for (const x of document.querySelectorAll("#page-live .stage-only")) x.classList.toggle("hidden", !cat.stage); // v9
  const sv = $("#live-stage");
  sv.checked = grid.stageLayer.show;
  sv.onchange = () => { grid.stageLayer.setShow(sv.checked); remember.set("live.stage", sv.checked); };
  const fo = $("#live-follow"); // v9: drag on the stage to move the Follow target; off = back to its path
  fo.checked = grid.stageFollow;
  fo.onchange = () => {
    grid.stageFollow = fo.checked;
    $("#live-grid").classList.toggle("following", fo.checked);
    if (!fo.checked) api("POST", "/api/follow", { clear: true }).catch((e) => toast(e.message, true));
  };
  // v10 simulator display (this screen only): dark room, display gain (stops), glow strength
  const dk = $("#sim-dark"), gn = $("#sim-gain"), gl = $("#sim-glow"), gv = $("#sim-gain-v");
  const showGain = () => { gv.textContent = (sim.gain > 0 ? "+" : "") + sim.gain.toFixed(1); };
  dk.checked = sim.dark;
  gn.value = String(sim.gain);
  gl.value = String(sim.glow);
  showGain();
  dk.onchange = () => { remember.set("sim.dark", dk.checked); grid.refreshSim(); };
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
  const cat = live.cat;
  if (!cat) return;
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
  $("#songs").replaceChildren(...(sl ? sl.songs.map((n, i) =>
    el("li", { class: i === s.now.song ? "cur" : "" }, el("button", { class: "link", onclick: () => cmd("song", { song: i }) }, n))) : []));

  if (s.grand !== undefined) $("#grand-readout").textContent = t("live.grand_readout", { n: Math.round(s.grand * 100) }); // v12

  const h = s.haze;
  const bits = [h.enabled ? t("haze.mode", { mode: t("haze." + h.mode) }) : t("haze.disabled"), t(h.on ? "haze.output_on" : "haze.output_off")];
  if (h.boosting) bits.push(t("haze.boosting"));
  if (h.resting) bits.push(t("haze.resting"));
  if (h.next_pulse_s != null) bits.push(t("haze.next_pulse", { s: Math.round(h.next_pulse_s) }));
  if (h.auto_off_s != null) bits.push(t("haze.auto_off", { min: Math.round(h.auto_off_s / 60) }));
  if (h.boost_cooldown_s) bits.push(t("haze.cooldown", { s: Math.round(h.boost_cooldown_s) }));
  if (h.testing) bits.push(t("haze.testing", { mode: t("haze.b_" + h.testing) }));
  $("#haze").textContent = bits.join(" · ");
  $$("[data-haze]").forEach((b) => b.classList.toggle("sel", h.mode === b.dataset.haze));
  renderHazePanel(h);

  view.update(s);
}

export function init() {
  stageFold(remember.get("live.stage_folded", matchMedia("(max-width: 760px)").matches));
  $("#stage-fold").onclick = () => stageFold(!$("#live-grid").classList.contains("folded"));
  $("#grand-readout").onclick = () => go("masters"); // v12: the faders are on Perform › Masters
  $("#tap").onclick = () => cmd("tap");
  $("#bpm-set").onclick = () => { const v = +$("#bpm").value; if (v) cmd("tempo", { bpm: v }); };
  $("#setlist-go").onclick = () => cmd("setlist", { setlist: $("#setlist").value });
  $$("[data-haze]").forEach((b) => (b.onclick = () => cmd("haze", { action: b.dataset.haze })));
  const boost = $("#boost");
  boost.addEventListener("pointerdown", (e) => { e.preventDefault(); boost.classList.add("on"); cmd("haze", { action: "boost" }); });
  const up = () => { if (boost.classList.contains("on")) { boost.classList.remove("on"); cmd("haze", { action: "release" }); } };
  ["pointerup", "pointerleave", "pointercancel"].forEach((ev) => boost.addEventListener(ev, up));
  initHazePanel();
  onCatalogue(buildCatalogue);
  onState(render);
}
