// v23.1 desk faders (Perform › Masters, Perform › Haze): the cyan fill from the bottom up to the cap follows the value
// through a CSS variable, and a 0 / 50 / 100 scale sits beside the track. Look only: the faders still are native
// upright ranges, so touch, mouse, wheel and keys work as before.
import { el } from "./dom.js";

// fill up to the cap: call after every value change, typed or set from the state
export function paint(inp) {
  const lo = +inp.min || 0, hi = +inp.max || 100;
  inp.style.setProperty("--f", String((+inp.value - lo) / (hi - lo || 1)));
}

// the scale: top, middle and bottom labels (100 / 50 / 0 by default)
export function scale(labels = ["100", "50", "0"]) {
  return el("div", { class: "desk-scale", "aria-hidden": "true" }, ...labels.map((text) => el("span", { text })));
}
