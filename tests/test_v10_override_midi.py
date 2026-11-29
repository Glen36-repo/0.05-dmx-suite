"""v10 item 12: Override buttons and faders send MIDI (panels.yaml `midi:`, `midi` widget type, loop guard)."""

import shutil
from pathlib import Path

import mido
import pytest
import yaml

from dmx_suite.app import App
from dmx_suite.busk import parse_panels
from dmx_suite.busk_midi import EchoGuard, FaderLimiter, MidiPart, fader_value, off_messages, on_messages, parse_midi
from dmx_suite.fixtures import ConfigError
from dmx_suite.midi.map import Mapping
from dmx_suite.midi.outputs import MidiOutputs
from dmx_suite.output import LogDriver
from dmx_suite.showfiles import check_all, load_show
from dmx_suite.store import LockedError

from conftest import Clock

SHOWS = Path(__file__).resolve().parents[1] / "shows"

PANELS = {"panels": {"band": {"name": "Band", "release_fade_s": 0.0, "widgets": [
    {"id": "intro", "type": "midi", "label": "Intro", "midi": [
        {"type": "pc", "port": "Mixer", "channel": 1, "number": 5},
        {"type": "note", "port": "Sampler", "channel": 10, "number": 36, "value": 110},
        {"type": "cc", "port": "Mixer", "channel": 2, "number": 20, "value": 100, "off": 3}]},
    {"id": "loop", "type": "midi", "label": "Loop", "mode": "latch", "midi": [
        {"type": "note", "port": "Sampler", "channel": 1, "number": 40},
        {"type": "pc", "port": "Mixer", "channel": 1, "number": 9}]},
    {"id": "red", "type": "colour", "label": "Red", "fixtures": ["bars"], "colour": "red",
     "midi": {"type": "cc", "port": "Mixer", "channel": 1, "number": 30, "value": 127, "off": None}},
    {"id": "hit", "type": "flash", "label": "Hit", "fixtures": ["bars"], "colour": "white",
     "midi": {"type": "note", "port": "Sampler", "channel": 1, "number": 50}},
    {"id": "gm", "type": "fader", "label": "Grand", "target": "grand",
     "midi": {"type": "cc", "port": "Mixer", "channel": 1, "number": 7, "min": 20, "max": 120}},
    {"id": "plain", "type": "flash", "label": "Plain", "fixtures": ["bars"], "colour": "blue"},
]}}}


class FakeOut:
    def __init__(self, log, name):
        self.log, self.name = log, name

    def send(self, msg):
        self.log.append((self.name, msg))


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "shows"
    shutil.copytree(SHOWS, r, ignore=shutil.ignore_patterns(".backups", ".state.json", ".giglock"))
    (r / "panels.yaml").write_text(yaml.safe_dump({"version": 3, **PANELS}), encoding="utf-8")
    return r


def wire(app, plugged=("X32 Port", "SP-404 MIDI")):
    """Two MIDI outputs set up in Setup (aliases Mixer, Sampler); `plugged` = the ports that are there."""
    sent = []
    app.engine.rig.midi_outputs = [{"device": "midi-out:X32", "alias": "Mixer"},
                                   {"device": "midi-out:SP-404", "alias": "Sampler"}]
    app.midi_outputs = MidiOutputs(["X32", "SP-404"], app.midi_out_monitor, lister=lambda: list(plugged),
                                   opener=lambda n: FakeOut(sent, n))
    return sent


@pytest.fixture
def app(root):
    clock = Clock()
    a = App(load_show(root, "full"), [LogDriver()], clock=clock)
    a.engine.tick()
    a._fader_midi.clock = clock  # the fader limiter on the test clock, trailing sends by hand
    a._fader_midi.timer = lambda delay, fn: None
    a.clock = clock
    return a


def msgs(sent):
    out = []
    for port, m in sent:
        if m.type == "program_change":
            out.append((port, m.type, m.channel + 1, m.program))
        elif m.type == "control_change":
            out.append((port, m.type, m.channel + 1, m.control, m.value))
        else:
            out.append((port, m.type, m.channel + 1, m.note, m.velocity))
    return out


def bars_red(app):
    fx = app.engine.rig.patch.fixtures["bar_1"]
    frame = app.engine.frames[fx.universe]
    return [frame[fx.slot(c)] for c in fx.type.channels if c.role == "red"]


# --------------------------------------------------------------------------- parse / validate


def test_parse_and_check(root):
    sf = load_show(root, "full")
    p = sf.panels["band"]
    intro = p.widget("intro")
    assert intro.type == "midi" and intro.mode == "held" and [m.type for m in intro.midi] == ["pc", "note", "cc"]
    assert intro.midi[1] == MidiPart("note", "Sampler", 10, 36, 110, 0, 0, 127)
    assert p.widget("loop").mode == "latch" and p.widget("loop").latching
    assert p.widget("red").midi[0].off is None and p.widget("red").latching
    assert p.widget("gm").midi[0].min == 20 and p.widget("plain").midi == []
    assert [x for x in check_all(root) if not x.startswith("warning")] == []


