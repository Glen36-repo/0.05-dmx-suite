# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v10 in the browser: intensity curves on the Rig page, the simulator display chain, match wizard, fade test,
layout size / shape."""

import pytest
import yaml
from test_ui import browser, fixtures_page, go, ui  # noqa: F401 - pytest fixtures


def _until(page, check, n=400):  # v12: several saves (and toasts) per edit, so poll the file
    for _ in range(n):
        if check():
            return True
        page.wait_for_timeout(25)
    return check()


def test_rig_page_output_curve(ui):
    page, app, root, errors = ui
    fixtures_page(page, "rig")
    page.wait_for_selector("#fx-curves tr[data-type=lcb803]")
    row = page.locator("#fx-curves tr[data-type=lcb803]")
    assert row.locator("svg.curve-graph").count() == 1
    row.locator("select").select_option("square")
    page.wait_for_selector("#fx-curves tr[data-type=lcb803] .warn-text:not(:empty)")  # 8-bit + curve warning
    old_row = row.element_handle()
    page.click("#fx-rig-save")  # v12: the curve is already saved; Save rig writes the same value

    def curves():
        return yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8")).get("curves")

    assert _until(page, lambda: curves() == {"lcb803": {"output": "square"}})
    assert _until(page, lambda: app.engine.rig.output_curve("bar_1") == "square")  # live
    # the toast shows before the page reloads the rig and redraws the form: edit the redrawn row
    page.wait_for_function("r => !r.isConnected", arg=old_row)
    row = page.locator("#fx-curves tr[data-type=lcb803]")
    row.locator("select").select_option("")  # back to the type default
    page.click("#fx-rig-save")
    assert _until(page, lambda: curves() is None)
    assert not errors


def test_type_editor_curves(ui):
    page, app, root, errors = ui
    fixtures_page(page, "types")
    page.select_option("#fx-type-pick", "starcolor72")
    labels = page.locator("#fx-type .form label.field")
    out = labels.filter(has_text="Output curve").locator("select")
    out.select_option("s_curve")
    labels.filter(has_text="Minimum on").locator("input").fill("2")
    page.click("#fx-type-save")  # v12: the curve and minimum on also save on their own

    def ty():
        return yaml.safe_load((root / "fixtures.yaml").read_text(encoding="utf-8"))["types"]["starcolor72"]

    assert _until(page, lambda: ty().get("output_curve") == "s_curve" and ty().get("min_on") == 2)
    assert _until(page, lambda: app.engine.rig.patch.types["starcolor72"].min_on == 0.02)
    assert not errors


def test_simulator_gain_glow_dark_room(ui):
    page, app, root, errors = ui
    go(page, "live")
    page.wait_for_selector("#live-grid .lightgrid .cell")
    assert page.eval_on_selector("#live-grid", "e => e.classList.contains('dark-room')")  # default on
    from dmx_suite.look import FixtureLook, Look

    app.engine.set_look(Look(fixtures={"wash_l": FixtureLook(colour={"red": 0.25, "green": 0.25, "blue": 0.25})}))
    sel = "#live-grid [data-id='wash_l'] .cell"
    base = "rgb(137, 137, 137)"  # 25 % light -> sRGB 137 (v9 drew it at 64)
    page.wait_for_function(f"document.querySelector(\"{sel}\").style.fill === '{base}'")
    frame = bytes(app.engine.frames[0])
    page.fill("#sim-gain", "1")
    page.dispatch_event("#sim-gain", "input")
    page.wait_for_function(f"document.querySelector(\"{sel}\").style.fill === 'rgb(188, 188, 188)'")  # +1 stop = 50 %
    glow = page.evaluate("Math.max(...[...document.querySelectorAll('#live-grid .glows .glow')].map(c => +c.style.opacity || 0))")
    assert glow > 0
    app.engine.tick()
    assert bytes(app.engine.frames[0]) == frame  # screen settings never reach DMX
    page.click("#sim-dark")
    assert not page.eval_on_selector("#live-grid", "e => e.classList.contains('dark-room')")
    page.reload()
    page.wait_for_selector("body.ready")
    go(page, "live")
    assert page.input_value("#sim-gain") == "1"  # kept on this screen
    assert not errors


def test_match_wizard(ui):
    page, app, root, errors = ui
    fixtures_page(page, "rig")
    page.click("#fx-curves [data-match=lcb803]")
    page.wait_for_selector("#match-dialog[open] #match-slider")
    for k in range(3):
        page.fill("#match-slider", "500")  # 25 % light at each step
        page.dispatch_event("#match-slider", "input")
        page.click("#match-next")
        page.wait_for_function(f"document.querySelector('#match-step').textContent.startsWith('Step {k + 2} ')")
    page.wait_for_selector("#match-save")
    page.click("#match-save")
    page.wait_for_function("!document.querySelector('#match-dialog').open")
    t = yaml.safe_load((root / "fixtures.yaml").read_text(encoding="utf-8"))["types"]["lcb803"]
    assert isinstance(t["light_curve"], list) and t["light_curve_backup"] == "linear"
    page.wait_for_selector("#fx-curves [data-match-undo=lcb803]")
    assert not errors


def test_fade_test_panel(ui):
    page, app, root, errors = ui
    fixtures_page(page, "rig")
    page.click("#fx-curves [data-fadetest=lcb803]")
    page.wait_for_selector("#fade-dialog[open] #fade-start")
    page.select_option("#fade-mode", "steps")
    page.click("#fade-start")
    page.wait_for_function("document.querySelector('#fade-now').textContent.startsWith('Now')")
    assert page.locator("#fade-swatches .fade-row").count() == 4
    page.wait_for_selector("#fade-graph .curve-dot")
    page.click("#fade-close")
    page.wait_for_function("!document.querySelector('#fade-dialog').open")
    assert app.fade_test.started is None
    assert not errors


def test_layout_size_and_shape(ui):
    page, app, root, errors = ui
    go(page, "layout")
    page.wait_for_selector("#layout-grid [data-id=wash_l] .cell")
    page.click("#layout-grid [data-id=wash_l] .cell")
    page.wait_for_selector("#layout-grid .size-handle")
    w0 = page.eval_on_selector("#layout-grid [data-id=wash_l] .cell", "e => e.getBBox().width")
    page.fill("#ar-size", "2")
    page.dispatch_event("#ar-size", "input")
    page.select_option("#ar-cell", "circle")
    page.wait_for_selector("#layout-grid [data-id=wash_l] circle.cell")
    w1 = page.eval_on_selector("#layout-grid [data-id=wash_l] .cell", "e => e.getBBox().width")
    assert w1 == pytest.approx(2 * w0, rel=0.02)
    # the drag handle grows it further
    box = page.locator("#layout-grid .size-handle").bounding_box()
    page.mouse.move(box["x"] + 5, box["y"] + 5)
    page.mouse.down()
    page.mouse.move(box["x"] + 60, box["y"] + 60, steps=5)
    page.mouse.up()
    assert page.eval_on_selector("#layout-grid [data-id=wash_l] .cell", "e => e.getBBox().width") > w1
    page.click("#layout-save")
    page.wait_for_selector("#toast:not(.hidden)")
    lay = yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8"))["layout"]["wash_l"]
    assert lay["cell"] == "circle" and lay["size"] > 2
    go(page, "live")  # the Live stage view draws it the same way
    page.wait_for_selector("#live-grid [data-id=wash_l] circle.cell")
    assert not errors
