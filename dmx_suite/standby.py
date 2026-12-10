"""v27 STANDBY master key: the rig's `standby:` block (brief docs/v27-brief.md §2, §4).

    standby:
      slots:                              # always 4: a name and a look, as the between-songs look
        - {name: Pre-show, look: {scene: walk_in}}               # a saved scene, played as authored
        - {name: Break, look: {colour: static, palette: warm, move: kit, feel: {speed: 0.5, fade: 1.0}}}
        - ...
      default: 2                          # the slot the key's tap plays (1-4)
      fade_in: 2.0                        # seconds (0-30)
      fade_out: 3.0
      on_exit: resume                     # resume: back to what was playing | next: the Autopilot's next look
      startup: autopilot_low              # autopilot_low (v7 E3) | standby: launch in the default slot

Missing keys take the defaults; a rig without the block runs the defaults. The output layer decides what wins
(engine.PRIORITY); this module only reads and checks the settings.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from .fixtures import ConfigError

SLOTS = 4
ON_EXIT = ("resume", "next")
STARTUP = ("autopilot_low", "standby")
KEYS = ("slots", "default", "fade_in", "fade_out", "on_exit", "startup")

_STILL = {"colour": "static", "move": "kit", "feel": {"speed": 0.5, "fade": 1.0}}  # the between-songs default look
DEFAULT_SLOTS: list[dict[str, Any]] = [
    {"name": "Pre-show", "look": {**_STILL, "palette": "white"}},
    {"name": "Break", "look": {**_STILL, "palette": "warm"}},
    {"name": "Post-show", "look": {**_STILL, "palette": "warm"}},
    {"name": "House", "look": {**_STILL, "palette": "white"}},
]
DEFAULTS: dict[str, Any] = {"slots": DEFAULT_SLOTS, "default": 2, "fade_in": 2.0, "fade_out": 3.0,
                            "on_exit": "resume", "startup": "autopilot_low"}


@dataclass
class StandbyConfig:
    slots: list[dict[str, Any]] = field(default_factory=lambda: copy.deepcopy(DEFAULT_SLOTS))
    default: int = 2
    fade_in: float = 2.0
    fade_out: float = 3.0
    on_exit: str = "resume"
    startup: str = "autopilot_low"

    def slot(self, n: int | None = None) -> dict[str, Any]:
        """Slot n (1-4; None = the default slot)."""
        return self.slots[(self.default if n is None else n) - 1]

    def to_dict(self) -> dict[str, Any]:
        return {"slots": copy.deepcopy(self.slots), "default": self.default, "fade_in": self.fade_in,
                "fade_out": self.fade_out, "on_exit": self.on_exit, "startup": self.startup}


def defaults() -> dict[str, Any]:
    return copy.deepcopy(DEFAULTS)


def _secs(v: Any, what: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 30:
        raise ConfigError(f"standby {what}: 0-30 s")
    return float(v)


def parse_standby(d: Any) -> StandbyConfig:
    """The rig's `standby:` block, checked; missing = the defaults."""
    from .autopilot import _norm_look, check_look
    from .fxbanks import norm_pick

    if d is None:
        return StandbyConfig()
    if not isinstance(d, dict) or set(d) - set(KEYS):
        raise ConfigError(f"standby: settings are {', '.join(KEYS)}")
    raw = d.get("slots", DEFAULT_SLOTS)
    if not isinstance(raw, list) or len(raw) != SLOTS:
        raise ConfigError(f"standby slots: a list of {SLOTS} slots, each {{name, look}}")
    slots = []
    for i, s in enumerate(raw, 1):
        if not isinstance(s, dict) or set(s) - {"name", "look"} or "look" not in s:
            raise ConfigError(f"standby slot {i}: {{name, look}}")
        name = s.get("name") or DEFAULT_SLOTS[i - 1]["name"]
        if not isinstance(name, str) or len(name) > 40:
            raise ConfigError(f"standby slot {i} name: up to 40 characters")
        look = _norm_look(s["look"], f"standby slot {i} look", norm_pick)
        check_look(look, f"standby slot {i} look")  # the between-songs look's check: a scene or a generated look
        slots.append({"name": name.strip() or DEFAULT_SLOTS[i - 1]["name"], "look": look})
    default = d.get("default", DEFAULTS["default"])
    if isinstance(default, bool) or not isinstance(default, int) or not 1 <= default <= SLOTS:
        raise ConfigError(f"standby default: slot 1-{SLOTS}")
    on_exit = d.get("on_exit", DEFAULTS["on_exit"])
    if on_exit not in ON_EXIT:
        raise ConfigError(f"standby on_exit: {' or '.join(ON_EXIT)}")
    startup = d.get("startup", DEFAULTS["startup"])
    if startup not in STARTUP:
        raise ConfigError(f"standby startup: {' or '.join(STARTUP)}")
    return StandbyConfig(slots, default, _secs(d.get("fade_in", DEFAULTS["fade_in"]), "fade_in"),
                         _secs(d.get("fade_out", DEFAULTS["fade_out"]), "fade_out"), on_exit, startup)


def merge_standby(cur: Any, changes: dict[str, Any]) -> dict[str, Any]:
    """The rig's `standby:` block with some settings changed (page, Claude), checked. `slots` may be a full list of 4
    or a {slot number: {name?, look?}} mapping that changes only those slots."""
    if not isinstance(changes, dict) or set(changes) - set(KEYS):
        raise ConfigError(f"standby: settings are {', '.join(KEYS)}")
    out = parse_standby(cur if isinstance(cur, dict) else None).to_dict()
    for k, v in changes.items():
        if k == "slots" and isinstance(v, dict):
            for n, part in v.items():
                try:
                    i = int(n)
                except (TypeError, ValueError) as e:
                    raise ConfigError(f"standby slots: slot numbers 1-{SLOTS}, not {n!r}") from e
                if not 1 <= i <= SLOTS or not isinstance(part, dict) or set(part) - {"name", "look"}:
                    raise ConfigError(f"standby slots {n}: {{name, look}} for slot 1-{SLOTS}")
                out["slots"][i - 1] = {**out["slots"][i - 1], **part}
        else:
            out[k] = v
    parse_standby(out)
    return out
