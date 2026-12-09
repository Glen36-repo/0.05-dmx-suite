"""Effects added for the auto show (v3.3): the Move FX, Colour FX and drum-reactive banks.

Move FX are one effect, `move`, with a pattern; heads always stay inside the head limits (the
rule layer clamps) and jump between positions dark. Colour FX work per pixel where it helps.
Drum-reactive effects read named input hits by role (drums.BUS) at the engine's clock (run.now).
"""

from __future__ import annotations

import math
import random
from typing import Any

from .. import stagegeo as g
from ..headtrim import TRIM, TRIMMED_PATTERNS
from ..look import Colour
from . import stagemove
from .base import (
    BLACK,
    SPREAD_PARAMS,
    Effect,
    Param,
    ParseCtx,
    Run,
    Unit,
    brightness,
    mix,
    pulse_colour,
    scale,
    seed,
    static_on,
    wave,
    with_black,
)

# ---------------------------------------------------------------------- Move FX

MOVE_PATTERNS = ("pan_sweep", "tilt_sweep", "circle", "figure8", "fan", "swim", "float", "point", "random_points",
                 "crossfire", "audience", "ballyhoo",
                 # v8 (item 11)
                 "fly_out", "converge", "beat_stabs", "pendulum", "spiral", "shape", "lissajous", "tilt_nod", "sky_scan",
                 "contrast",
                 # v9 (Part D): heads track a stage target (a path through stage points, or a live target)
                 "follow",
                 # v25: lit glide and hold between random spots; snaps between fixed spots on the beat
                 "searchlight", "beat_step",
                 # bug run 09/12/2026 F1: lit, never stopping, on a smooth curve through random spots
                 "random_moving")
SHAPES = ("square", "triangle", "star")
# v8 role points: where a Move FX looks for the kit, the singer and the audience sides. A setting names
# one; else a saved point with one of these names; else one tagged with the role; else a default spot
ROLES: dict[str, tuple[tuple[str, ...], tuple[float, float]]] = {
    "kit": (("kit", "drum_kit", "drums"), (0.5, 0.35)),
    "singer": (("singer", "vocal", "lead"), (0.5, 0.25)),
    "left": (("audience_l", "audience_left", "stage_l", "stage_left"), (0.3, 0.3)),
    "right": (("audience_r", "audience_right", "stage_r", "stage_right"), (0.7, 0.3)),
}
ROLE_PATTERNS = {"fly_out": ("kit", "left", "right"), "converge": ("kit", "singer", "left", "right"),
                 "beat_stabs": ("kit", "singer", "left", "right")}


def _role_points(ctx: ParseCtx, p: dict[str, Any], roles: tuple[str, ...]) -> dict[str, dict[str, tuple[float, float]]]:
    """{role: {head: (pan, tilt)}} for these roles, through Palettes.position (one place for v9's stage points)."""
    from .base import known_points

    info = getattr(ctx.pal, "point_info", {}) or {}
    out: dict[str, dict[str, tuple[float, float]]] = {}
    for role in roles:
        names, default = ROLES[role]
        pick = p.get(f"{role}_point")
        cands = known_points(ctx, [pick], ctx.what) if pick else []
        cands += [n for n in names if n in ctx.pal.positions]
        cands += sorted(n for n in ctx.pal.positions if role in ((info.get(n) or {}).get("tags") or []))
        got: dict[str, tuple[float, float]] = {}
        for n in cands:
            for f, v in ctx.pal.positions_for(n, ctx.targets, ctx.what).items():
                got.setdefault(f, v)
        out[role] = {f: got.get(f, default) for f in ctx.targets}
    return out


def _ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 0.5 - 0.5 * math.cos(math.pi * x)


def _trip(f: float, there: float, hold: float, back: float) -> float:
    """0 -> 1 by `there` (eased), held to `hold`, back to 0 by `back`, held to the end of the cycle."""
    if f < there:
        return _ease(f / there)
    if f < hold:
        return 1.0
    if f < back:
        return 1 - _ease((f - hold) / (back - hold))
    return 0.0


def _towards(a: tuple[float, float], b: tuple[float, float], k: float) -> tuple[float, float]:
    return (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k)


def _polygon(shape: str, ph: float) -> tuple[float, float]:
    """A point along a square / triangle / star outline (radius 1), ph 0-1 round it; sharp corners."""
    if shape == "square":
        vs = [(1.0, 1.0), (-1.0, 1.0), (-1.0, -1.0), (1.0, -1.0)]
    else:
        n = 3 if shape == "triangle" else 10
        vs = []
        for i in range(n):
            r = 1.0 if shape == "triangle" or i % 2 == 0 else 0.4
            a = math.pi / 2 + 2 * math.pi * i / n
            vs.append((r * math.cos(a), r * math.sin(a)))
    x = (ph % 1.0) * len(vs)
    i = int(x)
    return _towards(vs[i], vs[(i + 1) % len(vs)], x - i)


def _tagged(ctx: ParseCtx, tags: list[str]) -> list[str]:
    """Point names whose tags include any of `tags` (all points when none given)."""
    info = getattr(ctx.pal, "point_info", {}) or {}
    names = sorted(ctx.pal.positions)
    if not tags:
        return names
    return [n for n in names if set(tags) & set((info.get(n) or {}).get("tags") or [])]


V8_MOVES = {"fly_out", "converge", "beat_stabs", "pendulum", "spiral", "shape", "lissajous", "tilt_nod", "sky_scan",
            "contrast"}


def _right_side(units: list[Unit]) -> set[str]:
    """Heads on the right of the stage's vertical centreline (v8), for mirrored and crossing moves. When
    every head is on one side of the line, they're split by their own middle instead (as before v8), so
    a mirrored move still mirrors."""
    on = {un.fid for un in units if un.cx is not None and un.x > un.cx}
    if on and len(on) < len({un.fid for un in units}):
        return on
    return {un.fid for un in units if un.x > 0.5}


