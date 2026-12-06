"""Palette cycling (v12 item 3): every Colour FX uses the whole palette, not just its first colours.

An effect with fewer colour slots than the palette has colours (colour + background, a pair, one colour) only
ever showed the first one or two. Here, at each change point, the effect's colour slots move on through the
palette, so every colour gets used over a look:

- **Cycle** (default on): rolling, A+B -> B+C -> C+D -> D+A (one slot: A -> B -> C -> D).
- **Lock primary** (default off): palette colour 1 stays in slot 1, the other slot(s) cycle through the rest
  (A+B -> A+C -> A+D). Ignored when colour 1 is black (a deliberate black slot).
- **Random %** (0-100, default 0): that share of the change points pick the next colours at random from the
  palette instead of in order; never the same colour in two slots, never the exact previous set; Lock primary
  still holds. Effects that already use every palette colour shuffle their order instead.
- **Change every**: once per effect cycle (default; effects with no cycle of their own: every 4 bars), or every
  N beats / bars.

The effects stay stateless: the scene player works out the slot colours for the current change point and hands
the effect its params with them swapped in, crossfading over a short transition (hard-cut effects switch).

Settings: rig `autopilot: palette_cycle: {...}` (default for every Colour FX) and per FX
`autopilot: fx: {<id>: {palette_cycle: {...}}}`; a hand-built scene layer can carry `palette_cycle:` too.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from typing import Any

from .fixtures import ConfigError
from .tempo import BEAT_S

KEYS = ("cycle", "lock_primary", "random_pct", "every", "every_n")
EVERY = ("cycle", "beats", "bars")
DEFAULT: dict[str, Any] = {"cycle": True, "lock_primary": False, "random_pct": 0, "every": "cycle", "every_n": 4}
NO_CYCLE_S = 16 * BEAT_S  # effects without a cycle of their own (Fire, Plasma, Aurora...): every 4 bars
# effects that switch colours hard (no crossfade between sets)
HARD = frozenset({"police", "random_flash", "lightning", "theatre_chase", "alternate", "strobe"})
# effects whose colour list is read in pairs or one per light: the list rolls on by one each change
ROLL = frozenset({"collide", "alternate"})
# effects that change much faster than a colour step should: their change point is every 4 bars by default
RATE_ONLY = frozenset({"sparkle", "fire", "police", "random_flash", "rain", "ripple", "lightning", "sparkle_dark",
                       "glitter", "candle", "aurora", "noise", "sound_bars"})


def check(d: Any, where: str) -> dict[str, Any]:
    """Checked palette cycle settings (only the keys given)."""
    if not isinstance(d, dict) or set(d) - set(KEYS):
        raise ConfigError(f"{where}: palette cycle settings are {', '.join(KEYS)}")
    out: dict[str, Any] = {}
    for k in ("cycle", "lock_primary"):
        if k in d:
            if not isinstance(d[k], bool):
                raise ConfigError(f"{where} {k}: true or false")
            out[k] = d[k]
    if "random_pct" in d:
        v = d["random_pct"]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 100:
            raise ConfigError(f"{where} random_pct: 0-100 (%)")
        out["random_pct"] = v
    if "every" in d:
        if d["every"] not in EVERY:
            raise ConfigError(f"{where} every: cycle (once per effect cycle), beats or bars")
        out["every"] = d["every"]
    if "every_n" in d:
        v = d["every_n"]
        if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 64:
            raise ConfigError(f"{where} every_n: a whole number 1-64")
        out["every_n"] = v
    return out


def settings(*layers: dict[str, Any] | None) -> dict[str, Any]:
    """The defaults with each block laid over the last (rig default, then the FX's own)."""
    out = dict(DEFAULT)
    for d in layers:
        out.update(d or {})
    return out


def slots_of(template: dict[str, Any]) -> dict[str, str]:
    """Which params of an FX template take palette colours: $colour -> c1, $colour2 -> c2, $palette -> list."""
    kind = {"$colour": "c1", "$colour2": "c2", "$palette": "list"}
    return {k: kind[v] for k, v in template.items() if isinstance(v, str) and v in kind}


def _black(c: dict[str, float]) -> bool:
    return not any(v > 0.004 for v in (c or {}).values())


class _Chain[T]:
    """v23 A5: a sequence where entry j is made from entry j - 1 (`step(j, prev)`), built forwards and memoised in
    a bounded window: past KEEP_MAX entries the oldest are dropped down to KEEP, and `base` is the index of the
    first one kept (entry k is items[k - base]). Asking for k inside or after the window is O(1) per new entry;
    asking before it (time going back past the window) rebuilds from 0, which only a seek does."""

    KEEP_MAX = 4096
    KEEP = 2048

    def __init__(self, step: Callable[[int, T | None], T]) -> None:
        self.step = step
        self.items: list[T] = []
        self.base = 0

    def get(self, k: int) -> T:
        k = max(0, k)
        if k < self.base:
            self.items, self.base = [], 0
        while self.base + len(self.items) <= k:
            j = self.base + len(self.items)
            self.items.append(self.step(j, self.items[-1] if self.items else None))
            if len(self.items) > self.KEEP_MAX:  # a very long look: keep the tail only
                drop = len(self.items) - self.KEEP
                del self.items[:drop]
                self.base += drop
        return self.items[k - self.base]


class Cycler:
    """One layer's palette cycling: the slot colours at a change point, and the params with them swapped in."""

    def __init__(self, spec: dict[str, Any], effect: str | None, seed: str) -> None:
        self.palette: list[dict[str, float]] = list(spec["palette"])
        self.slots: dict[str, str] = dict(spec["slots"])
        self.s = settings(spec)
        self.effect = effect or ""
        self.seed = seed
        self.n = len(self.palette)
        self.lock = bool(self.s["lock_primary"]) and self.n > 1 and not _black(self.palette[0])
        self.pair = sum(1 for v in self.slots.values() if v in ("c1", "c2")) >= 2 or "c2" in self.slots.values()
        # v23 A5: index sets / list orders per change point, each depending on the one before: built forwards once
        # and kept in a bounded window (see _Chain), so a long held look costs O(1) a frame, not a walk back to 0
        self._sets = _Chain(self._next_set)
        self._orders = _Chain(self._next_order)

    # ------------------------------------------------------------------ which colours at change point k

    def active(self) -> bool:
        return bool(self.s["cycle"] or self.s["random_pct"]) and self.n > 1 and bool(self.slots)

    def change_s(self, period: float | None) -> float:
        """Effect time between change points."""
        every, n = self.s["every"], int(self.s["every_n"])
        if every == "beats":
            return n * BEAT_S
        if every == "bars":
            return n * 4 * BEAT_S
        if self.effect in RATE_ONLY or not period:
            return NO_CYCLE_S
        return float(period) * (2 if self.effect == "split" else 1)  # Split: a swap there and back

    def _next_in_order(self, prev: tuple[int, ...] | None) -> tuple[int, ...]:
        n = self.n
        if not self.pair:  # one slot (or a whole list: the order index)
            return (0,) if prev is None else (((prev[0] + 1) % n),)
        if self.lock:
            rest = list(range(1, n))
            j = 0 if prev is None else (rest.index(prev[1]) + 1) % len(rest) if prev[1] in rest else 0
            return (0, rest[j])
        i = 0 if prev is None else (prev[0] + 1) % n
        return (i, (i + 1) % n)

    def _random(self, rng: random.Random, prev: tuple[int, ...] | None) -> tuple[int, ...]:
        n = self.n
        for _ in range(20):
            if not self.pair:
                cand: tuple[int, ...] = (rng.randrange(n),)
            elif self.lock:
                cand = (0, rng.randrange(1, n))
            else:
                a = rng.randrange(n)
                b = rng.randrange(n - 1)
                cand = (a, b if b < a else b + 1)  # never the same colour in both slots
            if cand != prev:
                return cand
        return self._next_in_order(prev)

    def _next_set(self, j: int, prev: tuple[int, ...] | None) -> tuple[int, ...]:
        if j == 0:
            return self._next_in_order(None)
        rng = random.Random(f"{self.seed}|{j}")
        if rng.random() * 100 < float(self.s["random_pct"]):
            return self._random(rng, prev)
        if self.s["cycle"]:
            return self._next_in_order(prev)
        return prev or self._next_in_order(None)

    def indices(self, k: int) -> tuple[int, ...]:
        return self._sets.get(k)

    def _next_order(self, j: int, prev: list[int] | None) -> list[int]:
        n = self.n
        if j == 0 or prev is None:
            return list(range(n))
        rng = random.Random(f"{self.seed}|order|{j}")
        if rng.random() * 100 >= float(self.s["random_pct"]):
            return prev
        for _ in range(20):
            o = list(range(n))
            rng.shuffle(o)
            if o != prev:
                return o
        return prev

    def _order(self, k: int) -> list[int]:
        """For a whole-palette list: rolled (pairs / per light) or shuffled (random %), else as given."""
        n = self.n
        if self.effect in ROLL and self.s["cycle"]:
            r = self.indices(k)[0] if not self.pair else k % n
            return [(i + r) % n for i in range(n)]
        if not self.s["random_pct"] or k == 0:
            return list(range(n))
        return list(self._orders.get(k))

    def colours(self, k: int) -> dict[str, Any]:
        """Slot param -> colour (or list) at change point k."""
        out: dict[str, Any] = {}
        idx = self.indices(k)
        for param, kind in self.slots.items():
            if kind == "c1":
                out[param] = self.palette[idx[0]]
            elif kind == "c2":
                out[param] = self.palette[idx[1] if len(idx) > 1 else (idx[0] + 1) % self.n]
            else:
                out[param] = [self.palette[i] for i in self._order(k)]
        return out

    # ------------------------------------------------------------------ per frame

    def params(self, p: dict[str, Any], t: float, period: float | None) -> dict[str, Any]:
        """The effect's params at effect time t with the slot colours for now (crossfaded after a change)."""
        if not self.active():
            return p
        from .effects.base import mix

        step = max(0.05, self.change_s(period))
        k = max(0, int(t // step))
        cur = self.colours(k)
        out = dict(p)
        if self.effect == "fire":  # each light's colour moves on by one (the effect sorts its list)
            out["_cycle_k"] = k
        tr = 0.0 if self.effect in HARD else min(1.5, 0.25 * step)
        ph = (t - k * step) / tr if tr > 0 and k > 0 else 1.0
        if ph >= 1.0:
            out.update(cur)
            return out
        old = self.colours(k - 1)
        for param, c in cur.items():
            o = old[param]
            if isinstance(c, list):
                out[param] = [mix(a, b, ph) for a, b in zip(o, c)] if len(o) == len(c) else c
            else:
                out[param] = mix(o, c, ph)
        return out
