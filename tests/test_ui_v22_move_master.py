# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v22 Part C in the browser: the Move FX Master size row (slider + number, double-click 3 m, default throw) sets the
Master live and works under gig lock; the settings panel's size field shows Master greyed, typing makes an Override
(saved in metres), Use master puts it back; As before shows the metres; no size on point FX; Set all to Master asks
and removes the overrides; it fits a phone."""

from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures
from test_ui_v8 import rig_ap, wait_rig
from test_ui_v13_setup import _wait
from test_ui_v14_trim import _slide

from dmx_suite.movemaster import MASTER


def _panel(page, fx):
    page.click(f"#ride-move [data-fx={fx}] .lbl", button="right")
    page.wait_for_selector("#fx-panel[open] #fxp-size-tag")


def test_master_row_live_and_under_gig_lock(ui):
    page, app, root, errors = ui
    go(page, "autopilot")
    page.wait_for_selector("#mm-size")
    _slide(page, "#mm-size", 4.5)
    assert _wait(page, lambda: MASTER.target == 4.5)
    assert page.input_value("#mm-size-n") == "4.5"
    page.fill("#mm-size-n", "2")
    page.press("#mm-size-n", "Enter")
    assert _wait(page, lambda: MASTER.target == 2.0)
    app.set_gig_lock(True)  # a performance control: still works
    page.wait_for_selector("#giglock.on")
    page.dblclick("#mm-size")
    assert _wait(page, lambda: MASTER.target == 3.0)
    page.fill("#mm-throw", "7")
    page.press("#mm-throw", "Enter")
    assert _wait(page, lambda: MASTER.throw == 7.0)
    app.set_gig_lock(False)
    if app._master_pending is not None:
        app._master_pending.cancel()
    app.set_move_master(size_m=6.5, save=False)  # from elsewhere (MIDI): the row follows
    page.wait_for_function("document.querySelector('#mm-size').value === '6.5'")
    assert not errors


def test_panel_size_override_use_master_as_before_and_set_all(ui):
    page, app, root, errors = ui
    go(page, "autopilot")
    page.wait_for_selector("#ride-move [data-fx=circle]")
    _panel(page, "circle")
    assert page.get_attribute("#fxp-size-tag", "data-kind") == "master"
    assert page.get_attribute("#fxp-size", "placeholder") == "3"
    page.fill("#fxp-size", "4")
    assert page.get_attribute("#fxp-size-tag", "data-kind") == "override"
    page.click("#fxp-save")
    assert wait_rig(page, root, lambda a: (a.get("fx", {}).get("circle") or {}).get("size") == 4.0)
    page.wait_for_selector("#ride-move [data-fx=circle] .ovr:not(.hidden)", state="attached")
    _panel(page, "circle")  # Use master puts it back
    assert page.input_value("#fxp-size") == "4"
    page.click("#fxp-use-master")
    assert page.get_attribute("#fxp-size-tag", "data-kind") == "master"
    page.click("#fxp-save")
    assert wait_rig(page, root, lambda a: "size" not in (a.get("fx", {}).get("circle") or {}))
    _panel(page, "kit")  # point FX: no size
    assert page.locator("#fxp-size").count() == 0 and "no size" in page.inner_text("#fxp-size-tag")
    page.click("#fxp-close")
    # an old show's "as before" FX and an override: Set all to Master asks, then removes both
    app.set_fx_size("ballyhoo", 5)
    data = app.store.read("rig", app.names[0])
    data["autopilot"]["fx"]["swim"] = {"size": "as_before", "priority": 4}
    app.store.put("rig", app.names[0], data, "old")
    app.reload()
    go(page, "autopilot")
    page.reload()
    go(page, "autopilot")
    page.wait_for_selector("#ride-move [data-fx=swim]")
    _panel(page, "swim")
    assert page.get_attribute("#fxp-size-tag", "data-kind") == "as_before" and "≈" in page.inner_text("#fxp-size-tag")
    page.click("#fxp-close")
    msgs = []
    page.once("dialog", lambda d: (msgs.append(d.message), d.accept()))
    page.click("#mm-all")
    assert wait_rig(page, root, lambda a: "size" not in (a["fx"].get("ballyhoo") or {})
                    and a["fx"]["swim"] == {"priority": 4})
    assert "Ballyhoo: 5" in msgs[0] and "Swim: as before" in msgs[0]
    assert rig_ap(root)["fx"]["swim"] == {"priority": 4}
    assert not errors


def test_master_row_on_a_phone(ui):
    page, app, root, errors = ui
    page.set_viewport_size({"width": 390, "height": 844})
    go(page, "autopilot")
    page.wait_for_selector("#mm-size")
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    assert not errors


def test_3d_window_draws_the_size_outline_for_2_s(ui):
    from test_ui_v13_view3d import open3d

    page, app, root, errors = ui
    open3d(page)
    app.set_move_master(size_m=4.0, save=False)
    page.wait_for_function("window.__v3d.stageScene.scene.children.some((c) => c.userData.sizeOutline === 4)")
    page.wait_for_function("!window.__v3d.stageScene.scene.children.some((c) => c.userData.sizeOutline)", timeout=4000)
    assert not errors
