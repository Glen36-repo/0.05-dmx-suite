"""v25 Batch 2: new Move FX. Searchlight (lit glide and hold), Beat step (snaps between fixed spots) and Can-can
(tilt_sweep with `alternate`: odd / even heads in opposition)."""

import math

import pytest
from test_stage_fx import POSES, play
from test_v8_move_fx import play as play_engine

from dmx_suite import movemaster
from dmx_suite.classify import auto_rig
from dmx_suite.fixtures import parse_patch
from dmx_suite.fxbanks import BY_ID, ITEMS, Pick, RideSettings, _apply_ride, can_run, compose
from dmx_suite.palettes import Palettes
from dmx_suite.rig import parse_rig
from dmx_suite.scenes import ScenePlayer, parse_scene
from dmx_suite.showfiles import load_show
from dmx_suite.stagepoints import with_stage_points

from conftest import PATCH, RIG
from rulecheck import _axis, rule_matrix

FPS = 20
NEW = ("searchlight", "beat_step", "can_can")
LAYERS = {"searchlight": {"pattern": "searchlight", "hold_ratio": 0.45},
          "beat_step": {"pattern": "beat_step", "steps": 4},
          "can_can": {"pattern": "tilt_sweep", "alternate": True}}
SHOWS = __import__("pathlib").Path(__file__).resolve().parents[1] / "shows"


def test_bank_items():
    s, b, c = (BY_ID[k] for k in NEW)
    assert (s.label, s.layer["pattern"], s.busy, s.speed, s.moods, s.layer["period_s"], s.needs) == \
        ("Searchlight", "searchlight", 0.35, "slow", ("low", "mid"), 10, {"heads": 1})
    assert s.layer["hold_ratio"] == 0.45
    assert (b.label, b.layer["pattern"], b.busy, b.speed, b.moods, b.layer["beats"], b.needs) == \
        ("Beat step", "beat_step", 0.65, "fast", ("mid", "high"), 2, {"heads": 1})
    assert (c.label, c.layer["pattern"], c.busy, c.speed, c.moods, c.layer["period_s"], c.needs) == \
        ("Can-can", "tilt_sweep", 0.55, "mid", ("mid", "high"), 4, {"heads": 2})
    assert c.layer["alternate"] is True
    assert all(it.bank == "move" and it.targets == "heads" for it in (s, b, c))


@pytest.mark.parametrize("profile", ["0.05_band", "generic"])
@pytest.mark.parametrize("fx", NEW)
def test_keep_limits_and_zones_and_colour_only_heads_still(fx, profile):
    """Rule 8 at output (limits [10, 90] / [5, 75] and an exclusion zone), rule 7 (the U'King never moves)."""
    e, frames, heads = play_engine(LAYERS[fx]["pattern"], 4, profile, 30.0,
                                   **{k: v for k, v in LAYERS[fx].items() if k != "pattern"})
    z = e.rig.head_zones["mh_a"][0]
    tol = 2 / 65535
    moved = set()
    for f in frames:
        assert f["uk"] == frames[0]["uk"]
        for h in heads:
            pan, tilt = f[h]
            assert 0 <= pan <= 1 and 0 <= tilt <= 1
            assert 0.1 - tol <= pan <= 0.9 + tol and 0.05 - tol <= tilt <= 0.75 + tol, (fx, h, pan, tilt)
            assert not z.inside((pan, tilt), margin=1e-3), (fx, h, pan, tilt)
            if f[h] != frames[0][h]:
                moved.add(h)
    assert moved == set(heads), fx


@pytest.mark.parametrize("fx", NEW)
def test_rules_under_both_profiles_calibrated_and_not(fx):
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
                                                        "size_m": 6.0, "period_s": 0.3, **LAYERS[fx]}]},
                             e.rig.patch, pal)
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
    for fx in NEW:
        if not can_run(BY_ID[fx], ar):
            continue
        for ride in (RideSettings(), RideSettings(size=1.0, fan=1.0, speed=2.0)):
            data = compose(Pick(move=fx, colour="static", palette="neon", ride=ride), ar, ["#ff0000", "#0000ff"])
            assert any(ly.get("effect") == "move" for ly in data["layers"]), fx
            sc = parse_scene(data, files.rig.patch, files.palettes, "t")
            player = ScenePlayer(sc, files.rig, 0.0)
            for k in range(40):
                player(k / 4)