def test_defaults():
    note, cc = parse_midi([{"type": "note", "port": "S"}, {"type": "cc", "port": "M", "number": 7}], "w")
    assert (note.channel, note.number, note.value) == (1, 0, 100)
    assert (cc.value, cc.off, cc.min, cc.max) == (127, 0, 0, 127)
    assert parse_midi({"type": "cc", "port": "M", "off": "none"}, "w")[0].off is None
    assert parse_midi(None, "w") == []


@pytest.mark.parametrize("bad, msg", [
    ({"type": "sysex", "port": "M"}, "type must be note, cc or pc"),
    ({"type": "note"}, "port must name a MIDI output"),
    ({"type": "note", "port": "M", "channel": 0}, "channel must be a whole number 1-16"),
    ({"type": "note", "port": "M", "channel": 17}, "channel must be a whole number 1-16"),
    ({"type": "cc", "port": "M", "number": 128}, "number must be a whole number 0-127"),
    ({"type": "cc", "port": "M", "value": "loud"}, "value must be a whole number 0-127"),
    ({"type": "pc", "port": "M", "value": 3}, "unknown keys \\['value'\\] for a pc"),
    ({"type": "note", "port": "M", "off": 0}, "unknown keys \\['off'\\]"),
    ("note 36", "needs type, port, channel and number"),
])
def test_validation_messages(bad, msg):
    with pytest.raises(ConfigError, match=msg):
        parse_midi(bad, "panel band widget 1")


def test_widget_validation(root):
    sf = load_show(root, "full")

    def parse(w):
        return parse_panels({"panels": {"p": {"widgets": [w]}}}, sf.patch, sf.palettes, sf.scenes, sf.shows)

    with pytest.raises(ConfigError, match="panel p widget 1: a midi button needs a midi: message"):
        parse({"id": "m", "type": "midi"})
    with pytest.raises(ConfigError, match="mode must be held or latch"):
        parse({"id": "m", "type": "midi", "mode": "flash", "midi": {"type": "pc", "port": "M"}})
    with pytest.raises(ConfigError, match="panel p widget 1 midi: a fader sends a cc"):
        parse({"id": "f", "type": "fader", "target": "grand", "midi": {"type": "note", "port": "M"}})
    with pytest.raises(ConfigError, match="unknown keys \\['off'\\] for a fader cc"):
        parse({"id": "f", "type": "fader", "target": "grand", "midi": {"type": "cc", "port": "M", "off": 0}})
    with pytest.raises(ConfigError, match="midi 2: channel"):
        parse({"id": "m", "type": "midi", "midi": [{"type": "pc", "port": "M"}, {"type": "pc", "port": "M", "channel": 99}]})


def test_store_rejects_bad_midi_block(app):
    data = yaml.safe_load(yaml.safe_dump(PANELS))
    data["panels"]["band"]["widgets"][0]["midi"][0]["channel"] = 20
    with pytest.raises(Exception, match="channel must be a whole number 1-16"):
        app.store.put("panels", "", data)


def test_old_panels_file_unchanged(root):
    """Panels without midi: load as before (the format only gained an optional key)."""
    from dmx_suite.versions import FORMAT

    old = {"version": 3, "panels": {"p": {"widgets": [{"id": "r", "type": "colour", "fixtures": ["bars"], "colour": "red"}]}}}
    (root / "panels.yaml").write_text(yaml.safe_dump(old), encoding="utf-8")
    sf = load_show(root, "full")
    assert sf.panels["p"].widget("r").midi == [] and FORMAT >= 9


# --------------------------------------------------------------------------- what gets sent


def test_message_semantics():
    parts = parse_midi([{"type": "note", "port": "S", "number": 36, "value": 90},
                        {"type": "cc", "port": "M", "number": 1, "value": 100, "off": 5},
                        {"type": "cc", "port": "M", "number": 2, "off": None},
                        {"type": "pc", "port": "M", "number": 4}], "w")
    assert [(k, v) for _, k, v in on_messages(parts)] == [("note_on", 90), ("control_change", 100),
                                                          ("control_change", 127), ("program_change", 0)]
    assert [(p.number, k, v) for p, k, v in off_messages(parts)] == [(36, "note_off", 0), (1, "control_change", 5)]
    f = MidiPart("cc", "M", 1, 7, min=20, max=120)
    assert [fader_value(f, x) for x in (0, 0.5, 1, 2)] == [20, 70, 120, 120]
    assert fader_value(MidiPart("cc", "M", 1, 7), 0.5) == 64
    assert fader_value(MidiPart("cc", "M", 1, 7, min=127, max=0), 1.0) == 0  # upside down


