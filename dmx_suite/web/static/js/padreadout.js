// v22 pan / tilt readout beside a head pad (Heads page, Calibrate, 3D Beam match, 3D Axis set): the head's pan and
// tilt as actually sent - after head limits, exclusion and room zones (rule 8) - as DMX coarse (and fine on 16-bit
// heads) plus degrees from centre, with "limited" when rule 8 holds it back. Each number is editable: type and Enter,
// - / + steps it by 1, the mouse wheel steps the field under it (Shift = the fine byte). A typed value is sent as the
// head's position through the same override as the pad, so the rule layer still clamps it. Underneath: every other
// moving head's live values, with Copy from (send that head's DMX values to this one).
// Fed by the main window's live state when given `onState` (no extra requests); else (the 3D window) it reads
// /api/heads/output four times a second while it's on screen.
// v26 (Heads page): `table` adds a labelled header (Coarse 0-255 / Fine / Angle); `angle(axis, ro)` words the angle.
import { cmd, get } from "./api.js";
import { stepBytes } from "./dmxstep.js";
import { el } from "./dom.js";
import { t } from "./i18n.js";

const POLL_MS = 250;
const fed = new Set(); // readouts fed by a live state feed
const hooked = new WeakSet(); // onState functions already listened to (one listener each, for every readout)

function hook(onState) {
  if (hooked.has(onState)) return;
  hooked.add(onState);
  onState((s) => {
    const heads = Object.fromEntries((s.fixtures || []).filter((f) => f.dmx && f.out).map((f) => [f.id, { fixture: f.id, ...f }]));
    for (const r of [...fed]) {
      if (!r.isConnected && r.seen) fed.delete(r);
      else r.feed(heads);
    }
  });
}

// DMX bytes -> the 0-1 position the engine takes (and splits back into exactly these bytes)
export function dmxToPos(bytes, invert = false) {
  const v = bytes.length > 1 ? (bytes[0] * 256 + bytes[1]) / 65535 : bytes[0] / 255;
  return invert ? 1 - v : v;
}

const fmt = (ro, axis) => `${ro.dmx[axis].join(" / ")} · ${ro.deg[axis] > 0 ? "+" : ""}${ro.deg[axis]}°`;

