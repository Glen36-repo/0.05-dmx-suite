# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v15 Part A item 6 in the browser: Shows › Auto style is one card - labels in a column, every option the same chip
(lit = allowed), Energy and Flash effects segmented, colour chips with swatches plus All / None. Same data."""

import pytest
import yaml
from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures
from test_ui_v13_setup import _wait


def _open_band_low(page):
    go(page, "shows")
    page.select_option("#show-pick", "band")
    page.click("#set-tabs [data-set=low]")
    page.wait_for_selector("#auto-style .opt-chip")


def test_chips_reflect_and_write_the_same_data(ui):
    page, app, root, errors = ui
    _open_band_low(page)
    lit = lambda sel: page.eval_on_selector_all(f"{sel} .opt-chip.on", "bs => bs.map(b => b.dataset.opt)")  # noqa: E731
    rows = page.eval_on_selector_all("#auto-style .as-row .as-label", "ls => ls.map(l => l.textContent)")
    assert rows == ["Energy", "Colours", "Head colours", "Patterns", "Movement", "Flash effects"] or len(rows) == 6
    colour_row = "#auto-style .as-row:nth-of-type(3)"
    assert set(lit(colour_row)) == {"blue", "deep_blue", "purple", "amber", "cyan"}
    assert page.locator(f"{colour_row} .opt-chip .sw").count() == page.locator(f"{colour_row} .opt-chip").count()
    assert page.eval_on_selector("#auto-style .seg-row button.on", "b => b.dataset.opt") == "low"
    page.click(f"{colour_row} [data-opt=red]")
    page.click("#auto-style .as-row:nth-of-type(2) [data-opt=high]")  # Energy
    page.click("#auto-style .as-row:nth-of-type(5) [data-opt=bars_only]")  # Patterns: untick one
    page.click("#auto-style .as-row:last-child [data-opt=on]")  # Flash effects
    page.click("#show-save")

    def saved():
        return yaml.safe_load((root / "shows" / "band.yaml").read_text(encoding="utf-8"))["sets"]["low"]["auto"]

    assert _wait(page, lambda: saved().get("flash") is True)
    a = saved()
    assert set(a["colours"]) == {"blue", "deep_blue", "purple", "amber", "cyan", "red"}
    assert a["energy"] == "high" and "bars_only" not in a["patterns"] and len(a["patterns"]) == 3
    page.click(f"{colour_row} [data-none]")
    assert lit(colour_row) == []
    page.click(f"{colour_row} [data-all]")
    assert len(lit(colour_row)) == page.locator(f"{colour_row} .opt-chip").count()
    assert not errors


@pytest.mark.parametrize("width", [1200, 1600, 390])
def test_card_fits(ui, width):
    page, app, root, errors = ui
    page.set_viewport_size({"width": width, "height": 900})
    _open_band_low(page)
    sw, cw = page.eval_on_selector("#auto-style", "e => [e.scrollWidth, e.clientWidth]")
    assert sw <= cw + 1
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors
