// v15: the AUTOPILOT key in the top bar, built like HAZE. Name on top, state under it: the set and the time to the
// next look (LOW · 0:33), HOLD, BETWEEN or OFF; green outline while on (v15 Looks: amber LOOK / the held look's
// name, tap = back). Tap = Autopilot on / off; long-press or
// right-click = quick menu (LOW / MID / HIGH, Auto mood, Hold, Next look, Open Autopilot page). The same controls
// as the Autopilot page, so they work under gig lock.
import { api, attempt } from "../api.js";
import { $, el } from "../dom.js";
import { t } from "../i18n.js";
import { keyMenu } from "../keymenu.js";
import { go } from "../nav.js";
import { live, onState } from "../state.js";

const act = (action, params = {}) => attempt(() => api("POST", "/api/autopilot/action", { action, ...params }));
const mmss = (s) => { s = Math.max(0, Math.ceil(s)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
let menu = null;

export function stateText(a) {
  if (!a || !a.on) return t("apkey.off");
  if (a.between) return t("apkey.between");
  const mood = t(`autopilot.mood_${a.mood}`);
  if (a.hold) return t("apkey.hold", { mood });
  return a.next_change_s != null ? `${mood} · ${mmss(a.next_change_s)}` : mood;
}

function render(a) {
  const b = $("#ap-btn");
  const held = !!a?.held_look; // v15: a saved look held: amber, LOOK / its name, tap = back
  b.classList.toggle("on", !!a?.on && !held);
  b.classList.toggle("held", held);
  b.querySelector(".hz-name").textContent = held ? t("looks.look") : t("apkey.name");
  $("#ap-btn-state").textContent = held ? a.held_name : stateText(a);
  if (menu?.isOpen()) renderMenu(a);
}

let menuSig = "";
function renderMenu(a, force = false) {
  // redraw-ok: menu buttons only; rebuilt only when what it shows changes (#71)
  // v23: rebuilt only when what it shows changes (an open menu was rebuilt 10 times a second under a finger)
  const sig = JSON.stringify([a?.mood, !!a?.mood_manual, !!a?.hold]);
  if (!force && sig === menuSig && $("#ap-menu").childElementCount) return;
  menuSig = sig;
  const mood = (m) => el("button", { role: "menuitem", class: a?.mood === m && a?.mood_manual ? "sel" : "", "data-ap-menu": m,
    onclick: () => act("mood", { mood: m }) }, t(`autopilot.mood_${m}`));
  $("#ap-menu").replaceChildren(
    el("div", { class: "row" }, mood("low"), mood("mid"), mood("high")),
    el("button", { role: "menuitem", class: a?.mood_manual ? "" : "sel", "data-ap-menu": "auto", onclick: () => act("mood", { mood: "auto" }) },
      t("autopilot.mood_auto")),
    el("div", { class: "row" },
      el("button", { role: "menuitem", class: a?.hold ? "sel" : "", "data-ap-menu": "hold", onclick: () => act("hold") }, t("autopilot.hold")),
      el("button", { role: "menuitem", "data-ap-menu": "next", onclick: () => act("look_next") }, t("autopilot.next"))),
    el("button", { role: "menuitem", class: "link", "data-ap-menu": "open", onclick: () => { menu.close(); go("autopilot"); } }, t("apkey.open")));
}

export function init() {
  menu = keyMenu("#ap-btn", "#ap-menu", () => act(live.state?.autopilot?.held_look ? "look_exit" : "autopilot",
    live.state?.autopilot?.held_look ? {} : { state: "toggle" }), () => renderMenu(live.state?.autopilot, true));
  onState((s) => render(s.autopilot));
}
