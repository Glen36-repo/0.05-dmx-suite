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

