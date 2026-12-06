"""v8 Colour FX (items 4, 5, 7, 10): Rain, Stack, Random fill, Directional sweep (fill-style), Ripple, Sparkle
dark, Glitter, Aurora, Candle, Theatre chase, Alternate, Collide and Collide blend. v25: Bar mirror.

All take the palette (`colours`) and shape their own black under Darkness (lit_aware): a pulse lands on black
(`pulse_colour`), so black moves with the effect. "Down" and "across" are over the whole rig, by where each
light / pixel is on the layout grid (top of the grid = top; user decision 28/11), so a drop or a stack runs
over every light, lighting each pixel as it passes. Centre = the stage centrelines (Part A).
"""

from __future__ import annotations

import math
import random
from typing import Any

from .base import (
    BLACK,
    Colour,
    Effect,
    Param,
    Run,
    Unit,
    blend_dark,
    brightness,
    cycle,
    mix,
    pulse_colour,
    scale,
    seed,
    with_black,
)

WHITE: Colour = {"red": 1.0, "green": 1.0, "blue": 1.0}


def _cols() -> Param:
    return Param("colours", "colours", ["white"], min_items=1, help="the colours (the Autopilot's palette)")


def _seed() -> Param:
    return Param("seed", "text", lambda ctx: ctx.what)


def _beats() -> Param:  # not `beats`: that layer key turns into a period for every effect
    return Param("step_beats", "number", 1.0, lo=0.25, hi=16, label="beats a step", help="follows the tempo")


def frame(units: list[Unit]) -> tuple[dict[int, float], dict[int, float], float, float]:
    """Each unit's place over the whole rig: across 0 left -> 1 right, down 0 top -> 1 bottom (by id(unit)), and
    the stage centrelines on the same scale."""
    xs, ys = [u.x for u in units], [u.y for u in units]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    wx, wy = (x1 - x0) or 1.0, (y1 - y0) or 1.0
    acr = {id(u): (u.x - x0) / wx for u in units}
    dwn = {id(u): (u.y - y0) / wy for u in units}
    u0 = units[0]
    cx = (u0.cx - x0) / wx if u0.cx is not None else 0.5
    cy = (u0.cy - y0) / wy if u0.cy is not None else 0.5
    return acr, dwn, min(1.0, max(0.0, cx)), min(1.0, max(0.0, cy))


def light_mix(a: Colour, b: Colour) -> Colour:
    """Two colours mixed as light: add them, then scale so the brightest channel is full (red + blue = magenta)."""
    s = {k: a.get(k, 0.0) + b.get(k, 0.0) for k in set(a) | set(b)}
    top = max(s.values(), default=0.0)
    return {k: v / top for k, v in s.items()} if top > 0 else {}


def pick(p: dict[str, Any], run: Run, un: Unit, k: int, *key: Any) -> Colour:
    """Pulse k's colour: the next palette colour (offset by `key`); under Darkness it may land on black."""
    cols = p["colours"]
    lit = run.lit_of(un.fid)
    if lit >= 1.0:
        off = seed(p["seed"], *key) % len(cols) if key else 0
        return cols[(k + off) % len(cols)]
    return pulse_colour(p, lit, k, *key)


def out(run: Run, un: Unit, c: Colour | None, level: float = 1.0, dark: bool = False) -> None:
    """Write a unit: a colour at a level, or black (`dark`: black from Darkness, which a drum flash leaves)."""
    if c and level > 0.004:
        run.put(un, scale(c, min(1.0, level)) if level < 1.0 else c)
    elif dark:
        run.put(un, run.black(un.fid, un.pixel))
    else:
        run.put(un, BLACK)


