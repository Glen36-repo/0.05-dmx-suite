"""v9 calibration data in the rig file: where each moving head is in the room, room zones, manual mounts.

Read and checked here; the geometry is in `stagegeo.py`. All of it is optional: a rig without these keys works
exactly as before (head angles only).

    calibration:
      stage: {width: 6.0, depth: 4.0}          # metres
      marks:                                   # tape marks, x / y / z in metres (stage frame, see stagegeo)
        M1: [-1.0, 1.0, 0]
        M2: [1.0, 1.0, 0]
      aims:                                    # raw wizard data (pan, tilt 0-1), kept so a solve can be redone
        mh_a: {M1: [0.412, 0.633], M2: [0.47, 0.61]}
      heads:                                   # the solved pose per head
        mh_a: {pos: [-2.1, 0.4, 1.8], rot: [0.02, -3.11, 0.05], tilt_zero: 0.5, pan_range: 540,
               tilt_range: 270, mount: hung, error_cm: 4.2, marks_used: 4, date: 05/12/2026}
      safe_park: false                         # blackout / park points heads at the floor near them
    room_zones:                                # boxes no beam may pass through (rule 8)
      - {name: Audience eyes, x: [-4, 4], y: [-6, 0], z: [1.0, 2.0], black: false}
      - {name: Pillar, shape: circle, centre: [2.5, 1.0], radius: 0.4, z: [0, 3]}   # v10: an upright cylinder
    mount: {mh_b: hung}                        # manual fallback for heads that aren't calibrated

A head's `mount` in `calibration: heads` is written for people reading the file; it's worked out from `rot`.
v14: `source: match | quick | edited` (no key = the wizard): a two-mark beam match, a quick re-cal, or a position
edited by hand since (badged approximate until re-matched). `pan_range` may be negative: pan runs the other way.
"""

from __future__ import annotations

import datetime
import math
import re
from dataclasses import dataclass, field
from typing import Any

from .fixtures import ConfigError
from .stagegeo import MOUNTS, Box, CalibrationError, HeadPose, Vec3, check_marks

MOUNT_ALIASES = {"floor": "upright"}  # the Mount dropdown says Floor
MAX_M = 100.0  # no stage coordinate is further than this from the origin
MARK_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,15}$")


@dataclass
class HeadCal:
    pose: HeadPose
    error_cm: float | None = None
    marks_used: int | None = None
    date: str = ""  # DD/MM/YYYY
    source: str = "wizard"  # v14: wizard | match | quick | edited (position changed by hand since); v22 axis | stand | approx
    stand: str | None = None  # v22: the stand preset it was set from
    touches: dict[str, str] | None = None  # v22 Axis set: {axis: line | floor | wall | z | down}
    error_deg: list[float] | None = None  # v22 Axis set: per touch, after the fit

    @property
    def mount(self) -> str:
        return self.pose.mount

    @property
    def approximate(self) -> bool:
        """#101: Calibrated only with a measured error (error_cm from the wizard / beam match / quick, error_deg from an
        Axis set) and a source that was measured; copied (approx), stand and hand-edited poses are Approximate."""
        return self.source in APPROXIMATE or (self.error_cm is None and not self.error_deg)

    def to_dict(self) -> dict[str, Any]:
        d = self.pose.to_dict()
        if self.error_cm is not None:
            d["error_cm"] = round(self.error_cm, 1)
        if self.marks_used is not None:
            d["marks_used"] = self.marks_used
        if self.date:
            d["date"] = self.date
        if self.source != "wizard":
            d["source"] = self.source
        if self.stand:
            d["stand"] = self.stand
        if self.touches:
            d["touches"] = dict(self.touches)
        if self.error_deg is not None:
            d["error_deg"] = [round(x, 2) for x in self.error_deg]
        return d


@dataclass
class Calibration:
    marks: dict[str, Vec3] = field(default_factory=dict)
    aims: dict[str, dict[str, tuple[float, float]]] = field(default_factory=dict)
    heads: dict[str, HeadCal] = field(default_factory=dict)
    stage: tuple[float, float] | None = None  # width, depth (m)
    safe_park: bool = False

    def pose(self, fid: str) -> HeadPose | None:
        h = self.heads.get(fid)
        return h.pose if h else None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {}
        if self.stage is not None:
            d["stage"] = {"width": self.stage[0], "depth": self.stage[1]}
        if self.marks:
            d["marks"] = {k: [round(v, 4) for v in m] for k, m in self.marks.items()}
        if self.aims:
            d["aims"] = {f: {k: [round(p, 5), round(t, 5)] for k, (p, t) in a.items()} for f, a in self.aims.items() if a}
        if self.heads:
            d["heads"] = {f: h.to_dict() for f, h in self.heads.items()}
        if self.safe_park:
            d["safe_park"] = True
        return d


