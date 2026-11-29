"""Intensity pipeline (v10): one documented chain from an engine level to light, used everywhere.

    engine level (0-1)
      -> darkness / effects / colour mix              (scenes, effects, colourmix: linear 0-1 levels)
      -> output curve                                 (rules.py, once, per fixture type / rig override)
      -> DMX (8 or 16-bit)                            (rules.py: `<role>_fine` channels used where the type has them)
      -> [fixture's own light curve]                  (the type's `light_curve`: what the fixture does with DMX)
      -> light                                        (simulator: then the sRGB OETF for the screen)

- The **output curve** is what the software sends. It's applied once, in the rule layer, after Autopilot
  darkness, fades, effects and colour mixing and before head limits and the frame. Nothing upstream applies a
  curve of its own. For RGB(W/A) the curve is worked out on the cell's peak level (brightest emitter x dimmer)
  and every colour channel of the cell is scaled by the same factor, so a fade keeps its hue. Flash levels go
  through it too (full stays full). Linear (the default everywhere) skips it: output is byte-identical to v9.
- **Minimum on** (per type, %): a cell whose level after the curve is below it outputs 0, so a fade ends at true
  black instead of flickering at 1-2 DMX (no background glow, rule 4).
- The **light curve** is what the fixture does: DMX fraction -> light fraction. It's never sent; the simulator
  uses it to draw real light output, and Autopilot Darkness uses it to work out light from DMX.

Curves map 0-1 to 0-1, are monotonic, 0 -> 0 and 1 -> 1:
- `linear`: y = x
- `square`: y = x^2 (square law: on a linear LED a linear fade then looks even to the eye)
- `log`: y = (100^x - 1) / 99 (equal fader steps = equal ratios of light; darker than square low down)
- `s_curve`: y = 3x^2 - 2x^3 (smoothstep: gentle at both ends)
- custom: 2-11 points (0-100 %) at evenly spaced inputs from 0 to 100 %, straight lines between.
"""

from __future__ import annotations

import math
from typing import Any

from .fixtures import ConfigError

NAMED = ("linear", "square", "log", "s_curve")
LIGHT_NAMED = ("linear", "square", "s_curve")  # the fixture light curve (item 2): no log
Curve = str | tuple[float, ...]  # a name, or custom points 0-1
LOG_BASE = 100.0


def parse_curve(v: Any, what: str, named: tuple[str, ...] = NAMED) -> Curve:
    """A curve from a file: a name or a list of 2-11 points in % (0-100, never falling)."""
    if v is None:
        return "linear"
    if isinstance(v, str):
        if v not in named:
            raise ConfigError(f"{what}: {', '.join(named)} or a list of 2-11 points in % (not {v!r})")
        return v
    if isinstance(v, (list, tuple)):
        if not 2 <= len(v) <= 11:
            raise ConfigError(f"{what}: a custom curve has 2-11 points (it has {len(v)})")
        pts = []
        for x in v:
            if isinstance(x, bool) or not isinstance(x, (int, float)) or not 0 <= x <= 100:
                raise ConfigError(f"{what}: points are 0-100 (%), not {x!r}")
            pts.append(float(x) / 100)
        if any(b < a for a, b in zip(pts, pts[1:])):
            raise ConfigError(f"{what}: points can't go down (each at least the one before)")
        if pts[-1] <= 0:
            raise ConfigError(f"{what}: the last point must be above 0")
        return tuple(pts)
    raise ConfigError(f"{what}: {', '.join(named)} or a list of 2-11 points in %")


def to_yaml(c: Curve) -> Any:
    return c if isinstance(c, str) else [round(p * 100, 2) for p in c]


def is_linear(c: Curve) -> bool:
    if isinstance(c, str):
        return c == "linear"
    n = len(c) - 1
    return all(abs(p - i / n) < 1e-9 for i, p in enumerate(c))


def apply(c: Curve, x: float) -> float:
    """Curve value at x (0-1)."""
    x = 0.0 if x <= 0 else 1.0 if x >= 1 else x
    if isinstance(c, str):
        if c == "linear":
            return x
        if c == "square":
            return x * x
        if c == "log":
            return (LOG_BASE ** x - 1) / (LOG_BASE - 1)
        if c == "s_curve":
            return x * x * (3 - 2 * x)
        raise ValueError(f"unknown curve {c!r}")
    n = len(c) - 1
    f = x * n
    i = min(n - 1, int(f))
    return c[i] + (c[i + 1] - c[i]) * (f - i)


def inverse(c: Curve, y: float, steps: int = 40) -> float:
    """The x whose curve value is y (bisection; curves are monotonic)."""
    y = 0.0 if y <= 0 else 1.0 if y >= 1 else y
    if isinstance(c, str):
        if c == "linear":
            return y
        if c == "square":
            return math.sqrt(y)
        if c == "log":
            return math.log(1 + y * (LOG_BASE - 1), LOG_BASE)
    lo, hi = 0.0, 1.0
    for _ in range(steps):
        mid = (lo + hi) / 2
        if apply(c, mid) < y:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def samples(c: Curve, n: int = 21) -> list[float]:
    """Values at n evenly spaced inputs (the small curve graph on the Rig page)."""
    return [round(apply(c, i / (n - 1)), 4) for i in range(n)]


def steps_near_black(c: Curve, fine: bool, below: float = 0.1) -> int:
    """How many distinct output steps a fade has in its bottom `below` of the fader (8-bit warning)."""
    top = 65535 if fine else 255
    vals = {round(apply(c, i / 1000) * top) for i in range(int(below * 1000) + 1)}
    return len(vals)


# ---------------------------------------------------------------------- screen (simulator)


def srgb_encode(light: float) -> float:
    """Linear light 0-1 -> sRGB-encoded screen value 0-1 (the sRGB OETF)."""
    if light <= 0:
        return 0.0
    if light >= 1:
        return 1.0
    return 12.92 * light if light <= 0.0031308 else 1.055 * light ** (1 / 2.4) - 0.055


def srgb_decode(v: float) -> float:
    """sRGB screen value 0-1 -> linear light 0-1."""
    if v <= 0:
        return 0.0
    if v >= 1:
        return 1.0
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
