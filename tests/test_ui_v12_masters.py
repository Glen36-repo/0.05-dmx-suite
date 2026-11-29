# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v12 item 5: Perform > Masters - every master fader in one place (grand, drum flash, subs, speed) with resets
and All to 100 %; Live keeps a Grand readout that opens it; MIDI mappings still move the same faders."""

import mido
from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures


def _wait(page, check, n=400):
    for _ in range(n):
        if check():
            return True
        page.wait_for_timeout(25)
    return check()


def _set(page, key, value):
    sel = f"#faders input[data-key='{key}']"
    page.fill(sel, str(value))
    page.dispatch_event(sel, "change")


def test_masters_page_faders_resets_and_all(ui):
    page, app, root, errors = ui
    assert page.locator("#page-live #faders").count() == 0  # moved off Live
    page.wait_for_function("document.querySelector('#grand-readout').textContent.includes('100')")
    page.click("#grand-readout")  # the compact readout opens Masters
    page.wait_for_selector("#page-masters.on #faders input[data-key=grand]")
    keys = page.eval_on_selector_all("#faders input", "els => els.map(e => e.dataset.key)")
    assert keys == ["grand", "flash_level", "sub:head", "sub:bar", "sub:wash", "sub:kick", "speed"]
    e = app.engine
    _set(page, "grand", 40)
    assert _wait(page, lambda: abs(e.masters.grand.target - 0.4) < 1e-6)
    _set(page, "sub:bar", 25)
    _set(page, "flash_level", 60)
    assert _wait(page, lambda: abs(e.masters.flash.target - 0.6) < 1e-6)
    assert _wait(page, lambda: abs(e.masters.subs[next(k for k in e.masters.subs if k.value == "bar")].target - 0.25) < 1e-6)
    page.click("#faders [data-reset='grand']")
    assert _wait(page, lambda: e.masters.grand.target == 1.0)
    page.click("#masters-all")
    assert _wait(page, lambda: all(f.target == 1.0 for k, f in e.masters.subs.items() if k.value != "haze"))
    assert _wait(page, lambda: e.masters.flash.target == 1.0)  # drum flash level back too
    go(page, "live")
    app.engine.set_grand(0.8)
    page.wait_for_function("document.querySelector('#grand-readout').textContent.includes('80')")
    assert not errors


def test_midi_mapping_still_moves_the_grand_fader(ui):
    page, app, root, errors = ui
    go(page, "masters")
    page.wait_for_selector("#faders input[data-key=grand]")
    # the shipped map: the FCB1010 expression pedal -> grand_master
    inp = app.router.inputs.inputs["expression"]
    app.router.handle_mido(mido.Message("control_change", channel=(inp.channel or 1) - 1, control=inp.numbers[0], value=64),
                           inp.port or "FCB1010")
    assert _wait(page, lambda: abs(app.engine.masters.grand.target - 64 / 127) < 0.02)
    page.wait_for_function("document.querySelector('#faders input[data-key=grand]').value === '50'")
    assert not errors
