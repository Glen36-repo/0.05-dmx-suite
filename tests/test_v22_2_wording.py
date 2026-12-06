"""v22.2: the stage left / right words in the UI match the maths. +x is stage LEFT (the performer's left, the
audience's right); the v22 rig test touched X at stage right because the text said so. Every axis is checked."""

import json
import math
from pathlib import Path

import pytest

from dmx_suite import stagegeo as g

ROOT = Path(__file__).resolve().parents[1]
TEXT = json.loads((ROOT / "dmx_suite" / "web" / "static" / "i18n" / "en.json").read_text(encoding="utf-8"))
SIDE = {1.0: "stage left", -1.0: "stage right"}  # the sign of x -> the words for it


def _says(key, side):
    s = TEXT[key].lower()
    other = SIDE[-1.0] if side == SIDE[1.0] else SIDE[1.0]
    return side in s and other not in s


def test_x_touch_text_matches_axis_target():
    side = SIDE[math.copysign(1.0, g.axis_target("x", "hung")[0])]
    assert side == "stage left"
    assert _says("hs.do_x", side) and "audience's right" in TEXT["hs.do_x"]
    assert side in TEXT["hs.why_mirror"].lower()


def test_location_help_says_plus_x_is_stage_left():
    assert "+ is stage left" in TEXT["hs.place_help"]


@pytest.mark.parametrize("mount", ["side_l", "side_r"])
def test_side_mount_tooltip_matches_match_axes(mount):
    x = g.MATCH_AXES[mount][0]
    assert x != 0
    assert _says(f"match.mount_{mount}_tip", SIDE[math.copysign(1.0, x)])


@pytest.mark.parametrize("y_dir, key", [(-1.0, "hs.do_y_audience"), (1.0, "hs.do_y_upstage")])
def test_y_touch_text_matches_axis_target(y_dir, key):
    y = g.axis_target("y", "hung", y_dir)[1]
    assert ("audience" in TEXT[key]) == (y < 0) and ("upstage" in TEXT[key]) == (y > 0)


@pytest.mark.parametrize("mount, key", [("hung", "axis.do_z_hung"), ("upright", "axis.do_z_upright")])
def test_z_touch_text_matches_axis_target(mount, key):
    z = g.axis_target("z", mount)[2]
    assert ("under" in TEXT[key]) == (z < 0) and ("up" in TEXT[key].split()) == (z > 0)


def test_manual_has_no_stage_right_x():
    """The manual pages for setting up a head say X is stage left."""
    for page in ("axis-set.md", "3d-view.md"):
        text = (ROOT / "docs" / "manual" / page).read_text(encoding="utf-8").lower()
        assert "x (red, stage right)" not in text and "**x** red (stage right)" not in text
        assert "| **x** | stage right" not in text
