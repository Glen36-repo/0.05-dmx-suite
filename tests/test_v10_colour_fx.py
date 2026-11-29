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
def files():
    return load_show(SHOWS)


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
