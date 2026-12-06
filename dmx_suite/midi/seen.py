"""The MIDI Seen list (v12 item 6): one row for every distinct MIDI / OSC message ever received, to group, colour,
tag, map and clear.

A row is (port, type, channel, number) - note on / off fold into `note`; OSC rows are by address - with first and
last seen, hit count, last value, and what it's mapped to now (worked out by the app when the list is shown).

- **Rows** (counts, times, values) live in app data next to the resume state, written at most every 2 s, so the
  list keeps counting under gig lock and never dirties the show file. Capped at 500 rows: the oldest unmapped,
  untagged row goes first.
- **Groups, auto-group rules, tags and per-row group choices** are show data: `midi_seen.yaml` in the show folder
  (a store kind: backed up, undoable, refused under gig lock, travels in the .dms). Clear removes rows only;
  groups, rules and tags survive (a cleared row that comes back finds its tag again).

midi_seen.yaml:
    groups:
      drums: {name: Drums, colour: "#2f7bff", rules: [{device: TD-25}, {channel: 10}], mute: false}
      fcb: {name: FCB1010, colour: "#e0a526", rules: [{channel: 1, type: program_change}]}
    tags:                       # row id -> name / role (what Tag gave it)
      "TD-25|note|10|36": {name: Kick, role: kick}
    rows:                       # row id -> group chosen by hand (overrides the rules)
      "TD-25|note|10|42": hats
"""

from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from typing import Any

from ..atomicio import write_atomic
from ..fixtures import ConfigError

CAP = 500
SAVE_EVERY_S = 2.0
TYPES = ("note", "control_change", "program_change", "osc")
UNKNOWN = {"id": "unknown", "name": "Unknown", "colour": "#7c7c8c"}
# tagged drum roles get their own sub-group (kick -> Kick), coloured like the drum kit page
ROLE_GROUPS = {"kick": "#ff5a36", "snare": "#2f7bff", "hat": "#ffd23a", "tom": "#33b36b", "cymbal": "#c2307a"}
SWATCHES = ("#2f7bff", "#e0a526", "#33b36b", "#c2307a", "#ff5a36", "#00b0a0", "#7a40ff", "#7c7c8c")
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_GID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")


def row_id(port: str, typ: str, channel: int, number: int, address: str = "") -> str:
    return f"{port}|osc|{address}" if typ == "osc" else f"{port}|{typ}|{channel}|{number}"


def fold(raw_type: str) -> str:
    return "note" if raw_type in ("note_on", "note_off", "note") else raw_type


def check_doc(d: Any) -> dict[str, Any]:
    """midi_seen.yaml, checked."""
    if d is None:
        return {"groups": {}, "tags": {}, "rows": {}}
    if not isinstance(d, dict) or set(d) - {"groups", "tags", "rows"}:
        raise ConfigError("midi_seen: groups, tags and rows")
    groups = d.get("groups") or {}
    if not isinstance(groups, dict):
        raise ConfigError("midi_seen groups: {id: {name, colour, rules, mute}}")
    out_g: dict[str, Any] = {}
    for gid, g in groups.items():
        gid = str(gid)
        if not _GID.match(gid):
            raise ConfigError(f"midi_seen group {gid!r}: ids use lower case letters, digits, _ or -")
        if not isinstance(g, dict) or set(g) - {"name", "colour", "rules", "mute"}:
            raise ConfigError(f"midi_seen group {gid}: name, colour, rules, mute")
        colour = str(g.get("colour") or SWATCHES[len(out_g) % len(SWATCHES)])
        if not _HEX.match(colour):
            raise ConfigError(f"midi_seen group {gid} colour: #rrggbb")
        rules = g.get("rules") or []
        if not isinstance(rules, list):
            raise ConfigError(f"midi_seen group {gid} rules: a list of {{device, channel, type, low, high}}")
        for r in rules:
            if not isinstance(r, dict) or not r or set(r) - {"device", "channel", "type", "low", "high"}:
                raise ConfigError(f"midi_seen group {gid} rule: device, channel, type, low, high")
            if "type" in r and r["type"] not in TYPES:
                raise ConfigError(f"midi_seen group {gid} rule type: {', '.join(TYPES)}")
            for k, lo, hi in (("channel", 1, 16), ("low", 0, 127), ("high", 0, 127)):
                if k in r and (isinstance(r[k], bool) or not isinstance(r[k], int) or not lo <= r[k] <= hi):
                    raise ConfigError(f"midi_seen group {gid} rule {k}: {lo}-{hi}")
        out_g[gid] = {"name": str(g.get("name") or gid), "colour": colour, "rules": [dict(r) for r in rules],
                      "mute": bool(g.get("mute", False))}
    tags = d.get("tags") or {}
    rows = d.get("rows") or {}
    if not isinstance(tags, dict) or not isinstance(rows, dict):
        raise ConfigError("midi_seen tags / rows: {row id: ...}")
    for rid, gid in rows.items():
        if gid not in out_g:
            raise ConfigError(f"midi_seen rows {rid}: no group {gid!r}")
    return {"groups": out_g, "tags": {str(k): dict(v or {}) for k, v in tags.items()}, "rows": dict(rows)}


