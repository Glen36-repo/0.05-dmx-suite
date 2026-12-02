# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v18 Part B in the browser: side panel › Does › Send MIDI opens a rows editor (type, port, ch, number, value or
pass, delay; + Add, ✕, drag to reorder, Test); closing saves the MIDI map; the tile reads "Send MIDI ×2 → HX";
under gig lock the panel is read-only and the input still sends."""

import mido
import pytest
from test_ui import browser, go, ui  # noqa: F401 - pytest fixture
from test_ui_v13_setup import _wait

from dmx_suite.midi.outputs import MidiOutputs


class Port:
    def __init__(self):
        self.got = []

    def send(self, msg):
        self.got.append(msg)


@pytest.fixture
def hx(ui):
    page, app, root, errors = ui
    port = Port()
    app.midi_outputs = MidiOutputs(["HX Stomp"], app.midi_out_monitor, lister=lambda: ["HX Stomp"], opener=lambda n: port)
    app.set_device("midi-out:HX Stomp", alias="HX")
    return page, app, port, errors


@pytest.mark.parametrize("width", [1280, 390])
def test_send_midi_editor(hx, width):
    page, app, port, errors = hx
    page.set_viewport_size({"width": width, "height": 900})
    go(page, "midi")
    page.click("#inputs .tile[data-input=tom_2]")
    page.click("#inp-panel .does-picker > summary")
    page.fill("#inp-panel .does-search", "send midi")
    page.check("#inp-panel [data-does=send_midi] input[type=checkbox]")
    rows = "#inp-panel .send-midi-row"
    page.wait_for_selector(rows)
    assert page.input_value(f"{rows} [data-key=port]") == "HX"
    page.fill(f"{rows} input[data-key=number]", "40")
    page.press(f"{rows} input[data-key=number]", "Tab")
    page.click("#inp-panel [data-act=add-msg]")
    second = f"{rows} >> nth=1"
    page.locator(second).locator("select[data-key=type]").select_option("note")
    page.locator(second).locator("input[data-key=number]").fill("38")
    page.locator(second).locator("input[data-key=number]").press("Tab")
    page.locator(second).locator("[data-pass]").check()
    if width > 400:  # drag the note above the cc
        page.drag_and_drop(f"{rows} >> nth=1 >> .drag-handle", f"{rows} >> nth=0")
        assert page.locator(rows).first.locator("select[data-key=type]").input_value() == "note"
    page.click("#inp-panel [data-act=test-msgs]")
    assert _wait(page, lambda: len(port.got) >= 3)  # the two parts, then the release
    page.press("#inp-panel .does-search", "Escape")  # close: saved
    saved = lambda: [m for m in app.router.map.inputs_for("tom_2") if m.action == "send_midi"]  # noqa: E731
    assert _wait(page, lambda: bool(saved()))
    msgs = saved()[0].params["messages"]
    assert {m["type"] for m in msgs} == {"cc", "note"} and any(m.get("value") == "pass" for m in msgs)
    tile = "document.querySelector('#inputs .tile[data-input=tom_2] .tile-does').textContent"
    page.wait_for_function(f"{tile}.includes('Send MIDI ×2 → HX')")
    port.got.clear()
    app.set_gig_lock(True)
    app.router.handle_mido(mido.Message("note_on", channel=9, note=47, velocity=77), "TD-25")  # tom 2 still sends
    assert any(m.type == "note_on" and m.velocity == 77 for m in port.got)
    page.wait_for_selector("#inp-name[disabled]")
    assert page.locator("#inp-panel .does-picker").count() == 0
    assert not errors
