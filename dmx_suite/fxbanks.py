"""FX banks (v3.3): the Move FX, Colour FX and Flash FX items the Ride page, the
autopilot and the generator pick from (v11: the drum-reactive bank is gone). Each item is a registry effect with settings, plus:

    needs   what the rig must have (rig size scaling): heads, colour lights, pixels, layout, lights
    busy    0-1, how much it draws the eye (look quality rules: one leads, the other supports)
    speed   slow / mid / fast, matched to mood
    moods   which of low / mid / high it suits

Items are templates: `$palette` becomes the chosen palette's colours, `$colour` its first colour,
`$colour2` its second, `$period` the period scaled by the ride speed.

compose() turns a pick (move item + colour item + palette + ride settings) into a
normal scene (layers), checked by parse_scene against every rule like any other scene.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from .classify import AutoRig
from .fixtures import ConfigError
from .palcycle import slots_of  # v12 palette cycling (also used by the settings panel)

BANKS = ("move", "colour")  # v11: no drum bank; v12.1: no Flash FX bank (Flash FX are played by hand: Override, MIDI)
MOODS = ("low", "mid", "high")


@dataclass
class Item:
    id: str
    bank: str
    label: str
    layer: dict[str, Any]  # template layer (no fixtures)
    needs: dict[str, int] = field(default_factory=dict)  # heads, colour, pixels, lights, layout
    busy: float = 0.5
    speed: str = "mid"  # still | slow | mid | fast
    moods: tuple[str, ...] = MOODS
    targets: str = "colour"  # which lights: colour | pixel | heads | all
    # v8 per-rig settings (fxoverrides.py); the bank items carry the defaults
    priority: int = 3  # 0-5 pick weight, 0 = excluded
    darkness: Any = "follow"  # follow | exempt | 0-1 (Reduced)
    min_s: float | None = None
    max_s: float | None = None
    of: str | None = None  # a variant: the item it copies (shares no-repeat with it)
    overridden: bool = False
    palette_cycle: dict[str, Any] | None = None  # v12: this FX's own palette cycle settings (over the rig default)
    size: Any = None  # v22 Move FX: None / master (follows Master), metres (override) or as_before (movemaster.py)

    def to_json(self) -> dict[str, Any]:
        return {"id": self.id, "bank": self.bank, "label": self.label, "needs": self.needs, "busy": self.busy,
                "speed": self.speed, "moods": list(self.moods), "targets": self.targets,
                "effect": self.layer.get("effect"), "flash_type": self.layer.get("type"),
                "priority": self.priority, "darkness": self.darkness,
                "min_s": self.min_s, "max_s": self.max_s, "of": self.of, "overridden": self.overridden,
                "palette_cycle": self.palette_cycle, "size": size_kind(self)}


def _m(id_: str, label: str, pattern: str, busy: float, speed: str, moods: tuple[str, ...], period: float,
       size: float = 0.2, needs: dict[str, int] | None = None, **extra: Any) -> Item:
    return Item(id_, "move", label, {"effect": "move", "pattern": pattern, "period_s": period, "size": size, **extra},
                {"heads": 1, **(needs or {})}, busy, speed, moods, "heads")


def _c(id_: str, label: str, layer: dict[str, Any], busy: float, speed: str, moods: tuple[str, ...],
       needs: dict[str, int] | None = None, targets: str = "colour") -> Item:
    return Item(id_, "colour", label, layer, {"colour": 1, **(needs or {})}, busy, speed, moods, targets)


def _p(id_: str, label: str, layer: dict[str, Any], *a: Any) -> Item:
    """A v8 Colour FX on the palette."""
    return _c(id_, label, {**layer, "colours": "$palette"}, *a)


ITEMS: list[Item] = [
    # ---- Move FX (heads stay inside the head limits; jumps between points are dark)
    _m("pan_sweep", "Pan sweep", "pan_sweep", 0.4, "mid", MOODS, 8, 0.25),
    _m("tilt_sweep", "Tilt sweep", "tilt_sweep", 0.4, "mid", ("mid", "high"), 6, 0.2),
    _m("circle", "Circle", "circle", 0.5, "mid", ("mid", "high"), 6, 0.15),
    _m("figure8", "Figure 8", "figure8", 0.55, "mid", ("mid", "high"), 7, 0.18),
    _m("fan", "Fan out / in", "fan", 0.45, "mid", ("mid", "high"), 6, 0.3, {"heads": 2}),
    _m("swim", "Swim", "swim", 0.3, "slow", ("low", "mid"), 14, 0.15),
    _m("float", "Float", "float", 0.15, "slow", ("low",), 24, 0.12),
    _m("kit", "Centre / kit", "point", 0.05, "still", MOODS, 8, 0.0, tags="band"),
    # v23 A1: random spots round the centre (Master size footprint); `points` / `tags` to jump between points
    _m("random_points", "Random positions", "random_points", 0.5, "mid", ("mid", "high"), 6, 0.25, spread=1.0),
    _m("crossfire", "Crossfire", "crossfire", 0.6, "mid", ("mid", "high"), 5, 0.25, {"heads": 2}),
    _m("audience", "Audience sweep", "audience", 0.6, "mid", ("high",), 6, 0.3),
    _m("ballyhoo", "Ballyhoo", "ballyhoo", 0.95, "fast", ("high",), 3, 0.4),
    _m("mirror", "Mirror sweep", "pan_sweep", 0.45, "mid", ("mid", "high"), 7, 0.25, {"heads": 2}, mirror=True),
    # v8 (item 11): kit / singer / audience from the rig's saved points (else default spots), limits and zones after
    _m("fly_out", "Fly-out", "fly_out", 0.55, "mid", ("mid", "high"), 8, 0.0, {"heads": 2}),
    _m("converge", "Converge / split", "converge", 0.5, "mid", ("mid", "high"), 10, 0.0, {"heads": 2}),
    _m("beat_stabs", "Beat stabs", "beat_stabs", 0.8, "fast", ("high",), 2, 0.0, beats=1, spread=1.0),
    _m("pendulum", "Pendulum", "pendulum", 0.45, "mid", ("mid", "high"), 6, 0.3, {"heads": 2}),
    _m("spiral", "Spiral", "spiral", 0.5, "mid", ("mid", "high"), 10, 0.25),
    _m("shape", "Square / triangle / star", "shape", 0.55, "mid", ("mid", "high"), 8, 0.2, shape="square"),
    _m("lissajous", "Lissajous search", "lissajous", 0.2, "slow", ("low",), 30, 0.2),
    _m("tilt_nod", "Tilt nod", "tilt_nod", 0.35, "mid", ("mid", "high"), 6, 0.15, beats=1),
    _m("sky_scan", "Sky scan", "sky_scan", 0.7, "mid", ("high",), 5, 0.4, {"heads": 2}),
    _m("contrast", "Contrast", "contrast", 0.6, "mid", ("mid", "high"), 6, 0.18, {"heads": 2}),
    # v9 (Part D): heads track a path through the stage points together (calibrated heads only)
    _m("follow", "Follow", "follow", 0.4, "slow", ("low", "mid"), 8, 0.2, {"calibrated": 1}, beats=8),
    # v25: lit glide and hold between random spots (no points, never dark); snaps between fixed spots on the beat;
    # tilt sweep with odd / even heads in opposition
    _m("searchlight", "Searchlight", "searchlight", 0.35, "slow", ("low", "mid"), 10, 0.2, hold_ratio=0.45),
    _m("beat_step", "Beat step", "beat_step", 0.65, "fast", ("mid", "high"), 4, 0.2, beats=2, steps=4),
    _m("can_can", "Can-can", "tilt_sweep", 0.55, "mid", ("mid", "high"), 4, 0.2, {"heads": 2}, alternate=True),
    # bug run 09/12/2026 F1: lit, never stopping, on a curve through random spots; period = time per spot (low mood:
    # low_period_s)
    _m("random_moving", "Random positions moving", "random_moving", 0.4, "mid", ("low", "mid", "high"), 2, 0.25,
       spread=1.0, low_period_s=5.0),
    # v8 (item 15): on the rig's saved points; set up in the FX settings panel, Duplicate for more versions
    Item("position", "move", "Position", {"effect": "move_points", "kind": "position"}, {"heads": 1}, 0.05, "still",
         MOODS, "heads"),
    Item("point_tour", "move", "Point tour", {"effect": "move_points", "kind": "tour", "hold_s": 4, "travel_s": 1.5,
                                              "dark_travel": True}, {"heads": 1, "points": 2}, 0.4, "mid", MOODS, "heads"),
    # ---- Colour FX
    _c("static", "Static palette", {"effect": "palette", "colours": "$palette"}, 0.05, "still", MOODS),
    _c("rainbow", "Rainbow", {"effect": "rainbow", "colours": "$palette", "period_s": 10, "spread": 1}, 0.5, "mid",
       ("mid", "high"), {"colour": 2}),
    _c("colour_chase", "Colour chase", {"effect": "colour_chase", "colours": "$palette", "period_s": 4, "spread": 1},
       0.6, "mid", ("mid", "high"), {"colour": 2}),
    _c("chase_in", "Chase in", {"effect": "colour_chase", "colours": "$palette", "period_s": 3, "spread": 1,
                                "direction": "out_centre"}, 0.6, "mid", ("mid", "high"), {"colour": 3}),
    _c("chase_out", "Chase out", {"effect": "colour_chase", "colours": "$palette", "period_s": 3, "spread": 1,
                                  "direction": "centre_out"}, 0.6, "mid", ("mid", "high"), {"colour": 3}),
    _c("carousel", "Carousel", {"effect": "colour_chase", "colours": "$palette", "period_s": 12, "spread": 1, "fade": True},
       0.35, "slow", MOODS, {"colour": 2}),
    _c("sparkle", "Sparkle", {"effect": "sparkle", "colour": "$colour", "colours": "$palette", "background": "$colour2",
                              "density": 0.15, "rate_hz": 8}, 0.7, "fast", ("mid", "high"), {"colour": 2}),
    # v8: a starfield, palette-coloured points fading in and out on black
    _c("twinkle", "Twinkle", {"effect": "twinkle", "colour": "$colour", "colours": "$palette", "background": "off",
                              "period_s": 3}, 0.3, "slow", ("low", "mid"), {"colour": 2}),
    _c("colour_fade", "Colour fade", {"effect": "colour_fade", "colours": "$palette", "period_s": 8}, 0.15, "slow",
       ("low", "mid")),
    _c("split", "Split", {"effect": "split", "colours": "$palette", "mode": "sides", "period_s": 4}, 0.3, "mid", MOODS,
       {"colour": 2}),
    _c("wave", "Wave", {"effect": "wave", "colour": "$colour", "colours": "$palette", "background": "$colour2",
                        "period_s": 3}, 0.45, "mid", ("mid", "high"), {"colour": 2}),
    _c("pulse", "Pulse", {"effect": "pulse", "colour": "$colour", "colours": "$palette", "period_s": 4}, 0.2, "slow",
       ("low", "mid")),
    _c("bounce", "Bounce", {"effect": "bounce", "colour": "$colour", "colours": "$palette", "background": "$colour2",
                            "period_s": 2}, 0.55, "mid", ("mid", "high"), {"pixels": 8}, "pixel"),
    _c("comet", "Comet", {"effect": "comet", "colour": "$colour", "colours": "$palette", "background": "$colour2",
                          "period_s": 1.5}, 0.65, "fast", ("mid", "high"), {"pixels": 8}, "pixel"),
    _c("fill", "Fill / unfill", {"effect": "fill", "colour": "$colour", "colours": "$palette", "background": "$colour2",
                                 "period_s": 3}, 0.5, "mid", ("mid", "high"), {"pixels": 8}, "pixel"),
    # v10: every timed Colour FX carries its period_s (the effect's default), so the Feel speed fader acts on it
    _c("gradient", "Gradient sweep", {"effect": "gradient", "colours": "$palette", "mapping": "spatial", "period_s": 8.0},
       0.35, "slow", MOODS, {"colour": 3, "layout": 1}),
    _c("radial", "Radial", {"effect": "radial", "colours": "$palette", "period_s": 1.0}, 0.5, "mid",
       ("mid", "high"), {"colour": 4, "layout": 1}),
    _c("plasma", "Plasma / noise", {"effect": "noise", "colours": "$palette", "period_s": 6.0}, 0.35, "slow",
       ("low", "mid"), {"colour": 4, "layout": 1}),
    _c("bars", "Bars", {"effect": "bars", "colour": "$colour", "background": "$colour2", "period_s": 2.0}, 0.55, "mid",
       ("mid", "high"), {"colour": 4, "layout": 1}),
    _c("dir_wave", "Directional wave", {"effect": "dir_sweep", "colour": "$colour", "background": "$colour2",
                                        "period_s": 2.5, "width": 0.3}, 0.5, "mid", ("mid", "high"), {"colour": 3, "layout": 1}),
    _c("dir_wave_dark", "Directional wave, dark between",
       {"effect": "dir_sweep", "colour": "$colour", "period_s": 3, "width": 0.3, "gap": 0.4}, 0.55, "mid", ("mid", "high"),
       {"colour": 3, "layout": 1}),
    _c("random_flash", "Random flash", {"effect": "random_flash", "colour": "$colour", "rate_hz": 6, "count": 2,
                                        "tail_s": 0.8}, 0.65, "fast", ("mid", "high"), {"colour": 3}),
    # v8: every Colour FX takes the palette (fire darkest to brightest; lightning a palette colour a burst)
    _c("fire", "Fire", {"effect": "fire", "colours": "$palette", "order": "dark_to_bright"}, 0.45, "mid", ("mid", "high")),
    _c("lightning", "Lightning", {"effect": "lightning", "colours": "$palette"}, 0.7, "fast", ("high",)),
    _c("police", "Police", {"effect": "police", "colours": "$palette"}, 0.75, "fast", ("high",), {"colour": 2}),
    # v8 (items 4, 5, 7, 8, 10): over the whole rig by where each light and pixel is; mixed = a new palette
    # colour every pulse (skipped when the palette has one colour). _p adds colours: $palette
    _p("rain", "Rain", {"effect": "rain", "rate_hz": 5}, 0.55, "mid", MOODS, {"colour": 3, "layout": 1}),
    _p("random_fill", "Random fill", {"effect": "random_fill"}, 0.5, "mid", ("mid", "high"), {"colour": 3}),
    _p("random_fill_mixed", "Random fill (mixed)", {"effect": "random_fill", "mixed": True}, 0.55, "mid",
       ("mid", "high"), {"colour": 3}),
    _p("dir_fill", "Directional sweep", {"effect": "dir_fill", "direction": "cycle", "order": "in_turn"},
       0.5, "mid", ("mid", "high"),
       {"colour": 3, "layout": 1}),
    _p("random_flash_mixed", "Random flash (mixed)", {"effect": "random_flash", "colour": "$colour", "mixed": True,
                                                      "rate_hz": 6, "count": 2, "tail_s": 0.8},
       0.65, "fast", ("mid", "high"), {"colour": 3}),
    # v25: crisp single-pixel camera flashes on black; a pulse from the middle of each bar out to both tips
    _c("paparazzi", "Paparazzi", {"effect": "random_flash", "colour": "$colour", "colours": "$palette", "background": "off",
                                  "rate_hz": 5.0, "count": 1, "tail_s": 0.05, "bit": 1, "mixed": True},
       0.45, "fast", MOODS, {"colour": 2}),
    _c("bar_mirror", "Bar mirror", {"effect": "bar_mirror", "colour": "$colour", "colours": "$palette",
                                    "background": "$colour2", "period_s": 2.5}, 0.55, "mid", ("mid", "high"),
       {"pixels": 8}, "pixel"),
    _p("bounce_mixed", "Bounce (mixed)", {"effect": "bounce", "colour": "$colour", "mixed": True, "period_s": 2},
       0.55, "mid", ("mid", "high"), {"pixels": 8}, "pixel"),
    _p("wave_mixed", "Wave (mixed)", {"effect": "wave", "colour": "$colour", "mixed": True, "period_s": 3}, 0.45,
       "mid", ("mid", "high"), {"colour": 2}),
    _p("ripple", "Ripple", {"effect": "ripple"}, 0.5, "mid", ("mid", "high"), {"colour": 4, "layout": 1}),
    _p("stack", "Stack", {"effect": "stack"}, 0.5, "mid", ("mid", "high"), {"colour": 4, "layout": 1}),
    # v10 item 11: a graphic-EQ meter - pixel bars are the bands, drum hits (or the tempo) jump them
    _p("sound_bars", "Sound bars", {"effect": "sound_bars"}, 0.65, "fast", ("mid", "high"),
       {"colour": 2, "pixels": 8, "layout": 1}),
    _p("sparkle_dark", "Sparkle dark", {"effect": "sparkle_dark"}, 0.35, "mid", ("low", "mid"), {"colour": 2}),
    _p("theatre_chase", "Theatre chase", {"effect": "theatre_chase", "step_beats": 1}, 0.55, "mid", ("mid", "high"),
       {"colour": 4}),
    _p("collide_v", "Collide (vertical)", {"effect": "collide", "axis": "vertical", "period_s": 4.0}, 0.55, "mid",
       ("mid", "high"), {"colour": 3, "layout": 1}),
    _p("collide_h", "Collide (horizontal)", {"effect": "collide", "axis": "horizontal", "period_s": 4.0}, 0.55, "mid",
       ("mid", "high"), {"colour": 3, "layout": 1}),
    _p("collide_blend_v", "Collide blend (vertical)",
       {"effect": "collide", "axis": "vertical", "through": True, "period_s": 4.0},
       0.5, "mid", ("mid", "high"), {"colour": 3, "layout": 1}),
    _p("collide_blend_h", "Collide blend (horizontal)",
       {"effect": "collide", "axis": "horizontal", "through": True, "period_s": 4.0},
       0.5, "mid", ("mid", "high"), {"colour": 3, "layout": 1}),
    _p("glitter", "Glitter", {"effect": "glitter"}, 0.4, "slow", ("low", "mid"), {"colour": 2}),
    _p("aurora", "Aurora / ocean", {"effect": "aurora", "period_s": 20.0}, 0.2, "slow", ("low",),
       {"colour": 3, "layout": 1}),
    _p("candle", "Candle", {"effect": "candle"}, 0.1, "slow", ("low",)),
    _p("alternate", "Alternate", {"effect": "alternate", "step_beats": 1}, 0.45, "mid", ("mid", "high"), {"colour": 2}),
    # v12: PAR64 rig looks - whole fixtures, gelled palettes, lamp fades (filament), on the beat
    _p("par_chase_slow", "PAR chase slow", {"effect": "par_chase", "step_beats": 4, "pattern": "round", "spread": 2,
                                            "filament": {"rise_ms": 150, "fall_ms": 700}}, 0.25, "slow", ("low",)),
    _p("par_chase", "PAR chase", {"effect": "par_chase", "step_beats": 2, "pattern": "round",
                                  "filament": {"rise_ms": 120, "fall_ms": 450}}, 0.45, "mid", ("mid",)),
    _p("par_chase_fast", "PAR chase fast", {"effect": "par_chase", "step_beats": 1, "pattern": "alternate",
                                            "filament": {"rise_ms": 100, "fall_ms": 350}},
       0.65, "fast", ("high",), {"colour": 2}),
    _p("par_bump", "PAR bump", {"effect": "par_bump", "step_beats": 2, "filament": {"rise_ms": 80, "fall_ms": 600}},
       0.55, "mid", ("mid",), {"colour": 2}),
    _p("par_bump_fast", "PAR bump fast", {"effect": "par_bump", "step_beats": 1, "filament": {"rise_ms": 60, "fall_ms": 450}},
       0.75, "fast", ("high",), {"colour": 2}),
    # v11: the drum-reactive items (kick_pump, snare_hit, tom_roll, cymbal_shimmer, fill_build,
    # velocity_colour) left the Autopilot; they are still effects for hand-built scenes (effects/ride.py)
]
# Flash FX are momentary (flashfx.py). v12.1: not an Autopilot bank any more (never picked, not on the Autopilot
# page or in list_fx); kept here so the ids still resolve (MIDI flash_fx, kit triggers, Override flashfx buttons)
# v8: Hit (one-shot) first, then Hold (while held); `type` drives the bank's two rows and MIDI behaviour
FLASH_ITEMS: list[Item] = [
    Item(k, "flash", label, {"flash": k, "type": typ}, {"colour": 1} if k not in ("blackout", "freeze") else {}, busy,
         "fast", MOODS, "all")
    for k, label, busy, typ in (("colour_hit", "Colour hit", 0.8, "hit"), ("flash_decay", "Flash and decay", 0.8, "hit"),
                                ("blinder_hit", "Blinder hit", 1.0, "hit"),
                                ("blinder", "Blinder", 1.0, "hold"), ("strobe", "Strobe", 1.0, "hold"),
                                ("blackout", "Blackout", 0.6, "hold"), ("freeze", "Freeze", 0.2, "hold"))
]
BY_ID: dict[str, Item] = {i.id: i for i in [*ITEMS, *FLASH_ITEMS]}


def lookup(x: str | None) -> Item | None:
    """A bank item by id; a variant id (`fan_v2`, v8) gives its original (same busy, speed and needs) for
    the quality rules when the rig's settings aren't to hand (AutoRig.item has the variant itself)."""
    if not x:
        return None
    if x in BY_ID:
        return BY_ID[x]
    from .fxoverrides import VARIANT_ID

    m = VARIANT_ID.match(x)
    return BY_ID.get(m["of"]) if m else None


def _points_ok(item: Item, ar: AutoRig, need: int) -> bool:
    """v8 Position / Point tour: the points it names are on this rig (at least one), or it has enough of its own."""
    lay = item.layer
    named = ([lay["point"]] if lay.get("point") else []) + list(lay.get("points") or [])
    named += [n for v in (lay.get("head_points") or {}).values() for n in (v if isinstance(v, list) else [v])]
    if named:
        return any(n in ar.point_names for n in named)
    return len(ar.point_names) >= need


def can_run(item: Item, ar: AutoRig) -> bool:
    """Rig size scaling: does this rig have what the item needs?"""
    n = item.needs
    if n.get("heads", 0) > ar.count("head"):
        return False
    if n.get("calibrated", 0) > ar.calibrated:  # v9: stage-space items
        return False
    if n.get("colour", 0) > len(ar.colour_lights):
        return False
    if n.get("pixels", 0) > ar.pixels:
        return False
    if n.get("layout", 0) and not ar.has_layout:
        return False
    if item.layer.get("effect") == "move_points" and not _points_ok(item, ar, n.get("points", 0)):
        return False
    return n.get("lights", 0) <= sum(len(v) for c, v in ar.classes.items() if c != "kick")


def available(ar: AutoRig, bank: str | None = None, mood: str | None = None, *,
              skip_excluded: bool = False) -> list[Item]:
    """What this rig can run; `skip_excluded` also leaves out the types excluded for the autopilot."""
    return [i for i in ar.all_items() if can_run(i, ar) and (bank is None or i.bank == bank)
            and (mood is None or mood in i.moods) and not (skip_excluded and i.id in ar.excluded_fx)]


# ---------------------------------------------------------------------- ride settings and composing


@dataclass
class RideSettings:
    """Live ride controls (Ride page faders): global, and per bank on top."""

    speed: float = 1.0  # x period speed (0.25-4)
    fade: float = 0.5  # 0-1: how soft colour changes are (0 = cut, 1 = long crossfades)
    fan: float = 0.5  # 0-1: spread across the lights
    size: float = 0.5  # 0-1: how big (movement size, pixel width, density)
    shift: float = 0.0  # 0-1: phase offset

    def to_dict(self) -> dict[str, float]:
        return {"speed": self.speed, "fade": self.fade, "fan": self.fan, "size": self.size, "shift": self.shift}

    @staticmethod
    def from_dict(d: dict[str, Any] | None) -> RideSettings:
        r = RideSettings()
        for k, (lo, hi) in RANGES.items():
            if d and k in d:
                setattr(r, k, max(lo, min(hi, float(d[k]))))
        return r


RANGES = {"speed": (0.25, 4.0), "fade": (0.0, 1.0), "fan": (0.0, 1.0), "size": (0.0, 1.0), "shift": (0.0, 1.0)}


def combine(glob: RideSettings, bank: RideSettings | None) -> RideSettings:
    """A bank's own settings ride on top of the global ones (speeds multiply; the rest average
    towards the bank's when it has been moved off the middle)."""
    if bank is None:
        return glob
    return RideSettings(
        speed=max(0.0625, min(16.0, glob.speed * bank.speed)),
        fade=max(0.0, min(1.0, glob.fade + (bank.fade - 0.5))),
        fan=max(0.0, min(1.0, glob.fan + (bank.fan - 0.5))),
        size=max(0.0, min(1.0, glob.size + (bank.size - 0.5))),
        shift=(glob.shift + bank.shift) % 1.0,
    )


