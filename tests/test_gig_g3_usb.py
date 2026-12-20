"""Gig fixes 19/12/2026 G3: USB drops (18/12: MAIN on COM3 and the Open DMX on COM4 dropped, MAIN back only on a
replug). USB arrive / remove logging, the start-up USB power check, DTR / RTS reset before "unplug and replug",
the node's reset reason, and crash logging (a thread that dies leaves a trace)."""

from __future__ import annotations

import logging
import threading
from types import SimpleNamespace

from test_v19_nodes import running_log  # noqa: F401 - fixture

# ---------------------------------------------------------------- 1 USB arrive / remove logged and kept


def test_usb_arrive_and_remove_are_logged_and_kept(running_log, caplog):  # noqa: F811
    from dmx_suite.devices import DeviceRegistry

    app = running_log
    ports = [SimpleNamespace(device="COM3", vid=0x303A, pid=0x1001, product="", description="USB Serial Device (COM3)",
                             manufacturer="Espressif", serial_number="F412FA000001", hwid="")]
    reg = DeviceRegistry(serial_scan=lambda: list(ports), midi_scan=lambda: ([], []))
    app.registry = reg
    caplog.set_level(logging.INFO, logger="dmx_suite.app")
    reg.on_change.append(app._usb_log)
    ports.clear()
    reg.scan()
    ports.append(SimpleNamespace(device="COM3", vid=0x303A, pid=0x1001, product="", description="USB Serial Device",
                                 manufacturer="Espressif", serial_number="F412FA000001", hwid=""))
    reg.scan()
    evs = [(e["event"], e["port"]) for e in app.usb_events]
    assert evs == [("remove", "COM3"), ("arrive", "COM3")]
    assert all(e["time"] > 0 and e["vid_pid"] == "303a:1001" for e in app.usb_events)
    assert "usb remove COM3 303a:1001" in caplog.text and "usb arrive COM3" in caplog.text
    assert app.snapshot()["usb_events"][-1]["event"] == "arrive"


def test_usb_events_keep_the_last_50(running_log):  # noqa: F811
    app = running_log
    for i in range(60):
        app._usb_log({"kind": "serial", "port": f"COM{i}", "id": str(i)}, "added")
    app._usb_log({"kind": "midi", "port": None, "id": "m"}, "added")  # MIDI ports aren't USB serial events
    assert len(app.usb_events) == 50 and app.usb_events[0]["port"] == "COM10"


def test_a_scan_that_raises_does_not_end_hot_plug(caplog):
    from dmx_suite.devices import DeviceRegistry

    calls = []

    def scan():
        calls.append(1)
        if len(calls) == 2:
            raise OSError("port vanished mid-listing")
        return []

    reg = DeviceRegistry(serial_scan=scan, midi_scan=lambda: ([], []), rescan_s=0.02)
    reg.start()
    try:
        import time

        end = time.monotonic() + 3
        while len(calls) < 4 and time.monotonic() < end:
            time.sleep(0.01)
    finally:
        reg.stop()
    assert len(calls) >= 4 and "device scan failed" in caplog.text


# ---------------------------------------------------------------- 2 start-up USB power check

ON = """Power Setting GUID: 48e6b7a6-50f5-4782-a5d4-53bb8f07e226  (USB selective suspend setting)
    Current AC Power Setting Index: 0x00000001
    Current DC Power Setting Index: 0x00000001
"""
OFF = ON.replace("0x00000001", "0x00000000")


class FakeProbe:
    platform = "win32"

    def __init__(self, tree=None):
        self.tree = tree or {}

    def reg_values(self, path):
        return self.tree.get(path, {}).get("values")

    def reg_subkeys(self, path):
        return self.tree.get(path, {}).get("keys")


def _tree(node_values=None, node_params=None):
    from dmx_suite.output.ftdi import USB

    node = rf"{USB}\VID_303A&PID_1001\F412FA000001"
    return {USB: {"keys": ["ROOT_HUB30", "VID_303A&PID_1001", "VID_046D&PID_C52B"]},
            rf"{USB}\ROOT_HUB30": {"keys": ["4&1"]},
            rf"{USB}\ROOT_HUB30\4&1": {"values": {"PnPCapabilities": 0x18}},
            rf"{USB}\VID_303A&PID_1001": {"keys": ["F412FA000001"]},
            node: {"values": node_values or {}},
            node + r"\Device Parameters": {"values": node_params or {}}}


def test_power_check_parses_on_off_and_missing():
    from dmx_suite import usbpower

    assert usbpower.parse_powercfg(ON) == {"ac": True, "dc": True}
    assert usbpower.parse_powercfg(OFF) == {"ac": False, "dc": False}
    assert usbpower.parse_powercfg("") == {"ac": None, "dc": None}
    mixed = OFF.replace("Current DC Power Setting Index: 0x00000000", "Current DC Power Setting Index: 0x00000001")
    assert usbpower.parse_powercfg(mixed) == {"ac": False, "dc": True}


