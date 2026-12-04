# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v21 Part C: probing USB boards must not reset them. The port opens with DTR / RTS low; a MIDI node or receiver
the rig knows (USB serial number = its MAC) isn't opened; a port that didn't answer isn't tried again until it's
replugged."""

import sys
import time
import types

from test_v19_nodes import Reg, _port, _wait, running_log  # noqa: F401 - pytest fixture

from dmx_suite.node import finder


def test_serial_opens_with_dtr_rts_low(monkeypatch):
    seen = []

    class FakeSerial:
        def __init__(self, port=None, **kw):
            assert port is None  # not opened by the constructor
            self.port, self.dtr, self.rts, self.is_open = None, True, True, False

        def open(self):
            seen.append((self.port, self.dtr, self.rts))
            self.is_open = True

    monkeypatch.setitem(sys.modules, "serial", types.SimpleNamespace(Serial=FakeSerial))
    from dmx_suite.node.link import SerialTransport

    SerialTransport("COM7")
    assert seen == [("COM7", False, False)]


def test_known_midi_node_is_never_probed(running_log):
    app = running_log
    app.engine.rig.node_types = {"F4:12:FA:00:00:09": "midi", "F4:12:FA:00:00:01": "node"}
    assert finder.known_other({"serial_number": "F412FA000009"}, app.engine.rig.node_types)
    assert not finder.known_other({"serial_number": "F4:12:FA:00:00:01"}, app.engine.rig.node_types)
    opened = []
    app.open_node = lambda port: opened.append(port)
    app.registry = Reg([_port("COM5", "F4:12:FA:00:00:09")])
    app.start_node_finder()
    time.sleep(0.2)
    assert opened == []


def test_failed_probe_not_repeated_until_replugged(running_log, monkeypatch):
    app = running_log
    opened = []

    class Quiet:
        port = "COM8"

        class link:  # noqa: N801 - stands in for NodeLink
            node_mac = None
            _thread = object()

        def close(self):
            pass

    def open_node(port):
        opened.append(port)
        return Quiet()

    monkeypatch.setattr(finder, "probe", lambda drv, timeout=0: None)
    app.open_node = open_node
    d = _port("COM8", "AA:BB:CC:DD:EE:FF")
    app.registry = Reg([d])
    app._usb_changed(d, "added")
    assert _wait(lambda: d["id"] in app.probe_failed)
    app._usb_changed(d, "added")  # e.g. the registry's next scan: left alone
    time.sleep(0.1)
    assert opened == ["COM8"]
    app._usb_changed(d, "removed")
    app._usb_changed(d, "added")  # replugged: tried again
    assert _wait(lambda: opened == ["COM8", "COM8"])