class Move(Effect):
    name = "move"
    label = "Move FX"
    help = ("Moving heads: pan or tilt sweep, circle, figure 8, fan out and in, swim, float, hold a point, jump "
            "between points (dark), crossfire, audience sweep, ballyhoo. Searchlight glides lit from one random spot to "
            "the next and holds (no saved points, never dark: unlike Point tour and Random positions). Beat step snaps "
            "between fixed spots round the centre on the beat (no saved points, unlike Beat stabs). Random positions moving "
            "drifts lit on a smooth curve through random spots, a new spot every period, never stopping (no hold, "
            "never dark). Head limits still apply.")
    movement = True
    params = [
        Param("pattern", "choice", "pan_sweep", choices=MOVE_PATTERNS),
        Param("centre", "position", help="palette position or point the move goes round (default: the middle)"),
        Param("size", "number", 0.2, lo=0, hi=0.5, help="how far it moves, share of the pan/tilt range"),
        Param("period_s", "number", 8.0, lo=0.2, label="period (s)"),
        Param("spread", "number", 0.0, lo=0, hi=1, help="how far apart the heads are in the cycle"),
        Param("mirror", "bool", False, help="heads on the right mirror the left"),
        Param("tags", "text", "", help="points to use, by tag (e.g. band,safe): point, random_points, crossfire"),
        Param("dark_move_s", "number", 0.6, lo=0, label="dark move (s)",
              help="random_points: dark while moving (0 = glide there lit)"),
        Param("seed", "text", lambda ctx: ctx.what),
        # v8 (item 11)
        Param("beats", "number", 0.0, lo=0, hi=64,
              help="beat_stabs / tilt_nod / random_points: beats per move (0 = the period)"),
        Param("on", "choice", "beat", choices=("beat", "snare"), help="beat_stabs: jump on the beat or on snare hits"),
        Param("shape", "choice", "square", choices=SHAPES, help="shape: the outline it traces"),
        Param("kit_point", "point", help="the kit (default: a point called kit / drum_kit, or tagged kit)"),
        Param("singer_point", "point", help="the singer (default: a point called singer, or tagged singer)"),
        Param("left_point", "point", help="audience / stage left (default: audience_l, stage_l, or tagged left)"),
        Param("right_point", "point", help="audience / stage right (default: audience_r, stage_r, or tagged right)"),
        # v9 (Part D): stage space - shapes and directions in metres, the same on every calibrated head
        Param("space", "choice", "auto", choices=("auto", "head", "stage"),
              help="stage: shapes in metres in the room on calibrated heads; head: in pan / tilt; auto: stage when calibrated"),
        Param("plane", "choice", "floor", choices=("floor", "wall", "height"), help="stage space: where the shape is drawn"),
        Param("height", "number", 0.0, lo=0, hi=20, label="height (m)", help="stage space: the plane's height"),
        Param("size_m", "number", 1.5, lo=0.05, hi=20, label="size (m)", help="stage space: how big the shape is"),
        Param("centre_point", "point", help="stage space: a stage point the shape goes round (default: mid-stage)"),
        Param("floor_speed", "number", 0.0, lo=0, hi=20, label="floor speed (m/s)",
              help="stage space: circle / figure 8 / shape at this speed on the plane (0 = by the period)"),
        Param("points", "points", [], help="follow: the stage points it travels between (default: all of them); "
              "random_points: jump between these points only (default: random positions round the centre)"),
        # v14: set by the Autopilot on its own Move layer only: the per-head Width / Throw trim applies (headtrim.py)
        Param("trim", "bool", None, help="Autopilot only: apply the head trim (Width / Throw)"),
        # v22: set by the Autopilot only: the Move FX master size (movemaster.py) - master or metres, and r / S
        Param("size_master", "text", None, help="Autopilot only: master, or the size in metres"),
        Param("size_k", "number", None, lo=0, hi=10, help="Autopilot only: radius per metre of size (Ride on top)"),
        # v25
        Param("hold_ratio", "number", 0.45, lo=0, hi=0.9, label="hold",
              help="searchlight: share of each step it holds still; it glides lit the rest. Needs no saved points and "
                   "never goes dark (Point tour travels dark between saved points, Random positions moves dark)"),
        Param("steps", "int", 4, lo=2, hi=12,
              help="beat_step: how many fixed spots round the centre (4 = a diamond); needs no saved points (Beat stabs "
                   "uses the kit / singer / audience points)"),
        Param("alternate", "bool", False, help="tilt_sweep: odd / even heads in opposition (Can-can)"),
        # bug run 09/12/2026 F1
        Param("low_period_s", "number", 5.0, lo=0.5, hi=10, label="low mood time per spot (s)",
              help="random_moving: time per spot when the Autopilot plays it in low mood (period = the time per spot "
                   "otherwise; beats doubles in low mood)"),
        Param("mood", "text", None, help="Autopilot only: the mood the look was picked in (random_moving: low = slower)"),
        *SPREAD_PARAMS,
    ]

    def check(self, p: dict[str, Any], ctx: ParseCtx) -> None:
        p["_geo"] = getattr(ctx.pal, "stage", None)  # v9: calibrated heads (None = head space only)
        if p.get("size_k") is not None:  # v22: head space needs each head's ranges to turn metres into pan / tilt
            fx = ctx.patch.fixtures
            p["_ranges"] = {f: (fx[f].type.pan_range, fx[f].type.tilt_range) for f in ctx.targets if f in fx}
        tags = [x.strip() for x in str(p.get("tags") or "").split(",") if x.strip()]
        p["_points"] = {}
        if p["pattern"] in ROLE_PATTERNS:  # v8: kit / singer / audience sides
            p["_roles"] = _role_points(ctx, p, ROLE_PATTERNS[p["pattern"]])
        rnd = p["pattern"] in ("random_points", "random_moving")
        if p["pattern"] == "random_moving":  # F1 head speed guard: each head type's travel times
            from ..place3d import type_figures

            fx = ctx.patch.fixtures
            p["_speed"] = {f: dict(type_figures(fx[f].type).get("move_speed") or {}) for f in ctx.targets if f in fx}
        if rnd and p.get("points"):  # v23 A1: only these points
            pts = {n: ctx.pal.positions_for(n, ctx.targets, ctx.what) for n in p["points"] if n in ctx.pal.positions}
            p["_points"] = {n: v for n, v in pts.items() if v}
        elif rnd and not tags:
            pass  # v23 A1: random positions round the centre, no saved points needed
        elif p["pattern"] in ("point", "random_points", "random_moving", "crossfire", "beat_stabs"):
            for names in (_tagged(ctx, tags), _tagged(ctx, [])):  # by tag; else any point (a rig not tagged yet)
                pts = {n: ctx.pal.positions_for(n, ctx.targets, ctx.what) for n in names}
                p["_points"] = {n: v for n, v in pts.items() if v}
                if p["_points"]:
                    break
            if p["pattern"] == "point" and not p["_points"]:
                # no head points on this rig yet: the heads stay where they are (store points on the Heads page)
                ctx.pal.warnings.add(f"{ctx.what}: no head points for these heads yet; they stay where they are")

    def _centre(self, p: dict[str, Any], fid: str) -> tuple[float, float]:
        c = p.get("centre")
        if c and fid in c:
            return c[fid]
        return (0.5, 0.5)

    def render(self, p: dict[str, Any], run: Run) -> None:
        pat, r, period = p["pattern"], p["size"], p["period_s"]
        units = run.units(False)
        n = max(1, len(units))
        right = _right_side(units)
        alt = pat == "tilt_sweep" and bool(p.get("alternate"))
        odd: set[str] = set()
        if alt:  # v25 Can-can: every other head, left to right on stage, half a cycle on (spread doesn't apply)
            order = sorted(units, key=lambda un: (un.x, un.index))
            odd = {un.fid for i, un in enumerate(order) if i % 2}
        trim = TRIM if p.get("trim") and pat in TRIMMED_PATTERNS else None  # v14: Autopilot head trim
        r_m = None
        if p.get("size_k") is not None:  # v22: Master size (metres) x r / S x Ride
            from ..movemaster import MASTER

            r_m = MASTER.size_of(p.get("size_master"), run.now) * p["size_k"]
            p["size_m"] = r_m
        for un in units:
            rp = rt = r
            if r_m is not None:  # head space: metres -> pan / tilt from this head's distance to the shape
                from ..movemaster import MASTER, head_amp

                rp, rt = head_amp(r_m, MASTER.distance(un.fid)[0], *p.get("_ranges", {}).get(un.fid, (540.0, 270.0)))
            ph = run.t / period + ((0.5 if un.fid in odd else 0.0) if alt else p["spread"] * un.u)
            a = 2 * math.pi * ph
            cp, ct = self._centre(p, un.fid)
            side = -1.0 if p["mirror"] and un.fid in right else 1.0
            if pat == "random_points":  # v23 A1: own timing (per head, staggered), stage or head space
                self._random(p, run, un, rp, rt, cp, ct)
                continue
            if pat == "searchlight":  # v25
                self._searchlight(p, run, un, rp, rt, cp, ct)
                continue
            if pat == "beat_step":  # v25
                self._beat_step(p, run, un, n, rp, rt, cp, ct)
                continue
            if pat == "random_moving":  # bug run 09/12/2026 F1
                self._random_moving(p, run, un, rp, rt, cp, ct, un.fid in right, trim)
                continue
            if stagemove.in_stage(p, un.fid):  # v9: in metres in the room
                tgt = stagemove.target(p, un, ph, a, n, un.fid in right, run)
                if tgt is not None:
                    if trim is not None:
                        tgt = trim.apply_stage(un.fid, tgt, stagemove.centre(p, p["_geo"]), run.now)
                    run.aim(un, *stagemove.aim_head(p, un, tgt))
                    continue
            if pat == "follow":
                continue  # follow needs calibrated heads: the others stay where they are
            dp = dt = 0.0
            if pat == "pan_sweep":
                dp = math.sin(a)
            elif pat == "tilt_sweep":
                dt = math.sin(a)
            elif pat == "circle":
                dp, dt = math.cos(a), math.sin(a)
            elif pat == "figure8":
                dp, dt = math.sin(a), math.sin(2 * a) / 2
            elif pat == "fan":  # spread out from the centre and back in
                k = 0.5 - 0.5 * math.cos(a)
                dp = (2 * un.index / max(1, n - 1) - 1 if n > 1 else 0.0) * k
            elif pat in ("swim", "float"):  # slow organic drift: two sines out of step
                k = 1.0 if pat == "swim" else 0.35
                off = (seed(p["seed"], un.fid) % 1000) / 1000
                dp = k * (math.sin(a + 6.28 * off) * 0.7 + math.sin(2.3 * a + 1.7) * 0.3)
                dt = k * (math.cos(0.7 * a + 3.1 * off) * 0.6 + math.sin(1.9 * a) * 0.4)
            elif pat == "ballyhoo":  # big fast sweep
                dp, dt = math.sin(a), math.sin(2 * a + 1.3) * 0.8
            elif pat == "audience":  # side to side across the audience, held low (limits still clamp)
                dp, dt = math.sin(a), -0.6
            elif pat == "crossfire":  # beams cross: left heads sweep right, right heads sweep left
                dp = math.sin(a) * (-1.0 if un.fid in right else 1.0)
            elif pat == "point":
                self._points(p, run, un)
                continue
            elif pat in V8_MOVES:
                aim = self._v8(p, run, un, ph, a, n, un.fid in right, rp, rt)
                if aim is not None:
                    if trim is not None:
                        aim = trim.apply_head(un.fid, aim[0], aim[1], cp, ct, run.now)
                    run.aim(un, *aim)
                continue
            pan, tilt = cp + side * rp * dp, ct + rt * dt
            if trim is not None:
                pan, tilt = trim.apply_head(un.fid, pan, tilt, cp, ct, run.now)
            run.aim(un, pan, tilt)

    def _beat_s(self, p: dict[str, Any]) -> float:
        from ..tempo import BEAT_S

        return p["beats"] * BEAT_S if p["beats"] else p["period_s"]

    def _v8(self, p: dict[str, Any], run: Run, un: Unit, ph: float, a: float, n: int,
            right: bool, rp: float | None = None, rt: float | None = None) -> tuple[float, float] | None:
        """The v8 Move FX (item 11): where this head points now. Pan / tilt 0-1; limits and zones after (rule 8).
        rp / rt: the size as a share of pan and of tilt (v22 Master size; else both the `size` param)."""
        pat, r = p["pattern"], p["size"]
        rp = r if rp is None else rp
        rt = r if rt is None else rt
        cp, ct = self._centre(p, un.fid)
        roles = p.get("_roles") or {}
        frac = ph % 1.0
        if pat == "fly_out":  # kit -> out to the audience (left heads left, right heads right) -> hold -> back -> hold
            home, out = roles["kit"][un.fid], roles["right" if right else "left"][un.fid]
            return _towards(home, out, _trip(frac, 0.3, 0.5, 0.8))
        if pat == "converge":  # meet on the kit (then the singer, alternately), hold, split to the sides, hold
            cyc = math.floor(ph)
            meet = roles["kit" if cyc % 2 == 0 else "singer"][un.fid]
            side_pt = roles["right" if right else "left"][un.fid]
            return _towards(side_pt, meet, _trip(frac, 0.25, 0.5, 0.75))
        if pat == "beat_stabs":  # a new spot every beat (or snare hit): quick move, short hold
            spots = [roles[x][un.fid] for x in ("kit", "singer", "left", "right")]
            spots += [v[un.fid] for v in p["_points"].values() if un.fid in v]
            if p["on"] == "snare":
                h = _bus(run).last("snare", run.now)
                slot = round(h.time * 1000) if h else 0
            else:
                slot = math.floor(run.t / self._beat_s(p))
            rng = random.Random(seed(p["seed"], un.fid if p["spread"] else "", slot))
            return rng.choice(spots)
        if pat == "pendulum":  # pan swings, the beam rises at each end, fastest through the middle; mirrored
            sw = math.sin(a)
            return cp + (-1.0 if right else 1.0) * rp * sw, ct + rt * 0.6 * sw * sw
        if pat == "spiral":  # a circle growing from the centre to full size and back
            k = 0.5 - 0.5 * math.cos(a)
            b = 2 * math.pi * ph * 4
            return cp + rp * k * math.cos(b), ct + rt * k * math.sin(b)
        if pat == "shape":
            x, y = _polygon(p["shape"], ph)
            return cp + rp * x, ct + rt * y
        if pat == "lissajous":  # a slow wander that never quite repeats
            d = 2 * math.pi * ph * 0.137
            return cp + rp * math.sin(3 * a + d), ct + rt * math.sin(2 * a)
        if pat == "tilt_nod":  # small quick tilt dips on the beat while pan drifts slowly
            beat = self._beat_s(p)
            f = (run.t / beat) % 1.0 if beat > 0 else 0.0
            dip = max(0.0, 1 - f / 0.3)
            return cp + rp * math.sin(a / 8), ct - rt * 0.5 * dip
        if pat == "sky_scan":  # heads up into the ceiling, sweeping wide and crossing
            return 0.5 + (-1.0 if right else 1.0) * max(r, 0.35) * math.sin(a), min(1.0, max(ct, 0.85))
        if pat == "contrast":  # one head a circle, the next a figure 8 at another speed
            if un.index % 2 == 0:
                return cp + rp * math.cos(a), ct + rt * math.sin(a)
            b = a / 1.5
            return cp + rp * math.sin(b), ct + rt * math.sin(2 * b) / 2
        return None

    def _points(self, p: dict[str, Any], run: Run, un: Unit) -> None:
        names = [n for n, v in p["_points"].items() if un.fid in v]
        if names:  # a head no tagged point covers stays where it is
            run.aim(un, *p["_points"][names[0]][un.fid])

    def _disc_spot(self, p: dict[str, Any], un: Unit, key: str, k: int, stage: bool, rp: float, rt: float, cp: float,
                   ct: float, uv: tuple[float, float] | None = None) -> tuple[float, float, float]:
        """A random spot for slot k, even over the size footprint round the centre: a point in metres on the plane
        (stage space), else (pan, tilt, 0). Deterministic per seed / key / slot. `uv`: place this point of the unit
        disc instead (F1: a guarded or curved spot)."""
        u, v = uv if uv is not None else _unit_spot(p, key, k)
        if stage:
            geo = p["_geo"]
            r = p.get("size_m", 1.5)
            return stagemove.plane(p, geo).point(stagemove.centre(p, geo), r * u, r * v)
        return cp + rp * u, ct + rt * v, 0.0

    def _put(self, p: dict[str, Any], run: Run, un: Unit, stage: bool, at: tuple[float, float, float]) -> None:
        if stage:
            run.aim(un, *stagemove.aim_head(p, un, at))
        else:
            run.aim(un, at[0], at[1])

    def _searchlight(self, p: dict[str, Any], run: Run, un: Unit, rp: float, rt: float, cp: float, ct: float) -> None:
        """searchlight (v25): glides lit (smoothstep) from one random spot to the next, then holds still for
        `hold_ratio` of the step. One step every period (or `beats`), staggered by `spread`. Spots as Random
        positions (round the centre inside the size footprint: metres on calibrated heads, pan / tilt on the
        others), but it never goes dark. Limits and zones still apply after (rule 8)."""
        slot_s = max(0.05, self._beat_s(p))
        x = run.t / slot_s + p["spread"] * un.u
        slot = math.floor(x)
        f = x - slot
        key = un.fid if p["spread"] else ""
        stage = stagemove.in_stage(p, un.fid)
        glide = max(1e-6, 1.0 - min(0.9, max(0.0, p.get("hold_ratio", 0.45))))
        new = self._disc_spot(p, un, key, slot, stage, rp, rt, cp, ct)
        if f < glide:
            k = f / glide
            k = k * k * (3 - 2 * k)
            old = self._disc_spot(p, un, key, slot - 1, stage, rp, rt, cp, ct)
            new = (old[0] + (new[0] - old[0]) * k, old[1] + (new[1] - old[1]) * k, old[2] + (new[2] - old[2]) * k)
        self._put(p, run, un, stage, new)

    def _beat_step(self, p: dict[str, Any], run: Run, un: Unit, n: int, rp: float, rt: float, cp: float,
                   ct: float) -> None:
        """beat_step (v25): snaps between `steps` fixed spots round the centre (4 = a diamond: up, right, down,
        left), one step every `beats` (else the period), still between. `spread` puts the heads on different
        spots of the same round (every head still changes on the same beat). No saved points needed."""
        m = max(2, int(p.get("steps", 4)))
        step = math.floor(run.t / max(0.05, self._beat_s(p)))
        off = round(p["spread"] * un.index * m / max(1, n))
        i = (step + off) % m
        ang = math.pi / 2 - 2 * math.pi * i / m
        u, v = math.cos(ang), math.sin(ang)
        if stagemove.in_stage(p, un.fid):
            geo = p["_geo"]
            r = p.get("size_m", 1.5)
            self._put(p, run, un, True, stagemove.plane(p, geo).point(stagemove.centre(p, geo), r * u, r * v))
        else:
            run.aim(un, cp + rp * u, ct + rt * v)

    def _rm_slot_s(self, p: dict[str, Any]) -> float:
        """random_moving's time per spot: the period (low mood: low_period_s), or `beats` beats (low mood: twice)."""
        from ..tempo import BEAT_S

        low = p.get("mood") == "low"
        if p["beats"]:
            return max(0.05, p["beats"] * (2 if low else 1) * BEAT_S)
        return min(10.0, max(0.5, float(p.get("low_period_s", 5.0) if low else p["period_s"])))  # 0.5-10 s a spot

    def _rm_scale(self, p: dict[str, Any], un: Unit, stage: bool, rp: float, rt: float) -> tuple[float, float]:
        """Pan / tilt share one unit of the footprint disc moves this head (for the speed guard)."""
        if not stage:
            return abs(rp), abs(rt)
        geo = p["_geo"]
        r = float(p.get("size_m", 1.5))
        pl, c = stagemove.plane(p, geo), stagemove.centre(p, geo)
        try:
            aims = [g.aim(geo.poses[un.fid], pl.point(c, a, b), None, geo.limits[un.fid])
                    for a, b in ((r, 0.0), (-r, 0.0), (0.0, r), (0.0, -r))]
        except Exception:  # noqa: BLE001 - a point at the head: no guard rather than no move
            return 0.0, 0.0
        kp = max(abs(aims[0].pan - aims[1].pan), abs(aims[2].pan - aims[3].pan)) / 2
        kt = max(abs(aims[0].tilt - aims[1].tilt), abs(aims[2].tilt - aims[3].tilt)) / 2
        return kp, kt

    def _random_moving(self, p: dict[str, Any], run: Run, un: Unit, rp: float, rt: float, cp: float, ct: float,
                       right: bool, trim: Any) -> None:
        """random_moving (bug run 09/12/2026 F1): lit and always moving, on a centripetal Catmull-Rom curve through
        random spots (k-1, k, k+1, k+2), so the beam passes through spot k at t = k x the time per spot and never
        stops. Spots as Random positions (`_disc_spot`: round the centre inside the size footprint, metres on
        calibrated heads, pan / tilt on the others), or the `points` / `tags` points. `spread` puts the heads out of
        step (1 = each head its own path); `mirror`: one path, right heads mirrored. Head speed guard: a hop the head
        can't make in one slot (its type's move_speed) is shortened toward the spot. Stateless from the seed (the
        guard's walk is memoised per layer); head trim, limits and zones after (rule 8). Never dark."""
        slot_s = self._rm_slot_s(p)
        x = run.t / slot_s + p["spread"] * un.u
        k = math.floor(x)
        f = x - k
        mirror = bool(p["mirror"])
        key = un.fid if p["spread"] and not mirror else ""
        names = [n for n, v in p["_points"].items() if un.fid in v]
        stage = stagemove.in_stage(p, un.fid) and not names
        spd = p.get("_speed", {}).get(un.fid, {})
        lp = GUARD_MARGIN * slot_s / max(0.05, float(spd.get("pan_s", 2.5)))  # share of the pan range per slot
        lt = GUARD_MARGIN * slot_s / max(0.05, float(spd.get("tilt_s", 1.5)))
        if names:  # saved points: pan / tilt of this head; the guard works in shares directly
            def raw(j: int) -> Pt:
                return tuple(p["_points"][names[_deck(len(names), seed(p["seed"], key), j)]][un.fid])

            kp = kt = 1.0
        else:
            def raw(j: int) -> Pt:
                return _unit_spot(p, key, j)

            kp, kt = self._rm_scale(p, un, stage, rp, rt)
        pts = self._rm_guarded(p, un.fid, raw, k, kp, kt, lp, lt, bool(names))
        at = _catmull(*pts, f)
        sign = -1.0 if mirror and right and not names else 1.0
        if names:
            pan, tilt = at
        elif stage:
            geo = p["_geo"]
            tgt = self._disc_spot(p, un, key, k, True, rp, rt, cp, ct, (sign * at[0], at[1]))
            if trim is not None:
                tgt = trim.apply_stage(un.fid, tgt, stagemove.centre(p, geo), run.now)
            run.aim(un, *stagemove.aim_head(p, un, tgt))
            return
        else:
            pan, tilt = cp + sign * rp * at[0], ct + rt * at[1]
        if trim is not None:
            pan, tilt = trim.apply_head(un.fid, pan, tilt, cp, ct, run.now)
        run.aim(un, pan, tilt)

    def _rm_guarded(self, p: dict[str, Any], fid: str, raw: Any, k: int, kp: float, kt: float, lp: float, lt: float,
                    points: bool) -> tuple[Pt, Pt, Pt, Pt]:
        """Spots k-1 .. k+2 after the head speed guard: each hop at most what the head can travel in a slot, the walk
        g(j) = g(j-1) + the hop toward raw(j), shortened if needed. Most heads never need it (raw spots as they are);
        when one does, the walk is kept per layer from the first slot it played, so it's the same every frame."""
        far = 1.0 if points else 2.0  # the longest hop: the pan / tilt range, or across the footprint disc
        if kp * far <= lp and kt * far <= lt:  # this head always keeps up
            return raw(k - 1), raw(k), raw(k + 1), raw(k + 2)
        cache = p.setdefault("_rm_walk", {})
        sig = (round(kp, 3), round(kt, 3), round(lp, 3), round(lt, 3))
        w = cache.get(fid)
        if w is None or w["sig"] != sig or k - 1 < min(w["g"]):  # first play, a new size, or played again from earlier
            w = cache[fid] = {"sig": sig, "g": {k - 1: raw(k - 1)}}
        g_ = w["g"]
        top = max(g_)
        for j in range(top + 1, k + 3):
            a, b = g_[j - 1], raw(j)
            d = [y - x for x, y in zip(a, b, strict=True)]
            dp, dt = abs(d[0]) * kp, abs(d[1]) * kt
            sc = min(1.0, lp / dp if dp > 1e-12 else 1.0, lt / dt if dt > 1e-12 else 1.0)
            g_[j] = tuple(x + dx * sc for x, dx in zip(a, d, strict=True))
        for j in [j for j in g_ if j < k - 1]:  # the past isn't needed again
            del g_[j]
        return g_[k - 1], g_[k], g_[k + 1], g_[k + 2]

    def _random(self, p: dict[str, Any], run: Run, un: Unit, rp: float, rt: float, cp: float, ct: float) -> None:
        """random_points (v23 A1): a new spot per head every period (or `beats`), staggered by `spread`. The spot
        is one of the `points` / `tags` points when given (never the same twice in a row), else a random position
        inside the size footprint round the centre: metres on the plane on calibrated heads (stage space), a share
        of pan / tilt on the others. Snaps there dark for `dark_move_s`, or glides lit when that is 0. Limits and
        zones still apply after (rule 8). Stateless: the spot for a slot comes from the seed, so it never drifts."""
        slot_s = max(0.05, self._beat_s(p))
        x = run.t / slot_s + p["spread"] * un.u
        slot = math.floor(x)
        into = (x - slot) * slot_s  # seconds since this head's last move
        key = un.fid if p["spread"] else ""
        names = [n for n, v in p["_points"].items() if un.fid in v]
        stage = stagemove.in_stage(p, un.fid) and not names

        def spot(k: int) -> tuple[float, float, float]:
            if names:
                pan, tilt = p["_points"][names[_deck(len(names), seed(p["seed"], key), k)]][un.fid]
                return pan, tilt, 0.0
            return self._disc_spot(p, un, key, k, stage, rp, rt, cp, ct)

        new = spot(slot)
        moved = run.t - into > 1e-6  # this slot started after the effect did (else there's nowhere it came from)
        if moved and p["dark_move_s"] > 0:
            if into < p["dark_move_s"]:
                run.dark.add(un.fid)  # heads move between spots dark
        elif moved:
            glide = 0.4 * slot_s
            k = _ease(into / glide)
            old = spot(slot - 1)
            new = (old[0] + (new[0] - old[0]) * k, old[1] + (new[1] - old[1]) * k, old[2] + (new[2] - old[2]) * k)
        self._put(p, run, un, stage, new)