def matches(rule: dict[str, Any], row: dict[str, Any]) -> bool:
    if "device" in rule and str(rule["device"]).lower() not in str(row["port"]).lower():
        return False
    if "channel" in rule and rule["channel"] != row["channel"]:
        return False
    if "type" in rule and rule["type"] != row["type"]:
        return False
    if "low" in rule and row["number"] < rule["low"]:
        return False
    return not ("high" in rule and row["number"] > rule["high"])


class SeenList:
    """Rows in memory (and app data); the show part (groups / tags / row groups) is handed in by the app."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path
        self.rows: dict[str, dict[str, Any]] = {}
        self.doc: dict[str, Any] = check_doc(None)
        self._lock = threading.Lock()
        self._save_lock = threading.Lock()  # one file write at a time (hit() on the MIDI thread, clear() on the web)
        self._dirty = False
        self._saved_at = 0.0
        self.listeners: list[Any] = []  # called with the row id on every hit (the page's flash)
        # v16: a row a named input claims (the app supplies the check) is never evicted or cleared as unnamed, so a
        # named input's all-time count stays; `tonight` counts restart at start-up and on Reset counts
        self.keep: Any = None
        self.tonight_since = time.time()
        self._load()

    # ------------------------------------------------------------------ persistence (rows only)

    def _load(self) -> None:
        if self.path is None or not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.rows = {str(k): v for k, v in (data.get("rows") or {}).items() if isinstance(v, dict)}
        except (OSError, ValueError):
            self.rows = {}
        for r in self.rows.values():  # v16: tonight starts at the app's start; all-time (`hits`) carries on
            r["tonight"] = 0

    def save(self, force: bool = False) -> None:
        if self.path is None:
            return
        with self._save_lock:
            with self._lock:
                if not (self._dirty or force):
                    return
                text = json.dumps({"rows": self.rows}, separators=(",", ":"))
                self._dirty = False
                self._saved_at = time.monotonic()
            try:
                write_atomic(self.path, text)
            except OSError:
                with self._lock:
                    self._dirty = True

    # ------------------------------------------------------------------ hits

    def hit(self, port: str, raw_type: str, channel: int, number: int, value: int, address: str = "",
            now: float | None = None, to: str = "", names: str = "", relayed: bool = False) -> str | None:
        """Count a message. `to`: what it did (an action / input), "" = unmapped; `names`: named inputs it matched.
        `relayed` (#72): a thru-loop echo of another node's message: counted as `relayed`, not as a press."""
        typ = fold(raw_type) if not raw_type.startswith("osc") else "osc"
        if typ not in TYPES:
            return None
        rid = row_id(port, typ, channel, number, address)
        t = time.time() if now is None else now
        with self._lock:
            r = self.rows.get(rid)
            if r is None:
                r = self.rows[rid] = {"port": port, "type": typ, "channel": channel, "number": number,
                                      "address": address, "first": t, "last": t, "count": 0, "value": value}
                self._cap()
            r["last"], r["value"] = t, value
            if value and typ == "note":
                r["velocity"] = value  # the last note-on's velocity (a note-off is value 0)
            r["count"] += 1
            if relayed:  # #72: not a press, and it doesn't change what the row is mapped to
                r["relayed"] = r.get("relayed", 0) + 1
                self._dirty = True
                return rid
            # v16: presses (a note-on, a program change, a CC or OSC message; not a note-off) for the input counts
            if not (typ == "note" and (raw_type == "note_off" or not value)):
                r["hits"] = r.get("hits", 0) + 1
                r["tonight"] = r.get("tonight", 0) + 1
            r["to"], r["names"] = to, names  # what it's mapped to now (as of its last hit)
            r["mapped"] = bool(to or names)
            self._dirty = True
        if time.monotonic() - self._saved_at >= SAVE_EVERY_S:
            self.save()
        for fn in list(self.listeners):
            try:
                fn(rid)
            except Exception:  # noqa: BLE001 - a listener never stops the MIDI
                pass
        return rid

    def kept(self, r: dict[str, Any]) -> bool:
        """v16: a named input claims this row (its counts must stay)."""
        try:
            return bool(self.keep and self.keep(r))
        except Exception:  # noqa: BLE001 - a bad check never loses rows
            return True

    def _cap(self) -> None:
        if len(self.rows) <= CAP:
            return
        tags = self.doc["tags"]
        free = [(r["last"], rid) for rid, r in self.rows.items() if not self.kept(r)]  # v16: never a named input's
        spare = sorted(x for x in free if x[1] not in tags and not self.rows[x[1]].get("mapped")) or sorted(free)
        for _, rid in spare[: len(self.rows) - CAP]:  # none spare: over the cap (named rows are bounded by the inputs)
            self.rows.pop(rid, None)

    def reset_tonight(self) -> float:
        """v16 Reset counts: tonight back to 0 for every row; all-time untouched."""
        with self._lock:
            for r in self.rows.values():
                r["tonight"] = 0
            self.tonight_since = time.time()
            self._dirty = True
        return self.tonight_since

    # ------------------------------------------------------------------ groups

    def group_of(self, rid: str, row: dict[str, Any]) -> str:
        """By hand (rows), else a tagged drum role's group, else the most specific matching rule (v12.1: most
        conditions, a note range counting as one; ties go to the group first in the file), else unknown."""
        doc = self.doc
        gid = doc["rows"].get(rid)
        if gid in doc["groups"]:
            return str(gid)
        role = (doc["tags"].get(rid) or {}).get("role")
        if role in ROLE_GROUPS and role in doc["groups"]:
            return str(role)
        best, score = "unknown", 0
        for gid, g in doc["groups"].items():
            for r in g["rules"]:
                n = len({k for k in r if k not in ("low", "high")}) + (1 if "low" in r or "high" in r else 0)
                if n > score and matches(r, row):
                    best, score = str(gid), n
        return best

    def clear(self, what: str, rid: str | None = None, group: str | None = None,
              mapped: set[str] | None = None) -> int:
        """Rows only (never a mapping, group or tag): one row, a group's rows, all, or the unmapped ones."""
        with self._lock:
            if what == "row":
                n = 1 if self.rows.pop(str(rid), None) is not None else 0
            elif what == "group":
                ids = [k for k, r in self.rows.items() if self.group_of(k, r) == group]
                for k in ids:
                    self.rows.pop(k, None)
                n = len(ids)
            elif what == "all":
                n = len(self.rows)
                self.rows.clear()
            elif what == "unmapped":
                ids = [k for k, r in self.rows.items() if k not in (mapped or set()) and k not in self.doc["tags"]
                       and not self.kept(r)]  # v16: never a named input's row (its all-time count stays)
                for k in ids:
                    self.rows.pop(k, None)
                n = len(ids)
            else:
                raise ValueError("clear: row, group, all or unmapped")
            self._dirty = True
        self.save(force=True)
        return n
