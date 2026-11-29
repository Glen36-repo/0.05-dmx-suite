"""Palettes: named colours, positions and gobos (shows/palettes.yaml).

    colours:
      blue: "#0040ff"
      warm: {red: 1.0, green: 0.55, white: 0.4}
    positions:
      drum_kit:                    # per head, since each head sees the kit from a different spot
        mh_a: {pan: 0.42, tilt: 0.30}
        mh_b: {pan: 0.58, tilt: 0.30}
      centre: {pan: 0.5, tilt: 0.5}  # same for every head
    gobos:
      open: 0
      dots: 40                      # DMX value; or per fixture type: {mhl36: 40, other_type: 25}
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .fixtures import ConfigError, Patch
from .look import Colour, LookError, parse_colour

BUILTIN_COLOURS: dict[str, Colour] = {
    "off": {},
    "black": {},
    "white": {"red": 1.0, "green": 1.0, "blue": 1.0, "white": 1.0},
}

Position = tuple[float, float]

# Curated palettes every show has (v3.1): the Ride page and auto show pick from these.
# A palette of the same name in palettes.yaml replaces the built-in one.
# v12: which moods each plays in is its own `moods` field (low / mid / high), no longer mixed into the tags.
MOODS = ("low", "mid", "high")
CURATED: dict[str, dict[str, Any]] = {
    "warm": {"name": "Warm", "tags": ["warm"], "moods": ["low", "mid"], "colours": ["#ff2a00", "#ff6a00", "#ffa31a", "#ffd6a0"]},
    "cool": {"name": "Cool", "tags": ["cool"], "moods": ["low", "mid"], "colours": ["#0030ff", "#0090ff", "#00d0ff", "#7a40ff"]},
    "fire": {"name": "Fire", "tags": ["warm"], "moods": ["high"], "colours": ["#ff0000", "#ff3c00", "#ff7a00", "#ffb400"]},
    "ice": {"name": "Ice", "tags": ["cool"], "moods": ["low"], "colours": ["#c8f0ff", "#60c8ff", "#0080ff", "#ffffff"]},
    "neon": {"name": "Neon", "tags": [], "moods": ["high"], "colours": ["#ff00a0", "#00ff60", "#00e0ff", "#ffe000"]},
    "white": {"name": "White", "tags": ["white"], "moods": ["low"], "colours": ["#ffffff", "#ffe2b8", "#fff4e6"]},
    "band": {"name": "Band colours", "tags": ["band"], "moods": ["mid", "high"], "colours": ["#ff0030", "#2040ff", "#ffffff"]},
    # v12: gelled PAR64 rigs (Lee numbers; #ffc489 = open white, ~3200 K tungsten). The PAR Colour FX prefer these.
    "par_rock": {"name": "PAR rock", "tags": ["par", "contrast"], "moods": list(MOODS),
                 "colours": ["#ff2200", "#3a2cff", "#ff8a3a", "#ffc489"]},
    "par_primaries": {"name": "PAR primaries", "tags": ["par", "contrast"], "moods": list(MOODS),
                      "colours": ["#ff2200", "#2ecc1f", "#3a2cff", "#ffd23a"]},
    "par_congo": {"name": "PAR congo", "tags": ["par", "contrast"], "moods": list(MOODS), "colours": ["#3a00c8", "#ffd23a"]},
    "par_pub": {"name": "PAR pub", "tags": ["par", "warm", "tonal"], "moods": list(MOODS),
                "colours": ["#d4000a", "#ff6a10", "#ff9a5a", "#ffc489"]},
    "par_glam": {"name": "PAR glam", "tags": ["par", "contrast"], "moods": list(MOODS),
                 "colours": ["#ff2a8a", "#c2307a", "#3a00c8", "#ffc489"]},
    "par_cool": {"name": "PAR cool", "tags": ["par", "cool", "tonal"], "moods": list(MOODS),
                 "colours": ["#2f6bff", "#00b0a0", "#3a2cff", "#ffc489"]},
}


@dataclass
class Palettes:
    colours: dict[str, Colour] = field(default_factory=lambda: dict(BUILTIN_COLOURS))
    positions: dict[str, dict[str, Position]] = field(default_factory=dict)  # name -> {fid or "*": (pan, tilt)}
    gobos: dict[str, dict[str, int]] = field(default_factory=dict)  # name -> {type key or "*": value}
    # v3: named colour sets (palette editor): name -> {name, tags, colours: [colour names or values]}
    sets: dict[str, dict[str, Any]] = field(default_factory=dict)
    point_info: dict[str, dict[str, Any]] = field(default_factory=dict)  # head points: description, tags, stage
    warnings: set[str] = field(default_factory=set)  # e.g. a point a head doesn't have
    stage: Any = None  # v9: stagepoints.StageGeo (calibrated heads, stage points in metres), None = no calibration

    def with_points(self, points: dict[str, Any], also: dict[str, Any] | None = None) -> Palettes:
        """These palettes with a rig's head points laid over the (legacy) palette positions.
        `also`: other rigs' points, so a scene naming a point only another rig has still loads
        (the heads it doesn't cover stay where they are, with a warning)."""
        out = Palettes(dict(self.colours), {k: dict(v) for k, v in self.positions.items()}, self.gobos, self.sets,
                       dict(self.point_info))
        for src in (also or {}, points):
            for name, pt in src.items():
                if src is also and name in points:
                    continue
                out.positions[name] = dict(pt.heads) if src is points else {}
                out.point_info[name] = {"description": pt.description, "tags": list(pt.tags), "stage": dict(pt.stage)}
        return out

    def colour(self, v: Any, what: str) -> Colour:
        if isinstance(v, str) and not v.startswith("#"):
            if v not in self.colours:
                raise LookError(f"{what}: unknown colour {v!r} (palette has {', '.join(sorted(self.colours))})")
            return dict(self.colours[v])
        return parse_colour(v, what)

    def position(self, v: Any, fid: str, what: str) -> Position | None:
        """A head's pan/tilt for a named point (or a {pan, tilt} given directly). None when the
        point has no entry for this head: it stays where it is, and a warning is noted (v3)."""
        if isinstance(v, str):
            if v not in self.positions:
                raise LookError(f"{what}: unknown position {v!r}")
            p = self.positions[v]
            if fid in p:
                return p[fid]
            if "*" in p:
                return p["*"]
            self.warnings.add(f"{what}: point {v!r} isn't set for {fid}; it stays where it is")
            return None
        return _pos(v, what)

    def positions_for(self, v: Any, fids: list[str], what: str) -> dict[str, Position]:
        """{head: (pan, tilt)} for the heads the point covers."""
        out = {}
        for f in fids:
            p = self.position(v, f, what)
            if p is not None:
                out[f] = p
        return out

    def gobo(self, v: Any, type_key: str, what: str) -> int:
        if isinstance(v, int):
            return _dmx(v, what)
        if v not in self.gobos:
            raise LookError(f"{what}: unknown gobo {v!r}")
        g = self.gobos[v]
        if type_key in g:
            return g[type_key]
        if "*" in g:
            return g["*"]
        raise LookError(f"{what}: gobo {v!r} has no value for fixture type {type_key}")


def _unit(v: Any, what: str) -> float:
    f = float(v)
    if not 0 <= f <= 1:
        raise LookError(f"{what} must be 0-1")
    return f


def _pos(v: Any, what: str) -> Position:
    if not isinstance(v, dict) or set(v) != {"pan", "tilt"}:
        raise LookError(f"{what}: position needs pan and tilt (0-1)")
    return (_unit(v["pan"], f"{what} pan"), _unit(v["tilt"], f"{what} tilt"))


def _dmx(v: Any, what: str) -> int:
    i = int(v)
    if not 0 <= i <= 255:
        raise LookError(f"{what}: DMX value 0-255")
    return i


def parse_palettes(data: dict, patch: Patch) -> Palettes:
    p = Palettes()
    for name, v in (data.get("colours") or {}).items():
        p.colours[name] = parse_colour(v, f"colour {name}")
    for name, v in (data.get("positions") or {}).items():
        if isinstance(v, dict) and set(v) == {"pan", "tilt"}:
            p.positions[name] = {"*": _pos(v, f"position {name}")}
        elif isinstance(v, dict):
            entries = {}
            for fid, pv in v.items():
                if fid not in patch.fixtures:
                    raise ConfigError(f"position {name}: unknown fixture {fid!r}")
                if patch.fixtures[fid].type.colour_only:
                    raise ConfigError(f"position {name}: {fid} is colour only (rule 7)")
                entries[fid] = _pos(pv, f"position {name} {fid}")
            p.positions[name] = entries
        else:
            raise ConfigError(f"position {name}: needs pan/tilt or per-fixture entries")
    for name, v in (data.get("gobos") or {}).items():
        if isinstance(v, int):
            p.gobos[name] = {"*": _dmx(v, f"gobo {name}")}
        elif isinstance(v, dict):
            for tk in v:
                if tk not in patch.types:
                    raise ConfigError(f"gobo {name}: unknown fixture type {tk!r}")
            p.gobos[name] = {tk: _dmx(x, f"gobo {name}") for tk, x in v.items()}
        else:
            raise ConfigError(f"gobo {name}: DMX value or per-type values")
    p.sets = parse_sets({**CURATED, **(data.get("palettes") or {})}, p)
    for k in CURATED:
        p.sets[k]["builtin"] = k not in (data.get("palettes") or {})
    return p


SET_KEYS = {"name", "tags", "moods", "colours"}


def parse_sets(data: Any, pal: Palettes) -> dict[str, dict[str, Any]]:
    """`palettes:` (v3.1): named colour sets for the palette editor, Ride page and auto show.

        palettes:
          warm: {name: Warm, tags: [warm], moods: [low, mid], colours: [incandescent, amber, "#ff4000"]}

    `moods` (v12): which Autopilot moods the palette plays in (default all three).

    Colours are named colours (so changing one updates the palette too) or colour values."""
    import re

    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ConfigError("palettes: named sets, each {name, tags, colours: [...]}")
    out: dict[str, dict[str, Any]] = {}
    for key, v in data.items():
        what = f"palette {key}"
        if not re.match(r"^[a-z0-9][a-z0-9_-]{0,39}$", str(key)):
            raise ConfigError(f"{what}: names use lower case letters, digits, _ or -")
        if not isinstance(v, dict) or set(v) - SET_KEYS:
            raise ConfigError(f"{what}: name, tags, moods and colours")
        cols = v.get("colours") or []
        if not isinstance(cols, list) or not cols:
            raise ConfigError(f"{what}: needs at least one colour")
        resolved = [pal.colour(c, f"{what} colour {i + 1}") for i, c in enumerate(cols)]
        tags = v.get("tags") or []
        if isinstance(tags, str):
            tags = [tags]
        if not isinstance(tags, list) or not all(isinstance(t, str) and t.strip() for t in tags):
            raise ConfigError(f"{what}: tags is a list of words, e.g. [warm, low]")
        moods = v.get("moods", list(MOODS))
        if isinstance(moods, str):
            moods = [moods]
        if not isinstance(moods, list) or any(m not in MOODS for m in moods):
            raise ConfigError(f"{what}: moods is a list of low, mid, high")
        out[str(key)] = {"name": str(v.get("name") or key), "tags": [t.strip() for t in tags],
                         "moods": [m for m in MOODS if m in moods], "colours": list(cols), "resolved": resolved}
    return out


def load_palettes(path: str | Path, patch: Patch) -> Palettes:
    path = Path(path)
    if not path.exists():
        return parse_palettes({}, patch)
    from .versions import read_doc

    return parse_palettes(read_doc(path, "palettes"), patch)
