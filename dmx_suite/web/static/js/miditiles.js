// v16 MIDI page: how a device's inputs are laid out as tiles, and how a tile lights when its message arrives.
//   grid        - message order (type, number), a wrapping grid
//   pedal_board - program changes in banks of ten (bank = number // 10 + 1, pedal = number % 10 + 1; the FCB1010's
//                 bank 1 is PC 0-9), two rows of five for the bank shown, CC / expression pedals as tall tiles
//   drum_kit    - cymbals then toms (rack to floor) on the top row; hi-hat, snare, kick, then the rest below
import { reducedMotion } from "./dom.js";

const TYPE_ORDER = { program_change: 0, note: 1, control_change: 2, osc: 3 };
const num = (i) => (i.notes && i.notes.length ? i.notes[0] : i.number ?? 0);
const byMessage = (a, b) => (TYPE_ORDER[a.type] ?? 9) - (TYPE_ORDER[b.type] ?? 9) || num(a) - num(b);

export const bankOf = (i) => Math.floor(num(i) / 10) + 1;

export function pedalBoard(list) {
  const pcs = list.filter((i) => i.type === "program_change").sort(byMessage);
  const ccs = list.filter((i) => i.type !== "program_change").sort(byMessage);
  const banks = [...new Set(pcs.map(bankOf))].sort((a, b) => a - b);
  return { banks, pcs, ccs };
}

const role = (i) => (i.roles || []).find((r) => ["cymbal", "tom", "hat", "snare", "kick"].includes(r)) || "";

export function drumKit(list) {
  const top = [...list.filter((i) => role(i) === "cymbal").sort((a, b) => num(a) - num(b)),
    ...list.filter((i) => role(i) === "tom").sort((a, b) => num(b) - num(a))];
  const order = { hat: 0, snare: 1, kick: 2 };
  const bottom = list.filter((i) => role(i) in order).sort((a, b) => order[role(a)] - order[role(b)] || num(a) - num(b));
  const rest = list.filter((i) => !top.includes(i) && !bottom.includes(i)).sort(byMessage);
  return { top, bottom: [...bottom, ...rest] };
}

export const grid = (list) => [...list].sort(byMessage);

// counts: a CC fires a lot - compact over 999; pads and pedals stay exact up to 99 999
export function countText(n, cc) {
  if (!n) return "";
  const limit = cc ? 999 : 99999;
  if (n <= limit) return String(n);
  return n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : `${(n / 1000).toFixed(n >= 1e4 ? 0 : 1)}k`;
}

// a message for this tile: brighter for a harder hit (a floor so a soft one still shows), ~300 ms fade; a note held
// stays lit until its note-off; a CC moves the bar and pulses the outline instead
export function light(tile, e) {
  if (!tile) return;
  const countEl = tile.querySelector(".tile-n");
  if (countEl && !(e.type === "note_off" || (e.type === "note_on" && !e.value))) {
    const n = (+tile.dataset.n || 0) + 1;
    tile.dataset.n = String(n);
    countEl.textContent = countText(n, tile.classList.contains("cc"));
  }
  if (tile.classList.contains("cc")) {
    const bar = tile.querySelector(".tile-bar i");
    if (bar) bar.style.height = `${Math.round((e.value / 127) * 100)}%`;
  }
  if (reducedMotion()) return;
  const off = e.type === "note_off" || (e.type === "note_on" && !e.value);
  if (off) { // the note let go: the flash still lasts its ~300 ms
    tile.dataset.held = "";
    clearTimeout(tile._fade);
    tile._fade = setTimeout(() => { if (!tile.dataset.held) tile.classList.remove("lit"); }, Math.max(0, 300 - (performance.now() - (tile._litAt || 0))));
    return;
  }
  tile.style.setProperty("--lit", String(e.type === "note_on" ? 0.35 + 0.65 * (e.value / 127) : 1));
  tile.classList.remove("lit", "pulse");
  void tile.offsetWidth; // restart the fade
  tile.classList.add(tile.classList.contains("cc") ? "pulse" : "lit");
  tile._litAt = performance.now();
  if (e.type === "note_on") tile.dataset.held = "1";
  clearTimeout(tile._fade);
  tile._fade = setTimeout(() => { if (!tile.dataset.held) tile.classList.remove("lit", "pulse"); tile.classList.remove("pulse"); }, 300);
}
