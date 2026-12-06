"""v10 item 12: Colour FX fixes - a bar's own line (barline.py), Stack, Ripple, Radial, Directional sweep
Cycle, the kick light, Fire, and the speed fader on every timed Colour FX item."""

from dataclasses import replace
from pathlib import Path

import pytest

from dmx_suite.effects import Unit
from dmx_suite.effects.barline import along, bar_lines, is_vertical, non_bar_units
from dmx_suite.layout import cell_positions
from dmx_suite.rig import Placement
from dmx_suite.scenes import ScenePlayer, parse_scene
from dmx_suite.showfiles import load_show

SHOWS = Path(__file__).resolve().parents[1] / "shows"


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    from conftest import old_show

    # v23: these place lights on a layout of their own, U'Kings included (the shipped rig no longer has them)
    return load_show(old_show(tmp_path_factory.mktemp("v10") / "shows"))


# bar_1 across (left end = bottom), bar_2 mounted upright (rot 90: pixel 1 at the top), bar_3 upright the other way
# (rot 270: pixel 1 at the bottom), bar_4 across and mounted backwards (pixel 1 on the right)
LAYOUT = {
    "bar_1": Placement(6.0, 14.0),
    "bar_2": Placement(16.0, 10.0, rot=90),
    "bar_3": Placement(20.0, 10.0, rot=270),
    "bar_4": Placement(28.0, 14.0, reverse=True),
    "wash_l": Placement(2.0, 16.0),
    "wash_r": Placement(32.0, 16.0),
    "mh_a": Placement(10.0, 4.0),
    "mh_b": Placement(24.0, 4.0),
    "uking_l": Placement(10.0, 8.0),
    "uking_r": Placement(24.0, 8.0),
    "kick": Placement(17.0, 18.0),
}


@pytest.fixture(scope="module")
def rig(files):
    return replace(files.rig, layout=dict(LAYOUT))


def player(files, rig, layer, fixtures=("bars",), start=0.0, **kw):
    sc = parse_scene({"layers": [{"fixtures": list(fixtures), **layer}]}, files.patch, files.palettes, "t")
    return ScenePlayer(sc, rig, start, **kw)


def lit(c, floor=0.004):
    return bool(c) and max(c.values()) > floor


def level(c):
    return max(c.values()) if c else 0.0


# ------------------------------------------------------------------ barline


def test_is_vertical():
    assert not is_vertical([(0, 0), (7, 0)])
    assert is_vertical([(0, 0), (0, 7)])
    assert not is_vertical([(0, 0)])


def test_bar_lines_bottom_to_top_whatever_the_mounting(files, rig):
    pl = player(files, rig, {"effect": "stack"}, ("bars", "washes"))
    units = pl._units_for(0, True)
    cells = pl._cell_map()
    lines = bar_lines(units, cells)
    assert set(lines) == {"bar_1", "bar_2", "bar_3", "bar_4"}
    px = {f: [u.pixel for u in line] for f, line in lines.items()}
    assert px["bar_1"] == list(range(8))  # across: left end first
    assert px["bar_4"] == list(range(7, -1, -1))  # mounted backwards: pixel 8 is on the left
    assert px["bar_2"] == list(range(7, -1, -1))  # rot 90: pixel 1 at the top
    assert px["bar_3"] == list(range(8))  # rot 270: pixel 1 at the bottom
    for f in ("bar_2", "bar_3"):  # bottom = larger y
        ys = [cells[f][u.pixel][1] for u in lines[f]]
        assert ys == sorted(ys, reverse=True)
    assert {u.fid for u in non_bar_units(units)} == {"wash_l", "wash_r"}
    a = along(lines["bar_1"])
    assert a[id(lines["bar_1"][0])] == 0.0 and a[id(lines["bar_1"][-1])] == 1.0


def test_bar_lines_falls_back_to_unit_positions():
    units = [Unit("b", i, i, x=0.5, y=1 - i / 7) for i in range(8)]  # upright, pixel 1 at the bottom
    assert [u.pixel for u in bar_lines(units)["b"]] == list(range(8))
    assert [u.pixel for u in bar_lines(units[::-1], {})["b"]] == list(range(8))


