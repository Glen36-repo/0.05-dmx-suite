# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v16 in the browser: the MIDI page as device tiles. Layouts (FCB1010 2×5 + tall expression tiles + Bank switch, kit
pad grid, plain grid); a tile lights within a feed line and fades; CC bar; a pedal in a hidden bank switches the Bank
shown and selects nothing (review 1); the side panel (rename, move, Does, Test, Remove; read-only under gig lock);
Heard list at the bottom (suggested name + device, Add, Add ticked, drag, Ignore); Listen for new; Reset counts;
1200 / 1600 / 390 px with no sideways scroll."""

import mido
import pytest
from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures
from test_ui_v13_setup import _wait


def _hit(app, note, vel=110, off=True):
    app.router.handle_mido(mido.Message("note_on", channel=9, note=note, velocity=vel), "TD-25")
    if off:
        app.router.handle_mido(mido.Message("note_off", channel=9, note=note, velocity=0), "TD-25")


def _pc(app, n):
    app.router.handle_mido(mido.Message("program_change", channel=0, program=n), "FCB1010")


def _cc(app, n, v):
    app.router.handle_mido(mido.Message("control_change", channel=0, control=n, value=v), "FCB1010")


def _tile(i):
    return f"#inputs .tile[data-input={i}]"


def test_layouts_and_legend(ui):
    page, app, root, errors = ui
    go(page, "midi")
    page.wait_for_selector(_tile("snare"))
    assert page.locator(".midi-head .legend").count() == 3
    fcb = "#inputs [data-device=fcb1010]"
    assert page.locator(f"{fcb} .pedals .tile").count() == 10  # bank 1: PC 0-9, two rows of five
    assert page.locator(f"{fcb} .expr .tile.cc").count() == 2  # expression + haze boost as tall tiles
    assert page.locator(f"{fcb} [data-bank]").count() == 2
    tops = page.eval_on_selector_all(f"{fcb} .pedals .tile",
                                     "ts => [...new Set(ts.map(t => Math.round(t.getBoundingClientRect().top)))]")
    assert len(tops) == 2
    kit = "#inputs [data-device=td25] .kit"
    assert page.locator(f"{kit} > .tiles").count() == 2  # pads: cymbals and toms on top, hat / snare / kick below
    assert page.locator(f"{kit} > .tiles >> nth=1").locator("[data-input=kick]").count() == 1
    assert page.get_attribute(_tile("snare"), "class").split().count("does") == 1  # green edge: does something
    page.click(f"{fcb} [data-bank='2']")
    page.wait_for_selector(_tile("next_song"))
    assert not errors


def test_tile_lights_counts_fades_and_cc_bar(ui):
    page, app, root, errors = ui
    go(page, "midi")
    page.wait_for_selector(_tile("snare"))
    page.evaluate("""() => { window._lit = 0; new MutationObserver(() => {
      if (document.querySelector('#inputs .tile[data-input=snare]').classList.contains('lit')) window._lit ||= performance.now();
    }).observe(document.querySelector('#inputs .tile[data-input=snare]'), { attributes: true }); }""")
    before = int(page.get_attribute(_tile("snare"), "data-n"))
    _hit(app, 38, off=False)
    page.wait_for_function("window._lit > 0", timeout=1000)  # within a feed line
    assert int(page.get_attribute(_tile("snare"), "data-n")) == before + 1
    page.wait_for_timeout(450)
    assert "lit" in page.get_attribute(_tile("snare"), "class")  # held note stays lit
    app.router.handle_mido(mido.Message("note_off", channel=9, note=38, velocity=0), "TD-25")
    page.wait_for_function("!document.querySelector('#inputs .tile[data-input=snare]').classList.contains('lit')", timeout=2000)
    assert int(page.get_attribute(_tile("snare"), "data-n")) == before + 1  # the release isn't a press
    _cc(app, 7, 127)
    bar = "document.querySelector('#inputs .tile[data-input=expression] .tile-bar i').style.height"
    page.wait_for_function(f"{bar} === '100%'", timeout=2000)
    assert not errors


def test_hidden_bank_pedal_switches_bank_and_deselects(ui):
    """Review 1: a pedal in a bank that isn't showing switches the Bank shown to it and selects nothing."""
    page, app, root, errors = ui
    go(page, "midi")
    page.click(_tile("blackout"))
    page.wait_for_selector("#inp-panel #inp-name")
    _pc(app, 12)  # Next step: bank 2
    page.wait_for_selector(_tile("next_step"))
    assert "on" in page.get_attribute("#inputs [data-device=fcb1010] [data-bank='2']", "class")
    assert page.locator("#inputs .tile.selected").count() == 0
    assert page.locator("#inp-panel #inp-name").count() == 0
    assert not errors


