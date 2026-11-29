"""v10 items 1-4: the intensity pipeline. Curves (intensity.py), the fixture light curve (never sent), the output
curve once at output with a per-rig override, 16-bit colour for curved output, the 8-bit warning and minimum on.
Linear (the default) is byte-identical to v9."""

import copy
import math
import re
from pathlib import Path

import pytest

from dmx_suite import intensity as iv
from dmx_suite.engine import Engine
from dmx_suite.faders import Masters
from dmx_suite.fixtures import ConfigError, parse_patch
from dmx_suite.look import FixtureLook, Look
from dmx_suite.output import LogDriver
from dmx_suite.rig import parse_rig
from dmx_suite.rules import ControlState, Flash, RuleLayer
from dmx_suite.showfiles import load_show

from conftest import PATCH, RIG
from rulecheck import PROFILES

SHOWS = Path(__file__).resolve().parents[1] / "shows"


def rig_with(types=None, rig=None, profile="0.05_band", addresses=None):
    p = copy.deepcopy(PATCH)
    for k, v in (types or {}).items():
        p["types"][k].update(v)
    for f in p["fixtures"]:
        f["address"] = (addresses or {}).get(f["id"], f["address"])
    r = copy.deepcopy(RIG)
    r["profile"] = profile
    r.update(rig or {})
    return parse_rig(r, parse_patch(p))


def render(rig, fixtures, master=True, flashes=None, drum=False):
    rl = RuleLayer(rig)
    st = ControlState(master, False, flashes or {}, 0.0, 0.0, drum=drum)
    return rl.render(Look(fixtures=fixtures), st, Masters(1.0, {}, 1.0, 0.0))


def chans(rig, fid, frame):
    fx = rig.patch.fixtures[fid]
    return {ch.role + ("" if ch.pixel is None else str(ch.pixel)): frame[fx.universe][fx.slot(ch)] for ch in fx.type.channels}


# ---------------------------------------------------------------------- curves


@pytest.mark.parametrize("c", ["linear", "square", "log", "s_curve", (0.0, 0.1, 0.3, 1.0)])
def test_curve_shape(c):
    assert iv.apply(c, 0) == 0 and iv.apply(c, 1) == pytest.approx(1)
    ys = [iv.apply(c, i / 100) for i in range(101)]
    assert all(b >= a - 1e-12 for a, b in zip(ys, ys[1:]))
    for y in (0.05, 0.25, 0.5, 0.9):
        assert iv.apply(c, iv.inverse(c, y)) == pytest.approx(y, abs=1e-4)


def test_named_values():
    assert iv.apply("square", 0.5) == 0.25
    assert iv.apply("s_curve", 0.5) == 0.5
    assert iv.apply("log", 0.5) == pytest.approx(9 / 99)
    assert iv.apply((0.0, 0.2, 1.0), 0.25) == pytest.approx(0.1)


@pytest.mark.parametrize("bad, msg", [("cubic", "linear, square"), ([50], "2-11"), ([0, 120], "0-100"),
                                      ([0, 60, 40, 100], "can't go down"), ([0, 0], "above 0"), (list(range(12)), "2-11")])
def test_bad_curves(bad, msg):
    with pytest.raises(ConfigError, match=msg):
        iv.parse_curve(bad, "x")


def test_srgb():
    assert iv.srgb_encode(0.5) == pytest.approx(0.7354, abs=1e-3)  # 50 % light = sRGB 188
    for x in (0.001, 0.02, 0.3, 0.9):
        assert iv.srgb_decode(iv.srgb_encode(x)) == pytest.approx(x, abs=1e-9)


# ---------------------------------------------------------------------- item 2: light curve


def test_light_curve_parse_and_default():
    rig = rig_with({"bar": {"light_curve": "square", "fixture_curve_mode": "dim1"}, "wash": {"light_curve": [0, 10, 40, 100]}})
    t = rig.patch.types
    assert t["bar"].light_curve == "square" and t["bar"].fixture_curve_mode == "dim1"
    assert t["wash"].light_curve == (0.0, 0.1, 0.4, 1.0)
    assert t["head"].light_curve == "linear"
    with pytest.raises(ConfigError, match="light_curve"):
        rig_with({"bar": {"light_curve": "log"}})  # log is an output curve only


def test_light_curve_never_changes_dmx():
    look = {"wash": FixtureLook(colour={"red": 0.5, "green": 0.2})}
    a = render(rig_with(), look)
    b = render(rig_with({"wash": {"light_curve": "square"}}), look)
    assert a == b