def test_midi_button_press_and_let_go_in_order(app):
    sent = wire(app)
    assert app.busk("band", "intro", True) == "Intro on"
    assert msgs(sent) == [("X32 Port", "program_change", 1, 5), ("SP-404 MIDI", "note_on", 10, 36, 110),
                          ("X32 Port", "control_change", 2, 20, 100)]
    sent.clear()
    app.busk("band", "intro", False)
    assert msgs(sent) == [("SP-404 MIDI", "note_off", 10, 36, 0), ("X32 Port", "control_change", 2, 20, 3)]  # no PC
    out = app.monitor_midi("out", 20)
    assert len(out) == 5 and all(r["direction"] == "out" for r in out) and out[0]["result"] == "Override Intro"


def test_midi_latch(app):
    sent = wire(app)
    app.busk("band", "loop", True)
    assert msgs(sent) == [("SP-404 MIDI", "note_on", 1, 40, 100), ("X32 Port", "program_change", 1, 9)]
    assert "band/loop" in app._busk_state()["held"]
    sent.clear()
    app.busk("band", "loop", False)  # let go of a latch: nothing
    assert sent == []
    app.busk("band", "loop", True)  # released: off values only (never a PC)
    assert msgs(sent) == [("SP-404 MIDI", "note_off", 1, 40, 0)]
    assert "band/loop" not in app._busk_state()["held"]
    sent.clear()
    app.busk("band", "loop", True)
    sent.clear()
    app.release_all()  # Release all lets latched midi buttons go
    assert msgs(sent) == [("SP-404 MIDI", "note_off", 1, 40, 0)] and app._busk_state()["held"] == []


def test_colour_latch_sends_on_then_off_or_none(app):
    sent = wire(app)
    app.busk("band", "red", True)
    app.engine.tick()
    assert set(bars_red(app)) == {255}
    assert msgs(sent) == [("X32 Port", "control_change", 1, 30, 127)]
    app.busk("band", "red", False)
    app.busk("band", "red", True)  # latched off; off: none -> nothing sent
    assert len(sent) == 1


def test_flash_widget_note_on_off(app):
    sent = wire(app)
    app.busk("band", "hit", True)
    app.busk("band", "hit", False)
    assert [m[1] for m in msgs(sent)] == ["note_on", "note_off"]


def test_fader_scaled_and_rate_limited(app):
    sent = wire(app)
    clock = app.clock
    app.busk("band", "gm", True, 0.5)
    assert msgs(sent) == [("X32 Port", "control_change", 1, 7, 70)]
    assert app.engine.masters.grand.target == pytest.approx(0.5)
    clock.t += 0.01
    app.busk("band", "gm", True, 0.6)  # within 40 ms: held back
    clock.t += 0.01
    app.busk("band", "gm", True, 1.0)
    assert len(sent) == 1 and app.engine.masters.grand.target == pytest.approx(1.0)  # lighting isn't held back
    app._fader_midi.flush()  # the trailing send: the last value lands
    assert msgs(sent)[-1] == ("X32 Port", "control_change", 1, 7, 120) and len(sent) == 2
    clock.t += 0.1
    app.busk("band", "gm", True, 1.0)  # same value again: not resent
    assert len(sent) == 2
    clock.t += 0.1
    app.busk("band", "gm", True, 0.0)
    assert msgs(sent)[-1][-1] == 20


def test_fader_limiter_unit():
    t = [0.0]
    armed, out = [], []
    lim = FaderLimiter(lambda k, p, lv: out.append(lv), 0.04, lambda: t[0], lambda d, fn: armed.append((d, fn)))
    assert lim.move("a", [], 0.1) is True
    t[0] = 0.01
    assert lim.move("a", [], 0.2) is False and lim.move("a", [], 0.3) is False
    assert len(armed) == 1 and armed[0][0] == pytest.approx(0.03)
    armed[0][1]()
    assert out == [0.1, 0.3]
    assert lim.move("b", [], 0.5) is True  # each widget on its own clock


def test_unplugged_port_warns_lighting_still_applies(app):
    sent = wire(app, plugged=("X32 Port",))  # the sampler isn't plugged in
    r = app.busk("band", "hit", True)
    app.engine.tick()
    assert "isn't plugged in" in r and "Sampler" in app.busk_warning
    assert set(bars_red(app)) == {255} and sent == []  # white hit: lighting on
    r = app.busk("band", "intro", True)  # the plugged-in port still gets its messages
    assert [m[1] for m in msgs(sent)] == ["program_change", "control_change"] and "Sampler" in r
    app.busk("band", "plain", True)
    assert app.busk_warning == ""


