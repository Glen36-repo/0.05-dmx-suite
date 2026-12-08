"""Move FX master size (v22 Part C, item 5): one size in metres for every Autopilot Move FX, so they all draw the
same size in the room, with per-FX overrides.

    autopilot:
      move_master: {size_m: 3.0, default_throw_m: 5.0, midi_range_m: [1.0, 6.0]}
      fx:
        ballyhoo: {size: 4.0}               # an override in metres (doesn't follow Master)
        circle: {size: as_before}           # pre-v22 size / size_m params, untouched (old shows, format 20 upgrade)
                                            # no key (or `master`): follows Master

S (metres) is what the effect is on Master: a circle's diameter, a sweep's length, a figure 8's width (`FACTOR`
gives the effect's radius r = S x factor). The Ride size fader scales it (x1 at 0.5), then the head trim, then the
rule layer (limits and zones always win, rule 8).

- Calibrated heads (stage space): the shape is `size_m = r` metres in the room.
- Other heads (head space): r becomes pan / tilt per head from the head's distance to the shape's centre: its
  3D place if it's set, else `default_throw_m` (the tile shows "approx size").
- A Master change glides in (full range in GLIDE_S), never a jump while lit. A new look starts at its size.

`MASTER` is the running app's (like headtrim.TRIM); tests set it and reset it.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from .fixtures import ConfigError

SIZE_RANGE = (0.5, 10.0)  # Master / override, metres (open item 7)
THROW_RANGE = (0.5, 30.0)
DEFAULTS: dict[str, Any] = {"size_m": 3.0, "default_throw_m": 5.0, "midi_range_m": [1.0, 6.0]}
GLIDE_S = 1.0  # the whole size range takes this long; a small change is quicker
# r / S per Move FX pattern (C1): most are r = S / 2. Float wanders at 0.35 of Swim's radius, so it's scaled up
# to draw as wide as Swim on Master (open item 4); the audience sweep goes 2r either side.
FACTOR: dict[str, float] = {
    "pan_sweep": 0.5, "tilt_sweep": 0.5, "circle": 0.5, "figure8": 0.5, "fan": 0.5, "swim": 0.5,
    "float": 0.5 / 0.35, "ballyhoo": 0.5, "audience": 0.25, "crossfire": 0.5, "pendulum": 0.5, "spiral": 0.5,
    "shape": 0.5, "lissajous": 0.5, "tilt_nod": 0.5, "contrast": 0.5,
    "random_points": 0.5,  # v23 A1: the footprint the random spots fall in (radius S / 2 round the centre)
    "searchlight": 0.5, "beat_step": 0.5,  # v25: the footprint / the diamond's radius
    "random_moving": 0.5}  # bug run 09/12/2026 F1: the footprint its spots fall in
NO_SIZE = ("point", "fly_out", "converge", "beat_stabs", "follow", "sky_scan")


def _num(v: Any, lo: float, hi: float, what: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
        raise ConfigError(f"{what}: {lo:g}-{hi:g} m")
    return round(float(v), 3)


def parse(d: Any) -> dict[str, Any]:
    """The `move_master` block, checked (missing keys take the defaults)."""
    if d is None or d == {}:
        return {}
    if not isinstance(d, dict) or set(d) - set(DEFAULTS):
        raise ConfigError("autopilot move_master: {size_m, default_throw_m, midi_range_m}")
    out: dict[str, Any] = {}
    if "size_m" in d:
        out["size_m"] = _num(d["size_m"], *SIZE_RANGE, "autopilot move_master size_m")
    if "default_throw_m" in d:
        out["default_throw_m"] = _num(d["default_throw_m"], *THROW_RANGE, "autopilot move_master default_throw_m")
    if "midi_range_m" in d:
        r = d["midi_range_m"]
        if not isinstance(r, (list, tuple)) or len(r) != 2:
            raise ConfigError("autopilot move_master midi_range_m: [low, high] m")
        lo, hi = (_num(x, *SIZE_RANGE, "autopilot move_master midi_range_m") for x in r)
        if lo >= hi:
            raise ConfigError("autopilot move_master midi_range_m: low under high")
        out["midi_range_m"] = [lo, hi]
    return out


def settings(d: Mapping[str, Any] | None) -> dict[str, Any]:
    """The block with its defaults filled in."""
    return {**DEFAULTS, **dict(d or {})}


def check_size(v: Any, where: str) -> Any:
    """A per-FX `size` override: master, as_before or metres."""
    if v in ("master", "as_before"):
        return v
    return _num(v, *SIZE_RANGE, f"{where} size (master, as_before or metres)")


def pattern_of(layer: Mapping[str, Any]) -> str | None:
    return str(layer.get("pattern")) if layer.get("effect") == "move" else None


def has_size(layer: Mapping[str, Any]) -> bool:
    """Whether a Move FX draws a shape Master can size (point-based ones, sky scan and Position don't)."""
    return pattern_of(layer) in FACTOR


def kind(item: Any) -> str:
    """What the FX's size is: master | <metres as text> | as_before | none."""
    if getattr(item, "bank", "") != "move" or not has_size(item.layer):
        return "none"
    s = getattr(item, "size", None)
    if s is None or s == "master":
        return "master"
    return str(s)


def as_before_m(layer: Mapping[str, Any], throw_m: float, pan_range: float = 540.0) -> float:
    """An "as before" FX's size in metres on Master's terms (shown in the panel): from size_m on calibrated heads
    (stage space, the usual case for Autopilot shapes), else the pan share at this throw."""
    f = FACTOR.get(pattern_of(layer) or "", 0.5)
    if "size_m" in layer:
        return round(float(layer["size_m"]) / f, 2)
    share = float(layer.get("size", 0.2))
    r = throw_m * math.tan(math.radians(share * abs(pan_range)))
    return round(r / f, 2)


def head_amp(r_m: float, dist_m: float, pan_range: float, tilt_range: float) -> tuple[float, float]:
    """A radius in metres as a pan / tilt share for a head this far from the shape's centre (head space)."""
    deg = math.degrees(math.atan(max(0.0, r_m) / max(0.1, dist_m)))
    return deg / max(1e-6, abs(pan_range)), deg / max(1e-6, abs(tilt_range))


class MoveMaster:
    """The rig's Master size, gliding, and what head space needs to turn metres into pan / tilt."""

    def __init__(self) -> None:
        self.target = DEFAULTS["size_m"]
        self.cur: float | None = None
        self.at = 0.0
        self.throw = DEFAULTS["default_throw_m"]
        self.midi = list(DEFAULTS["midi_range_m"])
        self.places: dict[str, tuple[float, float, float]] = {}  # head -> 3D place (m), when it's set
        self.centre: tuple[float, float, float] = (0.0, 2.0, 0.0)  # mid-stage floor (m)
        self.changed_at: float | None = None  # wall clock of the last change (the 3D outline)

    def reset(self) -> None:
        self.__init__()  # type: ignore[misc]

    def load(self, cfg: Mapping[str, Any] | None, places: Mapping[str, Any] | None = None,
             centre: tuple[float, float, float] | None = None) -> None:
        s = settings(cfg)
        self.target = float(s["size_m"])
        self.throw = float(s["default_throw_m"])
        self.midi = list(s["midi_range_m"])
        if places is not None:
            self.places = {k: (float(v[0]), float(v[1]), float(v[2])) for k, v in places.items()}
        if centre is not None:
            self.centre = centre

    def set(self, size_m: float, wall: float | None = None) -> float:
        self.target = max(SIZE_RANGE[0], min(SIZE_RANGE[1], float(size_m)))
        self.changed_at = wall
        return self.target

    def from_midi(self, value: float) -> float:
        """A 0-1 controller value onto the MIDI range."""
        lo, hi = self.midi
        return lo + (hi - lo) * max(0.0, min(1.0, float(value)))

    def value(self, now: float) -> float:
        """S now, gliding toward what's set."""
        want, have = self.target, self.cur
        if have is None or now < self.at:
            self.cur, self.at = want, now
            return want
        dt, self.at = max(0.0, now - self.at), now
        if have == want:
            return have
        step = dt * (SIZE_RANGE[1] - SIZE_RANGE[0]) / GLIDE_S
        self.cur = have + max(-step, min(step, want - have))
        return self.cur

    def size_of(self, src: Any, now: float) -> float:
        """S for a layer's `size_master`: master (gliding) or an override in metres."""
        if src in (None, "", "master"):
            return self.value(now)
        return float(src)

    def distance(self, fid: str) -> tuple[float, bool]:
        """(head -> shape centre in metres, from a real place?)."""
        at = self.places.get(fid)
        if at is None:
            return self.throw, False
        return math.dist(at, self.centre), True


MASTER = MoveMaster()
