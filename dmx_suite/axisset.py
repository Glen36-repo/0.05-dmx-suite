"""Axis set (v22 Part B): set a moving head's orientation from its measured position and three axis touches, from
the 3D window, without tape marks. Position comes from Setup (place3d, x / y / height); the mount (rig `mount:`) is
picked by the person first and never guessed.

Steps: start (the head lit white, held through the engine's position override so head limits, exclusion zones and
room zones still apply - rule 8), jog the beam onto each axis and Set it: Z (the yoke: straight down for a hung head,
the ceiling for an upright one, along the base for a side mount), then X (+x: stage left, the audience's right) and Y
(toward the audience or upstage, whichever wall is further away), each anywhere along the axis's line - the wall
ahead or the floor line under it (v22.2: line touches, no wall / floor choice); side mounts touch Z, Y and straight
down. Solve (`stagegeo.axis_pose`: degrees and cm per touch, amber over 2 degrees), Check front (v22.2: the head
aims at front centre, stage floor, with the unsaved pose - the only way to see a mirrored X or a wrong mount, which
fit the touches perfectly), Test (click anywhere: the head goes there with the unsaved pose), Save
(`calibration: heads: <head>` with `source: axis`, the facing written
to place3d), Copy to pair (the pose mirrored about x = 0 for the partner head, `source: approx`).

A touch is the head's output pan / tilt when Set is pressed (after rule 8, 16-bit where the type has fine channels);
a head held back by rule 8 at Set is refused. Touches are kept per head until Save, Cancel or Clear, so switching
heads and closing the panel keeps them. Refused without a mount, while a show or the Autopilot runs, and under gig
lock (the calibration session's guard). Actions ride on the calibration session: axis_set_start, axis_set_touch,
axis_set_solve, axis_set_test, axis_set_check_front, axis_set_save, axis_set_cancel, axis_set_copy_pair.
"""

from __future__ import annotations

import datetime
from typing import Any

from . import stagegeo as g

NO_MOUNT = "Set how this light is mounted first"
LIMITED = "This head is limited here: move the limit or pick another spot"
FRONT_CENTRE = (0.0, 0.0, 0.0)  # v22.2 Check: front edge of the stage, centre, on the floor


