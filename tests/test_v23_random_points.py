# ruff: noqa: F811 - pytest fixtures imported from test_autopilot are used as arguments
"""v23 A1: Random positions (random_points) moves the heads: a new spot per head every period (or beats), random
round the centre (stage or head space) unless `points` / `tags` name points, sized by the v22 Move master."""

import math

from test_autopilot import app, run  # noqa: F401 - pytest fixture
from test_stage_fx import POSES, play
from test_v7_layers import staggered

from dmx_suite import movemaster
from dmx_suite.fixtures import parse_patch
from dmx_suite.fxbanks import BY_ID, Pick
from dmx_suite.palettes import Palettes
from dmx_suite.rig import parse_rig
from dmx_suite.scenes import ScenePlayer, parse_scene
from dmx_suite.stagepoints import with_stage_points

from conftest import PATCH, RIG
from rulecheck import _axis, rule_matrix

FPS = 20


def spots(frames, fid, period, dark=0.6):
    """Where the head sits mid-slot (after the dark move), one per period."""
    n = int(len(frames) / (period * FPS))
    return [frames[int((k + 0.5) * period * FPS)][fid] for k in range(n)]


def test_moves_every_period_on_calibrated_and_uncalibrated_heads():
    for cal in (True, False):
        frames, _ = play({"pattern": "random_points", "period_s": 2, "spread": 1.0}, calibrated=cal, seconds=12)
        for fid in POSES:
            s = spots(frames, fid, 2)
            assert len(s) == 6
            assert all(a != b for a, b in zip(s, s[1:])), (cal, fid, s)  # a new spot every period
            assert len({(round(p, 4), round(t, 4)) for p, t in s}) == len(s)


def test_stage_spots_land_inside_the_size_footprint():
    from dmx_suite import stagegeo as g

    frames, pal = play({"pattern": "random_points", "period_s": 1, "size_m": 1.0, "spread": 0}, seconds=10)
    c = pal.stage.centre
    for s in spots(frames, "mh_a", 1):
        hit = g.beam_hit(POSES["mh_a"], *s, g.height_plane(0.0))
        assert hit is not None and math.hypot(hit[0] - c[0], hit[1] - c[1]) <= 1.0 + 0.05


def test_dark_while_it_moves_and_glide_when_dark_move_is_0():
    patch, rig = parse_patch(PATCH), parse_rig({**RIG, "head_limits": {}}, parse_patch(PATCH))
    pal = Palettes().with_points(rig.points)

    def player(**kw):
        sc = parse_scene({"name": "t", "layers": [{"fixtures": ["mh_a"], "colour": "#ff0000"},
                                                  {"fixtures": ["mh_a"], "effect": "move", "pattern": "random_points",
                                                   "period_s": 2, **kw}]}, patch, pal)
        return ScenePlayer(sc, rig, 0.0)

    def dark(lk):
        return not lk.fixtures["mh_a"].colour

    p = player(dark_move_s=0.5)
    assert not dark(p(0.1))  # the first spot: nowhere it came from
    assert dark(p(2.1)) and not dark(p(2.7))
    g = player(dark_move_s=0)
    pans = [g(2 + k / 40).fixtures["mh_a"].pan for k in range(33)]
    steps = [abs(b - a) for a, b in zip(pans, pans[1:])]
    assert max(steps) < 0.5 * abs(pans[-1] - pans[0]) + 1e-9 and not dark(g(2.1))  # glides, lit


def test_size_0_holds_only_when_set():
    frames, _ = play({"pattern": "random_points", "period_s": 1, "size": 0.0}, calibrated=False, seconds=6)
    assert {f["mh_a"] for f in frames} == {(0.5, 0.5)}
    frames, _ = play({"pattern": "random_points", "period_s": 1}, calibrated=False, seconds=6)  # the default moves
    assert len({f["mh_a"] for f in frames}) > 3
    assert BY_ID["random_points"].layer["size"] > 0  # the Autopilot's default is not a no-move


