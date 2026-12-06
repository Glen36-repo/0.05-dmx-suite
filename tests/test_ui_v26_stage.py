# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v26 B1 (#86) in the browser: the 3D floor is the stage size (8 x 3 m from the front edge at y = 0), the Stage
fields write width and depth separately, and the Layout page shows / sets the same size."""

import yaml
from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures
from test_ui_v13_setup import _wait
from test_ui_v13_view3d import open3d


def _rig(app, root):
    return yaml.safe_load((root / "rigs" / f"{app.names[0]}.yaml").read_text(encoding="utf-8"))


FLOOR = """() => { const v = window.__v3d; let f = null;
  v.stageScene.room.traverse((m) => { if (m.userData.stageFloor) f = m; });
  f.geometry.computeBoundingBox(); const b = f.geometry.boundingBox.clone().applyMatrix4(f.matrixWorld);
  return [b.min.x, b.max.x, b.min.y, b.max.y]; }"""


def test_floor_is_the_stage_size_from_the_front_edge(ui):
    page, app, root, errors = ui
    app.set_room({"stage_width": 8.0, "stage_depth": 3.0})
    open3d(page)
    x0, x1, y0, y1 = page.evaluate(FLOOR)
    assert (round(x0, 3), round(x1, 3), round(y0, 3), round(y1, 3)) == (-4.0, 4.0, 0.0, 3.0)
    assert not errors


def test_stage_fields_write_width_and_depth_separately(ui):
    page, app, root, errors = ui
    app.set_room({"stage_width": 8.0, "stage_depth": 3.0})
    open3d(page)
    page.click("#v3d-setup")
    page.wait_for_selector("[data-room=stage_width]")
    page.fill("[data-room=stage_width]", "6")
    page.dispatch_event("[data-room=stage_width]", "change")
    assert _wait(page, lambda: _rig(app, root).get("stage_size") == {"width": 6.0, "depth": 3.0})
    page.wait_for_function("() => window.__v3d.data.stage.width === 6")
    x0, x1, y0, y1 = page.evaluate(FLOOR)
    assert (round(x1 - x0, 3), round(y1 - y0, 3)) == (6.0, 3.0)  # depth unchanged
    page.fill("[data-room=width]", "12")
    page.dispatch_event("[data-room=width]", "change")
    assert _wait(page, lambda: (_rig(app, root).get("room") or {}).get("width") == 12.0)
    assert _rig(app, root)["stage_size"] == {"width": 6.0, "depth": 3.0}  # room width is its own value
    assert not errors


def test_layout_page_shows_and_sets_the_same_size(ui):
    page, app, root, errors = ui
    app.set_room({"stage_width": 8.0, "stage_depth": 3.0})
    go(page, "layout")
    page.wait_for_function("document.querySelector('#stage-w')?.value === '8'")
    assert page.input_value("#stage-d") == "3"
    page.fill("#stage-d", "4")
    page.dispatch_event("#stage-d", "change")
    assert _wait(page, lambda: _rig(app, root).get("stage_size") == {"width": 8.0, "depth": 4.0})
    assert not errors
