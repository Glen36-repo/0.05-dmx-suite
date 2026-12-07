// 3D view toolbar (v13): camera presets 1-6, overlays, quality, and the window controls. Slim; auto-hides after
// 3 s without the mouse moving while the window is full screen (a clean picture for a projector).
// v26.1: one row that ends at the Setup panel's left edge, never wrapping. When it doesn't fit, the camera presets
// fold into a Camera menu first, then the overlays, quality, haze and Follow into a ⋯ menu, then (a phone) the rest
// but Setup. Measured after every resize, the panel opening / closing and a control being added (fit()).
import { el } from "../dom.js";
import { t } from "../i18n.js";
import { PRESETS } from "./camera.js";
import { OVERLAYS } from "./scene.js";

export const QUALITIES = ["low", "medium", "high", "auto"];

export function buildToolbar(view) {
  const bar = document.getElementById("v3d-toolbar");
  const cams = el("span", { class: "v3d-group", id: "v3d-cams", role: "group", "aria-label": t("v3d.camera") },
    ...PRESETS.map((p, i) => el("button", { type: "button", "data-cam": p, title: `${t("v3d.cam_" + p)} (${i + 1})`,
      onclick: () => view.camera.go(p) }, `${i + 1} ${t("v3d.cam_" + p)}`)),
    el("button", { type: "button", "data-cam-save": "", title: t("v3d.save_view_tip"), onclick: () => view.saveCamera() }, t("v3d.save_view")));
  const ovList = el("div", { class: "v3d-menu" }, ...OVERLAYS.map((k) => el("label", { class: "check" },
    el("input", { type: "checkbox", "data-ov": k, checked: view.state.overlays[k] || undefined,
      onchange: (e) => view.setOverlay(k, e.target.checked) }), el("span", { text: t("v3d.ov_" + k) }))));
  const overlays = el("details", { class: "v3d-drop", id: "v3d-overlays" }, el("summary", { text: t("v3d.overlays") }), ovList);
  const quality = el("select", { id: "v3d-quality", "aria-label": t("v3d.quality"), title: t("v3d.quality"),
    onchange: (e) => view.setQuality(e.target.value) },
  ...QUALITIES.map((q) => el("option", { value: q, selected: view.state.quality === q || undefined }, t("v3d.q_" + q))));
  const camMenu = el("details", { class: "v3d-drop v3d-fold", id: "v3d-cam-menu" },
    el("summary", { title: t("v3d.camera") }, `${t("v3d.camera")} ▾`), el("div", { class: "v3d-menu", "data-fold": "cam" }));
  const overflow = el("details", { class: "v3d-drop v3d-fold v3d-overflow", id: "v3d-overflow" },
    el("summary", { title: t("v3d.more_tools"), "aria-label": t("v3d.more_tools") }, "⋯"), el("div", { class: "v3d-menu", "data-fold": "more" }));
  bar.replaceChildren(cams, camMenu, overlays, quality, el("span", { class: "v3d-extra", id: "v3d-extra" }), overflow,
    el("span", { class: "grow" }),
    el("a", { class: "button", id: "v3d-help", href: "/manual/3d-view.md", target: "_blank", title: t("v3d.help_tip") }, "ⓘ"),
    el("button", { type: "button", id: "v3d-full", title: t("v3d.full_tip"), onclick: () => view.toggleFull() }, t("v3d.full")));
  // v26.1: fit the row (see the top of the file); a click on a camera inside the folded menu closes it
  camMenu.addEventListener("click", (e) => { if (e.target.closest("[data-cam]")) camMenu.open = false; });
  bar.addEventListener("toggle", (e) => { // one menu open at a time (a menu inside ⋯ keeps ⋯ open)
    const d = e.target;
    if (!d.open) return;
    for (const o of bar.querySelectorAll("details[open]")) if (o !== d && !o.contains(d)) o.open = false;
  }, true);
  const refit = () => fitToolbar(bar);
  new ResizeObserver(refit).observe(bar);
  bar.__mo = new MutationObserver(refit); // a control added later (Setup, haze, Screenshot...)
  bar.__mo.observe(document.getElementById("v3d-extra"), { childList: true });
  window.addEventListener("resize", refit);
  view.fitToolbar = refit;
  // auto-hide in full screen
  let timer = null;
  const wake = () => {
    document.body.classList.remove("v3d-idle");
    clearTimeout(timer);
    if (document.fullscreenElement || view.state.fullscreen) timer = setTimeout(() => document.body.classList.add("v3d-idle"), 3000);
  };
  document.addEventListener("pointermove", wake);
  document.addEventListener("fullscreenchange", wake);
  // keys: 1-6 camera presets, F11 / Esc full screen (the browser does Esc itself), N names (v14)
  document.addEventListener("keydown", (e) => {
    if (e.target.closest?.("input, select, textarea")) return;
    const n = Number(e.key);
    if (n >= 1 && n <= 6 && !e.ctrlKey && !e.metaKey && !e.altKey) view.camera.go(PRESETS[n - 1]);
    if (e.key === "F11") { e.preventDefault(); view.toggleFull(); }
    if (e.key.toLowerCase() === "n" && !e.ctrlKey && !e.metaKey && !e.altKey) { // v14: Names on / off
      const on = !view.state.overlays.names;
      view.setOverlay("names", on);
      const box = bar.querySelector("[data-ov=names]");
      if (box) box.checked = on;
    }
  });
  return bar;
}

