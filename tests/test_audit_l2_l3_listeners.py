"""Audit L2 + L3: one bad listener, node message or MIDI action never takes the rest of the batch with it."""

from dmx_suite.midi.inputs import FakeMidiIn
from dmx_suite.midi.map import parse_map
from dmx_suite.midi.monitor import MidiMonitor
from dmx_suite.midi.router import MidiRouter
from dmx_suite.node import protocol as p
from dmx_suite.node.health import HealthTracker
from dmx_suite.node.link import NodeLink

MAC = bytes.fromhex("F412FA00A001")


class Wire:
    def __init__(self, data: bytes) -> None:
        self.data = data

    def write(self, data: bytes) -> None:
        pass

    def read(self) -> bytes:
        data, self.data = self.data, b""
        return data

    def close(self) -> None:
        pass


def link_with(data: bytes) -> NodeLink:
    return NodeLink(Wire(data), HealthTracker())


def test_a_listener_that_raises_does_not_lose_the_other_messages():
    link = link_with(p.midi_msg(MAC, b"\x99\x26\x64") + p.midi_msg(MAC, b"\x99\x24\x64"))
    got: list[bytes] = []

    def bad(m):
        raise RuntimeError("listener bug")

    link.on_message.append(bad)
    link.on_message.append(lambda m: got.append(m.data))
    msgs = link.poll()  # used to raise out of poll() at the first message
    assert len(msgs) == 2
    assert got == [b"\x99\x26\x64", b"\x99\x24\x64"]


def test_a_status_with_a_mode_this_app_does_not_know_is_a_decode_error_not_a_crash():
    live = p.Status(1000, 5, 40.0, 0, 0, p.Mode.LIVE, 2, 0, 1)
    raw = bytearray(live.pack())
    other = p.Status(1000, 5, 40.0, 0, 0, p.Mode.BLACKOUT, 2, 0, 1).pack()
    at = next(i for i in range(len(raw)) if raw[i] != other[i])  # the mode byte
    raw[at] = 200  # newer firmware, a mode added later
    link = link_with(p.encode(p.MsgType.STATUS, bytes(raw)) + p.status_msg(live))
    msgs = link.poll()  # used to raise ValueError out of poll(), dropping the whole read
    assert [type(m).__name__ for m in msgs] == ["Status"]  # the bad one is counted, the next still arrives
    assert link.stats.decode_errors == 1


def test_a_midi_action_that_raises_is_logged_and_the_other_actions_still_run(engine, caplog):
    router = MidiRouter(engine, parse_map({"mappings": [
        {"type": "program_change", "channel": 1, "number": 0, "action": "master_toggle"},
    ]}), MidiMonitor())
    midi = FakeMidiIn(router.handle_mido)

    def boom():
        raise RuntimeError("no such light")

    engine.toggle_master = boom
    result = midi.program(0)  # used to raise into the MIDI port's thread, with no monitor row
    assert result == "master_toggle failed: no such light"
    assert "MIDI action master_toggle failed" in caplog.text
    assert router.monitor.query(1)[0].result == result


def test_a_node_midi_out_port_belongs_to_its_link_and_goes_with_it():
    """Audit L5: no table that outlives the link."""
    import gc
    import weakref

    from dmx_suite.node import midi_bridge

    link = link_with(b"")
    link.node_fw = midi_bridge.MIN_FW
    port = midi_bridge.node_out(link)
    assert port is not None and midi_bridge.node_out(link) is port and port.link is link
    other = link_with(b"")
    other.node_fw = midi_bridge.MIN_FW
    assert midi_bridge.node_out(other).link is other
    gone = weakref.ref(link)
    del link, port
    gc.collect()
    assert gone() is None
