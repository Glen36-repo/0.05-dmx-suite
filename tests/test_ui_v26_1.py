# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v26.1 (docs/v26.1-brief.md) in the browser: the 3D toolbar, zones, point labels, the Setup tabs (Stage, Lights,
Moving heads, Points & zones), Draw zone, preview beams, the Calibrate heads wizard, the Heads pads and Layout."""

import yaml
from test_ui import browser, go, open_cal, ui  # noqa: F401 - pytest fixtures
from test_v26_1 import _mirror_heads

from dmx_suite.showpoints import starter_points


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


# ---------------------------------------------------------------- items 4 + 5: Stage / Lights / Moving heads tabs

def _setup_tab(page, tab):
    from test_ui_v13_view3d import open3d

    if not page.url.endswith("/3d"):
        open3d(page)
    if not page.is_visible("#v3d-tab-stage"):
        page.click("#v3d-setup")
    page.click(f"#v3d-tab-{tab}")
    page.wait_for_selector(f"#v3d-tab-{tab}.on")


def test_stage_tab_holds_stage_room_props_only(ui):
    page, app, root, errors = ui
    _setup_tab(page, "stage")
    blocks = page.eval_on_selector_all("#v3d-stage-tab [data-block]", "(e) => e.map((b) => b.dataset.block)")
    assert blocks == ["stage", "room", "props"]
    for gone in ("#v3d-save", "#v3d-undo", "#v3d-redo", "[data-block=headsetup]", "[data-block=light]", "#v3d-light-pick"):
        assert page.query_selector(gone) is None, gone
    assert page.is_visible("[data-room=stage_width]") and page.is_visible("[data-room=stage_depth]")
    page.click("#v3d-stage-points")  # Stage points: the Points & zones tab
    page.wait_for_selector("#v3d-tab-pz.on")
    assert not errors


def test_lights_edits_save_at_once_and_undo_through_the_app(ui):
    from test_ui_v26_heads_tab import _rig

    page, app, root, errors = ui
    _setup_tab(page, "lights")
    page.select_option("#v3d-light-pick", "wash_l")
    page.wait_for_selector("#v3d-lights-tab [data-f=x]")
    before = page.evaluate("window.__v3d.data.fixtures.find((f) => f.id === 'wash_l').place.at[0]")
    page.fill("#v3d-lights-tab [data-f=x]", "1.25")
    page.press("#v3d-lights-tab [data-f=x]", "Enter")
    page.wait_for_function("window.__v3d.data.fixtures.find((f) => f.id === 'wash_l').place.at[0] === 1.25")
    assert _rig(app, root)["place3d"]["wash_l"]["at"][0] == 1.25  # saved, no Save button
    page.click("#v3d-side h2")  # focus off the field: Ctrl+Z is the app's undo
    page.keyboard.press("Control+z")
    page.wait_for_function(f"window.__v3d.data.fixtures.find((f) => f.id === 'wash_l').place.at[0] === {before}")
    page.keyboard.press("Control+y")
    page.wait_for_function("window.__v3d.data.fixtures.find((f) => f.id === 'wash_l').place.at[0] === 1.25")
    assert not errors


def test_selecting_a_head_opens_its_card_and_gig_lock_is_read_only(ui):
    page, app, root, errors = ui
    _setup_tab(page, "stage")
    page.evaluate("window.__v3d.select(['mh_b'])")
    page.wait_for_selector("#v3d-tab-heads.on")
    page.wait_for_selector("[data-hc=mh_b].on")
    page.evaluate("window.__v3d.select(['wash_l'])")  # another light: the Lights tab
    page.wait_for_selector("#v3d-tab-lights.on")
    app.set_gig_lock(True)
    page.wait_for_selector("#v3d-readonly")  # open, read-only: the tabs work, edits are disabled
    assert page.is_disabled("#v3d-lights-tab [data-f=x]")
    page.click("#v3d-tab-heads")
    assert page.is_disabled("[data-hc=mh_a] [data-hc-wizard]")
    app.set_gig_lock(False)
    page.wait_for_function("!document.getElementById('v3d-readonly')")
    assert not errors


def test_minus_ten_shows_in_full(ui):
    page, app, root, errors = ui
    app.set_place3d({"mh_a": {"at": [-10.0, 3.0, 1.8]}})
    app.reload()
    _setup_tab(page, "heads")
    sel = "[data-hc=mh_a] [data-hc-at=x]"
    page.wait_for_function(f"document.querySelector('{sel}').value === '-10'")
    fits = page.evaluate(f"""() => {{
      const i = document.querySelector('{sel}'), cs = getComputedStyle(i);
      const c = document.createElement('canvas').getContext('2d'); c.font = cs.font;
      const room = i.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) - 16; // the spinner
      return c.measureText('-10.00').width <= room;
    }}""")
    assert fits
    assert not errors


def _inside(page, inner, outer):
    a = page.eval_on_selector(inner, "(e) => e.getBoundingClientRect().toJSON()")
    b = page.eval_on_selector(outer, "(e) => e.getBoundingClientRect().toJSON()")
    return b["left"] - 1 <= a["left"] and a["right"] <= b["right"] + 1


def test_wizard_and_match_open_inside_the_card(ui):
    page, app, root, errors = ui
    _mirror_heads(app)
    _setup_tab(page, "heads")
    page.click("[data-hc=mh_a] [data-hc-wizard]")
    page.wait_for_selector("[data-hc=mh_a] #v3d-hs-panel")
    assert _inside(page, "#v3d-hs-panel", "#v3d-side")  # in the panel, never over the 3D view
    assert page.eval_on_selector("#v3d-hs-panel", "(e) => getComputedStyle(e).position") == "static"
    assert page.query_selector("[data-hc=mh_b] [data-hc-wizard]")  # the other card as it was
    page.click("#v3d-hs-cancel")
    page.wait_for_selector("[data-hc=mh_a] [data-hc-wizard]")
    assert page.query_selector("#v3d-hs-panel") is None
    page.click("[data-hc=mh_b] [data-hc-match]")
    page.wait_for_selector("[data-hc=mh_b] #v3d-match-panel")
    assert _inside(page, "#v3d-match-panel", "#v3d-side")
    page.click("#v3d-match-cancel")
    page.wait_for_selector("[data-hc=mh_b] [data-hc-match]")
    assert page.query_selector("#v3d-match-panel") is None
    assert not errors


# ---------------------------------------------------------------- item 6: Points & zones as P1

def test_points_and_zones_is_one_panel_in_p1_order(ui):
    from test_ui_v13_view3d import open3d

    page, app, root, errors = ui
    _mirror_heads(app)
    open3d(page)
    page.click("#v3d-pz")  # the toolbar button opens Setup on the tab
    page.wait_for_selector("#v3d-tab-pz.on")
    page.wait_for_selector("#v3d-pz-host #v3d-pz-panel")
    assert page.locator(".v3d-match, body > #v3d-pz-panel").count() == 0  # no floating panel anywhere
    assert page.locator("[data-pz-go]").count() == 0  # Test lives in the card
    page.click("[data-pz-pick=kit]")
    page.wait_for_selector("#v3d-pz-card[data-pz-card=kit]")
    order = page.evaluate("""() => ['v3d-pz-points-head', 'v3d-pz-points', 'v3d-pz-card', 'v3d-pz-add-zone', 'v3d-pz-zones',
      'v3d-pz-safe', 'v3d-pz-aim-sec'].map((id) => { const e = document.getElementById(id);
      return e ? e.getBoundingClientRect().top + document.getElementById('v3d-side').scrollTop : null; })""")
    assert None not in order and order == sorted(order), order
    heights = page.eval_on_selector_all("[data-pz-pick]", "(e) => e.map((b) => b.getBoundingClientRect().height)")
    assert heights and all(35 <= h <= 38 for h in heights), heights
    assert not page.evaluate("document.getElementById('v3d-pz-aim-sec').open")  # Aim by clicking: folded
    assert not page.is_visible("[data-pz-del-point=kit]")  # Delete is in the card's ⋯ menu
    page.click("#v3d-pz-point-more summary")
    assert page.is_visible("[data-pz-del-point=kit]")
    assert page.locator("#v3d-pz-lo").count() == 0  # From / To only while drawing or for a selected zone
    page.click("[data-pz-zone-pick=Audience]")
    page.wait_for_selector("[data-pz-zone=Audience] #v3d-pz-lo")
    # the Points header stays at the top, under the tab bar, while the panel scrolls
    page.eval_on_selector("#v3d-side", "(e) => { e.scrollTop = 400; }")
    page.wait_for_timeout(100)
    head = page.evaluate("document.getElementById('v3d-pz-points-head').getBoundingClientRect().toJSON()")
    tabs = page.evaluate("document.querySelector('.v3d-tabs').getBoundingClientRect().toJSON()")
    side = page.evaluate("document.getElementById('v3d-side').getBoundingClientRect().top")
    assert abs(tabs["top"] - side) < 12 and abs(head["top"] - tabs["bottom"]) < 6
    page.click("#v3d-pz")  # and closes it again
    page.wait_for_selector("#v3d-side.hidden", state="attached")
    assert not errors


def test_deep_link_opens_points_and_zones(ui):
    from test_ui_v13_view3d import open3d

    page, app, root, errors = ui
    open3d(page, "?setup=pz")
    page.wait_for_selector("#v3d-tab-pz.on")
    page.wait_for_selector("#v3d-pz-host #v3d-pz-panel")
    assert not errors


SCREEN = """([x, y, z]) => { const v = window.__v3d, r = v.renderer.domElement.getBoundingClientRect();
  const p = new v.THREE.Vector3(x, y, z).project(v.cam3);
  return [r.left + (p.x + 1) / 2 * r.width, r.top + (1 - p.y) / 2 * r.height]; }"""


def test_draw_zone_drag_then_height_handle(ui):
    from test_ui_v13_view3d import go_cam, open3d

    page, app, root, errors = ui
    page.set_viewport_size({"width": 1440, "height": 900})
    open3d(page)
    go_cam(page, "top")
    page.click("#v3d-pz")
    page.wait_for_selector("#v3d-pz-host #v3d-pz-panel")
    page.click("#v3d-pz-add-zone")
    page.wait_for_selector("#v3d-pz-help")
    a, b = (300, 520), (480, 640)
    fa = page.evaluate(f"window.__v3d.floorAt({{clientX: {a[0]}, clientY: {a[1]}}}).toArray()")
    fb = page.evaluate(f"window.__v3d.floorAt({{clientX: {b[0]}, clientY: {b[1]}}}).toArray()")
    page.mouse.move(*a)
    page.mouse.down()
    page.mouse.move(*b, steps=6)
    page.mouse.up()
    page.wait_for_selector("#v3d-pz-zone-save:not([disabled])")
    assert page.evaluate("window.__v3d.pz.draw.hi") == 2.2 and page.evaluate("window.__v3d.pz.draw.lo") == 0
    go_cam(page, "front")  # the handle is easier to pull from the front
    page.wait_for_timeout(300)
    h = page.evaluate("window.__v3d.pz.handle()")
    hx, hy = page.evaluate(SCREEN, h)
    page.mouse.move(hx, hy)
    page.mouse.down()
    page.mouse.move(hx, hy - 60, steps=6)
    page.mouse.up()
    hi = page.evaluate("window.__v3d.pz.draw.hi")
    assert hi > 2.2 and abs(hi * 10 - round(hi * 10)) < 1e-9  # pulled up, on 0.1 m steps
    assert page.input_value("#v3d-pz-hi") == f"{hi:.1f}"
    page.click("#v3d-pz-panel h3")
    page.once("dialog", lambda d: d.accept("Drawn"))
    page.keyboard.press("Enter")
    def zones():
        p = root / "points.yaml"
        doc = (yaml.safe_load(p.read_text(encoding="utf-8")) or {}) if p.exists() else {}
        return {z["name"]: z for z in doc.get("zones") or []}

    from test_ui_v13_setup import _wait

    assert _wait(page, lambda: "Drawn" in zones())
    z = zones()["Drawn"]
    near = lambda u, v: abs(u - v) < 0.002  # noqa: E731
    assert near(z["x"][0], min(fa[0], fb[0])) and near(z["x"][1], max(fa[0], fb[0]))
    assert near(z["y"][0], min(fa[1], fb[1])) and near(z["y"][1], max(fa[1], fb[1]))
    assert z["z"] == [0.0, hi]
    page.wait_for_selector("[data-pz-zone=Drawn].on")
    assert not errors


# ---------------------------------------------------------------- item 7: preview beams; item 3: labels

def test_preview_beams_on_the_selected_point(ui):
    page, app, root, errors = ui
    app.ctl.select_look()
    _mirror_heads(app)
    _setup_tab(page, "pz")
    page.click("[data-pz-pick=kit]")
    page.wait_for_function("window.__v3d.pz.beams().length === 2")
    at = app.engine.rig.points["kit"].at
    for b in page.evaluate("window.__v3d.pz.beams()"):
        assert b["reachable"] and max(abs(e - t) for e, t in zip(b["end"], at)) < 0.03, b
    assert not app.engine.position_override  # nothing moved: a preview
    page.evaluate("window.__v3d.pz.dragging('kit', [1, 1, 0])")  # a marker being dragged: the beams follow
    page.wait_for_function("window.__v3d.pz.beams().every((b) => Math.abs(b.end[0] - 1) < 0.03 && Math.abs(b.end[1] - 1) < 0.03)")
    assert not app.engine.position_override
    # a point no head can reach: straight down under the upright mh_a -> its beam red and short, a note in the card
    app.store.put_point(app.names[0], "under_a", {"x": -2.5, "y": 3.0, "z": 0.0, "name": "Under A"})
    app.reload()
    page.evaluate("window.__v3d.loadStatic()")
    page.wait_for_selector("[data-pz-pick=under_a]")
    page.click("[data-pz-pick=under_a]")
    page.wait_for_selector("#v3d-pz-card [data-pz-cant=mh_a]")
    assert "mh_a can't reach this inside its limits" in page.inner_text("[data-pz-cant=mh_a]")
    page.wait_for_function("window.__v3d.pz.beams().some((b) => b.head === 'mh_a' && !b.reachable)")
    assert not errors


def test_point_labels_small_and_clear_of_light_names(ui):
    from test_ui_v13_view3d import go_cam

    page, app, root, errors = ui
    _mirror_heads(app)
    _setup_tab(page, "pz")
    go_cam(page, "audience")
    page.wait_for_timeout(500)
    d = page.evaluate("""() => { const s = window.__v3d.stageScene, cam = window.__v3d.cam3;
      const sz = window.__v3d.renderer.getSize(new window.__v3d.THREE.Vector2());
      s.declutter(cam, sz.x, sz.y, null);
      const fovK = 2 * Math.tan(Math.PI / 180 * cam.fov / 2);
      const box = (o) => { const p = o.getWorldPosition(new window.__v3d.THREE.Vector3()); const d = cam.position.distanceTo(p);
        const q = p.clone().project(cam); const ph = o.scale.y / (d * fovK) * sz.y, pw = ph * o.scale.x / o.scale.y;
        const x = (q.x + 1) / 2 * sz.x, y = (1 - q.y) / 2 * sz.y; return [x - pw / 2, y - ph / 2, x + pw / 2, y + ph / 2]; };
      const pts = s.overlays.points.children.filter((c) => c.userData.pointLabel);
      return { h: pts.map((c) => c.scale.y), lights: s.overlays.names.children.map(box),
               shown: pts.filter((c) => c.visible).map(box), hidden: pts.filter((c) => !c.visible).length,
               counts: s.overlays.points.children.filter((c) => c.userData.pointCount).length }; }""")
    assert d["h"] and all(abs(h - 0.09) < 1e-9 for h in d["h"])  # half a light name (0.18)
    over = lambda a, b: a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]  # noqa: E731
    for p in d["shown"]:
        assert not any(over(p, q) for q in d["lights"]), "a point label on a light name"
    for i, p in enumerate(d["shown"]):
        assert not any(over(p, q) for q in d["shown"][i + 1:]), "two point labels overlap"
    assert d["hidden"] == 0 or d["counts"] > 0  # a hidden label is counted ("+n") on the one it hit
    assert not errors


def test_calibration_wizard_is_five_steps_on_the_one_stage_size(ui):
    """Item 8: Stage, Tape marks, Aim, Solve, Quick check; the Stage step shows the one stage size (Layout and
    3D Setup › Stage) and saves to it."""
    from dmx_suite import place3d

    page, app, root, errors = ui
    go(page, "heads")
    open_cal(page)
    page.wait_for_selector("#cal-steps [data-step]")
    assert page.eval_on_selector_all("#cal-steps [data-step]", "(b) => b.map((x) => x.dataset.step)") == [
        "stage", "marks", "aim", "solve", "quick"]
    page.click("#cal-steps [data-step=stage]")
    size = place3d.stage_size(app.engine.rig)
    want = f"{round(size['width'], 2):g} × {round(size['depth'], 2):g} m"  # shown to 2 places
    page.wait_for_function(f"document.querySelector('#cal-stage-size')?.textContent === {want!r}")
    page.fill("#cal-width", "8")
    page.fill("#cal-depth", "3")
    page.wait_for_function("document.querySelector('#cal-stage-size').textContent === '8 × 3 m'")  # redrawn as you type
    page.click("#cal-body button.primary")
    page.wait_for_selector("#cal-steps [data-step=marks][aria-pressed=true]")
    assert place3d.stage_size(app.engine.rig) == {"width": 8.0, "depth": 3.0}
    assert not errors


def test_layout_draws_the_stage_points_and_zones_uncalibrated(ui):
    """Item 10: the 8 × 3 m stage is a 32 × 12 cell outline on Layout with the points (dot by tag, small name) and
    the zones (outline by type), calibrated or not; heads only when calibrated."""
    page, app, root, errors = ui
    app.store.migrate_points(app.names[0])
    app.reload()
    app.set_room({"stage_width": 8.0, "stage_depth": 3.0})
    app.store.add_points(starter_points(8.0, 3.0))
    app.calibration.action({"action": "room_zone", "zone": {"name": "Bar", "x": [-1, 1], "y": [-4, -3], "z": [0, 2],
                                                             "type": "allowed"}})
    app.reload()
    assert app.catalogue()["stage"] is None  # not calibrated
    go(page, "layout")
    page.wait_for_selector("#layout-grid .stage-layer .st-outline", state="attached")
    w, h = page.eval_on_selector("#layout-grid .stage-layer .st-outline",
                                 "(r) => [+r.getAttribute('width') / 24, +r.getAttribute('height') / 24]")
    assert (round(w, 3), round(h, 3)) == (32, 12)
    placed = {pid: p for pid, p in app.engine.rig.points.items() if p.at is not None}
    assert placed
    # the outline can come from an earlier catalogue: wait for the one with the starter points (CI: slow runner)
    page.wait_for_function(f"document.querySelectorAll('#layout-grid .stage-layer [data-stage-point]').length === {len(placed)}")
    drawn = page.eval_on_selector_all("#layout-grid .stage-layer [data-stage-point]", """(gs) => gs.map((g) =>
      [g.dataset.stagePoint, g.querySelector('text').textContent, g.querySelector('circle').style.fill])""")
    assert {d[0] for d in drawn} == set(placed)
    pid, name, fill = next(d for d in drawn if d[0] in placed)
    assert name == (placed[pid].label or pid) and fill
    assert page.locator("#layout-grid .stage-layer [data-zone='Bar'][data-type=allowed]").count() == 1
    assert page.locator("#layout-grid .stage-layer [data-stage-head]").count() == 0
    assert not errors
