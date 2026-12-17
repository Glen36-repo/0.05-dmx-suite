"""Moves across show files when a folder is upgraded to file format 5 (v3.1).

Single-file format steps live in versions.py; these need more than one file at once, so
ShowStore.upgrade runs them once, in the same backed-up change as the format upgrade:

- raw MIDI map mappings (`{type: note, channel: 10, number: 38, ...}`) become named inputs in
  inputs.yaml, and the mappings name them (`{input: snare, ...}`). The same message always gets
  the same input, across every MIDI map, so behaviour doesn't change.
- a rig's kick tempo note (`tempo.kick_note`) gets an input with the kick role, if no input has it.
- palette `positions` move into each rig file as head points (`positions:`), for the heads that
  rig has; scenes keep naming them the same way.

Each function takes current-format data (no `version:`) and returns the new data; nothing here
touches the disk.
"""

from __future__ import annotations

import copy
from typing import Any

from .midi.named import suggest

Docs = dict[str, Any]


def _device_for(type_: str, channel: int, port: str | None) -> tuple[str, str, int]:
    """Device id, name and channel for a migrated message."""
    if type_ == "osc":
        return "osc", "OSC", 0
    base = f"ch{channel}"
    name = f"MIDI ch {channel}"
    if type_ == "note" and channel == 10:
        base, name = "drums", "Drums (ch 10)"
    if port:
        slug = "".join(c if c.isalnum() else "_" for c in port.lower()).strip("_")[:20] or "port"
        base, name = f"{base}_{slug}", f"{name} [{port}]"
    return base[:40], name, channel


def mappings_to_inputs(inputs: dict[str, Any], midi_maps: dict[str, dict[str, Any]],
                       kick_notes: list[int] | None = None) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """(inputs.yaml data, MIDI maps) with every raw mapping turned into a named input.

    `inputs` is the current inputs.yaml data (usually empty); its inputs are reused when one is
    already exactly the message. `kick_notes`: rigs' tempo kick notes, given the kick role."""
    inputs = copy.deepcopy(inputs or {})
    devices: dict[str, Any] = inputs.setdefault("devices", {}) or {}
    inputs["devices"] = devices
    taken = {iid for d in devices.values() if isinstance(d, dict) for iid in (d.get("inputs") or {})}
    by_msg: dict[tuple, str] = {}

    def msg_of(d: dict[str, Any], dev: dict[str, Any]) -> list[tuple]:
        t = d.get("type", "note")
        if t == "osc":
            return [("osc", 0, 0, str(d.get("address")), "")]
        ch = d.get("channel", dev.get("channel", 0))
        ch = 0 if ch in (None, "any") else int(ch)
        nums = d.get("notes", d.get("numbers", [d.get("number")]))
        nums = nums if isinstance(nums, list) else [nums]
        port = str(d.get("port", dev.get("port")) or "").lower()
        return [(t, ch, n, "", port) for n in nums]

    for dev in devices.values():
        for iid, d in ((dev or {}).get("inputs") or {}).items():
            if isinstance(d, dict):
                for k in msg_of(d, dev):
                    by_msg.setdefault(k, iid)

    def input_for(t: str, ch: int, num: int, address: str, port: str | None) -> str:
        key = ("osc", 0, 0, address, "") if t == "osc" else (t, ch, num, "", (port or "").lower())
        if key in by_msg:
            return by_msg[key]
        iid, name, roles = suggest(t, ch, num, address, port, taken)
        taken.add(iid)
        did, dname, dch = _device_for(t, ch, port)
        dev = devices.setdefault(did, {"name": dname, **({"channel": dch} if dch else {}),
                                       **({"port": port} if port else {}), "inputs": {}})
        entry: dict[str, Any] = {"name": name, "type": t}
        if t == "osc":
            entry["address"] = address
        elif t == "note":
            entry["notes"] = [num]
        else:
            entry["number"] = num
        if t != "osc" and ch != dev.get("channel", 0):
            entry["channel"] = ch
        if roles:
            entry["roles"] = roles
        dev["inputs"][iid] = entry
        by_msg[key] = iid
        return iid

    out_maps: dict[str, dict[str, Any]] = {}
    for name, data in midi_maps.items():
        data = copy.deepcopy(data)
        new = []
        for m in data.get("mappings") or []:
            if not isinstance(m, dict) or "input" in m or "action" not in m:
                new.append(m)
                continue
            m = dict(m)
            t = m.pop("type", None)
            if t == "osc":
                iid = input_for("osc", 0, 0, str(m.pop("address", "")), None)
            elif t in ("note", "program_change", "control_change"):
                try:
                    ch, num = int(m.pop("channel")), int(m.pop("number"))
                except (KeyError, TypeError, ValueError):
                    new.append({"type": t, **m})  # broken: left for the loader to report
                    continue
                iid = input_for(t, ch, num, "", m.pop("port", None))
            else:
                new.append({"type": t, **m} if t is not None else m)
                continue
            new.append({"input": iid, **m})
        data["mappings"] = new
        out_maps[name] = data

    for note in sorted(set(kick_notes or [])):
        hits = [(did, iid) for did, dev in devices.items() for iid, d in (dev.get("inputs") or {}).items()
                if isinstance(d, dict) and d.get("type", "note") == "note"
                and note in (d.get("notes") or [d.get("number")])]
        if any("kick" in (devices[did]["inputs"][iid].get("roles") or []) for did, iid in hits):
            continue
        if hits:
            did, iid = hits[0]
            entry = devices[did]["inputs"][iid]
            entry["roles"] = list(dict.fromkeys([*(entry.get("roles") or []), "kick", "activity"]))
            continue
        iid = "kick" if "kick" not in taken else suggest("note", 10, note, taken=taken)[0]
        taken.add(iid)
        dev = devices.setdefault("tempo", {"name": "Tempo", "inputs": {}})
        dev["inputs"][iid] = {"name": "Kick", "type": "note", "notes": [note], "channel": "any",
                              "roles": ["kick", "activity"]}
    return inputs, out_maps