@pytest.mark.parametrize("fx", NEW)
def test_on_the_move_master(fx):
    it = BY_ID[fx]
    assert movemaster.has_size(it.layer) and movemaster.kind(it) == "master"
    out = _apply_ride(dict(it.layer), it, RideSettings())
    assert out["size_master"] == "master" and out["size_k"] == pytest.approx(movemaster.FACTOR[it.layer["pattern"]])
    from dmx_suite.versions import _rig_19_to_20

    assert fx not in _rig_19_to_20({})["autopilot"]["fx"]  # new since format 20: nothing "as before" to keep

    def width(size_m):
        movemaster.MASTER.reset()
        movemaster.MASTER.set(size_m)
        movemaster.MASTER.cur = size_m
        frames, _ = play({**LAYERS[fx], "period_s": 0.5, "size_master": "master", "size_k": 0.5, "spread": 1.0},
                         calibrated=False, seconds=12)
        vals = [f["mh_a"][1 if fx == "can_can" else 0] for f in frames]
        return max(vals) - min(vals)

    try:
        assert width(6.0) > 2 * width(1.0) > 0
    finally:
        movemaster.MASTER.reset()


def test_master_size_in_metres_on_calibrated_heads():
    from dmx_suite import stagegeo as g

    for fx in ("searchlight", "beat_step"):
        frames, pal = play({**LAYERS[fx], "period_s": 1, "size_m": 1.0, "spread": 0}, seconds=10)
        c = pal.stage.centre
        dist = [math.hypot(h[0] - c[0], h[1] - c[1])
                for f in frames for h in [g.beam_hit(POSES["mh_a"], *f["mh_a"], g.height_plane(0.0))] if h]
        assert dist and max(dist) <= 1.0 + 0.05, fx
        if fx == "beat_step":
            assert min(dist) > 0.95  # always on the diamond's corners


# ---------------------------------------------------------------- Searchlight


def _player(layer, heads=("mh_a",)):
    patch = parse_patch(PATCH)
    rig = parse_rig({**RIG, "head_limits": {}}, patch)
    pal = Palettes().with_points(rig.points)
    sc = parse_scene({"name": "t", "layers": [{"fixtures": list(heads), "colour": "#ff0000"},
                                              {"fixtures": list(heads), "effect": "move", **layer}]}, patch, pal)
    return ScenePlayer(sc, rig, 0.0)


def test_searchlight_still_during_the_hold_and_lit_while_it_travels():
    p = _player({"pattern": "searchlight", "period_s": 2, "hold_ratio": 0.45, "size": 0.3})
    looks = [(k / 40, p(k / 40)) for k in range(40 * 12)]
    for t, lk in looks:
        assert lk.fixtures["mh_a"].colour, f"dark at {t}"  # never dark
    for step in range(1, 6):
        hold = [(lk.fixtures["mh_a"].pan, lk.fixtures["mh_a"].tilt) for t, lk in looks
                if step * 2 + 1.12 <= t < step * 2 + 1.98]
        assert len(set(hold)) == 1, step  # still during the hold
        travel = [(lk.fixtures["mh_a"].pan, lk.fixtures["mh_a"].tilt) for t, lk in looks
                  if step * 2 + 0.02 <= t < step * 2 + 1.08]
        assert len(set(travel)) == len(travel), step  # moving all through the glide
        steps = [math.dist(a, b) for a, b in zip(travel, travel[1:])]
        assert max(steps) < 0.25 * math.dist(travel[0], hold[0]) + 1e-9  # a glide, no jump


def test_searchlight_eases_in_and_out():
    p = _player({"pattern": "searchlight", "period_s": 2, "hold_ratio": 0.5, "size": 0.3})
    pans = [p(4 + k / 100).fixtures["mh_a"].pan for k in range(101)]
    d = [abs(b - a) for a, b in zip(pans, pans[1:])]
    assert d[0] < d[50] and d[98] < d[50] / 4  # slow at both ends of the glide (smoothstep)


# ---------------------------------------------------------------- Beat step


