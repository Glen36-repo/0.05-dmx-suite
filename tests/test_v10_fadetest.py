# ruff: noqa: F811 - pytest fixtures imported from test_autopilot are used as arguments
"""v10 item 8: the fade test - ramp and steps on a fixture or a type, through the rule layer."""

import pytest
from test_autopilot import app  # noqa: F401 - pytest fixture

from dmx_suite.fadetest import level_at


def test_levels():
    assert level_at("ramp", 8, 0) == 0 and level_at("ramp", 8, 4) == 1 and level_at("ramp", 8, 2) == 0.5
    assert level_at("ramp", 8, 10) == 0.5  # repeats
    assert [level_at("steps", 10, t) for t in (0, 2.5, 4.5, 6.5, 9)] == [0.1, 0.25, 0.5, 0.75, 1.0]


def red(a, fid, px=0):
    fx = a.engine.rig.patch.fixtures[fid]
    ch = next(c for c in fx.type.channels if c.role == "red" and c.pixel in (None, px))
    return a.engine.frames[fx.universe][fx.slot(ch)]


def test_ramp_on_a_type_through_the_curve(app):
    a = app
    data = a.store.read("rig", a.names[0])
    data["curves"] = {"lcb803": {"output": "square"}}
    a.store.put("rig", a.names[0], data, "test")
    a.reload()
    st = a.fade_test.action({"action": "start", "type": "lcb803", "mode": "ramp", "seconds": 8})
    assert st["running"] and st["fixtures"] == ["bar_1", "bar_2", "bar_3", "bar_4"]
    a.t.advance(2.0)
    a.engine.tick()
    assert red(a, "bar_3") == round(0.25 * 255)  # 50 % through square law
    assert red(a, "wash_l") == 0 and red(a, "kick") == 0  # everything else off (rule 4)
    s = a.snapshot()["fade_test"]
    assert s["level"] == pytest.approx(0.5) and s["output"] == pytest.approx(0.25) and s["output_curve"] == "square"
    a.fade_test.action({"action": "stop"})
    assert a.engine.previewing is None and a.snapshot()["fade_test"] is None


def test_steps_on_one_fixture_and_master(app):
    a = app
    a.fade_test.action({"action": "start", "fixture": "wash_l", "mode": "steps", "seconds": 10})
    a.t.advance(4.5)
    a.engine.tick()
    assert red(a, "wash_l") == round(0.5 * 255)
    a.engine.set_master(False)
    a.engine.tick()
    assert red(a, "wash_l") == 0  # MASTER owns on/off (rule 1)


def test_refusals(app):
    a = app
    with pytest.raises(ValueError, match="haze"):
        a.fade_test.action({"action": "start", "fixture": "smoke"})
    with pytest.raises(ValueError, match="fixture or a fixture type"):
        a.fade_test.action({"action": "start"})
    a.gig_lock = True
    with pytest.raises(ValueError, match="gig lock"):
        a.fade_test.action({"action": "start", "type": "lcb803"})