def test_run_carries_the_cells(files, rig):
    seen = {}

    class Spy:
        lit_aware, movement = True, False

        def render(self, p, run):
            seen.update(run.cells)

    from dmx_suite import effects

    pl = player(files, rig, {"effect": "stack"})
    real = effects.REGISTRY["stack"]
    effects.REGISTRY["stack"] = Spy()
    try:
        pl(0.0)
    finally:
        effects.REGISTRY["stack"] = real
    assert seen["bar_2"] == cell_positions(LAYOUT["bar_2"], 8)


# ------------------------------------------------------------------ Stack

BOTTOM_UP = {"bar_1": list(range(8)), "bar_2": list(range(7, -1, -1)), "bar_3": list(range(8)),
             "bar_4": list(range(7, -1, -1))}


def _bar_flags(look, fid):
    px = look.fixtures[fid].pixels
    return [lit(px[i]) for i in BOTTOM_UP[fid]]


def _is_pile(flags):
    """Lit cells = a run from the bottom, plus at most one block above it on its way down."""
    k = 0
    while k < len(flags) and flags[k]:
        k += 1
    return sum(flags[k:]) <= 1


def test_stack_piles_along_each_bars_own_pixels(files, rig):
    pl = player(files, rig, {"effect": "stack", "colours": ["#ff0000", "#00ff00", "#0000ff"]})
    seen_bottom_only = dict.fromkeys(BOTTOM_UP, False)
    full = dict.fromkeys(BOTTOM_UP, False)
    for i in range(800):
        look = pl(i * 0.02)
        for f in BOTTOM_UP:
            flags = _bar_flags(look, f)
            assert _is_pile(flags), (f, i, flags)
            seen_bottom_only[f] |= flags[0] and not any(flags[2:])
            full[f] |= all(flags)
    assert all(seen_bottom_only.values()) and all(full.values())  # horizontal and upright bars alike


def test_stack_bars_out_of_step(files, rig):
    pl = player(files, rig, {"effect": "stack", "colours": ["#ff0000"]})
    looks = [pl(i * 0.05) for i in range(200)]
    seqs = {f: [tuple(_bar_flags(lk, f)) for lk in looks] for f in ("bar_1", "bar_2", "bar_3", "bar_4")}
    # v20: by seed bar_1 and bar_3 happen to be only 0.4 % of a cycle apart; the four bars aren't all in step
    assert len({tuple(v) for v in seqs.values()}) > 1


def test_stack_whole_lights_one_stack_per_column(files, rig):
    """Heads: one stack per layout column, bottom first (uking_l, y 8, is below mh_a, y 4, in the same column)."""
    pl = player(files, rig, {"effect": "stack", "colours": ["#ffffff"]}, ("mh_a", "uking_l"))
    order = []
    for i in range(400):
        look = pl(i * 0.01)
        on = [f for f in ("mh_a", "uking_l") if lit(look.fixtures[f].colour)]
        if not order or order[-1] != on:
            order.append(on)
    want = [[], ["mh_a"], ["uking_l"], ["mh_a", "uking_l"]]  # falls through the top, lands at the bottom, piles
    assert any(order[i:i + 4] == want for i in range(len(order)))


def test_stack_drop_in_beats_follows_tempo_and_speed(files, rig):
    from dmx_suite.effects.v8colour import Stack
    from dmx_suite.fxbanks import BY_ID, RideSettings, _apply_ride
    from dmx_suite.tempo import BEAT_S

    pl = player(files, rig, {"effect": "stack", "drop_beats": 1})
    assert Stack().period(pl.scene.layers[0].params) == pytest.approx(BEAT_S)
    fast = player(files, rig, {"effect": "stack", "drop_beats": 1}, timebase=lambda now: 2 * now)  # double tempo
    for t in (0.3, 1.1, 2.9):
        assert fast(t).fixtures["bar_1"].pixels == pl(2 * t).fixtures["bar_1"].pixels
    it = BY_ID["stack"]
    lay = _apply_ride({"effect": "stack", "colours": ["red"]}, it, RideSettings(speed=2.0))
    assert lay["drop_beats"] == pytest.approx(0.25) and lay["hold_beats"] == pytest.approx(1.0)
    assert "drop_beats" not in _apply_ride({"effect": "stack"}, it, RideSettings(speed=1.0))


