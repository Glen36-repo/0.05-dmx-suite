"""Autopilot head trim (v14 Part B): one Width and one Throw for the whole rig, so the Autopilot's Move FX fit the room
without editing any FX. Set on the Autopilot page.

    autopilot:
      head_trim: {width: 0, throw: 0}

- Width -100 ... +100 (0 = as written): the head's movement about its centre aim, x0.5 ... x2 (2 ** (w / 100)).
- Throw -100 ... +100 (0 = as written): - toward upstage, + out to the audience.
- Only the Autopilot's Move layer is trimmed (`compose` marks it `trim: true`) and only the shape Move FX (not the
  ones that go to points: kit, random points, fly-out, converge, beat stabs, follow, position, point tour).
- Calibrated / matched heads, in room space: Width scales the aim point's sideways (x) distance from the shape's
  centre, Throw moves it along y (THROW_M at +-100). Other heads, in pan / tilt: Width scales the pan movement about
  the centre pan, Throw offsets tilt (THROW_TILT at +-100), the sign from the head's approximate pose (place3d +
  mount) so + always moves the beam toward the audience.
- Applied before the rule layer, so head limits and room zones (rule 8) always win: the rule layer reports heads it
  had to hold back (`clamped`), shown as "limited by zone".
- Changes glide in (full scale in GLIDE_S), never a jump while lit. Exactly as written at 0.

`TRIM` is the running app's (like drums.BUS); tests set it and reset it.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from . import stagegeo as g
from .fixtures import ConfigError

RANGE = 100.0
THROW_M = 3.0  # metres at +-100 (open item 4: adjust after the rig)
THROW_TILT = 0.1  # of the tilt channel at +-100, heads without a pose in metres
GLIDE_S = 1.0  # full scale (-100 -> +100) takes this long; a small change is quicker
TRIMMED_PATTERNS = frozenset({
    "pan_sweep", "tilt_sweep", "circle", "figure8", "fan", "swim", "float", "ballyhoo", "audience", "crossfire",
    "pendulum", "spiral", "shape", "lissajous", "tilt_nod", "sky_scan", "contrast",
    "random_moving"})  # bug run 09/12/2026 F1  # Mirror sweep = pan_sweep


def parse(d: Any) -> dict[str, Any]:
    """The `head_trim` block, checked: {width, throw} for the whole rig (each -100 to 100; missing = 0)."""
    if d is None or d == {}:
        return {}
    if not isinstance(d, dict) or set(d) - {"width", "throw"}:
        raise ConfigError("autopilot head_trim: {width, throw} each -100 to 100 (the whole rig)")
    out: dict[str, Any] = {}
    for x in ("width", "throw"):
        n = d.get(x, 0)
        if isinstance(n, bool) or not isinstance(n, (int, float)) or not math.isfinite(n) or not -RANGE <= n <= RANGE:
            raise ConfigError(f"autopilot head_trim {x}: -100 to 100")
        out[x] = round(float(n), 1)
    return out


class HeadTrim:
    """One Width / Throw for every moving head (v14, after review: rig-wide, not per head)."""

    def __init__(self) -> None:
        self.target: tuple[float, float] = (0.0, 0.0)  # (width, throw) as set
        self.cur: tuple[float, float] | None = None  # as glided so far
        self.at = 0.0  # clock of the last glide step
        self.poses: dict[str, g.HeadPose] = {}  # approximate poses (uncalibrated heads), for each head's Throw sign

    def reset(self) -> None:
        self.__init__()  # type: ignore[misc]

    def load(self, cfg: Mapping[str, Any], poses: Mapping[str, g.HeadPose] | None = None) -> None:
        """From the Autopilot settings' `head_trim` (saved values; glides from where it is)."""
        self.target = (float(cfg.get("width", 0)), float(cfg.get("throw", 0)))
        if poses is not None:
            self.poses = dict(poses)

    def set(self, width: float | None = None, throw: float | None = None) -> None:
        w0, t0 = self.target
        w = w0 if width is None else max(-RANGE, min(RANGE, float(width)))
        t = t0 if throw is None else max(-RANGE, min(RANGE, float(throw)))
        self.target = (w, t)

    def to_config(self) -> dict[str, Any]:
        return {"width": round(self.target[0], 1), "throw": round(self.target[1], 1)}

    def active(self) -> bool:
        return any(self.target) or any(self.cur or (0.0, 0.0))

    def value(self, now: float) -> tuple[float, float]:
        """(width, throw) now, gliding toward what's set."""
        want = self.target
        have = self.cur
        if have is None or now < self.at:  # first frame (or a new clock): start where it's set
            self.cur, self.at = want, now
            return want
        dt = max(0.0, now - self.at)
        self.at = now
        if have == want:
            return have
        step = dt * 2 * RANGE / GLIDE_S
        self.cur = (have[0] + max(-step, min(step, want[0] - have[0])), have[1] + max(-step, min(step, want[1] - have[1])))
        return self.cur

    # --- applying --------------------------------------------------------------------------------------------

    def apply_stage(self, head: str, tgt: g.Vec3, centre: g.Vec3, now: float) -> g.Vec3:
        """A calibrated head's aim point (metres) with its Width and Throw."""
        w, t = self.value(now)
        if not w and not t:
            return tgt
        x = centre[0] + (tgt[0] - centre[0]) * 2 ** (w / RANGE) if w else tgt[0]
        y = tgt[1] - THROW_M * t / RANGE if t else tgt[1]
        return (x, y, tgt[2])

    def apply_head(self, head: str, pan: float, tilt: float, cp: float, ct: float, now: float) -> tuple[float, float]:
        """A head without a pose in metres: pan movement scaled about the centre pan, tilt offset toward the audience."""
        w, t = self.value(now)
        if not w and not t:
            return pan, tilt
        if w:
            pan = cp + (pan - cp) * 2 ** (w / RANGE)
        if t:
            tilt = tilt + self.throw_sign(head, pan, tilt) * THROW_TILT * t / RANGE
        return pan, tilt

    def throw_sign(self, head: str, pan: float, tilt: float) -> float:
        """+1 if more tilt moves this head's beam toward the audience (-y) here, else -1 (approximate pose; +1 if
        the head has none)."""
        pose = self.poses.get(head)
        if pose is None:
            return 1.0
        d = 0.01
        a = g.beam(pose, pan, tilt - d)
        b = g.beam(pose, pan, tilt + d)
        return 1.0 if b[1] <= a[1] else -1.0


TRIM = HeadTrim()
