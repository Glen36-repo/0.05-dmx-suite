// v13: open the 3D view (a pop-out window, never a page in here). Desktop app: the shell opens a second native
// window (WebView2 has no plain window.open); a browser: one named window, reused (never a second copy); a phone or
// tablet: /3d full screen in a new tab at Low quality. Nothing of the 3D renderer loads in this window.
import { toast } from "./api.js";
import { t } from "./i18n.js";
import { onState } from "./state.js";

const coarse = () => matchMedia("(pointer: coarse) and (max-width: 1100px)").matches;

// v24: opts {setup: "heads", head} opens straight on Set up head (/3d?setup=heads&head=<id>); an open 3D window
// is reused (a browser navigates the named window; the desktop app brings its window forward and sends it there).
export function deepQuery({ setup, head } = {}) {
  const q = new URLSearchParams();
  if (setup) q.set("setup", setup);
  if (setup && head) q.set("head", head);
  return q;
}

export function open3d(view = "1", opts = {}) {
  view = String(view || "1");
  const deep = deepQuery(opts);
  const api = window.pywebview?.api;
  if (api?.open_3d) return api.open_3d(view, deep.toString());
  const q = new URLSearchParams();
  if (view !== "1") q.set("view", view);
  for (const [k, v] of deep) q.set(k, v);
  if (coarse()) q.set("phone", "1");
  const url = `/3d${q.size ? `?${q}` : ""}`;
  const w = coarse() ? window.open(url, "_blank")
    : window.open(url, view === "1" ? "dmx3d" : `dmx3d-${view}`, "popup,width=1100,height=700");
  if (!w) toast(t("v3d.popup_blocked"), true);
  else w.focus?.();
  return w;
}

export function initOpen3d() {
  document.getElementById("view3d-btn")?.addEventListener("click", () => open3d());
  document.getElementById("menu-3d")?.addEventListener("click", () => open3d());
  let asked = null; // MIDI / Claude open_3d in a browser session: the page opens it (the desktop app does it itself)
  onState((s) => {
    const n = s.view3d?.requests ?? 0;
    if (asked !== null && n > asked) open3d();
    asked = n;
  });
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "3") { e.preventDefault(); open3d(); } // Ctrl+3
  });
}
