# ruff: noqa: F811 - pytest fixtures imported from test_v13_decode are used as arguments
"""v13 Part D: the 3D view's geometry (js/view3d/geom3d.js, run in Node) against stagegeo.py - beam end on the
floor for 200 random poses / pan / tilt within 1 cm at 10 m, pool centre = the beam / plane hit, travel time, the
view's haze model, the room-zone test."""

import math
import random

import pytest
from test_v13_decode import NODE, node, run_js  # noqa: F401 - pytest fixtures: one Node worker per module

from dmx_suite import stagegeo as g

pytestmark = pytest.mark.skipif(NODE is None, reason="no Node to run the browser modules")


def _poses(n, seed=13):
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        rv = [rng.uniform(-math.pi, math.pi) for _ in range(3)]
        pos = [rng.uniform(-3, 3), rng.uniform(0, 4), rng.uniform(1.5, 4)]
        pr = rng.choice([540.0, 360.0, -540.0])  # v14: a negative pan range = pan runs the other way (beam match)
        pose = g.HeadPose(tuple(pos), tuple(rv), rng.uniform(0.4, 0.6), pr, rng.choice([270.0, 180.0]))
        out.append((pose, rng.random(), rng.random()))
    return out


def test_floor_hits_match_stagegeo_200_poses(run_js):
    poses = _poses(200)
    items = [{"pose": {"pos": list(p.pos), "rot": list(p.rot), "tilt_zero": p.tilt_zero, "pan_range": p.pan_range,
                       "tilt_range": p.tilt_range}, "pan": pan, "tilt": tilt} for p, pan, tilt in poses]
    got = run_js("view3d/geom3d.js", "floorHits", items)
    checked = 0
    for (p, pan, tilt), js in zip(poses, got):
        want = g.beam_hit(p, pan, tilt)
        if want is None:
            assert js is None
            continue
        assert js is not None
        dist = math.dist(p.pos, want)
        err = math.dist(want, js)
        assert err <= 0.01 * max(1.0, dist / 10), (err, dist)  # within 1 cm at 10 m
        checked += 1
    assert checked > 50


def test_pool_centre_is_the_beam_plane_hit(run_js):
    poses = _poses(60, seed=7)
    planes = [{"normal": [0, 0, 1], "offset": 0, "name": "floor"}, {"normal": [0, -1, 0], "offset": -4.0, "name": "wall"}]
    items = [{"pose": {"pos": list(p.pos), "rot": list(p.rot), "tilt_zero": p.tilt_zero, "pan_range": p.pan_range,
                       "tilt_range": p.tilt_range}, "pan": pan, "tilt": tilt, "deg": 15, "planes": planes}
             for p, pan, tilt in poses]
    got = run_js("view3d/geom3d.js", "pools", items)
    n = 0
    for (p, pan, tilt), js in zip(poses, got):
        hits = [h for h in (g.beam_hit(p, pan, tilt), g.beam_hit(p, pan, tilt, g.wall_plane(4.0))) if h is not None]
        if js is None:
            continue
        near = min(hits, key=lambda h: math.dist(p.pos, h))
        assert math.dist(near, js["centre"]) < 0.01
        dist = math.dist(p.pos, near)
        assert js["across"] == pytest.approx(dist * math.tan(math.radians(7.5)), rel=1e-6)
        assert js["along"] >= js["across"] - 1e-9  # stretched at shallow angles, never shrunk
        n += 1
    assert n > 20


def test_travel_and_haze_model(run_js):
    # full travel 2.5 s at speed 1: half the range in 1.25 s
    assert run_js("view3d/geom3d.js", "travel", 0.0, 0.5, 1.25, 2.5, 1) == pytest.approx(0.5)  # half way in 1.25 s
    assert run_js("view3d/geom3d.js", "travel", 0.0, 0.5, 0.5, 2.5, 1) == pytest.approx(0.2)
    slow = run_js("view3d/geom3d.js", "travel", 0.0, 1.0, 1.0, 2.5, 0)  # slowest: 10x the time
    assert slow == pytest.approx(1 / 25, abs=1e-6)
    h = 0.0
    for _ in range(4):  # the machine at full for 20 s fills the view's room
        h = run_js("view3d/geom3d.js", "hazeStep", h, 1.0, 5.0)
    assert 0.9 < h <= 1
    after = run_js("view3d/geom3d.js", "hazeStep", 0.8, 0.0, 180.0)
    assert after == pytest.approx(0.8 * math.exp(-1), abs=1e-6)  # decays over ~3 minutes, never from the machine


def test_room_zone_segment(run_js):
    box = {"x": [-4, 4], "y": [-6, 0], "z": [1, 2], "name": "Audience eyes"}
    assert run_js("view3d/geom3d.js", "segmentHitsZone", [0, 2, 3], [0, -3, 1.5], box) is True
    assert run_js("view3d/geom3d.js", "segmentHitsZone", [0, 2, 3], [0, 1, 0], box) is False
    for a, b in (([0, 2, 3], [0, -3, 1.5]), ([0, 2, 3], [0, 1, 0]), ([-5, -1, 1.5], [5, -1, 1.5])):
        py = g.segment_hits_box(tuple(a), tuple(b), g.Box((-4, 4), (-6, 0), (1, 2)))
        assert run_js("view3d/geom3d.js", "segmentHitsZone", a, b, box) is py
