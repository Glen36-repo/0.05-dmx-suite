# ruff: noqa: F811 - pytest fixtures imported from test_ui are used as arguments
"""v11 UI: the DRUM button beside MASTER, the Drum page (settings, lights left out, test hits, notes heard,
the Drum Kit moved from the MIDI page) and the blue outline on the stage view."""

import yaml
from test_ui import browser, go, ui  # noqa: F401,F811 - pytest fixtures


def _wait(page, check, n=400):  # 10 s: the full suite runs browsers in parallel
    for _ in range(n):
        if check():
            return True
        page.wait_for_timeout(25)
    return check()


def _rig(root):
    return yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8"))


def test_drum_button_beside_master_and_stage_outline(ui):
    page, app, root, _ = ui
    page.wait_for_selector("#drum:not(.hidden)")
    assert page.evaluate("document.querySelector('#master').nextElementSibling.id") == "drum"
    page.click("#drum")
    assert _wait(page, lambda: app.engine.drum)
    page.wait_for_selector("#drum.on")
    assert page.evaluate("getComputedStyle(document.querySelector('#drum')).backgroundColor") == "rgb(47, 123, 255)"
    page.wait_for_selector("#live-grid [data-id=bar_1].drum")  # drum lights outlined blue
    page.click("#drum")
    assert _wait(page, lambda: not app.engine.drum)
    page.wait_for_selector("#live-grid [data-id=bar_1]:not(.drum)")


def test_drum_page_settings_and_test_hits(ui):
    page, app, root, _ = ui
    go(page, "drum")
    page.wait_for_selector("#drum-tests [data-hit=snare]")
    page.wait_for_selector("#kit-rows tr[data-input=snare]")  # the Drum Kit is here now (it loads on its own)
    page.click("#drum-tests [data-hit=snare]")  # DRUM off: the hit is ignored
    page.wait_for_function("document.querySelector('#drum-test-result').textContent.includes('DRUM off')")
    page.click("#drum-toggle")
    assert _wait(page, lambda: app.engine.drum)
    page.click("#drum-tests [data-hit=snare]")
    page.wait_for_function("document.querySelector('#drum-test-result').textContent.startsWith('flash bars')")
    page.wait_for_function("[...document.querySelectorAll('#drum-heard li')].some(e => e.textContent.includes('test'))")
    page.fill("#drum-flash-ms", "180")
    page.dispatch_event("#drum-flash-ms", "change")
    assert _wait(page, lambda: (_rig(root).get("drum") or {}).get("flash_ms") == 180)
    page.check("#drum-tail")
    assert _wait(page, lambda: (_rig(root).get("drum") or {}).get("tail") is True)
    assert _wait(page, lambda: app.engine.rig.drum.tail_s == 0.25)


def test_drum_page_exclude_picker(ui):
    page, app, root, _ = ui
    go(page, "drum")
    pk = "#drum-exclude-picker"
    page.wait_for_selector(pk)
    page.click(f"{pk} summary")
    page.check(f"{pk} [data-item=mh_a]")
    page.keyboard.press("Escape")
    assert _wait(page, lambda: "mh_a" in ((_rig(root).get("drum") or {}).get("exclude") or []))
    assert _wait(page, lambda: "mh_a" not in app.engine.rig.drum_lights)
    page.wait_for_function("document.querySelector('#drum-lights').textContent.includes('mh_a')")
