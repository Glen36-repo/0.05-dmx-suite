"""Rig configs: which fixtures are present, rule profile, master levels, head limits, haze settings,
nodes, outputs."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace
from functools import cached_property
from pathlib import Path
from typing import Any

from .fixtures import EMITTERS, ConfigError, Kind, Patch
from .profile import V1_DEFAULT, Profile, parse_profile, resolve_exempt
from .tempo import SOURCES, TempoConfig
from .versions import read_doc

log = logging.getLogger(__name__)


@dataclass
class HeadLimit:
    pan: tuple[float, float] = (0.0, 1.0)  # normalised 0-1
    tilt: tuple[float, float] = (0.0, 1.0)

    def clamp(self, axis: str, v: float) -> float:
        lo, hi = self.pan if axis == "pan" else self.tilt
        return min(max(v, lo), hi)


STAGE_X = ("left", "centre", "right")
STAGE_Y = ("front", "middle", "back")
STAGE_Z = ("floor", "low", "mid", "high", "ceiling")


@dataclass
class Point:
    """A named aim point (v3): where each head must point to hit the same spot, per rig config.
    pan/tilt are 0-1 of the head's range (16-bit through fine channels). Not every head needs it."""

    name: str
    heads: dict[str, tuple[float, float]] = field(default_factory=dict)
    description: str = ""
    tags: list[str] = field(default_factory=list)
    stage: dict[str, str] = field(default_factory=dict)  # rough place: x left/centre/right, y, z
    at: tuple[float, float, float] | None = None  # v9: stage point in metres; calibrated heads aim here
    # v26 B3: a show-wide point (points.yaml): its display name, per-head fine offsets on the solved aim
    label: str = ""
    fine: dict[str, tuple[float, float]] = field(default_factory=dict)
    shared: bool = False

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {}
        if self.description:
            d["description"] = self.description
        if self.tags:
            d["tags"] = list(self.tags)
        if self.stage:
            d["stage"] = dict(self.stage)
        if self.at is not None:
            d["at"] = [round(v, 4) for v in self.at]
        d["heads"] = {f: {"pan": round(p, 5), "tilt": round(t, 5)} for f, (p, t) in self.heads.items()}
        return d


SHAPES = ("row", "ring", "grid")  # how a pixel light's pixels are laid out on the layout grid
GRID_MAX = 200  # layout size limit, cells


@dataclass
class Placement:
    """Where a light sits on the layout grid (file format 3). x, y in grid cells from the top
    left, half cells allowed; y runs down the screen with the back of the stage at the top, as in
    a plan. rot in degrees, 0 = facing the audience (down). `shape` lays out a pixel light's
    pixels: a row, a ring, or a grid `cols` wide; single-cell lights ignore it."""

    x: float
    y: float
    rot: float = 0.0
    shape: str = "row"
    cols: int = 0  # grid shape: pixels across (0 = as square as possible)
    z: float | None = None  # v4: height above the stage in metres (kept for Claude; not drawn)
    reverse: bool = False  # v4: pixel light mounted backwards: pixel 1 at the other end
    size: float | None = None  # v10: drawn size 0.5-3x (None: the type's look, else 1x) - display only
    cell: str | None = None  # v10: drawn cell square | circle (None: the type's look, else square)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"x": self.x, "y": self.y, "rot": self.rot}
        if self.shape != "row":
            d["shape"] = self.shape
        if self.shape == "grid" and self.cols:
            d["cols"] = self.cols
        if self.z is not None:
            d["z"] = self.z
        if self.reverse:
            d["reverse"] = True
        if self.size is not None:
            d["size"] = self.size
        if self.cell is not None:
            d["cell"] = self.cell
        return d


@dataclass
class FanConfig:
    """Gig fixes 19/12/2026 G1: a 2-ch haze machine's fan (levels 0-1). fixed: `level` while the haze is in use;
    follow: the haze output, never under `min`; pulse: `level` while the machine puts out haze and `run_on_s` after.
    Otherwise (off, between pulses, resting, auto-off, MASTER off / BLACKOUT) `idle` (None = the machine's minimum:
    DMX 0, e.g. 20 % on the Z-350; the fan is never forced off)."""

    mode: str = "fixed"  # fixed | follow | pulse
    level: float = 0.2
    min: float = 0.2
    run_on_s: float = 5.0
    idle: float | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"mode": self.mode, "level": round(self.level * 100, 1), "min": round(self.min * 100, 1),
                             "run_on_s": self.run_on_s}
        if self.idle is not None:
            d["idle"] = round(self.idle * 100, 1)
        return d


FAN_MODES = ("fixed", "follow", "pulse")
FAN_KEYS = {"mode", "level", "min", "run_on_s", "idle"}


def parse_fan(v: Any) -> FanConfig:
    """G1: the rig's `haze: fan:` block (levels in %)."""
    if v is None:
        return FanConfig()
    if not isinstance(v, dict) or set(v) - FAN_KEYS:
        raise ConfigError(f"haze fan: settings from {', '.join(sorted(FAN_KEYS))}, e.g. {{mode: fixed, level: 40}}")
    mode = v.get("mode", "fixed")
    if mode not in FAN_MODES:
        raise ConfigError("haze fan mode must be fixed, follow or pulse")
    return FanConfig(mode=mode, level=_pct(v.get("level", 20), "haze fan level"), min=_pct(v.get("min", 20), "haze fan min"),
                     run_on_s=_hz_num(v.get("run_on_s", 5), "haze fan run_on_s", 0, 600),
                     idle=None if v.get("idle") is None else _pct(v["idle"], "haze fan idle"))


