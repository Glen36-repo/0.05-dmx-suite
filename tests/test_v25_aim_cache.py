"""v25 Batch 1: aim performance (HeadPose.matrix cached, clamped aims remembered per pose)."""

from __future__ import annotations

import math
import random
import time

from dmx_suite import stagegeo as g

HUNG = (math.pi, 0.0, 0.0)


def _rand_case(rng: random.Random) -> tuple[g.HeadPose, g.Vec3, g.Limits]:
    rv = g.rotvec(g.mat_mul(g.rot_z(rng.uniform(-3.0, 3.0)), g.rotation(HUNG)))
    pose = g.HeadPose((rng.uniform(-3, 3), rng.uniform(-1, 4), rng.uniform(1.5, 4.0)), rv)
    target = (rng.uniform(-5, 5), rng.uniform(-2, 7), rng.uniform(0.0, 2.0))
    pc, tc = rng.uniform(0.2, 0.8), rng.uniform(0.3, 0.7)
    pw, tw = rng.uniform(0.02, 0.15), rng.uniform(0.02, 0.15)
    return pose, target, ((pc - pw, pc + pw), (tc - tw, tc + tw))


def test_matrix_is_worked_out_once_per_pose(monkeypatch):
    pose = g.HeadPose((0.0, 0.0, 3.0), HUNG)
    calls = []
    real = g.rotation
    monkeypatch.setattr(g, "rotation", lambda rv: calls.append(rv) or real(rv))
    m1, m2 = pose.matrix, pose.matrix
    assert m1 is m2 and len(calls) == 1
    assert m1 == real(HUNG)
    assert pose == g.HeadPose((0.0, 0.0, 3.0), HUNG) and hash(pose) == hash(g.HeadPose((0.0, 0.0, 3.0), HUNG))


def test_cached_and_uncached_clamped_aims_are_identical():
    rng = random.Random(25)
    seen = 0
    for _ in range(150):
        pose, target, limits = _rand_case(rng)
        g.clear_aim_cache()
        first = g.aim(pose, target, limits=limits)
        if first.reachable:
            continue
        seen += 1
        again = g.aim(pose, target, limits=limits, current=(limits[0][0], limits[1][1]))
        d = g.unit(g.mat_t_vec(pose.matrix, g.sub(target, pose.pos)))
        raw = g._grid_nearest(pose, d, limits, (0.5, pose.tilt_zero))
        assert first == again == raw
    assert seen > 50


def test_a_repeated_clamped_aim_is_quick():
    pose = g.HeadPose((0.0, 0.0, 3.0), HUNG)
    limits = ((0.45, 0.55), (0.5, 0.55))
    target = (4.0, 4.0, 0.0)
    g.clear_aim_cache()
    t0 = time.perf_counter()
    a = g.aim(pose, target, limits=limits)
    first = time.perf_counter() - t0
    assert not a.reachable
    n = 200
    t0 = time.perf_counter()
    for _ in range(n):
        assert g.aim(pose, target, limits=limits) == a
    each = (time.perf_counter() - t0) / n
    assert each < 1e-4, f"{each * 1e3:.3f} ms per repeated aim (first {first * 1e3:.2f} ms)"


def test_cache_is_bounded_per_pose_and_overall():
    g.clear_aim_cache()
    pose = g.HeadPose((0.0, 0.0, 3.0), HUNG)
    limits = ((0.45, 0.55), (0.5, 0.55))
    for i in range(10):
        g.aim(pose, (4.0 + i, 4.0, 0.0), limits=limits)
    assert len(g._near_cache[pose]) <= g._NEAR_PER_POSE
    for i in range(g._NEAR_POSES + 20):
        g.aim(g.HeadPose((0.001 * i, 0.0, 3.0), HUNG), (4.0, 4.0, 0.0), limits=limits)
    assert len(g._near_cache) <= g._NEAR_POSES


def test_changed_limits_or_pose_miss_the_cache():
    pose = g.HeadPose((0.0, 0.0, 3.0), HUNG)
    target = (4.0, 4.0, 0.0)
    a = g.aim(pose, target, limits=((0.45, 0.55), (0.5, 0.55)))
    b = g.aim(pose, target, limits=((0.40, 0.50), (0.5, 0.55)))
    assert b.pan <= 0.50 + 1e-9 and a != b
    moved = g.HeadPose((0.5, 0.0, 3.0), HUNG)
    c = g.aim(moved, target, limits=((0.45, 0.55), (0.5, 0.55)))
    d = g.unit(g.mat_t_vec(moved.matrix, g.sub(target, moved.pos)))
    assert c == g._grid_nearest(moved, d, ((0.45, 0.55), (0.5, 0.55)), (0.5, 0.5))
