# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v15 Part A item 1 in the browser: the AUTOPILOT key (state, tap, quick menu, gig lock), the status strip as dots
and names (fps on Engine, reasons on warn / bad, the detail in the tooltip), the Live stage bar without Dark room /
Stage / Follow, and Follow drag still working in the 3D window."""

import re

from test_ui import _Unplugged, browser, go, ui  # noqa: F401 - pytest fixtures
from test_ui_v9 import calibrated
from test_ui_v13_setup import _wait
from test_ui_v13_view3d import open3d


def _state(page):
    return page.inner_text("#ap-btn-state")


def test_key_shows_the_set_and_countdown_and_toggles(ui):
    page, app, root, errors = ui
    assert app.autopilot.st.on is False
    page.wait_for_function("document.querySelector('#ap-btn-state').textContent === 'OFF'")
    assert not page.eval_on_selector("#ap-btn", "e => e.classList.contains('on')")
    page.click("#ap-btn")  # tap = on
    assert _wait(page, lambda: app.autopilot.st.on)
    page.wait_for_function("document.querySelector('#ap-btn').classList.contains('on')")
    page.wait_for_function("/^(LOW|MID|HIGH) · \\d+:\\d\\d$/.test(document.querySelector('#ap-btn-state').textContent)")
    assert re.match(r"^(LOW|MID|HIGH) · \d+:\d\d$", _state(page))
    page.click("#ap-btn")  # tap again = off
    assert _wait(page, lambda: not app.autopilot.st.on)
    page.wait_for_function("document.querySelector('#ap-btn-state').textContent === 'OFF'")
    assert not errors


def test_quick_menu_and_gig_lock(ui):
    page, app, root, errors = ui
    page.click("#ap-btn")
    assert _wait(page, lambda: app.autopilot.st.on)
    app.set_gig_lock(True)  # performance controls: still work
    page.click("#ap-btn", button="right")
    page.wait_for_selector("#ap-menu:not(.hidden)")
    page.click("#ap-menu [data-ap-menu=high]")
    assert _wait(page, lambda: app.autopilot.st.mood == "high" and app.autopilot.st.mood_manual)
    page.wait_for_function("document.querySelector('#ap-btn-state').textContent.startsWith('HIGH')")
    page.click("#ap-menu [data-ap-menu=hold]")
    assert _wait(page, lambda: app.autopilot.st.hold)
    page.wait_for_function("document.querySelector('#ap-btn-state').textContent === 'HIGH · HOLD'")
    page.click("#ap-menu [data-ap-menu=hold]")
    assert _wait(page, lambda: not app.autopilot.st.hold)
    before = len(app.autopilot.decisions)
    page.click("#ap-menu [data-ap-menu=next]")
    assert _wait(page, lambda: len(app.autopilot.decisions) > before)
    page.click("#ap-menu [data-ap-menu=auto]")
    assert _wait(page, lambda: not app.autopilot.st.mood_manual)
    page.click("#ap-menu [data-ap-menu=open]")
    page.wait_for_selector("#page-autopilot.on")
    assert page.is_hidden("#ap-menu")
    # long-press opens it too; Esc closes
    box = page.locator("#ap-btn").bounding_box()
    page.mouse.move(box["x"] + 10, box["y"] + 10)
    page.mouse.down()
    page.wait_for_selector("#ap-menu:not(.hidden)", timeout=2000)
    page.mouse.up()
    assert app.autopilot.st.on  # a long-press isn't a tap
    page.keyboard.press("Escape")
    assert page.is_hidden("#ap-menu")
    page.click("#ap-btn")
    assert _wait(page, lambda: not app.autopilot.st.on)  # tap still toggles under gig lock
    assert not errors


def test_haze_key_still_works_on_the_shared_menu_code(ui):
    page, app, root, errors = ui
    page.click("#haze-btn", button="right")
    page.wait_for_selector("#haze-menu:not(.hidden)")
    page.click("#ap-btn", button="right")  # opening the other key's menu closes this one
    page.wait_for_selector("#ap-menu:not(.hidden)")
    assert page.is_hidden("#haze-menu")
    page.keyboard.press("Escape")
    page.click("#haze-btn")
    assert _wait(page, lambda: app.engine.haze.mode != "off")  # Haze has no `on`: it raised before the wait
    assert not errors


def test_status_strip_is_dots_and_names(ui):
    page, app, root, errors = ui
    page.wait_for_selector("#health .tile[data-key^='engine:']")
    eng = page.locator("#health .tile[data-key^='engine:']")
    assert re.search(r"\d+ fps", eng.inner_text())  # Engine keeps its fps
    for key in ("midi:MIDI", "claude:Claude", "screens:Screens"):
        tile = page.locator(f"#health .tile[data-key='{key}']")
        if tile.count():
            d = tile.locator(".muted")
            assert not d.is_visible(), key  # ok / sim / idle: dot + name only
            assert ":" in tile.get_attribute("title")  # the detail is in the tooltip
    # a warn / bad tile keeps its short reason
    bad = page.evaluate("[...document.querySelectorAll('#health .tile')].filter(t => t.querySelector('.dot.warn, .dot.bad'))"
                        ".map(t => t.querySelector('.muted') && getComputedStyle(t.querySelector('.muted')).display)")
    assert all(x != "none" for x in bad)
    assert not errors


def test_status_strip_reason_on_a_warn_tile(ui):
    page, app, root, errors = ui
    app.midi_inputs = _Unplugged()  # MIDI UM-ONE wanted but not plugged in
    tile = "#health .tile[data-key='midi:MIDI UM-ONE']"
    page.wait_for_selector(tile)
    reason = page.locator(f"{tile} .muted")
    assert reason.is_visible() and reason.inner_text().strip()  # warn / bad: the short reason stays
    assert not errors


def test_live_bar_and_dark_room_gone(ui):
    page, app, root, errors = ui
    go(page, "live")
    page.wait_for_selector("#live-grid .lightgrid .cell")
    assert page.locator("#sim-dark, #live-stage, #live-follow").count() == 0
    assert page.locator(".grid-host.dark-room").count() == 0
    assert page.is_visible("#sim-gain") and page.is_visible("#sim-glow") and page.is_visible("#live-centre")
    go(page, "autopilot")
    assert page.locator(".grid-host.dark-room").count() == 0
    assert not errors


def test_follow_drag_in_the_3d_window(ui):
    page, app, root, errors = ui
    calibrated(page, app, root)
    open3d(page)
    page.check("#v3d-follow")
    box = page.locator("canvas").first.bounding_box()
    cx, cy = box["x"] + box["width"] / 2, box["y"] + box["height"] * 0.7
    page.mouse.move(cx, cy)
    page.mouse.down()
    page.mouse.move(cx + 40, cy, steps=6)
    page.wait_for_timeout(200)
    page.mouse.move(cx + 60, cy, steps=3)
    page.mouse.up()
    assert _wait(page, lambda: app.files.palettes.stage.follow is not None)
    page.uncheck("#v3d-follow")
    assert _wait(page, lambda: app.files.palettes.stage.follow is None)
    assert not errors


def test_top_bar_fits_at_each_width(ui):
    page, app, root, errors = ui
    for w in (1200, 1600, 390):
        page.set_viewport_size({"width": w, "height": 900})
        page.wait_for_timeout(150)
        assert page.evaluate("document.documentElement.scrollWidth") <= w, w
        assert page.is_visible("#ap-btn"), w
    assert not errors
