# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v13 Part F in the browser: a second view keeps its own camera, Screenshot saves a PNG, snapshot_3d comes back
through an open window (and says to open one when none is), open_3d from a browser session points at the button, a
hidden window draws nothing, and the draw budgets are measured (software WebGL here: logged, the gig laptop is the
real check)."""

import pytest
from test_ui import TOKEN, browser, ui  # noqa: F401 - pytest fixtures
from test_ui_v13_view3d import cam, open3d

from dmx_suite.claude_tools import DmxTools
from dmx_suite.store import StoreError


def _tools(page):
    from urllib.parse import urlparse

    u = urlparse(page.url)
    return DmxTools(url=f"{u.scheme}://{u.netloc}", token=TOKEN)


def test_second_view_keeps_its_own_camera(ui):
    page, app, root, errors = ui
    open3d(page, "?view=2")
    page.click("[data-cam=top]")
    two = cam(page)
    page.wait_for_timeout(800)
    open3d(page)
    page.click("[data-cam=side]")
    one = cam(page)
    page.wait_for_timeout(800)
    open3d(page, "?view=2")
    assert all(abs(a - b) < 0.01 for a, b in zip(cam(page), two))
    open3d(page)
    assert all(abs(a - b) < 0.01 for a, b in zip(cam(page), one))
    assert not errors


def test_screenshot_png(ui):
    page, app, root, errors = ui
    open3d(page)
    page.wait_for_function("window.__v3d.frames > 2")
    with page.expect_download() as dl:
        page.click("#v3d-shot")
    path = dl.value.path()
    assert open(path, "rb").read(8) == b"\x89PNG\r\n\x1a\n"
    assert not errors


def test_snapshot_3d_through_an_open_window(ui):
    page, app, root, errors = ui
    t = _tools(page)
    with pytest.raises(StoreError, match="open"):
        t.snapshot_3d()  # nothing open: say so
    open3d(page)
    page.wait_for_function("window.__v3d.live && window.__v3d.live.info")
    png = t.snapshot_3d("top", 640, 360)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    import struct

    w, h = struct.unpack(">II", png[16:24])
    assert (w, h) == (640, 360)
    assert page.evaluate("window.__v3d.camera.preset") == "audience"  # the window's own view is put back
    assert "3D button" in t.open_3d()  # a browser session: open it from the 3D button
    assert not errors


def test_hidden_window_draws_nothing(ui):
    page, app, root, errors = ui
    open3d(page)
    page.wait_for_function("window.__v3d.frames > 3")
    page.evaluate("Object.defineProperty(document, 'hidden', {configurable: true, get: () => true}); "
                  "document.dispatchEvent(new Event('visibilitychange'))")
    page.wait_for_timeout(300)
    n = page.evaluate("window.__v3d.frames")
    page.wait_for_timeout(1000)
    assert page.evaluate("window.__v3d.frames") == n
    page.evaluate("Object.defineProperty(document, 'hidden', {configurable: true, get: () => false}); "
                  "document.dispatchEvent(new Event('visibilitychange'))")
    page.wait_for_function(f"window.__v3d.frames > {n}")
    assert not errors


def test_draw_budgets_measured(ui, capsys):
    page, app, root, errors = ui
    open3d(page)
    page.wait_for_function("window.__v3d.frames > 3")
    ms = page.evaluate("""() => { const v = window.__v3d; const t0 = performance.now();
      for (let i = 0; i < 30; i++) {
        for (const fn of v.hooks.tick) fn(v, 0.033, performance.now());
        v.renderer.render(v.stageScene.scene, v.cam3);
      }
      return (performance.now() - t0) / 30; }""")
    big = page.evaluate("""() => { const v = window.__v3d; const d = JSON.parse(JSON.stringify(v.data));
      const bar = d.fixtures.find((f) => f.kind === 'bar'); d.fixtures = [];
      for (let i = 0; i < 200; i++) d.fixtures.push({ ...JSON.parse(JSON.stringify(bar)), id: 'b' + i,
        place: { ...bar.place, at: [(i % 20) - 10, Math.floor(i / 20), 0] } });
      d.types[bar.type] = { ...d.types[bar.type], pixels: 5 };
      v.stageScene.build(d, v.state.overlays); v.level = 'low'; v.applyLevel();
      const t0 = performance.now(); for (let i = 0; i < 10; i++) v.renderer.render(v.stageScene.scene, v.cam3);
      return [(performance.now() - t0) / 10, v.stageScene.lights.size]; }""")
    with capsys.disabled():
        print(f"\n3D budget (software WebGL): Full rig Medium {ms:.1f} ms/frame ({1000 / ms:.0f} fps); "
              f"200 lights / 1000 px Low {big[0]:.1f} ms/frame ({1000 / big[0]:.0f} fps)")
    assert big[1] == 200
    assert not errors


def test_lost_gpu_stops_only_the_3d_window(ui):
    page, app, root, errors = ui
    open3d(page)
    page.wait_for_function("window.__v3d.frames > 2")
    sent = app.engine.frames_sent
    page.evaluate("window.__v3d.renderer.getContext().getExtension('WEBGL_lose_context').loseContext()")
    page.wait_for_selector("#v3d-reload")  # "3D stopped — Reload"
    assert "3D stopped" in page.inner_text("#v3d-fallback")
    page.wait_for_timeout(300)
    assert app.engine.frames_sent > sent  # the engine and DMX carry on
    assert app.snapshot()["master"] is not None
    assert not [e for e in errors if "CONTEXT_LOST" not in e]
    errors.clear()
