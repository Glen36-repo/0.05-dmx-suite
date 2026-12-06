# ruff: noqa: F811 - pytest fixtures imported from test_autopilot are used as arguments
"""v25 Batch 3: Colour FX. Paparazzi (a Random flash bank item), Bar mirror (a new effect) and a soft edge on
Directional sweep (dir_fill)."""

from pathlib import Path

import pytest
from test_autopilot import app  # noqa: F401 - pytest fixture

from dmx_suite.classify import auto_rig
from dmx_suite.effects import REGISTRY
from dmx_suite.fxbanks import BY_ID, Pick, RideSettings, _apply_ride, can_run, compose
from dmx_suite.palettes import Palettes
from dmx_suite.scenes import ScenePlayer, parse_scene
from dmx_suite.showfiles import load_show

from rulecheck import rule_matrix

SHOWS = Path(__file__).resolve().parents[1] / "shows"
BARS = ["bar_1", "bar_2", "bar_3", "bar_4"]
PAL = ["#ff0000", "#0000ff", "#00ff00"]


@pytest.fixture(scope="module")
def files():
    return load_show(SHOWS)


def player(files, layer, darkness=None, edge=0.0, fixtures=("bars",)):
    sc = parse_scene({"layers": [{"fixtures": list(fixtures), **layer}]}, files.patch, files.palettes, "t")
    return ScenePlayer(sc, files.rig, 0.0, darkness=None if darkness is None else (lambda now: darkness), edge=edge)


def on(c):
    return any(v > 0.001 for v in (c or {}).values())


def px(look, f):
    fl = look.fixtures.get(f)
    return list(fl.pixels) if fl and fl.pixels else [fl.colour if fl else {}]


def composed(files, fx, ride=None):
    ar = auto_rig(files.rig)
    return compose(Pick(move=None, colour=fx, palette="neon", ride=ride or RideSettings()), ar, PAL)


# ---------------------------------------------------------------- bank items


def test_bank_items():
    p, b = BY_ID["paparazzi"], BY_ID["bar_mirror"]
    assert (p.label, p.bank, p.busy, p.speed, p.moods, p.needs, p.targets) == \
        ("Paparazzi", "colour", 0.45, "fast", ("low", "mid", "high"), {"colour": 2}, "colour")
    assert p.layer == {"effect": "random_flash", "colour": "$colour", "colours": "$palette", "background": "off",
                       "rate_hz": 5.0, "count": 1, "tail_s": 0.05, "bit": 1, "mixed": True}
    assert (b.label, b.bank, b.busy, b.speed, b.moods, b.needs, b.targets) == \
        ("Bar mirror", "colour", 0.55, "mid", ("mid", "high"), {"colour": 1, "pixels": 8}, "pixel")
    assert b.layer == {"effect": "bar_mirror", "colour": "$colour", "colours": "$palette", "background": "$colour2",
                       "period_s": 2.5}
    assert "bar_mirror" in REGISTRY and "colour_wipe" not in BY_ID  # no "Colour wipe": that's Directional sweep


def test_listed_by_the_app(app):
    items = {i["id"]: i for i in app.fx_catalogue()["items"]}
    for fx in ("paparazzi", "bar_mirror", "searchlight", "beat_step", "can_can"):
        assert fx in items and items[fx]["label"] == BY_ID[fx].label


@pytest.mark.parametrize("rig_name", ["full", "small"])
def test_compose_and_parse_on_every_shipped_rig(rig_name):
    f = load_show(SHOWS, rig=rig_name)
    ar = auto_rig(f.rig)
    for fx in ("paparazzi", "bar_mirror"):
        if not can_run(BY_ID[fx], ar):
            continue
        for ride in (RideSettings(), RideSettings(size=1.0, fade=1.0, speed=2.0), RideSettings(size=0.0, fade=0.0)):
            data = compose(Pick(colour=fx, palette="neon", ride=ride), ar, PAL)
            sc = parse_scene(data, f.rig.patch, f.palettes, "t")
            pl = ScenePlayer(sc, f.rig, 0.0)
            for k in range(20):
                pl(k / 7)


def test_feel_keeps_paparazzi_crisp():
    it = BY_ID["paparazzi"]
    lo = _apply_ride(dict(it.layer), it, RideSettings(size=0.0, fade=1.0))
    hi = _apply_ride(dict(it.layer), it, RideSettings(size=1.0, fade=1.0))
    assert lo["tail_s"] == hi["tail_s"] == 0.05 and lo["bit"] == hi["bit"] == 1  # Feel fade / size don't smear it
    assert lo["rate_hz"] < it.layer["rate_hz"] < hi["rate_hz"]  # size: fewer or more flashes
    rf = BY_ID["random_flash"]  # the plain Random flash is unchanged
    assert _apply_ride(dict(rf.layer), rf, RideSettings(size=1.0, fade=1.0))["bit"] == 8


# ---------------------------------------------------------------- Paparazzi


