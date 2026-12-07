# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v24 Batch 2 in the browser: Points & zones' Aim mode (only the ticked heads aim; none ticked to start; Setup's
selection pre-ticks; Shift-click saves a stage point), the /3d?setup=heads deep link and the Heads page's
"Set up heads in 3D" with the wizard folded under Other calibration methods."""

import copy

import yaml
from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures
from test_ui_v13_beams import CAL, _calibrate
from test_ui_v13_setup import _wait
from test_ui_v13_view3d import go_cam, open3d
from test_ui_v22_1_points_zones import _click_room, _room_clicks


def _two_heads(app, root):
    p = root / "rigs" / f"{app.names[0]}.yaml"
    rig = yaml.safe_load(p.read_text(encoding="utf-8"))
    rig["calibration"] = copy.deepcopy(CAL)
    b = copy.deepcopy(rig["calibration"]["heads"]["mh_a"])
    b["pos"] = [1.5, b["pos"][1], b["pos"][2]]
    rig["calibration"]["heads"]["mh_b"] = b
    p.write_text(yaml.safe_dump(rig, sort_keys=False), encoding="utf-8")
    app.reload()


def _aim_mode(page):
    page.click("#v3d-pz")  # v26.1: Setup's Points & zones tab; Aim by clicking is folded at the bottom
    page.wait_for_selector("#v3d-pz-host #v3d-pz-panel")
    if not page.evaluate("document.getElementById('v3d-pz-aim-sec').open"):
        page.click("#v3d-pz-aim-sec summary")
    page.click("#v3d-pz-aim")
    page.wait_for_selector("#v3d-pz-aim-heads")


def test_aim_only_the_ticked_heads(ui):
    page, app, root, errors = ui
    _two_heads(app, root)
    open3d(page)
    go_cam(page, "top")
    assert page.locator("#v3d-aim").count() == 0  # one Points & zones button for all aiming
    page.evaluate("sessionStorage.removeItem('v3d.pz.aim')")
    _aim_mode(page)
    assert page.locator("#v3d-pz-aim-heads input:checked").count() == 0  # none ticked by default
    assert "aims nothing" in page.inner_text("#v3d-pz-help")
    _room_clicks(page, [[0.0, 1.0, 0.0]])
    _click_room(page)
    page.wait_for_timeout(300)
    assert not app.engine.position_override  # nothing ticked: nothing moves
    page.check("[data-pz-aim-head=mh_b] input")
    _room_clicks(page, [[0.0, 1.0, 0.0]])
    with page.expect_request(lambda r: "/api/aim" in r.url) as req:
        _click_room(page)
    assert req.value.post_data_json["fixtures"] == ["mh_b"]  # /api/aim names only the ticked heads
    assert _wait(page, lambda: "mh_b" in app.engine.position_override)
    assert "mh_a" not in app.engine.position_override  # an unticked head doesn't move
    page.click("#v3d-pz-aim-all")
    assert page.locator("#v3d-pz-aim-heads input:checked").count() == 2
    page.click("#v3d-pz-aim-none")
    assert page.locator("#v3d-pz-aim-heads input:checked").count() == 0
    assert not errors


def test_ticks_kept_and_setup_selection_pre_ticks(ui):
    page, app, root, errors = ui
    _two_heads(app, root)
    open3d(page)
    page.evaluate("sessionStorage.removeItem('v3d.pz.aim')")
    page.click("#v3d-setup")
    page.evaluate("window.__v3d.select(['mh_a'])")
    _aim_mode(page)
    assert page.is_checked("[data-pz-aim-head=mh_a] input") and not page.is_checked("[data-pz-aim-head=mh_b] input")
    page.check("[data-pz-aim-head=mh_b] input")
    page.click("#v3d-pz")  # v26.1: the toolbar button closes Setup again
    page.evaluate("window.__v3d.select([])")
    _aim_mode(page)  # remembered for the session
    assert page.locator("#v3d-pz-aim-heads input:checked").count() == 2
    assert not errors


def test_shift_click_saves_a_stage_point(ui):
    page, app, root, errors = ui
    _two_heads(app, root)
    open3d(page)
    _aim_mode(page)
    page.check("[data-pz-aim-head=mh_a] input")
    _room_clicks(page, [[0.5, 1.5, 0.0]])
    page.once("dialog", lambda d: d.accept("Spot A"))
    w, h = page.viewport_size["width"], page.viewport_size["height"]
    page.keyboard.down("Shift")
    page.mouse.click(w * 0.35, h * 0.7)  # clear of the Setup panel
    page.keyboard.up("Shift")
    pts = lambda: (yaml.safe_load((root / "points.yaml").read_text(encoding="utf-8")) or {}).get("points", {}) \
        if (root / "points.yaml").exists() else {}  # noqa: E731 - v26 B3: points are show-wide
    assert _wait(page, lambda: [pts().get("spot_a", {}).get(k) for k in "xyz"] == [0.5, 1.5, 0.0])
    assert not app.engine.position_override  # Shift-click saves, never aims
    assert not errors


def test_aim_off_under_gig_lock(ui):
    page, app, root, errors = ui
    _two_heads(app, root)
    open3d(page)
    page.click("#v3d-pz")
    app.set_gig_lock(True)
    page.wait_for_function("document.querySelector('#v3d-pz-aim')?.disabled")
    app.set_gig_lock(False)
    assert not errors


def test_deep_link_opens_set_up_head(ui):
    page, app, root, errors = ui
    open3d(page, "?setup=heads&head=mh_b")
    page.wait_for_selector("[data-hc=mh_b] #v3d-hs-panel")  # v26.1: inside mh_b's card
    assert page.evaluate("window.__v3d.setup.setup")  # Setup is on
    assert page.evaluate("window.__v3d.setup.selected.has('mh_b')")
    page.evaluate("window.__v3dDeep({setup: 'heads', head: 'mh_a'})")  # the desktop app's open window
    page.wait_for_selector("[data-hc=mh_a] #v3d-hs-panel")
    assert not errors


def test_deep_link_without_a_head_picks_the_first_not_set_up(ui):
    page, app, root, errors = ui
    _calibrate(app, root)  # mh_a only
    open3d(page, "?setup=heads")
    page.wait_for_selector("[data-hc=mh_b] #v3d-hs-panel")
    assert not errors


def test_heads_page_button_and_other_methods_fold(ui):
    page, app, root, errors = ui
    go(page, "heads")
    assert page.is_visible("#heads-setup-3d")
    assert not page.is_visible("#cal-open")  # folded under Other calibration methods
    assert page.locator("#other-cal #cal-open").count() == 1 and page.locator("#other-cal #calibrate").count() == 1
    page.evaluate("window.__opened = []; window.open = (u, n) => { window.__opened.push([u, n]); return {focus() {}}; }")
    page.click("#heads-setup-3d")
    assert page.evaluate("window.__opened.filter((o) => o[0])") == [["/3d?setup=heads", "dmx3d"]]
    page.click("#other-cal > summary")
    page.click("#cal-open")
    page.wait_for_selector("#calibrate:not(.hidden)")
    assert not errors
