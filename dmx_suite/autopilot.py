"""Autopilot (v3.4): picks a Move FX + Colour FX + palette + ride settings and changes it on a
timer per mood, from the band's MIDI only (no audio). Also: between songs, hold and the decision log.

Energy (0-1) comes from named inputs by role (drums.BUS): how many `activity` hits a second over the
last few seconds, and how hard. Mood (low / mid / high) is set by a pedal or button, or follows
the energy (with some hysteresis so it doesn't flap). With no drum MIDI, mood is manual only.

A look changes:
- on the mood's timer (e.g. low 60 s, mid 40 s, high 20 s, +- variation), never repeating one of
  the last few looks and always contrasting with the last (look quality rules)
- early on a drum fill followed by a crash: a look change and a colour hit (Flash FX)
- on a build (energy rising fast): faster and bigger; on a breakdown (energy falling): slower, sparser
- between songs: no `activity` input for `gap_s` = song ended, fade to the talking look; a count-in
  (`count_in` hits, evenly spaced) or any activity = song starting, straight back into the show

It never touches haze (looks can't hold haze, rule 5), moves heads only through Move FX (dark
between points), and pauses while MASTER is off (blackout, v11) or a hold is on. Everything uses a
seeded random generator, so a recorded session replays identically.

Every decision is logged (time, energy, mood, look, why) in memory and, per gig, in
logs/decisions-YYYY-MM-DD.jsonl.

Rig config (all optional):
    autopilot:
      moods: {low: 60, mid: 40, high: 20}   # seconds between changes
      variation: 0.2                        # +- share of that, random
      no_repeat: 4                          # not one of the last N looks
      fade: {low: 4, mid: 2, high: 0.5}     # crossfade into a new look, seconds
      energy: {window_s: 4, full_rate: 8}   # G9: weighted hits a second for full mood energy (groove.py)
      fill: {window_s: 1.2, hits: 5, crash_s: 1.0, cooldown_bars: 4, cooldown_s: 8}  # G8: fill = toms + snare
      between:                              # v7 (format 6: gap_s / count_in / talking at the top)
        on: true                            # off: never between songs (DJ-style sets)
        gap_s: 4                            # silence that ends a song
        start: first_hit                    # first_hit | count_in: what starts the next one
        count_in: 4                         # even hits that make a count-in
        min_song_s: 20                      # a gap this soon after a song starts doesn't end it
        fade_in: null                       # null = the LOW fade
        fade_out: null                      # null = the song's mood fade
        ignore: [fcb_pedal]                 # inputs that don't count as activity
        activity_floor: 20                  # gig fixes 19/12/2026 G2: softer hits aren't activity (an input can
                                            # set its own `activity_floor`)
        song_start_hits: 4                  # G2: one input alone needs this many hits in 3 s (or a second input)
        look: {colour: static, palette: white, move: kit, feel: {speed: 0.5}}   # or {scene: id}
      walk_on: {colour: colour_fade, palette: band, move: swim}   # or {scene: id}
      walk_off: {colour: static, palette: warm}
      palettes: [warm, cool, band]          # only these (default: by mood tag)
      seed: gig-1
      fx: {fan: {priority: 4, darkness: exempt}}           # v8: per FX type settings (fxoverrides.py)
      variants: {fan_v1: {of: fan, name: Fan slow}}         # v8: duplicates
      palette_settings: {ice: {priority: 0}}               # v8: palette tiles (0 = excluded)
"""

from __future__ import annotations

import copy
import dataclasses
import json
import logging
import random
import threading
import time
import zlib
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .fixtures import ConfigError

log = logging.getLogger(__name__)

MOODS = ("low", "mid", "high")
TRIGGERS = ("timer", "fill_crash", "mood", "build", "breakdown", "song_end", "song_start", "walk_on", "walk_off",
            "next", "previous", "start", "preset", "standby_exit")  # v27

DEFAULTS: dict[str, Any] = {
    "moods": {"low": 60.0, "mid": 40.0, "high": 20.0},
    "variation": 0.2,
    "no_repeat": 4,
    "fade": {"low": 4.0, "mid": 2.0, "high": 0.5},
    # G9: full_rate = weighted hits / s (kick 1, snare 1, hat 0.5, tom 0.6, cymbal 0.4, x strength) for mood energy 1.0
    "energy": {"window_s": 4.0, "full_rate": 8.0},
    # G8: a fill is toms + snare over 1.5 x the groove's own rate (2+ toms), then a crash; one per cooldown
    "fill": {"window_s": 1.2, "hits": 5, "crash_s": 1.0, "cooldown_bars": 4, "cooldown_s": 8.0},
    # v7: between songs in one block (format 6 had gap_s / count_in / talking at the top; still read)
    "between": {
        "on": True,
        "gap_s": 4.0,  # no activity this long ends a song
        "start": "first_hit",  # first_hit | count_in: what starts the next song
        "count_in": 4,
        "min_song_s": 20.0,  # a gap this soon after a song starts doesn't end it
        "fade_in": None,  # None = the LOW fade
        "fade_out": None,  # None = the song's mood fade
        "ignore": [],  # named input / kit zone ids that don't count as activity
        "activity_floor": 20,  # G2: hits below this velocity aren't activity (an input's own floor wins)
        "song_start_hits": 4,  # G2: a lone input needs this many hits within LONE_WINDOW_S to count
        "look": {"colour": "static", "palette": "white", "move": "kit", "feel": {"speed": 0.5, "fade": 1.0}},
    },
    "walk_on": {"colour": "colour_fade", "palette": "band", "move": "swim", "feel": {"speed": 0.6}},
    "walk_off": {"colour": "static", "palette": "warm", "feel": {"fade": 1.0}},
    "palettes": [],
    "palette_cycle": {},  # v12: default palette cycling for every Colour FX (palcycle.py; empty = its defaults)
    "move_master": {},  # v22: {size_m, default_throw_m, midi_range_m} - the Move FX master size (movemaster.py)
    "head_trim": {},  # v14: {head: {width, throw}, link} - the Move FX per head (headtrim.py; empty = as written)
    "seed": "",
    "darkness": 0,  # v6: % black put into the Autopilot's effects (not a dimmer)
    "set_darkness": {},  # v6: per set {low, mid, high} % (v7: or {mode, value, min, max, time_at_max, hold_s})
    "darkness_mode": "manual",  # v7: manual (the slider / pedal value) | auto (moves between Min and Max)
    "darkness_auto": {"min": 0, "max": 60, "time_at_max": 30, "hold_s": None},  # %, %, % of time; hold None = layer
    # v7 layer timing: together = every layer changes on each look change (v6); staggered = a clock per layer
    "timing": "together",
    "layers": {
        "move": {"every_looks": 1.0, "spread": 25, "locked": False},
        "colour": {"every_looks": 1.0, "spread": 25, "locked": False},
        "palette": {"every_looks": 1.5, "spread": 25, "locked": False},
        "darkness": {"every_looks": 0.5, "spread": 25, "locked": False},
    },
    # v8 FX settings panel (fxoverrides.py): per FX type, duplicates, palette tiles
    "fx": {},
    "variants": {},
    "palette_settings": {},
    # v10: a change of Colour FX crossfades for at most this long (or 1 bar, whichever is shorter), or cuts
    # on the next beat; a change that keeps the Colour FX carries its clock and blends only the colours
    "crossfade_cap_s": 2.0,
    "crossfade_cut_on_beat": False,
    "darkness_exponent": 2.0,  # v10: Darkness in perceived brightness (light = perceived ^ exponent)
    "hold_release_s": 60.0,  # H: a head held by Test / aim with no new aim this long lets go (0 = never)
    # G7: Drum mode - tempo, song start / stop, energy, fills from the kit. None = on when the show has drum inputs
    "drum_mode": None,
}
DRUM_ROLES = ("kick", "snare", "hat", "tom", "cymbal", "activity", "count_in")  # G7: an input that makes a show "drums"
LAYERS: tuple[str, ...] = ("move", "colour", "palette", "darkness")  # v7 (v11: no drum FX layer)
PICK_LAYERS = ("move", "colour", "palette")
SCHEDULE_KEYS = ("every_s", "every_looks", "on")
TARGET_BUSY = {"low": 0.3, "mid": 0.75, "high": 1.15}


