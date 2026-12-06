# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v22.1: stage points and room zones straight after Axis set / Beam match.

3D window Points & zones: add a point (click the room, name it), Go aims the calibrated heads there, add a box and a
circle room zone (two floor clicks, from / to heights), delete both, gig lock turns the adds off. Calibrate page: an
Axis set head opens on Stage points with its Axis set badge, and the wizard steps offer the skip."""

import copy

import yaml
from test_ui import browser, go, open_cal, ui  # noqa: F401 - pytest fixtures
from test_ui_v13_beams import CAL
from test_ui_v13_setup import _wait
from test_ui_v13_view3d import open3d


def _rig(app, root):
    return yaml.safe_load((root / "rigs" / f"{app.names[0]}.yaml").read_text(encoding="utf-8"))


def _show(root):
    """v26 B3: points and zones are show-wide (points.yaml)."""
    p = root / "points.yaml"
    return yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else {}


def _pt(root, name):
    p = (_show(root).get("points") or {}).get(name) or {}
    return [p["x"], p["y"], p["z"]] if "x" in p else None


def _calibrate(app, root, source=None):
    p = root / "rigs" / f"{app.names[0]}.yaml"
    rig = yaml.safe_load(p.read_text(encoding="utf-8"))
    rig["calibration"] = copy.deepcopy(CAL)
    if source:
        rig["calibration"]["heads"]["mh_a"]["source"] = source
    p.write_text(yaml.safe_dump(rig, sort_keys=False), encoding="utf-8")
    app.reload()


def _room_clicks(page, points):
    """Where the next clicks land in the room (the picking itself is the 3D view's, tested in v13 / v14)."""
    page.evaluate("(pts) => { const v = window.__v3d; v.__pts = pts.slice();"
                  " const next = () => { const p = v.__pts.shift(); return p && { x: p[0], y: p[1], z: p[2] }; };"
                  " v.pickRoom = next; v.floorAt = next; }", points)


def _click_room(page):
    w, h = page.viewport_size["width"], page.viewport_size["height"]
    page.mouse.click(w * 0.85, h * 0.85)  # clear of the panel; the stubbed picker decides where it lands


def _open_pz(page):
    open3d(page)
    page.click("[data-cam=top]")
    page.click("#v3d-pz")
    page.wait_for_selector("#v3d-pz-panel")


def test_add_point_go_and_delete(ui):
    page, app, root, errors = ui
    _calibrate(app, root, "axis")
    _open_pz(page)
    assert "mh_a" in page.text_content("#v3d-pz-panel")
    page.click("#v3d-pz-add-point")
    page.wait_for_selector("#v3d-pz-help")
    _room_clicks(page, [[1.0, 2.0, 0.0]])
    page.once("dialog", lambda d: d.accept("Centre Mic"))
    _click_room(page)
    assert _wait(page, lambda: _pt(root, "centre_mic") == [1.0, 2.0, 0.0])
    assert _show(root)["points"]["centre_mic"]["name"] == "Centre Mic"
    page.wait_for_selector("[data-pz-point=centre_mic]")
    page.click("[data-pz-go=centre_mic]")
    assert _wait(page, lambda: "mh_a" in app.engine.position_override)
    page.once("dialog", lambda d: d.accept())
    page.click("[data-pz-del-point=centre_mic]")
    assert _wait(page, lambda: "centre_mic" not in (_show(root).get("points") or {}))
    page.wait_for_selector("[data-pz-point=centre_mic]", state="detached")
    assert not errors


def test_add_box_and_circle_zones_then_delete(ui):
    page, app, root, errors = ui
    _calibrate(app, root, "axis")
    _open_pz(page)
    page.fill("#v3d-pz-lo", "1")
    page.fill("#v3d-pz-hi", "2")
    page.click("#v3d-pz-add-zone")
    _room_clicks(page, [[1.0, 0.0, 0.0], [-1.0, -2.0, 0.0], [2.0, 1.0, 0.0], [2.0, 1.5, 0.0]])
    _click_room(page)
    page.wait_for_selector("#v3d-pz-help")
    assert page.evaluate("window.__v3d.stageScene.scene.children.some((c) => c.userData.pzMarker)")
    page.once("dialog", lambda d: d.accept("Audience eyes"))
    _click_room(page)
    zones = lambda: {z["name"]: z for z in _show(root).get("zones") or []}  # noqa: E731
    assert _wait(page, lambda: "Audience eyes" in zones())
    z = zones()["Audience eyes"]
    assert (z["x"], z["y"], z["z"]) == ([-1.0, 1.0], [-2.0, 0.0], [1.0, 2.0])
    page.wait_for_selector("[data-pz-zone='Audience eyes']")
    assert not page.evaluate("window.__v3d.stageScene.scene.children.some((c) => c.userData.pzMarker)")
    page.select_option("#v3d-pz-shape", "circle")
    page.click("#v3d-pz-add-zone")
    _click_room(page)
    page.once("dialog", lambda d: d.accept("Pillar"))
    _click_room(page)
    assert _wait(page, lambda: "Pillar" in zones())
    p = zones()["Pillar"]
    assert p["shape"] == "circle" and p["centre"] == [2.0, 1.0] and p["radius"] == 0.5
    page.once("dialog", lambda d: d.accept())
    page.click("[data-pz-del-zone='Audience eyes']")
    assert _wait(page, lambda: "Audience eyes" not in zones() and "Pillar" in zones())
    assert not errors


def test_gig_lock_turns_the_adds_off(ui):
    page, app, root, errors = ui
    _calibrate(app, root, "axis")
    _open_pz(page)
    assert page.is_enabled("#v3d-pz-add-point")
    app.set_gig_lock(True)
    page.wait_for_function("document.querySelector('#v3d-pz-add-point')?.disabled === true")
    assert page.is_disabled("#v3d-pz-add-zone")
    app.set_gig_lock(False)
    assert not errors


def test_no_calibrated_heads_says_so(ui):
    page, app, root, errors = ui
    _open_pz(page)
    page.wait_for_selector("#v3d-pz-need")
    assert not errors


def test_calibrate_page_opens_on_points_for_an_axis_set_head(ui):
    page, app, root, errors = ui
    _calibrate(app, root, "axis")
    go(page, "heads")
    open_cal(page)
    page.wait_for_selector("#cal-steps [data-step=points][aria-pressed=true]")
    page.wait_for_selector("#cal-beam-head option[value=mh_a]", state="attached")
    page.click("#cal-steps [data-step=solve]")
    page.wait_for_selector("#cal-badges [data-head=mh_a][data-badge=axis]")
    page.wait_for_selector("#cal-already")
    page.click("#cal-go-zones")
    page.wait_for_selector("#cal-steps [data-step=zones][aria-pressed=true]")
    assert not errors


def test_axis_set_colours_match_the_gizmo(ui):
    from test_ui_v22_axisset import _open, _truth

    page, app, root, errors = ui
    _truth(app)  # mh_a hung
    _open(page)
    page.click("#v3d-hs-open")
    page.click("[data-hs-step=point]")
    page.wait_for_selector("#v3d-hs-panel [data-axis-chip=z]")
    labels = page.evaluate("""() => { const g = window.__v3d.stageScene.scene.children.find((c) => c.userData.gizmo);
      const labs = g.children.filter((c) => c.userData.gizmoLabel);
      return Object.fromEntries(labs.map((c) => [c.userData.gizmoLabel, c.position.z])); }""")
    head_z = page.evaluate("window.__v3d.axis.st.pos[2]")
    assert set(labels) == {"x", "y", "z"} and labels["z"] < head_z  # hung: Z points down, the way its touch goes
    col = lambda sel: page.eval_on_selector(sel, "(e) => getComputedStyle(e).getPropertyValue('--axis-col').trim()")  # noqa: E731
    assert col("[data-axis-tab=z]") == col("[data-axis-chip=z]") == col("#v3d-axis-set") == "#3e63dd"
    assert col("[data-axis-tab=x]") == "#e5484d" and col("[data-axis-tab=y]") == "#30a46c"
    assert not errors
