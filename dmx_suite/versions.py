"""Show file format versions.

Every show file carries `version: N` (the format, not the app version). A file with no `version:`
is format 1 (written before versions existed). Loading:

- older files are upgraded in memory step by step, so the app always parses the current format;
- `ShowStore.upgrade()` also writes them back at start-up, original backed up first, comments kept;
- a file from a newer format is refused with a clear message rather than half-read.

To change a format: bump FORMAT and add a step to STEPS[kind][old_format] that turns the old data
into the new shape. Steps get a copy and return the new data; they never see `version:`.
"""

from __future__ import annotations

import copy
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml

from .fixtures import ConfigError

log = logging.getLogger(__name__)

FORMAT = 23  # gig fixes 19/12/2026 G1: haze types 1ch / 2ch (`haze_fan` role), Antari Z-350, rig `haze: fan:`
# 22 v27: rig `standby:` (the STANDBY key's 4 slots, fades, on exit, start-up), haze `pause_standby`
# 21 bug run 09/12/2026 B3: the format-20 `size: as_before` pins are dropped (every Move FX follows Master)
# 20 v22 Part C: Move FX master size (`autopilot: move_master`, per-FX `size`); old rigs pinned "as before"
# 19 v22 Part B: calibration sources axis / stand / approx, head `stand:` / `touches:`, stands.yaml (no upgrade step)
# 18 v21: outputs.yaml (MIDI out gear), `{send: gear.msg}` parts, setlist `send:` (no upgrade step)

# show folder layout: single files, then one folder per kind
FILES = {"fixtures.yaml": "fixtures", "palettes.yaml": "palettes", "panels.yaml": "panels", "inputs.yaml": "inputs",
         "quality.yaml": "quality", "presets.yaml": "presets", "ratings.yaml": "ratings",
         "midi_seen.yaml": "midi_seen",  # v12: MIDI Seen list groups / rules / tags
         "outputs.yaml": "outputs",  # v21: MIDI out gear and stored messages
         "stands.yaml": "stands",  # v22: copies of the stand presets this show's heads use
         "points.yaml": "points"}  # v26 B3: show-wide stage points, zones and safe park (additive: no format bump)
FOLDERS = {"rigs": "rig", "looks": "look", "scenes": "scene", "shows": "show", "setlists": "setlist", "midi": "midi",
           "devices": "device", "profiles": "device_profile"}


class FormatError(ConfigError):
    pass


def _rig_1_to_2(d: dict[str, Any]) -> dict[str, Any]:
    # rule profiles: a v1 rig ran the 0.05 band rules, so say so explicitly
    d.setdefault("profile", "0.05_band")
    return d


CELLS_PER_M = 4  # layout grid: 25 cm cells


def _rig_2_to_3(d: dict[str, Any]) -> dict[str, Any]:
    # stage plan in metres (x from stage left, y from the front) -> layout grid cells (y down from
    # the back of the stage); the stage size goes, the grid fits what's on it
    stage = d.pop("stage", None) or {}
    try:
        depth = float(stage.get("depth", 4.0))
    except (TypeError, ValueError, AttributeError):
        depth = 4.0
    layout = d.get("layout")
    if isinstance(layout, dict):
        out = {}
        for fid, p in layout.items():
            try:
                x = round(float(p["x"]) * CELLS_PER_M * 2) / 2 + 1  # one cell of margin
                y = round((depth - float(p["y"])) * CELLS_PER_M * 2) / 2 + 1
                out[fid] = {"x": max(0.0, x), "y": max(0.0, y), "rot": p.get("rot", 0)}
            except (KeyError, TypeError, ValueError):
                out[fid] = p  # left for the loader to report
        d["layout"] = out
    return d


def _fixtures_3_to_4(d: dict[str, Any]) -> dict[str, Any]:
    # colour mixing (R7): types written before it keep sending colours exactly as given
    for t in (d.get("types") or {}).values():
        if isinstance(t, dict):
            t.setdefault("colour_mix", "off")
    return d


# Format 4 -> 5 (v3.1) needs no change inside a single file: named inputs (inputs.yaml), head points
# in rig files and `palettes:` are all new and optional, and raw MIDI mappings still load. The moves
# across files (raw mappings -> named inputs, palette positions -> rig points) are made once by
# ShowStore.upgrade (migrate.py), with backups.

