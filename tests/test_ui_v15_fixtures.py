# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v15 Part C in the browser. Item 8: Fixture types as three compact cards (Type, Movement and layout with the 3D size
and beam, Intensity curve moved from Rig with Match / Fade test and the 8-bit warning); dropdowns sized to content.
Item 9: rig tiles (running marked, Run this rig, Edit, + New rig), a second rig duplicated from the full rig, edited
and run without touching the first; Rename / Delete; lights as chips by kind; settings cards; the haze machine is one
value shown on Rig settings and Perform › Haze."""

import pytest
import yaml
from test_ui import browser, fixtures_page, go, ui  # noqa: F401 - pytest fixtures
from test_ui_v13_setup import _wait


def _rig(root, name):
    return yaml.safe_load((root / "rigs" / f"{name}.yaml").read_text(encoding="utf-8"))


def _type(root, key):
    return yaml.safe_load((root / "fixtures.yaml").read_text(encoding="utf-8"))["types"][key]


def test_type_cards_and_3d_keys(ui):
    page, app, root, errors = ui
    page.set_viewport_size({"width": 1600, "height": 1000})
    fixtures_page(page, "types")
    page.select_option("#fx-type-pick", "mhl36")
    page.wait_for_selector("#fx-curve-card [data-match=mhl36]")
    tops = {round(page.locator(s).bounding_box()["y"]) for s in ("#fx-type-card", "#fx-move-card", "#fx-curve-card")}
    assert len(tops) == 1  # side by side
    assert page.locator("#fx-curve-card [data-fadetest=mhl36]").count() == 1
    # the whole form sits above the Channels table without scrolling at 1600
    ch = page.locator("#fx-type h3").filter(has_text="Channels").bounding_box()
    assert ch["y"] < 1000
    # dropdowns sized to content, not the card
    sel = page.locator("#fx-type-card label.field").filter(has_text="Kind").locator("select").first.bounding_box()
    card = page.locator("#fx-type-card").bounding_box()
    assert sel["width"] < card["width"] * 0.5
    page.fill("#fx-move-card .fx-size3d", "0.25 x 0.25 x 0.35")
    page.dispatch_event("#fx-move-card .fx-size3d", "change")
    page.locator("#fx-move-card label.field").filter(has_text="Beam").locator("input").fill("12")
    page.locator("#fx-move-card label.field").filter(has_text="Beam").locator("input").dispatch_event("input")
    page.click("#fx-type-save")
    assert _wait(page, lambda: _type(root, "mhl36").get("size_m") == [0.25, 0.25, 0.35]
                 and _type(root, "mhl36").get("beam_deg") == 12)
    page.fill("#fx-move-card .fx-size3d", "big")
    page.dispatch_event("#fx-move-card .fx-size3d", "change")
    page.wait_for_selector("#toast.err")
    assert not errors


def _tiles(page):
    page.wait_for_selector("#fx-rig-tiles .rig-tile[data-rig]")
    return page.eval_on_selector_all("#fx-rig-tiles .rig-tile[data-rig]", "ts => ts.map(t => t.dataset.rig)")


def test_rig_tiles_duplicate_edit_run(ui):
    page, app, root, errors = ui
    fixtures_page(page, "rig")
    assert set(_tiles(page)) >= {"full", "small"}
    assert page.locator("#fx-rig-tiles .rig-tile.running[data-rig=full] .badge.run").count() == 1
    assert page.locator("#fx-rig-tiles [data-run=full]").count() == 0
    assert page.locator("#fx-rig-tiles [data-run=small]").count() == 1
    full_before = (root / "rigs" / "full.yaml").read_text(encoding="utf-8")
    page.once("dialog", lambda d: d.accept("Small pub"))
    page.click("#fx-rig-dup")
    assert _wait(page, lambda: (root / "rigs" / "small_pub.yaml").exists())
    page.wait_for_function("document.querySelector('#fx-rig-editing').textContent === 'Small pub'")
    assert page.inner_text("#fx-rig-editing") == "Small pub"  # editing the copy, not the running rig
    page.click("#fx-rig-lights [data-light=mh_a]")  # leave a head at home
    page.click("#fx-rig-save")
    assert _wait(page, lambda: "mh_a" not in (_rig(root, "small_pub").get("fixtures") or ["all"]))
    assert (root / "rigs" / "full.yaml").read_text(encoding="utf-8") == full_before  # the first rig untouched
    page.click("#fx-rig-tiles [data-run=small_pub]")
    # the name changes before the rig is swapped in: wait for the lights too (a slow runner)
    assert _wait(page, lambda: app.names[0] == "small_pub" and "mh_a" not in [f.id for f in app.engine.rig.fixtures])
    page.wait_for_selector("#fx-rig-tiles .rig-tile.running[data-rig=small_pub]")
    assert "mh_a" not in [f.id for f in app.engine.rig.fixtures]
    assert (root / "rigs" / "full.yaml").read_text(encoding="utf-8") == full_before
    assert not errors


def test_rename_and_delete(ui):
    page, app, root, errors = ui
    fixtures_page(page, "rig")
    _tiles(page)
    assert page.is_disabled("#fx-rig-del")  # the running rig can't be deleted
    page.click("#fx-rig-tiles [data-edit=small]")
    page.wait_for_function("document.querySelector('#fx-rig-editing').textContent !== 'Full rig'")
    page.once("dialog", lambda d: d.accept("Acoustic duo"))
    page.click("#fx-rig-rename")
    assert _wait(page, lambda: (root / "rigs" / "acoustic_duo.yaml").exists() and not (root / "rigs" / "small.yaml").exists())
    assert _wait(page, lambda: _rig(root, "acoustic_duo")["name"] == "Acoustic duo")
    page.wait_for_selector("#fx-rig-tiles [data-rig=acoustic_duo]")
    page.once("dialog", lambda d: d.accept())
    page.click("#fx-rig-del")
    assert _wait(page, lambda: not (root / "rigs" / "acoustic_duo.yaml").exists())
    assert not errors


def test_rename_the_running_rig_keeps_it_running(ui):
    page, app, root, errors = ui
    fixtures_page(page, "rig")
    _tiles(page)
    page.once("dialog", lambda d: d.accept("Big room"))
    page.click("#fx-rig-rename")
    assert _wait(page, lambda: app.names[0] == "big_room")
    page.wait_for_selector("#fx-rig-tiles .rig-tile.running[data-rig=big_room]")
    assert not errors


def test_lights_chips_by_kind(ui):
    page, app, root, errors = ui
    fixtures_page(page, "rig")
    page.wait_for_selector("#fx-rig-lights .opt-chip")
    labels = page.eval_on_selector_all("#fx-rig-lights .as-label", "ls => ls.map(l => l.textContent)")
    assert labels[:3] == ["Heads", "Bars", "Washes"] and labels[-1] == "Other"
    page.click("#fx-rig-lights [data-none]")
    assert page.locator("#fx-rig-lights .opt-chip.on").count() == 0
    page.click("#fx-rig-lights [data-all]")
    assert page.locator("#fx-rig-lights .opt-chip:not(.on)").count() == 0
    assert not errors


def test_haze_machine_one_value_two_places(ui):
    page, app, root, errors = ui
    fixtures_page(page, "rig")
    page.wait_for_selector("#fx-rig-haze select")
    machine = page.locator("#fx-rig-haze label.field").filter(has_text="Haze machine").locator("select")
    assert "U0" in machine.locator("option[value=smoke]").inner_text()  # shown with its universe and channel
    machine.select_option("smoke")
    page.click("#fx-rig-save")
    assert _wait(page, lambda: (_rig(root, "full").get("haze") or {}).get("machine") == "smoke")
    go(page, "haze")
    page.wait_for_function("document.querySelector('[data-hz=machine]')?.value === 'smoke'")
    page.evaluate("document.getElementById('hz-more-machine').open = true")  # Machine is under More (G12)
    page.select_option("[data-hz=machine]", "")  # back to every haze light, from the Haze tab
    assert _wait(page, lambda: not (_rig(root, "full").get("haze") or {}).get("machine"))
    fixtures_page(page, "rig")
    page.wait_for_function("document.querySelector('#fx-rig-haze select').value === ''")
    assert not errors


@pytest.mark.parametrize("width", [1200, 1600, 390])
def test_fit(ui, width):
    page, app, root, errors = ui
    page.set_viewport_size({"width": width, "height": 900})
    fixtures_page(page, "rig")
    page.wait_for_selector("#fx-rig-tempo")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
    fixtures_page(page, "types")
    page.wait_for_selector("#fx-curve-card")
    for sel in ("#fx-type-card", "#fx-move-card", "#fx-curve-card"):
        sw, cw = page.eval_on_selector(sel, "e => [e.scrollWidth, e.clientWidth]")
        assert sw <= cw + 1, (width, sel)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
    assert not errors