def parse_config(d: Any) -> dict[str, Any]:
    """The rig's `autopilot:` block over the defaults, checked."""
    from .quality import merge

    if d is None:
        return copy.deepcopy(DEFAULTS)
    if not isinstance(d, dict):
        raise ConfigError(f"autopilot: settings are {', '.join(DEFAULTS)}")
    d = fold_between(d)
    if set(d) - set(DEFAULTS):
        unknown = sorted(set(d) - set(DEFAULTS))
        hint = (" To leave palettes out, give them priority 0: palette_settings: {gold: {priority: 0}} "
                "(or Claude's exclude_palette)." if any("palette" in b or "exclude" in b for b in unknown) else "")
        raise ConfigError(f"autopilot: unknown setting{'s' if len(unknown) > 1 else ''} {', '.join(unknown)}.{hint} "
                          f"The settings are {', '.join(DEFAULTS)}")
    from .fxbanks import norm_pick

    d = {k: (_norm_look(v, f"autopilot {k}", norm_pick) if k in ("walk_on", "walk_off") else v) for k, v in d.items()}
    if isinstance(d.get("between"), dict) and set(d["between"]) - set(DEFAULTS["between"]):
        raise ConfigError(f"autopilot between: settings are {', '.join(DEFAULTS['between'])}")
    if isinstance(d.get("between"), dict) and "look" in d["between"]:
        d["between"] = {**d["between"], "look": _norm_look(d["between"]["look"], "autopilot between look", norm_pick)}
    lay = d.get("layers")
    if lay is not None:
        if not isinstance(lay, dict) or set(lay) - set(LAYERS):
            raise ConfigError(f"autopilot layers: {', '.join(LAYERS)}")
        fixed = {}
        for k, v in lay.items():
            if not isinstance(v, dict):
                raise ConfigError(f"autopilot layers {k}: {{every_s | every_looks | on: song|set, spread, locked}}")
            base = DEFAULTS["layers"][k]
            if any(x in v for x in SCHEDULE_KEYS):  # a new schedule replaces the default one
                base = {x: y for x, y in base.items() if x not in SCHEDULE_KEYS}
            fixed[k] = {**base, **v}
        d = {**d, "layers": {**DEFAULTS["layers"], **fixed}}
    out = merge(DEFAULTS, d)
    from .fxoverrides import parse as parse_fx

    out["fx"], out["variants"], out["palette_settings"] = parse_fx(d.get("fx"), d.get("variants"),
                                                                   d.get("palette_settings"))
    if lay is not None:
        out["layers"] = copy.deepcopy(d["layers"])
    # a scene replaces the default look (a generated look still merges over it, as in v6)
    if isinstance(d.get("between"), dict) and isinstance(d["between"].get("look"), dict) and "scene" in d["between"]["look"]:
        out["between"]["look"] = d["between"]["look"]
    for k in ("walk_on", "walk_off"):
        if isinstance(d.get(k), dict) and "scene" in d[k]:
            out[k] = d[k]
    for m in MOODS:
        for k in ("moods", "fade"):
            v = out[k].get(m)
            if not isinstance(v, (int, float)) or v < 0 or (k == "moods" and v < 2):
                raise ConfigError(f"autopilot {k} {m}: seconds ({'2 or more' if k == 'moods' else '0 or more'})")
    if out["drum_mode"] is not None and not isinstance(out["drum_mode"], bool):
        raise ConfigError("autopilot drum_mode: true, false, or empty (on when the show has drum inputs)")
    hr = out["hold_release_s"]
    if isinstance(hr, bool) or not isinstance(hr, (int, float)) or not 0 <= hr <= 3600:
        raise ConfigError("autopilot hold_release_s: 0-3600 seconds (0 = held heads never let go by themselves)")
    dk = out["darkness"]
    if isinstance(dk, bool) or not isinstance(dk, (int, float)) or not 0 <= dk <= 100:
        raise ConfigError("autopilot darkness: 0-100 (%)")
    sd = out["set_darkness"]
    if not isinstance(sd, dict) or set(sd) - set(MOODS):
        raise ConfigError("autopilot set_darkness: {low, mid, high} each 0-100 (%) or {mode, value, min, max, time_at_max}")
    for m, v in sd.items():
        if v is None or (_num(v) is not None and 0 <= v <= 100):
            continue
        if not isinstance(v, dict):
            raise ConfigError(f"autopilot set_darkness {m}: 0-100 (%) or {{mode, value, min, max, time_at_max, hold_s}}")
        _check_darkness_auto(v, f"autopilot set_darkness {m}", allow={"mode", "value"})
    if out["darkness_mode"] not in DARKNESS_MODES:
        raise ConfigError("autopilot darkness_mode: manual or auto")
    _check_darkness_auto(out["darkness_auto"], "autopilot darkness_auto")
    cap = out["crossfade_cap_s"]
    if _num(cap) is None or not 0 <= cap <= 30:
        raise ConfigError("autopilot crossfade_cap_s: 0-30 s")
    if not isinstance(out["crossfade_cut_on_beat"], bool):
        raise ConfigError("autopilot crossfade_cut_on_beat: true or false")
    ex = out["darkness_exponent"]
    if _num(ex) is None or not 1.0 <= ex <= 4.0:
        raise ConfigError("autopilot darkness_exponent: 1.0-4.0 (2.0 = square law)")
    if not 0 <= float(out["variation"]) <= 0.9:
        raise ConfigError("autopilot variation: 0-0.9")
    if not isinstance(out["no_repeat"], int) or not 0 <= out["no_repeat"] <= 50:
        raise ConfigError("autopilot no_repeat: 0-50 looks")
    if out.get("palette_cycle"):  # v12
        from .palcycle import check as check_cycle

        out["palette_cycle"] = check_cycle(out["palette_cycle"], "autopilot palette_cycle")
    from .headtrim import parse as parse_trim

    out["head_trim"] = parse_trim(out.get("head_trim"))  # v14
    from .movemaster import parse as parse_master

    out["move_master"] = parse_master(out.get("move_master"))  # v22
    if out["timing"] not in TIMINGS:
        raise ConfigError("autopilot timing: together or staggered")
    for k, v in out["layers"].items():
        bad = set(v) - {*SCHEDULE_KEYS, "spread", "locked"}
        if bad:
            raise ConfigError(f"autopilot layers {k}: settings are every_s, every_looks, on, spread, locked")
        sched = [x for x in SCHEDULE_KEYS if x in v]
        if len(sched) != 1:
            raise ConfigError(f"autopilot layers {k}: one of every_s, every_looks or on")
        if "every_s" in v and (_num(v["every_s"]) is None or not 2 <= v["every_s"] <= 3600):
            raise ConfigError(f"autopilot layers {k} every_s: 2-3600 s")
        if "every_looks" in v and (_num(v["every_looks"]) is None or not 0.1 <= v["every_looks"] <= 50):
            raise ConfigError(f"autopilot layers {k} every_looks: 0.1-50 looks")
        if "on" in v and v["on"] not in ("song", "set"):
            raise ConfigError(f"autopilot layers {k} on: song or set")
        if _num(v.get("spread", 0)) is None or not 0 <= v.get("spread", 0) <= 50:
            raise ConfigError(f"autopilot layers {k} spread: 0-50 (%)")
        if not isinstance(v.get("locked", False), bool):
            raise ConfigError(f"autopilot layers {k} locked: true or false")
    b = out["between"]
    if not isinstance(b["on"], bool):
        raise ConfigError("autopilot between on: true or false")
    if _num(b["gap_s"]) is None or b["gap_s"] < 1:
        raise ConfigError("autopilot between gap_s: 1 s or more")
    if b["start"] not in START_MODES:
        raise ConfigError(f"autopilot between start: {' or '.join(START_MODES)}")
    if isinstance(b["count_in"], bool) or not isinstance(b["count_in"], int) or not 2 <= b["count_in"] <= 8:
        raise ConfigError("autopilot between count_in: 2-8 hits")
    if _num(b["min_song_s"]) is None or not 0 <= b["min_song_s"] <= 600:
        raise ConfigError("autopilot between min_song_s: 0-600 s")
    for k in ("fade_in", "fade_out"):
        if b[k] is not None and (_num(b[k]) is None or not 0 <= b[k] <= 30):
            raise ConfigError(f"autopilot between {k}: 0-30 s, or empty for the default")
    if not isinstance(b["ignore"], list) or not all(isinstance(x, str) and x for x in b["ignore"]):
        raise ConfigError("autopilot between ignore: a list of input ids")
    if isinstance(b["activity_floor"], bool) or not isinstance(b["activity_floor"], int) or not 0 <= b["activity_floor"] <= 127:
        raise ConfigError("autopilot between activity_floor: a velocity 0-127")
    if (isinstance(b["song_start_hits"], bool) or not isinstance(b["song_start_hits"], int)
            or not 2 <= b["song_start_hits"] <= 16):
        raise ConfigError("autopilot between song_start_hits: 2-16 hits")
    for k, p in (("between look", b["look"]), ("walk_on", out["walk_on"]), ("walk_off", out["walk_off"])):
        check_look(p, f"autopilot {k}")
    return out


def check_look(p: Any, where: str) -> None:
    """A between-songs / walk / v27 standby look: a generated pick {colour, move, palette, feel} or {scene: id}."""
    from .fxbanks import BY_ID

    if not isinstance(p, dict):
        raise ConfigError(f"{where}: a look {{colour, move, palette, feel}} or {{scene: id}}")
    if "scene" in p:
        if set(p) != {"scene"} or not isinstance(p["scene"], str) or not p["scene"]:
            raise ConfigError(f"{where}: {{scene: <scene id>}} on its own")
        return
    for bank in ("move", "colour"):
        if p.get(bank) and p[bank] not in BY_ID:
            raise ConfigError(f"{where}: unknown FX item {p[bank]!r}")
        if p.get(bank) and BY_ID[p[bank]].bank != bank:  # v10: the builder's banks (never a Flash FX)
            raise ConfigError(f"{where} {bank}: {p[bank]!r} is a {BY_ID[p[bank]].bank} FX, not a {bank} FX")
    _check_look_pick(p, where)


LOOK_KEYS = {"colour", "move", "palette", "feel", "bank_feel"}  # v11: no drum (format 11 drops it)