# Format 5 -> 6 (v4): the Ride page is the Autopilot page and busking is Override. Pick keys
# `ride` / `bank_ride` become `feel` / `bank_feel`, MIDI actions get their new names, driver ids say
# what the interface does (enttec_open -> usb_dmx_open). Outputs get no `universe:` here on purpose:
# the loader assumes 0 and warns until the routing is confirmed on the Layout page.

def _feel(p: Any) -> Any:
    from .fxbanks import FEEL_KEYS

    if isinstance(p, dict):
        for old, new in FEEL_KEYS.items():
            if old in p and new not in p:
                p[new] = p.pop(old)
    return p


def _rig_5_to_6(d: dict[str, Any]) -> dict[str, Any]:
    from .output import driver_id

    ap = d.get("autopilot")
    if isinstance(ap, dict):
        for k in ("talking", "walk_on", "walk_off"):
            _feel(ap.get(k))
    for o in d.get("outputs") or []:
        if isinstance(o, dict) and "driver" in o:
            o["driver"] = driver_id(o["driver"])
    return d


def _presets_5_to_6(d: dict[str, Any]) -> dict[str, Any]:
    for v in (d.get("presets") or {}).values():
        if isinstance(v, dict):
            _feel(v.get("pick"))
    return d


def _midi_5_to_6(d: dict[str, Any]) -> dict[str, Any]:
    from .midi.map import canonical

    for m in d.get("mappings") or []:
        if isinstance(m, dict) and "action" in m:
            m["action"] = canonical(m["action"])
    return d


# Format 6 -> 7 (v7): between songs gets its own block. Rig `autopilot:` gap_s / count_in / talking
# move into `autopilot: between:` (talking is its `look`). Drum flash is a gate on the playing look
# (Part D), so flash mappings and kit zone flash targets lose their `colour:` (show / white).

def _rig_6_to_7(d: dict[str, Any]) -> dict[str, Any]:
    from .autopilot import fold_between

    ap = d.get("autopilot")
    if isinstance(ap, dict):
        d["autopilot"] = fold_between(ap)
    return d


def _drop_flash_colour(flash: Any, where: str) -> None:
    if isinstance(flash, dict) and "colour" in flash:
        c = flash.pop("colour")
        if c not in (None, "show"):
            import logging

            logging.getLogger(__name__).warning("%s: drum flash colour %r dropped: a hit now shows the playing look (v7)",
                                                where, c)


def _midi_6_to_7(d: dict[str, Any]) -> dict[str, Any]:
    for m in d.get("mappings") or []:
        if isinstance(m, dict) and m.get("action") == "flash":
            _drop_flash_colour(m, f"MIDI map flash on {m.get('input') or m.get('note') or m.get('address')}")
    return d


def _inputs_6_to_7(d: dict[str, Any]) -> dict[str, Any]:
    for kid, kit in (d.get("kits") or {}).items():
        for pid, piece in ((kit or {}).get("pieces") or {}).items() if isinstance(kit, dict) else ():
            for zid, zone in ((piece or {}).get("zones") or {}).items() if isinstance(piece, dict) else ():
                if isinstance(zone, dict):
                    _drop_flash_colour(zone.get("flash"), f"kit {kid} {pid} {zid}")
    return d


# Format 7 -> 8 (v8): the FX settings panel. Rig `auto: exclude_fx / exclude_palettes` become priority 0
# under `autopilot: fx / palette_settings`. Bank ids `sweep` / `sweep_dark` are Directional wave now
# (`dir_wave` / `dir_wave_dark`) wherever a look names them. Chase hit and Rig split hit are gone:
# mappings and kit triggers that fired them fire Colour hit, with a note.

def _renamed(v: Any) -> Any:
    from .fxoverrides import RENAMED

    return RENAMED.get(v, v) if isinstance(v, str) else v


def _pick_8(p: Any) -> Any:
    if isinstance(p, dict):
        for k in ("move", "colour", "drum"):
            if k in p:
                p[k] = _renamed(p[k])
    return p


def _rig_7_to_8(d: dict[str, Any]) -> dict[str, Any]:
    from .fxoverrides import from_exclude_lists

    auto = d.get("auto")
    ap = d.get("autopilot")
    if isinstance(ap, dict):
        for k in ("walk_on", "walk_off"):
            _pick_8(ap.get(k))
        if isinstance(ap.get("between"), dict):
            _pick_8(ap["between"].get("look"))
    if isinstance(auto, dict) and (auto.get("exclude_fx") or auto.get("exclude_palettes")
                                   or "exclude_fx" in auto or "exclude_palettes" in auto):
        auto, ap2 = from_exclude_lists(auto, ap if isinstance(ap, dict) else {})
        if auto:
            d["auto"] = auto
        else:
            d.pop("auto", None)
        if ap2:
            d["autopilot"] = ap2
    return d