def test_panel_rename_move_does_test_remove(ui):
    page, app, root, errors = ui
    app.engine.set_drum(True)
    go(page, "midi")
    page.click(_tile("tom_2"))
    page.wait_for_selector("#inp-panel #inp-name")
    assert page.locator(_tile("tom_2") + ".selected").count() == 1
    page.click("#inp-panel .does-picker > summary")
    page.wait_for_selector("#inp-panel [data-does=next_song]")
    assert page.locator("#inp-panel [data-does=grand_master]").count() == 0  # faders: CC / OSC only
    page.check("#inp-panel [data-does=flash] input[type=checkbox]")
    page.click("#inp-panel [data-does=flash] .does-target summary")
    page.check("#inp-panel [data-does=flash] .does-target [data-item=bar_1]")
    page.click("#inp-panel .does-picker > summary")  # close: saved
    assert _wait(page, lambda: any(m.action == "flash" and m.params.get("fixtures") == ["bar_1"]
                                   for m in app.router.map.inputs_for("tom_2")))
    page.wait_for_selector("#inp-panel .does-chip[data-does=flash]")
    assert "bar_1" in page.inner_text("#inp-panel .does-chip[data-does=flash]")
    app.engine.flashes.clear()
    page.click("#inp-test")
    assert _wait(page, lambda: "bar_1" in app.engine.flashes)
    page.click("#inp-panel button:has-text('Calibrate')")  # drum pads: calibration in the panel
    page.wait_for_selector("#input-edit .card")
    page.fill("#inp-name", "Rack tom")
    page.press("#inp-name", "Tab")
    assert _wait(page, lambda: any(i.name == "Rack tom" for i in app.router.inputs.inputs.values()))
    page.wait_for_selector("#inputs .tile:has-text('Rack tom')")
    new_id = next(k for k, i in app.router.inputs.inputs.items() if i.name == "Rack tom")
    page.click(_tile(new_id))
    page.wait_for_selector("#inp-device")
    page.click("#inp-panel .does-chip[data-does=flash] button")  # remove the chip
    assert _wait(page, lambda: not any(m.action == "flash" and not m.from_kit for m in app.router.map.inputs_for(new_id)))
    page.wait_for_selector("#inp-device")
    page.on("dialog", lambda d: d.accept())
    page.click("#inp-remove")
    assert _wait(page, lambda: new_id not in app.router.inputs.inputs)
    page.wait_for_selector(_tile(new_id), state="detached")
    assert not errors


def test_panel_move_to_another_device(ui):
    page, app, root, errors = ui
    go(page, "midi")
    page.click(_tile("haze_boost"))
    page.wait_for_selector("#inp-device")
    page.select_option("#inp-device", "td25")  # Move: the input goes to the other device's card
    assert _wait(page, lambda: app.router.inputs.inputs["haze_boost"].device == "td25")
    page.wait_for_selector("#inputs [data-device=td25] .tile[data-input=haze_boost]")
    assert not errors


def test_heard_suggest_add_and_select(ui):
    """Acceptance: a pad that isn't set up shows at the bottom with the device picked; one tap adds it, selected."""
    page, app, root, errors = ui
    go(page, "midi")
    page.wait_for_selector(_tile("snare"))
    _hit(app, 61)
    row = "#heard-rows [data-heard$='|note|10|61']"
    page.wait_for_selector(row)
    assert page.locator(f"{row} .chip-btn.on[data-dev=td25]").count() == 1  # device guessed from the channel
    assert page.input_value(f"{row} input[aria-label=Name]")
    assert page.inner_text(f"{row} .sug") == "suggested"
    page.fill(f"{row} input[aria-label=Name]", "Low tom")
    assert page.inner_text(f"{row} .sug") == ""
    page.click(f"{row} [data-act=add]")
    page.wait_for_selector(_tile("low_tom") + ".selected")
    page.wait_for_selector(row, state="detached")
    assert page.input_value("#inp-name") == "Low tom"
    assert app.router.inputs.inputs["low_tom"].device == "td25"
    assert not errors


