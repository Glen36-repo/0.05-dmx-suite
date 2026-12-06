"""Load and check the YAML show folder (fixtures, rigs, looks, MIDI maps)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .auto import generate
from .busk import Panel, parse_panels
from .fixtures import ConfigError, Patch, load_patch
from .layout import layout_warnings
from .look import INTENSITY_RULE1, Look, load_look
from .midi.gear import Outputs, parse_outputs, send_refs
from .midi.map import MidiMap, load_map, validate, where_of
from .midi.named import Inputs, load_inputs
from .midi.profiles import Profiles, load_profiles
from .palettes import Palettes, load_palettes
from .presets import load_presets, load_ratings, preset_scenes
from .rig import Rig, load_rig, routing_problems
from .scenes import Scene, load_scenes
from .shows import Setlist, Show, load_setlists, load_shows, parse_setlist, parse_show
from .stagepoints import with_stage_points
from .versions import read_doc

# what a broken show file can raise while loading; all reported as show file problems
FILE_ERRORS = (ConfigError, OSError, KeyError, TypeError, ValueError, AttributeError, IndexError)


def _load(where: str, fn, *args):
    """Run a loader; anything a malformed file causes comes out as a ConfigError naming the file."""
    try:
        return fn(*args)
    except ConfigError:
        raise
    except FILE_ERRORS as e:
        raise ConfigError(f"{where}: {type(e).__name__}: {e}") from e


@dataclass
class ShowFiles:
    root: Path
    patch: Patch
    rig: Rig
    look: Look
    midimap: MidiMap
    midimap_path: Path
    palettes: Palettes
    scenes: dict[str, Scene]
    shows: dict[str, Show]
    setlists: dict[str, Setlist]
    panels: dict[str, Panel] = field(default_factory=dict)  # busking (panels.yaml, optional)
    inputs: Inputs = field(default_factory=Inputs)  # named MIDI/OSC inputs (inputs.yaml, v3)
    presets: dict = field(default_factory=dict)  # presets.yaml + starters (v3.5)
    ratings: dict = field(default_factory=dict)  # ratings.yaml: look key -> 1 / -1 / -2 (v3.5)
    outputs: Outputs = field(default_factory=Outputs)  # v21: MIDI out gear (outputs.yaml, optional)
    profiles: Profiles = field(default_factory=Profiles)  # v21: device profiles (built-in, this laptop, the show)
    stands: dict = field(default_factory=dict)  # v22: stands.yaml (copies of the stands this show's heads use)


def _pick(folder: Path, name: str) -> Path:
    p = folder / f"{name}.yaml"
    if not p.exists():
        have = sorted(x.stem for x in folder.glob("*.yaml"))
        raise ConfigError(f"no {folder.name}/{name}.yaml (have: {', '.join(have) or 'none'})")
    return p


def profile_problems(rig: Rig, scenes: dict[str, Scene], looks: dict[str, Look]) -> list[str]:
    """What breaks the rig's profile rules. Scenes and looks are shared by every rig, so this
    runs per rig: `intensity` is fine on a Generic rig and refused on a "0.05 band" one (rule 1)."""
    if not rig.profile.master_gate:
        return []
    out = [f"scenes/{k}.yaml {INTENSITY_RULE1}" for k, sc in sorted(scenes.items()) if sc.uses_intensity]
    out += [f"looks/{k}.yaml {INTENSITY_RULE1}" for k, lk in sorted(looks.items()) if lk.uses_intensity]
    return out


def _other_points(root: Path, skip: str) -> dict:
    """Point names other rigs have (values not needed): a scene may name one this rig lacks."""
    from .rig import Point

    out: dict = {}
    for p in sorted((root / "rigs").glob("*.yaml")):
        if p.stem == skip:
            continue
        try:
            d = read_doc(p, "rig")
        except FILE_ERRORS:
            continue
        for name in (d.get("positions") or {}) if isinstance(d.get("positions"), dict) else {}:
            out.setdefault(str(name), Point(str(name)))
    return out


def folder_palettes(root: Path, patch: Patch) -> Palettes:
    """palettes.yaml with every rig's head points (first rig's values win): for checks that
    aren't about one rig, e.g. Claude validating a scene with the app closed."""
    from .rig import Point, parse_points

    pal = load_palettes(root / "palettes.yaml", patch)
    union: dict[str, Point] = {}
    for p in sorted((root / "rigs").glob("*.yaml"), reverse=True):
        try:
            union.update(parse_points(read_doc(p, "rig").get("positions"), patch))
        except FILE_ERRORS:
            continue
    try:  # v26 B3: the show-wide points (points.yaml) win
        from .showpoints import load_points_file

        sp = load_points_file(root / "points.yaml", patch)
        for pid, pt in (sp.points if sp is not None else {}).items():
            union[pid] = Point(pid, dict(pt.fallback), pt.name, list(pt.tags), {}, pt.at, pt.name, dict(pt.fine), True)
    except FILE_ERRORS:
        pass
    return pal.with_points(union)