def _presets_7_to_8(d: dict[str, Any]) -> dict[str, Any]:
    for v in (d.get("presets") or {}).values():
        if isinstance(v, dict):
            _pick_8(v.get("pick"))
    return d


def _ratings_7_to_8(d: dict[str, Any]) -> dict[str, Any]:
    looks = d.get("looks")
    if isinstance(looks, dict):
        out: dict[Any, Any] = {}
        for k, v in looks.items():
            if isinstance(k, str) and "|" in k:
                k = "|".join(_renamed(x) for x in k.split("|"))
            out[k] = v
        d["looks"] = out
    return d


def _flash_kind_8(kind: Any, where: str) -> Any:
    from .fxoverrides import FLASH_REMOVED

    if kind in FLASH_REMOVED:
        import logging

        logging.getLogger(__name__).warning("%s: %s is now Colour hit (Chase hit and Rig split hit were removed in v8)",
                                            where, "Chase hit" if kind == "chase_hit" else "Rig split hit")
        return FLASH_REMOVED[kind]
    return kind


def _midi_7_to_8(d: dict[str, Any]) -> dict[str, Any]:
    for m in d.get("mappings") or []:
        if not isinstance(m, dict):
            continue
        where = f"MIDI map {m.get('input') or m.get('note') or m.get('address') or m.get('action')}"
        if m.get("action") == "flash_fx" and "fx" in m:
            m["fx"] = _flash_kind_8(m["fx"], where)
            if m["fx"] == "colour_hit":
                m.pop("side", None)
        if m.get("action") == "autopilot_fx" and "item" in m:
            m["item"] = _renamed(m["item"])
    return d


def _inputs_7_to_8(d: dict[str, Any]) -> dict[str, Any]:
    for kid, kit in (d.get("kits") or {}).items():
        for pid, piece in ((kit or {}).get("pieces") or {}).items() if isinstance(kit, dict) else ():
            for zid, zone in ((piece or {}).get("zones") or {}).items() if isinstance(piece, dict) else ():
                t = zone.get("trigger") if isinstance(zone, dict) else None
                if isinstance(t, dict) and "flash_fx" in t:
                    t["flash_fx"] = _flash_kind_8(t["flash_fx"], f"kit {kid} {pid} {zid}")
    return d


# Format 8 -> 9 (v9): calibration and stage space. All new and optional in rig files - `calibration:`,
# `room_zones:`, `mount:` and a point's `at: [x, y, z]` (stagecal.py) - so there's no step. The bump is so an
# older app refuses a calibrated rig instead of quietly ignoring its room zones (rule 8).


# Format 9 -> 10 (v10): Autopilot Darkness now works in perceived brightness (light kept = (1 - d) ^ 2). Saved
# darkness values are converted so a show looks as it did in v9: v9 kept 1 - d_old of the light, so
# d_new = 1 - sqrt(1 - d_old). New fixture-type keys (light_curve, output_curve, min_on, look), rig `curves:` and
# layout `size` / `cell` are additive.