def _fill(v: Any, cols: list[Any]) -> Any:
    if v == "$palette":
        return list(cols) if len(cols) > 1 else [cols[0], "off"]
    if v == "$colour":
        return cols[0]
    if v == "$colour2":
        return cols[1] if len(cols) > 1 else "off"
    return v


# v10: Colour FX timed by more than one setting (no single period_s): the settings that are durations (divided by
# the speed fader) and rates (multiplied). Effect time already follows the tempo, so these follow it too.
TIMING: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "stack": (("drop_beats", "hold_beats", "gap_beats"), ("fall",)),
    "ripple": (("ring_s",), ()),  # rate_hz: below, with the other rate effects
    "dir_fill": (("sweep_s", "hold_s"), ()),
    "random_fill": (("fill_s", "hold_full_s", "hold_empty_s", "pop_beats"), ()),
    "theatre_chase": (("step_beats",), ()),
    "alternate": (("step_beats",), ()),
    "par_chase": (("step_beats",), ()),  # v12
    "par_bump": (("step_beats",), ()),
    "sparkle_dark": (("drift_s",), ("rate_hz",)),
    "glitter": (("drift_s",), ("rate_hz",)),
    "candle": ((), ("rate_hz",)),
    "lightning": (("decay_s",), ("rate_hz",)),
    "sound_bars": (("step_beats", "peak_s"), ("decay",)),  # v10 item 11
}


