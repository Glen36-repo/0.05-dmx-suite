# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""Fixes #104, #105, #106 (found on the gig PC and rig 16-17/12/2026): MCP refusals give their reason and
set_autopilot starts / stops the Autopilot; Open DMX auto falls back from D2XX to serial break; the node link is
added for a known MAIN node and retries its handshake after the Atom resets."""

import asyncio

import pytest
from test_web import CLAUDE, running  # noqa: F401 - pytest fixture

from dmx_suite.claude_tools import DmxTools
from dmx_suite.mcp_server import build_server


def mcp(t, name, **args):
    """Call a tool the way Claude Desktop does (the SDK's own error handling included); its text."""
    from mcp.server.mcpserver.exceptions import ToolError

    try:
        r = asyncio.run(build_server(t).call_tool(name, args))
    except ToolError as e:  # what Claude saw before #104: "Error executing tool <name>"
        return f"ERROR {e}"
    return "\n".join(c.text for c in r.content if getattr(c, "type", "") == "text")


# ---------------------------------------------------------------- #104 refusals and the Autopilot on / off

def test_aim_with_the_autopilot_running_says_why(running):
    app, url, root = running
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    app.ctl.select_look()
    app.autopilot.set_on(True, app.engine.clock())
    out = mcp(t, "aim", fixture="mh_a", x=0.0, y=2.0, z=0.0)
    assert out.startswith("Refused: ") and "Autopilot" in out, out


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