def test_stack_darkness_is_shorter_hold_and_longer_gap_not_black_blocks(files, rig):
    def lit_share(darkness):
        pl = player(files, rig, {"effect": "stack", "colours": ["#ff0000", "#0000ff"]},
                    darkness=(lambda now: darkness) if darkness else None)
        n = on = 0
        for i in range(1000):
            look = pl(i * 0.03)
            for f in BOTTOM_UP:
                flags = _bar_flags(look, f)
                assert _is_pile(flags)  # never a black block in the pile
                n += len(flags)
                on += sum(flags)
        return on / n

    assert lit_share(0.5) < 0.75 * lit_share(0)


# ------------------------------------------------------------------ Ripple

ALL = ("bars", "washes", "heads")


def unit_level(look, un):
    fl = look.fixtures[un.fid]
    return level(fl.pixels[un.pixel] if un.pixel is not None else fl.colour)


def test_ripple_rings_start_on_a_light_as_circles_and_reach_the_farthest(files, rig):
    import math
    import random

    from dmx_suite.effects.base import seed
    from dmx_suite.effects.v8colour import spacing

    ring_s = 2.0
    pl = player(files, rig, {"effect": "ripple", "colours": ["#00ff00"], "rate_hz": 0.05, "ring_s": ring_s,
                             "width": 0.02, "seed": "s"}, ALL)
    units = pl._units_for(0, True)
    st = units[random.Random(seed("s", 0)).randrange(len(units))]
    dist = {id(u): math.hypot(u.x - st.x, u.y - st.y) for u in units}
    far = max(dist.values())
    w = max(0.02, spacing(units))
    assert w > 0.02  # never narrower than the gap between lights
    best = {id(u): 0.0 for u in units}
    for i in range(int(ring_s / 0.004) + 1):
        t = i * 0.004
        age = t / ring_s
        look = pl(t)
        r = age * (far + w / 2)
        for u in units:
            lv = unit_level(look, u)
            if lv >= 0.9:  # a circle (true aspect) round the start light
                assert abs(dist[id(u)] - r) <= w / 2 + w / 4 + 1e-6
            if age > 0.7:  # fade only over the last 30 %
                assert lv <= (1 - age) / 0.3 + 0.02
            best[id(u)] = max(best[id(u)], lv) if age <= 0.7 else best[id(u)]
        if i == 0:
            assert unit_level(look, st) == pytest.approx(1.0)  # starts on a light
    reach = 0.7 * (far + w / 2) - w / 2
    assert all(best[id(u)] >= 0.9 for u in units if dist[id(u)] <= reach)  # every light it passes lights fully
    tail = [unit_level(pl(t), u) for t in (1.5, 1.6, 1.7, 1.8, 1.9) for u in units if dist[id(u)] == far]
    assert max(tail) > 0  # the ring reaches the farthest light before it ends
    assert pl(ring_s + 0.01).fixtures and all(unit_level(pl(ring_s + 0.01), u) == 0 for u in units)  # then off: exact 0


def test_ripple_speed_follows_the_fader():
    from dmx_suite.fxbanks import BY_ID, RideSettings, _apply_ride

    lay = _apply_ride({"effect": "ripple", "colours": ["red"]}, BY_ID["ripple"], RideSettings(speed=2.0))
    assert lay["rate_hz"] == pytest.approx(1.6) and lay["ring_s"] == pytest.approx(1.0)


# ------------------------------------------------------------------ Radial

PAL3 = ["#ff0000", "#00ff00", "#0000ff"]


def _key(c):
    return tuple(round(c.get(k, 0.0), 3) for k in ("red", "green", "blue"))


def test_radial_distinct_rings_of_palette_colour_on_black(files, rig):
    pl = player(files, rig, {"effect": "radial", "colours": PAL3}, ALL)
    units = pl._units_for(0, True)
    pure = {(1.0, 0, 0), (0, 1.0, 0), (0, 0, 1.0)}
    many = 0
    for i in range(100):
        look = pl(i * 0.037)
        seen = set()
        for u in units:
            fl = look.fixtures[u.fid]
            c = fl.pixels[u.pixel] if u.pixel is not None else fl.colour
            if lit(c):
                assert _key(c) in pure  # a palette colour at full, never a blend
                seen.add(_key(c))
            else:
                assert level(c) == 0.0  # black between the rings, exactly
        many += len(seen) >= 2
    assert many > 30  # two rings at once, each its own colour