def test_beat_step_changes_exactly_once_per_step():
    frames, _ = play({"pattern": "beat_step", "period_s": 1, "steps": 4, "spread": 0}, calibrated=False, seconds=12)
    for fid in ("mh_a", "mh_b"):
        changes = [k for k in range(1, len(frames)) if frames[k][fid] != frames[k - 1][fid]]
        assert changes == [FPS * s for s in range(1, 12)], fid
        spots = {frames[FPS * s][fid] for s in range(12)}
        assert len(spots) == 4  # four fixed spots, round and round
        assert frames[0][fid] == frames[FPS * 4][fid] == frames[FPS * 8][fid]


def test_beat_step_diamond_and_spread_puts_heads_on_different_spots():
    frames, _ = play({"pattern": "beat_step", "period_s": 1, "steps": 4, "size": 0.2, "spread": 0},
                     calibrated=False, seconds=4)
    got = [frames[FPS * s]["mh_a"] for s in range(4)]
    want = [(0.5, 0.7), (0.7, 0.5), (0.5, 0.3), (0.3, 0.5)]  # up, right, down, left
    assert all(math.dist(a, b) < 1e-3 for a, b in zip(got, want)), got
    frames, _ = play({"pattern": "beat_step", "period_s": 1, "steps": 4, "spread": 1.0}, calibrated=False, seconds=4)
    assert all(f["mh_a"] != f["mh_b"] for f in frames)


def test_beat_step_on_the_beat():
    from dmx_suite.tempo import BEAT_S

    frames, _ = play({"pattern": "beat_step", "beats": 2, "period_s": 9, "spread": 0}, calibrated=False,
                     seconds=6 * BEAT_S, fps=40)
    changes = [k for k in range(1, len(frames)) if frames[k]["mh_a"] != frames[k - 1]["mh_a"]]
    assert len(changes) == 2  # every 2 beats, not every 9 s


# ---------------------------------------------------------------- Can-can


def test_can_can_odd_and_even_heads_are_half_a_cycle_apart():
    for cal in (False, True):
        frames, _ = play({"pattern": "tilt_sweep", "alternate": True, "period_s": 2, "size": 0.2, "spread": 1.0,
                          "space": "head"}, calibrated=cal, seconds=4)
        for f in frames:
            (pa, ta), (pb, tb) = f["mh_a"], f["mh_b"]
            assert pa == pytest.approx(0.5) and pb == pytest.approx(0.5)  # pan held at centre
            assert ta - 0.5 == pytest.approx(-(tb - 0.5), abs=1e-6)  # 180 degrees apart
        assert max(f["mh_a"][1] for f in frames) > 0.65


def test_can_can_alternates_by_stage_x_on_four_heads():
    """Odd / even by where the heads are left to right on stage, not by their order in the layer."""
    from dmx_suite.effects.base import Unit
    from dmx_suite.effects.ride import Move

    class FakeRun:
        def __init__(self, t, units):
            self.t, self.now, self._units, self.out = t, t, units, {}

        def units(self, per_pixel):
            return self._units

        def aim(self, un, pan, tilt):
            self.out[un.fid] = (pan, tilt)

    xs = {"h0": 0.9, "h1": 0.1, "h2": 0.6, "h3": 0.35}  # left to right: h1, h3, h2, h0
    units = [Unit(f, None, i, x=x, u=i / 3) for i, (f, x) in enumerate(xs.items())]
    p = {"pattern": "tilt_sweep", "alternate": True, "size": 0.2, "period_s": 2.0, "spread": 1.0, "mirror": False}
    for k in range(1, 20):
        run = FakeRun(k * 0.13, units)
        Move().render(p, run)
        o = {f: run.out[f][1] - 0.5 for f in xs}
        assert all(run.out[f][0] == 0.5 for f in xs)
        assert o["h1"] == pytest.approx(o["h2"], abs=1e-9) and o["h3"] == pytest.approx(o["h0"], abs=1e-9)
        assert o["h1"] == pytest.approx(-o["h3"], abs=1e-9)


def test_tilt_sweep_without_alternate_is_unchanged():
    a, _ = play({"pattern": "tilt_sweep", "period_s": 2, "spread": 0.3}, calibrated=False, seconds=3)
    b, _ = play({"pattern": "tilt_sweep", "period_s": 2, "spread": 0.3, "alternate": False}, calibrated=False, seconds=3)
    assert a == b


def test_new_items_listed_and_composed():
    ids = {it.id for it in ITEMS}
    assert set(NEW) <= ids