def test_power_check_warns_when_selective_suspend_is_on():
    from dmx_suite import usbpower

    r = usbpower.check(FakeProbe(_tree()), ON)
    assert r["result"] == "warn" and "power plan (AC, DC)" in r["detail"] and "selective suspend" in r["fix"]


def test_power_check_warns_for_a_device_windows_may_turn_off():
    from dmx_suite import usbpower

    r = usbpower.check(FakeProbe(_tree(node_params={"EnhancedPowerManagementEnabled": 1})), OFF)
    assert r["result"] == "warn" and "VID_303A&PID_1001" in r["detail"]
    assert [d["device"] for d in r["devices"]] == ["ROOT_HUB30\\4&1", "VID_303A&PID_1001\\F412FA000001"]  # not the mouse


def test_power_check_passes_when_everything_is_off():
    from dmx_suite import usbpower

    r = usbpower.check(FakeProbe(_tree(node_values={"PnPCapabilities": 0x18},
                                       node_params={"EnhancedPowerManagementEnabled": 1})), OFF)
    assert r["result"] == "pass"  # "Allow the computer to turn off" unticked wins over the device's own value


def test_power_check_unknown_and_skipped():
    from dmx_suite import usbpower

    assert usbpower.check(FakeProbe({}), "")["result"] == "unknown"
    p = FakeProbe()
    p.platform = "linux"
    assert usbpower.check(p)["result"] == "skipped"


def test_power_warning_is_an_alert(running_log, monkeypatch):  # noqa: F811
    from dmx_suite import usbpower

    app = running_log
    real = usbpower.check
    monkeypatch.setattr(usbpower, "check", lambda: real(FakeProbe(_tree()), ON))
    assert app.check_usb_power()["result"] == "warn"
    a = [x for x in app.alert_devices() if x["kind"] == "usb_power"]
    assert a and a[0]["state"] == "warn" and "Fix:" in a[0]["detail"]
    assert app.snapshot()["usb_power"]["result"] == "warn"


# ---------------------------------------------------------------- 3 reopen x2 -> DTR / RTS reset -> replug


class DeadPort:
    def __init__(self, log):
        self.log = log
        self.dtr, self.rts = True, False

    def write(self, data):
        pass

    def read(self):
        return b""

    def close(self):
        pass

    def reset(self):
        self.log.append(("reset", self.dtr, self.rts))


def _dead_link():
    from dmx_suite.node.link import NodeLink, ReconnectingSerial

    events: list = []
    opens: list = []

    def opener(port):
        opens.append(port)
        return DeadPort(events)

    rs = ReconnectingSerial("COM3", opener=opener)
    return NodeLink(rs), rs, opens, events


def _run_until(link, now):
    for _ in range(2000):
        now += 0.25
        r = link.check_handshake(now)
        if r in ("reopen", "reset"):
            return r, now
    raise AssertionError("no reopen / reset")


def test_two_reopens_then_a_reset_then_replug(caplog):
    from dmx_suite.output.node import NodeSerialDriver

    link, rs, opens, events = _dead_link()
    got = []
    now = rs.opened_at
    for _ in range(4):
        r, now = _run_until(link, now)
        got.append(r)
    assert got == ["reopen", "reopen", "reset", "reopen"]
    assert events == [("reset", True, False)] and rs.resets == 1 and link.replug
    assert len(opens) == 4  # first open + 3 reopens (the reset doesn't reopen)
    d = NodeSerialDriver.__new__(NodeSerialDriver)
    d.port, d.link = "COM3", link
    assert d.state()["detail"] == "COM3 · no reply from node: unplug and replug it"
    assert "reset it (DTR / RTS)" in caplog.text and "unplug and replug it" in caplog.text


def test_serial_transport_reset_pulses_rts_with_dtr_low(monkeypatch):
    from dmx_suite.node import link as L

    seen = []

    class S:
        def __setattr__(self, k, v):
            seen.append((k, v))
            object.__setattr__(self, k, v)

    monkeypatch.setattr(L.time, "sleep", lambda s: seen.append(("sleep", s)))
    t = L.SerialTransport.__new__(L.SerialTransport)
    t._s = S()
    t.reset()
    assert seen == [("dtr", False), ("rts", True), ("sleep", 0.1), ("rts", False)]


def test_answer_after_the_reset_clears_replug(caplog):
    from dmx_suite.node.link import NodeLink, ReconnectingSerial
    from dmx_suite.node.sim import SimTransport, default_sim

    caplog.set_level(logging.INFO, logger="dmx_suite.node.link")
    rs = ReconnectingSerial("COM3", opener=lambda port: SimTransport(default_sim()))
    link = NodeLink(rs)
    link.reset_at, link.replug = 1.0, True
    link.request_status()
    link.poll()
    assert link.reset_at is None and not link.replug and "node answered again after a reset" in caplog.text


