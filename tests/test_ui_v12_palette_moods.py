# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v12 item 4 in the browser: palette moods on the Palettes page (per palette, filter, Set moods for several) and
in the Autopilot palette tile's settings panel; the no-palette-in-this-mood warning."""

import yaml
from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures


def _wait(page, check, n=400):
    for _ in range(n):
        if check():
            return True
        page.wait_for_timeout(25)
    return check()


def _own(root):
    return (yaml.safe_load((root / "palettes.yaml").read_text(encoding="utf-8")) or {}).get("palettes") or {}


def test_palettes_page_moods_filter_and_bulk(ui):
    page, app, root, errors = ui
    go(page, "palettes")
    card = "#palette-list .pal-card[data-palette=par_pub]"
    page.wait_for_selector(card)
    page.click(f"{card} .pal-moods summary")
    page.uncheck(f"{card} .pal-moods [data-item=low]")
    page.uncheck(f"{card} .pal-moods [data-item=mid]")
    page.keyboard.press("Escape")  # saved when the drop-down closes
    assert _wait(page, lambda: _own(root).get("par_pub", {}).get("moods") == ["high"])
    assert _wait(page, lambda: app.files.palettes.sets["par_pub"]["moods"] == ["high"])
    page.select_option("#pal-mood-filter", "low")
    page.wait_for_selector(card, state="detached")
    assert page.locator("#palette-list .pal-card[data-palette=ice]").count() == 1
    page.select_option("#pal-mood-filter", "")
    page.wait_for_selector(card)
    page.check("#palette-list .pal-card[data-palette=fire] .pal-select")
    page.check("#palette-list .pal-card[data-palette=neon] .pal-select")
    assert page.inner_text("#pal-bulk-go") == "Set moods (2)"
    page.click("#pal-bulk-moods summary")
    page.uncheck("#pal-bulk-moods [data-item=high]")
    page.keyboard.press("Escape")
    page.click("#pal-bulk-go")
    assert _wait(page, lambda: _own(root).get("fire", {}).get("moods") == ["low", "mid"]
                 and _own(root).get("neon", {}).get("moods") == ["low", "mid"])
    assert not errors


def test_autopilot_palette_panel_moods_and_warning(ui):
    page, app, root, errors = ui
    go(page, "autopilot")
    tile = "#ride-palettes [data-palette=ice]"
    page.wait_for_selector(tile)
    assert page.eval_on_selector_all(f"{tile} .tags .lit", "ss => ss.map(s => s.dataset.mood)") == ["low"]  # v15: L M H, L lit
    page.click(tile, button="right")
    page.wait_for_selector("#fx-panel[open] #fxp-save")
    page.check("#fx-panel [data-mood=high]")
    page.click("#fxp-save")
    assert _wait(page, lambda: app.files.palettes.sets["ice"]["moods"] == ["low", "high"])
    # nothing plays in Mid: the Autopilot plays any palette and says so
    app.set_palette_moods(list(app.files.palettes.sets), ["low"])
    app.autopilot.set_on(True, app.engine.clock())
    app.autopilot.set_mood("mid", app.engine.clock())
    app.autopilot.change(app.engine.clock(), "timer")
    page.wait_for_selector("#ap-warn:not(.hidden)")
    assert "Mid" in page.inner_text("#ap-warn")
    assert not errors
