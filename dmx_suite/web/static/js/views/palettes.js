// Palettes page (v3.1): palettes (named colour sets with tags) and named colours. Scenes name the
// colours, so changing one changes every scene that uses it; in-use deletes are refused.
import { openWheel, toHex } from "../colourwheel.js";
import { api, attempt, get, toast } from "../api.js";
import { $, el, remember } from "../dom.js";
import { t } from "../i18n.js";
import { onShow } from "../nav.js";
import { picker } from "../picker.js";
import { refreshCatalogue } from "../state.js";

let data = {}; // palettes.yaml as stored
let fx = { colours: {}, palettes: {} }; // resolved hex for drawing
let editing = null; // palette key being edited
let moodFilter = ""; // v12: show only palettes that play in this mood ("" = all)
const chosen = new Set(); // v12: palettes ticked for "Set moods"
const MOODS = ["low", "mid", "high"];
const moodItems = () => MOODS.map((m) => ({ id: m, label: t("autopilot.mood_" + m) }));

// v12: which Autopilot moods palettes play in (saved at once; built-ins are copied into palettes.yaml)
function setMoods(keys, moods) {
  return attempt(() => api("POST", "/api/palettes/moods", { palettes: keys, moods }), t("palettes.moods_saved")).then(saved);
}

const NAME = /^[a-z0-9][a-z0-9_-]{0,39}$/;
const hexOf = (c) => (typeof c === "string" && c.startsWith("#") ? c : fx.colours[c] || (typeof c === "object" ? toHex(c) : "#000000"));

async function load() {
  [data, fx] = await Promise.all([get("/api/store/palettes"), get("/api/effects")]);
  render();
}

async function saved(r) {
  if (r) {
    await refreshCatalogue();
    await load();
  }
  return r;
}

function putPalette(key, value) {
  return attempt(() => api("PUT", `/api/store/palettes/palettes/${encodeURIComponent(key)}`, { value }), t("palettes.saved")).then(saved);
}

function current(key) {
  const own = (data.palettes || {})[key];
  if (own) return JSON.parse(JSON.stringify(own));
  const p = fx.palettes[key];
  return { name: p.name, tags: [...p.tags], moods: [...(p.moods || MOODS)], colours: [...p.colours] };
}

function chip(c, i, p, key) {
  return el("span", { class: "pal-colour" },
    el("button", { class: "sw", style: `background:${hexOf(c)}`, title: typeof c === "string" ? c : toHex(c),
      onclick: () => openWheel({ value: c, names: fx.colours, onPick: (nc) => { p.colours[i] = nc; putPalette(key, p); } }) }),
    el("button", { class: "mini", title: t("palettes.left"), disabled: i === 0 || undefined,
      onclick: () => { p.colours.splice(i - 1, 0, ...p.colours.splice(i, 1)); putPalette(key, p); } }, "‹"),
    el("button", { class: "mini danger-text", title: t("palettes.remove_colour"), disabled: p.colours.length < 2 || undefined,
      onclick: () => { p.colours.splice(i, 1); putPalette(key, p); } }, "✕"));
}

