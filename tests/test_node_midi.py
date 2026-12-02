"""MIDI from the 0.05 MIDI nodes (firmware 0.3): MSG_MIDI and the bridge into the MIDI router."""

import pytest

from dmx_suite.node import midi_bridge
from dmx_suite.node import protocol as p
from dmx_suite.node.link import NodeLink

MAC = bytes(range(0xA0, 0xA6))


class Feed:
    """A transport that hands over some bytes once."""

    def __init__(self, data: bytes) -> None:
        self.data = data

    def write(self, data: bytes) -> None:
        pass

    def read(self) -> bytes:
        data, self.data = self.data, b""
        return data

    def close(self) -> None:
        pass


def test_midi_message_round_trip():
    data = bytes([0x99, 36, 100])
    pkt = p.Parser().feed(p.midi_msg(MAC, data))[0]
    m = p.decode(pkt)
    assert isinstance(m, p.Midi) and m.mac == MAC and m.data == data


def test_bad_midi_lengths_are_refused():
    with pytest.raises(p.ProtocolError):
        p.decode(p.Packet(p.MsgType.MIDI, MAC))  # no MIDI bytes
    with pytest.raises(p.ProtocolError):
        p.decode(p.Packet(p.MsgType.MIDI, MAC + bytes(p.MIDI_MAX + 1)))
    with pytest.raises(ValueError):
        p.midi_msg(MAC, b"")


def test_bridge_hands_messages_to_the_router():
    link = NodeLink(Feed(p.midi_msg(MAC, bytes([0x99, 36, 100, 0xC0, 5]))))
    got = []
    midi_bridge.attach(link, lambda msg, port: got.append((msg, port)))
    link.poll()
    assert [m.type for m, _ in got] == ["note_on", "program_change"]
    note, pc = got[0][0], got[1][0]
    assert (note.channel, note.note, note.velocity) == (9, 36, 100)
    assert (pc.channel, pc.program) == (0, 5)
    assert {port for _, port in got} == {"0.05 MIDI A4:A5"}  # unnamed: the end of its MAC


def test_bridge_port_uses_the_node_name():
    hb = p.Heartbeat(MAC, p.NodeType.MIDI, (0, 3, 0), 10, -50, None, 0, None, "Pedals")
    link = NodeLink(Feed(p.heartbeat_msg(hb) + p.midi_msg(MAC, bytes([0xB0, 7, 127]))))
    got = []
    midi_bridge.attach(link, lambda msg, port: got.append((msg, port)))
    link.poll()
    assert [(m.type, port) for m, port in got] == [("control_change", "0.05 MIDI Pedals")]


def test_a_handler_error_does_not_stop_the_link():
    link = NodeLink(Feed(p.midi_msg(MAC, bytes([0x99, 36, 100]))))

    def boom(msg, port):
        raise RuntimeError("no")

    midi_bridge.attach(link, boom)
    assert len(link.poll()) == 1
