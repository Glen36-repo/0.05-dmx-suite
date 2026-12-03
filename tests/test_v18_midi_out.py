# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v18 Part A: MIDI out through the nodes. Firmware 0.4 / protocol v1.2 on the laptop side: MIDI_SEND, a MIDI node's
heartbeat tail (DIN OUT source + counters), the "0.05 MIDI Out" port, DIN OUT source per MIDI node (rig, node,
node_health), dropped sends and their one alert, the simulated MIDI nodes playing by source."""

import mido
import pytest
import yaml
from test_node_app import make, pump  # noqa: F401 - pytest fixture

from dmx_suite.busk_midi import MidiPart
from dmx_suite.midi import outputs
from dmx_suite.midi.outputs import MidiOutputs
from dmx_suite.node import midi_bridge
from dmx_suite.node import protocol as p
from dmx_suite.node.link import NodeLink
from dmx_suite.node.sim import SimMidiNode, SimNode, SimTransport

HX = bytes.fromhex("F412FA00B001")
FCB = bytes.fromhex("F412FA00B002")
OFF = bytes.fromhex("F412FA00B003")
LAP = bytes.fromhex("F412FA00B004")


def _rig():
    node = SimNode()
    node.midi_nodes = [SimMidiNode(HX, "HX"), SimMidiNode(FCB, "FCB", din_out=p.DinOut.NODES),
                       SimMidiNode(OFF, "Spare", din_out=p.DinOut.OFF), SimMidiNode(LAP, "Keys", din_out=p.DinOut.LAPTOP)]
    link = NodeLink(SimTransport(node))
    link.poll()  # heartbeats: every MIDI node online with its source
    return node, link


def test_heartbeat_tail_and_old_heartbeats():
    hb = p.Heartbeat(HX, p.NodeType.MIDI, (0, 4, 0), 1, -50, None, None, None, "HX", p.DinOut.NODES, 70000 & 0xFFFF, 3)
    assert len(hb.pack()) == p.HEARTBEAT_SIZE + 5 and p.Heartbeat.unpack(hb.pack()) == hb
    old = p.Heartbeat(HX, p.NodeType.MIDI, (0, 3, 0), 1, -50, None, None, None, "HX")
    assert len(old.pack()) == p.HEARTBEAT_SIZE and p.Heartbeat.unpack(old.pack()).din_out is None  # 0.3 still read
    with pytest.raises(p.ProtocolError):
        p.Heartbeat.unpack(hb.pack() + b"x")
    with pytest.raises(ValueError):
        p.midi_send_msg(b"")


def test_played_by_laptop_and_both_once_and_never_back_in():
    node, link = _rig()
    port = midi_bridge.node_out(link)
    assert port is not None and sorted(port.players()) == sorted([p.mac_str(HX), p.mac_str(LAP)])
    heard = []
    midi_bridge.attach(link, lambda msg, prt: heard.append(prt))
    port.send(mido.Message("control_change", channel=0, control=40, value=127))
    played = {m.name: m.played for m in node.midi_nodes}
    assert played == {"HX": [bytes([0xB0, 40, 127])], "FCB": [], "Spare": [], "Keys": [bytes([0xB0, 40, 127])]}  # 3 repeats, once
    link.poll()
    assert heard == []  # laptop MIDI never comes back as MIDI in
    node.midi_in(node.midi_nodes[1], bytes([0xC0, 3]))  # the FCB's own DIN IN: thru to Nodes / Both, up to the laptop
    link.poll()
    assert node.midi_nodes[0].played[-1] == bytes([0xC0, 3]) and node.midi_nodes[3].played == [bytes([0xB0, 40, 127])]
    assert heard == ["0.05 MIDI FCB"]


def test_no_player_drops_and_counts():
    node, link = _rig()
    for m in node.midi_nodes:
        m.din_out = p.DinOut.NODES
    node._next_hb_ms = 0
    link.poll()
    port = midi_bridge.node_out(link)
    port.send(mido.Message("note_on", channel=0, note=60, velocity=100))
    assert port.dropped == 1 and port.undelivered and all(not m.played or m.played[-1] != b"\x90\x3c\x64"
                                                          for m in node.midi_nodes)


def test_not_offered_by_an_old_node():
    node, link = _rig()
    link.node_fw = (0, 3, 0)
    assert midi_bridge.node_out(link) is None


def _app_with_midi_nodes(make, *srcs):
    """Two MIDI nodes (HX, FCB) with the rig's DIN OUT sources `srcs` (set as Setup does: rig + node)."""
    app, drv, node = make()
    node.midi_nodes = [SimMidiNode(HX, "HX"), SimMidiNode(FCB, "FCB")]
    node._next_hb_ms = 0
    assert pump(app, lambda: sum(1 for n in app.nodes() if n.get("type") == "MIDI") == 2)
    for mac, src in zip((HX, FCB), srcs, strict=True):
        if src != p.DinOut.BOTH:
            app.set_din_out(p.mac_str(mac), src.name.lower())
    assert [m.din_out for m in node.midi_nodes] == list(srcs)
    node._next_hb_ms = 0
    assert pump(app, lambda: [n.get("din_out") for n in app.nodes() if n.get("type") == "MIDI"]
                == [s.name.lower() for s in srcs])
    app.midi_outputs = MidiOutputs([midi_bridge.OUT_PORT], app.midi_out_monitor)
    return app, drv, node


