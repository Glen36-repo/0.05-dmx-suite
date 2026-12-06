# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v12 item 7.2 in the browser: Skip on the curve Match wizard, Skip / Back on the fault finder, Back / Skip on
the Calibrate heads steps."""

import yaml
from test_ui import browser, fixtures_page, go, open_cal, ui  # noqa: F401 - pytest fixtures
from test_ui_v5 import open_ui  # noqa: F401 - pytest fixture


def test_match_wizard_skip(ui):
    page, app, root, errors = ui
    fixtures_page(page, "types")  # v15: Match / Fade test are on the fixture type's Intensity curve card
    page.select_option("#fx-type-pick", "lcb803")
    page.click("#fx-curve-card [data-match=lcb803]")
    page.wait_for_selector("#match-dialog[open] #match-slider")
    page.click("#match-skip")  # step 1 (10 %) can't be judged: skipped
    page.wait_for_function("document.querySelector('#match-step').textContent.startsWith('Step 2')")
    assert "1 skipped" in page.inner_text("#match-dialog")
    page.click("#match-back")  # back to the skipped step: Back doesn't match it
    page.wait_for_selector("#match-skipped")
    page.click("#match-next")
    for k in range(2):
        page.wait_for_function(f"document.querySelector('#match-step').textContent.startsWith('Step {k + 2} ')")
        page.fill("#match-slider", "500")
        page.dispatch_event("#match-slider", "input")
        page.click("#match-next")
    page.wait_for_selector("#match-save")
    page.fill("#match-slider", "500")
    page.dispatch_event("#match-slider", "input")
    page.click("#match-save")
    page.wait_for_function("!document.querySelector('#match-dialog').open")
    t = yaml.safe_load((root / "fixtures.yaml").read_text(encoding="utf-8"))["types"]["lcb803"]
    assert isinstance(t["light_curve"], list)
    assert not errors


def test_fault_find_skip_and_back(open_ui):
    from test_v5_checks import FakeProbe, FakeRegistry

    page, app, p = open_ui
    app.registry = FakeRegistry("COM_NONE")
    app.health_probe = FakeProbe(latency=1, suspend_plan=False)
    go(page, "monitor")
    page.click("#ff-open")
    page.wait_for_function("document.querySelector('#ff-text').textContent.includes('auto / sound')")
    page.click("#ff-answers button:has-text('Yes')")
    page.wait_for_function("document.querySelector('#ff-where').textContent === 'Step 1 of 5'")
    page.click("#ff-answers [data-answer=skip]")
    page.wait_for_function("document.querySelector('#ff-where').textContent === 'Step 2 of 5'")
    assert "cycle: skipped" in page.inner_text("#ff-history")
    page.click("#ff-back")
    page.wait_for_function("document.querySelector('#ff-where').textContent === 'Step 1 of 5'")
    assert "skipped" not in page.inner_text("#ff-history")


def test_calibration_back_and_skip_step(ui):
    page, app, root, errors = ui
    go(page, "heads")
    open_cal(page)
    page.wait_for_selector("#calibrate:not(.hidden) #cal-width")
    assert page.is_disabled("#cal-back")
    page.click("#cal-skip")  # to Marks without saving the stage
    page.wait_for_selector("#cal-steps [data-step=marks].on")
    page.click("#cal-back")
    page.wait_for_selector("#cal-steps [data-step=stage].on")
    assert not errors