def check_step_inputs(scenes: dict, inputs: Inputs) -> None:
    """Step scenes moved on by a named input: the input must exist (v3.2)."""
    for k, sc in scenes.items():
        name = getattr(sc.steps, "advance_input", None) if sc.steps is not None else None
        if name and name not in inputs:
            raise ConfigError(f"scenes/{k}.yaml: advance: no input {name!r} in inputs.yaml")


def check_map_inputs(mp: MidiMap, inputs: Inputs) -> None:
    """Mappings that name an input: the input must exist, and faders need a CC or OSC input."""
    for m in mp.mappings:
        if m.type == "input":
            inp = inputs.get(m.input or "")
            if inp is None:
                raise ConfigError(f"MIDI map {where_of(m)}: no such input in inputs.yaml "
                                  f"(have: {', '.join(sorted(inputs.inputs)) or 'none'})")
            validate(m, inp.type)


def add_kit_flashes(mp: MidiMap, inputs: Inputs) -> None:
    """The active kit's flash targets as MIDI map entries (in memory; the map file doesn't hold them).
    A pad the map file already maps keeps that mapping."""
    from .engine import FLASH_MIN_LEVEL
    from .midi.map import Mapping

    kit = inputs.kits.get(inputs.active_kit or "")
    if kit is None:
        return
    for _, z in kit.zones():
        if z.flash and z.input in inputs.inputs and not mp.inputs_for(z.input):
            params = {"min_level": FLASH_MIN_LEVEL, **z.flash}  # v11: no length_ms = the rig's DRUM flash time
            mp.add(Mapping("input", 0, 0, "flash", params=params, input=z.input, from_kit=True))


def load_outputs(root: Path, profiles: Profiles) -> Outputs:
    """v21: outputs.yaml (missing = no gear)."""
    p = Path(root) / "outputs.yaml"
    return parse_outputs(read_doc(p, "outputs"), profiles) if p.exists() else Outputs()


def send_ref_problems(root: Path, outputs: Outputs) -> list[str]:
    """v21: every `{send: gear.msg}` (Override panels, MIDI maps) and setlist `send:` must name a stored message."""
    root = Path(root)
    files = [root / "panels.yaml"] + sorted((root / "midi").glob("*.yaml")) + sorted((root / "setlists").glob("*.yaml"))
    out: list[str] = []
    for f in files:
        if not f.exists():
            continue
        try:
            data = read_doc(f)
        except FILE_ERRORS:
            continue  # reported by its own loader
        for ref in send_refs(data):
            try:
                outputs.message(ref)
            except ConfigError as e:
                out.append(f"{f.relative_to(root).as_posix()}: send {ref}: {e}")
    return out


