# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v18 Part A in the browser: Setup › Nodes has a DIN OUT picker on each MIDI node (saved to the rig and sent to the
node); Setup › Devices lists "0.05 MIDI Out" with Send test (note on, off 300 ms later) reaching the MIDI nodes."""

import shutil
import time

import pytest
from test_node_app import pump
from test_ui import SHOWS, TOKEN, browser, go  # noqa: F401 - pytest fixture

from dmx_suite.app import App
from dmx_suite.devices import DeviceRegistry
from dmx_suite.midi.outputs import MidiOutputs
from dmx_suite.node import midi_bridge
from dmx_suite.node import protocol as p
from dmx_suite.node.sim import SimMidiNode
from dmx_suite.output import NodeSerialDriver
from dmx_suite.showfiles import load_show
from dmx_suite.web.server import WebServer

HX = bytes.fromhex("F412FA00B001")
OLD = bytes.fromhex("F412FA00B002")


@pytest.fixture
def nodeui(browser, tmp_path):
    from dmx_suite import settings

    root = tmp_path / "shows"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups", ".state.json", ".giglock"))
    drv = NodeSerialDriver("sim")
    app = App(load_show(root), [drv])
    node = drv.link.t.node
    node.midi_nodes = [SimMidiNode(HX, "HX"), SimMidiNode(OLD, "Old", fw=(0, 3, 0))]
    app.engine.start()
    assert pump(app, lambda: sum(1 for n in app.nodes() if n.get("type") == "MIDI") == 2)
    app.registry = DeviceRegistry(serial_scan=lambda: [])
    app.midi_outputs = MidiOutputs([], app.midi_out_monitor)
    settings.save({"wizard": "skipped"})
    web = WebServer(app, "127.0.0.1", 0, token=TOKEN)
    web.start()
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"http://127.0.0.1:{web.port}/?t={TOKEN}")
    page.wait_for_selector("body.ready", timeout=10000)
    yield page, app, node, errors
    page.close()
    web.stop()
    app.engine.stop()
    assert errors == []


def test_din_out_picker_and_send_test(nodeui):
    page, app, node, errors = nodeui
    go(page, "setup")
    sel = f"[data-din-out='{p.mac_str(HX)}']"
    page.wait_for_selector(sel)
    assert page.input_value(sel) == "both"
    assert page.is_disabled(f"[data-din-out='{p.mac_str(OLD)}']")  # firmware 0.3: can't play laptop MIDI
    page.select_option(sel, "nodes")
    end = time.monotonic() + 5
    while node.midi_nodes[0].din_out != p.DinOut.NODES and time.monotonic() < end:
        time.sleep(0.05)
    assert node.midi_nodes[0].din_out == p.DinOut.NODES
    assert app.engine.rig.node_din[p.mac_str(HX)] == "nodes"
    page.select_option(sel, "both")
    assert pump(app, lambda: node.midi_nodes[0].din_out == p.DinOut.BOTH)
    node._next_hb_ms = 0  # its next heartbeat says so: it's playing laptop MIDI again
    assert pump(app, lambda: next(n for n in app.nodes() if n["mac"] == p.mac_str(HX))["din_out"] == "both")
    app.set_device(f"midi-out:{midi_bridge.OUT_PORT}", alias="HX")  # tick it, as Setup › Devices does
    app.registry.scan()
    btn = f"[data-send-test='midi-out:{midi_bridge.OUT_PORT}']"
    for _ in range(100):  # Setup's device list reloads on its own
        if page.locator(btn).count():
            break
        go(page, "live")
        go(page, "setup")
        page.wait_for_timeout(100)
    page.click(btn)
    ok = pump(app, lambda: [bytes([0x90, 60, 100]), bytes([0x80, 60, 0])] == node.midi_nodes[0].played[-2:])
    assert ok, (node.midi_nodes[0].played, app.midi_outputs.wanted, app.midi_outputs.open, page.inner_text("body")[-300:])
