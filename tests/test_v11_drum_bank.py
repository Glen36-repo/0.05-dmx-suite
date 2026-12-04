# ruff: noqa: F811 - pytest fixtures imported from test_autopilot are used as arguments
"""v11 item 0: the Drum FX bank is gone from the Autopilot (live bug 29/11/2026: Velocity colour held
colours[0] at full with no hits and froze the Colour FX). The drum effects stay for hand-built scenes."""

import logging

import pytest
from test_autopilot import app  # noqa: F401 - pytest fixture

from dmx_suite.autopilot import parse_config
from dmx_suite.fixtures import ConfigError
from dmx_suite.fxbanks import BANKS, BY_ID, Pick, compose
from dmx_suite.midi.map import parse_map
from dmx_suite.presets import check_pick, look_key
from dmx_suite.versions import FORMAT, upgrade

from conftest import unpinned

DRUM_FX = ("kick_pump", "snare_hit", "tom_roll", "cymbal_shimmer", "fill_build", "velocity_colour")
EMITTERS = {"red", "green", "blue", "white", "amber", "uv"}


def _drum_effects(scene: dict) -> set[str]:
    return {ly.get("effect") for ly in scene["layers"]} & set(DRUM_FX)


def test_no_drum_bank():
    assert BANKS == ("move", "colour")  # v12.1: the Flash FX bank went too
    assert not set(DRUM_FX) & set(BY_ID)
    assert "drum" not in Pick().to_dict()


def test_a_drum_key_in_a_pick_is_dropped():
    p = Pick.from_dict({"colour": "rainbow", "drum": "velocity_colour", "palette": "fire",
                        "bank_feel": {"drum": {"speed": 2}, "colour": {"speed": 1.5}}})
    assert p.colour == "rainbow" and set(p.bank_ride) == {"colour"}
    assert p.key() == "-|rainbow|-|fire"  # rating keys keep their four parts
    assert look_key({"colour": "rainbow", "palette": "fire", "drum": "kick_pump"}) == p.key()
    assert "drum" not in check_pick({"colour": "rainbow", "drum": "kick_pump"}, None, "preset x")


def test_soak_no_midi_colour_fx_never_freezes(app):
    """15 simulated minutes, High, staggered, Darkness Auto, no drum hits: the colour lights never hold the
    same lit output for more than 3 s while a moving Colour FX plays (v10-build: 37 freezes, all with a drum
    item), and no look ever has a drum effect."""
    app._apply_autopilot(parse_config({"timing": "staggered", "darkness_mode": "auto"}))
    ap = app.autopilot
    ap.set_on(True, app.t.t)
    ap.set_mood("high", app.t.t)
    lights = [app.engine.rig.patch.fixtures[f] for f in app.rig_auto().colour_lights]
    last, since, freezes, picks = None, None, [], set()
    end = app.t.t + 15 * 60
    while app.t.t < end:
        app.t.advance(0.25)
        ap.tick(app.t.t)
        app.engine.tick()
        pick = ap.st.pick
        picks.add(pick.key())
        it = BY_ID.get(pick.colour)
        moving = it is not None and it.speed != "still"
        out = tuple(app.engine.frames[fx.universe][fx.slot(c)] for fx in lights for c in fx.type.channels
                    if c.role in EMITTERS)
        if out != last or not moving or not any(out):  # a dark rig (Darkness Auto at max) isn't stuck
            if since is not None and app.t.t - since > 3.0:
                freezes.append((pick.colour, app.t.t - since))
            last, since = out, app.t.t
        assert not _drum_effects(app.compose(pick)[1])
    assert not freezes, freezes
    assert len(picks) > 30


def test_generator_and_presets_have_no_drum(app):
    for style in ("rock", "dance", None):
        for _ in range(10):
            p = app.generator(f"s{style}", autopilot=True).pick("high", style)
            assert not _drum_effects(compose(p, app.rig_auto(), ["#ff0000", "#0000ff"]))
    for k, v in app.autopilot.presets().items():
        assert "drum" not in v, k  # autopilot.presets() gives the picks themselves


def test_autopilot_fx_drum_refused(app):
    with pytest.raises(ValueError, match="move/colour"):
        app.ride_action("autopilot_fx", {"bank": "drum", "item": "kick_pump"}, None)
    with pytest.raises(ConfigError, match="move or colour"):
        parse_map({"mappings": [{"type": "note", "channel": 1, "number": 60, "action": "autopilot_fx",
                                      "bank": "drum", "item": "kick_pump"}]})


def test_drum_effects_still_play_in_scenes(app):
    """The effects themselves are unchanged for hand-built scenes (Scenes page)."""
    from dmx_suite.scenes import parse_scene

    for fx in DRUM_FX:
        layer = {"effect": fx, "colours": ["#ff0000", "#0000ff"]} if fx == "velocity_colour" else {"effect": fx}
        sc = parse_scene({"layers": [{"fixtures": ["bars"], **layer}]}, app.files.patch, app.files.palettes, fx)
        assert sc.layers


# ------------------------------------------------------------------ format 10 -> 11


def test_rig_upgrade_drops_drum_settings(caplog):
    rig = {"version": 10, "autopilot": {
        "fx": {"kick_pump": {"priority": 0}, "velocity_colour": {"priority": 5}, "fan": {"priority": 4}},
        "variants": {"kick_pump_v1": {"of": "kick_pump"}, "fan_v1": {"of": "fan", "name": "Fan slow"}},
        "between": {"look": {"colour": "static", "drum": "kick_pump", "palette": "white"}},
        "walk_on": {"colour": "colour_fade", "drum": "snare_hit", "bank_feel": {"drum": {"speed": 2}}}}}
    with caplog.at_level(logging.WARNING):
        out = unpinned(upgrade(rig, "rig"))
    ap = out["autopilot"]
    assert FORMAT >= 11  # v12: 12
    assert set(ap["fx"]) == {"fan"} and set(ap["variants"]) == {"fan_v1"}
    assert "drum" not in ap["between"]["look"] and "drum" not in ap["walk_on"] and not ap["walk_on"]["bank_feel"]
    assert "Drum FX" in caplog.text
    parse_config(ap)  # loads without error


def test_presets_ratings_midi_upgrade(caplog):
    with caplog.at_level(logging.WARNING):
        pre = upgrade({"version": 10, "presets": {"x": {"pick": {"colour": "rainbow", "drum": "kick_pump"}}}}, "presets")
        rat = upgrade({"version": 10, "looks": {"-|rainbow|kick_pump|fire": 1, "-|rainbow|-|fire": -1}}, "ratings")
        mid = upgrade({"version": 10, "mappings": [
            {"input": "pad", "action": "autopilot_fx", "bank": "drum", "item": "kick_pump"},
            {"input": "pad2", "action": "autopilot_fx", "bank": "colour", "item": "rainbow"}]}, "midi")
    assert pre["presets"]["x"]["pick"] == {"colour": "rainbow"}
    assert rat["looks"] == {"-|rainbow|-|fire": -1}
    assert [m["input"] for m in mid["mappings"]] == ["pad2"]
    assert caplog.text.count("dropped") == 3
