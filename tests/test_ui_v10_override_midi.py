# ruff: noqa: F811 - pytest fixtures imported from test_ui are used as arguments
"""v10 item 12 browser tests: Override buttons and faders send MIDI (editor, Test button, unplugged warning)."""

import time

import pytest
import yaml
from test_ui import SHOWS, TOKEN, browser, go, ui  # noqa: F401,F811 - pytest fixtures

from dmx_suite.midi.outputs import MidiOutputs

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")


class FakeOut:
    def __init__(self, log, name):
        self.log, self.name = log, name

    def send(self, msg):
        self.log.append((self.name, msg))


def wire(app):
    """Mixer plugged in, Sampler set up in Setup but not plugged in."""
    sent = []
    app.engine.rig.midi_outputs = [{"device": "midi-out:X32", "alias": "Mixer"},
                                   {"device": "midi-out:SP-404", "alias": "Sampler"}]
    app.midi_outputs = MidiOutputs(["X32", "SP-404"], app.midi_out_monitor, lister=lambda: ["X32 Port"],
                                   opener=lambda n: FakeOut(sent, n))
    return sent


def wait_for(cond, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return cond()


def open_editor(page):
    go(page, "override")
    page.check("#override-edit")
    page.wait_for_selector("#override-editor[data-ready='1']")


def test_build_test_and_play_midi_buttons(ui):
    page, app, root, _ = ui
    sent = wire(app)
    open_editor(page)
    page.fill("#panel-key", "band")
    page.fill("#panel-name", "Band")
    page.click("#panel-new")

    # a MIDI button: Program change 5 on channel 2 to the mixer
    page.select_option("#widget-type", "midi")
    page.click("#widget-add")
    row = "#widgets-edit li[data-widget=midi1] .midi-msg[data-index='0']"
    page.wait_for_selector(row)
    page.select_option(f"{row} select >> nth=0", "pc")
    page.select_option(f"{row} select >> nth=1", "Mixer")
    page.fill(f"{row} input[data-key=channel]", "2")
    page.dispatch_event(f"{row} input[data-key=channel]", "change")
    page.fill(f"{row} input[data-key=number]", "5")
    page.dispatch_event(f"{row} input[data-key=number]", "change")
    assert page.locator(f"{row} input[data-key=value]").count() == 0  # a PC has no value
    page.click(f"{row} .midi-test")
    assert wait_for(lambda: len(sent) == 1)
    assert sent[0][1].type == "program_change" and sent[0][1].channel == 1 and sent[0][1].program == 5

    # a colour button with a MIDI part to the sampler, which isn't plugged in
    page.select_option("#widget-type", "colour")
    page.click("#widget-add")
    page.click("#widgets-edit li[data-widget=colour1] .midi-toggle")
    page.click("#widgets-edit li[data-widget=colour1] .midi-add")
    crow = "#widgets-edit li[data-widget=colour1] .midi-msg[data-index='0']"
    page.select_option(f"{crow} select >> nth=1", "Sampler")
    page.wait_for_selector(f"{crow} .midi-warn")
    assert "isn't plugged in" in page.inner_text(f"{crow} .midi-warn")
    assert "(not plugged in)" in page.inner_text(f"{crow} select >> nth=1")

    # a fader with a CC scaled 0-100
    page.select_option("#widget-type", "fader")
    page.click("#widget-add")
    page.click("#widgets-edit li[data-widget=fader1] .midi-toggle")
    page.click("#widgets-edit li[data-widget=fader1] .midi-add")
    frow = "#widgets-edit li[data-widget=fader1] .midi-msg[data-index='0']"
    assert page.locator(f"{frow} select >> nth=0 >> option").count() == 1  # cc only
    page.fill(f"{frow} input[data-key=max]", "100")
    page.dispatch_event(f"{frow} input[data-key=max]", "change")

    page.click("#panels-save")
    page.wait_for_function("document.querySelectorAll('#override [data-widget]').length === 3")
    data = yaml.safe_load((root / "panels.yaml").read_text(encoding="utf-8"))
    w = {x["id"]: x for x in data["panels"]["band"]["widgets"]}
    assert w["midi1"]["midi"] == [{"type": "pc", "port": "Mixer", "channel": 2, "number": 5}]
    assert w["colour1"]["midi"][0]["port"] == "Sampler"
    assert w["fader1"]["midi"][0]["max"] == 100
    page.uncheck("#override-edit")

    # play: the MIDI button sends its PC (press only)
    sent.clear()
    page.click("#override [data-widget=midi1]")
    assert wait_for(lambda: len(sent) == 1) and sent[0][1].type == "program_change"
    time.sleep(0.2)
    assert len(sent) == 1  # let go sends nothing for a PC

    # the colour button still does its lighting with the sampler unplugged, and says so
    page.click("#override [data-widget=colour1]")
    page.wait_for_selector("#override [data-widget=colour1].on")
    page.wait_for_selector("#toast:has-text(\"isn't plugged in\")")
    assert any(o.key == "band/colour1" for o in app.engine.held())

    # the fader sends a scaled CC; the last value always lands
    sent.clear()
    page.eval_on_selector("#override [data-widget=fader1] input",
                          "i => { i.value = 100; i.dispatchEvent(new Event('input')); i.dispatchEvent(new Event('change')); }")
    assert wait_for(lambda: any(m.type == "control_change" and m.value == 100 for _, m in sent))
    out = app.monitor_midi("out", 50)
    assert out and all(r["direction"] == "out" for r in out) and any(r["result"].startswith("Override") for r in out)


def test_monitor_shows_override_sends(ui):
    page, app, root, _ = ui
    sent = wire(app)
    panels = {"version": 3, "panels": {"band": {"name": "Band", "widgets": [
        {"id": "go1", "type": "midi", "label": "Intro", "midi": [
            {"type": "pc", "port": "Mixer", "channel": 1, "number": 3},
            {"type": "cc", "port": "Mixer", "channel": 1, "number": 20, "value": 90, "off": 10}]}]}}}
    app.store.put("panels", "", panels)
    app.reload()
    page.reload()
    page.wait_for_selector("body.ready", timeout=10000)
    go(page, "override")
    page.wait_for_selector("#override [data-widget=go1]")
    assert "MIDI" in page.inner_text("#override [data-widget=go1] .kind")
    page.click("#override [data-widget=go1]")
    assert wait_for(lambda: len(sent) == 3)
    assert [m.type for _, m in sent] == ["program_change", "control_change", "control_change"]
    assert [m.value for _, m in sent[1:]] == [90, 10]
    go(page, "monitor")
    page.wait_for_function("document.querySelector('#mon-midi-out').textContent.includes('Override Intro')", timeout=8000)
