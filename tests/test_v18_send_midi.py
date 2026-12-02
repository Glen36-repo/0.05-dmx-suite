# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v18 Part B: Send MIDI from an input. The Does item `send_midi` (MIDI map action, the Override parser plus
`value: pass` and `delay_ms`), press / release / pass by input type, delays in order with the release after them,
several Does on one input, the loop guard over the radio ports, gig lock, format 17."""

import time

import mido
import pytest
from test_web import running  # noqa: F401 - pytest fixture

from dmx_suite.busk_midi import EchoGuard, InputSender, MidiPart, parse_midi
from dmx_suite.fixtures import ConfigError
from dmx_suite.midi.map import Mapping, validate
from dmx_suite.midi.outputs import MidiOutputs
from dmx_suite.versions import FORMAT

# ------------------------------------------------------------------ parse

def test_parse_pass_delay_and_limits():
    parts = parse_midi([{"type": "note", "port": "HX", "channel": 1, "number": 38, "value": "pass"},
                        {"type": "cc", "port": "HX", "number": 40, "value": 127, "delay_ms": 250},
                        {"type": "pc", "port": "HX", "channel": 2, "number": 3}], "snare", input_part=True)
    assert [(p.type, p.pass_value, p.delay_ms) for p in parts] == [("note", True, 0), ("cc", False, 250), ("pc", False, 0)]
    with pytest.raises(ConfigError, match="up to 16"):
        parse_midi([{"type": "pc", "port": "HX", "number": 1}] * 17, "x", input_part=True)
    with pytest.raises(ConfigError, match="port must name a MIDI output \\(its alias in Setup\\)"):  # Override's text
        parse_midi([{"type": "pc", "number": 1}], "x", input_part=True)
    with pytest.raises(ConfigError, match="delay_ms must be a whole number 0-2000"):
        parse_midi([{"type": "pc", "port": "HX", "number": 1, "delay_ms": 2001}], "x", input_part=True)
    with pytest.raises(ConfigError, match="unknown keys"):
        parse_midi([{"type": "pc", "port": "HX", "number": 1, "value": "pass"}], "x", input_part=True)  # pc: no value
    with pytest.raises(ConfigError):  # Overrides keep their own block: no pass, no delay
        parse_midi({"type": "note", "port": "HX", "value": "pass"}, "button")
    with pytest.raises(ConfigError, match="unknown keys"):
        parse_midi({"type": "note", "port": "HX", "delay_ms": 5}, "button")
    with pytest.raises(ConfigError, match="send_midi needs messages"):
        validate(Mapping("input", 0, 0, "send_midi", {"messages": []}, input="snare"))
    assert FORMAT == 17


# ------------------------------------------------------------------ press / release / pass

def _sender():
    sent: list[tuple[str, int, int, int, float]] = []

    def send(msgs, why):
        for p, k, v in msgs:
            sent.append((k, p.channel, p.number, v, time.monotonic()))
        return []

    return InputSender(send), sent


NOTE = MidiPart("note", "HX", 1, 38, 100, pass_value=True)
CC = MidiPart("cc", "HX", 1, 40, 127, off=0)
PC = MidiPart("pc", "HX", 2, 3)


def test_press_release_by_input_type():
    s, sent = _sender()
    s.handle("a", [NOTE, CC, PC], "note", 90, True, "snare")
    assert [x[:4] for x in sent] == [("note_on", 1, 38, 90), ("control_change", 1, 40, 127), ("program_change", 2, 3, 0)]
    sent.clear()
    s.handle("a", [NOTE, CC, PC], "note", 0, False, "snare")
    assert [x[:4] for x in sent] == [("note_off", 1, 38, 0), ("control_change", 1, 40, 0)]  # no PC on release
    sent.clear()
    s.handle("b", [CC], "program_change", 5, True, "pedal")  # a PC input: press only
    s.handle("b", [CC], "program_change", 5, True, "pedal")
    assert [x[0] for x in sent] == ["control_change", "control_change"]


def test_cc_input_press_pass_and_release():
    s, sent = _sender()
    parts = [MidiPart("cc", "HX", 1, 11, 0, pass_value=True), CC]
    s.handle("e", parts, "control_change", 30, True, "expression")  # 0 -> 30: press
    s.handle("e", parts, "control_change", 60, True, "expression")  # held: only the pass part follows
    for v in range(61, 90):  # a fast sweep: rate-capped, the last value lands
        s.handle("e", parts, "control_change", v, True, "expression")
    assert s.wait_idle()
    time.sleep(0.1)
    follow = [x[3] for x in sent if x[2] == 11]
    assert follow[0] == 30 and follow[-1] == 89 and len(follow) < 10
    assert sum(1 for x in sent if x[2] == 40) == 1
    s.handle("e", parts, "control_change", 0, False, "expression")  # back to 0: release
    assert sent[-1][:4] == ("control_change", 1, 40, 0)


def test_delays_in_order_and_release_after_them():
    s, sent = _sender()
    parts = [MidiPart("cc", "HX", 1, 40, 127, off=0), MidiPart("cc", "HX", 1, 41, 0, off=None, delay_ms=120),
             MidiPart("note", "HX", 1, 60, 100, delay_ms=60)]
    t0 = time.monotonic()
    s.handle("d", parts, "note", 100, True, "pedal")
    s.handle("d", parts, "note", 0, False, "pedal")  # let go at once: the offs wait for the delayed ons
    assert s.wait_idle()
    order = [(x[0], x[2]) for x in sent]
    assert order == [("control_change", 40), ("note_on", 60), ("control_change", 41), ("control_change", 40), ("note_off", 60)]
    assert sent[1][4] - t0 >= 0.05 and sent[2][4] - t0 >= 0.11


def test_loop_guard_over_the_radio():
    g = EchoGuard()
    g.sent("0.05 MIDI Out", "control_change", 1, 40, 127)
    assert g.is_echo("0.05 MIDI FCB", "control_change", 1, 40, 127)  # came back through a MIDI node's thru
    assert not g.is_echo("UM-ONE", "control_change", 1, 40, 127)


# ------------------------------------------------------------------ in the app

class Port:
    def __init__(self):
        self.got = []

    def send(self, msg):
        self.got.append(msg)


@pytest.fixture
def hx(running):
    app, url, root = running
    port = Port()
    app.midi_outputs = MidiOutputs(["HX Stomp"], app.midi_out_monitor, lister=lambda: ["HX Stomp"], opener=lambda n: port)
    return app, port


def _hit(app, note=38, vel=110):
    app.router.handle_mido(mido.Message("note_on", channel=9, note=note, velocity=vel), "TD-25")
    app.router.handle_mido(mido.Message("note_off", channel=9, note=note, velocity=0), "TD-25")


def test_flash_and_send_midi_both_fire_with_pass_velocity(hx):
    app, port = hx
    app.engine.set_drum(True)
    msgs = [{"type": "note", "port": "HX Stomp", "channel": 1, "number": 38, "value": "pass"},
            {"type": "cc", "port": "HX Stomp", "channel": 1, "number": 40, "value": 127},
            {"type": "pc", "port": "HX Stomp", "channel": 2, "number": 3}]
    app.set_input_does("snare", [{"id": "flash", "params": {"fixtures": ["bar_1"]}},
                                 {"id": "send_midi", "params": {"messages": msgs}}])
    app.engine.flashes.clear()
    _hit(app, vel=110)
    _hit(app, vel=40)
    assert "bar_1" in app.engine.flashes  # the bars still flash
    got = [(m.type, getattr(m, "velocity", getattr(m, "value", None))) for m in port.got]
    assert got[:5] == [("note_on", 110), ("control_change", 127), ("program_change", None), ("note_off", 0),
                       ("control_change", 0)]
    assert got[5] == ("note_on", 40)  # a soft hit arrives softer
    out = app.midi_out_monitor.since(0)
    assert any(e.result == "from Snare" for e in out)  # monitor_midi direction=out: from <input>
    app.set_gig_lock(True)
    _hit(app, vel=90)  # sends work under gig lock
    assert ("note_on", 90) in [(m.type, getattr(m, "velocity", None)) for m in port.got]
    with pytest.raises(Exception, match="gig lock"):
        app.set_input_does("snare", [])


def test_unplugged_port_says_so_and_lighting_still_happens(running):
    app, url, root = running
    app.engine.set_drum(True)
    app.set_input_does("snare", [{"id": "flash", "params": {"fixtures": ["bar_1"]}},
                                 {"id": "send_midi", "params": {"messages": [{"type": "pc", "port": "Nope", "number": 1}]}}])
    app.engine.flashes.clear()
    app.router.handle_mido(mido.Message("note_on", channel=9, note=38, velocity=100), "TD-25")
    assert "bar_1" in app.engine.flashes
    line = app.monitor.since(0)[-1]
    assert "send MIDI" in line.result and ("Nope" in line.result or "no MIDI outputs" in line.result)
