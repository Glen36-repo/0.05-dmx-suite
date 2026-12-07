# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v13 Part B in the browser (software WebGL): the 3D window loads, one model per patched light, camera presets land,
overlays toggle and are kept, the camera comes back after a reload, the 3D button opens one window and a second press
focuses it, the main window never loads three.js, no request leaves this computer, and no WebGL -> the 2D fallback."""

import re
from urllib.parse import urlparse

import pytest
from test_ui import TOKEN, browser, ui  # noqa: F401 - pytest fixtures


def open3d(page, query=""):
    u = urlparse(page.url)
    page.goto(f"{u.scheme}://{u.netloc}/3d{query}")
    page.wait_for_selector("body.ready", timeout=20000)
    return page


def go_cam(page, name):
    """v26.1: a camera preset - from the Camera menu when the toolbar has folded the presets into it."""
    sel = f"[data-cam={name}]"
    if not page.is_visible(sel):
        page.click("#v3d-cam-menu summary")
    page.click(sel)


def cam(page):
    return page.evaluate("[...window.__v3d.cam3.position.toArray(), ...window.__v3d.camera.target.toArray()]")


def test_loads_with_every_light_and_presets(ui):
    page, app, root, errors = ui
    hosts = set()
    page.on("request", lambda r: hosts.add(urlparse(r.url).hostname))
    open3d(page)
    n = page.evaluate("window.__v3d.stageScene.lights.size")
    assert n == len(app.engine.rig.fixtures)  # every patched light of the rig (the haze machine as a box)
    page.wait_for_function("window.__v3d.frames > 3")
    go_cam(page, "top")
    x, y, z, tx, ty, tz = cam(page)
    assert z > 8 and abs(x) < 0.01 and abs(y - ty) < 0.01  # straight down over the stage
    page.keyboard.press("1")  # Audience: eye height, 6 m in front
    x, y, z, *_ = cam(page)
    assert abs(z - 1.6) < 0.01 and abs(y + 6) < 0.01
    go_cam(page, "drummer")
    assert cam(page)[1] > 2
    assert hosts <= {"127.0.0.1"}  # nothing off this computer (offline)
    assert not errors


def test_overlays_quality_and_camera_come_back(ui):
    page, app, root, errors = ui
    open3d(page)
    page.click("#v3d-overlays summary")
    page.uncheck("[data-ov=grid]")
    assert page.evaluate("window.__v3d.stageScene.overlays.grid.visible") is False
    page.select_option("#v3d-quality", "low")
    go_cam(page, "side")
    want = cam(page)
    page.wait_for_timeout(900)  # saved (debounced)
    page.reload()
    page.wait_for_selector("body.ready", timeout=20000)
    assert page.evaluate("window.__v3d.stageScene.overlays.grid.visible") is False
    assert page.input_value("#v3d-quality") == "low"
    got = cam(page)
    assert all(abs(a - b) < 0.01 for a, b in zip(got, want))
    assert not errors


def test_badges_and_simulator_banner(ui):
    page, app, root, errors = ui
    open3d(page)
    page.wait_for_selector("#v3d-status #v3d-sim")  # v26.1: in the status bar (it was a banner over the toolbar)
    assert "Simulator" in page.inner_text("#v3d-sim")
    assert re.search(r"\d+ not confirmed", page.inner_text("#v3d-unconfirmed"))
    assert not errors


def test_button_opens_one_window_and_main_page_skips_three(ui):
    page, app, root, errors = ui
    seen = []
    page.on("request", lambda r: seen.append(r.url))
    page.reload()
    page.wait_for_selector("body.ready")
    assert not [u for u in seen if "three" in u or "view3d/" in u]  # the main window never loads the renderer
    with page.context.expect_page() as pop:
        page.click("#view3d-btn")
    w = pop.value
    w.wait_for_selector("body.ready", timeout=20000)
    assert w.url.endswith("/3d")
    pages = len(page.context.pages)
    page.click("#view3d-btn")  # again: the same named window, no second copy
    page.keyboard.press("Control+3")
    page.wait_for_timeout(500)
    assert len(page.context.pages) == pages
    w.close()
    assert not errors


@pytest.mark.parametrize("q", ["?nowebgl=1"])
def test_no_webgl_falls_back_to_the_2d_view(ui, q):
    page, app, root, errors = ui
    open3d(page, q)
    assert page.is_visible("#v3d-fallback") and page.get_attribute("#v3d-2d", "href") == "/"
    assert not errors


def test_no_hard_coded_text_in_the_page():
    from pathlib import Path

    html = (Path(__file__).resolve().parents[1] / "dmx_suite" / "web" / "static" / "view3d.html").read_text(encoding="utf-8")
    body = html[html.index(">", html.index("<body")) + 1:]
    text = re.sub(r"<[^>]+>", " ", body)
    assert not re.search(r"[A-Za-z]{3,}", text.replace("__APP_NAME__", ""))
