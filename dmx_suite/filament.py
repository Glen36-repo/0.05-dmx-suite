"""Filament emulation (v12 item 1): a light's colour rises fast-ish and falls slowly, like a PAR64 lamp heating
and cooling, with an optional warm dim (tungsten red-shift) on the way down. Colour only (profile rule 1:
scenes never set dimmers; black = colour off), so it works on any fixture.

Layer key (any Colour FX layer or hand-built scene layer):

    filament: {rise_ms: 120, fall_ms: 450, warm_dim: true}   # or `filament: true` for the defaults
    warm_dim: true                                            # also accepted on its own next to filament

Each colour channel moves toward the layer's colour at 1/rise per second going up and 1/fall per second going
down (0 -> full in rise_ms, full -> 0 in fall_ms). With warm dim, a light that is falling is mixed toward amber in
proportion to how far it has fallen from its last peak (up to 60 % at black), scaled by its level, so it reddens
and then goes out. The state is per light (and pixel), kept by the scene player from frame to frame.
"""

from __future__ import annotations

from typing import Any

from .fixtures import ConfigError

DEFAULT_RISE_MS = 120.0
DEFAULT_FALL_MS = 450.0
WARM = 0.6  # how far toward amber a light is at black
AMBER = {"red": 1.0, "green": 0.45}
MAX_DT = 0.25  # a stalled frame doesn't jump a whole fade


def parse(v: Any, warm: Any, what: str) -> dict[str, Any] | None:
    """A layer's `filament` (+ `warm_dim`), checked: {rise_s, fall_s, warm_dim} or None (off)."""
    if v is None or v is False:
        if warm:
            raise ConfigError(f"{what} warm_dim: needs filament on")
        return None
    if v is True:
        v = {}
    if not isinstance(v, dict) or set(v) - {"rise_ms", "fall_ms", "warm_dim"}:
        raise ConfigError(f"{what} filament: rise_ms, fall_ms, warm_dim (or true for the defaults)")
    out: dict[str, Any] = {}
    for k, d in (("rise_ms", DEFAULT_RISE_MS), ("fall_ms", DEFAULT_FALL_MS)):
        x = v.get(k, d)
        if isinstance(x, bool) or not isinstance(x, (int, float)) or not 0 <= x <= 10000:
            raise ConfigError(f"{what} filament {k}: 0-10000 (ms)")
        out[k.replace("_ms", "_s")] = float(x) / 1000
    w = v.get("warm_dim", warm if warm is not None else False)
    if not isinstance(w, bool):
        raise ConfigError(f"{what} warm_dim: true or false")
    out["warm_dim"] = w
    return out


def _level(c: dict[str, float]) -> float:
    return max(c.values(), default=0.0)


class Filament:
    """One layer's slew state: per (light, pixel) the colour shown and its last peak level."""

    def __init__(self, spec: dict[str, Any]) -> None:
        self.rise = max(1e-3, float(spec["rise_s"])) if spec["rise_s"] > 0 else 0.0
        self.fall = max(1e-3, float(spec["fall_s"])) if spec["fall_s"] > 0 else 0.0
        self.warm = bool(spec["warm_dim"])
        self.shown: dict[tuple[str, int], dict[str, float]] = {}
        self.peak: dict[tuple[str, int], float] = {}
        self.last: float | None = None

    def step(self, key: tuple[str, int], target: dict[str, float], dt: float) -> dict[str, float]:
        prev = self.shown.get(key)
        if prev is None:
            out = dict(target)  # a light's first frame: nothing to slew from
        else:
            up = dt / self.rise if self.rise else 1.0
            down = dt / self.fall if self.fall else 1.0
            out = {}
            for ch in set(prev) | set(target):
                a, b = prev.get(ch, 0.0), target.get(ch, 0.0)
                out[ch] = min(b, a + up) if b > a else max(b, a - down)
            out = {k: v for k, v in out.items() if v > 1e-4}
        self.shown[key] = out
        lv = _level(out)
        if not self.warm:
            return out
        pk = self.peak.get(key, 0.0)
        if lv >= pk or _level(target) >= lv:  # rising or holding: this is the peak
            self.peak[key] = lv
            return out
        f = WARM * (1.0 - lv / pk) if pk > 0 else 0.0
        amber = {k: v * lv for k, v in AMBER.items()}
        return {k: out.get(k, 0.0) * (1 - f) + amber.get(k, 0.0) * f for k in set(out) | set(amber)}

    def apply(self, look: Any, fids: list[str], now: float) -> None:
        """Slew these lights' colours in the look (after the layer has drawn them)."""
        dt = 0.0 if self.last is None else max(0.0, min(MAX_DT, now - self.last))
        self.last = now
        for f in fids:
            fl = look.fixtures.get(f)
            if fl is None:
                continue
            if fl.pixels:
                fl.pixels = [self.step((f, i), c or {}, dt) for i, c in enumerate(fl.pixels)]
            else:
                fl.colour = self.step((f, -1), fl.colour or {}, dt)
