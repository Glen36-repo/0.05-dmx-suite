# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v22.2 Set up head in the 3D window: one panel, four steps since v24 (Place, Mount, Point, Check). Place and
Mount save at once (x / y typed or picked, height, the mount writes the rig mount and the model's pose); Point is the
Axis set session (Z, then X and Y anywhere along their line; Enter = Set); Save waits for Point at front centre
answered Yes (a target ring there); No offers the fixes. Also: the stand shortcut at the top of Place and Save as
stand, Clear with the room-zone warning and Undo, gig lock. v26.1: the head's card on Setup › Moving heads opens the
wizard (Full wizard) inside the card; Save as stand and Clear are on the card."""

import yaml
from test_ui import browser, ui  # noqa: F401 - pytest fixtures
from test_ui_v13_setup import _wait
from test_ui_v13_view3d import open3d

from dmx_suite import stagegeo as g

TARGET = 'window.__v3d.stageScene.scene.children.some((c) => c.name === "hs-target")'  # v24: the Check ring


def _rig(app, root):
    return yaml.safe_load((root / "rigs" / f"{app.names[0]}.yaml").read_text(encoding="utf-8"))


def _heads(app, root):
    return (_rig(app, root).get("calibration") or {}).get("heads") or {}


def _open(page, fid="mh_a"):
    """Setup on, the head selected: its card on the Moving heads tab (v26.1)."""
    open3d(page)
    page.click("#v3d-setup")
    page.wait_for_selector("#v3d-side:not(.hidden)")
    page.evaluate(f"window.__v3d.select(['{fid}'])")
    page.wait_for_selector(f"[data-hc={fid}].on")


def _wizard(page, fid="mh_a"):
    """The card's Full wizard: Set up head inside the card."""
    page.click(f"[data-hc={fid}] [data-hc-wizard]")
    page.wait_for_selector(f"[data-hc={fid}] #v3d-hs-panel")


def _truth(app, fid="mh_a", at=(-2.0, 3.0, 3.0)):
    app.calibration.set_mount({"fixture": fid, "mount": "hung"})
    app.set_place3d({fid: {"at": list(at), "pose": "hung", "face": 0}})
    return g.match_pose_of(app.calibration.axis.position(fid), "hung", 25.0, 0.5, 540, 270)


def _jog(app, truth, fid, target):
    a = g.aim(truth, target)
    app.engine.override_position(fid, a.pan, a.tilt)  # jogged onto the target (the pad does this)
    app.engine.tick()


def _point(page, app, truth, fid="mh_a"):
    """Step 3: Z, X on the wall straight ahead, Y on the floor line under its arrow; solves itself -> step 4.
    The last touch is set with Enter on the jog pad (v24)."""
    page.click("[data-hs-step=point]")
    page.wait_for_selector("#v3d-hs-panel [data-axis-tab=z]")
    assert page.evaluate("window.__v3d.stageScene.scene.children.some((c) => c.userData.gizmo)")
    y = app.calibration.axis.y_dir(fid)
    for axis in ("z", "x", "y"):
        page.wait_for_selector(f"#v3d-hs-panel [data-axis-help={axis}]")
        vec = g.axis_target(axis, "hung", y)
        if axis == "y":  # on the floor, along the line under the arrow
            target = (truth.pos[0] + vec[0] * 2, truth.pos[1] + vec[1] * 2, 0.0)
        else:
            target = g.add(truth.pos, g.scale(vec, 5.0))
        _jog(app, truth, fid, target)
        if axis == "y":
            page.focus("#v3d-hs-panel .match-pad")
            page.keyboard.press("Enter")  # v24: Enter = Set
        else:
            page.click("#v3d-axis-set")
    page.wait_for_selector("#v3d-hs-panel [data-hs-step=check].on")
    page.wait_for_selector("#v3d-hs-panel [data-axis-good='1']")
    assert page.locator("#v3d-hs-panel [data-axis-row]").count() == 3


def _check_and_save(page, app, truth, fid="mh_a"):
    assert page.is_disabled("#v3d-axis-save")  # Save waits for the front check
    assert not page.evaluate(TARGET)
    page.click("#v3d-hs-front")
    page.wait_for_selector("#v3d-hs-yes")
    assert page.evaluate(TARGET)  # v24: the ring at front centre
    pan, tilt = app.engine.position_override[fid]
    assert g.norm(g.sub(g.beam_hit(truth, pan, tilt), (0.0, 0.0, 0.0))) < 0.1  # the real head lands on front centre
    assert page.is_disabled("#v3d-axis-save")
    page.click("#v3d-hs-yes")
    page.click("#v3d-axis-save")
    page.wait_for_selector("#v3d-hs-panel", state="detached")
    assert not page.evaluate(TARGET)  # freed on save


def test_place_and_mount_save_at_once(ui):
    page, app, root, errors = ui
    _open(page)
    _wizard(page)
    page.wait_for_selector("#v3d-hs-panel [data-hs-step=place].on")
    assert page.locator("#v3d-hs-panel [data-hs-step]").count() == 4
    assert "stage left" in page.inner_text("[data-hs-help=place]")
    assert page.is_disabled("[data-hs-step=point]") and page.is_disabled("[data-hs-step=check]")  # no mount yet
    page.fill("#v3d-hs-x", "-1.5")
    page.dispatch_event("#v3d-hs-x", "change")
    place = lambda: (_rig(app, root).get("place3d") or {}).get("mh_a", {})  # noqa: E731
    assert _wait(page, lambda: place().get("at", [0])[0] == -1.5)
    page.click("#v3d-hs-pick")  # then a click on the floor under the head
    page.evaluate("window.__v3d.axis.room({x: -2.0, y: 2.5, z: 0})")
    assert _wait(page, lambda: place().get("at", [0, 0])[:2] == [-2.0, 2.5])
    page.fill("#v3d-hs-z", "3.2")  # height on the same step
    page.dispatch_event("#v3d-hs-z", "change")
    assert _wait(page, lambda: place().get("at", [0, 0, 0])[2] == 3.2)
    page.click("#v3d-hs-next")
    page.wait_for_selector("#v3d-hs-panel [data-hs-step=mount].on")
    assert page.is_disabled("#v3d-hs-next")  # step 2 needs a mount
    page.click("[data-mount=hung]")
    assert _wait(page, lambda: (_rig(app, root).get("mount") or {}).get("mh_a") == "hung")
    assert place().get("pose") == "hung"  # one setting: the calibration mount and the model
    page.wait_for_selector("#v3d-hs-panel [data-hs-step=point].on")  # on to Point
    zaxis = page.evaluate("() => window.__v3d.stageScene.lights.get('mh_a').matrixWorld.elements[10]")
    assert zaxis < -0.9  # the model hangs
    page.click("#v3d-hs-cancel")
    page.wait_for_selector("#v3d-hs-panel", state="detached")
    assert page.locator("[data-hc=mh_a] [data-f=pose]").count() == 0  # no Pose / Face for a head
    assert page.locator("#v3d-side [data-f=pose]:visible").count() == 0
    assert not errors


def test_whole_set_up_and_badge(ui):
    page, app, root, errors = ui
    truth = _truth(app)
    _open(page)
    _wizard(page)
    _point(page, app, truth)
    _check_and_save(page, app, truth)
    assert _wait(page, lambda: _heads(app, root).get("mh_a", {}).get("source") == "axis")
    assert _heads(app, root)["mh_a"]["touches"] == {"z": "z", "x": "line", "y": "line"}
    page.wait_for_selector("#v3d-hs-panel", state="detached")
    page.evaluate("window.__v3d.select(['mh_a'])")
    page.wait_for_selector("[data-hc=mh_a] [data-badge=axis]")
    assert not page.evaluate("window.__v3d.stageScene.scene.children.some((c) => c.userData.gizmo)")
    assert not errors


def test_no_at_front_centre_offers_the_fixes(ui):
    page, app, root, errors = ui
    truth = _truth(app)
    _open(page)
    _wizard(page)
    _point(page, app, truth)
    page.click("#v3d-hs-front")
    page.click("#v3d-hs-no")
    page.wait_for_selector("#v3d-hs-why")
    assert page.is_disabled("#v3d-axis-save")
    for fix in ("x", "mount", "z", "place"):
        assert page.locator(f"#v3d-hs-why [data-hs-fix={fix}]").count() == 1
    assert page.evaluate(TARGET)
    page.click("[data-hs-fix=x]")
    page.wait_for_selector("#v3d-hs-panel [data-hs-step=point].on")
    assert not page.evaluate(TARGET)  # off the step
    page.wait_for_selector("#v3d-hs-panel [data-axis-tab=x].on")
    assert not errors


def test_stand_save_and_apply(ui):
    page, app, root, errors = ui
    truth = _truth(app)
    _open(page)
    _wizard(page)
    _point(page, app, truth)
    _check_and_save(page, app, truth)
    assert _wait(page, lambda: _heads(app, root).get("mh_a", {}).get("source") == "axis")
    page.evaluate("window.__v3d.select(['mh_a'])")
    page.wait_for_selector("[data-hc=mh_a] [data-badge=axis]")
    page.once("dialog", lambda d: d.accept("MHL36 left"))
    page.click("[data-hc=mh_a] [data-stand=save]")
    assert _wait(page, lambda: _heads(app, root).get("mh_a", {}).get("stand") == "MHL36 left")
    page.wait_for_timeout(500)  # the panel reloads and re-selects mh_a after a save
    page.evaluate("window.__v3d.select(['mh_b'])")
    page.wait_for_selector("[data-hc=mh_b].on")
    _wizard(page, "mh_b")
    page.wait_for_selector("#v3d-hs-panel [data-hs-step=place].on")  # v24: stands sit at the top of Place
    page.wait_for_selector("#v3d-hs-stand option[value='MHL36 left']", state="attached")
    page.select_option("#v3d-hs-stand", "MHL36 left")
    page.click("#v3d-hs-panel [data-stand=apply]")
    assert _wait(page, lambda: _heads(app, root).get("mh_b", {}).get("source") == "stand")
    page.wait_for_selector("#v3d-hs-panel [data-hs-step=point].on")
    page.wait_for_selector("#v3d-hs-panel [data-axis-tab=z]")
    assert page.evaluate("window.__v3d.axis.st.pan_sign") is not None  # a stand knows its pan: Z and X are enough
    page.wait_for_selector("[data-hc=mh_b] [data-badge=approximate]")
    assert not errors


def test_clear_lists_the_room_zone_and_undo_puts_it_back(ui):
    page, app, root, errors = ui
    truth = _truth(app)
    data = app.store.read("rig", app.names[0])
    data["room_zones"] = [{"name": "drummer", "x": [-0.5, 0.5], "y": [3.0, 4.0], "z": [0.0, 2.0]}]
    app.store.put("rig", app.names[0], data, "zone")
    app.reload()
    _open(page)
    _wizard(page)
    _point(page, app, truth)
    _check_and_save(page, app, truth)
    assert _wait(page, lambda: _heads(app, root).get("mh_a", {}).get("source") == "axis")
    page.evaluate("window.__v3d.select(['mh_a'])")
    page.click("[data-hc=mh_a] [data-hc-clear]")
    page.wait_for_selector("#clear-dialog li.warn")
    assert "drummer" in page.inner_text("#clear-dialog li.warn")
    page.click("#clear-ok")
    assert _wait(page, lambda: "mh_a" not in _heads(app, root))
    page.click("#clear-undo")
    assert _wait(page, lambda: _heads(app, root).get("mh_a", {}).get("source") == "axis")
    assert not errors


def test_gig_lock_turns_set_up_and_clear_off(ui):
    page, app, root, errors = ui
    _truth(app)
    _open(page)
    assert not page.is_disabled("[data-hc=mh_a] [data-hc-wizard]")
    app.set_gig_lock(True)  # Setup read-only (v26.1); Set up head and Clear can't be used
    page.wait_for_function("""() => { const a = document.querySelector('[data-hc=mh_a] [data-hc-wizard]'),
      c = document.querySelector('[data-hc=mh_a] [data-hc-clear]');
      return (!a || a.disabled || !a.offsetParent) && (!c || c.disabled || !c.offsetParent); }""")
    assert not errors