def test_radial_ranked_distance_on_a_clustered_rig(files, rig):
    clustered = replace(rig, layout={**LAYOUT, "mh_a": Placement(16.0, 10.0), "mh_b": Placement(19.0, 10.0),
                                     "uking_l": Placement(17.0, 8.5), "uking_r": Placement(17.0, 12.5),
                                     "wash_l": Placement(2.0, 30.0), "wash_r": Placement(32.0, 30.0)},
                        centre=(17.0, 10.0))
    pl = player(files, clustered, {"effect": "radial", "colours": ["#ffffff"], "count": 1, "width": 0.1,
                                   "period_s": 2.0}, ("heads", "washes"))
    def rises(pl, names, n=480):
        """When each light first comes on (off before), sampling every 5 ms."""
        out, was = {}, dict.fromkeys(names, True)
        for i in range(n):
            look = pl(i * 0.005)
            for f in names:
                now = lit(look.fixtures[f].colour)
                if now and not was[f] and f not in out:
                    out[f] = i * 0.005
                was[f] = now
        return out

    on = rises(pl, ("uking_l", "mh_b", "uking_r", "wash_l", "wash_r"))
    # ranked: one step of the ring per distance, nearest first, the far washes (equal distance) together and last
    assert on["uking_l"] < on["mh_b"] < on["uking_r"] < on["wash_l"]
    assert on["wash_l"] == on["wash_r"]
    assert on["uking_r"] - on["uking_l"] > 0.5  # the cluster doesn't move in phase
    inward = player(files, clustered, {"effect": "radial", "colours": ["#ffffff"], "count": 1, "width": 0.1,
                                       "period_s": 2.0, "inward": True}, ("heads", "washes"))
    rise = rises(inward, ("mh_b", "uking_l", "uking_r"))
    assert rise["uking_r"] < rise["mh_b"] < rise["uking_l"]  # closes in from the outside


def test_radial_follows_tempo_and_speed(files, rig):
    from dmx_suite.fxbanks import BY_ID, RideSettings, _apply_ride

    it = BY_ID["radial"]
    assert _apply_ride(dict(it.layer), it, RideSettings(speed=2.0))["period_s"] == pytest.approx(0.5)
    pl = player(files, rig, {"effect": "radial", "colours": PAL3, "beats": 4}, ALL)
    assert pl.scene.layers[0].params["period_s"] == pytest.approx(2.0)  # beats at the tempo


# ------------------------------------------------------------------ Directional sweep: Cycle

R, G, B, Y = "#ff0000", "#00ff00", "#0000ff", "#ffff00"


def _colour_at(look, cm, f, i=None):
    fl = look.fixtures[f]
    return _key(fl.pixels[i] if i is not None else fl.colour)


def test_dir_fill_cycle_in_turn(files, rig):
    from dmx_suite.effects.v8colour import sweep_direction

    pl = player(files, rig, {"effect": "dir_fill", "direction": "cycle", "colours": [R, G, B, Y], "sweep_s": 2,
                             "hold_s": 1}, ("bars", "washes"))
    p = pl.scene.layers[0].params
    assert p["cycle"] == ["left_right", "right_left", "down", "up"] and p["order"] == "in_turn"
    assert [sweep_direction(p, k) for k in range(6)] == ["left_right", "right_left", "down", "up", "left_right",
                                                       "right_left"]
    # sweep 1 (green, right to left) half way: wash_r (right) already green, wash_l (left) still red
    look = pl(3 + 1.2)
    assert _colour_at(look, None, "wash_r") == (0, 1, 0) and _colour_at(look, None, "wash_l") == (1, 0, 0)
    # sweep 3 (yellow, up) early on: the upright bars fill from their own bottoms (bar_2: pixel 8, bar_3: pixel 1)
    look = pl(9 + 0.5)
    assert _colour_at(look, None, "bar_2", 7) == (1, 1, 0) and _colour_at(look, None, "bar_2", 0) == (0, 0, 1)
    assert _colour_at(look, None, "bar_3", 0) == (1, 1, 0) and _colour_at(look, None, "bar_3", 7) == (0, 0, 1)
    assert _colour_at(look, None, "wash_l") == (1, 1, 0)  # the washes are the lowest lights on the rig
    # sweep 2 (blue, down) early on: the bars' tops first, the washes (bottom of the rig) still green
    look = pl(6 + 0.5)
    assert _colour_at(look, None, "bar_2", 0) == (0, 0, 1) and _colour_at(look, None, "wash_l") == (0, 1, 0)


