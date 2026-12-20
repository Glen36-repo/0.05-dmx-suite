"""v26 Part B3 (#88): show-wide stage points and one zone model, in `points.yaml` (optional; additive).

    points:                      # every rig uses them
      kit: {name: Kit (Callen), x: 0.0, y: 2.6, z: 0.8, tags: [band],
            fine: {mh_a: {pan: 0.004, tilt: -0.002}},     # per-head offset on the solved aim (0-1 of the range)
            fallback: {mh_a: {pan: 0.42, tilt: 0.30}}}    # per-head angles while a head has no pose
    zones:                       # metres; type keep_out | black | allowed (circle: shape, centre, radius)
      - {name: Audience, type: keep_out, x: [-5, 5], y: [-6, -0.5], z: [1.0, 2.0]}
    safe_park: true              # blackout points the calibrated heads at the floor near them
    migration: {date: 06/12/2026, report: [...]}          # written once by migrate.points_to_show

Loading lays the file over every rig (`rig.load_rig`): a point becomes the rig's `Point` (`at` = x, y, z; `heads` =
fallback; `fine`; `label` = name; shared), winning over a legacy rig `positions:` entry of the same id; zones join
`room_zones` (by name, the show's win); `safe_park` replaces the calibration's. Each head with a pose (calibrated /
matched / axis set, or approximate once its mount is set) solves its own aim to (x, y, z) and adds `fine`
(`stagepoints.stage_aims`); a head without one uses `fallback`. Rule 8 is unchanged: head limits and room zones are
enforced at output.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .fixtures import ConfigError

NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
POINT_KEYS = {"name", "x", "y", "z", "tags", "fine", "fallback", "note"}  # v26.1: note (a migrated description)
DOC_KEYS = {"points", "zones", "safe_park", "migration"}
MAX_M = 100.0
FINE_MAX = 0.25  # a fine offset is a nudge: at most a quarter of the range
EDGE_POINTS = ("pan_in_extent", "pan_out_extent", "front_edge", "straight_down")  # Daslight limits saved as points
TAG_COLOURS = {"band": "#f5a524", "stage": "#4c9aff", "room": "#b48cff"}
# v26.1: the old Daslight tags take the colour of the starter tag they mean, so a migrated show isn't all green
TAG_ALIASES = {"audience": "room", "ceiling": "room", "safe": "stage", "floor": "stage"}
NAME_MAX = 18  # v26.1: a longer migrated name (the old description) is shortened by the tidy


def tag_colour(tags: list[str]) -> str:
    """The dot colour: the first tag with a colour (band / stage / room, or an old tag that means one)."""
    for tag in tags or []:
        k = TAG_ALIASES.get(tag, tag)
        if k in TAG_COLOURS:
            return TAG_COLOURS[k]
    return "#33d17a"


def short_title(pid: str) -> str:
    """v26.1: a point's name from its id: drum_kit -> "Drum kit", audience_l -> "Audience L", stage_front -> "Stage
    front" (a one-letter word in capitals)."""
    words = [w for w in re.split(r"[_\-\s]+", str(pid)) if w]
    out = [w.upper() if len(w) == 1 else w.lower() for w in words]
    if out:
        out[0] = out[0][:1].upper() + out[0][1:]
    return " ".join(out) or str(pid)


@dataclass
class ShowPoint:
    id: str
    name: str
    at: tuple[float, float, float] | None  # None: not placed yet (angles only, from a head held on the Heads page)
    tags: list[str] = field(default_factory=list)
    fine: dict[str, tuple[float, float]] = field(default_factory=dict)
    fallback: dict[str, tuple[float, float]] = field(default_factory=dict)
    note: str = ""


@dataclass
class ShowPoints:
    points: dict[str, ShowPoint] = field(default_factory=dict)
    zones: list[Any] = field(default_factory=list)  # stagegeo.Box
    safe_park: bool | None = None
    migration: dict[str, Any] | None = None


def _num(v: Any, what: str, lo: float = -MAX_M, hi: float = MAX_M) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
        raise ConfigError(f"{what}: a number {lo:g} to {hi:g}")
    return float(v)


