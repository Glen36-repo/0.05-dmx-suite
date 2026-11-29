# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""Calibration fixes in the browser: aim a wide beam by its edges, and each head's mount on the Heads page pads
and at the top of the wizard's Aim step."""

import pytest
from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures


def click_pad(page, x, up):
    page.locator("#cal-pad").scroll_into_view_if_needed()
    box = page.locator("#cal-pad").bounding_box()
    page.mouse.click(box["x"] + x * box["width"], box["y"] + (1 - up) * box["height"])


def test_wide_beam_edges(ui):
    page, app, _root, errors = ui
    app.calibration.action({"action": "stage", "width": 6, "depth": 4})
    app.calibration.action({"action": "marks", "standard": True})
    go(page, "heads")
    page.click("#cal-open")
    page.click("[data-step='aim']")
    page.click("[data-cell='mh_a|M1']")
    page.wait_for_function("document.querySelector(\"[data-cell='mh_a|M1']\")?.classList.contains('on')")
    page.click("#cal-wide")
    page.wait_for_selector("#cal-wide-help")
    assert page.is_disabled("#cal-edge-aim") and page.locator("#cal-aim").count() == 0
    click_pad(page, 0.25, 0.6)
    page.click("#cal-edge")
    click_pad(page, 0.35, 0.7)
    page.click("#cal-edge")
    assert page.locator("#cal-pad .pt.edge").count() == 2
    assert "2" in page.inner_text("#cal-edge-aim")
    page.click("#cal-edge-aim")
    page.wait_for_function("document.querySelector(\"[data-cell='mh_a|M1']\").classList.contains('done')")
    pan, tilt = app.calibration.status()["aims"]["mh_a"]["M1"]
    assert pan == pytest.approx(0.30, abs=0.01) and tilt == pytest.approx(0.65, abs=0.01)
    assert not errors


def test_mount_on_the_heads_page_and_in_the_wizard(ui):
    page, app, _root, errors = ui
    go(page, "heads")
    sel = page.locator("select[data-head-mount='mh_a']")
    sel.select_option("hung")
    page.wait_for_function("document.querySelector(\"[data-pad='mh_a'] .area\")?.classList.contains('flip')")
    assert app.engine.rig.head_mount("mh_a") == "hung"
    assert page.locator("select[data-head-mount='mh_a']").input_value() == "hung"  # rebuilt pad keeps it
    app.calibration.action({"action": "stage", "width": 6, "depth": 4})
    app.calibration.action({"action": "marks", "standard": True})
    page.click("#cal-open")
    page.click("[data-step='aim']")
    wiz = page.locator(".cal-mounts select[data-mount='mh_a']")
    assert wiz.input_value() == "hung"
    page.locator(".cal-mounts select[data-mount='mh_b']").select_option("side_r")
    for _ in range(50):
        if app.engine.rig.mount.get("mh_b"):
            break
        page.wait_for_timeout(100)
    assert app.engine.rig.mount == {"mh_a": "hung", "mh_b": "side_r"}
    assert not errors


def test_three_standard_marks_and_picking_another_fit(ui):
    page, app, _root, errors = ui
    from test_calibration import TRUE

    app.calibration.action({"action": "stage", "width": 6, "depth": 4})
    go(page, "heads")
    page.click("#cal-open")
    page.click("[data-step='marks']")
    page.select_option("#cal-count", "3")
    page.click("#cal-standard")
    page.wait_for_selector("#cal-pad")
    assert set(app.calibration.status()["marks"]) == {"M1", "M2", "M3"}
    assert page.locator("[data-cell^='mh_a|']").count() == 3
    alt = TRUE["mh_b"].to_dict()
    app.calibration.solved = {"mh_a": {"pose": TRUE["mh_a"].to_dict(), "mount": "hung", "error_cm": 0.0, "marks": {},
                                       "flagged": [], "marks_used": 3, "refined": False, "warnings": [],
                                       "alternatives": [alt]}}
    page.click("#cal-close")  # opening again reads the solve made above
    page.click("#cal-open")
    page.click("[data-step='solve']")
    page.wait_for_selector("[data-alt='mh_a|0']")
    page.click("[data-alt='mh_a|0']")
    page.wait_for_function("document.querySelector(\"[data-alt='mh_a|0']\")?.textContent.includes('-2.0')")
    assert app.calibration.solved["mh_a"]["pose"]["pos"] == alt["pos"]
    assert not errors
