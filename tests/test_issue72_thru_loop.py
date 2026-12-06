# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""#72: a pedal note relayed by one MIDI node to gear with MIDI THRU comes back in on another node's port a few ms
later. The app's relay guard routes it once (the echo is logged, counted in the Seen list as relayed, not a press),
raises one alert per loop and shows it on the MIDI page; real presses 200 ms apart and our own sends are unchanged.
Runs under both profiles (DRUM needs drum flash: on in "0.05 band", the toggle is refused under "Generic")."""

import mido
import pytest
from test_web import CLAUDE, call, running  # noqa: F401 - pytest fixture

from dmx_suite.busk_midi import RelayGuard
from dmx_suite.midi.map import Mapping

RACK, FCB = "0.05 MIDI Midi Rack", "0.05 MIDI FCB1010"


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def _setup(app):
    clock = Clock()
    app.midi_relay.clock = clock
    app.router.map.add(Mapping("note", 1, 10, "drum_toggle", {}))
    return clock


def test_relay_echo_routed_once_drum_ends_on(running):
    app, url, root = running
    clock = _setup(app)
    assert not app.engine.drum
    r1 = app.router.handle_mido(mido.Message("note_on", channel=0, note=10, velocity=100), RACK)
    clock.t += 0.005
    r2 = app.router.handle_mido(mido.Message("note_on", channel=0, note=10, velocity=100), FCB)
    assert r1 == "DRUM on" and r2 == "ignored: relayed back by FCB1010 (thru loop)"
    clock.t += 0.005  # the note-offs loop the same way
    app.router.handle_mido(mido.Message("note_off", channel=0, note=10, velocity=0), RACK)
    clock.t += 0.005
    assert app.router.handle_mido(mido.Message("note_off", channel=0, note=10, velocity=0), FCB).startswith("ignored: relayed")
    assert app.engine.drum  # the toggle works (it used to flip twice and stay off)
    # counted in the Seen list as relayed, not as a press
    row = next(r for r in app.seen.rows.values() if r["port"] == FCB and r["number"] == 10)
    assert row["relayed"] == 2 and not row.get("hits")
    view = {r["id"]: r for r in app.seen_view()["rows"]}
    assert view[next(k for k, r in app.seen.rows.items() if r["port"] == FCB)]["echo_only"]
    # one alert for the loop, on the MIDI page too
    loops = app.midi_loops()
    assert len(loops) == 1 and loops[0]["from"] == RACK and loops[0]["to"] == FCB and loops[0]["count"] == 2
    alerts = [d for d in app.alert_devices() if d["kind"] == "midi_loop"]
    assert len(alerts) == 1 and "FCB1010" in alerts[0]["detail"]
    status, ins = call(f"{url}/api/inputs")
    assert status == 200 and ins["loops"][0]["to"] == FCB


def test_presses_200_ms_apart_both_routed(running):
    app, url, root = running
    clock = _setup(app)
    assert app.router.handle_mido(mido.Message("note_on", channel=0, note=10, velocity=100), RACK) == "DRUM on"
    clock.t += 0.2
    assert app.router.handle_mido(mido.Message("note_on", channel=0, note=10, velocity=100), FCB) == "DRUM off"
    assert not app.midi_loops()


def test_same_port_repeat_and_other_ports_not_guarded(running):
    app, url, root = running
    clock = _setup(app)
    assert app.router.handle_mido(mido.Message("note_on", channel=0, note=10, velocity=100), RACK) == "DRUM on"
    clock.t += 0.005
    # the same node again (a real double press) and a non-node port are never relay echoes
    assert app.router.handle_mido(mido.Message("note_on", channel=0, note=10, velocity=100), RACK) == "DRUM off"
    clock.t += 0.005
    assert app.router.handle_mido(mido.Message("note_on", channel=0, note=10, velocity=100), "loopMIDI Port") == "DRUM on"


def test_our_own_send_still_caught_by_the_echo_guard(running):
    app, url, root = running
    _setup(app)
    app.midi_echo.sent("0.05 MIDI Out", "program_change", 1, 57, 0)
    r = app.router.handle_mido(mido.Message("program_change", channel=0, program=57), FCB)
    assert r == "ignored: our own MIDI out coming back (loop guard)"


@pytest.mark.parametrize("profile", ["0.05_band", "generic"])
def test_both_profiles(running, profile):
    """Old firmware, app guard only: the bench rig toggles DRUM once per press under "0.05 band"; under "Generic"
    (no drum flash) the toggle is refused once, never twice."""
    app, url, root = running
    from dmx_suite.profile import parse_profile

    app.engine.rig.profile = parse_profile(profile)
    clock = _setup(app)
    results = []
    for _ in range(3):  # three pedal presses, each echoed back through the HX
        results.append(app.router.handle_mido(mido.Message("note_on", channel=0, note=10, velocity=100), RACK))
        clock.t += 0.005
        assert app.router.handle_mido(mido.Message("note_on", channel=0, note=10, velocity=100), FCB).startswith(
            "ignored: relayed")
        clock.t += 0.5
    if app.engine.rig.profile.drum_flash:
        assert results == ["DRUM on", "DRUM off", "DRUM on"] and app.engine.drum
    else:
        assert all("no drum flash" in r for r in results) and not app.engine.drum


def test_relay_guard_unit():
    clock = Clock()
    g = RelayGuard(window_s=0.05, clock=clock)
    seen = []
    g.on_loop = lambda a, b: seen.append((a, b))
    assert g.check(RACK, "note", 1, 10, 100, True) is None
    clock.t += 0.01
    assert g.check(FCB, "note", 1, 10, 100, True) == RACK
    clock.t += 0.01
    assert g.check(FCB, "note", 1, 11, 100, True) is None  # another note
    clock.t += 1
    assert g.check(RACK, "note", 1, 10, 100, True) is None
    clock.t += 0.01
    assert g.check(FCB, "note", 1, 10, 100, True) == RACK
    assert seen == [(RACK, FCB)]  # once per loop
    assert g.check("0.05 MIDI Out", "note", 1, 10, 100, True) is None  # not a node input
    assert g.view()[0]["count"] == 2
