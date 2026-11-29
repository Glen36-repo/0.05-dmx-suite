# ruff: noqa: F811 - pytest fixtures imported from test_autopilot are used as arguments
"""v11 items 1, 3, 4: DRUM mode (rule 2 moves from MASTER off to DRUM on), excluded lights, the kick light.

Brief table (MASTER over everything, kick light aside):
    MASTER on,  DRUM off: drum lights Autopilot,          excluded Autopilot
    MASTER on,  DRUM on:  drum lights drum flash only,    excluded Autopilot
    MASTER off, DRUM off: off,                            off
    MASTER off, DRUM on:  off (no drum flash),            off
"""

import pytest
from test_autopilot import app  # noqa: F401 - pytest fixture

from dmx_suite.fixtures import ConfigError, parse_patch
from dmx_suite.rig import parse_drum
from dmx_suite.rules import Flash

from conftest import PATCH
from rulecheck import _emitters, build, rule_matrix

BAND = "0.05_band"
EX_HEADS = {"drum": {"exclude": ["head"]}}  # the moving head keeps the look under DRUM


def lit(e, fid):
    return any(_emitters(e, fid))


@pytest.mark.parametrize("master, drum, hit, drum_lit, excluded_lit", [
    (True, False, False, True, True),
    (True, False, True, True, True),  # DRUM off: hits do nothing, the look plays
    (True, True, False, False, True),  # DRUM on: dark but for hits; excluded keeps the look
    (True, True, True, True, True),
    (False, False, False, False, False),
    (False, True, True, False, False),  # MASTER off: no drum flash
])
def test_master_drum_table(master, drum, hit, drum_lit, excluded_lit):
    e, view, clock = build(BAND, EX_HEADS)
    e.set_drum(drum)
    e.set_master(master)
    if hit:
        e.flash(["bar_1", "wash", "mh_a"], 127)
    e.tick()
    assert lit(e, "bar_1") is drum_lit and lit(e, "wash") is drum_lit
    assert lit(e, "mh_a") is excluded_lit


def test_hit_shows_the_look_colour_never_its_own():
    e, view, clock = build(BAND)
    e.set_drum(True)
    e.flash(["bar_1", "wash", "uk"], 127)
    assert [view("bar_1", r, 0) for r in ("red", "green", "blue")] == [0, 255, 0]
    assert [view("wash", r) for r in ("red", "green", "blue")] == [0, 0, 255]
    assert not lit(e, "bar_2")  # not hit: dark


def test_excluded_light_ignores_hits_even_if_mapped():
    e, view, clock = build(BAND, EX_HEADS)
    e.set_drum(True)
    before = _emitters(e, "mh_a")
    assert any(before)
    assert e.flash(["mh_a"], 1)  # a soft hit would dim a drum light: the excluded head doesn't change
    assert "mh_a" not in e.flashes and _emitters(e, "mh_a") == before


def test_exclude_by_id_group_and_kind():
    p = parse_patch(PATCH)
    assert parse_drum({"exclude": ["mh_a", "bars", "kick"]}, p).exclude == ("mh_a", "bars", "kick")
    e, _, _ = build(BAND, {"drum": {"exclude": ["bars", "kick"]}})
    assert {"bar_1", "bar_2", "kick", "smoke"}.isdisjoint(e.rig.drum_lights)  # haze is never a drum light
    assert {"mh_a", "wash", "uk"} <= e.rig.drum_lights


@pytest.mark.parametrize("bad, msg", [
    ({"flash_ms": 5}, "10-2000"), ({"tail_ms": 5000}, "20-2000"), ({"tail": "yes"}, "true or false"),
    ({"exclude": "heads"}, "a list"), ({"exclude": ["nope"]}, "unknown light"), ({"colour": "red"}, "settings are"),
])
def test_bad_drum_settings(bad, msg):
    with pytest.raises(ConfigError, match=msg):
        parse_drum(bad, parse_patch(PATCH))


# ------------------------------------------------------------------ item 4: the kick light


def test_kick_light_cases():
    e, view, clock = build(BAND)
    on = _emitters(e, "kick")
    assert any(on)
    e.set_master(False)
    assert _emitters(e, "kick") == on  # MASTER off: stays on (exempt)
    e.set_drum(True)
    assert _emitters(e, "kick") == on  # MASTER off + DRUM on: stays on, no drum flash
    assert not e.flash(["kick"], 127)
    e.set_master(True)
    assert not lit(e, "kick")  # DRUM on: a drum light like any other
    e.flash(["kick"], 127)
    assert _emitters(e, "kick") == on  # flashed, in its colour
    e2, _, _ = build(BAND, {"drum": {"exclude": ["kick"]}})
    e2.set_drum(True)
    assert _emitters(e2, "kick") == on  # excluded: stays lit under DRUM


