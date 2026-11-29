"""v9 Part B: the moving-head calibration wizard (Heads page > Calibrate heads), as a session over the app.

Steps (brief item 2): stage size, tape marks, aim each head at each mark, solve, check, save; plus a quick re-cal
(2 marks) for the same rig in a new room. The maths is in `stagegeo.py`, the rig file data in `stagecal.py`.

- Marks, stage and aims are written to the rig's `calibration:` as they're taken (through the store, with its
  backups and undo), so leaving the wizard and coming back keeps them.
- A solve is kept here until Save; Save writes `calibration: heads` (the previous calibration stays in the
  backups: restore it from Files > Backups).
- While aiming, the head being aimed (v10: and every head with a saved aim at the picked mark) are the only
  lights on: white (colour only, rule 1: MASTER still owns
  on/off), its gobo `open` slot when the type names one. Nothing touches haze (rule 5). It's held through the
  engine's position override, like the Heads page, and released when the wizard closes.
- Refused under gig lock (the store refuses writes then too) and while a show or the Autopilot runs.
"""

from __future__ import annotations

import datetime
from typing import Any

from . import stagegeo as g
from .look import FixtureLook, Look
from .stagecal import room_zone_dict

STANDARD = {"M1": (-1.0, 1.0, 0.0), "M2": (1.0, 1.0, 0.0), "M3": (1.0, 3.0, 0.0), "M4": (-1.0, 3.0, 0.0)}
STANDARD_M5 = (0.0, 3.5, 0.0)
# v11: 3 marks, quicker but with no error check: front left, front right, back centre (a wide triangle)
STANDARD_3 = {"M1": (-1.0, 1.0, 0.0), "M2": (1.0, 1.0, 0.0), "M3": (0.0, 3.0, 0.0)}
WHITE = {e: 1.0 for e in ("red", "green", "blue", "white")}
MOUNT_WORDS = {"upright": "upright", "hung": "hung", "side_l": "side-mounted (left)", "side_r": "side-mounted (right)"}


def edge_centre(edges: Any) -> tuple[float, float]:
    """The middle of 2+ [pan, tilt] edge aims (each 0-1)."""
    if not isinstance(edges, list | tuple) or len(edges) < 2:
        raise ValueError("edges: two or more [pan, tilt], opposite edges of the beam on the mark")
    pts = []
    for e in edges:
        if not isinstance(e, list | tuple) or len(e) != 2:
            raise ValueError("edges: each one [pan, tilt] (0-1)")
        p, t = float(e[0]), float(e[1])
        if not (0 <= p <= 1 and 0 <= t <= 1):
            raise ValueError("edges: pan and tilt are 0-1")
        pts.append((p, t))
    return (sum(p for p, _ in pts) / len(pts), sum(t for _, t in pts) / len(pts))