def _timing(out: dict[str, Any], speed: float) -> None:
    """Scale an effect's TIMING settings by the speed fader (missing ones from the effect's defaults), kept in
    the setting's limits."""
    from . import effects

    durations, rates = TIMING.get(str(out.get("effect")), ((), ()))
    eff = effects.get(str(out.get("effect")))
    if eff is None or speed == 1.0:
        return
    prm = {p.key: p for p in eff.params}
    for keys, f in ((durations, 1 / speed), (rates, speed)):
        for k in keys:
            base = out.get(k, prm[k].default)
            if base is None:
                continue
            v = float(base) * f
            lo, hi = prm[k].lo, prm[k].hi
            out[k] = round(min(hi if hi is not None else v, max(lo if lo is not None else v, v)), 4)


CRISP_FLASH = frozenset({"paparazzi"})  # v25: Random flash items whose flash isn't reshaped by Feel fade / size


def size_kind(item: Item) -> str:
    from .movemaster import kind

    return kind(item)


def _apply_ride(layer: dict[str, Any], item: Item, ride: RideSettings) -> dict[str, Any]:
    out = dict(layer)
    if item.bank == "colour":
        _timing(out, ride.speed)
    if "period_s" in out:
        out["period_s"] = round(max(0.2, float(out["period_s"]) / ride.speed), 3)
    if "low_period_s" in out:  # F1: the low mood time per spot scales with Ride speed too
        out["low_period_s"] = round(min(10.0, max(0.5, float(out["low_period_s"]) / ride.speed)), 3)
    elif out.get("effect") in ("sparkle", "fire", "police", "random_flash", "rain", "ripple"):
        key = "rate_hz"
        base = float(out.get(key, {"sparkle": 8, "fire": 6, "police": 2, "random_flash": 6, "rain": 5,
                                   "ripple": 0.8}[out["effect"]]))
        out[key] = round(min(25.0, max(0.1, base * ride.speed)), 3)
    if item.bank == "move" and out.get("effect") == "move_points":  # v8: points, not shapes: speed only
        for k in ("hold_s", "travel_s"):
            if k in out:
                out[k] = round(max(0.0, float(out[k]) / ride.speed), 3)
    elif item.bank == "move" and size_kind(item) not in ("none", "as_before"):  # v22: Master size, in metres
        from .movemaster import FACTOR

        s = size_kind(item)
        out["size_master"] = s
        out["size_k"] = round(FACTOR[out["pattern"]] * (0.4 + 1.2 * ride.size), 6)
        if "spread" not in out:
            out["spread"] = round(ride.fan, 3)
    elif item.bank == "move":
        out["size"] = round(min(0.5, float(out.get("size", 0.2)) * (0.4 + 1.2 * ride.size)), 4)
        if "spread" not in out:
            out["spread"] = round(ride.fan, 3)
    elif out.get("effect") in ("colour_chase", "rainbow", "wave", "colour_fade", "pulse"):
        out["spread"] = round(ride.fan * (4 if out["effect"] in ("rainbow", "wave") else 1), 3)
        if out["effect"] == "colour_chase":
            out["fade"] = bool(out.get("fade")) or ride.fade >= 0.5
    if out.get("effect") == "sparkle":
        out["density"] = round(0.05 + 0.4 * ride.size, 3)
    if out.get("effect") in ("bounce",):
        out["width"] = round(0.05 + 0.3 * ride.size, 3)
    if out.get("effect") == "dir_sweep":  # size: how wide the band
        out["width"] = round(0.1 + 0.6 * ride.size, 3)
    if out.get("effect") == "random_flash" and (item.of or item.id) in CRISP_FLASH:
        # v25 Paparazzi: the flash stays one crisp pixel; size sets how many (Darkness gates them out on top)
        out["rate_hz"] = round(min(25.0, max(0.2, float(out["rate_hz"]) * (0.4 + 1.2 * ride.size))), 3)
    elif out.get("effect") == "random_flash":  # fade: how long the tail; size: how big a bit of a bar
        out["tail_s"] = round(0.2 + 1.6 * ride.fade, 3)
        out["bit"] = max(1, round(1 + 7 * ride.size))
    if out.get("effect") == "bar_mirror":  # size: how wide the pulse (fade softens it through the look's edge)
        out["width"] = round(0.1 + 0.6 * ride.size, 3)
    if ride.shift:
        out["shift"] = round(ride.shift, 3)
    return out