def _unit_spot(p: dict[str, Any], key: str, k: int) -> tuple[float, float]:
    """Slot k's random point of the unit disc (even over it), from the seed."""
    rng = random.Random(seed(p["seed"], key, k))
    rad, ang = math.sqrt(rng.random()), 2 * math.pi * rng.random()
    return rad * math.cos(ang), rad * math.sin(ang)


Pt = tuple[float, ...]


def _catmull(p0: Pt, p1: Pt, p2: Pt, p3: Pt, f: float) -> Pt:
    """Centripetal Catmull-Rom (alpha 0.5) between p1 (f = 0) and p2 (f = 1): passes through every spot, no loops or
    cusps, never stops between distinct spots (Barry-Goldman)."""
    def knot(t: float, a: Pt, b: Pt) -> float:
        return t + max(1e-6, math.dist(a, b)) ** 0.5

    def lerp(a: Pt, b: Pt, ta: float, tb: float, t: float) -> Pt:
        w = (t - ta) / (tb - ta)
        return tuple(x + (y - x) * w for x, y in zip(a, b, strict=True))

    t0 = 0.0
    t1 = knot(t0, p0, p1)
    t2 = knot(t1, p1, p2)
    t3 = knot(t2, p2, p3)
    t = t1 + (t2 - t1) * f
    a1, a2, a3 = lerp(p0, p1, t0, t1, t), lerp(p1, p2, t1, t2, t), lerp(p2, p3, t2, t3, t)
    b1, b2 = lerp(a1, a2, t0, t2, t), lerp(a2, a3, t1, t3, t)
    return lerp(b1, b2, t1, t2, t)


