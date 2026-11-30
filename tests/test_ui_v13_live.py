# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v13 Part C in the browser: bar_1 pixel 1 set red -> the screen at its lens is red and pixel 2 black; MASTER off ->
every lens dark but the kick light; the status strip explains a dark view; the simulator banner."""

from test_ui import browser, ui  # noqa: F401 - pytest fixtures
from test_ui_v13_view3d import open3d


def _lens_xy(page, fid, i):
    return page.evaluate("""([fid, i]) => {
      const v = window.__v3d, g = v.stageScene.lights.get(fid), lens = g.userData.lenses[i];
      const THREE_V = lens.getWorldPosition(lens.position.clone()); // a Vector3 in world space
      const p = THREE_V.project(v.cam3);
      return [(p.x + 1) / 2 * innerWidth, (1 - p.y) / 2 * innerHeight];
    }""", [fid, i])


def _pixel(page, x, y):
    """The colour drawn at (x, y) CSS px, read back from the 3D canvas (no image library needed)."""
    page.evaluate("window.__v3d.renderer.render(window.__v3d.stageScene.scene, window.__v3d.cam3)")
    return tuple(page.evaluate("""([x, y]) => { const r = window.__v3d.renderer, gl = r.getContext();
      const pr = r.getPixelRatio(), out = new Uint8Array(4);
      gl.readPixels(Math.round(x * pr), Math.round(gl.drawingBufferHeight - 1 - y * pr), 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, out);
      return [out[0], out[1], out[2]]; }""", [x, y]))


def _set_dark_but(app, fid, px_red):
    e = app.engine
    e.channel_test.clear()
    for f in e.rig.fixtures:
        if f.kind.value == "haze":
            continue
        for c in f.type.channels:
            if c.role not in ("pan", "tilt", "pan_fine", "tilt_fine"):
                e.channel_test[(f.universe, f.address + c.offset)] = 0
    f = e.rig.patch.fixtures[fid]
    red = next(c for c in f.type.channels if c.role == "red" and c.pixel == px_red)
    e.channel_test[(f.universe, f.address + red.offset)] = 255


def test_pixel_red_on_screen(ui):
    page, app, root, errors = ui
    _set_dark_but(app, "bar_1", 0)
    open3d(page)
    page.click("#v3d-overlays summary")
    page.uncheck("[data-ov=labels]")
    page.click("#v3d-overlays summary")
    page.click("[data-cam=front]")
    page.wait_for_function("window.__v3d.live.cur.bar_1 && window.__v3d.live.cur.bar_1.pixels[0].colour === '#ff0000'")
    page.wait_for_timeout(400)
    r, g, b = _pixel(page, *_lens_xy(page, "bar_1", 0))
    assert r > 150 and g < 90 and b < 90, (r, g, b)
    r2, g2, b2 = _pixel(page, *_lens_xy(page, "bar_1", 1))
    assert max(r2, g2, b2) < 60, (r2, g2, b2)
    assert not errors


def test_master_off_leaves_only_the_kick(ui):
    page, app, root, errors = ui
    app.ctl.select_show("band", "mid")
    open3d(page)
    page.wait_for_function("Object.keys(window.__v3d.live.cur).length > 5")
    app.engine.set_master(False)
    page.wait_for_function("window.__v3d.live.info && window.__v3d.live.info.master === false")
    page.wait_for_timeout(300)
    lit = page.evaluate("""() => { const out = {}; for (const [id, s] of Object.entries(window.__v3d.live.cur))
      out[id] = s.light || 0; return out; }""")
    exempt = set(app.engine.rig.exempt)
    assert all(v == 0 for k, v in lit.items() if k not in exempt), lit
    emissive = page.evaluate("""() => { const out = {}; for (const [id, g] of window.__v3d.stageScene.lights)
      out[id] = g.userData.lenses.reduce((m, l) => { const e = l.material.emissive; return Math.max(m, e.r, e.g, e.b); }, 0);
      return out; }""")
    assert all(v < 1e-3 for k, v in emissive.items() if k not in exempt), emissive
    assert "MASTER" in page.inner_text("#v3d-status") and "off" in page.inner_text("[data-st=master]")
    assert page.get_attribute("#v3d-status", "title")  # explains the dark view
    app.engine.set_master(True)
    assert not errors
