"""v9 Part D: Move FX in stage space - shapes and directions in metres in the room, the same on every calibrated
head whatever its mount (a hung and an upright head draw the same circle on the same spot).

`target()` gives the point (metres, stage frame) a head's beam goes to this frame, or None for patterns that
stay in head space here: the point-based ones (point, random_points, fly_out, converge, beat_stabs) already hit
stage points through the palettes (v9 C). The Move effect then aims the head with `stagegeo.aim` (inside its
limits, nearest its last position so it never flips), and head limits / zones still apply at output (rule 8).
"""

from __future__ import annotations

import math
from typing import Any

from .. import stagegeo as g
from .base import Run, Unit, seed

PLANES = ("floor", "wall", "height")
SPACES = ("auto", "head", "stage")
SKY_Z = 5.0  # sky scan: at least this high (m)
AUDIENCE_Y = -1.5  # audience sweep: the floor this far in front of the stage edge
CONST_SPEED = ("circle", "figure8", "shape")  # closed paths that can run at a constant floor speed


def in_stage(p: dict[str, Any], fid: str) -> bool:
    geo = p.get("_geo")
    if geo is None or fid not in geo.poses:
        return False
    return p.get("space", "auto") in ("auto", "stage")


def plane(p: dict[str, Any], geo: Any) -> g.Plane:
    return g.plane_named(p.get("plane", "floor"), height=p.get("height", 0.0), depth=geo.size[1])


def centre(p: dict[str, Any], geo: Any) -> g.Vec3:
    name = p.get("centre_point")
    if name and name in geo.at:
        return geo.at[name]
    if p.get("plane") == "wall":
        return (0.0, geo.size[1], max(p.get("height", 0.0), 2.0))
    return (0.0, geo.size[1] / 2, p.get("height", 0.0) if p.get("plane") == "height" else 0.0)


def _shape(pat: str, a: float, p: dict[str, Any]) -> tuple[float, float]:
    """A closed shape of radius 1 at angle a (radians)."""
    if pat == "circle":
        return math.cos(a), math.sin(a)
    if pat == "figure8":
        return math.sin(a), math.sin(2 * a) / 2
    from .ride import _polygon

    return _polygon(p.get("shape", "square"), a / (2 * math.pi))


def _arc(p: dict[str, Any], pat: str) -> tuple[Any, float]:
    """(map 0-1 of the path's length -> 0-1 of the shape, the path's length in metres)."""
    key = (pat, p.get("shape"), p.get("size_m"))
    cache = p.setdefault("_arc", {})
    if key not in cache and len(cache) > 16:  # v22: a gliding Master size makes a new key each frame
        cache.clear()
    if key not in cache:
        r = p.get("size_m", 1.5)

        def fn(t: float) -> tuple[float, float]:
            x, y = _shape(pat, 2 * math.pi * t, p)
            return r * x, r * y

        pts = [fn(i / 720) for i in range(721)]
        length = sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(720))
        cache[key] = (g.arc_param(fn), length)
    return cache[key]


