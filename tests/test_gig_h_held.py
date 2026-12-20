# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""H (gig 19/12/2026): held heads release. Test / aim with the Autopilot on hold only those heads; a hold lets go after
hold_release_s with no new aim (not during a head setup), on Autopilot start and on Next look; release_positions over
the API and MCP; held heads listed in the state, autopilot_status and now_playing."""

import pytest
from test_autopilot import app  # noqa: F401 - pytest fixture

from dmx_suite.autopilot import parse_config
from dmx_suite.fixtures import ConfigError
from dmx_suite.showpoints import test_point as send_to_point


def _point(app):
    app.store.migrate_points(app.names[0])
    app.store.put_point(app.names[0], "kit", {"name": "Kit", "fallback": {"mh_a": {"pan": 0.4, "tilt": 0.3}}})
    app.reload()


def _tick(app, s, step=0.5):
    for _ in range(int(s / step)):
        app.t.advance(step)
        app.engine.tick()


def test_test_point_with_the_autopilot_on_holds_only_that_head(app):
    _point(app)
    app.autopilot.set_on(True, app.t.t)
    r = send_to_point(app, "kit")  # used to be refused while the Autopilot ran
    assert r["moved"] == ["mh_a"]
    assert set(app.engine.position_override) == {"mh_a"}
    app.engine.tick()
    assert app.engine.look.fixtures["mh_a"].pan == pytest.approx(0.4)  # held over the Autopilot
    assert [h["id"] for h in app.snapshot()["held_heads"]] == ["mh_a"]


def test_a_hold_lets_go_after_60_s(app):
    _point(app)
    send_to_point(app, "kit")
    _tick(app, 59)
    assert "mh_a" in app.engine.position_override
    assert app.engine.held_view()[0]["releases_in_s"] == pytest.approx(1.0, abs=0.6)
    _tick(app, 2)
    assert app.engine.position_override == {}
    assert app.engine.hold_log[-1]["why"].startswith("no new aim for 60")


def test_a_new_aim_restarts_the_clock_and_0_means_never(app):
    _point(app)
    send_to_point(app, "kit")
    _tick(app, 40)
    send_to_point(app, "kit")
    _tick(app, 40)
    assert "mh_a" in app.engine.position_override
    app.engine.rig.autopilot["hold_release_s"] = 0
    _tick(app, 600, step=5)
    assert "mh_a" in app.engine.position_override


def test_no_timeout_while_a_head_is_being_set_up(app):
    app.engine.override_position("mh_a", 0.5, 0.5)
    app.calibration.moved.add("mh_a")  # the calibration wizard holds it
    _tick(app, 120, step=2)
    assert "mh_a" in app.engine.position_override
    assert app.engine.held_view()[0]["releases_in_s"] is None


def test_next_look_and_autopilot_start_release_every_hold(app):
    app.engine.override_position("mh_a", 0.5, 0.5)
    app.autopilot.set_on(True, app.t.t)
    assert app.engine.position_override == {}
    assert app.engine.hold_log[-1]["why"] == "Autopilot started"
    app.engine.override_position("mh_a", 0.5, 0.5)
    app.autopilot.next(app.t.t)
    assert app.engine.position_override == {} and app.engine.hold_log[-1]["why"] == "Next look"


def test_release_positions_some_or_all_and_the_status(app):
    from dmx_suite.web.server import control

    for f in ("mh_a", "mh_b"):
        app.engine.override_position(f, 0.5, 0.5)
    control(app, "release_positions", {"heads": ["mh_b"]})
    assert set(app.engine.position_override) == {"mh_a"}
    control(app, "release_positions", {})
    assert app.engine.position_override == {}


def test_show_and_gig_lock_still_refuse(app):
    _point(app)
    app.gig_lock = True
    with pytest.raises(ValueError, match="gig lock"):
        send_to_point(app, "kit")


def test_hold_release_setting_is_checked():
    assert parse_config({})["hold_release_s"] == 60.0
    assert parse_config({"hold_release_s": 0})["hold_release_s"] == 0
    with pytest.raises(ConfigError, match="hold_release_s"):
        parse_config({"hold_release_s": -1})


def test_release_over_mcp_and_status_lists(tmp_path):
    pytest.importorskip("mcp")
    import shutil

    import yaml
    from test_v12_1_mcp import _call, _server
    from test_web import CLAUDE, SHOWS, TOKEN

    from dmx_suite.app import App
    from dmx_suite.claude_tools import DmxTools
    from dmx_suite.output import LogDriver
    from dmx_suite.showfiles import load_show
    from dmx_suite.web.server import WebServer

    root = tmp_path / "shows"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups", ".state.json"))
    app = App(load_show(root), [LogDriver()], state_path=root / ".state.json", log_dir=tmp_path / "logs")
    web = WebServer(app, "127.0.0.1", 0, token=TOKEN, claude_token=CLAUDE)
    web.start()
    try:
        server = _server(DmxTools(shows=root, url=f"http://127.0.0.1:{web.port}", token=CLAUDE))
        app.engine.override_position("mh_a", 0.5, 0.5)
        assert [h["id"] for h in yaml.safe_load(_call(server, "now_playing"))["held_heads"]] == ["mh_a"]
        st = yaml.safe_load(_call(server, "autopilot_status"))
        assert [h["id"] for h in st["status"]["held_heads"]] == ["mh_a"]
        assert _call(server, "release_positions") == "released mh_a"
        assert app.engine.position_override == {}
        assert _call(server, "release_positions") == "no head was held"
    finally:
        web.stop()
        app.engine.stop()
