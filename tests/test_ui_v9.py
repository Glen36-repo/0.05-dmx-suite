# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v9 Part B in the browser: Heads > Calibrate heads - standard square, aim each head (pad and Aim here),
solve, see each head's mount and error, save."""

import math

import yaml
from test_ui import browser, go, open_cal, ui  # noqa: F401 - pytest fixtures

from dmx_suite import stagegeo as g
from dmx_suite.calibration import STANDARD

TRUE = {"mh_a": g.HeadPose((-2.0, 3.5, 3.0), (math.pi, 0.0, 0.2)),
        "mh_b": g.HeadPose((2.2, 3.8, 3.2), (math.pi, 0.0, -0.3))}


def test_calibration_wizard(ui):
    page, app, root, _errors = ui
    go(page, "heads")
    open_cal(page)
    page.wait_for_selector("#calibrate:not(.hidden) #cal-width")
    page.fill("#cal-width", "6")
    page.fill("#cal-depth", "4")
    page.click("#cal-body button.primary")
    page.wait_for_selector("#cal-standard")
    page.click("#cal-standard")
    page.wait_for_selector("#cal-pad")
    for fid, pose in TRUE.items():
        for mk, m in STANDARD.items():
            page.click(f"[data-cell='{fid}|{mk}']")
            page.wait_for_function(f"document.querySelector(\"[data-cell='{fid}|{mk}']\").classList.contains('on')")
            a = g.aim(pose, m)
            app.engine.override_position(fid, a.pan, a.tilt)  # the person dragging the pad onto the mark
            page.click("#cal-aim")
            page.wait_for_selector(f"[data-cell='{fid}|{mk}'].done")
    page.click("[data-step='solve']")
    page.click("#cal-solve")
    page.wait_for_selector(".cal-result[data-head='mh_b']")
    text = page.inner_text("#cal-body")
    assert "hung" in text and "error" in text
    page.click("#cal-save")
    page.wait_for_function("!document.querySelector('#cal-save') || document.querySelector('#cal-save').disabled")
    cal = yaml.safe_load((root / "rigs" / f"{app.names[0]}.yaml").read_text(encoding="utf-8"))["calibration"]
    assert set(cal["heads"]) == {"mh_a", "mh_b"} and cal["heads"]["mh_a"]["mount"] == "hung"
    page.click("#cal-close")
    page.wait_for_selector("#calibrate.hidden", state="attached")
    assert not app.engine.position_override  # the wizard let go of the heads


def test_stage_points_step_and_crosshairs(ui):
    """v9 C: Convert in the wizard's Stage points step; on the Heads pad a stage point's crosshair goes but
    doesn't drag."""
    page, app, root, _errors = ui
    data = app.store.read("rig", app.names[0])
    data["calibration"] = {"heads": {f: p.to_dict() for f, p in TRUE.items()}}
    spot = (0.4, 2.0, 0.0)
    data.setdefault("positions", {})["spot"] = {"heads": {f: {"pan": round(g.aim(p, spot).pan, 5),
                                                             "tilt": round(g.aim(p, spot).tilt, 5)} for f, p in TRUE.items()}}
    app.store.put("rig", app.names[0], data, "test")
    app.reload()
    go(page, "heads")
    open_cal(page)
    page.click("[data-step='points']")
    page.click("[data-convert='spot']")
    page.wait_for_function("document.querySelector(\"[data-point='spot']\")?.innerText.includes('at 0.4')")
    page.click("#cal-close")
    pts = lambda: yaml.safe_load((root / "points.yaml").read_text(encoding="utf-8"))["points"]  # noqa: E731 - v26
    before = pts()["spot"]
    page.evaluate("location.reload()")
    page.wait_for_selector("body.ready", timeout=10000)
    go(page, "heads")
    xh = "[data-pad='mh_a'] .xh.stage[data-xh='spot']"
    page.wait_for_selector(xh)
    page.wait_for_timeout(300)  # the pads redraw once the points arrive
    page.locator(xh).scroll_into_view_if_needed()
    box = page.locator(xh).bounding_box()
    page.mouse.move(box["x"] + 11, box["y"] + 11)
    page.mouse.down()
    page.mouse.move(box["x"] + 80, box["y"] + 60, steps=5)
    page.mouse.up()
    page.wait_for_timeout(300)
    assert pts()["spot"] == before  # not dragged: the stage point decides it


def test_room_zones_step(ui):
    """v9 E: add the audience box and turn safe park on in the wizard's Room zones step."""
    page, app, root, _errors = ui
    go(page, "heads")
    open_cal(page)
    page.click("[data-step='zones']")
    page.click("#cal-audience")
    page.wait_for_selector("[data-zone-row='Audience eyes']")
    page.wait_for_selector("[data-room-zones] [data-zone='Audience eyes']", state="attached")  # v10: the zone editor
    page.check("#cal-safe-park")
    show: dict = {}
    for _ in range(50):  # the save lands a moment after the tick
        p = root / "points.yaml"  # v26 B3: zones and safe park are show-wide
        show = (yaml.safe_load(p.read_text(encoding="utf-8")) or {}) if p.exists() else {}
        if show.get("safe_park"):
            break
        page.wait_for_timeout(100)
    assert show["zones"][0]["z"] == [1.0, 2.0] and show["safe_park"] is True
    page.click("#cal-close")


