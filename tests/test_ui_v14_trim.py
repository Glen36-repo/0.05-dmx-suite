# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v14 Part B in the browser: the Autopilot page's Head trim table and the 3D window's light menu set the same
Width / Throw (live, link on by default), double-click resets, the menu only opens for moving heads, a trimmed head
gets its dot, and it all works under gig lock."""

from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures
from test_ui_v13_setup import _wait
from test_ui_v13_view3d import open3d

from dmx_suite.headtrim import TRIM


def _slide(page, sel, v):
    page.eval_on_selector(sel, "(e, v) => { e.value = v; e.dispatchEvent(new Event('input', { bubbles: true })); }", v)


def test_table_and_3d_menu_share_the_trim(ui):
    page, app, root, errors = ui
    heads = app.trim_heads()
    go(page, "autopilot")
    page.click("#ap-settings summary")
    page.wait_for_selector("#ap-trim [data-trim=width]")
    assert page.locator("#ap-trim tr[data-trim-head]").count() == len(heads)
    assert page.is_checked("#ap-trim-link")  # Link on by default
    _slide(page, f'#ap-trim [data-trim=width][data-head="{heads[0]}"]', -60)
    assert _wait(page, lambda: all(TRIM.target.get(h, (0, 0))[0] == -60 for h in heads))  # linked: every head
    # the 3D window's menu for the same head shows the same values and moves them too
    open3d(page)
    page.evaluate(f"window.__v3d.lightMenu.open('{heads[0]}', 200, 200)")
    page.wait_for_selector("#v3d-lightmenu [data-trim=width]")
    assert page.input_value("#v3d-lightmenu [data-trim=width]") == "-60"
    page.wait_for_function(f"window.__v3d.stageScene.lights.get('{heads[0]}').userData.trimDot?.visible === true")
    app.set_gig_lock(True)  # a performance trim: still works
    _slide(page, "#v3d-lightmenu [data-trim=throw]", 50)
    assert _wait(page, lambda: all(TRIM.target.get(h, (0, 0))[1] == 50 for h in heads))
    page.dblclick("#v3d-lightmenu [data-trim=width]")  # back to 0
    assert _wait(page, lambda: all(TRIM.target.get(h, (0, 0))[0] == 0 for h in heads))
    app.set_gig_lock(False)
    if app._trim_pending is not None:
        app._trim_pending.cancel()
    # not a moving head: no menu
    page.evaluate("window.__v3d.lightMenu.open('bar_1', 200, 200)")
    assert page.locator("#v3d-lightmenu").count() == 0
    assert not errors