def _check_look_pick(p: dict[str, Any], where: str) -> None:
    """v10: a generated between-songs / walk look (the Between songs builder): only pick keys, a palette
    name, Feel values in range."""
    from .fxbanks import RANGES

    if set(p) - LOOK_KEYS:
        raise ConfigError(f"{where}: a look has {', '.join(sorted(LOOK_KEYS))} (or {{scene: id}})")
    if p.get("palette") is not None and (not isinstance(p["palette"], str) or not p["palette"]):
        raise ConfigError(f"{where} palette: a palette name")
    feel = p.get("feel")
    if feel is None:
        return
    if not isinstance(feel, dict) or set(feel) - set(RANGES):
        raise ConfigError(f"{where} feel: {', '.join(RANGES)}")
    for f, v in feel.items():
        lo, hi = RANGES[f]
        if _num(v) is None or not lo <= v <= hi:
            raise ConfigError(f"{where} feel {f}: {lo:g}-{hi:g}")


HOLD_MODES = ("exit", "song", "look")  # v15: a held look ends when exited / at the next between-songs gap / after a look
# blocks that merge one level down (v14: head_trim, v22: move_master)
MERGED = ("between", "set_darkness", "darkness_auto", "head_trim", "move_master")


def merge_settings(cur: dict[str, Any] | None, changes: dict[str, Any]) -> dict[str, Any]:
    """A rig's `autopilot:` block with some settings changed (page, Claude). Blocks merge one level down
    (between, set_darkness, darkness_auto; layers per layer, a layer's schedule replaced whole); the rest
    replace. Checked with parse_config; old top-level between keys are folded in first."""
    out = fold_between(dict(cur or {}))
    for k, v in fold_between(dict(changes)).items():
        if k == "layers" and isinstance(v, dict):
            lay = dict(out.get("layers") or {})
            for name, x in v.items():
                old = dict(lay.get(name) or {})
                if isinstance(x, dict) and any(s in x for s in SCHEDULE_KEYS):
                    old = {a: b for a, b in old.items() if a not in SCHEDULE_KEYS}
                lay[name] = {**old, **x} if isinstance(x, dict) else x
            out["layers"] = lay
        elif k in MERGED and isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = {**out[k], **v}
        else:
            out[k] = v
    parse_config(out)
    return out


DARKNESS_MODES = ("manual", "auto")
AUTO_KEYS = ("min", "max", "time_at_max", "hold_s")


def _check_darkness_auto(d: Any, where: str, allow: set[str] | None = None) -> None:
    keys = set(AUTO_KEYS) | (allow or set())
    if not isinstance(d, dict) or set(d) - keys:
        raise ConfigError(f"{where}: {', '.join(sorted(keys))}")
    if "mode" in d and d["mode"] not in DARKNESS_MODES:
        raise ConfigError(f"{where} mode: manual or auto")
    for k in ("value", "min", "max", "time_at_max"):
        if d.get(k) is not None and (_num(d[k]) is None or not 0 <= d[k] <= 100):
            raise ConfigError(f"{where} {k}: 0-100 (%)")
    if d.get("hold_s") is not None and (_num(d["hold_s"]) is None or not 0 <= d["hold_s"] <= 3600):
        raise ConfigError(f"{where} hold_s: 0-3600 s, or empty for the Darkness layer's interval")
    if d.get("min") is not None and d.get("max") is not None and d["min"] > d["max"]:
        raise ConfigError(f"{where}: min is above max")


START_MODES = ("first_hit", "count_in")
TIMINGS = ("together", "staggered")
OLD_BETWEEN = {"gap_s": "gap_s", "count_in": "count_in", "talking": "look"}  # format 6 top-level keys


def fold_between(d: dict[str, Any]) -> dict[str, Any]:
    """Format 6 kept gap_s / count_in / talking at the top of `autopilot:`; v7 keeps them in `between:`.
    Old keys are moved in (a value already in `between:` wins). Used by the 6 -> 7 step and parse_config."""
    if not any(k in d for k in OLD_BETWEEN):
        return d
    d = dict(d)
    b = dict(d.get("between") or {}) if isinstance(d.get("between"), dict) else {}
    for old, new in OLD_BETWEEN.items():
        if old in d:
            v = d.pop(old)
            b.setdefault(new, v)
    d["between"] = b
    return d


def _num(v: Any) -> float | None:
    return None if isinstance(v, bool) or not isinstance(v, (int, float)) else float(v)


def _norm_look(v: Any, where: str, norm_pick: Callable[[Any, str], Any]) -> Any:
    if isinstance(v, dict) and "scene" in v:
        return v  # a pre-built scene, played as authored
    return norm_pick(v, where)


# ---------------------------------------------------------------------- energy


LONE_WINDOW_S = 3.0  # G2: one input's hits within this count together; a second input within this joins a song start
GHOST_S = 10.0  # G2: between songs, one input with no other kit input for longer than this is a possible ghost


class Energy:
    """Energy 0-1 from named input hits by role, plus fill and count-in detection.

    G2 (gig 18/12/2026: one pad's stray low notes kept the between-songs look out): `activity` hits below the
    activity floor (the input's own, else between `activity_floor`) aren't activity, and the gap timer / song start
    use `last_activity`, which applies the lone-input rule."""

    def __init__(self, bus: Any, cfg: dict[str, Any]) -> None:
        self.bus = bus
        self.cfg = cfg
        self.history: deque[tuple[float, float]] = deque(maxlen=400)  # (time, song energy), for build/breakdown
        from .groove import Groove

        self.groove = Groove()  # G8 / G9: this song's groove baseline
        self.bar_s: float | None = None  # G8 / G9: a bar in seconds while a tempo is known (the Autopilot sets it)
        self.label: Callable[[str], str] | None = None  # G8: input id -> its name and kit zone (the app sets it)

    def ignored(self) -> set[str]:
        """v7: inputs that don't count as activity (Between songs › Ignore inputs)."""
        return set((self.cfg.get("between") or {}).get("ignore") or ())

    def floor(self, h: Any) -> int:
        """G2: the velocity an activity hit needs (the input's own floor, else between `activity_floor`)."""
        f = getattr(h, "floor", None)
        return int((self.cfg.get("between") or {}).get("activity_floor", 20) if f is None else f)

    def counts(self, h: Any, role: str | None = "activity") -> bool:
        """Not an ignored input, and (for activity) at or above the activity floor."""
        if h.input in self.ignored():
            return False
        return role != "activity" or getattr(h, "velocity", 127) >= self.floor(h)

    def recent(self, role: str, now: float, window_s: float) -> list[Any]:
        return [h for h in self.bus.recent(role, now, window_s) if self.counts(h, role)]

    def last(self, role: str, now: float) -> Any:
        for h in reversed(self.bus.recent(role, now, 1e9)):
            if self.counts(h, role):
                return h
        return None

    def qualifies(self, h: Any, hits: list[Any], join_s: float) -> bool:
        """G2 lone-input rule: an activity hit counts if another input played within `join_s` before it (or since),
        or it is one of `song_start_hits` hits from its input within LONE_WINDOW_S."""
        if any(x.input != h.input and x.time >= h.time - join_s for x in hits):
            return True
        need = int((self.cfg.get("between") or {}).get("song_start_hits", 4))
        same = sum(1 for x in hits if x.input == h.input and h.time - LONE_WINDOW_S <= x.time <= h.time)
        return same >= need

    def last_activity(self, now: float, after: float | None, between: bool) -> Any:
        """G2: the newest activity hit after `after` that ends a gap: in a song, another input within the gap time
        (the kit is still playing) or the lone-input count; between songs, a second input within LONE_WINDOW_S or the
        count. None when nothing newer qualifies."""
        b = self.cfg.get("between") or {}
        join = LONE_WINDOW_S if between else max(LONE_WINDOW_S, float(b.get("gap_s", 4)))
        hits = self.recent("activity", now, join + LONE_WINDOW_S + max(0.0, now - after if after is not None else 30.0))
        for h in reversed(hits):
            if after is not None and h.time <= after:
                return None
            if self.qualifies(h, hits, join):
                return h
        return None

    def ghosts(self, now: float, since: float) -> list[dict[str, Any]]:
        """G2: between songs (since `since`), inputs sending hits (any velocity) with no other kit input for more than
        GHOST_S: possible ghost notes / crosstalk. [{input, hits, since_s, velocity}]."""
        ign = self.ignored()
        hits = [h for h in self.bus.recent(None, now, max(0.0, now - since) + 1e-6) if h.input not in ign and h.time >= since]
        out = []
        for inp in dict.fromkeys(h.input for h in hits):
            mine = [h for h in hits if h.input == inp]
            if now - mine[-1].time > LONE_WINDOW_S:
                continue  # stopped
            others = [h.time for h in hits if h.input != inp]
            start = max([since, *others])
            run = [h for h in mine if h.time > start]
            if run and now - run[0].time > GHOST_S:
                out.append({"input": inp, "hits": len(run), "since_s": round(now - run[0].time, 1),
                            "velocity": max(h.velocity for h in run)})
        return out

    def rates(self, now: float) -> tuple[float, float, float]:
        """G9: (weighted hits / s, raw hits / s, tom + snare strength / s) over the energy window (G8: a soft ghost
        note counts its strength, so a busy ghost-note groove doesn't raise the fill bar)."""
        from .groove import fill_hits, weighted_rate

        w = float(self.cfg["energy"]["window_s"])
        hits = self.recent("activity", now, w)
        fills = fill_hits([h for h in self.bus.recent(None, now, w) if self.counts(h, None)])
        return weighted_rate(hits, w), len(hits) / w, sum(float(h.strength) for h in fills) / w

    def level(self, now: float) -> float:
        """G9 mood energy (absolute): weighted hits / s over `full_rate`. Drives LOW / MID / HIGH."""
        rate, _, _ = self.rates(now)
        return round(min(1.0, rate / float(self.cfg["energy"]["full_rate"])), 3)

    def song_level(self, now: float) -> float:
        """G9 song energy (relative to this song's groove): 0.6 at the groove, 1.0 at 1.5 x. Drives builds /
        breakdowns."""
        rate, _, _ = self.rates(now)
        return self.groove.song_energy(rate)

    def sample(self, now: float, learn: bool = True) -> float:
        """Each tick: learn the groove (while playing) and keep the song-energy history; returns mood energy."""
        rate, _, fill = self.rates(now)
        if learn and self.groove.update(now, rate, fill, self.bar_s, float(self.cfg["energy"]["window_s"])):
            self.history.clear()  # the baseline just came in: builds / breakdowns count from here
        se = self.groove.song_energy(rate)
        if not self.history or now - self.history[-1][0] >= 0.5:
            self.history.append((now, se))
        return round(min(1.0, rate / float(self.cfg["energy"]["full_rate"])), 3)

    def trend(self, now: float, back_s: float = 8.0) -> float:
        """Song energy now minus the average a few seconds ago (+ = building, - = breaking down)."""
        old = [e for t, e in self.history if now - back_s - 2 <= t <= now - back_s + 2]
        if not old or not self.history:
            return 0.0
        return self.history[-1][1] - sum(old) / len(old)

    def is_crash(self, h: Any) -> bool:
        """G8: a crash: a cymbal-role input named / zoned crash; ride and hats never. A cymbal with neither name
        counts (a generic kit)."""
        if "cymbal" not in h.roles or "hat" in h.roles:
            return False
        label = (self.label(h.input) if self.label is not None else h.input).lower()
        if "crash" in label:
            return True
        return not any(w in label for w in ("ride", "hat", "hh", "bell", "china", "splash"))

    def fill_then_crash(self, now: float, since: float) -> Any:
        """G8: a drum fill (tom + snare hits only, over 1.5 x the groove's own tom + snare rate (by strength), 2+ toms,
        at least `hits`) then a crash, since `since`. The crash hit, else None."""
        f = self.cfg["fill"]
        win = float(f["window_s"])
        need = self.groove.fill_threshold()
        for crash in self.bus.recent("cymbal", now, max(0.05, now - since)):
            if not self.is_crash(crash) or not self.counts(crash, None):
                continue
            before = [h for h in self.bus.recent(None, crash.time, win + float(f["crash_s"]))
                      if ("snare" in h.roles or "tom" in h.roles) and h.time < crash.time and self.counts(h, None)]
            if not before or crash.time - before[-1].time > float(f["crash_s"]):
                continue
            fill = [h for h in before if h.time >= before[-1].time - win]
            toms = sum(1 for h in fill if "tom" in h.roles)
            span = fill[-1].time - fill[0].time
            # strength / s over the fill itself (as the groove's tom + snare rate)
            rate = sum(float(h.strength) for h in fill[1:]) / span if span > 0 else float("inf")
            if len(fill) >= int(f["hits"]) and toms >= 2 and rate > need:
                return crash
        return None

    def count_in(self, now: float) -> bool:
        """`count_in` hits with the count_in role, evenly spaced (within 25 %), just now."""
        n = int(self.cfg["between"]["count_in"])
        hits = self.recent("count_in", now, 6.0)[-n:]
        if len(hits) < n:
            return False
        gaps = [b.time - a.time for a, b in zip(hits, hits[1:])]
        mean = sum(gaps) / len(gaps)
        return 0.2 <= mean <= 1.5 and all(abs(g - mean) <= 0.25 * mean for g in gaps) and now - hits[-1].time <= 2 * mean