export function padReadout({ fid, send = null, others = true, disabled = () => false, onState = null, table = false, angle = null }) {
  const root = el("div", { class: "pad-readout" + (table ? " ro-table" : ""), "data-readout": fid });
  if (table) {
    root.append(el("div", { class: "ro-head", "aria-hidden": "true" }, el("span", {}),
      el("span", { text: t("readout.col_coarse") }), el("span", { text: t("readout.col_fine") }), el("span", { text: t("readout.col_angle") })));
  }
  let ro = null, all = {}, timer = null, editing = null, seen = false;
  const pending = {}; // axis -> {bytes, until}: what was just sent, kept over older reads until it shows up
  const accept = (next) => {
    for (const [axis, p] of Object.entries(pending)) {
      if (next.dmx[axis].join() === p.bytes.join() || performance.now() > p.until || next.limited) delete pending[axis];
      else next = { ...next, dmx: { ...next.dmx, [axis]: p.bytes } };
    }
    ro = next;
  };
  const go = (pos) => (send ? send(pos.pan, pos.tilt) : cmd("position", { fixture: fid, pan: pos.pan, tilt: pos.tilt }));

  function sendBytes(axis, bytes) {
    if (!ro || disabled()) return;
    const max = bytes.length > 1 ? [255, 255] : [255];
    const b = bytes.map((v, i) => Math.max(0, Math.min(max[i], Math.round(Number(v) || 0))));
    const pos = { pan: ro.out.pan, tilt: ro.out.tilt };
    pos[axis] = dmxToPos(b, ro.invert?.[axis]);
    ro.dmx[axis] = b; // shown at once; the next read shows what was really sent
    pending[axis] = { bytes: b, until: performance.now() + 600 };
    go(pos);
  }

  function field(axis, i) {
    const inp = el("input", { type: "number", min: "0", max: "255", step: "1", class: "ro-num", inputmode: "numeric",
      "data-axis": axis, "data-byte": i ? "fine" : "coarse", "aria-label": t(`readout.${axis}_${i ? "fine" : "coarse"}`, { id: fid }) });
    const commit = () => { if (!ro) return; const b = [...ro.dmx[axis]]; b[i] = inp.value; editing = null; sendBytes(axis, b); };
    inp.addEventListener("focus", () => { editing = inp; });
    inp.addEventListener("blur", () => { if (editing === inp) editing = null; });
    inp.addEventListener("keydown", (ev) => { if (ev.key === "Enter") { ev.preventDefault(); commit(); inp.select(); } });
    inp.addEventListener("wheel", (ev) => {
      if (!ro || disabled()) return;
      ev.preventDefault();
      const byte = ev.shiftKey && ro.fine ? 1 : i;
      step(axis, byte, ev.deltaY < 0 ? 1 : -1);
    }, { passive: false });
    return inp;
  }

  function step(axis, byte, d) { // #102: the fine byte carries into the coarse one
    if (!ro) return;
    sendBytes(axis, stepBytes(ro.dmx[axis], byte, d));
  }

  const btn = (axis, byte, d) => el("button", { type: "button", class: "ro-step", "data-axis": axis, "data-byte": byte ? "fine" : "coarse",
    "data-step": d > 0 ? "up" : "down", "aria-label": t(d > 0 ? "readout.up" : "readout.down", { axis: t(`readout.${axis}`) }),
    onclick: () => step(axis, byte, d) }, d > 0 ? "+" : "−");

  const rows = {};
  for (const axis of ["pan", "tilt"]) {
    const c = field(axis, 0), f = field(axis, 1);
    const deg = el("span", { class: "ro-deg" });
    const fineBox = el("span", { class: "ro-fine" }, btn(axis, 1, -1), f, btn(axis, 1, 1));
    rows[axis] = { c, f, deg, fineBox };
    root.append(el("div", { class: "ro-row", "data-axis": axis }, el("span", { class: "ro-label", text: t(`readout.${axis}`) }),
      btn(axis, 0, -1), c, btn(axis, 0, 1), fineBox, deg));
  }
  const lim = el("span", { class: "ro-limited", hidden: true, text: t("readout.limited") });
  const list = el("ul", { class: "ro-others" });
  root.append(lim);
  if (others) root.append(el("details", { class: "ro-compare" }, el("summary", { text: t("readout.compare") }), list));

  function draw() {
    if (!ro) return;
    for (const axis of ["pan", "tilt"]) {
      const r = rows[axis];
      if (editing !== r.c) r.c.value = ro.dmx[axis][0];
      r.fineBox.hidden = !ro.fine;
      if (ro.fine && editing !== r.f) r.f.value = ro.dmx[axis][1];
      r.deg.textContent = angle ? angle(axis, ro) : `${ro.deg[axis] > 0 ? "+" : ""}${ro.deg[axis]}°`;
      for (const x of [r.c, r.f]) x.disabled = disabled();
    }
    root.querySelectorAll(".ro-step").forEach((b) => { b.disabled = disabled(); });
    lim.hidden = !ro.limited;
    root.classList.toggle("limited", !!ro.limited);
    if (!others) return;
    list.replaceChildren(...Object.values(all).filter((h) => h.fixture !== fid).map((h) => el("li", { "data-other": h.fixture },
      el("b", { text: h.fixture }), el("span", { text: `${t("readout.pan")} ${fmt(h, "pan")}` }),
      el("span", { text: `${t("readout.tilt")} ${fmt(h, "tilt")}` }), h.limited ? el("span", { class: "ro-limited", text: t("readout.limited") }) : null,
      el("button", { type: "button", class: "ro-copy", disabled: disabled() || undefined, onclick: () => copyFrom(h) }, t("readout.copy_from")))));
  }

  function copyFrom(h) {
    if (!ro || disabled()) return;
    // the other head's DMX bytes (as sent) on this head - same numbers, read through this head's type
    const bytes = (axis) => (ro.fine ? (h.dmx[axis].length > 1 ? h.dmx[axis] : [h.dmx[axis][0], 0]) : [h.dmx[axis][0]]);
    go({ pan: dmxToPos(bytes("pan"), ro.invert?.pan), tilt: dmxToPos(bytes("tilt"), ro.invert?.tilt) });
  }

  async function poll() {
    if (!root.isConnected) {
      if (seen) { timer = null; return; } // taken off the page: stop
      timer = setTimeout(poll, POLL_MS); // not mounted yet
      return;
    }
    seen = true;
    if (!root.closest("[hidden]") && root.offsetParent !== null) {
      try {
        const r = await get("/api/heads/output");
        all = r.heads || {};
        if (all[fid]) { accept(all[fid]); draw(); }
      } catch { /* the next read */ }
    }
    timer = setTimeout(poll, POLL_MS);
  }
  root.refresh = draw;
  root.latest = () => ro; // #102: the jog pad starts its nudges from where the head really is
  if (onState) { // the main window: the live state already carries every head's output
    root.feed = (heads) => {
      if (root.isConnected) root.seen = true;
      all = heads;
      if (all[fid]) { accept(all[fid]); draw(); }
    };
    fed.add(root);
    hook(onState);
    return root;
  }
  root.start = () => { if (!timer) timer = setTimeout(poll, 0); };
  queueMicrotask(() => root.start());
  return root;
}
