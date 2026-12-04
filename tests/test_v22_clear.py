# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v22 item 4: clear calibration. One head: pose gone (any source), frames byte-identical to before it had one,
other heads untouched, its Axis set touches dropped, undo restores. All: marks and aims gone, places and mounts kept
unless asked; stands, points, room zones and limits never touched. The dry run lists the room-zone loss. Gig lock.
The MCP tool."""

import pytest
import yaml
from test_autopilot import app  # noqa: F401 - pytest fixture
from test_v22_axisset import _do_touches, _setup, act, rig_file
from test_web import CLAUDE, running  # noqa: F401 - pytest fixture

from dmx_suite.claude_tools import DmxTools
from dmx_suite.look import FixtureLook, Look
from dmx_suite.store import LockedError


def _pose(app, fid, at):
    truth = _setup(app, fid=fid, at=at)
    act(app, "axis_set_start", fixture=fid)
    _do_touches(app, truth, fid)
    act(app, "axis_set_solve", fixture=fid)
    act(app, "axis_set_save", fixture=fid)
    act(app, "close")


def _frame(app):
    app.engine.override_position("mh_a", 0.3, 0.6)
    app.engine.set_look(Look(fixtures={"mh_a": FixtureLook(colour={"red": 1.0, "green": 1.0, "blue": 1.0})}))
    app.engine.tick()
    return {u: bytes(f) for u, f in app.engine.frames.items()}


def _zone(app):
    data = app.store.read("rig", app.names[0])
    data["room_zones"] = [{"name": "drummer", "x": [-0.5, 0.5], "y": [3.0, 4.0], "z": [0.0, 2.0]}]
    app.store.put("rig", app.names[0], data, "test zone")
    app.reload()


def test_one_head_cleared_like_it_never_had_a_pose(app):
    act(app, "mount", fixture="mh_a", mount="hung")
    act(app, "mount", fixture="mh_b", mount="hung")
    app.set_place3d({"mh_a": {"at": [-2.0, 3.5, 3.0], "pose": "hung", "face": 0}})
    before = _frame(app)
    place_before = rig_file(app)["place3d"]["mh_a"]
    _pose(app, "mh_a", (-2.0, 3.5, 3.0))
    _pose(app, "mh_b", (2.0, 3.5, 3.0))
    other = rig_file(app)["calibration"]["heads"]["mh_b"]
    app.calibration.axis.touches["mh_a"] = {"z": ("z", (0.5, 0.5))}  # an Axis set in progress
    r = act(app, "clear_heads", heads=["mh_a"])["result"]
    assert r["ok"] and r["cleared"] == ["mh_a"] and r["backup"]
    heads = rig_file(app)["calibration"]["heads"]
    assert "mh_a" not in heads and heads["mh_b"] == other
    assert app.engine.rig.pose("mh_a") is None and "mh_a" not in app.calibration.axis.touches
    assert rig_file(app)["mount"]["mh_a"] == "hung"
    place_after = dict(rig_file(app)["place3d"]["mh_a"])
    place_after.pop("face", None)
    assert place_after == {k: v for k, v in place_before.items() if k != "face"}
    app.store.undo()  # undo restores it
    app.reload()
    assert app.engine.rig.calibration.heads["mh_a"].source == "axis"
    act(app, "clear_heads", heads=["mh_a"])
    app.set_place3d({"mh_a": {"face": 0}})
    assert _frame(app) == before  # byte-identical to a head with no pose


def test_clear_all_keeps_positions_unless_ticked_and_never_touches_the_rest(app):
    _pose(app, "mh_a", (-2.0, 3.5, 3.0))
    _zone(app)
    act(app, "save_stand", name="L", fixture="mh_a")
    app.store.put_point(app.names[0], "centre", {"at": [0.0, 2.0, 0.0]})
    data = app.store.read("rig", app.names[0])
    data.setdefault("calibration", {})["marks"] = {"M1": [-1.0, 1.0, 0.0]}
    app.store.put("rig", app.names[0], data, "marks")
    app.reload()
    keep = {k: rig_file(app).get(k) for k in ("room_zones", "points", "head_limits", "zones")}
    act(app, "clear_heads", heads="all")
    rf = rig_file(app)
    assert "calibration" not in rf or not (rf["calibration"].get("heads") or rf["calibration"].get("marks"))
    assert rf["place3d"]["mh_a"]["at"] == [-2.0, 3.5, 3.0] and rf["mount"]["mh_a"] == "hung"
    assert {k: rf.get(k) for k in keep} == keep
    assert "L" in act(app, "stands")["stands"]["stands"]
    act(app, "clear_heads", heads="all", keep_position=False)
    rf = rig_file(app)
    assert "at" not in (rf.get("place3d") or {}).get("mh_a", {}) and "mh_a" not in (rf.get("mount") or {})


def test_dry_run_names_the_room_zone_loss_and_changes_nothing(app):
    _pose(app, "mh_a", (-2.0, 3.5, 3.0))
    _zone(app)
    app.store.put_point(app.names[0], "centre", {"at": [0.0, 2.0, 0.0]})
    app.reload()
    text = (app.files.root / "rigs" / f"{app.names[0]}.yaml").read_text(encoding="utf-8")
    r = act(app, "clear_heads", heads=["mh_a"], dry_run=True)["result"]
    assert r["dry_run"] and r["heads"] == ["mh_a"]
    assert r["room_zones_unprotected"] == ["drummer"] and "Room zones stop protecting mh_a" in r["safety"]
    assert "centre" in r["points_unaimed"]
    assert (app.files.root / "rigs" / f"{app.names[0]}.yaml").read_text(encoding="utf-8") == text


def test_gig_lock_refuses(app):
    _pose(app, "mh_a", (-2.0, 3.5, 3.0))
    app.set_gig_lock(True)
    with pytest.raises(LockedError):
        act(app, "clear_heads", heads=["mh_a"])
    assert act(app, "clear_heads", heads=["mh_a"], dry_run=True)["result"]["heads"] == ["mh_a"]  # looking is fine
    with pytest.raises(LockedError):
        app.clear_calibration("all")


def test_clear_through_claude(running):
    app, url, root = running
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    out = t.clear_calibration(["mh_a"], dry_run=True)
    assert "dry_run: true" in out
    assert "clear_calibration" in t.get_guide()
    app.set_gig_lock(True)
    with pytest.raises(Exception, match="gig lock"):
        t.clear_calibration(["mh_a"], dry_run=False)
    pytest.importorskip("mcp")
    import asyncio

    from dmx_suite.mcp_server import build_server

    assert "clear_calibration" in {x.name for x in asyncio.run(build_server(t).list_tools())}
    _ = yaml