class Rain(Effect):
    name = "rain"
    label = "Rain"
    help = "Drops fall down the whole rig at random, each with a fading tail, lighting every pixel they pass."
    per_pixel = True
    lit_aware = True
    params = [
        _cols(),
        Param("rate_hz", "number", 5.0, lo=0.2, hi=40, label="drops (/s)"),
        Param("fall_s", "number", 1.4, lo=0.2, hi=10, label="fall (s)", help="time to fall the height of the rig"),
        Param("speed_var", "number", 0.3, lo=0, hi=0.9, help="random speed difference between drops"),
        Param("tail", "number", 0.3, lo=0.02, hi=1, help="tail length, share of the rig's height"),
        Param("width", "number", 0.08, lo=0.01, hi=0.5, help="how wide a drop is, share of the rig's width"),
        _seed(),
    ]

    def period(self, p: dict[str, Any]) -> float | None:
        return float(p["fall_s"])

    def render(self, p: dict[str, Any], run: Run) -> None:
        units = run.units(True)
        if not units:
            return
        acr, dwn, _, _ = frame(units)
        cols = sorted(p["colours"], key=brightness, reverse=True)  # head brightest, tail through the palette
        dt = 1.0 / p["rate_hz"]
        k_now = math.floor(run.t / dt)
        back = math.ceil(p["fall_s"] * (1 + p["speed_var"]) * (1 + p["tail"]) / dt) + 1
        drops = []
        for k in range(k_now - back, k_now + 1):
            rng = random.Random(seed(p["seed"], k))
            fall = p["fall_s"] * (1 + p["speed_var"] * (2 * rng.random() - 1))
            drops.append((k, rng.random(), (run.t - k * dt) / fall))
        for un in units:
            lit = run.lit_of(un.fid)
            share = math.sqrt(lit) if lit < 1.0 else 1.0  # Darkness: shorter tails and fewer drops, half each
            tail = p["tail"] * share
            best, colour, dark = 0.0, None, False
            for k, x, head in drops:
                if head < 0 or abs(acr[id(un)] - x) > p["width"] / 2:
                    continue
                behind = head - dwn[id(un)]
                if 0 <= behind <= tail:
                    lv = 1 - behind / tail
                    c = cols[0] if lit >= 1.0 else pulse_colour({**p, "colours": cols[:1]}, share, k)
                    if not c:
                        dark = True
                        continue
                    if lv > best:
                        best, colour = lv, cycle(cols, behind / tail * 0.999) if len(cols) > 1 else c
            out(run, un, colour, best, dark)
        run.flush()