def _perceived(v: Any) -> Any:
    """A saved darkness % (v9: share of light taken away) as the v10 perceived-brightness %."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 100:
        return v  # left for the parser to report
    return round((1 - (1 - v / 100) ** 0.5) * 100, 1)


def _rig_9_to_10(d: dict[str, Any]) -> dict[str, Any]:
    ap = d.get("autopilot")
    if not isinstance(ap, dict):
        return d
    if "darkness" in ap:
        ap["darkness"] = _perceived(ap["darkness"])
    sd = ap.get("set_darkness")
    if isinstance(sd, dict):
        for m, v in sd.items():
            if isinstance(v, dict):
                for k in ("value", "min", "max"):
                    if k in v:
                        v[k] = _perceived(v[k])
            else:
                sd[m] = _perceived(v)
    da = ap.get("darkness_auto")
    if isinstance(da, dict):
        for k in ("min", "max"):
            if k in da:
                da[k] = _perceived(da[k])
    return d


# Format 10 -> 11 (v11): the Autopilot has no Drum FX layer any more (DRUM mode is the only drum-driven
# lighting). Per-pad flash `length_ms` (MIDI map flash mappings, kit zones) is dropped: the Drum page's Flash time
# is the one setting. Saved drum picks, drum FX settings / variants, drum ratings and `autopilot_fx {bank: drum}`
# mappings are dropped, each with a log note. The drum effects themselves stay for hand-built scenes. The new
# rig `drum:` block (DRUM mode settings) is additive.

DRUM_ITEMS = ("kick_pump", "snare_hit", "tom_roll", "cymbal_shimmer", "fill_build", "velocity_colour")


def _note_11(where: str, what: str) -> None:
    import logging

    logging.getLogger(__name__).warning("%s: %s dropped (v11: the Autopilot has no Drum FX; use DRUM mode)", where, what)


def _drum_of(k: Any) -> bool:
    """A drum bank item id, or a v8 variant of one (`kick_pump_v2`)."""
    if not isinstance(k, str):
        return False
    from .fxoverrides import VARIANT_ID

    m = VARIANT_ID.match(k)
    return k in DRUM_ITEMS or bool(m and m["of"] in DRUM_ITEMS)


def _pick_11(p: Any, where: str) -> None:
    if not isinstance(p, dict):
        return
    if "drum" in p:
        _note_11(where, f"drum FX {p.pop('drum')!r}")
    for k in ("bank_feel", "bank_ride"):
        if isinstance(p.get(k), dict) and "drum" in p[k]:
            p[k].pop("drum")
            _note_11(where, "drum feel")


def _rig_10_to_11(d: dict[str, Any]) -> dict[str, Any]:
    ap = d.get("autopilot")
    if not isinstance(ap, dict):
        return d
    for k in ("walk_on", "walk_off"):
        _pick_11(ap.get(k), f"rig autopilot {k}")
    if isinstance(ap.get("between"), dict):
        _pick_11(ap["between"].get("look"), "rig autopilot between look")
    fx = ap.get("fx")
    if isinstance(fx, dict):
        for k in [k for k in fx if _drum_of(k)]:
            fx.pop(k)
            _note_11("rig autopilot fx", f"settings for {k}")
    var = ap.get("variants")
    if isinstance(var, dict):
        for k in [k for k, v in var.items() if isinstance(v, dict) and _drum_of(v.get("of"))]:
            var.pop(k)
            _note_11("rig autopilot variants", f"variant {k}")
    return d


def _presets_10_to_11(d: dict[str, Any]) -> dict[str, Any]:
    for k, v in (d.get("presets") or {}).items():
        if isinstance(v, dict):
            _pick_11(v.get("pick"), f"preset {k}")
    return d


def _ratings_10_to_11(d: dict[str, Any]) -> dict[str, Any]:
    looks = d.get("looks")
    if isinstance(looks, dict):
        for k in [k for k in looks if isinstance(k, str) and k.count("|") == 3 and k.split("|")[2] != "-"]:
            looks.pop(k)
            _note_11("ratings", f"rating of {k}")
    return d


def _midi_10_to_11(d: dict[str, Any]) -> dict[str, Any]:
    maps = d.get("mappings")
    if isinstance(maps, list):
        keep = []
        for m in maps:
            if isinstance(m, dict) and m.get("action") == "flash" and "length_ms" in m:  # Flash time is on the Drum page
                _note_11(f"MIDI map {m.get('input') or m.get('note') or 'flash'}", f"flash length_ms {m.pop('length_ms')}")
            if isinstance(m, dict) and m.get("action") == "autopilot_fx" and m.get("bank") == "drum":
                _note_11(f"MIDI map {m.get('input') or m.get('note') or m.get('address') or 'autopilot_fx'}",
                         f"autopilot_fx drum {m.get('item')!r}")
                continue
            keep.append(m)
        d["mappings"] = keep
    return d



def _inputs_10_to_11(d: dict[str, Any]) -> dict[str, Any]:
    for kid, kit in (d.get("kits") or {}).items():
        for pid, piece in ((kit or {}).get("pieces") or {}).items() if isinstance(kit, dict) else ():
            for zid, zone in ((piece or {}).get("zones") or {}).items() if isinstance(piece, dict) else ():
                f = zone.get("flash") if isinstance(zone, dict) else None
                if isinstance(f, dict) and "length_ms" in f:
                    _note_11(f"kit {kid} {pid} {zid}", f"flash length_ms {f.pop('length_ms')}")
    return d


def _palettes_11_to_12(d: dict[str, Any]) -> dict[str, Any]:
    """v12: a palette's low / mid / high tags become its `moods` (none = all three); other tags stay."""
    sets = d.get("palettes")
    if isinstance(sets, dict):
        for k, v in sets.items():
            if not isinstance(v, dict) or "moods" in v:
                continue
            tags = v.get("tags") or []
            if isinstance(tags, str):
                tags = [tags]
            if not isinstance(tags, list):
                continue
            moods = [m for m in ("low", "mid", "high") if m in tags]
            v["moods"] = moods or ["low", "mid", "high"]
            v["tags"] = [t for t in tags if t not in ("low", "mid", "high")]
            log.info("palette %s plays in %s (v12: moods from its tags)", k, ", ".join(v["moods"]))
    return d


