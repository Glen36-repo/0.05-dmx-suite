// v10: scene tiles (Live page Scenes grid, Files page). The name on its own line at full tile width (two
// lines, then "…"), a small muted detail line under it, then Play (primary) and Preview 10 s along the
// bottom, always fully visible. The full name and details are the tooltip, and a long-press shows them on
// a touch screen. The playing scene's tile is highlighted; the tile that started a preview counts it down.
import { api, attempt, cmd, toast } from "./api.js";
import { $$, el } from "./dom.js";
import { t } from "./i18n.js";
import { live, onState } from "./state.js";

const HOLD_MS = 550;
const PREVIEW_S = 10;
let previewKey = null; // the scene whose tile started the running preview
let hooked = false;

// "opera · 2 layers · chase, solid" (or "· step scene"), from the catalogue's scene_info
export function sceneDetail(key) {
  const info = live.cat?.scene_info?.[key];
  const bits = [key];
  if (info) {
    if (info.step) bits.push(t("tiles.step_scene"));
    else bits.push(t(info.layers === 1 ? "tiles.layer" : "tiles.layers", { n: info.layers }));
    if (info.effects?.length) bits.push(info.effects.join(", "));
  }
  return bits.join(" · ");
}

// one tile. tapPlays: a tap on the tile itself (not a button) plays it too (the Live page: one tap mid-gig)
export function sceneTile(key, name, { tapPlays = false, extraTitle = "" } = {}) {
  const detail = sceneDetail(key);
  const title = `${name}\n${detail}` + (extraTitle ? `\n${extraTitle}` : "");
  const play = el("button", { type: "button", class: "primary", "data-act": "play", title: t("tiles.play_tip", { name }) }, t("tiles.play"));
  const prev = el("button", { type: "button", "data-act": "preview", title: t("tiles.preview_tip") }, t("tiles.preview"));
  const tile = el("div", { class: "scene-tile", "data-scene": key, title },
    el("div", { class: "st-name", text: name }),
    el("div", { class: "st-detail", text: detail }),
    el("div", { class: "st-btns" }, play, prev));
  play.addEventListener("click", (e) => { e.stopPropagation(); cmd("scene", { scene: key }); });
  prev.addEventListener("click", async (e) => {
    e.stopPropagation();
    const r = await attempt(() => api("POST", "/api/preview", { scene: key, seconds: PREVIEW_S }), (x) => x.message);
    if (r) { previewKey = key; drawPreview(PREVIEW_S); }
  });
  // long-press (touch): show the full name and details; the tap that follows doesn't play
  let timer = null, held = false;
  const cancel = () => { clearTimeout(timer); timer = null; };
  tile.addEventListener("pointerdown", (e) => {
    if (e.button > 0 || e.target.closest("button")) return;
    held = false;
    cancel();
    timer = setTimeout(() => { held = true; timer = null; navigator.vibrate?.(15); toast(`${name} · ${detail}`); }, HOLD_MS);
  });
  for (const ev of ["pointerup", "pointerleave", "pointercancel"]) tile.addEventListener(ev, cancel);
  tile.addEventListener("click", (e) => {
    if (held) { held = false; e.preventDefault(); return; }
    if (tapPlays && !e.target.closest("button")) cmd("scene", { scene: key });
  });
  hook();
  if (live.state) update(live.state);
  return tile;
}

function drawPreview(left) {
  for (const b of $$(".scene-tile [data-act=preview]")) {
    const on = left != null && previewKey !== null && b.closest(".scene-tile").dataset.scene === previewKey;
    const want = on ? t("tiles.preview_left", { s: Math.max(0, Math.ceil(left)) }) : t("tiles.preview");
    if (b.textContent !== want) b.textContent = want;
    b.classList.toggle("on", on);
  }
}

function update(s) {
  const playing = s.now?.mode === "scene" ? s.now.scene : null;
  for (const tile of $$(".scene-tile")) tile.classList.toggle("playing", tile.dataset.scene === playing);
  if (s.preview_s == null) previewKey = null;
  drawPreview(s.preview_s);
}

function hook() {
  if (hooked) return;
  hooked = true;
  onState(update);
}
