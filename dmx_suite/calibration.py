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
import math
from typing import Any

from . import stagegeo as g
from .look import FixtureLook, Look

STANDARD = {"M1": (-1.0, 1.0, 0.0), "M2": (1.0, 1.0, 0.0), "M3": (1.0, 3.0, 0.0), "M4": (-1.0, 3.0, 0.0)}
STANDARD_M5 = (0.0, 3.5, 0.0)
WHITE = {e: 1.0 for e in ("red", "green", "blue", "white")}
STAND_ACTIONS = {"stands": (), "save_stand": ("name", "fixture"), "apply_stand": ("fixture", "stand"),
                 "rename_stand": ("name", "new_name"), "delete_stand": ("name",)}  # v22 (stands.py)


class Calibrator:
    def __init__(self, app: Any) -> None:
        self.app = app
        self.lit: list[str] = []  # heads the wizard has lit now
        self.moved: set[str] = set()  # heads the wizard has held (all released on close)
        self.solved: dict[str, dict[str, Any]] = {}  # head -> solve result, until Save
        self.quick_aims: dict[str, dict[str, tuple[float, float]]] = {}
        self.quick_result: dict[str, Any] | None = None
        self.skipped: dict[str, set[str]] = {}  # v10: head -> marks it can't reach (this session)
        from .beammatch import BeamMatch

        self.beam = BeamMatch(self)  # v14: two-mark beam match from the 3D window
        from .axisset import AxisSet

        self.axis = AxisSet(self)  # v22: Axis set from the 3D window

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

    def _write(self, cal: dict[str, Any] | None, note: str, synced: tuple[str, ...] = ()) -> None:
        data = self._data()
        if cal:
            data["calibration"] = cal
        else:
            data.pop("calibration", None)
        if synced and cal:  # #103: the saved heads' 3D places follow their calibration (pose and face)
            from .place3d import head_size, sync_place

            for fid in synced:
                sync_place(data, fid, g.HeadPose.from_dict(cal["heads"][fid]), head_size(self.rig, fid))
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
        """v26.1: `stage` is the rig's one stage size (stage plan, Layout, 3D Stage; `stage_set` when the rig has
        `stage_size:`); stage points and room zones are no longer here (show-wide: 3D Setup › Points & zones, MCP
        list_points / list_room_zones)."""
        from .place3d import aim_check, stage_size
        from .stagecal import pose_warnings

        cal = self._cal()
        rig = self.rig
        marks = self._marks(cal)
        saved = rig.calibration.heads if rig.calibration is not None else {}
        return {
            "stage": stage_size(rig),
            "stage_set": getattr(rig, "stage_dims", None) is not None,
            "marks": {k: list(v) for k, v in marks.items()},
            "standard": {k: list(v) for k, v in STANDARD.items()},
            "can_refine": g.can_refine(marks),
            "aims": cal.get("aims") or {},
            "heads": [{"id": f.id, "pan_range": f.type.pan_range, "tilt_range": f.type.tilt_range,
                       "fine": f.type.has("pan_fine") and f.type.has("tilt_fine"),
                       "saved": saved[f.id].to_dict() if f.id in saved else None,
                       # #101: Approximate when copied / stand / edited or with no measured error
                       "status": ("approximate" if saved[f.id].approximate else "calibrated") if f.id in saved else "not_set",
                       "mount": rig.head_mount(f.id)} for f in self.heads()],
            "warnings": pose_warnings(rig),  # #101 / #103
            "pose_check": aim_check(rig),  # G10: DMX sent vs the 3D view's beam, per head (worst point, ok <= 1°)
            "solved": self.solved,
            "skipped": {f: sorted(m) for f, m in self.skipped.items() if m},
            "quick": {"aims": self.quick_aims, "result": self.quick_result},
            "lit": self.lit,
            "held": {f: list(v) for f, v in self.engine.position_override.items()},
            "points_and_zones": "show-wide: 3D Setup › Points & zones (/3d?setup=pz); MCP list_points / list_room_zones",
            "manual_mount": dict(rig.mount),
            "safe_park": rig.safe_park,  # v26 B3: the show's setting (points.yaml), else the calibration's
            "blocked": self._blocked(),
            "beam_match": self.beam.status(),  # v14
            "axis_set": self.axis.status(),  # v22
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
        # rig edits (the store's gig lock still refuses them; a show may run) and letting go of a beam match
        if a in STAND_ACTIONS:  # v22 stand presets: data only (no lights move); gig lock refuses the changes
            from . import stands

            r = getattr(stands, a)(self.app, *[b.get(k) for k in STAND_ACTIONS[a]]) if a != "stands" else {}
            return {**self.status(), "stands": stands.status(self.app), "result": r}
        if a == "clear_heads":  # v22: data only (lights don't move); the gig lock refuses it
            from .clearcal import clear_heads

            r = clear_heads(self.app, b.get("heads", b.get("fixture") or "all"), keep_position=b.get("keep_position", True)
                            is not False, dry_run=bool(b.get("dry_run")))
            return {**self.status(), "result": r}
        if a == "edit_pose":  # #107: data only (lights don't move); the gig lock refuses it
            return {**self.status(), "result": self.edit_pose(b)}
        if a not in ("room_zone", "room_zone_delete", "room_zones", "safe_park", "beam_match_cancel", "axis_set_cancel"):
            self._guard()
        fn = {"stage": self.set_stage, "marks": self.set_marks, "select": self.select, "aim": self.aim,
              "skip": self.skip, "solve": self.solve, "check": self.check, "save": self.save,
              "quick_aim": self.quick_aim, "quick_solve": self.quick_solve, "quick_save": self.quick_save,
              "clear": self.clear, "mount": self.set_mount, "room_zone": self.put_room_zone,
              "room_zone_delete": self.delete_room_zone, "room_zones": self.set_room_zones,
              "safe_park": self.set_safe_park,
              # v14 two-mark beam match (beammatch.py)
              "beam_match_start": self.beam.start, "beam_match_set": self.beam.set_mark,
              "beam_match_solve": self.beam.solve, "beam_match_test": self.beam.test,
              "beam_match_save": self.beam.save, "beam_match_cancel": self.beam.cancel,
              # v22 Axis set (axisset.py)
              "axis_set_start": self.axis.start, "axis_set_touch": self.axis.touch,
              "axis_set_untouch": self.axis.untouch, "axis_set_solve": self.axis.solve,
              "axis_set_test": self.axis.test, "axis_set_check_front": self.axis.check_front, "axis_set_save": self.axis.save,
              "axis_set_cancel": self.axis.cancel, "axis_set_copy_pair": self.axis.copy_pair,
              "head_jog": self.jog}.get(a)  # #107
        if fn is None:
            raise ValueError("action: status, stage, marks, select, aim, skip, solve, check, save, "
                             "quick_aim, quick_solve, quick_save, clear, mount, room_zone, room_zone_delete, room_zones, "
                             "safe_park, beam_match_start, beam_match_set, beam_match_solve, beam_match_test, "
                             "beam_match_save, beam_match_cancel, axis_set_start, axis_set_touch, axis_set_untouch, "
                             "axis_set_solve, axis_set_test, axis_set_check_front, axis_set_save, axis_set_cancel, "
                             "axis_set_copy_pair, head_jog, edit_pose or close")
        fn(b)
        if a == "head_jog":  # #107: the readout the pad shows
            return {**self.status(), "jog": self.app.head_output(str(b["fixture"]))}
        if a in ("room_zone", "room_zone_delete", "room_zones"):  # v26.1: the zone list only with a zone edit
            from .stagecal import room_zone_dict

            zones = [{**room_zone_dict(z), "black": z.black, "type": z.type} for z in self.rig.room_zones]
            return {**self.status(), "room_zones": zones}
        return self.status()

    def jog(self, b: dict[str, Any]) -> None:
        """#107: move the head being set up (Axis set or Beam match): `pan` / `tilt` whole steps (+ / -) of `step`
        coarse (one coarse DMX byte) or fine (one fine byte; one coarse byte on an 8-bit head), or to `to_pan` /
        `to_tilt` (0-1) or `to_dmx` {pan: [coarse, fine], tilt: [...]} as sent on the wire. Held through the engine's
        override, so rule 8 (limits, exclusion and room zones) applies at output."""
        fid = self._head(b["fixture"]).id
        if fid not in (self.axis.head, self.beam.head):
            raise ValueError(f"start an Axis set or Beam match on {fid} first: the jog moves the head being set up")
        t = self.rig.patch.fixtures[fid].type
        sixteen = t.has("pan_fine") and t.has("tilt_fine")
        step = str(b.get("step") or "coarse")
        if step not in ("coarse", "fine"):
            raise ValueError("step: coarse or fine")
        size = (256 / 65535 if sixteen else 1 / 255) if step == "coarse" else (1 / 65535 if sixteen else 1 / 255)
        cur = self.engine.position_override.get(fid) or self.axis.output(fid)
        pos = {"pan": float(cur[0]), "tilt": float(cur[1])}
        for axis, raw in (b.get("to_dmx") or {}).items():
            if axis not in pos or not isinstance(raw, list | tuple) or not 1 <= len(raw) <= 2:
                raise ValueError("to_dmx: {pan: [coarse, fine], tilt: [coarse, fine]}")
            c, f = int(raw[0]), int(raw[1]) if len(raw) > 1 else 0
            if not (0 <= c <= 255 and 0 <= f <= 255):
                raise ValueError("to_dmx: bytes 0-255")
            v = (c * 256 + f) / 65535 if sixteen else c / 255
            pos[axis] = 1.0 - v if t.invert(axis) else v
        for axis in ("pan", "tilt"):
            if b.get(f"to_{axis}") is not None:
                pos[axis] = float(b[f"to_{axis}"])
            if b.get(axis):
                pos[axis] += int(b[axis]) * size
            pos[axis] = min(1.0, max(0.0, pos[axis]))
        self.engine.override_position(fid, pos["pan"], pos["tilt"])
        self.engine.tick()

    def edit_pose(self, b: dict[str, Any]) -> dict[str, Any]:
        """#107: change one thing on a head's saved pose: `facing` (degrees, place3d convention), `tilt_zero` (0-1 of
        the tilt channel), `pan_invert` / `tilt_invert` (true: that axis runs the other way). Backed up (undo puts it
        back), saved as source `edited` (Approximate) and the 3D place follows."""
        fid = self._head(b["fixture"]).id
        pose = self.rig.pose(fid)
        if pose is None:
            raise ValueError(f"{fid} has no saved pose to edit: set it up first (axis_set_start)")
        new, did = pose, []
        if b.get("facing") is not None:
            try:
                new = g.turn_pose(new, float(b["facing"]))
            except g.CalibrationError as e:
                raise ValueError(str(e)) from e
            did.append(f"facing {float(b['facing']):g}°")
        if b.get("tilt_zero") is not None:
            tz = float(b["tilt_zero"])
            if not 0.0 <= tz <= 1.0:
                raise ValueError("tilt_zero: 0-1 of the tilt channel (where the beam is along the yoke)")
            new = g.HeadPose(new.pos, new.rot, tz, new.pan_range, new.tilt_range)
            did.append(f"tilt zero {tz:g}")
        if b.get("pan_invert"):
            new = g.HeadPose(new.pos, new.rot, new.tilt_zero, -new.pan_range, new.tilt_range)
            did.append("pan reversed")
        if b.get("tilt_invert"):  # tilt the other way = the head turned half way round on its yoke
            m = g.mat_mul(new.matrix, g.rotation((0.0, 0.0, math.pi)))
            new = g.HeadPose(new.pos, g.rotvec(m), new.tilt_zero, new.pan_range, new.tilt_range)
            did.append("tilt reversed")
        if not did:
            raise ValueError("give facing, tilt_zero, pan_invert or tilt_invert")
        data = self._data()
        old = ((data.get("calibration") or {}).get("heads") or {}).get(fid) or {}
        entry = {**new.to_dict(), "source": "edited", "date": datetime.date.today().strftime("%d/%m/%Y")}
        for k in ("stand", "touches"):
            if old.get(k):
                entry[k] = old[k]
        self.axis._write_pose(data, fid, entry, g.facing_of(new))
        bid = self.app.store.put("rig", self.app.names[0], data, f"calibration: {fid} edited ({', '.join(did)})")
        self.app.reload()
        return {"head": fid, "edited": did, "facing": round(g.facing_of(new), 1), "pose": new.to_dict(), "backup": bid}

    def set_stage(self, b: dict[str, Any]) -> None:
        """v26.1: the wizard's Stage step writes the rig's one stage size (`stage_size:`, as Layout and 3D Stage do);
        the calibration's own `stage` is no longer written (still read for an old rig without `stage_size:`)."""
        self.app.set_room({"stage_width": float(b["width"]), "stage_depth": float(b["depth"])})

    def set_marks(self, b: dict[str, Any]) -> None:
        if b.get("standard"):
            marks: dict[str, Any] = dict(STANDARD)
            if b.get("m5"):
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
        """Store where this head points now (its held pan / tilt, full 16-bit precision) as aimed at `mark`."""
        fid = self._head(b["fixture"]).id
        mark = str(b["mark"])
        cal = self._cal()
        if mark not in (cal.get("marks") or {}):
            raise ValueError(f"no mark {mark!r}: set the marks first")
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
        to clear it. v14: it's also the mount the beam match uses (never guessed). Changing it on a calibrated /
        matched head clears that head's pose (backed up): the old pose was for the old mount."""
        from .stagecal import MOUNT_ALIASES

        fid = self._head(b["fixture"]).id
        m = str(b.get("mount") or "")
        m = MOUNT_ALIASES.get(m, m)
        data = self._data()
        cal = dict(data.get("calibration") or {})
        heads = dict(cal.get("heads") or {})
        pose = self.rig.pose(fid)
        cleared = bool(m and pose is not None and pose.mount != m and fid in heads)
        if cleared:
            del heads[fid]
            cal["heads"] = heads
            if not heads:
                cal.pop("heads")
            data["calibration"] = cal
            if self.beam.head == fid:
                self.beam.head, self.beam.marks, self.beam.result = None, {}, None
        if m and self.rig.mount.get(fid) != m:  # v22: touches were for the old mount
            self.axis.drop(fid)
        mounts = dict(data.get("mount") or {})
        if m:
            mounts[fid] = m
        else:
            mounts.pop(fid, None)
        if mounts:
            data["mount"] = mounts
        else:
            data.pop("mount", None)
        self.app.store.put("rig", self.app.names[0], data,
                           f"mount {fid}: {m or 'cleared'}" + (" (its calibration cleared)" if cleared else ""))
        self.app.reload()

    # v9 E: room zones (rule 8) and safe park - plain rig edits, so not tied to the show being stopped
    def put_room_zone(self, b: dict[str, Any]) -> None:
        """Add or replace a room zone by name (`old_name` renames). v26 B3: zones are show-wide (points.yaml)."""
        z = dict(b.get("zone") or {})
        self.app.store.put_zone(z, b.get("old_name"))
        self.app.reload()

    def set_room_zones(self, b: dict[str, Any]) -> None:
        """v10 zone editor (auto-save, undo / redo): the whole list of room zones (v26: show-wide)."""
        zs = b.get("zones")
        if not isinstance(zs, list):
            raise ValueError("zones: a list of room zones")
        self.app.store.set_zones(zs, str(b.get("note") or "room zones"))
        self.app.reload()

    def delete_room_zone(self, b: dict[str, Any]) -> None:
        name = str(b["name"])
        if not any(z.name == name for z in self.rig.room_zones):
            raise ValueError(f"no room zone {name!r}")
        self.app.store.delete_zone(name)
        self.app.reload()

    def set_safe_park(self, b: dict[str, Any]) -> None:
        """v26 B3: safe park is a show setting (points.yaml); the calibration's old flag is dropped."""
        cal = self._cal()
        if "safe_park" in cal:
            cal.pop("safe_park", None)
            self._write(cal, "safe park moves to the show (points.yaml)")
        self.app.store.set_safe_park(bool(b.get("on")))
        self.app.reload()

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
                            refine=b.get("refine"))
            except g.CalibrationError as e:
                out[fid] = {"error": str(e)}
                continue
            warn = list(s.warnings)
            if not (fx.type.has("pan_fine") and fx.type.has("tilt_fine")):
                warn.append("no fine pan / tilt channels: aims are 8-bit, so the result is rougher")
            out[fid] = {"pose": s.pose.to_dict(), "mount": s.mount, "error_cm": round(s.error_cm, 1),
                        "marks": {k: round(v, 1) for k, v in s.mark_error_cm.items()}, "flagged": s.flagged,
                        "marks_used": s.marks_used, "refined": s.refined_ranges, "warnings": warn}
        self.solved = out
        if not out:
            raise ValueError("no aims yet: aim each head at the marks first")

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
        self._write(cal, f"calibration saved: {', '.join(sorted(good))}", tuple(good))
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
        self._write(cal, "calibration: quick re-cal saved", tuple(self.quick_result["poses"]))
        self.quick_aims, self.quick_result = {}, None

    def session_open(self) -> bool:
        """H: a calibration wizard, Axis set / Set up head or Beam match holding heads: held heads don't time out."""
        return bool(self.moved) or self.axis.head is not None or self.beam.head is not None

    def close(self) -> None:
        """Leave the wizard: release the heads and turn the wizard's light off."""
        for fid in self.moved:
            if fid in self.engine.position_override:
                self.engine.override_position(fid)
        if self.moved:
            self.engine.set_look(Look())
        self.lit, self.moved = [], set()
