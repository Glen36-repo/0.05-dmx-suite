"""v9 Part D: Move FX in stage space - shapes and directions in metres, the same on a hung and an upright head;
constant floor speed; Follow; head space unchanged. Rule tests under both profiles."""

import copy
import math

from dmx_suite import stagegeo as g
from dmx_suite.classify import auto_rig
from dmx_suite.fixtures import parse_patch
from dmx_suite.fxbanks import BY_ID, can_run
from dmx_suite.palettes import Palettes
from dmx_suite.rig import parse_rig
from dmx_suite.scenes import ScenePlayer, parse_scene
from dmx_suite.stagepoints import with_stage_points

from conftest import PATCH, RIG
from rulecheck import _axis, rule_matrix

HUNG = g.HeadPose((-1.5, 3.0, 3.0), (math.pi, 0.0, 0.3))
UPRIGHT = g.HeadPose((2.0, 3.5, 1.5), (0.0, 0.0, -0.4))
POSES = {"mh_a": HUNG, "mh_b": UPRIGHT}


def patch_dict():
    p = copy.deepcopy(PATCH)
    p["fixtures"].append({"id": "mh_b", "type": "head", "address": 80, "groups": ["heads"]})
    return p


def rig_dict(calibrated=True, points=None):
    d = copy.deepcopy(RIG)
    d["head_limits"] = {}
    if calibrated:
        d["calibration"] = {"stage": {"width": 6, "depth": 4}, "heads": {f: p.to_dict() for f, p in POSES.items()}}
    if points:
        d["positions"] = points
    return d


def setup(calibrated=True, points=None):
    patch = parse_patch(patch_dict())
    rig = parse_rig(rig_dict(calibrated, points), patch)
    pal = with_stage_points(Palettes().with_points(rig.points), rig)
    return patch, rig, pal


def play(layer, calibrated=True, points=None, seconds=8.0, fps=20):
    patch, rig, pal = setup(calibrated, points)
    sc = parse_scene({"name": "t", "layers": [{"fixtures": ["mh_a", "mh_b"], "effect": "move", **layer}]}, patch, pal)
    player = ScenePlayer(sc, rig, 0.0)
    out = []
    for k in range(int(seconds * fps)):
        look = player(k / fps)
        out.append({f: (look.fixtures[f].pan, look.fixtures[f].tilt) for f in ("mh_a", "mh_b") if f in look.fixtures})
    return out, pal


def floor_hit(fid, pt, z=0.0):
    return g.beam_hit(POSES[fid], pt[0], pt[1], g.height_plane(z))


def test_a_hung_and_an_upright_head_draw_the_same_floor_circle():
    frames, pal = play({"pattern": "circle", "period_s": 8, "size_m": 1.0, "spread": 0})
    c = pal.stage.centre
    for f in frames:
        a, b = floor_hit("mh_a", f["mh_a"]), floor_hit("mh_b", f["mh_b"])
        assert a is not None and b is not None
        assert g.norm(g.sub(a, b)) < 0.05  # the same spot
        assert abs(math.hypot(a[0] - c[0], a[1] - c[1]) - 1.0) < 0.05  # on the circle


def test_sky_scan_goes_up_on_both_mounts():
    frames, _ = play({"pattern": "sky_scan", "period_s": 6})
    for f in frames:
        for fid in POSES:
            d = g.beam(POSES[fid], *f[fid])
            assert d[2] > 0.3  # well up, whatever the mount
            hit = g.beam_hit(POSES[fid], *f[fid], g.height_plane(5.0))
            assert hit is not None and abs(hit[2] - 5.0) < 1e-6  # on the ceiling


def test_pan_sweep_moves_across_the_stage_the_same_way_on_both():
    frames, _ = play({"pattern": "pan_sweep", "period_s": 8, "size_m": 1.5}, seconds=2.0)
    first = {fid: floor_hit(fid, frames[0][fid]) for fid in POSES}
    later = {fid: floor_hit(fid, frames[-1][fid]) for fid in POSES}
    for fid in POSES:
        dx, dy = later[fid][0] - first[fid][0], later[fid][1] - first[fid][1]
        assert dx > 0.5 and abs(dy) < 0.05  # across (x), not up / downstage


def test_constant_floor_speed():
    fps = 40
    frames, _ = play({"pattern": "shape", "shape": "square", "size_m": 1.0, "floor_speed": 0.5}, seconds=6, fps=fps)
    pts = [floor_hit("mh_a", f["mh_a"]) for f in frames]
    speeds = [math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) * fps for i in range(len(pts) - 1)]
    steady = [s for s in speeds if s > 0.1]  # leave out the wrap at a corner sample, if any
    assert len(steady) > 0.9 * len(speeds)
    assert all(abs(s / 0.5 - 1) < 0.05 for s in steady)


def test_head_space_is_unchanged():
    layer = {"pattern": "circle", "period_s": 8, "size": 0.2}
    uncal, _ = play(layer, calibrated=False)
    head, _ = play({**layer, "space": "head"}, calibrated=True)
    assert uncal == head


