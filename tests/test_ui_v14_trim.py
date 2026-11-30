# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v14 Part B in the browser: the Head trim strip on the Autopilot page (under Darkness, not inside the settings) sets
one Width / Throw for the whole rig, live; double-click and Reset put it back to 0; it works under gig lock; it fits a
phone; the 3D window has no per-head trim menu."""

from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures
from test_ui_v13_setup import _wait
from test_ui_v13_view3d import open3d

from dmx_suite.headtrim import TRIM


def _slide(page, sel, v):
    page.eval_on_selector(sel, "(e, v) => { e.value = v; e.dispatchEvent(new Event('input', { bubbles: true })); }", v)


def test_strip_sets_the_rig_trim(ui):
    page, app, root, errors = ui
    go(page, "autopilot")
    page.wait_for_selector("#trim-width")
    assert page.is_visible("#ride-trim") and page.is_visible("#trim-throw")  # on the page, not in the settings
    assert page.locator("#ap-settings #ride-trim").count() == 0
    _slide(page, "#trim-width", -60)
    assert _wait(page, lambda: TRIM.target[0] == -60)
    page.wait_for_function("document.querySelector('#trim-width-v').textContent === '-60'")
    # a state-feed frame made before the change landed (old value) must not move the slider back
    page.evaluate("""async () => { const m = await import('/static/js/views/autopilot.js');
      m.__drawTrimForTest?.({ width: 0, throw: 0, clamping: [] }); }""")
    assert page.input_value("#trim-width") == "-60" and page.inner_text("#trim-width-v") == "-60"
    app.set_gig_lock(True)  # a performance trim: still works
    _slide(page, "#trim-throw", 50)
    assert _wait(page, lambda: TRIM.target == (-60, 50))
    page.dblclick("#trim-width")  # back to 0
    assert _wait(page, lambda: TRIM.target == (0, 50))
    page.click("#trim-reset")
    assert _wait(page, lambda: TRIM.target == (0, 0))
    app.set_gig_lock(False)
    if app._trim_pending is not None:
        app._trim_pending.cancel()
    # a change from elsewhere (MIDI) shows on the page
    app.set_head_trim(width=25, save=False)
    page.wait_for_function("document.querySelector('#trim-width').value === '25'")
    assert not errors


def test_strip_on_a_phone(ui):
    page, app, root, errors = ui
    page.set_viewport_size({"width": 390, "height": 844})
    go(page, "autopilot")
    page.wait_for_selector("#trim-width")
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    box = page.locator("#trim-width").bounding_box()
    assert box["width"] > 150  # the slider gets the width
    assert not errors


def test_no_trim_menu_in_the_3d_window(ui):
    page, app, root, errors = ui
    open3d(page)
    assert page.evaluate("window.__v3d.lightMenu === undefined")
    page.evaluate("window.__v3d.select(['mh_a'])")
    assert page.locator("#v3d-lightmenu").count() == 0
    assert not errors
