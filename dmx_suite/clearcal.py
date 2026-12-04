"""Clear calibration (v22 Part B item 4): drop one head's pose (any source: wizard, match, quick, Axis set, stand,
approx, edited) or all of them, so a head goes back to head angles - exactly as a head that never had a pose.

- One head: `calibration: heads: <head>` (and its stand link) goes; any beam match / Axis set touches for it too.
- All: every head plus the wizard's marks and aims; `keep_position: false` also clears each head's 3D place x / y / z
  and its mount.
- Never touched: stand presets, stage points, room zones, head limits, exclusion zones, fixture types.
- `dry_run` says what goes and what it affects: stage points these heads can't aim at any more, stage-space Move FX
  falling back to pan / tilt, Follow, head trim to angle mode, and the room zones that stop protecting these heads
  (head limits and exclusion zones still apply) - named because it's a safety change.
- Backed up first (one store change: Undo / Files > Backups). Refused under gig lock (the store refuses it too).
"""

from __future__ import annotations

from typing import Any

from .stagecal import room_zone_dict


def _targets(app: Any, heads: Any) -> tuple[list[str], bool]:
    rig = app.engine.rig
    posed = sorted(rig.calibration.heads) if rig.calibration is not None else []
    if heads in ("all", None, "") or heads == ["all"]:
        return posed, True
    if isinstance(heads, str):
        heads = [heads]
    if not isinstance(heads, list) or not heads:
        raise ValueError('heads: a list of moving heads, or "all"')
    out = []
    for h in heads:
        fid = app.calibration._head(h).id
        if fid not in out:
            out.append(fid)
    return out, False


def affected(app: Any, fids: list[str], everything: bool) -> dict[str, Any]:
    rig = app.engine.rig
    cal = rig.calibration
    posed = [f for f in fids if cal is not None and f in cal.heads]
    left = [f for f in (cal.heads if cal is not None else {}) if f not in posed]
    pts = [p.name for p in rig.points.values() if p.at is not None and any(f not in p.heads for f in posed)]
    ar = app.rig_auto()
    stage_fx = sorted(i.id for i in ar.all_items() if i.bank == "move" and i.needs.get("calibrated", 0) > len(left))
    geo = getattr(app.files.palettes, "stage", None)
    trim = (app.engine.rig.autopilot or {}).get("head_trim") or {}
    out: dict[str, Any] = {
        "heads": posed,
        "not_posed": [f for f in fids if f not in posed],
        "marks_and_aims": everything and cal is not None and bool(cal.marks or getattr(cal, "aims", None)),
        "points_unaimed": pts,
        "stage_fx_off": stage_fx if posed else [],
        "follow_stops": bool(posed) and not left and getattr(geo, "follow", None) is not None,
        "head_trim_angle_mode": bool(posed) and bool(trim.get("width") or trim.get("throw")),
        "room_zones_unprotected": [room_zone_dict(b).get("name") or f"zone {i + 1}" for i, b in enumerate(rig.room_zones)]
        if posed else [],
    }
    if out["room_zones_unprotected"]:
        out["safety"] = (f"Room zones stop protecting {', '.join(posed)} (they only work on calibrated heads). Head "
                         "limits and exclusion zones still apply.")
    return out


def clear_heads(app: Any, heads: Any = "all", *, keep_position: bool = True, dry_run: bool = False) -> dict[str, Any]:
    fids, everything = _targets(app, heads)
    info = affected(app, fids, everything)
    if dry_run:
        return {"dry_run": True, **info}
    if app.gig_lock:
        from .store import LockedError

        raise LockedError("calibration can't be cleared under gig lock")
    data = app.store.read("rig", app.names[0])
    cal = dict(data.get("calibration") or {})
    hs = {k: v for k, v in dict(cal.get("heads") or {}).items() if k not in fids}
    if hs:
        cal["heads"] = hs
    else:
        cal.pop("heads", None)
    if everything:
        cal.pop("marks", None)
        cal.pop("aims", None)
        if not keep_position:
            places = dict(data.get("place3d") or {})
            heads_all = [f.id for f in app.calibration.heads()]
            for f in heads_all:
                places.pop(f, None)  # back to the seeded place (not confirmed)
            if places:
                data["place3d"] = places
            else:
                data.pop("place3d", None)
            mounts = {k: v for k, v in dict(data.get("mount") or {}).items() if k not in heads_all}
            if mounts:
                data["mount"] = mounts
            else:
                data.pop("mount", None)
    if cal:
        data["calibration"] = cal
    else:
        data.pop("calibration", None)
    what = "all heads" if everything else ", ".join(fids)
    backup = app.store.put("rig", app.names[0], data, f"calibration cleared: {what}")
    for f in fids:
        app.calibration.axis.drop(f)
        if app.calibration.beam.head == f:
            app.calibration.beam.head, app.calibration.beam.marks, app.calibration.beam.result = None, {}, None
    if everything:
        app.calibration.solved, app.calibration.skipped = {}, {}
    app.reload()
    return {"ok": True, "backup": backup, "cleared": fids, **info}