def load_show(root: str | Path, rig: str = "full", look: str = "default", midi: str = "default") -> ShowFiles:
    root = Path(root)
    patch = _load("fixtures.yaml", load_patch, root / "fixtures.yaml")
    inputs = _load("inputs.yaml", load_inputs, root / "inputs.yaml")
    r = _load(f"rigs/{rig}.yaml", load_rig, _pick(root / "rigs", rig), patch)
    lk = _load(f"looks/{look}.yaml", load_look, _pick(root / "looks", look), patch)
    mp_path = _pick(root / "midi", midi)
    mp = _load(f"midi/{midi}.yaml", load_map, mp_path)
    add_kit_flashes(mp, inputs)  # v6: the active kit owns its pads' flash targets
    _load(f"midi/{midi}.yaml", check_map_inputs, mp, inputs)
    for m in mp.mappings:  # flash targets must exist in the patch
        if m.action == "flash":
            patch.resolve(m.params["fixtures"])
    pal = _load("palettes.yaml", load_palettes, root / "palettes.yaml", patch)
    pal = pal.with_points(r.points, _other_points(root, rig))  # this rig's head points (v3)
    pal = with_stage_points(pal, r)  # v9: stage points on the calibrated heads
    scenes = _load("scenes", load_scenes, root / "scenes", patch, pal)
    check_step_inputs(scenes, inputs)
    presets = _load("presets.yaml", load_presets, root, set(pal.sets))
    scenes.update(_load("presets.yaml", preset_scenes, presets, r, pal, patch))  # "preset:<id>" (v3.5)
    shows = _load("shows", load_shows, root / "shows", pal, scenes)
    setlists = _load("setlists", load_setlists, root / "setlists", shows, scenes)
    for m in mp.mappings:  # show/scene names in the MIDI map must exist
        for key, table in (("show", shows), ("scene", scenes)):
            if key in m.params and m.params[key] not in table:
                raise ConfigError(f"MIDI map {where_of(m)}: unknown {key} {m.params[key]!r}")
    ap = r.autopilot or {}  # v7: between-songs / walk-on / walk-off looks may name a scene
    for where, pick in (("between look", (ap.get("between") or {}).get("look")), ("walk_on", ap.get("walk_on")),
                        ("walk_off", ap.get("walk_off"))):
        if isinstance(pick, dict) and pick.get("scene") and pick["scene"] not in scenes:
            raise ConfigError(f"rig {rig} autopilot {where}: unknown scene {pick['scene']!r}")
    bad = profile_problems(r, scenes, {look: lk})
    if bad:
        raise ConfigError(f"rig {rig} (profile {r.profile.name}): " + "; ".join(bad))
    panels = _load("panels.yaml", load_panels, root / "panels.yaml", patch, pal, scenes, shows)
    for m in mp.mappings:  # busk mappings must name a real widget
        if m.action == "override":
            _busk_target(m.params, panels)
    profiles = load_profiles(root)
    outputs = _load("outputs.yaml", load_outputs, root, profiles)
    bad_refs = send_ref_problems(root, outputs)
    if bad_refs:
        raise ConfigError(bad_refs[0])
    sf = ShowFiles(root, patch, r, lk, mp, mp_path, pal, scenes, shows, setlists, panels, inputs)
    sf.outputs, sf.profiles = outputs, profiles
    sf.presets = presets
    sf.ratings = _load("ratings.yaml", load_ratings, root)
    from .stands import read_file as _read_stands

    sf.stands = _load("stands.yaml", _read_stands, root / "stands.yaml")  # v22: the show's stand copies (checked)
    return sf


def load_panels(path: Path, patch: Patch, pal: Palettes, scenes: dict, shows: dict) -> dict[str, Panel]:
    if not path.exists():
        return {}
    return parse_panels(read_doc(path, "panels"), patch, pal, scenes, shows)


def _busk_target(params: dict, panels: dict[str, Panel]) -> None:
    panel = panels.get(str(params.get("panel")))
    if panel is None:
        raise ConfigError(f"MIDI map override: unknown panel {params.get('panel')!r}")
    panel.widget(str(params.get("widget")))