def positions_to_points(palettes: dict[str, Any], rigs: dict[str, dict[str, Any]],
                        heads_of: dict[str, list[str]]) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """(palettes, rigs) with palette `positions` moved into each rig as head points.

    `heads_of`: rig name -> the moving heads (not colour-only) in that rig. A same-for-every-head
    position (`{pan, tilt}`) is written out for each of them; per-head entries keep the heads the rig
    has. A point a rig already has is left as it is."""
    positions = (palettes or {}).get("positions") or {}
    if not positions:
        return palettes, rigs
    palettes = {k: v for k, v in palettes.items() if k != "positions"}
    out: dict[str, dict[str, Any]] = {}
    for rname, rig in rigs.items():
        rig = copy.deepcopy(rig)
        heads = heads_of.get(rname, [])
        points = rig.setdefault("positions", {}) or {}
        rig["positions"] = points
        for pname, v in positions.items():
            if pname in points or not isinstance(v, dict):
                continue
            if set(v) == {"pan", "tilt"}:
                entries = {h: {"pan": v["pan"], "tilt": v["tilt"]} for h in heads}
            else:
                entries = {h: dict(pv) for h, pv in v.items() if h in heads and isinstance(pv, dict)}
            if entries:
                points[pname] = {"heads": entries}
        if not points:
            rig.pop("positions")
        out[rname] = rig
    return palettes, out


# ---------------------------------------------------------------- v26 B3: rig points / zones -> points.yaml

WORD_X = {"left": -1 / 3, "centre": 0.0, "right": 1 / 3}  # x share of the stage width
WORD_Y = {"front": 0.15, "middle": 0.5, "back": 0.85}  # y share of the stage depth
WORD_Z = {"floor": 0.0, "low": 0.5, "mid": 1.2, "high": 2.0}  # metres (ceiling: the room's)
UNPLACED = "no place given: left unplaced (set it in 3D Setup › Points & zones)"  # #100
DEFAULT_PLACED = "no place given: centre stage"  # #100: what v26 wrote instead (it made up [0, depth / 2, 0])


def _pct(v: float) -> float:
    return round(v * 100, 2)