# ---------------------------------------------------------------------- item 1 / 3: output curve


def test_linear_is_the_fast_path_for_every_shipped_type():
    files = load_show(SHOWS)
    rl = RuleLayer(files.rig)
    assert all(rl._curve(f) is None for f in files.rig.fixtures)


@pytest.mark.parametrize("profile", PROFILES)
def test_square_on_dmx(profile):
    rig = rig_with({"bar": {"output_curve": "square"}}, profile=profile)
    look = {"bar_1": FixtureLook(pixels=[{"red": 0.5}, {"blue": 1.0}])}
    c = chans(rig, "bar_1", render(rig, look))
    assert c["red0"] == round(0.25 * 255) and c["blue1"] == 255


def test_hue_kept_through_a_fade():
    rig = rig_with({"wash": {"output_curve": "square"}}, profile="generic")
    for lvl in (1.0, 0.8, 0.5, 0.3, 0.1):
        look = {"wash": FixtureLook(colour={"red": 1.0 * lvl, "green": 0.5 * lvl, "blue": 0.25 * lvl}, intensity=1.0)}
        c = chans(rig, "wash", render(rig, look))
        if c["red"] > 20:
            assert c["green"] / c["red"] == pytest.approx(0.5, abs=1.5 / c["red"])
            assert c["blue"] / c["red"] == pytest.approx(0.25, abs=1.5 / c["red"])


def test_curve_on_the_dimmer_level_too():
    """Generic profile, a dimmer light at 50 % intensity: light = 25 % with square law (on the emitters)."""
    rig = rig_with({"wash": {"output_curve": "square"}}, profile="generic")
    c = chans(rig, "wash", render(rig, {"wash": FixtureLook(colour={"red": 1.0}, intensity=0.5)}))
    assert c["dimmer"] * c["red"] / 255 == pytest.approx(0.25 * 255, abs=1.5)


def test_rig_override_wins():
    rig = rig_with({"bar": {"output_curve": "square"}}, rig={"curves": {"bar": {"output": "linear"}}})
    c = chans(rig, "bar_1", render(rig, {"bar_1": FixtureLook(colour={"red": 0.5})}))
    assert c["red0"] == 128
    rig2 = rig_with(rig={"curves": {"bar": {"output": "square"}}})
    assert chans(rig2, "bar_1", render(rig2, {"bar_1": FixtureLook(colour={"red": 0.5})}))["red0"] == 64
    with pytest.raises(ConfigError, match="unknown fixture type"):
        rig_with(rig={"curves": {"nope": {"output": "square"}}})


def test_flash_full_stays_full():
    rig = rig_with({"bar": {"output_curve": "square"}})
    look = {"bar_1": FixtureLook(colour={"red": 1.0})}
    c = chans(rig, "bar_1", render(rig, look, drum=True, flashes={"bar_1": Flash(1.0, 10.0)}))
    assert c["red0"] == 255
    c = chans(rig, "bar_1", render(rig, look, drum=True, flashes={"bar_1": Flash(0.5, 10.0)}))
    assert c["red0"] == round(0.25 * 255)  # the flash level goes through the same curve


def test_curve_applied_only_in_the_rule_layer():
    """Nothing upstream applies its own curve: only rules.py (and the display / darkness helpers) use it."""
    root = Path(__file__).resolve().parents[1] / "dmx_suite"
    src = {p: p.read_text(encoding="utf-8") for p in root.rglob("*.py")}
    users = sorted(p.name for p, text in src.items() if re.search(r"intensity import (apply|.*\bapply\b)", text))
    assert set(users) <= {"rules.py", "app.py", "darkness.py", "curvematch.py", "fadetest.py", "scenes.py"}, users
    assert not any("intensity" in text for p, text in src.items() if p.parent.name == "effects")


# ---------------------------------------------------------------------- item 4: low end


FINE_BAR = {"channels": [{"role": "red", "pixel": 0}, {"role": "red_fine", "pixel": 0}, {"role": "green", "pixel": 0},
                         {"role": "green_fine", "pixel": 0}, {"role": "blue", "pixel": 0}, {"role": "blue_fine", "pixel": 0},
                         {"role": "red", "pixel": 1}, {"role": "red_fine", "pixel": 1}, {"role": "green", "pixel": 1},
                         {"role": "green_fine", "pixel": 1}, {"role": "blue", "pixel": 1}, {"role": "blue_fine", "pixel": 1}]}