def test_heard_add_ticked_and_drag(ui):
    page, app, root, errors = ui
    page.set_viewport_size({"width": 1280, "height": 2400})  # the card and the list both on screen for the drag
    go(page, "midi")
    page.wait_for_selector(_tile("snare"))
    for n in (62, 63, 64):
        _hit(app, n)
    rows = [f"#heard-rows [data-heard$='|note|10|{n}']" for n in (62, 63, 64)]
    for r in rows:
        page.wait_for_selector(r)
    page.check(f"{rows[0]} input[type=checkbox]")
    page.check(f"{rows[1]} input[type=checkbox]")
    assert page.inner_text("#heard-add-ticked") == "Add ticked to TD-25 kit"
    page.click("#heard-add-ticked")
    page.wait_for_selector(rows[0], state="detached")
    page.wait_for_selector(rows[1], state="detached")  # v24 (#73): at once, before the answer
    assert _wait(page, lambda: sum(1 for i in app.router.inputs.inputs.values()
                                   if i.device == "td25" and i.numbers[0] in (62, 63)) == 2)
    page.wait_for_selector("#inputs .tile.selected")  # the cards are redrawn with the new tiles before the drag
    page.wait_for_timeout(300)
    page.drag_and_drop(f"{rows[2]} td:nth-child(3)", "#inputs [data-device=fcb1010]")  # drag (by the message) onto another card
    page.wait_for_selector(rows[2], state="detached")
    assert _wait(page, lambda: any(i.device == "fcb1010" and i.numbers == [64] for i in app.router.inputs.inputs.values()))
    assert not errors


def test_ignore_gig_lock_and_reset_counts(ui):
    page, app, root, errors = ui
    go(page, "midi")
    _hit(app, 65)
    row = "#heard-rows [data-heard$='|note|10|65']"
    page.wait_for_selector(row)
    page.click(f"{row} [data-act=ignore]")
    page.wait_for_selector(row, state="detached")
    _hit(app, 38)
    page.wait_for_function("+document.querySelector('#inputs .tile[data-input=snare]').dataset.n > 0")
    app.set_gig_lock(True)
    _hit(app, 66)  # the list keeps filling under gig lock; nothing can be added
    row = "#heard-rows [data-heard$='|note|10|66']"
    page.wait_for_selector(row)
    page.wait_for_function(f"document.querySelector(\"{row} [data-act=add]\").disabled")
    assert page.is_visible("#heard-locked")
    page.wait_for_function("document.querySelector('#inputs [data-listen=td25], #inputs [data-listen]').disabled")
    page.click(_tile("snare"))
    page.wait_for_selector("#inp-name[disabled]")  # the panel is read-only
    assert page.locator("#inp-panel .does-picker, #inp-remove, #inp-learn").count() == 0
    n = int(page.get_attribute(_tile("snare"), "data-n"))
    _hit(app, 38)  # tiles still light and count
    page.wait_for_function(f"+document.querySelector('#inputs .tile[data-input=snare]').dataset.n === {n + 1}")
    page.click("#counts-reset")  # allowed under gig lock
    page.wait_for_function("document.querySelector('#inputs .tile[data-input=snare]').dataset.n === '0'")
    assert app.input_counts()["snare"]["count_total"] >= 2
    assert page.inner_text("#counts-since")
    assert not errors


def test_listen_for_new(ui):
    page, app, root, errors = ui
    go(page, "midi")
    page.click("#inputs [data-listen=fcb1010]")
    page.wait_for_selector("#inputs [data-device=fcb1010].listening .badge.listening")
    _pc(app, 40)
    _pc(app, 41)
    assert _wait(page, lambda: len((app.listening() or {}).get("added", [])) == 2)
    last = app.listening()["added"][-1]
    page.wait_for_selector(_tile(last) + ".selected")  # the last tile added is selected
    assert page.locator("#heard-rows [data-heard$='|program_change|1|40']").count() == 0
    page.click("#inputs [data-listen-done=fcb1010]")
    page.wait_for_selector("#inputs [data-device=fcb1010].listening", state="detached")
    assert app.listening() is None
    page.click("#inputs [data-listen=td25]")
    assert _wait(page, lambda: app.listening() is not None)
    go(page, "shows")  # leaving the page ends it
    assert _wait(page, lambda: app.listening() is None)
    assert not errors


def test_mappings_read_like_words(ui):
    page, *_ = ui
    go(page, "midi")
    page.wait_for_selector(_tile("snare") + " .tile-does")
    text = page.inner_text(_tile("snare") + " .tile-does")
    page.click(_tile("snare"))
    page.wait_for_selector("#inp-panel .does-chip")
    text += " " + page.inner_text("#inp-panel .does-chips")
    assert "['" not in text and "=" not in text and "Drum flash" in text and " ms" not in text


@pytest.mark.parametrize("width", [1200, 1600, 390])
def test_fits(ui, width):
    page, app, root, errors = ui
    page.set_viewport_size({"width": width, "height": 900})
    go(page, "midi")
    _hit(app, 61)
    page.wait_for_selector("#heard-rows tr")
    page.wait_for_selector(_tile("snare"))
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), width
    page.click(_tile("snare"))
    page.wait_for_selector("#inp-name")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), width
    if width == 390:  # the panel is a sheet at the bottom
        box = page.eval_on_selector("#inp-panel",
                                    "e => [e.getBoundingClientRect().bottom, getComputedStyle(e).position]")
        assert box[1] == "fixed" and abs(box[0] - 900) < 2
        page.click("#inp-close")
    assert not errors


