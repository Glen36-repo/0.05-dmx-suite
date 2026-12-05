# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v21 Part B in the browser: MIDI page › Outputs: add a gear, add a message through the profile's helper form (live
preview "02C → PC 5"), tap the tile to send it, pick it by name in the Override editor and in Send MIDI rows; under
gig lock the tile still sends and the panel is read-only."""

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
def hx(ui, tmp_path, monkeypatch):
    from dmx_suite.midi import profiles

    monkeypatch.setattr(profiles, "user_dir", lambda: tmp_path / "userprofiles")
    page, app, root, errors = ui
    port = Port()
    app.midi_outputs = MidiOutputs(["HX Stomp"], app.midi_out_monitor, lister=lambda: ["HX Stomp"], opener=lambda n: port)
    app.set_device("midi-out:HX Stomp", alias="HX")
    return page, app, port, errors


@pytest.mark.parametrize("width", [1280, 390])
def test_outputs_gear_message_send(hx, width):
    page, app, port, errors = hx
    page.set_viewport_size({"width": width, "height": 900})
    go(page, "midi")
    page.wait_for_selector("#outputs")
    page.click("#gear-new")
    page.fill("#gear-id", "hx")
    page.fill("#gear-name", "HX Stomp")
    page.select_option("#gear-port", "HX")
    page.fill("#gear-channel", "4")
    page.select_option("#gear-profile", "line6_hx_stomp")
    page.click("#gear-save")
    page.wait_for_selector("#outputs [data-gear=hx]")
    page.click("#outputs [data-new-msg=hx]")
    page.fill("#msg-id", "blink")
    page.fill("#msg-name", "02C Blink Bass")
    page.select_option("#msg-mode", "preset")
    page.fill("#out-panel [data-field=bank]", "2")
    page.select_option("#out-panel [data-field=slot]", "C")
    page.wait_for_function("document.querySelector('#msg-preview').textContent.includes('02C → PC 5')")
    page.click("#msg-save")
    tile = "#outputs .tile[data-msg='hx.blink']"
    page.wait_for_selector(tile)
    assert "02C" in page.text_content(tile)
    page.click(f"{tile} .tile-name")  # tap = Test send
    assert _wait(page, lambda: [(m.type, m.channel, m.program) for m in port.got] == [("program_change", 3, 5)])
    page.wait_for_function(f"document.querySelector(\"{tile}\").dataset.n === '1'")
    assert app.files.outputs.resolve("hx.blink")[0].number == 5


def test_pick_by_name_in_override_and_send_midi(hx):
    page, app, port, errors = hx
    app.store.put_gear("hx", {"name": "HX Stomp", "port": "HX", "channel": 4, "profile": "line6_hx_stomp",
                              "messages": {"blink": {"name": "02C Blink Bass", "parts": [{"type": "pc", "number": 5}]}}})
    app.reload()
    go(page, "override")
    # the Send MIDI rows (MIDI page › an input › Does › Send MIDI) offer Gear message too
    go(page, "midi")
    page.click("#inputs .tile[data-input=tom_2]")
    page.click("#inp-panel .does-picker > summary")
    page.fill("#inp-panel .does-search", "send midi")
    page.check("#inp-panel [data-does=send_midi] input[type=checkbox]")
    rows = "#inp-panel .send-midi-row"
    page.wait_for_selector(rows)
    page.select_option(f"{rows} select[data-key=type]", "send")
    page.wait_for_selector(f"{rows} select[data-key=message]")
    assert page.input_value(f"{rows} select[data-key=message]") == "blink"
    page.press("#inp-panel .does-search", "Escape")  # close: saved
    saved = lambda: [m for m in app.router.map.inputs_for("tom_2") if m.action == "send_midi"]  # noqa: E731
    assert _wait(page, lambda: bool(saved()))
    assert saved()[0].params["messages"] == [{"send": "hx.blink"}]


def test_gig_lock_tiles_send_panel_read_only(hx):
    page, app, port, errors = hx
    app.store.put_gear("hx", {"name": "HX Stomp", "port": "HX", "channel": 4,
                              "messages": {"a": {"name": "A", "parts": [{"type": "pc", "number": 1}]}}})
    app.reload()
    app.set_gig_lock(True)
    go(page, "midi")
    tile = "#outputs .tile[data-msg='hx.a']"
    page.wait_for_selector(tile)
    assert page.locator("#outputs [data-new-msg=hx]").count() == 0
    page.click(f"{tile} .tile-name")
    assert _wait(page, lambda: len(port.got) == 1)
    page.click(f"{tile} .out-edit")
    page.wait_for_selector("#msg-name")
    assert page.is_disabled("#msg-name") and page.locator("#msg-save").count() == 0


def test_setlist_song_send_and_switch(hx):
    page, app, port, errors = hx
    app.store.put_gear("hx", {"name": "HX Stomp", "port": "HX", "channel": 4,
                              "messages": {"blink": {"name": "02C Blink Bass", "parts": [{"type": "pc", "number": 5}]}}})
    app.store.put("setlist", "gig", {"name": "Gig", "songs": [{"name": "One", "scene": "blue_chase"},
                                                             {"name": "Two", "scene": "blue_chase"}]})
    app.reload()
    go(page, "shows")
    page.wait_for_selector("body[data-shows-ready='1']")
    page.select_option("#setlist-pick", "gig")  # the pick re-fetches and redraws: wait until it's drawn
    page.wait_for_selector("body[data-setlist-ready='1'] [data-song-send='2'] > summary")
    page.click("[data-song-send='2'] > summary")
    page.wait_for_selector("[data-song-send='2'][open] [data-act=song-send-add]")
    page.click("[data-song-send='2'] [data-act=song-send-add]")
    page.wait_for_selector("[data-song-send='2'] select[data-key=message]")
    assert page.is_visible("#setlist-send-row") and page.is_checked("#setlist-send")
    page.uncheck("#setlist-send")
    page.click("#setlist-save")
    saved = lambda: app.files.setlists["gig"]  # noqa: E731
    assert _wait(page, lambda: saved().songs[1].send == ["hx.blink"] and not saved().send_gear)
    app.ctl.load_setlist("gig", 1)
    assert port.got == []  # switch off
    go(page, "live")
    btn = "#setlist-send-live"
    page.wait_for_selector(f"{btn}:not(.hidden)")
    page.click(btn)
    assert _wait(page, lambda: app.files.setlists["gig"].send_gear)
    app.ctl.go_song(1)
    assert _wait(page, lambda: [m.program for m in port.got] == [5])
    assert not errors