def _rig_13_to_14(d: dict[str, Any]) -> dict[str, Any]:
    """v14: the 3D view reads a bar's `place3d` `flip` instead of the layout `reverse` flag. v13 drew a placed
    `standing` bar with `reverse` set with pixel 1 at the top, so such a bar gets `flip: true` (same picture).
    A bar with no place3d entry is still seeded (it isn't written here): it now draws pixel 1 at the bottom."""
    places, layout = d.get("place3d"), d.get("layout")
    if not isinstance(places, dict) or not isinstance(layout, dict):
        return d
    for fid, p in places.items():
        lay = layout.get(fid)
        if (isinstance(p, dict) and p.get("pose") == "standing" and "flip" not in p
                and isinstance(lay, dict) and lay.get("reverse") is True):
            p["flip"] = True
            log.info("3D: %s keeps pixel 1 at the top (v14: layout reverse -> place3d flip)", fid)
    return d


def _rig_14_to_15(d: dict[str, Any]) -> dict[str, Any]:
    """v15: the first v14 Part B build saved a trim per head (`{mh_a: {width, throw}, ..., link}`); the trim is one
    pair for the whole rig. Linked or every head the same -> that pair; otherwise the mean, with a log line."""
    ap = d.get("autopilot")
    if not isinstance(ap, dict):
        return d
    ht = ap.get("head_trim")
    if not isinstance(ht, dict) or not (set(ht) - {"width", "throw"}):
        return d
    heads = {k: v for k, v in ht.items() if k != "link" and isinstance(v, dict)}
    new: dict[str, float] = {}
    for x in ("width", "throw"):
        vals = [float(v.get(x, 0) or 0) for v in heads.values()]
        new[x] = round(sum(vals) / len(vals), 1) if vals else 0.0
        if len(set(vals)) > 1:
            log.warning("head trim %s: heads differed (%s), using the mean %s (v15: one trim for the whole rig)", x,
                        " / ".join(f"{k} {float(v.get(x, 0) or 0):g}" for k, v in heads.items()), f"{new[x]:g}")
    ap["head_trim"] = {k: v for k, v in new.items() if v}
    return d


def _midi_14_to_15(d: dict[str, Any]) -> dict[str, Any]:
    """v15: an input may drive several actions (one entry per input and action). Before, a second entry for the
    same input replaced the first, so only the last of a repeated input is kept: nothing changes on load."""
    maps = d.get("mappings")
    if not isinstance(maps, list):
        return d

    def who(m: dict[str, Any]) -> tuple[Any, ...]:
        if m.get("input"):
            return ("input", m["input"])
        if m.get("type") == "osc" or m.get("address"):
            return ("osc", m.get("address"))
        return (m.get("type"), m.get("channel"), m.get("number"), str(m.get("port") or "").lower())

    last = {who(m): i for i, m in enumerate(maps) if isinstance(m, dict)}
    keep = []
    for i, m in enumerate(maps):
        if isinstance(m, dict) and last[who(m)] != i:
            log.warning("MIDI map: %s -> %s dropped (a later entry for the same input replaced it)",
                        m.get("input") or m.get("address") or m.get("number"), m.get("action"))
            continue
        keep.append(m)
    d["mappings"] = keep
    return d


# v23 A1: sized by Master after format 20; it had no size to keep before. v25: new since, nothing to keep
AFTER_20 = ("random_points", "searchlight", "beat_step", "can_can", "random_moving")  # F1 09/12/2026: new