class Stack(Effect):
    name = "stack"
    label = "Stack"
    help = ("Blocks drop one at a time and pile up from the bottom until full, hold, then clear: each pixel bar along "
            "its own pixels (its own bottom, however it's mounted), the other lights one stack per layout column.")
    per_pixel = True
    lit_aware = True
    phase_shaped = True
    params = [
        _cols(),
        Param("fall", "number", lo=0.5, hi=64, label="fall (cells per beat)",
              help="how fast a block falls; not set: as fast as fills the stack in its drop time per block"),
        Param("drop_beats", "number", 0.5, lo=0.125, hi=8, label="drop (beats)",
              help="time per block for a full fill (blocks fall at one even speed); follows the tempo and speed fader"),
        Param("hold_beats", "number", 2.0, lo=0, hi=32, label="hold full (beats)"),
        Param("gap_beats", "number", 0.5, lo=0, hi=32, label="empty (beats)", help="empty after it clears"),
        Param("trail", "number", 0.0, lo=0, hi=1, label="trail",
              help="a short fade behind the falling block (0 = none): only the cell it just left"),
        # before v10 (kept so older scenes load): seconds instead of beats; `columns` is no longer used
        Param("drop_s", "number", lo=0.05, hi=5, label="drop (s)", help="older setting: drop time in seconds"),
        Param("hold_s", "number", lo=0, hi=30, label="hold full (s)", help="older setting: hold in seconds"),
        Param("columns", "int", lo=1, hi=16, help="older setting, not used (each bar / layout column is a stack)"),
        _seed(),
    ]

    def period(self, p: dict[str, Any]) -> float | None:
        from ..tempo import BEAT_S

        if p.get("fall"):
            return BEAT_S / float(p["fall"])
        return float(p.get("drop_s") or p["drop_beats"] * BEAT_S)

    @staticmethod
    def cell_time(p: dict[str, Any], n: int, frame_s: float = 0.0) -> float:
        """v20: the time a falling block spends in each cell. Blocks fall at one even speed (`fall` cells per beat,
        or, not set, the speed that fills `n` cells in `n` drops, as long as a full fill took before).
        v20.1: render passes frame_s 0 - the cycle comes from the settings and tempo only, never the measured
        frame time (it jitters every frame, which moved the whole pile); the 2-frame minimum is a fixed step
        size in `render` (MIN_CELL_S)."""
        from ..tempo import BEAT_S

        if p.get("fall"):
            cell = BEAT_S / float(p["fall"])
        else:
            drop = float(p.get("drop_s") or p["drop_beats"] * BEAT_S)
            cell = n * drop / (n * (n + 1) / 2)  # block k passes n - k cells (its own included): n(n+1)/2 in all
        return max(cell, 2.5 * frame_s)  # 2.5: a cell exactly 2 frames long can catch 1 frame if frames jitter

    @staticmethod
    def stacks(units: list[Unit], cells: dict[str, list[tuple[float, float]]]) -> list[tuple[str, list[Unit]]]:
        """Each pixel bar along its own pixels, bottom first; the other lights one stack per layout column (by x,
        to the half cell), bottom first by layout height."""
        from .barline import bar_lines, non_bar_units

        out = sorted(bar_lines(units, cells).items())
        columns: dict[float, list[tuple[Unit, float]]] = {}
        for un in non_bar_units(units):
            where = cells.get(un.fid)
            x, y = ((sum(c[0] for c in where) / len(where), sum(c[1] for c in where) / len(where)) if where
                    else (un.x, un.y))
            columns.setdefault(round(x * 2) / 2, []).append((un, y))
        for x in sorted(columns):
            members = sorted(columns[x], key=lambda pr: -pr[1])
            out.append((f"col:{x:g}", [un for un, _ in members]))
        return out

    MIN_CELL_S = 2.5 * 0.04  # v20.1: 2.5 frames at the 25 fps floor (effect s): fixed, never the measured frame time

    def render(self, p: dict[str, Any], run: Run) -> None:
        from ..tempo import BEAT_S

        units = run.units(True)
        if not units:
            return
        hold0 = float(p["hold_s"]) if p.get("hold_s") is not None else p["hold_beats"] * BEAT_S
        gap0 = p["gap_beats"] * BEAT_S
        trail = float(p.get("trail") or 0.0)
        cols = p["colours"]
        for key, members in self.stacks(units, run.cells):
            n = len(members)
            cell = self.cell_time(p, n)  # v20.1: from the settings only, never run.frame_s
            lit = min(run.lit_of(un.fid) for un in members)
            hold, gap = hold0, gap0
            fill = cell * n * (n + 1) / 2
            if lit < 1.0:  # Darkness: a shorter hold and a longer empty gap, so about `lit` of the time is lit
                hold = hold0 * lit
                on = fill * (n + 2) / (3 * n)  # how much of the stack is lit over a fill, at an even falling speed
                lit0, cyc0 = on + hold0, fill + hold0 + gap0
                gap = max(gap0, (on + hold) * cyc0 / (max(lit, 0.02) * lit0) - fill - hold)
            cyc = fill + hold + gap
            off = (seed(p["seed"], key) % 1000) / 1000 * cyc  # each stack out of step with the others
            k, tau = divmod(run.t + off, cyc)
            k = int(k)
            landed, falling, behind, frac = n, None, None, 0.0
            if tau < fill:  # block `landed` is on its way down: one cell every `cell`, from the top to its place
                steps = tau / cell
                landed = 0
                while landed < n and steps >= n - landed:  # block j passes n - j cells
                    steps -= n - landed
                    landed += 1
                if landed < n:
                    i = int(steps)
                    if cell < self.MIN_CELL_S:  # v20.1: jump whole cells, each step lit >= 2 frames (never a blink)
                        per = math.ceil(self.MIN_CELL_S / cell)
                        i = min(n - landed - 1, (i // per) * per)
                    falling = n - 1 - i
                    frac = steps - i
                    behind = falling + 1 if i > 0 else None
            for slot, un in enumerate(members):  # slot 0 = the bottom, the first to fill
                block, level = None, 1.0
                if tau < fill + hold:
                    if slot < landed:
                        block = slot
                    elif slot == falling:
                        block = landed
                    elif trail > 0 and slot == behind:  # the cell it just left, fading over one cell's time
                        block, level = landed, trail * (1.0 - frac)
                if block is None:
                    out(run, un, None)
                    continue
                c = cols[(k * n + block + seed(p["seed"], key, "c")) % len(cols)]
                out(run, un, c, level, dark=not c)
        run.flush()


class RandomFill(Effect):
    name = "random_fill"
    phase_shaped = True  # v20: a shape in time; a same-FX change with new timing cuts
    label = "Random fill"
    help = ("Lights or pixels pop on one at a time in random order until all are lit, then off in a new random order; "
            "one palette colour a fill, or mixed (a patchwork, never the same as the neighbour).")
    per_pixel = True
    lit_aware = True
    params = [
        _cols(),
        Param("mixed", "bool", False, help="each pop a random palette colour, never the same as its neighbour"),
        Param("scope", "choice", "segments", choices=("segments", "lights", "per_bar")),
        Param("fill_s", "number", 3.0, lo=0.2, hi=60, label="fill (s)", help="empty to full"),
        Param("hold_full_s", "number", 1.5, lo=0, hi=60, label="hold full (s)"),
        Param("hold_empty_s", "number", 0.5, lo=0, hi=60, label="hold empty (s)"),
        Param("pop", "choice", "instant", choices=("instant", "fade")),
        Param("unfill", "choice", "random", choices=("random", "all")),
        Param("pop_beats", "number", 0.0, lo=0, hi=16, help="one pop every this many beats (0 = by fill time)"),
        _seed(),
    ]

    def render(self, p: dict[str, Any], run: Run) -> None:
        from ..tempo import BEAT_S

        units = run.units(p["scope"] != "lights")
        if not units:
            return
        groups: dict[Any, list[Unit]] = {}
        for un in units:
            groups.setdefault(un.fid if p["scope"] == "per_bar" else "all", []).append(un)
        lit = min(run.lit_of(u.fid) for u in units)
        for g, members in groups.items():
            n = len(members)
            fill = n * p["pop_beats"] * BEAT_S if p["pop_beats"] else p["fill_s"]
            step = fill / n
            unfill = fill if p["unfill"] == "random" else step
            full_s, empty_s = p["hold_full_s"], p["hold_empty_s"]
            if lit < 1.0:  # Darkness: less time full, more empty, so the lit share is the Darkness
                lit_time = fill / 2 + full_s + unfill / 2
                cyc0 = fill + full_s + unfill + empty_s
                full_s *= lit
                lit_now = lit_time - p["hold_full_s"] + full_s
                cyc_now = lit_now * cyc0 / (max(lit, 0.02) * lit_time)
                empty_s = max(0.0, cyc_now - (fill + full_s + unfill))
            cyc = fill + full_s + unfill + empty_s
            k, tau = divmod(run.t, cyc)
            k = int(k)
            on_order = list(range(n))
            random.Random(seed(p["seed"], g, k, "on")).shuffle(on_order)
            off_order = list(range(n))
            random.Random(seed(p["seed"], g, k, "off")).shuffle(off_order)
            on_at = {i: r * step for r, i in enumerate(on_order)}
            off_at = {i: fill + full_s + (r * step if p["unfill"] == "random" else 0.0) for r, i in enumerate(off_order)}
            prev: int | None = None
            for i, un in enumerate(members):
                cols = p["colours"]
                if p["mixed"] and len(cols) > 1:  # a patchwork: never the same as the neighbour
                    ci = random.Random(seed(p["seed"], g, k, i)).randrange(len(cols))
                    if ci == prev:
                        ci = (ci + 1) % len(cols)
                    prev = ci
                    col = cols[ci]
                else:
                    col = cols[k % len(cols)]
                if not (on_at[i] <= tau < off_at[i]):
                    out(run, un, None)
                    continue
                lv = min(1.0, (tau - on_at[i]) / 0.25) if p["pop"] == "fade" else 1.0
                out(run, un, col, lv, dark=not col)
        run.flush()


DIRS = ("left_right", "right_left", "centre_out", "out_centre", "up", "down")
CYCLE = ("left_right", "right_left", "down", "up")  # v10: the default Cycle: L->R, R->L, top down, bottom up


def sweep_direction(p: dict[str, Any], k: int) -> str:
    """Sweep k's direction: the setting, or with Cycle the next one of `cycle` (in turn, or at random but never the
    same twice in a row). Random without state: even sweeps pick freely, odd ones avoid both neighbours."""
    if p["direction"] != "cycle":
        return str(p["direction"])
    dirs = list(p.get("cycle") or CYCLE)
    n = len(dirs)
    if p.get("order", "in_turn") == "in_turn" or n <= 2:  # with two directions the only way to never repeat
        return dirs[k % n]

    def free(j: int) -> int:
        return random.Random(seed(p["seed"], "dir", j)).randrange(n)

    if k % 2 == 0:
        return dirs[free(k)]
    left = [i for i in range(n) if i not in (free(k - 1), free(k + 1))]
    return dirs[left[random.Random(seed(p["seed"], "dir", k)).randrange(len(left))]]


class DirFill(Effect):
    name = "dir_fill"
    label = "Directional sweep"
    help = ("A colour sweeps across the rig and everything behind its edge stays lit; the next sweep brings the next "
            "palette colour over it. Left to right, right to left, centre out, out to centre, up or down (on pixel bars "
            "along each bar's own pixels), or Cycle: each sweep the next direction from a list.")
    per_pixel = True
    lit_aware = True
    params = [
        _cols(),
        Param("direction", "choice", "left_right", choices=(*DIRS, "cycle"),
              help="cycle: each sweep takes the next direction from the cycle list"),
        Param("cycle", "choices", CYCLE, choices=DIRS, label="cycle directions",
              help="the directions Cycle goes through, in this order"),
        Param("order", "choice", "in_turn", choices=("in_turn", "random"),
              help="Cycle: in turn, or random (never the same direction twice in a row)"),
        Param("sweep_s", "number", 1.5, lo=0.1, hi=30, label="sweep (s)"),
        Param("hold_s", "number", 1.0, lo=0, hi=30, label="hold (s)"),
        Param("clear", "choice", "over", choices=("over", "wipe", "back", "all"),
              help="over: the next colour wipes over (no black); wipe / back / all: clear to black first, in the "
                   "sweep's direction"),
        Param("edge", "choice", "hard", choices=("hard", "soft"),
              help="hard: a crisp edge; soft: the edge fades across about 15 % of the rig"),
        _seed(),
    ]

    def period(self, p: dict[str, Any]) -> float | None:
        return float(p["sweep_s"] + p["hold_s"])

    @staticmethod
    def _ramp(v: float, soft: float) -> float:
        """0-1 across a soft edge `soft` wide centred on v = 0."""
        return min(1.0, max(0.0, v / soft + 0.5))

    def render(self, p: dict[str, Any], run: Run) -> None:
        from .barline import along, bar_lines

        units = run.units(True)
        if not units:
            return
        acr, dwn, cx, cy = frame(units)
        up: dict[int, float] = {}  # pixel bars: 0 at the bar's own bottom -> 1 at its top
        for line in bar_lines(units, run.cells).values():
            up.update(along(line))
        clearing = p["clear"] != "over"
        cyc = p["sweep_s"] + p["hold_s"] + (p["sweep_s"] if clearing else 0.0)
        k, tau = divmod(run.t, cyc)
        k = int(k)
        d = sweep_direction(p, k)

        def pos(un: Unit) -> float:
            a, b = acr[id(un)], dwn[id(un)]
            if d in ("centre_out", "out_centre"):
                far = max(math.hypot(x - cx, y - cy) for x in (0, 1) for y in (0, 1)) or 1.0
                r = math.hypot(a - cx, b - cy) / far
                return r if d == "centre_out" else 1 - r
            if d in ("up", "down"):  # the rig's height; a pixel bar along its own pixels
                h = up[id(un)] if id(un) in up else 1 - b
                return h if d == "up" else 1 - h
            return a if d == "left_right" else 1 - a

        front = min(1.0, tau / p["sweep_s"])
        soft = SOFT_EDGE if p["edge"] == "soft" else 0.0
        if soft:  # v25: the whole soft edge crosses the rig, so nothing is left half-blended in the hold
            front = -soft / 2 + front * (1 + soft)
        for un in units:
            x = pos(un)
            new, old = pick(p, run, un, k), pick(p, run, un, k - 1)
            if not clearing:
                if soft:
                    f = self._ramp(front - x, soft)
                    c = new if f >= 1.0 else old if f <= 0.0 else mix(old or BLACK, new or BLACK, f)
                    out(run, un, c, dark=not c)  # black stays black (Darkness), never a dimmed colour
                else:
                    c = new if x <= front else old
                    out(run, un, c, dark=not c)
                continue
            if tau < p["sweep_s"] + p["hold_s"]:
                if soft:
                    f = self._ramp(front - x, soft)
                    out(run, un, new if f >= 1.0 else None if f <= 0.0 else mix(BLACK, new, f) if new else None,
                        dark=not new)
                else:
                    out(run, un, new if x <= front else None, dark=not new)
                continue
            g = (tau - p["sweep_s"] - p["hold_s"]) / p["sweep_s"]  # clearing, in this sweep's direction
            if soft and p["clear"] != "all":
                g = -soft / 2 + g * (1 + soft)
                keep = self._ramp(x - g if p["clear"] == "wipe" else (1 - g) - x, soft)
                out(run, un, new if keep >= 1.0 else None if keep <= 0.0 else mix(BLACK, new, keep) if new else None,
                    dark=not new)
                continue
            gone = {"wipe": x <= g, "back": x >= 1 - g, "all": True}[p["clear"]]
            out(run, un, None if gone else new, dark=not new)
        run.flush()


SOFT_EDGE = 0.15  # v25 Directional sweep soft edge: the share of the rig the edge fades across


class BarMirror(Effect):
    """v25: a pulse from the centre of each pixel bar out to both tips (bounce: and back), mirrored round each
    bar's own centre (pixel i = pixel n - 1 - i). Each pass the next palette colour under Darkness, which narrows
    the pulse (black, not dimming); `soft` / the look's fade soften its edges."""

    name = "bar_mirror"
    label = "Bar mirror"
    help = ("A pulse runs from the middle of each pixel bar out to both ends at once (bounce: out and back in), "
            "so every bar is mirrored round its own centre. Other lights see only the middle of the pulse.")
    per_pixel = True
    lit_aware = True
    phase_shaped = True  # a shape in time; a same-FX change with new timing cuts
    params = [
        Param("colour", "colour", "white"),
        Param("background", "colour", "off"),
        Param("period_s", "number", 2.5, lo=0.1, label="pass (s)", help="centre to the tips (bounce: and back)"),
        Param("width", "number", 0.3, lo=0.02, hi=1, help="the pulse, as a share of half a bar"),
        Param("bounce", "bool", False, help="tips back to the centre too (otherwise each pass starts at the centre)"),
        Param("soft", "number", 0.0, lo=0, hi=1, help="0 = crisp edges, 1 = soft (the look's fade softens them too)"),
        Param("colours", "colours", min_items=1, help="Darkness: each pass a colour of these (the palette) or black"),
        _seed(),
    ]

    def render(self, p: dict[str, Any], run: Run) -> None:
        x = run.t / p["period_s"]
        k = math.floor(x)
        f = x - k
        if p["bounce"]:
            f = 1 - abs(1 - 2 * ((x / 2) % 1.0))  # centre -> tips -> centre over two passes
            k = math.floor(x / 2)
        soft = max(float(p.get("soft") or 0.0), run.edge)
        for un in run.units(True):
            n = run.pixels(un.fid)
            mid = (n - 1) / 2 if n > 1 else 0.0
            d = abs((un.pixel or 0) - mid) / mid if mid > 0 else 0.0  # 0 at the bar's centre, 1 at both tips
            lit = run.lit_of(un.fid)
            half = p["width"] * min(1.0, lit) / 2  # Darkness narrows the pulse
            pos = -half + f * (1 + 2 * half)
            dd = abs(d - pos)
            e = soft * half
            lv = (min(1.0, max(0.0, (half - dd) / e + 0.5)) if e > 1e-9 else float(dd <= half)) if half > 0 else 0.0
            if lit >= 1.0:
                run.put(un, mix(p["background"], p["colour"], lv))
                continue
            c = pulse_colour(p, lit, k)
            run.put(un, mix(BLACK, c, lv) if c and lv > 0 else run.black(un.fid, un.pixel))
        run.flush()


def spacing(units: list[Unit]) -> float:
    """The typical gap between lights (median over lights of the nearest other light's nearest unit), in the units'
    own x / y (true aspect). 0 with one light."""
    by: dict[str, list[Unit]] = {}
    for un in units:
        by.setdefault(un.fid, []).append(un)
    if len(by) < 2:
        return 0.0
    near = []
    for fid, mine in by.items():
        others = [o for o in units if o.fid != fid]
        near.append(min(math.hypot(a.x - b.x, a.y - b.y) for a in mine for b in others))
    near.sort()
    return near[len(near) // 2]


class Ripple(Effect):
    name = "ripple"
    label = "Ripple"
    help = ("Rings of colour spread from a random light (or pixel) as true circles until they reach the farthest light, "
            "full brightness until the last part of the spread, then fade; new ones keep coming.")
    per_pixel = True
    lit_aware = True
    params = [
        _cols(),
        Param("rate_hz", "number", 0.8, lo=0.05, hi=10, label="rings (/s)", help="follows the speed fader"),
        Param("ring_s", "number", 2.0, lo=0.2, hi=20, label="ring (s)",
              help="ring speed: time to reach the farthest light; follows the speed fader"),
        Param("width", "number", 0.12, lo=0.02, hi=0.6,
              help="ring width, share of the rig (never narrower than the gap between lights)"),
        _seed(),
    ]
    FADE = 0.3  # the last share of a ring's spread it fades over

    def period(self, p: dict[str, Any]) -> float | None:
        return float(p["ring_s"])

    def __init__(self) -> None:
        self._gaps: dict[int, tuple[list[Unit], float]] = {}

    def gap(self, units: list[Unit]) -> float:
        """spacing(units), worked out once per units list (a player keeps one list per layer)."""
        g = self._gaps.get(id(units))
        if g is None or g[0] is not units:
            if len(self._gaps) > 16:
                self._gaps.clear()
            g = self._gaps[id(units)] = (units, spacing(units))
        return g[1]

    def render(self, p: dict[str, Any], run: Run) -> None:
        units = run.units(True)
        if not units:
            return
        w = max(p["width"], self.gap(units))
        half, soft = w / 2, w / 4
        dt = 1.0 / p["rate_hz"]
        k_now = math.floor(run.t / dt)
        rings = []
        for k in range(k_now - math.ceil(p["ring_s"] / dt) - 1, k_now + 1):
            age = (run.t - k * dt) / p["ring_s"]
            if 0 <= age <= 1:
                st = units[random.Random(seed(p["seed"], k)).randrange(len(units))]  # starts on a light / pixel
                far = max(math.hypot(u.x - st.x, u.y - st.y) for u in units)
                fade = 1.0 if age < 1 - self.FADE else max(0.0, (1 - age) / self.FADE)
                rings.append((k, st.x, st.y, age * (far + half), fade))  # the trailing edge passes the farthest at the end
        for un in units:
            best, colour, dark = 0.0, None, False
            for k, sx, sy, r, fade in rings:
                e = abs(math.hypot(un.x - sx, un.y - sy) - r)
                lv = (1.0 if e <= half else max(0.0, 1 - (e - half) / soft)) * fade
                if lv > best:
                    c = pick(p, run, un, k)
                    if not c:
                        dark = True
                        continue
                    best, colour = lv, c
            out(run, un, colour, best, dark)
        run.flush()


class SparkleDark(Effect):
    name = "sparkle_dark"
    label = "Sparkle dark"
    help = "Everything lit in the palette while random lights or pixels blink off (more and longer with Darkness)."
    per_pixel = True
    lit_aware = True
    params = [
        _cols(),
        Param("density", "number", 0.12, lo=0, hi=0.9, help="share blinking off at once"),
        Param("rate_hz", "number", 6.0, lo=0.5, hi=25, label="rate (Hz)"),
        Param("drift_s", "number", 12.0, lo=1, hi=120, label="colour drift (s)"),
        _seed(),
    ]

    def render(self, p: dict[str, Any], run: Run) -> None:
        slot = math.floor(run.t * p["rate_hz"])
        for un in run.units(True):
            lit = run.lit_of(un.fid)
            long = 1 + round(2 * (1 - lit)) if lit < 1.0 else 1  # Darkness: longer blink-offs ...
            q = max(p["density"], 1 - lit ** (1 / long)) if lit < 1.0 else p["density"]  # ... and more of them
            off = any(random.Random(seed(p["seed"], un.fid, un.pixel, slot - j)).random() < q for j in range(long))
            if off:
                out(run, un, None, dark=lit < 1.0)
                continue
            out(run, un, cycle(p["colours"], run.t / p["drift_s"] + un.u))
        run.flush()


class Glitter(Effect):
    name = "glitter"
    label = "Glitter"
    help = "A slow-drifting palette base with quick white sparkles on top."
    per_pixel = True
    lit_aware = True
    params = [
        _cols(),
        Param("drift_s", "number", 10.0, lo=1, hi=120, label="drift (s)"),
        Param("density", "number", 0.06, lo=0, hi=0.5, help="sparkles at once"),
        Param("rate_hz", "number", 12.0, lo=1, hi=25, label="sparkle rate (Hz)"),
        _seed(),
    ]

    def render(self, p: dict[str, Any], run: Run) -> None:
        slot = math.floor(run.t * p["rate_hz"])
        for un in run.units(True):
            lit = run.lit_of(un.fid)
            pos = run.t / p["drift_s"] + un.u * 0.5
            base = cycle(p["colours"], pos) if lit >= 1.0 else blend_dark(with_black(p["colours"], lit), pos)
            if not base:
                out(run, un, None, dark=True)
                continue
            # v10: white-only sparkles never land on the kick light (rule 3 lights, kicklight.py)
            spark = un.fid not in run.exempt and random.Random(seed(p["seed"], un.fid, un.pixel, slot)).random() < p["density"]
            out(run, un, WHITE if spark else scale(base, 0.75))
        run.flush()


class Aurora(Effect):
    name = "aurora"
    label = "Aurora / ocean"
    help = "Slow overlapping curtains of palette colour drifting across the rig."
    per_pixel = True
    lit_aware = True
    params = [
        _cols(),
        Param("period_s", "number", 20.0, lo=2, hi=240, label="drift (s)"),
        Param("scale", "number", 1.2, lo=0.2, hi=6, help="bigger = narrower curtains"),
    ]

    def render(self, p: dict[str, Any], run: Run) -> None:
        units = run.units(True)
        if not units:
            return
        acr, dwn, _, _ = frame(units)
        w = 2 * math.pi * run.t / p["period_s"]
        s = p["scale"] * 2 * math.pi
        for un in units:
            x, y = acr[id(un)], dwn[id(un)]
            v = (math.sin(s * x + w) + math.sin(s * 0.6 * x - w * 0.7 + 1.3) + 0.5 * math.sin(s * 0.3 * y + w * 0.4)) / 2.5
            pos = (v + 1) / 2 * 0.999
            lv = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(s * 0.8 * x - w * 1.3 + 2.0))  # curtains swell and fade
            lit = run.lit_of(un.fid)
            c = cycle(p["colours"], pos)
            if lit < 1.0 and ((x * p["scale"] * 0.5 - run.t / p["period_s"] * 1.3) % 1.0) >= lit:
                out(run, un, None, dark=True)  # Darkness: dark curtains drifting across
                continue
            out(run, un, c, lv)
        run.flush()


class Candle(Effect):
    name = "candle"
    label = "Candle"
    help = "A gentle, independent flicker per light in the palette's colours."
    lit_aware = True
    params = [
        _cols(),
        Param("rate_hz", "number", 3.0, lo=0.2, hi=12, label="flicker (Hz)"),
        Param("depth", "number", 0.35, lo=0, hi=0.9, help="how much it flickers"),
        _seed(),
    ]

    def render(self, p: dict[str, Any], run: Run) -> None:
        for un in run.units(False):
            x = run.t * p["rate_hz"] + (seed(p["seed"], un.fid) % 1000) / 100

            def at(i: int) -> float:
                return random.Random(seed(p["seed"], un.fid, i)).random()

            i = math.floor(x)
            v = at(i) + (at(i + 1) - at(i)) * (x - i)
            k = math.floor(run.t / 4 + (seed(p["seed"], un.fid, "k") % 100) / 100)  # a slow change of colour
            c = pick(p, run, un, k, un.fid)
            out(run, un, c, 1 - p["depth"] * v, dark=not c)
        run.flush()


class TheatreChase(Effect):
    name = "theatre_chase"
    label = "Theatre chase"
    help = "Marquee lights: one on, two off, crawling along the rig on the beat, in palette colours."
    per_pixel = True
    lit_aware = True
    params = [_cols(), _beats(), Param("spacing", "int", 3, lo=2, hi=8, help="one on in this many"), _seed()]

    def render(self, p: dict[str, Any], run: Run) -> None:
        from ..tempo import BEAT_S

        units = run.units(True)
        if not units:
            return
        acr, dwn, _, _ = frame(units)
        order = sorted(units, key=lambda u: (round(acr[id(u)], 4), round(dwn[id(u)], 4)))  # along the rig
        step = math.floor(run.t / (p["step_beats"] * BEAT_S))
        n = p["spacing"]
        for i, un in enumerate(order):
            if (i - step) % n:
                out(run, un, None)
                continue
            c = pick(p, run, un, step // n, i // n)  # each time this light comes round: the next colour
            out(run, un, c, dark=not c)
        run.flush()


class Alternate(Effect):
    name = "alternate"
    label = "Alternate"
    help = "Odd and even lights swap between two palette colours on the beat; the pair moves on every 8 beats."
    lit_aware = True
    params = [_cols(), _beats(), Param("pair_beats", "int", 8, lo=1, hi=64, help="beats before the next pair"), _seed()]

    def render(self, p: dict[str, Any], run: Run) -> None:
        from ..tempo import BEAT_S

        b = math.floor(run.t / (p["step_beats"] * BEAT_S))
        pair = b // p["pair_beats"]
        cols = p["colours"]
        for un in run.units(False):
            first = (un.index + b) % 2 == 0
            k = 2 * pair + (0 if first else 1)
            lit = run.lit_of(un.fid)
            c = cols[k % len(cols)] if lit >= 1.0 else pulse_colour({**p, "colours": [cols[k % len(cols)]]}, lit, b,
                                                                     un.fid)  # Darkness: some beats land on black
            out(run, un, c, dark=not c)
        run.flush()


class Collide(Effect):
    name = "collide"
    label = "Collide"
    help = ("Two palette colours run in from opposite ends of the rig (top and bottom, or left and right), meet at the "
            "centreline and pull back; or, blended, run through each other and mix as light where they overlap.")
    per_pixel = True
    lit_aware = True
    params = [
        _cols(),
        Param("axis", "choice", "vertical", choices=("vertical", "horizontal")),
        Param("through", "bool", False, help="pass through each other, mixing as light (Collide blend)"),
        Param("period_s", "number", 4.0, lo=0.4, hi=60, label="period (s)"),
        _seed(),
    ]

    def render(self, p: dict[str, Any], run: Run) -> None:
        units = run.units(True)
        if not units:
            return
        acr, dwn, cx, cy = frame(units)
        vert = p["axis"] == "vertical"
        mid = cy if vert else cx
        k, ph = divmod(run.t / p["period_s"], 1.0)
        k = int(k)
        go = min(1.0, ph / 0.4) if ph < 0.6 else max(0.0, 1 - (ph - 0.6) / 0.4)  # in, hold, back
        cols = p["colours"]
        for un in units:
            x = dwn[id(un)] if vert else acr[id(un)]
            a = pick(p, run, un, k, "a")
            b = pick(p, run, un, k, "b")
            if len(cols) > 1 and run.lit_of(un.fid) >= 1.0:
                a, b = cols[(2 * k) % len(cols)], cols[(2 * k + 1) % len(cols)]
            if not p["through"]:  # hard meet at the centreline
                if x <= mid:
                    on, c = x <= go * mid, a
                else:
                    on, c = x >= 1 - go * (1 - mid), b
                out(run, un, c if on else None, dark=on and not c)
                continue
            edge = 0.08
            fa = min(1.0, max(0.0, (go * (1 + edge) - x) / edge))  # a from the start, all the way across
            fb = min(1.0, max(0.0, (x - (1 - go * (1 + edge))) / edge))  # b from the end
            ca = scale(a, fa) if a else {}
            cb = scale(b, fb) if b else {}
            if fa > 0 and fb > 0:
                c = light_mix(ca, cb)
            else:
                c = ca if fa > 0 else cb
            out(run, un, c, dark=(fa > 0 and not a) or (fb > 0 and not b))
        run.flush()


V8COLOUR = [Rain, Stack, RandomFill, DirFill, Ripple, SparkleDark, Glitter, Aurora, Candle, TheatreChase, Alternate,
            Collide, BarMirror]
