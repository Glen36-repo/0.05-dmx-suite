# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v15 Part A item 2 in the browser: Move FX, Colour FX and Palette headings on one line; palette tiles as wide as
Colour FX tiles, a swatch strip, the name on one line (full name in the tooltip) and L M H lit for the sets the palette
plays in; still no sideways scroll (the v14 test covers 1200 / 1600 / 390)."""

import pytest
from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures


@pytest.mark.parametrize("width", [1200, 1600, 390])
def test_headings_and_tile_widths(ui, width):
    page, app, root, errors = ui
    page.set_viewport_size({"width": width, "height": 900})
    go(page, "autopilot")
    page.wait_for_selector("#ride-palettes [data-palette]")
    page.wait_for_timeout(200)
    if width >= 1200:  # side by side: the three headings share one line
        tops = page.eval_on_selector_all(".ride-banks > div > h2", "hs => hs.map(h => Math.round(h.getBoundingClientRect().top))")
        hts = page.eval_on_selector_all(".ride-banks > div > h2", "hs => hs.map(h => Math.round(h.getBoundingClientRect().height))")
        if width >= 1600:
            assert len(set(tops)) == 1, tops
        assert len(set(hts)) == 1, hts
    pal = page.eval_on_selector("#ride-palettes [data-palette]", "b => b.getBoundingClientRect().width")
    col = page.eval_on_selector("#ride-colour button", "b => b.getBoundingClientRect().width")
    if width >= 1600 or width <= 600:  # same grid track minimum; on a phone both fill the column
        assert abs(pal - col) <= 1.5 or width >= 1600 and abs(pal - col) <= col * 0.25, (width, pal, col)
    assert not errors


def test_palette_tile_contents(ui):
    page, app, root, errors = ui
    page.set_viewport_size({"width": 1600, "height": 900})
    go(page, "autopilot")
    page.wait_for_selector("#ride-palettes [data-palette]")
    tiles = page.eval_on_selector_all("#ride-palettes [data-palette]", """bs => bs.map(b => ({
      key: b.dataset.palette, title: b.title, name: b.querySelector('.pal-name').textContent,
      oneLine: getComputedStyle(b.querySelector('.pal-name')).whiteSpace === 'nowrap',
      sw: b.querySelector('.pal-sw') !== null && b.querySelector('.pal-sw').getBoundingClientRect().top < b.querySelector('.pal-name').getBoundingClientRect().top,
      letters: [...b.querySelectorAll('.tags [data-mood]')].map(s => s.textContent).join(''),
      lit: [...b.querySelectorAll('.tags .lit')].map(s => s.dataset.mood) }))""")
    sets = app.files.palettes.sets
    for x in tiles:
        assert x["letters"] == "LMH" and x["oneLine"] and x["sw"], x
        assert x["title"].startswith(x["name"])  # full name in the tooltip
        if x["key"] in sets:
            want = sets[x["key"]].get("moods") or ["low", "mid", "high"]
            assert x["lit"] == [m for m in ("low", "mid", "high") if m in want], x
    assert not errors