def test_auto_is_stage_only_when_calibrated():
    uncal, pal = play({"pattern": "circle", "period_s": 8}, calibrated=False)
    assert pal.stage is None
    staged, _ = play({"pattern": "circle", "period_s": 8}, calibrated=True)
    assert staged != uncal


def test_follow_path_and_live_target():
    points = {"kit": {"at": [0.0, 2.6, 0.0]}, "singer": {"at": [1.0, 1.0, 0.0]}}
    layer = {"pattern": "follow", "points": ["kit", "singer"], "period_s": 4}
    frames, pal = play(layer, points=points, seconds=8.0, fps=10)
    at0 = floor_hit("mh_a", frames[0]["mh_a"])
    at1 = floor_hit("mh_b", frames[40]["mh_b"])  # 4 s = one leg: at the singer
    assert g.norm(g.sub(at0, (0.0, 2.6, 0.0))) < 0.02 and g.norm(g.sub(at1, (1.0, 1.0, 0.0))) < 0.02
    # a live target takes over (both heads), and clearing it goes back to the path
    patch, rig, pal = setup(points=points)
    sc = parse_scene({"name": "t", "layers": [{"fixtures": ["mh_a", "mh_b"], "effect": "move", **layer}]}, patch, pal)
    player = ScenePlayer(sc, rig, 0.0)
    pal.stage.follow = (-0.5, 1.5, 0.0)
    look = player(1.0)
    for fid in POSES:
        assert g.norm(g.sub(floor_hit(fid, (look.fixtures[fid].pan, look.fixtures[fid].tilt)), (-0.5, 1.5, 0.0))) < 0.02
    pal.stage.follow = None
    look = player(0.0)
    assert g.norm(g.sub(floor_hit("mh_a", (look.fixtures["mh_a"].pan, look.fixtures["mh_a"].tilt)), (0.0, 2.6, 0.0))) < 0.02


def test_follow_needs_a_calibrated_head():
    _p, rig, _ = setup(calibrated=False)
    assert not can_run(BY_ID["follow"], auto_rig(rig))
    _p, rig, _ = setup(calibrated=True)
    assert can_run(BY_ID["follow"], auto_rig(rig))


def test_stage_moves_keep_the_rules_under_both_profiles():
    """A stage-space circle through the engine: limits held (rule 8), nothing else glows, no haze, grand master
    doesn't move a head (rule 6)."""
    from dmx_suite.look import Look

    rig = {"calibration": {"heads": {"mh_a": HUNG.to_dict()}}, "head_limits": {"mh_a": {"pan": [20, 80], "tilt": [10, 70]}}}
    r = parse_rig({**RIG, **rig}, parse_patch(PATCH))
    pal = with_stage_points(Palettes().with_points(r.points), r)

    def action(e, clock):
        sc = parse_scene({"name": "t", "layers": [{"fixtures": ["mh_a"], "colour": "#ff0000"},
                                                   {"fixtures": ["mh_a"], "effect": "move", "pattern": "circle",
                                                    "size_m": 3.0, "period_s": 1}]}, e.rig.patch, pal)
        e.source = ScenePlayer(sc, e.rig, clock.t)
        e.base_look = Look()

    def after(e, clock):
        assert 0.2 - 1e-3 <= _axis(e, "mh_a", "pan") <= 0.8 + 1e-3
        assert 0.1 - 1e-3 <= _axis(e, "mh_a", "tilt") <= 0.7 + 1e-3

    rule_matrix(action, seconds=1.0, rig=rig, unused=("bar_1", "bar_2", "wash", "uk"), after=after)


def test_panel_and_overrides_know_the_stage_params():
    from dmx_suite import fxoverrides as fo

    keys = {p.key for p in fo.editable_params(BY_ID["circle"])}
    assert {"space", "plane", "height", "size_m", "centre_point", "floor_speed"} <= keys
    assert fo.check_params(BY_ID["circle"], {"space": "stage", "size_m": 2.0}, "test") == {"space": "stage", "size_m": 2.0}


def test_follow_target_on_the_app(tmp_path):
    import shutil

    import pytest
    from test_autopilot import SHOWS

    from dmx_suite.app import App
    from dmx_suite.output import LogDriver
    from dmx_suite.showfiles import load_show
    from dmx_suite.stagepoints import set_follow
    from dmx_suite.web.server import CLAUDE_WRITES

    root = tmp_path / "shows"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups"))
    app = App(load_show(root), [LogDriver()], log_dir=tmp_path / "logs")
    with pytest.raises(ValueError, match="calibrate"):
        set_follow(app, (0, 2, 0))
    data = app.store.read("rig", app.names[0])
    data["calibration"] = {"heads": {"mh_a": HUNG.to_dict(), "mh_b": UPRIGHT.to_dict()}}
    app.store.put("rig", app.names[0], data, "test")
    app.reload()
    assert set_follow(app, (0, 2, 0)) == {"follow": [0.0, 2.0, 0.0]}
    assert app.files.palettes.stage.follow == (0.0, 2.0, 0.0)
    assert set_follow(app, None) == {"follow": None}
    app.set_gig_lock(True)
    with pytest.raises(ValueError, match="gig lock"):
        set_follow(app, (0, 2, 0))
    assert "/api/follow" in CLAUDE_WRITES
