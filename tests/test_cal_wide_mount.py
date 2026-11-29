# ruff: noqa: F811 - pytest fixtures imported from test_autopilot are used as arguments
"""Calibration fixes: wide beams aimed by their edges (the aim is the middle of them), and the mount set for every
head in the wizard and on the Heads page (a solve that disagrees with it says so)."""

import pytest
from test_autopilot import app  # noqa: F401 - pytest fixture
from test_calibration import TRUE, act, rig_file, start

from dmx_suite import stagegeo as g
from dmx_suite.calibration import STANDARD, Calibrator, edge_centre


def test_edge_centre():
    assert edge_centre([[0.4, 0.5], [0.6, 0.5]]) == pytest.approx((0.5, 0.5))
    assert edge_centre([[0.4, 0.5], [0.6, 0.5], [0.5, 0.42], [0.5, 0.58]]) == pytest.approx((0.5, 0.5))
    for bad in ([[0.5, 0.5]], [], "x", [[0.5], [0.5, 0.5]], [[1.2, 0.5], [0.5, 0.5]]):
        with pytest.raises(ValueError, match="edges"):
            edge_centre(bad)


def test_aim_by_edges_stores_the_middle_and_moves_the_head_there(app):
    start(app)
    act(app, "select", fixture="mh_a", mark="M1")
    s = act(app, "aim", fixture="mh_a", mark="M1", edges=[[0.40, 0.61], [0.46, 0.65]])
    assert s["aims"]["mh_a"]["M1"] == [0.43, 0.63]
    assert app.engine.position_override["mh_a"] == pytest.approx((0.43, 0.63))
    assert rig_file(app)["calibration"]["aims"]["mh_a"]["M1"] == [0.43, 0.63]
    with pytest.raises(ValueError, match="edges"):
        act(app, "aim", fixture="mh_a", mark="M2", edges=[[0.4, 0.6]])


def test_wide_beam_edges_calibrate_as_well_as_the_centre(app):
    """Edges taken a beam's half-width either side of the mark (in pan and in tilt) give the true aim back."""
    start(app)
    half = 0.012  # about 6.5° of pan on a 540° head: a wide spot
    for fid, pose in TRUE.items():
        act(app, "select", fixture=fid)
        for mk, m in STANDARD.items():
            a = g.aim(pose, m)
            act(app, "aim", fixture=fid, mark=mk, edges=[[a.pan - half, a.tilt], [a.pan + half, a.tilt],
                                                       [a.pan, a.tilt - half], [a.pan, a.tilt + half]])
    s = act(app, "solve")
    for fid in TRUE:
        r = s["solved"][fid]
        assert r["mount"] == "hung" and r["error_cm"] < 1 and r["flagged"] == []


def _aim_true(app):
    for fid, pose in TRUE.items():
        act(app, "select", fixture=fid)
        for mk, m in STANDARD.items():
            a = g.aim(pose, m)
            act(app, "aim", fixture=fid, mark=mk, pan=a.pan, tilt=a.tilt)


def test_solve_warns_when_the_aims_disagree_with_the_mount_set(app):
    start(app)
    act(app, "mount", fixture="mh_a", mount="hung")  # right
    act(app, "mount", fixture="mh_b", mount="upright")  # wrong: TRUE has both hung
    _aim_true(app)
    s = act(app, "solve")
    assert not any("mount is set" in w for w in s["solved"]["mh_a"]["warnings"])
    assert any("solve as hung but its mount is set to upright" in w for w in s["solved"]["mh_b"]["warnings"])
    assert s["manual_mount"] == {"mh_a": "hung", "mh_b": "upright"}


def test_mount_is_set_with_a_show_running_but_not_under_gig_lock(app):
    app.autopilot.set_on(True, app.t.t)
    s = act(app, "mount", fixture="mh_a", mount="side_l")
    assert s["manual_mount"] == {"mh_a": "side_l"} and app.engine.rig.head_mount("mh_a") == "side_l"
    assert rig_file(app)["mount"] == {"mh_a": "side_l"}
    s = act(app, "mount", fixture="mh_a", mount="")
    assert s["manual_mount"] == {} and "mount" not in rig_file(app)
    app.autopilot.set_on(False, app.t.t)
    app.set_gig_lock(True)
    with pytest.raises(Exception, match="(?i)gig lock|locked"):
        act(app, "mount", fixture="mh_a", mount="hung")


def test_edge_aim_keeps_the_rules_under_both_profiles():
    """Aiming by edges only moves the head (through the engine's override, so rule 8's limits still hold): no
    other light glows (rule 4), no haze (rule 5), MASTER still owns on / off (rule 1)."""
    from types import SimpleNamespace

    from rulecheck import rule_matrix

    def action(e, clock):
        data = {"calibration": {"marks": {k: list(v) for k, v in STANDARD.items()}}}
        fake = SimpleNamespace(engine=e, gig_lock=False, autopilot=SimpleNamespace(st=SimpleNamespace(on=False)),
                               ctl=SimpleNamespace(now=lambda: SimpleNamespace(mode="idle")), names=("test",),
                               store=SimpleNamespace(read=lambda kind, name: data, put=lambda *a: None),
                               reload=lambda: None)
        c = Calibrator(fake)
        c.action({"action": "select", "fixture": "mh_a", "pan": 0.3, "tilt": 0.6})
        c.action({"action": "aim", "fixture": "mh_a", "mark": "M1", "edges": [[0.2, 0.6], [0.3, 0.7]]})

    def after(e, clock):
        assert e.position_override["mh_a"] == pytest.approx((0.25, 0.65))

    rule_matrix(action, seconds=0.5, unused=("bar_1", "bar_2", "wash", "uk"), after=after)


