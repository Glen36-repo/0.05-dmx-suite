# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v14 item 5 in the browser: bar_1 pixel 1 red - flip off, the red segment is the lowest one of the standing bar;
"Upside down" ticked, it's the top one (and still red on screen); the pixel 1 dot shows in Setup only; Flip selected
on several bars; Save writes `flip`; gig lock = no Setup."""

import yaml
from test_ui import browser, ui  # noqa: F401 - pytest fixtures
from test_ui_v13_live import _lens_xy, _pixel, _set_dark_but
from test_ui_v13_setup import _wait
from test_ui_v13_view3d import go_cam, open3d


def _lens_z(page, fid, i):
    return page.evaluate("""([fid, i]) => { const lens = window.__v3d.stageScene.lights.get(fid).userData.lenses[i];
      return lens.getWorldPosition(lens.position.clone()).z; }""", [fid, i])


def _rig(app, root):
    return yaml.safe_load((root / "rigs" / f"{app.names[0]}.yaml").read_text(encoding="utf-8"))


def _px1_visible(page, fid):
    return page.evaluate("""(fid) => { let on = null;
      window.__v3d.stageScene.lights.get(fid).traverse((c) => { if (c.userData.px1) on = c.visible; }); return on; }""", fid)


def test_upside_down_puts_pixel_1_on_top(ui):
    page, app, root, errors = ui
    _set_dark_but(app, "bar_1", 0)
    open3d(page)
    page.keyboard.press("n")  # names off, so a label can't sit over a lens
    go_cam(page, "front")
    n = page.evaluate("window.__v3d.stageScene.lights.get('bar_1').userData.lenses.length")
    assert _lens_z(page, "bar_1", 0) < _lens_z(page, "bar_1", n - 1)  # flip off: pixel 1 at the bottom
    assert _px1_visible(page, "bar_1") is False  # the dot only in Setup
    page.click("#v3d-setup")
    page.wait_for_selector("#v3d-side:not(.hidden)")
    assert _px1_visible(page, "bar_1") is True
    page.evaluate("window.__v3d.select(['bar_1'])")
    page.wait_for_selector("[data-f=flip]")
    assert page.locator("[data-f=flip] + span").inner_text() == "Upside down"
    assert page.locator("[data-f=flip-note]").count() == 1  # points at the layout reverse flag for effects
    page.check("[data-f=flip]")  # v26.1: saved at once, the model rebuilt from the saved place
    assert _wait(page, lambda: _lens_z(page, "bar_1", 0) > _lens_z(page, "bar_1", n - 1))  # pixel 1 now at the top
    assert _wait(page, lambda: (_rig(app, root).get("place3d") or {}).get("bar_1", {}).get("flip") is True)
    page.wait_for_function("window.__v3d.data.fixtures.find(f => f.id === 'bar_1').place.flip")
    page.click("#v3d-setup")  # leave Setup: the reloaded model keeps the flip
    page.wait_for_function("window.__v3d.live.cur.bar_1 && window.__v3d.live.cur.bar_1.pixels[0].colour === '#ff0000'")
    page.wait_for_timeout(300)
    assert _lens_z(page, "bar_1", 0) > _lens_z(page, "bar_1", n - 1)
    r, g, b = _pixel(page, *_lens_xy(page, "bar_1", 0))
    assert r > 150 and g < 90 and b < 90, (r, g, b)  # the red one is the top segment
    assert not errors


def test_truth_table_with_layout_reverse(ui):
    """reverse (Layout) and flip (3D) are independent: the 3D end follows flip only, so the two never cancel."""
    page, app, root, errors = ui
    from dmx_suite.layout import full_layout

    for reverse in (False, True):
        lay = {fid: p.to_dict() for fid, p in full_layout(app.engine.rig).items()}
        lay["bar_1"]["reverse"] = reverse
        app.save_layout(lay)
        assert bool(getattr(full_layout(app.engine.rig)["bar_1"], "reverse", False)) is reverse
        for flip in (False, True):
            app.set_place3d({"bar_1": {"at": [-3.75, 1.5, 0], "pose": "standing", "flip": flip}})
            open3d(page)
            n = page.evaluate("window.__v3d.stageScene.lights.get('bar_1').userData.lenses.length")
            top = _lens_z(page, "bar_1", 0) > _lens_z(page, "bar_1", n - 1)
            assert top is flip, (reverse, flip)
    assert not errors


def test_flip_selected_and_gig_lock(ui):
    page, app, root, errors = ui
    open3d(page)
    page.click("#v3d-setup")
    page.wait_for_selector("#v3d-side:not(.hidden)")
    page.click("#v3d-tab-lights")  # v26.1: the helpers are on the Lights tab and save at once
    page.evaluate("window.__v3d.select(['bar_1', 'bar_2'])")
    page.click("[data-helper=flip]")
    assert _wait(page, lambda: all((_rig(app, root).get("place3d") or {}).get(b, {}).get("flip") for b in ("bar_1", "bar_2")))
    page.evaluate("window.__v3d.select(['bar_1', 'bar_2'])")
    page.click("[data-helper=flip]")  # all on -> all off
    assert _wait(page, lambda: not any((_rig(app, root).get("place3d") or {}).get(b, {}).get("flip") for b in ("bar_1", "bar_2")))
    app.set_gig_lock(True)
    page.wait_for_selector("#v3d-readonly", timeout=5000)  # v26.1: Setup stays open, read-only, under gig lock
    assert page.is_disabled("[data-helper=flip]")
    app.set_gig_lock(False)
    assert not errors
