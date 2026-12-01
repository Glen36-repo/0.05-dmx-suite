# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v15 Part D in the browser: the MIDI page is one list - a legend, "Heard, not named yet" (name, device, Does, Add /
Ignore), device cards with a status dot and a Does multi-select (with a search box) per input; no MIDI learn row or
Mapping section; under gig lock the heard list fills but nothing can be added."""

import mido
import pytest
from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures
from test_ui_v13_setup import _wait


def _hit(app, note, vel=110):
    app.router.handle_mido(mido.Message("note_on", channel=9, note=note, velocity=vel), "TD-25")


def test_one_list_dots_and_no_learn_or_mapping(ui):
    page, app, root, errors = ui
    go(page, "midi")
    page.wait_for_selector("#inputs [data-input=snare] [data-status]")
    assert page.locator(".midi-head .legend").count() == 3
    assert page.get_attribute("#inputs [data-input=snare] [data-status]", "data-status") == "does"  # flash + tempo
    assert page.locator("#learn-action, #map-section, #map").count() == 0
    page.select_option("#inp-filter", "td25")  # one device
    assert page.locator("#inputs .device").count() == 1
    assert not errors


def test_new_pad_named_and_flashes_without_leaving_the_page(ui):
    """Acceptance: a new drum pad hit shows yellow, is named, given a device and Drum flash, and flashes lights."""
    page, app, root, errors = ui
    app.engine.set_drum(True)
    go(page, "midi")
    page.wait_for_selector("#inputs .device")
    _hit(app, 61)
    row = "#heard-rows [data-heard$='|note|10|61']"
    page.wait_for_selector(row)
    assert page.locator(f"{row} .dot.warn").count() == 1
    page.fill(f"{row} input[aria-label=Name]", "Low tom")
    page.select_option(f"{row} select", label="TD-25 kit")
    page.click(f"{row} .does-picker > summary")
    page.fill(f"{row} .does-search", "drum flash")  # the search box narrows the list
    assert page.locator(f"{row} .does-item:visible").count() == 1
    page.check(f"{row} [data-does=flash] input[type=checkbox]")
    page.click(f"{row} [data-does=flash] .does-target summary")
    page.check(f"{row} [data-does=flash] .does-target [data-item=wash_l]")
    page.fill(f"{row} .does-search", "tempo")
    page.check(f"{row} [data-does=tempo] input[type=checkbox]")
    page.select_option(f"{row} [data-does=tempo] .does-target select", "tom")
    page.click(f"{row} .does-picker > summary")
    page.click(f"{row} [data-act=add]")
    page.wait_for_selector("#inputs [data-input=low_tom]")
    page.wait_for_selector(row, state="detached")  # left the heard box for its device
    assert page.get_attribute("#inputs [data-input=low_tom] [data-status]", "data-status") == "does"
    inp = app.router.inputs.inputs["low_tom"]
    assert inp.device == "td25" and "tom" in inp.roles
    app.engine.flashes.clear()
    _hit(app, 61)
    assert "wash_l" in app.engine.flashes
    assert not errors


def test_ignore_and_gig_lock(ui):
    page, app, root, errors = ui
    go(page, "midi")
    _hit(app, 62)
    row = "#heard-rows [data-heard$='|note|10|62']"
    page.wait_for_selector(row)
    page.click(f"{row} [data-act=ignore]")
    page.wait_for_selector(row, state="detached")
    app.set_gig_lock(True)
    _hit(app, 63)  # the list keeps filling under gig lock, but nothing can be added
    row = "#heard-rows [data-heard$='|note|10|63']"
    page.wait_for_selector(row)
    page.wait_for_function(f"document.querySelector(\"{row} [data-act=add]\").disabled")
    assert page.is_visible("#heard-locked")
    assert not errors


def test_does_picker_saves_and_hides_faders_for_notes(ui):
    page, app, root, errors = ui
    go(page, "midi")
    row = "#inputs [data-input=tom_2]"
    page.wait_for_selector(f"{row} .does-picker")
    page.click(f"{row} .does-picker > summary")
    page.wait_for_selector(f"{row} [data-does=next_song]")  # the list is drawn when it opens
    assert page.locator(f"{row} [data-does=grand_master]").count() == 0  # a fader item: CC / OSC only
    page.check(f"{row} [data-does=next_song] input[type=checkbox]")
    page.click(f"{row} .does-picker > summary")
    assert _wait(page, lambda: any(m.action == "next_song" for m in app.router.map.inputs_for("tom_2")))
    assert "tom" in app.router.inputs.inputs["tom_2"].roles  # its Tempo kept alongside
    page.wait_for_timeout(800)  # the list redraws once the save comes back
    exp = "#inputs [data-input=expression]"
    page.click(f"{exp} .does-picker > summary")
    page.wait_for_selector(f"{exp} [data-does=grand_master]")  # the expression pedal is a CC: faders offered
    assert not errors


@pytest.mark.parametrize("width", [1200, 1600, 390])
def test_fits(ui, width):
    page, app, root, errors = ui
    page.set_viewport_size({"width": width, "height": 900})
    go(page, "midi")
    _hit(app, 61)
    page.wait_for_selector("#heard-rows tr")
    page.wait_for_selector("#inputs .device")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), width
    assert not errors
