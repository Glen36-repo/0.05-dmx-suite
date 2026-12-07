# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v13 Part E in the browser: Setup writes place3d (fields, drag, arrow keys, helpers), Confirm clears the flags,
props and room, gig lock = no edits but the camera works, the selection is shared with the main window both ways,
click-to-aim on a calibrated head, hover shows the light."""

import yaml
from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures
from test_ui_v13_view3d import go_cam, open3d


def _screen(page, fid):
    return page.evaluate("""(fid) => { const v = window.__v3d, g = v.stageScene.lights.get(fid);
      const box = new (g.position.constructor)(); g.getWorldPosition(box);
      const lens = g.userData.lenses[0]; if (lens) lens.getWorldPosition(box);
      const p = box.project(v.cam3); return [(p.x + 1) / 2 * innerWidth, (1 - p.y) / 2 * innerHeight]; }""", fid)


def _rig(app, root):
    return yaml.safe_load((root / "rigs" / f"{app.names[0]}.yaml").read_text(encoding="utf-8"))


def _wait(page, check, n=200):
    for _ in range(n):
        if check():
            return True
        page.wait_for_timeout(25)
    return check()


def test_setup_fields_keys_helpers_confirm(ui):
    page, app, root, errors = ui
    open3d(page)
    go_cam(page, "front")
    page.click("#v3d-setup")
    page.wait_for_selector("#v3d-side:not(.hidden)")
    page.evaluate("window.__v3d.select(['bar_1'])")
    page.wait_for_selector("[data-f=x]")
    page.fill("[data-f=x]", "-3.5")
    page.dispatch_event("[data-f=x]", "change")
    page.click("[data-f=y]")
    page.evaluate("window.__v3d.select(['bar_1'])")
    page.click("#v3d-stage canvas", position={"x": 5, "y": 300})  # focus off the fields
    page.evaluate("window.__v3d.select(['bar_1'])")
    page.keyboard.press("PageUp")  # +5 cm height; v26.1: every edit saves at once (keys after 0.5 s), no Save button
    bar_1 = lambda: (_rig(app, root).get("place3d") or {}).get("bar_1") or {"at": [0, 0, 0]}  # noqa: E731
    assert _wait(page, lambda: abs(bar_1()["at"][2] - 0.05) < 1e-6, 120)
    p = _rig(app, root)["place3d"]["bar_1"]
    assert p["at"][0] == -3.5 and abs(p["at"][2] - 0.05) < 1e-6 and p["confirmed"] is False
    # Mirror: bar_1 -> bar_4 (1 <-> 4)
    page.evaluate("window.__v3d.select(['bar_1'])")
    page.click("[data-helper=mirror]")
    assert _wait(page, lambda: "bar_4" in (_rig(app, root).get("place3d") or {}))
    assert _rig(app, root)["place3d"]["bar_4"]["at"][0] == 3.5
    page.click("#v3d-confirm")
    assert _wait(page, lambda: all(v.get("confirmed") for v in _rig(app, root)["place3d"].values()))
    page.wait_for_function("!document.querySelector('#v3d-unconfirmed')")
    # room and a prop: v26.1 on the Stage tab (the light on the Lights tab)
    page.click("#v3d-tab-stage")
    page.fill("[data-room=ceiling]", "4.5")
    page.dispatch_event("[data-room=ceiling]", "change")
    assert _wait(page, lambda: (_rig(app, root).get("room") or {}).get("ceiling") == 4.5)
    page.select_option("#v3d-prop-kind", "kit")
    page.once("dialog", lambda d: d.accept("Kit"))
    page.click("#v3d-add-prop")
    assert _wait(page, lambda: [x["name"] for x in _rig(app, root).get("props") or []] == ["Kit"])
    assert not errors


def test_drag_on_the_floor_moves_the_selection(ui):
    page, app, root, errors = ui
    open3d(page)
    go_cam(page, "top")
    page.click("#v3d-setup")
    page.evaluate("window.__v3d.select(['wash_l'])")
    x, y = _screen(page, "wash_l")
    before = page.evaluate("window.__v3d.data.fixtures.find(f => f.id === 'wash_l').place.at")
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 60, y, steps=6)
    page.mouse.up()  # v26.1: the drag saves on release
    page.wait_for_function(f"window.__v3d.data.fixtures.find(f => f.id === 'wash_l').place.at[0] > {before[0] + 0.2}")
    after = page.evaluate("window.__v3d.data.fixtures.find(f => f.id === 'wash_l').place.at")
    assert after[0] > before[0] + 0.2 and abs(after[1] - before[1]) < 0.06
    assert abs(after[1] * 20 - round(after[1] * 20)) < 1e-6
    assert abs(after[0] * 20 - round(after[0] * 20)) < 1e-6  # snapped to 5 cm
    assert not errors


def test_gig_lock_camera_only(ui):
    page, app, root, errors = ui
    app.set_gig_lock(True)
    open3d(page)
    # v26.1: Setup opens read-only under gig lock (the tabs work, every edit disabled) instead of refusing
    page.click("#v3d-setup")
    page.wait_for_selector("#v3d-readonly")
    assert page.is_disabled("#v3d-stage-tab [data-room=stage_width]")
    page.click("#v3d-setup")
    assert page.locator("#v3d-aim").count() == 0  # v24: aiming is Points & zones' Aim mode
    go_cam(page, "side")  # the camera still works
    assert page.evaluate("window.__v3d.camera.preset") == "side"
    app.set_gig_lock(False)
    assert not errors


def test_selection_shared_both_ways_and_hover(ui, browser):
    page, app, root, errors = ui
    main = browser.new_page(viewport={"width": 1280, "height": 900})
    main.goto(page.url)
    main.wait_for_selector("body.ready")
    go(main, "layout")
    open3d(page)
    go_cam(page, "front")
    x, y = _screen(page, "wash_r")
    page.mouse.move(x, y)
    page.wait_for_selector("#v3d-tip:not(.hidden)")
    assert "wash_r" in page.inner_text("#v3d-tip")
    page.mouse.click(x, y)
    assert _wait(page, lambda: app.view3d_state()["selected"] == ["wash_r"])
    main.wait_for_function("document.querySelector('#layout-sel').textContent.includes('wash_r')")
    # the main window picks: the 3D window follows
    main.evaluate("fetch('/api/view3d/select', {method: 'POST', headers: {'Content-Type': 'application/json', "
                  "'X-DMX-Token': document.querySelector('meta[name=dmx-token]').content}, "
                  "body: JSON.stringify({ids: ['bar_2'], by: 'main'})})")
    page.wait_for_function("window.__v3d.setup.selected.has('bar_2') && !window.__v3d.setup.selected.has('wash_r')")
    main.close()
    assert not errors