# ---------------------------------------------------------------------- decisions


@dataclass
class Decision:
    time: float
    energy: float
    mood: str
    trigger: str
    look: dict[str, Any]
    why: str
    candidates: int = 0
    rejected: int = 0
    score: float = 0.0
    layers: tuple[str, ...] = ()  # v7: the layers this change swapped (empty = a whole look)
    palette_moods: tuple[str, ...] = ()  # v12: the moods the picked palette is set to play in

    def to_dict(self) -> dict[str, Any]:
        d = {"time": self.time, "energy": self.energy, "mood": self.mood, "trigger": self.trigger, "look": self.look,
             "why": self.why, "candidates": self.candidates, "rejected": self.rejected, "score": round(self.score, 3)}
        if self.layers:
            d["layers"] = list(self.layers)
        if self.palette_moods:
            d["palette_moods"] = list(self.palette_moods)
        return d


@dataclass
class State:
    on: bool = False
    hold: bool = False
    mood: str = "mid"
    mood_manual: bool = False
    between: bool = False  # between songs (talking look)
    last_change: float = 0.0
    next_change: float = 0.0
    last_activity: float | None = None
    pick: Any = None
    history: list[Any] = field(default_factory=list)  # picks played, newest last
    allowed: list[str] | None = None  # preset ids the autopilot may use (V3.5 presets), None = any
    layer_next: dict[str, float] = field(default_factory=dict)  # v7 staggered: when each clocked layer changes
    locks: dict[str, bool] = field(default_factory=dict)  # v7: live lock per layer (over the rig's `locked`)
    song_start: float | None = None  # v7: when this song started (min_song_s)
    # v15: a saved look held (Looks): its preset id and name, since when, until what (exit / song / look), and what was
    # playing before when the Autopilot was off (the app puts that back on exit). `hold` is on while a look is held.
    held_look: str | None = None
    held_name: str = ""
    held_since: float = 0.0
    hold_mode: str = "exit"
    held_from: Any = None
    paused_at: float | None = None  # v27: STANDBY is on (since then): everything waits, clocks moved on at the end
    between_since: float | None = None  # G2: when the between-songs look came in
    last_reset: Any = None  # G2: the hit that last reset the gap timer (drums.Hit)
    last_fill: float | None = None  # G8: the last fill + crash change (the cooldown runs from it)
    fill_suppressed: int = 0  # G8: fill + crash triggers inside the cooldown (counted, no change)
    between_why: str = ""  # G7: gap (kit gap detection) | manual (the Between look button) | walk_off
    snap_at: float | None = None  # G7: a due timer waiting for the next bar (a tempo is known)


