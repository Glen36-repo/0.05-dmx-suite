# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""Bug run 09/12/2026 F1: Random positions moving (`random_moving`). Lit and always moving on a smooth curve through
random spots: a new spot every period (time per spot), never stopping, never dark; beats on the tempo; slower in low
mood; same seed, same path; head speed guard; follows Master; limits and zones still win (rule 8)."""

import copy
import math

import pytest
from test_autopilot import app  # noqa: F401 - pytest fixture
from test_stage_fx import POSES, play, setup
from test_v8_move_fx import play as play_engine

from dmx_suite import movemaster
from dmx_suite.classify import auto_rig
from dmx_suite.effects.ride import _unit_spot
from dmx_suite.fixtures import parse_patch
from dmx_suite.fxbanks import BY_ID, Pick, RideSettings, _apply_ride, can_run, compose
from dmx_suite.fxoverrides import editable_params
from dmx_suite.palettes import Palettes
from dmx_suite.rig import parse_rig
from dmx_suite.scenes import ScenePlayer, parse_scene
from dmx_suite.showfiles import load_show
from dmx_suite.stagepoints import with_stage_points
from dmx_suite.tempo import BEAT_S
from dmx_suite.versions import AFTER_20

from conftest import PATCH, RIG
from rulecheck import _axis, rule_matrix

FPS = 40
SHOWS = __import__("pathlib").Path(__file__).resolve().parents[1] / "shows"
BASE = {"pattern": "random_moving", "period_s": 2, "seed": "s1"}


@pytest.fixture(autouse=True)
def _clean():
    movemaster.MASTER.reset()
    yield
    movemaster.MASTER.reset()


def test_bank_item_as_briefed():
    it = BY_ID["random_moving"]
    assert (it.label, it.bank, it.layer["pattern"], it.busy, it.speed, it.moods, it.layer["period_s"],
            it.layer["size"], it.layer["spread"], it.needs, it.targets) == \
        ("Random positions moving", "move", "random_moving", 0.4, "mid", ("low", "mid", "high"), 2, 0.25, 1.0,
         {"heads": 1}, "heads")
    assert it.layer["low_period_s"] == 5.0
    keys = {p.key for p in editable_params(it)}  # the FX settings panel offers its settings
    assert {"period_s", "low_period_s", "beats", "spread", "mirror", "points"} <= keys and "mood" not in keys


@pytest.mark.parametrize("cal", [True, False])
def test_moves_every_frame_for_10_s_head_and_stage_space(cal):
    frames, _ = play({**BASE, "spread": 1.0}, calibrated=cal, seconds=10, fps=FPS)
    for fid in POSES:
        for a, b in zip(frames, frames[1:]):
            assert a[fid] != b[fid], (cal, fid)  # never still: no two consecutive frames equal


def test_passes_through_spot_k_at_k_times_the_period():
    size = 0.15
    frames, _ = play({**BASE, "spread": 0, "size": size}, calibrated=False, seconds=12, fps=FPS)
    step = max(math.dist(a["mh_a"], b["mh_a"]) for a, b in zip(frames, frames[1:]))
    for k in range(1, 6):
        u, v = _unit_spot({"seed": "s1"}, "", k)
        want = (0.5 + size * u, 0.5 + size * v)
        got = frames[k * 2 * FPS]["mh_a"]
        assert math.dist(got, want) <= step + 1e-3, (k, got, want)  # within one frame of the spot


def _player(**kw):
    patch, rig = parse_patch(PATCH), parse_rig({**RIG, "head_limits": {}}, parse_patch(PATCH))
    pal = Palettes().with_points(rig.points)
    sc = parse_scene({"name": "t", "layers": [{"fixtures": ["mh_a"], "colour": "#ff0000"},
                                              {"fixtures": ["mh_a"], "effect": "move", **BASE, **kw}]}, patch, pal)
    return ScenePlayer(sc, rig, 0.0)


def test_never_dark():
    p = _player()
    for k in range(10 * FPS):
        lk = p(k / FPS)
        assert lk.fixtures["mh_a"].colour, k  # never in run.dark: the head stays lit


def test_beats_mode_steps_on_tempo_and_low_mood_doubles():
    p = _player(spread=0, beats=2)
    q = _player(spread=0, beats=2, mood="low")
    for k in range(1, 4):  # spot k at k x 2 beats; low mood: at k x 4 beats
        u, v = _unit_spot({"seed": "s1"}, "", k)
        want = (0.5 + 0.2 * u, 0.5 + 0.2 * v)
        at = p(k * 2 * BEAT_S).fixtures["mh_a"]
        assert math.dist((at.pan, at.tilt), want) < 1e-3
        at = q(k * 4 * BEAT_S).fixtures["mh_a"]
        assert math.dist((at.pan, at.tilt), want) < 1e-3


def test_low_mood_uses_the_low_time_per_spot():
    p = _player(spread=0, mood="low", low_period_s=5)
    for k in (1, 2):
        u, v = _unit_spot({"seed": "s1"}, "", k)
        at = p(k * 5.0).fixtures["mh_a"]
        assert math.dist((at.pan, at.tilt), (0.5 + 0.2 * u, 0.5 + 0.2 * v)) < 1e-3
    # the Autopilot's low mood pick marks its Move layer; mid / high don't; Ride speed scales both times
    ar = auto_rig(load_show(SHOWS, rig="full").rig)
    for mood, want in (("low", "low"), ("mid", None), (None, None)):
        data = compose(Pick(move="random_moving", palette="neon", mood=mood), ar, ["#ff0000"])
        mv = next(ly for ly in data["layers"] if ly.get("effect") == "move")
        assert mv.get("mood") == want
    it = BY_ID["random_moving"]
    out = _apply_ride(copy.deepcopy(it.layer), it, RideSettings(speed=2.0))
    assert out["period_s"] == 1.0 and out["low_period_s"] == 2.5
    assert Pick(move="x", mood="low") == Pick(move="x") and Pick(move="x", mood="low").key() == Pick(move="x").key()
    assert Pick.from_dict(Pick(move="x", mood="low").play_dict()).mood == "low"
    assert "mood" not in Pick(move="x", mood="low").to_dict()  # saved looks / presets / the feed: no mood


def test_autopilot_plays_its_pick_with_the_mood(app):
    ap = app.autopilot
    ap.set_on(True, app.t.t)
    ap.set_mood("low", app.t.t)
    ap._play(Pick(move="random_moving", colour="static", palette="neon"), app.t.t, "preset", "test", 0, 0, 0.0)
    assert app.ride_pick.mood == "low" and ap.st.pick.mood == "low"
    assert ap.decisions[-1].mood == "low" and "mood" not in ap.decisions[-1].look  # the log is as before


def test_same_seed_same_path_other_seed_other_path():
    a, _ = play({**BASE, "spread": 1.0}, calibrated=True, seconds=6, fps=FPS)
    b, _ = play({**BASE, "spread": 1.0}, calibrated=True, seconds=6, fps=FPS)
    c, _ = play({**BASE, "spread": 1.0, "seed": "other"}, calibrated=True, seconds=6, fps=FPS)
    assert a == b and a != c


def test_mirror_right_heads_mirror_the_left():
    frames, _ = play({**BASE, "spread": 0, "mirror": True}, calibrated=False, seconds=4, fps=FPS)
    for f in frames:
        (pa, ta), (pb, tb) = f["mh_a"], f["mh_b"]
        assert pa - 0.5 == pytest.approx(-(pb - 0.5), abs=1e-4) and ta == pytest.approx(tb, abs=1e-4)


def test_head_speed_guard_keeps_a_slow_head_in_step():
    """A slow head type (20 s for the full pan): each hop is shortened to what it can travel in one spot's time."""
    patch, rig, pal = setup(False)
    for f in ("mh_a", "mh_b"):
        patch.fixtures[f].type.figures = {**(patch.fixtures[f].type.figures or {}),
                                          "move_speed": {"pan_s": 20.0, "tilt_s": 20.0}}
    sc = parse_scene({"name": "t", "layers": [{"fixtures": ["mh_a"], "effect": "move", **BASE, "spread": 0,
                                               "size": 0.5}]}, patch, pal)
    p = ScenePlayer(sc, rig, 0.0)
    at = [p(k * 2.0).fixtures["mh_a"] for k in range(1, 30)]  # on each spot
    limit = 0.6 * 2.0 / 20.0  # GUARD_MARGIN x time per spot / full travel time
    for a, b in zip(at, at[1:]):
        assert abs(b.pan - a.pan) <= limit + 1e-6 and abs(b.tilt - a.tilt) <= limit + 1e-6
    q = ScenePlayer(sc, rig, 0.0)  # the same again from the start: the same walk
    assert [q(k * 2.0).fixtures["mh_a"].pan for k in range(1, 30)] == [x.pan for x in at]


