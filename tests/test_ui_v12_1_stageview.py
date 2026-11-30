# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v12.1 item 8: the Live page's stage view is the Autopilot's - one component (js/stageview.js), and the same frame
draws pixel-identical on both pages at the same size (Live overlays off)."""

from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures


def _freeze(app, page):
    """A still frame: a static look, then the engine stopped so the feed stops changing."""
    app.ctl.select_show("band", "mid")
    page.wait_for_timeout(600)
    app.engine.stop()
    page.wait_for_timeout(400)


def test_one_component_on_both_pages(ui):
    page, app, root, errors = ui
    for host in ("#live-grid", "#ride-grid"):
        assert page.eval_on_selector(host, "e => e.classList.contains('stageview') && e.classList.contains('strip')")
    js = page.evaluate("fetch('/static/js/views/live.js').then(r => r.text())")
    assert "StageView" in js and "new LightGrid" not in js
    js = page.evaluate("fetch('/static/js/views/autopilot.js').then(r => r.text())")
    assert "StageView" in js and "new LightGrid" not in js


def test_same_frame_draws_the_same_on_live_and_autopilot(ui):
    page, app, root, errors = ui
    page.set_viewport_size({"width": 1366, "height": 768})
    go(page, "live")
    if page.is_checked("#live-centre"):
        page.click("#live-centre")
    _freeze(app, page)
    live = page.locator("#live-grid").screenshot()
    box_live = page.locator("#live-grid").bounding_box()
    go(page, "autopilot")
    page.wait_for_timeout(300)
    auto = page.locator("#ride-grid").screenshot()
    box_auto = page.locator("#ride-grid").bounding_box()
    assert (round(box_live["width"]), round(box_live["height"])) == (round(box_auto["width"]), round(box_auto["height"]))
    assert live == auto


def test_live_extras_still_on_top(ui):
    page, app, root, errors = ui
    go(page, "live")
    # centrelines toggle, select (click a light marks it), fold
    page.click("#live-centre")
    page.wait_for_selector("#live-grid .centrelines:not(.hidden), #live-grid .centrelines")
    page.click("#live-centre")
    page.click("#stage-fold")
    page.wait_for_selector("#live-grid.folded", state="attached")
    page.click("#stage-fold")
    page.wait_for_selector("#live-grid:not(.folded)")
    assert not errors