def test_dir_fill_cycle_random_never_repeats(files, rig):
    from dmx_suite.effects.v8colour import sweep_direction

    for ticks in (["left_right", "right_left", "down", "up"], ["left_right", "up", "centre_out", "out_centre", "down"]):
        pl = player(files, rig, {"effect": "dir_fill", "direction": "cycle", "order": "random", "cycle": ticks},
                    ("bars",))
        p = pl.scene.layers[0].params
        dirs = [sweep_direction(p, k) for k in range(600)]
        assert all(a != b for a, b in zip(dirs, dirs[1:]))
        assert set(dirs) == set(ticks)
        assert dirs[:12] != [ticks[k % len(ticks)] for k in range(12)]  # not just in turn
    two = player(files, rig, {"effect": "dir_fill", "direction": "cycle", "order": "random", "cycle": "up, down"},
                 ("bars",)).scene.layers[0].params
    assert [sweep_direction(two, k) for k in range(4)] == ["up", "down", "up", "down"]


def test_dir_fill_clear_follows_the_sweep_direction(files, rig):
    pl = player(files, rig, {"effect": "dir_fill", "direction": "cycle", "colours": [R, G], "clear": "wipe",
                             "sweep_s": 2, "hold_s": 1}, ("washes",))
    cyc = 5.0  # sweep + hold + clear
    look = pl(cyc + 3 + 1.0)  # sweep 1 (right to left) clearing half way: the right side cleared first
    assert not lit(look.fixtures["wash_r"].colour) and lit(look.fixtures["wash_l"].colour)
    look = pl(3 + 1.0)  # sweep 0 (left to right): the left first
    assert not lit(look.fixtures["wash_l"].colour) and lit(look.fixtures["wash_r"].colour)


def test_dir_fill_bank_item_cycles_in_turn():
    from dmx_suite.fxbanks import BY_ID

    lay = BY_ID["dir_fill"].layer
    assert lay["direction"] == "cycle" and lay["order"] == "in_turn"


def test_choices_setting_checks_its_ticks(files, rig):
    from dmx_suite.look import LookError

    with pytest.raises(LookError, match="isn't one of"):
        player(files, rig, {"effect": "dir_fill", "direction": "cycle", "cycle": ["sideways"]})
    with pytest.raises(LookError, match="tick at least one"):
        player(files, rig, {"effect": "dir_fill", "direction": "cycle", "cycle": []})


def test_fx_panel_saves_cycle_ticks():
    from dmx_suite.fixtures import ConfigError
    from dmx_suite.fxbanks import BY_ID
    from dmx_suite.fxoverrides import check_params

    it = BY_ID["dir_fill"]
    assert check_params(it, {"cycle": "up, down", "order": "random"}, "t") == {"cycle": ["up", "down"],
                                                                                "order": "random"}
    with pytest.raises(ConfigError):
        check_params(it, {"cycle": ["sideways"]}, "t")


# ------------------------------------------------------------------ the kick light

MIXED = ["#ff0040", "#00a0ff", "#40ff00"]


class _Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def _kick_bytes(e):
    fx = e.rig.patch.fixtures["kick"]
    return [e.frames[fx.universe][fx.slot(ch)] for ch in fx.type.channels if ch.role in ("red", "green", "blue")]


def _run_kick(files, item, colours, seconds=60.0, fps=5, darkness=None):
    from dmx_suite.classify import auto_rig
    from dmx_suite.engine import Engine
    from dmx_suite.fxbanks import Pick, compose
    from dmx_suite.output import LogDriver

    r = files.rig
    data = compose(Pick(colour=item, palette="x"), auto_rig(r), colours)
    sc = parse_scene(data, r.patch, files.palettes, "ap")
    clock = _Clock()
    e = Engine(r, [LogDriver()], parse_look_empty(r), clock=clock)
    e.rules.kick.palette = files.palettes.colour(colours[0], "t")  # as App.compose does
    e.set_source(ScenePlayer(sc, r, clock(), darkness=darkness))
    out = []
    for i in range(int(seconds * fps)):
        clock.t = 1000.0 + i / fps
        e.tick()
        out.append(_kick_bytes(e))
    return out


