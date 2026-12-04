# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v22 item 3: stand presets. Save from a head's pose -> this laptop and a copy in the show; apply to the other head
(place, facing, mount, pose, source: stand, badge Approximate); re-touch Z + X with the stand's pan direction -> Axis
set; a stand from another type warns; .dms round trip read on a laptop without it; rename keeps head links; delete
leaves the heads alone; gig lock; one backup per change; the MCP tools."""

import os

import pytest
import yaml
from test_autopilot import app  # noqa: F401 - pytest fixture
from test_v22_axisset import _do_touches, _jog, _setup, act, rig_file
from test_web import CLAUDE, running  # noqa: F401 - pytest fixture

from dmx_suite import stagegeo as g
from dmx_suite.claude_tools import DmxTools
from dmx_suite.stands import load_stands, user_file


def _posed(app, fid="mh_a"):
    """A head with an Axis set pose (hung, facing 20, pan inverted)."""
    truth = _setup(app, fid=fid, sign=-1.0)
    act(app, "axis_set_start", fixture=fid)
    _do_touches(app, truth, fid)
    act(app, "axis_set_solve", fixture=fid)
    act(app, "axis_set_save", fixture=fid)
    return truth


def test_save_apply_reload(app):
    _posed(app)
    n = len(app.store.backups(500))
    r = act(app, "save_stand", name="MHL36 left", fixture="mh_a")
    assert r["result"] == {"ok": True, "stand": "MHL36 left"} and "MHL36 left" in r["stands"]["stands"]
    assert len(app.store.backups(500)) == n + 1  # one backup for stands.yaml + the rig
    assert "MHL36 left" in yaml.safe_load(user_file().read_text(encoding="utf-8"))["stands"]
    assert "MHL36 left" in yaml.safe_load((app.files.root / "stands.yaml").read_text(encoding="utf-8"))["stands"]
    assert rig_file(app)["calibration"]["heads"]["mh_a"]["stand"] == "MHL36 left"
    # apply to mh_b: place, facing, mount, pose; badged Approximate
    r = act(app, "apply_stand", fixture="mh_b", stand="MHL36 left")["result"]
    assert r["ok"] and not r["warnings"]
    h = rig_file(app)["calibration"]["heads"]["mh_b"]
    a = rig_file(app)["calibration"]["heads"]["mh_a"]
    assert h["source"] == "stand" and h["stand"] == "MHL36 left" and h["rot"] == a["rot"] and h["pan_range"] < 0
    assert rig_file(app)["mount"]["mh_b"] == "hung"
    assert rig_file(app)["place3d"]["mh_b"]["at"] == rig_file(app)["place3d"]["mh_a"]["at"]
    from dmx_suite.place3d import placements

    app.reload()
    assert placements(app.engine.rig)["mh_b"]["approximate"] is True
    assert app.engine.rig.calibration.heads["mh_b"].stand == "MHL36 left"


def test_retouch_z_and_x_from_a_stand_gives_axis_set(app):
    truth = _posed(app)
    act(app, "save_stand", name="L", fixture="mh_a")
    act(app, "apply_stand", fixture="mh_a", stand="L")
    assert app.engine.rig.calibration.heads["mh_a"].source == "stand"
    act(app, "axis_set_start", fixture="mh_a", **{"from": "stand"})
    for axis, ref in (("z", "z"), ("x", "wall")):  # no Y: the stand knows which way pan turns
        _jog(app, truth, "mh_a", g.axis_target(axis, "hung", -1.0))
        act(app, "axis_set_touch", fixture="mh_a", axis=axis, ref=ref)
    st = act(app, "axis_set_solve", fixture="mh_a")["axis_set"]
    assert st["result"]["good"] and st["result"]["pan_invert"]
    act(app, "axis_set_save", fixture="mh_a")
    h = rig_file(app)["calibration"]["heads"]["mh_a"]
    assert h["source"] == "axis" and h["stand"] == "L"


def test_a_stand_from_another_type_warns(app):
    _posed(app)
    act(app, "save_stand", name="S", fixture="mh_a")
    stands = yaml.safe_load(user_file().read_text(encoding="utf-8"))
    stands["stands"]["S"]["type"] = "Other head"
    user_file().write_text(yaml.safe_dump(stands), encoding="utf-8")
    r = act(app, "apply_stand", fixture="mh_b", stand="S")["result"]
    assert any("made for Other head" in w for w in r["warnings"])


def test_dms_round_trip_on_a_laptop_without_the_stand(app, tmp_path, monkeypatch):
    _posed(app)
    act(app, "save_stand", name="Travel", fixture="mh_a")
    from dmx_suite.package import pack, unpack

    dms = tmp_path / "x.dms"
    pack(app.files.root, dms)
    monkeypatch.setenv("DMX_SUITE_DATA", str(tmp_path / "other_laptop"))
    assert not user_file().exists()
    unpack(dms, tmp_path / "back")
    got = load_stands(tmp_path / "back")
    assert got["Travel"]["where"] == "show" and got["Travel"]["mount"] == "hung"
    assert os.environ["DMX_SUITE_DATA"].endswith("other_laptop")


def test_rename_and_delete(app):
    _posed(app)
    act(app, "save_stand", name="A", fixture="mh_a")
    act(app, "apply_stand", fixture="mh_b", stand="A")
    act(app, "rename_stand", name="A", new_name="B")
    heads = rig_file(app)["calibration"]["heads"]
    assert heads["mh_a"]["stand"] == "B" and heads["mh_b"]["stand"] == "B"
    assert set(load_stands(app.files.root)) == {"B"}
    before = dict(heads["mh_b"])
    act(app, "delete_stand", name="B")
    assert load_stands(app.files.root) == {}
    assert rig_file(app)["calibration"]["heads"]["mh_b"] == before  # the head keeps its pose (a copy)
    with pytest.raises(ValueError, match="no stand"):
        act(app, "apply_stand", fixture="mh_b", stand="B")


def test_no_pose_refused_and_gig_lock(app):
    with pytest.raises(ValueError, match="no pose yet"):
        act(app, "save_stand", name="X", fixture="mh_a")
    _posed(app)
    act(app, "save_stand", name="X", fixture="mh_a")
    app.set_gig_lock(True)
    from dmx_suite.store import LockedError

    for action, kw in (("save_stand", {"name": "Y", "fixture": "mh_a"}), ("apply_stand", {"fixture": "mh_b", "stand": "X"}),
                       ("rename_stand", {"name": "X", "new_name": "Z"}), ("delete_stand", {"name": "X"})):
        with pytest.raises(LockedError):
            act(app, action, **kw)
    assert set(act(app, "stands")["stands"]["stands"]) == {"X"}  # reading is fine


def test_stand_tools_through_claude(running):
    app, url, root = running
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    assert "no stands" in t.stands("list")
    with pytest.raises(Exception, match="no pose yet"):
        t.stands("save_stand", name="X", fixture="mh_a")
    assert "list_stands" in t.get_guide()
    pytest.importorskip("mcp")
    import asyncio

    from dmx_suite.mcp_server import build_server

    names = {x.name for x in asyncio.run(build_server(t).list_tools())}
    assert {"list_stands", "save_stand", "apply_stand", "rename_stand", "delete_stand"} <= names
