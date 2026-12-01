# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v14 item 3 in the browser: the 3D window's Names overlay (key N, the checkbox) hides every light name, the
not-confirmed / approximate outlines stay, full screen doesn't change it, it comes back after a reload, a window saved
by v13 with labels off opens with Names off, and the screenshot honours it."""

from test_ui import browser, ui  # noqa: F401 - pytest fixtures
from test_ui_v13_view3d import open3d

VISIBLE_NAMES = """() => { const s = window.__v3d.stageScene;
  return s.overlays.names.visible ? s.overlays.names.children.filter((c) => c.userData.name && c.visible).length : 0; }"""


def _name_xy(page, fid):
    return page.evaluate("""(fid) => { const v = window.__v3d;
      const lab = v.stageScene.overlays.names.children.find((c) => c.userData.name === fid);
      const p = lab.position.clone().project(v.cam3);
      return [(p.x + 1) / 2 * innerWidth, (1 - p.y) / 2 * innerHeight]; }""", fid)


def _shot_pixel(page, x, y):
    """The colour at (x, y) CSS px in the Screenshot button's PNG (the same capture the button saves)."""
    return tuple(page.evaluate("""async ([x, y]) => {
      const { capture } = await import("/static/js/view3d/extras.js");
      const v = window.__v3d, url = capture(v), img = new Image();
      await new Promise((ok) => { img.onload = ok; img.src = url; });
      const c = document.createElement("canvas"); c.width = img.width; c.height = img.height;
      const ctx = c.getContext("2d"); ctx.drawImage(img, 0, 0);
      const pr = v.renderer.getPixelRatio(), d = ctx.getImageData(Math.round(x * pr), Math.round(y * pr), 1, 1).data;
      return [d[0], d[1], d[2]]; }""", [x, y]))


def test_names_toggle_key_and_checkbox(ui):
    page, app, root, errors = ui
    open3d(page)
    n = len(app.engine.rig.fixtures)
    assert page.evaluate(VISIBLE_NAMES) == n  # on by default: one name per light
    outlines = page.evaluate("window.__v3d.stageScene.outlines.children.length")
    assert outlines > 0  # the shipped rig is seeded, so not confirmed
    page.keyboard.press("n")
    assert page.evaluate(VISIBLE_NAMES) == 0
    assert page.evaluate("window.__v3d.stageScene.outlines.visible")  # outline colour stays
    assert page.evaluate("window.__v3d.stageScene.outlines.children.length") == outlines
    page.click("#v3d-overlays summary")
    assert not page.is_checked("[data-ov=names]")  # the checkbox follows the key
    page.check("[data-ov=names]")
    assert page.evaluate(VISIBLE_NAMES) == n
    page.uncheck("[data-ov=names]")
    assert page.evaluate(VISIBLE_NAMES) == 0
    assert not errors


def test_names_survive_full_screen_and_reload(ui):
    page, app, root, errors = ui
    open3d(page)
    page.keyboard.press("n")
    page.evaluate("window.__v3d.toggleFull()")
    page.wait_for_timeout(200)
    assert page.evaluate(VISIBLE_NAMES) == 0  # full screen doesn't change it
    page.evaluate("window.__v3d.toggleFull()")
    page.wait_for_timeout(200)
    assert page.evaluate(VISIBLE_NAMES) == 0
    page.wait_for_timeout(900)  # saved (debounced)
    page.reload()
    page.wait_for_selector("body.ready", timeout=20000)
    assert page.evaluate(VISIBLE_NAMES) == 0
    assert page.evaluate("window.__v3d.state.overlays.names") is False
    assert not errors


def test_v13_labels_off_opens_with_names_off(ui):
    page, app, root, errors = ui
    open3d(page)
    got = page.evaluate("""async () => { const { overlaysFrom } = await import("/static/js/view3d/main.js");
      return [overlaysFrom({ labels: false }), overlaysFrom({ labels: true }), overlaysFrom(null)]; }""")
    off, on, none = got
    assert off["names"] is False and "labels" not in off
    assert on["names"] is True and none["names"] is True
    assert not errors


def test_screenshot_honours_names(ui):
    page, app, root, errors = ui
    open3d(page)
    page.click("[data-cam=front]")
    page.wait_for_function("window.__v3d.frames > 2")
    fid = next(f.id for f in app.engine.rig.fixtures if f.kind.value != "haze")
    x, y = _name_xy(page, fid)
    with_names = _shot_pixel(page, x, y)
    page.keyboard.press("n")
    without = _shot_pixel(page, x, y)
    assert with_names != without  # the name's backing was drawn there, and isn't with Names off
    page.keyboard.press("n")
    assert _shot_pixel(page, x, y) == with_names
    assert not errors