def target(p: dict[str, Any], un: Unit, ph: float, a: float, n: int, right: bool, run: Run) -> g.Vec3 | None:
    geo = p["_geo"]
    pat, r = p["pattern"], p.get("size_m", 1.5)
    pl = plane(p, geo)
    c = centre(p, geo)
    side = -1.0 if p.get("mirror") and right else 1.0

    def on(u: float, v: float) -> g.Vec3:
        return pl.point(c, side * u, v)

    if pat == "follow":
        return _follow(p, geo, run, un)
    if pat in CONST_SPEED:
        if p.get("floor_speed", 0.0) > 0:  # constant speed along the path, period = length / speed
            at, length = _arc(p, pat)
            frac = (run.t * p["floor_speed"] / max(length, 1e-6) + p["spread"] * un.u) % 1.0
            x, y = _shape(pat, 2 * math.pi * at(frac), p)
        else:
            x, y = _shape(pat, a, p)
        return on(r * x, r * y)
    if pat == "pan_sweep":
        return on(r * math.sin(a), 0.0)
    if pat == "tilt_sweep":
        return on(0.0, r * math.sin(a))
    if pat == "fan":  # heads spread at equal spacing across the floor and back in
        k = 0.5 - 0.5 * math.cos(a)
        return pl.point(c, (2 * un.index / max(1, n - 1) - 1 if n > 1 else 0.0) * k * r, 0.0)
    if pat in ("swim", "float"):
        k = 1.0 if pat == "swim" else 0.35
        off = (seed(p["seed"], un.fid) % 1000) / 1000
        return on(k * r * (math.sin(a + 6.28 * off) * 0.7 + math.sin(2.3 * a + 1.7) * 0.3),
                  k * r * (math.cos(0.7 * a + 3.1 * off) * 0.6 + math.sin(1.9 * a) * 0.4))
    if pat == "ballyhoo":
        return on(r * math.sin(a), r * 0.8 * math.sin(2 * a + 1.3))
    if pat == "audience":  # across the floor just in front of the stage (room zones, Part E, still apply)
        return (c[0] + side * 2 * r * math.sin(a), AUDIENCE_Y, 0.0)
    if pat == "crossfire":  # left heads sweep right of centre, right heads left: the beams cross for real
        u = r * (0.5 + 0.5 * math.sin(a)) * (-1.0 if right else 1.0)
        return pl.point(c, u, 0.0)
    if pat == "pendulum":  # swings across, the spot rising at each end, fastest through the middle
        s = math.sin(a)
        x, y, z = pl.point(c, (-1.0 if right else 1.0) * r * s, 0.0)
        return (x, y, z + 0.6 * r * s * s)
    if pat == "spiral":
        k = 0.5 - 0.5 * math.cos(a)
        b = 2 * math.pi * ph * 4
        return on(r * k * math.cos(b), r * k * math.sin(b))
    if pat == "lissajous":
        d = 2 * math.pi * ph * 0.137
        return on(r * math.sin(3 * a + d), r * math.sin(2 * a))
    if pat == "tilt_nod":  # drifts across slowly, dipping down on the beat
        from ..tempo import BEAT_S

        beat = p["beats"] * BEAT_S if p.get("beats") else p["period_s"]
        f = (run.t / beat) % 1.0 if beat > 0 else 0.0
        dip = max(0.0, 1 - f / 0.3)
        x, y, z = on(r * math.sin(a / 8), 0.0)
        return (x, y, z - 0.5 * r * dip)
    if pat == "sky_scan":  # up into the ceiling, sweeping wide, heads crossing
        return (c[0] + (-1.0 if right else 1.0) * max(r, 2.0) * math.sin(a), c[1], max(p.get("height", 0.0), SKY_Z))
    if pat == "contrast":
        if un.index % 2 == 0:
            return on(r * math.cos(a), r * math.sin(a))
        b = a / 1.5
        return on(r * math.sin(b), r * math.sin(2 * b) / 2)
    return None  # point-based patterns: stage points already resolved through the palettes (v9 C)


def _follow(p: dict[str, Any], geo: Any, run: Run, un: Unit) -> g.Vec3 | None:
    """A live target (POST /api/follow) if one is set, else a path through stage points, `beats` per leg
    (else the period), eased, there and back."""
    if geo.follow is not None:
        return geo.follow
    names = [x for x in (p.get("points") or []) if x in geo.at] or sorted(geo.at)
    if not names:
        return None
    if len(names) == 1:
        return geo.at[names[0]]
    from ..tempo import BEAT_S

    leg = p["beats"] * BEAT_S if p.get("beats") else p["period_s"]
    legs = 2 * (len(names) - 1)  # ping-pong
    pos = (run.t / max(leg, 1e-6) + p["spread"] * un.u) % legs
    i, f = int(pos), pos - int(pos)
    order = names + names[-2:0:-1]
    a, b = geo.at[order[i % len(order)]], geo.at[order[(i + 1) % len(order)]]
    k = f * f * (3 - 2 * f)  # eased
    return (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k)


def aim_head(p: dict[str, Any], un: Unit, t: g.Vec3) -> tuple[float, float]:
    """Pan / tilt for this head to hit t: inside its limits, nearest where this effect last had it (no flips)."""
    geo = p["_geo"]
    cur = p.setdefault("_cur", {})
    a = g.aim(geo.poses[un.fid], t, cur.get(un.fid), geo.limits[un.fid])
    cur[un.fid] = (a.pan, a.tilt)
    return a.pan, a.tilt

