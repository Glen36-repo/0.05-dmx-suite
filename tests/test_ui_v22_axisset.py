# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v22 items 1, 3 and 4 in the 3D window: a whole Axis set on the simulator (gizmo shown, Z / X / Y tabs, Floor line
/ Wall, Set, Solve, Save -> source axis, badge Axis set); Save as stand and apply it to the other head (badge
Approximate); Clear with the confirm listing the room-zone loss, then Undo; gig lock -> Axis set and Clear off."""

import yaml
from test_ui import browser, ui  # noqa: F401 - pytest fixtures
from test_ui_v13_setup import _wait
from test_ui_v13_view3d import open3d

from dmx_suite import stagegeo as g


def _rig(app, root):
    return yaml.safe_load((root / "rigs" / f"{app.names[0]}.yaml").read_text(encoding="utf-8"))


def _heads(app, root):
    return (_rig(app, root).get("calibration") or {}).get("heads") or {}


def _open(page, fid="mh_a"):
    open3d(page)
    page.click("#v3d-setup")
    page.wait_for_selector("#v3d-side:not(.hidden)")
    page.evaluate(f"window.__v3d.select(['{fid}'])")
    page.wait_for_selector("[data-block=axis]")


def _truth(app, fid="mh_a", at=(-2.0, 3.0, 3.0)):
    app.calibration.set_mount({"fixture": fid, "mount": "hung"})
    app.set_place3d({fid: {"at": list(at), "pose": "hung", "face": 0}})
    return g.match_pose_of(app.calibration.axis.position(fid), "hung", 25.0, 0.5, 540, 270)


def _axis_set(page, app, truth, fid="mh_a"):
    page.click("#v3d-axis")
    page.wait_for_selector("#v3d-axis-panel [data-axis-tab=z]")
    assert page.evaluate("window.__v3d.stageScene.scene.children.some((c) => c.userData.gizmo)")
    y = app.calibration.axis.y_dir(fid)
    for axis, ref in (("z", None), ("x", "wall"), ("y", "floor")):
        page.wait_for_selector(f"#v3d-axis-panel [data-axis-help={axis}]")
        if ref:
            page.check(f"#v3d-axis-panel [data-ref={ref}]")
        vec = g.axis_target(axis, "hung", y)
        if ref == "floor":
            vec = g.unit(g.sub((truth.pos[0] + vec[0] * 2, truth.pos[1] + vec[1] * 2, 0.0), truth.pos))
        a = g.aim(truth, g.add(truth.pos, g.scale(vec, 5.0)))
        app.engine.override_position(fid, a.pan, a.tilt)  # jogged onto the axis (the pad does this)
        app.engine.tick()
        page.click("#v3d-axis-set")
        page.wait_for_selector(f"#v3d-axis-panel [data-axis-tab={axis}][data-done='1']")
    page.click("#v3d-axis-solve")
    page.wait_for_selector("#v3d-axis-panel [data-axis-good='1']")
    assert page.locator("#v3d-axis-panel [data-axis-row]").count() == 3
    page.click("#v3d-axis-save")


def test_whole_axis_set_and_badge(ui):
    page, app, root, errors = ui
    truth = _truth(app)
    _open(page)
    _axis_set(page, app, truth)
    assert _wait(page, lambda: _heads(app, root).get("mh_a", {}).get("source") == "axis")
    assert _heads(app, root)["mh_a"]["touches"] == {"z": "z", "x": "wall", "y": "floor"}
    page.wait_for_selector("#v3d-axis-panel", state="detached")
    page.evaluate("window.__v3d.select(['mh_a'])")
    page.wait_for_selector("[data-block=match] [data-badge=axis]")
    assert not page.evaluate("window.__v3d.stageScene.scene.children.some((c) => c.userData.gizmo)")
    assert not errors


def test_stand_save_and_apply(ui):
    page, app, root, errors = ui
    truth = _truth(app)
    _open(page)
    _axis_set(page, app, truth)
    assert _wait(page, lambda: _heads(app, root).get("mh_a", {}).get("source") == "axis")
    page.evaluate("window.__v3d.select(['mh_a'])")
    page.wait_for_selector("[data-block=match] [data-badge=axis]")
    page.once("dialog", lambda d: d.accept("MHL36 left"))
    page.click("[data-stand=save]")
    assert _wait(page, lambda: _heads(app, root).get("mh_a", {}).get("stand") == "MHL36 left")
    page.wait_for_timeout(500)  # the panel reloads and re-selects mh_a after a save
    page.evaluate("window.__v3d.select(['mh_b'])")
    page.wait_for_selector("[data-block=axis][data-head=mh_b] #v3d-stand option[value='MHL36 left']", state="attached")
    page.select_option("#v3d-stand", "MHL36 left")
    page.click("[data-stand=apply]")
    ok = _wait(page, lambda: _heads(app, root).get("mh_b", {}).get("source") == "stand")
    assert ok
    page.wait_for_selector("[data-block=match] [data-badge=approximate]")
    assert not errors


def test_clear_lists_the_room_zone_and_undo_puts_it_back(ui):
    page, app, root, errors = ui
    truth = _truth(app)
    data = app.store.read("rig", app.names[0])
    data["room_zones"] = [{"name": "drummer", "x": [-0.5, 0.5], "y": [3.0, 4.0], "z": [0.0, 2.0]}]
    app.store.put("rig", app.names[0], data, "zone")
    app.reload()
    _open(page)
    _axis_set(page, app, truth)
    assert _wait(page, lambda: _heads(app, root).get("mh_a", {}).get("source") == "axis")
    page.evaluate("window.__v3d.select(['mh_a'])")
    page.click("#v3d-clear")
    page.wait_for_selector("#clear-dialog li.warn")
    assert "drummer" in page.inner_text("#clear-dialog li.warn")
    page.click("#clear-ok")
    assert _wait(page, lambda: "mh_a" not in _heads(app, root))
    page.click("#clear-undo")
    assert _wait(page, lambda: _heads(app, root).get("mh_a", {}).get("source") == "axis")
    assert not errors


def test_gig_lock_turns_axis_set_and_clear_off(ui):
    page, app, root, errors = ui
    _truth(app)
    _open(page)
    assert not page.is_disabled("#v3d-axis")
    app.set_gig_lock(True)  # Setup closes / greys out; Axis set and Clear can't be used
    page.wait_for_function("""() => { const a = document.querySelector('#v3d-axis'), c = document.querySelector('#v3d-clear');
      return (!a || a.disabled || !a.offsetParent) && (!c || c.disabled || !c.offsetParent); }""")
    assert not errors
