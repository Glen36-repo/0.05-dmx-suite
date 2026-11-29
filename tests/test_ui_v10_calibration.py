# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v10 item 12 in the browser: Heads > Calibrate heads - marks redraw while typing (focus kept, duplicate names
block Save), every aimed head goes to the mark picked in the aim grid, above-mark / back-wall marks."""

from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures


def open_marks(page, app):
    app.calibration.action({"action": "stage", "width": 6, "depth": 4})
    app.calibration.action({"action": "marks", "standard": True})
    go(page, "heads")
    page.click("#cal-open")
    page.click("[data-step='marks']")
    page.wait_for_selector("#cal-marks-frame svg")


def mark_xy(page, name):
    """Where the top view puts a mark's label (its text element's x / y)."""
    return page.evaluate("""n => { const t = [...document.querySelectorAll('#cal-marks-frame .cal-frame text')]
      .find(e => e.textContent.split(' ')[0] === n); return t ? [+t.getAttribute('x'), +t.getAttribute('y')] : null; }""", name)


def test_marks_move_while_typing_and_keep_focus(ui):
    page, app, _root, errors = ui
    open_marks(page, app)
    before = mark_xy(page, "M1")
    x = page.locator("[data-mark-k='0.x']")
    x.click()
    x.press("Control+a")
    x.type("-2.5")
    after = mark_xy(page, "M1")
    assert abs(after[0] - (before[0] - 1.5)) < 1e-6 and after[1] == before[1]
    assert page.evaluate("document.activeElement.dataset.markK") == "0.x"  # still typing in the same box
    name = page.locator("[data-mark-name='0']")
    name.click()
    name.press("End")
    name.type("a")
    assert mark_xy(page, "M1a") is not None and mark_xy(page, "M1") is None
    assert page.evaluate("document.activeElement.dataset.markName") == "0"
    assert not errors


def test_duplicate_mark_names_block_save(ui):
    page, app, _root, _errors = ui
    open_marks(page, app)
    name = page.locator("[data-mark-name='1']")
    name.fill("M1")
    page.wait_for_selector("#cal-dup:not(.hidden)")
    assert "M1" in page.inner_text("#cal-dup")
    assert page.is_disabled("#cal-save-marks")
    assert page.locator("[data-mark-name].dup").count() == 2
    name.fill("M9")
    page.wait_for_selector("#cal-dup.hidden", state="attached")
    assert not page.is_disabled("#cal-save-marks")
    page.click("#cal-save-marks")
    page.wait_for_selector("#cal-pad")
    assert set(app.calibration.status()["marks"]) == {"M1", "M9", "M3", "M4"}


def on(page, cell):
    page.wait_for_function(f"document.querySelector(\"[data-cell='{cell}']\")?.classList.contains('on')")


def test_aim_click_lights_every_head_aimed_at_the_mark(ui):
    page, app, _root, errors = ui
    act = app.calibration.action
    act({"action": "stage", "width": 6, "depth": 4})
    act({"action": "marks", "standard": True})
    act({"action": "aim", "fixture": "mh_b", "mark": "M1", "pan": 0.31, "tilt": 0.62})
    act({"action": "aim", "fixture": "mh_b", "mark": "M3", "pan": 0.35, "tilt": 0.7})
    act({"action": "skip", "fixture": "mh_b", "mark": "M2"})
    act({"action": "aim", "fixture": "mh_a", "mark": "M1", "pan": 0.2, "tilt": 0.6})
    go(page, "heads")
    page.click("#cal-open")
    page.click("[data-step='aim']")
    app.engine.override_position("mh_a", 0.9, 0.9)  # wherever the head was left
    page.click("[data-cell='mh_a|M1']")
    on(page, "mh_a|M1")
    page.wait_for_function("document.querySelector('#cal-pos').textContent.startsWith('20.00')")  # the pad follows
    assert app.calibration.lit == ["mh_a", "mh_b"]
    assert app.engine.position_override["mh_b"] == (0.31, 0.62)
    assert app.engine.position_override["mh_a"] == (0.2, 0.6)  # its own saved aim at M1
    cell = page.locator("[data-cell='mh_b|M2']")
    assert cell.inner_text() == "skipped" and "skipped" in cell.get_attribute("class")
    page.click("[data-cell='mh_a|M2']")
    on(page, "mh_a|M2")
    assert app.calibration.lit == ["mh_a"]  # mh_b skipped M2: dark
    app.engine.override_position("mh_a", 0.6, 0.4)  # the person dragging the pad
    page.click("#cal-aim")  # aim, then on to the next mark: the heads aimed at M3 come too
    on(page, "mh_a|M3")
    page.wait_for_function("document.querySelector(\"[data-cell='mh_a|M2']\").classList.contains('done')")
    assert app.calibration.lit == ["mh_a", "mh_b"] and app.engine.position_override["mh_b"] == (0.35, 0.7)
    cell.click()  # click to aim anyway
    on(page, "mh_b|M2")
    assert app.calibration.lit == ["mh_b", "mh_a"]  # mh_a is aimed at M2 now
    assert app.engine.position_override["mh_a"] == (0.6, 0.4)
    assert not errors
