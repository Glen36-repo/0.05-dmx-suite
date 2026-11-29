"""v10 item 11: Sound bars - each pixel bar a band (left = low), lit from its own bottom to the band's level, cells
above fully off; drum hits jump the bands by region, decay cell by cell, peak hold; tempo / free drive without
drums; palette gradient across or up; other lights one cell or left out; colour only."""

from pathlib import Path

import pytest

from dmx_suite import drums
from dmx_suite.classify import auto_rig
from dmx_suite.drums import DrumBus
from dmx_suite.effects import soundbars
from dmx_suite.fxbanks import BY_ID, can_run
from dmx_suite.rig import Placement
from dmx_suite.scenes import ScenePlayer, parse_scene
from dmx_suite.showfiles import load_show

from rulecheck import PROFILES

SHOWS = Path(__file__).resolve().parents[1] / "shows"
BARS = ["bar_1", "bar_2", "bar_3", "bar_4"]


@pytest.fixture
def files():
    f = load_show(SHOWS)
    # four bars standing up, left to right; pixel 1 at the top (mounted upside down) for bar_3
    for i, b in enumerate(BARS):
        f.rig.layout[b] = Placement(4 + 4 * i, 8, 90.0, reverse=(b == "bar_3"))
    return f


def play(files, layer, times, bus=None, fixtures=("bars",)):
    old, drums.BUS = drums.BUS, bus or DrumBus()
    try:
        sc = parse_scene({"layers": [{"fixtures": list(fixtures), "effect": "sound_bars", **layer}]},
                         files.patch, files.palettes, "sb")
        p = ScenePlayer(sc, files.rig, 0.0)
        return [p(t) for t in times]
    finally:
        drums.BUS = old


def lit(look, fid):
    """Lit pixels of a bar, bottom (layout: larger y) first."""
    from dmx_suite.layout import cell_positions

    pl = files_layout[fid]
    ys = [y for _, y in cell_positions(pl, 8)]
    px = look.fixtures[fid].pixels
    order = sorted(range(8), key=lambda i: -ys[i])
    return [any(v > 1e-6 for v in px[i].values()) for i in order]


files_layout: dict = {}


def test_kick_jumps_the_low_bands_and_cymbal_the_high(files):
    files_layout.update(files.rig.layout)
    bus = DrumBus()
    bus.add("k", ["kick"], 1.0, 10.0)
    look = play(files, {"drive": "drums", "peak_hold": False}, [10.02], bus)[0]
    assert sum(lit(look, "bar_1")) >= 6 and sum(lit(look, "bar_4")) == 0
    bus = DrumBus()
    bus.add("c", ["cymbal"], 1.0, 10.0)
    look = play(files, {"drive": "drums", "peak_hold": False}, [10.02], bus)[0]
    assert sum(lit(look, "bar_4")) >= 6 and sum(lit(look, "bar_1")) == 0


def test_lit_from_own_bottom_cells_above_off(files):
    files_layout.update(files.rig.layout)
    bus = DrumBus()
    for r in ("kick", "snare", "cymbal"):
        bus.add(r, [r], 0.6, 10.0)
    look = play(files, {"drive": "drums", "peak_hold": False}, [10.05], bus)[0]
    for b in BARS:
        cells = lit(look, b)  # bar_3 is mounted upside down: still lit from its own bottom
        n = sum(cells)
        assert cells == [True] * n + [False] * (8 - n), (b, cells)
    px = [c for b in BARS for c in look.fixtures[b].pixels]
    assert any(not any(c.values()) for c in px)
    assert all(v == 0 or v > 0.2 for c in px for v in c.values())  # above the level: fully off, no dim glow (rule 4)


def test_decay_cell_by_cell_and_peak_hold(files):
    files_layout.update(files.rig.layout)
    bus = DrumBus()
    bus.add("k", ["kick"], 1.0, 10.0)
    times = [10.0 + 0.05 * k for k in range(14)]
    looks = play(files, {"drive": "drums", "decay": 2.0, "peak_hold": True, "peak_s": 0.5}, times, bus)
    counts = [sum(lit(lk, "bar_1")) for lk in looks]
    assert counts[0] == 8 and counts[-1] < 8
    steps = [a - b for a, b in zip(counts, counts[1:])]
    assert all(0 <= s <= 2 for s in steps)  # falls back smoothly, a cell or so at a time
    lk = looks[6]  # 0.3 s: below the top, the peak cell still lit
    cells = lit(lk, "bar_1")
    assert cells[-1] and not all(cells)


def test_tempo_and_free_drive_move(files):
    files_layout.update(files.rig.layout)
    old = soundbars.tempo_known
    try:
        soundbars.tempo_known = lambda: True
        looks = play(files, {}, [0.1, 0.6, 1.1, 1.6])  # a new level each beat (0.5 s at 120 bpm)
        assert len({tuple(sum(lit(lk, b)) for b in BARS) for lk in looks}) > 1
        soundbars.tempo_known = lambda: False
        looks = play(files, {}, [0.1, 0.55, 1.0, 1.45])
        assert len({tuple(sum(lit(lk, b)) for b in BARS) for lk in looks}) > 1
    finally:
        soundbars.tempo_known = old


def test_gradient_across_and_up(files):
    files_layout.update(files.rig.layout)
    bus = DrumBus()
    for r in ("kick", "snare", "cymbal"):
        bus.add(r, [r], 1.0, 10.0)
    cols = [[0, 1, 0], [1, 0, 0]]
    look = play(files, {"drive": "drums", "colours": cols, "peak_hold": False}, [10.0], bus)[0]
    first = lambda b: next(c for c in look.fixtures[b].pixels if any(c.values()))  # noqa: E731
    assert first("bar_1").get("green", 0) > 0.9 and first("bar_4").get("red", 0) > 0.9
    look = play(files, {"drive": "drums", "colours": cols, "gradient": "up", "peak_hold": False}, [10.0], bus)[0]
    px = look.fixtures["bar_1"].pixels
    reds = [c.get("red", 0) for c in px if any(c.values())]
    assert min(reds) < 0.2 and max(reds) > 0.8  # green at the bottom, red at the top of each bar


def test_other_lights_one_cell_or_left_out(files):
    files_layout.update(files.rig.layout)
    bus = DrumBus()
    bus.add("k", ["kick"], 1.0, 10.0)
    look = play(files, {"drive": "drums"}, [10.0], bus, fixtures=("bars", "washes"))[0]
    assert any(v > 0 for v in look.fixtures["wash_l"].colour.values())
    look = play(files, {"drive": "drums", "others": "off"}, [10.0], bus, fixtures=("bars", "washes"))[0]
    assert not any(v > 0 for v in look.fixtures["wash_l"].colour.values())


@pytest.mark.parametrize("profile", PROFILES)
def test_colour_only_and_bank_item(files, profile):
    files_layout.update(files.rig.layout)
    look = play(files, {}, [0.3], fixtures=("all",))[0]
    assert all(fl.pan is None and fl.tilt is None for fl in look.fixtures.values())  # no movement
    assert can_run(BY_ID["sound_bars"], auto_rig(files.rig))
    assert BY_ID["sound_bars"].bank == "colour"
