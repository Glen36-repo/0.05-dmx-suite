// 3D view light menu (v14 Part B): click a moving head (outside Setup) -> Width and Throw for the Autopilot's Move FX
// on that head, and Link heads. The same values as the Autopilot page's Head trim table (POST /api/autopilot/trim).
// A performance trim: it works under gig lock. Double-click a slider = back to 0. A small dot marks a trimmed head.
import * as THREE from "../vendor/three.module.min.js";
import { api, get, toast } from "../api.js";
import { el } from "../dom.js";
import { t } from "../i18n.js";

const DOT = new THREE.MeshBasicMaterial({ color: 0xffb020 });

export function install(view) {
  const M = { id: null, st: null, timer: null };
  view.lightMenu = M;

  const isHead = (id) => {
    const f = view.data?.fixtures.find((x) => x.id === id);
    const ty = f && view.data.types[f.type];
    return !!ty && ty.style === "head" && !ty.colour_only;
  };

  function dots(st) { // "trimmed" marker above each head with a non-zero trim
    for (const [id, g] of view.stageScene.lights) {
      let dot = g.userData.trimDot;
      const v = st?.heads?.[id];
      const on = !!v && (v.width !== 0 || v.throw !== 0);
      if (on && !dot) {
        dot = new THREE.Mesh(new THREE.SphereGeometry(0.04, 12, 8), DOT);
        dot.userData.trimDot = id;
        const size = view.data.types[view.data.fixtures.find((x) => x.id === id).type].size_m || [0.3, 0.3, 0.45];
        dot.position.set(0, 0, size[2] + 0.1);
        g.add(dot);
        g.userData.trimDot = dot;
      }
      if (dot) dot.visible = on;
    }
  }

  async function refresh() {
    const r = await get("/api/autopilot").catch(() => null);
    if (r?.head_trim) { M.st = r.head_trim; dots(M.st); if (M.id) render(); }
  }

  function close() {
    M.id = null;
    document.getElementById("v3d-lightmenu")?.remove();
  }

  function send(change) {
    clearTimeout(M.timer);
    M.timer = setTimeout(async () => {
      try {
        M.st = await api("POST", "/api/autopilot/trim", { head: M.id, ...change });
        dots(M.st);
        render(false);
      } catch (err) { toast(err.message, true); }
    }, 60);
  }

  function slider(key, v) {
    const out = el("output", { "data-trim-out": key, text: (v > 0 ? "+" : "") + Math.round(v) });
    const input = el("input", { type: "range", min: -100, max: 100, step: 1, value: v, "data-trim": key, title: t("trim.reset_tip"),
      oninput: (e) => { const n = +e.target.value; out.textContent = (n > 0 ? "+" : "") + n; send({ [key]: n }); },
      ondblclick: (e) => { e.target.value = 0; out.textContent = "0"; send({ [key]: 0 }); } });
    return el("div", { class: "trim-row" },
      el("div", { class: "row" }, el("span", { class: "grow", text: t("trim." + key) }), out),
      el("div", { class: "row trim-ends" }, el("span", { class: "muted", text: t("trim." + key + "_lo") }), input,
        el("span", { class: "muted", text: t("trim." + key + "_hi") })));
  }

  function render(rebuild = true) {
    const st = M.st;
    if (!M.id || !st) return;
    const v = st.heads[M.id] || { width: 0, throw: 0 };
    let box = document.getElementById("v3d-lightmenu");
    if (!rebuild && box) { // keep the slider being dragged; just the numbers and notes
      for (const k of ["width", "throw"]) {
        const inp = box.querySelector(`[data-trim=${k}]`);
        if (inp && document.activeElement !== inp) inp.value = v[k];
        const o = box.querySelector(`[data-trim-out=${k}]`);
        if (o && document.activeElement !== inp) o.textContent = (v[k] > 0 ? "+" : "") + Math.round(v[k]);
      }
      box.querySelector("[data-trim-clamp]")?.classList.toggle("hidden", !st.clamping.includes(M.id));
      return;
    }
    const at = box ? { left: box.style.left, top: box.style.top } : M.at;
    box?.remove();
    box = el("div", { id: "v3d-lightmenu", class: "v3d-lightmenu", role: "dialog", "aria-label": M.id },
      el("div", { class: "row" }, el("strong", { class: "grow", text: M.id }),
        el("button", { class: "mini", "aria-label": t("trim.close"), onclick: close }, "✕")),
      el("p", { class: "muted", text: t("trim.help") }),
      slider("width", v.width), slider("throw", v.throw),
      el("label", { class: "check" }, el("input", { type: "checkbox", "data-trim-link": "", checked: st.link || undefined,
        onchange: (e) => send({ link: e.target.checked }) }), el("span", { text: t("trim.link") })),
      el("p", { class: "warn-text" + (st.clamping.includes(M.id) ? "" : " hidden"), "data-trim-clamp": "", text: t("trim.limited") }));
    box.style.left = at.left;
    box.style.top = at.top;
    document.body.append(box);
  }

  M.open = async (id, x, y) => {
    if (!isHead(id)) return close();
    M.id = id;
    M.at = { left: `${Math.min(x + 12, innerWidth - 300)}px`, top: `${Math.min(y + 12, innerHeight - 260)}px` };
    document.getElementById("v3d-lightmenu")?.remove();
    await refresh();
  };
  M.close = close;
  M.refresh = refresh;
  view.hooks.static.push(() => refresh());
  view.hooks.state.push(() => { refresh(); setInterval(() => { if (M.id && !document.hidden) refresh(); }, 2000); });
}