@dataclass
class HazeConfig:
    enabled: bool = True
    default_mode: str = "off"  # off | manual | pulse
    level: float = 0.6
    boost_level: float = 1.0
    pulse_on_s: float = 5.0
    pulse_every_s: float = 120.0
    boost_s: float = 0.0  # 0 = while held; >0 = timed per press
    max_on_s: float = 60.0  # safety: longest continuous output
    rest_s: float = 30.0  # forced off time after max_on_s
    boost_cooldown_s: float = 20.0
    auto_off_s: float = 0.0  # manual/pulse revert to off after this (0 = never)
    pulse_level: float | None = None  # v4: pulse output level (None = level)
    presets: list[dict[str, Any]] = field(default_factory=list)  # v4: [{name, mode, level}], e.g. Haze 4 Med = 41 %
    # v12.1 (Haze tab): Auto (pulse) extras, machine protection, linking, the machine itself
    start_delay_s: float = 0.0  # Auto turned on -> first pulse after this
    min_gap_s: float = 0.0  # at least this long between the end of one output and the start of the next
    warm_up_s: float = 0.0  # after the app starts, no output until the machine is warm
    # G12 (20/12/2026): Vary (variation_pct) and Follow mood (mood_link, mood_every) were removed: old files still
    # load (the keys are read and dropped, so both are off) and the next save leaves them out
    pause_between: bool = False  # no Auto / manual output between songs (off by default)
    pause_blackout: bool = False  # no Auto / manual output while MASTER is off or BLACKOUT is on (off by default)
    pause_standby: bool = False  # v27: no Auto / manual output while STANDBY is on (off by default)
    machine: str | None = None  # the haze machine's fixture id (None = every haze fixture)
    min_useful: float = 0.0  # the lowest level that actually makes haze: any output below it is raised to it
    test_level: float | None = None  # the Test burst's level (None = level)
    # gig fixes 19/12/2026 G4: an Auto pulse on-time of half the interval or more was confirmed by a person
    long_pulse_ok: bool = False
    fan: FanConfig = field(default_factory=FanConfig)  # G1: a 2-ch machine's fan

    def to_dict(self) -> dict[str, Any]:
        """The rig file's `haze:` block (levels in %, auto-off in minutes)."""
        pc = lambda v: round(v * 100, 1)  # noqa: E731
        d: dict[str, Any] = {"enabled": self.enabled, "default_mode": self.default_mode, "level": pc(self.level),
                             "boost_level": pc(self.boost_level), "pulse_on_s": self.pulse_on_s,
                             "pulse_every_s": self.pulse_every_s, "boost_s": self.boost_s, "max_on_s": self.max_on_s,
                             "rest_s": self.rest_s, "boost_cooldown_s": self.boost_cooldown_s,
                             "auto_off_min": round(self.auto_off_s / 60, 2)}
        if self.pulse_level is not None:
            d["pulse_level"] = pc(self.pulse_level)
        if self.presets:
            d["presets"] = [preset_out(p) for p in self.presets]
        d.update({"start_delay_s": self.start_delay_s, "min_gap_s": self.min_gap_s, "warm_up_s": self.warm_up_s,
                  "pause_between": self.pause_between, "pause_blackout": self.pause_blackout,
                  "pause_standby": self.pause_standby,
                  "machine": self.machine or "", "min_useful": pc(self.min_useful)})
        if self.test_level is not None:
            d["test_level"] = pc(self.test_level)
        if self.long_pulse_ok:
            d["long_pulse_ok"] = True
        d["fan"] = self.fan.to_dict()
        return d

    def long_pulses(self) -> list[str]:
        """G4: Auto pulses that run half their interval or more (the settings, then each Auto preset), described."""
        out = []
        if self.pulse_on_s >= LONG_PULSE * self.pulse_every_s:
            out.append(f"{self.pulse_on_s:g} s every {self.pulse_every_s:g} s")
        for p in self.presets:
            if "pulse_every_s" in p and p.get("pulse_on_s", 5) >= LONG_PULSE * p["pulse_every_s"]:
                out.append(f"preset {p['name']}: {p.get('pulse_on_s', 5):g} s every {p['pulse_every_s']:g} s")
        return out


def haze_machine_type(patch: Any, machine: str | None) -> Any:
    """G1: the haze machine's fixture type (the chosen machine, else the first haze fixture in the patch), or None."""
    if machine is not None and machine in patch.fixtures:
        return patch.fixtures[machine].type
    return next((f.type for f in patch.fixtures.values() if f.type.kind == Kind.HAZE), None)


LONG_PULSE = 0.5  # G4: an Auto pulse on-time at or over this share of the interval needs confirming


PRESET_LEVELS = ("level", "pulse_level", "boost_level")


def preset_out(p: dict[str, Any]) -> dict[str, Any]:
    """A haze preset as written / shown (levels in %)."""
    return {k: (round(v * 100, 1) if k in PRESET_LEVELS else v) for k, v in p.items()}


# v12.1: Auto presets every rig starts with (quick changes for the room); a rig's own presets replace them
STARTER_PRESETS: list[dict[str, Any]] = [
    {"name": n, "mode": "pulse", "pulse_level": lv / 100, "pulse_on_s": on, "pulse_every_s": every}
    for n, lv, on, every in (("Light", 30, 3, 180), ("Medium", 45, 5, 120), ("Heavy", 70, 8, 60),
                             ("Small pub", 25, 2, 240), ("Big room", 60, 8, 90), ("Outdoor", 80, 10, 45),
                             ("Aircon on", 55, 6, 75))  # G12: no Vary any more
]


@dataclass
class OscConfig:
    port: int | None = None  # None = OSC input off
    allow: list[str] = field(default_factory=list)  # networks allowed to send; empty = this computer + private


@dataclass
class DrumConfig:
    """v11 DRUM mode settings, per rig (`drum:`): flash time, fade tail, lights left out of DRUM mode."""

    flash_ms: int = 120  # how long a hit holds the light on, every pad (v11: no per-pad time)
    tail: bool = False  # fade to black after the flash time instead of cutting
    tail_ms: int = 250
    exclude: tuple[str, ...] = ()  # fixture ids, groups or kind names (heads, kick ...): not drum lights

    def to_dict(self) -> dict[str, Any]:
        return {"flash_ms": self.flash_ms, "tail": self.tail, "tail_ms": self.tail_ms, "exclude": list(self.exclude)}

    @property
    def tail_s(self) -> float:
        return self.tail_ms / 1000 if self.tail else 0.0


DRUM_KEYS = {"flash_ms", "tail", "tail_ms", "exclude"}
DRUM_DEFAULTS = DrumConfig()


def parse_drum(d: Any, patch: Patch | None = None) -> DrumConfig:
    """The rig's `drum:` block (v11), checked; missing = the defaults."""
    if d is None:
        return DrumConfig()
    if not isinstance(d, dict) or set(d) - DRUM_KEYS:
        raise ConfigError(f"drum: settings are {', '.join(sorted(DRUM_KEYS))}")

    def ms(k: str, lo: int, hi: int) -> int:
        v = d.get(k, getattr(DRUM_DEFAULTS, k))
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
            raise ConfigError(f"drum {k}: {lo}-{hi} ms")
        return int(round(v))

    tail = d.get("tail", False)
    if not isinstance(tail, bool):
        raise ConfigError("drum tail: true or false")
    ex = d.get("exclude") or []
    if not isinstance(ex, list) or not all(isinstance(x, str) and x for x in ex):
        raise ConfigError("drum exclude: a list of lights, groups or kinds")
    kinds = {k.value for k in Kind}
    if patch is not None:
        for x in ex:
            if x not in kinds:
                try:
                    patch.resolve([x])
                except ConfigError as e:
                    raise ConfigError(f"drum exclude: unknown light or group {x!r}") from e
    return DrumConfig(ms("flash_ms", 10, 2000), tail, ms("tail_ms", 20, 2000), tuple(dict.fromkeys(ex)))


def resolve_lights(names: tuple[str, ...] | list[str], patch: Patch, present: list[str]) -> frozenset[str]:
    """Fixture ids in the rig for a list of ids, groups or kind names."""
    kinds = {k.value for k in Kind}
    ids: set[str] = set()
    for name in names:
        if name in kinds:
            ids.update(f.id for f in patch.fixtures.values() if f.kind.value == name)
        else:
            ids.update(patch.resolve([name]))
    return frozenset(f for f in present if f in ids)


