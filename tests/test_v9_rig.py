"""v9 A2: calibration data in the rig file (stagecal.py), stage points (`at`), room zones, mounts, format 9."""

from __future__ import annotations

import copy
import datetime
import random

import pytest
import yaml

from dmx_suite import stagegeo as g
from dmx_suite import versions
from dmx_suite.fixtures import ConfigError, parse_patch
from dmx_suite.rig import parse_rig
from dmx_suite.stagecal import room_zone_dict
from dmx_suite.versions import FORMAT, FormatError, upgrade

from conftest import PATCH, RIG, unpinned

MARKS = {"M1": [-1.0, 1.0, 0], "M2": [1.0, 1.0, 0], "M3": [1.0, 3.0, 0], "M4": [-1.0, 3.0, 0]}
POSE = g.HeadPose((-2.1, 0.4, 3.0), (3.1, 0.0, 0.05))  # hung


def aims_for(pose: g.HeadPose) -> dict[str, list[float]]:
    return {k: [g.aim(pose, tuple(m)).pan, g.aim(pose, tuple(m)).tilt] for k, m in MARKS.items()}


CAL = {
    "stage": {"width": 6.0, "depth": 4.0},
    "marks": MARKS,
    "aims": {"mh_a": aims_for(POSE)},
    "heads": {"mh_a": {**POSE.to_dict(), "error_cm": 1.2, "marks_used": 4, "date": "05/12/2026"}},
}


def rig_with(**extra):
    d = copy.deepcopy(RIG)
    d.update(copy.deepcopy(extra))
    return parse_rig(d, parse_patch(PATCH))


def test_no_v9_keys_is_as_before(rig):
    assert rig.calibration is None and rig.room_zones == [] and rig.mount == {}
    assert rig.pose("mh_a") is None and rig.head_mount("mh_a") is None


def test_calibration_parses_and_round_trips():
    r = rig_with(calibration=CAL)
    cal = r.calibration
    assert cal.stage == (6.0, 4.0) and set(cal.marks) == set(MARKS) and not cal.safe_park
    pose = r.pose("mh_a")
    assert g.norm(g.sub(pose.pos, POSE.pos)) < 1e-3 and r.head_mount("mh_a") == "hung"
    h = cal.heads["mh_a"]
    assert h.error_cm == 1.2 and h.marks_used == 4 and h.date == "05/12/2026"
    again = rig_with(calibration=cal.to_dict()).calibration
    assert again.to_dict() == cal.to_dict()


def test_a_solved_pose_saves_and_loads_the_same():
    rng = random.Random(1)
    aims = {k: (round(p + rng.gauss(0, 0.1) / 540, 5), round(t + rng.gauss(0, 0.1) / 270, 5))
            for k, (p, t) in aims_for(POSE).items()}
    s = g.solve({k: tuple(v) for k, v in MARKS.items()}, aims)
    r = rig_with(calibration={"marks": MARKS, "aims": {"mh_a": {k: list(v) for k, v in aims.items()}},
                              "heads": {"mh_a": {**s.pose.to_dict(), "error_cm": s.error_cm, "marks_used": s.marks_used}}})
    loaded = r.pose("mh_a")
    for m in MARKS.values():
        a, b = g.aim(s.pose, tuple(m)), g.aim(loaded, tuple(m))
        assert abs(a.pan - b.pan) < 1e-4 and abs(a.tilt - b.tilt) < 1e-4


def test_yaml_dates_and_floor_alias():
    r = rig_with(calibration={**CAL, "heads": {"mh_a": {**CAL["heads"]["mh_a"], "date": datetime.date(2026, 12, 5)}}},
                 mount={"mh_a": "floor"})
    assert r.calibration.heads["mh_a"].date == "05/12/2026"
    assert r.mount == {"mh_a": "upright"}
    assert r.head_mount("mh_a") == "hung"  # calibration wins over the manual setting


def test_manual_mount_without_calibration():
    assert rig_with(mount={"mh_a": "side_l"}).head_mount("mh_a") == "side_l"


def test_room_zones():
    zones = [{"name": "Audience eyes", "x": [-4, 4], "y": [-6, 0], "z": [1.0, 2.0]},
             {"name": "Mirror", "x": [2, 3], "y": [3, 4], "z": [0, 2], "black": True}]
    r = rig_with(room_zones=zones)
    assert [b.name for b in r.room_zones] == ["Audience eyes", "Mirror"]
    assert r.room_zones[0].contains((0.0, -3.0, 1.5)) and r.room_zones[1].black
    assert [room_zone_dict(b) for b in r.room_zones] == [
        {"name": "Audience eyes", "x": [-4.0, 4.0], "y": [-6.0, 0.0], "z": [1.0, 2.0]},
        {"name": "Mirror", "x": [2.0, 3.0], "y": [3.0, 4.0], "z": [0.0, 2.0], "black": True}]