def _rig_19_to_20(d: dict[str, Any]) -> dict[str, Any]:
    """v22 Part C: Autopilot Move FX follow one Master size in metres. An older rig keeps exactly what it drew:
    every Move FX that draws a shape (built-ins and variants) gets `size: as_before` (its old size / size_m params,
    no Ride scaling in stage space), unless it already has a size. Master starts at 3 m. Every rig, with or
    without an `autopilot:` block, since any rig can run the Autopilot. Use master / a size moves an FX on."""
    from .fxbanks import BY_ID
    from .movemaster import DEFAULTS, has_size

    ap = d.get("autopilot")
    if ap is None:
        ap = d["autopilot"] = {}
    if not isinstance(ap, dict):
        return d
    fx = ap.get("fx")
    fx = ap["fx"] = dict(fx) if isinstance(fx, dict) else {}
    for it in BY_ID.values():
        if it.bank == "move" and has_size(it.layer) and it.id not in AFTER_20:
            cur = fx.get(it.id)
            cur = dict(cur) if isinstance(cur, dict) else {}
            cur.setdefault("size", "as_before")
            fx[it.id] = cur
    var = ap.get("variants")
    if isinstance(var, dict):
        for v in var.values():
            of = BY_ID.get(str(v.get("of"))) if isinstance(v, dict) else None
            if of is not None and of.bank == "move" and has_size(of.layer) and of.id not in AFTER_20:
                v.setdefault("size", "as_before")
    if not isinstance(ap.get("move_master"), dict):
        ap["move_master"] = {"size_m": DEFAULTS["size_m"]}
    return d


# What the last upgrade steps changed that a person should hear about (bug run 09/12/2026 B3): the store's start-up
# upgrade clears it before each file and reports what's in it after (CLI line, log, backup label).
NOTES: list[str] = []


def _rig_20_to_21(d: dict[str, Any]) -> dict[str, Any]:
    """Bug run 09/12/2026 B3: the format-20 upgrade pinned every older shape Move FX to `size: as_before`, so the
    Master size (slider / CC) did nothing to them. Every `as_before` goes (the FX follows Master); an FX with its own
    size in metres keeps it. What moved is listed in NOTES."""
    ap = d.get("autopilot")
    if not isinstance(ap, dict):
        return d
    moved: list[str] = []
    for block in ("fx", "variants"):
        b = ap.get(block)
        if not isinstance(b, dict):
            continue
        for k in list(b):
            v = b[k]
            if isinstance(v, dict) and v.get("size") == "as_before":
                v = dict(v)
                v.pop("size")
                moved.append(str(k))
                if block == "fx" and not v:
                    del b[k]
                else:
                    b[k] = v
        if moved and not b and block == "fx":
            del ap[block]
    if moved:
        NOTES.append("Move FX now on Master: " + ", ".join(moved))
    return d


def _rig_21_to_22(d: dict[str, Any]) -> dict[str, Any]:
    """v27: the STANDBY key. An older rig gets the default `standby:` block written out (4 slots, the default slot,
    fades, resume on exit, start-up Autopilot LOW) so the file says what the key plays; a `haze:` block gets
    `pause_standby: false` (the link is off by default). Nothing that plays changes."""
    from .standby import defaults

    if not isinstance(d.get("standby"), dict):
        d["standby"] = defaults()
    hz = d.get("haze")
    if isinstance(hz, dict):
        hz.setdefault("pause_standby", False)
    return d


def fixed_fan_types(d: dict[str, Any]) -> dict[str, int]:
    """G1: haze types whose channels are [haze, {role: fixed}] (the interim 2-ch hack: the fan parked on a fixed
    value), with that value."""
    out: dict[str, int] = {}
    for k, t in (d.get("types") or {}).items():
        if not isinstance(t, dict) or t.get("kind") != "haze":
            continue
        ch = t.get("channels") or []
        role = lambda c: c if isinstance(c, str) else (c or {}).get("role") if isinstance(c, dict) else None  # noqa: E731
        if len(ch) == 2 and role(ch[0]) == "haze" and role(ch[1]) == "fixed":
            try:
                out[str(k)] = int((ch[1] or {}).get("default", 0)) if isinstance(ch[1], dict) else 0
            except (TypeError, ValueError):
                out[str(k)] = 0
    return out