@dataclass
class Rig:
    name: str
    patch: Patch
    present: list[str]  # fixture ids in this rig
    grand_master: float = 1.0
    sub_masters: dict[Kind, float] = field(default_factory=lambda: {k: 1.0 for k in Kind})
    flash_level: float = 1.0
    fade_s: float = 0.3  # grand/sub-master fade time across the full range
    head_limits: dict[str, HeadLimit] = field(default_factory=dict)
    haze: HazeConfig = field(default_factory=HazeConfig)
    kick_colour: dict[str, float] = field(default_factory=lambda: {"red": 1.0, "green": 1.0, "blue": 1.0})
    kick_colour_set: bool = False  # v10: the rig file sets kick_colour (else it's only the white fallback, kicklight.py)
    startup_master: bool = True
    nodes: list[tuple[str, str]] = field(default_factory=list)  # (mac, name)
    node_types: dict[str, str] = field(default_factory=dict)  # v21: mac -> node / receiver / midi (rig file `type:`)
    node_din: dict[str, str] = field(default_factory=dict)  # v18: MIDI node mac -> DIN OUT source (missing = both)
    outputs: list[dict[str, Any]] = field(default_factory=list)  # v4: each has `universe` (0 when not given)
    output_warnings: list[str] = field(default_factory=list)  # e.g. "no universe: given, assumed 0"
    midi_inputs: list[str] = field(default_factory=list)  # port-name fragments; empty = every port
    midi_aliases: dict[str, str] = field(default_factory=dict)  # v4: port-name fragment -> alias (Drums, Pedalboard)
    midi_outputs: list[dict[str, Any]] = field(default_factory=list)  # v4: [{device: midi-out:X, alias}]
    layout: dict[str, Placement] = field(default_factory=dict)  # fixture id -> where it is on the grid
    centre: tuple[float, float] | None = None  # v8: stage centrelines (layout: centre: {x, y}); None = auto
    osc: OscConfig = field(default_factory=OscConfig)
    change_fade_s: float = 0.0  # crossfade when picking a scene, show or look (0 = cut, as v1)
    release_fade_s: float = 0.0  # v3.4: MASTER on / blackout off / Flash FX release fade back in (0 = cut, as v1)
    radio_channel: int | None = None  # 0.05 node radio channel (1-13); None = leave it as it is
    node_midi_out: bool = True  # v19: laptop MIDI out to the nodes ("0.05 MIDI Out"); off = not offered, nothing sent
    tempo: TempoConfig = field(default_factory=TempoConfig)
    profile: Profile = V1_DEFAULT  # which profile rules apply (rules 1-3)
    exempt: frozenset[str] = frozenset()  # fixture ids MASTER never affects (rule 3)
    points: dict[str, Point] = field(default_factory=dict)  # head position points (v3)
    auto: Any = None  # classify.AutoConfig: class overrides and lights left out of the auto show (v3.3)
    autopilot: dict[str, Any] = field(default_factory=dict)  # autopilot settings over the defaults (v3.4)
    head_zones: dict[str, Any] = field(default_factory=dict)  # v7: head id -> [zones.Zone] (rule 8)
    zone_speed: float = 1.0  # v7: range a second a head moves at while going round a zone
    calibration: Any = None  # v9: stagecal.Calibration (where each head is in the room), or None
    room_zones: list[Any] = field(default_factory=list)  # v9: stagegeo.Box - no beam passes through (rule 8)
    mount: dict[str, str] = field(default_factory=dict)  # v9: manual mount per head (no calibration)
    drum: DrumConfig = field(default_factory=DrumConfig)  # v11 DRUM mode settings
    standby: Any = None  # v27: standby.StandbyConfig (the STANDBY key's slots and fades); None = the defaults
    # v13 3D view (place3d.py): true positions in metres, props and the room (the 2D layout is unchanged)
    place3d: dict[str, dict[str, Any]] = field(default_factory=dict)
    props: list[dict[str, Any]] = field(default_factory=list)
    room: dict[str, Any] = field(default_factory=dict)
    # v26 B1: the stage's width x depth in metres (`stage_size:`), the one size the stage plan and the 3D view share;
    # None = the stage plan's extent (place3d.stage_size)
    stage_dims: tuple[float, float] | None = None
    # v26 B3: points.yaml (show-wide points, zones, safe park) laid over this rig; None = no points.yaml
    show_points: Any = None
    safe_park_show: bool | None = None  # the show's safe park (None: the calibration's, as v9)

    def set_drum(self, cfg: DrumConfig) -> None:
        """v11: new DRUM mode settings applied live (the light sets below are worked out again)."""
        self.drum = cfg
        for k in ("drum_excluded", "drum_lights"):
            self.__dict__.pop(k, None)

    @cached_property
    def drum_excluded(self) -> frozenset[str]:
        """v11: lights left out of DRUM mode (they keep the look while DRUM is on)."""
        return resolve_lights(self.drum.exclude, self.patch, self.present)

    @cached_property
    def drum_lights(self) -> frozenset[str]:
        """v11: the lights DRUM mode gates - every light in the rig but the excluded ones and haze (rule 5);
        empty when the profile has no drum flash (rule 2)."""
        if not self.profile.drum_flash:
            return frozenset()
        out = self.drum_excluded
        return frozenset(f for f in self.present if f not in out and self.patch.fixtures[f].kind != Kind.HAZE)

    def curve_problems(self) -> list[str]:
        """v10 item 4: fixture types with a non-linear output curve but only 8-bit channels - few DMX steps
        near black, so fades may step at the bottom."""
        from .intensity import is_linear, steps_near_black

        out, seen = [], set()
        for f in self.fixtures:
            t = f.type
            if t.key in seen or t.kind == Kind.HAZE:
                continue
            seen.add(t.key)
            cv = t.output_curve
            fine = t.fine_colour or (t.fine_dimmer and t.pixels <= 1)
            if not is_linear(cv) and not fine:
                n = steps_near_black(cv, False)
                out.append(f"{t.name}: 8-bit with a {cv if isinstance(cv, str) else 'custom'} output curve - only {n} "
                           "DMX steps in the bottom 10 % of a fade, so fades may step near black")
        return out

    def output_curve(self, fid: str) -> Any:
        """v10: the output curve for a fixture (v15: its type's; rigs no longer override it)."""
        return self.patch.fixtures[fid].type.output_curve

    def pose(self, fid: str) -> Any:
        """v9: the head's calibrated pose (stagegeo.HeadPose), or None when it isn't calibrated."""
        return self.calibration.pose(fid) if self.calibration is not None else None

    @property
    def safe_park(self) -> bool:
        """v9 / v26 B3: safe park on blackout - the show's setting (points.yaml), else the calibration's."""
        if self.safe_park_show is not None:
            return self.safe_park_show
        return bool(self.calibration is not None and self.calibration.safe_park)

    @cached_property
    def approx_poses(self) -> dict[str, Any]:
        """v26 B3: a pose for each moving head that isn't calibrated but has its mount set (Moving heads tab / Set up
        head): from its 3D place + mount (place3d.approx_pose). Used to aim it at stage points; a head with no mount
        set has none (it uses a point's fallback angles)."""
        from .place3d import approx_pose, placements, type_figures

        want = [f for f in self.fixtures if f.type.has("pan") and not f.type.colour_only
                and self.pose(f.id) is None and f.id in self.mount]
        if not want:
            return {}
        pl = placements(self)
        return {f.id: approx_pose(pl[f.id], self.mount[f.id], type_figures(f.type).get("size_m"),
                                  f.type.pan_range, f.type.tilt_range) for f in want}

    def aim_pose(self, fid: str) -> Any:
        """v26 B3: the pose a head aims at stage points with - calibrated / matched / axis set, else approximate
        (mount set), else None."""
        p = self.pose(fid)
        return p if p is not None else self.approx_poses.get(fid)

    def head_mount(self, fid: str) -> str | None:
        """v9: upright / hung / side_l / side_r - from calibration, else the manual setting, else None."""
        p = self.pose(fid)
        return p.mount if p is not None else self.mount.get(fid)

    def layout_centre(self) -> tuple[float, float]:
        """v8 stage centrelines in grid cells: (x of the vertical line, y of the horizontal line). Set on the
        Layout page (`layout: centre: {x, y}`), else the middle of all the lights on the stage (not haze)."""
        if self.centre is not None:
            return self.centre
        from .fixtures import Kind
        from .layout import full_layout

        lay = full_layout(self)
        pts = [lay[f.id] for f in self.fixtures if f.id in lay and f.kind != Kind.HAZE]
        if not pts:
            return (0.0, 0.0)
        xs, ys = [p.x for p in pts], [p.y for p in pts]
        return ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)

    def point_problems(self) -> list[str]:
        """Points with a head outside this rig's head limits or inside an exclusion zone (v7); they're
        still held at the limit / the zone's edge at output (rule 8)."""
        out = []
        movers = [f.id for f in self.fixtures if f.type.has("pan") and not f.type.colour_only]
        for pt in self.points.values():
            each = dict(pt.heads)
            if "*" in each:  # v8: the all-heads entry, checked on every head without its own
                star = each.pop("*")
                each.update({f: star for f in movers if f not in each})
            for fid, (pan, tilt) in each.items():
                lim = self.limit(fid)
                if not (lim.pan[0] <= pan <= lim.pan[1] and lim.tilt[0] <= tilt <= lim.tilt[1]):
                    out.append(f"point {pt.name}: {fid} is outside its head limits (pan {pan:.0%}, tilt {tilt:.0%}); "
                               f"it's held at the limit (rule 8): re-aim it")
                z = self.zone_at(fid, pan, tilt)
                if z is not None:
                    then = "its colour is off there" if z.black else "it's held at the zone's edge"
                    out.append(f"point {pt.name}: {fid} is inside exclusion zone {z.name} (pan {pan:.0%}, tilt {tilt:.0%}); "
                               f"{then} (rule 8): re-aim it")
        return out

    def zone_at(self, fid: str, pan: float, tilt: float) -> Any:
        """v7: the exclusion zone (if any) a head pointed at pan / tilt (0-1) would be inside."""
        return next((z for z in self.head_zones.get(fid, []) if z.inside((pan, tilt))), None)

    @property
    def fixtures(self):
        return [self.patch.fixtures[i] for i in self.present]

    @property
    def universes(self) -> list[int]:
        return sorted({f.universe for f in self.fixtures}) or [0]

    def limit(self, fid: str) -> HeadLimit:
        return self.head_limits.get(fid, HeadLimit())