def check_all(root: str | Path) -> list[str]:
    """Load every rig/look/MIDI map. Returns a list of problems (empty = all good)."""
    root = Path(root)
    problems: list[str] = []
    try:
        patch = load_patch(root / "fixtures.yaml")
    except FILE_ERRORS as e:
        return [f"fixtures.yaml: {e}"]
    unverified = [t.name for t in patch.types.values() if not t.verified]
    if unverified:
        problems.append(f"warning: unverified channel maps: {', '.join(unverified)}")
    try:
        inputs: Inputs | None = load_inputs(root / "inputs.yaml")
    except FILE_ERRORS as e:
        problems.append(f"inputs.yaml: {e}")
        inputs = None
    rigs: dict[str, Rig] = {}
    looks: dict[str, Look] = {}
    for p in sorted((root / "rigs").glob("*.yaml")):
        try:
            rigs[p.stem] = load_rig(p, patch)
        except FILE_ERRORS as e:
            problems.append(f"rigs/{p.name}: {e}")
    for p in sorted((root / "looks").glob("*.yaml")):
        try:
            looks[p.stem] = load_look(p, patch)
        except FILE_ERRORS as e:
            problems.append(f"looks/{p.name}: {e}")
    try:
        pal = load_palettes(root / "palettes.yaml", patch)
        union: dict = {}
        for rig in reversed(list(rigs.values())):  # every rig's points; the first rig's values win
            union.update(rig.points)
        pal = pal.with_points(union)
        for rig in reversed(list(rigs.values())):  # v9: stage points on each rig's calibrated heads (warnings too)
            with_stage_points(pal, rig)
    except FILE_ERRORS as e:
        problems.append(f"palettes.yaml: {e}")
        pal = None
    for rk, rig in rigs.items():
        problems += [f"warning: rigs/{rk}.yaml {w}" for w in rig.point_problems()]
        if rig.show_points is not None:  # v26 B3: a point inside a zone
            from .showpoints import zone_warnings

            problems += [f"warning: rigs/{rk}.yaml points.yaml {w}" for w in zone_warnings(rig)]
        problems += [f"warning: rigs/{rk}.yaml {w}" for w in layout_warnings(rig)]
        problems += [f"warning: rigs/{rk}.yaml {w}" for w in routing_problems(rig)]
        problems += [f"warning: rigs/{rk}.yaml {w}" for w in rig.curve_problems()]  # v10 item 4
    try:
        from .quality import load_rules

        load_rules(root)
    except FILE_ERRORS as e:
        problems.append(f"quality.yaml: {e}")
    if (root / "midi_seen.yaml").exists():  # v12: the MIDI Seen list's groups / rules / tags
        try:
            from .midi.seen import check_doc

            check_doc(read_doc(root / "midi_seen.yaml", "midi_seen"))
        except FILE_ERRORS as e:
            problems.append(f"midi_seen.yaml: {e}")
    scenes: dict = {}
    shows: dict = {}
    if pal is not None:
        for p in sorted((root / "scenes").glob("*.yaml")):
            try:
                scenes[p.stem] = load_scenes_file(p, patch, pal)
            except FILE_ERRORS as e:
                problems.append(f"scenes/{p.name}: {e}")
        try:
            presets = load_presets(root, set(pal.sets))
            for rig in rigs.values():  # every preset must compose on every rig
                made = preset_scenes(presets, rig, pal, patch)
                scenes.update(made)
        except FILE_ERRORS as e:
            problems.append(f"presets.yaml: {e}")
        try:
            load_ratings(root)
        except FILE_ERRORS as e:
            problems.append(f"ratings.yaml: {e}")
        for p in sorted((root / "shows").glob("*.yaml")):
            try:
                shows[p.stem] = parse_show(p.stem, read_doc(p, "show"), pal, scenes)
            except FILE_ERRORS as e:
                problems.append(f"shows/{p.name}: {e}")
        for p in sorted((root / "setlists").glob("*.yaml")):
            try:
                parse_setlist(p.stem, read_doc(p, "setlist"), shows, scenes)
            except FILE_ERRORS as e:
                problems.append(f"setlists/{p.name}: {e}")
        try:
            panels = load_panels(root / "panels.yaml", patch, pal, scenes, shows)
        except FILE_ERRORS as e:
            problems.append(f"panels.yaml: {e}")
            panels = {}
        problems += [f"warning: {w}" for w in sorted(pal.warnings)]
        if inputs is not None:
            try:
                check_step_inputs(scenes, inputs)
            except ConfigError as e:
                problems.append(str(e))
        # scenes and looks are shared: each must suit every rig's profile (rule 1)
        for rk, rig in rigs.items():
            problems += [f"rig {rk} (profile {rig.profile.name}): {p}" for p in profile_problems(rig, scenes, looks)]
        # every auto set must produce valid scenes on every rig
        for sk, show in shows.items():
            for rk, rig in rigs.items():
                for st in show.sets.values():
                    if st.auto is None:
                        continue
                    try:
                        for step in range(20):
                            generate(st.auto, rig, pal, step, "check")
                    except FILE_ERRORS as e:
                        problems.append(f"shows/{sk}.yaml set {st.name} on rig {rk}: {e}")
    profiles = load_profiles(root)
    problems += [f"warning: {w}" for w in profiles.problems if not w.startswith("built-in")]
    problems += [w for w in profiles.problems if w.startswith("built-in")]
    try:
        outputs = load_outputs(root, profiles)
        problems += send_ref_problems(root, outputs)
        from .midi.gear import warnings as gear_warnings

        problems += [f"warning: outputs.yaml: {w}" for w in gear_warnings(outputs)]
    except FILE_ERRORS as e:
        problems.append(f"outputs.yaml: {e}")
    for p in sorted((root / "midi").glob("*.yaml")):
        try:
            mp = load_map(p)
            if inputs is not None:
                check_map_inputs(mp, inputs)
            for m in mp.mappings:
                if m.action == "override" and pal is not None:
                    _busk_target(m.params, panels)
                if m.action == "flash":
                    try:
                        patch.resolve(m.params["fixtures"])
                    except ConfigError as e:  # v26 A1: name the entry (input / note / channel), not just the file
                        raise ConfigError(f"{where_of(m)} flash: {e}") from e
            if any(m.action == "flash" for m in mp.mappings):
                off = [rk for rk, rig in rigs.items() if not rig.profile.drum_flash]
                if off:
                    problems.append(f"warning: midi/{p.name} has drum flash mappings; drum flash is off "
                                    f"in the profile of rig {', '.join(off)} (rule 2)")
                for key, table in (("show", shows), ("scene", scenes)):
                    if key in m.params and m.params[key] not in table:
                        raise ConfigError(f"{where_of(m)}: unknown {key} {m.params[key]!r}")
        except FILE_ERRORS as e:
            problems.append(f"midi/{p.name}: {e}")
    return problems


