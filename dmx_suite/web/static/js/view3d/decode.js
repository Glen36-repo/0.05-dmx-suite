// 3D view decode (v13 Part C): one universe's 512 bytes -> each light's state, from the patch and the fixture types'
// channel maps (GET /api/view3d). The same maths as the app's display chain (app.display_colour, v10): DMX (16-bit
// with _fine) x dimmer -> the type's light curve -> linear light per emitter -> RGB (white, amber, UV mixed in) ->
// sRGB. So a lens in 3D and its cell in the 2D view show the same colour. No DOM here (tested in Node).
import { curveAt, srgbEncode } from "../curves.js";

const EMITTERS = ["red", "green", "blue", "white", "amber", "uv"];

function b64(s) {
  if (typeof atob === "function") return Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
  return Uint8Array.from(Buffer.from(s, "base64")); // Node (tests)
}

export function universes(u) {
  const out = {};
  for (const [k, v] of Object.entries(u || {})) out[k] = typeof v === "string" ? b64(v) : v;
  return out;
}

// the level of a role (0-1): the highest channel with that role (on this pixel, or any not tied to a pixel), 16-bit
// with its _fine partner
function level(type, vals, role, px) {
  let hi = null, lo = null;
  type.channels.forEach((c, i) => {
    if (px !== null && px !== undefined && c.px !== null && c.px !== undefined && c.px !== px) return;
    if (c.role === role) hi = hi === null ? vals[i] : Math.max(hi, vals[i]);
    else if (c.role === role + "_fine") lo = vals[i];
  });
  if (hi === null) return 0;
  return lo !== null ? ((hi << 8) | lo) / 65535 : hi / 255;
}

function colourOf(type, vals, px) {
  const dim = type.has_dimmer ? level(type, vals, "dimmer", null) : 1;
  const e = Object.fromEntries(EMITTERS.map((r) => [r, curveAt(type.light_curve || "linear", level(type, vals, r, px) * dim)]));
  const rgb = [e.red + e.white + e.amber + 0.4 * e.uv, e.green + e.white + 0.6 * e.amber, e.blue + e.white + e.uv].map((c) => Math.min(1, c));
  const hex = "#" + rgb.map((c) => Math.round(srgbEncode(c) * 255).toString(16).padStart(2, "0")).join("");
  return { colour: hex, light: Math.max(...rgb), rgb };
}

function axis(type, vals, role) {
  const raw = level(type, vals, role, null);
  const ch = type.channels.find((c) => c.role === role);
  return { raw, value: ch?.inv ? 1 - raw : raw }; // value: before the type's invert (what the head model takes)
}

// one light's state from its universe
export function decodeLight(f, type, frame) {
  const vals = type.channels.map((c) => frame[f.address - 1 + c.o] ?? 0);
  const out = { id: f.id };
  if (type.kind === "haze") {
    out.haze = vals[type.channels.findIndex((c) => c.role === "haze")] / 255;
    return out;
  }
  if (type.pixels) {
    out.pixels = Array.from({ length: type.pixels }, (_, i) => colourOf(type, vals, i));
    out.light = Math.max(0, ...out.pixels.map((p) => p.light));
  } else Object.assign(out, colourOf(type, vals, null));
  if (type.channels.some((c) => c.role === "pan")) {
    const p = axis(type, vals, "pan"), t = axis(type, vals, "tilt");
    out.pan = p.raw;
    out.tilt = t.raw;
    out.panModel = p.value;
    out.tiltModel = t.value;
    const sp = type.channels.findIndex((c) => c.role === "pt_speed");
    if (sp >= 0) { // 1 = fastest (MHL36: DMX 0 = fastest, the type inverts it)
      const raw = vals[sp] / 255;
      out.speed = type.channels[sp].inv ? 1 - raw : raw;
    } else out.speed = 1;
  }
  const st = type.channels.findIndex((c) => c.role === "strobe");
  if (st >= 0) {
    const v = vals[st];
    const open = type.channels[st].d ?? 255;
    out.strobe = v > 10 && Math.abs(v - open) > 8 ? 1 + 19 * (v / 255) : 0; // flashes a second (0 = not strobing)
  }
  return out;
}

// every light from the frames: {id: state}
export function decodeAll(data, frames) {
  const out = {};
  for (const f of data.fixtures) {
    const frame = frames[String(f.universe)];
    if (frame) out[f.id] = decodeLight(f, data.types[f.type], frame);
  }
  return out;
}