# ---------------------------------------------------------------- v9 F: views

HUNG_F = g.HeadPose((-1.5, 3.0, 3.0), (math.pi, 0.0, 0.3))
UP_F = g.HeadPose((2.0, 3.5, 1.5), (0.0, 0.0, -0.4))


def calibrated(page, app, root):
    data = app.store.read("rig", app.names[0])
    data["calibration"] = {"stage": {"width": 6, "depth": 4}, "heads": {"mh_a": HUNG_F.to_dict(), "mh_b": UP_F.to_dict()}}
    data.setdefault("positions", {})["spot"] = {"at": [0.5, 2.0, 0.0]}
    data["room_zones"] = [{"name": "Riser", "x": [-1.0, 1.0], "y": [1.0, 2.0], "z": [0.0, 2.0]}]
    app.store.put("rig", app.names[0], data, "test")
    app.reload()
    page.evaluate("location.reload()")
    page.wait_for_selector("body.ready", timeout=10000)


def rig_file(app, root):
    return yaml.safe_load((root / "rigs" / f"{app.names[0]}.yaml").read_text(encoding="utf-8"))


def poll(page, fn, tries=50):
    for _ in range(tries):
        v = fn()
        if v:
            return v
        page.wait_for_timeout(100)
    return fn()


def drag(page, sel, dx, dy, edge=False):
    box = page.locator(sel).first.bounding_box()
    x, y = (box["x"] + 4, box["y"] + box["height"] / 2) if edge else (box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + dx, y + dy, steps=6)
    page.mouse.up()


def test_js_head_model_matches_python(ui):
    page, *_ = ui
    for pose in (HUNG_F, UP_F):
        for pan, tilt in ((0.5, 0.6), (0.42, 0.7), (0.6, 0.55)):
            js = page.evaluate("""async ([pose, pan, tilt]) => {
                const m = await import('/static/js/stagegeo.js');
                return m.hit(pose, pan, tilt, 0); }""", [pose.to_dict(), pan, tilt])
            py = g.beam_hit(pose, pan, tilt)
            assert (js is None) == (py is None)
            if py is not None:
                assert g.norm(g.sub(tuple(js), py)) < 0.001


def test_layout_stage_layer_and_drags(ui):
    page, app, root, _errors = ui
    calibrated(page, app, root)
    go(page, "layout")
    page.wait_for_selector("#layout-grid .stage-layer [data-stage-point='spot']", state="attached")
    assert page.locator("#layout-grid .stage-layer [data-stage-head='mh_a']").count() == 1
    assert page.locator("#layout-grid .stage-layer [data-zone='Riser']").count() == 1
    drag(page, "#layout-grid .stage-layer [data-stage-point='spot'] circle", 60, 0)
    show = lambda: yaml.safe_load((root / "points.yaml").read_text(encoding="utf-8")) \
        if (root / "points.yaml").exists() else {}  # noqa: E731 - v26 B3: points and zones are show-wide
    moved = poll(page, lambda: (show().get("points") or {}).get("spot", {}).get("x", 0) > 0.6)
    assert moved, show()
    page.wait_for_timeout(500)  # the layer redraws once the saved point comes back
    page.wait_for_selector("#layout-grid .stage-layer [data-zone-hit='Riser']", state="attached")
    drag(page, "#layout-grid .stage-layer [data-zone-hit='Riser']", 0, -40, edge=True)  # by its edge, upstage
    assert poll(page, lambda: ((show().get("zones") or [{}])[0].get("y") or [0])[0] > 1.05), show()


def test_live_has_no_stage_or_follow_v15(ui):
    """v15: the stage in metres and Follow drag left Live (the 3D window has both; Layout keeps the stage layer)."""
    page, app, root, _errors = ui
    calibrated(page, app, root)
    go(page, "live")
    page.wait_for_selector("#live-grid .lightgrid .cell")
    assert page.locator("#live-follow, #live-stage").count() == 0
    assert page.locator("#live-grid .stage-layer").count() == 0
    go(page, "layout")
    page.wait_for_selector("#layout-grid .stage-layer", state="attached")


def test_heads_pad_follows_the_mount(ui):
    page, app, root, _errors = ui
    calibrated(page, app, root)
    go(page, "heads")
    page.wait_for_selector("[data-pad='mh_a'] .area.flip")
    assert page.locator("[data-pad='mh_b'] .area.flip").count() == 0  # upright: as before
    assert page.locator("[data-mini='mh_a']").count() == 1
    # a press near the top of a hung head's pad is low tilt (the pad is upside down)
    box = page.locator("[data-pad='mh_a'] .area").bounding_box()
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] * 0.1)
    assert poll(page, lambda: "mh_a" in app.engine.position_override)
    assert app.engine.position_override["mh_a"][1] < 0.2
