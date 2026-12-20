"""Two-mark beam match (v14 Part C): set a moving head's orientation from the 3D window in under a minute, without
the full calibration wizard. Position comes from Setup (place3d); the mount (rig `mount:`) is set by the person first
and is never guessed; this solves which way the head faces, tilt zero and pan / tilt invert (stagegeo.match_pose).

Steps: start (the head lit white, held through the engine's position override so head limits and room zones still
apply - rule 8), jog it onto a spot and set that spot as mark 1, the same for mark 2 (and an optional 3rd), solve
(miss per mark; 15 cm or under is good), test (click anywhere: the head goes there with the unsaved pose), save
(`calibration: heads: <head>` with `source: match`, the facing written to place3d). Refused without a mount, while a
show or the Autopilot runs, and under gig lock. Actions ride on the calibration session (its guard, lighting,
backups): beam_match_start, beam_match_set, beam_match_solve, beam_match_test, beam_match_save, beam_match_cancel.
"""

from __future__ import annotations

import datetime
from typing import Any

from . import stagegeo as g

NO_MOUNT = "Set how this light is mounted first"
AMBIGUOUS = "Two ways round fit these marks: add a third mark to tell them apart"
CHECK_POSITION = "Still over 15 cm with three marks: check this light's measured position (x / y / height)"