def _pan_tilt(d: Any, what: str, lo: float, hi: float, patch: Any) -> dict[str, tuple[float, float]]:
    if d is None:
        return {}
    if not isinstance(d, dict):
        raise ConfigError(f"{what}: {{head: {{pan, tilt}}}}")
    out = {}
    for fid, v in d.items():
        fid = str(fid)
        if fid != "*":
            f = patch.fixtures.get(fid) if patch is not None else None
            if patch is not None and f is None:
                raise ConfigError(f"{what}: unknown fixture {fid!r}")
            if f is not None and (f.type.colour_only or not f.type.has("pan")):
                raise ConfigError(f"{what}: {fid} doesn't move (rule 7)")
        if not isinstance(v, dict) or set(v) != {"pan", "tilt"}:
            raise ConfigError(f"{what} {fid}: needs pan and tilt")
        out[fid] = (_num(v["pan"], f"{what} {fid} pan", lo, hi), _num(v["tilt"], f"{what} {fid} tilt", lo, hi))
    return out


def parse_point(pid: str, v: Any, patch: Any = None) -> ShowPoint:
    what = f"points.yaml point {pid}"
    if not NAME.match(str(pid)):
        raise ConfigError(f"{what}: ids use lower case letters, digits, _ or - (up to 40)")
    if not isinstance(v, dict) or set(v) - POINT_KEYS or ("x" in v) != ("y" in v):
        raise ConfigError(f"{what}: name, x, y, z (metres), tags, note, fine and fallback {{head: {{pan, tilt}}}}")
    if v.get("note") is not None and not isinstance(v.get("note"), str):
        raise ConfigError(f"{what}: note is text")
    tags = v.get("tags") or []
    if isinstance(tags, str):
        tags = [tags]
    if not isinstance(tags, list) or not all(isinstance(x, str) and x.strip() for x in tags):
        raise ConfigError(f"{what}: tags is a list of words, e.g. [band]")
    at = ((_num(v["x"], f"{what} x"), _num(v["y"], f"{what} y"), _num(v.get("z", 0.0), f"{what} z", -10, MAX_M))
          if "x" in v else None)
    return ShowPoint(str(pid), str(v.get("name") or pid).strip() or str(pid), at, [t.strip() for t in tags],
                     _pan_tilt(v.get("fine"), f"{what} fine", -FINE_MAX, FINE_MAX, patch),
                     _pan_tilt(v.get("fallback"), f"{what} fallback", 0.0, 1.0, patch), str(v.get("note") or "").strip())


def parse_doc(d: Any, patch: Any = None) -> ShowPoints:
    from .stagecal import parse_room_zones

    if d is None:
        return ShowPoints()
    if not isinstance(d, dict) or set(d) - DOC_KEYS:
        raise ConfigError("points.yaml: points, zones, safe_park (and migration)")
    pts = d.get("points") or {}
    if not isinstance(pts, dict):
        raise ConfigError("points.yaml points: {id: {name, x, y, z, tags, fine, fallback}}")
    sp = d.get("safe_park")
    if sp is not None and not isinstance(sp, bool):
        raise ConfigError("points.yaml safe_park: true or false")
    mig = d.get("migration")
    if mig is not None and not isinstance(mig, dict):
        raise ConfigError("points.yaml migration: the migration's record (written by the app)")
    try:
        zones = parse_room_zones(d.get("zones"))
    except ConfigError as e:
        raise ConfigError(f"points.yaml {str(e).replace('room_zones', 'zones')}") from None
    return ShowPoints({str(k): parse_point(str(k), v, patch) for k, v in pts.items()}, zones, sp, mig)


def load_points_file(path: Path, patch: Any = None) -> ShowPoints | None:
    """points.yaml beside rigs/ (None when the show has none)."""
    from .versions import read_doc

    path = Path(path)
    if not path.exists():
        return None
    return parse_doc(read_doc(path, "points"), patch)


def apply_to_rig(rig: Any, sp: ShowPoints) -> None:
    """Lay the show's points, zones and safe park over a rig (in place)."""
    from .rig import Point

    for pid, p in sp.points.items():
        heads = {f: v for f, v in p.fallback.items() if f == "*" or f in rig.patch.fixtures}
        rig.points[pid] = Point(pid, heads, p.name, list(p.tags), {}, p.at, p.name, dict(p.fine), True)
    names = {z.name for z in sp.zones}
    rig.room_zones = [z for z in rig.room_zones if z.name not in names] + list(sp.zones)
    if sp.safe_park is not None:
        rig.safe_park_show = sp.safe_park
    rig.show_points = sp


# ---------------------------------------------------------------- the file's data (what the store writes)


