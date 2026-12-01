# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v12 item 7.1: a curve picked on the Rig or Types tab is saved at once and still there after a page change
(it used to wait for Save and showed Linear again)."""

import yaml
from test_ui import browser, fixtures_page, go, ui  # noqa: F401 - pytest fixtures


def _wait(page, check, n=400):
    for _ in range(n):
        if check():
            return True
        page.wait_for_timeout(25)
    return check()


def test_rig_tab_has_no_curves_v15(ui):
    """v15 Part C: intensity curves left Rig settings for Fixture types; one line says where they went."""
    page, app, root, errors = ui
    fixtures_page(page, "rig")
    page.wait_for_selector("#fx-rig-moved")
    assert page.locator("#fx-curves, #fx-curves-note").count() == 0
    assert "Fixture types" in page.inner_text("#fx-rig-moved")
    assert not errors


def test_type_curves_and_min_on_saved_without_save_type(ui):
    page, app, root, errors = ui
    fixtures_page(page, "types")
    page.select_option("#fx-type-pick", "starcolor72")
    labels = page.locator("#fx-type .fx-cards label.field")
    labels.filter(has_text="Output curve").locator("select").select_option("s_curve")

    def ty():
        return yaml.safe_load((root / "fixtures.yaml").read_text(encoding="utf-8"))["types"]["starcolor72"]

    assert _wait(page, lambda: ty().get("output_curve") == "s_curve")
    labels = page.locator("#fx-type .fx-cards label.field")
    labels.filter(has_text="Light curve").locator("select").select_option("square")
    assert _wait(page, lambda: ty().get("light_curve") == "square")
    labels = page.locator("#fx-type .fx-cards label.field")
    mo = labels.filter(has_text="Minimum on").locator("input")
    mo.fill("2")
    mo.dispatch_event("change")
    assert _wait(page, lambda: ty().get("min_on") == 2)
    assert _wait(page, lambda: app.engine.rig.patch.types["starcolor72"].min_on == 0.02)
    page.wait_for_function("!document.querySelector('#fx-state').textContent")
    go(page, "live")
    fixtures_page(page, "types")
    page.select_option("#fx-type-pick", "starcolor72")
    labels = page.locator("#fx-type .fx-cards label.field")
    assert labels.filter(has_text="Output curve").locator("select").input_value() == "s_curve"
    assert labels.filter(has_text="Light curve").locator("select").input_value() == "square"
    assert labels.filter(has_text="Minimum on").locator("input").input_value() == "2"
    assert not errors


def test_set_curve_scope_rig_refused(ui):
    _, app, root, _ = ui
    import pytest

    with pytest.raises(ValueError, match="fixture type since v15"):
        app.set_curve("lcb803", "output", "log", scope="rig")
    assert "curves" not in yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8"))
