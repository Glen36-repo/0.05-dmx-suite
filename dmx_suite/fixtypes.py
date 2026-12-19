"""Built-in fixture types the app offers when a show has none like them (gig fixes 19/12/2026 G1).

They're added to a show's fixtures.yaml when picked (Perform › Haze › Machine, Fixtures › Fixture types), so the
show file stays complete on its own. Values from the maker's manual.
"""

from __future__ import annotations

import copy
from typing import Any

# Antari Z-350 hazer, 2-ch DMX: ch1 haze 0-4 off, 5-255 = 1-100 %; ch2 fan 0-4 = 20 % (the fan never stops),
# 5-255 = 21-100 %. The SMOKE / FAN knobs go fully down for DMX control.
ANTARI_Z350: dict[str, Any] = {
    "name": "Antari Z-350",
    "kind": "haze",
    "colour_mix": "off",
    "verified": False,
    "channels": ["haze", "haze_fan"],
    "haze_dmx": {"start": 5},
    "fan_dmx": {"start": 5, "floor_pct": 20},
    "min_useful": 5,
}

BUILTIN: dict[str, dict[str, Any]] = {"antari_z350": ANTARI_Z350}

# a plain 1-ch machine (output only)
SMOKE_1CH: dict[str, Any] = {"name": "Smoke machine", "kind": "haze", "colour_mix": "off", "verified": False,
                             "channels": ["haze"]}


def builtin(key: str) -> dict[str, Any]:
    """A copy of a built-in type's fixtures.yaml entry."""
    if key not in BUILTIN:
        raise KeyError(key)
    return copy.deepcopy(BUILTIN[key])


def haze_channels(mode: str, old: list[Any]) -> list[Any]:
    """A haze type's channels for `mode` (1ch: haze; 2ch: haze + haze_fan), keeping the haze channel's spec."""
    if mode not in ("1ch", "2ch"):
        raise ValueError("haze mode is 1ch or 2ch")
    role = lambda c: c if isinstance(c, str) else (c or {}).get("role")  # noqa: E731
    haze = next((c for c in old if role(c) == "haze"), "haze")
    return [haze] if mode == "1ch" else [haze, "haze_fan"]