# --- checks ---------------------------------------------------------------------------------------------------

def _num(v: Any, what: str, lo: float | None = None, hi: float | None = None) -> float:
    if isinstance(v, bool) or not isinstance(v, int | float):
        raise ConfigError(f"{what}: a number, not {v!r}")
    x = float(v)
    if not math.isfinite(x):
        raise ConfigError(f"{what}: a number, not {v!r}")
    if (lo is not None and x < lo) or (hi is not None and x > hi):
        raise ConfigError(f"{what}: {x:g} is out of range ({lo:g} to {hi:g})" if lo is not None and hi is not None
                          else f"{what}: {x:g} is out of range")
    return x


def vec3(v: Any, what: str) -> Vec3:
    """[x, y, z] in metres within MAX_M of the stage origin."""
    if not isinstance(v, list | tuple) or len(v) != 3:
        raise ConfigError(f"{what}: [x, y, z] in metres")
    x, y, z = (_num(c, what, -MAX_M, MAX_M) for c in v)
    return (x, y, z)


def _span(v: Any, what: str) -> tuple[float, float]:
    if not isinstance(v, list | tuple) or len(v) != 2:
        raise ConfigError(f"{what}: [from, to] in metres")
    lo, hi = (_num(c, what, -MAX_M, MAX_M) for c in v)
    if lo >= hi:
        raise ConfigError(f"{what}: from ({lo:g}) must be less than to ({hi:g})")
    return (lo, hi)


def _head(fid: Any, heads: dict[str, Any], what: str) -> str:
    if fid not in heads:
        raise ConfigError(f"{what}: {fid!r} isn't a moving head in this rig")
    return str(fid)


def _date(v: Any, what: str) -> str:
    if v is None or v == "":
        return ""
    if isinstance(v, datetime.date):
        return v.strftime("%d/%m/%Y")
    s = str(v)
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(s, fmt).strftime("%d/%m/%Y")
        except ValueError:
            pass
    raise ConfigError(f"{what}: a date as DD/MM/YYYY, not {v!r}")


# --- parsing --------------------------------------------------------------------------------------------------

CAL_KEYS = {"stage", "marks", "aims", "heads", "safe_park"}
HEAD_KEYS = {"pos", "rot", "tilt_zero", "pan_range", "tilt_range", "mount", "error_cm", "marks_used", "date", "source",
             "stand", "touches", "error_deg"}  # v22: stand it came from, Axis set touches {axis: line (v22.2) | floor | wall}
SOURCES = ("wizard", "match", "quick", "edited", "axis", "stand", "approx")  # v14: how the pose was made (no key = the
# wizard); v22: axis = Axis set, stand = from a stand preset, approx = Copy to pair (both badged Approximate)
APPROXIMATE = ("edited", "stand", "approx")


def parse_calibration(data: Any, heads: dict[str, Any]) -> Calibration | None:
    """Rig `calibration:`; heads = fixture id -> Fixture of the rig's moving heads."""
    if data is None:
        return None
    if not isinstance(data, dict) or set(data) - CAL_KEYS:
        raise ConfigError(f"calibration: {', '.join(sorted(CAL_KEYS))}")
    cal = Calibration(safe_park=bool(data.get("safe_park", False)))
    st = data.get("stage")
    if st is not None:
        if not isinstance(st, dict) or set(st) != {"width", "depth"}:
            raise ConfigError("calibration stage: {width, depth} in metres")
        cal.stage = (_num(st["width"], "calibration stage width", 0.5, MAX_M),
                     _num(st["depth"], "calibration stage depth", 0.5, MAX_M))
    marks = data.get("marks") or {}
    if not isinstance(marks, dict):
        raise ConfigError("calibration marks: {name: [x, y, z]} in metres")
    for k, m in marks.items():
        if not MARK_NAME.match(str(k)):
            raise ConfigError(f"calibration marks: {k!r}: names are letters, digits, _ or - (e.g. M1)")
        cal.marks[str(k)] = vec3(m, f"calibration mark {k}")
    aims = data.get("aims") or {}
    if not isinstance(aims, dict):
        raise ConfigError("calibration aims: {head: {mark: [pan, tilt]}}")
    for fid, per in aims.items():
        f = _head(fid, heads, "calibration aims")
        if not isinstance(per, dict):
            raise ConfigError(f"calibration aims {f}: {{mark: [pan, tilt]}} (0-1)")
        got: dict[str, tuple[float, float]] = {}
        for k, a in per.items():
            if str(k) not in cal.marks:
                raise ConfigError(f"calibration aims {f}: no mark {k!r}")
            if not isinstance(a, list | tuple) or len(a) != 2:
                raise ConfigError(f"calibration aims {f} {k}: [pan, tilt] (0-1)")
            got[str(k)] = (_num(a[0], f"calibration aims {f} {k} pan", 0, 1), _num(a[1], f"calibration aims {f} {k} tilt", 0, 1))
        if len(got) >= 3:
            try:
                check_marks({k: cal.marks[k] for k in got})
            except CalibrationError as e:
                raise ConfigError(f"calibration aims {f}: {e}") from e
        cal.aims[f] = got
    hs = data.get("heads") or {}
    if not isinstance(hs, dict):
        raise ConfigError("calibration heads: {head: {pos, rot, ...}}")
    for fid, h in hs.items():
        f = _head(fid, heads, "calibration heads")
        cal.heads[f] = parse_head_cal(h, f"calibration heads {f}")
    return cal