def test_follows_master_from_the_start():
    it = BY_ID["random_moving"]
    assert movemaster.kind(it) == "master" and movemaster.FACTOR["random_moving"] == 0.5
    assert "random_moving" in AFTER_20

    def width(size_m):
        movemaster.MASTER.reset()
        movemaster.MASTER.set(size_m)
        lay = _apply_ride(copy.deepcopy(it.layer), it, RideSettings())
        lay.pop("trim", None)
        frames, _ = play({**lay, "seed": "s1"}, calibrated=False, seconds=20, fps=10)
        pans = [f["mh_a"][0] for f in frames]
        return max(pans) - min(pans)

    assert width(6.0) > 2 * width(1.0) > 0


@pytest.mark.parametrize("profile", ["0.05_band", "generic"])
def test_keeps_limits_and_zones_and_colour_only_heads_still(profile):
    """Rule 8 at output (limits [10, 90] / [5, 75] and an exclusion zone), rule 7 (the U'King never moves)."""
    e, frames, heads = play_engine("random_moving", 4, profile, 30.0, size=0.5, spread=1.0)
    z = e.rig.head_zones["mh_a"][0]
    tol = 2 / 65535
    for f in frames:
        assert f["uk"] == frames[0]["uk"]
        for h in heads:
            pan, tilt = f[h]
            assert 0.1 - tol <= pan <= 0.9 + tol and 0.05 - tol <= tilt <= 0.75 + tol, (h, pan, tilt)
            assert not z.inside((pan, tilt), margin=1e-3), (h, pan, tilt)


