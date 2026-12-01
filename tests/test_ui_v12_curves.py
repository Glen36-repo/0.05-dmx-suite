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


def test_rig_tab_curve_saved_without_save_rig(ui):
    """v15 Part A: the Rig tab's curve table still works, and writes the fixture type (every rig)."""
    page, app, root, errors = ui
    fixtures_page(page, "rig")
    row = "#fx-curves tr[data-type=lcb803] select"
    page.wait_for_selector(row)
    assert page.locator("#fx-curves-note").is_visible()
    assert page.eval_on_selector_all(row + " option", "os => os.map(o => o.value)")[0] != ""  # no "Type default"

    def ty():
        return yaml.safe_load((root / "fixtures.yaml").read_text(encoding="utf-8"))["types"]["lcb803"]

    page.select_option(row, "square")
    assert _wait(page, lambda: ty().get("output_curve") == "square")
    assert "curves" not in yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8"))
    assert _wait(page, lambda: app.engine.rig.output_curve("bar_1") == "square")  # applied to output
    page.wait_for_function("!document.querySelector('#fx-rig-state').textContent")  # not shown as unsaved
    go(page, "live")
    fixtures_page(page, "rig")
    page.wait_for_selector(row)
    assert page.eval_on_selector(row, "e => e.value") == "square"  # still there after a page change
    app.reload()
    assert app.engine.rig.output_curve("bar_1") == "square"
    page.select_option(row, "linear")
    assert _wait(page, lambda: ty().get("output_curve") == "linear")
    assert not errors


def test_type_curves_and_min_on_saved_without_save_type(ui):
    page, app, root, errors = ui
    fixtures_page(page, "types")
    page.select_option("#fx-type-pick", "starcolor72")
    labels = page.locator("#fx-type .form label.field")
    labels.filter(has_text="Output curve").locator("select").select_option("s_curve")

    def ty():
        return yaml.safe_load((root / "fixtures.yaml").read_text(encoding="utf-8"))["types"]["starcolor72"]

    assert _wait(page, lambda: ty().get("output_curve") == "s_curve")
    labels = page.locator("#fx-type .form label.field")
    labels.filter(has_text="Light curve").locator("select").select_option("square")
    assert _wait(page, lambda: ty().get("light_curve") == "square")
    labels = page.locator("#fx-type .form label.field")
    mo = labels.filter(has_text="Minimum on").locator("input")
    mo.fill("2")
    mo.dispatch_event("change")
    assert _wait(page, lambda: ty().get("min_on") == 2)
    assert _wait(page, lambda: app.engine.rig.patch.types["starcolor72"].min_on == 0.02)
    page.wait_for_function("!document.querySelector('#fx-state').textContent")
    go(page, "live")
    fixtures_page(page, "types")
    page.select_option("#fx-type-pick", "starcolor72")
    labels = page.locator("#fx-type .form label.field")
    assert labels.filter(has_text="Output curve").locator("select").input_value() == "s_curve"
    assert labels.filter(has_text="Light curve").locator("select").input_value() == "square"
    assert labels.filter(has_text="Minimum on").locator("input").input_value() == "2"
    assert not errors


def test_set_curve_scope_rig_writes_the_type(ui):
    _, app, root, _ = ui
    import shutil

    shutil.copy(root / "rigs" / "full.yaml", root / "rigs" / "spare.yaml")
    app.set_curve("lcb803", "output", "log", scope="rig", rig_name="spare")  # v15: the type, whatever the rig
    assert yaml.safe_load((root / "fixtures.yaml").read_text(encoding="utf-8"))["types"]["lcb803"]["output_curve"] == "log"
    for name in ("spare", "full"):
        assert "curves" not in yaml.safe_load((root / "rigs" / f"{name}.yaml").read_text(encoding="utf-8"))
