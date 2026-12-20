"""Groove baseline (gig fixes G8 / G9, 20/12/2026): what the band's ordinary playing looks like in this song.

At the 19/12 gig a normal 137 BPM groove (hi-hat 8ths at velocity 127) saturated the energy (0.99-1.0) and met the
fill rule nine times in 1.5 s. Both now measure against the song's own groove:

- weighted rate: every hit counts by its role (kick 1, snare 1, hat 0.5, tom 0.6, cymbal 0.4, as the tempo tracker;
  any other activity input 1) times 0.5 + 0.5 x its strength (velocity after the input's curve); per second over the
  energy window.
- baseline: the mean weighted rate over the first 8 bars of each song (2 s a bar while no tempo is known), then a slow
  drift (time constant DRIFT_S). Before it's learned, DEFAULT_FULL weighted hits / s is song energy 1.0.
- song energy (relative): 0.6 at the baseline, 1.0 at 1.5 x the baseline, 0 with nothing; drives builds / breakdowns.
- mood energy (absolute): weighted rate / `mood_full_rate`; drives LOW / MID / HIGH.
- the tom + snare rate has its own baseline, for the fill rule (G8).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

WEIGHTS = {"kick": 1.0, "snare": 1.0, "hat": 0.5, "tom": 0.6, "cymbal": 0.4}
OTHER_WEIGHT = 1.0  # an activity input with no drum role (a keyboard, a pad) counts like kick / snare
LEARN_BARS = 8
DEFAULT_BAR_S = 2.0  # a bar while no tempo is known (120 BPM)
DRIFT_S = 60.0
DEFAULT_FULL = 14.0  # weighted hits / s = song energy 1.0 before the baseline is learned
DEFAULT_FILL_BASE = 2.0  # tom + snare strength / s before learned (a backbeat with a few ghost notes)
AT_BASE = 0.6  # song energy at the baseline
FULL_X = 1.5  # song energy 1.0 at this many times the baseline


def weight(roles: Iterable[str]) -> float:
    ws = [WEIGHTS[r] for r in roles if r in WEIGHTS]
    return max(ws) if ws else OTHER_WEIGHT


def weighted_rate(hits: list[Any], window_s: float) -> float:
    """Weighted hits / s: each hit's role weight x (0.5 + 0.5 x its strength): a full-velocity hit counts its weight,
    a soft one half of it (velocity scales, but a louder groove isn't a build on its own)."""
    if window_s <= 0:
        return 0.0
    return sum(weight(h.roles) * (0.5 + 0.5 * float(getattr(h, "strength", 1.0))) for h in hits) / window_s


def fill_hits(hits: list[Any]) -> list[Any]:
    """Tom and snare hits only (a fill)."""
    return [h for h in hits if "tom" in h.roles or "snare" in h.roles]


class Groove:
    """The song's groove baseline: learned over the first LEARN_BARS bars, then drifting slowly."""

    def __init__(self) -> None:
        self.song_start: float | None = None
        self.base: float | None = None  # weighted hits / s
        self.fill_base: float | None = None  # tom + snare strength / s
        self._sum = self._fsum = 0.0
        self._n = 0
        self._last: float | None = None
        self.learned = False

    def reset(self, now: float) -> None:
        """A new song: learn again (keep the old baseline until the new one is in)."""
        self.song_start = now
        self._sum = self._fsum = 0.0
        self._n = 0
        self.learned = False
        self._last = None

    def update(self, now: float, rate: float, fill_rate: float, bar_s: float | None = None, warm_s: float = 0.0) -> bool:
        """One sample (call it every tick while playing; a silent sample doesn't count). True when the baseline was
        learned just now. `warm_s`: the energy window, skipped at the song start (the window is still filling)."""
        if self.song_start is None:
            self.reset(now)
        dt = 0.0 if self._last is None else max(0.0, now - self._last)
        self._last = now
        if rate <= 0:
            return False
        learn_s = LEARN_BARS * (bar_s or DEFAULT_BAR_S)
        start = (now if self.song_start is None else self.song_start) + warm_s
        if not self.learned:
            if now < start:
                return False
            self._sum += rate
            self._fsum += fill_rate
            self._n += 1
            if now - start >= learn_s and self._n:
                self.base, self.fill_base = self._sum / self._n, self._fsum / self._n
                self.learned = True
                return True
            return False
        a = min(1.0, dt / DRIFT_S)
        if self.base is not None:
            self.base += (rate - self.base) * a
        if self.fill_base is not None:
            self.fill_base += (fill_rate - self.fill_base) * a
        return False

    def song_energy(self, rate: float) -> float:
        """0.6 at the baseline, 1.0 at 1.5 x it (before learned: DEFAULT_FULL weighted hits / s = 1.0)."""
        base = self.base if self.base else DEFAULT_FULL / FULL_X
        r = rate / base
        e = AT_BASE * r if r <= 1 else AT_BASE + (1 - AT_BASE) * (r - 1) / (FULL_X - 1)
        return round(max(0.0, min(1.0, e)), 3)

    def fill_threshold(self) -> float:
        """Tom + snare hits / s a fill must beat (1.5 x the groove's own)."""
        return FULL_X * (self.fill_base if self.fill_base else DEFAULT_FILL_BASE)

    def view(self) -> dict[str, Any]:
        return {"baseline": None if self.base is None else round(self.base, 2), "learned": self.learned,
                "fill_baseline": None if self.fill_base is None else round(self.fill_base, 2)}
