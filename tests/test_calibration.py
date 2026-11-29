# ruff: noqa: F811 - pytest fixtures imported from test_autopilot are used as arguments
"""v9 Part B: the calibration wizard (calibration.py) on the running app - marks, aims, solve, check, save,
quick re-cal; what it lights; gig lock and a running show refuse it."""

import datetime
import math

import pytest
import yaml
from test_autopilot import app  # noqa: F401 - pytest fixture

from dmx_suite import stagegeo as g
from dmx_suite.calibration import STANDARD, Calibrator

TRUE = {"mh_a": g.HeadPose((-2.0, 3.5, 3.0), (math.pi, 0.0, 0.2)),
        "mh_b": g.HeadPose((2.2, 3.8, 3.2), (math.pi, 0.0, -0.3))}


def rig_file(app):
    return yaml.safe_load((app.files.root / "rigs" / f"{app.names[0]}.yaml").read_text(encoding="utf-8"))


def act(app, action, **kw):
    return app.calibration.action({"action": action, **kw})


def aim_all(app, marks=STANDARD, quick=False):
    """Point each head at each mark the way a person would (move it, then Aim)."""
    for fid, pose in TRUE.items():
        act(app, "select", fixture=fid)
        for mk, m in marks.items():
            a = g.aim(pose, m)
            assert a.reachable
            app.engine.override_position(fid, a.pan, a.tilt)
            act(app, "quick_aim" if quick else "aim", fixture=fid, mark=mk)


def start(app):
    act(app, "stage", width=6, depth=4)
    return act(app, "marks", standard=True)


def test_status_lists_the_heads(app):
    s = act(app, "status")
    assert [h["id"] for h in s["heads"]] == ["mh_a", "mh_b"]
    assert all(h["fine"] and h["saved"] is None and h["pan_range"] == 540 for h in s["heads"])
    assert s["blocked"] is None and s["marks"] == {}


def test_full_calibration(app):
    s = start(app)
    assert set(s["marks"]) == {"M1", "M2", "M3", "M4"} and s["stage"] == {"width": 6.0, "depth": 4.0}
    aim_all(app)
    s = act(app, "solve")
    for fid, true in TRUE.items():
        r = s["solved"][fid]
        assert r["mount"] == "hung" and r["error_cm"] < 1 and r["flagged"] == [] and r["marks_used"] == 4
        assert g.norm(g.sub(tuple(r["pose"]["pos"]), true.pos)) < 0.03
    act(app, "save")
    rig = app.engine.rig
    for fid, true in TRUE.items():
        assert g.norm(g.sub(rig.pose(fid).pos, true.pos)) < 0.03 and rig.head_mount(fid) == "hung"
    cal = rig_file(app)["calibration"]
    assert set(cal["aims"]) == {"mh_a", "mh_b"} and len(cal["aims"]["mh_a"]) == 4
    assert cal["heads"]["mh_a"]["date"] == datetime.date.today().strftime("%d/%m/%Y")
    assert act(app, "status")["solved"] == {}


def test_aims_are_kept_when_the_wizard_comes_back(app):
    start(app)
    aim_all(app)
    app.calibration = Calibrator(app)  # the page reloaded / the wizard reopened
    s = act(app, "status")
    assert set(s["aims"]["mh_b"]) == {"M1", "M2", "M3", "M4"}
    assert "pose" in act(app, "solve")["solved"]["mh_b"]


def test_aim_keeps_fine_precision(app):
    start(app)
    act(app, "select", fixture="mh_a")
    app.engine.override_position("mh_a", 0.123456, 0.654321)
    s = act(app, "aim", fixture="mh_a", mark="M1")
    assert s["aims"]["mh_a"]["M1"] == [0.123456, 0.654321]


def test_aim_needs_a_held_position_and_a_mark(app):
    start(app)
    with pytest.raises(ValueError, match="move mh_a"):
        act(app, "aim", fixture="mh_a", mark="M1")
    with pytest.raises(ValueError, match="no mark"):
        act(app, "aim", fixture="mh_a", mark="M9", pan=0.5, tilt=0.5)
    with pytest.raises(ValueError, match="isn't a moving head"):
        act(app, "aim", fixture="uk_a", mark="M1", pan=0.5, tilt=0.5)


def test_skip_and_moving_marks_drop_aims(app):
    start(app)
    aim_all(app)
    s = act(app, "skip", fixture="mh_a", mark="M2")
    assert set(s["aims"]["mh_a"]) == {"M1", "M3", "M4"}
    moved = {**{k: list(v) for k, v in STANDARD.items()}, "M3": [1.5, 3.0, 0.0]}
    s = act(app, "marks", marks=moved)
    assert set(s["aims"]["mh_b"]) == {"M1", "M2", "M4"}  # the aim at the moved mark is gone