GUARD_MARGIN = 0.6  # F1: a hop may use this share of the head's full-speed travel in one slot (the curve's peak speed
# runs above its average); the rest is headroom so the real head keeps up with the 3D view


def _deck(n: int, sd: int, k: int) -> int:
    """Index (0..n-1) for slot k, never the same twice in a row when n > 1: a fresh shuffle each n slots, the next
    shuffle's first swapped when it would repeat the last one's end. Stateless (no recursion back to slot 0)."""
    if n <= 1:
        return 0
    if n == 2:
        return (k + sd) % 2

    def order(c: int) -> list[int]:
        o = list(range(n))
        random.Random(seed(sd, c)).shuffle(o)
        return o

    c, i = divmod(k, n)
    o = order(c)
    if o[0] == order(c - 1)[-1]:  # (a swap at the front never changes the end: n > 2)
        o[0], o[1] = o[1], o[0]
    return o[i]


# ---------------------------------------------------------------------- Colour FX

COLOURS = Param("colours", "colours", min_items=1, help="v8 Darkness: each pulse a colour of these (the palette) or black")


def _cols(p: dict[str, Any]) -> list[Colour]:
    return list(p.get("colours") or [p.get("colour") or {"red": 1.0, "green": 1.0, "blue": 1.0}])


class Palette(Effect):
    name = "palette"
    label = "Static palette"
    help = "Each light (or pixel) takes the next colour of a palette; optionally drifting slowly along."
    per_pixel = True
    params = [
        Param("colours", "colours", ["white", "off"], min_items=1),
        Param("period_s", "number", 0.0, lo=0, label="drift (s)", help="0 = still; else once along the palette"),
        *SPREAD_PARAMS,
    ]

    def period(self, p: dict[str, Any]) -> float | None:
        return p["period_s"] or None

    lit_aware = True

    def render(self, p: dict[str, Any], run: Run) -> None:
        base = _cols(p)
        units = run.units(True)
        drift = run.t / p["period_s"] if p["period_s"] else 0.0
        off = round(run.shift * len(units))
        for un in units:
            lit = run.lit_of(un.fid)
            if lit < 1.0 and not p["period_s"]:  # still: a regular black pattern across the lights, moving with shift
                c = base[int(un.u * len(units)) % len(base)]
                run.put(un, c if static_on(un.index, lit, off) else run.black(un.fid, un.pixel))
                continue
            cols = with_black(base, lit) if lit < 1.0 else base  # drifting: black slots between the colours
            c = cols[int(un.u * len(units) + drift * len(cols)) % len(cols)]
            run.put(un, run.black(un.fid, un.pixel) if lit < 1.0 and c is BLACK else c)
        run.flush()


