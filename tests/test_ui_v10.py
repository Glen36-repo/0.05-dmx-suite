# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v10 in the browser: intensity curves on the Rig page, the simulator display chain, match wizard, fade test,
layout size / shape."""

import yaml
from test_ui import browser, fixtures_page, go, ui  # noqa: F401 - pytest fixtures


def test_rig_page_output_curve(ui):
    page, app, root, errors = ui
    fixtures_page(page, "rig")
    page.wait_for_selector("#fx-curves tr[data-type=lcb803]")
    row = page.locator("#fx-curves tr[data-type=lcb803]")
    assert row.locator("svg.curve-graph").count() == 1
    row.locator("select").select_option("square")
    page.wait_for_selector("#fx-curves tr[data-type=lcb803] .warn-text:not(:empty)")  # 8-bit + curve warning
    page.click("#fx-rig-save")
    page.wait_for_selector("#toast:not(.hidden)")
    data = yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8"))
    assert data["curves"] == {"lcb803": {"output": "square"}}
    assert app.engine.rig.output_curve("bar_1") == "square"  # live
    row = page.locator("#fx-curves tr[data-type=lcb803]")
    row.locator("select").select_option("")  # back to the type default
    page.evaluate("document.querySelector('#toast').classList.add('hidden')")
    page.click("#fx-rig-save")
    page.wait_for_selector("#toast:not(.hidden)")
    assert "curves" not in yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8"))
    assert not errors


def test_type_editor_curves(ui):
    page, app, root, errors = ui
    fixtures_page(page, "types")
    page.select_option("#fx-type-pick", "starcolor72")
    labels = page.locator("#fx-type .form label.field")
    out = labels.filter(has_text="Output curve").locator("select")
    out.select_option("s_curve")
    labels.filter(has_text="Minimum on").locator("input").fill("2")
    page.click("#fx-type-save")
    page.wait_for_selector("#toast:not(.hidden)")
    t = yaml.safe_load((root / "fixtures.yaml").read_text(encoding="utf-8"))["types"]["starcolor72"]
    assert t["output_curve"] == "s_curve" and t["min_on"] == 2
    assert app.engine.rig.patch.types["starcolor72"].min_on == 0.02
    assert not errors
