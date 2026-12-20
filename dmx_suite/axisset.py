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
to place3d), Copy to pair (#101: mirrored about x = 0, or the same way round, for the partner head, `source: approx`).

A touch is the head's output pan / tilt when Set is pressed (after rule 8, 16-bit where the type has fine channels);
a head held back by rule 8 at Set is refused. Touches are kept per head until Save, Cancel or Clear, so switching
heads and closing the panel keeps them. Refused without a mount, while a show or the Autopilot runs, and under gig
lock (the calibration session's guard). Actions ride on the calibration session: axis_set_start, axis_set_touch,
axis_set_solve, axis_set_test, axis_set_check_front, axis_set_save, axis_set_cancel, axis_set_copy_pair.
"""

from __future__ import annotations

import datetime
import math
from typing import Any

from . import stagegeo as g

NO_MOUNT = "Set how this light is mounted first"
LIMITED = "This head is limited here: move the limit or pick another spot"
FRONT_CENTRE = (0.0, 0.0, 0.0)  # v22.2 Check: front edge of the stage, centre, on the floor
PAIR_FACE_DEG = 10.0  # #101: facings this close count as the same (or mirrored)
PAIR_ASK = ("Mirrored or same way round? Their mount and facing don't say: copy with how: mirrored (mounted as mirror "
            "images) or same (hung the same way round)")


class AxisSet:
    def __init__(self, cal: Any) -> None:
        self.cal = cal  # the calibration session (calibration.Calibrator)
        self.head: str | None = None
        self.touches: dict[str, dict[str, tuple[str, tuple[float, float]]]] = {}  # head -> axis -> (ref, (pan, tilt))
        self.pan_sign: dict[str, float] = {}  # head -> sign from a stand / earlier pose (then Y isn't needed)
        self.result: dict[str, g.AxisFit] = {}
        self.seeded: dict[str, set[str]] = {}  # #107: head -> axes taken from its saved pose (not touched yet)
        self.before: dict[str, g.HeadPose] = {}  # #107: head -> its saved pose at start (the change is reported)
        self.last_saved: dict[str, Any] | None = None  # #107: the last save and what it changed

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
        self.seeded.pop(fid, None)
        self.before.pop(fid, None)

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
            held = self.app.engine.position_override.get(fid)
            out["held"] = [round(held[0], 6), round(held[1], 6)] if held is not None else None  # #102: the pad starts here
            touched = self.touches.get(fid, {})
            out["seeded"] = sorted(self.seeded.get(fid, set()))  # #107: axes the saved pose stands in for
            out["solve_uses"] = sorted(self.used(fid))
            out["still_to_touch"] = [a for a in out["steps"] if a not in touched]
            out["can_solve"] = "z" in touched and (len(touched) >= 3 or (len(touched) == 2 and fid in self.pan_sign))
            r = self.result.get(fid)
            if r is not None:
                out["result"] = {"pose": r.pose.to_dict(), "facing": round(r.facing, 1), "error_deg": r.error_deg,
                                 "error_cm": r.error_cm, "square": r.square, "pan_invert": r.pan_invert,
                                 "warnings": r.warnings, "good": all(r.square.values()),
                                 "change": self.change(fid, r)}
        if self.last_saved is not None:
            out["last_saved"] = self.last_saved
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
        if frm not in (None, "", "stand", "pose"):
            raise ValueError("from: stand or pose")
        if frm == "pose" and pose is None:
            raise ValueError(f"{fid} has no saved pose: start without from and touch every axis")
        if frm in ("stand", "pose") and pose is not None:  # a stand / earlier pose knows which way pan turns
            self.pan_sign[fid] = 1.0 if pose.pan_range >= 0 else -1.0
        if pose is not None:
            self.before[fid] = pose
        if frm == "pose" and not self.touches.get(fid):  # #107: re-touch one axis, the saved pose stands in for the rest
            self.touches[fid] = self.seed(fid, pose)
            self.seeded[fid] = set(self.touches[fid])
        self.touches.setdefault(fid, {})
        cur = self.app.engine.position_override.get(fid)
        sel: dict[str, Any] = {"fixture": fid}
        if cur is None and pose is not None:  # start pointing along Z with the pose we have
            a = g.aim(pose, g.add(pose.pos, g.MATCH_AXES[self.rig.mount[fid]]))
            sel.update(pan=a.pan, tilt=a.tilt)
        self.cal.select(sel)  # lit white, held (rule 8 applies to every move)

    def seed(self, fid: str, pose: g.HeadPose) -> dict[str, tuple[str, tuple[float, float]]]:
        """#107: a touch per axis as the saved pose would make it: the pan / tilt that send its beam along the axis
        (straight out, level, for the line touches). Nothing moves; a real touch replaces one."""
        mount = str(self.rig.mount[fid])
        out: dict[str, tuple[str, tuple[float, float]]] = {}
        for axis in g.axis_steps(mount):
            d = g.axis_target(axis, mount, self.y_dir(fid))
            a = g.aim(pose, g.add(pose.pos, g.scale(d, 3.0)))
            out[axis] = ("line" if axis in ("x", "y") else axis, (round(a.pan, 6), round(a.tilt, 6)))
        return out

    def change(self, fid: str, r: g.AxisFit) -> dict[str, Any] | None:
        """#107: how far the solve moved the head from its saved pose: facing and tilt zero in degrees, pan direction,
        and per touched axis how far the old pose's beam for that touch is from the new one (degrees, cm at the spot)."""
        old = self.before.get(fid)
        if old is None:
            return None
        new = r.pose
        moved = {}
        for a, (ref, aim_) in self.used(fid).items():
            if a in self.seeded.get(fid, set()):
                continue
            deg = g.angle(g.beam(old, *aim_), g.beam(new, *aim_))
            throw = g._axis_throw(new, a, ref, aim_, self.room())
            moved[a] = {"deg": round(math.degrees(deg), 2), "cm": round(deg * throw * 100.0, 1)}
        df = (g.facing_of(new) - g.facing_of(old) + 180.0) % 360.0 - 180.0
        return {"facing_deg": round(df, 2), "tilt_zero_deg": round((new.tilt_zero - old.tilt_zero) * abs(new.tilt_range), 2),
                "pan_reversed": (new.pan_range >= 0) != (old.pan_range >= 0), "at_touches": moved}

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
        self.seeded.get(fid, set()).discard(axis)
        self.result.pop(fid, None)

    def untouch(self, b: dict[str, Any]) -> None:
        fid = self._need(b["fixture"])
        self.touches.get(fid, {}).pop(str(b.get("axis", "")), None)
        self.seeded.get(fid, set()).discard(str(b.get("axis", "")))
        self.result.pop(fid, None)

    def used(self, fid: str) -> dict[str, tuple[str, tuple[float, float]]]:
        """The touches the solve uses. #107: once a sideways axis is really touched, the saved pose's own sideways
        axes step aside (they carry the old facing it's correcting); its Z and pan direction stay."""
        ts = dict(self.touches.get(fid, {}))
        seeded = self.seeded.get(fid, set())
        if any(a != "z" and a not in seeded for a in ts):
            ts = {a: v for a, v in ts.items() if a == "z" or a not in seeded}
        return ts

    def solve(self, b: dict[str, Any]) -> None:
        fid = self._need(b["fixture"])
        t = self.rig.patch.fixtures[fid].type
        try:
            self.result[fid] = g.axis_pose(self.position(fid), str(self.rig.mount[fid]), self.used(fid),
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
        from .place3d import head_size, sync_place

        sync_place(data, fid, g.HeadPose.from_dict(entry), head_size(self.rig, fid))  # #103 / G10: pose, face, place
        if facing is not None and fid in (data.get("place3d") or {}):
            data["place3d"][fid]["face"] = round(facing, 1)

    def save(self, b: dict[str, Any]) -> None:
        fid = self._need(b["fixture"])
        r = self.result.get(fid)
        if r is None:
            raise ValueError("solve first")
        data = self.cal._data()
        seeded = self.seeded.get(fid, set())  # #107: axes the saved pose stood in for aren't touches
        real = [a for a in self.touches[fid] if a in r.error_deg and a not in seeded]
        if not real:
            raise ValueError("nothing re-touched: the saved pose is unchanged (touch the axis that's off, then solve)")
        entry = {**r.pose.to_dict(), "source": "axis",
                 "touches": {a: self.touches[fid][a][0] for a in real},
                 "error_deg": [r.error_deg[a] for a in real],
                 "date": datetime.date.today().strftime("%d/%m/%Y")}
        old = ((data.get("calibration") or {}).get("heads") or {}).get(fid) or {}
        if old.get("stand"):
            entry["stand"] = old["stand"]
        change = self.change(fid, r)
        self._write_pose(data, fid, entry, r.facing)
        bid = self.app.store.put("rig", self.app.names[0], data, f"axis set saved: {fid}")
        self.app.reload()
        self.drop(fid)
        self.head = None
        self.last_saved = {"head": fid, "backup": bid, "change": change, "error_deg": r.error_deg, "error_cm": r.error_cm}

    def pair_way(self, fid: str, to: str) -> str | None:
        """#101: mirrored or same way round, read from the two heads' mount and 3D facing; None when it can't tell
        (both facing the audience or straight back fit either, or neither fits): then the person says which."""
        from .place3d import placements

        ma, mb = self.rig.mount.get(fid), self.rig.mount.get(to)
        if not ma or not mb:
            return None
        if ma in ("side_l", "side_r") or mb in ("side_l", "side_r"):
            if ma == mb:
                return "same"
            return "mirrored" if {ma, mb} == {"side_l", "side_r"} else None
        if ma != mb:
            return None
        pl = placements(self.rig)
        fa, fb = float(pl[fid].get("face") or 0.0), float(pl[to].get("face") or 0.0)

        def near(a: float, b: float) -> bool:
            return abs((a - b + 180.0) % 360.0 - 180.0) <= PAIR_FACE_DEG

        same, mirrored = near(fa, fb), near(-fa, fb)
        if same == mirrored:
            return None
        return "same" if same else "mirrored"

    def _partner_pos(self, to: str, rot: g.Vec3, mirrored: g.Vec3) -> g.Vec3:
        """G10: where the partner's beam leaves it - its own saved 3D place plus the lens height up the copied pose's
        yoke axis; with no saved place, its own pose's origin, else the source's mirrored across the centreline."""
        from .place3d import beam_origin, head_size

        saved = (getattr(self.rig, "place3d", None) or {}).get(to)
        if saved is not None:
            return beam_origin(saved["at"], rot, head_size(self.rig, to))
        pose = self.rig.pose(to)
        return pose.pos if pose is not None else mirrored

    def copy_pair(self, b: dict[str, Any]) -> dict[str, Any]:
        """The head's pose (just solved, else saved) onto its partner, badged Approximate (#101): `how` mirrored (about
        x = 0, pan the other way) or same (the same rotation and pan direction at the partner's place). Without `how`
        it's read from the two heads' mount and facing, and refused when they don't say."""
        fid = self.cal._head(b["fixture"]).id
        to = self.cal._head(b["to"]).id
        if to == fid:
            raise ValueError("pick the other head of the pair")
        r = self.result.get(fid)
        pose = r.pose if r is not None else self.rig.pose(fid)
        if pose is None:
            raise ValueError(f"{fid} has no pose yet: solve or save its Axis set first")
        how = str(b.get("how") or "").strip().lower().replace(" ", "_") or None
        how = {"mirror": "mirrored", "same_way": "same", "same_way_round": "same"}.get(how or "", how)
        if how is None:
            how = self.pair_way(fid, to)
            if how is None:
                raise ValueError(PAIR_ASK)
            guessed = True
        elif how not in ("mirrored", "same"):
            raise ValueError("how: mirrored or same (way round)")
        else:
            guessed = False
        t = self.rig.patch.fixtures[to].type
        # G10: axis geometry only. same = as-is; mirrored = reflected about the head's own vertical axis (pan the
        # other way, facing mirrored) - the same rotation as a mirror about x = 0, but the position is the partner's
        m = g.mirror_pose(pose)
        sign = (1 if m.pan_range >= 0 else -1) if how == "mirrored" else (1 if pose.pan_range >= 0 else -1)
        base = m if how == "mirrored" else pose
        pos = self._partner_pos(to, base.rot, m.pos)
        m = g.HeadPose(pos, base.rot, base.tilt_zero, abs(t.pan_range) * sign, t.tilt_range)
        data = self.cal._data()
        self._write_pose(data, to, {**m.to_dict(), "source": "approx",
                                    "date": datetime.date.today().strftime("%d/%m/%Y")}, g.facing_of(m))
        mounts = dict(data.get("mount") or {})
        if m.mount in g.MATCH_AXES:
            mounts[to] = m.mount
            data["mount"] = mounts
        self.app.store.put("rig", self.app.names[0], data, f"axis set copied ({how}): {fid} -> {to}")
        self.app.reload()
        return {"from": fid, "to": to, "how": how, "read_from_facing": guessed}

    def cancel(self, b: dict[str, Any]) -> None:
        fid = self.head
        if b.get("fixture"):
            fid = str(b["fixture"])
        if fid is not None:
            self.drop(fid)
        self.head = None
        self.cal.close()