function paletteCard(key) {
  const info = fx.palettes[key];
  const p = current(key);
  const open = editing === key;
  // v10: name and tags on their own line, the buttons in a row under them (no squeeze on a phone)
  const head = el("div", { class: "pal-head" },
    el("div", { class: "pal-name", title: `${info.name} · ${key}` },
      el("b", { text: info.name }), el("span", { class: "muted", text: key }),
      ...(info.builtin ? [el("span", { class: "chip", text: t("palettes.builtin") })] : []),
      ...info.tags.map((tg) => el("span", { class: "chip", text: tg }))),
    el("div", { class: "row wrap pal-btns" },
    el("label", { class: "check", title: t("palettes.select_tip") }, el("input", { type: "checkbox", class: "pal-select", "data-palette": key,
      checked: chosen.has(key) || undefined, onchange: (e) => { if (e.target.checked) chosen.add(key); else chosen.delete(key); bulkLabel(); } })),
    el("span", { class: "pal-moods", "data-palette": key }, moodPicker(key, info.moods || MOODS)),
    el("button", { onclick: () => attempt(() => api("POST", "/api/palette/preview", { palette: key, mode: "static", seconds: 8 }), (r) => r.message) }, t("palettes.preview_static")),
    el("button", { onclick: () => attempt(() => api("POST", "/api/palette/preview", { palette: key, mode: "chase", seconds: 8 }), (r) => r.message) }, t("palettes.preview_chase")),
    el("button", { class: open ? "sel" : "", onclick: () => { editing = open ? null : key; render(); } }, t("palettes.edit"))));
  const strip = el("div", { class: "pal-strip" }, ...info.hex.map((hx) => el("i", { style: `background:${hx}` })));
  if (!open) return el("div", { class: "pal-card", "data-palette": key }, head, strip);
  const tags = el("input", { value: p.tags.join(", "), placeholder: t("palettes.tags_placeholder") });
  const name = el("input", { value: p.name, placeholder: t("palettes.name") });
  const scheme = el("select", {}, ...["analogous", "complementary", "triadic", "split", "mono"].map((x) => el("option", { value: x }, t("palettes.scheme_" + x))));
  const count = el("input", { type: "number", min: 2, max: 12, value: 4, class: "narrow" });
  return el("div", { class: "pal-card open", "data-palette": key }, head, strip,
    el("div", { class: "row wrap" }, ...p.colours.map((c, i) => chip(c, i, p, key)),
      el("button", { onclick: () => openWheel({ value: "#ffffff", names: fx.colours, onPick: (nc) => { p.colours.push(nc); putPalette(key, p); } }) }, t("palettes.add_colour"))),
    el("div", { class: "row wrap" }, name, tags,
      el("button", { onclick: () => { p.name = name.value.trim() || key; p.tags = tags.value.split(",").map((x) => x.trim()).filter(Boolean); putPalette(key, p); } }, t("palettes.save"))),
    el("div", { class: "row wrap" }, el("span", { class: "muted", text: t("palettes.generate") }), scheme, count,
      el("button", { onclick: async () => {
        const r = await attempt(() => api("POST", "/api/colour/generate", { base: hexOf(p.colours[0]), scheme: scheme.value, count: +count.value }));
        if (r) { p.colours = r.colours; putPalette(key, p); }
      } }, t("palettes.generate_go"))),
    el("div", { class: "row wrap" },
      el("button", { onclick: async () => {
        const to = prompt(t("palettes.copy_name"), key + "_2");
        if (to && NAME.test(to)) { editing = to; putPalette(to, { ...p, name: p.name + " 2" }); }
      } }, t("palettes.duplicate")),
      ...(info.builtin ? [] : [
        el("button", { onclick: async () => {
          const to = prompt(t("palettes.rename_to"), key);
          if (to && to !== key && NAME.test(to)) {
            editing = to;
            await attempt(() => api("POST", "/api/store/palette", { action: "rename", name: key, new_name: to }), t("palettes.saved")).then(saved);
          }
        } }, t("palettes.rename")),
        el("button", { onclick: async () => {
          const r = await attempt(() => get(`/api/palette/export/${encodeURIComponent(key)}`));
          if (r) download(`${key}.palette.json`, JSON.stringify(r, null, 2));
        } }, t("palettes.export")),
        el("button", { class: "danger-text", onclick: async () => {
          if (!confirm(t("palettes.confirm_delete", { name: info.name }))) return;
          editing = null;
          await attempt(() => api("DELETE", `/api/store/palettes/palettes/${encodeURIComponent(key)}`), t("palettes.deleted")).then(saved);
        } }, t("palettes.delete"))])));
}

