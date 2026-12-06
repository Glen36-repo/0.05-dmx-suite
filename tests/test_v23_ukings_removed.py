"""v23 A2: the U'Kings are off the 0.05 rig. The shipped show has none and keeps every rule under both profiles;
the uking_mini type stays in the library, colour only (rule 7 still holds on it in an old show); an old show that
still patches them, and scenes naming them, loads and plays. save_fixture: no silent keys, no half-done change."""

from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from dmx_suite.claude_tools import DmxTools
from dmx_suite.engine import Engine
from dmx_suite.look import Look, LookError
from dmx_suite.output import LogDriver
from dmx_suite.profile import parse_profile
from dmx_suite.scenes import ScenePlayer, parse_scene
from dmx_suite.showfiles import load_show
from dmx_suite.starters import starter
from dmx_suite.store import StoreError

from conftest import old_show
from rulecheck import PROFILES, _axis, _haze, check_frame

SHOWS = Path(__file__).resolve().parents[1] / "shows"


def _play_all(files, scenes, profile, seconds=1.0):
    """Every scene on the show's rig under `profile`, checking rules 5 and 8 each frame (rulecheck.check_frame)."""
    rig = replace(files.rig, profile=parse_profile(profile))
    clock = [1000.0]
    e = Engine(rig, [LogDriver()], Look(), clock=lambda: clock[0])
    e.tick()
    haze0 = _haze(e)
    for name, sc in scenes.items():
        e.set_source(ScenePlayer(sc, rig, clock[0]))
        for n in range(int(seconds * 40)):
            clock[0] += 1 / 40
            e.tick()
            check_frame(e, haze0, f"{profile} {name} t={n / 40:.3f}")
    return e


def test_the_shipped_show_has_no_ukings_and_the_type_stays_colour_only():
    files = load_show(SHOWS)
    assert not {"uking_l", "uking_r"} & set(files.patch.fixtures)
    assert "ukings" not in files.patch.groups()
    assert not [f for f in files.rig.fixtures if f.type.colour_only]  # no colour-only heads on the 0.05 rig
    t = files.patch.types["uking_mini"]
    assert t.colour_only and t.has("pan")
    text = (SHOWS / "fixtures.yaml").read_text(encoding="utf-8") + "".join(
        p.read_text(encoding="utf-8") for p in (SHOWS / "scenes").glob("*.yaml"))
    assert "uking_l" not in text and "uking_r" not in text and "[ukings]" not in text


@pytest.mark.parametrize("profile", PROFILES)
def test_the_shipped_show_and_its_starters_keep_the_rules(profile):
    files = load_show(SHOWS)
    scenes = {k: v for k, v in files.scenes.items() if not k.startswith("preset:")}
    made, _show = starter(files.rig)
    scenes.update({f"starter:{k}": parse_scene(v, files.patch, files.palettes, k) for k, v in made.items()})
    assert len(scenes) > 6
    _play_all(files, scenes, profile)


@pytest.mark.parametrize("profile", PROFILES)
def test_an_old_show_with_ukings_loads_plays_and_keeps_rule_7(tmp_path, profile):
    files = load_show(old_show(tmp_path / "shows"))
    assert files.patch.fixtures["uking_l"].type.colour_only and "uking_r" in files.rig.present
    scenes = {k: v for k, v in files.scenes.items() if not k.startswith("preset:")}
    e = _play_all(files, scenes, profile)
    home = files.patch.types["uking_mini"].home
    for fid in ("uking_l", "uking_r"):  # rule 7: never moved off home, whatever played
        assert _axis(e, fid, "pan") == pytest.approx(home["pan"], abs=1 / 255)
        assert _axis(e, fid, "tilt") == pytest.approx(home["tilt"], abs=1 / 255)
    with pytest.raises(LookError, match="rule 7"):
        parse_scene({"layers": [{"fixtures": ["ukings"], "effect": "circle"}]}, files.patch, files.palettes)


# ------------------------------------------------------------------ save_fixture (MCP), not U'King specific


@pytest.fixture
def tools(tmp_path):
    root = old_show(tmp_path / "shows")
    return DmxTools(shows=root, url="http://127.0.0.1:9", token="x"), root


def _patch_row(root, fid):
    data = yaml.safe_load((root / "fixtures.yaml").read_text(encoding="utf-8"))
    return next(f for f in data["fixtures"] if f["id"] == fid)


def test_save_fixture_round_trips_a_fixture(tools):
    t, root = tools
    entry = {"id": "uking_l", "type": "uking_mini", "address": 135, "universe": 0, "groups": ["heads", "ukings"]}
    assert t.save_fixture(yaml.safe_dump(entry)).startswith("saved")
    assert _patch_row(root, "uking_l") == entry
    assert t.save_fixture("{id: par_9, type: starcolor72, address: 300}").startswith("saved")
    assert _patch_row(root, "par_9") == {"id": "par_9", "type": "starcolor72", "address": 300}


def test_save_fixture_refuses_a_key_the_patch_would_ignore(tools):
    """05/12: `colour_only: false` on a patched fixture was written and silently did nothing (a type setting)."""
    t, root = tools
    before = (root / "fixtures.yaml").read_text(encoding="utf-8")
    with pytest.raises(StoreError, match=r"unknown keys \['colour_only'\].*save_fixture_type"):
        t.save_fixture("{id: uking_l, type: uking_mini, address: 135, groups: [heads, ukings], colour_only: false}")
    assert (root / "fixtures.yaml").read_text(encoding="utf-8") == before


def test_save_fixture_checks_mount_before_writing_anything(tools):
    """05/12: a mount for a light that can't take one saved the patch first, then failed (half a change)."""
    t, root = tools
    before = (root / "fixtures.yaml").read_text(encoding="utf-8")
    with pytest.raises(StoreError, match="mount is for moving heads; uking_mini is colour only"):
        t.save_fixture("{id: uking_l, type: uking_mini, address: 135, groups: [heads, movers], mount: hung}")
    with pytest.raises(StoreError, match="has no pan / tilt"):
        t.save_fixture("{id: wash_l, mount: hung}")
    with pytest.raises(StoreError, match="no fixture with that id"):
        t.save_fixture("{id: ghost, mount: hung}")
    assert (root / "fixtures.yaml").read_text(encoding="utf-8") == before


def test_save_fixture_says_what_mount_changed(tools):
    t, _root = tools
    note = DmxTools._place_note("mh_a", {"mount": "hung"}, "saved 0 3D place(s) (backup 2026-12-05_101010)")
    assert note == "mh_a: mount hung set (backup 2026-12-05_101010)"
