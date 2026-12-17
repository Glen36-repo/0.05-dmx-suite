# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v26 B2 (#87, option A): the 3D Setup panel's tabs and the Moving heads cards - Hung without the wizard writes the
rig mount (model hung, badge Approximate), a mount change on a matched head asks first and clears the match, facing
-45 / +45 wraps 0-359, X / Y / Height save at once, Mirror mh_a -> mh_b, Match beam / Full wizard buttons, gig lock."""

import copy

import yaml
from test_ui import browser, ui  # noqa: F401 - pytest fixtures
from test_ui_v13_beams import CAL
from test_ui_v13_setup import _wait
from test_ui_v13_view3d import open3d


def _rig(app, root):
    return yaml.safe_load((root / "rigs" / f"{app.names[0]}.yaml").read_text(encoding="utf-8"))


def _matched(app, root):
    p = root / "rigs" / f"{app.names[0]}.yaml"
    rig = yaml.safe_load(p.read_text(encoding="utf-8"))
    rig["calibration"] = copy.deepcopy(CAL)
    rig["calibration"]["heads"]["mh_a"].update(source="match", error_cm=4.0)  # #101: a match has a measured error
    p.write_text(yaml.safe_dump(rig, sort_keys=False), encoding="utf-8")
    app.reload()


def _heads_tab(page):
    open3d(page)
    page.click("#v3d-setup")
    page.wait_for_selector("#v3d-tab-heads")
    page.click("#v3d-tab-heads")
    page.wait_for_selector("[data-hc=mh_a]")


def _place(page, fid):
    return page.evaluate("(id) => window.__v3d.data.fixtures.find((f) => f.id === id).place", fid)


def test_tabs_switch_and_remember(ui):
    page, app, root, errors = ui
    open3d(page)
    page.click("#v3d-setup")
    page.wait_for_selector("#v3d-tab-stage[aria-selected=true]")
    page.wait_for_selector("[data-room=stage_width]")
    page.click("#v3d-tab-heads")
    page.wait_for_selector("#v3d-heads-tab [data-hc=mh_b]")
    assert page.locator("[data-room=stage_width]").count() == 0
    page.click("#v3d-tab-pz")
    page.wait_for_selector("#v3d-pz-host #v3d-pz-panel")
    assert page.locator("#v3d-pz-close").count() == 0  # in the tab: no floating close button
    page.click("#v3d-tab-stage")
    page.click("#v3d-stage-points")  # Stage points -> the Points & zones tab
    page.wait_for_selector("#v3d-tab-pz[aria-selected=true]")
    page.reload()
    page.wait_for_selector("body.ready")
    page.click("#v3d-setup")
    page.wait_for_selector("#v3d-tab-pz[aria-selected=true]")  # remembered for the session
    assert not errors


def test_hung_without_the_wizard(ui):
    page, app, root, errors = ui
    _heads_tab(page)
    page.wait_for_selector("[data-hc=mh_a] [data-hc-badge=not_set]")
    page.click("[data-hc=mh_a] [data-hc-mount=hung]")
    assert _wait(page, lambda: (_rig(app, root).get("mount") or {}).get("mh_a") == "hung")
    page.wait_for_selector("[data-hc=mh_a] [data-hc-badge=approximate]")
    page.wait_for_selector("[data-hc=mh_a] [data-hc-mount=hung][aria-pressed=true]")
    p = _place(page, "mh_a")
    assert p["mount"] == "hung" and p["mount_set"] == "hung"  # the 3D model is drawn hung
    assert app.engine.rig.head_mount("mh_a") == "hung"
    page.click("[data-hc=mh_a] [data-hc-mount=side]")  # Side, then L / R
    assert _wait(page, lambda: (_rig(app, root).get("mount") or {}).get("mh_a") == "side_l")
    page.wait_for_selector("[data-hc=mh_a] [data-hc-side=side_r]")
    page.click("[data-hc=mh_a] [data-hc-side=side_r]")
    assert _wait(page, lambda: (_rig(app, root).get("mount") or {}).get("mh_a") == "side_r")
    assert not errors


def test_mount_change_on_a_matched_head_asks_then_clears(ui):
    page, app, root, errors = ui
    _matched(app, root)
    _heads_tab(page)
    page.wait_for_selector("[data-hc=mh_a] [data-hc-badge=matched]")
    page.once("dialog", lambda d: d.dismiss())  # Cancel: nothing changes
    page.click("[data-hc=mh_a] [data-hc-mount=upright]")
    page.wait_for_timeout(300)
    assert "mh_a" in _rig(app, root)["calibration"]["heads"]
    page.once("dialog", lambda d: d.accept())
    page.click("[data-hc=mh_a] [data-hc-mount=upright]")
    assert _wait(page, lambda: "mh_a" not in ((_rig(app, root).get("calibration") or {}).get("heads") or {}))
    page.wait_for_selector("[data-hc=mh_a] [data-hc-badge=approximate]")
    assert not errors


def test_facing_turns_wrap_and_xyz_save(ui):
    page, app, root, errors = ui
    _heads_tab(page)
    page.click("[data-hc=mh_b] [data-hc-turn='-45']")
    assert _wait(page, lambda: _rig(app, root).get("place3d", {}).get("mh_b", {}).get("face") == 315)
    page.wait_for_selector("[data-hc=mh_b] [data-dial-arrow='315']")
    page.click("[data-hc=mh_b] [data-hc-turn='+45']")
    assert _wait(page, lambda: _rig(app, root)["place3d"]["mh_b"]["face"] == 0)
    page.fill("[data-hc-face=mh_b]", "400")
    page.dispatch_event("[data-hc-face=mh_b]", "change")
    assert _wait(page, lambda: _rig(app, root)["place3d"]["mh_b"]["face"] == 40)
    page.wait_for_selector("[data-hc-face=mh_b][value='40']")  # the card redrawn after the save
    page.fill("[data-hc=mh_b] [data-hc-at=z]", "2.4")
    page.dispatch_event("[data-hc=mh_b] [data-hc-at=z]", "change")
    assert _wait(page, lambda: _rig(app, root)["place3d"]["mh_b"]["at"][2] == 2.4)
    assert not errors


def test_mirror_a_to_b(ui):
    page, app, root, errors = ui
    _heads_tab(page)
    page.click("[data-hc=mh_a] [data-hc-mount=hung]")
    assert _wait(page, lambda: (_rig(app, root).get("mount") or {}).get("mh_a") == "hung")
    page.wait_for_selector("[data-hc=mh_a] [data-hc-mount=hung][aria-pressed=true]")
    page.fill("[data-hc=mh_a] [data-hc-at=x]", "-2.5")
    page.dispatch_event("[data-hc=mh_a] [data-hc-at=x]", "change")
    assert _wait(page, lambda: _rig(app, root).get("place3d", {}).get("mh_a", {}).get("at", [0])[0] == -2.5)
    page.wait_for_selector("[data-hc=mh_a] [data-hc-at=x][value='-2.5']")
    page.click("[data-hc=mh_a] [data-hc-turn='+45']")
    assert _wait(page, lambda: _rig(app, root)["place3d"]["mh_a"].get("face") == 45)
    page.wait_for_selector("[data-hc=mh_a] [data-dial-arrow='45']")
    page.click("[data-hc-mirror='mh_a>mh_b']")
    a = _rig(app, root)["place3d"]["mh_a"]
    assert _wait(page, lambda: _rig(app, root).get("place3d", {}).get("mh_b", {}).get("at", [0])[0] == 2.5)
    b = _rig(app, root)["place3d"]["mh_b"]
    assert b["at"][1:] == a["at"][1:] and b["face"] == 315
    assert _wait(page, lambda: (_rig(app, root).get("mount") or {}).get("mh_b") == "hung")
    assert not errors


def test_optional_buttons_and_gig_lock(ui):
    page, app, root, errors = ui
    _heads_tab(page)
    assert page.is_disabled("[data-hc=mh_a] [data-hc-match]")  # Match beam needs a mount
    page.click("[data-hc=mh_a] [data-hc-wizard]")  # Full wizard: v24 Set up head, inside the card (v26.1)
    page.wait_for_selector("[data-hc=mh_a] #v3d-hs-panel")
    page.click("#v3d-hs-cancel")
    page.click("[data-hc=mh_a] [data-hc-mount=upright]")
    assert _wait(page, lambda: (_rig(app, root).get("mount") or {}).get("mh_a") == "upright")
    page.wait_for_function("!document.querySelector('[data-hc=mh_a] [data-hc-match]').disabled")
    app.set_gig_lock(True)
    page.wait_for_selector("#v3d-readonly")  # v26.1: Setup stays open read-only under gig lock
    assert page.is_disabled("[data-hc=mh_a] [data-hc-mount=hung]") and page.is_disabled("[data-hc=mh_a] [data-hc-match]")
    app.set_gig_lock(False)
    assert not errors
