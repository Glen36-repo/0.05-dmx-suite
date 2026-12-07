# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v26.1 (docs/v26.1-brief.md) in the browser: the 3D toolbar, zones, point labels, the Setup tabs (Stage, Lights,
Moving heads, Points & zones), Draw zone, preview beams, the Calibrate heads wizard, the Heads pads and Layout."""

from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures
from test_v26_1 import _mirror_heads


def test_heads_pads_draw_mirrored_heads_mirrored(ui):
    page, app, root, errors = ui
    app.ctl.select_look()
    _mirror_heads(app)
    page.reload()
    page.wait_for_selector("body.ready")
    go(page, "heads")
    page.wait_for_selector("[data-pad=mh_b] [data-xh=kit]")

    def at(fid, name):
        s = page.get_attribute(f"[data-pad={fid}] [data-xh={name}]", "style")
        left = float(s.split("left:")[1].split("%")[0])
        top = float(s.split("top:")[1].split("%")[0])
        return left, top

    for a, b in (("kit", "kit"), ("front_c", "front_c"), ("jamie", "chris"), ("audience_l", "audience_r")):
        la, ta = at("mh_a", a)
        lb, tb = at("mh_b", b)
        assert abs(la + lb - 100) < 0.5 and abs(ta - tb) < 0.5, (a, b, la, ta, lb, tb)
    assert not errors


# ---------------------------------------------------------------- item 1: one toolbar row

TOOLBAR_BOXES = """() => {
  const vis = (e) => { const r = e.getBoundingClientRect(); return e.offsetParent !== null && r.width > 0 && r.height > 0; };
  const box = (e) => {
    const r = e.getBoundingClientRect();
    return { x: r.left, y: r.top, r: r.right, b: r.bottom, id: e.id || e.textContent.trim().slice(0, 20) };
  };
  const bar = document.getElementById('v3d-toolbar');
  const items = [...bar.querySelectorAll('button, select, summary, input, a, label.check')]
    .filter((e) => vis(e) && !e.closest('details:not([open]) > .v3d-menu'))
    .filter((e) => !(e.tagName === 'INPUT' && e.type === 'checkbox'));
  const side = document.getElementById('v3d-side');
  return { bar: box(bar), items: items.map(box), side: vis(side) ? box(side) : null,
           others: [...document.querySelectorAll('#v3d-badges > *, #v3d-status > *')].filter(vis).map(box) };
}"""


def _overlap(a, b, slack=0.5):
    return a["x"] < b["r"] - slack and b["x"] < a["r"] - slack and a["y"] < b["b"] - slack and b["y"] < a["b"] - slack


def _check_toolbar(page):
    page.evaluate("window.__v3d.fitToolbar()")
    page.wait_for_timeout(150)
    d = page.evaluate(TOOLBAR_BOXES)
    bar, items = d["bar"], d["items"]
    assert items, "no toolbar controls"
    one_row = {round(i["y"] + (i["b"] - i["y"]) / 2) for i in items}
    assert max(one_row) - min(one_row) <= 4, f"more than one row: {items}"
    for i, a in enumerate(items):
        assert a["x"] >= bar["x"] - 0.5 and a["r"] <= bar["r"] + 0.5 and a["b"] <= bar["b"] + 0.5, f"{a} outside the bar {bar}"
        for b in items[i + 1:]:
            holds = (a["x"] <= b["x"] and a["r"] >= b["r"]) or (b["x"] <= a["x"] and b["r"] >= a["r"])  # a label, its input
            if not holds:
                assert not _overlap(a, b), f"{a} overlaps {b}"
    if d["side"] and d["side"]["x"] > 0:  # a desktop panel: the bar ends at its left edge
        assert bar["r"] <= d["side"]["x"] + 0.5
    for o in d["others"]:
        assert not _overlap(o, bar), f"{o} under the toolbar"
        if d["side"] and d["side"]["x"] > 0:
            assert not _overlap(o, d["side"]), f"{o} under the panel"


def test_toolbar_is_one_row_that_never_overlaps(ui):
    from test_ui_v13_view3d import open3d

    page, app, root, errors = ui
    for w in (1280, 1440, 1920):
        page.set_viewport_size({"width": w, "height": 900})
        open3d(page)
        page.wait_for_function("window.__v3d.frames > 2")
        _check_toolbar(page)  # without the panel
        page.click("#v3d-setup")
        page.wait_for_selector("#v3d-side:not(.hidden)")
        _check_toolbar(page)  # with it
        assert page.evaluate("document.getElementById('v3d-toolbar').getBoundingClientRect().right") <= w - 319
    # the Simulator badge is in the status bar, beside fps, not over the buttons
    assert page.is_visible("#v3d-status #v3d-sim") and "Simulator" in page.inner_text("#v3d-sim")
    # what doesn't fit is in the menus and still works: Camera > Top
    page.set_viewport_size({"width": 1100, "height": 800})
    page.wait_for_function("document.getElementById('v3d-toolbar').dataset.fold !== '0'")
    page.click("#v3d-cam-menu summary")
    page.click("#v3d-cam-menu [data-cam=top]")
    assert page.evaluate("window.__v3d.camera.preset") == "top"
    assert not errors


def test_toolbar_on_a_phone(ui):
    from test_ui_v13_view3d import open3d

    page, app, root, errors = ui
    page.set_viewport_size({"width": 390, "height": 844})
    open3d(page)
    page.wait_for_function("window.__v3d.frames > 2")
    _check_toolbar(page)
    assert page.get_attribute("#v3d-toolbar", "data-fold") == "3"
    page.click("#v3d-setup")
    page.wait_for_selector("#v3d-side:not(.hidden)")
    _check_toolbar(page)
    side = page.locator("#v3d-side").bounding_box()
    bar = page.locator("#v3d-toolbar").bounding_box()
    assert side["y"] >= bar["y"] + bar["height"] - 0.5  # the panel sits under the toolbar on a phone
    assert not errors


# ---------------------------------------------------------------- item 2: zones don't tint the picture

ZONE_FACES = "window.__v3d.stageScene.overlays.zones.children.filter((m) => m.isMesh && m.visible).map((m) => m.userData.zone)"


def test_zones_are_edges_and_no_faces_from_the_audience(ui):
    from test_ui_v13_view3d import open3d

    page, app, root, errors = ui
    app.set_room({"stage_width": 8.0, "stage_depth": 3.0})
    app.store.migrate_points(app.names[0])  # the Audience keep-out zone, y -6 .. -0.5 m, 1-2 m high: the old
    app.reload()  # Audience camera (0, -6, 1.6) stood inside it
    open3d(page)
    page.wait_for_function("window.__v3d.frames > 2")
    page.keyboard.press("1")
    x, y, z = page.evaluate("window.__v3d.cam3.position.toArray()")
    aud = next(zz for zz in app.engine.rig.room_zones if zz.name == "Audience")
    assert not (aud.x[0] <= x <= aud.x[1] and aud.y[0] <= y <= aud.y[1] and aud.z[0] <= z <= aud.z[1])  # outside it
    assert z > 2.0 and abs(y + 6) < 0.01  # lifted above it
    page.wait_for_timeout(200)
    assert page.evaluate(ZONE_FACES) == []  # no faces at all outside the Points & zones tab
    assert page.evaluate("window.__v3d.stageScene.overlays.zones.children.some((m) => m.userData.zoneEdges === 'Audience')")
    assert page.evaluate("window.__v3d.stageScene.overlays.zones.children.some((m) => m.userData.zoneFoot === 'Audience')")
    # the Points & zones tab: the faint footprint fill - but not for a zone the camera is inside
    app.store.put_zone({"name": "Round me", "type": "keep_out", "x": [-1, 1], "y": [-8.5, -6.5], "z": [0, 3]})
    app.reload()
    page.reload()
    page.wait_for_selector("body.ready")
    page.wait_for_function("window.__v3d.frames > 2")
    page.evaluate("window.__v3d.camera.restore({preset: 'free', pos: [0, -7.5, 1.6], target: [0, 1.5, 1.2]})")
    page.click("#v3d-setup")
    page.click("#v3d-tab-pz")
    page.wait_for_timeout(300)
    faces = page.evaluate(ZONE_FACES)
    assert "Audience" in faces and "Round me" not in faces
    assert not errors
