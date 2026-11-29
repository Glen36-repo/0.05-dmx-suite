"""Matrix effects: drawn across the layout as one picture (mapping: spatial by default), so a wave
crosses the whole rig whatever order the lights are listed in, and each pixel of a bar is lit
where it really is. Lights missing from a smaller rig simply drop out of the picture."""

from __future__ import annotations

import math
from typing import Any

from .base import (
    BLACK,
    DIRECTIONS,
    MAPPINGS,
    WAVEFORMS,
    Effect,
    Param,
    Run,
    Unit,
    blend_dark,
    cycle,
    gapped,
    mix,
    pulse_colour,
    scale,
    wave,
    window,
    with_black,
)

SPATIAL = [
    Param("mapping", "choice", "spatial", choices=MAPPINGS,
          help="spatial: by where the lights are on the layout; order: as listed"),
    Param("direction", "choice", "angle", choices=DIRECTIONS),
    Param("angle", "angle", 0.0, help="degrees, 0 = left to right, 90 = top to bottom"),
    Param("groups_of", "int", 1, lo=1, hi=64, label="groups of"),
]


def _cycle(cols: list[dict[str, float]], pos: float) -> dict[str, float]:
    return cycle(cols, pos)


class LinearWave(Effect):
    name = "linear_wave"
    label = "Linear wave"
    help = "A wave of colour crosses the layout at any angle."
    per_pixel = True
    params = [
        Param("colour", "colour", "white"),
        Param("background", "colour", "off"),
        Param("period_s", "number", 2.0, lo=0.05, label="period (s)"),
        Param("count", "number", 1.0, lo=0.1, hi=16, help="waves across the layout at once"),
        Param("waveform", "choice", "sine", choices=WAVEFORMS),
        Param("width", "number", 0.5, lo=0.01, hi=1, help="lit part of each wave (square, pulse)"),
        *SPATIAL,
    ]

    lit_aware = True

    @staticmethod
    def peak(p: dict[str, Any]) -> float:
        """Where in a cycle the wave is brightest (the lit band's centre when lit < 1)."""
        return {"sine": 0.5, "triangle": 0.5, "saw": 0.875, "pulse": 0.0}.get(p["waveform"], p["width"] / 2)

    def render(self, p: dict[str, Any], run: Run) -> None:
        gate, pk = run.gating(), self.peak(p)
        for un in run.units(True):
            x = run.t / p["period_s"] - p["count"] * un.u
            c = mix(p["background"], p["colour"], wave(p["waveform"], x, p["width"]))
            if gate:  # lit: the band is `lit` of each cycle round the peak, the rest black
                g = window(x - pk, run.lit_of(un.fid), run.edge)
                c = scale(c, g) if g > 0 else run.black(un.fid, un.pixel)
            run.put(un, c)
        run.flush()


class Radial(Effect):
    name = "radial"
    label = "Radial"
    help = ("Distinct rings travel out from centre stage (or close in on it): narrow rings of palette colour on black, "
            "each ring the next colour. Lights are spread by their ranked distance from the centre, so a clustered rig "
            "still shows rings moving.")
    per_pixel = True
    lit_aware = True
    params = [
        Param("colours", "colours", min_items=1, help="each ring the next colour (the Autopilot's palette)"),
        Param("colour", "colour", "white", help="the ring colour when no colours are given"),
        Param("background", "colour", "off", help="between the rings (off = black)"),
        Param("period_s", "number", 1.0, lo=0.05, label="period (s)",
              help="a new ring every this long (2 beats at 120 BPM); follows the tempo and the speed fader"),
        Param("count", "number", 2.0, lo=0.1, hi=16, help="rings across the rig at once"),
        Param("waveform", "choice", "square", choices=WAVEFORMS),
        Param("width", "number", 0.25, lo=0.01, hi=1, help="ring width, share of the gap between rings"),
        Param("inward", "bool", False, help="close in towards the middle instead of spreading out"),
        Param("mapping", "choice", "spatial", choices=MAPPINGS, help="kept for older scenes (always by distance)"),
        Param("groups_of", "int", 1, lo=1, hi=64, label="groups of", help="kept for older scenes"),
    ]

    def __init__(self) -> None:
        self._ranks: dict[int, tuple[list[Unit], dict[int, float]]] = {}

    def parse(self, d: dict[str, Any], ctx: Any) -> dict[str, Any]:
        p = super().parse(d, ctx)
        p["direction"] = "out_centre" if p["inward"] else "centre_out"  # each unit's u, as before v10
        return p

    @staticmethod
    def ranked(units: list[Unit]) -> dict[int, float]:
        """Each unit's ranked distance from the centre (stage centrelines, else the middle), 0-1 by id(unit); equal
        distances (within 1 % of the farthest) share a rank."""
        xs, ys = [u.x for u in units], [u.y for u in units]
        u0 = units[0]
        cx = u0.cx if u0.cx is not None else (min(xs) + max(xs)) / 2
        cy = u0.cy if u0.cy is not None else (min(ys) + max(ys)) / 2
        d = sorted((math.hypot(u.x - cx, u.y - cy), id(u)) for u in units)
        tol = 0.01 * (d[-1][0] or 1.0)
        rank: dict[int, int] = {}
        g, start = 0, d[0][0]
        for dist, k in d:
            if dist - start > tol:
                g, start = g + 1, dist
            rank[k] = g
        top = g or 1
        return {k: r / top for k, r in rank.items()}

    def _rank(self, units: list[Unit]) -> dict[int, float]:
        r = self._ranks.get(id(units))
        if r is None or r[0] is not units:
            if len(self._ranks) > 16:
                self._ranks.clear()
            r = self._ranks[id(units)] = (units, self.ranked(units))
        return r[1]

    def render(self, p: dict[str, Any], run: Run) -> None:
        units = run.units(True)
        if not units:
            return
        rank = self._rank(units)
        cols = p.get("colours") or [p["colour"]]
        bg = p["background"]
        for un in units:
            u = rank[id(un)]
            x = run.t / p["period_s"] - p["count"] * (1 - u if p["inward"] else u)
            k = math.floor(x)
            lv = wave(p["waveform"], x - k, p["width"])
            lit = run.lit_of(un.fid)
            c = cols[k % len(cols)] if lit >= 1.0 else pulse_colour({**p, "colours": cols}, lit, k)
            if lv <= 0.0:
                run.put(un, dict(bg) if bg else BLACK)
            elif not c:
                run.put(un, run.black(un.fid, un.pixel))  # Darkness: this ring is black
            else:
                run.put(un, mix(bg, c, lv) if bg else (scale(c, lv) if lv < 1.0 else dict(c)))
        run.flush()


