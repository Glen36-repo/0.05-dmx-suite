# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""Fixes #104, #105, #106 (found on the gig PC and rig 16-17/12/2026): MCP refusals give their reason and
set_autopilot starts / stops the Autopilot; Open DMX auto falls back from D2XX to serial break; the node link is
added for a known MAIN node and retries its handshake after the Atom resets."""

import asyncio

import pytest
from test_v19_nodes import running_log  # noqa: F401 - pytest fixture
from test_web import CLAUDE, running  # noqa: F401 - pytest fixture

from dmx_suite.claude_tools import DmxTools
from dmx_suite.mcp_server import build_server


def mcp(t, name, **args):
    """Call a tool the way Claude Desktop does (the SDK's own error handling included); its text."""
    pytest.importorskip("mcp")  # the MCP SDK isn't installed on every CI runner (as the other MCP tests)
    from mcp.server.mcpserver.exceptions import ToolError

    try:
        r = asyncio.run(build_server(t).call_tool(name, args))
    except ToolError as e:  # what Claude saw before #104: "Error executing tool <name>"
        return f"ERROR {e}"
    return "\n".join(c.text for c in r.content if getattr(c, "type", "") == "text")


# ---------------------------------------------------------------- #104 refusals and the Autopilot on / off

def test_aim_with_the_autopilot_running_is_allowed(running):
    """H (20/12/2026): aim no longer refuses with the Autopilot running; it holds only the heads it moves."""
    app, url, root = running
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    app.ctl.select_look()
    app.autopilot.set_on(True, app.engine.clock())
    out = mcp(t, "aim", fixture="mh_a", x=0.0, y=2.0, z=0.0)
    assert not out.startswith("Refused: ") and "Autopilot" not in out, out


def test_axis_set_solve_with_only_y_names_the_missing_touch(running):
    app, url, root = running
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    app.ctl.select_look()  # the Axis set moves the heads: not while a show runs
    app.calibration.action({"action": "mount", "fixture": "mh_a", "mount": "hung"})
    app.set_place3d({"mh_a": {"at": [-1.3, 3.0, 2.5], "pose": "hung", "face": 0}})
    mcp(t, "axis_set_start", head="mh_a")
    mcp(t, "axis_set_touch", head="mh_a", axis="y")
    out = mcp(t, "axis_set_solve", head="mh_a")
    assert out.startswith("Refused: ") and "Touch Z first" in out, out


def test_set_autopilot_starts_and_stops_it(running):
    app, url, root = running
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    assert "autopilot on" in mcp(t, "set_autopilot", on=True)
    assert app.autopilot.st.on
    assert "autopilot off" in mcp(t, "set_autopilot", on=False)
    assert not app.autopilot.st.on


def test_set_autopilot_on_is_refused_under_gig_lock(running):
    app, url, root = running
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    app.set_gig_lock(True)
    out = mcp(t, "set_autopilot", on=True)
    assert out.startswith("Refused: ") and "gig lock" in out, out
    assert not app.autopilot.st.on
    app.set_gig_lock(False)


def test_a_bad_argument_is_still_the_sdks_validation_error(running):
    app, url, root = running
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    assert mcp(t, "set_autopilot", on="maybe").startswith("ERROR")  # schema errors stay errors


@pytest.mark.parametrize("exc", [ValueError("no point 'x'"), KeyError("fixture")])
def test_refused_text(exc):
    from dmx_suite.mcp_server import refused

    assert refused(exc) in ("Refused: no point 'x'", "Refused: missing fixture")


# ---------------------------------------------------------------- #105 Open DMX auto: D2XX can't open -> serial break

def test_auto_falls_back_to_serial_break_when_d2xx_cant_open(caplog):
    """Gig PC 16/12: FT232R on COM4, D2XX installed and the serial number seen, but FT_Open says "device not
    found". auto must send frames on the COM port with serial break, and say why."""
    from dmx_suite.output.enttec import EnttecOpenDriver
    from tests.test_open_dmx import RecordingSerial, wait_frames

    ser, tries = RecordingSerial(), []

    def d2xx_factory(sn):
        tries.append(sn)
        raise OSError("D2XX open: device not found")

    with caplog.at_level("WARNING"):
        d = EnttecOpenDriver("COM4", serial_factory=lambda *a: ser, serial_number="A60301NRA",
                             d2xx_factory=d2xx_factory, d2xx_available=lambda: True)
        try:
            wait_frames(ser, 3)  # frames go out
            assert tries == ["A60301NRA"] and d.method == "serial_break"
            tm = d.timing()
            assert tm["backend"] == "com" and "D2XX open failed (D2XX open: device not found)" in tm["fallback"]
            d.configure(break_us=200)  # a timing change doesn't send it back to the failing D2XX
            wait_frames(ser, 5)
            assert d.method == "serial_break" and tries == ["A60301NRA"]
        finally:
            d.close()
    assert any("falls back to serial break" in r.message for r in caplog.records)


def test_d2xx_by_name_still_fails_loudly():
    from dmx_suite.output.enttec import EnttecOpenDriver
    from tests.test_open_dmx import RecordingSerial

    ser = RecordingSerial()

    def boom(sn):
        raise OSError("D2XX open: device not found")

    d = EnttecOpenDriver("COM4", serial_factory=lambda *a: ser, serial_number="A60301NRA", break_method="d2xx",
                         d2xx_factory=boom, d2xx_available=lambda: True)
    try:
        import time

        time.sleep(0.4)
        assert d.method == "d2xx" and not ser.frames() and "device not found" in d.status()["last_error"]
        assert d.state()["state"] == "bad"
    finally:
        d.close()


# ---------------------------------------------------------------- #106 node link: handshake retry, known MAIN added

class _Dead:
    """The port we opened while the Atom rebooted under it (gig PC 16/12): open, writes go nowhere, nothing comes
    back - only a replug (reopen) reaches the node again."""

    def __init__(self):
        self.written = 0

    def write(self, data):
        self.written += 1

    def read(self):
        return b""

    def close(self):
        pass


def _atom(dead_opens=1):
    from dmx_suite.node.link import NodeLink, ReconnectingSerial
    from dmx_suite.node.sim import SimTransport, default_sim

    sim = default_sim()
    opens = []

    def opener(port):
        opens.append(port)
        return _Dead() if len(opens) <= dead_opens else SimTransport(sim)

    rs = ReconnectingSerial("COM3", opener=opener)
    return NodeLink(rs), rs, opens


def test_no_reply_after_open_reopens_the_port_and_the_node_answers():
    from dmx_suite.node import link as L

    link, rs, opens = _atom()
    t0 = rs.opened_at
    assert link.check_handshake(t0 + 0.1) == "ask"  # asks for its status straight away
    assert rs._t.written == 1 and not link.poll()  # into the dead port: nothing back
    assert link.check_handshake(t0 + 0.3) is None  # asks every 0.5 s
    assert link.check_handshake(t0 + L.HANDSHAKE_S + 0.01) == "reopen"  # no answer in 3 s: as a replug
    assert opens == ["COM3", "COM3"] and rs.reopens == 1 and link.handshake_tries == 1
    assert link.check_handshake(rs.opened_at + 0.1) == "ask"
    link.poll()
    assert link.stats.last_status is not None and link.last_rx is not None  # it answered: live
    assert link.handshake_tries == 0 and link.check_handshake(rs.opened_at + 60) is None  # no more reopening


def test_handshake_waits_longer_after_each_retry():
    from dmx_suite.node import link as L

    link, rs, opens = _atom(dead_opens=99)
    waits = []
    for _ in range(6):
        t0 = rs.opened_at
        now = t0
        while link.check_handshake(now) != "reopen":
            now += 0.25
        waits.append(round(now - t0))
    assert waits == [3, 6, 12, 24, 24, 24] and L.HANDSHAKE_MAX_S == 24


def test_node_output_says_it_is_retrying():
    from dmx_suite.output.node import NodeSerialDriver

    d = NodeSerialDriver.__new__(NodeSerialDriver)
    link, rs, _ = _atom(dead_opens=99)
    d.port, d.link = "COM3", link
    link.check_handshake(rs.opened_at + 3.1)
    assert d.state()["detail"] == "COM3 · no reply from node, retrying (1)"


def test_known_main_node_gets_time_to_reboot_and_shows_as_added(running_log, monkeypatch):
    from test_v19_nodes import Reg, _port, _wait

    from dmx_suite.node import finder
    from dmx_suite.output.node import NodeSerialDriver

    app = running_log
    app.engine.rig.node_types = {"68:EE:8F:D8:5B:90": "node"}
    seen = []
    real = finder.probe

    def probe(drv, timeout=finder.PROBE_S):
        seen.append(timeout)
        return real(drv, timeout=1.0)

    monkeypatch.setattr(finder, "probe", probe)
    app.open_node = lambda port: NodeSerialDriver("sim")
    d = _port("COM6", "68:EE:8F:D8:5B:90")  # (COM3 is the shipped rig's Open DMX)
    app.registry = Reg([d])
    app.start_node_finder()
    assert _wait(lambda: len(app.found_nodes) == 1)
    assert seen == [finder.KNOWN_PROBE_S]
    row = next(r for r in app.devices_view()["node_ports"] if r["port"] == "COM6")
    assert row["use"]["driver"] == "node" and row["use"]["found"]  # was use: null on the gig PC


def test_an_unknown_board_keeps_the_short_probe(running_log, monkeypatch):
    from test_v19_nodes import Reg, _port, _wait

    from dmx_suite.node import finder

    app = running_log
    seen = []
    monkeypatch.setattr(finder, "probe", lambda drv, timeout=0: seen.append(timeout))

    class Quiet:
        port = "COM9"

        def close(self):
            pass

    app.open_node = lambda port: Quiet()
    d = _port("COM9", "AA:BB:CC:DD:EE:01")
    app.registry = Reg([d])
    app.start_node_finder()
    assert _wait(lambda: seen == [finder.PROBE_S])