def test_points_jumps_between_those_points_only_never_twice_running():
    pts = {n: {"tags": [], "heads": {"mh_a": {"pan": x, "tilt": 0.4}, "mh_b": {"pan": x, "tilt": 0.6}}}
           for n, x in (("a", 0.2), ("b", 0.4), ("c", 0.6), ("d", 0.8))}
    frames, _ = play({"pattern": "random_points", "period_s": 1, "points": ["a", "c", "d"], "spread": 1.0},
                     calibrated=False, points=pts, seconds=30)
    s = [p for p, _t in spots(frames, "mh_a", 1)]
    assert set(s) == {0.2, 0.6, 0.8}  # b never: not in `points`
    assert all(a != b for a, b in zip(s, s[1:]))
    one, _ = play({"pattern": "random_points", "period_s": 1, "points": ["b"]}, calibrated=False, points=pts, seconds=4)
    assert {f["mh_a"] for f in one} == {(0.4, 0.4)}  # one candidate: holds it


def test_on_the_move_master():
    from dmx_suite.fxoverrides import check_params  # noqa: F401 - the size override path is the generic one

    it = BY_ID["random_points"]
    assert "random_points" not in movemaster.NO_SIZE and movemaster.has_size(it.layer)
    assert movemaster.kind(it) == "master"
    from dmx_suite.fxbanks import RideSettings, _apply_ride

    out = _apply_ride(dict(it.layer), it, RideSettings())
    assert out["size_master"] == "master" and out["size_k"] > 0
    # an old (format 19) rig's upgrade doesn't pin it "as before": it had no size to keep
    from dmx_suite.versions import _rig_19_to_20

    assert "random_points" not in _rig_19_to_20({})["autopilot"]["fx"]


def test_master_size_scales_the_spread_of_spots():
    def width(size_m):
        movemaster.MASTER.reset()
        movemaster.MASTER.set(size_m)
        movemaster.MASTER.cur = size_m
        frames, _ = play({"pattern": "random_points", "period_s": 0.5, "size_master": "master", "size_k": 0.5},
                         calibrated=False, seconds=20)
        pans = [f["mh_a"][0] for f in frames]
        return max(pans) - min(pans)

    try:
        assert width(8.0) > 2 * width(1.0) > 0
    finally:
        movemaster.MASTER.reset()


def test_random_points_keeps_the_rules_under_both_profiles():
    """Limits held (rule 8) on calibrated and uncalibrated heads, nothing else glows, no haze, grand master."""
    from dmx_suite.look import Look

    for cal in (True, False):
        rig = {"head_limits": {"mh_a": {"pan": [40, 60], "tilt": [40, 60]}}}
        if cal:
            rig["calibration"] = {"heads": {"mh_a": POSES["mh_a"].to_dict()}}
        r = parse_rig({**RIG, **rig}, parse_patch(PATCH))
        pal = with_stage_points(Palettes().with_points(r.points), r)

        def action(e, clock, pal=pal):
            sc = parse_scene({"name": "t", "layers": [{"fixtures": ["mh_a"], "colour": "#ff0000"},
                                                       {"fixtures": ["mh_a"], "effect": "move", "pattern": "random_points",
                                                        "size": 0.5, "size_m": 6.0, "period_s": 0.2,
                                                        "dark_move_s": 0}]}, e.rig.patch, pal)
            e.source = ScenePlayer(sc, e.rig, clock.t)
            e.base_look = Look()

        def after(e, clock):
            assert 0.4 - 1e-3 <= _axis(e, "mh_a", "pan") <= 0.6 + 1e-3
            assert 0.4 - 1e-3 <= _axis(e, "mh_a", "tilt") <= 0.6 + 1e-3

        rule_matrix(action, seconds=1.0, rig=rig, unused=("bar_1", "bar_2", "wash", "uk"), after=after)


def pan_out(a, fid):
    fx = a.engine.rig.patch.fixtures[fid]
    ch = next(c for c in fx.type.channels if c.role == "pan")
    return a.engine.frames[fx.universe][fx.slot(ch)]


def test_a_locked_move_layer_still_animates(app):
    staggered(app)
    ap = app.autopilot
    ap.set_on(True, app.t.t)
    ap._play(Pick.from_dict({**ap.st.pick.to_dict(), "move": "random_points"}), app.t.t, "preset", "test", 0, 0, 0.0)
    ap.set_lock("move", True)
    seen = set()
    decisions = []
    for _ in range(12):
        decisions += run(app, 5)
        seen.add((pan_out(app, "mh_a"), pan_out(app, "mh_b")))
    assert ap.st.pick.move == "random_points" and any("colour" in d.layers or "palette" in d.layers for d in decisions)
    assert len(seen) >= 5, seen