def test_stage_point_at():
    r = rig_with(positions={"kit": {"at": [0, 2.6, 0.8], "description": "Drum kit"},
                            "singer": {"at": [0.5, 1.0, 1.5], "heads": {"mh_a": {"pan": 0.5, "tilt": 0.4}}}})
    assert r.points["kit"].at == (0.0, 2.6, 0.8) and r.points["kit"].heads == {}
    assert r.points["singer"].heads == {"mh_a": (0.5, 0.4)}  # both kinds: per-head values kept as the fallback
    d = r.points["singer"].to_dict()
    assert d["at"] == [0.5, 1.0, 1.5] and d["heads"] == {"mh_a": {"pan": 0.5, "tilt": 0.4}}
    assert "at" not in rig_with(positions={"x": {"heads": {"mh_a": {"pan": 0.5, "tilt": 0.5}}}}).points["x"].to_dict()


@pytest.mark.parametrize("extra, msg", [
    ({"calibration": {**CAL, "heads": {"nope": CAL["heads"]["mh_a"]}}}, "isn't a moving head"),
    ({"calibration": {**CAL, "heads": {"uk": CAL["heads"]["mh_a"]}}}, "isn't a moving head"),  # colour only
    ({"calibration": {**CAL, "marks": {**MARKS, "M2": [0, 1.0, 0], "M3": [0, 2.0, 0], "M4": [0, 3.0, 0], "M1": [0, 0.5, 0]}}},
     "in a line"),
    ({"calibration": {**CAL, "aims": {"mh_a": {"M1": [1.2, 0.5]}}}}, "out of range"),
    ({"calibration": {**CAL, "aims": {"mh_a": {"M9": [0.5, 0.5]}}}}, "no mark 'M9'"),
    ({"calibration": {**CAL, "marks": {"M1": [0, 1]}}}, r"\[x, y, z\]"),
    ({"calibration": {**CAL, "heads": {"mh_a": {"pos": [0, 0, 3]}}}}, "pos and rot"),
    ({"calibration": {**CAL, "heads": {"mh_a": {**CAL["heads"]["mh_a"], "date": "next week"}}}}, "DD/MM/YYYY"),
    ({"calibration": {**CAL, "wobble": 1}}, "calibration:"),
    ({"room_zones": [{"name": "Bar", "x": [3, 1], "y": [0, 1], "z": [0, 1]}]}, "must be less than"),
    ({"room_zones": [{"name": "A", "x": [0, 1], "y": [0, 1], "z": [0, 1]}] * 2}, "names must differ"),
    ({"room_zones": [{"x": [0, 1], "y": [0, 1], "z": [0, 1]}]}, "name, x, y, z"),
    ({"mount": {"mh_a": "sideways"}}, "floor, hung, side_l or side_r"),
    ({"mount": {"uk": "hung"}}, "isn't a moving head"),
    ({"positions": {"kit": {"at": [0, 1]}}}, r"\[x, y, z\]"),
    ({"positions": {"kit": {"at": [0, 1, float("nan")]}}}, "a number"),
    ({"positions": {"kit": {"at": [0, 500, 0]}}}, "out of range"),
])
def test_bad_values_are_refused(extra, msg):
    with pytest.raises(ConfigError, match=msg):
        rig_with(**extra)


# --- format 9 ---------------------------------------------------------------------------------------------------

def test_format_is_9():
    assert FORMAT >= 9


def test_a_format_8_rig_loads_unchanged():
    d = {"version": 8, "name": "old", "head_limits": {"mh_a": {"pan": [10, 90]}}, "positions": {"kit": {"heads": {}}}}
    out = unpinned(upgrade(copy.deepcopy(d), "rig"))
    assert out == {k: v for k, v in d.items() if k != "version"}


def test_a_format_9_rig_is_refused_by_a_format_8_app(monkeypatch):
    doc = versions.stamped({"name": "cal", "calibration": CAL})
    assert doc["version"] == FORMAT
    monkeypatch.setattr(versions, "FORMAT", 8)
    with pytest.raises(FormatError, match="newer"):
        versions.upgrade(yaml.safe_load(yaml.safe_dump(doc)), "rig")


def test_shipped_show_files_are_current_format():
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent / "shows"
    for p in versions.show_files(root):
        assert yaml.safe_load(p.read_text(encoding="utf-8")).get("version") == FORMAT, p


def test_stage_point_with_every_head_entry():
    """v8's `*` (every head without its own entry) sits alongside v9's `at`."""
    r = rig_with(positions={"kit": {"at": [0, 2.6, 0.8], "heads": {"*": {"pan": 0.5, "tilt": 0.6},
                                                                     "mh_a": {"pan": 0.4, "tilt": 0.5}}}})
    p = r.points["kit"]
    assert p.at == (0.0, 2.6, 0.8) and p.heads == {"*": (0.5, 0.6), "mh_a": (0.4, 0.5)}
    assert rig_with(positions={"kit": p.to_dict()}).points["kit"].to_dict() == p.to_dict()