def test_no_midi_outputs_at_all(app):
    r = app.busk("band", "red", True)
    app.engine.tick()
    assert "no MIDI outputs are set up" in r and set(bars_red(app)) == {255}


def test_ports_list_and_test_button(app):
    sent = wire(app, plugged=("X32 Port",))
    assert app.midi_out_ports() == [{"alias": "Mixer", "name": "X32", "connected": True},
                                    {"alias": "Sampler", "name": "SP-404", "connected": False}]
    assert app.monitor_status()["midi_out_ports"][1]["connected"] is False
    assert app.midi_test({"type": "pc", "port": "Mixer", "channel": 3, "number": 12}) == "X32 Port"
    assert msgs(sent) == [("X32 Port", "program_change", 3, 12)]
    assert app.midi_test({"type": "cc", "port": "Mixer", "number": 7, "min": 0, "max": 99}, fader=True)
    assert msgs(sent)[-1] == ("X32 Port", "control_change", 1, 7, 99)
    with pytest.raises(ValueError, match="isn't plugged in"):
        app.midi_test({"type": "note", "port": "Sampler", "number": 36})
    with pytest.raises(ConfigError, match="channel"):
        app.midi_test({"type": "note", "port": "Mixer", "channel": 0})


# --------------------------------------------------------------------------- loop guard


def test_loop_guard_own_sends_never_retrigger(app):
    """MIDI in -> Override -> MIDI out on a looped port: the echo coming back is ignored, not routed."""
    sent = []
    app.engine.rig.midi_outputs = [{"device": "midi-out:loopMIDI", "alias": "Sampler"}]
    app.midi_outputs = MidiOutputs(["loopMIDI"], app.midi_out_monitor, lister=lambda: ["loopMIDI Port 1"],
                                   opener=lambda n: FakeOut(sent, n))
    app.router.map.add(Mapping("note", 1, 50, "busk", {"panel": "band", "widget": "hit"}))
    calls = []
    real = app.busk
    app.router.busk = lambda *a: calls.append(a) or real(*a)
    app.router.handle_mido(mido.Message("note_on", channel=0, note=50, velocity=100), "loopMIDI Port 0")
    assert len(calls) == 1 and msgs(sent) == [("loopMIDI Port 1", "note_on", 1, 50, 100)]
    # the send comes back in on the loop's input end
    r = app.router.handle_mido(sent[-1][1], "loopMIDI Port 0")
    assert r.startswith("ignored") and len(calls) == 1
    assert app.monitor_midi("in", 5)[-1]["result"].startswith("ignored: our own MIDI out")
    # a real press of the same note afterwards still works (the send was used up)
    app.router.handle_mido(mido.Message("note_on", channel=0, note=50, velocity=100), "loopMIDI Port 0")
    assert len(calls) == 2


def test_echo_guard_window_and_ports():
    t = [0.0]
    g = EchoGuard(0.25, lambda: t[0])
    g.sent("loopMIDI Port 1", "control_change", 1, 7, 64)
    assert not g.is_echo("loopMIDI Port 0", "control_change", 1, 7, 65)  # different value
    assert not g.is_echo("FCB1010", "control_change", 1, 7, 64)  # another port
    assert g.is_echo("loopMIDI Port 0", "control_change", 1, 7, 64)
    assert not g.is_echo("loopMIDI Port 0", "control_change", 1, 7, 64)  # used up
    g.sent("loopMIDI Port 1", "note_off", 2, 36, 0)
    assert g.is_echo("loopMIDI Port 0", "note", 2, 36, 0, pressed=False)  # a note off may come back as note on vel 0
    g.sent("X", "program_change", 1, 4, 0)
    t[0] = 0.3
    assert not g.is_echo("X", "program_change", 1, 4, 0)  # outside the window


# --------------------------------------------------------------------------- gig lock


def test_gig_lock_buttons_play_editing_locked(app):
    sent = wire(app)
    app.set_gig_lock(True)
    app.busk("band", "intro", True)
    assert len(sent) == 3
    with pytest.raises((LockedError, Exception), match="gig lock|locked"):
        app.store.put("panels", "", PANELS)
    with pytest.raises(Exception, match="gig lock"):
        app.midi_test({"type": "pc", "port": "Mixer", "number": 1})


def test_catalogue_counts_midi(app):
    w = {x["id"]: x for x in app.catalogue()["panels"]["band"]["widgets"]}
    assert w["intro"]["midi"] == 3 and w["plain"]["midi"] == 0 and w["loop"]["mode"] == "latch"


def test_api_override_returns_warning_and_test_endpoint(app):
    from dmx_suite.web.server import control

    wire(app, plugged=())
    r = control(app, "override", {"panel": "band", "widget": "hit", "down": True})
    assert "isn't plugged in" in r["warning"]