class Calibrator:
    def __init__(self, app: Any) -> None:
        self.app = app
        self.lit: list[str] = []  # heads the wizard has lit now
        self.moved: set[str] = set()  # heads the wizard has held (all released on close)
        self.solved: dict[str, dict[str, Any]] = {}  # head -> solve result, until Save
        self.quick_aims: dict[str, dict[str, tuple[float, float]]] = {}
        self.quick_result: dict[str, Any] | None = None
        self.skipped: dict[str, set[str]] = {}  # v10: head -> marks it can't reach (this session)

    # ------------------------------------------------------------------ helpers

    @property
    def engine(self) -> Any:
        return self.app.engine

    @property
    def rig(self) -> Any:
        return self.app.engine.rig

    def heads(self) -> list[Any]:
        return [f for f in self.rig.fixtures if f.type.has("pan") and not f.type.colour_only]

    def _head(self, fid: Any) -> Any:
        for f in self.heads():
            if f.id == fid:
                return f
        raise ValueError(f"{fid!r} isn't a moving head in this rig")

    def _guard(self) -> None:
        if self.app.gig_lock:
            raise ValueError("calibration is off under gig lock")
        if getattr(self.app.autopilot.st, "on", False) or self.app.ctl.now().mode == "show":
            raise ValueError("stop the show and the Autopilot first: calibration moves and lights the heads")

    def _data(self) -> dict[str, Any]:
        return self.app.store.read("rig", self.app.names[0])

    def _write(self, cal: dict[str, Any] | None, note: str) -> None:
        data = self._data()
        if cal:
            data["calibration"] = cal
        else:
            data.pop("calibration", None)
        self.app.store.put("rig", self.app.names[0], data, note)
        self.app.reload()

    def _cal(self) -> dict[str, Any]:
        return dict(self._data().get("calibration") or {})

    def _marks(self, cal: dict[str, Any] | None = None) -> dict[str, g.Vec3]:
        cal = self._cal() if cal is None else cal
        return {k: (float(v[0]), float(v[1]), float(v[2])) for k, v in (cal.get("marks") or {}).items()}

    def _current(self, fid: str) -> tuple[float, float]:
        cur = self.engine.position_override.get(fid)
        if cur is None:
            raise ValueError(f"move {fid} onto the mark first (drag its pad)")
        return (float(cur[0]), float(cur[1]))

    def _light(self, fids: list[str]) -> None:
        """Only these heads on, white with the gobo open; everything else off. Positions stay as held."""
        fixtures = {}
        for fid in fids:
            fx = self._head(fid)
            gobo = fx.type.gobo_value("open") if "open" in fx.type.gobos else None
            fixtures[fid] = FixtureLook(colour=dict(WHITE), gobo=gobo)
        self.engine.set_look(Look(fixtures=fixtures))
        self.lit = list(fids)
        self.moved |= set(fids)

    # ------------------------------------------------------------------ status

    def status(self) -> dict[str, Any]:
        cal = self._cal()
        rig = self.rig
        marks = self._marks(cal)
        saved = rig.calibration.heads if rig.calibration is not None else {}
        return {
            "stage": cal.get("stage"),
            "marks": {k: list(v) for k, v in marks.items()},
            "standard": {k: list(v) for k, v in STANDARD.items()},
            "can_refine": g.can_refine(marks),
            "aims": cal.get("aims") or {},
            "heads": [{"id": f.id, "pan_range": f.type.pan_range, "tilt_range": f.type.tilt_range,
                       "fine": f.type.has("pan_fine") and f.type.has("tilt_fine"),
                       "saved": saved[f.id].to_dict() if f.id in saved else None,
                       "mount": rig.head_mount(f.id)} for f in self.heads()],
            "solved": self.solved,
            "skipped": {f: sorted(m) for f, m in self.skipped.items() if m},
            "quick": {"aims": self.quick_aims, "result": self.quick_result},
            "lit": self.lit,
            "held": {f: list(v) for f, v in self.engine.position_override.items()},
            "points": [{"name": pt.name, "at": list(pt.at) if pt.at is not None else None,
                        "heads": sorted(pt.heads), "description": pt.description} for pt in rig.points.values()],
            "manual_mount": dict(rig.mount),
            "room_zones": [{**room_zone_dict(b), "black": b.black} for b in rig.room_zones],
            "safe_park": bool(rig.calibration.safe_park) if rig.calibration is not None else False,
            "blocked": self._blocked(),
        }

    def _blocked(self) -> str | None:
        try:
            self._guard()
        except ValueError as e:
            return str(e)
        return None

    # ------------------------------------------------------------------ actions

    def action(self, b: dict[str, Any]) -> dict[str, Any]:
        a = str(b.get("action", "status"))
        if a == "status":
            return self.status()
        if a == "close":
            self.close()
            return self.status()
        if a not in ("room_zone", "room_zone_delete", "room_zones", "safe_park", "mount"):  # rig edits: the store's gig
            self._guard()                                                         # lock still refuses them; a show may run
        fn = {"stage": self.set_stage, "marks": self.set_marks, "select": self.select, "aim": self.aim,
              "skip": self.skip, "solve": self.solve, "pick": self.pick, "check": self.check, "save": self.save,
              "quick_aim": self.quick_aim, "quick_solve": self.quick_solve, "quick_save": self.quick_save,
              "clear": self.clear, "mount": self.set_mount, "room_zone": self.put_room_zone,
              "room_zone_delete": self.delete_room_zone, "room_zones": self.set_room_zones,
              "safe_park": self.set_safe_park}.get(a)
        if fn is None:
            raise ValueError("action: status, stage, marks, select, aim, skip, solve, pick, check, save, "
                             "quick_aim, quick_solve, quick_save, clear, mount, room_zone, room_zone_delete, room_zones, "
                             "safe_park or close")
        fn(b)
        return self.status()

    def set_stage(self, b: dict[str, Any]) -> None:
        cal = self._cal()
        cal["stage"] = {"width": float(b["width"]), "depth": float(b["depth"])}
        self._write(cal, "calibration: stage size")

    def set_marks(self, b: dict[str, Any]) -> None:
        if b.get("standard"):
            count = int(b.get("count") or (5 if b.get("m5") else 4))
            if count not in (3, 4, 5):
                raise ValueError("count: 3, 4 or 5 marks")
            marks: dict[str, Any] = dict(STANDARD_3) if count == 3 else dict(STANDARD)
            if count == 5:
                marks["M5"] = STANDARD_M5
        else:
            marks = dict(b.get("marks") or {})
        cal = self._cal()
        before = self._marks(cal)
        cal["marks"] = {str(k): [float(v[0]), float(v[1]), float(v[2]) if len(v) > 2 else 0.0] for k, v in marks.items()}
        # aims at marks that moved or went are no longer true
        same = {k for k, v in cal["marks"].items() if before.get(k) == (v[0], v[1], v[2])}
        keep = {f: {k: a for k, a in per.items() if k in same} for f, per in (cal.get("aims") or {}).items()}
        cal["aims"] = {f: per for f, per in keep.items() if per}
        if not cal["aims"]:
            cal.pop("aims")
        self.skipped = {f: {m for m in ms if m in same} for f, ms in self.skipped.items()}
        self.solved = {}
        self._write(cal, "calibration: marks")

    def select(self, b: dict[str, Any]) -> None:
        """Light this head (white) for aiming, held where it is (or at pan / tilt given, or mid-range).

        v10: with `mark`, every head with a saved aim at that mark goes to it, lit, so they all land on the mark
        together and a bad aim stands out; the picked head goes to its own saved aim if it has one, else where it
        was. Heads not aimed at the mark (or that skipped it) stay dark. `quick` uses the quick re-cal's aims.
        Positions go through the engine's override, so the rule layer still applies head limits (rule 8)."""
        fid = self._head(b["fixture"]).id
        given = (float(b["pan"]), float(b["tilt"])) if "pan" in b and "tilt" in b else None
        if b.get("mark") is None:
            if fid not in self.engine.position_override:
                pan, tilt = given or (0.5, 0.5)
                self.engine.override_position(fid, pan, tilt)
            self._light([fid])
            return
        mark = str(b["mark"])
        if mark not in self._marks():
            raise ValueError(f"no mark {mark!r}: set the marks first")
        aims: dict[str, Any] = self.quick_aims if b.get("quick") else (self._cal().get("aims") or {})
        heads = {f.id for f in self.heads()}
        at = {f: per[mark] for f, per in aims.items()
              if f in heads and mark in per and mark not in self.skipped.get(f, set())}
        others = []
        for f, a in at.items():
            if f != fid:
                self.engine.override_position(f, float(a[0]), float(a[1]))
                others.append(f)
        if fid in at:
            self.engine.override_position(fid, float(at[fid][0]), float(at[fid][1]))
        elif fid not in self.engine.position_override:  # where it last was: a held head stays put (as v9), so
            self.engine.override_position(fid, *(given or (0.5, 0.5)))  # a stale browser copy never moves it
        self._light([fid, *others])

    def aim(self, b: dict[str, Any]) -> None:
        """Store where this head points now (its held pan / tilt, full 16-bit precision) as aimed at `mark`.

        `edges` (wide beams): two or more [pan, tilt] taken with opposite edges of the beam on the mark (left and
        right, front and back); the aim is the middle of them, and the head is moved there so the spot shows it."""
        fid = self._head(b["fixture"]).id
        mark = str(b["mark"])
        cal = self._cal()
        if mark not in (cal.get("marks") or {}):
            raise ValueError(f"no mark {mark!r}: set the marks first")
        if b.get("edges") is not None:
            pan, tilt = edge_centre(b["edges"])
            self.engine.override_position(fid, pan, tilt)
            self.moved.add(fid)
        else:
            pan, tilt = (float(b["pan"]), float(b["tilt"])) if "pan" in b and "tilt" in b else self._current(fid)
        aims = cal.setdefault("aims", {})
        aims.setdefault(fid, {})[mark] = [round(pan, 6), round(tilt, 6)]
        self.skipped.get(fid, set()).discard(mark)
        self.solved.pop(fid, None)
        self._write(cal, f"calibration: {fid} aimed at {mark}")

    def skip(self, b: dict[str, Any]) -> None:
        """This head can't reach `mark`: forget any aim at it; it stays dark while the mark is picked (v10)."""
        fid, mark = self._head(b["fixture"]).id, str(b["mark"])
        cal = self._cal()
        if mark not in (cal.get("marks") or {}):
            raise ValueError(f"no mark {mark!r}")
        self.skipped.setdefault(fid, set()).add(mark)
        per = (cal.get("aims") or {}).get(fid) or {}
        if mark in per:
            del per[mark]
            if not per:
                del cal["aims"][fid]
            if not cal["aims"]:
                del cal["aims"]
            self.solved.pop(fid, None)
            self._write(cal, f"calibration: {fid} skips {mark}")

    def set_mount(self, b: dict[str, Any]) -> None:
        """Manual mount for a head (used when it isn't calibrated): floor / upright, hung, side_l, side_r, or ""
        to clear it."""
        fid = self._head(b["fixture"]).id
        m = str(b.get("mount") or "")
        data = self._data()
        mounts = dict(data.get("mount") or {})
        if m:
            mounts[fid] = m
        else:
            mounts.pop(fid, None)
        if mounts:
            data["mount"] = mounts
        else:
            data.pop("mount", None)
        self.app.store.put("rig", self.app.names[0], data, f"mount {fid}: {m or 'cleared'}")
        self.app.reload()

    # v9 E: room zones (rule 8) and safe park - plain rig edits, so not tied to the show being stopped
    def put_room_zone(self, b: dict[str, Any]) -> None:
        """Add or replace a room zone by name (`old_name` renames)."""
        from .stagecal import parse_room_zones

        z = dict(b.get("zone") or {})
        box = parse_room_zones([z])[0]  # a readable error before the rig check
        data = self._data()
        old = {box.name, str(b.get("old_name") or box.name)}
        zones = [x for x in data.get("room_zones") or [] if isinstance(x, dict) and x.get("name") not in old]
        data["room_zones"] = [*zones, room_zone_dict(box)]
        self.app.store.put("rig", self.app.names[0], data, f"room zone {box.name}")
        self.app.reload()

    def set_room_zones(self, b: dict[str, Any]) -> None:
        """v10 zone editor (auto-save, undo / redo): the whole list of room zones."""
        from .stagecal import parse_room_zones

        zs = b.get("zones")
        if not isinstance(zs, list):
            raise ValueError("zones: a list of room zones")
        boxes = parse_room_zones(zs)  # a readable error before the rig check
        data = self._data()
        if boxes:
            data["room_zones"] = [room_zone_dict(x) for x in boxes]
        else:
            data.pop("room_zones", None)
        self.app.store.put("rig", self.app.names[0], data, str(b.get("note") or "room zones"))
        self.app.reload()

    def delete_room_zone(self, b: dict[str, Any]) -> None:
        name = str(b["name"])
        data = self._data()
        zones = [x for x in data.get("room_zones") or [] if isinstance(x, dict) and x.get("name") != name]
        if len(zones) == len(data.get("room_zones") or []):
            raise ValueError(f"no room zone {name!r}")
        if zones:
            data["room_zones"] = zones
        else:
            data.pop("room_zones", None)
        self.app.store.put("rig", self.app.names[0], data, f"delete room zone {name}")
        self.app.reload()

    def set_safe_park(self, b: dict[str, Any]) -> None:
        cal = self._cal()
        if b.get("on"):
            cal["safe_park"] = True
        else:
            cal.pop("safe_park", None)
        self._write(cal, f"safe park {'on' if b.get('on') else 'off'}")

    def clear(self, b: dict[str, Any]) -> None:
        """Start again: drop the aims (marks and stage kept). The saved calibration stays until Save."""
        cal = self._cal()
        cal.pop("aims", None)
        self.solved, self.skipped = {}, {}
        self._write(cal, "calibration: aims cleared")

    def solve(self, b: dict[str, Any]) -> None:
        cal = self._cal()
        marks = self._marks(cal)
        out: dict[str, dict[str, Any]] = {}
        for fid, per in (cal.get("aims") or {}).items():
            fx = self._head(fid)
            aims = {k: (float(v[0]), float(v[1])) for k, v in per.items()}
            if len(aims) < 3:
                out[fid] = {"error": f"aim {fid} at {3 - len(aims)} more mark(s) (needs 3, 4 or more to check)"}
                continue
            try:
                s = g.solve(marks, aims, pan_range=fx.type.pan_range, tilt_range=fx.type.tilt_range,
                            refine=b.get("refine"), mount=self.rig.mount.get(fid))
            except g.CalibrationError as e:
                out[fid] = {"error": str(e)}
                continue
            warn = list(s.warnings)
            said = self.rig.mount.get(fid)
            if said and said != s.mount:
                warn.append(f"the aims solve as {MOUNT_WORDS[s.mount]} but its mount is set to {MOUNT_WORDS[said]}: "
                            "re-aim the marks (or change the mount if that's wrong)")
            if not (fx.type.has("pan_fine") and fx.type.has("tilt_fine")):
                warn.append("no fine pan / tilt channels: aims are 8-bit, so the result is rougher")
            out[fid] = {"pose": s.pose.to_dict(), "mount": s.mount, "error_cm": round(s.error_cm, 1),
                        "marks": {k: round(v, 1) for k, v in s.mark_error_cm.items()}, "flagged": s.flagged,
                        "marks_used": s.marks_used, "refined": s.refined_ranges, "warnings": warn,
                        "alternatives": [a.to_dict() for a in s.alternatives]}
        self.solved = out
        if not out:
            raise ValueError("no aims yet: aim each head at the marks first")

    def pick(self, b: dict[str, Any]) -> None:
        """3 marks can fit more than one place: use alternative `index` (from the solve) for this head instead.
        The one it replaces becomes an alternative, so picking again swaps back."""
        fid = self._head(b["fixture"]).id
        r = self.solved.get(fid)
        alts = list((r or {}).get("alternatives") or [])
        i = int(b.get("index", 0))
        if r is None or "pose" not in r or not 0 <= i < len(alts):
            raise ValueError(f"no other fit for {fid}: solve first")
        new = g.HeadPose.from_dict(alts[i])
        alts[i] = r["pose"]
        marks = self._marks()
        aims = {k: (float(v[0]), float(v[1])) for k, v in ((self._cal().get("aims") or {}).get(fid) or {}).items()}
        errs = {k: g.mark_error_cm(new, marks[k], a) for k, a in aims.items() if k in marks}
        rms = (sum(e * e for e in errs.values()) / len(errs)) ** 0.5 if errs else 0.0
        warn = [w for w in r["warnings"] if not w.startswith("the aims solve as")]
        said = self.rig.mount.get(fid)
        if said and said != new.mount:
            warn.append(f"this fit is {MOUNT_WORDS[new.mount]} but its mount is set to {MOUNT_WORDS[said]}")
        r.update({"pose": new.to_dict(), "mount": new.mount, "error_cm": round(rms, 1),
                  "marks": {k: round(v, 1) for k, v in errs.items()}, "alternatives": alts, "warnings": warn})

    def _poses(self) -> dict[str, g.HeadPose]:
        """Solved (not yet saved) poses over the saved ones."""
        out: dict[str, g.HeadPose] = {}
        if self.rig.calibration is not None:
            out.update({f: h.pose for f, h in self.rig.calibration.heads.items()})
        for fid, r in self.solved.items():
            if "pose" in r:
                out[fid] = g.HeadPose.from_dict(r["pose"])
        if self.quick_result:
            out.update({f: g.HeadPose.from_dict(p) for f, p in self.quick_result["poses"].items()})
        return out

    def check(self, b: dict[str, Any]) -> None:
        """Every calibrated head to one mark (or a point in metres): their beams should meet there."""
        if "at" in b:
            v = b["at"]
            target = (float(v[0]), float(v[1]), float(v[2]))
        else:
            marks = self._marks()
            mk = str(b.get("mark") or next(iter(marks), ""))
            if mk not in marks:
                raise ValueError(f"no mark {mk!r}")
            target = marks[mk]
        poses = self._poses()
        if not poses:
            raise ValueError("solve first: no head is calibrated yet")
        for fid, pose in poses.items():
            lim = self.rig.limit(fid)
            a = g.aim(pose, target, self.engine.position_override.get(fid), (lim.pan, lim.tilt))
            self.engine.override_position(fid, a.pan, a.tilt)
        self._light(list(poses))

    def save(self, b: dict[str, Any]) -> None:
        good = {f: r for f, r in self.solved.items() if "pose" in r}
        if not good:
            raise ValueError("nothing to save: solve first")
        cal = self._cal()
        heads = dict(cal.get("heads") or {})
        today = datetime.date.today().strftime("%d/%m/%Y")
        for fid, r in good.items():
            heads[fid] = {**r["pose"], "error_cm": r["error_cm"], "marks_used": r["marks_used"], "date": today}
        cal["heads"] = heads
        self._write(cal, f"calibration saved: {', '.join(sorted(good))}")
        self.solved = {}

    # quick re-cal: same rig, new room, 2 marks
    def quick_aim(self, b: dict[str, Any]) -> None:
        fid = self._head(b["fixture"]).id
        if self.rig.pose(fid) is None:
            raise ValueError(f"{fid} isn't calibrated yet: a quick re-cal needs a full calibration first")
        mark = str(b["mark"])
        if mark not in self._marks():
            raise ValueError(f"no mark {mark!r}")
        pan, tilt = (float(b["pan"]), float(b["tilt"])) if "pan" in b and "tilt" in b else self._current(fid)
        self.quick_aims.setdefault(fid, {})[mark] = (pan, tilt)
        self.quick_result = None

    def quick_solve(self, b: dict[str, Any]) -> None:
        cal = self.rig.calibration
        if cal is None or not cal.heads:
            raise ValueError("a quick re-cal needs a full calibration first")
        poses = {f: h.pose for f, h in cal.heads.items()}
        try:
            moved, (dx, dy, yaw), rms = g.quick_recal(poses, self._marks(), self.quick_aims)
        except g.CalibrationError as e:
            raise ValueError(str(e)) from e
        import math

        self.quick_result = {"poses": {f: p.to_dict() for f, p in moved.items()},
                             "moved": {"x": round(dx, 3), "y": round(dy, 3), "turn": round(math.degrees(yaw), 1)},
                             "error_cm": round(rms, 1)}

    def quick_save(self, b: dict[str, Any]) -> None:
        if not self.quick_result:
            raise ValueError("nothing to save: solve the quick re-cal first")
        cal = self._cal()
        heads = dict(cal.get("heads") or {})
        today = datetime.date.today().strftime("%d/%m/%Y")
        for fid, p in self.quick_result["poses"].items():
            heads[fid] = {**dict(heads.get(fid) or {}), **p, "date": today}
        cal["heads"] = heads
        self._write(cal, "calibration: quick re-cal saved")
        self.quick_aims, self.quick_result = {}, None

    def close(self) -> None:
        """Leave the wizard: release the heads and turn the wizard's light off."""
        for fid in self.moved:
            if fid in self.engine.position_override:
                self.engine.override_position(fid)
        if self.moved:
            self.engine.set_look(Look())
        self.lit, self.moved = [], set()
