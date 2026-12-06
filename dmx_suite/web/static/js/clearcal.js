// v22 Clear calibration (3D Setup panel, each Heads page pad, Calibrate page Clear all): a dry run first, then a
// confirm that lists what goes and what is affected - stage points, stage-space Move FX, Follow, head trim and,
// named because it's a safety change, the room zones that stop protecting these heads - with "Also clear positions
// and mounts" for Clear all. Backed up: an Undo toast straight after (and Files > Backups).
import { api, holdToast, toast } from "./api.js";
import { $, el } from "./dom.js";
import { t } from "./i18n.js";

function lines(r) {
  const out = [];
  if (r.heads?.length) out.push(t("clear.heads", { heads: r.heads.join(", ") }));
  if (r.marks_and_aims) out.push(t("clear.marks"));
  if (r.points_unaimed?.length) out.push(t("clear.points", { points: r.points_unaimed.join(", ") }));
  if (r.stage_fx_off?.length) out.push(t("clear.stage_fx", { fx: r.stage_fx_off.join(", ") }));
  if (r.follow_stops) out.push(t("clear.follow"));
  if (r.head_trim_angle_mode) out.push(t("clear.trim"));
  if (r.room_zones_unprotected?.length) out.push(t("clear.zones", { zones: r.room_zones_unprotected.join(", "), heads: r.heads.join(", ") }));
  return out;
}

function confirmBox(r, all) {
  return new Promise((resolve) => {
    const keep = el("input", { type: "checkbox", id: "clear-positions" });
    const dlg = el("dialog", { class: "clear-dialog", id: "clear-dialog" },
      el("h3", { text: t(all ? "clear.title_all" : "clear.title") }),
      el("ul", {}, ...lines(r).map((x, i) => el("li", { class: r.room_zones_unprotected?.length && i === lines(r).length - 1 ? "warn" : "", text: x }))),
      el("p", { class: "muted", text: t("clear.kept") }),
      all ? el("label", { class: "check" }, keep, el("span", { text: t("clear.positions") })) : null,
      el("div", { class: "row" },
        el("button", { type: "button", id: "clear-cancel", onclick: () => { dlg.close(); resolve(null); } }, t("clear.cancel")),
        el("button", { type: "button", class: "danger", id: "clear-ok", onclick: () => { dlg.close(); resolve({ keep_position: !keep.checked }); } },
          t(all ? "clear.ok_all" : "clear.ok"))));
    dlg.addEventListener("close", () => { dlg.remove(); resolve(null); });
    document.body.append(dlg);
    dlg.showModal();
  });
}

function undoToast(msg, after) {
  const box = $("#toast");
  if (!box) return toast(msg);
  const undo = el("button", { type: "button", id: "clear-undo", onclick: async () => {
    if (undo.disabled) return;
    undo.disabled = true;  // one undo per clear
    try { await api("POST", "/api/undo", {}); toast(t("clear.undone")); after?.(); } catch (e) { toast(e.message, true); }
  } }, t("clear.undo"));
  box.replaceChildren(el("span", { text: msg + " " }), undo);
  box.className = "toast";
  holdToast(8000);
}

// heads: a list of head ids, or "all". after(): reload the caller's view.
export async function clearCalibration(heads, after) {
  const all = heads === "all";
  try {
    const dry = (await api("POST", "/api/calibration", { action: "clear_heads", heads, dry_run: true })).result;
    if (!dry.heads?.length && !(all && dry.marks_and_aims)) return toast(t("clear.nothing"));
    const ok = await confirmBox(dry, all);
    if (!ok) return;
    await api("POST", "/api/calibration", { action: "clear_heads", heads, keep_position: ok.keep_position });
    undoToast(t("clear.done", { heads: all ? t("clear.all_heads") : dry.heads.join(", ") }), after);
    after?.();
  } catch (e) {
    toast(e.message, true);
  }
}