def test_16_bit_colour_for_curved_output():
    rig = rig_with({"bar": {**FINE_BAR, "output_curve": "square"}}, addresses={"bar_2": 100})
    assert rig.patch.types["bar"].fine_colour
    c = chans(rig, "bar_1", render(rig, {"bar_1": FixtureLook(colour={"red": 0.1})}))
    v16 = (c["red0"] << 8) | c["red_fine0"]
    assert v16 == round(0.01 * 65535)
    assert rig.curve_problems() == []


def test_16_bit_dimmer_takes_the_curve():
    head = copy.deepcopy(PATCH["types"]["head"])
    head["channels"].insert(6, "dimmer_fine")
    rig = rig_with({"head": {**head, "output_curve": "square"}}, profile="generic")
    c = chans(rig, "mh_a", render(rig, {"mh_a": FixtureLook(colour={"red": 0.5}, intensity=1.0)}))
    assert c["red"] == 255  # the colour goes to full; the 16-bit dimmer carries the whole curved level
    assert ((c["dimmer"] << 8) | c["dimmer_fine"]) == pytest.approx(0.25 * 65535, abs=2)
    c = chans(rig, "mh_a", render(rig, {"mh_a": FixtureLook(colour={"red": 0.5, "blue": 0.25}, intensity=1.0)}))
    assert (c["red"], c["blue"]) == (255, 128)  # hue kept


def test_fine_channel_needs_its_partner():
    with pytest.raises(ConfigError, match="red_fine needs a red"):
        rig_with({"wash": {"channels": ["dimmer", "red_fine", "green", "blue"]}})


def test_8_bit_warning():
    rig = rig_with({"bar": {"output_curve": "square"}})
    w = rig.curve_problems()
    assert len(w) == 1 and "8-bit" in w[0] and "steps" in w[0]
    assert rig_with().curve_problems() == []


@pytest.mark.parametrize("profile", PROFILES)
def test_min_on_cuts_to_true_black(profile):
    rig = rig_with({"bar": {"min_on": 5}}, profile=profile)
    lo = chans(rig, "bar_1", render(rig, {"bar_1": FixtureLook(colour={"red": 0.04, "green": 0.01})}))
    assert all(v == 0 for v in lo.values())  # no glow (rule 4)
    hi = chans(rig, "bar_1", render(rig, {"bar_1": FixtureLook(colour={"red": 0.06})}))
    assert hi["red0"] == round(0.06 * 255)  # above it: as it was
    with pytest.raises(ConfigError, match="min_on"):
        rig_with({"bar": {"min_on": 80}})


def test_engine_linear_frames_identical_to_v9_rules():
    """The shipped show, every frame for 5 s of the default look and a scene: the curve path is never taken."""
    files = load_show(SHOWS)
    e = Engine(files.rig, [LogDriver()], files.look, clock=lambda: 0.0)
    calls = []
    orig = e.rules._curved
    e.rules._curved = lambda *a: calls.append(1) or orig(*a)
    for _ in range(20):
        e.output()
    assert not calls
    assert math.isfinite(sum(e.frames[0]))


# ---------------------------------------------------------------------- item 5: simulator display


def test_display_colour_is_light_then_srgb():
    from dmx_suite.app import display_colour

    rig = rig_with()
    t = rig.patch.types["wash"]
    vals = {ch: 0 for ch in t.channels}
    for ch in t.channels:
        if ch.role == "dimmer":
            vals[ch] = 255
        if ch.role == "red":
            vals[ch] = 128  # ~50 % DMX on a linear LED = ~50 % light
    hexc, light = display_colour(t, vals, None)
    assert light == pytest.approx(128 / 255)
    assert hexc == "#" + f"{round(iv.srgb_encode(128 / 255) * 255):02x}" + "0000"  # ~#bc0000, not #800000
    t.light_curve = "square"
    hexc, light = display_colour(t, vals, None)
    assert light == pytest.approx((128 / 255) ** 2)
    t.light_curve = "linear"
    for ch in t.channels:
        if ch.role == "dimmer":
            vals[ch] = 0
    assert display_colour(t, vals, None) == ("#000000", 0.0)


def test_snapshot_sends_light_for_the_glow():
    files = load_show(SHOWS)
    from dmx_suite.app import App

    a = App(files, [LogDriver()])
    a.engine.tick()
    view = {f["id"]: f for f in a.fixture_view()}
    assert "light_px" in view["bar_1"] and len(view["bar_1"]["light_px"]) == 8
    assert "light" in view["wash_l"] and 0 <= view["wash_l"]["light"] <= 1
    assert "light" not in view["smoke"]