def test_rules_under_both_profiles_calibrated_and_not():
    for cal in (True, False):
        rig = {"head_limits": {"mh_a": {"pan": [40, 60], "tilt": [40, 60]}}}
        if cal:
            rig["calibration"] = {"heads": {"mh_a": POSES["mh_a"].to_dict()}}
        r = parse_rig({**RIG, **rig}, parse_patch(PATCH))
        pal = with_stage_points(Palettes().with_points(r.points), r)

        def action(e, clock, pal=pal):
            from dmx_suite.look import Look

            sc = parse_scene({"name": "t", "layers": [{"fixtures": ["mh_a"], "colour": "#ff0000"},
                                                       {"fixtures": ["mh_a"], "effect": "move", "size": 0.5,
                                                        "size_m": 6.0, **BASE, "period_s": 0.5}]}, e.rig.patch, pal)
            e.source = ScenePlayer(sc, e.rig, clock.t)
            e.base_look = Look()

        def after(e, clock):
            assert 0.4 - 1e-3 <= _axis(e, "mh_a", "pan") <= 0.6 + 1e-3
            assert 0.4 - 1e-3 <= _axis(e, "mh_a", "tilt") <= 0.6 + 1e-3

        rule_matrix(action, seconds=1.0, rig=rig, unused=("bar_1", "bar_2", "wash", "uk"), after=after)


@pytest.mark.parametrize("rig_name", ["full", "small"])
def test_compose_and_parse_on_every_shipped_rig(rig_name):
    files = load_show(SHOWS, rig=rig_name)
    ar = auto_rig(files.rig)
    if not can_run(BY_ID["random_moving"], ar):
        assert rig_name == "small"  # no heads
        return
    for ride in (RideSettings(), RideSettings(size=1.0, fan=1.0, speed=2.0)):
        for mood in ("low", "high"):
            data = compose(Pick(move="random_moving", colour="static", palette="neon", ride=ride, mood=mood), ar,
                           ["#ff0000", "#0000ff"])
            sc = parse_scene(data, files.rig.patch, files.palettes, "t")
            player = ScenePlayer(sc, files.rig, 0.0)
            for k in range(40):
                player(k / 4)
