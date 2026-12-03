# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v19 Part A: our nodes need no setup. A 0.05 node on USB is an output by its MAC with no `outputs:` entry; boards
seen are remembered in the rig file with no assign step (gig lock defers the write); an unnamed board is online, not
"new"; a remembered board that goes missing alerts and Forget clears it; old `driver: node` rigs still work."""

import time

import pytest
import yaml
from test_node_app import make, pump  # noqa: F401 - pytest fixture

from dmx_suite.node import protocol as p
from dmx_suite.node.sim import SimMidiNode
from dmx_suite.output import NodeSerialDriver

HX = bytes.fromhex("F412FA00B001")


def _rig_nodes(app):
    return yaml.safe_load((app.files.root / "rigs" / f"{app.names[0]}.yaml").read_text()).get("nodes") or []


def test_seen_boards_are_remembered_with_no_assign(make):
    app, drv, node = make()
    assert pump(app, lambda: len(app.nodes()) >= 4)
    assert all(n["state"] in ("online", "weak") for n in app.nodes())  # unnamed receivers: never "new"
    app.flush_remembered()  # (the 1 s timer may already have written them)
    got = {n["mac"]: n for n in _rig_nodes(app)}
    assert len(got) == 4
    assert got[p.mac_str(node.mac)]["type"] == "node"
    assert sorted(n["type"] for n in got.values()) == ["node", "receiver", "receiver", "receiver"]
    assert all(n["remembered"] and not n["unsaved"] for n in app.nodes())
    assert app.flush_remembered() == 0  # once only


def test_gig_lock_defers_remembering(make):
    app, drv, node = make()
    assert pump(app, lambda: len(app.nodes()) >= 4)
    app.flush_remembered()
    app.set_gig_lock(True)
    node.midi_nodes = [SimMidiNode(HX, "HX")]
    node._next_hb_ms = 0
    assert pump(app, lambda: any(n["mac"] == p.mac_str(HX) for n in app.nodes()))
    time.sleep(1.2)  # the write would have happened by now
    row = next(n for n in app.nodes() if n["mac"] == p.mac_str(HX))
    assert row["unsaved"] and not row["remembered"]
    assert p.mac_str(HX) not in {n["mac"] for n in _rig_nodes(app)}
    app.set_gig_lock(False)  # written when the lock goes off
    assert {"mac": p.mac_str(HX), "name": "HX", "type": "midi"} in _rig_nodes(app)


def test_missing_alerts_and_forget_clears(make):
    app, drv, node = make()
    assert pump(app, lambda: len(app.nodes()) >= 4)
    app.flush_remembered()
    gone = node.receivers[0]
    gone.online = False
    rec = drv.link.health.nodes[p.mac_str(gone.mac)]
    rec.last_seen = time.monotonic() - 3600
    drv.link.health.tick()
    assert any(d["kind"] == "node" and p.mac_str(gone.mac) in d["detail"] for d in app.alert_devices())
    app.forget_node(p.mac_str(gone.mac))
    assert not any(d["kind"] == "node" and p.mac_str(gone.mac) in d["detail"] for d in app.alert_devices())
    assert p.mac_str(gone.mac) not in {n["mac"] for n in _rig_nodes(app)}
    gone.online = True  # heard again this session: it works but isn't remembered again
    node._next_hb_ms = 0
    assert pump(app, lambda: any(n["mac"] == p.mac_str(gone.mac) for n in app.nodes()))
    assert app.flush_remembered() == 0 and p.mac_str(gone.mac) not in {n["mac"] for n in _rig_nodes(app)}


@pytest.fixture
def running_log(tmp_path):
    import shutil

    from test_node_app import SHOWS

    from dmx_suite.app import App
    from dmx_suite.output import LogDriver
    from dmx_suite.showfiles import load_show

    root = tmp_path / "shows"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups", ".state.json", ".giglock"))
    app = App(load_show(root), [LogDriver()])
    yield app
    app.engine.stop()


class Reg:
    def __init__(self, rows):
        self.rows = rows
        self.on_change = []

    def all(self):
        return list(self.rows)

    def get(self, dev_id):
        return next((r for r in self.rows if r["id"] == dev_id), None)


def _port(port, mac="F4:12:FA:00:00:01"):
    return {"id": f"usb:303a:1001:{mac}", "kind": "serial", "port": port, "name": f"USB Serial Device ({port})",
            "serial_number": mac, "vid_pid": "303a:1001", "driver": "node", "stable": True}


def _wait(pred, s=5.0):
    end = time.monotonic() + s
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.02)
    return False


def test_node_on_usb_with_no_outputs_entry_sends(running_log):
    app = running_log
    sims = []

    def open_node(port):
        d = NodeSerialDriver("sim")
        sims.append(d)
        return d

    app.open_node = open_node
    app.registry = Reg([_port("COM7")])
    app.start_node_finder()
    assert _wait(lambda: len(app.found_nodes) == 1)
    node = sims[0].link.t.node
    before = node.frames_rx
    app.engine.output()
    assert node.frames_rx > before  # sending, with no `outputs:` entry
    assert app.devices_view()["new"] == []  # never "assign it?"
    app.registry.rows = []
    app._usb_changed(_port("COM7"), "removed")  # unplugged: no longer an output
    assert not app.found_nodes and not any(isinstance(d, NodeSerialDriver) for d in app.engine.drivers)


def test_a_board_that_does_not_answer_is_left_alone(running_log):
    app = running_log

    class Quiet:
        port = "COM8"
        closed = False

        class link:  # noqa: N801 - stands in for NodeLink
            node_mac = None
            _thread = object()

        def close(self):
            Quiet.closed = True

    app.open_node = lambda port: Quiet()
    app.registry = Reg([_port("COM8", "AA:BB:CC:DD:EE:FF")])
    from dmx_suite.node import finder

    finder.PROBE_S, old = 0.2, finder.PROBE_S
    try:
        app.start_node_finder()
        assert _wait(lambda: Quiet.closed)
    finally:
        finder.PROBE_S = old
    assert not app.found_nodes and app.devices_view()["new"] == []


def test_old_driver_node_rig_is_not_opened_twice(make):
    app, drv, node = make()
    app.engine.rig.outputs = [{"driver": "node", "port": "COM9"}]
    opened = []
    app.open_node = lambda port: opened.append(port)
    app.registry = Reg([_port("COM9")])
    app.start_node_finder()
    time.sleep(0.2)
    assert opened == []  # the rig's own node output: used as today


# ------------------------------------------------------------------ Part B: MIDI

def test_laptop_midi_out_switch(make):
    from dmx_suite.busk_midi import MidiPart
    from dmx_suite.midi.outputs import MidiOutputs
    from dmx_suite.node import midi_bridge

    app, drv, node = make()
    node.midi_nodes = [SimMidiNode(HX, "HX")]
    node._next_hb_ms = 0
    assert pump(app, lambda: any(n.get("type") == "MIDI" for n in app.nodes()))
    app.midi_outputs = MidiOutputs(app.midi_out_wanted(app.engine.rig), app.midi_out_monitor)
    assert midi_bridge.OUT_PORT in [x["name"] for x in app.midi_out_ports()]  # on: offered with no tick
    part = MidiPart("cc", "0.05 MIDI Out", 1, 40, 127)
    assert app._send_midi([(part, "control_change", 127)], "override") == []
    assert node.midi_nodes[0].played == [bytes([0xB0, 40, 127])]
    app.set_node_midi_out(False)
    assert app.engine.rig.node_midi_out is False
    assert midi_bridge.OUT_PORT not in [x["name"] for x in app.midi_out_ports()]  # not offered
    writes = []
    orig = drv.link.t.write
    drv.link.t.write = lambda data: (writes.append(bytes(data)), orig(data))[1]
    assert app._send_midi([(part, "control_change", 127)], "override") == []  # not a warning
    assert not [w for w in writes if w[1] == p.MsgType.MIDI_SEND]  # nothing sent
    assert "off in Setup" in app.midi_out_monitor.since(0)[-1].result
    assert not any(d.get("kind") == "midi_out" for d in app.devices())  # no alert
    node.midi_in(node.midi_nodes[0], bytes([0xBF, 99, 1]))  # MIDI in from the nodes still works (an unmapped CC)
    app.set_node_midi_out(True)
    assert app._send_midi([(part, "control_change", 127)], "override") == []
    assert node.midi_nodes[0].played[-1] == bytes([0xB0, 40, 127])


def test_rename_keeps_inputs_that_name_the_port(make):
    app, drv, node = make()
    node.midi_nodes = [SimMidiNode(HX, "Pedals")]
    node._next_hb_ms = 0
    assert pump(app, lambda: any(n.get("type") == "MIDI" for n in app.nodes()))
    app.store.put_input("pads", "pad_1", {"name": "Pad 1", "type": "note", "notes": [60]},
                        {"name": "Pads", "port": "0.05 MIDI Pedals", "channel": 10})
    app.assign_node(p.mac_str(HX), 0, "Floor")
    data = yaml.safe_load((app.files.root / "inputs.yaml").read_text())
    assert data["devices"]["pads"]["port"] == "0.05 MIDI Floor"
    assert node.midi_nodes[0].din_out == p.DinOut.BOTH  # renaming never touches DIN OUT


# ------------------------------------------------------------------ Part C: parallel running, Claude

def test_interface_and_node_on_one_universe_both_send(tmp_path):
    import shutil

    from test_node_app import SHOWS

    from dmx_suite.app import App
    from dmx_suite.output import LogDriver
    from dmx_suite.showfiles import load_show

    root = tmp_path / "shows"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups", ".state.json", ".giglock"))
    wired, radio = LogDriver(), NodeSerialDriver("sim")
    app = App(load_show(root), [wired, radio])
    try:
        node = radio.link.t.node
        before = node.frames_rx
        app.engine.output()
        assert node.frames_rx > before and wired.frames > 0  # neither blocks the other
        rows = [r for r in app.routing()["rows"] if r.get("output") is not None and r["universe"] == 0]
        assert {r["path"] for r in rows} == {"interface", "node"} and all(r["wired_backup"] for r in rows)
    finally:
        app.engine.stop()


def test_set_device_node_name_and_universe(make):
    app, drv, node = make()
    assert pump(app, lambda: len(app.nodes()) >= 4)
    rx = node.receivers[1]
    app.set_device(f"node:{p.mac_str(rx.mac)}", alias="Truss", universe=3)
    assert rx.name == "Truss" and rx.universe == 3
    v = app.devices_view()
    assert any(n["mac"] == p.mac_str(rx.mac) for n in v["nodes"]) and v["new"] == []


def test_mcp_has_the_node_tools():
    import asyncio

    import pytest as _pytest

    _pytest.importorskip("mcp")
    from dmx_suite.claude_tools import DmxTools
    from dmx_suite.mcp_server import build_server

    names = {t.name for t in asyncio.run(build_server(DmxTools(url="http://127.0.0.1:9", token="x")).list_tools())}
    assert {"forget_node", "set_node_midi_out", "set_device", "list_devices", "node_health"} <= names