def _secs(v: Any, what: str, lo: float = 0.0) -> float:
    """Seconds, at least `lo` (haze timers, fade time)."""
    try:
        f = float(v)
    except (TypeError, ValueError) as e:
        raise ConfigError(f"{what} must be a number of seconds, not {v!r}") from e
    if isinstance(v, bool) or f < lo or f != f or f == float("inf"):
        raise ConfigError(f"{what} must be {lo:g} s or more")
    return f


def _pct(v: Any, what: str) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError) as e:
        raise ConfigError(f"{what} must be a number 0-100 %, not {v!r}") from e
    if not 0 <= f <= 100:
        raise ConfigError(f"{what} must be 0-100 %")
    return f / 100


def _range(v: Any, what: str) -> tuple[float, float]:
    if not isinstance(v, (list, tuple)) or len(v) != 2:
        raise ConfigError(f"{what} must be [min, max] in %")
    lo, hi = (_pct(x, what) for x in v)
    if lo > hi:
        raise ConfigError(f"{what}: min above max")
    return (lo, hi)


def parse_rig(data: dict, patch: Patch) -> Rig:
    name = data.get("name", "rig")
    present = patch.resolve(data.get("fixtures", ["all"]))
    profile = parse_profile(data.get("profile"))
    subs = {k: 1.0 for k in Kind}
    for k, v in (data.get("sub_masters") or {}).items():
        try:
            subs[Kind(k)] = _pct(v, f"sub_master {k}")
        except ValueError as e:
            raise ConfigError(f"unknown sub-master {k!r}") from e
    limits = {}
    for fid, lim in (data.get("head_limits") or {}).items():
        if fid not in patch.fixtures:
            raise ConfigError(f"head_limits: unknown fixture {fid!r}")
        if not isinstance(lim, dict):
            raise ConfigError(f"head_limits {fid}: needs pan: [min, max] and/or tilt: [min, max] in %")
        limits[fid] = HeadLimit(
            _range(lim.get("pan", [0, 100]), f"{fid} pan"),
            _range(lim.get("tilt", [0, 100]), f"{fid} tilt"),
        )
    haze = parse_haze(data.get("haze"))
    if haze.machine is not None:  # v12.1: the haze machine is a haze fixture in the patch
        m = patch.fixtures.get(haze.machine)
        if m is None or m.type.kind != Kind.HAZE:
            raise ConfigError(f"haze machine: {haze.machine!r} isn't a haze fixture in the patch")
    hm = haze_machine_type(patch, haze.machine)
    if hm is not None and hm.min_useful and "min_useful" not in (data.get("haze") or {}):
        haze = replace(haze, min_useful=hm.min_useful)  # G1: the machine type's lowest useful output (Z-350: 5 %)
    kick_data = data.get("kick_colour") or {"red": 100, "green": 100, "blue": 100}
    if not isinstance(kick_data, dict) or set(kick_data) - set(EMITTERS):
        raise ConfigError(f"kick_colour: emitter levels in %, from {', '.join(EMITTERS)}")
    kick = {k: _pct(v, f"kick colour {k}") for k, v in kick_data.items()}
    if data.get("curves"):  # v15: curves live on the fixture type; the upgrade moves them, a hand edit is ignored
        log.warning("rig %s: curves: ignored (v15: set the output curve on the fixture type)", name)
    outputs, out_warn = parse_outputs(data.get("outputs"))
    midi_in, midi_alias = parse_midi_inputs(data.get("midi_inputs"))
    rig = Rig(
        name=name,
        patch=patch,
        present=present,
        grand_master=_pct(data.get("grand_master", 100), "grand_master"),
        sub_masters=subs,
        flash_level=_pct(data.get("flash_level", 100), "flash_level"),
        fade_s=_secs(data.get("fade_s", 0.3), "fade_s"),
        head_limits=limits,
        haze=haze,
        kick_colour=kick,
        kick_colour_set=bool(data.get("kick_colour")),
        startup_master=bool((data.get("startup") or {}).get("master", True)),
        nodes=[(n["mac"].upper(), n.get("name", "")) for n in data.get("nodes") or []],
        node_types={n["mac"].upper(): str(n["type"]) for n in data.get("nodes") or [] if n.get("type")},
        node_din=_node_din(data.get("nodes") or []),
        outputs=outputs,
        output_warnings=out_warn,
        midi_inputs=midi_in,
        midi_aliases=midi_alias,
        midi_outputs=_midi_outputs(data.get("midi_outputs")),
        layout=_layout(data.get("layout"), patch),
        centre=_centre(data.get("layout"), patch),
        profile=profile,
        exempt=resolve_exempt(profile, patch, present),
        osc=_osc(data.get("osc")),
        change_fade_s=_secs(data.get("change_fade_s", 0), "change_fade_s"),
        release_fade_s=_secs(data.get("release_fade_s", 0), "release_fade_s"),
        radio_channel=_channel(data.get("radio_channel")),
        node_midi_out=data.get("node_midi_out", True) is not False,
        tempo=_tempo(data.get("tempo")),
        points=parse_points(data.get("positions"), patch),
        auto=_auto(data.get("auto"), patch),
        autopilot=_autopilot(data.get("autopilot")),
        head_zones=_zones(data.get("head_zones"), patch, present),
        zone_speed=_zone_speed(data.get("zone_speed", 100)),
        **_view3d(data, patch),
        drum=parse_drum(data.get("drum"), patch),
        standby=_standby(data.get("standby")),
        **_stage_space(data, patch, present),
    )
    _anchor_poses(rig)
    return rig