class Autopilot:
    """Drives `play(pick, fade_s)` (the app's ride_play). Call tick(now) a few times a second."""

    def __init__(self, play: Callable[[Any, float], Any], rig_auto: Callable[[], Any], palettes: Callable[[], dict[str, Any]],
                 quality: Callable[[], Any], bus: Any, cfg: dict[str, Any] | None = None, log_dir: Path | None = None,
                 master_off: Callable[[], bool] | None = None,
                 ratings: Callable[[], dict[str, int]] | None = None,
                 presets: Callable[[], dict[str, Any]] | None = None,
                 darkness_step: Callable[[float, str], Any] | None = None,
                 playing: Callable[[], Any] | None = None,
                 play_scene: Callable[[str, float], Any] | None = None, lock: Any = None) -> None:
        self.play = play
        self.rig_auto = rig_auto
        self.palettes = palettes  # key -> {name, tags, moods, resolved}
        self.palette_warning = ""  # v12: no palette enabled for the current mood (shown on the Autopilot page)
        self.fx_warnings: dict[str, str] = {}  # v22: no Move / Colour FX on for the current set (bank -> warning)
        self.quality = quality
        self.bus = bus
        self.cfg = cfg or copy.deepcopy(DEFAULTS)
        self.energy = Energy(bus, self.cfg)
        self.log_dir = log_dir
        self.master_off = master_off or (lambda: False)
        self.ratings = ratings or (lambda: {})  # look key -> +1 liked / -1 disliked / -2 banned (V3.5)
        self.presets = presets or (lambda: {})  # preset id -> pick dict (V3.5)
        self.darkness_step = darkness_step  # v7: the Darkness layer's change (Auto darkness moves on it)
        self.playing = playing or (lambda: None)  # v7: the look on the page before the autopilot played one
        self.play_scene = play_scene  # v7: a pre-built scene as the between-songs / walk look, played as authored
        self.input_name: Callable[[str], str] | None = None  # G2: an input id -> its name (the app sets it)
        self.st = State()
        self.decisions: deque[Decision] = deque(maxlen=500)
        self._tempo_notes: deque[tuple[float, float, str]] = deque(maxlen=20)  # v26.2: tempo locks, logged on tick
        self.rng = random.Random(zlib.crc32(str(self.cfg.get("seed") or "autopilot").encode()))
        # audit H1: the app passes the show controller's lock, so a look change (this lock, then the show's) and a
        # manual pick (the show's, then this one) can never wait on each other
        self._lock = lock if lock is not None else threading.RLock()
        self._last_tick = 0.0
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.on_held_end: Callable[[float, str], Any] | None = None  # v15: the app ends a held look (time, hold mode)
        self.on_release_holds: Callable[[str], Any] | None = None  # H: Autopilot start / Next look let held heads go
        self.drums_present = True  # G7: the show has drum inputs (the app sets it); drum_mode None follows it
        self.bar_wait: Callable[[float], float | None] | None = None  # G7: seconds to the next bar, None = no tempo
        self.bar_len: Callable[[], float | None] | None = None  # G8 / G9: a bar in seconds, None = no tempo
        self._groove_song: float | None = None  # G9: the song the groove baseline is learning

    # ------------------------------------------------------------------ controls (pedals, buttons, Claude)

    @property
    def drum_mode(self) -> bool:
        """G7: Drum mode - the kit drives tempo, song start / stop, energy and fills. Off: plain Autopilot (layer timers
        on the clock at the manual mood; drum hits change nothing). The rig's `drum_mode`, else on with drum inputs."""
        v = self.cfg.get("drum_mode")
        return self.drums_present if v is None else bool(v)

    def _leave_between(self) -> None:
        self.st.between, self.st.between_since, self.st.between_why = False, None, ""

    def between_look(self, on: bool | None, now: float) -> str:
        """G7: the Between look button / pedal (manual between songs): plays the between-songs look and holds it until
        pressed again or Next look. With Drum mode on the kit's next song also ends it (G2 rules)."""
        with self._lock:
            want = (not self.st.between) if on is None else bool(on)
            if want and not self.cfg["between"]["on"]:
                raise ValueError("Between songs is off: turn it on first (Autopilot › Between songs)")
            if want == self.st.between:
                return f"between songs look {'on' if want else 'off'}"
            if want:
                self.st.between, self.st.between_since, self.st.between_why = True, now, "manual"
                self._play_look(self.cfg["between"]["look"], now, "song_end", "between songs (button)", self._fade_in())
            else:
                self._leave_between()
                self.st.song_start = now
                fo = self.cfg["between"].get("fade_out")
                if self.st.on:
                    self.change(now, "song_start", extra="between songs off (button)", fade=None if fo is None else float(fo))
            return f"between songs look {'on' if want else 'off'}"

    def set_on(self, on: bool, now: float) -> None:
        started = False
        with self._lock:
            if self.st.held_look is not None and on != self.st.on:  # v15: switching the Autopilot ends a held look
                self.release()
            if on and not self.st.on:
                self.st.on = True
                self.st.last_activity = None
                self._leave_between()  # G7: a fresh start is never stuck between songs
                self.st.song_start = now
                self.change(now, "start")
                started = True
            elif not on:
                self.st.on = False
        if started:
            self._release_holds("Autopilot started")

    def _release_holds(self, why: str) -> None:
        """H: held heads (Test, aim) go back to the Autopilot. Outside the Autopilot's lock (the engine takes its own)."""
        if self.on_release_holds is not None:
            try:
                self.on_release_holds(why)
            except Exception:  # noqa: BLE001 - a release must never stop a look change
                log.exception("releasing held heads failed")

    def set_mood(self, mood: str | None, now: float) -> None:
        """A mood by pedal or button (None = back to following the energy)."""
        with self._lock:
            if mood is None:
                self.st.mood_manual = False
                return
            if mood not in MOODS:
                raise ValueError("mood is low, mid or high")
            changed = mood != self.st.mood
            self.st.mood, self.st.mood_manual = mood, True
            if changed and self.st.on and not self.st.hold:
                self.change(now, "mood")

    def mood_step(self, way: int, now: float) -> str:
        i = max(0, min(2, MOODS.index(self.st.mood) + way))
        self.set_mood(MOODS[i], now)
        return self.st.mood

    def pause(self, on: bool, now: float) -> None:
        """v27 STANDBY: the Autopilot keeps its state underneath (mood, set, held look) and waits - no look changes,
        no energy following, no between-songs or song-start detection, held-look timers stopped. When STANDBY ends
        every clock moves on by the time it was paused, and the last hit is forgotten so the gap that was standby
        isn't read as the end of a song."""
        with self._lock:
            st = self.st
            if on and st.paused_at is None:
                st.paused_at = now
            elif not on and st.paused_at is not None:
                gap = max(0.0, now - st.paused_at)
                st.paused_at = None
                st.next_change += gap
                for k in st.layer_next:
                    st.layer_next[k] += gap
                if st.held_look is not None:
                    st.held_since += gap
                if st.song_start is not None:
                    st.song_start += gap
                st.last_activity = None
                self._last_tick = now

    @property
    def paused(self) -> bool:
        return self.st.paused_at is not None

    def set_hold(self, on: bool) -> None:
        with self._lock:
            self.st.hold = on

    # ------------------------------------------------------------------ v15: a saved look held (Looks)

    def hold_look(self, key: str, name: str, mode: str | None, now: float, held_from: Any = None) -> None:
        """Hold a saved look: the Autopilot stops changing the look until it's exited. Swapping to another look keeps
        what was playing before the first one and the hold mode (unless one is given)."""
        with self._lock:
            mode = mode or (self.st.hold_mode if self.st.held_look is not None else "exit")
            if mode not in HOLD_MODES:
                raise ValueError("hold is exit, song or look")
            if self.st.held_look is None:
                self.st.held_from = held_from
            self.st.held_look, self.st.held_name, self.st.held_since, self.st.hold_mode = key, name, now, mode
            self.st.hold = True

    def set_hold_mode(self, mode: str) -> None:
        if mode not in HOLD_MODES:
            raise ValueError("hold is exit, song or look")
        with self._lock:
            self.st.hold_mode = mode

    def release(self) -> Any:
        """End a held look (no new look here: the app decides what plays). Returns what was playing before it."""
        with self._lock:
            frm = self.st.held_from
            self.st.held_look, self.st.held_name, self.st.held_from = None, "", None
            self.st.hold = False
            return frm

    def _held_due(self, now: float) -> str | None:
        """A held look whose hold has run out: "look" after the set's look time, "song" at the next between-songs gap
        (activity since it was held, then none for the gap time). Returns the hold mode, or None."""
        with self._lock:
            st = self.st
            if st.held_look is None:
                return None
            if st.hold_mode == "look":
                return "look" if now - st.held_since >= float(self.cfg["moods"][st.mood]) else None
            if st.hold_mode == "song":
                last = self.energy.last_activity(now, None, False)  # G2: floor + lone-input rule
                if last is not None and last.time > st.held_since and now - last.time >= float(self.cfg["between"]["gap_s"]):
                    return "song"
            return None

    def next(self, now: float) -> None:
        with self._lock:
            self._leave_between()  # G7: Next look ends between songs (the timers run again after it)
            self.st.snap_at = None
            self.change(now, "next")
        self._release_holds("Next look")

    def previous(self, now: float) -> None:
        with self._lock:
            if len(self.st.history) >= 2:
                self.st.history.pop()
                pick = self.st.history[-1]
                self._play(pick, now, "previous", "back to the look before", 0, 0, 0.0)

    def walk(self, which: str, now: float) -> None:
        """Walk-on or walk-off look (button, pedal, or setlist start/end)."""
        with self._lock:
            self.st.between = which == "walk_off"
            self.st.between_since = now if self.st.between else None  # G2: ghost detection counts from here
            self.st.between_why = "walk_off" if self.st.between else ""
            self._play_look(self.cfg[which], now, which, f"{which.replace('_', '-')} look", self._fade_in())

    def _fade_in(self) -> float:
        v = self.cfg["between"].get("fade_in")
        return float(self.cfg["fade"]["low"]) if v is None else float(v)

    def _play_look(self, look: dict[str, Any], now: float, trigger: str, why: str, fade: float) -> Decision:
        """A between-songs / walk look: generated ({colour, move, palette, feel}) or, v7, a pre-built scene
        played as authored (no Darkness, no layer timing)."""
        from .fxbanks import Pick

        scene = look.get("scene") if isinstance(look, dict) else None
        if scene and self.play_scene is not None:
            try:
                self.play_scene(str(scene), fade)
                d = Decision(now, self.energy.level(now), self.st.mood, trigger, {"scene": scene}, f"{why}: scene {scene}")
                self.st.last_change = now
                self.decisions.append(d)
                self._log(d)
                return d
            except Exception as e:  # a missing scene mustn't leave the rig on the last song's look
                log.warning("autopilot %s scene %s refused: %s", trigger, scene, e)
                why += f" (scene {scene} refused: {e})"
                look = DEFAULTS["between"]["look"] if trigger == "song_end" else DEFAULTS[trigger]
        return self._play(Pick.from_dict(look), now, trigger, why, 0, 0, 0.0, fade=fade)

    def locked(self, layer: str) -> bool:
        """v7: a layer held while the others change (live lock over the rig's `locked`)."""
        with self._lock:
            v = self.st.locks.get(layer)
            return bool(self.cfg["layers"][layer].get("locked")) if v is None else v

    def is_on(self) -> bool:
        with self._lock:
            return self.st.on

    def current_pick(self) -> Any:
        with self._lock:
            return self.st.pick

    def note_manual_pick(self, pick: Any, now: float) -> bool:
        """A look picked by hand on the Ride page while the autopilot runs: it carries on from it (the next change
        a mood's time from now). Under the autopilot lock, so the autopilot thread never sees half of it."""
        with self._lock:
            st = self.st
            if not st.on:
                return False
            st.history.append(pick)
            st.pick = pick
            st.next_change = now + float(self.cfg["moods"][st.mood])
            return True

    def set_lock(self, layer: str, on: bool | None = None) -> bool:
        """Lock or unlock a layer (None toggles). Live only; the rig's `locked` is the start-up value."""
        if layer not in LAYERS:
            raise ValueError(f"layer is one of {', '.join(LAYERS)}")
        with self._lock:
            on = not self.locked(layer) if on is None else bool(on)
            self.st.locks[layer] = on
            return on

    def limit_to(self, preset_ids: list[str] | None) -> None:
        """Only these presets ("only these looks for this song"); None = any look."""
        with self._lock:
            self.st.allowed = list(preset_ids) if preset_ids else None

    # ------------------------------------------------------------------ the loop

    def note_tempo(self, bpm: float, source: str, now: float) -> None:
        """The tempo locked (tap, count-in, groove ...): noted in the decision log on the next tick. Called from
        the tempo clock's thread under its lock, so it only queues."""
        self._tempo_notes.append((now, bpm, source))

    def _log_tempo(self) -> None:
        while self._tempo_notes:
            t, bpm, source = self._tempo_notes.popleft()
            d = Decision(t, self.energy.level(t), self.st.mood, "tempo", {}, f"tempo locked {bpm:.1f} BPM ({source})")
            self.decisions.append(d)
            self._log(d)

    def tick(self, now: float) -> Decision | None:
        if self.st.paused_at is not None:  # v27 STANDBY: everything waits (pause() moves the clocks on at the end)
            with self._lock:
                self._log_tempo()
            return None
        due = self._held_due(now)
        if due is not None and self.on_held_end is not None:  # outside the lock: the app may play a show or scene
            self.on_held_end(now, due)
        with self._lock:
            self._log_tempo()
            st = self.st
            drums = self.drum_mode  # G7: off = plain Autopilot, drum hits change nothing
            try:
                self.energy.bar_s = self.bar_len() if self.bar_len is not None and drums else None
            except Exception:  # noqa: BLE001 - no tempo: 2 s bars
                self.energy.bar_s = None
            if st.song_start != self._groove_song:  # G9: a new song learns its own groove
                self._groove_song = st.song_start
                self.energy.groove.reset(now)
            e = self.energy.sample(now, learn=drums and st.on and not st.between)
            if not st.on:
                return None
            b = self.cfg["between"]
            if st.between and not b["on"] and st.between_why != "walk_off":  # G7: switched off while between songs
                self._leave_between()
            last = self.energy.last("activity", now) if drums else None  # v7: ignored inputs don't count
            if not st.mood_manual and last is not None:
                self._follow_energy(e)
            if self.master_off():  # MASTER off: the rig is dark (v11: a blackout but the kick light); the autopilot waits
                st.next_change = max(st.next_change, now + 1.0)
                for k in st.layer_next:
                    st.layer_next[k] = max(st.layer_next[k], now + 1.0)
                self._last_tick = now
                return None
            since = self._last_tick or now
            self._last_tick = now
            # G2: what resets the gap timer / starts a song: activity at or above the floor, and not one input alone
            # (another input with it, or song_start_hits from it within LONE_WINDOW_S); a count-in always does
            act = self.energy.last_activity(now, st.last_activity, st.between) if drums else None
            if drums and act is None and st.last_activity is None and not st.between:
                act = self.energy.last("activity", now)  # the first hit after start-up starts the gap timer
            counted = drums and st.between and self.energy.count_in(now)
            if act is not None or counted:
                if act is not None:
                    st.last_activity, st.last_reset = act.time, act
                else:
                    st.last_activity = now
                if st.between and (b["start"] == "first_hit" or counted):  # song starting (v7: count_in mode waits)
                    self._leave_between()
                    st.song_start = now
                    why = "count-in" if counted else (
                        "first hits after the gap" + (f" ({act.input})" if act is not None else ""))
                    fo = b.get("fade_out")
                    return self.change(now, "song_start", extra=why, fade=None if fo is None else float(fo))
            if (drums and b["on"] and not st.between and st.last_activity is not None
                    and now - st.last_activity >= float(b["gap_s"]) and not st.hold
                    and (st.song_start is None or now - st.song_start >= float(b["min_song_s"]))):
                st.between, st.between_since, st.between_why = True, now, "gap"
                return self._play_look(b["look"], now, "song_end",
                                       f"no activity for {now - st.last_activity:.1f} s: between-songs look", self._fade_in())
            if st.hold or st.between:
                return None
            if drums:  # G7: fills, builds and breakdowns come from the kit
                crash = self.energy.fill_then_crash(now, since)
                if crash is not None:
                    cool = self._fill_cooldown()
                    if st.last_fill is not None and now - st.last_fill < cool:
                        st.fill_suppressed += 1  # G8: inside the cooldown: counted, no change
                    else:
                        st.last_fill = now
                        # v12.1: no Colour hit (Flash FX left the Autopilot)
                        return self.change(now, "fill_crash", extra=f"cooldown {cool:.1f} s")
                tr = self.energy.trend(now) if self.energy.groove.learned else 0.0  # G9: against the song's groove
                if tr >= 0.35 and now - st.last_change > 6:
                    return self.change(now, "build", extra=f"energy up {tr:+.2f}")
                if tr <= -0.35 and now - st.last_change > 6:
                    return self.change(now, "breakdown", extra=f"energy down {tr:+.2f}")
            if self.staggered:
                if any(now >= v for v in st.layer_next.values()) and not self._bar_due(now):
                    return None
                return self._layer_timers(now)
            if now >= st.next_change:
                if not self._bar_due(now):
                    return None
                return self.change(now, "timer")
            return None

    def _fill_cooldown(self) -> float:
        """G8: fill + crash cooldown: `cooldown_bars` bars while a tempo is known, else `cooldown_s`."""
        f = self.cfg["fill"]
        if self.energy.bar_s:
            return float(f.get("cooldown_bars", 4)) * self.energy.bar_s
        return float(f.get("cooldown_s", 8.0))

    def _bar_due(self, now: float) -> bool:
        """G7: a due timer fires on the next bar while a tempo is known (Drum mode), else straight away."""
        st = self.st
        if st.snap_at is not None:
            if now >= st.snap_at - 1e-6:
                st.snap_at = None
                return True
            return False
        w = None
        if self.bar_wait is not None and self.drum_mode:
            try:
                w = self.bar_wait(now)
            except Exception:  # noqa: BLE001 - no tempo: the clock
                w = None
        if w is None or w < 0.06:
            return True
        st.snap_at = now + w
        return False

    # ------------------------------------------------------------------ v7 layer timing

    @property
    def staggered(self) -> bool:
        return self.cfg.get("timing") == "staggered" and not self.st.allowed  # presets play whole looks

    def _base_s(self, layer: str) -> float | None:
        """A clocked layer's interval before spread; None for song / set layers."""
        lay = self.cfg["layers"][layer]
        if "every_s" in lay:
            return float(lay["every_s"])
        if "every_looks" in lay:
            return float(lay["every_looks"]) * float(self.cfg["moods"][self.st.mood])
        return None

    def _schedule(self, layer: str, now: float, part: float = 1.0) -> None:
        base = self._base_s(layer)
        if base is None:
            self.st.layer_next.pop(layer, None)
            return
        sp = float(self.cfg["layers"][layer].get("spread", 0)) / 100
        dur = base * part * (1 + self.rng.uniform(-sp, sp))
        if layer in ("move", "colour") and part >= 1.0:  # v8: that layer's FX min / max time on screen
            dur = self._screen_time(self.st.pick, dur, (layer,))
        self.st.layer_next[layer] = now + dur

    def _schedule_all(self, now: float, layers: tuple[str, ...] = LAYERS) -> None:
        """After a whole-look change: the clocks start a quarter apart, so they never line up."""
        clocked = [k for k in LAYERS if self._base_s(k) is not None]
        for k in layers:
            self._schedule(k, now, (clocked.index(k) + 1) / len(clocked) if k in clocked else 1.0)

    def _layer_timers(self, now: float) -> Decision | None:
        st = self.st
        for k in LAYERS:
            if k not in st.layer_next and self._base_s(k) is not None:
                self._schedule(k, now)
        due = [k for k in LAYERS if k in st.layer_next and now >= st.layer_next[k]]
        if not due:
            return None
        k = min(due, key=lambda x: st.layer_next[x])  # one layer a tick: never a hard cut
        self._schedule(k, now)
        if self.locked(k):
            return None
        if k == "darkness":
            self._darkness(now, "timer")
            return None
        return self.change(now, "timer", layers=(k,))

    def _event_layers(self, trigger: str) -> tuple[str, ...]:
        """Which layers a change on this trigger swaps (locked layers never)."""
        if not self.staggered or trigger in ("start", "preset"):
            out = LAYERS
        else:
            lay = self.cfg["layers"]
            if trigger == "song_start":
                out = tuple(k for k in LAYERS if lay[k].get("on") != "set")
            elif trigger == "mood":
                out = tuple(k for k in LAYERS if lay[k].get("on") != "song")
            elif trigger == "timer":
                out = LAYERS
            else:  # next, fill_crash, build, breakdown: the clocked layers
                out = tuple(k for k in LAYERS if "on" not in lay[k])
        return tuple(k for k in out if not self.locked(k))

    def darkness_interval(self) -> float:
        """v7: the Darkness layer's interval (the Auto darkness hold default): its own clock when staggered,
        else one look (the set's time)."""
        if self.staggered:
            base = self._base_s("darkness")
            if base is not None:
                return base
        return float(self.cfg["moods"][self.st.mood])

    def _darkness(self, now: float, why: str) -> None:
        if self.darkness_step is not None:
            try:
                self.darkness_step(now, why)
            except Exception:  # darkness must never stop the autopilot
                log.exception("darkness step failed")

    def _follow_energy(self, e: float) -> None:
        m = self.st.mood
        if m == "low" and e > 0.42:
            self.st.mood = "mid"
        elif m == "mid" and e > 0.72:
            self.st.mood = "high"
        elif m == "mid" and e < 0.25:
            self.st.mood = "low"
        elif m == "high" and e < 0.55:
            self.st.mood = "mid"

    # ------------------------------------------------------------------ choosing a look

    def _palettes_for(self, mood: str) -> list[str]:
        pals = self.palettes()
        out = set(getattr(self.rig_auto(), "excluded_palettes", ()) or ())  # v7: palette bank exclusions
        usable = {k: v for k, v in pals.items() if k not in out} or pals  # all excluded: exclusions ignored
        allowed = [p for p in self.cfg.get("palettes") or [] if p in usable]
        self.palette_warning = ""
        if allowed:
            return allowed
        # v12: the palette's own moods (low / mid / high), not its tags
        in_mood = [k for k, v in usable.items() if mood in v.get("moods", ("low", "mid", "high"))]
        if not in_mood:
            self.palette_warning = (f"No palette is set to play in {mood.title()}: playing any palette. "
                                    "Tick the mood on a palette (long-press its tile, or the Palettes page).")
        return in_mood or list(usable)

    def _fx_for(self, ar: Any, bank: str, mood: str) -> list[str]:
        """v22: the bank's FX that play in this set; none -> every FX of the bank that isn't excluded, and a warning."""
        from .fxbanks import available

        ids = [i.id for i in available(ar, bank, mood, skip_excluded=True)]
        if ids:
            self.fx_warnings.pop(bank, None)
            return ids
        ids = [i.id for i in available(ar, bank, None, skip_excluded=True)]
        if ids:
            what = "Move FX" if bank == "move" else "Colour FX"
            self.fx_warnings[bank] = (f"No {what} is set to play in {mood.title()}: playing any {what}. "
                                      "Light its letter on a tile (L / M / H) or tick the mood in its settings.")
        else:
            self.fx_warnings.pop(bank, None)
        return ids

    def choose(self, now: float, trigger: str, layers: tuple[str, ...] | None = None) -> tuple[Any, int, int, float]:
        """(pick, candidates looked at, rejected by the rules, score). `layers`: the pick layers to change
        (v7; None = all); the rest stay as playing. Every candidate still passes the quality rules."""
        from .fxbanks import Pick, RideSettings

        mood = self.st.mood
        ar = self.rig_auto()
        q = self.quality()
        ratings = self.ratings()
        recent = [p.key() for p in self.st.history[-int(self.cfg["no_repeat"]):]]
        last = self.st.history[-1] if self.st.history else None
        pal_data = {k: v.get("resolved", []) for k, v in self.palettes().items()}
        ride = RideSettings()
        if trigger == "build":
            ride = RideSettings(speed=1.5, size=0.8, fan=0.7)
        elif trigger == "breakdown":
            ride = RideSettings(speed=0.6, size=0.3, fan=0.4)
        elif mood == "low":
            ride = RideSettings(speed=0.8, size=0.35, fade=0.8)
        elif mood == "high":
            ride = RideSettings(speed=1.25, size=0.7, fade=0.2)
        cands: list[Pick]
        prio: dict[str, dict[Any, int]] = {}
        weighted: list[str] = []
        if self.st.allowed:  # limited to presets
            self.fx_warnings.clear()
            pres = self.presets()
            cands = [Pick.from_dict(pres[k]) for k in self.st.allowed if k in pres]
        else:
            # excluded types (auto: exclude_fx) are never picked; a bank with nothing left plays nothing
            # (move) or its least busy type that isn't excluded (colour). v11: no drum FX layer
            # v22: a bank with nothing on for this set (L / M / H) plays any of its FX that aren't excluded, with a warning
            moves: list[str | None] = [*self._fx_for(ar, "move", mood)] or [None]
            colours = self._fx_for(ar, "colour", mood) or ["static"]
            pals = self._palettes_for(mood)
            # v8 priority: see _by_priority (after the quality rules)
            prio = {"move": {x: ar.item(x).priority if x else 3 for x in moves},
                    "colour": {x: ar.item(x).priority for x in colours},
                    "palette": {x: ar.palette_priority.get(x, 3) for x in pals}}
            weighted = [k for k, v in prio.items() if len(set(v.values())) > 1]
            cands = []
            cur: Any = self.st.pick or self.playing()
            keep = set() if layers is None or cur is None else {k for k in PICK_LAYERS if k not in layers}
            weighted = [k for k in weighted if k not in keep]
            if not keep:  # a whole look (v6 order of random draws; v11 dropped the drum draw)
                for _ in range(320):
                    cands.append(Pick(self.rng.choice(moves), self.rng.choice(colours), self.rng.choice(pals), ride))
            else:  # v7: swap only some layers (a staggered clock keeps the playing feel; an event sets its own)
                if trigger == "timer":
                    ride = cur.ride
                for _ in range(320):
                    p = Pick(cur.move if "move" in keep else self.rng.choice(moves),
                             cur.colour if "colour" in keep else self.rng.choice(colours),
                             cur.palette if "palette" in keep else self.rng.choice(pals), ride,
                             dict(cur.bank_ride))
                    cands.append(p)
        best: Any = None
        best_score = -1e9
        rejected = 0
        seen = 0
        w = q.r["weights"]
        passing: list[tuple[Any, float]] = []
        for p in cands:
            seen += 1
            r = ratings.get(p.key(), 0)
            if r <= -2:  # banned on the look review page
                rejected += 1
                continue
            if p.key() in recent and not self.st.allowed:
                rejected += 1
                continue
            if not self.st.allowed and self._mixed_one_colour(ar, p, pal_data):
                rejected += 1  # v8: a "mixed" tile on a one-colour palette is its original again
                continue
            if last is not None and not self.st.allowed and self._sibling(ar, last, p):
                rejected += 1  # v8: a variant and its original count as one type: never back to back
                continue
            if q.combo_issues(p, mood) and not self.st.allowed:
                rejected += 1
                continue
            if not q.contrast_ok(last, p, pal_data) and not (self.st.allowed and len(cands) == 1):
                rejected += 1
                continue
            busy = sum(q.busy(_item(x)) for x in (p.move, p.colour) if x)
            score = (w["mood_match"] + w["busy_fit"] * (1 - min(1.0, abs(busy - TARGET_BUSY[mood])))
                     + (w["liked"] if r > 0 else w["disliked"] if r < 0 else 0) + self.rng.random()
                     + self._par_bonus(ar, p))
            passing.append((p, score))
            if score > best_score:
                best, best_score = p, score
        if weighted and passing:
            best, best_score = self._by_priority(passing, weighted, prio)
        if best is None:  # everything refused (tiny rig, long no-repeat): the least-bad option, but still a change
            fresh = [p for p in cands if p.key() not in recent and q.contrast_ok(last, p, pal_data)]
            fresh = fresh or [p for p in cands if q.contrast_ok(last, p, pal_data)]  # a recent one, not the same
            best = fresh[0] if fresh else cands[0] if cands else Pick(colour="static", ride=ride)
        return best, seen, rejected, best_score

    def _par_bonus(self, ar: Any, p: Any) -> float:
        """v12: the PAR Colour FX prefer the PAR (`par`-tagged) palettes."""
        it = ar.item(p.colour)
        if it is None or str(it.layer.get("effect", "")) not in ("par_chase", "par_bump"):
            return 0.0
        return 1.5 if "par" in ((self.palettes().get(p.palette) or {}).get("tags") or []) else 0.0

    def _by_priority(self, passing: list[tuple[Any, float]], layers: list[str],
                     prio: dict[str, dict[Any, int]]) -> tuple[Any, float]:
        """v8 priority as pick weight: for each layer whose tiles aren't all at the same priority, draw a type
        from those with a look that passed the quality / contrast / no-repeat rules, weighted by priority (a 5
        about 5x as often as a 1); then the best-scoring look with those types plays. Layers with every tile
        at one priority are chosen by score as before (so an untouched bank replays exactly)."""
        for k in ("colour", "move", "palette"):
            if k not in layers:
                continue
            types = sorted({getattr(p, k) for p, _ in passing}, key=lambda x: (x is None, str(x)))
            wts = [max(0, prio[k].get(x, 3)) for x in types]
            if len(types) > 1 and any(wts):
                pickt = self.rng.choices(types, wts)[0]
                passing = [(p, sc) for p, sc in passing if getattr(p, k) == pickt]
        return max(passing, key=lambda x: x[1])

    @staticmethod
    def _mixed_one_colour(ar: Any, p: Any, pal_data: dict[str, Any]) -> bool:
        it = ar.item(p.colour)
        cols = [c for c in pal_data.get(p.palette) or [] if c]
        return bool(it is not None and it.layer.get("mixed") and len(cols) < 2)

    @staticmethod
    def _sibling(ar: Any, last: Any, p: Any) -> bool:
        """The same Move or Colour FX family as the playing look but a different member (variant / original)."""
        from .fxoverrides import family

        for k in ("move", "colour"):
            a, b = getattr(last, k), getattr(p, k)
            if a and b and a != b:
                ia, ib = ar.item(a), ar.item(b)
                if ia is not None and ib is not None and family(ia) == family(ib):
                    return True
        return False

    def _screen_time(self, pick: Any, dur: float, layers: tuple[str, ...] = ("move", "colour")) -> float:
        """v8: a look stays at least the longest min_s and at most the shortest max_s of its FX."""
        ar = self.rig_auto()
        lo, hi = 0.0, float("inf")
        for k in layers:
            it = ar.item(getattr(pick, k, None)) if pick is not None else None
            if it is not None:
                if it.min_s is not None:
                    lo = max(lo, float(it.min_s))
                if it.max_s is not None:
                    hi = min(hi, float(it.max_s))
        return max(lo, min(hi, dur)) if lo <= hi else lo

    def change(self, now: float, trigger: str, extra: str = "", layers: tuple[str, ...] | None = None,
               fade: float | None = None) -> Decision:
        """A new look. `layers` (v7): only these layers; None = what this trigger changes (see _event_layers)."""
        whole = layers is None
        self.st.snap_at = None  # G7: a change landed - no timer waits for a bar any more
        if layers is None:
            layers = self._event_layers(trigger)
        pick_layers = tuple(k for k in layers if k in PICK_LAYERS)
        full = set(pick_layers) == set(PICK_LAYERS)
        pick, seen, rejected, score = self.choose(now, trigger, None if full else pick_layers)
        reasons = {"timer": f"{self.st.mood} timer", "fill_crash": "drum fill then a crash",
                   "mood": f"mood set to {self.st.mood}",
                   "build": "energy building", "breakdown": "energy dropping", "song_start": "song starting",
                   "next": "next look (pedal)", "start": "autopilot on", "preset": "preset",
                   "standby_exit": "STANDBY off: the next look"}  # v27
        why = reasons.get(trigger, trigger) + (f" ({extra})" if extra else "")
        part = () if full else pick_layers
        if part:
            why += f": {', '.join(part)} only"
        if "darkness" in layers:
            self._darkness(now, trigger)
        d = self._play(pick, now, trigger, why, seen, rejected, score, fade=fade, layers=part)
        if self.staggered:
            if whole:
                self._schedule_all(now, layers)
        return d

    def _play(self, pick: Any, now: float, trigger: str, why: str, seen: int, rejected: int, score: float,
              fade: float | None = None, layers: tuple[str, ...] = ()) -> Decision:
        st = self.st
        fade_s = float(self.cfg["fade"][st.mood]) if fade is None else fade
        from .fxbanks import Pick

        if isinstance(pick, Pick):  # F1 09/12/2026: at this mood's pace (Random positions moving)
            pick = dataclasses.replace(pick, mood=st.mood)
        try:
            self.play(pick, fade_s)
        except Exception as e:  # a look the rig can't take: log it and try again later
            log.warning("autopilot look refused: %s", e)
            why += f" - refused: {e}"
        if trigger != "previous":
            st.history.append(pick)
            del st.history[:-50]
        st.pick = pick
        st.last_change = now
        base = float(self.cfg["moods"][st.mood])
        var = float(self.cfg["variation"])
        st.next_change = now + self._screen_time(pick, base * (1 + self.rng.uniform(-var, var)))
        pm = tuple((self.palettes().get(pick.palette) or {}).get("moods") or ())
        d = Decision(now, self.energy.level(now), st.mood, trigger, pick.to_dict(), why, seen, rejected, score, layers, pm)
        self.decisions.append(d)
        self._log(d)
        return d

    def _log(self, d: Decision) -> None:
        if self.log_dir is None:
            return
        try:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            with (self.log_dir / f"decisions-{time.strftime('%Y-%m-%d')}.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(d.to_dict()) + "\n")
        except OSError:
            log.exception("decision log write failed")

    # ------------------------------------------------------------------ status

    def status(self, now: float) -> dict[str, Any]:
        with self._lock:
            return self._status(now)

    def _status(self, now: float) -> dict[str, Any]:
        st = self.st
        return {"on": st.on, "hold": st.hold, "mood": st.mood, "mood_manual": st.mood_manual,
                # G7: never between songs while Between songs is off (a walk-off look still counts)
                "between": st.between and (bool(self.cfg["between"]["on"]) or st.between_why == "walk_off"),
                "between_why": st.between_why or None, "drum_mode": self.drum_mode,
                **self._energy_status(now),  # G8 / G9: song energy, hits / s, groove baseline, suppressed fills
                "energy": self.energy.level(now), "next_change_s": round(max(0.0, st.next_change - now), 1) if st.on else None,
                "paused": st.on and (self.master_off() or st.paused_at is not None),
                "standby_paused": st.on and st.paused_at is not None,
                "pick": st.pick.to_dict() if st.pick else None,
                "allowed": st.allowed, "last": self.decisions[-1].to_dict() if self.decisions else None,
                "timing": self.cfg.get("timing", "together"), "layers": self._layer_status(now),
                "since_hit_s": round(now - st.last_activity, 1) if st.last_activity is not None else None,
                "between_on": bool(self.cfg["between"]["on"]),
                "between_detail": self._between_detail(now),  # G2
                "held_look": st.held_look, "held_name": st.held_name, "hold_mode": st.hold_mode,  # v15 Looks
                "held_for_s": round(now - st.held_since, 1) if st.held_look is not None else None,
                "warnings": [w for w in (*getattr(self, "fx_warnings", {}).values(), getattr(self, "palette_warning", ""))
                             if w]}  # v12: e.g. no palette in a mood

    def _energy_status(self, now: float) -> dict[str, Any]:
        rate, raw, fill = self.energy.rates(now)
        return {"song_energy": self.energy.groove.song_energy(rate),
                "groove": {**self.energy.groove.view(), "weighted_s": round(rate, 2), "hits_s": round(raw, 2),
                           "fill_s": round(fill, 2), "fill_suppressed": self.st.fill_suppressed,
                           "fill_cooldown_s": round(self._fill_cooldown(), 1)}}

    def _between_detail(self, now: float) -> dict[str, Any]:
        """G2 diagnostics: state (off / song / between), seconds left of the gap, what last reset the gap timer, and
        possible ghost inputs while between songs."""
        st, b = self.st, self.cfg["between"]
        state = "off" if not b["on"] else "between" if st.between else "song"
        left = None
        if state == "song" and st.last_activity is not None:
            left = round(max(0.0, float(b["gap_s"]) - (now - st.last_activity)), 1)
        r = st.last_reset
        name = self.input_name or (lambda i: i)
        last = None if r is None else {"input": r.input, "name": name(r.input), "velocity": r.velocity,
                                       "t": round(r.time, 2), "ago_s": round(max(0.0, now - r.time), 1)}
        ghosts = self.energy.ghosts(now, st.between_since) if st.between and st.between_since is not None else []
        for g in ghosts:
            g["name"] = name(g["input"])
        return {"state": state, "gap_left_s": left if self.drum_mode else None, "last_activity": last, "ghosts": ghosts,
                "mode": "kit" if self.drum_mode else "manual",  # G7: kit gap detection, or the Between look button
                "activity_floor": b.get("activity_floor", 20), "song_start_hits": b.get("song_start_hits", 4)}

    def _layer_status(self, now: float) -> dict[str, Any]:
        st, out = self.st, {}
        for k in LAYERS:
            lay = self.cfg["layers"][k]
            nxt = st.layer_next.get(k) if self.staggered else st.next_change  # together: all on the look clock
            out[k] = {"locked": self.locked(k), "on": lay.get("on"),
                      "next_s": round(max(0.0, nxt - now), 1) if (st.on and nxt is not None and not lay.get("on")
                                                                  and not self.locked(k)) else None}
        return out

    def log_since(self, n: int = 50) -> list[dict[str, Any]]:
        return [d.to_dict() for d in list(self.decisions)[-n:]]

    # ------------------------------------------------------------------ background thread (the running app)

    def start(self, clock: Callable[[], float], every_s: float = 0.1) -> None:
        if self._thread is not None:
            return
        self._stop.clear()

        def run() -> None:
            while not self._stop.wait(every_s):
                try:
                    self.tick(clock())
                except Exception:  # never stop the show
                    log.exception("autopilot tick failed")

        self._thread = threading.Thread(target=run, name="autopilot", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1)
            self._thread = None


def _item(x: str) -> Any:
    from .fxbanks import lookup

    return lookup(x)