def r3(v: float) -> float:
    return round(float(v), 3)


def point_doc(name: str, at: Any, tags: Any = None, fine: Any = None, fallback: Any = None, note: str = "") -> dict[str, Any]:
    d: dict[str, Any] = {"name": name}
    if note:
        d["note"] = note
    if at is not None:
        d.update(x=r3(at[0]), y=r3(at[1]), z=r3(at[2] if len(at) > 2 else 0.0))
    if tags:
        d["tags"] = list(tags)
    for k, v in (("fine", fine), ("fallback", fallback)):
        if v:
            d[k] = {f: {"pan": round(float(p[0] if isinstance(p, (list, tuple)) else p["pan"]), 5),
                        "tilt": round(float(p[1] if isinstance(p, (list, tuple)) else p["tilt"]), 5)} for f, p in v.items()}
    return d


def stage_dims(rig: Any) -> tuple[float, float, float]:
    """(width, depth, ceiling) for starter points and the Audience zone."""
    from .place3d import stage_size

    s = stage_size(rig)
    return s["width"], s["depth"], float((getattr(rig, "room", None) or {}).get("ceiling") or 3.0)


def starter_points(width: float, depth: float, ceiling: float = 3.0) -> dict[str, dict[str, Any]]:
    """The starter set from the stage size (the mockup's 8 x 3 m spots, scaled)."""
    w, d = float(width), float(depth)
    spots = [("front_l", "Front L", -w / 3, 0.25, 0.0, "stage"), ("front_c", "Front C", 0.0, 0.25, 0.0, "stage"),
             ("front_r", "Front R", w / 3, 0.25, 0.0, "stage"), ("kit", "Kit (Callen)", 0.0, 0.87 * d, 0.8, "band"),
             ("jamie", "Jamie", -0.31 * w, 0.4 * d, 1.6, "band"), ("chris", "Chris", 0.31 * w, 0.4 * d, 1.6, "band"),
             ("stew", "Stew", 0.0, 0.33 * d, 1.6, "band"), ("glen", "Glen", -0.15 * w, 0.53 * d, 1.6, "band"),
             ("audience_l", "Audience L", -w / 4, -3.0, 2.6, "room"), ("audience_r", "Audience R", w / 4, -3.0, 2.6, "room"),
             ("ceiling", "Ceiling", 0.0, d / 2, float(ceiling), "room")]
    return {pid: point_doc(name, (x, y, z), [tag]) for pid, name, x, y, z, tag in spots}


def audience_zone(width: float, depth: float) -> dict[str, Any]:
    """The Audience keep-out zone: in front of the stage at eye height (1.0-2.0 m), from the stage size."""
    half = r3(float(width) / 2 + 1.0)
    return {"name": "Audience", "type": "keep_out", "x": [-half, half], "y": [r3(-max(3.0, 2 * float(depth))), -0.5],
            "z": [1.0, 2.0]}


def zone_doc(b: Any) -> dict[str, Any]:
    """A zone as the file holds it (type always written)."""
    from .stagecal import room_zone_dict

    d = room_zone_dict(b)
    d.pop("black", None)
    d.pop("type", None)
    return {"name": d.pop("name"), "type": b.type, **d}


# ---------------------------------------------------------------- views, aims, warnings


def zone_warnings(rig: Any) -> list[str]:
    """A point inside a keep-out / black zone (or outside every allowed zone)."""
    out = []
    zones = list(getattr(rig, "room_zones", []) or [])
    allowed = [z for z in zones if getattr(z, "allowed", False)]
    for pid, pt in rig.points.items():
        if pt.at is None:
            continue
        for z in zones:
            if not getattr(z, "allowed", False) and z.contains(pt.at):
                out.append(f"point {pid} is inside zone {z.name}")
        if allowed and not any(z.footprint(pt.at) for z in allowed):
            out.append(f"point {pid} is outside every allowed zone")
    return out


SAME_PLACE_M = 0.01  # #100: points closer than this are "at the same place"


