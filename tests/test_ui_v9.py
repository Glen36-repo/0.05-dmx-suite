# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v9 Part B in the browser: Heads > Calibrate heads - standard square, aim each head (pad and Aim here),
solve, see each head's mount and error, save."""

import math

import yaml
from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures

from dmx_suite import stagegeo as g
from dmx_suite.calibration import STANDARD

TRUE = {"mh_a": g.HeadPose((-2.0, 3.5, 3.0), (math.pi, 0.0, 0.2)),
        "mh_b": g.HeadPose((2.2, 3.8, 3.2), (math.pi, 0.0, -0.3))}


def test_calibration_wizard(ui):
    page, app, root, _errors = ui
    go(page, "heads")
    page.click("#cal-open")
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
    page.click("#cal-open")
    page.click("[data-step='points']")
    page.click("[data-convert='spot']")
    page.wait_for_function("document.querySelector(\"[data-point='spot']\")?.innerText.includes('at 0.4')")
    page.click("#cal-close")
    rig = lambda: yaml.safe_load((root / "rigs" / f"{app.names[0]}.yaml").read_text(encoding="utf-8"))  # noqa: E731
    before = rig()["positions"]["spot"]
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
    assert rig()["positions"]["spot"] == before  # not dragged: the stage point decides it


def test_room_zones_step(ui):
    """v9 E: add the audience box and turn safe park on in the wizard's Room zones step."""
    page, app, root, _errors = ui
    go(page, "heads")
    page.click("#cal-open")
    page.click("[data-step='zones']")
    page.click("#cal-audience")
    page.wait_for_selector("[data-zone-row='Audience eyes']")
    page.wait_for_selector(".cal-frame [data-zone='Audience eyes']", state="attached")
    page.check("#cal-safe-park")
    for _ in range(50):  # the save lands a moment after the tick
        rig = yaml.safe_load((root / "rigs" / f"{app.names[0]}.yaml").read_text(encoding="utf-8"))
        if (rig.get("calibration") or {}).get("safe_park"):
            break
        page.wait_for_timeout(100)
    assert rig["room_zones"][0]["z"] == [1.0, 2.0] and rig["calibration"]["safe_park"] is True
    page.click("#cal-close")
