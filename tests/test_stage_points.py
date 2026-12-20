# ruff: noqa: F811 - pytest fixtures imported from test_autopilot are used as arguments
"""v9 Part C: stage points (`at: [x, y, z]` m) on calibrated heads, worked out at load through the palettes'
point table; aim, convert, from beam; manual mount. Rule tests under both profiles."""

import copy
import math

import pytest
import yaml
from test_autopilot import app  # noqa: F401 - pytest fixture

from dmx_suite import stagegeo as g
from dmx_suite.fixtures import parse_patch
from dmx_suite.palettes import Palettes
from dmx_suite.rig import parse_rig
from dmx_suite.stagepoints import aim_at, convert_point, point_from_beam, points_view, with_stage_points
from dmx_suite.web.server import CLAUDE_WRITES

from conftest import PATCH, RIG
from rulecheck import _axis, rule_matrix

POSE = g.HeadPose((0.5, 4.0, 3.0), (math.pi, 0.0, 0.3))  # mh_a, hung over the back of the stage
KIT = [0.0, 2.6, 0.8]
TRUE = {"mh_a": g.HeadPose((-2.0, 3.5, 3.0), (math.pi, 0.0, 0.2)),
        "mh_b": g.HeadPose((2.2, 3.8, 3.2), (math.pi, 0.0, -0.3))}


def rig_dict(points, calibrated=True, limits=None):
    d = copy.deepcopy(RIG)
    d["head_limits"] = limits or {}
    d["positions"] = points
    if calibrated:
        d["calibration"] = {"heads": {"mh_a": POSE.to_dict()}}
    return d


def resolved(d):
    rig = parse_rig(d, parse_patch(PATCH))
    pal = with_stage_points(Palettes().with_points(rig.points), rig)
    return rig, pal


def lands(pose, pan, tilt, target):
    hit = g.beam_hit(pose, pan, tilt, g.height_plane(target[2]))
    return hit is not None and g.norm(g.sub(hit, tuple(target))) < 0.02


# ---------------------------------------------------------------- resolving

def test_a_stage_point_is_hit_by_the_calibrated_head():
    _rig, pal = resolved(rig_dict({"kit": {"at": KIT}}))
    pan, tilt = pal.position("kit", "mh_a", "test")
    assert lands(POSE, pan, tilt, KIT)


def test_calibrated_heads_use_at_over_their_own_values():
    _rig, pal = resolved(rig_dict({"kit": {"at": KIT, "heads": {"mh_a": {"pan": 0.1, "tilt": 0.1}}}}))
    assert pal.position("kit", "mh_a", "test") != (0.1, 0.1)


def test_heads_that_arent_calibrated_keep_their_own_or_star_values():
    _rig, pal = resolved(rig_dict({"kit": {"at": KIT, "heads": {"*": {"pan": 0.3, "tilt": 0.4}}}}, calibrated=False))
    assert pal.position("kit", "mh_a", "test") == (0.3, 0.4)
    _rig, pal = resolved(rig_dict({"kit": {"at": KIT}}, calibrated=False))
    assert pal.position("kit", "mh_a", "test") is None
    assert any("isn't set for mh_a" in w for w in pal.warnings)


def test_out_of_reach_holds_inside_the_limits_with_a_warning():
    limits = {"mh_a": {"pan": [45, 55], "tilt": [40, 45]}}
    _rig, pal = resolved(rig_dict({"far": {"at": [-6.0, -2.0, 0.0]}}, limits=limits))
    pan, tilt = pal.position("far", "mh_a", "test")
    assert 0.45 <= pan <= 0.55 and 0.40 <= tilt <= 0.45
    assert any("can't reach it" in w for w in pal.warnings)


def test_no_stage_points_changes_nothing():
    d = rig_dict({"kit": {"heads": {"mh_a": {"pan": 0.4, "tilt": 0.6}}}})
    rig = parse_rig(d, parse_patch(PATCH))
    plain = Palettes().with_points(rig.points)
    staged = with_stage_points(Palettes().with_points(rig.points), rig)
    assert staged.positions == plain.positions and staged.warnings == plain.warnings