def tidy_point_names(doc: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """v26.1: the names v26's migration took from the old descriptions, shortened. A point is tidied when the
    migration report says it came from a rig, it has no note yet and its name is longer than 18 characters (the name
    is the old description): the name becomes a short title from its id and the old name its note. Returns (the new
    points.yaml data, report lines)."""
    from .showpoints import NAME_MAX, short_title

    doc = copy.deepcopy(doc or {})
    report = (doc.get("migration") or {}).get("report") or []
    moved = {str(line).split(":")[0][len("point "):] for line in report
             if str(line).startswith("point ") and ": from rig " in str(line)}
    pts = dict(doc.get("points") or {})
    lines = []
    for pid in sorted(pts):
        v = pts[pid]
        if pid not in moved or not isinstance(v, dict) or v.get("note"):
            continue
        name = str(v.get("name") or "")
        if len(name) <= NAME_MAX:
            continue
        pts[pid] = {"name": short_title(pid), "note": name, **{k: x for k, x in v.items() if k not in ("name", "note")}}
        lines.append(f"point {pid}: named \"{short_title(pid)}\" (was \"{name}\", kept as its note)")
    doc["points"] = pts
    return doc, lines


def points_to_show(rigs: dict[str, dict[str, Any]], doc: dict[str, Any], sizes: dict[str, tuple[float, float, float]],
                   running: str | None = None, date: str = "") -> tuple[dict[str, dict[str, Any]], dict[str, Any], list[str]]:
    """Every rig's `positions:` and `room_zones:` into the show-wide points.yaml data (v26 B3).

    `rigs`: current-format rig data by name; `doc`: points.yaml data so far; `sizes`: each rig's (stage width, depth,
    ceiling). Returns (changed rigs only, the new points.yaml data with its `migration:` record, the report lines).
    - Rigs in name order; a point id in more than one rig merges (first rig's place / name / tags; fallback angles
      merged per head, first wins). A point with `at` keeps it; else its word place becomes metres from that rig's
      stage size. Angles are kept as `fallback`.
    - The Daslight edge points (pan_in_extent, pan_out_extent, front_edge, straight_down) become that rig's head limits
      (pan between in / out, tilt between front edge / straight down, narrowed only) and are dropped as points.
    - Rig room zones -> show-wide zones (by name, first wins); the Audience keep-out zone is added (from the running
      rig's stage size) unless a zone named Audience exists; safe park on.
    """
    from .showpoints import EDGE_POINTS, audience_zone, point_doc, short_title

    doc = copy.deepcopy(doc or {})
    pts: dict[str, Any] = dict(doc.get("points") or {})
    zones: list[Any] = [z for z in doc.get("zones") or [] if isinstance(z, dict)]
    report: list[str] = []
    changed: dict[str, dict[str, Any]] = {}
    order = sorted(rigs)
    for rn in order:
        data = copy.deepcopy(rigs[rn])
        touched = False
        positions = data.get("positions") or {}
        w, d, ceil = sizes.get(rn, (6.0, 4.0, 3.0))
        if isinstance(positions, dict) and positions:
            edges = {k: positions[k] for k in EDGE_POINTS if k in positions}
            if edges:
                limits = dict(data.get("head_limits") or {})
                for axis, (a, b) in (("pan", ("pan_in_extent", "pan_out_extent")), ("tilt", ("front_edge", "straight_down"))):
                    if a not in edges or b not in edges:
                        continue
                    ha, hb = (edges[a].get("heads") or {}), (edges[b].get("heads") or {})
                    for fid in sorted(set(ha) & set(hb)):
                        if fid == "*":
                            continue
                        lo, hi = sorted((float(ha[fid][axis]), float(hb[fid][axis])))
                        cur = dict(limits.get(fid) or {})
                        old = cur.get(axis)
                        if isinstance(old, list) and len(old) == 2:
                            nlo, nhi = max(lo, float(old[0]) / 100), min(hi, float(old[1]) / 100)
                            if nlo >= nhi:
                                report.append(f"rig {rn}: {fid} {axis} limit kept at {old[0]}-{old[1]} % ({a} / {b} "
                                              f"give {_pct(lo)}-{_pct(hi)} %, which doesn't overlap)")
                                continue
                            lo, hi = nlo, nhi
                        cur[axis] = [_pct(lo), _pct(hi)]
                        limits[fid] = cur
                        report.append(f"rig {rn}: {fid} {axis} limit {_pct(lo)}-{_pct(hi)} % (from {a} / {b})")
                if limits:
                    data["head_limits"] = limits
                for k in edges:
                    report.append(f"rig {rn}: point {k} dropped (it was a head limit)")
            for pid, v in positions.items():
                if pid in EDGE_POINTS or not isinstance(v, dict):
                    continue
                heads = {f: {"pan": float(x["pan"]), "tilt": float(x["tilt"])} for f, x in (v.get("heads") or {}).items()
                         if isinstance(x, dict) and "pan" in x and "tilt" in x}
                if pid in pts:
                    fb = dict(pts[pid].get("fallback") or {})
                    added = [f for f in heads if f not in fb]
                    for f in added:
                        fb[f] = heads[f]
                    if fb:
                        pts[pid]["fallback"] = fb
                    report.append(f"point {pid}: merged from rig {rn}" + (f" (adds {', '.join(added)})" if added else ""))
                    continue
                at: list[float] | None
                st = v.get("stage") or {}
                if v.get("at") is not None:
                    at = [float(c) for c in v["at"]]
                    how = "metres kept"
                elif isinstance(st, dict) and st:
                    zw = st.get("z", "floor")
                    at = [WORD_X.get(st.get("x", "centre"), 0.0) * w, WORD_Y.get(st.get("y", "middle"), 0.5) * d,
                          ceil if zw == "ceiling" else WORD_Z.get(zw, 0.0)]
                    how = f"from {st.get('x', 'centre')} / {st.get('y', 'middle')} / {zw} on a {w:g} x {d:g} m stage"
                else:  # #100: no place given -> left unplaced (its angles still aim the heads), never a made-up spot
                    at, how = None, ""
                # v26.1: a short name from the id; the description is kept as the note
                desc, title = str(v.get("description") or "").strip(), short_title(pid)
                pts[pid] = point_doc(title, at, v.get("tags") or None, None, heads, desc if desc != title else "")
                if at is None:
                    report.append(f"point {pid}: from rig {rn}, {UNPLACED}; its angles kept as the fallback")
                else:
                    report.append(f"point {pid}: from rig {rn} at {', '.join(f'{c:.2f}' for c in at)} m ({how}); "
                                  f"its angles kept as the fallback")
            data.pop("positions", None)
            touched = True
        rz = data.get("room_zones")
        if isinstance(rz, list) and rz:
            have = {z.get("name") for z in zones}
            for z in rz:
                if not isinstance(z, dict) or z.get("name") in have:
                    if isinstance(z, dict):
                        report.append(f"zone {z.get('name')}: rig {rn}'s copy dropped (already show-wide)")
                    continue
                nz = {k: x for k, x in z.items() if k != "black"}
                nz["type"] = "black" if z.get("black") else z.get("type", "keep_out")
                zones.append(nz)
                have.add(z.get("name"))
                report.append(f"zone {z.get('name')}: from rig {rn} ({nz['type'].replace('_', ' ')})")
            data.pop("room_zones", None)
            touched = True
        cal = data.get("calibration")
        if isinstance(cal, dict) and "safe_park" in cal:
            cal.pop("safe_park")
            if not cal:
                data.pop("calibration")
            touched = True
        if touched:
            changed[rn] = data
    if not any(str(z.get("name", "")).lower() == "audience" for z in zones):
        key = running if running in sizes else (order[0] if order else None)
        w, d, _ = sizes.get(key or "", (6.0, 4.0, 3.0))
        zones.append(audience_zone(w, d))
        report.append(f"zone Audience: added (keep out, 1.0-2.0 m high, in front of a {w:g} x {d:g} m stage)")
    doc["points"] = pts
    doc["zones"] = zones
    if doc.get("safe_park") is not True:
        report.append("safe park on blackout: on")
    doc["safe_park"] = True
    doc["migration"] = {"date": date, "report": list(report)}
    return changed, doc, report