def _anchor_poses(rig: Rig) -> None:
    """G10 (#100 / #101): a calibrated head aims from its 3D place. The pose gives the axis geometry (rotation, tilt
    zero, ranges); the beam origin is the place3d `at` plus the lens height up the pose's yoke axis, the same point
    the 3D view draws the head's tilt pivot at. A head with no saved 3D place keeps the pose's own position."""
    cal = rig.calibration
    if cal is None or not cal.heads or not rig.place3d:
        return
    from .place3d import beam_origin, type_figures

    for fid, hc in list(cal.heads.items()):
        place = rig.place3d.get(fid)
        if place is None or fid not in rig.patch.fixtures:
            continue
        size = type_figures(rig.patch.fixtures[fid].type).get("size_m")
        hc.pose = replace(hc.pose, pos=beam_origin(place["at"], hc.pose.rot, size))


def _view3d(data: dict, patch: Patch) -> dict[str, Any]:
    """v13: place3d / props / room, checked."""
    from .place3d import parse_place3d, parse_props, parse_room

    return {"place3d": parse_place3d(data.get("place3d"), set(patch.fixtures)), "props": parse_props(data.get("props")),
            "room": parse_room(data.get("room")), "stage_dims": parse_stage_size(data.get("stage_size"))}


def parse_stage_size(d: Any) -> tuple[float, float] | None:
    """v26 B1: rig `stage_size: {width, depth}` in metres (1-50 each), or None when not set."""
    if d is None:
        return None
    if not isinstance(d, dict) or set(d) != {"width", "depth"}:
        raise ConfigError("stage_size: {width, depth} in metres")
    out = []
    for k in ("width", "depth"):
        v = d[k]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not 1 <= v <= 50:
            raise ConfigError(f"stage_size {k}: 1 to 50 metres")
        out.append(float(v))
    return (out[0], out[1])


def _stage_space(data: dict, patch: Patch, present: list[str]) -> dict[str, Any]:
    from .stagecal import parse_calibration, parse_mounts, parse_room_zones

    heads = {f: patch.fixtures[f] for f in present
             if patch.fixtures[f].type.has("pan") and not patch.fixtures[f].type.colour_only}
    return {"calibration": parse_calibration(data.get("calibration"), heads),
            "room_zones": parse_room_zones(data.get("room_zones")),
            "mount": parse_mounts(data.get("mount"), heads)}


def _zones(d: Any, patch: Patch, present: list[str]) -> dict[str, Any]:
    from .zones import parse_zones

    heads = {f: patch.fixtures[f] for f in present
             if patch.fixtures[f].type.has("pan") and not patch.fixtures[f].type.colour_only}
    out = parse_zones(d, heads)  # v10: `scope: type | all` zones spread to every head in scope (missing = head)
    seen: dict[str, tuple[str, dict[str, Any]]] = {}
    for fid, zs in out.items():  # copies of one scoped zone must agree (the editor writes them all at once)
        for z in zs:
            if z.scope == "head":
                continue
            key = f"{z.name}|{z.scope}|{heads[fid].type.key if z.scope == 'type' else ''}"
            d0 = z.to_dict()
            if key in seen and seen[key][1] != d0:
                raise ConfigError(f"head_zones: zone {z.name!r} ({z.scope}) differs on {seen[key][0]} and {fid}; "
                                  "a zone for several heads is the same on each")
            seen.setdefault(key, (fid, d0))
    return out


def _zone_speed(v: Any) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not 5 <= v <= 1000:
        raise ConfigError("zone_speed: 5-1000 (% of the range a second)")
    return float(v) / 100


def _standby(d: Any) -> Any:
    from .standby import parse_standby

    return parse_standby(d)


def _autopilot(d: Any) -> dict[str, Any]:
    from .autopilot import parse_config

    return parse_config(d)


def _auto(d: Any, patch: Patch) -> Any:
    from .classify import parse_auto

    return parse_auto(d, patch)


def _unit(v: Any, what: str) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError) as e:
        raise ConfigError(f"{what} must be 0-1") from e
    if isinstance(v, bool) or not 0 <= f <= 1:
        raise ConfigError(f"{what} must be 0-1")
    return f


def parse_point(name: str, v: Any, patch: Patch) -> Point:
    import re

    what = f"position {name}"
    if not re.match(r"^[a-z0-9][a-z0-9_-]{0,39}$", str(name)):
        raise ConfigError(f"{what}: names use lower case letters, digits, _ or -")
    if not isinstance(v, dict) or set(v) - {"description", "tags", "stage", "heads", "at"}:
        raise ConfigError(f"{what}: description, tags, stage, at: [x, y, z] (metres) and heads: {{head: {{pan, tilt}}}}")
    heads: dict[str, tuple[float, float]] = {}
    for fid, pv in (v.get("heads") or {}).items():
        if fid == "*":  # v8: every head without its own entry (Palettes.position reads it)
            if not isinstance(pv, dict) or set(pv) != {"pan", "tilt"}:
                raise ConfigError(f"{what} *: needs pan and tilt (0-1)")
            heads["*"] = (_unit(pv["pan"], f"{what} * pan"), _unit(pv["tilt"], f"{what} * tilt"))
            continue
        if fid not in patch.fixtures:
            raise ConfigError(f"{what}: unknown fixture {fid!r}")
        t = patch.fixtures[fid].type
        if t.colour_only:
            raise ConfigError(f"{what}: {fid} is colour only (rule 7)")
        if not t.has("pan"):
            raise ConfigError(f"{what}: {fid} has no pan/tilt")
        if not isinstance(pv, dict) or set(pv) != {"pan", "tilt"}:
            raise ConfigError(f"{what} {fid}: needs pan and tilt (0-1)")
        heads[str(fid)] = (_unit(pv["pan"], f"{what} {fid} pan"), _unit(pv["tilt"], f"{what} {fid} tilt"))
    tags = v.get("tags") or []
    if isinstance(tags, str):
        tags = [tags]
    if not isinstance(tags, list) or not all(isinstance(x, str) and x.strip() for x in tags):
        raise ConfigError(f"{what}: tags is a list of words, e.g. [band, safe]")
    stage = v.get("stage") or {}
    if not isinstance(stage, dict):
        raise ConfigError(f"{what}: stage is {{x, y, z}}")
    for k, allowed in (("x", STAGE_X), ("y", STAGE_Y), ("z", STAGE_Z)):
        if k in stage and stage[k] not in allowed:
            raise ConfigError(f"{what}: stage {k} is one of {', '.join(allowed)}")
    if set(stage) - {"x", "y", "z"}:
        raise ConfigError(f"{what}: stage is {{x, y, z}}")
    at = None
    if v.get("at") is not None:
        from .stagecal import vec3

        at = vec3(v["at"], f"{what} at")
    return Point(str(name), heads, str(v.get("description") or ""), [str(x).strip() for x in tags],
                 {k: str(x) for k, x in stage.items()}, at)


