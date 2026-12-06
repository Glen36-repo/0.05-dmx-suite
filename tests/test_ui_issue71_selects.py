# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""#71: a dropdown or text field in use survives the page's own polling. Node telemetry (RSSI, last data) changes all
the time; each select below is opened with that streaming in, and after 3 s it must be the same element, still focused
and still on the value it had. A Setup › Devices alias typed but not saved stays for 5 s."""

import threading
from types import SimpleNamespace

import mido
import pytest
from test_ui import browser, go  # noqa: F401 - pytest fixture
from test_ui_v18_midi_out import nodeui  # noqa: F401 - pytest fixture

from dmx_suite.devices import DeviceRegistry
from dmx_suite.node.sim import SimReceiver

RX = bytes.fromhex("F412FA00A001")
FTDI = SimpleNamespace(device="COM4", description="FT232R USB UART", manufacturer="FTDI", product="FT232R USB UART",
                       serial_number="A1B2C3", vid=0x0403, pid=0x6001)


@pytest.fixture
def live(nodeui):
    """nodeui with a receiver whose RSSI / last data change every 100 ms, MIDI arriving and a USB interface found."""
    page, app, node, errors = nodeui
    node.receivers.append(SimReceiver(RX, rssi=-50))
    app.registry = DeviceRegistry(serial_scan=lambda: [FTDI], midi_scan=lambda: ([], []))
    stop = threading.Event()

    def stream():
        i = 0
        while not stop.wait(0.1):
            i += 1
            for r in node.receivers:
                r.rssi = -50 - i % 30
                r.last_data_ms = None if i % 7 == 0 else r.last_data_ms
            app.router.handle_mido(mido.Message("note_on", channel=9, note=36 + i % 5, velocity=100), "TD-25")

    t = threading.Thread(target=stream, daemon=True)
    t.start()
    yield page, app, node, errors
    stop.set()
    t.join()


def _hold(page, sel, wait_ms=3000):
    """Open the select (pointer down + focus) and check it and its options outlive wait_ms of polling untouched."""
    page.wait_for_selector(sel)
    before = page.eval_on_selector(sel, """e => {
        e.scrollIntoView(); e.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true})); e.focus();
        window.__held = e; window.__opts = [...(e.options || [])]; return e.value; }""")
    page.wait_for_timeout(wait_ms)
    held = page.evaluate("""() => { const e = window.__held;
        return {connected: e.isConnected, focused: document.activeElement === e, value: e.value,
        options: window.__opts.every((o) => o.isConnected)}; }""")
    assert held == {"connected": True, "focused": True, "value": before, "options": True}, sel
    page.evaluate("document.activeElement.blur()")


def test_setup_selects_survive_telemetry(live):
    page, app, node, errors = live
    go(page, "setup")
    mac = "F4:12:FA:00:A0:01"
    page.wait_for_selector(f"[data-universe='{mac}']", timeout=10000)
    _hold(page, f"[data-universe='{mac}']")
    _hold(page, "[data-din-out='F4:12:FA:00:B0:01']")
    _hold(page, "select[data-use='usb:0403:6001:A1B2C3']")


def test_setup_alias_typed_stays(live):
    page, app, node, errors = live
    go(page, "setup")
    box = "[data-alias='usb:0403:6001:A1B2C3']"
    page.wait_for_selector(box)
    page.fill(box, "Spare dongle")
    page.evaluate("document.activeElement.blur()")  # not even focus keeps it: it's unsaved
    page.wait_for_timeout(5000)
    assert page.input_value(box) == "Spare dongle"


def test_other_page_selects_survive_polling(live):
    page, app, node, errors = live
    go(page, "midi")
    page.click("#seen-more summary")
    _hold(page, "#seen-group")
    _hold(page, "#seen-to-group")
    go(page, "monitor")
    _hold(page, "#mon-uni")
    _hold(page, "#mon-out")
    go(page, "drum")
    _hold(page, "#kit-pick")
    go(page, "fixtures")
    page.eval_on_selector("#fx-addr", "d => { d.open = true; }")
    _hold(page, "#fx-out")
