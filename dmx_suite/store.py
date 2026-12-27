"""Show folder store: every edit from the browser UI or Claude (MCP) goes through here.

A change is staged in a scratch copy of the show folder and the whole folder is validated
(`check_all`: rules, references, auto shows on every rig). Only if that passes is the file
written, after the previous version is copied to `.backups/<date-time>/` so any change can be undone.
Saves keep the file's comments and layout (yamlio.update_text): only what changed is rewritten.

Undo/redo (R6): every change made while the app runs is remembered with the files' text before
and after, so it can be undone and redone, unlimited, until the app closes. An undo is refused if
the files have changed since in some other way (use the backups then). Each change records who
made it ("ui" or "claude"), so Claude can undo its own last change without touching yours.
"""

from __future__ import annotations

import logging
import re
import shutil
import tempfile
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from . import versions
from .atomicio import TEMP_PATTERN, write_atomic
from .fixtures import ConfigError, Kind
from .showfiles import check_all, check_light
from .versions import FORMAT, FormatError, format_of, kind_of, needs_upgrade, show_files, stamped, upgrade
from .yamlio import plain_dump, update_text

log = logging.getLogger(__name__)

NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
FOLDERS = {"scene": "scenes", "show": "shows", "setlist": "setlists", "rig": "rigs", "look": "looks", "midi": "midi",
           "device": "devices"}
BACKUPS = ".backups"
BACKUP_ID = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{6}(-\d+)?$")  # what _commit names them: date_time, -n within one second
BACKUPS_KEEP = 1000  # audit M3: the newest this many are never pruned
BACKUPS_DAYS = 30  # nor anything this recent
# notes of the backups that hold the originals from before an upgrade: never pruned
BACKUPS_ALWAYS = ("upgrade to file format", "points and zones move to points.yaml", "points: short names",
                  "points: migrated names")


PATCH_KEYS = frozenset({"id", "type", "address", "universe", "groups", "sub"})  # what fixtures.parse_patch reads
# v23 A2: where a rig names a fixture by id, beyond layout / head_limits / fixtures (paths of dict keys / lists)
_BY_FIXTURE = (("place3d",), ("mount",), ("head_zones",), ("calibration", "heads"), ("calibration", "aims"),
               ("auto", "classes"))
_LISTS_OF_FIXTURES = (("auto", "exclude"), ("drum", "exclude"), ("profile", "master_exempt"))


def _entry_text(m: dict[str, Any], where_of: Any) -> str:
    """A MIDI map entry for people: `input snare`, `note ch10 #40`, `osc /x` (v26 A1)."""
    from .midi.map import parse_map

    try:
        return str(where_of(parse_map({"mappings": [dict(m)]}).mappings[0]))
    except Exception:  # noqa: BLE001 - a broken entry: say what it holds
        return str(m.get("input") or f"{m.get('type', '?')} ch{m.get('channel', '?')} #{m.get('number', '?')}")


def _drop_fixture(rig: dict[str, Any], fid: str) -> bool:
    """Take `fid` out of every rig setting keyed or listed by fixture id. True when anything changed."""

    def at(path: tuple[str, ...]) -> Any:
        d: Any = rig
        for k in path:
            d = d.get(k) if isinstance(d, dict) else None
        return d

    touched = False
    for path in _BY_FIXTURE:
        d = at(path)
        if isinstance(d, dict) and fid in d:
            del d[fid]
            touched = True
    for path in _LISTS_OF_FIXTURES:
        d = at(path)
        if isinstance(d, list) and fid in d:
            d[:] = [x for x in d if x != fid]
            touched = True
    for pt in (rig.get("positions") or {}).values():  # head points: {name: {heads: {fid: {pan, tilt}}}}
        heads = pt.get("heads") if isinstance(pt, dict) else None
        if isinstance(heads, dict) and fid in heads:
            del heads[fid]
            touched = True
    return touched


class StoreError(ConfigError):
    pass


class LockedError(StoreError):
    pass


_dump = plain_dump  # new files


@dataclass
class Change:
    """One remembered change: each file's text before and after (None = no file)."""

    id: int
    note: str
    who: str
    at: float
    before: dict[Path, str | None]
    after: dict[Path, str | None]

    def info(self, root: Path) -> dict[str, Any]:
        return {"id": self.id, "note": self.note, "who": self.who, "at": self.at,
                "files": sorted(str(p.relative_to(root)) for p in self.after)}


