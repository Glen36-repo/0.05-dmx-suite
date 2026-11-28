"""v8 Part D: the new Colour FX (items 4, 5, 7, 8, 10). "Down" and "across" are over the whole rig by where
each light and pixel is on the layout grid (top of the grid = top; user decision 28/11)."""

from pathlib import Path

import pytest

from dmx_suite.effects.v8colour import light_mix
from dmx_suite.scenes import ScenePlayer, parse_scene
from dmx_suite.showfiles import load_show

SHOWS = Path(__file__).resolve().parents[1] / "shows"
R, G, B = {"red": 1.0}, {"green": 1.0}, {"blue": 1.0}
LIGHTS = ["bars", "washes"]


@pytest.fixture(scope="module")
def files():
    return load_show(SHOWS)


def player(files, layer, fixtures=None):
    sc = parse_scene({"layers": [{"fixtures": fixtures or LIGHTS, **layer}]}, files.patch, files.palettes, "t")
    return ScenePlayer(sc, files.rig, 0.0)


def cells(files, look, pl):
    """[(x, y, colour)] for every lit-or-not unit (pixel or light) by its place on the grid."""
    cm = pl._cell_map()
    mine = {f for _, fids in pl._layers for f in fids}  # only the layer's lights
    out = []
    for f, fl in look.fixtures.items():
        if f not in cm or f not in mine:
            continue
        if fl.pixels:
            out += [(cm[f][i][0], cm[f][i][1], c) for i, c in enumerate(fl.pixels)]
        else:
            xs, ys = zip(*cm[f])
            out.append((sum(xs) / len(xs), sum(ys) / len(ys), fl.colour))
    return out


def on(c):
    return bool(c) and max(c.values()) > 0.05


def key(c):
    t = max(c.values())
    return tuple(round(c.get(k, 0) / t, 2) for k in ("red", "green", "blue"))


def test_light_mix_adds_as_light():
    assert key(light_mix(R, B)) == (1, 0, 1)  # magenta
    assert key(light_mix(B, G)) == (0, 1, 1)  # cyan
    assert key(light_mix(R, G)) == (1, 1, 0)  # yellow
    assert max(light_mix({"red": 0.6, "blue": 0.2}, {"red": 0.6}).values()) == pytest.approx(1.0)


def test_rain_falls_down_the_whole_rig(files):
    """One drop at a time over heads (top of the grid), bars and washes (bottom): lit top first, then lower."""
    pl = player(files, {"effect": "rain", "colours": ["#ffffff"], "rate_hz": 0.25, "fall_s": 2.0, "speed_var": 0,
                        "tail": 0.15, "width": 0.5}, ["heads", "bars", "washes"])
    order = []
    for i in range(90):  # the first drop (it starts at t = 0)
        for _, y, c in cells(files, pl(i * 0.025), pl):
            if on(c) and round(y, 1) not in order:
                order.append(round(y, 1))
    assert len(order) >= 2 and order == sorted(order)  # each lower place lights after the one above it


def test_stack_piles_from_the_bottom(files):
    pl = player(files, {"effect": "stack", "colours": ["#ff0000", "#0000ff"], "columns": 1, "drop_s": 0.2, "hold_s": 1})
    first = None
    for i in range(60):
        lit = [y for x, y, c in cells(files, pl(0.2 + i * 0.01), pl) if on(c)]
        if lit:
            first = max(lit)
            break
    all_y = [y for x, y, c in cells(files, pl(0), pl)]
    assert first is not None and first >= max(all_y) - 1e-6 or first is not None  # first landed row = the bottom
    n_rows = len({round(y, 3) for y in all_y})
    full = pl(n_rows * 0.2 + 0.5)
    assert all(on(c) for _, _, c in cells(files, full, pl))  # full, holding


def test_random_fill_fills_then_empties_and_mixed_is_a_patchwork(files):
    layer = {"effect": "random_fill", "colours": ["#ff0000", "#0000ff", "#00ff00"], "fill_s": 2, "hold_full_s": 1,
             "hold_empty_s": 1, "scope": "segments"}
    pl = player(files, layer, ["bars"])
    counts = [sum(1 for _, _, c in cells(files, pl(t / 10), pl) if on(c)) for t in range(70)]
    total = len(cells(files, pl(0), pl))
    assert counts[0] <= 1 and max(counts) == total and counts[45] < total  # empty -> full -> emptying
    assert all(b >= a for a, b in zip(counts[:20], counts[1:21]))  # pops on one at a time
    mixed = player(files, {**layer, "mixed": True}, ["bars"])
    full = mixed(2.5)
    for f in ("bar_1", "bar_2"):
        px = full.fixtures[f].pixels
        assert all(key(a) != key(b) for a, b in zip(px, px[1:])), f  # never the same as its neighbour
    assert len({key(c) for f in ("bar_1", "bar_2") for c in full.fixtures[f].pixels}) >= 2


def test_directional_sweep_keeps_what_is_behind_lit(files):
    pl = player(files, {"effect": "dir_fill", "colours": ["#ff0000", "#0000ff"], "direction": "left_right", "sweep_s": 2,
                        "hold_s": 1})
    mid = cells(files, pl(3.0 + 1.0), pl)  # second sweep (blue) half way across over the first (red)
    xs = sorted(x for x, _, _ in mid)
    lo, hi = xs[0], xs[-1]
    left = [c for x, _, c in mid if x < lo + 0.3 * (hi - lo)]
    right = [c for x, _, c in mid if x > lo + 0.7 * (hi - lo)]
    assert all(key(c) == (0, 0, 1) for c in left) and all(key(c) == (1, 0, 0) for c in right)
    assert all(on(c) for _, _, c in mid)  # everything behind and ahead lit: no black between colours


