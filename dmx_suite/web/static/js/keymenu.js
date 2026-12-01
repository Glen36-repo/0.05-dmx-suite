// Top-bar keys with a quick menu (v12.1 HAZE, v15 AUTOPILOT): tap = onTap; long-press (500 ms) or right-click =
// the menu, drawn by render() and placed under the key; a tap outside or Esc closes it.
import { $ } from "./dom.js";

export function keyMenu(btnSel, menuSel, onTap, render) {
  const b = $(btnSel), m = $(menuSel);
  let timer = null, long = false;
  const isOpen = () => !m.classList.contains("hidden");
  const close = () => { m.classList.add("hidden"); b.setAttribute("aria-expanded", "false"); };
  const open = () => {
    render();
    const r = b.getBoundingClientRect();
    m.style.top = `${r.bottom + 4}px`;
    m.style.left = `${Math.max(8, Math.min(window.innerWidth - 280, r.left))}px`;
    m.classList.remove("hidden");
    b.setAttribute("aria-expanded", "true");
  };
  b.addEventListener("pointerdown", () => { long = false; clearTimeout(timer); timer = setTimeout(() => { long = true; open(); }, 500); });
  const cancel = () => clearTimeout(timer);
  b.addEventListener("pointerup", cancel);
  b.addEventListener("pointerleave", cancel);
  b.addEventListener("click", () => {
    if (long) { long = false; return; }
    if (isOpen()) return close();
    onTap();
  });
  b.addEventListener("contextmenu", (e) => { e.preventDefault(); clearTimeout(timer); open(); });
  document.addEventListener("pointerdown", (e) => { if (!m.contains(e.target) && e.target.closest(btnSel) !== b) close(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
  return { open, close, isOpen };
}