def test_paparazzi_is_sparse_on_a_dark_bed(files):
    layer = {k: v for k, v in composed(files, "paparazzi")["layers"][0].items() if k != "fixtures"}
    pl = player(files, layer, fixtures=BARS)
    lit = total = 0
    seen_lit_frames = 0
    for k in range(400):
        lk = pl(k * 0.025)
        n = sum(on(c) for f in BARS for c in px(lk, f))
        lit += n
        total += sum(len(px(lk, f)) for f in BARS)
        seen_lit_frames += n > 0
        assert n <= 2  # one pixel at a time (a tail can overlap the next)
    assert 0 < lit < 0.05 * total  # sparse: almost everything dark
    assert seen_lit_frames > 10  # but it does flash


@pytest.mark.parametrize("fx", ["paparazzi", "bar_mirror"])
def test_darkness_1_is_full_black(files, fx):
    for ly in composed(files, fx)["layers"]:
        layer = {k: v for k, v in ly.items() if k != "fixtures"}
        pl = player(files, layer, darkness=1.0, fixtures=ly["fixtures"])
        fids = [f for f in ly["fixtures"] if f not in files.rig.exempt]  # the kick light is Darkness exempt
        for k in range(120):
            lk = pl(k * 0.05)
            assert not any(on(c) for f in fids for c in px(lk, f)), (fx, ly["effect"], k)


def test_darkness_thins_paparazzi(files):
    layer = {k: v for k, v in composed(files, "paparazzi")["layers"][0].items() if k != "fixtures"}

    def count(d):
        pl = player(files, layer, darkness=d, fixtures=BARS)
        return sum(on(c) for k in range(400) for f in BARS for c in px(pl(k * 0.025), f))

    assert count(None) > count(0.6) > 0


# ---------------------------------------------------------------- Bar mirror

BM = {"effect": "bar_mirror", "colour": [1, 0, 0], "colours": [[1, 0, 0], [0, 0, 1]], "background": [0, 0, 1],
      "period_s": 2.5}


@pytest.mark.parametrize("extra", [{}, {"bounce": True}, {"soft": 1.0}, {"width": 0.7}])
def test_bar_mirror_pixel_i_equals_pixel_n_minus_1_minus_i(files, extra):
    pl = player(files, {**BM, **extra})
    moving = set()
    for k in range(100):
        lk = pl(k * 0.05)
        for f in BARS:
            row = px(lk, f)
            assert len(row) == 8
            for i in range(8):
                assert row[i] == row[7 - i], (extra, f, k, i)
            moving.add(tuple(round(c.get("red", 0), 3) for c in row))
    assert len(moving) > 3  # it runs


def test_bar_mirror_runs_from_the_centre_out(files):
    pl = player(files, {**BM, "width": 0.3})
    early, late = px(pl(0.5), "bar_1"), px(pl(2.3), "bar_1")
    assert early[3].get("red", 0) > 0.9 and early[0].get("red", 0) < 0.1  # starts in the middle
    assert late[0].get("red", 0) > 0.9 and late[3].get("red", 0) < 0.1  # ends at the tips


def test_bar_mirror_bounce_comes_back_in(files):
    pl = player(files, {**BM, "bounce": True, "width": 0.3})
    assert px(pl(2.3), "bar_1")[0].get("red", 0) > 0.9  # out at the tips
    back = px(pl(4.5), "bar_1")
    assert back[3].get("red", 0) > 0.9 and back[0].get("red", 0) < 0.1  # back in the middle


def test_bar_mirror_darkness_narrows_with_black_not_dimming(files):
    def count(d):
        pl = player(files, {**BM, "colours": [[1, 0, 0], [0, 1, 0]]}, darkness=d)
        lit = 0
        for k in range(100):
            for c in px(pl(k * 0.05), "bar_1"):
                if on(c):
                    lit += 1
                    assert d is None or c.get("blue", 0) < 1e-6  # the rest is black, not the blue background
        return lit

    assert count(None) > count(0.5) > 0


def test_bar_mirror_soft_vs_crisp_edges(files):
    def levels(**kw):
        pl = player(files, {**BM, "background": "off", "width": 0.5, **kw.get("layer", {})}, edge=kw.get("edge", 0.0))
        return {round(c.get("red", 0), 3) for k in range(50) for c in px(pl(k * 0.05), "bar_1")}

    assert levels() <= {0.0, 1.0}  # crisp: on or off
    assert any(0.05 < v < 0.95 for v in levels(layer={"soft": 1.0}))
    assert any(0.05 < v < 0.95 for v in levels(edge=1.0))  # the look's fade (Feel fade) softens it too


def test_bar_mirror_non_pixel_lights_hold_the_palette(files):
    data = composed(files, "bar_mirror")
    bm = [ly for ly in data["layers"] if ly.get("effect") == "bar_mirror"]
    assert bm and all(files.patch.fixtures[f].type.pixels > 1 for ly in bm for f in ly["fixtures"])
    others = {f for ly in data["layers"] if ly.get("effect") != "bar_mirror" for f in ly["fixtures"]}
    assert "wash_l" in others


