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
        tops = page.eval_on_selector_all(".ride-banks > div > h2",
                                         "hs => hs.map(h => Math.round(h.getBoundingClientRect().top))")
        hts = page.eval_on_selector_all(".ride-banks > div > h2",
                                        "hs => hs.map(h => Math.round(h.getBoundingClientRect().height))")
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
      sw: b.querySelector('.pal-sw') !== null
        && b.querySelector('.pal-sw').getBoundingClientRect().top < b.querySelector('.pal-name').getBoundingClientRect().top,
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


@pytest.mark.parametrize("width", [1600, 1000, 390])
def test_feel_darkness_trim_cards(ui, width):
    """v15 item 3: three cards side by side, stacked under 1100 px; live controls keep their big targets."""
    page, app, root, errors = ui
    page.set_viewport_size({"width": width, "height": 900})
    go(page, "autopilot")
    page.wait_for_selector("#trim-width")
    page.wait_for_timeout(200)
    boxes = [page.locator(s).bounding_box() for s in ("#ride-feel", "#ride-darkness", "#ride-trim")]
    tops = {round(b["y"]) for b in boxes}
    if width >= 1600:
        assert len(tops) == 1 and boxes[0]["x"] < boxes[1]["x"] < boxes[2]["x"], boxes
    else:
        assert boxes[0]["y"] < boxes[1]["y"] < boxes[2]["y"], boxes
    for sel in ("#dk-slider", "#trim-width", "#trim-throw"):
        assert page.locator(sel).bounding_box()["height"] >= 40, sel  # perform targets
    labels = page.eval_on_selector_all("#ride-faders .ride-fader", """ls => ls.map(l => {
      const s = l.querySelector('span').getBoundingClientRect(), i = l.querySelector('input').getBoundingClientRect();
      return s.right <= i.left + 1 && Math.abs((s.top + s.bottom) / 2 - (i.top + i.bottom) / 2) < 12; })""")
    assert labels and all(labels)  # label-left rows
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors


def test_darkness_auto_opens_inside_its_card(ui):
    page, app, root, errors = ui
    page.set_viewport_size({"width": 1600, "height": 900})
    go(page, "autopilot")
    page.click("[data-dkmode=auto]")
    page.wait_for_selector("#ride-darkness.auto #dk-min", state="visible")
    card = page.locator("#ride-darkness").bounding_box()
    for sel in ("#dk-min", "#dk-max", "#dk-tam"):
        b = page.locator(sel).bounding_box()
        assert card["x"] <= b["x"] and b["x"] + b["width"] <= card["x"] + card["width"] + 1, sel
    assert not errors


@pytest.mark.parametrize("width", [1600, 1200, 390])
def test_settings_cards_same_values_and_save(ui, width):
    """v15 item 4: Layers and Between songs cards; layout only - the same values save the same way."""
    page, app, root, errors = ui
    page.set_viewport_size({"width": width, "height": 900})
    go(page, "autopilot")
    page.evaluate("document.querySelector('#ap-settings').open = true")
    page.wait_for_selector("#ap-layers-card [data-sched=move]")
    assert page.locator("#ap-layers-card .ap-card-head #ap-timing").count() == 1  # Together / Staggered in the header
    assert page.locator("#ap-layers-card tbody tr").count() == 4  # one row per layer
    assert page.locator("#ap-between-card #bt-look").count() == 1  # the look picker inside the card
    for sel in ("#ap-layers-card", "#ap-between-card"):
        sw, cw = page.eval_on_selector(sel, "e => [e.scrollWidth, e.clientWidth]")
        assert sw <= cw + 1, (width, sel, sw, cw)
    if width >= 1200:  # side by side
        a, b = (page.locator(s).bounding_box() for s in ("#ap-layers-card", "#ap-between-card"))
        assert round(a["y"]) == round(b["y"]) and a["x"] < b["x"]
        cols = page.eval_on_selector_all("#ap-between-card .bt-grid > .ap-field",
                                         "fs => new Set(fs.map(f => Math.round(f.getBoundingClientRect().left))).size")
        assert cols == 2  # two-column grid
    page.click("#ap-timing [data-timing=staggered]")
    page.fill("[data-val=palette]", "2")
    page.fill("#bt-gap", "6")
    page.click("#ap-settings-save")
    cfg = lambda: app.autopilot.cfg  # noqa: E731
    from test_ui_v13_setup import _wait
    assert _wait(page, lambda: cfg()["timing"] == "staggered" and cfg()["layers"]["palette"].get("every_looks") == 2
                 and cfg()["between"]["gap_s"] == 6)
    assert not errors