def parse_look_empty(r):
    from dmx_suite.look import parse_look

    return parse_look({}, r.patch)


def _colour_items(files):
    from dmx_suite.classify import auto_rig
    from dmx_suite.fxbanks import ITEMS, can_run

    ar = auto_rig(files.rig)
    return [i.id for i in ITEMS if i.bank == "colour" and can_run(i, ar)]


def test_kick_never_white_or_black_across_every_colour_item(files):
    assert "kick" in files.rig.exempt  # the shipped rig: 0.05 band profile, kick light MASTER-exempt (rule 3)
    bad = {}
    for item in _colour_items(files):
        for rgb in _run_kick(files, item, MIXED):
            if max(rgb) == 0 or min(rgb) > 200:
                bad[item] = rgb
                break
    assert not bad, bad


@pytest.mark.parametrize("item", ["theatre_chase", "stack", "rain", "ripple", "random_fill", "sparkle", "sparkle_dark",
                                  "glitter", "lightning", "radial", "colour_chase"])
def test_kick_one_colour_palette_holds_its_colour(files, item):
    seen = {tuple(rgb) for rgb in _run_kick(files, item, ["#ff2000"], seconds=30, fps=8)}
    assert all(max(c) > 0 for c in seen)  # never black
    assert all(not (c[1] > 200 and c[2] > 200) for c in seen)  # never white: only the palette's red (at a level)
    assert all(c[2] == 0 for c in seen)


def test_kick_holds_its_last_colour_through_dark_steps(files):
    """Theatre chase: the kick light's own copy is off two steps in three; it stays on the colour it last had."""
    frames = _run_kick(files, "theatre_chase", MIXED, seconds=12, fps=20)
    want = {(255, 0, 64), (0, 160, 255), (64, 255, 0)}
    assert {tuple(c) for c in frames} <= want
    assert len({tuple(c) for c in frames}) >= 2  # it still changes colour when the FX gives it a new one


def test_kick_stays_lit_under_full_darkness(files):
    assert all(max(c) > 0 for c in _run_kick(files, "stack", MIXED, seconds=20, darkness=lambda now: 1.0))


def test_kick_hold_rules():
    from dmx_suite.kicklight import KickHold
    from dmx_suite.look import FixtureLook

    class R:
        kick_colour = {"red": 1.0, "green": 1.0, "blue": 1.0}
        kick_colour_set = False

    k, r = KickHold(), R()
    assert k.colour("kick", None, r) == r.kick_colour  # nothing ever ran: the white fallback
    k.palette = {"red": 0.2}
    assert k.colour("kick", FixtureLook(), r) == {"red": 0.2}  # a look, no colour yet: the palette's first colour
    assert k.colour("kick", FixtureLook(colour={"blue": 1.0}), r) == {"blue": 1.0}
    assert k.colour("kick", FixtureLook(colour={"blue": 0.1}), r) == {"blue": 0.1}  # fading out
    assert k.colour("kick", FixtureLook(colour={}), r) == {"blue": 1.0}  # black: held, at the stretch's peak
    assert k.colour("kick", None, r) == {"red": 0.2}  # nothing running, rig sets no kick_colour: the palette's
    r.kick_colour_set = True
    assert k.colour("kick", None, r) == r.kick_colour  # the rig's own kick_colour when nothing runs


def test_kick_palette_set_by_app_compose(tmp_path):
    import shutil

    from dmx_suite.app import App
    from dmx_suite.fxbanks import Pick
    from dmx_suite.output import LogDriver

    root = tmp_path / "shows"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups"))
    a = App(load_show(root), [LogDriver()], clock=_Clock())
    pal = a.files.palettes
    key = next(iter(pal.sets))
    a.compose(Pick(colour="stack", palette=key))
    assert a.engine.rules.kick.palette == pal.colour(pal.sets[key]["colours"][0], "t")


