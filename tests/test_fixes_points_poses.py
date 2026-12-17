"""Fixes #100, #101, #103 (found on the rig 17/12/2026): stage points the v26 move collapsed, Copy to pair mirrored vs
same way round, the 3D place vs the calibration mount."""

import shutil
from pathlib import Path

import yaml

from dmx_suite.migrate import points_to_show
from dmx_suite.showfiles import load_show
from dmx_suite.showpoints import view
from dmx_suite.store import ShowStore

LIVE = Path(__file__).parent / "data" / "v26_live_show"


def _copy(tmp_path, src=LIVE):
    root = tmp_path / "shows"
    shutil.copytree(src, root, ignore=shutil.ignore_patterns(".backups", ".state.json"))
    return root


def _points(root):
    return yaml.safe_load((root / "points.yaml").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- #100 points collapsed to [0, depth / 2, 0]

def test_migration_leaves_a_point_with_no_place_unplaced(tmp_path):
    root = _copy(tmp_path)
    r = ShowStore(root).migrate_points("full")
    pts = _points(root)["points"]
    assert "x" not in pts["drums"] and "y" not in pts["drums"]  # was made up as centre stage, floor
    assert pts["drums"]["fallback"]["mh_a"] == {"pan": 0.44, "tilt": 0.32}  # its angles still aim the heads
    assert any(line.startswith("point drums: from rig 2_bars, no place given: left unplaced") for line in r["report"])
    rig = load_show(root, rig="full").rig
    assert rig.points["drums"].at is None
    assert view(rig)["points"]  # loads and lists


def test_migration_never_changes_an_existing_points_place():
    rigs = {"full": {"positions": {"kit": {"description": "Kit", "heads": {"mh_a": {"pan": 0.4, "tilt": 0.3}}},
                                   "new": {"description": "New", "heads": {"mh_a": {"pan": 0.5, "tilt": 0.5}}}}}}
    doc = {"points": {"kit": {"name": "Kit", "x": 0.0, "y": 2.55, "z": 0.5}}}
    _, new, _ = points_to_show(rigs, doc, {"full": (8.0, 3.0, 3.0)})
    assert (new["points"]["kit"]["x"], new["points"]["kit"]["y"], new["points"]["kit"]["z"]) == (0.0, 2.55, 0.5)
    assert "x" not in new["points"]["new"]


def _v26_collapsed(root):
    """points.yaml as the v26 move left the gig rig: five points with no place made up as [0, 1.5, 0]."""
    pts = {"drum_kit": {"name": "Drum kit", "x": 0.0, "y": 2.55, "z": 0.5}}
    report = []
    for pid in ("drums", "centre", "audience_l", "audience_r", "ceiling"):
        pts[pid] = {"name": pid, "x": 0.0, "y": 1.5, "z": 0.0, "fallback": {"mh_a": {"pan": 0.5, "tilt": 0.3}}}
        report.append(f"point {pid}: from rig full at 0.00, 1.50, 0.00 m (no place given: centre stage on a 8 x 3 m "
                      "stage); its angles kept as the fallback")
    doc = {"version": 22, "points": pts, "migration": {"date": "06/12/2026", "report": report, "tidied": "08/12/2026"}}
    (root / "points.yaml").write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")


def test_list_points_warns_about_collapsed_and_made_up_places(tmp_path):
    root = _copy(tmp_path)
    ShowStore(root).migrate_points("full")  # rigs moved first; then the collapsed file as the gig rig had it
    _v26_collapsed(root)
    before = (root / "points.yaml").read_text(encoding="utf-8")
    ShowStore(root).migrate_points("full")  # opening again rewrites nothing's place
    rig = load_show(root, rig="full").rig
    w = view(rig)["warnings"]
    for pid in ("drums", "centre", "audience_l", "audience_r", "ceiling"):
        assert any(x.startswith(f"point {pid} is at the same place as") for x in w), pid
        assert any(x.startswith(f"point {pid} was given a made-up place by the v26 move") for x in w), pid
    assert not any(x.startswith("point drum_kit ") for x in w)
    assert yaml.safe_load(before)["points"] == _points(root)["points"]  # nothing rewritten


def test_a_moved_point_loses_its_warnings(tmp_path):
    root = _copy(tmp_path)
    ShowStore(root).migrate_points("full")
    _v26_collapsed(root)
    s = ShowStore(root)
    s.put_point("full", "drums", {"at": [0.0, 2.55, 0.6]}, merge=True)
    w = view(load_show(root, rig="full").rig)["warnings"]
    assert not any(x.startswith("point drums ") for x in w)
    assert any(x.startswith("point centre is at the same place as audience_l") for x in w)



# ---------------------------------------------------------------- #101 Copy to pair, #103 3D place vs mount

import pytest  # noqa: E402
from test_autopilot import app  # noqa: E402,F401 - pytest fixture
from test_v22_axisset import _do_touches, act, rig_file  # noqa: E402

from dmx_suite import stagegeo as g  # noqa: E402
from dmx_suite.place3d import placements  # noqa: E402
from dmx_suite.showpoints import head_aims  # noqa: E402

KIT = (0.0, 2.55, 0.5)


def _pair(app, face_a=0.0, face_b=0.0, pose_a="floor", pose_b="floor"):
    """Glen's rig: mh_a and mh_b either side of the stage, both hung the same way round (front of base to the
    audience). The 3D places say floor (as on the gig PC) until a calibration saves."""
    for fid in ("mh_a", "mh_b"):
        act(app, "mount", fixture=fid, mount="hung")
    app.set_place3d({"mh_a": {"at": [-1.3, 3.0, 2.5], "pose": pose_a, "face": face_a},
                     "mh_b": {"at": [1.3, 3.0, 2.5], "pose": pose_b, "face": face_b}})
    ax = app.calibration.axis
    return {f: g.match_pose_of(ax.position(f), "hung", face, 0.5, 540, 270)
            for f, face in (("mh_a", face_a), ("mh_b", face_b))}


def _set_b(app, truth):
    act(app, "axis_set_start", fixture="mh_b")
    _do_touches(app, truth["mh_b"], fid="mh_b")
    act(app, "axis_set_solve", fixture="mh_b")
    act(app, "axis_set_save", fixture="mh_b")


def _lands(pose, pan, tilt, target, tol=0.05):
    hit = g.beam_hit(pose, pan, tilt, g.height_plane(target[2]))
    return hit is not None and g.norm(g.sub(hit, target)) < tol


def test_copy_same_way_round_aims_the_partner_from_its_own_place(app):
    truth = _pair(app)
    _set_b(app, truth)
    with pytest.raises(ValueError, match="Mirrored or same way round"):  # both face the audience: can't tell
        act(app, "axis_set_copy_pair", fixture="mh_b", to="mh_a")
    act(app, "axis_set_copy_pair", fixture="mh_b", to="mh_a", how="same")
    h = rig_file(app)["calibration"]["heads"]["mh_a"]
    assert h["source"] == "approx" and h["pos"][0] == pytest.approx(-1.3, abs=1e-3)  # its own place, not mh_b's
    rig = app.engine.rig
    pa, pb = (g.aim_point(rig.pose(f), KIT, (rig.limit(f).pan, rig.limit(f).tilt)) for f in ("mh_a", "mh_b"))
    assert abs(pa.pan - pb.pan) > 0.05  # the bug: both heads got the same pan for a centre point
    assert pa.pan == pytest.approx(1.0 - pb.pan, abs=0.01)  # same way round either side of centre: pan inverted
    assert _lands(truth["mh_a"], pa.pan, pa.tilt, KIT) and _lands(truth["mh_b"], pb.pan, pb.tilt, KIT)


def test_mirrored_copy_on_same_way_heads_is_the_rig_bug_and_is_flagged(app):
    truth = _pair(app)
    _set_b(app, truth)
    act(app, "axis_set_copy_pair", fixture="mh_b", to="mh_a", how="mirrored")
    rig = app.engine.rig
    pa, pb = (g.aim_point(rig.pose(f), KIT, (rig.limit(f).pan, rig.limit(f).tilt)) for f in ("mh_a", "mh_b"))
    assert pa.pan == pytest.approx(pb.pan, abs=1e-3)  # what the rig showed: identical DMX for the kit
    assert not _lands(truth["mh_a"], pa.pan, pa.tilt, KIT)  # and the real (same way round) mh_a misses
    st = act(app, "status")
    assert any(w.startswith("mh_a and mh_b have the same pose (mirror image)") for w in st["warnings"])
    assert {h["id"]: h["status"] for h in st["heads"]}["mh_a"] == "approximate"


def test_the_way_round_is_read_from_the_facing(app):
    truth = _pair(app, face_a=-30.0, face_b=30.0)
    _set_b(app, truth)
    act(app, "axis_set_copy_pair", fixture="mh_b", to="mh_a")  # faces 30 / -30: mirror images
    rig = app.engine.rig
    assert g.same_pose(rig.pose("mh_b"), rig.pose("mh_a")) == "mirrored"
    truth = _pair(app, face_a=30.0, face_b=30.0)
    _set_b(app, truth)
    act(app, "axis_set_copy_pair", fixture="mh_b", to="mh_a")  # both 30: the same way round
    rig = app.engine.rig
    assert g.same_pose(rig.pose("mh_b"), rig.pose("mh_a")) == "same"
    assert placements(rig)["mh_a"]["face"] == pytest.approx(30.0, abs=0.5)


def test_saved_pose_without_a_measured_error_is_approximate(app):
    _pair(app)
    data = rig_file(app)
    pose = g.match_pose_of((-1.3, 3.0, 2.3), "hung", 0.0, 0.5, 540, 270)
    data["calibration"] = {"heads": {"mh_a": {**pose.to_dict(), "source": "match"},  # no error_cm
                                     "mh_b": {**g.same_way_pose(pose, (1.3, 3.0, 2.3)).to_dict(), "source": "match",
                                              "error_cm": 3.0}}}
    app.store.put("rig", app.names[0], data, "test")
    app.reload()
    st = act(app, "status")
    assert {h["id"]: h["status"] for h in st["heads"]} == {"mh_a": "approximate", "mh_b": "calibrated"}
    assert placements(app.engine.rig)["mh_a"]["approximate"] and not placements(app.engine.rig)["mh_b"]["approximate"]
    assert app._head_info()["mh_a"]["badge"] == "approximate" and app._head_info()["mh_b"]["badge"] == "matched"
    assert any("mh_a and mh_b have the same pose though" in w for w in st["warnings"])  # set from the same touches


def test_saving_a_calibration_brings_the_3d_place_along(app):
    truth = _pair(app, face_b=15.0)
    assert rig_file(app)["place3d"]["mh_b"]["pose"] == "floor"
    _set_b(app, truth)
    p = rig_file(app)["place3d"]["mh_b"]
    assert p["pose"] == "hung" and p["face"] == pytest.approx(15.0, abs=0.5)
    assert placements(app.engine.rig)["mh_b"].get("pose_mismatch") is None
    act(app, "axis_set_copy_pair", fixture="mh_b", to="mh_a", how="same")
    assert rig_file(app)["place3d"]["mh_a"]["pose"] == "hung"


def test_an_old_mismatch_is_drawn_as_calibrated_and_flagged(app):
    _pair(app)
    data = rig_file(app)
    pose = g.match_pose_of((1.3, 3.0, 2.3), "hung", 89.3, 0.5, 540, 270)
    data["calibration"] = {"heads": {"mh_b": {**pose.to_dict(), "source": "axis", "error_deg": [0.2, 0.3, 0.1]}}}
    app.store.put("rig", app.names[0], data, "test")  # place3d still says floor (as on the gig PC)
    app.reload()
    p = placements(app.engine.rig)["mh_b"]
    assert p["pose"] == "hung" and p["pose_mismatch"] == {"place3d": "floor", "calibration": "hung"}
    assert any(w.startswith("mh_b: its 3D place says floor, its calibration says hung") for w in act(app, "status")["warnings"])
    assert rig_file(app)["place3d"]["mh_b"]["pose"] == "floor"  # flagged, not rewritten on load


def test_head_aims_use_the_copied_pose(app):
    truth = _pair(app)
    _set_b(app, truth)
    act(app, "axis_set_copy_pair", fixture="mh_b", to="mh_a", how="same")
    app.store.put_point(app.names[0], "drums", {"at": list(KIT)})
    app.reload()
    aims = head_aims(app.engine.rig, "drums")
    assert _lands(truth["mh_a"], aims["mh_a"]["pan"], aims["mh_a"]["tilt"], KIT)
    assert _lands(truth["mh_b"], aims["mh_b"]["pan"], aims["mh_b"]["tilt"], KIT)
