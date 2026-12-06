# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v26 B3 (#88, layout P1) in the browser: Setup's Points & zones tab - Starter set, the list and the selected point's
card (X / Y / Height, Test: all heads here, Fine-tune), zone types, Safe park on blackout, moving legacy points
show-wide with the migration report, gig lock."""

import yaml
from test_ui import browser, ui  # noqa: F401 - pytest fixtures
from test_ui_v13_setup import _wait
from test_ui_v13_view3d import open3d


def _show(root):
    p = root / "points.yaml"
    return (yaml.safe_load(p.read_text(encoding="utf-8")) or {}) if p.exists() else {}


def _pz_tab(page):
    open3d(page)
    page.click("#v3d-setup")
    page.click("#v3d-tab-pz")
    page.wait_for_selector("#v3d-pz-host #v3d-pz-panel")


def _mounts(app):
    app.set_place3d({"mh_a": {"mount": "hung", "pose": "hung", "at": [-2.0, 3.0, 3.0]},
                     "mh_b": {"mount": "hung", "pose": "hung", "at": [2.0, 3.0, 3.0]}})


def test_starter_set_card_test_and_fine_tune(ui):
    page, app, root, errors = ui
    app.ctl.select_look()  # Test moves the heads: not while a show runs
    app.set_room({"stage_width": 8.0, "stage_depth": 3.0})
    _mounts(app)  # both heads approximate: they aim by themselves
    _pz_tab(page)
    page.click("#v3d-pz-starter")
    page.wait_for_selector("[data-pz-point=kit]")
    assert _show(root)["points"]["kit"]["name"] == "Kit (Callen)"
    assert page.evaluate("window.__v3d.state.overlays.points && window.__v3d.state.overlays.zones")  # shown in this tab
    page.click("[data-pz-pick=kit]")
    page.wait_for_selector("#v3d-pz-card[data-pz-card=kit]")
    assert page.input_value("[data-pz-xyz=y]") == "2.61"
    page.fill("[data-pz-xyz=x]", "0.5")
    page.dispatch_event("[data-pz-xyz=x]", "change")
    assert _wait(page, lambda: _show(root)["points"]["kit"]["x"] == 0.5)
    page.click("#v3d-pz-test")
    assert _wait(page, lambda: {"mh_a", "mh_b"} <= set(app.engine.position_override))
    before = app.engine.position_override["mh_a"]
    page.click("#v3d-pz-fine")
    page.wait_for_selector("[data-pz-fine-head=mh_a]")
    page.click("[data-pz-fine='mh_a:pan:+']")
    assert _wait(page, lambda: _show(root)["points"]["kit"].get("fine", {}).get("mh_a", {}).get("pan") == 0.002)
    assert _wait(page, lambda: app.engine.position_override["mh_a"][0] > before[0])  # the head followed
    assert not errors


def test_zone_type_and_safe_park(ui):
    page, app, root, errors = ui
    app.store.put_zone({"name": "Audience", "type": "keep_out", "x": [-5, 5], "y": [-6, -0.5], "z": [1, 2]})
    app.reload()
    _pz_tab(page)
    page.wait_for_selector("[data-pz-zone=Audience][data-type=keep_out]")
    page.select_option("[data-pz-zone-type=Audience]", "black")
    assert _wait(page, lambda: _show(root)["zones"][0]["type"] == "black")
    page.wait_for_selector("[data-pz-zone=Audience][data-type=black]")
    assert page.evaluate("window.__v3d.stageScene.overlays.zones.children.some((m) => m.userData.zoneType === 'black')")
    page.check("#v3d-pz-safe")
    assert _wait(page, lambda: _show(root).get("safe_park") is True)
    assert _wait(page, lambda: app.engine.rig.safe_park)
    assert not errors


def test_move_legacy_points_show_wide_with_the_report(ui):
    page, app, root, errors = ui
    _pz_tab(page)
    page.wait_for_selector("#v3d-pz-legacy")  # the starter show's points still live in the rig file
    page.wait_for_selector("[data-pz-point=drum_kit]")
    page.once("dialog", lambda d: d.accept())
    page.click("#v3d-pz-migrate")
    assert _wait(page, lambda: bool(_show(root).get("migration")))
    page.wait_for_selector("#v3d-pz-report")
    page.click("#v3d-pz-report summary")
    assert "zone Audience: added" in page.inner_text("#v3d-pz-report")
    page.wait_for_selector("[data-pz-zone=Audience]")
    assert page.locator("#v3d-pz-legacy").count() == 0
    assert "positions" not in yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8"))
    assert not errors


def test_gig_lock_closes_the_tab_and_refuses(ui):
    page, app, root, errors = ui
    _pz_tab(page)
    app.set_gig_lock(True)
    page.wait_for_function("document.querySelector('#v3d-setup')?.disabled")
    page.click("#v3d-pz")  # the floating panel still shows, read-only
    page.wait_for_function("document.querySelector('#v3d-pz-starter')?.disabled === true")
    assert page.is_disabled("#v3d-pz-add-zone")
    app.set_gig_lock(False)
    assert not errors