class BeamMatch:
    def __init__(self, cal: Any) -> None:
        self.cal = cal  # the calibration session (calibration.Calibrator)
        self.head: str | None = None
        self.marks: dict[int, tuple[g.Vec3, tuple[float, float]]] = {}
        self.result: g.Match | None = None

    @property
    def app(self) -> Any:
        return self.cal.app

    @property
    def rig(self) -> Any:
        return self.cal.rig

    def status(self) -> dict[str, Any]:
        r = self.result
        out: dict[str, Any] = {"head": self.head, "marks": {k: {"at": list(at), "pan": a[0], "tilt": a[1]}
                                                            for k, (at, a) in sorted(self.marks.items())}}
        if self.head is not None:
            out["mount"] = self.rig.mount.get(self.head)
            out["pos"] = [round(v, 3) for v in self.position(self.head)]
            out["readout"] = self.app.head_output(self.head)  # v22: dmx / limited as sent
            held = self.app.engine.position_override.get(self.head)  # #102: the pad starts here
            out["held"] = [round(held[0], 6), round(held[1], 6)] if held is not None else None
        if r is not None:
            out["result"] = {"pose": r.pose.to_dict(), "miss_cm": [round(m, 1) for m in r.miss_cm],
                             "error_cm": round(r.error_cm, 1), "good": max(r.miss_cm) <= g.MATCH_GOOD_CM,
                             "pan_invert": r.pan_invert, "tilt_invert": r.tilt_invert, "facing": round(r.facing, 1),
                             "ambiguous": r.ambiguous}
            if r.ambiguous:
                out["result"]["good"] = False
                out["result"]["message"] = AMBIGUOUS
            if len(self.marks) >= 3 and max(r.miss_cm) > g.MATCH_GOOD_CM:
                out["result"]["message"] = CHECK_POSITION
        return out

    # ------------------------------------------------------------------ helpers

    def position(self, fid: str) -> g.Vec3:
        """Where the beam leaves the head: a calibrated head's pose position, else place3d + the lens offset."""
        pose = self.rig.pose(fid)
        if pose is not None:
            return pose.pos
        from .place3d import approx_pose, placements, type_figures

        t = self.rig.patch.fixtures[fid].type
        place = placements(self.rig)[fid]
        return approx_pose(place, self.rig.mount.get(fid), type_figures(t).get("size_m"), t.pan_range, t.tilt_range).pos

    def _facing(self, fid: str) -> float:
        from .place3d import placements

        return float(placements(self.rig)[fid].get("face") or 0.0)

    def _need(self, fid: Any) -> str:
        f = self.cal._head(fid).id
        if self.head != f:
            raise ValueError(f"start a beam match on {f} first")
        return f

    # ------------------------------------------------------------------ actions

    def start(self, b: dict[str, Any]) -> None:
        fid = self.cal._head(b["fixture"]).id
        if not self.rig.mount.get(fid):
            raise ValueError(NO_MOUNT)
        if self.head and self.head != fid:
            self.cancel({})
        self.head, self.marks, self.result = fid, {}, None
        self.cal.select({"fixture": fid})  # lit white, held (rule 8 applies to every move)

    def set_mark(self, b: dict[str, Any]) -> None:
        fid = self._need(b["fixture"])
        k = int(b.get("mark", len(self.marks) + 1))
        if k not in (1, 2, 3):
            raise ValueError("mark: 1, 2 or 3")
        at = b.get("at")
        if not isinstance(at, (list, tuple)) or len(at) != 3:
            raise ValueError("at: [x, y, z] in metres (the spot the beam is on)")
        pt = (float(at[0]), float(at[1]), float(at[2]))
        aim = (float(b["pan"]), float(b["tilt"])) if "pan" in b and "tilt" in b else self.cal._current(fid)
        others = [(m, a) for j, (m, a) in self.marks.items() if j != k]
        if others:
            t = self.rig.patch.fixtures[fid].type
            try:
                g.check_match_marks(self.position(fid), [*[m for m, _ in others], pt])
                g.check_match_aims([*[a for _, a in others], aim], t.pan_range, t.tilt_range)
            except g.CalibrationError as e:
                raise ValueError(str(e)) from e
        self.marks[k] = (pt, aim)
        self.result = None

    def solve(self, b: dict[str, Any]) -> None:
        fid = self._need(b["fixture"])
        if len(self.marks) < 2:
            raise ValueError("set two marks first")
        t = self.rig.patch.fixtures[fid].type
        ks = sorted(self.marks)
        try:
            self.result = g.match_pose(self.position(fid), str(self.rig.mount[fid]), self._facing(fid),
                                       [self.marks[k][0] for k in ks], [self.marks[k][1] for k in ks],
                                       pan_range=t.pan_range, tilt_range=t.tilt_range, tilt_zero=0.5)
        except g.CalibrationError as e:
            raise ValueError(str(e)) from e

    def test(self, b: dict[str, Any]) -> None:
        """Point the head at a spot with the unsaved pose (held; head limits and room zones still apply)."""
        fid = self._need(b["fixture"])
        if self.result is None:
            raise ValueError("solve first")
        at = b.get("at")
        if not isinstance(at, (list, tuple)) or len(at) != 3:
            raise ValueError("at: [x, y, z] in metres")
        lim = self.rig.limit(fid)
        a = g.aim(self.result.pose, (float(at[0]), float(at[1]), float(at[2])), self.app.engine.position_override.get(fid),
                  (lim.pan, lim.tilt))
        self.app.engine.override_position(fid, a.pan, a.tilt)

    def save(self, b: dict[str, Any]) -> None:
        fid = self._need(b["fixture"])
        r = self.result
        if r is None:
            raise ValueError("solve first")
        cal = self.cal._cal()
        heads = dict(cal.get("heads") or {})
        heads[fid] = {**r.pose.to_dict(), "source": "match", "error_cm": round(r.error_cm, 1),
                      "marks_used": len(self.marks), "date": datetime.date.today().strftime("%d/%m/%Y")}
        cal["heads"] = heads
        data = self.cal._data()
        data["calibration"] = cal
        from .place3d import head_size, sync_place

        sync_place(data, fid, r.pose, head_size(self.rig, fid))  # #103: pose (hung / upright) follows the mount
        places = dict(data.get("place3d") or {})
        if fid in places:  # the refined front of the base, for the 3D model (place3d is otherwise unused once matched)
            places[fid] = {**places[fid], "face": round(r.facing, 1)}
            data["place3d"] = places
        self.app.store.put("rig", self.app.names[0], data, f"beam match saved: {fid}")
        self.app.reload()
        self.head, self.marks, self.result = None, {}, None

    def cancel(self, b: dict[str, Any]) -> None:
        self.head, self.marks, self.result = None, {}, None
        self.cal.close()