def test_gone_from_usb_message():
    from dmx_suite.node.link import NodeLink, ReconnectingSerial
    from dmx_suite.output.node import NodeSerialDriver

    def opener(port):
        raise OSError("could not open port 'COM3': FileNotFoundError")

    rs = ReconnectingSerial("COM3", opener=opener)
    rs.connected_once = True
    d = NodeSerialDriver.__new__(NodeSerialDriver)
    d.port, d.link = "COM3", NodeLink(rs)
    assert d.state()["detail"] == "COM3 unplugged, retrying"  # no USB list: can't tell
    rs.present = lambda port: False
    assert d.state()["detail"] == "COM3 gone from USB (Windows removed it): unplug and replug it"
    rs.present = lambda port: True
    assert d.state()["detail"] == "COM3 unplugged, retrying"


def test_port_drop_and_return_are_logged_once(caplog):
    from dmx_suite.node.link import ReconnectingSerial

    caplog.set_level(logging.INFO, logger="dmx_suite.node.link")
    fail = [True]

    class P:
        def write(self, data):
            raise OSError("ClearCommError failed")

        def read(self):
            return b""

        def close(self):
            raise OSError("handle is invalid")  # an unplugged port may not close cleanly

    def opener(port):
        if fail[0] and rs_holder:
            raise OSError("FileNotFoundError")
        return P()

    rs_holder: list = []
    rs = ReconnectingSerial("COM4", opener=opener)
    rs_holder.append(rs)
    rs.write(b"x")  # lost
    for _ in range(3):
        rs._last_try = -1e9
        rs.write(b"x")  # can't be opened (logged once)
    fail[0] = False
    rs._last_try = -1e9
    rs._ensure()
    assert caplog.text.count("COM4 lost") == 1 and caplog.text.count("can't be opened") == 1
    assert "COM4 open again" in caplog.text
    rs.close()  # close raising is swallowed


# ---------------------------------------------------------------- 4 firmware reset reason


def test_reset_reason_is_kept_and_a_brownout_alerts(running_log, caplog):  # noqa: F811
    from dmx_suite.node.protocol import Log

    app = running_log
    d = SimpleNamespace(port="COM3", link=SimpleNamespace(node_mac="F4:12:FA:00:00:01"))
    app._node_log(d, Log("reset reason: POWERON"))
    assert app.node_resets["COM3"]["reason"] == "POWERON"
    assert not [a for a in app.alert_devices() if a["kind"] == "node_reset"]
    app._node_log(d, Log("reset reason: BROWNOUT"))
    a = [x for x in app.alert_devices() if x["kind"] == "node_reset"]
    assert a and "brownout: check USB power / hub" in a[0]["detail"]
    assert "reset reason BROWNOUT" in caplog.text
    assert app.snapshot()["node_resets"][0]["reason"] == "BROWNOUT"
    app._node_log(d, "not a log")  # other messages are ignored


def test_firmware_reports_its_reset_reason():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "firmware"
    h = (root / "include" / "reset_reason.h").read_text()
    assert "esp_reset_reason" in h and '"BROWNOUT"' in h
    node = (root / "src" / "node" / "main.cpp").read_text()
    assert "reset_reason.h" in node and "reset reason: " in node


# ---------------------------------------------------------------- 5 crashes go to the log


def test_a_thread_that_dies_is_logged(caplog):
    from dmx_suite import logs

    old_t, old_s = threading.excepthook, __import__("sys").excepthook
    try:
        logs.install_excepthooks()

        def boom():
            raise RuntimeError("engine fell over")

        th = threading.Thread(target=boom, name="engine-tick")
        th.start()
        th.join()
    finally:
        threading.excepthook = old_t
        __import__("sys").excepthook = old_s
    rec = [r for r in caplog.records if r.name == "dmx_suite.crash"]
    assert rec and rec[0].levelno == logging.CRITICAL and "engine-tick" in rec[0].getMessage()
    assert "engine fell over" in caplog.text  # the traceback


def test_a_failed_probe_closes_the_port(running_log, monkeypatch):  # noqa: F811
    from dmx_suite.node import finder

    app = running_log
    closed = []
    drv = SimpleNamespace(close=lambda: closed.append(1))
    monkeypatch.setattr(app, "open_node", lambda port: drv)

    def bad(*a, **k):
        raise OSError("read failed")

    monkeypatch.setattr(finder, "probe", bad)
    app._probe_node("COM9", "usb:303a:1001:X")
    assert closed == [1] and "usb:303a:1001:X" in app.probe_failed
