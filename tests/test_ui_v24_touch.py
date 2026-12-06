# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v24 B2.3: 3D Set up head by touch on a phone and a tablet (Low quality, phone=1): the stand picker, x / y / z,
Pick on floor, the jog pad, Set, Check front and Save, all with taps (no mouse, no keyboard)."""

import pytest
from playwright.sync_api import Error as PlaywrightError
from test_ui import TOKEN, browser, ui  # noqa: F401 - pytest fixtures
from test_ui_v13_setup import _wait
from test_ui_v22_axisset import _heads, _jog, _rig, _truth

from dmx_suite import stagegeo as g

SIZES = {"phone": (390, 800), "tablet": (1024, 768)}


def _touch_page(browser, web, size, query):
    w, h = SIZES[size]
    page = browser.new_page(viewport={"width": w, "height": h}, has_touch=True, is_mobile=size == "phone")
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"http://127.0.0.1:{web.port}/?t={TOKEN}")
    page.wait_for_selector("body.ready", timeout=10000)
    assert page.evaluate("matchMedia('(pointer: coarse) and (max-width: 1100px)').matches")
    page.goto(f"http://127.0.0.1:{web.port}/3d?phone=1&{query}")
    page.wait_for_selector("body.ready", timeout=20000)
    return page, errors


def _on_screen(page, sel):
    """Tappable: inside the viewport and not covered at its centre."""
    page.locator(sel).scroll_into_view_if_needed()
    return page.eval_on_selector(sel, """e => { const r = e.getBoundingClientRect();
      const x = r.left + r.width / 2, y = r.top + r.height / 2;
      return r.width > 0 && r.left >= 0 && r.right <= innerWidth && r.bottom <= innerHeight
        && (document.elementFromPoint(x, y) === e || e.contains(document.elementFromPoint(x, y))); }""")


def tap(page, sel):
    cover = None
    for _ in range(15):  # the panel redraws after each save, and a toast may pass over: retry once it has settled
        try:
            if _on_screen(page, sel):
                page.tap(sel, timeout=3000)
                return
            cover = page.eval_on_selector(sel, """e => { const r = e.getBoundingClientRect();
              const c = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
              return c ? `${c.tagName}#${c.id}.${c.className}` : "off screen"; }""")
        except PlaywrightError as e:
            if "not attached" not in str(e) and "Timeout" not in str(e):
                raise
        page.wait_for_timeout(300)
    raise AssertionError(f"{sel} can't be tapped (covered by {cover})")


@pytest.mark.parametrize("size", ["phone", "tablet"])
def test_set_up_head_by_touch(ui, browser, size):
    _page, app, root, _errors = ui
    truth = _truth(app)  # mh_a hung at (-2, 3, 3); the touches solve against it
    page, errors = _touch_page(browser, _page.web, size, "setup=heads&head=mh_a")
    try:
        page.wait_for_selector("#v3d-hs-panel [data-hs-step=place].on")
        page.evaluate("window.__v3d.setQuality('low')")
        place = lambda: (_rig(app, root).get("place3d") or {}).get("mh_a", {})  # noqa: E731
        # Place: typed x / y / z
        for sel, v, i in (("#v3d-hs-x", "-2", 0), ("#v3d-hs-y", "3", 1), ("#v3d-hs-z", "3", 2)):
            tap(page, sel)
            page.fill(sel, v)
            page.dispatch_event(sel, "change")
            assert _wait(page, lambda i=i, v=v: place().get("at", [0, 0, 0])[i] == float(v))
        # Pick on floor: tap the button, then tap the floor where the panel leaves some showing
        tap(page, "#v3d-hs-pick")
        free = page.evaluate("""(() => { const c = document.querySelector('#v3d-stage canvas'); const out = [];
          for (let y = 10; y < innerHeight; y += 20) for (let x = 10; x < innerWidth; x += 20)
            if (document.elementFromPoint(x, y) === c) out.push([x, y]);
          return out; })()""")
        assert free, "no canvas left to tap with the panel open"
        page.touchscreen.tap(*free[len(free) // 2])
        assert _wait(page, lambda: place().get("at", [0, 0])[:2] != [-2.0, 3.0])  # the tapped spot
        page.wait_for_selector("#v3d-hs-pick[aria-pressed=false]")
        page.wait_for_timeout(300)  # the panel redraws after the save
        # Mount
        tap(page, "#v3d-hs-next")
        tap(page, "#v3d-hs-panel [data-mount=hung]")
        page.wait_for_selector("#v3d-hs-panel [data-axis-tab=z]")
        # Point: the jog pad by touch moves the head, then Set per axis
        tap(page, "#v3d-hs-panel .match-pad")
        assert _wait(page, lambda: "mh_a" in app.engine.position_override)
        y = app.calibration.axis.y_dir("mh_a")
        for axis in ("z", "x", "y"):
            page.wait_for_selector(f"#v3d-hs-panel [data-axis-help={axis}]")
            vec = g.axis_target(axis, "hung", y)
            if axis == "y":  # on the floor, along the line under the arrow
                target = (truth.pos[0] + vec[0] * 2, truth.pos[1] + vec[1] * 2, 0.0)
            else:
                target = g.add(truth.pos, g.scale(vec, 5.0))
            _jog(app, truth, "mh_a", target)
            tap(page, "#v3d-axis-set")
        # Check and save
        page.wait_for_selector("#v3d-hs-panel [data-hs-step=check].on")
        tap(page, "#v3d-hs-front")
        tap(page, "#v3d-hs-yes")
        tap(page, "#v3d-axis-save")
        assert _wait(page, lambda: _heads(app, root).get("mh_a", {}).get("source") == "axis")
        # Save as stand, then the stand picker on mh_b
        page.wait_for_timeout(600)  # the side panel reloads and re-selects mh_a after a save
        page.wait_for_selector("[data-block=headsetup] [data-stand=save]")
        page.once("dialog", lambda d: d.accept("Touch stand"))
        tap(page, "[data-block=headsetup] [data-stand=save]")
        assert _wait(page, lambda: _heads(app, root).get("mh_a", {}).get("stand") == "Touch stand")
        page.wait_for_timeout(500)
        page.evaluate("window.__v3dDeep({setup: 'heads', head: 'mh_b'})")
        page.wait_for_selector("#v3d-hs-stand option[value='Touch stand']", state="attached")
        tap(page, "#v3d-hs-stand")
        page.select_option("#v3d-hs-stand", "Touch stand")
        tap(page, "#v3d-hs-panel [data-stand=apply]")
        assert _wait(page, lambda: _heads(app, root).get("mh_b", {}).get("source") == "stand")
        assert not errors
    finally:
        page.close()