def _fixtures_22_to_23(d: dict[str, Any]) -> dict[str, Any]:
    """G1: a haze type with a fixed second channel (the Z-350 patched as `smoke` + a fixed fan value) becomes the
    built-in Antari Z-350 (`antari_z350`, haze + fan); its fixtures change type and the old type goes once nothing
    uses it. The fan value moves to each rig's `haze: fan:` (store.upgrade, cross-file). Plain 1-ch types stay."""
    from .fixtypes import builtin

    conv = fixed_fan_types(d)
    if not conv:
        return d
    types = dict(d.get("types") or {})
    types.setdefault("antari_z350", builtin("antari_z350"))
    for f in d.get("fixtures") or []:
        if isinstance(f, dict) and f.get("type") in conv:
            NOTES.append(f"haze machine {f.get('id')}: type {f['type']} (fan on a fixed channel) -> Antari Z-350 (haze + fan)")
            f["type"] = "antari_z350"
    for k in conv:
        if k != "antari_z350" and not any(isinstance(f, dict) and f.get("type") == k for f in d.get("fixtures") or []):
            types.pop(k, None)
    d["types"] = types
    return d


STEPS: dict[str, dict[int, Callable[[dict[str, Any]], dict[str, Any]]]] = {
    "rig": {1: _rig_1_to_2, 2: _rig_2_to_3, 5: _rig_5_to_6, 6: _rig_6_to_7, 7: _rig_7_to_8, 9: _rig_9_to_10,
            10: _rig_10_to_11, 13: _rig_13_to_14, 14: _rig_14_to_15, 19: _rig_19_to_20, 20: _rig_20_to_21,
            21: _rig_21_to_22},
    "fixtures": {3: _fixtures_3_to_4, 22: _fixtures_22_to_23},
    "presets": {5: _presets_5_to_6, 7: _presets_7_to_8, 10: _presets_10_to_11},
    "ratings": {7: _ratings_7_to_8, 10: _ratings_10_to_11},
    "midi": {5: _midi_5_to_6, 6: _midi_6_to_7, 7: _midi_7_to_8, 10: _midi_10_to_11, 14: _midi_14_to_15},
    "inputs": {6: _inputs_6_to_7, 7: _inputs_7_to_8, 10: _inputs_10_to_11},
    "palettes": {11: _palettes_11_to_12},
}


def kind_of(path: Path) -> str | None:
    path = Path(path)
    if path.name in FILES:
        return FILES[path.name]
    return FOLDERS.get(path.parent.name)


def format_of(data: dict[str, Any], where: str = "file") -> int:
    v = data.get("version", 1)
    if isinstance(v, bool) or not isinstance(v, int) or v < 1:
        raise FormatError(f"{where}: version must be a whole number (the file format), not {v!r}")
    if v > FORMAT:
        raise FormatError(f"{where} is file format {v}, made by a newer 0.05 DMX Suite; this one reads up to "
                          f"format {FORMAT}. Update the app (or restore the file from .backups)")
    return v


def upgrade(data: Any, kind: str | None, where: str = "file") -> dict[str, Any]:
    """Current-format data without `version:` (what the parsers take)."""
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ConfigError(f"{where}: expected a mapping (key: value lines) at the top")
    v = format_of(data, where)
    out = {k: x for k, x in data.items() if k != "version"}
    if v < FORMAT and kind is not None:
        out = copy.deepcopy(out)
        for step in range(v, FORMAT):
            fn = STEPS.get(kind, {}).get(step)
            if fn is not None:
                out = fn(out)
    return out


def stamped(data: dict[str, Any]) -> dict[str, Any]:
    """Data as written to disk: `version:` first."""
    return {"version": FORMAT, **{k: v for k, v in data.items() if k != "version"}}


def read_doc(path: str | Path, kind: str | None = None) -> dict[str, Any]:
    """Load a show file the way every loader should: checked, upgraded, without `version:`."""
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise ConfigError(f"{path.name}: not valid YAML: {e}") from e
    return upgrade(data, kind or kind_of(path), path.name)


def needs_upgrade(path: Path) -> bool:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return False  # loading will report it
    return isinstance(data, dict) and format_of(data, path.name) < FORMAT


def show_files(root: Path) -> list[Path]:
    root = Path(root)
    out = [root / f for f in FILES if (root / f).exists()]
    for folder in FOLDERS:
        out += sorted((root / folder).glob("*.yaml"))
    return out