class ShowStore:
    def __init__(self, root: str | Path, locked: Any = None) -> None:
        self.root = Path(root)
        self._lock = threading.RLock()  # re-entrant: edit() holds it across a read and the write that follows
        self._locked = locked or (lambda: False)  # gig lock check (callable)
        self._local = threading.local()
        self.undo_stack: list[Change] = []
        self.redo_stack: list[Change] = []
        self._next_id = 1
        self._actor = threading.local()
        self.after_commit: Callable[[], None] | None = None  # e.g. pack the working copy into its .dms
        # v24 (#73): how long each save took, by stage (copy, check, backup, write, after), newest last
        self.timings: deque[dict[str, Any]] = deque(maxlen=50)
        self._stages: dict[str, float] = {}
        self.upgrade_notes: list[str] = []  # bug run 09/12/2026 B3: what the last start-up upgrade moved

    @contextmanager
    def acting(self, who: str) -> Iterator[None]:
        """Changes made inside are recorded as made by `who` (the web server sets it per request)."""
        old = getattr(self._actor, "who", None)
        self._actor.who = who
        try:
            yield
        finally:
            self._actor.who = old

    # ------------------------------------------------------------------ paths

    def _check_name(self, name: str) -> None:
        if not NAME.match(name):
            raise StoreError(f"bad name {name!r}: use lower case letters, digits, _ or -, up to 40 characters")

    def path(self, kind: str, name: str) -> Path:
        if kind == "palettes":
            return self.root / "palettes.yaml"
        if kind == "fixtures":
            return self.root / "fixtures.yaml"
        if kind == "panels":
            return self.root / "panels.yaml"
        if kind == "inputs":
            return self.root / "inputs.yaml"
        if kind in ("quality", "presets", "ratings", "midi_seen", "outputs", "stands", "points"):
            return self.root / f"{kind}.yaml"
        if kind == "device_profile":  # v21: a user profile copied into the show (travels in the .dms)
            self._check_name(name)
            return self.root / "profiles" / f"{name}.yaml"
        if kind not in FOLDERS:
            raise StoreError(f"unknown kind {kind!r}")
        self._check_name(name)
        return self.root / FOLDERS[kind] / f"{name}.yaml"

    # ------------------------------------------------------------------ read

    def names(self, kind: str) -> list[str]:
        if kind not in FOLDERS:
            raise StoreError(f"unknown kind {kind!r}")
        return sorted(p.stem for p in (self.root / FOLDERS[kind]).glob("*.yaml"))

    def read(self, kind: str, name: str = "") -> dict:
        """Current-format data, without `version:` (writes add it back)."""
        p = self.path(kind, name)
        if not p.exists():
            if kind in ("palettes", "panels", "inputs", "quality", "presets", "ratings", "midi_seen", "outputs", "stands",
                        "points"):
                return {}
            raise StoreError(f"no {kind} {name!r}")
        try:
            data = yaml.safe_load(p.read_text(encoding="utf-8"))
        except yaml.YAMLError as e:
            raise StoreError(f"{p.name}: not valid YAML: {e}") from e
        return upgrade(data, kind_of(p), p.name)

    def read_text(self, kind: str, name: str = "") -> str:
        p = self.path(kind, name)
        if not p.exists():
            raise StoreError(f"no {kind} {name!r}")
        return p.read_text(encoding="utf-8")

    # ------------------------------------------------------------------ write (validated, backed up)

    def text_for(self, path: Path, data: Any) -> str:
        """What to write so `path` holds `data` (stamped with the current file format), keeping the
        comments already in the file. Data is taken as the current format (what `read` returns and
        the UI and Claude write) unless it carries an older `version:`, which is upgraded."""
        if isinstance(data, dict) and "version" in data:
            data = upgrade(data, kind_of(path), path.name)
        return update_text(path.read_text(encoding="utf-8") if path.exists() else None, stamped(data))

    def upgrade(self, running: str | None = None) -> tuple[str | None, list[str]]:
        """Write every older-format show file in the current format (start-up). The originals are
        backed up first and comments are kept. Not validated: an upgrade only changes the format,
        and a file with other problems is reported by loading/check as usual. Gig lock doesn't
        apply: it's the app catching up, not an edit. Returns (backup id, files upgraded)."""
        with self._lock:
            changes: dict[Path, str | None] = {}
            before_v5 = before_v15 = before_v23 = False
            fan_from: dict[str, int] = {}  # G1: haze fixture id -> its old fixed fan value
            self.upgrade_notes = []  # bug run 09/12/2026 B3: what the steps changed that a person should hear
            for p in show_files(self.root):
                try:
                    if needs_upgrade(p):
                        versions.NOTES.clear()
                        text = p.read_text(encoding="utf-8")
                        raw = yaml.safe_load(text)
                        was = format_of(raw if isinstance(raw, dict) else {}, p.name)
                        before_v5, before_v15 = before_v5 or was < 5, before_v15 or was < 15
                        if kind_of(p) == "fixtures" and was < 23 and isinstance(raw, dict):
                            before_v23 = True
                            conv = versions.fixed_fan_types(raw)
                            fan_from = {str(f.get("id")): conv[f["type"]] for f in raw.get("fixtures") or []
                                        if isinstance(f, dict) and f.get("type") in conv}
                        data = upgrade(raw, kind_of(p), p.name)  # no version: = format 1
                        changes[p] = update_text(text, stamped(data))
                        rel = p.relative_to(self.root).as_posix()
                        self.upgrade_notes += [f"{rel}: {n}" for n in versions.NOTES]
                except (FormatError, ConfigError, OSError, yaml.YAMLError):
                    continue  # newer format or broken: loading reports it
            if before_v5:
                try:
                    changes.update(self._migrate_v5(changes))
                except (FormatError, ConfigError, OSError, yaml.YAMLError, KeyError, TypeError, ValueError):
                    log.exception("moving MIDI mappings / positions for file format 5 failed; files upgraded as they are")
            if before_v15:
                try:
                    changes.update(self._migrate_v15(changes, running))
                except (FormatError, ConfigError, OSError, yaml.YAMLError, KeyError, TypeError, ValueError):
                    log.exception("moving rig output curves to the fixture types (file format 15) failed")
            if before_v23 and fan_from:
                try:
                    changes.update(self._migrate_v23(changes, fan_from))
                except (FormatError, ConfigError, OSError, yaml.YAMLError, KeyError, TypeError, ValueError):
                    log.exception("moving the haze fan value to the rigs (file format 23) failed")
            if not changes:
                return None, []
            names = [p.relative_to(self.root).as_posix() for p in changes]  # same on Windows and Linux
            note = f"upgrade to file format {FORMAT}: {', '.join(names)}"
            for line in self.upgrade_notes:
                log.warning("show file upgrade: %s", line)
                note += f"\n{line}"
            return self._commit(changes, note), names

    def migrate_points(self, running: str | None = None, dry_run: bool = False) -> dict[str, Any]:
        """v26 B3: move every rig's points and room zones into the show-wide points.yaml, the Daslight edge points into
        head limits, add the Audience zone and safe park (migrate.points_to_show). Runs once - when points.yaml has no
        `migration:` record (a brand-new show copied from the starter shows too) - in one backed-up change. dry_run:
        the report only, nothing written. Returns {ran, report, backup}."""
        import datetime

        from .fixtures import load_patch
        from .migrate import points_to_show
        from .paths import bundled_shows
        from .place3d import stage_size
        from .rig import parse_rig

        if not dry_run and self.root.resolve() == bundled_shows().resolve():  # the starter shows stay as shipped: a
            return {"ran": False, "backup": None,  # new show is a copy of them, migrated when it's first opened
                    "report": ["the starter shows are left as shipped; a copy of them is moved when it's opened"]}
        with self._lock:
            doc = self.points_doc()
            if doc.get("migration") is not None and not dry_run:
                return self._tidy_point_names(doc)
            patch = load_patch(self.root / "fixtures.yaml")
            rigs = {r: self.read("rig", r) for r in self.names("rig")}
            sizes: dict[str, tuple[float, float, float]] = {}
            for r, data in rigs.items():
                try:
                    rg = parse_rig(data, patch)
                    st = stage_size(rg)
                    sizes[r] = (st["width"], st["depth"], float((rg.room or {}).get("ceiling") or 3.0))
                except (ConfigError, KeyError, TypeError, ValueError):
                    sizes[r] = (6.0, 4.0, 3.0)
            changed, new, report = points_to_show(rigs, doc, sizes, running, datetime.date.today().strftime("%d/%m/%Y"))
            if dry_run:
                return {"ran": False, "report": report, "backup": None, "preview": True}
            changes: dict[Path, str | None] = {self.path("rig", r): self.text_for(self.path("rig", r), d)
                                               for r, d in changed.items()}
            changes.update(self._points_change(new))
            try:
                self._validate(changes)
            except StoreError as e:
                log.error("moving points to points.yaml was refused, nothing changed: %s", e)
                return {"ran": False, "report": [f"not moved: {e}"], "backup": None}
            bid = self._commit(changes, "points and zones move to points.yaml (show-wide), v26")
            return {"ran": True, "report": report, "backup": bid}

    def _tidy_point_names(self, doc: dict[str, Any]) -> dict[str, Any]:
        """v26.1: a show migrated by v26 kept each point's long Daslight description as its name. Once (the migration
        record gets `tidied:`), a migrated point whose name is longer than 18 characters gets a short name from its id
        and the old name as its note; backed up, and listed in the migration report. Points named by hand since (or
        already with a note) are left alone."""
        import datetime

        from .migrate import tidy_point_names

        mig = dict(doc.get("migration") or {})
        report = list(mig.get("report") or [])
        if mig.get("tidied"):
            return {"ran": False, "report": report, "backup": None}
        new, lines = tidy_point_names(doc)
        new["migration"] = {**mig, "report": report + lines, "tidied": datetime.date.today().strftime("%d/%m/%Y")}
        changes = self._points_change(new)
        try:
            self._validate(changes)
        except StoreError as e:
            log.error("tidying the migrated point names was refused, nothing changed: %s", e)
            return {"ran": False, "report": report, "backup": None}
        bid = self._commit(changes, "points: short names, the old descriptions kept as notes (v26.1)" if lines
                           else "points: migrated names checked (v26.1)")
        return {"ran": bool(lines), "tidied": lines, "report": report + lines, "backup": bid}

    def _migrate_v23(self, staged: dict[Path, str | None], fan_from: dict[str, int]) -> dict[Path, str | None]:
        """G1 (format 23): the haze machine that was patched with its fan on a fixed channel is now the Z-350; each rig
        using it gets `haze: fan: {mode: fixed, level}` from that fixed value read through the Z-350 fan range (DMX 0-4
        = 20 %, the fan's minimum). A rig that already has a fan block keeps it."""
        from .fixtures import _type
        from .fixtypes import builtin

        z350 = _type("antari_z350", builtin("antari_z350"))
        out: dict[Path, str | None] = {}
        for p in sorted((self.root / "rigs").glob("*.yaml")):
            text = staged.get(p)
            if text is None:
                text = p.read_text(encoding="utf-8")
            d = upgrade(yaml.safe_load(text) or {}, kind_of(p), p.name)
            hz: dict[str, Any] = d["haze"] if isinstance(d.get("haze"), dict) else {}
            if "fan" in hz:
                continue
            machine = hz.get("machine") or next(iter(fan_from))
            if machine not in fan_from:
                continue
            level = z350.fan_pct(fan_from[machine])
            d["haze"] = {**hz, "fan": {"mode": "fixed", "level": level}}
            self.upgrade_notes.append(f"{p.relative_to(self.root).as_posix()}: haze fan {level:g} % (was a fixed DMX "
                                      f"{fan_from[machine]} on {machine})")
            out[p] = update_text(text, stamped(d))
        return out

    def _migrate_v15(self, staged: dict[Path, str | None], running: str | None) -> dict[Path, str | None]:
        """Format 15: the output curve lives on the fixture type only. Each rig's `curves: {type: {output}}` moves
        onto the type in fixtures.yaml; when rigs disagree the running rig's wins (else the first by name) and the
        others are logged. Every rig loses `curves:`."""
        def current(p: Path) -> dict[str, Any]:
            text = staged.get(p)
            if text is None:
                text = p.read_text(encoding="utf-8") if p.exists() else ""
            return upgrade(yaml.safe_load(text) if text else {}, kind_of(p), p.name)

        rigs = {p: current(p) for p in sorted((self.root / "rigs").glob("*.yaml"))}
        rigs = {p: d for p, d in rigs.items() if isinstance(d.get("curves"), dict)}
        if not rigs:
            return {}
        order = sorted(rigs, key=lambda p: (p.stem != running, p.stem))  # the running rig first, then by name
        fp = self.root / "fixtures.yaml"
        fx = current(fp)
        types = fx.get("types") or {}
        chosen: dict[str, tuple[str, Any]] = {}
        for p in order:
            for k, v in rigs[p]["curves"].items():
                if not isinstance(v, dict) or "output" not in v or k not in types:
                    continue
                if k not in chosen:
                    chosen[k] = (p.stem, v["output"])
                elif chosen[k][1] != v["output"]:
                    log.warning("output curve for %s: rig %s had %r, kept rig %s's %r (v15: curves are on the fixture "
                                "type)", k, p.stem, v["output"], chosen[k][0], chosen[k][1])
        out: dict[Path, str | None] = {}
        for k, (rig, c) in chosen.items():
            types[k] = {**(types[k] or {}), "output_curve": c}
            log.info("output curve for %s moved from rig %s to the fixture type (v15)", k, rig)
        if chosen:
            fx["types"] = types
            out[fp] = update_text(staged.get(fp) or fp.read_text(encoding="utf-8"), stamped(fx))
        for p, d in rigs.items():
            d.pop("curves", None)
            out[p] = update_text(staged.get(p) or p.read_text(encoding="utf-8"), stamped(d))
        return out

    def _migrate_v5(self, staged: dict[Path, str | None]) -> dict[Path, str | None]:
        """Format 5 moves across files (migrate.py): raw MIDI mappings -> named inputs, the kick
        tempo note -> an input with the kick role, palette positions -> head points in each rig."""
        from .fixtures import parse_patch
        from .migrate import mappings_to_inputs, positions_to_points
        from .rig import parse_rig

        def current(p: Path) -> dict[str, Any]:
            text = staged.get(p)
            if text is None:
                text = p.read_text(encoding="utf-8") if p.exists() else ""
            return upgrade(yaml.safe_load(text) if text else {}, kind_of(p), p.name)

        out: dict[Path, str | None] = {}
        maps = {p: current(p) for p in sorted((self.root / "midi").glob("*.yaml"))}
        rigs = {p: current(p) for p in sorted((self.root / "rigs").glob("*.yaml"))}
        kicks = [int(r["tempo"]["kick_note"]) for r in rigs.values()
                 if isinstance(r.get("tempo"), dict) and r["tempo"].get("source") == "kick" and "kick_note" in r["tempo"]]
        raw = any("input" not in m for d in maps.values() for m in d.get("mappings") or [] if isinstance(m, dict))
        ip = self.root / "inputs.yaml"
        if raw or kicks:
            inputs, new_maps = mappings_to_inputs(current(ip) if ip.exists() else {}, {str(p): d for p, d in maps.items()},
                                                  kicks)
            for p, d in maps.items():
                if new_maps[str(p)] != d:
                    out[p] = update_text(staged.get(p) or p.read_text(encoding="utf-8"), stamped(new_maps[str(p)]))
            if inputs.get("devices"):
                out[ip] = update_text(ip.read_text(encoding="utf-8") if ip.exists() else None, stamped(inputs))
        pp = self.root / "palettes.yaml"
        pal = current(pp) if pp.exists() else {}
        if pal.get("positions"):
            patch = parse_patch(current(self.root / "fixtures.yaml"))
            heads_of: dict[str, list[str]] = {}
            for p, r in rigs.items():
                try:
                    present = parse_rig(r, patch).present
                except (ConfigError, KeyError, TypeError, ValueError):
                    present = list(patch.fixtures)
                heads_of[str(p)] = [f for f in present if patch.fixtures[f].type.has("pan")
                                    and not patch.fixtures[f].type.colour_only]
            new_pal, new_rigs = positions_to_points(pal, {str(p): r for p, r in rigs.items()}, heads_of)
            out[pp] = update_text(staged.get(pp) or pp.read_text(encoding="utf-8"), stamped(new_pal))
            for p, r in rigs.items():
                if new_rigs[str(p)] != r:
                    out[p] = update_text(staged.get(p) or p.read_text(encoding="utf-8"), stamped(new_rigs[str(p)]))
        return out

    # ------------------------------------------------------------------ named inputs (v3)

    def input_users(self, name: str) -> list[str]:
        """Show files that name input `name` (`input: name` anywhere)."""
        from .midi.named import refs

        out = []
        for p in show_files(self.root):
            if p.name == "inputs.yaml":
                continue
            try:
                data = upgrade(yaml.safe_load(p.read_text(encoding="utf-8")), kind_of(p), p.name)
            except (FormatError, ConfigError, OSError, yaml.YAMLError):
                continue
            n = refs(data, name)
            if n:
                out.append(f"{p.relative_to(self.root).as_posix()} ({n})")
        return out

    def put_input(self, device: str, name: str, value: dict[str, Any], device_info: dict[str, Any] | None = None) -> str:
        """Add or replace input `name` in `device` (made if new, with `device_info` name/port/channel).
        An input moving device is taken out of its old one."""
        self._check_name(device)
        self._check_name(name)
        if not isinstance(value, dict):
            raise StoreError("an input is a mapping: type, notes/number or address, roles...")
        data = self.read("inputs")
        devices = data.setdefault("devices", {}) or {}
        data["devices"] = devices
        for did, d in devices.items():
            if did != device and name in ((d or {}).get("inputs") or {}):
                del d["inputs"][name]
        dev = devices.setdefault(device, {"name": (device_info or {}).get("name") or device.replace("_", " ").title(),
                                          "inputs": {}})
        for k in ("name", "port", "channel", "layout"):  # v16: layout
            if device_info and device_info.get(k) not in (None, ""):
                dev[k] = device_info[k]
        dev.setdefault("inputs", {})
        if dev["inputs"] is None:
            dev["inputs"] = {}
        dev["inputs"][name] = value
        p = self.path("inputs", "")
        return self.apply({p: self.text_for(p, data)}, f"put input {device}.{name}")

    def put_device(self, device: str, value: dict[str, Any]) -> str:
        """Replace a whole device (name, port, channel, inputs). Inputs it no longer has must be unused."""
        self._check_name(device)
        if not isinstance(value, dict):
            raise StoreError("a device is a mapping: name, port, channel, inputs")
        data = self.read("inputs")
        devices = data.setdefault("devices", {}) or {}
        data["devices"] = devices
        gone = set((devices.get(device) or {}).get("inputs") or {}) - set(value.get("inputs") or {})
        self._refuse_used(gone)
        devices[device] = value
        p = self.path("inputs", "")
        return self.apply({p: self.text_for(p, data)}, f"put device {device}")

    def update_device(self, device: str, fields: dict[str, Any]) -> str:
        """Change a device's own settings (name, port, channel, layout), keeping its inputs. An empty value removes it."""
        from .midi.named import LAYOUTS

        data = self.read("inputs")
        devices = data.get("devices") or {}
        if device not in devices:
            raise StoreError(f"no device {device!r}")
        dev = dict(devices[device] or {})
        for k, v in fields.items():
            if k not in ("name", "port", "channel", "layout"):
                raise StoreError(f"a device's {k} can't be changed here")
            if k == "layout" and v not in LAYOUTS:
                raise StoreError(f"layout is {', '.join(LAYOUTS)}")
            if k == "name" and not str(v or "").strip():
                raise StoreError("a device needs a name")
            if v in (None, ""):
                dev.pop(k, None)
            else:
                dev[k] = v.strip() if isinstance(v, str) else v
        devices[device] = dev
        p = self.path("inputs", "")
        return self.apply({p: self.text_for(p, data)}, f"change device {device}")

    def _refuse_used(self, names: Any) -> None:
        for n in sorted(names):
            users = self.input_users(n)
            if users:
                raise StoreError(f"input {n} is still used: {', '.join(users)}")

    def export_device(self, device: str) -> str:
        """Save a device as a profile in the show's devices/ folder, to load into other shows or share."""
        devices = self.read("inputs").get("devices") or {}
        if device not in devices:
            raise StoreError(f"no device {device!r}")
        return self.put("device", device, dict(devices[device]), f"save device profile {device}")

    def delete_input(self, name: str) -> str:
        data = self.read("inputs")
        for d in (data.get("devices") or {}).values():
            if name in ((d or {}).get("inputs") or {}):
                self._refuse_used([name])
                del d["inputs"][name]
                p = self.path("inputs", "")
                return self.apply({p: self.text_for(p, data)}, f"delete input {name}")
        raise StoreError(f"no input {name!r}")

    def delete_device(self, device: str) -> str:
        data = self.read("inputs")
        devices = data.get("devices") or {}
        if device not in devices:
            raise StoreError(f"no device {device!r}")
        self._refuse_used((devices[device] or {}).get("inputs") or {})
        del devices[device]
        p = self.path("inputs", "")
        return self.apply({p: self.text_for(p, data)}, f"delete device {device}")

    def rename_input(self, old: str, new: str) -> str:
        """Rename an input and every show file that names it, in one change."""
        from .midi.named import refs, rename_refs

        self._check_name(new)
        data = self.read("inputs")
        devs = data.get("devices") or {}
        owner = next((d for d in devs.values() if old in ((d or {}).get("inputs") or {})), None)
        if owner is None:
            raise StoreError(f"no input {old!r}")
        if any(new in ((d or {}).get("inputs") or {}) for d in devs.values()):
            raise StoreError(f"there's already an input {new!r}")
        owner["inputs"] = {(new if k == old else k): v for k, v in owner["inputs"].items()}
        p = self.path("inputs", "")
        changes: dict[Path, str | None] = {p: self.text_for(p, data)}
        for f in show_files(self.root):
            if f == p:
                continue
            try:
                d = upgrade(yaml.safe_load(f.read_text(encoding="utf-8")), kind_of(f), f.name)
            except (FormatError, ConfigError, OSError, yaml.YAMLError):
                continue
            if refs(d, old):
                changes[f] = self.text_for(f, rename_refs(d, old, new))
        return self.apply(changes, f"rename input {old} -> {new}")

    # ------------------------------------------------------------------ MIDI out gear (v21, outputs.yaml)

    def _show_data(self) -> Iterator[tuple[Path, Any]]:
        for f in show_files(self.root):
            if f.name == "outputs.yaml" or f.parent.name == "profiles":
                continue
            try:
                yield f, upgrade(yaml.safe_load(f.read_text(encoding="utf-8")), kind_of(f), f.name)
            except (FormatError, ConfigError, OSError, yaml.YAMLError):
                continue

    def midi_out_users(self, ref: str) -> list[str]:
        """Where gear message `gear.msg` (or every message of gear `gear`) is used: "panels.yaml (Intro)", ..."""
        from .midi.gear import where_used

        out = []
        for f, data in self._show_data():
            for label in where_used(data, ref):
                out.append(f"{f.relative_to(self.root).as_posix()}" + (f" ({label})" if label else ""))
        return out

    def _gear_doc(self) -> dict:
        data = self.read("outputs")
        data.setdefault("gear", {})
        if data["gear"] is None:
            data["gear"] = {}
        return data

    def _with_profile(self, changes: dict[Path, str | None], gear: Any) -> None:
        """A gear on a user profile carries a copy of it in the show's profiles/ folder (so the show still works
        opened on another laptop)."""
        from .midi.profiles import user_dir

        pid = str((gear or {}).get("profile") or "") if isinstance(gear, dict) else ""
        src = user_dir() / f"{pid}.yaml"
        if pid and NAME.match(pid) and src.exists():
            dst = self.path("device_profile", pid)
            text = src.read_text(encoding="utf-8")
            if not dst.exists() or dst.read_text(encoding="utf-8") != text:
                changes[dst] = text

    def put_gear(self, gid: str, value: Any) -> str:
        """Add or replace a gear (name, port, channel, profile, colour, messages). `messages` left out keeps the
        gear's stored messages."""
        self._check_name(gid)
        if not isinstance(value, dict):
            raise StoreError("a gear is a mapping: {name, port, channel, profile, colour}")
        with self._lock:
            data = self._gear_doc()
            old = data["gear"].get(gid) or {}
            g = dict(value)
            if "messages" not in g and old.get("messages"):
                g["messages"] = old["messages"]
            data["gear"][gid] = g
            p = self.path("outputs", "")
            changes: dict[Path, str | None] = {p: self.text_for(p, data)}
            self._with_profile(changes, g)
            return self.apply(changes, f"put gear {gid}")

    def delete_gear(self, gid: str) -> str:
        with self._lock:
            data = self._gear_doc()
            if gid not in data["gear"]:
                raise StoreError(f"no gear {gid!r}")
            users = self.midi_out_users(gid)
            if users:
                raise StoreError(f"gear {gid} is still used: {', '.join(users)}")
            del data["gear"][gid]
            p = self.path("outputs", "")
            return self.apply({p: self.text_for(p, data)}, f"delete gear {gid}")

    def put_midi_output(self, gid: str, mid: str, value: Any) -> str:
        """Add or replace one stored message (`{name, parts}` or `{name, helper, fields}`) on a gear. A helper
        message is stored with its bytes worked out (B5)."""
        from .midi.gear import parse_outputs
        from .midi.profiles import load_profiles

        self._check_name(mid)
        if not isinstance(value, dict):
            raise StoreError("a message is a mapping: {name, parts} or {name, helper, fields}")
        with self._lock:
            data = self._gear_doc()
            g = data["gear"].get(gid)
            if not isinstance(g, dict):
                raise StoreError(f"no gear {gid!r}")
            msg = dict(value)
            if msg.get("helper") and "parts" not in msg:
                one = parse_outputs({"gear": {gid: {**g, "messages": {mid: msg}}}}, load_profiles(self.root))
                msg["parts"] = one.gear[gid].messages[mid].parts
            msgs = dict(g.get("messages") or {})
            msgs[mid] = msg
            g["messages"] = msgs
            p = self.path("outputs", "")
            return self.apply({p: self.text_for(p, data)}, f"put MIDI out {gid}.{mid}")

    def delete_midi_output(self, gid: str, mid: str) -> str:
        with self._lock:
            data = self._gear_doc()
            g = data["gear"].get(gid)
            if not isinstance(g, dict) or mid not in (g.get("messages") or {}):
                raise StoreError(f"no message {gid}.{mid}")
            users = self.midi_out_users(f"{gid}.{mid}")
            if users:
                raise StoreError(f"{gid}.{mid} is still used: {', '.join(users)}")
            del g["messages"][mid]
            p = self.path("outputs", "")
            return self.apply({p: self.text_for(p, data)}, f"delete MIDI out {gid}.{mid}")

    def reorder_midi_outputs(self, gid: str, order: list[str]) -> str:
        with self._lock:
            data = self._gear_doc()
            g = data["gear"].get(gid)
            msgs = (g or {}).get("messages") or {}
            if sorted(order) != sorted(msgs):
                raise StoreError(f"give every message of {gid} once: {', '.join(msgs)}")
            g["messages"] = {k: msgs[k] for k in order}
            p = self.path("outputs", "")
            return self.apply({p: self.text_for(p, data)}, f"reorder MIDI out {gid}")

    def rename_midi_output(self, old: str, new: str) -> str:
        """Rename a gear (`hx` -> `hx2`) or one message (`hx.blink` -> `hx.blink2`; the gear stays) and every
        reference to it, in one change."""
        from .midi.gear import rename_send_refs, send_refs

        with self._lock:
            data = self._gear_doc()
            gear = data["gear"]
            if "." in old:
                gid, _, mid = old.partition(".")
                ngid, _, nmid = new.partition(".")
                if "." not in new or ngid != gid:
                    raise StoreError("a message is renamed within its gear: hx.blink -> hx.new_name")
                self._check_name(nmid)
                msgs = (gear.get(gid) or {}).get("messages") or {}
                if mid not in msgs:
                    raise StoreError(f"no message {old}")
                if nmid in msgs:
                    raise StoreError(f"there's already a message {new}")
                gear[gid]["messages"] = {(nmid if k == mid else k): v for k, v in msgs.items()}
            else:
                self._check_name(new)
                if old not in gear:
                    raise StoreError(f"no gear {old!r}")
                if new in gear:
                    raise StoreError(f"there's already a gear {new!r}")
                data["gear"] = {(new if k == old else k): v for k, v in gear.items()}
            p = self.path("outputs", "")
            changes: dict[Path, str | None] = {p: self.text_for(p, data)}
            for f, d in self._show_data():
                if any(r == old or r.startswith(old + ".") for r in send_refs(d)):
                    changes[f] = self.text_for(f, rename_send_refs(d, old, new))
            return self.apply(changes, f"rename MIDI out {old} -> {new}")

    # ------------------------------------------------------------------ named colours and palettes (v3)

    COLOUR_KEYS = ("colour", "colours", "pixels", "show_colour", "background", "colour_b")

    def _colour_refs(self, data: Any, name: str, new: str | None = None, keys: tuple[str, ...] = COLOUR_KEYS) -> tuple[int, Any]:
        """(times `data` names colour `name` under a colour key, the data with it renamed `new`)."""
        def swap(v: Any) -> tuple[int, Any]:
            if v == name:
                return 1, (new if new is not None else v)
            if isinstance(v, list):
                n, out = 0, []
                for x in v:
                    c, y = swap(x) if not isinstance(x, (dict, list)) else self._colour_refs(x, name, new, keys)
                    n += c
                    out.append(y)
                return n, out
            if isinstance(v, dict):
                return self._colour_refs(v, name, new, keys)
            return 0, v

        if isinstance(data, dict):
            n, out = 0, {}
            for k, v in data.items():
                if k in keys:
                    c, out[k] = swap(v)
                else:
                    c, out[k] = self._colour_refs(v, name, new, keys)
                n += c
            return n, out
        if isinstance(data, list):
            n, items = 0, []
            for x in data:
                c, y = self._colour_refs(x, name, new, keys)
                n += c
                items.append(y)
            return n, items
        return 0, data

    def _files_using(self, fn: Any) -> list[str]:
        out = []
        for kind in ("scene", "look", "show", "setlist", "rig", "midi"):
            for n in self.names(kind):
                c = fn(self.read(kind, n))
                if c:
                    out.append(f"{FOLDERS[kind]}/{n}.yaml ({c})")
        for kind, fname in (("panels", "panels.yaml"), ("palettes", "palettes.yaml")):
            c = fn(self.read(kind))
            if c:
                out.append(f"{fname} ({c})")
        return out

    def colour_users(self, name: str) -> list[str]:
        """Show files that use named colour `name` (scenes, looks, Override panels, palettes...)."""
        def count(d: Any) -> int:
            if isinstance(d, dict) and "colours" in d and isinstance(d.get("colours"), dict):
                d = {k: v for k, v in d.items() if k != "colours"}  # palettes.yaml's own definitions
            return self._colour_refs(d, name)[0]
        return self._files_using(count)

    def palette_users(self, name: str) -> list[str]:
        """Files that pick palette `name` (`palette: name`, e.g. Ride presets and the auto show)."""
        def count(d: Any) -> int:
            if isinstance(d, dict) and isinstance(d.get("palettes"), dict):
                d = {k: v for k, v in d.items() if k != "palettes"}
            return self._colour_refs(d, name, keys=("palette", "palettes"))[0]
        return self._files_using(count)

    def rename_colour(self, old: str, new: str) -> str:
        """Rename a named colour, and every scene, look, panel and palette that uses it."""
        from .palettes import BUILTIN_COLOURS

        self._check_name(new)
        if old in BUILTIN_COLOURS:
            raise StoreError(f"{old} is built in and can't be renamed")
        pal = self.read("palettes")
        cols = pal.get("colours") or {}
        if old not in cols:
            raise StoreError(f"no colour {old!r}")
        if new in cols or new in BUILTIN_COLOURS:
            raise StoreError(f"there's already a colour {new!r}")
        pal["colours"] = {(new if k == old else k): v for k, v in cols.items()}
        sets = pal.get("palettes") or {}
        for v in sets.values():
            if isinstance(v, dict) and isinstance(v.get("colours"), list):
                v["colours"] = [new if c == old else c for c in v["colours"]]
        pp = self.path("palettes", "")
        changes: dict[Path, str | None] = {pp: self.text_for(pp, pal)}
        for kind in ("scene", "look", "show", "setlist"):
            for n in self.names(kind):
                c, d = self._colour_refs(self.read(kind, n), old, new)
                if c:
                    p = self.path(kind, n)
                    changes[p] = self.text_for(p, d)
        c, d = self._colour_refs(self.read("panels"), old, new)
        if c:
            p = self.root / "panels.yaml"
            changes[p] = self.text_for(p, d)
        return self.apply(changes, f"rename colour {old} -> {new}")

    def rename_palette(self, old: str, new: str) -> str:
        self._check_name(new)
        pal = self.read("palettes")
        sets = pal.get("palettes") or {}
        if old not in sets:
            raise StoreError(f"no palette {old!r}")
        if new in sets:
            raise StoreError(f"there's already a palette {new!r}")
        pal["palettes"] = {(new if k == old else k): v for k, v in sets.items()}
        pp = self.path("palettes", "")
        changes: dict[Path, str | None] = {pp: self.text_for(pp, pal)}
        for kind in ("scene", "look", "show", "setlist", "rig"):
            for n in self.names(kind):
                c, d = self._colour_refs(self.read(kind, n), old, new, keys=("palette", "palettes"))
                if c:
                    p = self.path(kind, n)
                    changes[p] = self.text_for(p, d)
        return self.apply(changes, f"rename palette {old} -> {new}")

    def import_palette(self, data: dict[str, Any], overwrite: bool = False) -> str:
        """A palette exported from another show: {palette: {key: {...}}, colours: {...}} (its named
        colours come with it). Names already here are refused unless overwrite."""
        if not isinstance(data, dict) or not isinstance(data.get("palette"), dict) or len(data["palette"]) != 1:
            raise StoreError("a palette file has palette: {name: {name, tags, colours}} and its colours")
        pal = self.read("palettes")
        key, value = next(iter(data["palette"].items()))
        sets = pal.setdefault("palettes", {}) or {}
        pal["palettes"] = sets
        cols = pal.setdefault("colours", {}) or {}
        pal["colours"] = cols
        clash = ([key] if key in sets else []) + [c for c, v in (data.get("colours") or {}).items() if c in cols and cols[c] != v]
        if clash and not overwrite:
            raise StoreError(f"already here: {', '.join(clash)} (import again with overwrite to replace)")
        cols.update(data.get("colours") or {})
        sets[key] = value
        pp = self.path("palettes", "")
        return self.apply({pp: self.text_for(pp, pal)}, f"import palette {key}")

    def export_palette(self, key: str) -> dict[str, Any]:
        pal = self.read("palettes")
        sets = pal.get("palettes") or {}
        if key not in sets:
            raise StoreError(f"no palette {key!r}")
        have = pal.get("colours") or {}
        named = {c: have[c] for c in sets[key].get("colours") or [] if isinstance(c, str) and c in have}
        return {"version": FORMAT, "palette": {key: sets[key]}, "colours": named}

    # ------------------------------------------------------------------ head points (v3)

    POINT_KEYS = ("position", "from", "to")

    def _point_refs(self, data: Any, name: str, new: str | None = None) -> tuple[int, Any]:
        """(how many times data names point `name` as a position, the data with it renamed `new`)."""
        if isinstance(data, dict):
            n, out = 0, {}
            for k, v in data.items():
                if k in self.POINT_KEYS and v == name:
                    n += 1
                    out[k] = new if new is not None else v
                else:
                    c, out[k] = self._point_refs(v, name, new)
                    n += c
            return n, out
        if isinstance(data, list):
            n, items = 0, []
            for x in data:
                c, y = self._point_refs(x, name, new)
                n += c
                items.append(y)
            return n, items
        return 0, data

    def point_users(self, name: str) -> list[str]:
        out = []
        for kind in ("scene", "look", "show"):
            for n in self.names(kind):
                c, _ = self._point_refs(self.read(kind, n), name)
                if c:
                    out.append(f"{FOLDERS[kind]}/{n}.yaml ({c})")
        c, _ = self._point_refs(self.read("panels"), name)
        if c:
            out.append(f"panels.yaml ({c})")
        return out

    # ------------------------------------------------------------------ v7 head exclusion zones

    def _zone_heads(self, data: dict[str, Any], head: str, scope: str) -> list[str]:
        """The head, or (scope "type") every moving head in the rig of the same fixture type, or (v10 "all")
        every moving head in the rig."""
        from .fixtures import load_patch

        if scope not in ("head", "type", "all"):
            raise StoreError("zone scope: head, type or all")
        patch = load_patch(self.root / "fixtures.yaml")
        if head not in patch.fixtures:
            raise StoreError(f"no light {head!r}")
        if scope == "head":
            return [head]
        present = data.get("fixtures") or ["all"]
        ids = list(patch.fixtures) if "all" in present else [f for f in patch.fixtures if f in present
                                                              or any(g in patch.fixtures[f].groups for g in present)]
        if scope == "all":
            return [f for f in ids if patch.fixtures[f].type.has("pan") and not patch.fixtures[f].type.colour_only]
        return [f for f in ids if patch.fixtures[f].type.key == patch.fixtures[head].type.key]

    def set_head_zones(self, rig: str, zones: Any, note: str = "") -> str:
        """v10 (the zone editor's auto-save and its undo): replace the zone lists of the heads given,
        {head: [zone, ...]}; an empty list removes a head's zones. Heads not given keep theirs. Checked by
        loading the rig (moving heads only, values in range, scoped copies agree)."""
        from .zones import parse_zone

        if not isinstance(zones, dict) or not zones:
            raise StoreError("zones: {head: [zone, ...]}")
        data = self.read("rig", rig)
        cur = dict(data.get("head_zones") or {})
        for h, zs in zones.items():
            if not isinstance(zs, list):
                raise StoreError(f"zones {h}: a list of zones")
            parsed = [parse_zone(z, f"zone on {h} #{i + 1}").to_dict() for i, z in enumerate(zs)]
            if parsed:
                cur[str(h)] = parsed
            else:
                cur.pop(str(h), None)
        if cur:
            data["head_zones"] = cur
        else:
            data.pop("head_zones", None)
        p = self.path("rig", rig)
        return self.apply({p: self.text_for(p, data)}, note or f"exclusion zones on {', '.join(map(str, zones))}, rig {rig}")

    def put_head_zone(self, rig: str, head: str, zone: dict[str, Any], scope: str = "head",
                      old_name: str | None = None) -> str:
        """Add or replace an exclusion zone (by name; old_name renames) on a head, or on every head of its
        type. Checked by loading the rig (moving heads only, values in range)."""
        from .zones import parse_zone

        z = parse_zone(zone, f"zone on {head}")  # a readable error before the folder check
        data = self.read("rig", rig)
        zones = data.get("head_zones") or {}
        data["head_zones"] = zones
        for h in self._zone_heads(data, head, scope):
            keep = [x for x in zones.get(h) or [] if isinstance(x, dict) and x.get("name") not in (z.name, old_name)]
            zones[h] = [*keep, z.to_dict()]
        p = self.path("rig", rig)
        where = {"type": f"every {head}-type head", "all": "every head"}.get(scope, head)
        return self.apply({p: self.text_for(p, data)}, f"exclusion zone {z.name} on {where}, rig {rig}")

    def put_head_limits(self, rig: str, head: str, pan: Any = None, tilt: Any = None) -> str:
        """v8: a moving head's pan / tilt limits in % ([lo, hi]; an axis left out keeps its limits). Full range
        on both axes removes the entry. Checked by loading the rig (rule 8 enforces them at output)."""
        from .fixtures import load_patch

        patch = load_patch(self.root / "fixtures.yaml")
        fx = patch.fixtures.get(head)
        if fx is None or not fx.type.has("pan") or fx.type.colour_only:
            raise StoreError(f"{head!r} isn't a moving head (limits are for heads that pan and tilt)")
        data = self.read("rig", rig)
        limits = dict(data.get("head_limits") or {})
        cur = dict(limits.get(head) or {})
        for axis, v in (("pan", pan), ("tilt", tilt)):
            if v is None:
                continue
            if not isinstance(v, (list, tuple)) or len(v) != 2:
                raise StoreError(f"head limits {head} {axis}: [min, max] in %")
            try:
                lo, hi = float(v[0]), float(v[1])
            except (TypeError, ValueError) as e:
                raise StoreError(f"head limits {head} {axis}: [min, max] in %") from e
            if not 0 <= lo < hi <= 100:
                raise StoreError(f"head limits {head} {axis}: min below max, both 0-100 %")
            cur[axis] = [round(lo, 2), round(hi, 2)]
        if all(cur.get(a, [0, 100]) in ([0, 100], [0.0, 100.0]) for a in ("pan", "tilt")):
            limits.pop(head, None)
        else:
            limits[head] = cur
        if limits:
            data["head_limits"] = limits
        else:
            data.pop("head_limits", None)
        p = self.path("rig", rig)
        return self.apply({p: self.text_for(p, data)}, f"head limits {head}, rig {rig}")

    def delete_head_zone(self, rig: str, head: str, name: str, scope: str = "head") -> str:
        data = self.read("rig", rig)
        zones = data.get("head_zones") or {}
        found = False
        for h in self._zone_heads(data, head, scope):
            before = zones.get(h) or []
            after = [x for x in before if not (isinstance(x, dict) and x.get("name") == name)]
            found |= len(after) != len(before)
            if after:
                zones[h] = after
            else:
                zones.pop(h, None)
        if not found:
            raise StoreError(f"no exclusion zone {name!r} on {head}")
        if zones:
            data["head_zones"] = zones
        else:
            data.pop("head_zones", None)
        p = self.path("rig", rig)
        return self.apply({p: self.text_for(p, data)}, f"delete exclusion zone {name} ({head}), rig {rig}")

    # ------------------------------------------------------------------ v26 B3: show-wide points and zones (points.yaml)

    def points_doc(self) -> dict[str, Any]:
        """points.yaml as data ({} when the show has none yet)."""
        d = self.read("points")
        return d if isinstance(d, dict) else {}

    def _points_change(self, doc: dict[str, Any]) -> dict[Path, str | None]:
        doc = {k: v for k, v in doc.items() if v not in (None, {}, [])}
        p = self.path("points", "")
        return {p: self.text_for(p, doc)}

    def shared_point_places(self, doc: dict[str, Any] | None = None) -> list[list[str]]:
        """G10 (#100): groups of show-wide points sitting on one place (within 1 cm)."""
        pts = (self.points_doc() if doc is None else doc).get("points") or {}
        placed = {n: (float(v["x"]), float(v["y"]), float(v.get("z") or 0.0)) for n, v in pts.items()
                  if isinstance(v, dict) and v.get("x") is not None and v.get("y") is not None}
        groups: list[list[str]] = []
        seen: set[str] = set()
        for n, at in sorted(placed.items()):
            if n in seen:
                continue
            same = [o for o, b in sorted(placed.items()) if max(abs(a - c) for a, c in zip(at, b)) < 0.01]
            if len(same) > 1:
                groups.append(same)
                seen.update(same)
        return groups

    def point_places_backup(self) -> dict[str, Any] | None:
        """G10 (#100): for each point now sharing a place, its place in the newest backup of points.yaml where it was
        somewhere else (and not sharing there); in each group the point that got there first keeps it. {id (the oldest
        backup used), ids {point: backup}, points {name: [x, y, z]}}; None when nothing is shared or nothing to put
        back."""
        groups = self.shared_point_places()
        if not groups:
            return None
        now = self.points_doc().get("points") or {}
        todo = {n for g in groups for n in g}
        found: dict[str, list[float]] = {}
        ids: dict[str, str] = {}
        for d in sorted((self.root / BACKUPS).glob("*"), reverse=True):
            f = d / "points.yaml"
            if not todo or not f.exists():
                continue
            try:
                doc = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
            except yaml.YAMLError:
                continue
            pts = (doc.get("points") or {}) if isinstance(doc, dict) else {}
            shared_then = {n for g in self.shared_point_places({"points": pts}) for n in g}
            for n in sorted(todo):
                v = pts.get(n)
                if not isinstance(v, dict) or v.get("x") is None or v.get("y") is None or n in shared_then:
                    continue
                at = [float(v["x"]), float(v["y"]), float(v.get("z") or 0.0)]
                if max(abs(a - float(now[n].get(k) or 0.0)) for a, k in zip(at, "xyz")) < 0.01:
                    continue
                found[n], ids[n] = at, d.name
                todo.discard(n)
        for g in groups:  # the point that reached the spot first is its real owner (the kit for the kit's place)
            came = [n for n in g if n in ids]
            first = min(came, key=lambda n: ids[n]) if len(came) == len(g) else None
            if first is not None:
                found.pop(first)
                ids.pop(first)
        if not found:
            return None
        oldest = min(ids.values())
        note_f = self.root / BACKUPS / oldest / "NOTE.txt"
        return {"id": oldest, "ids": ids, "points": found,
                "note": note_f.read_text(encoding="utf-8").strip() if note_f.exists() else ""}

    def restore_point_places(self, backup_id: str | None = None) -> str:
        """G10 (#100): put back the places of the points now sharing one, from backup `backup_id` (default: the newest
        where they were apart). Only x / y / z of those points change; everything else stays (backed up first)."""
        offer = self.point_places_backup()
        if backup_id and (offer is None or offer["id"] != backup_id):
            f = self._backup_dir(backup_id) / "points.yaml"
            if not f.exists():
                raise StoreError(f"no points.yaml in backup {backup_id}")
            pts = (yaml.safe_load(f.read_text(encoding="utf-8")) or {}).get("points") or {}
            shared = [n for g in self.shared_point_places() for n in g]
            offer = {"id": backup_id, "points": {n: [pts[n]["x"], pts[n]["y"], pts[n].get("z") or 0.0] for n in shared
                                                  if isinstance(pts.get(n), dict) and pts[n].get("x") is not None}}
        if not offer or not offer["points"]:
            raise StoreError("no points share a place, or no backup has them apart")
        doc = self.points_doc()
        cur = dict(doc.get("points") or {})
        for n, at in offer["points"].items():
            if n in cur:
                cur[n] = {**cur[n], "x": round(float(at[0]), 3), "y": round(float(at[1]), 3), "z": round(float(at[2]), 3)}
        doc["points"] = cur
        return self._commit(self._points_change(doc),
                            f"point places restored from backup {offer['id']}: {', '.join(sorted(offer['points']))}")

    def put_point(self, rig: str, name: str, value: dict[str, Any], merge: bool = False) -> str:
        """Add or replace show-wide point `name` (points.yaml; every rig uses it). `value` takes the v26 keys (name,
        x, y, z, tags, fine, fallback) or the v3 / v9 ones (description, at, heads -> fallback). merge=True keeps
        what isn't in `value` (store the heads just aimed). A legacy rig point of the same name moves into the show
        file. A head outside rig `rig`'s head limits is refused (rule 8)."""
        from .fixtures import load_patch
        from .rig import parse_rig
        from .showpoints import parse_point

        self._check_name(name)
        if not isinstance(value, dict):
            raise StoreError("a point is {name, x, y, z, tags, fine, fallback: {head: {pan, tilt}}}")
        value = dict(value)
        unplace = "at" in value and value["at"] is None  # G10 (#100): only an explicit `at: null` takes a place away
        if "at" in value:
            at = value.pop("at")
            if at is not None:
                if not isinstance(at, (list, tuple)) or len(at) not in (2, 3):
                    raise StoreError(f"point {name} at: [x, y, z] in metres")
                value.update(x=at[0], y=at[1], z=at[2] if len(at) > 2 else 0.0)
        if "description" in value:
            value.setdefault("name", value.pop("description"))
        if "heads" in value:
            value["fallback"] = value.pop("heads")
        words = value.pop("stage", None)  # v3 word places: the point has metres now (converted below if it has none)
        doc = self.points_doc()
        pts = dict(doc.get("points") or {})
        changes: dict[Path, str | None] = {}
        old = dict(pts.get(name) or {})
        if not old:  # a legacy rig point being edited moves into the show file (this rig's copy first)
            for r in sorted(self.names("rig"), key=lambda n: n != rig):
                data = self.read("rig", r)
                legacy = (data.get("positions") or {}).get(name)
                if legacy is None:
                    continue
                if not old:  # v26.1: a short name from the id; the description is kept as the note
                    from .showpoints import short_title

                    desc = str(legacy.get("description") or "").strip()
                    old = {"name": short_title(name), "tags": legacy.get("tags") or [],
                           "fallback": dict(legacy.get("heads") or {})}
                    if desc and desc != old["name"]:
                        old["note"] = desc
                    if legacy.get("at") is not None:
                        old.update(x=legacy["at"][0], y=legacy["at"][1], z=legacy["at"][2])
                else:  # another rig's angles fill the heads this one lacks
                    old["fallback"] = {**(legacy.get("heads") or {}), **old["fallback"]}
                data["positions"] = {k: v for k, v in data["positions"].items() if k != name}
                if not data["positions"]:
                    data.pop("positions")
                rp = self.path("rig", r)
                changes[rp] = self.text_for(rp, data)
        if merge:
            new = {**old, **{k: v for k, v in value.items() if k not in ("fine", "fallback")}}
            for k in ("fine", "fallback"):
                if k in value or k in old:
                    new[k] = {**(old.get(k) or {}), **(value.get(k) or {})}
        else:
            new = value
            if not unplace and not any(k in value for k in ("x", "y", "z")):  # G10 (#100): a save without a place
                new.update({k: old[k] for k in ("x", "y", "z") if k in old})  # keeps the one it had
        if isinstance(words, dict) and words and "x" not in new and "x" not in old and rig in self.names("rig"):
            from .fixtures import load_patch as _lp
            from .migrate import WORD_X, WORD_Y, WORD_Z
            from .place3d import stage_size

            try:
                rg0 = parse_rig(self.read("rig", rig), _lp(self.root / "fixtures.yaml"))
                st = stage_size(rg0)
                ceil = float((rg0.room or {}).get("ceiling") or 3.0)
            except (ConfigError, KeyError, TypeError, ValueError):
                st, ceil = {"width": 6.0, "depth": 4.0}, 3.0
            zw = words.get("z", "floor")
            new.update(x=WORD_X.get(words.get("x", "centre"), 0.0) * st["width"],
                       y=WORD_Y.get(words.get("y", "middle"), 0.5) * st["depth"],
                       z=ceil if zw == "ceiling" else WORD_Z.get(zw, 0.0))
        for k in ("fine", "fallback"):
            if k in new:
                new[k] = {f: {"pan": round(float(v["pan"]), 5), "tilt": round(float(v["tilt"]), 5)}
                          for f, v in (new.get(k) or {}).items() if isinstance(v, dict) and "pan" in v and "tilt" in v}
        for k in ("x", "y", "z"):
            if k in new and new[k] is not None:
                new[k] = round(float(new[k]), 3)
        for k in ("name", "tags", "fine", "fallback", "note"):
            if new.get(k) in (None, "", [], {}):
                new.pop(k, None)
        new.setdefault("name", name)
        patch = load_patch(self.root / "fixtures.yaml")
        try:
            parse_point(name, new, patch)
        except ConfigError as e:
            raise StoreError(str(e)) from None
        pts[name] = new
        doc["points"] = pts
        if rig in self.names("rig"):
            rg = parse_rig(self.read("rig", rig), patch)
            from .showpoints import apply_to_rig, parse_doc

            apply_to_rig(rg, parse_doc(doc, patch))
            bad = [w for w in rg.point_problems() if w.startswith(f"point {name}:")
                   and any(f" {f} is outside" in w for f in (value.get("fallback") or {}))]
            if bad:
                raise StoreError(f"can't store inside the head limits' no-go zone (rule 8): {'; '.join(bad)}")
        changes.update(self._points_change(doc))
        return self.apply(changes, f"point {name} (show-wide)")

    def add_points(self, points: dict[str, dict[str, Any]]) -> tuple[str | None, list[str]]:
        """v26 B3: add show-wide points whose ids aren't taken (the Starter set), in one change. (backup, added)."""
        doc = self.points_doc()
        pts = dict(doc.get("points") or {})
        legacy = {k for r in self.names("rig") for k in (self.read("rig", r).get("positions") or {})}
        added = [k for k in points if k not in pts and k not in legacy]
        if not added:
            return None, []
        for k in added:
            pts[k] = points[k]
        doc["points"] = pts
        return self.apply(self._points_change(doc), f"starter points: {', '.join(added)}"), added

    def delete_point(self, rig: str, name: str) -> str:
        """Delete a point: the show-wide one and any legacy rig copy (refused while a scene, look, show or panel uses
        it)."""
        doc = self.points_doc()
        pts = dict(doc.get("points") or {})
        changes: dict[Path, str | None] = {}
        found = name in pts
        for r in self.names("rig"):
            data = self.read("rig", r)
            if name in (data.get("positions") or {}):
                found = True
                data["positions"] = {k: v for k, v in data["positions"].items() if k != name}
                if not data["positions"]:
                    data.pop("positions")
                rp = self.path("rig", r)
                changes[rp] = self.text_for(rp, data)
        if not found:
            raise StoreError(f"no point {name!r}")
        users = self.point_users(name)
        if users:
            raise StoreError(f"point {name} is still used: {', '.join(users)}")
        if name in pts:
            del pts[name]
            doc["points"] = pts
            changes.update(self._points_change(doc))
        return self.apply(changes, f"delete point {name}")

    def rename_point(self, old: str, new: str) -> str:
        """Rename a point (show-wide and legacy rig copies) and every scene, look, show and Override panel that
        names it."""
        self._check_name(new)
        changes: dict[Path, str | None] = {}
        doc = self.points_doc()
        pts = dict(doc.get("points") or {})
        found = old in pts
        if found:
            if new in pts:
                raise StoreError(f"there's already a point {new!r}")
            doc["points"] = {(new if k == old else k): v for k, v in pts.items()}
            changes.update(self._points_change(doc))
        for r in self.names("rig"):
            data = self.read("rig", r)
            points = data.get("positions") or {}
            if old in points:
                if new in points or new in pts:
                    raise StoreError(f"rig {r} already has a point {new!r}")
                data["positions"] = {(new if k == old else k): v for k, v in points.items()}
                p = self.path("rig", r)
                changes[p] = self.text_for(p, data)
                found = True
        if not found:
            raise StoreError(f"no point {old!r}")
        for kind in ("scene", "look", "show"):
            for n in self.names(kind):
                c, d = self._point_refs(self.read(kind, n), old, new)
                if c:
                    p = self.path(kind, n)
                    changes[p] = self.text_for(p, d)
        c, d = self._point_refs(self.read("panels"), old, new)
        if c:
            p = self.root / "panels.yaml"
            changes[p] = self.text_for(p, d)
        return self.apply(changes, f"rename point {old} -> {new}")

    def put_zone(self, zone: dict[str, Any], old_name: str | None = None) -> str:
        """Add or replace a show-wide zone by name (`old_name` renames); a legacy rig zone of either name goes."""
        from .showpoints import zone_doc
        from .stagecal import parse_room_zones

        try:
            box = parse_room_zones([dict(zone)])[0]
        except ConfigError as e:
            raise StoreError(str(e)) from None
        names = {box.name, str(old_name or box.name)}
        doc = self.points_doc()
        zones = [z for z in doc.get("zones") or [] if isinstance(z, dict) and z.get("name") not in names]
        doc["zones"] = [*zones, zone_doc(box)]
        changes = self._legacy_zones_out(names)
        changes.update(self._points_change(doc))
        return self.apply(changes, f"zone {box.name}")

    def set_zones(self, zones: Any, note: str = "") -> str:
        """The whole list of show-wide zones (the v10 zone editor's auto-save); legacy rig zones go."""
        from .showpoints import zone_doc
        from .stagecal import parse_room_zones

        if not isinstance(zones, list):
            raise StoreError("zones: a list of room zones")
        try:
            boxes = parse_room_zones(zones)
        except ConfigError as e:
            raise StoreError(str(e)) from None
        doc = self.points_doc()
        doc["zones"] = [zone_doc(b) for b in boxes]
        changes = self._legacy_zones_out(None)
        changes.update(self._points_change(doc))
        return self.apply(changes, note or "zones")

    def delete_zone(self, name: str) -> str:
        doc = self.points_doc()
        zones = [z for z in doc.get("zones") or [] if isinstance(z, dict)]
        keep = [z for z in zones if z.get("name") != name]
        changes = self._legacy_zones_out({name})
        if len(keep) == len(zones) and not changes:
            raise StoreError(f"no zone {name!r}")
        doc["zones"] = keep
        changes.update(self._points_change(doc))
        return self.apply(changes, f"delete zone {name}")

    def _legacy_zones_out(self, names: set[str] | None) -> dict[Path, str | None]:
        """Rig files with their legacy `room_zones:` of these names (None: all) taken out."""
        out: dict[Path, str | None] = {}
        for r in self.names("rig"):
            data = self.read("rig", r)
            zs = data.get("room_zones") or []
            keep = [z for z in zs if names is not None and not (isinstance(z, dict) and z.get("name") in names)]
            if len(keep) != len(zs):
                if keep:
                    data["room_zones"] = keep
                else:
                    data.pop("room_zones", None)
                rp = self.path("rig", r)
                out[rp] = self.text_for(rp, data)
        return out

    def set_safe_park(self, on: bool) -> str:
        doc = self.points_doc()
        doc["safe_park"] = bool(on)
        return self.apply(self._points_change(doc), f"safe park {'on' if on else 'off'}")

    @contextmanager
    def recovery(self) -> Iterator[None]:
        """Mid-gig recovery (v4): swapping a missing interface for a plugged-in one is allowed under gig
        lock. Only the gig lock is lifted, for this thread and this change; any other reason a write is
        refused (the show file open elsewhere) still applies."""
        self._local.recovering = True
        try:
            yield
        finally:
            self._local.recovering = False

    def _guard(self) -> None:
        why = self._locked()  # True (gig lock) or a reason, e.g. the show file is open elsewhere
        if why is True and getattr(self._local, "recovering", False):
            return
        if why:
            raise LockedError(why if isinstance(why, str) else "gig lock is on: show files can't be changed")

    def _stage(self, name: str, t0: float) -> float:
        now = time.perf_counter()
        self._stages[name] = self._stages.get(name, 0.0) + (now - t0) * 1000
        log.debug("store %s: %.1f ms", name, (now - t0) * 1000)
        return now

    def _validate(self, changes: dict[Path, str | None]) -> None:
        """Check the folder as it would be after the changes. Raises with every problem.

        v24 (#73): a change to inputs.yaml / midi_seen.yaml / MIDI maps only is checked against what it touches
        (showfiles.check_light); anything else is applied to a scratch copy and the whole folder is checked."""
        t0 = time.perf_counter()
        try:
            quick = check_light(self.root, {p.relative_to(self.root).as_posix(): t for p, t in changes.items()})
        except (ConfigError, OSError, ValueError):
            quick = None
        if quick is not None:
            self._stage("check", t0)
            problems = [p for p in quick if not p.startswith("warning")]
            if problems:
                raise StoreError("rejected: " + "; ".join(problems))
            return
        with tempfile.TemporaryDirectory() as tmp:
            scratch = Path(tmp) / "shows"
            shutil.copytree(self.root, scratch, ignore=shutil.ignore_patterns(BACKUPS, ".state.json", TEMP_PATTERN))
            for path, text in changes.items():
                target = scratch / path.relative_to(self.root)
                if text is None:
                    target.unlink(missing_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(text, encoding="utf-8")
            from .scenes import NOT_IN_PATCH, unknown_message

            t0 = self._stage("copy", t0)
            found = check_all(scratch)
            self._stage("check", t0)
            # v23 A2: an old scene naming a light no longer in the patch loads (skipped with a warning), but a scene
            # being saved must name real lights
            saving = {p.stem for p, t in changes.items() if t is not None and p.parent.name == "scenes"}
            problems = [p if not p.startswith("warning") else f"scenes/{p.split(' ', 2)[1]}.yaml: {unknown_message(p)}"
                        for p in found if not p.startswith("warning")
                        or (NOT_IN_PATCH in p and p.split(" ", 2)[1] in saving)]
            if problems:
                raise StoreError("rejected: " + "; ".join(problems))

    def _commit(self, changes: dict[Path, str | None], note: str) -> str:
        t0 = time.perf_counter()
        stamp = time.strftime("%Y-%m-%d_%H%M%S")
        bdir = self.root / BACKUPS / stamp
        n = 0
        while bdir.exists():  # two writes in the same second
            n += 1
            bdir = self.root / BACKUPS / f"{stamp}-{n}"
        for path in changes:
            if path.exists():
                dest = bdir / path.relative_to(self.root)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, dest)
        bdir.mkdir(parents=True, exist_ok=True)
        (bdir / "NOTE.txt").write_text(note + "\n", encoding="utf-8")
        t0 = self._stage("backup", t0)
        for path, text in changes.items():
            if text is None:
                path.unlink(missing_ok=True)
            else:
                write_atomic(path, text, newline="")  # as given: no \r\n added on Windows; retried if held
        t0 = self._stage("write", t0)
        if self.after_commit is not None:
            try:
                self.after_commit()
            except Exception:  # the change is made; the owner reports the failed save (e.g. a .dms)
                log.exception("after-save step failed")
            self._stage("after", t0)
        return bdir.name

    @contextmanager
    def _timed(self, note: str) -> Iterator[None]:
        """v24 (#73): time a save by stage; kept in `timings` (Monitor › Fault find shows the slow ones)."""
        self._stages = {}
        t0 = time.perf_counter()
        try:
            yield
        finally:
            total = (time.perf_counter() - t0) * 1000
            self.timings.append({"at": time.time(), "note": note, "ms": round(total, 1),
                                 "stages": {k: round(v, 1) for k, v in self._stages.items()}})
            log.debug("store save %r: %.1f ms %s", note, total, self._stages)

    def apply(self, changes: dict[Path, str | None], note: str) -> str:
        """Validate then write. Returns the backup id."""
        with self._lock, self._timed(note):
            self._guard()
            self._validate(changes)
            before = {p: self._text(p) for p in changes}
            bid = self._commit(changes, note)
            self.undo_stack.append(Change(self._next_id, note, getattr(self._actor, "who", None) or "ui",
                                          time.time(), before, dict(changes)))
            self._next_id += 1
            self.redo_stack.clear()
            return bid

    # ------------------------------------------------------------------ undo / redo

    @staticmethod
    def _text(p: Path) -> str | None:
        return p.read_bytes().decode("utf-8") if p.exists() else None  # exact, line endings too

    def _unchanged(self, files: dict[Path, str | None]) -> None:
        moved = [str(p.relative_to(self.root)) for p, text in files.items() if self._text(p) != text]
        if moved:
            raise StoreError(f"{', '.join(moved)} changed since (another edit); put it back from the backups instead")

    def history(self) -> dict[str, list[dict[str, Any]]]:
        with self._lock:  # apply / undo / redo change the stacks on other threads
            return {"undo": [c.info(self.root) for c in reversed(self.undo_stack)],
                    "redo": [c.info(self.root) for c in reversed(self.redo_stack)]}

    def undo(self, who: str | None = None) -> dict[str, Any]:
        """Undo the last change (or `who`'s last change). Returns what was undone."""
        with self._lock:
            self._guard()
            mine = [c for c in self.undo_stack if who is None or c.who == who]
            if not mine:
                raise StoreError("nothing to undo" if who is None else f"no change by {who} to undo")
            c = mine[-1]
            self._unchanged(c.after)
            self._validate(c.before)
            self._commit(c.before, f"undo: {c.note}")
            self.undo_stack.remove(c)
            self.redo_stack.append(c)
            return c.info(self.root)

    def redo(self) -> dict[str, Any]:
        with self._lock:
            self._guard()
            if not self.redo_stack:
                raise StoreError("nothing to redo")
            c = self.redo_stack[-1]
            self._unchanged(c.before)
            self._validate(c.after)
            self._commit(c.after, f"redo: {c.note}")
            self.redo_stack.pop()
            self.undo_stack.append(c)
            return c.info(self.root)

    def edit(self) -> threading.RLock:
        """Hold across a read and the put that follows, so two quick edits to one file can't undo each other
        (v12: the web server handles requests on parallel threads)."""
        return self._lock

    def put(self, kind: str, name: str, data: Any, note: str = "") -> str:
        if isinstance(data, str):
            try:
                data = yaml.safe_load(data)
            except yaml.YAMLError as e:
                raise StoreError(f"not valid YAML: {e}") from e
        if not isinstance(data, dict):
            raise StoreError(f"{kind} must be a mapping")
        p = self.path(kind, name) if kind != "panels" else self.root / "panels.yaml"
        return self.apply({p: self.text_for(p, data)}, note or f"put {kind} {name}".strip())

    def delete(self, kind: str, name: str) -> str:
        p = self.path(kind, name)
        if not p.exists():
            raise StoreError(f"no {kind} {name!r}")
        if kind == "rig" and len(self.names("rig")) == 1:
            raise StoreError("can't delete the only rig")
        return self.apply({p: None}, f"delete {kind} {name}")  # references are caught by validation

    def rename(self, kind: str, old: str, new: str) -> str:
        """v15: rename a file kind (e.g. a rig) in one checked, backed-up change: the new file and the old gone."""
        if not NAME.match(new):
            raise StoreError("names use lower case letters, digits, _ or -")
        src, dst = self.path(kind, old), self.path(kind, new)
        if not src.exists():
            raise StoreError(f"no {kind} {old!r}")
        if dst.exists():
            raise StoreError(f"{kind} {new!r} already exists")
        return self.apply({dst: src.read_text(encoding="utf-8"), src: None}, f"rename {kind} {old} -> {new}")

    def duplicate(self, kind: str, src: str, dst: str) -> str:
        if self.path(kind, dst).exists():
            raise StoreError(f"{kind} {dst!r} already exists")
        data = self.read(kind, src)
        if "name" in data:
            data["name"] = f"{data['name']} (copy)"
        return self.put(kind, dst, data, f"duplicate {kind} {src} -> {dst}")

    # palettes and fixtures are single files with named entries

    def put_entry(self, kind: str, section: str, name: str, value: Any) -> str:
        """kind 'palettes' (section colours/positions/gobos) or 'fixtures' (section types)."""
        sections = {"palettes": ("colours", "positions", "gobos", "palettes"), "fixtures": ("types",)}
        if section not in sections.get(kind, ()):
            raise StoreError(f"{kind} sections: {sections.get(kind)}")
        self._check_name(name)
        with self._lock:
            return self._put_entry(kind, section, name, value)

    def _put_entry(self, kind: str, section: str, name: str, value: Any) -> str:
        data = self.read(kind)
        data.setdefault(section, {})
        if value is None:
            if name not in (data[section] or {}):
                raise StoreError(f"no {section} entry {name!r}")
            if kind == "palettes" and section in ("colours", "palettes"):
                users = self.colour_users(name) if section == "colours" else self.palette_users(name)
                if users:
                    raise StoreError(f"{section[:-1]} {name} is still used: {', '.join(users)}")
            del data[section][name]
        else:
            data[section][name] = value
        p = self.path(kind, "")
        return self.apply({p: self.text_for(p, data)}, f"{'delete' if value is None else 'put'} {kind} {section}.{name}")

    def put_fixture(self, entry: dict) -> str:
        """Add or replace one patched fixture (by id) in fixtures.yaml."""
        if not isinstance(entry, dict) or "id" not in entry:
            raise StoreError("fixture needs an id")
        data = self.read("fixtures")
        fx = list(data.get("fixtures") or [])
        at = next((i for i, f in enumerate(fx) if f.get("id") == entry["id"]), None)
        # v23 A2: a key the patch doesn't read was written and silently ignored (e.g. colour_only, a type setting);
        # keys an existing entry already has are kept as they are
        bad = set(entry) - PATCH_KEYS - (set(fx[at]) if at is not None else set())
        if bad:
            hint = " (colour_only is set on the fixture type: save_fixture_type)" if "colour_only" in bad else ""
            raise StoreError(f"fixture {entry['id']}: unknown keys {sorted(bad)}; a patched fixture takes "
                             f"{', '.join(sorted(PATCH_KEYS))}{hint}")
        if at is None:
            fx.append(entry)
        else:
            fx[at] = entry  # replace in place: the patch keeps its order (and the file its layout)
        data["fixtures"] = fx
        p = self.path("fixtures", "")
        return self.apply({p: self.text_for(p, data)}, f"put fixture {entry['id']}")

    def put_patch(self, fixtures: Any) -> str:
        """Replace the whole patch list (Fixtures page: addresses, universes, groups, sub-masters)."""
        if not isinstance(fixtures, list) or not all(isinstance(f, dict) and f.get("id") for f in fixtures):
            raise StoreError("the patch is a list of fixtures, each with an id")
        data = self.read("fixtures")
        data["fixtures"] = fixtures
        p = self.path("fixtures", "")
        return self.apply({p: self.text_for(p, data)}, f"patch: {len(fixtures)} fixtures")

    def remove_fixture(self, fid: str, notes: list[str] | None = None) -> str:
        """Take a fixture out of the patch and every rig in one change: layout, head limits, fixture lists and (v23
        A2) everything else a rig keys by fixture - head points, 3D place, calibration, mount, head zones, auto
        classes / exclude, drum exclude and the profile's MASTER exemptions; (v26 A1) and out of every MIDI map
        entry's fixtures (an entry left empty goes; `notes` gets what was removed). Scenes that still name it load
        with the layer skipping it (a warning); looks that name it directly refuse the change."""
        notes = [] if notes is None else notes
        data = self.read("fixtures")
        fx = [f for f in data.get("fixtures") or [] if f.get("id") != fid]
        if len(fx) == len(data.get("fixtures") or []):
            raise StoreError(f"no fixture {fid!r}")
        data["fixtures"] = fx
        p = self.path("fixtures", "")
        changes: dict[Path, str | None] = {p: self.text_for(p, data)}
        for name in self.names("rig"):
            rig = self.read("rig", name)
            touched = False
            for key in ("layout", "head_limits"):
                if isinstance(rig.get(key), dict) and fid in rig[key]:
                    del rig[key][fid]
                    touched = True
            if isinstance(rig.get("fixtures"), list) and fid in rig["fixtures"]:
                rig["fixtures"] = [x for x in rig["fixtures"] if x != fid]
                touched = True
            touched = _drop_fixture(rig, fid) or touched
            if touched:
                rp = self.path("rig", name)
                changes[rp] = self.text_for(rp, rig)
        changes.update(self._midi_without(fid, notes))
        return self.apply(changes, f"remove fixture {fid}")

    def remove_fixture_report(self, fid: str) -> tuple[str, list[str]]:
        """v26 A1 (#85): remove_fixture, with what came out of the MIDI maps (for the UI / Claude)."""
        notes: list[str] = []
        return self.remove_fixture(fid, notes), notes

    def _midi_without(self, fid: str, notes: list[str]) -> dict[Path, str | None]:
        """v26 A1 (#85): every MIDI map entry's `fixtures:` list without `fid` (and its pixel selections, `bar_1:px3`);
        an entry left with no fixtures goes. Named and raw (unnamed) entries alike."""
        from .midi.map import where_of

        out: dict[Path, str | None] = {}
        for name in self.names("midi"):
            data = self.read("midi", name)
            maps = data.get("mappings")
            if not isinstance(maps, list):
                continue
            keep: list[Any] = []
            touched = False
            for m in maps:
                fx = m.get("fixtures") if isinstance(m, dict) else None
                if isinstance(fx, str):
                    fx = [fx]
                if not isinstance(fx, list) or not any(str(x).partition(":")[0] == fid for x in fx):
                    keep.append(m)
                    continue
                touched = True
                left = [x for x in fx if str(x).partition(":")[0] != fid]
                where = _entry_text(m, where_of)
                if left:
                    m["fixtures"] = left
                    keep.append(m)
                    notes.append(f"midi/{name}.yaml {where}: {fid} taken out of {m.get('action', 'flash')}")
                else:
                    notes.append(f"midi/{name}.yaml {where}: {m.get('action', 'flash')} entry removed (it only had {fid})")
            if touched:
                data["mappings"] = keep
                mp = self.path("midi", name)
                out[mp] = self.text_for(mp, data)
        ip = self.path("inputs", "")  # drum kit pads' flashes (inputs.yaml kits) name fixtures the same way
        if ip.exists():
            data = self.read("inputs")
            touched = False
            for kid, kit in (data.get("kits") or {}).items():
                for pid, piece in ((kit or {}).get("pieces") or {}).items():
                    for zid, z in ((piece or {}).get("zones") or {}).items():
                        fl = (z or {}).get("flash")
                        fx = fl.get("fixtures") if isinstance(fl, dict) else None
                        fx = [fx] if isinstance(fx, str) else fx
                        if not isinstance(fx, list) or not any(str(x).partition(":")[0] == fid for x in fx):
                            continue
                        touched = True
                        left = [x for x in fx if str(x).partition(":")[0] != fid]
                        where = f"kit {kid} {pid} {zid}"
                        if left and isinstance(fl, dict):
                            fl["fixtures"] = left
                            notes.append(f"inputs.yaml {where}: {fid} taken out of its flash")
                        else:
                            del z["flash"]
                            notes.append(f"inputs.yaml {where}: flash removed (it only had {fid})")
            if touched:
                out[ip] = self.text_for(ip, data)
        return out

    # ------------------------------------------------------------------ v26 A1: raw (unnamed) MIDI map entries

    @staticmethod
    def _raw_key(m: Any) -> tuple[str, int, int, str] | None:
        """A raw entry's message: (type, channel, number, port) or ("osc", 0, 0, address); None for named entries."""
        if not isinstance(m, dict) or "input" in m:
            return None
        t = m.get("type")
        if t == "osc":
            return ("osc", 0, 0, str(m.get("address", "")))
        if t in ("note", "program_change", "control_change"):
            try:
                return (str(t), int(m["channel"]), int(m["number"]), str(m.get("port") or "").lower())
            except (KeyError, TypeError, ValueError):
                return None
        return None

    @staticmethod
    def raw_key_of(key: dict[str, Any]) -> tuple[str, int, int, str]:
        """The key the UI / Claude sends ({type, channel, number, port} or {type: osc, address})."""
        t = str(key.get("type", ""))
        if t == "osc":
            return ("osc", 0, 0, str(key.get("address", "")))
        try:
            return (t, int(key.get("channel", 0)), int(key.get("number", 0)), str(key.get("port") or "").lower())
        except (TypeError, ValueError) as e:
            raise StoreError("a raw mapping is named by type, channel and number (or an OSC address)") from e

    def raw_mappings(self, map_name: str) -> list[dict[str, Any]]:
        """The map's raw entries (as in the file)."""
        return [dict(m) for m in self.read("midi", map_name).get("mappings") or [] if self._raw_key(m) is not None]

    def edit_raw_mapping(self, map_name: str, action: str, key: dict[str, Any], fixtures: Any = None) -> tuple[str, str]:
        """v26 A1 (#85): delete a raw entry, set a raw flash's fixtures, or convert it to a named input (inputs.yaml
        gets the input when no input is already exactly that message; the entry then names it). Converting refuses
        when the input already does the same thing (a map entry or the active kit's flash): delete the duplicate.
        Returns (backup id, what was done)."""
        from .midi.map import parse_map, where_of
        from .midi.named import parse_inputs
        from .migrate import mappings_to_inputs

        if action not in ("delete", "fixtures", "convert"):
            raise StoreError("raw mapping action must be delete, fixtures or convert")
        want = self.raw_key_of(key)
        data = self.read("midi", map_name)
        maps = list(data.get("mappings") or [])
        at = next((i for i, m in enumerate(maps) if self._raw_key(m) == want), None)
        if at is None:
            raise StoreError(f"midi/{map_name}.yaml has no raw mapping {want[0]} ch{want[1]} #{want[2]}"
                             if want[0] != "osc" else f"midi/{map_name}.yaml has no raw mapping osc {want[3]}")
        entry = dict(maps[at])
        try:
            where = where_of(parse_map({"mappings": [dict(entry)]}).mappings[0])
        except Exception:  # noqa: BLE001 - a broken entry can still be deleted
            where = f"{want[0]} ch{want[1]} #{want[2]}"
        mp = self.path("midi", map_name)
        changes: dict[Path, str | None] = {}
        if action == "delete":
            del maps[at]
            done = f"deleted raw mapping {where}"
        elif action == "fixtures":
            if entry.get("action") != "flash":
                raise StoreError(f"{where}: only a flash's fixtures can be edited here; convert it to an input instead")
            fx = [x.strip() for x in fixtures.split(",")] if isinstance(fixtures, str) else list(fixtures or [])
            fx = [str(x) for x in fx if str(x).strip()]
            if not fx:
                raise StoreError(f"{where}: a flash needs fixtures (or delete it)")
            maps[at] = {**entry, "fixtures": fx}
            done = f"{where}: flash {', '.join(fx)}"
        else:
            inputs = self.read("inputs") if self.path("inputs", "").exists() else {}
            have = parse_inputs(inputs).candidates(want[0], want[1], want[2], want[3] if want[0] != "osc" else "",
                                                   want[3] if want[0] == "osc" else "")
            if have:  # an input (a device's or the kit's) already is this message: name it
                rest = {k: v for k, v in entry.items() if k not in ("type", "channel", "number", "port", "address")}
                new_inputs, conv = inputs, {"input": have[0].id, **rest}
            else:
                new_inputs, out = mappings_to_inputs(inputs, {"m": {"mappings": [entry]}})
                conv = out["m"]["mappings"][0]
            iid = conv.get("input")
            if not iid:
                raise StoreError(f"{where}: can't be made into an input")
            act = entry.get("action")
            dup = [m for i, m in enumerate(maps) if i != at and isinstance(m, dict) and m.get("input") == iid
                   and m.get("action") == act]
            ins = parse_inputs(new_inputs)
            kit = ins.kits.get(ins.active_kit or "")
            if act == "flash" and kit is not None and any(z.input == iid and z.flash for _, z in kit.zones()):
                dup.append({"kit": kit})
            if dup:
                name = ins.inputs[iid].name if iid in ins.inputs else iid
                raise StoreError(f"{where}: {name} already does {act}; delete this raw mapping instead")
            maps[at] = conv
            if new_inputs != inputs:
                ip = self.path("inputs", "")
                changes[ip] = self.text_for(ip, stamped(new_inputs))
            done = f"{where} is now input {iid}"
        data["mappings"] = maps
        changes[mp] = self.text_for(mp, data)
        return self.apply(changes, f"MIDI map {map_name}: {done}"), done

    # ------------------------------------------------------------------ groups

    def edit_group(self, action: str, name: str, fixtures: list[str] | None = None, new_name: str | None = None) -> str:
        """Groups live on the fixture entries in fixtures.yaml (`groups: [...]`).

        set:    the group is exactly `fixtures` (made if new; empty list = delete)
        rename: to `new_name`, and every scene, look, rig and MIDI map that names it follows
        delete: refused (by validation) while anything still uses it
        """
        if action not in ("set", "rename", "delete"):
            raise StoreError("group action must be set, rename or delete")
        data = self.read("fixtures")
        entries = data.get("fixtures") or []
        ids = {e.get("id") for e in entries}
        have = {g for e in entries for g in e.get("groups") or []}
        self._check_group_name(name, ids)
        if action != "set" and name not in have:
            raise StoreError(f"no group {name!r}")
        changes: dict[Path, str | None] = {}
        if action == "set":
            want = set(fixtures or [])
            unknown = want - ids
            if unknown:
                raise StoreError(f"unknown fixtures {sorted(unknown)}")
            for e in entries:
                gs = [g for g in e.get("groups") or [] if g != name]
                if e["id"] in want:
                    gs.append(name)
                self._set_groups(e, gs)
            note = f"group {name}: {', '.join(sorted(want)) or 'deleted'}"
        elif action == "delete":
            for e in entries:
                self._set_groups(e, [g for g in e.get("groups") or [] if g != name])
            note = f"delete group {name}"
        else:
            if not new_name:
                raise StoreError("rename needs new_name")
            self._check_group_name(new_name, ids)
            if new_name in have:
                raise StoreError(f"there's already a group {new_name!r}")
            for e in entries:
                self._set_groups(e, [new_name if g == name else g for g in e.get("groups") or []])
            changes.update(self._rename_refs(name, new_name))
            note = f"rename group {name} -> {new_name}"
        p = self.path("fixtures", "")
        changes[p] = self.text_for(p, data)
        return self.apply(changes, note)

    @staticmethod
    def _set_groups(entry: dict[str, Any], groups: list[str]) -> None:
        if groups:
            entry["groups"] = groups
        else:
            entry.pop("groups", None)

    def _check_group_name(self, name: str, ids: set[str]) -> None:
        self._check_name(name)
        if name == "all" or name in ids or name in {k.value for k in Kind}:
            raise StoreError(f"{name!r} can't be a group name: it's a fixture, a fixture kind or 'all'")

    # ------------------------------------------------------------------ step scenes, one step at a time (v4)

    def _step_scene(self, scene: str) -> dict[str, Any]:
        data = self.read("scene", scene)
        if data.get("type") != "steps" or not isinstance(data.get("steps"), list):
            raise StoreError(f"{scene} isn't a step scene (type: steps)")
        return data

    @staticmethod
    def _step_index(data: dict[str, Any], ref: int | str) -> int:
        """A step by number (1-based, as shown) or by name."""
        steps = data["steps"]
        if isinstance(ref, int) or (isinstance(ref, str) and ref.isdigit()):
            i = int(ref) - 1
            if not 0 <= i < len(steps):
                raise StoreError(f"no step {ref}; the scene has {len(steps)}")
            return i
        for i, st in enumerate(steps):
            if isinstance(st, dict) and st.get("name") == ref:
                return i
        raise StoreError(f"no step named {ref!r}")

    def add_step(self, scene: str, step: dict[str, Any], at: int | None = None) -> str:
        """Insert a step (at = 1-based place; default the end)."""
        data = self._step_scene(scene)
        if not isinstance(step, dict):
            raise StoreError("a step is {name, set: {lights: {colour, ...}}, step_s, fade_s, move}")
        pos = len(data["steps"]) if at is None or at < 1 else min(at - 1, len(data["steps"]))
        data["steps"].insert(pos, step)
        return self.put("scene", scene, data, f"{scene}: add step {pos + 1}")

    def update_step(self, scene: str, ref: int | str, set_: dict[str, Any] | None = None,
                    timing: dict[str, Any] | None = None, replace: bool = False) -> str:
        """Change one step: `set_` merged into its set: per light/group (replace=True swaps the whole set:;
        a null value drops that light from the step, so it tracks again); `timing`: name, step_s,
        step_beats, fade_s, move (null removes the step's own value)."""
        data = self._step_scene(scene)
        i = self._step_index(data, ref)
        st = dict(data["steps"][i] or {})
        if set_ is not None:
            cur = {} if replace else dict(st.get("set") or {})
            for target, attrs in set_.items():
                if attrs is None:
                    cur.pop(target, None)
                elif isinstance(attrs, dict) and not replace and isinstance(cur.get(target), dict):
                    merged = {**cur[target], **attrs}
                    cur[target] = {k: v for k, v in merged.items() if v is not None}
                else:
                    cur[target] = attrs
            st["set"] = cur
        for k, v in (timing or {}).items():
            if k not in ("name", "step_s", "step_beats", "fade_s", "move"):
                raise StoreError(f"a step's timing is name, step_s, step_beats, fade_s, move (not {k})")
            if v is None:
                st.pop(k, None)
            else:
                st[k] = v
        data["steps"][i] = st
        return self.put("scene", scene, data, f"{scene}: step {i + 1}")

    def move_step(self, scene: str, ref: int | str, to: int) -> str:
        data = self._step_scene(scene)
        i = self._step_index(data, ref)
        st = data["steps"].pop(i)
        j = max(0, min(int(to) - 1, len(data["steps"])))
        data["steps"].insert(j, st)
        return self.put("scene", scene, data, f"{scene}: step {i + 1} to {j + 1}")

    def delete_step(self, scene: str, ref: int | str) -> str:
        data = self._step_scene(scene)
        if len(data["steps"]) == 1:
            raise StoreError("a step scene needs at least one step")
        i = self._step_index(data, ref)
        data["steps"].pop(i)
        return self.put("scene", scene, data, f"{scene}: delete step {i + 1}")

    def group_users(self, name: str) -> list[str]:
        """v7: show files that name group `name` (scenes, looks, rigs, MIDI maps), for the Fixtures page's
        warning when a group is left with no lights."""
        return sorted(str(p.relative_to(self.root).as_posix()) for p in self._rename_refs(name, "\x00"))

    def _rename_refs(self, old: str, new: str) -> dict[Path, str | None]:
        """Files whose fixture lists name group `old`, rewritten to name `new`."""

        def one(n: Any) -> Any:  # `old`, or a pixel selection on it (`old:px1-4`, v4)
            if not isinstance(n, str):
                return n
            name, sep, spec = n.partition(":")
            return f"{new}{sep}{spec}" if name == old else n

        def swap(names: Any) -> Any:
            if isinstance(names, list):
                return [one(n) for n in names]
            return one(names)

        out: dict[Path, str | None] = {}
        for kind, folder in FOLDERS.items():
            for p in sorted((self.root / folder).glob("*.yaml")):
                data = self.read(kind, p.stem)
                before = repr(data)
                if kind == "scene":
                    for ly in data.get("layers") or []:
                        for k in ("fixtures", "fallback"):
                            if isinstance(ly, dict) and k in ly:
                                ly[k] = swap(ly[k])
                    for st in data.get("steps") or []:  # step scenes: `set:` is keyed by fixture / group
                        if isinstance(st, dict) and isinstance(st.get("set"), dict):
                            st["set"] = {one(k): v for k, v in st["set"].items()}
                elif kind == "rig":
                    if "fixtures" in data:
                        data["fixtures"] = swap(data["fixtures"])
                    prof = data.get("profile")
                    if isinstance(prof, dict) and "master_exempt" in prof:
                        prof["master_exempt"] = swap(prof["master_exempt"])
                elif kind == "look" and isinstance(data.get("fixtures"), dict):
                    data["fixtures"] = {(new if k == old else k): v for k, v in data["fixtures"].items()}
                elif kind == "midi":
                    for m in data.get("mappings") or []:
                        if isinstance(m, dict) and "fixtures" in m:
                            m["fixtures"] = swap(m["fixtures"])
                if repr(data) != before:
                    out[p] = self.text_for(p, data)
        return out

    # ------------------------------------------------------------------ backups

    def last_good(self, load: Callable[[Path], Any], scratch: Path) -> tuple[Any, str] | None:
        """When the show folder won't load: the newest earlier version of it that does.

        Works on a copy in `scratch` (the show folder is never touched): backups are laid over the
        copy newest first, each putting back the files as they were before that change, until
        `load(copy)` succeeds. Returns (whatever load returned, backup id) or None."""
        backups = sorted((p for p in (self.root / BACKUPS).glob("*") if p.is_dir()), reverse=True)
        if not backups:
            return None
        shutil.rmtree(scratch, ignore_errors=True)
        shutil.copytree(self.root, scratch, ignore=shutil.ignore_patterns(BACKUPS, ".state.json", ".giglock", TEMP_PATTERN))
        for b in backups:
            for f in b.rglob("*.yaml"):
                dest = scratch / f.relative_to(b)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, dest)
            try:
                return load(scratch), b.name
            except ConfigError:
                continue
        return None

    def _backup_dir(self, backup_id: Any) -> Path:
        """Audit L1: a backup id is one folder name inside .backups. The old check (no "/" or "..") let a full Windows
        path through (`C:\\somewhere`), and joining a path to an absolute one gives the absolute one."""
        bid = str(backup_id or "")
        base = (self.root / BACKUPS).resolve()
        if not bid or bid in (".", "..") or any(c in bid for c in '/\\:') or (base / bid).resolve().parent != base:
            raise StoreError("bad backup id")
        return base / bid

    def backups(self, limit: int = 50) -> list[dict[str, Any]]:
        bdir = self.root / BACKUPS
        out = []
        for d in sorted(bdir.glob("*"), reverse=True)[:limit]:
            try:
                note = (d / "NOTE.txt").read_text(encoding="utf-8").strip() if (d / "NOTE.txt").exists() else ""
                files = sorted(str(p.relative_to(d)) for p in d.rglob("*.yaml"))
            except OSError:  # pruned while listing
                continue
            out.append({"id": d.name, "note": note, "files": files})
        return out

    def prune_backups_later(self) -> threading.Thread:
        """At start-up, off the main thread: a first prune of a big folder mustn't hold up the lights."""
        def run() -> None:
            try:
                self.prune_backups()
            except Exception:  # noqa: BLE001 - housekeeping only
                log.exception("pruning old backups failed")

        t = threading.Thread(target=run, name="backup-prune", daemon=True)
        t.start()
        return t

    def prune_backups(self, keep: int = BACKUPS_KEEP, days: float = BACKUPS_DAYS, now: float | None = None) -> int:
        """Audit M3: every saved change leaves a folder in .backups and nothing ever removed one. Removes those that
        are both older than `days` and beyond the newest `keep`; a backup made by a file-format upgrade or the points
        move (the originals from before it) is always kept. Returns how many went. Called once at start-up, never
        during a save; does nothing while the show can't be changed (read-only, open elsewhere)."""
        if self._locked() not in (None, False, True):  # gig lock (True) is about Claude's edits, not housekeeping
            return 0
        bdir = self.root / BACKUPS
        if not bdir.is_dir():
            return 0
        cutoff = time.strftime("%Y-%m-%d_%H%M%S", time.localtime((time.time() if now is None else now) - days * 86400))
        gone = 0
        for d in sorted((p for p in bdir.iterdir() if p.is_dir() and BACKUP_ID.match(p.name)), reverse=True)[keep:]:
            if d.name >= cutoff:
                continue
            try:
                note = (d / "NOTE.txt").read_text(encoding="utf-8") if (d / "NOTE.txt").exists() else ""
            except OSError:
                continue
            if note.startswith(BACKUPS_ALWAYS):
                continue
            with self._lock:  # a restore or a listing never sees half a folder
                shutil.rmtree(d, ignore_errors=True)
            gone += 1
        if gone:
            log.info("backups: %d older than %g days removed (the newest %d and upgrade originals are kept)", gone, days, keep)
        return gone

    def restore(self, backup_id: str, file: str) -> str:
        """Put one file back as it was before that change (validated like any write)."""
        self._backup_dir(backup_id)
        if not file.endswith(".yaml"):
            raise StoreError("only show files (.yaml) can be restored")
        src = (self.root / BACKUPS / backup_id / file).resolve()
        if not src.is_relative_to((self.root / BACKUPS / backup_id).resolve()) or not src.exists():
            raise StoreError(f"no {file} in backup {backup_id}")
        dest = self.root / file
        return self.apply({dest: src.read_text(encoding="utf-8")}, f"restore {file} from {backup_id}")