def test_the_heads_go_there_at_output_under_both_profiles():
    _rig, pal = resolved(rig_dict({"kit": {"at": KIT}}))
    pan, tilt = pal.position("kit", "mh_a", "test")
    look = {"fixtures": {"mh_a": {"colour": [1, 0, 0], "pan": pan, "tilt": tilt}}}
    cal = {"calibration": {"heads": {"mh_a": POSE.to_dict()}}, "head_limits": {}}

    def after(e, clock):
        p, t = _axis(e, "mh_a", "pan"), _axis(e, "mh_a", "tilt")
        assert abs(p - pan) < 2 / 65535 and abs(t - tilt) < 2 / 65535  # 16-bit
        assert lands(POSE, p, t, KIT)

    rule_matrix(lambda e, c: None, seconds=0.25, rig=cal, look=look, after=after)


# ---------------------------------------------------------------- on the app

def calibrate(app, heads=("mh_a", "mh_b")):
    data = app.store.read("rig", app.names[0])
    data["calibration"] = {"heads": {f: TRUE[f].to_dict() for f in heads}}
    app.store.put("rig", app.names[0], data, "test calibration")
    app.reload()


def put_point(app, name, value):
    app.store.put_point(app.names[0], name, value)
    app.reload()


def test_saving_a_calibration_moves_the_points(app):
    put_point(app, "kit2", {"at": KIT})
    assert "mh_a" not in app.files.palettes.positions["kit2"]
    calibrate(app)
    for fid, pose in TRUE.items():
        pan, tilt = app.files.palettes.position("kit2", fid, "test")
        assert lands(pose, pan, tilt, KIT)
    view = points_view(app.engine.rig)["kit2"]
    assert view["at"] == KIT and set(view["stage_heads"]) == {"mh_a", "mh_b"}


def test_convert_finds_where_the_beams_meet(app):
    calibrate(app)
    spot = (0.4, 2.0, 0.0)
    heads = {f: {"pan": g.aim(p, spot).pan, "tilt": g.aim(p, spot).tilt} for f, p in TRUE.items()}
    put_point(app, "spot", {"heads": heads})
    r = convert_point(app, "spot")
    assert g.norm(g.sub(tuple(r["at"]), spot)) < 0.02 and r["spread_cm"] < 1
    pt = app.engine.rig.points["spot"]
    assert pt.at is not None and set(pt.heads) == {"mh_a", "mh_b"}  # per-head values kept


def test_from_beam_saves_where_the_held_beam_lands(app):
    calibrate(app)
    target = (-0.5, 1.5, 1.6)
    a = g.aim(TRUE["mh_b"], target)
    app.engine.override_position("mh_b", a.pan, a.tilt)
    r = point_from_beam(app, "singer_face", "mh_b", 1.6)
    assert g.norm(g.sub(tuple(r["at"]), target)) < 0.01
    assert app.engine.rig.points["singer_face"].at is not None
    with pytest.raises(ValueError, match="aim mh_a"):
        point_from_beam(app, "x", "mh_a")


def test_aim_moves_the_calibrated_heads_only(app):
    calibrate(app, heads=("mh_a",))
    r = aim_at(app, ["heads"], 0.0, 2.0, 0.0)
    assert r["moved"] == ["mh_a"] and r["not_calibrated"] == ["mh_b"]
    pan, tilt = app.engine.position_override["mh_a"]
    assert lands(TRUE["mh_a"], pan, tilt, (0.0, 2.0, 0.0))
    assert "/api/aim" in CLAUDE_WRITES


def test_aim_is_refused_under_gig_lock_and_while_a_show_runs(app):
    calibrate(app)
    app.set_gig_lock(True)
    with pytest.raises(ValueError, match="gig lock"):
        aim_at(app, ["mh_a"], 0, 2, 0)
    app.set_gig_lock(False)
    app.autopilot.set_on(True, app.t.t)
    # H (gig 19/12/2026): with the Autopilot on, aim holds only the heads it moves (was refused)
    assert aim_at(app, ["mh_a"], 0, 2, 0)["moved"] == ["mh_a"] and set(app.engine.position_override) == {"mh_a"}
    app.autopilot.set_on(False, app.t.t)


def test_manual_mount_from_the_wizard(app):
    app.calibration.action({"action": "mount", "fixture": "mh_b", "mount": "hung"})
    assert app.engine.rig.head_mount("mh_b") == "hung"
    rig = yaml.safe_load((app.files.root / "rigs" / f"{app.names[0]}.yaml").read_text(encoding="utf-8"))
    assert rig["mount"] == {"mh_b": "hung"}
    app.calibration.action({"action": "mount", "fixture": "mh_b", "mount": ""})
    assert app.engine.rig.head_mount("mh_b") is None