FEEL_KEYS = {"ride": "feel", "bank_ride": "bank_feel"}  # v4: the Ride controls are the Autopilot's Feel


def norm_pick(d: Any, what: str = "pick") -> Any:
    """A pick dict with the v4 key names (`feel`, `bank_feel`); the v3 `ride` / `bank_ride` still read."""
    if not isinstance(d, dict):
        return d
    out = dict(d)
    for old, new in FEEL_KEYS.items():
        if old in out:
            if new in out:
                raise ConfigError(f"{what}: give {new} or {old} (the old name), not both")
            out[new] = out.pop(old)
    return out


@dataclass
class Pick:
    """One look on the Ride page / from the autopilot."""

    move: str | None = None
    colour: str | None = "static"
    palette: str = "warm"
    ride: RideSettings = field(default_factory=RideSettings)
    bank_ride: dict[str, RideSettings] = field(default_factory=dict)  # per bank
    # F1 09/12/2026: the mood the Autopilot picked it in (low: Random positions moving at its low mood time). Not part
    # of the look (its key, ratings, no-repeat) or of equality
    mood: str | None = field(default=None, compare=False)

    def key(self) -> str:
        # v11: the third part was the drum FX; kept as '-' so saved ratings of looks without one still match
        return f"{self.move or '-'}|{self.colour or '-'}|-|{self.palette}"

    def to_dict(self) -> dict[str, Any]:
        return {"move": self.move, "colour": self.colour, "palette": self.palette,
                "feel": self.ride.to_dict(), "bank_feel": {k: v.to_dict() for k, v in self.bank_ride.items()}}

    def play_dict(self) -> dict[str, Any]:
        """F1 09/12/2026: to_dict plus the mood it was picked in, for playing it (the Autopilot -> ride_play). Saved
        looks, presets and the feed keep to_dict (a look has no mood of its own)."""
        d = self.to_dict()
        if self.mood:
            d["mood"] = self.mood
        return d

    @staticmethod
    def from_dict(d: dict[str, Any]) -> Pick:
        d = norm_pick(d)
        # v11: a `drum` key (old client, Claude, saved look) is dropped: the Autopilot has no drum layer
        mood = d.get("mood") if d.get("mood") in MOODS else None
        return Pick(d.get("move"), d.get("colour"), str(d.get("palette") or "warm"),
                    RideSettings.from_dict(d.get("feel")),
                    {k: RideSettings.from_dict(v) for k, v in (d.get("bank_feel") or {}).items() if k != "drum"}, mood)