def parse_points(d: Any, patch: Patch) -> dict[str, Point]:
    if d is None:
        return {}
    if not isinstance(d, dict):
        raise ConfigError("positions: named points, each with heads: {head: {pan, tilt}}")
    return {str(k): parse_point(str(k), v, patch) for k, v in d.items()}


def _channel(v: Any) -> int | None:
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 13:
        raise ConfigError("radio_channel must be 1-13 (the Wi-Fi channel the node and receivers use)")
    return v


def _tempo(d: Any) -> TempoConfig:
    from .beat import BeatParams
    from .tempo import SOURCE_ALIASES

    if d is None:
        return TempoConfig()
    beat_keys = set(BeatParams.RANGES) | set(BeatParams.FLAGS) | {"weights"}
    if not isinstance(d, dict) or set(d) - {"source", "kick_note", "timeout_s"} - beat_keys:
        raise ConfigError(f"tempo: source ({', '.join(SOURCES)}), kick_note, timeout_s, and the drums tracker's "
                          f"{', '.join(sorted(beat_keys))}")
    src = SOURCE_ALIASES.get(d.get("source", "tap"), d.get("source", "tap"))
    if src not in SOURCES:
        raise ConfigError(f"tempo source must be one of {', '.join(SOURCES)}")
    try:
        beat = BeatParams().update({k: v for k, v in d.items() if k in beat_keys})
    except ValueError as e:
        raise ConfigError(str(e)) from None
    try:
        note = int(d.get("kick_note", 36))
    except (TypeError, ValueError) as e:
        raise ConfigError("tempo kick_note must be a MIDI note number") from e
    if not 0 <= note <= 127:
        raise ConfigError("tempo kick_note must be 0-127")
    return TempoConfig(src, note, _secs(d.get("timeout_s", 30), "tempo timeout_s", 1), beat)


def _osc(d: Any) -> OscConfig:
    if d is None or d is False:
        return OscConfig()
    if not isinstance(d, dict):
        raise ConfigError("osc: needs port (and optionally allow: [networks])")
    try:
        port = int(d["port"])
    except (KeyError, TypeError, ValueError) as e:
        raise ConfigError("osc: needs a port number, e.g. port: 9000") from e
    if not 1024 <= port <= 65535:
        raise ConfigError("osc port must be 1024-65535")
    allow = d.get("allow") or []
    if not isinstance(allow, list):
        raise ConfigError("osc allow: a list of addresses or networks, e.g. [192.168.1.0/24]")
    import ipaddress

    for a in allow:
        try:
            ipaddress.ip_network(str(a), strict=False)
        except ValueError as e:
            raise ConfigError(f"osc allow: {a!r} isn't an address or network") from e
    return OscConfig(port, [str(a) for a in allow])


def parse_midi_inputs(d: Any) -> tuple[list[str], dict[str, str]]:
    """`midi_inputs:` - port-name fragments (v3: [UM-ONE]) and/or devices with an alias (v4:
    [{device: midi-in:UM-ONE, alias: Drums}]); `all` or nothing = open every port."""
    if d is None or d == "all":
        return [], {}
    if not isinstance(d, list):
        raise ConfigError("midi_inputs: a list of port names or {device, alias}, or all")
    names, aliases = [], {}
    for x in d:
        if isinstance(x, dict):
            dev = str(x.get("device") or "")
            if not dev or set(x) - {"device", "alias"}:
                raise ConfigError("midi_inputs: each device is {device: midi-in:<port name>, alias: <name>}")
            name = dev.split(":", 1)[1] if dev.startswith("midi-in:") else dev
            names.append(name)
            if x.get("alias"):
                aliases[name] = str(x["alias"])
        else:
            names.append(str(x))
    return names, aliases


def _midi_outputs(d: Any) -> list[dict[str, Any]]:
    if d is None:
        return []
    if not isinstance(d, list) or not all(isinstance(x, dict) and x.get("device") for x in d):
        raise ConfigError("midi_outputs: a list of {device: midi-out:<port name>, alias: <name>}")
    return [dict(x) for x in d]


CARRIES_ALL = ("node", "log", "null")  # drivers that send every universe (nodes are set per node)
NETWORK = ("artnet", "sacn")  # every universe unless `universes:` maps some


def output_carries(o: dict[str, Any], universe: int) -> bool:
    if o["driver"] in CARRIES_ALL:
        return True
    if o["driver"] in NETWORK:
        m = o.get("universes")
        return not m or universe in {int(k) for k in m}
    return o.get("universe", 0) == universe


def routing_problems(rig: Rig) -> list[str]:
    """Universes with lights but nothing sending them, outputs sending a universe with no lights."""
    out = list(rig.output_warnings)
    used = set(rig.universes) if rig.fixtures else set()
    for u in sorted(used):
        if not any(output_carries(o, u) for o in rig.outputs):
            out.append(f"universe {u} has lights but no output sends it; add one or set an output's universe")
    for i, o in enumerate(rig.outputs):
        if "universe" in o and o["universe"] not in used and o["driver"] not in CARRIES_ALL:
            out.append(f"output {i + 1} ({o.get('alias') or o.get('port') or o['driver']}) sends universe "
                       f"{o['universe']}, which has no lights")
    return out


TIMING_KEYS = ("break_method", "break_us", "mab_us", "fps", "channels")


