# ruff: noqa: F811 - pytest fixtures imported from test_autopilot are used as arguments
"""v8 Part E item 9: Flash FX split into Hit (one-shot: a press plays it through, holding or letting go changes
nothing) and Hold (runs while held, stops on release). Blinder hit added; Chase hit and Rig split hit removed
(Part A, with the format 8 migration)."""

from test_autopilot import app  # noqa: F401 - pytest fixture

from dmx_suite import flashfx
from dmx_suite.fxbanks import FLASH_ITEMS


def held(app):
    """Flash FX playing now (held ones, and timed ones before their end)."""
    now = app.engine.clock()
    return {o.key for o in app.engine.overrides if o.released_at is None or now < o.released_at + (o.fade_s or 0)}


def tick_for(app, s):
    for _ in range(int(s * 40)):
        app.t.advance(1 / 40)
        app.engine.tick()


def test_types():
    hits = [i.id for i in FLASH_ITEMS if i.layer["type"] == "hit"]
    holds = [i.id for i in FLASH_ITEMS if i.layer["type"] == "hold"]
    assert hits == ["colour_hit", "flash_decay", "blinder_hit"] and holds == ["blinder", "strobe", "blackout", "freeze"]
    assert all(flashfx.is_hit(k) for k in hits) and not any(flashfx.is_hit(k) for k in holds)
    assert set(flashfx.KINDS) == set(hits) | set(holds)
    assert "chase_hit" not in flashfx.KINDS and "split_hit" not in flashfx.KINDS


def test_a_hit_plays_through_whatever_the_button_does(app):
    app.flash_fx("colour_hit", True, "show")
    assert "flashfx/colour_hit" in held(app)
    assert "plays through" in app.flash_fx("colour_hit", False)  # let go at once
    tick_for(app, 0.3)
    assert "flashfx/colour_hit" in held(app)  # still playing
    tick_for(app, 0.6)
    assert "flashfx/colour_hit" not in held(app)  # done by itself (0.6 s)


def test_a_blinder_hit_is_one_short_burst(app):
    app.flash_fx("blinder_hit", True)
    app.engine.tick()
    assert "flashfx/blinder_hit" in held(app)
    tick_for(app, 0.3)  # held on, but it's a hit: gone after 0.15 s
    assert "flashfx/blinder_hit" not in held(app)


def test_a_hold_runs_while_held_and_stops_on_release(app):
    app.flash_fx("strobe", True)
    tick_for(app, 2.0)
    assert "flashfx/strobe" in held(app)  # as long as it's held
    app.flash_fx("strobe", False)
    tick_for(app, 0.1)
    assert "flashfx/strobe" not in held(app)


def test_midi_follows_the_type(app):
    app.flash_fx_input({"fx": "flash_decay"}, True, False)  # pad down
    assert app.flash_fx_input({"fx": "flash_decay"}, False, False) == "release"  # pad up: no effect
    tick_for(app, 0.4)
    assert "flashfx/flash_decay" in held(app)
    tick_for(app, 0.6)
    assert "flashfx/flash_decay" not in held(app)
    app.flash_fx_input({"fx": "blackout"}, True, False)  # a pedal held
    tick_for(app, 1.5)
    assert "flashfx/blackout" in held(app)
    app.flash_fx_input({"fx": "blackout"}, False, False)
    tick_for(app, 0.1)
    assert "flashfx/blackout" not in held(app)


def test_catalogue_marks_each_tile(app):
    flash = [i for i in app.fx_catalogue()["items"] if i["bank"] == "flash"]
    assert {i["id"]: i["flash_type"] for i in flash}["blinder_hit"] == "hit"
    assert {i["id"]: i["flash_type"] for i in flash}["freeze"] == "hold"
