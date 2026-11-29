# ruff: noqa: F811 - pytest fixtures imported from test_autopilot are used as arguments
"""v10 item 6: the match wizard fits a fixture type's light curve from four on-screen matches."""

import pytest
import yaml
from test_autopilot import app  # noqa: F401 - pytest fixture

from dmx_suite import intensity as iv
from dmx_suite.curvematch import STEPS, fit_points


def test_fit_points():
    pts = fit_points([(0.1, 0.01), (0.25, 0.0625), (0.5, 0.25), (0.75, 0.5625)])  # a square-law fixture
    assert len(pts) == 11 and pts[0] == 0 and pts[-1] == 100
    assert pts[5] == pytest.approx(25, abs=0.01)
    assert all(b >= a for a, b in zip(pts, pts[1:]))
    assert fit_points([(0.5, 0.3), (0.25, 0.4)])[5] >= 40  # never falling: lifted to the brighter match


def test_match_flow(app):
    a = app
    a.ctl.select_scene(next(iter(a.files.scenes)))  # playing something to come back to
    before = a.engine.source
    st = a.matcher.action({"action": "start", "type": "lcb803"})
    assert st["active"] and st["fixture"] == "bar_1" and st["steps"] == [10, 25, 50, 75]
    a.engine.tick()
    fx = a.engine.rig.patch.fixtures["bar_1"]
    frame = a.engine.frames[fx.universe]
    rgb = ("red", "green", "blue")
    lit = {f.id for f in a.engine.rig.fixtures if any(frame[f.slot(c)] for c in f.type.channels if c.role in rgb)}
    assert lit == {"bar_1"}  # only the fixture being matched (rule 4)
    assert frame[fx.slot(fx.type.channels[0])] == round(0.10 * 255)  # step 1: 10 %
    for i, s in enumerate(STEPS):
        st = a.matcher.action({"action": "set", "step": i, "value": s ** 2, "next": i < 3})
    assert st["step"] == 3
    out = a.matcher.action({"action": "save"})
    assert out["saved"][5] == pytest.approx(25, abs=0.01)
    t = yaml.safe_load((a.files.root / "fixtures.yaml").read_text(encoding="utf-8"))["types"]["lcb803"]
    assert t["light_curve"][5] == pytest.approx(25, abs=0.01) and t["light_curve_backup"] == "linear"
    lc = a.engine.rig.patch.types["lcb803"].light_curve
    assert iv.apply(lc, 0.5) == pytest.approx(0.25, abs=1e-3)
    assert not a.matcher.status()["active"]
    assert a.engine.previewing is None and a.engine.source is not None  # back to what was playing
    assert before is not None
    a.matcher.action({"action": "undo", "type": "lcb803"})
    assert a.engine.rig.patch.types["lcb803"].light_curve == "linear"
    assert a.engine.rig.patch.types["lcb803"].light_curve_backup is not None


def test_match_measures_against_the_dmx_sent(app):
    a = app
    data = a.store.read("rig", a.names[0])
    data["curves"] = {"lcb803": {"output": "square"}}
    a.store.put("rig", a.names[0], data, "test")
    a.reload()
    st = a.matcher.action({"action": "start", "type": "lcb803"})
    assert st["dmx"][2] == pytest.approx(0.25)  # 50 % through square law
    a.engine.tick()
    fx = a.engine.rig.patch.fixtures["bar_1"]
    assert a.engine.frames[fx.universe][fx.slot(fx.type.channels[0])] == round(0.01 * 255)


def test_refused_under_gig_lock_and_while_the_autopilot_runs(app):
    a = app
    a.autopilot.set_on(True, a.t.t)
    with pytest.raises(ValueError, match="Autopilot"):
        a.matcher.action({"action": "start", "type": "lcb803"})
    a.autopilot.set_on(False, a.t.t)
    a.gig_lock = True
    with pytest.raises(ValueError, match="gig lock"):
        a.matcher.action({"action": "start", "type": "lcb803"})
    assert a.matcher.status()["blocked"]


def test_bad_requests(app):
    a = app
    with pytest.raises(ValueError, match="no fixture type"):
        a.matcher.action({"action": "start", "type": "nope"})
    with pytest.raises(ValueError, match="start the match wizard"):
        a.matcher.action({"action": "save"})
    with pytest.raises(ValueError, match="haze"):
        a.matcher.action({"action": "start", "type": "smoke"})
