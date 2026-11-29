# ruff: noqa: F811 - pytest fixtures imported from test_autopilot are used as arguments
"""v10 item 7: Autopilot Darkness in perceived brightness (light kept = (1 - d) ^ 2), saved values converted so a
v9 show looks the same, MASTER / exempt light untouched."""

from pathlib import Path

import pytest
from test_autopilot import app  # noqa: F401 - pytest fixture
from test_v6_darkness import BARS, lit_px

from dmx_suite.autopilot import parse_config
from dmx_suite.fixtures import ConfigError
from dmx_suite.scenes import ScenePlayer, kept, parse_scene
from dmx_suite.showfiles import load_show
from dmx_suite.versions import upgrade

SHOWS = Path(__file__).resolve().parents[1] / "shows"
STATIC = {"layers": [{"fixtures": ["bars", "kick"], "colour": [1, 0, 0]}]}


def mean_light(files, d, exp=2.0):
    sc = parse_scene(STATIC, files.patch, files.palettes, "t")
    pl = ScenePlayer(sc, files.rig, 0.0, darkness=lambda now: d, dark_exp=exp)
    on, n = lit_px(pl(0.0))
    return on / n, pl(0.0)


@pytest.mark.parametrize("d, light", [(0.25, 0.5625), (0.5, 0.25), (0.75, 0.0625)])
def test_slider_is_perceived(d, light):
    files = load_show(SHOWS)
    got, _ = mean_light(files, d)
    assert got == pytest.approx(light, abs=1 / 32 + 1e-9)  # 32 bar pixels: within one pixel
    assert got ** 0.5 == pytest.approx(1 - d, abs=0.07)  # looks (1 - d) as bright (square law)


def test_exponent_setting():
    files = load_show(SHOWS)
    assert mean_light(files, 0.5, 1.0)[0] == pytest.approx(0.5, abs=1 / 32)
    assert kept(0.5, 3.0) == 0.125
    assert parse_config({"darkness_exponent": 2.5})["darkness_exponent"] == 2.5
    with pytest.raises(ConfigError, match="1.0-4.0"):
        parse_config({"darkness_exponent": 0.5})


def test_kick_light_exempt():
    files = load_show(SHOWS)
    _, look = mean_light(files, 0.9)
    assert any(v > 0 for v in look.fixtures["kick"].colour.values())
    assert lit_px(look, BARS)[0] < 32


def test_autopilot_uses_the_exponent(app):
    a = app
    a.ride_play({"colour": "colour_chase", "palette": "warm"}, by="autopilot")
    assert a._ride_player.dark_exp == 2.0


def test_v9_darkness_converted_on_load():
    old = {"version": 9, "name": "x", "autopilot": {
        "darkness": 50, "set_darkness": {"low": 75, "mid": {"mode": "auto", "min": 0, "max": 60}, "high": None},
        "darkness_auto": {"min": 10, "max": 60}}}
    new = upgrade(old, "rig")["autopilot"]
    for v9, v10 in ((50, new["darkness"]), (75, new["set_darkness"]["low"]), (60, new["set_darkness"]["mid"]["max"]),
                    (10, new["darkness_auto"]["min"])):
        assert (1 - v10 / 100) ** 2 == pytest.approx(1 - v9 / 100, abs=0.002)  # same light as v9
    assert new["set_darkness"]["mid"]["min"] == 0 and new["set_darkness"]["high"] is None
    again = upgrade({**old, "version": 10}, "rig")["autopilot"]
    assert again["darkness"] == 50  # a v10 file is never converted twice


def test_master_and_flash_unaffected(app):
    a = app
    a.darkness.configure({"darkness": 100})
    a.ride_play({"colour": "static", "palette": "warm"}, by="autopilot")
    a.engine.set_master(False)
    a.engine.tick()
    assert all(a.engine.frames[0][a.engine.rig.patch.fixtures[f].slot(c)] == 0 for f in BARS
               for c in a.engine.rig.patch.fixtures[f].type.channels)  # MASTER off: dark as ever (rule 1)