class ColourFade(Effect):
    name = "colour_fade"
    label = "Colour fade"
    help = "The whole rig crossfades slowly through a palette."
    per_pixel = True
    params = [
        Param("colours", "colours", ["white", "off"], min_items=2),
        Param("period_s", "number", 8.0, lo=0.5, label="per colour (s)"),
        Param("spread", "number", 0.0, lo=0, hi=1),
        *SPREAD_PARAMS,
    ]

    def period(self, p: dict[str, Any]) -> float | None:
        return p["period_s"] * len(p["colours"])

    lit_aware = True

    def render(self, p: dict[str, Any], run: Run) -> None:
        for un in run.units(True):
            lit = run.lit_of(un.fid)
            cols = with_black(p["colours"], lit) if lit < 1.0 else p["colours"]  # fades through black too
            n = len(cols)
            x = (run.t / p["period_s"] * n / len(p["colours"]) + p["spread"] * un.u * n) % n
            i = int(x)
            c = mix(cols[i], cols[(i + 1) % n], x - i)
            run.put(un, run.black(un.fid, un.pixel) if lit < 1.0 and not any(c.values()) else c)
        run.flush()


class Split(Effect):
    name = "split"
    label = "Split"
    help = "Two colours: left and right halves, or alternating lights; optionally swapping."
    per_pixel = True
    params = [
        Param("colours", "colours", ["white", "off"], min_items=2),
        Param("mode", "choice", "sides", choices=("sides", "alternate")),
        Param("period_s", "number", 0.0, lo=0, label="swap every (s)", help="0 = never"),
        *SPREAD_PARAMS,
    ]

    def period(self, p: dict[str, Any]) -> float | None:
        return 2 * p["period_s"] if p["period_s"] else None

    lit_aware = True

    def render(self, p: dict[str, Any], run: Run) -> None:
        a, b = p["colours"][0], p["colours"][1]
        swap = int(run.t / p["period_s"]) % 2 if p["period_s"] else 0
        units = run.units(p["mode"] == "alternate")
        off = round(run.shift * len(units))
        for un in units:
            # v8: sides split at the rig's vertical centreline (a light on the line goes right, as before)
            first = (un.x < (0.5 if un.cx is None else un.cx)) if p["mode"] == "sides" else (un.index % 2 == 0)
            lit = run.lit_of(un.fid)
            on = lit >= 1.0 or static_on(un.index, lit, off)  # a regular black pattern across the lights
            run.put(un, (a if first != bool(swap) else b) if on else run.black(un.fid, un.pixel))
        run.flush()


class Pulse(Effect):
    name = "pulse"
    label = "Pulse"
    help = "The whole rig breathes: its colour swells and fades."
    params = [
        Param("colour", "colour", "white"),
        Param("period_s", "number", 4.0, lo=0.1, label="period (s)"),
        Param("floor", "number", 0.15, lo=0, hi=1, help="lowest level"),
        Param("spread", "number", 0.0, lo=0, hi=1),
        COLOURS,
        *SPREAD_PARAMS,
    ]
    lit_aware = True  # v8: under Darkness each breath a palette colour or black

    def render(self, p: dict[str, Any], run: Run) -> None:
        for un in run.units(False):
            x = run.t / p["period_s"] + p["spread"] * un.u
            lv = p["floor"] + (1 - p["floor"]) * wave("sine", x)
            lit = run.lit_of(un.fid)
            if lit >= 1.0:
                run.put(un, scale(p["colour"], lv))
                continue
            c = pulse_colour(p, lit, math.floor(x))
            run.put(un, scale(c, lv) if c else run.black(un.fid))
        run.flush()


class Twinkle(Effect):
    name = "twinkle"
    label = "Twinkle"
    help = ("Softer sparkle: lights fade in and out at random. With colours (v8, the Autopilot's palette) each point "
            "takes one of them: a starfield on the background.")
    per_pixel = True
    params = [
        Param("colour", "colour", "white"),
        Param("background", "colour", "off"),
        Param("period_s", "number", 3.0, lo=0.2, label="twinkle (s)"),
        Param("density", "number", 0.3, lo=0, hi=1),
        Param("seed", "text", lambda ctx: ctx.what),
        COLOURS,
    ]
    lit_aware = True  # v8: under Darkness each point a palette colour or black, on black

    def render(self, p: dict[str, Any], run: Run) -> None:
        for un in run.units(True):
            off = (seed(p["seed"], un.fid, un.pixel) % 1000) / 1000
            x = run.t / p["period_s"] + off
            cycle = math.floor(x)
            on = random.Random(seed(p["seed"], un.fid, un.pixel, cycle)).random() < p["density"]
            lit = run.lit_of(un.fid)
            if lit >= 1.0:
                col = p["colour"]
                if p.get("colours"):  # v8 starfield: each point a palette colour, new each time it comes on
                    cols = p["colours"]
                    col = cols[random.Random(seed(p["seed"], un.fid, un.pixel, cycle, "c")).randrange(len(cols))]
                run.put(un, mix(p["background"], col, wave("sine", x) if on else 0.0))
                continue
            c = pulse_colour(p, lit, cycle, un.fid, un.pixel) if on else BLACK
            run.put(un, mix(BLACK, c, wave("sine", x)) if c else run.black(un.fid, un.pixel))
        run.flush()