# ------------------------------------------------------------------ flash time, tail, retrigger


def test_flash_time_default_and_pad_override():
    e, view, clock = build(BAND, {"drum": {"flash_ms": 200}})
    e.set_drum(True)
    e.flash(["bar_1"], 127)
    clock.advance(0.15)
    e.tick()
    assert lit(e, "bar_1")
    clock.advance(0.06)
    e.tick()
    assert not lit(e, "bar_1")  # 200 ms, the rig's flash time
    e.flash(["bar_1"], 127, length_ms=50)  # a pad's own length_ms wins
    clock.advance(0.06)
    e.tick()
    assert not lit(e, "bar_1")


def test_fade_tail_and_retrigger():
    e, view, clock = build(BAND, {"drum": {"flash_ms": 100, "tail": True, "tail_ms": 400}})
    e.set_drum(True)
    e.flash(["bar_1"], 127)
    clock.advance(0.1 + 0.2)  # halfway down the tail
    e.tick()
    assert view("bar_1", "green", 0) == pytest.approx(128, abs=3)
    e.flash(["bar_1"], 127)  # a new hit during the tail restarts the flash at full
    assert view("bar_1", "green", 0) == 255
    clock.advance(0.1 + 0.4 + 0.01)
    e.tick()
    assert not lit(e, "bar_1") and "bar_1" not in e.flashes  # gone: no glow (rule 4)
    assert e.flash_deadline() == float("inf")


def test_flash_factor():
    f = Flash(1.0, 10.0, 0.5)
    assert f.factor(9.9) == 1 and f.factor(10.25) == pytest.approx(0.5) and f.factor(10.6) == 0 and f.ends == 10.5
    assert Flash(1.0, 10.0).factor(10.0) == 0


def test_drum_off_or_master_off_clears_running_flashes():
    e, view, clock = build(BAND)
    e.set_drum(True)
    e.flash(["bar_1"], 127, length_ms=5000)
    e.set_drum(False)
    e.set_drum(True)
    assert not lit(e, "bar_1")
    e.flash(["bar_1"], 127, length_ms=5000)
    e.set_master(False)
    e.set_master(True)
    assert not lit(e, "bar_1")


def test_generic_refuses_drum():
    e, view, clock = build("generic")
    assert not e.set_drum(True) and not e.toggle_drum()
    assert not e.flash(["bar_1"], 127)


def test_rules_hold_with_drum_hits_under_both_profiles():
    def drive(e, clock):
        e.set_drum(True)
        for k in range(8):
            clock.advance(0.05)
            e.flash([f.id for f in e.rig.fixtures], 20 + 10 * k)
    rule_matrix(drive, seconds=0.5, rig={"drum": {"tail": True, "tail_ms": 200, "exclude": ["head"]}})


# ------------------------------------------------------------------ controls: MIDI, API, MCP, state


def test_midi_drum_actions(app):
    from dmx_suite.midi.map import parse_map
    from dmx_suite.midi.monitor import MidiMonitor
    from dmx_suite.midi.router import MidiRouter

    mp = parse_map({"mappings": [{"type": "note", "channel": 1, "number": 60, "action": "drum_toggle"},
                                 {"type": "note", "channel": 1, "number": 61, "action": "drum_off"}]})
    r = MidiRouter(app.engine, mp, MidiMonitor())
    from dmx_suite.midi.router import Incoming

    assert r.handle(Incoming("note", 1, 60, 100, True, "note_on")) == "DRUM on" and app.engine.drum
    assert r.handle(Incoming("note", 1, 61, 100, True, "note_on")) == "DRUM off" and not app.engine.drum


def test_api_state_and_stage_badge(app):
    from dmx_suite.web.server import control

    control(app, "drum", {"on": True})
    s = app.snapshot()
    assert s["drum"] is True and app.priority()["top"] == "drum"
    flagged = {f["id"] for f in s["fixtures"] if f.get("drum")}
    assert flagged == set(app.engine.rig.drum_lights) and flagged
    control(app, "drum", {})  # toggle
    assert not app.snapshot()["drum"] and not any(f.get("drum") for f in app.snapshot()["fixtures"])


def test_resume_brings_drum_back(app, tmp_path):
    app.ctl.state_path = tmp_path / "state.json"
    app.ctl.select_scene(next(iter(app.files.scenes)))
    app.engine.set_drum(True)
    app.ctl.save()
    app.engine.set_drum(False)
    assert app.ctl.restore() and app.engine.drum