# ---------------------------------------------------------------- Directional sweep soft edge


DF = {"effect": "dir_fill", "colours": [[1, 0, 0], [0, 0, 1]], "direction": "left_right", "sweep_s": 2.0,
      "hold_s": 1.0}
ROW = ["bar_1", "bar_2", "bar_3", "bar_4", "wash_l", "wash_r"]


def blends(files, t, **kw):
    lk = player(files, {**DF, **kw}, fixtures=ROW)(t)
    return [c for f in ROW for c in px(lk, f)]


def mixed(c):
    return c.get("red", 0) > 0.02 and c.get("blue", 0) > 0.02


def test_dir_fill_crisp_by_default(files):
    assert REGISTRY["dir_fill"].params[[p.key for p in REGISTRY["dir_fill"].params].index("edge")].default == "hard"
    for k in range(60):
        assert not any(mixed(c) for c in blends(files, k * 0.05))  # never two colours blended


def test_dir_fill_soft_edge_fades_across_about_15_percent(files):
    xs = []
    for k in range(10, 30):
        cs = blends(files, k * 0.05 + 3.0, edge="soft")  # the second sweep: blue over red
        xs.append(sum(mixed(c) for c in cs) / len(cs))
    share = sum(xs) / len(xs)
    assert 0.06 < share < 0.25, share  # roughly 15 % of the rig is in the edge mid-sweep
    hold = blends(files, 3.0 + 2.5, edge="soft")
    assert not any(mixed(c) for c in hold)  # the hold is one clean colour (the whole edge has crossed)
    assert all(c.get("blue", 0) > 0.99 for c in hold)


def test_dir_fill_soft_edge_follows_darkness_with_black(files):
    pl = player(files, {**DF, "edge": "soft"}, darkness=1.0, fixtures=ROW)
    for k in range(80):
        assert not any(on(c) for f in ROW for c in px(pl(k * 0.05), f))
    # Darkness 0.5: some sweeps are black (black moves with the sweep), and black is black, not a dim colour
    pl = player(files, {**DF, "edge": "soft"}, darkness=0.5, fixtures=ROW)
    holds = [[c for f in ROW for c in px(pl(3.0 * s + 2.5), f)] for s in range(8)]
    assert any(not any(on(c) for c in h) for h in holds) and any(all(on(c) for c in h) for h in holds)
    for h in holds:
        for c in h:
            assert not on(c) or max(c.values()) > 0.99


def test_dir_fill_soft_edge_follows_palette_cycling(files):
    """Each sweep the next palette colour, soft or crisp (the colours move on the same way)."""
    three = {**DF, "colours": [[1, 0, 0], [0, 1, 0], [0, 0, 1]]}
    for edge in ("hard", "soft"):
        pl = player(files, {**three, "edge": edge}, fixtures=ROW)
        held = [px(pl(3.0 * s + 2.5), "bar_1")[0] for s in range(4)]
        assert [max(c, key=c.get) for c in held] == ["red", "green", "blue", "red"], edge


@pytest.mark.parametrize("clear", ["wipe", "back", "all"])
def test_dir_fill_soft_edge_with_clearing(files, clear):
    pl = player(files, {**DF, "edge": "soft", "clear": clear}, fixtures=ROW)
    seen = set()
    for k in range(200):
        for f in ROW:
            for c in px(pl(k * 0.025), f):
                assert not mixed(c)  # clearing goes to black, never a blend of two colours
                seen.add(round(max(c.values(), default=0.0), 2))
    assert 0.0 in seen and 1.0 in seen
    if clear != "all":
        assert any(0.05 < v < 0.95 for v in seen)  # a soft edge both ways


# ---------------------------------------------------------------- rules under both profiles


@pytest.mark.parametrize("layer", [
    {"effect": "random_flash", "colour": "#ffffff", "colours": ["#ff0000", "#0000ff"], "background": "off",
     "rate_hz": 5.0, "count": 1, "tail_s": 0.05, "bit": 1, "mixed": True},
    {"effect": "bar_mirror", "colour": "#ff0000", "colours": ["#ff0000", "#0000ff"], "background": "#0000ff",
     "period_s": 0.8, "bounce": True},
    {"effect": "dir_fill", "colours": ["#ff0000", "#0000ff"], "edge": "soft", "sweep_s": 0.4, "hold_s": 0.2},
], ids=["paparazzi", "bar_mirror", "dir_fill_soft"])
def test_rules_under_both_profiles(layer):
    from dmx_suite.look import Look

    def action(e, clock):
        sc = parse_scene({"name": "t", "layers": [{"fixtures": ["bar_1", "bar_2"], **layer}]}, e.rig.patch, Palettes())
        e.source = ScenePlayer(sc, e.rig, clock.t)
        e.base_look = Look()

    rule_matrix(action, seconds=1.5, unused=("wash", "uk", "mh_a"))