def parse_head_cal(h: Any, what: str) -> HeadCal:
    if not isinstance(h, dict) or set(h) - HEAD_KEYS or not {"pos", "rot"} <= set(h):
        raise ConfigError(f"{what}: pos and rot, and optionally {', '.join(sorted(HEAD_KEYS - {'pos', 'rot'}))}")
    rot = h["rot"]
    if not isinstance(rot, list | tuple) or len(rot) != 3:
        raise ConfigError(f"{what} rot: [x, y, z] rotation vector (radians)")
    rv = tuple(_num(c, f"{what} rot", -2 * math.pi, 2 * math.pi) for c in rot)
    pose = HeadPose(pos=vec3(h["pos"], f"{what} pos"), rot=(rv[0], rv[1], rv[2]),
                    tilt_zero=_num(h.get("tilt_zero", 0.5), f"{what} tilt_zero", -1, 2),
                    pan_range=_pan_range(h.get("pan_range", 540), f"{what} pan_range"),
                    tilt_range=_num(h.get("tilt_range", 270), f"{what} tilt_range", 10, 720))
    err = h.get("error_cm")
    used = h.get("marks_used")
    if used is not None and (isinstance(used, bool) or not isinstance(used, int) or used < 0):
        raise ConfigError(f"{what} marks_used: a whole number")
    src = str(h.get("source") or "wizard")
    if src not in SOURCES:
        raise ConfigError(f"{what} source: {', '.join(SOURCES)}")
    stand = h.get("stand")
    if stand is not None and (not isinstance(stand, str) or not stand.strip()):
        raise ConfigError(f"{what} stand: the stand's name")
    touches = h.get("touches")
    if touches is not None and (not isinstance(touches, dict) or any(
            k not in ("z", "x", "y", "down") or v not in ("line", "floor", "wall", "z", "down") for k, v in touches.items())):
        raise ConfigError(f"{what} touches: {{axis: line | floor | wall}} for z, x, y, down")
    ed = h.get("error_deg")
    if ed is not None and (not isinstance(ed, list) or not all(isinstance(x, int | float) for x in ed)):
        raise ConfigError(f"{what} error_deg: a list of degrees")
    return HeadCal(pose, None if err is None else _num(err, f"{what} error_cm", 0), used, _date(h.get("date"), f"{what} date"),
                   src, stand, {str(k): str(v) for k, v in touches.items()} if touches else None,
                   [float(x) for x in ed] if ed is not None else None)


def _pan_range(v: Any, what: str) -> float:
    """Degrees of pan travel; v14: negative = pan runs the other way (a beam match found the head pan-inverted)."""
    n = _num(v, what, -1080, 1080)
    if abs(n) < 10:
        raise ConfigError(f"{what}: 10 to 1080 degrees (negative when pan runs the other way)")
    return n


ZONE_KEYS = {"name", "x", "y", "z", "black", "type"}
CIRCLE_KEYS = {"name", "shape", "centre", "radius", "z", "black", "type"}  # v10 (additive: no shape = a box)
ZONE_TYPES = ("keep_out", "black", "allowed")  # v26 B3: one zone model (black: true = type black)


def _zone_type(z: dict[str, Any], what: str) -> tuple[bool, bool]:
    """(black, allowed) from a zone's `type` (v26) or its `black: true` (v9)."""
    t = z.get("type")
    if t is None:
        return bool(z.get("black", False)), False
    if t not in ZONE_TYPES:
        raise ConfigError(f"{what} type: keep_out, black or allowed")
    if z.get("black") and t != "black":
        raise ConfigError(f"{what}: black: true with type {t}")
    return t == "black", t == "allowed"


