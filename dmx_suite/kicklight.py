"""The kick light's colour (v10; rule 3 lights: MASTER-exempt and Darkness-exempt, rules.py).

The kick light gets its own copy of the Colour FX (fxbanks.compose). Chase gaps, off steps, empty stacks,
black pulses and rings that have passed would leave it black, and it used to fall back to the rig's
`kick_colour` (white by default) - so it went white at random. Now:

- a non-black colour from the look: shown, and remembered (with the brightest level of that lit stretch)
- black from the look: it holds its last colour, at that stretch's brightest level, so it never goes black
  or white from the FX; it changes colour only when the FX gives it a new (non-black) colour
- no colour yet while a look runs: the current palette's first colour (`palette`, set when an Autopilot /
  Ride look is composed, App.compose), else the rig's `kick_colour`
- no look on it at all (nothing running): the rig's `kick_colour` when the rig file sets one, else the
  current palette's first colour, else white (the v1 default, so v1 shows render as before)

White-only accents (Glitter sparkles) skip exempt lights in the effect; drum flashes and Flash FX never
drive it (rules.py, flashfx.py).
"""

from __future__ import annotations

from .look import Colour, FixtureLook
from .rig import Rig

BLACK_LEVEL = 0.004  # a colour with no channel above this is black


def level(c: Colour | None) -> float:
    return max(c.values(), default=0.0) if c else 0.0


class KickHold:
    def __init__(self) -> None:
        self.last: dict[str, Colour] = {}  # last non-black colour per light
        self.peak: dict[str, float] = {}  # brightest level of its current / last lit stretch
        self.palette: Colour | None = None  # the current palette's first colour (set by the app)
        self._black: dict[str, bool] = {}

    def held(self, fid: str) -> Colour | None:
        c = self.last.get(fid)
        if c is None:
            return None
        lv = level(c)
        f = self.peak.get(fid, lv) / lv if lv > 0 else 1.0
        return {k: min(1.0, v * f) for k, v in c.items()}

    def colour(self, fid: str, fl: FixtureLook | None, rig: Rig) -> Colour | None:
        """The colour for an exempt light this frame (its pixels, if the look gives any, are used as they are)."""
        if fl is not None and level(fl.colour) > BLACK_LEVEL:
            lv = level(fl.colour)
            self.peak[fid] = lv if self._black.get(fid, True) else max(self.peak.get(fid, 0.0), lv)
            self.last[fid], self._black[fid] = dict(fl.colour), False
            return fl.colour
        if fl is not None and fl.pixels and any(level(p) > BLACK_LEVEL for p in fl.pixels):
            return fl.colour
        self._black[fid] = True
        if fl is None:  # nothing running on it
            return self.palette if self.palette and not rig.kick_colour_set else rig.kick_colour
        held = self.held(fid)
        if held is not None:
            return held
        return self.palette or rig.kick_colour
