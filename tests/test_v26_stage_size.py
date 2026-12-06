# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v26 B1 (#86): stage width and depth stored separately, one source for the stage plan and the 3D view, the floor
from the front edge (y = 0) to the depth, room width its own value, and lights never moved by a resize."""

import shutil

import pytest
import yaml
from test_web import CLAUDE, SHOWS, call, running  # noqa: F401 - pytest fixture

from dmx_suite.claude_tools import DmxTools
from dmx_suite.fixtures import ConfigError
from dmx_suite.layout import layout_view
from dmx_suite.place3d import placements, plan_size, room_view, stage_size
from dmx_suite.rig import parse_stage_size
from dmx_suite.showfiles import load_show


def _rig_file(root, name="full"):
    return yaml.safe_load((root / "rigs" / f"{name}.yaml").read_text(encoding="utf-8"))


def test_parse_stage_size():
    assert parse_stage_size(None) is None
    assert parse_stage_size({"width": 8, "depth": 3}) == (8.0, 3.0)
    for bad in ({"width": 8}, {"width": 8, "depth": 0.5}, {"width": "8", "depth": 3}, [8, 3], {"width": 8, "depth": 3, "x": 1}):
        with pytest.raises(ConfigError, match="stage_size"):
            parse_stage_size(bad)


def test_no_stage_size_reads_the_stage_plan(tmp_path):
    root = tmp_path / "shows"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups"))
    p = root / "rigs" / "full.yaml"
    d = _rig_file(root)
    d["room"] = {"width": 4.0, "ceiling": 3.0, "walls": "none"}  # the #86 data: room width once doubled as stage width
    p.write_text(yaml.safe_dump(d), encoding="utf-8")
    rig = load_show(root).rig
    plan = layout_view(rig)["stage"]
    s = stage_size(rig)
    assert (s["width"], s["depth"]) == plan_size(rig)
    assert (s["width"], s["depth"]) == pytest.approx((plan["w_cells"] / 4, plan["h_cells"] / 4), abs=1e-3)
    assert room_view(rig, s)["width"] >= s["width"]  # the room is at least as wide as the stage
    assert not room_view(rig, s)["width_set"] or room_view(rig, s)["width"] == max(4.0, s["width"])


def test_width_only_leaves_depth_and_places_unchanged(running):
    app, url, root = running
    pl_before = {k: v["at"] for k, v in placements(app.engine.rig).items()}
    st, r = call(url + "/api/view3d/room", "POST", {"changes": {"stage_width": 8.0, "stage_depth": 3.0}})
    assert st == 200 and r["stage"] == {"width": 8.0, "depth": 3.0}
    assert _rig_file(root)["stage_size"] == {"width": 8.0, "depth": 3.0}
    st, r = call(url + "/api/view3d/room", "POST", {"changes": {"stage_width": 10.0}})
    assert st == 200 and r["stage"] == {"width": 10.0, "depth": 3.0}  # depth unchanged
    st, v = call(url + "/api/view3d")
    assert v["stage"]["width"] == 10.0 and v["stage"]["depth"] == 3.0 and v["stage"]["set"]
    plan = layout_view(app.engine.rig)["stage"]
    assert (plan["w_cells"], plan["h_cells"], plan["set"]) == (40.0, 12.0, True)  # the plan reads the same size
    st, r = call(url + "/api/view3d/room", "POST", {"changes": {"stage_depth": 5.0}})
    assert r["stage"] == {"width": 10.0, "depth": 5.0}  # width unchanged
    assert {k: v["at"] for k, v in placements(app.engine.rig).items()} == pl_before  # no light moved


def test_off_stage_light_stays_put(running):
    app, url, root = running
    st, _ = call(url + "/api/view3d/place", "POST", {"positions": {"wash_l": {"at": [-7.5, -4.0, 2.5], "pose": "stand"}}})
    assert st == 200
    for w, d in ((2.0, 1.5), (8.0, 3.0), (20.0, 10.0)):
        assert call(url + "/api/view3d/room", "POST", {"changes": {"stage_width": w, "stage_depth": d}})[0] == 200
        assert placements(app.engine.rig)["wash_l"]["at"] == [-7.5, -4.0, 2.5]
        assert _rig_file(root)["place3d"]["wash_l"]["at"] == [-7.5, -4.0, 2.5]


def test_plan_to_3d_to_plan_round_trip(running):
    app, url, root = running
    st, cat = call(url + "/api/catalogue")
    w0, d0 = cat["stage_size"]["width"], cat["stage_size"]["depth"]  # the plan's own extent
    assert not cat["stage_size"]["set"]
    st, v = call(url + "/api/view3d")
    assert (v["stage"]["width"], v["stage"]["depth"]) == (w0, d0)  # 3D reads the plan
    # 3D sets it -> the plan shows the same; the plan sets it -> 3D shows the same
    call(url + "/api/view3d/room", "POST", {"changes": {"stage_width": w0, "stage_depth": d0}})
    st, cat = call(url + "/api/catalogue")
    assert (cat["stage_size"]["width"], cat["stage_size"]["depth"]) == (w0, d0) and cat["stage_size"]["set"]
    call(url + "/api/view3d/room", "POST", {"changes": {"stage_width": 8.0, "stage_depth": 3.0}})
    plan = layout_view(app.engine.rig)["stage"]
    assert (plan["w_cells"] / 4, plan["h_cells"] / 4) == (8.0, 3.0)
    assert call(url + "/api/view3d")[1]["stage"]["width"] == 8.0


def test_room_width_is_its_own_value(running):
    app, url, root = running
    call(url + "/api/view3d/room", "POST", {"changes": {"stage_width": 8.0, "stage_depth": 3.0}})
    v = call(url + "/api/view3d")[1]
    assert v["room"]["width"] == 10.0 and not v["room"]["width_set"]  # default: stage + 2 m
    call(url + "/api/view3d/room", "POST", {"changes": {"width": 14.0}})
    v = call(url + "/api/view3d")[1]
    assert v["room"]["width"] == 14.0 and v["stage"]["width"] == 8.0  # separate
    call(url + "/api/view3d/room", "POST", {"changes": {"width": 4.0}})
    assert call(url + "/api/view3d")[1]["room"]["width"] == 8.0  # never narrower than the stage
    assert _rig_file(root)["room"]["width"] == 4.0  # stored as typed
    call(url + "/api/view3d/room", "POST", {"changes": {"width": None}})
    assert "width" not in (_rig_file(root).get("room") or {})


def test_bad_size_refused_and_gig_lock(running):
    app, url, root = running
    st, r = call(url + "/api/view3d/room", "POST", {"changes": {"stage_width": 0.2}})
    assert st >= 400 and "1 to 50" in str(r)
    app.set_gig_lock(True)
    st, _ = call(url + "/api/view3d/room", "POST", {"changes": {"stage_width": 9.0}})
    assert st >= 400
    app.set_gig_lock(False)
    assert "stage_size" not in _rig_file(root)


def test_mcp_set_room_stage(running):
    app, url, root = running
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    assert "room" in t.set_room({"stage_width": 8, "stage_depth": 3})
    v = yaml.safe_load(t.get_view3d())
    assert v["stage"]["width"] == 8.0 and v["stage"]["depth"] == 3.0