def test_layout_picker_rename_sort_and_clear(ui):
    """Fixes after v17: the ⋯ Layout picker and Rename device work (inputs kept); each card sorts by layout order,
    number or A–Z; Clear empties the Heard list."""
    page, app, root, errors = ui
    go(page, "midi")
    page.wait_for_selector(_tile("snare"))
    fcb = "#inputs [data-device=fcb1010]"
    page.click(f"{fcb} .row-more > summary")
    page.select_option(f"{fcb} [data-layout]", "grid")
    assert _wait(page, lambda: app.router.inputs.devices["fcb1010"].layout == "grid")
    page.wait_for_selector(f"{fcb} .tiles")
    assert page.locator(f"{fcb} [data-bank]").count() == 0  # a grid: no banks
    assert page.locator(f"{fcb} .tile[data-input]").count() == 16
    page.on("dialog", lambda d: d.accept("Pedals"))
    page.click(f"{fcb} .row-more > summary")
    page.click(f"{fcb} .row-more button:has-text('Rename device')")
    assert _wait(page, lambda: app.router.inputs.devices["fcb1010"].name == "Pedals")
    assert len(app.router.inputs.devices["fcb1010"].inputs) == 16
    kit = "#inputs [data-device=td25]"
    page.select_option(f"{kit} [data-sort]", "name")
    names = page.eval_on_selector_all(f"{kit} .tile[data-input] .tile-name", "ts => ts.map(t => t.textContent)")
    assert names == sorted(names, key=str.lower) and len(names) == 12
    page.select_option(f"{kit} [data-sort]", "number")
    msgs = page.eval_on_selector_all(f"{kit} .tile[data-input] .tile-msg", "ts => ts.map(t => +t.textContent.split(' ')[1])")
    assert msgs == sorted(msgs)
    page.reload()
    page.wait_for_selector("body.ready")
    go(page, "midi")
    assert page.input_value(f"{kit} [data-sort]") == "number"  # remembered
    for n in (61, 62):
        _hit(app, n)
    page.wait_for_selector("#heard-rows tr >> nth=1")
    app.seen.rows[next(k for k, r in app.seen.rows.items() if r["number"] == 62)]["mapped"] = True
    page.click("#heard-clear")
    page.wait_for_selector("#heard-rows tr", state="detached")
    assert page.is_visible(".heard-empty")
    assert not errors


def test_heard_add_once_at_once_and_back_on_refusal(ui):
    """#73: a double press sends one request; the row leaves Heard at once (before the answer) and comes back if the
    server refuses."""
    page, app, root, errors = ui
    go(page, "midi")
    page.wait_for_selector(_tile("snare"))
    _hit(app, 67)
    row = "#heard-rows [data-heard$='|note|10|67']"
    page.wait_for_selector(row)
    page.evaluate("""() => { window._adds = 0; const f = window.fetch; window.fetch = async (u, o) => {
      if (String(u).includes('/api/midi/seen') && o && o.method === 'POST' && String(o.body).includes('add_many')) {
        window._adds++; await new Promise((r) => setTimeout(r, 400)); }
      return f(u, o); }; }""")
    page.dblclick(f"{row} [data-act=add]")
    assert page.locator(row).count() == 0  # gone at once, while the request is still on its way
    assert _wait(page, lambda: any(i.numbers == [67] for i in app.router.inputs.inputs.values()))
    page.wait_for_selector("#inputs .tile.selected")
    page.wait_for_timeout(500)
    assert page.evaluate("window._adds") == 1
    _hit(app, 68)
    row = "#heard-rows [data-heard$='|note|10|68']"
    page.wait_for_selector(row)
    page.evaluate("""() => { const f = window.fetch; window.fetch = async (u, o) => {
      if (String(u).includes('/api/midi/seen') && o && o.method === 'POST' && String(o.body).includes('add_many'))
        return new Response(JSON.stringify({ error: 'refused for the test' }),
          { status: 409, headers: { 'Content-Type': 'application/json' } });
      return f(u, o); }; }""")
    page.click(f"{row} [data-act=add]")
    page.wait_for_function(f"!!document.querySelector(\"{row}\") && !document.querySelector(\"{row} [data-act=add]\").disabled")
    assert page.inner_text(f"{row} [data-act=add]") == "Add"
    page.wait_for_timeout(1300)  # the next Heard poll keeps it
    assert page.locator(row).count() == 1
    assert not errors