class Comet(Effect):
    name = "comet"
    phase_shaped = True  # v20: a shape in time; a same-FX change with new timing cuts
    label = "Comet"
    help = "A dot runs along the pixels with a fading tail."
    per_pixel = True
    params = [
        Param("colour", "colour", "white"),
        Param("background", "colour", "off"),
        Param("period_s", "number", 1.5, lo=0.1, label="period (s)"),
        Param("tail", "number", 0.3, lo=0.01, hi=1, help="tail length, share of the run"),
        COLOURS,
        *SPREAD_PARAMS,
    ]
    lit_aware = True  # v8: under Darkness each lap a palette colour or black, on black

    def render(self, p: dict[str, Any], run: Run) -> None:
        x = run.t / p["period_s"]
        head = x % 1.0
        for un in run.units(True):
            behind = (head - un.u) % 1.0
            lv = max(0.0, 1 - behind / p["tail"]) if behind <= p["tail"] else 0.0
            lit = run.lit_of(un.fid)
            if lit >= 1.0:
                run.put(un, mix(p["background"], p["colour"], lv))
                continue
            c = pulse_colour(p, lit, math.floor(x - un.u))  # the lap that last passed this unit
            run.put(un, mix(BLACK, c, lv) if c and lv > 0 else run.black(un.fid, un.pixel))
        run.flush()


class Bounce(Effect):
    name = "bounce"
    phase_shaped = True  # v20: a shape in time; a same-FX change with new timing cuts
    label = "Bounce"
    help = "A dot bounces from end to end along the pixels."
    per_pixel = True
    params = [
        Param("colour", "colour", "white"),
        Param("background", "colour", "off"),
        Param("period_s", "number", 2.0, lo=0.1, label="there and back (s)"),
        Param("width", "number", 0.12, lo=0.01, hi=1),
        COLOURS,
        Param("mixed", "bool", False, help="v8: the next palette colour each time it turns"),
        *SPREAD_PARAMS,
    ]
    lit_aware = True  # v8: under Darkness each pass a palette colour or black, on black

    def render(self, p: dict[str, Any], run: Run) -> None:
        x = run.t / p["period_s"]
        pos = wave("triangle", x)
        k = math.floor(2 * x)  # a pass each way
        for un in run.units(True):
            lv = max(0.0, 1 - abs(un.u - pos) / p["width"])
            lit = run.lit_of(un.fid)
            if lit >= 1.0:
                col = p["colours"][k % len(p["colours"])] if p.get("mixed") and p.get("colours") else p["colour"]
                run.put(un, mix(p["background"], col, lv))  # v8 mixed: the next palette colour at each end
                continue
            c = pulse_colour(p, lit, k)
            run.put(un, mix(BLACK, c, lv) if c and lv > 0 else run.black(un.fid, un.pixel))
        run.flush()


class Fill(Effect):
    name = "fill"
    phase_shaped = True  # v20: a shape in time; a same-FX change with new timing cuts
    label = "Fill / unfill"
    help = "The pixels fill up one by one, then empty again."
    per_pixel = True
    params = [
        Param("colour", "colour", "white"),
        Param("background", "colour", "off"),
        Param("period_s", "number", 3.0, lo=0.1, label="fill and empty (s)"),
        COLOURS,
        *SPREAD_PARAMS,
    ]
    lit_aware = True  # v8: under Darkness each fill a palette colour or black, on black

    def render(self, p: dict[str, Any], run: Run) -> None:
        x = run.t / p["period_s"]
        level = wave("triangle", x)
        for un in run.units(True):
            lit = run.lit_of(un.fid)
            if lit >= 1.0:
                run.put(un, p["colour"] if un.u < level else p["background"])
                continue
            c = pulse_colour(p, lit, math.floor(x), un.fid)  # each bar its own sequence
            run.put(un, c if c and un.u < level else run.black(un.fid, un.pixel))
        run.flush()


def _hue_sat(c: Colour) -> tuple[float, float]:
    """Hue (0-1) and saturation of a colour, white and amber folded into RGB."""
    w, a = c.get("white", 0.0), c.get("amber", 0.0)
    r, g, b = c.get("red", 0.0) + w + a, c.get("green", 0.0) + w + 0.5 * a, c.get("blue", 0.0) + w
    hi, lo = max(r, g, b), min(r, g, b)
    if hi <= 0 or hi == lo:
        return 0.0, 0.0
    d = hi - lo
    h = ((g - b) / d) % 6 if hi == r else ((b - r) / d + 2 if hi == g else (r - g) / d + 4)
    return h / 6, d / hi


def is_ramp(cols: list[Colour], max_deg: float = 60.0) -> bool:
    """Do the colours, darkest to brightest, make a ramp: each next to the next no more than `max_deg` apart in hue
    (near-white / grey colours fit anywhere)? Red / orange / amber / white does; blue / green / pink doesn't."""
    by = sorted(cols, key=brightness)
    for a, b in zip(by, by[1:]):
        (ha, sa), (hb, sb) = _hue_sat(a), _hue_sat(b)
        if sa < 0.2 or sb < 0.2:
            continue
        d = abs(ha - hb) % 1.0
        if min(d, 1 - d) * 360 > max_deg:
            return False
    return True


def _noise(key: int, x: float) -> float:
    """Smooth value noise 0-1 along x (random knots at whole numbers, smoothstep between): no jumps."""
    i = math.floor(x)
    f = x - i
    f = f * f * (3 - 2 * f)
    a = random.Random(key * 1000003 + i).random()
    b = random.Random(key * 1000003 + i + 1).random()
    return a + (b - a) * f


class Fire(Effect):
    lit_aware = True  # v8: dark embers under Darkness (v10: more of them)
    name = "fire"
    label = "Fire"
    help = ("Flames from a heat model: each light's heat flickers as a small random walk and shows through the palette, "
            "darkest = cool, brightest = hot, black when cold; on pixel bars the heat sparks at the bottom and climbs "
            "the bar, cooling. A palette of different hues: each light keeps one colour and flickers in brightness.")
    per_pixel = True
    params = [
        Param("colours", "colours", ["#ff1000", "#ff5a00", "#ffa000"], min_items=1),
        Param("rate_hz", "number", 6.0, lo=0.5, hi=25, label="flicker (Hz)", help="follows the speed fader"),
        Param("order", "choice", "as_given", choices=("as_given", "dark_to_bright"),
              help="dark_to_bright: sort the colours into a ramp from the darkest (cool) to the brightest (hot)"),
        Param("seed", "text", lambda ctx: ctx.what),
    ]
    COLD = 0.15  # heat below this is black
    COOL = 0.6  # heat lost from a bar's bottom to its top
    RISE = 1.5  # flicker steps for heat to climb a whole bar
    EMBERS = 1.5  # how fast the dark embers under Darkness move about, times the flicker rate

    def heat(self, key: int, x: float) -> float:
        """Heat 0-1 at flicker position x: a slow and a quick random walk together."""
        return 0.6 * _noise(key, x * 0.5) + 0.4 * _noise(key + 7, x)

    def render(self, p: dict[str, Any], run: Run) -> None:
        from .barline import along, bar_lines

        units = run.units(True)
        if not units:
            return
        cols = [c for c in p["colours"] if c and max(c.values(), default=0.0) > 0]  # black slots aren't fire
        cols = cols or [{"red": 1.0, "green": 0.25}]
        if p["order"] == "dark_to_bright":
            cols.sort(key=brightness)
        ramp = len(cols) > 1 and is_ramp(cols)
        own: dict[str, Colour] = {}  # not a ramp: each light / bar keeps one palette colour
        k = int(p.get("_cycle_k", 0))  # v12 palette cycling: each light's colour moves on by one per change point
        for un in units:
            own.setdefault(un.fid, cols[(len(own) + k) % len(cols)])
        up: dict[int, float] = {}
        for line in bar_lines(units, run.cells).values():
            up.update(along(line))
        x = run.t * p["rate_hz"]
        sd = seed(p["seed"])
        for un in units:
            if id(un) in up:  # a bar: heat sparks at its bottom and climbs its own pixels, cooling
                s = up[id(un)]
                h = self.heat(seed(sd, un.fid), x - s * self.RISE) * (1 - self.COOL * s)
                h += 0.15 * (_noise(seed(sd, un.fid, un.pixel), x * 2) - 0.5)
            else:
                h = self.heat(seed(sd, un.fid, un.pixel), x)
            if h <= self.COLD:
                run.put(un, BLACK)
                continue
            lit = run.lit_of(un.fid)
            if lit < 1.0 and _noise(seed(sd, un.fid, un.pixel, "ember"), x * self.EMBERS) < 1 - lit:
                run.put(un, run.black(un.fid, un.pixel))  # Darkness: more dark embers, flickering about
                continue
            v = min(1.0, (h - self.COLD) / (1 - self.COLD))
            if ramp:  # through the palette, darkest to brightest, getting brighter
                pos = v * (len(cols) - 1)
                j = min(len(cols) - 2, int(pos))
                run.put(un, scale(mix(cols[j], cols[j + 1], pos - j), 0.35 + 0.65 * v))
            else:  # one colour (this light's), brightness only: hues never jump or blend through grey
                run.put(un, scale(cols[0] if len(cols) == 1 else own[un.fid], 0.25 + 0.75 * v))
        run.flush()


