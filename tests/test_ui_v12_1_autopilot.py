# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v12.1 item 7 in the browser: no Flash FX on the Autopilot page; the palette bank wraps (v14); the page uses the
window's width (more tiles per row when wider, no empty side margins); the stage view keeps its size."""

from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures


def _rows(page, sel):
    return page.eval_on_selector_all(sel, "bs => new Set(bs.map(b => Math.round(b.getBoundingClientRect().top))).size")


def _per_row(page, sel):
    return page.eval_on_selector_all(sel, "bs => { const t = Math.round(bs[0].getBoundingClientRect().top); "
                                          "return bs.filter(b => Math.round(b.getBoundingClientRect().top) === t).length; }")


def test_no_flash_fx_on_the_autopilot_page(ui):
    page, app, root, errors = ui
    go(page, "autopilot")
    page.wait_for_selector("#ride-colour [data-fx]")
    assert page.query_selector("#ride-flash") is None and page.query_selector("#page-autopilot [data-flash]") is None


def test_layout_scales_with_the_window(ui):
    page, app, root, errors = ui
    seen = {}
    for w, h in ((1366, 768), (1920, 1080), (2560, 1440)):
        page.set_viewport_size({"width": w, "height": h})
        go(page, "autopilot")
        page.wait_for_selector("#ride-palettes [data-palette]")
        page.wait_for_timeout(200)
        assert _rows(page, "#ride-palettes [data-palette]") >= 1, w  # v14: wraps down (was 3 sideways rows)
        main = page.eval_on_selector("main", "m => m.getBoundingClientRect().right")
        assert w - main < 24, (w, main)  # no empty margin on the right
        banks = page.eval_on_selector(".ride-banks", "e => e.getBoundingClientRect().right")
        assert w - banks < 48
        seen[w] = (_per_row(page, "#ride-colour [data-fx]"), _per_row(page, "#ride-move [data-fx]"),
                   page.eval_on_selector("#ride-palettes", "e => e.clientWidth"))
        if w == 1366:  # the stage view: the size it had before v12.1 (1162 x 230 at this window; taller on wider ones)
            box = page.locator("#ride-grid").bounding_box()
            assert (round(box["width"]), round(box["height"])) == (1162, 230)
    assert seen[1366][0] < seen[1920][0] < seen[2560][0]  # Colour FX: more tiles per row as the window widens
    assert seen[1366][1] <= seen[1920][1] <= seen[2560][1] and seen[1366][1] < seen[2560][1]
    assert seen[1366][2] < seen[2560][2]
    assert not errors


def test_override_flash_fx_button(ui):
    page, app, root, errors = ui
    from dmx_suite.busk import parse_panels

    f = app.files
    f.panels = parse_panels({"panels": {"default": {"name": "P", "widgets": [
        {"id": "st", "type": "flashfx", "label": "Strobe", "action": "strobe"}]}}}, f.patch, f.palettes, f.scenes, f.shows)
    app.files_rev += 1
    go(page, "override")
    page.wait_for_selector("#override [data-widget=st]")
    b = page.locator("#override [data-widget=st]").bounding_box()
    page.mouse.move(b["x"] + 10, b["y"] + 10)
    page.mouse.down()
    page.wait_for_function("true")
    for _ in range(100):
        if any(o.key == "flashfx/strobe" for o in app.engine.overrides):
            break
        page.wait_for_timeout(30)
    assert any(o.key == "flashfx/strobe" for o in app.engine.overrides)
    page.mouse.up()
    for _ in range(100):
        if not any(o.key == "flashfx/strobe" and not o.released_at for o in app.engine.overrides):
            break
        page.wait_for_timeout(30)
    assert not any(o.key == "flashfx/strobe" and not o.released_at for o in app.engine.overrides)