def parse_outputs(d: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """The rig's `outputs:`, checked: known driver (v3 ids read), `universe:` 0-15 for interfaces that
    carry one universe (missing -> 0, with a warning so the routing is confirmed, not guessed)."""
    from .output import DRIVERS, driver_id

    if d is None:
        return [{"driver": "null"}], []
    if not isinstance(d, list):
        raise ConfigError("outputs: a list, e.g. - {driver: usb_dmx_open, port: COM3, universe: 0}")
    out, warn = [], []
    for i, o in enumerate(d):
        if not isinstance(o, dict) or "driver" not in o:
            raise ConfigError(f"outputs {i + 1}: needs driver ({', '.join(sorted(DRIVERS))})")
        o = dict(o)
        o["driver"] = driver_id(o["driver"])
        if o["driver"] not in DRIVERS:
            raise ConfigError(f"outputs {i + 1}: unknown driver {o['driver']!r}; one of {', '.join(sorted(DRIVERS))}")
        if o["driver"] in CARRIES_ALL or o["driver"] in NETWORK:
            if o["driver"] in CARRIES_ALL:
                o.pop("universe", None)
        elif "universe" not in o:
            o["universe"] = 0
            where = o.get("alias") or o.get("port") or o["driver"]
            warn.append(f"output {i + 1} ({where}) has no universe: given; it sends universe 0. "
                        "Confirm it in the routing table (Layout page)")
        if "universe" in o:
            u = o["universe"]
            if isinstance(u, bool) or not isinstance(u, int) or not 0 <= u <= 15:
                raise ConfigError(f"outputs {i + 1}: universe 0-15")
        timing = {k: o[k] for k in TIMING_KEYS if k in o}
        if timing:  # v5: open-style USB DMX only; missing ones take the defaults, no warning
            if o["driver"] != "usb_dmx_open":
                raise ConfigError(f"outputs {i + 1}: {', '.join(sorted(timing))} only apply to usb_dmx_open")
            from .output.enttec import check_timing

            try:
                check_timing(**timing)
            except ValueError as e:
                raise ConfigError(f"outputs {i + 1}: {e}") from None
        out.append(o)
    return out, warn


def parse_haze(d: Any) -> HazeConfig:
    """The rig's `haze:` block, checked (levels in %, auto-off in minutes)."""
    h = d or {}
    if not isinstance(h, dict):
        raise ConfigError("haze: needs settings like level: 60")
    bad = set(h) - HAZE_KEYS
    if bad:
        raise ConfigError(f"haze: unknown settings {sorted(bad)}; known: {', '.join(sorted(HAZE_KEYS))}")
    h = drop_removed(h)  # G12: Vary / Follow mood from an old file: off
    mode = h.get("default_mode", "off")
    if mode is False:  # YAML reads a bare `off` as false
        mode = "off"
    haze = HazeConfig(
        enabled=bool(h.get("enabled", True)),
        default_mode=mode,
        level=_pct(h.get("level", 60), "haze level"),
        boost_level=_pct(h.get("boost_level", 100), "haze boost_level"),
        pulse_on_s=_secs(h.get("pulse_on_s", 5), "haze pulse_on_s", 0.1),
        pulse_every_s=_secs(h.get("pulse_every_s", 120), "haze pulse_every_s", 0.2),
        boost_s=_secs(h.get("boost_s", 0), "haze boost_s"),
        max_on_s=_secs(h.get("max_on_s", 60), "haze max_on_s", 1),
        rest_s=_secs(h.get("rest_s", 30), "haze rest_s"),
        boost_cooldown_s=_secs(h.get("boost_cooldown_s", 20), "haze boost_cooldown_s"),
        auto_off_s=_secs(h.get("auto_off_min", 0), "haze auto_off_min") * 60,
        pulse_level=None if h.get("pulse_level") is None else _pct(h["pulse_level"], "haze pulse_level"),
        presets=_haze_presets(h.get("presets")),
        start_delay_s=_secs(h.get("start_delay_s", 0), "haze start_delay_s"),
        min_gap_s=_secs(h.get("min_gap_s", 0), "haze min_gap_s"),
        warm_up_s=_secs(h.get("warm_up_s", 0), "haze warm_up_s"),
        pause_between=_flag(h.get("pause_between", False), "haze pause_between"),
        pause_blackout=_flag(h.get("pause_blackout", False), "haze pause_blackout"),
        pause_standby=_flag(h.get("pause_standby", False), "haze pause_standby"),
        machine=(str(h["machine"]) if h.get("machine") else None),
        min_useful=_pct(h.get("min_useful", 0), "haze min_useful"),
        test_level=None if h.get("test_level") is None else _pct(h["test_level"], "haze test_level"),
        long_pulse_ok=_flag(h.get("long_pulse_ok", False), "haze long_pulse_ok"),
        fan=parse_fan(h.get("fan")),
    )
    if haze.default_mode not in ("off", "manual", "pulse"):
        raise ConfigError("haze default_mode must be off, manual or pulse")
    if haze.pulse_on_s >= haze.pulse_every_s:
        raise ConfigError("haze pulse_on_s must be shorter than pulse_every_s")
    return haze


def haze_change(old: dict[str, Any], changes: dict[str, Any]) -> tuple[dict[str, Any], HazeConfig]:
    """G4 (gig 18/12/2026: Auto ran 60 s every 60.2 s): `changes` over a rig's `haze:` block, checked. A change that
    makes an Auto pulse (or an Auto preset) run half its interval or more is refused unless it carries
    `confirm_long_pulse: true`, saved as `long_pulse_ok`. A block that already had one isn't refused for other
    changes (the alert says so). Returns (the new block, its settings)."""
    changes = dict(changes or {})
    gone = [k for k in REMOVED_HAZE_KEYS if k in changes]
    if gone or any(isinstance(p, dict) and "variation_pct" in p for p in changes.get("presets") or []):
        raise ConfigError(f"haze: {', '.join(gone) or 'variation_pct'} was removed (20/12/2026): Vary and Follow mood "
                          "are gone; pulses run at the set interval")
    confirm = changes.pop("confirm_long_pulse", False)
    if not isinstance(confirm, bool):
        raise ConfigError("haze confirm_long_pulse: true or false")
    block = drop_removed({**(old or {}), **changes})  # G12: the save leaves the removed keys out
    if confirm:
        block["long_pulse_ok"] = True
    cfg = parse_haze(block)
    try:
        before = set(parse_haze(old or {}).long_pulses())
    except ConfigError:
        before = set()
    new_long = [x for x in cfg.long_pulses() if x not in before]
    if new_long and not cfg.long_pulse_ok:
        raise ConfigError(f"haze: {'; '.join(new_long)} is on for half the time or more, so the machine hardly rests. "
                          "Shorten the on-time or lengthen the interval, or confirm long pulses (confirm_long_pulse: true)")
    return block, cfg


HAZE_KEYS = {"enabled", "default_mode", "level", "boost_level", "pulse_on_s", "pulse_every_s", "boost_s", "max_on_s",
             "rest_s", "boost_cooldown_s", "auto_off_min", "pulse_level", "presets",
             # v12.1
             "variation_pct", "start_delay_s", "min_gap_s", "warm_up_s", "mood_link", "mood_every", "pause_between",
             "pause_blackout", "machine", "min_useful", "test_level",
             "pause_standby",  # v27
             # G12: removed, still accepted from old files (read and dropped): variation_pct, mood_link, mood_every
             "long_pulse_ok",  # gig fixes 19/12/2026 G4
             "fan"}  # G1


def _hz_num(v: Any, what: str, lo: float, hi: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
        raise ConfigError(f"{what} must be {lo:g}-{hi:g}")
    return float(v)


def _flag(v: Any, what: str) -> bool:
    if not isinstance(v, bool):
        raise ConfigError(f"{what}: true or false")
    return v


REMOVED_HAZE_KEYS = ("variation_pct", "mood_link", "mood_every")  # G12: dropped on load, refused in a change


def drop_removed(block: dict[str, Any]) -> dict[str, Any]:
    """G12: a `haze:` block without Vary / Follow mood (its presets too): old files load with both off."""
    out = {k: v for k, v in block.items() if k not in REMOVED_HAZE_KEYS}
    if isinstance(out.get("presets"), list):
        out["presets"] = [{k: v for k, v in p.items() if k != "variation_pct"} if isinstance(p, dict) else p
                          for p in out["presets"]]
    return out


AUTO_PRESET_KEYS = {"pulse_level", "pulse_on_s", "pulse_every_s", "boost_level", "boost_s"}


def _haze_presets(d: Any) -> list[dict[str, Any]]:
    """Named haze settings: v4 [{name: Haze 4 Med, mode: manual, level: 41}], or v12.1 Auto presets
    [{name: Small pub, pulse_level: 25, pulse_on_s: 2, pulse_every_s: 240, boost_level, boost_s}] -
    picked on the Haze tab, the HAZE button or from MIDI (haze_preset). Only the haze controller uses them (rule 5)."""
    if d is None:
        return []
    if not isinstance(d, list):
        raise ConfigError("haze presets: a list of {name, mode, level} or {name, pulse_level, pulse_on_s, pulse_every_s, ...}")
    out, names = [], set()
    for i, p in enumerate(d):
        if not isinstance(p, dict) or not p.get("name") or set(p) - {"name", "mode", "level"} - AUTO_PRESET_KEYS:
            raise ConfigError(f"haze preset {i + 1}: {{name, mode, level}} or an Auto preset "
                              f"{{name, {', '.join(sorted(AUTO_PRESET_KEYS))}}}")
        name = str(p["name"]).strip()
        if name in names:
            raise ConfigError(f"haze preset {name!r} twice")
        names.add(name)
        auto = bool(set(p) & AUTO_PRESET_KEYS)
        mode = str(p.get("mode", "pulse" if auto else "manual"))
        if mode not in ("off", "manual", "pulse"):
            raise ConfigError(f"haze preset {name}: mode is off, manual or pulse")
        q: dict[str, Any] = {"name": name, "mode": mode}
        if not auto or "level" in p:
            q["level"] = _pct(p.get("level", 60), f"haze preset {name} level")
        if auto:
            q["pulse_level"] = _pct(p.get("pulse_level", p.get("level", 60)), f"haze preset {name} pulse_level")
            q["pulse_on_s"] = _secs(p.get("pulse_on_s", 5), f"haze preset {name} pulse_on_s", 0.1)
            q["pulse_every_s"] = _secs(p.get("pulse_every_s", 120), f"haze preset {name} pulse_every_s", 0.2)
            if q["pulse_on_s"] >= q["pulse_every_s"]:
                raise ConfigError(f"haze preset {name}: pulse_on_s must be shorter than pulse_every_s")
            if "boost_level" in p:
                q["boost_level"] = _pct(p["boost_level"], f"haze preset {name} boost_level")
            if "boost_s" in p:
                q["boost_s"] = _secs(p["boost_s"], f"haze preset {name} boost_s")
        out.append(q)
    return out


def parse_placement(fid: str, v: Any) -> Placement:
    if not isinstance(v, dict):
        raise ConfigError(f"layout {fid}: needs x and y in grid cells")
    try:
        x, y = float(v["x"]), float(v["y"])
        rot = float(v.get("rot", 0)) % 360
        cols = int(v.get("cols", 0))
        z = None if v.get("z") is None else float(v["z"])
    except (KeyError, TypeError, ValueError) as e:
        raise ConfigError(f"layout {fid}: needs x and y in grid cells (z, if given, in metres)") from e
    bad = set(v) - {"x", "y", "rot", "shape", "cols", "z", "reverse", "size", "cell"}
    if bad:
        raise ConfigError(f"layout {fid}: unknown keys {sorted(bad)}; a place is x, y, z, rot, shape, cols, reverse, size, cell")
    from .fixtures import parse_look

    look = parse_look({k: v[k] for k in ("size", "cell") if k in v}, f"layout {fid}")
    if not isinstance(v.get("reverse", False), bool):
        raise ConfigError(f"layout {fid}: reverse is true or false")
    if z is not None and not -10 <= z <= 50:
        raise ConfigError(f"layout {fid}: z is metres above the stage, -10 to 50")
    shape = v.get("shape", "row")
    if shape not in SHAPES:
        raise ConfigError(f"layout {fid}: shape must be {', '.join(SHAPES)}")
    if not (0 <= x <= GRID_MAX and 0 <= y <= GRID_MAX):
        raise ConfigError(f"layout {fid}: x/y must be 0-{GRID_MAX} cells")
    if not 0 <= cols <= 64:
        raise ConfigError(f"layout {fid}: cols must be 0-64")
    return Placement(_half(x), _half(y), round(rot, 1), shape, cols, z, bool(v.get("reverse", False)),
                     look.get("size"), look.get("cell"))


def _half(n: float) -> float:
    return round(n * 2) / 2


CENTRE_KEY = "centre"  # v8: `layout: centre: {x, y}` (a light called "centre" keeps its place; auto centre then)


def _centre(d: Any, patch: Patch) -> tuple[float, float] | None:
    if not isinstance(d, dict) or CENTRE_KEY not in d or CENTRE_KEY in patch.fixtures:
        return None
    v = d[CENTRE_KEY]
    if v is None:
        return None
    if not isinstance(v, dict) or set(v) - {"x", "y"} or not {"x", "y"} & set(v):
        raise ConfigError("layout centre: {x, y} in grid cells (the stage centrelines)")
    try:
        x = float(v["x"]) if "x" in v else None
        y = float(v["y"]) if "y" in v else None
    except (TypeError, ValueError) as e:
        raise ConfigError("layout centre: x and y are grid cells") from e
    for n in (x, y):
        if n is not None and not 0 <= n <= GRID_MAX:
            raise ConfigError(f"layout centre: x/y must be 0-{GRID_MAX} cells")
    if x is None or y is None:
        raise ConfigError("layout centre: needs both x and y (Reset to middle clears it)")
    return (_half(x), _half(y))


def _layout(d: Any, patch: Patch) -> dict[str, Placement]:
    if d is not None and not isinstance(d, dict):
        raise ConfigError("layout: needs `fixture: {x, y}` lines")
    out = {}
    for fid, v in (d or {}).items():
        if fid == CENTRE_KEY and fid not in patch.fixtures:
            continue
        if fid not in patch.fixtures:
            raise ConfigError(f"layout: unknown fixture {fid!r}")
        out[fid] = parse_placement(fid, v)
    return out


def _node_din(nodes: list[Any]) -> dict[str, str]:
    out = {}
    for n in nodes:
        d = n.get("din_out")
        if d is None:
            continue
        if d not in ("off", "laptop", "nodes", "both"):
            raise ConfigError(f"node {n.get('name') or n.get('mac')}: din_out is laptop, nodes, both or off")
        out[str(n["mac"]).upper()] = d
    return out


def load_rig(path: str | Path, patch: Patch) -> Rig:
    """A rig file, with the show's points.yaml (v26 B3: show-wide stage points, zones, safe park) laid over it when the
    rig is in a show folder's rigs/."""
    rig = parse_rig(read_doc(path, "rig"), patch)
    p = Path(path)
    if p.parent.name == "rigs":
        from .showpoints import apply_to_rig, load_points_file

        sp = load_points_file(p.parent.parent / "points.yaml", patch)
        if sp is not None:
            apply_to_rig(rig, sp)
    return rig