class Lightning(Effect):
    lit_aware = True
    name = "lightning"
    label = "Lightning"
    help = "Sparse bursts (white, or v8 a random palette colour each) with a quick fade, now and then (no rate limit)."
    params = [
        Param("colour", "colour", "white"),
        Param("colours", "colours", min_items=1, help="v8: each burst one of these (the Autopilot's palette)"),
        Param("rate_hz", "number", 0.6, lo=0.05, hi=10, label="bursts a second"),
        Param("decay_s", "number", 0.25, lo=0.02, hi=2),
        Param("seed", "text", lambda ctx: ctx.what),
    ]

    def render(self, p: dict[str, Any], run: Run) -> None:
        slot_len = 0.1
        level = 0.0
        k = math.floor(run.t / slot_len)
        chance = p["rate_hz"] * slot_len
        burst = None
        for back in range(int(p["decay_s"] / slot_len) + 2):
            if random.Random(seed(p["seed"], k - back)).random() < chance:
                lv = math.exp(-(run.t - (k - back) * slot_len) / max(0.02, p["decay_s"] / 3))
                if lv > level:
                    level, burst = lv, k - back
        cols = p.get("colours")
        colour = p["colour"]
        if cols and burst is not None:  # v8: each burst a palette colour
            colour = cols[random.Random(seed(p["seed"], burst, "colour")).randrange(len(cols))]
        for f in run.fids:
            lit = run.lit_of(f)
            c = colour
            if lit < 1.0 and burst is not None:  # v8 Darkness: some bursts land on black (fewer bursts)
                c = pulse_colour({**p, "colours": cols or [colour]}, lit, burst)
            run.set_colour(f, scale(c, min(1.0, level)) if c else run.black(f))


