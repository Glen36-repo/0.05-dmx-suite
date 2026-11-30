// 3D view toolbar (v13): camera presets 1-6, overlays, quality, and the window controls. Slim; auto-hides after
// 3 s without the mouse moving while the window is full screen (a clean picture for a projector).
import { el } from "../dom.js";
import { t } from "../i18n.js";
import { PRESETS } from "./camera.js";
import { OVERLAYS } from "./scene.js";

export const QUALITIES = ["low", "medium", "high", "auto"];

export function buildToolbar(view) {
  const bar = document.getElementById("v3d-toolbar");
  const cams = el("span", { class: "v3d-group", role: "group", "aria-label": t("v3d.camera") },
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
  bar.replaceChildren(cams, overlays, quality, el("span", { class: "v3d-extra", id: "v3d-extra" }),
    el("span", { class: "grow" }),
    el("a", { class: "button", id: "v3d-help", href: "/manual/3d-view.md", target: "_blank", title: t("v3d.help_tip") }, "ⓘ"),
    el("button", { type: "button", id: "v3d-full", title: t("v3d.full_tip"), onclick: () => view.toggleFull() }, t("v3d.full")));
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
