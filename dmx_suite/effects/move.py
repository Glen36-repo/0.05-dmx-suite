"""v8 point-based Move FX (item 15): Position (hold on saved points) and Point tour (move between them).

Both use the rig's saved head points (the Heads page crosshairs), resolved per head through
Palettes.position, for any number of moving heads. Head limits and exclusion zones still apply at output
(rule 8). A point this rig doesn't have is skipped with a warning; with none left the bank item can't run on
this rig (fxbanks.can_run).
"""

from __future__ import annotations

import math
import random
from typing import Any

from .base import Effect, Param, ParseCtx, Run, Unit, known_points, seed

KINDS = ("position", "tour")
ORDERS = ("in_order", "ping_pong", "random")
HEAD_MODES = ("together", "offset", "mirrored", "per_head")
PAIRS = (("_l", "_r"), ("_left", "_right"))


def partner(name: str, names: set[str]) -> str:
    """The other side's point for a mirrored tour: kit_l <-> kit_r, stage_left <-> stage_right; else itself."""
    for a, b in PAIRS:
        for x, y in ((a, b), (b, a)):
            if name.endswith(x) and name[: -len(x)] + y in names:
                return name[: -len(x)] + y
    return name


def step_index(k: int, n: int, order: str, rnd_seed: str) -> int:
    """Which of n points step k (0, 1, 2 ...) is at. Random: shuffled rounds, never the same point twice in a row."""
    if n <= 1:
        return 0
    if order == "ping_pong":
        m = k % (2 * n - 2)
        return m if m < n else 2 * n - 2 - m

    if order == "random":
        def perm(b: int) -> list[int]:
            p = list(range(n))
            random.Random(seed(rnd_seed, "tour", b)).shuffle(p)
            return p

        b, i = divmod(k, n)
        cur = perm(b)
        if b > 0 and cur[0] == perm(b - 1)[-1]:  # no repeat across rounds
            cur[0], cur[1] = cur[1], cur[0]
        return cur[i]
    return k % n


def _ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 0.5 - 0.5 * math.cos(math.pi * x)


class MovePoints(Effect):
    name = "move_points"
    label = "Position / Point tour"
    help = ("Moving heads on saved points: Position holds them on a point (or a point per head), with optional drift; "
            "Point tour moves them round a list of points (hold, travel, dark while travelling, several head modes).")
    movement = True
    params = [
        Param("kind", "choice", "position", choices=KINDS),
        Param("point", "point", help="Position: the point for every head (default: the kit)"),
        Param("points", "points", help="Point tour: the points, in order (default: every saved point)"),
        Param("head_points", "head_points", help="a point (Position) or a list (Point tour, per head) for each head"),
        Param("drift_size", "number", 0.0, lo=0, hi=0.2, label="drift", help="Position: small slow movement round the point"),
        Param("drift_s", "number", 8.0, lo=1, hi=120, label="drift (s)"),
        Param("order", "choice", "in_order", choices=ORDERS),
        Param("hold_s", "number", 4.0, lo=0, hi=600, label="hold (s)"),
        Param("hold_beats", "number", 0.0, lo=0, hi=64, label="hold (beats)", help="with a tempo: beats instead of seconds"),
        Param("travel_s", "number", 1.5, lo=0, hi=60, label="travel (s)", help="eased in and out"),
        Param("dark_travel", "bool", False, label="dark while travelling"),
        Param("heads_mode", "choice", "together", choices=HEAD_MODES, label="heads",
              help="together, offset (each a step behind), mirrored (left / right partner points), per head"),
        Param("stagger_s", "number", 0.0, lo=0, hi=10, label="stagger (s)", help="heads start their moves this far apart"),
        Param("seed", "text", lambda ctx: ctx.what),
    ]

    def check(self, p: dict[str, Any], ctx: ParseCtx) -> None:
        from .ride import _role_points

        names: list[str] = []
        if p.get("point"):
            names.append(p["point"])
        names += list(p.get("points") or [])
        for pts in (p.get("head_points") or {}).values():
            names += pts
        known = set(known_points(ctx, list(dict.fromkeys(names)), ctx.what))
        if p["kind"] == "tour" and not p.get("points") and not p.get("head_points"):
            known |= set(ctx.pal.positions)  # every saved point, in name order
            p["points"] = sorted(ctx.pal.positions)
        if p["heads_mode"] == "mirrored":  # the other side's partner points come too
            known |= {partner(n, set(ctx.pal.positions)) for n in known}
        p["_pos"] = {n: ctx.pal.positions_for(n, ctx.targets, ctx.what) for n in sorted(known)}
        p["_kit"] = _role_points(ctx, {}, ("kit",))["kit"]
        p["points"] = [n for n in p.get("points") or [] if n in known]
        p["head_points"] = {h: [n for n in pts if n in known] for h, pts in (p.get("head_points") or {}).items()}
        if p.get("point") not in known:
            p["point"] = None

    def _at(self, p: dict[str, Any], name: str | None, fid: str) -> tuple[float, float] | None:
        return p["_pos"].get(name or "", {}).get(fid) if name else None

    def render(self, p: dict[str, Any], run: Run) -> None:
        from .ride import _right_side

        units = run.units(False)
        right = _right_side(units)
        for i, un in enumerate(units):
            aim = self._position(p, run, un) if p["kind"] == "position" else self._tour(p, run, un, i, un.fid in right)
            if aim is not None:
                run.aim(un, *aim)

    def _position(self, p: dict[str, Any], run: Run, un: Unit) -> tuple[float, float] | None:
        own = (p["head_points"].get(un.fid) or [None])[0]
        at = self._at(p, own, un.fid) or self._at(p, p["point"], un.fid) or p["_kit"].get(un.fid)
        if at is None:
            return None
        d = p["drift_size"]
        if d:
            a = 2 * math.pi * run.t / p["drift_s"]
            off = (seed(p["seed"], un.fid) % 1000) / 1000 * 6.28
            at = (at[0] + d * math.sin(a + off), at[1] + d * 0.7 * math.cos(0.7 * a + off))
        return at

    def _tour(self, p: dict[str, Any], run: Run, un: Unit, i: int, right: bool) -> tuple[float, float] | None:
        from ..tempo import BEAT_S

        mode = p["heads_mode"]
        lst = p["head_points"].get(un.fid) if mode == "per_head" else None
        lst = [n for n in (lst or p["points"]) if self._at(p, n, un.fid) is not None]  # points this head has
        if not lst:
            return None
        hold = p["hold_beats"] * BEAT_S if p["hold_beats"] else p["hold_s"]
        step = max(0.05, hold + p["travel_s"])
        t = run.t - p["stagger_s"] * i
        k = max(0, math.floor(t / step))
        if mode == "offset":
            k += i  # each head a step behind the one before
        n = len(lst)
        name = lst[step_index(k, n, p["order"], p["seed"])]
        prev = lst[step_index(k - 1, n, p["order"], p["seed"])] if k > 0 else name
        if mode == "mirrored" and right:
            names = set(p["_pos"])
            name, prev = partner(name, names), partner(prev, names)
        cur, was = self._at(p, name, un.fid), self._at(p, prev, un.fid) or self._at(p, name, un.fid)
        if cur is None or was is None:
            return None
        into = t - math.floor(t / step) * step if t >= 0 else step
        if p["travel_s"] and into < p["travel_s"] and k > 0:
            if p["dark_travel"]:
                run.dark.add(un.fid)  # travelling between points with the light off
            e = _ease(into / p["travel_s"])
            return was[0] + (cur[0] - was[0]) * e, was[1] + (cur[1] - was[1]) * e
        return cur


MOVE = [MovePoints]