def compose(pick: Pick, ar: AutoRig, palette_colours: list[Any], name: str = "Autopilot") -> dict[str, Any]:
    """Scene data for a pick on this rig: colour across the colour lights, movement on the heads
    (v11: no drum layer). Items the rig can't run are left out (rig size scaling)."""
    cols = list(palette_colours) or ["white"]
    layers: list[dict[str, Any]] = []
    colour_ids = ar.colour_lights
    ci = ar.item(pick.colour)

    def cycled(lay: dict[str, Any]) -> dict[str, Any]:  # v12: the colour slots move on through the palette
        from .palcycle import settings

        slots = slots_of(ci.layer) if ci is not None else {}
        if len(cols) > 1 and slots:
            lay["palette_cycle"] = {"palette": list(cols), "slots": slots,
                                    **settings(getattr(ar, "palette_cycle", None), ci.palette_cycle)}
        return lay

    if ci is not None and ci.bank == "colour" and can_run(ci, ar) and colour_ids:
        ride = combine(pick.ride, pick.bank_ride.get("colour"))
        lay = {k: _fill(v, cols) for k, v in copy.deepcopy(ci.layer).items()}
        if ci.targets == "pixel":
            rest = [f for f in colour_ids if f not in ar.classes.get("pixel", [])]
            if rest:  # the other lights hold the palette while the pixels run
                layers.append({"fixtures": rest, "effect": "palette", "colours": _fill("$palette", cols)})
            layers.append(cycled({"fixtures": list(ar.classes.get("pixel", [])), **_apply_ride(lay, ci, ride)}))
        else:
            layers.append(cycled({"fixtures": colour_ids, **_apply_ride(lay, ci, ride)}))
    elif colour_ids:
        layers.append({"fixtures": colour_ids, "effect": "palette", "colours": _fill("$palette", cols)})
    kick = ar.classes.get("kick", [])
    if kick:  # v7: the kick light takes the look's colour (its own layer, so the chase spread over the rest
        # is unchanged); MASTER-exempt and Darkness-exempt as before (rule 3, scenes.py), so it stays lit
        if ci is not None and ci.bank == "colour" and ci.targets != "pixel":
            lay = {k: _fill(v, cols) for k, v in copy.deepcopy(ci.layer).items()}
            kride = combine(pick.ride, pick.bank_ride.get("colour"))
            layers.append(cycled({"fixtures": list(kick), **_apply_ride(lay, ci, kride)}))
        else:  # nothing to run on one light (pixel items, static): it holds the palette
            layers.append({"fixtures": list(kick), "effect": "palette", "colours": _fill("$palette", cols)})
    for c in ("strobe", "effect"):  # whites and effect lights: follow the first colour
        if ar.classes.get(c):
            layers.append({"fixtures": list(ar.classes[c]), "colour": cols[0] if c == "effect" else "white", "level": 0.6})
    mi = ar.item(pick.move)
    heads = ar.classes.get("head", [])
    if mi is not None and mi.bank == "move" and can_run(mi, ar) and heads:
        ride = combine(pick.ride, pick.bank_ride.get("move"))
        mv = _apply_ride(copy.deepcopy(mi.layer), mi, ride)
        if mv.get("effect") == "move":
            mv["trim"] = True  # v14: only the Autopilot's own Move layer takes the head trim (headtrim.py)
            if pick.mood == "low" and mv.get("pattern") == "random_moving":
                mv["mood"] = "low"  # F1: its low mood time per spot
        layers.append({"fixtures": list(heads), **mv})
    if not layers:
        layers.append({"fixtures": ["all"], "colour": "off"})
    _darkness_shares(layers, ar, pick, ci, mi)
    return {"name": name, "layers": layers}


def _darkness_shares(layers: list[dict[str, Any]], ar: AutoRig, pick: Pick, ci: Item | None, mi: Item | None) -> None:
    """v8 FX settings: Darkness Follow / Exempt / Reduced per item and per palette, as each layer's
    `darkness:` share (left out when everything follows, so looks are exactly as before)."""
    from .fxoverrides import darkness_share, share

    ps = share(ar.palette_darkness.get(pick.palette, "follow"))
    cs = (darkness_share(ci) if ci is not None and ci.bank == "colour" else 1.0) * ps
    ms = darkness_share(mi) if mi is not None and mi.bank == "move" else 1.0
    heads = set(ar.classes.get("head", []))
    for ly in layers:
        if ly.get("effect") == "move" or "fixtures" not in ly or ly["fixtures"] == ["all"]:
            continue
        sh = cs
        d: dict[str, float] = {}
        if sh != 1.0:
            d["*"] = round(sh, 4)
        if ms != 1.0:  # a Move FX's own setting: its heads' colour
            for f in ly["fixtures"]:
                if f in heads:
                    d[f] = round(sh * ms, 4)
        if d:
            ly["darkness"] = d if set(d) != {"*"} else d["*"]