def parse_room_zones(data: Any) -> list[Box]:
    """Rig `room_zones:` - boxes in the room no beam may pass through (or that black a head, `black: true`)."""
    if data is None:
        return []
    if not isinstance(data, list):
        raise ConfigError("room_zones: a list of {name, x: [from, to], y: [from, to], z: [from, to]} in metres")
    out = []
    for i, z in enumerate(data):
        what = f"room_zones #{i + 1}"
        if isinstance(z, dict) and z.get("shape", "box") not in ("box", "circle"):
            raise ConfigError(f"{what} shape: box or circle")
        if isinstance(z, dict) and z.get("shape") == "circle":
            if set(z) - CIRCLE_KEYS or not {"name", "centre", "radius", "z"} <= set(z):
                raise ConfigError(f"{what}: a circle has name, centre [x, y], radius and z [from, to] in metres "
                                  "and optionally black")
            name = str(z["name"]).strip()
            if not name:
                raise ConfigError(f"{what}: needs a name")
            c = z["centre"]
            if not isinstance(c, list | tuple) or len(c) != 2:
                raise ConfigError(f"room zone {name} centre: [x, y] in metres")
            cx, cy = (_num(v, f"room zone {name} centre", -MAX_M, MAX_M) for v in c)
            r = _num(z["radius"], f"room zone {name} radius", 0.05, MAX_M)
            black, allowed = _zone_type(z, f"room zone {name}")
            out.append(Box((cx - r, cx + r), (cy - r, cy + r), _span(z["z"], f"room zone {name} z"), name,
                           black, "circle", allowed))
            continue
        if not isinstance(z, dict) or set(z) - ZONE_KEYS - {"shape"} or not {"name", "x", "y", "z"} <= set(z):
            raise ConfigError(f"{what}: name, x, y, z ([from, to] in metres) and optionally black")
        name = str(z["name"]).strip()
        if not name:
            raise ConfigError(f"{what}: needs a name")
        black, allowed = _zone_type(z, f"room zone {name}")
        out.append(Box(_span(z["x"], f"room zone {name} x"), _span(z["y"], f"room zone {name} y"),
                       _span(z["z"], f"room zone {name} z"), name, black, "box", allowed))
    names = [b.name for b in out]
    dup = {n for n in names if names.count(n) > 1}
    if dup:
        raise ConfigError(f"room_zones: names must differ ({', '.join(sorted(dup))})")
    return out


def room_zone_dict(b: Box) -> dict[str, Any]:
    if b.shape == "circle":
        d: dict[str, Any] = {"name": b.name, "shape": "circle", "centre": [round(v, 3) for v in b.centre],
                             "radius": round(b.radius, 3), "z": list(b.z)}
    else:
        d = {"name": b.name, "x": list(b.x), "y": list(b.y), "z": list(b.z)}
    if b.black:
        d["black"] = True
    if b.allowed:
        d["type"] = "allowed"
    return d


def parse_mounts(data: Any, heads: dict[str, Any]) -> dict[str, str]:
    """Rig `mount: {head: floor | upright | hung | side_l | side_r}` (manual, for heads without calibration)."""
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ConfigError("mount: {head: floor, hung, side_l or side_r}")
    out = {}
    for fid, m in data.items():
        f = _head(fid, heads, "mount")
        v = MOUNT_ALIASES.get(str(m), str(m))
        if v not in MOUNTS:
            raise ConfigError(f"mount {f}: floor, hung, side_l or side_r, not {m!r}")
        out[f] = v
    return out


PAIR_APART_M = 0.3  # #101: heads further apart than this shouldn't share one pose


def pose_warnings(rig: Any) -> list[str]:
    """#101: two heads at different places with the same pose (or its exact mirror image): one was copied or set from
    the same touches, so it can't be trusted to aim where it is. #103: a 3D place whose pose disagrees with the
    calibration's mount."""
    from .place3d import placements
    from .stagegeo import norm, same_pose, sub

    out: list[str] = []
    cal = getattr(rig, "calibration", None)
    heads = sorted((cal.heads if cal is not None else {}).items())
    for i, (a, ha) in enumerate(heads):
        for b, hb in heads[i + 1:]:
            apart = norm(sub(ha.pose.pos, hb.pose.pos))
            way = same_pose(ha.pose, hb.pose) if apart >= PAIR_APART_M else None
            if way is not None:
                out.append(f"{a} and {b} have the same pose{' (mirror image)' if way == 'mirrored' else ''} though they're "
                           f"{apart:.2f} m apart: one was copied or set from the same touches. Re-touch one (Axis set), "
                           "or Copy to pair with mirrored / same way round to match how they hang")
    for fid, p in placements(rig).items():
        mm = p.get("pose_mismatch")
        if mm:
            out.append(f"{fid}: its 3D place says {mm['place3d']}, its calibration says {mm['calibration']} (drawn as "
                       "calibrated; save the calibration again or set the place's pose to match)")
    from .place3d import AIM_TOL_DEG, aim_check

    for c in aim_check(rig):  # G10: the real head and the 3D view must aim the same way
        if not c["ok"]:
            out.append(f"{c['head']}: aiming at {c['point']} the DMX sent is {c['deg']:.1f}° off the 3D view's beam "
                       f"(over {AIM_TOL_DEG:.0f}°): save its calibration or 3D place again")
    return out

