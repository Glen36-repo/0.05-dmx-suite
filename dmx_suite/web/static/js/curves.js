// v10 intensity curves, the same maths as dmx_suite/intensity.py: output curves (what the software sends),
// fixture light curves (what the fixture does with DMX) and the sRGB encoding for the screen.
import { svg } from "./dom.js";

export const OUTPUT_CURVES = ["linear", "square", "log", "s_curve"];
export const LIGHT_CURVES = ["linear", "square", "s_curve"];

// a curve from a file / the API: a name, or custom points in % (0-100)
export function curveAt(c, x) {
  x = Math.min(1, Math.max(0, x));
  if (Array.isArray(c)) {
    const p = c.map((v) => v / 100), n = p.length - 1;
    const f = x * n, i = Math.min(n - 1, Math.floor(f));
    return p[i] + (p[i + 1] - p[i]) * (f - i);
  }
  if (c === "square") return x * x;
  if (c === "log") return (100 ** x - 1) / 99;
  if (c === "s_curve") return x * x * (3 - 2 * x);
  return x;
}

export const srgbEncode = (l) => (l <= 0 ? 0 : l >= 1 ? 1 : l <= 0.0031308 ? 12.92 * l : 1.055 * l ** (1 / 2.4) - 0.055);
export const srgbDecode = (v) => (v <= 0 ? 0 : v >= 1 ? 1 : v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);

// "#rrggbb" (sRGB, as the app sends it) with a display gain in stops, worked in linear light
export function withGain(hex, stops) {
  if (!hex || !stops) return hex;
  const k = 2 ** stops;
  const ch = [1, 3, 5].map((i) => {
    const v = srgbEncode(srgbDecode(parseInt(hex.slice(i, i + 2), 16) / 255) * k);
    return Math.round(v * 255).toString(16).padStart(2, "0");
  });
  return "#" + ch.join("");
}

// a small graph of one or two curves (output in the accent colour, light dashed); `at` = a point to mark
export function curveGraph(out, light = null, at = null, size = 64) {
  const pts = (c) => [...Array(33)].map((_, i) => { const x = i / 32; return `${(x * size).toFixed(1)},${((1 - curveAt(c, x)) * size).toFixed(1)}`; }).join(" ");
  const g = svg("svg", { class: "curve-graph", viewBox: `-2 -2 ${size + 4} ${size + 4}`, width: size, height: size, role: "img" },
    svg("rect", { x: 0, y: 0, width: size, height: size, class: "curve-box" }),
    svg("line", { x1: 0, y1: size, x2: size, y2: 0, class: "curve-diag" }),
    ...(light ? [svg("polyline", { points: pts(light), class: "curve-light" })] : []),
    svg("polyline", { points: pts(out), class: "curve-out" }));
  if (at !== null && at !== undefined) g.append(svg("circle", { cx: at * size, cy: (1 - curveAt(out, at)) * size, r: 3, class: "curve-dot" }));
  return g;
}

export const curveName = (c, t) => (Array.isArray(c) ? t("curves.custom") : t(`curves.${c || "linear"}`));