// ---------------------------------------------------------------- v26.1: fold what doesn't fit
// level 1: camera presets (and Save view) into the Camera menu; 2: Follow, travel, haze, quality, overlays into ⋯
// one at a time until the row fits;
// 3 (a phone): Points & zones, Screenshot, More, help and Full screen into ⋯ too
const FOLDS = [
  ["cam", () => [...document.querySelectorAll("#v3d-toolbar [data-cam], #v3d-toolbar [data-cam-save]")]],
  ["more", () => [document.getElementById("v3d-overlays"), document.getElementById("v3d-quality"),
    document.getElementById("v3d-haze-mode")?.closest(".v3d-group"), document.getElementById("v3d-travel"),
    document.getElementById("v3d-follow")?.closest("label")], true],
  ["more", () => ["v3d-pz", "v3d-shot", "v3d-more", "v3d-help", "v3d-full"].map((id) => document.getElementById(id))],
];

function unfold(bar) {
  for (const n of bar.querySelectorAll("[data-folded]")) {
    const home = n.__home;
    if (home?.parentNode) home.parentNode.insertBefore(n, home);
    delete n.dataset.folded;
  }
}

function overflowing(bar) {
  const right = bar.getBoundingClientRect().right - 6;
  for (const c of bar.querySelectorAll(":scope > *, :scope > .v3d-extra > *, :scope > .v3d-group > *")) {
    if (!c.offsetParent) continue;
    if (c.getBoundingClientRect().right > right + 0.5) return true;
  }
  return false;
}

export function fitToolbar(bar = document.getElementById("v3d-toolbar")) {
  if (!bar || bar.__fitting) return;
  bar.__fitting = true;
  try {
    unfold(bar);
    let level = 0;
    bar.dataset.fold = "0";
    while (level < FOLDS.length && overflowing(bar)) {
      const [where, nodes, oneByOne] = FOLDS[level];
      const menu = bar.querySelector(`[data-fold=${where}]`);
      const list = nodes().filter((n) => n && !n.dataset.folded);
      if (oneByOne) list.reverse(); // the last of the list folds first, until the row fits
      level++;
      bar.dataset.fold = String(level); // the menu's button shows before measuring
      for (const n of list) {
        if (!n.__home) n.__home = document.createComment("v3d-fold");
        n.parentNode.insertBefore(n.__home, n);
        n.dataset.folded = where;
        if (oneByOne) menu.prepend(n); else menu.append(n);
        if (oneByOne && !overflowing(bar)) break;
      }
    }
  } finally {
    bar.__mo?.takeRecords(); // our own moves aren't a new control
    bar.__fitting = false;
  }
}
