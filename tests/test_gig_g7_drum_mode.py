# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""G7 (gig 19/12/2026): Drum mode and Between songs are separate switches. Drum mode off = plain Autopilot (layer
timers on the clock, drum hits change nothing); the Between look button holds the between-songs look by hand;
Between songs off never leaves the Autopilot stuck between songs; Next look restarts the timers; timers snap to the
bar while a tempo is known."""

import pytest
from test_autopilot import app, hits, run  # noqa: F401
from test_web import running  # noqa: F401

from dmx_suite.autopilot import parse_config
from dmx_suite.fixtures import ConfigError


def _plain(app, timing="together"):
    ap = app.autopilot
    ap.cfg["drum_mode"] = False
    ap.cfg["variation"] = 0.0
    ap.cfg["timing"] = timing
    ap.set_mood("high", app.t.t)
    ap.set_on(True, app.t.t)
    return ap


def test_drum_mode_setting():
    assert parse_config(None)["drum_mode"] is None
    assert parse_config({"drum_mode": False})["drum_mode"] is False
    with pytest.raises(ConfigError, match="drum_mode"):
        parse_config({"drum_mode": "yes"})


def test_drum_mode_defaults_from_the_inputs(app):
    ap = app.autopilot
    ap.cfg["drum_mode"] = None
    ap.drums_present = False
    assert ap.drum_mode is False
    ap.drums_present = True
    assert ap.drum_mode is True
    ap.cfg["drum_mode"] = False
    assert ap.drum_mode is False and ap.status(app.t.t)["drum_mode"] is False


def test_drum_mode_off_120_s_no_midi_the_together_timer_fires(app):
    ap = _plain(app)
    ds = run(app, 120, step=0.5)
    timers = [d for d in ds if d.trigger == "timer"]
    assert len(timers) >= 5  # high mood: every 20 s, on the clock, with no MIDI at all
    gaps = [b.time - a.time for a, b in zip(timers, timers[1:])]
    assert all(abs(g - 20) < 0.6 for g in gaps)
    assert not ap.st.between


def test_drum_mode_off_staggered_every_layer_changes(app):
    ap = _plain(app, "staggered")
    for lay in ("move", "colour", "palette", "darkness"):
        ap.cfg["layers"][lay] = {"every_s": 15.0}
    ap.set_on(False, app.t.t)
    ap.set_on(True, app.t.t)
    first = {k: v for k, v in ap.st.layer_next.items()}
    run(app, 120, step=0.5)
    assert first and all(ap.st.layer_next[k] > first[k] for k in first)  # every clocked layer moved on


def test_drum_mode_off_stray_hits_change_nothing(app):
    ap = _plain(app)
    t0 = app.t.t
    ds = run(app, 15, drums=lambda t: [app.bus.add("x", ["snare", "activity"], 1.0, t + k * 0.05) for k in range(3)])
    assert not [d for d in ds if d.trigger in ("fill_crash", "build", "breakdown", "song_start", "song_end")]
    assert ap.st.mood == "high" and ap.st.last_activity is None
    hits(app.bus, app.t.t, 6, 0.1)
    app.bus.add("crash", ["cymbal", "activity"], 1.0, app.t.t + 0.65)
    app.t.advance(0.8)
    d = ap.tick(app.t.t)
    assert d is None or d.trigger == "timer"
    assert app.t.t - t0 < 20


def test_drum_mode_off_no_drum_tempo(app):
    from types import SimpleNamespace

    called = []
    app.ctl.tempo.hit = lambda *a, **k: called.append(a)  # type: ignore[method-assign]
    inp = SimpleNamespace(id="kick", roles=["kick", "activity"], kit=True, trigger=None, activity_floor=0,
                          tempo_weight=None, tempo_floor=None, tempo=True, strength=lambda v: v / 127)
    m = SimpleNamespace(type="note", pressed=True, value=100)
    app.autopilot.cfg["drum_mode"] = False
    app._input_hit(inp, m, app.t.t)
    assert not called  # Drum mode off: a pad hit never sets the tempo
    app.autopilot.cfg["drum_mode"] = True
    app._input_hit(inp, m, app.t.t)
    assert called


def test_between_look_button_holds_and_releases(app):
    ap = _plain(app)
    with pytest.raises(ValueError, match="Between songs is off"):
        ap.cfg["between"]["on"] = False
        ap.between_look(True, app.t.t)
    ap.cfg["between"]["on"] = True
    assert ap.between_look(None, app.t.t) == "between songs look on"
    assert ap.st.between and ap.decisions[-1].trigger == "song_end"
    assert ap.status(app.t.t)["between_why"] == "manual" and ap.status(app.t.t)["between_detail"]["mode"] == "manual"
    ds = run(app, 60, step=0.5)
    assert not ds  # held: no timer changes
    assert ap.between_look(None, app.t.t) == "between songs look off"
    assert not ap.st.between and ap.decisions[-1].trigger == "song_start"


def test_next_look_ends_between_and_restarts_the_timers(app):
    ap = _plain(app)
    ap.between_look(True, app.t.t)
    run(app, 30, step=0.5)
    ap.next(app.t.t)
    assert not ap.st.between
    ds = run(app, 45, step=0.5)
    assert [d for d in ds if d.trigger == "timer"]  # the timers run again


def test_between_off_clears_a_stuck_between(app):
    """The gig: between_now true with Between songs off, timers overdue and nothing changed (even after Next look)."""
    ap = _plain(app)
    ap.st.between, ap.st.between_since, ap.st.between_why = True, app.t.t, "gap"
    ap.cfg["between"]["on"] = False
    assert ap.status(app.t.t)["between"] is False
    ds = run(app, 45, step=0.5)
    assert not ap.st.between and [d for d in ds if d.trigger == "timer"]


def test_walk_off_stays_between_with_between_songs_off(app):
    ap = app.autopilot
    ap.cfg["between"]["on"] = False
    app.ride_action("walk_off", {})
    run(app, 2)
    assert ap.st.between and ap.status(app.t.t)["between"] is True


def test_timers_snap_to_the_bar_with_a_tempo(app):
    ap = _plain(app)
    ap.cfg["drum_mode"] = True
    ap.bar_wait = lambda now: 0.5 if ap.st.snap_at is None else 0.0
    t_due = ap.st.next_change
    while app.t.t < t_due - 0.1:
        app.t.advance(0.1)
        assert ap.tick(app.t.t) is None or ap.decisions[-1].trigger != "timer"
    fired = None
    while fired is None and app.t.t < t_due + 2:
        app.t.advance(0.1)
        d = ap.tick(app.t.t)
        if d is not None and d.trigger == "timer":
            fired = d
    assert fired is not None and fired.time >= t_due + 0.45  # waited for the bar
    ap.cfg["drum_mode"] = False  # Drum mode off: on the clock, no snap
    ap.bar_wait = lambda now: 0.5
    t_due = ap.st.next_change
    while app.t.t < t_due + 0.2:
        app.t.advance(0.1)
        d = ap.tick(app.t.t)
        if d is not None and d.trigger == "timer":
            assert d.time < t_due + 0.15
            break
    else:
        pytest.fail("no timer change")


def test_app_bar_wait(app):
    app.ctl.tempo.set_bpm(120.0, app.t.t)
    w = app._bar_wait(app.t.t)
    assert w is not None and 0 <= w <= 2.0 + 1e-6  # a bar at 120 BPM is 2 s
    app.ctl.tempo.set_bpm(None, app.t.t)
    assert app._bar_wait(app.t.t) is None


def test_drum_mode_and_between_look_actions_save(app):
    assert app.ride_action("drum_mode_toggle", {"on": False}) == "drum mode off"
    assert app.autopilot.drum_mode is False and app.files.rig.autopilot.get("drum_mode") is False
    assert app.ride_action("drum_mode_toggle", {}) == "drum mode on"
    app.autopilot.set_on(True, app.t.t)
    app.autopilot.cfg["between"]["on"] = True
    assert app.ride_action("between_look", {}) == "between songs look on"
    assert app.snapshot()["autopilot"]["between"]


def test_drum_mode_off_never_touches_haze(app):
    """Rule 5 with Drum mode off: the Autopilot changing on the clock and the Between look never move haze."""
    ap = _plain(app)
    app.engine.tick()
    slot = next(iter(app.engine.haze_slots()))
    ap.cfg["between"]["on"] = True
    for k in range(200):
        app.t.advance(0.5)
        if k == 100:
            ap.between_look(True, app.t.t)
        ap.tick(app.t.t)
        app.engine.tick()
        assert app.engine.frames[slot[0]][slot[1]] == 0


def test_claude_set_autopilot_drum_mode(running):
    from test_web import CLAUDE

    from dmx_suite.claude_tools import DmxTools

    app, url, root = running
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    out = t.set_autopilot(drum_mode=False)
    assert "drum mode off" in out and app.autopilot.drum_mode is False
    app.autopilot.cfg["between"]["on"] = True
    app.autopilot.set_on(True, app.engine.clock())
    assert "between songs look on" in t.set_autopilot(between_look=True)
    assert app.autopilot.st.between
