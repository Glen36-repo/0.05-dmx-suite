"""v9 Part E: room zones - boxes in the room (metres) no beam may pass through (rule 8, after the head limits
and the v7 pad zones), for every calibrated head.

A head's beam is the segment from the head to where it meets the floor (`stagegeo.beam_segment`). Each frame a
head's target goes through its RoomFollower:

- Nothing in the way (the target's beam and every step of the move there are clear): the target, unchanged
  and at full speed, exactly as without room zones.
- Something in the way: the head moves at most `speed` (share of the range a second) a frame. It takes the
  straight step if that's clear, else a step turned 15, 30 ... 165 degrees to one side, then the other, keeping
  to the side it chose (hysteresis: it never flips across a zone). It lets go once the straight move is clear.
- Target inside a zone: the head only takes steps that bring it closer, so it stops at the edge on the side it
  came from, and goes round when the target comes out.
- `black: true` boxes don't move the head; its colour is off while its beam crosses one.
- v26 B3 `type: allowed` zones: while any exists, a beam must land inside one (its end - where it meets the floor,
  else 30 m out - inside the zone's floor outline); leaving counts as blocked, so the head stops at the edge.

Steps are checked about every 0.4 % of the range, so the line between two frames never cuts through a zone.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

from . import stagegeo as g

STEP_CHECK = 0.004  # check a move every this much of the range
TURNS = tuple(range(15, 180, 15))  # degrees tried when the straight step is blocked
DT_DEFAULT = 0.025


class RoomFollower:
    def __init__(self, pose: g.HeadPose, boxes: Sequence[g.Box], speed: float, limits: g.Limits) -> None:
        self.pose = pose
        self.m = pose.matrix
        self.solid = [b for b in boxes if not b.black and not getattr(b, "allowed", False)]
        self.black_boxes = [b for b in boxes if b.black]
        self.allowed = [b for b in boxes if getattr(b, "allowed", False)]  # v26 B3
        self.speed = speed
        self.lim = limits
        self.out: tuple[float, float] | None = None
        self.t: float | None = None
        self.engaged = False
        self.side = 1.0

    # ------------------------------------------------------------------ the beam

    def _segment(self, p: tuple[float, float]) -> tuple[g.Vec3, g.Vec3]:
        d = g.mat_vec(self.m, g.head_dir(p[0], p[1], self.pose))
        a = self.pose.pos
        b = g.add(a, g.scale(d, 30.0))
        if d[2] < -1e-9:
            s = -a[2] / d[2]
            if 0 < s < 30.0:
                b = g.add(a, g.scale(d, s))
        return a, b

    def _hits(self, p: tuple[float, float], boxes: Sequence[g.Box]) -> bool:
        if not boxes:
            return False
        a, b = self._segment(p)
        return any(g.segment_hits_box(a, b, bx) for bx in boxes)

    def inside_allowed(self, p: tuple[float, float]) -> bool:
        """v26 B3: no allowed zones, or the beam lands inside one."""
        if not self.allowed:
            return True
        end = self._segment(p)[1]
        return any(bx.footprint(end) for bx in self.allowed)

    def clear(self, p: tuple[float, float]) -> bool:
        return not self._hits(p, self.solid) and self.inside_allowed(p)

    def black(self, p: tuple[float, float]) -> bool:
        return self._hits(p, self.black_boxes)

    def path_clear(self, a: tuple[float, float], b: tuple[float, float]) -> bool:
        d = math.hypot(b[0] - a[0], b[1] - a[1])
        n = max(1, math.ceil(d / STEP_CHECK))
        return all(self.clear((a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n)) for i in range(1, n + 1))

    def _clamp(self, p: tuple[float, float]) -> tuple[float, float]:
        (plo, phi), (tlo, thi) = self.lim
        return (min(max(p[0], plo), phi), min(max(p[1], tlo), thi))

    def _nearest_clear(self, p: tuple[float, float]) -> tuple[float, float]:
        if self.clear(p):
            return p
        for k in range(1, 101):
            r = 0.005 * k
            for j in range(36):
                a = 2 * math.pi * j / 36
                c = self._clamp((p[0] + r * math.cos(a), p[1] + r * math.sin(a)))
                if self.clear(c):
                    return c
        return p

    # ------------------------------------------------------------------ one frame

    def step(self, target: tuple[float, float], now: float) -> tuple[float, float]:
        dt = DT_DEFAULT if self.t is None else min(0.25, max(0.0, now - self.t))
        self.t = now
        if self.out is None:
            self.out = self._nearest_clear(target)
            self.engaged = self.out != target
            return self.out
        last = self.out
        if not self.engaged and self.path_clear(last, target):
            self.out = target
            return target
        self.engaged = True
        d = math.hypot(target[0] - last[0], target[1] - last[1])
        reach = self.speed * dt
        if d <= 1e-9:
            self.engaged = False
            return last
        if d <= reach and self.path_clear(last, target):
            self.out, self.engaged = target, False
            return target
        if reach <= 0:
            return last
        inside = not self.clear(target)
        ux, uy = (target[0] - last[0]) / d, (target[1] - last[1]) / d
        length = min(reach, d)
        for ang in (0, *(self.side * a for a in TURNS), *(-self.side * a for a in TURNS)):
            r = math.radians(ang)
            vx, vy = ux * math.cos(r) - uy * math.sin(r), ux * math.sin(r) + uy * math.cos(r)
            c = self._clamp((last[0] + vx * length, last[1] + vy * length))
            if c == last or not self.path_clear(last, c):
                continue
            if inside and math.hypot(target[0] - c[0], target[1] - c[1]) >= d - 1e-9:
                continue  # target in a zone: hold at the edge rather than wander round it
            if ang:
                self.side = 1.0 if ang > 0 else -1.0
            self.out = c
            return c
        return last  # boxed in: hold


def followers(rig: Any) -> dict[str, RoomFollower]:
    """A RoomFollower per calibrated head when the rig has room zones (none otherwise: output unchanged)."""
    boxes = getattr(rig, "room_zones", None) or []
    cal = getattr(rig, "calibration", None)
    if not boxes or cal is None:
        return {}
    out = {}
    for fid, h in cal.heads.items():
        if fid in rig.present:
            lim = rig.limit(fid)
            out[fid] = RoomFollower(h.pose, boxes, rig.zone_speed, (lim.pan, lim.tilt))
    return out