def test_solve_explains_too_few_aims(app):
    start(app)
    act(app, "aim", fixture="mh_a", mark="M1", pan=0.5, tilt=0.6)
    s = act(app, "solve")
    assert "needs 3" in s["solved"]["mh_a"]["error"]


def test_select_lights_only_that_head_and_leaves_master_and_haze(app):
    start(app)
    master, haze = app.engine.master, app.engine.haze.mode
    before = {(u, c): app.engine.frames[u][c - 1] for u, c in app.engine.haze_slots()}
    s = act(app, "select", fixture="mh_b")
    assert s["lit"] == ["mh_b"] and set(app.engine.look.fixtures) == {"mh_b"}
    assert app.engine.look.fixtures["mh_b"].colour["red"] == 1.0
    assert app.engine.position_override["mh_b"] == (0.5, 0.5)
    app.engine.tick()
    assert app.engine.master == master and app.engine.haze.mode == haze
    assert {(u, c): app.engine.frames[u][c - 1] for u, c in app.engine.haze_slots()} == before  # rule 5
    act(app, "close")
    assert "mh_b" not in app.engine.position_override and app.engine.look.fixtures == {}


def test_check_sends_every_calibrated_head_to_the_mark(app):
    start(app)
    aim_all(app)
    act(app, "solve")
    act(app, "check", mark="M3")
    for fid, true in TRUE.items():
        pan, tilt = app.engine.position_override[fid]
        hit = g.beam_hit(true, pan, tilt)
        assert hit is not None and g.norm(g.sub(hit, STANDARD["M3"])) < 0.03
    assert set(app.engine.look.fixtures) == set(TRUE)


def test_save_keeps_the_old_calibration_in_the_backups(app):
    start(app)
    aim_all(app)
    act(app, "solve")
    act(app, "save")
    first = rig_file(app)["calibration"]["heads"]["mh_a"]["pos"]
    act(app, "aim", fixture="mh_a", mark="M1", pan=0.52, tilt=0.6)  # a bad re-aim, solved and saved
    act(app, "solve")
    act(app, "save")
    assert rig_file(app)["calibration"]["heads"]["mh_a"]["pos"] != first
    while rig_file(app)["calibration"]["heads"]["mh_a"]["pos"] != first:
        assert app.store.undo()  # back through the store's history to the first calibration
    app.reload()
    assert g.norm(g.sub(app.engine.rig.pose("mh_a").pos, tuple(first))) < 1e-6


def test_quick_recal(app):
    start(app)
    aim_all(app)
    act(app, "solve")
    act(app, "save")
    global TRUE
    keep = TRUE
    try:
        TRUE = g.move_rig(keep, 0.5, -0.3, math.radians(8))  # same truss, new room
        aim_all(app, {k: STANDARD[k] for k in ("M1", "M3")}, quick=True)
        s = act(app, "quick_solve")
        r = s["quick"]["result"]
        assert abs(r["moved"]["x"] - 0.5) < 0.05 and abs(r["moved"]["y"] + 0.3) < 0.05 and abs(r["moved"]["turn"] - 8) < 1
        act(app, "quick_save")
        for fid, true in TRUE.items():
            assert g.norm(g.sub(app.engine.rig.pose(fid).pos, true.pos)) < 0.05
    finally:
        TRUE = keep


def test_gig_lock_and_a_running_show_refuse(app):
    start(app)
    app.set_gig_lock(True)
    with pytest.raises(ValueError, match="gig lock"):
        act(app, "select", fixture="mh_a")
    assert "gig lock" in act(app, "status")["blocked"]
    app.set_gig_lock(False)
    app.autopilot.set_on(True, app.t.t)
    with pytest.raises(ValueError, match="stop the show"):
        act(app, "aim", fixture="mh_a", mark="M1", pan=0.5, tilt=0.5)
    app.autopilot.set_on(False, app.t.t)
    assert act(app, "status")["blocked"] is None


def test_aim_light_keeps_the_rules_under_both_profiles():
    """The head being aimed is lit through the rule layer like any look: nothing else glows (rule 4), no haze
    (rule 5), the grand master doesn't move it (rule 6), MASTER still owns on / off (rule 1)."""
    from types import SimpleNamespace

    from rulecheck import rule_matrix

    def action(e, clock):
        fake = SimpleNamespace(engine=e, gig_lock=False, autopilot=SimpleNamespace(st=SimpleNamespace(on=False)),
                               ctl=SimpleNamespace(now=lambda: SimpleNamespace(mode="idle")), names=("test",),
                               store=SimpleNamespace(read=lambda kind, name: {}))
        Calibrator(fake).action({"action": "select", "fixture": "mh_a", "pan": 0.3, "tilt": 0.6})

    def after(e, clock):
        assert e.position_override["mh_a"] == (0.3, 0.6)

    rule_matrix(action, seconds=0.5, unused=("bar_1", "bar_2", "wash", "uk"), after=after)
