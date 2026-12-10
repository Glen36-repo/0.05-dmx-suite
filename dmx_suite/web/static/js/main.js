// 0.05 DMX Suite UI: plain ES modules, no build step, no internet needed.
import { initA11y } from "./a11y.js";
import { cmd } from "./api.js";
import { applyMotion } from "./dom.js";
import { apply, load } from "./i18n.js";
import { initInfo } from "./info.js";
import * as nav from "./nav.js";
import { initOpen3d } from "./open3d.js";
import { start } from "./state.js";
import * as override from "./views/override.js";
import * as claude from "./views/claude.js";
import * as files from "./views/files.js";
import * as fixtures from "./views/fixtures.js";
import * as heads from "./views/heads.js";
import * as layout from "./views/layout.js";
import * as liveView from "./views/live.js";
import * as midi from "./views/midi.js";
import * as monitor from "./views/monitor.js";
import * as palettes from "./views/palettes.js";
import * as review from "./views/review.js";
import * as autopilot from "./views/autopilot.js";
import * as apkey from "./views/apkey.js";
import * as looks from "./views/looks.js";
import * as scenes from "./views/scenes.js";
import * as setup from "./views/setup.js";
import * as shows from "./views/shows.js";
import * as top from "./views/top.js";
import * as wizard from "./views/wizard.js";
import * as calibrate from "./views/calibrate.js";
import * as curvetools from "./views/curvetools.js";
import * as fadetest from "./views/fadetest.js";
import * as drum from "./views/drum.js";
import * as masters from "./views/masters.js";
import * as haze from "./views/haze.js";
import * as seen from "./views/seen.js";
import * as standby from "./views/standby.js";

// any button with data-cmd sends that control command, with its other data-* as arguments
document.addEventListener("click", (ev) => {
  const b = ev.target.closest("[data-cmd]");
  if (!b) return;
  const args = {};
  for (const [k, v] of Object.entries(b.dataset)) if (k !== "cmd" && !k.startsWith("i18n")) args[k] = v;
  cmd(b.dataset.cmd, args);
});

// keep the screen awake while the app is showing (lost when hidden: asked for again on return)
async function wakeLock() {
  try {
    if (document.visibilityState === "visible" && navigator.wakeLock) await navigator.wakeLock.request("screen");
  } catch {} // not allowed (e.g. battery saver): carry on
}
document.addEventListener("visibilitychange", wakeLock);

(async () => {
  wakeLock();
  await load("en");
  apply();
  for (const view of [top, liveView, autopilot, review, layout, scenes, shows, override, fixtures, heads, palettes, midi, monitor, setup, claude, files, wizard, calibrate, curvetools, fadetest, drum, masters, haze, apkey, looks, seen, standby]) view.init();
  nav.init();
  initInfo();
  initOpen3d();
  initA11y();
  applyMotion();
  await start();
  document.body.classList.add("ready");
})();
