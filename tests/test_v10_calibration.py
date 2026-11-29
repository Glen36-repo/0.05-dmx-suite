# ruff: noqa: F811 - pytest fixtures imported from test_autopilot are used as arguments
"""v10 item 12: the calibration wizard's aim step lights every head aimed at the picked mark (one `select` with
the mark), skipped heads stay dark, quick re-cal does the same; head limits still apply (rule 8)."""

import pytest
from test_autopilot import app  # noqa: F401 - pytest fixture

from conftest import View


def act(app, action, **kw):
    return app.calibration.action({"action": action, **kw})


def start(app):
    act(app, "stage", width=6, depth=4)
    return act(app, "marks", standard=True)


def test_select_with_a_mark_lights_every_head_aimed_at_it(app):
    start(app)
    act(app, "aim", fixture="mh_b", mark="M1", pan=0.31, tilt=0.62)
    act(app, "aim", fixture="mh_b", mark="M2", pan=0.41, tilt=0.52)
    s = act(app, "select", fixture="mh_a", mark="M1", pan=0.2, tilt=0.3)
    assert s["lit"] == ["mh_a", "mh_b"] and set(app.engine.look.fixtures) == {"mh_a", "mh_b"}
    assert app.engine.position_override["mh_b"] == (0.31, 0.62)  # its saved aim at M1
    assert app.engine.position_override["mh_a"] == (0.2, 0.3)  # not aimed yet: where it last was
    act(app, "aim", fixture="mh_a", mark="M2", pan=0.7, tilt=0.6)
    s = act(app, "select", fixture="mh_b", mark="M2", pan=0.1, tilt=0.1)
    assert s["lit"] == ["mh_b", "mh_a"]
    assert app.engine.position_override["mh_b"] == (0.41, 0.52)  # its own saved aim beats the pad position
    assert app.engine.position_override["mh_a"] == (0.7, 0.6)


def test_heads_not_aimed_at_the_mark_stay_dark(app):
    start(app)
    act(app, "aim", fixture="mh_b", mark="M2", pan=0.41, tilt=0.52)
    s = act(app, "select", fixture="mh_a", mark="M1")
    assert s["lit"] == ["mh_a"] and set(app.engine.look.fixtures) == {"mh_a"}
    assert app.engine.position_override["mh_a"] == (0.5, 0.5)
    app.engine.tick()
    assert View(app.engine).emitters("mh_b") == [0] * len(View(app.engine).emitters("mh_b"))


def test_skipped_head_stays_dark_and_is_listed(app):
    start(app)
    act(app, "aim", fixture="mh_b", mark="M3", pan=0.41, tilt=0.52)
    s = act(app, "skip", fixture="mh_b", mark="M3")
    assert s["skipped"] == {"mh_b": ["M3"]} and "mh_b" not in s.get("aims", {})
    s = act(app, "select", fixture="mh_a", mark="M3")
    assert s["lit"] == ["mh_a"]
    s = act(app, "select", fixture="mh_b", mark="M3", pan=0.3, tilt=0.3)  # click to aim anyway
    assert s["lit"] == ["mh_b"]
    s = act(app, "aim", fixture="mh_b", mark="M3")
    assert s["skipped"] == {} and s["aims"]["mh_b"]["M3"] == [0.3, 0.3]
    act(app, "skip", fixture="mh_a", mark="M4")
    moved = {"M1": [-1, 1, 0], "M2": [1, 1, 0], "M3": [1, 3, 0], "M4": [-1.5, 3, 0]}
    assert act(app, "marks", marks=moved)["skipped"] == {}  # a moved mark forgets its skips
    with pytest.raises(ValueError, match="no mark"):
        act(app, "skip", fixture="mh_a", mark="M9")


def test_select_with_a_mark_checks_the_mark(app):
    start(app)
    with pytest.raises(ValueError, match="no mark"):
        act(app, "select", fixture="mh_a", mark="M9")


def test_quick_select_uses_the_quick_aims(app):
    start(app)
    act(app, "aim", fixture="mh_b", mark="M1", pan=0.31, tilt=0.62)
    app.calibration.quick_aims = {"mh_b": {"M1": (0.33, 0.6)}}
    act(app, "select", fixture="mh_a", mark="M1", quick=True)
    assert app.engine.position_override["mh_b"] == (0.33, 0.6)


def test_aimed_heads_keep_their_head_limits(app):
    """Rule 8: a saved aim outside the head's limits is held as given but output inside the limits."""
    data = app.store.read("rig", app.names[0])
    data["head_limits"] = {"mh_b": {"tilt": [0, 50]}}
    app.store.put("rig", app.names[0], data, "test limits")
    app.reload()
    start(app)
    act(app, "aim", fixture="mh_b", mark="M1", pan=0.3, tilt=0.9)
    act(app, "select", fixture="mh_a", mark="M1")
    assert app.engine.position_override["mh_b"] == (0.3, 0.9)
    app.engine.tick()
    v = View(app.engine)
    assert (v("mh_b", "tilt") << 8 | v("mh_b", "tilt_fine")) == round(0.5 * 65535)


def test_select_with_a_mark_leaves_master_and_haze(app):
    """Rules 1 and 5: the wizard lights by colour only, never touches MASTER or haze."""
    start(app)
    act(app, "aim", fixture="mh_b", mark="M1", pan=0.31, tilt=0.62)
    master, haze = app.engine.master, app.engine.haze.mode
    before = {(u, c): app.engine.frames[u][c - 1] for u, c in app.engine.haze_slots()}
    act(app, "select", fixture="mh_a", mark="M1")
    app.engine.tick()
    assert app.engine.master == master and app.engine.haze.mode == haze
    assert {(u, c): app.engine.frames[u][c - 1] for u, c in app.engine.haze_slots()} == before
    assert set(app.engine.look.fixtures) == {"mh_a", "mh_b"}


def test_mark_select_keeps_the_rules_under_both_profiles():
    """The aimed head goes to its saved aim (outside its limits here) through the rule layer: nothing else glows
    (rule 4), no haze (rule 5), grand master leaves positions (rule 6), MASTER owns on / off (rule 1), the
    output stays inside the head limits (rule 8)."""
    from types import SimpleNamespace

    from dmx_suite.calibration import Calibrator

    from rulecheck import rule_matrix

    cal = {"marks": {"M1": [0.0, 1.0, 0.0]}, "aims": {"mh_a": {"M1": [0.05, 0.9]}}}

    def action(e, clock):
        fake = SimpleNamespace(engine=e, gig_lock=False, autopilot=SimpleNamespace(st=SimpleNamespace(on=False)),
                               ctl=SimpleNamespace(now=lambda: SimpleNamespace(mode="idle")), names=("test",),
                               store=SimpleNamespace(read=lambda kind, name: {"calibration": cal}))
        Calibrator(fake).action({"action": "select", "fixture": "mh_a", "mark": "M1", "pan": 0.4, "tilt": 0.5})

    def after(e, clock):
        assert e.position_override == {"mh_a": (0.05, 0.9)}

    rule_matrix(action, seconds=0.5, unused=("bar_1", "bar_2", "wash", "uk"), after=after)
