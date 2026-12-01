# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v10 item 9: Claude / API tools for the intensity curves - list_curves, set_curve, set_min_on, fade_test, match."""

import pytest
import yaml
from test_web import CLAUDE, running  # noqa: F401 - pytest fixture

from dmx_suite.claude_tools import DmxTools
from dmx_suite.store import StoreError


def test_curve_tools(running):
    app, url, root = running
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    view = yaml.safe_load(t.list_curves())
    lcb = view["types"]["lcb803"]
    assert lcb["output_curve"] == "linear" and lcb["light_curve"] == "linear" and lcb["fine"] is False
    assert "smoke" not in view["types"]
    assert t.set_curve("lcb803", "output", "square").startswith("saved")
    assert app.engine.rig.output_curve("bar_1") == "square"
    assert yaml.safe_load(t.list_curves())["types"]["lcb803"]["warning"]
    t.set_curve("lcb803", "output", "linear")  # v15: on the type, every rig
    assert app.engine.rig.output_curve("bar_1") == "linear"
    fx = yaml.safe_load((root / "fixtures.yaml").read_text(encoding="utf-8"))
    assert fx["types"]["lcb803"]["output_curve"] == "linear"
    assert "curves" not in yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8"))
    with pytest.raises(StoreError, match="fixture type since v15"):  # no rig override any more
        t._live("POST", "/api/curves", {"type": "lcb803", "which": "output", "curve": "square", "scope": "rig"})
    t.set_curve("starcolor72", "light", [0, 5, 20, 50, 100])
    ty = app.engine.rig.patch.types["starcolor72"]
    assert ty.light_curve == (0.0, 0.05, 0.2, 0.5, 1.0) and ty.light_curve_backup == "linear"
    assert "1.5 %" in t.set_min_on("lcb803", 1.5)
    assert app.engine.rig.patch.types["lcb803"].min_on == 0.015
    with pytest.raises(StoreError, match="no fixture type"):
        t.set_curve("nope", "output", "square")
    app.set_gig_lock(True)
    with pytest.raises(StoreError, match="gig lock"):
        t.set_min_on("lcb803", 2)


def test_fade_and_match_tools(running):
    app, url, root = running
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    app.ctl.select_look()  # the show stopped
    r = yaml.safe_load(t.fade_test(action="start", type="lcb803", mode="steps", seconds=5))
    assert r["running"] and r["mode"] == "steps"
    assert not yaml.safe_load(t.fade_test(action="stop"))["running"]
    r = yaml.safe_load(t.match("start", type="lcb803"))
    assert r["active"] and r["step"] == 0
    for i, v in enumerate((1, 6.25, 25, 56.25)):
        t.match("set", step=i, value=v / 100, next=i < 3)
    r = yaml.safe_load(t.match("save"))
    assert r["saved"][5] == pytest.approx(25, abs=0.01)


def test_mcp_lists_v10_tools():
    pytest.importorskip("mcp")
    import asyncio

    from test_web import SHOWS

    from dmx_suite.mcp_server import build_server

    server = build_server(DmxTools(shows=SHOWS, url="http://127.0.0.1:9", token=CLAUDE))
    names = {x.name for x in asyncio.run(server.list_tools())}
    assert {"list_curves", "set_curve", "set_min_on", "fade_test", "match_start", "match_set", "match_save"} <= names