# --- 3 marks -------------------------------------------------------------------------------------------------

def test_standard_marks_come_in_3_4_or_5(app):
    from dmx_suite.calibration import STANDARD_3

    act(app, "stage", width=6, depth=4)
    assert act(app, "marks", standard=True, count=3)["marks"] == {k: list(v) for k, v in STANDARD_3.items()}
    assert set(act(app, "marks", standard=True, count=4)["marks"]) == {"M1", "M2", "M3", "M4"}
    assert set(act(app, "marks", standard=True, count=5)["marks"]) == {"M1", "M2", "M3", "M4", "M5"}
    assert set(act(app, "marks", standard=True, m5=True)["marks"]) == {"M1", "M2", "M3", "M4", "M5"}  # as before
    with pytest.raises(ValueError, match="3, 4 or 5"):
        act(app, "marks", standard=True, count=2)


def test_three_marks_solve_and_save(app):
    from dmx_suite.calibration import STANDARD_3

    act(app, "stage", width=6, depth=4)
    act(app, "marks", standard=True, count=3)
    for fid in TRUE:
        act(app, "mount", fixture=fid, mount="hung")
    for fid, pose in TRUE.items():
        act(app, "select", fixture=fid)
        for mk, m in STANDARD_3.items():
            a = g.aim(pose, m)
            act(app, "aim", fixture=fid, mark=mk, pan=a.pan, tilt=a.tilt)
    s = act(app, "solve")
    for fid, true in TRUE.items():
        r = s["solved"][fid]
        assert r["marks_used"] == 3 and any("no error check" in w for w in r["warnings"])
        here = [r["pose"], *r["alternatives"]]
        assert any(g.norm(g.sub(tuple(p["pos"]), true.pos)) < 0.03 for p in here)  # the true place is offered
        if g.norm(g.sub(tuple(r["pose"]["pos"]), true.pos)) >= 0.03:
            i = next(i for i, p in enumerate(r["alternatives"]) if g.norm(g.sub(tuple(p["pos"]), true.pos)) < 0.03)
            r = act(app, "pick", fixture=fid, index=i)["solved"][fid]
        assert g.norm(g.sub(tuple(r["pose"]["pos"]), true.pos)) < 0.03 and r["mount"] == "hung" and r["error_cm"] < 1
    act(app, "save")
    for fid, true in TRUE.items():
        assert g.norm(g.sub(app.engine.rig.pose(fid).pos, true.pos)) < 0.03


def test_pick_swaps_with_an_alternative_and_back(app):
    start(app)
    app.calibration.solved = {"mh_a": {"pose": TRUE["mh_a"].to_dict(), "mount": "hung", "error_cm": 0.0, "marks": {},
                                       "flagged": [], "marks_used": 3, "refined": False, "warnings": [],
                                       "alternatives": [TRUE["mh_b"].to_dict()]}}
    r = act(app, "pick", fixture="mh_a", index=0)["solved"]["mh_a"]
    assert r["pose"]["pos"] == TRUE["mh_b"].to_dict()["pos"] and r["alternatives"][0]["pos"] == TRUE["mh_a"].to_dict()["pos"]
    with pytest.raises(ValueError, match="no other fit"):
        act(app, "pick", fixture="mh_a", index=3)
    with pytest.raises(ValueError, match="no other fit"):
        act(app, "pick", fixture="mh_b", index=0)


def test_three_marks_with_the_mount_set_find_the_place():
    """Without a mount, 3 marks often fit more than one place; with it the true place is picked or offered."""
    import math
    import random

    marks = {"M1": (-1.0, 1.0, 0.0), "M2": (1.0, 1.0, 0.0), "M3": (0.0, 3.0, 0.0)}
    rnd = random.Random(1)
    tried = 0
    for _ in range(25):
        hung = rnd.random() < 0.5
        yaw = rnd.uniform(-3, 3)
        if hung:
            pos = (rnd.uniform(-3, 3), rnd.uniform(-1, 5), rnd.uniform(2.5, 4.5))
            rot = g.mat_mul(g.rot_z(yaw), g.rotation((math.pi, 0.0, 0.0)))
        else:
            pos = (rnd.uniform(-4, 4), rnd.choice([rnd.uniform(-2, -0.5), rnd.uniform(4, 5)]), rnd.uniform(0.2, 0.6))
            rot = g.rot_z(yaw)
        pose = g.HeadPose(pos, g.rotvec(rot))
        aims = {k: g.aim(pose, m) for k, m in marks.items()}
        if not all(a.reachable for a in aims.values()):
            continue
        tried += 1
        s = g.solve(marks, {k: (a.pan, a.tilt) for k, a in aims.items()}, mount=pose.mount)
        assert any(g.norm(g.sub(p.pos, pos)) < 0.05 for p in [s.pose, *s.alternatives])
        assert s.mount == pose.mount
        if s.alternatives:
            assert any("more than one place" in w for w in s.warnings)
    assert tried >= 10