class Gradient(Effect):
    name = "gradient"
    label = "Gradient sweep"
    help = "A blend of colours laid across the layout, scrolling."
    per_pixel = True
    params = [
        Param("colours", "colours", min_items=2),
        Param("period_s", "number", 8.0, lo=0.05, label="period (s)", help="one scroll through the colours"),
        Param("count", "number", 1.0, lo=0.1, hi=16, help="times the colours repeat across the layout"),
        *SPATIAL,
    ]

    def check(self, p: dict[str, Any], ctx: Any) -> None:
        if "colours" not in p:
            from ..look import LookError

            raise LookError(f"{ctx.what}: gradient needs at least 2 colours")

    lit_aware = True

    def render(self, p: dict[str, Any], run: Run) -> None:
        cols, k = p["colours"], len(p["colours"])
        for un in run.units(True):
            pos = p["count"] * un.u - run.t / p["period_s"]
            lit = run.lit_of(un.fid)
            if lit >= 1.0:
                run.put(un, _cycle(cols, pos))
                continue
            seg = gapped(pos, k, lit)  # gaps of black between the colour segments
            run.put(un, run.black(un.fid, un.pixel) if seg is None
                    else mix(cols[seg[0]], cols[(seg[0] + 1) % k], seg[1]))
        run.flush()


class Bars(LinearWave):
    name = "bars"
    label = "Bars"
    help = "Hard-edged bands of colour moving across the layout."
    params = [prm if prm.key != "count" else Param("count", "number", 3.0, lo=0.1, hi=16, help="bands across the layout")
              for prm in LinearWave.params if prm.key != "waveform"]

    def parse(self, d: dict[str, Any], ctx: Any) -> dict[str, Any]:
        p = super().parse(d, ctx)
        p["waveform"] = "square"
        return p


class Noise(Effect):
    lit_aware = True
    name = "noise"
    label = "Noise / plasma"
    help = "Slowly drifting blobs of colour over the layout."
    per_pixel = True
    params = [
        Param("colours", "colours", min_items=2),
        Param("scale", "number", 1.5, lo=0.2, hi=8, help="bigger = smaller blobs"),
        Param("period_s", "number", 6.0, lo=0.2, label="period (s)", help="how fast it drifts"),
        *SPATIAL,
    ]

    def check(self, p: dict[str, Any], ctx: Any) -> None:
        if "colours" not in p:
            from ..look import LookError

            raise LookError(f"{ctx.what}: noise needs at least 2 colours")

    def render(self, p: dict[str, Any], run: Run) -> None:
        w = 2 * math.pi / p["period_s"]
        s = p["scale"] * 2 * math.pi
        t = run.t
        for un in run.units(True):
            x, y = un.x, un.y
            v = (math.sin(s * x + t * w) + math.sin(s * y * 1.3 - t * w * 0.8)
                 + math.sin(s * (x + y) * 0.7 + t * w * 0.6) + math.sin(s * math.hypot(x - 0.5, y - 0.5) * 1.6 - t * w))
            lit = run.lit_of(un.fid)
            pos = (v / 4 + 1) / 2 * 0.999
            if lit >= 1.0:
                run.put(un, _cycle(p["colours"], pos))
                continue
            c = blend_dark(with_black(p["colours"], lit), pos)  # v8: black blobs drift with the plasma
            run.put(un, c if c else run.black(un.fid, un.pixel))
        run.flush()


MATRIX = [LinearWave, Radial, Gradient, Bars, Noise]
