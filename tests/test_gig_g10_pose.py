# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""G10 (gig 19/12/2026, #100 / #101): a copied pose works like the 3D view. The pose gives the axis geometry; the
head aims from its 3D place (+ lens height). Copy to pair copies the axes only. A check flags any head whose sent DMX
is more than 1° off the 3D view's beam. Points keep their place unless one is given; collapsed places can be put back
from a backup."""

from dataclasses import replace

import pytest
import yaml
from test_autopilot import app  # noqa: F401 - pytest fixture
from test_fixes_points_poses import KIT, _copy, _lands, _pair, _set_b
from test_v22_axisset import act, rig_file

from dmx_suite import stagegeo as g
from dmx_suite.place3d import aim_check, base_of, beam_origin, head_size, placements
from dmx_suite.showfiles import load_show
from dmx_suite.store import ShowStore


def _aims(rig, target=KIT, heads=("mh_a", "mh_b")):
    return {f: g.aim_point(rig.pose(f), target, (rig.limit(f).pan, rig.limit(f).tilt)) for f in heads}


def test_copy_same_way_round_converges_on_the_kit(app):
    truth = _pair(app)
    _set_b(app, truth)
    act(app, "axis_set_copy_pair", fixture="mh_b", to="mh_a", how="same")
    rig = app.engine.rig
    a = _aims(rig)
    assert _lands(truth["mh_a"], a["mh_a"].pan, a["mh_a"].tilt, KIT)  # the real head lands on the kit
    assert _lands(truth["mh_b"], a["mh_b"].pan, a["mh_b"].tilt, KIT)
    assert abs(a["mh_a"].pan - a["mh_b"].pan) > 0.05  # converging, not parallel
    # axis geometry only: mh_a keeps its own 3D place, its pose has mh_b's rotation
    assert rig.pose("mh_a").rot == pytest.approx(rig.pose("mh_b").rot, abs=1e-4)
    assert rig_file(app)["place3d"]["mh_a"]["at"] == pytest.approx([-1.3, 3.0, 2.5], abs=1e-3)
    want = beam_origin([-1.3, 3.0, 2.5], rig.pose("mh_a").rot, head_size(rig, "mh_a"))
    assert rig.pose("mh_a").pos == pytest.approx(want, abs=1e-3)
    assert placements(rig)["mh_a"]["calib"]["pos"] == pytest.approx(list(want), abs=1e-3)  # the 3D view draws it there
    assert all(c["ok"] for c in aim_check(rig))


def test_save_and_reload_send_identical_dmx(app):
    truth = _pair(app)
    _set_b(app, truth)
    act(app, "axis_set_copy_pair", fixture="mh_b", to="mh_a", how="same")
    before = {f: (a.pan, a.tilt) for f, a in _aims(app.engine.rig).items()}
    for _ in range(3):
        app.reload()
        after = {f: (a.pan, a.tilt) for f, a in _aims(app.engine.rig).items()}
        assert all(after[f] == pytest.approx(before[f], abs=1e-6) for f in before)


def test_set_place3d_moves_where_a_calibrated_head_aims_from(app):
    truth = _pair(app)
    _set_b(app, truth)
    before = _aims(app.engine.rig, heads=("mh_b",))["mh_b"]
    app.set_place3d({"mh_b": {"at": [1.8, 3.0, 2.5]}})
    rig = app.engine.rig
    assert rig.pose("mh_b").pos == pytest.approx(beam_origin([1.8, 3.0, 2.5], rig.pose("mh_b").rot,
                                                             head_size(rig, "mh_b")), abs=1e-3)
    assert _aims(rig, heads=("mh_b",))["mh_b"].pan != pytest.approx(before.pan, abs=1e-3)  # it aims from the new place


def test_check_flags_more_than_one_degree(app):
    truth = _pair(app)
    _set_b(app, truth)
    app.store.put_point(app.names[0], "kit", {"at": list(KIT), "name": "Kit"})
    app.reload()
    rig = app.engine.rig
    assert all(c["ok"] for c in aim_check(rig))
    hc = rig.calibration.heads["mh_b"]
    hc.pose = replace(hc.pose, pos=(hc.pose.pos[0] + 0.6, hc.pose.pos[1], hc.pose.pos[2]))  # the solver off the view
    bad = [c for c in aim_check(rig) if not c["ok"]]
    assert bad and bad[0]["head"] == "mh_b" and bad[0]["deg"] > 1.0
    st = act(app, "status")
    assert any(c["head"] == "mh_b" and not c["ok"] for c in st["pose_check"])
    assert any("off the 3D view's beam" in w for w in st["warnings"])
    assert app.view3d_static()["aim_mismatch"][0]["head"] == "mh_b"


def test_a_head_with_no_place3d_keeps_its_pose_position_and_a_save_adds_one(app):
    truth = _pair(app)
    _set_b(app, truth)
    data = rig_file(app)
    pos = data["calibration"]["heads"]["mh_b"]["pos"]
    data["place3d"].pop("mh_b")
    app.store.put("rig", app.names[0], data, "test: an older file, no 3D place")
    app.reload()
    assert app.engine.rig.pose("mh_b").pos == pytest.approx(pos, abs=1e-4)  # nothing moves
    act(app, "axis_set_copy_pair", fixture="mh_b", to="mh_a", how="same")
    act(app, "axis_set_start", fixture="mh_b")
    rig = app.engine.rig
    base = base_of(pos, rig.pose("mh_b").rot, head_size(rig, "mh_b"))
    assert base[2] > pos[2]  # hung: the base is above the lens


# ---------------------------------------------------------------- #100 points keep their place


def _placed(root):
    s = ShowStore(root)
    s.migrate_points("full")
    for pid, at in (("drum_kit", [0.0, 2.55, 0.5]), ("centre", [0.0, 1.5, 0.0]), ("audience_l", [-3.0, -2.0, 1.5])):
        s.put_point("full", pid, {"at": at, "name": pid}, merge=False)
    return s


def _at(root, pid):
    p = yaml.safe_load((root / "points.yaml").read_text(encoding="utf-8"))["points"][pid]
    return [p.get("x"), p.get("y"), p.get("z")]


def test_a_save_without_a_place_keeps_the_old_place(tmp_path):
    root = _copy(tmp_path)
    s = _placed(root)
    s.put_point("full", "centre", {"name": "Centre", "fallback": {"mh_a": {"pan": 0.5, "tilt": 0.3}}})  # MCP save_point
    assert _at(root, "centre") == [0.0, 1.5, 0.0]
    s.put_point("full", "centre", {"name": "Centre", "stage": {"x": "centre", "y": "middle", "z": "low"}})  # v3 words
    assert _at(root, "centre") == [0.0, 1.5, 0.0]  # the words never overwrite a place
    s.put_point("full", "centre", {"at": None})  # only an explicit null takes it away
    assert _at(root, "centre") == [None, None, None]


def test_collapsed_places_restore_from_the_newest_backup_where_they_were_apart(tmp_path):
    root = _copy(tmp_path)
    s = _placed(root)
    assert s.point_places_backup() is None
    for pid in ("centre", "audience_l"):  # what the gig rig showed: everything on the kit's place
        s.put_point("full", pid, {"at": [0.0, 2.55, 0.5]}, merge=True)
    assert sorted(s.shared_point_places()[0]) == ["audience_l", "centre", "drum_kit"]
    offer = s.point_places_backup()
    assert offer is not None and offer["points"] == {"audience_l": [-3.0, -2.0, 1.5], "centre": [0.0, 1.5, 0.0]}
    s.restore_point_places()
    assert _at(root, "centre") == [0.0, 1.5, 0.0] and _at(root, "audience_l") == [-3.0, -2.0, 1.5]
    assert _at(root, "drum_kit") == [0.0, 2.55, 0.5]
    assert s.point_places_backup() is None
    rig = load_show(root, rig="full").rig
    assert rig.points["centre"].at == (0.0, 1.5, 0.0)


def test_restore_places_through_the_api_and_mcp(app):
    from test_v12_1_mcp import _call, _server

    s = app.store
    s.migrate_points(app.names[0])
    for pid, at in (("drum_kit", [0.0, 2.55, 0.5]), ("centre", [0.0, 1.5, 0.0])):
        s.put_point(app.names[0], pid, {"at": at, "name": pid})
    s.put_point(app.names[0], "centre", {"at": [0.0, 2.55, 0.5]}, merge=True)
    app.reload()
    assert app.view3d_static()["points_show"]["restore_places"]["points"] == {"centre": [0.0, 1.5, 0.0]}
    from dmx_suite.claude_tools import DmxTools

    t = DmxTools(shows=app.files.root, url="http://127.0.0.1:9", token="x")
    server = _server(t)
    assert "restore_places" in _call(server, "list_points")
    out = _call(server, "restore_point_places")
    assert out.startswith("saved") and out.endswith("(file only)")
    assert ShowStore(app.files.root).point_places_backup() is None