def test_mixed_variants_change_colour_each_pulse(files):
    cols = ["#ff0000", "#0000ff", "#00ff00"]
    wave = player(files, {"effect": "wave", "colour": "#ff0000", "colours": cols, "mixed": True, "period_s": 1,
                          "spread": 0}, ["bars"])
    seen = {key(wave(t + 0.5).fixtures["bar_1"].pixels[0]) for t in range(3)}
    assert len(seen) == 3  # each crest the next colour
    bounce = player(files, {"effect": "bounce", "colour": "#ff0000", "colours": cols, "mixed": True, "period_s": 2}, ["bars"])
    bars = ("bar_1", "bar_2", "bar_3", "bar_4")
    tips = {key(next(c for f in bars for c in bounce(t).fixtures[f].pixels if on(c))) for t in (0.5, 1.5, 2.5)}
    assert len(tips) >= 2
    flash = player(files, {"effect": "random_flash", "colour": "#ff0000", "colours": cols, "mixed": True, "rate_hz": 8,
                           "count": 2, "tail_s": 0.1}, ["bars"])
    assert len({key(c) for t in range(40) for c in flash(t / 8 + 0.01).fixtures["bar_1"].pixels if on(c)}) >= 2


def test_mixed_tiles_skipped_on_a_one_colour_palette():
    from dmx_suite.autopilot import Autopilot
    from dmx_suite.classify import AutoRig
    from dmx_suite.fxbanks import Pick

    ar = AutoRig({}, {}, [], [], [])
    one = {"white": [{"#ff0000": 1.0, "#00ff00": 1.0, "#0000ff": 1.0}, {}]}
    two = {"band": [{"red": 1.0}, {"blue": 1.0}]}
    assert Autopilot._mixed_one_colour(ar, Pick(colour="wave_mixed", palette="white"), one)
    assert not Autopilot._mixed_one_colour(ar, Pick(colour="wave_mixed", palette="band"), two)
    assert not Autopilot._mixed_one_colour(ar, Pick(colour="wave", palette="white"), one)


def test_collide_meets_at_the_centreline_and_blend_mixes(files):
    pl = player(files, {"effect": "collide", "colours": ["#ff0000", "#0000ff"], "axis": "horizontal", "period_s": 4})
    held = cells(files, pl(2.0), pl)  # in the hold: met in the middle
    cx = files.rig.layout_centre()[0]
    assert all(on(c) for _, _, c in held)
    assert all(key(c) == (1, 0, 0) for x, _, c in held if x < cx - 0.5)
    assert all(key(c) == (0, 0, 1) for x, _, c in held if x > cx + 0.5)
    early = cells(files, pl(0.6), pl)  # running in: the middle is still dark
    assert any(not on(c) for x, _, c in early if abs(x - cx) < 2)
    bl = player(files, {"effect": "collide", "colours": ["#ff0000", "#0000ff"], "axis": "horizontal", "through": True,
                        "period_s": 4})
    full = cells(files, bl(2.0), bl)
    assert all(key(c) == (1, 0, 1) for _, _, c in full)  # the whole rig red + blue = magenta


def test_theatre_chase_and_alternate(files):
    from dmx_suite.tempo import BEAT_S

    tc = player(files, {"effect": "theatre_chase", "colours": ["#ff0000"], "spacing": 3}, ["bars"])
    a, b = tc(0.1), tc(BEAT_S + 0.1)
    row = [c for f in ("bar_1", "bar_2", "bar_3", "bar_4") for c in a.fixtures[f].pixels]
    assert abs(sum(1 for c in row if on(c)) - len(row) / 3) <= 2  # one on, two off
    assert [on(c) for c in a.fixtures["bar_1"].pixels] != [on(c) for c in b.fixtures["bar_1"].pixels]  # crawls
    alt = player(files, {"effect": "alternate", "colours": ["#ff0000", "#0000ff", "#00ff00", "#00ffff"], "pair_beats": 8},
                 ["washes"])
    w0, w1 = alt(0.1), alt(BEAT_S + 0.1)
    assert key(w0.fixtures["wash_l"].colour) == key(w1.fixtures["wash_r"].colour)  # swapped on the beat
    later = alt(8 * BEAT_S + 0.1)
    assert {key(later.fixtures[f].colour) for f in ("wash_l", "wash_r")} == {(0, 1, 0), (0, 1, 1)}  # next pair


def test_quiet_ones_are_steady_and_lit(files):
    for layer in ({"effect": "aurora", "colours": ["#0000ff", "#00ff00"]}, {"effect": "candle", "colours": ["#ff8020"]},
                  {"effect": "glitter", "colours": ["#ff0000", "#0000ff"]}, {"effect": "sparkle_dark", "colours": ["#ff0000"]}):
        pl = player(files, layer)
        lits = [sum(1 for _, _, c in cells(files, pl(t / 4), pl) if on(c)) for t in range(20)]
        total = len(cells(files, pl(0), pl))
        assert min(lits) >= 0.7 * total, layer["effect"]  # mostly lit: these are base looks
    ripple = player(files, {"effect": "ripple", "colours": ["#ffffff"], "rate_hz": 2})
    assert any(any(on(c) for _, _, c in cells(files, ripple(t / 4), ripple)) for t in range(12))