def place_warnings(rig: Any) -> list[str]:
    """#100: points sharing one place (within 1 cm), and points the v26 move placed by default (no place in the rig:
    it made up centre stage, floor) that are still there. One line per point, so each card shows its own."""
    import re as _re

    from .migrate import DEFAULT_PLACED

    out: list[str] = []
    placed = [(pid, pt.at) for pid, pt in rig.points.items() if pt.at is not None]
    for pid, at in placed:
        same = [o for o, b in placed if o != pid and max(abs(a - c) for a, c in zip(at, b)) < SAME_PLACE_M]
        if same:
            out.append(f"point {pid} is at the same place as {', '.join(sorted(same))} "
                       f"({', '.join(f'{c:.2f}' for c in at)} m): set each one's real place")
    sp = getattr(rig, "show_points", None)
    for line in ((sp.migration or {}).get("report") or []) if sp is not None else []:
        m = _re.match(r"point ([a-z0-9_-]+): from rig .*" + _re.escape(DEFAULT_PLACED) + r" on a [\d.]+ x ([\d.]+) m stage",
                      str(line))
        if not m:
            continue
        pt = rig.points.get(m.group(1))
        spot = (0.0, float(m.group(2)) / 2, 0.0)
        if pt is not None and pt.at is not None and max(abs(a - c) for a, c in zip(pt.at, spot)) < SAME_PLACE_M:
            out.append(f"point {m.group(1)} was given a made-up place by the v26 move (centre stage, floor: its rig "
                       "point had no place): set its real place")
    return out


def _pose_aim(rig: Any, fid: str, pose: Any, at: Any, fine: tuple[float, float] = (0.0, 0.0)) -> dict[str, Any]:
    """One head with a pose aimed at `at`: pan / tilt (inside its limits, + fine), reachable, and the preview beam
    (v26.1): `from` the head, `end` where that pan / tilt reaches at the point's distance (the point itself when
    reachable; else the nearest the head can reach)."""
    from . import stagegeo as g

    lim = rig.limit(fid)
    a = g.aim_point(pose, at, (lim.pan, lim.tilt))
    pan, tilt = lim.clamp("pan", a.pan + fine[0]), lim.clamp("tilt", a.tilt + fine[1])
    dist = g.norm(g.sub(tuple(at), pose.pos))
    end = g.add(pose.pos, g.scale(g.beam(pose, pan, tilt), dist))
    return {"pan": round(pan, 5), "tilt": round(tilt, 5), "reachable": a.reachable,
            "by": "pose" if rig.pose(fid) is not None else "approximate",
            "from": [round(v, 3) for v in pose.pos], "end": [round(v, 3) for v in end]}


def preview_aims(rig: Any, at: Any) -> dict[str, dict[str, Any]]:
    """v26.1: the preview beams for a spot (a point marker being dragged): every head with a pose, nothing moves."""
    at = tuple(float(v) for v in at)
    if len(at) != 3:
        raise ValueError("at: [x, y, z] in metres")
    out: dict[str, dict[str, Any]] = {}
    for f in rig.fixtures:
        if f.type.has("pan") and not f.type.colour_only:
            pose = rig.aim_pose(f.id)
            if pose is not None:
                out[f.id] = _pose_aim(rig, f.id, pose, at)
    return out