# v24 (#73): a change to inputs.yaml / midi_seen.yaml / a MIDI map is checked on its own (the MIDI page's Add, Tag,
# Ignore, groups, Does), not by copying and loading the whole show folder. Anything it can't vouch for gets check_all.
_LIGHT = ("inputs.yaml", "midi_seen.yaml")


def _doc(text: str, kind: str, name: str) -> dict:
    import yaml

    from .versions import upgrade

    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise ConfigError(f"{name}: not valid YAML: {e}") from e
    return upgrade(data, kind, name)


def _map_refs(mp: MidiMap) -> list[str]:
    """What a map entry names outside inputs.yaml (fixtures, panels, shows, scenes, gear): checked by check_all."""
    import json

    return sorted(json.dumps(m.to_dict(), sort_keys=True, default=str) for m in mp.mappings
                  if m.action in ("flash", "override") or "show" in m.params or "scene" in m.params
                  or send_refs(m.params))


def check_light(root: str | Path, changes: dict[str, str | None]) -> list[str] | None:
    """Problems with a change to inputs.yaml, midi_seen.yaml and / or MIDI maps only (relative path -> new text,
    None = delete), checked against the files they touch. None: not such a change (or one that removes an input, or
    changes kits, or adds a map entry naming fixtures / panels / shows / scenes / gear): run check_all instead."""
    root = Path(root)
    if not changes or any(t is None or not (k in _LIGHT or (k.startswith("midi/") and k.endswith(".yaml")
                                                            and k.count("/") == 1)) for k, t in changes.items()):
        return None
    problems: list[str] = []

    def text(rel: str) -> str | None:
        if rel in changes:
            return changes[rel]
        p = root / rel
        return p.read_text(encoding="utf-8") if p.exists() else None

    inputs: Inputs | None = None
    if "inputs.yaml" in changes:
        try:
            old = load_inputs(root / "inputs.yaml")
        except FILE_ERRORS:
            return None  # the file was bad before: check everything
        try:
            from .midi.named import parse_inputs

            inputs = parse_inputs(_doc(changes["inputs.yaml"] or "", "inputs", "inputs.yaml"))
        except FILE_ERRORS as e:
            return [f"inputs.yaml: {e}"]
        if set(old.inputs) - set(inputs.inputs) or old.kits_data != inputs.kits_data or old.active_kit != inputs.active_kit:
            return None  # an input gone (scenes, setlists, kits may name it) or a kit change (flash targets)
    else:
        try:
            inputs = load_inputs(root / "inputs.yaml")
        except FILE_ERRORS as e:
            problems.append(f"inputs.yaml: {e}")
    if "midi_seen.yaml" in changes:
        try:
            from .midi.seen import check_doc

            check_doc(_doc(changes["midi_seen.yaml"] or "", "midi_seen", "midi_seen.yaml"))
        except FILE_ERRORS as e:
            problems.append(f"midi_seen.yaml: {e}")
    maps = sorted({p.relative_to(root).as_posix() for p in (root / "midi").glob("*.yaml")}
                  | {k for k in changes if k.startswith("midi/")}) if inputs is not None else []
    for rel in maps:
        t = text(rel)
        if t is None:
            continue
        try:
            from .midi.map import parse_map

            mp = parse_map(_doc(t, "midi", Path(rel).name))
            if rel in changes:
                try:
                    before = load_map(root / rel) if (root / rel).exists() else MidiMap("", [])
                except FILE_ERRORS:
                    return None
                if sorted(set(_map_refs(mp)) - set(_map_refs(before))):
                    return None  # a new entry naming a fixture / panel / show / scene / gear message
            elif "inputs.yaml" not in changes:
                continue  # neither the map nor what it names changed
            if inputs is not None:
                check_map_inputs(mp, inputs)
        except FILE_ERRORS as e:
            problems.append(f"{rel}: {e}")
    return problems


def load_scenes_file(path: Path, patch: Patch, pal: Palettes) -> Scene:
    from .scenes import parse_scene

    return parse_scene(read_doc(path, "scene"), patch, pal, path.stem)
