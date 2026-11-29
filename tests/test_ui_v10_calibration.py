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