def test_glitter_sparkles_skip_the_kick_light(files):
    pl = ScenePlayer(parse_scene({"layers": [{"fixtures": ["kick", "washes"], "effect": "glitter",
                                              "colours": ["#ff0000"], "density": 0.5}]},
                                 files.patch, files.palettes, "t"), files.rig, 0.0)
    kick = [pl(i * 0.05).fixtures["kick"].colour for i in range(100)]
    wash = [pl(i * 0.05).fixtures["wash_l"].colour for i in range(100)]
    assert all(c.get("blue", 0) == 0 for c in kick)
    assert any(c.get("blue", 0) > 0.9 for c in wash)  # the others still sparkle white


# ------------------------------------------------------------------ Fire

HOT = ["#ff1000", "#ff5a00", "#ffa000"]
COOLMIX = ["#0040ff", "#00ff40", "#ff40c0"]  # blue / green / pink: not a ramp


def _units_colours(look, units):
    for u in units:
        fl = look.fixtures[u.fid]
        yield u, (fl.pixels[u.pixel] if u.pixel is not None else fl.colour)


def _palette_times_level(c, palette):
    """c is one of the palette colours times a level (no blends, no grey)."""
    for pc in palette:
        lv = max(c.values()) / max(pc.values())
        if all(abs(c.get(k, 0.0) - pc.get(k, 0.0) * lv) < 1e-6 for k in set(c) | set(pc)):
            return True
    return False


def test_fire_is_ramp():
    from dmx_suite.effects.ride import is_ramp

    pal = load_show(SHOWS).palettes
    assert is_ramp([pal.colour(c, "t") for c in HOT])
    assert is_ramp([pal.colour(c, "t") for c in [*HOT, "white"]])  # white at the hot end
    assert not is_ramp([pal.colour(c, "t") for c in COOLMIX])


def test_fire_mixed_hues_are_palette_hue_times_level(files, rig):
    pl = player(files, rig, {"effect": "fire", "colours": COOLMIX, "order": "dark_to_bright"}, ALL)
    units = pl._units_for(0, True)
    palette = [files.palettes.colour(c, "t") for c in COOLMIX]
    hues = {}
    levels = set()
    for i in range(200):
        for u, c in _units_colours(pl(i * 0.05), units):
            if lit(c, 0.0):
                assert _palette_times_level(c, palette), c
                hues.setdefault(u.fid, set()).add(tuple(round(v / max(c.values()), 3) for v in
                                                        (c.get("red", 0), c.get("green", 0), c.get("blue", 0))))
                levels.add(round(max(c.values()), 2))
            else:
                assert level(c) == 0.0
    assert all(len(h) == 1 for h in hues.values())  # each light / bar keeps one colour ...
    assert len({next(iter(h)) for h in hues.values()}) == 3  # ... the lights between them use the whole palette
    assert len(levels) > 10  # and flicker in brightness


def test_fire_one_colour_flickers_in_brightness(files, rig):
    pl = player(files, rig, {"effect": "fire", "colours": ["#ff4000"]}, ALL)
    units = pl._units_for(0, True)
    red = files.palettes.colour("#ff4000", "t")
    levels = []
    for i in range(100):
        for _, c in _units_colours(pl(i * 0.05), units):
            if lit(c, 0.0):
                assert _palette_times_level(c, [red])
                levels.append(max(c.values()))
    assert min(levels) < 0.5 < max(levels)


def test_fire_ramp_uses_the_palette_dark_to_bright_with_black_when_cold(files, rig):
    pl = player(files, rig, {"effect": "fire", "colours": HOT, "order": "dark_to_bright"}, ALL)
    units = pl._units_for(0, True)
    greens, black = [], 0
    for i in range(200):
        for _, c in _units_colours(pl(i * 0.05), units):
            if lit(c, 0.0):
                assert c.get("blue", 0) == 0
                greens.append(c.get("green", 0) / c["red"])
            else:
                black += 1
    assert min(greens) < 0.1 and max(greens) > 0.4  # from the red end to the amber end
    assert black > 0


def test_fire_heat_is_a_small_random_walk(files, rig):
    pl = player(files, rig, {"effect": "fire", "colours": ["#ff4000"]}, ("washes", "heads"))
    prev = None
    worst = 0.0
    for i in range(400):  # 40 Hz frames
        look = pl(i * 0.025)
        now = {f: level(look.fixtures[f].colour) for f in ("wash_l", "wash_r", "mh_a", "uking_l")}
        if prev:
            worst = max(worst, *(abs(now[f] - prev[f]) for f in now if now[f] and prev[f]))
        prev = now
    assert worst < 0.2  # no jumps across the range from one frame to the next