function download(name, text) {
  const url = URL.createObjectURL(new Blob([text], { type: "application/json" }));
  const a = el("a", { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000); // v23: free the download's memory
}

// v15: a named colour is a chip; tap it for a small editor (colour, value, Rename, Delete, how many palettes use it)
function colourChip([n, hx]) {
  return el("button", { type: "button", class: "colour-chip", "data-colour": n, onclick: (e) => openColour(n, hx, e.currentTarget) },
    el("i", { class: "sw", style: `background:${hx}` }), el("span", { text: n.replaceAll("_", " ") }));
}

function usedBy(n) {
  return Object.values(fx.palettes).filter((p) => (p.colours || []).includes(n)).length;
}

function closeColour() {
  $("#colour-pop").classList.add("hidden");
  document.querySelectorAll(".colour-chip.sel").forEach((b) => b.classList.remove("sel"));
}

function openColour(n, hx, chip) {
  const pop = $("#colour-pop");
  const put = (c) => attempt(() => api("PUT", `/api/store/palettes/colours/${encodeURIComponent(n)}`, { value: c }), t("palettes.saved")).then(saved);
  const value = el("input", { class: "narrow", value: hx, "aria-label": t("palettes.colour_value"), onchange: (e) => put(e.target.value.trim()) });
  pop.replaceChildren(
    el("b", { text: n.replaceAll("_", " ") }),
    el("div", { class: "row" },
      el("button", { class: "sw", style: `background:${hx}`, title: t("palettes.change_colour"),
        onclick: () => openWheel({ value: hx, names: {}, onPick: put }) }), value),
    el("p", { class: "muted", "data-used": "1", text: t("palettes.used_by", { n: usedBy(n) }) }),
    el("div", { class: "row" },
      el("button", { class: "mini", "data-act": "rename", onclick: async () => {
        const to = prompt(t("palettes.rename_to"), n);
        if (to && to !== n && NAME.test(to)) { closeColour(); await attempt(() => api("POST", "/api/store/colour", { action: "rename", name: n, new_name: to }), t("palettes.saved")).then(saved); }
      } }, t("palettes.rename")),
      el("button", { class: "mini danger-text", "data-act": "delete", onclick: async () => {
        if (!confirm(t("palettes.confirm_delete", { name: n }))) return;
        closeColour(); // refused while still used (the server says where), as before
        await attempt(() => api("DELETE", `/api/store/palettes/colours/${encodeURIComponent(n)}`), t("palettes.deleted")).then(saved);
      } }, t("palettes.delete"))));
  document.querySelectorAll(".colour-chip.sel").forEach((b) => b.classList.remove("sel"));
  chip.classList.add("sel");
  const host = $("#named-fold").getBoundingClientRect(), r = chip.getBoundingClientRect();
  pop.style.top = `${r.bottom - host.top + 6}px`;
  pop.style.left = `${Math.max(0, Math.min(host.width - 300, r.left - host.left))}px`;
  pop.classList.remove("hidden");
}

// saved when the drop-down closes (one save for several ticks, so the page doesn't redraw while ticking)
function moodPicker(key, value) {
  const p = picker({ items: moodItems(), value, label: t("palettes.moods"), all: t("palettes.moods_all") });
  p.addEventListener("toggle", () => {
    if (!p.open && p.value.join() !== value.join()) setMoods([key], p.value);
  });
  return p;
}

function bulkLabel() {
  $("#pal-bulk-go").textContent = t("palettes.bulk_go", { n: chosen.size });
  $("#pal-bulk-go").disabled = !chosen.size;
}

function render() {
  const keys = Object.keys(fx.palettes).filter((k) => !moodFilter || (fx.palettes[k].moods || MOODS).includes(moodFilter));
  $("#palette-list").replaceChildren(...keys.map(paletteCard));
  for (const k of [...chosen]) if (!fx.palettes[k]) chosen.delete(k);
  bulkLabel();
  const own = Object.keys(data.colours || {});
  const named = Object.entries(fx.colours).filter(([n]) => own.includes(n));
  $("#named-colours").replaceChildren(...named.map(colourChip));
  $("#named-count").textContent = String(named.length);
  closeColour();
}

export function init() {
  // v12: mood filter and "Set moods" for the ticked palettes
  $("#pal-mood-filter").replaceChildren(el("option", { value: "" }, t("palettes.filter_all")),
    ...MOODS.map((m) => el("option", { value: m }, t("palettes.filter_mood", { mood: t("autopilot.mood_" + m) }))));
  $("#pal-mood-filter").onchange = (e) => { moodFilter = e.target.value; render(); };
  const bulk = picker({ items: moodItems(), value: MOODS, label: t("palettes.moods"), all: t("palettes.moods_all") });
  bulk.id = "pal-bulk-moods";
  $("#pal-bulk-moods-host").replaceChildren(bulk);
  $("#pal-bulk-go").onclick = () => setMoods([...chosen], bulk.value).then((r) => { if (r) { chosen.clear(); render(); } });
  $("#palette-new").onclick = () => {
    const key = $("#palette-new-name").value.trim();
    if (!NAME.test(key)) return toast(t("palettes.bad_name"), true);
    editing = key;
    putPalette(key, { name: key.replace(/_/g, " "), tags: [], colours: ["white"] });
  };
  const fold = $("#named-fold"); // shut by default, remembered per screen
  fold.open = remember.get("palettes.named_open", false) === true;
  fold.addEventListener("toggle", () => { remember.set("palettes.named_open", fold.open); if (!fold.open) closeColour(); });
  document.addEventListener("pointerdown", (e) => { if (!e.target.closest("#colour-pop, .colour-chip, .wheel-dialog, dialog")) closeColour(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeColour(); });
  $("#colour-new").onclick = (e) => {
    e.preventDefault(); // in the fold's header: don't open / shut it
    const n = (prompt(t("palettes.colour_placeholder")) || "").trim();
    if (!n) return;
    if (!NAME.test(n)) return toast(t("palettes.bad_name"), true);
    fold.open = true;
    openWheel({ value: "#ffffff", names: {}, onPick: (c) => attempt(() => api("PUT", `/api/store/palettes/colours/${encodeURIComponent(n)}`, { value: c }), t("palettes.saved")).then(saved) });
  };
  $("#palette-import").onchange = async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    try {
      const body = { action: "import", data: JSON.parse(await f.text()) };
      let r = await api("POST", "/api/store/palette", body).catch((err) => err);
      if (r instanceof Error && confirm(r.message + "\n" + t("palettes.import_overwrite"))) r = await api("POST", "/api/store/palette", { ...body, overwrite: true });
      else if (r instanceof Error) throw r;
      toast(t("palettes.imported"));
      await saved(r);
    } catch (err) {
      toast(err.message, true);
    }
    e.target.value = "";
  };
  onShow("palettes", load);
}
