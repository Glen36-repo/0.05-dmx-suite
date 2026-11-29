"""PAR Colour FX (v12 item 2): the old-school tungsten PAR64 rig - gelled colours, whole-fixture looks, on the
beat. Whole fixture only: a pixel bar takes one colour on every pixel (it reads as a PAR batten). The bank items
play them with `filament` on (fast-ish rise, slow fall), so steps fade like lamps; Darkness puts whole lights out.
"""

from __future__ import annotations

import math
from typing import Any

from ..tempo import BEAT_S
from .base import Effect, Param, Run, Unit, static_on
from .v8colour import _cols, _seed


def _step(run: Run, beats: float) -> int:
    return math.floor(run.t / (max(0.25, beats) * BEAT_S))


def _lights(run: Run) -> list[Unit]:
    """One unit per light (never per pixel), across the rig left to right, then front to back."""
    return sorted(run.units(False), key=lambda u: (round(u.x, 4), -round(u.y, 4), u.index))


def _put(run: Run, un: Unit, c: dict[str, float] | None, k: int, i: int) -> None:
    """The whole light at once; under Darkness a regular share of the lights is out, moving with the steps."""
    if c is None:
        run.set_colour(un.fid, {})
        return
    lit = run.lit_of(un.fid)
    if lit < 1.0 and not static_on(i, lit, k):
        run.set_colour(un.fid, run.black(un.fid))
        return
    run.set_colour(un.fid, c)


class ParChase(Effect):
    name = "par_chase"
    label = "PAR chase"
    help = ("Classic light-desk chase on a PAR rig: each light steps through the palette on the beat, whole fixtures "
            "only (a pixel bar is one colour). Patterns: all together, left / right alternate, odd / even, or round "
            "the rig.")
    lit_aware = True
    params = [
        _cols(),
        Param("step_beats", "number", 2.0, lo=0.25, hi=16, label="beats a step",
              help="1, 2 or 4 usually; follows the tempo and the speed fader"),
        Param("pattern", "choice", "round", choices=("together", "alternate", "odd_even", "round"),
              help="together: every light the same; alternate: left and right a step apart; odd_even: neighbours a "
                   "step apart; round: each light a step on from the one before"),
        Param("spread", "int", 1, lo=1, hi=8, help="round: how many lights share a colour step"),
        _seed(),
    ]

    def period(self, p: dict[str, Any]) -> float | None:  # one step (palette cycling, crossfades)
        return float(p.get("step_beats", 2)) * BEAT_S * max(1, len(p.get("colours") or [1]))

    def render(self, p: dict[str, Any], run: Run) -> None:
        cols = p["colours"]
        if not cols:
            return
        k = _step(run, float(p["step_beats"]))
        for i, un in enumerate(_lights(run)):
            pat = p["pattern"]
            off = (0 if pat == "together" else (0 if un.x < (un.cx if un.cx is not None else 0.5) else 1) if pat == "alternate"
                   else i % 2 if pat == "odd_even" else i // max(1, int(p["spread"])))
            _put(run, un, cols[(k + off) % len(cols)], k, i)


def groups(units: list[Unit]) -> list[list[Unit]]:
    """PAR bump groups: back (rear third of the layout), centre (within 15 % of the centreline), left, right.
    Empty groups are left out."""
    if not units:
        return []
    ys = [u.y for u in units]
    lo, hi = min(ys), max(ys)
    back_line = lo + (hi - lo) / 3 if hi - lo > 0.2 else -1.0  # a flat rig has no back row
    back = [u for u in units if u.y < back_line]
    rest = [u for u in units if u not in back]
    centre = [u for u in rest if abs(u.x - (u.cx if u.cx is not None else 0.5)) <= 0.15]
    left = [u for u in rest if u not in centre and u.x < (u.cx if u.cx is not None else 0.5)]
    right = [u for u in rest if u not in centre and u not in left]
    return [g for g in (left, right, centre, back) if g]


class ParBump(Effect):
    name = "par_bump"
    label = "PAR bump"
    help = ("80s desk bump buttons: a group of lights (left, right, centre, back) slams on in a palette colour on the "
            "beat, then decays with the lamps' fall; the next group and colour on the next step. Whole fixtures.")
    lit_aware = True
    params = [
        _cols(),
        Param("step_beats", "number", 1.0, lo=0.25, hi=16, label="beats a step",
              help="1, 2 or 4 usually; follows the tempo and the speed fader"),
        Param("hold", "number", 0.25, lo=0.05, hi=1.0, help="share of a step the group is on before it decays"),
        _seed(),
    ]

    def period(self, p: dict[str, Any]) -> float | None:
        return float(p.get("step_beats", 1)) * BEAT_S * 4

    def render(self, p: dict[str, Any], run: Run) -> None:
        cols = p["colours"]
        units = _lights(run)
        gs = groups(units)
        if not cols or not gs:
            return
        beats = float(p["step_beats"])
        x = run.t / (max(0.25, beats) * BEAT_S)
        k = math.floor(x)
        on = (x - k) < float(p["hold"])
        g = gs[k % len(gs)]
        c = cols[k % len(cols)]
        for i, un in enumerate(units):
            _put(run, un, c if on and un in g else None, k, i)


PAR = [ParChase, ParBump]