def test_fire_climbs_the_bars(files, rig):
    """The bottom's flicker shows at the top a little later (heat rising), and the bottom is hotter."""
    pl = player(files, rig, {"effect": "fire", "colours": ["#ff4000"], "rate_hz": 6}, ("bars",))
    dt = 0.01
    for f in ("bar_1", "bar_2"):  # across and upright
        bottom, top = BOTTOM_UP[f][0], BOTTOM_UP[f][-1]
        lo, hi = [], []
        for i in range(1500):
            px = pl(i * dt).fixtures[f].pixels
            lo.append(level(px[bottom]))
            hi.append(level(px[top]))
        assert sum(lo) > 1.3 * sum(hi)  # cooling as it rises

        def corr(lag, lo=lo, hi=hi):
            a, b = lo[: len(lo) - lag], hi[lag:]
            ma, mb = sum(a) / len(a), sum(b) / len(b)
            return sum((x - ma) * (y - mb) for x, y in zip(a, b))

        best = max(range(0, 60), key=corr)
        assert 10 <= best <= 50, best  # the top follows the bottom by ~0.25 s (1.5 flicker steps at 6 Hz)


def test_fire_darkness_more_embers_and_speed(files, rig):
    from dmx_suite.fxbanks import BY_ID, RideSettings, _apply_ride

    def dark_share(d):
        pl = player(files, rig, {"effect": "fire", "colours": HOT}, ALL, darkness=(lambda now: d) if d else None)
        units = pl._units_for(0, True)
        n = off = 0
        for i in range(100):
            for _, c in _units_colours(pl(i * 0.05), units):
                n += 1
                off += not lit(c, 0.0)
        return off / n

    assert dark_share(0.5) > dark_share(0) + 0.2
    assert _apply_ride(dict(BY_ID["fire"].layer), BY_ID["fire"], RideSettings(speed=2.0))["rate_hz"] == 12.0


# ------------------------------------------------------------------ the speed fader on every timed Colour FX


def _colour_frames(files, item, speed):
    from dmx_suite.classify import auto_rig
    from dmx_suite.fxbanks import Pick, RideSettings, compose

    r = files.rig
    data = compose(Pick(colour=item, palette="x", ride=RideSettings(speed=speed)), auto_rig(r), MIXED)
    pl = ScenePlayer(parse_scene(data, r.patch, files.palettes, "ap"), r, 0.0)
    out = []
    for i in range(80):
        look = pl(i * 0.1)
        out.append(tuple((f, repr(fl.colour), repr(fl.pixels)) for f, fl in sorted(look.fixtures.items())))
    return out


def test_every_timed_colour_item_reacts_to_the_speed_fader(files):
    from dmx_suite.fxbanks import BY_ID

    still = {"static"}  # no timing
    items = [i for i in _colour_items(files) if i not in still]
    assert {"radial", "bars", "gradient", "plasma", "stack", "ripple", "fire", "dir_fill", "aurora"} <= set(items)
    deaf = [i for i in items if _colour_frames(files, i, 1.0) == _colour_frames(files, i, 2.0)]
    assert not deaf, deaf
    for i in ("radial", "bars", "gradient", "plasma", "aurora", "collide_v"):  # the effect's own period, carried
        assert "period_s" in BY_ID[i].layer, i


def test_timing_settings_scale_within_their_limits():
    from dmx_suite.fxbanks import BY_ID, RideSettings, _apply_ride

    lay = _apply_ride(dict(BY_ID["theatre_chase"].layer), BY_ID["theatre_chase"], RideSettings(speed=4.0))
    assert lay["step_beats"] == 0.25  # 1 beat at x4
    lay = _apply_ride(dict(BY_ID["dir_fill"].layer), BY_ID["dir_fill"], RideSettings(speed=0.25))
    assert lay["sweep_s"] == 6.0 and lay["hold_s"] == 4.0
    lay = _apply_ride({"effect": "random_fill", "fill_s": 50}, BY_ID["random_fill"], RideSettings(speed=0.25))
    assert lay["fill_s"] == 60  # kept to the setting's limit