class Police(Effect):
    name = "police"
    label = "Police"
    help = "Red and blue sides swapping."
    params = [
        Param("colours", "colours", ["#ff0000", "#0020ff"], min_items=2),
        Param("rate_hz", "number", 2.0, lo=0.2, hi=20, label="swaps a second"),
    ]

    lit_aware = True  # v8: under Darkness the swaps step through the two colours with black between

    def render(self, p: dict[str, Any], run: Run) -> None:
        a, b = p["colours"][0], p["colours"][1]
        k = int(run.t * p["rate_hz"])
        flip = k % 2
        for un in run.units(False):
            left = un.x < 0.5 if len(run.fids) > 1 else True
            lit = run.lit_of(un.fid)
            if lit >= 1.0:
                run.put(un, a if left != bool(flip) else b)
                continue
            seq = with_black([a, b], lit)
            c = seq[(k + (0 if left else len(seq) // 2)) % len(seq)]
            run.put(un, c if c else run.black(un.fid))
        run.flush()


# ---------------------------------------------------------------------- drum-reactive


def _bus(run: Run) -> Any:
    from ..drums import BUS

    return getattr(run, "bus", None) or BUS


class KickPump(Effect):
    name = "kick_pump"
    label = "Kick pump"
    help = "Every kick bumps the brightness up, then it settles (inputs with the kick role)."
    params = [
        Param("colour", "colour", "white"),
        Param("floor", "number", 0.35, lo=0, hi=1, help="level between kicks"),
        Param("decay_s", "number", 0.25, lo=0.02, hi=3),
        Param("role", "choice", "kick", choices=("kick", "snare", "tom", "cymbal", "activity")),
    ]

    def render(self, p: dict[str, Any], run: Run) -> None:
        h = _bus(run).last(p["role"], run.now)
        bump = h.strength * math.exp(-(run.now - h.time) / p["decay_s"]) if h else 0.0
        lv = min(1.0, p["floor"] + (1 - p["floor"]) * bump)
        for f in run.fids:
            run.set_colour(f, scale(p["colour"], lv))


class SnareHit(Effect):
    name = "snare_hit"
    label = "Snare hit"
    help = "Every snare hit flashes the lights, then they fade."
    params = [
        Param("colour", "colour", "white"),
        Param("decay_s", "number", 0.2, lo=0.02, hi=3),
        Param("role", "choice", "snare", choices=("kick", "snare", "tom", "cymbal", "activity")),
    ]

    def render(self, p: dict[str, Any], run: Run) -> None:
        h = _bus(run).last(p["role"], run.now)
        lv = h.strength * math.exp(-(run.now - h.time) / p["decay_s"]) if h else 0.0
        for f in run.fids:
            run.set_colour(f, scale(p["colour"], lv) if lv > 0.01 else {})


class TomRoll(Effect):
    name = "tom_roll"
    label = "Tom roll"
    help = "Each tom hit lights the next light along, so a roll walks across the rig."
    params = [
        Param("colour", "colour", "white"),
        Param("decay_s", "number", 0.3, lo=0.02, hi=3),
        *SPREAD_PARAMS,
    ]

    def render(self, p: dict[str, Any], run: Run) -> None:
        units = sorted(run.units(False), key=lambda u: u.u)
        hits = _bus(run).recent("tom", run.now, 4.0)
        lit: dict[int, float] = {}
        for k, h in enumerate(hits):
            lv = h.strength * math.exp(-(run.now - h.time) / p["decay_s"])
            i = k % max(1, len(units))
            lit[i] = max(lit.get(i, 0.0), lv)
        for i, un in enumerate(units):
            lv = lit.get(i, 0.0)
            run.put(un, scale(p["colour"], lv) if lv > 0.01 else {})
        run.flush()


class CymbalShimmer(Effect):
    name = "cymbal_shimmer"
    label = "Cymbal shimmer"
    help = "A crash or ride sets off a burst of sparkle that dies away."
    per_pixel = True
    params = [
        Param("colour", "colour", "white"),
        Param("length_s", "number", 1.2, lo=0.1, hi=6),
        Param("rate_hz", "number", 14.0, lo=1, hi=25),
        Param("seed", "text", lambda ctx: ctx.what),
    ]

    def render(self, p: dict[str, Any], run: Run) -> None:
        h = _bus(run).last("cymbal", run.now)
        age = run.now - h.time if h else 1e9
        density = max(0.0, 1 - age / p["length_s"]) * (h.strength if h else 0.0) * 0.6
        slot = math.floor(run.t * p["rate_hz"])
        for un in run.units(True):
            on = random.Random(seed(p["seed"], un.fid, un.pixel, slot)).random() < density
            run.put(un, p["colour"] if on else {})
        run.flush()


class FillBuild(Effect):
    name = "fill_build"
    label = "Fill build"
    help = "During a drum fill (many hits close together) a wave speeds up and grows."
    per_pixel = True
    params = [
        Param("colour", "colour", "white"),
        Param("background", "colour", "off"),
        Param("period_s", "number", 2.0, lo=0.1, label="calm period (s)"),
        Param("window_s", "number", 1.5, lo=0.2, hi=6, help="how far back hits count"),
        Param("full_hits", "int", 10, lo=2, hi=60, help="hits in the window for full build"),
        *SPREAD_PARAMS,
    ]

    def render(self, p: dict[str, Any], run: Run) -> None:
        n = _bus(run).count("activity", run.now, p["window_s"])
        build = min(1.0, n / p["full_hits"])
        period = p["period_s"] / (1 + 3 * build)
        width = 0.15 + 0.6 * build
        for un in run.units(True):
            lv = wave("pulse", run.t / period - un.u, width)
            run.put(un, mix(p["background"], p["colour"], lv * (0.3 + 0.7 * build)))
        run.flush()


class VelocityColour(Effect):
    name = "velocity_colour"
    label = "Velocity colour"
    help = "How hard the last hit was picks the colour (soft to hard along the list)."
    params = [
        Param("colours", "colours", ["#0030ff", "#ff00a0", "white"], min_items=2),
        Param("role", "choice", "activity", choices=("kick", "snare", "tom", "cymbal", "activity")),
        Param("decay_s", "number", 0.0, lo=0, hi=5, help="0 = hold the colour until the next hit"),
    ]

    def render(self, p: dict[str, Any], run: Run) -> None:
        h = _bus(run).last(p["role"], run.now)
        cols = p["colours"]
        if h is None:
            c = cols[0]
            lv = 1.0
        else:
            x = h.strength * (len(cols) - 1)
            i = min(len(cols) - 2, int(x))
            c = mix(cols[i], cols[i + 1], x - i)
            lv = math.exp(-(run.now - h.time) / p["decay_s"]) if p["decay_s"] else 1.0
        for f in run.fids:
            run.set_colour(f, scale(c, lv))


SWEEP_ORDERS = {"cycle": ("right", "left", "down", "up"), "left_right": ("right", "left"), "up_down": ("down", "up"),
                "right": ("right",), "left": ("left",), "down": ("down",), "up": ("up",)}


class DirSweep(Effect):
    lit_aware = True
    name = "dir_sweep"
    label = "Directional sweep"
    help = ("A band of colour crosses the rig by where the lights are, one direction per pass: left to right, "
            "right to left, top to bottom (back to front), bottom to top. With a gap, the rig is dark between passes.")
    per_pixel = True
    params = [
        Param("colour", "colour", "white"),
        Param("background", "colour", "off"),
        Param("period_s", "number", 2.5, lo=0.2, label="pass (s)", help="one pass across the rig, gap included"),
        Param("width", "number", 0.25, lo=0.02, hi=1, help="the band, as a share of the rig"),
        Param("gap", "number", 0.0, lo=0, hi=0.9, help="share of each pass with the rig dark (background) after the band"),
        Param("directions", "choice", "cycle", choices=tuple(SWEEP_ORDERS),
              help="cycle: right, left, down, up in turn; or one axis, or one direction"),
    ]

    @staticmethod
    def position(units: list[Unit], direction: str) -> list[float]:
        """0-1 across the lights in the direction of travel (by where they are on the layout)."""
        horizontal = direction in ("right", "left")
        vals = [un.x if horizontal else un.y for un in units]
        lo, hi = (min(vals), max(vals)) if vals else (0.0, 0.0)
        out = [(v - lo) / (hi - lo) if hi > lo else 0.5 for v in vals]
        return [1 - v for v in out] if direction in ("left", "up") else out

    def render(self, p: dict[str, Any], run: Run) -> None:
        units = run.units(True)
        x = run.t / p["period_s"]
        order = SWEEP_ORDERS[p["directions"]]
        direction = order[math.floor(x) % len(order)]
        f = x % 1.0
        lit_part = 1.0 - p["gap"]
        for un, pos in zip(units, self.position(units, direction)):
            lit = run.lit_of(un.fid)
            w = max(0.01, p["width"] * min(1.0, lit)) / 2  # lit narrows the band
            centre = -w + (f / lit_part) * (1 + 2 * w) if f < lit_part else None  # None: the dark gap
            d = abs(pos - centre) if centre is not None else w
            lv = 0.5 * (1 + math.cos(math.pi * d / w)) if d < w else 0.0
            if lit < 1.0:  # the rest of the rig black, not the background
                run.put(un, mix(BLACK, p["colour"], lv) if lv > 0 else run.black(un.fid, un.pixel))
            else:
                run.put(un, mix(p["background"], p["colour"], lv))
        run.flush()


class RandomFlash(Effect):
    name = "random_flash"
    label = "Random flash"
    help = ("Pulses of light through random bits of the rig, several at once, each fading out with a tail. "
            "On a pixel bar a flash is a few pixels; anything not flashing is the background (off by default).")
    per_pixel = True
    params = [
        Param("colour", "colour", "white"),
        Param("background", "colour", "off"),
        Param("rate_hz", "number", 6.0, lo=0.2, hi=25, label="flashes (/s)"),
        Param("count", "int", 1, lo=1, hi=8, help="flashes started at a time"),
        Param("tail_s", "number", 0.8, lo=0.05, hi=4, label="tail (s)", help="how long a flash takes to fade out"),
        Param("bit", "int", 3, lo=1, hi=64, help="pixels in one flash on a pixel bar"),
        Param("seed", "text", lambda ctx: ctx.what),
        COLOURS,
        Param("mixed", "bool", False, help="v8: each flash a random palette colour, never the light's last one"),
    ]

    def period(self, p: dict[str, Any]) -> float | None:
        return 1.0 / float(p["rate_hz"])

    def render(self, p: dict[str, Any], run: Run) -> None:
        units = run.units(True)
        fids = list(dict.fromkeys(un.fid for un in units))
        if not fids:
            return
        dt = 1.0 / p["rate_hz"]
        now = math.floor(run.t / dt)
        back = math.ceil(p["tail_s"] / dt) + 1
        lit: dict[tuple[str, int | None], float] = {}
        tint: dict[tuple[str, int | None], Colour] = {}
        mixed = p.get("mixed") and len(p.get("colours") or []) > 1
        for k in range(max(0, now - back), now + 1):
            age = run.t - k * dt
            if age < 0 or age > p["tail_s"]:
                continue
            lv = (1 - age / p["tail_s"]) ** 2  # bright at once, then a soft tail
            for j in range(p["count"]):
                rng = random.Random(seed(p["seed"], k, j))
                fid = fids[rng.randrange(len(fids))]
                col = _flash_colour(p, fids, k, j) if mixed else None
                n = run.pixels(fid)
                if n > 1:
                    b = min(p["bit"], n)
                    start = rng.randrange(n - b + 1)
                    keys: list[tuple[str, int | None]] = [(fid, i) for i in range(start, start + b)]
                else:
                    keys = [(fid, None)]
                for key in keys:
                    if lv >= lit.get(key, 0.0):
                        lit[key] = lv
                        if col is not None:
                            tint[key] = col
        for un in units:
            key = (un.fid, un.pixel) if (un.fid, un.pixel) in lit else (un.fid, None)
            lv = lit.get(key, 0.0)
            run.put(un, mix(p["background"], tint.get(key, p["colour"]), lv))
        run.flush()


def _flash_colour(p: dict[str, Any], fids: list[str], k: int, j: int, depth: int = 3) -> Colour:
    """v8 Random flash (mixed): a random palette colour, never the one that light's previous flash had
    (looked back a few flashes; enough to keep two in a row on one light apart)."""
    cols = p["colours"]
    rng = random.Random(seed(p["seed"], k, j))
    fid = fids[rng.randrange(len(fids))]
    ci = random.Random(seed(p["seed"], k, j, "mix")).randrange(len(cols))
    if depth > 0:
        for kk in range(k, k - 40, -1):
            for jj in range(p["count"] - 1 if kk == k else p["count"] - 1, -1, -1):
                if (kk, jj) >= (k, j):
                    continue
                if fids[random.Random(seed(p["seed"], kk, jj)).randrange(len(fids))] == fid:
                    prev = _flash_colour(p, fids, kk, jj, depth - 1)
                    if cols[ci] == prev:
                        ci = (ci + 1) % len(cols)
                    return cols[ci]
    return cols[ci]


RIDE = [Move, Palette, ColourFade, Split, Pulse, Twinkle, Comet, Bounce, Fill, Fire, Lightning, Police,
        KickPump, SnareHit, TomRoll, CymbalShimmer, FillBuild, VelocityColour, DirSweep, RandomFlash]
