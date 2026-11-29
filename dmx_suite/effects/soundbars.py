"""Sound bars (v10 item 11): the rig looks like a jumping graphic-EQ meter.

- Each pixel bar is one band; bands run left -> right on the layout = low -> high. A bar's cells light from its
  own bottom (barline.py: its own line, whatever way it's mounted; open item 5) up to the band's level; cells
  above the level are fully off (no background glow, rule 4). Direction: from bottom, from top or centre out.
- The level jumps up on a hit and falls back cell by cell (decay); peak hold keeps the top cell lit for a moment,
  then it drops.
- Drive (no audio input): drum hits from the drum inputs - kick -> low bands, snare / toms -> mid, hats / cymbals
  -> high (DRUM_BANDS, a fixed table that can become per kit later; open item 6), velocity = jump height. With no
  drum hits lately: a random level each beat (follows the tempo) with a small wobble between beats. With no tempo
  either: free-running random.
- Colour: a gradient across the bands from the palette (e.g. cyan -> blue -> purple -> magenta), or up each bar
  (the classic green -> yellow -> red meter, in palette order).
- Lights that aren't bars (pars, heads) are one cell: brightness steps with the nearest band's level, colour from
  the gradient; or left out (`others: off`).
- Colour only; it goes through Darkness, the output curve, MASTER and head limits like any other FX.

Stateless: every frame is worked out from the effect time, the clock and the recent hits, so it carries its
clock through Autopilot changes like the rest (v10 item 12).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from .barline import bar_lines, non_bar_units
from .base import BLACK, Colour, Effect, Param, Run, Unit, mix, scale, seed

# drum role -> the share of the bands it drives (low 0 .. high 1)
DRUM_BANDS: dict[str, tuple[float, float]] = {
    "kick": (0.0, 0.34),
    "snare": (0.33, 0.67),
    "tom": (0.33, 0.67),
    "hat": (0.66, 1.0),
    "cymbal": (0.66, 1.0),
}
DRUMS_RECENT_S = 4.0  # drum hits in the last few seconds: driven by the drums
FREE_BEAT_S = 0.45  # free-running: a new random level this often
tempo_known: Callable[[], bool] = lambda: False  # noqa: E731 - set by the app (is there a tempo?)


def _bus(run: Run) -> Any:
    from ..drums import BUS

    return getattr(run, "bus", None) or BUS


def _rand(*key: Any) -> float:
    return (seed(*key) % 10007) / 10006


def gradient(cols: list[Colour], f: float) -> Colour:
    """The palette as a smooth gradient, f 0-1."""
    if len(cols) == 1:
        return dict(cols[0])
    f = min(1.0, max(0.0, f)) * (len(cols) - 1)
    i = min(len(cols) - 2, int(f))
    return mix(cols[i], cols[i + 1], f - i)


class SoundBars(Effect):
    name = "sound_bars"
    label = "Sound bars"
    help = ("A jumping graphic-EQ meter: each pixel bar is a band (left = low, right = high) lit from its bottom to its "
            "level; drum hits jump the bands (kick low, snare / toms mid, hats / cymbals high), else it moves with the "
            "tempo. Colour from the palette across the bands or up each bar.")
    per_pixel = True
    lit_aware = True  # Darkness: whole bands go black for a moment at random (patchy, not a dimmer)
    params = [
        Param("colours", "colours", ["white"], min_items=1, help="the palette (e.g. green, yellow, red)"),
        Param("direction", "choice", "bottom", choices=("bottom", "top", "centre"), help="where the cells light from"),
        Param("decay", "number", 1.6, lo=0.1, hi=10, label="decay", help="how fast a band falls back (full height a second)"),
        Param("peak_hold", "bool", True, label="peak hold", help="the top cell stays lit a moment, then drops"),
        Param("peak_s", "number", 0.6, lo=0.05, hi=5, label="peak hold (s)"),
        Param("sensitivity", "number", 1.0, lo=0.1, hi=3, help="how high a hit jumps (x the hit's velocity)"),
        Param("gradient", "choice", "across", choices=("across", "up"), help="colours across the bands, or up each bar"),
        Param("others", "choice", "on", choices=("on", "off"), label="other lights",
              help="lights that aren't bars: one cell stepping with the nearest band, or left out"),
        Param("step_beats", "number", 1.0, lo=0.25, hi=8, label="beats a step",
              help="without drums: a new level this often (follows the tempo and the speed fader)"),
        Param("drive", "choice", "auto", choices=("auto", "drums", "tempo", "free"),
              help="auto: drums when they're playing, else the tempo, else free-running"),
        Param("seed", "text", lambda ctx: ctx.what),
    ]

    # ------------------------------------------------------------------ levels

    def _mode(self, p: dict[str, Any], run: Run) -> str:
        if p["drive"] != "auto":
            return str(p["drive"])
        bus = _bus(run)
        if any(bus.recent(r, run.now, DRUMS_RECENT_S) for r in DRUM_BANDS):
            return "drums"
        return "tempo" if tempo_known() else "free"

    def _beat(self, p: dict[str, Any], run: Run, mode: str) -> tuple[float, float]:
        """(beat index, time since that beat in seconds) for the random drive."""
        from ..tempo import BEAT_S

        k = float(p.get("step_beats", 1.0))
        if mode == "free":
            return math.floor(run.now / (FREE_BEAT_S * k)), run.now % (FREE_BEAT_S * k)
        b = math.floor(run.t / (BEAT_S * k))
        return b, (run.t - b * BEAT_S * k)  # effect time: one beat = BEAT_S at the tempo

    def levels(self, p: dict[str, Any], run: Run, n: int) -> tuple[list[float], list[float]]:
        """(level, peak) 0-1 per band, n bands low -> high."""
        mode = self._mode(p, run)
        decay, sens, hold = float(p["decay"]), float(p["sensitivity"]), float(p["peak_s"])
        lv, pk = [0.0] * n, [0.0] * n
        pos = [(i + 0.5) / n for i in range(n)]

        def push(i: int, jump: float, age: float) -> None:
            jump = min(1.0, jump)
            lv[i] = max(lv[i], jump - age * decay)
            pk[i] = max(pk[i], jump if age < hold else jump - (age - hold) * decay * 2)

        if mode == "drums":
            for role, (lo, hi) in DRUM_BANDS.items():
                for h in _bus(run).recent(role, run.now, max(hold, 1.0 / decay) + 0.5):
                    age = run.now - h.time
                    for i in range(n):
                        if lo <= pos[i] <= hi:
                            jitter = 0.75 + 0.25 * _rand(p["seed"], h.time, i)  # bars in a region don't move as one
                            push(i, h.strength * sens * jitter, age)
        else:
            b, since = self._beat(p, run, mode)
            from ..tempo import BEAT_S

            beat_s = (FREE_BEAT_S if mode == "free" else BEAT_S) * float(p.get("step_beats", 1.0))
            for back in range(int(hold / beat_s) + 2):  # this beat and the ones still in peak hold
                bb = b - back
                for i in range(n):
                    tilt = 0.85 + 0.3 * (1 - pos[i])  # low bands sit a little higher, like music
                    jump = (0.25 + 0.75 * _rand(p["seed"], bb, i) ** 1.4) * tilt * min(1.0, sens)
                    push(i, jump, since + back * beat_s)
            for i in range(n):  # a small wobble between beats
                lv[i] = max(0.0, lv[i] + 0.05 * math.sin(run.now * 7.3 + i * 1.7))
        return [min(1.0, max(0.0, x)) for x in lv], [min(1.0, max(0.0, x)) for x in pk]

    # ------------------------------------------------------------------ render

    def render(self, p: dict[str, Any], run: Run) -> None:
        units = run.units(True)
        if not units:
            return
        cols = p["colours"]
        bars = bar_lines(units, run.cells)
        singles = non_bar_units(units)
        mean_x = {fid: sum(u.x for u in line) / len(line) for fid, line in bars.items()}
        order = sorted(bars, key=lambda f: (mean_x[f], f))
        if not order:  # no bars: every light is a band
            order = []
            singles = sorted(singles, key=lambda u: (u.x, u.fid))
        n = len(order) or len(singles)
        if n == 0:
            return
        lv, pk = self.levels(p, run, n)

        def dark(i: int, fid: str) -> bool:  # Darkness: this band black for this half second
            lit = run.lit_of(fid)
            return lit < 1.0 and _rand(p["seed"], "dark", math.floor(run.now / 0.5), i) >= lit

        def band_colour(i: int, f_up: float) -> Colour:
            return gradient(cols, f_up if p["gradient"] == "up" else (i / (n - 1) if n > 1 else 0.0))

        for i, fid in enumerate(order):
            line = bars[fid]
            m = len(line)
            if dark(i, fid):
                for un in line:
                    run.put(un, run.black(un.fid, un.pixel))
                continue
            lit = math.ceil(lv[i] * m - 1e-9)
            peak = min(m - 1, math.ceil(pk[i] * m - 1e-9) - 1) if p["peak_hold"] else -1
            for j, un in enumerate(line):
                k = j if p["direction"] == "bottom" else m - 1 - j if p["direction"] == "top" else None
                if k is None:  # centre out: distance from the middle of the bar
                    d = abs(j - (m - 1) / 2)
                    on = d < lit / 2
                    is_peak = p["peak_hold"] and abs(d - pk[i] * m / 2) < 0.5 and not on
                else:
                    on = k < lit
                    is_peak = k == peak and not on and peak >= 0
                if on or is_peak:
                    run.put(un, band_colour(i, (k if k is not None else d * 2) / max(1, m - 1)))
                else:
                    run.put(un, BLACK)  # above the level: fully off (rule 4)
        if order and p["others"] == "on" and singles:
            xs = [mean_x[f] for f in order]
            for un in singles:  # one cell: brightness steps (quarters) with the nearest band
                i = min(range(len(xs)), key=lambda k: abs(xs[k] - un.x))
                self._single(p, run, un, i, lv[i], band_colour, dark)
        elif not order:
            for i, un in enumerate(singles):
                self._single(p, run, un, i, lv[i], band_colour, dark)
        else:
            for un in singles:
                run.put(un, BLACK)
        run.flush()


    @staticmethod
    def _single(p: dict[str, Any], run: Run, un: Unit, i: int, level: float, band_colour: Any, dark: Any) -> None:
        if dark(i, un.fid):
            run.put(un, run.black(un.fid, un.pixel))
            return
        step = math.ceil(level * 4 - 1e-9) / 4
        run.put(un, scale(band_colour(i, step), step) if step > 0 else BLACK)


SOUNDBARS = [SoundBars]
__all__ = ["DRUM_BANDS", "SOUNDBARS", "SoundBars", "gradient", "Unit"]
