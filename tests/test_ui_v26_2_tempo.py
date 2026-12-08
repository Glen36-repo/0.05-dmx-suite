# ruff: noqa: F811 - pytest fixtures imported from test_ui are used as arguments
"""v26.2 Input Monitor tempo panel: the groove seed's settings and what it's waiting for."""

import pytest
from test_ui import browser, go, ui  # noqa: F401,F811 - pytest fixtures

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")


def test_groove_seed_settings_and_waiting_for(ui):
    page, app, root, _ = ui
    go(page, "monitor")
    page.select_option("#tempo-source", "drums")
    page.wait_for_function("document.querySelector('#tempo-wait').textContent.startsWith('Waiting for: no kick/snare')")
    page.click("#tempo-params-btn")
    box = page.locator("#tempo-params input[data-param=auto_seed]")
    box.wait_for()
    assert box.is_checked()
    assert "Tempo from the groove" in page.inner_text("#tempo-params")
    for k, label in (("bpm_min", "Slowest BPM"), ("bpm_max", "Fastest BPM"), ("auto_seed_beats", "Steady beats to lock")):
        assert label in page.inner_text("#tempo-params")
        assert page.locator(f"#tempo-params input[data-param={k}]").count() == 1
    box.uncheck()
    for _ in range(40):
        if app.ctl.tempo.tracker.p.auto_seed is False:
            break
        page.wait_for_timeout(50)
    assert app.ctl.tempo.tracker.p.auto_seed is False
    page.wait_for_function("document.querySelector('#tempo-wait').textContent.includes('auto_seed off')")
    page.fill("#tempo-params input[data-param=bpm_max]", "200")
    page.press("#tempo-params input[data-param=bpm_max]", "Enter")
    page.locator("#tempo-params input[data-param=bpm_max]").blur()
    for _ in range(40):
        if app.ctl.tempo.tracker.p.bpm_max == 200:
            break
        page.wait_for_timeout(50)
    assert app.ctl.tempo.tracker.p.bpm_max == 200
    page.click("#tempo-params button.mini")
    page.wait_for_selector("text=Tempo settings saved to the rig")
    saved = app.store.read("rig", app.names[0])["tempo"]
    assert saved["auto_seed"] is False and saved["bpm_max"] == 200
