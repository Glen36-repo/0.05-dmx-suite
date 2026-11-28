"""v9 Part C: stage points (a point's `at: [x, y, z]` in metres) on calibrated heads, `aim`, convert, from beam.

A stage point is worked out once per load: every calibrated head gets the pan / tilt that lands its beam on
`at` (inside its head limits), laid into the palettes' point table, so every effect that uses points (scenes,
Move `point`, v8 Position / Point tour, role points) finds it through `Palettes.position` with no change. Heads
that aren't calibrated keep their own pan / tilt (or the point's `*`). A store write (saving a calibration
too) reloads, so the values follow the calibration.
"""

from __future__ import annotations

from typing import Any

from . import stagegeo as g


def _limits(rig: Any, fid: str) -> g.Limits:
    lim = rig.limit(fid)
    return (lim.pan, lim.tilt)


def stage_aims(rig: Any) -> tuple[dict[str, dict[str, tuple[float, float]]], list[str]]:
    """{point: {head: (pan, tilt)}} for every stage point and calibrated head in the rig, and warnings."""
    out: dict[str, dict[str, tuple[float, float]]] = {}
    warn: list[str] = []
    if rig.calibration is None or not rig.calibration.heads:
        return out, warn
    heads = [f.id for f in rig.fixtures if rig.pose(f.id) is not None]
    for name, pt in rig.points.items():
        if pt.at is None:
            continue
        per = {}
        for fid in heads:
            a = g.aim(rig.pose(fid), pt.at, None, _limits(rig, fid))
            per[fid] = (a.pan, a.tilt)
            if not a.reachable:
                warn.append(f"point {name}: {fid} can't reach it inside its limits; it's held at the nearest it can")
        out[name] = per
    return out, warn


def with_stage_points(pal: Any, rig: Any) -> Any:
    """The palettes with the rig's stage points laid over the calibrated heads' entries (in place; returned)."""
    aims, warn = stage_aims(rig)
    for name, per in aims.items():
        pal.positions.setdefault(name, {}).update(per)
    pal.warnings.update(warn)
    return pal


# --------------------------------------------------------------------------------- live actions on the app


def _guard(app: Any, what: str) -> None:
    if app.gig_lock:
        raise ValueError(f"{what} is off under gig lock")
    if getattr(app.autopilot.st, "on", False) or app.ctl.now().mode == "show":
        raise ValueError(f"stop the show and the Autopilot first: {what} moves the heads")


def aim_at(app: Any, targets: list[str], x: float, y: float, z: float) -> dict[str, Any]:
    """Point the calibrated heads among `targets` (fixtures or groups) at (x, y, z) metres now. Held like the
    Heads page (release there, or `release_positions`). Returns which heads moved and which can't."""
    _guard(app, "aiming")
    rig = app.engine.rig
    fids = app.files.patch.resolve(targets or ["all"])
    heads = [f for f in fids if f in rig.present and rig.patch.fixtures[f].type.has("pan")
             and not rig.patch.fixtures[f].type.colour_only]
    if not heads:
        raise ValueError("no moving heads in that")
    target = (float(x), float(y), float(z))
    moved, out_of_reach = [], []
    for fid in heads:
        pose = rig.pose(fid)
        if pose is None:
            continue
        a = g.aim(pose, target, app.engine.position_override.get(fid), _limits(rig, fid))
        app.engine.override_position(fid, a.pan, a.tilt)
        moved.append(fid)
        if not a.reachable:
            out_of_reach.append(fid)
    return {"moved": moved, "not_calibrated": [f for f in heads if f not in moved], "out_of_reach": out_of_reach}


def convert_point(app: Any, name: str) -> dict[str, Any]:
    """Turn a per-head point into a stage point: where the calibrated heads' beams meet (one head: where its beam
    meets the floor). The per-head values stay as the fallback for heads that aren't calibrated."""
    rig = app.engine.rig
    pt = rig.points.get(name)
    if pt is None:
        raise ValueError(f"no point {name!r} on this rig")
    rays = []
    for fid in [f.id for f in rig.fixtures]:
        pose = rig.pose(fid)
        v = pt.heads.get(fid) or pt.heads.get("*")
        if pose is None or v is None:
            continue
        rays.append((fid, pose, v))
    if not rays:
        raise ValueError(f"point {name}: no calibrated head has a pan / tilt for it to convert")
    if len(rays) == 1:
        fid, pose, v = rays[0]
        hit = g.beam_hit(pose, v[0], v[1])
        if hit is None:
            raise ValueError(f"point {name}: {fid}'s beam doesn't reach the floor; use more heads or From beam at a height")
        at, spread = hit, 0.0
    else:
        try:
            at, spread = g.nearest_point([(pose.pos, g.beam(pose, v[0], v[1])) for _, pose, v in rays])
        except g.CalibrationError as e:
            raise ValueError(f"point {name}: {e}") from e
    bid = app.store.put_point(app.names[0], name, {"at": [round(c, 3) for c in at]}, merge=True)
    app.reload()
    return {"at": [round(c, 3) for c in at], "spread_cm": round(spread * 100, 1), "heads": [r[0] for r in rays],
            "backup": bid}


def point_from_beam(app: Any, name: str, fixture: str, height: float = 0.0) -> dict[str, Any]:
    """Save a stage point where a calibrated head's beam (held where it is now) meets the floor, or a level
    `height` metres up."""
    rig = app.engine.rig
    pose = rig.pose(fixture)
    if pose is None:
        raise ValueError(f"{fixture} isn't calibrated: calibrate it first (Heads > Calibrate heads)")
    held = app.engine.position_override.get(fixture)
    if held is None:
        raise ValueError(f"aim {fixture} at the spot first (its pad), then save")
    hit = g.beam_hit(pose, held[0], held[1], g.height_plane(float(height)))
    if hit is None:
        raise ValueError(f"{fixture}'s beam doesn't come down to {height:g} m there")
    bid = app.store.put_point(app.names[0], name, {"at": [round(c, 3) for c in hit]}, merge=True)
    app.reload()
    return {"at": [round(c, 3) for c in hit], "backup": bid}


def points_view(rig: Any) -> dict[str, Any]:
    """For /api/points: each point's `at`, and the heads that aim from it (with their worked-out pan / tilt)."""
    aims, _ = stage_aims(rig)
    return {name: {"at": list(pt.at) if pt.at is not None else None, "stage_heads": aims.get(name, {})}
            for name, pt in rig.points.items()}