def test_override_part_on_the_node_port_sends_one_frame(make):
    app, drv, node = _app_with_midi_nodes(make, p.DinOut.BOTH, p.DinOut.NODES)
    writes = []
    orig = drv.link.t.write
    drv.link.t.write = lambda data: (writes.append(bytes(data)), orig(data))[1]
    warn = app._send_midi([(MidiPart("cc", "0.05 MIDI Out", 1, 40, 127), "control_change", 127)], "override hx")
    assert warn == []
    frames = [w for w in writes if w[1] == p.MsgType.MIDI_SEND]
    assert frames == [p.midi_send_msg(bytes([0xB0, 40, 127]))]
    assert node.midi_nodes[0].played == [bytes([0xB0, 40, 127])] and node.midi_nodes[1].played == []
    line = app.midi_out_monitor.since(0)[-1]
    assert line.port == "0.05 MIDI Out" and line.direction == "out"


def test_no_player_one_alert(make):
    app, drv, node = _app_with_midi_nodes(make, p.DinOut.NODES, p.DinOut.OFF)
    for _ in range(5):
        app._send_midi([(MidiPart("note", "0.05 MIDI Out", 1, 60, 100), "note_on", 100)], "test")
    port = outputs.VIRTUAL[midi_bridge.OUT_PORT]()
    assert port.dropped == 5
    rows = [d for d in app.devices() if d.get("kind") == "midi_out"]
    assert len(rows) == 1 and rows[0]["state"] == "warn" and "No MIDI node is playing laptop MIDI" in rows[0]["detail"]


def test_din_out_round_trip(make, tmp_path):
    app, drv, node = _app_with_midi_nodes(make, p.DinOut.BOTH, p.DinOut.BOTH)
    app.set_device(f"node:{p.mac_str(FCB)}", din_out="nodes")
    rig = yaml.safe_load((app.files.root / "rigs" / f"{app.names[0]}.yaml").read_text())
    assert next(n for n in rig["nodes"] if n["mac"].upper() == p.mac_str(FCB))["din_out"] == "nodes"
    assert app.engine.rig.node_din[p.mac_str(FCB)] == "nodes"
    assert node.midi_nodes[1].din_out == p.DinOut.NODES  # sent in ASSIGN's universe byte
    node._next_hb_ms = 0
    assert pump(app, lambda: next(n for n in app.nodes() if n["mac"] == p.mac_str(FCB))["din_out"] == "nodes")
    row = next(n for n in app.nodes() if n["mac"] == p.mac_str(FCB))
    assert row["rig_din_out"] == "nodes" and row["midi_out_sent"] == 0 and row["midi_out_dropped"] == 0
    with pytest.raises(ValueError, match="DIN OUT is"):
        app.set_din_out(p.mac_str(FCB), "sideways")
    node.midi_nodes[1].din_out = p.DinOut.BOTH  # e.g. the node was reflashed: its next heartbeat gets the rig's back
    app._din_sync_at.clear()
    node._next_hb_ms = 0
    assert pump(app, lambda: node.midi_nodes[1].din_out == p.DinOut.NODES)
    app.set_gig_lock(True)
    with pytest.raises(Exception, match="gig lock"):
        app.set_din_out(p.mac_str(FCB), "off")


def test_radio_node_on_usb_is_not_a_new_interface(make):
    """A MIDI node plugged into the laptop by USB is already in the rig by radio: no "assign it?" prompt."""
    app, drv, node = _app_with_midi_nodes(make, p.DinOut.BOTH, p.DinOut.BOTH)

    def serial(mac):
        return {"id": f"usb:303a:1001:{mac}", "kind": "serial", "port": "COM11", "name": "USB Serial Device (COM11)",
                "serial_number": mac, "vid_pid": "303a:1001", "driver": "node", "stable": True}

    class Reg:
        rows = [serial(p.mac_str(FCB)), serial("AA:BB:CC:DD:EE:FF")]

        def all(self):
            return list(self.rows)

        def get(self, dev_id):
            return next((r for r in self.rows if r["id"] == dev_id), None)

    app.registry = Reg()
    v = app.devices_view()
    assert v["new"] == []  # v19 (Glen, answer 4): an ESP32 board that doesn't answer as a 0.05 node is left alone
    row = next(d for d in v["node_ports"] if d["serial_number"] == p.mac_str(FCB))
    assert row["radio_node"] == {"mac": p.mac_str(FCB), "name": "FCB", "type": "MIDI"} and row["use"] is None
    assert next(d for d in v["node_ports"] if d["serial_number"] == "AA:BB:CC:DD:EE:FF")["radio_node"] is None
    assert not v["devices"] and sum(1 for t in app.devices() if t["kind"] == "device_new") == 0