class AxisSet:
    def __init__(self, cal: Any) -> None:
        self.cal = cal  # the calibration session (calibration.Calibrator)
        self.head: str | None = None
        self.touches: dict[str, dict[str, tuple[str, tuple[float, float]]]] = {}  # head -> axis -> (ref, (pan, tilt))
        self.pan_sign: dict[str, float] = {}  # head -> sign from a stand / earlier pose (then Y isn't needed)
        self.result: dict[str, g.AxisFit] = {}

    @property
    def app(self) -> Any:
        return self.cal.app

    @property
    def rig(self) -> Any:
        return self.cal.rig

    # ------------------------------------------------------------------ helpers

    def position(self, fid: str) -> g.Vec3:
        return self.cal.beam.position(fid)

    def _facing(self, fid: str) -> float:
        from .place3d import placements

        return float(placements(self.rig)[fid].get("face") or 0.0)

    def room(self) -> dict[str, float]:
        from .place3d import ROOM_DEFAULT, stage_size

        room = dict(getattr(self.rig, "room", None) or ROOM_DEFAULT)
        return {**{k: float(v) for k, v in room.items() if k in ("ceiling",) and v}, **stage_size(self.rig)}

    def y_dir(self, fid: str) -> float:
        """Y points at whichever end wall is further from the head: toward the audience (-1) or upstage (+1)."""
        depth = self.room()["depth"]
        return -1.0 if self.position(fid)[1] > depth / 2 else 1.0

    def _need(self, fid: Any) -> str:
        f = self.cal._head(fid).id
        if self.head != f:
            raise ValueError(f"start an Axis set on {f} first")
        return f

    def output(self, fid: str) -> tuple[float, float]:
        """Where the head points now: its output pan / tilt (after rule 8), 16-bit where the type has fine channels."""
        v = self.app.head_output(fid)
        return (v["out"]["pan"], v["out"]["tilt"])

    def drop(self, fid: str) -> None:
        """Forget a head's touches (Clear calibration)."""
        self.touches.pop(fid, None)
        self.result.pop(fid, None)
        self.pan_sign.pop(fid, None)

    def status(self) -> dict[str, Any]:
        out: dict[str, Any] = {"head": self.head,
                               "touches": {f: {a: {"ref": r, "pan": p[0], "tilt": p[1]} for a, (r, p) in ts.items()}
                                           for f, ts in self.touches.items() if ts}}
        fid = self.head
        if fid is not None:
            mount = self.rig.mount.get(fid)
            out["mount"] = mount
            out["pos"] = [round(v, 3) for v in self.position(fid)]
            out["steps"] = list(g.axis_steps(mount)) if mount in g.MATCH_AXES else []
            out["y_dir"] = self.y_dir(fid)
            out["pan_sign"] = self.pan_sign.get(fid)
            out["readout"] = self.app.head_output(fid)
            r = self.result.get(fid)
            if r is not None:
                out["result"] = {"pose": r.pose.to_dict(), "facing": round(r.facing, 1), "error_deg": r.error_deg,
                                 "error_cm": r.error_cm, "square": r.square, "pan_invert": r.pan_invert,
                                 "warnings": r.warnings, "good": all(r.square.values())}
        return out

    # ------------------------------------------------------------------ actions

    def start(self, b: dict[str, Any]) -> None:
        fid = self.cal._head(b["fixture"]).id
        if not self.rig.mount.get(fid):
            raise ValueError(NO_MOUNT)
        if self.cal.beam.head:
            self.cal.beam.head, self.cal.beam.marks, self.cal.beam.result = None, {}, None
        self.head = fid
        frm = b.get("from")
        pose = self.rig.pose(fid)
        if frm in ("stand", "pose") and pose is not None:  # a stand / earlier pose knows which way pan turns
            self.pan_sign[fid] = 1.0 if pose.pan_range >= 0 else -1.0
        elif frm not in (None, "", "stand", "pose"):
            raise ValueError("from: stand or pose")
        self.touches.setdefault(fid, {})
        cur = self.app.engine.position_override.get(fid)
        sel: dict[str, Any] = {"fixture": fid}
        if cur is None and pose is not None:  # start pointing along Z with the pose we have
            a = g.aim(pose, g.add(pose.pos, g.MATCH_AXES[self.rig.mount[fid]]))
            sel.update(pan=a.pan, tilt=a.tilt)
        self.cal.select(sel)  # lit white, held (rule 8 applies to every move)

    def touch(self, b: dict[str, Any]) -> None:
        fid = self._need(b["fixture"])
        axis = str(b.get("axis", ""))
        steps = g.axis_steps(str(self.rig.mount[fid]))
        if axis not in steps:
            raise ValueError(f"axis: {', '.join(steps)}")
        ref = str(b.get("ref") or ("line" if axis in ("x", "y") else axis))
        if axis in ("x", "y") and ref not in g.AXIS_REFS:
            raise ValueError("ref: line")
        if "pan" in b and "tilt" in b:
            self.app.engine.override_position(fid, float(b["pan"]), float(b["tilt"]))
            self.app.engine.tick()
        if fid in self.app.engine.rules.clamped:
            raise ValueError(LIMITED)
        self.touches.setdefault(fid, {})[axis] = (ref, self.output(fid))
        self.result.pop(fid, None)

    def untouch(self, b: dict[str, Any]) -> None:
        fid = self._need(b["fixture"])
        self.touches.get(fid, {}).pop(str(b.get("axis", "")), None)
        self.result.pop(fid, None)

    def solve(self, b: dict[str, Any]) -> None:
        fid = self._need(b["fixture"])
        t = self.rig.patch.fixtures[fid].type
        try:
            self.result[fid] = g.axis_pose(self.position(fid), str(self.rig.mount[fid]), self.touches.get(fid, {}),
                                           pan_range=t.pan_range, tilt_range=t.tilt_range, y_dir=self.y_dir(fid),
                                           pan_sign=self.pan_sign.get(fid), face_deg=self._facing(fid),
                                           room=self.room())
        except g.CalibrationError as e:
            raise ValueError(str(e)) from e

    def test(self, b: dict[str, Any]) -> None:
        """Point the head at a spot with the unsaved pose (held; rule 8 still applies)."""
        fid = self._need(b["fixture"])
        r = self.result.get(fid)
        if r is None:
            raise ValueError("solve first")
        at = b.get("at")
        if not isinstance(at, (list, tuple)) or len(at) != 3:
            raise ValueError("at: [x, y, z] in metres")
        lim = self.rig.limit(fid)
        a = g.aim(r.pose, (float(at[0]), float(at[1]), float(at[2])), self.app.engine.position_override.get(fid),
                  (lim.pan, lim.tilt))
        self.app.engine.override_position(fid, a.pan, a.tilt)

    def check_front(self, b: dict[str, Any]) -> None:
        """v22.2: aim at front centre, stage floor, with the unsaved pose - the spot should land on the centre mark."""
        self.test({**b, "at": list(FRONT_CENTRE)})

    def _write_pose(self, data: dict[str, Any], fid: str, entry: dict[str, Any], facing: float | None) -> None:
        cal = dict(data.get("calibration") or {})
        heads = dict(cal.get("heads") or {})
        heads[fid] = entry
        cal["heads"] = heads
        data["calibration"] = cal
        places = dict(data.get("place3d") or {})
        if facing is not None and fid in places:
            places[fid] = {**places[fid], "face": round(facing, 1)}
            data["place3d"] = places

    def save(self, b: dict[str, Any]) -> None:
        fid = self._need(b["fixture"])
        r = self.result.get(fid)
        if r is None:
            raise ValueError("solve first")
        data = self.cal._data()
        entry = {**r.pose.to_dict(), "source": "axis",
                 "touches": {a: ref for a, (ref, _) in self.touches[fid].items()},
                 "error_deg": [r.error_deg[a] for a in self.touches[fid]],
                 "date": datetime.date.today().strftime("%d/%m/%Y")}
        old = ((data.get("calibration") or {}).get("heads") or {}).get(fid) or {}
        if old.get("stand"):
            entry["stand"] = old["stand"]
        self._write_pose(data, fid, entry, r.facing)
        self.app.store.put("rig", self.app.names[0], data, f"axis set saved: {fid}")
        self.app.reload()
        self.drop(fid)
        self.head = None

    def copy_pair(self, b: dict[str, Any]) -> None:
        """The head's pose (just solved, else saved) mirrored about x = 0 onto its partner, badged Approximate."""
        fid = self.cal._head(b["fixture"]).id
        to = self.cal._head(b["to"]).id
        if to == fid:
            raise ValueError("pick the other head of the pair")
        r = self.result.get(fid)
        pose = r.pose if r is not None else self.rig.pose(fid)
        if pose is None:
            raise ValueError(f"{fid} has no pose yet: solve or save its Axis set first")
        m = g.mirror_pose(pose)
        t = self.rig.patch.fixtures[to].type
        m = g.HeadPose(m.pos, m.rot, m.tilt_zero, abs(t.pan_range) * (1 if m.pan_range >= 0 else -1), t.tilt_range)
        data = self.cal._data()
        self._write_pose(data, to, {**m.to_dict(), "source": "approx",
                                    "date": datetime.date.today().strftime("%d/%m/%Y")}, None)
        mounts = dict(data.get("mount") or {})
        if self.rig.mount.get(fid):
            mounts[to] = self.rig.mount[fid]
            data["mount"] = mounts
        self.app.store.put("rig", self.app.names[0], data, f"axis set copied: {fid} -> {to}")
        self.app.reload()

    def cancel(self, b: dict[str, Any]) -> None:
        fid = self.head
        if b.get("fixture"):
            fid = str(b["fixture"])
        if fid is not None:
            self.drop(fid)
        self.head = None
        self.cal.close()