def head_aims(rig: Any, pid: str, solved: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """Where each moving head goes for point `pid`: {head: {pan, tilt, by: pose | approximate | fallback | solved,
    reachable}}. Heads with neither a pose nor a fallback are left out. #107: `solved` {head: pose} (an Axis set's
    unsaved solve) is used in place of the saved pose."""
    pt = rig.points.get(pid)
    if pt is None:
        raise ConfigError(f"no point {pid!r}")
    out: dict[str, dict[str, Any]] = {}
    for f in rig.fixtures:
        if not f.type.has("pan") or f.type.colour_only:
            continue
        pose = (solved or {}).get(f.id) or rig.aim_pose(f.id)
        lim = rig.limit(f.id)
        if pose is not None and pt.at is not None:
            out[f.id] = _pose_aim(rig, f.id, pose, pt.at, pt.fine.get(f.id, (0.0, 0.0)))
            if f.id in (solved or {}):
                out[f.id]["by"] = "solved"
        elif f.id in pt.heads or "*" in pt.heads:
            pan, tilt = pt.heads.get(f.id) or pt.heads["*"]
            out[f.id] = {"pan": round(lim.clamp("pan", pan), 5), "tilt": round(lim.clamp("tilt", tilt), 5),
                         "reachable": True, "by": "fallback"}
    return out


def view(rig: Any) -> dict[str, Any]:
    """For the Points & zones tab, /api/points/show and MCP list_points: every point (show-wide first), the zones with
    their type, safe park, the migration report, warnings, and which heads have a pose."""
    from .stagecal import room_zone_dict

    sp = getattr(rig, "show_points", None)
    notes = {k: v.note for k, v in sp.points.items()} if sp is not None else {}
    pts = []
    for pid, p in rig.points.items():
        pts.append({"id": pid, "name": p.label or p.description or pid, "at": list(p.at) if p.at is not None else None,
                    "note": notes.get(pid, "") if p.shared else (p.description if p.description != (p.label or pid) else ""),
                    "tags": list(p.tags), "colour": tag_colour(p.tags), "shared": p.shared,
                    "fine": {f: list(v) for f, v in p.fine.items()}, "fallback": {f: list(v) for f, v in p.heads.items()},
                    "aims": head_aims(rig, pid) if p.at is not None or p.heads else {}})
    heads = {}
    for f in rig.fixtures:
        if f.type.has("pan") and not f.type.colour_only:
            heads[f.id] = "pose" if rig.pose(f.id) is not None else "approximate" if rig.aim_pose(f.id) is not None else "none"
    return {"points": sorted(pts, key=lambda p: (not p["shared"], p["id"])),
            "zones": [{**room_zone_dict(z), "type": z.type} for z in rig.room_zones],
            "safe_park": rig.safe_park, "migration": (sp.migration if sp is not None else None),
            "warnings": zone_warnings(rig) + place_warnings(rig), "heads": heads, "file": sp is not None,
            "legacy": sorted(pid for pid, p in rig.points.items() if not p.shared)}


# ---------------------------------------------------------------- live actions (the Points & zones tab, MCP)


def test_point(app: Any, pid: str) -> dict[str, Any]:
    """Test: all heads here - each moving head to its own aim (pose / approximate + fine) or the fallback, held like
    the Heads page (Release there). Refused under gig lock or while a show runs; with the Autopilot on, only these
    heads are held (H) and they let go on Next look, Autopilot start or after hold_release_s."""
    from .stagepoints import _guard

    _guard(app, "testing a point", autopilot_ok=True)  # H: with the Autopilot on only these heads are held
    ax = getattr(getattr(app, "calibration", None), "axis", None)  # #107: an Axis set's solve, checked before saving
    solved = {ax.head: ax.result[ax.head].pose} if ax is not None and ax.head in ax.result else {}
    aims = head_aims(app.engine.rig, pid, solved)
    if not aims:
        raise ValueError(f"point {pid}: no head can go there yet (no pose and no fallback angles)")
    for fid, a in aims.items():
        app.engine.override_position(fid, a["pan"], a["tilt"])
    return {"moved": sorted(aims), "aims": aims}


def nudge_fine(app: Any, pid: str, head: str, dpan: float, dtilt: float) -> dict[str, Any]:
    """Fine-tune: add (dpan, dtilt) (0-1 of the range) to `head`'s offset on point `pid` (show-wide), saved, then the
    head goes there (held) when it may move."""
    rig = app.engine.rig
    pt = rig.points.get(pid)
    if pt is None or not pt.shared:
        raise ValueError(f"no show-wide point {pid!r}")
    if rig.aim_pose(head) is None:
        raise ValueError(f"{head} has no pose yet: set its mount on the Moving heads tab (or match it) to fine-tune")
    cur = pt.fine.get(head, (0.0, 0.0))
    new = (max(-FINE_MAX, min(FINE_MAX, cur[0] + float(dpan))), max(-FINE_MAX, min(FINE_MAX, cur[1] + float(dtilt))))
    bid = app.store.put_point(app.names[0], pid, {"fine": {head: {"pan": new[0], "tilt": new[1]}}}, merge=True)
    app.reload()
    out: dict[str, Any] = {"fine": list(new), "backup": bid}
    try:
        a = head_aims(app.engine.rig, pid).get(head)
        from .stagepoints import _guard

        _guard(app, "fine-tuning")
        if a is not None:
            app.engine.override_position(head, a["pan"], a["tilt"])
            out["moved"] = True
    except ValueError:
        out["moved"] = False
    return out


def add_starter(app: Any) -> dict[str, Any]:
    """Starter set: the missing starter points (from the running rig's stage size); existing ids are left alone."""
    w, d, ceil = stage_dims(app.engine.rig)
    bid, added = app.store.add_points(starter_points(w, d, ceil))
    if added:
        app.reload()
    return {"added": added, "backup": bid}
