# ruff: noqa: F811 - pytest fixtures imported from test_ui are used as arguments
"""v10 item 12 "Scene tiles unreadable": the name on its own line at full tile width (two lines, then "…"),
a muted detail line, Play and Preview 10 s along the bottom always fully visible, on a laptop and a phone;
the playing tile highlighted, the previewing tile counting down. Also the Shows row and the FX bank tiles."""

import pytest
from test_ui import browser, go, ui  # noqa: F401,F811 - pytest fixtures

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")

LONG = "A very long scene name for the chorus that would never fit on one line of a tile"

# every tile in a grid: the name's box against the tile's inner box, its line count, the buttons' boxes
MEASURE = """(sel) => [...document.querySelectorAll(sel + ' .scene-tile')].map((tile) => {
  const cs = getComputedStyle(tile);
  const r = tile.getBoundingClientRect();
  const inner = r.width - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight)
                - parseFloat(cs.borderLeftWidth) - parseFloat(cs.borderRightWidth);
  const name = tile.querySelector('.st-name');
  const nb = name.getBoundingClientRect();
  const lh = parseFloat(getComputedStyle(name).lineHeight);
  const btn = (act) => { const b = tile.querySelector(`[data-act=${act}]`); const x = b.getBoundingClientRect();
    return {l: x.left, r: x.right, t: x.top, b: x.bottom, w: x.width, sw: b.scrollWidth, cw: b.clientWidth,
            text: b.textContent}; };
  return {key: tile.dataset.scene, title: tile.title, tile: {l: r.left, r: r.right, t: r.top, b: r.bottom}, inner,
          nameW: nb.width, lines: Math.round(nb.height / lh), clipped: name.scrollHeight > name.clientHeight + 1,
          detailH: tile.querySelector('.st-detail').getBoundingClientRect().height,
          play: btn('play'), preview: btn('preview')};
})"""


def _check(tiles, min_count=1):
    assert len(tiles) >= min_count
    for x in tiles:
        assert abs(x["nameW"] - x["inner"]) < 1.5, x  # the name has the whole tile width
        assert 1 <= x["lines"] <= 2, x  # two lines at most, then "…"
        assert x["detailH"] < 20, x  # one small line
        for b in (x["play"], x["preview"]):
            assert b["w"] > 30 and b["sw"] <= b["cw"] + 1, x  # the whole label shows
            assert b["l"] >= x["tile"]["l"] - 0.5 and b["r"] <= x["tile"]["r"] + 0.5, x  # inside the tile
            assert b["t"] >= x["tile"]["t"] - 0.5 and b["b"] <= x["tile"]["b"] + 0.5, x
        assert x["play"]["l"] <= x["preview"]["l"] and x["play"]["text"] == "Play", x  # Play first


def _long_scene(page, app):
    app.store.put("scene", "zz_long", {"name": LONG, "layers": [{"fixtures": ["bars"], "colour": "red"}]})
    app.reload()
    page.evaluate("async () => (await import('/static/js/state.js')).refreshCatalogue()")


@pytest.mark.parametrize("size", [(1280, 900), (390, 844)])
def test_scene_tiles_name_full_width_and_buttons_visible(ui, size):
    page, app, *_ = ui
    page.set_viewport_size({"width": size[0], "height": size[1]})
    _long_scene(page, app)
    go(page, "live")
    page.wait_for_selector("#scenes .scene-tile[data-scene=zz_long]")
    page.wait_for_timeout(200)
    live = page.evaluate(MEASURE, "#scenes")
    _check(live, 5)
    long = next(x for x in live if x["key"] == "zz_long")
    assert long["lines"] == 2 and long["clipped"] and LONG in long["title"]  # cut with "…", the full name on hover
    widths = {round(x["tile"]["r"] - x["tile"]["l"]) for x in live}
    assert len(widths) == 1 and min(widths) >= 160  # the grid reflows to fewer columns instead of squeezing
    assert page.evaluate("document.documentElement.scrollWidth") <= size[0]  # no sideways scroll
    go(page, "files")  # the Files page has its own scene tiles (it used to draw over the Live page's grid)
    page.wait_for_selector("#file-scenes .scene-tile[data-scene=zz_long]")
    _check(page.evaluate(MEASURE, "#file-scenes"), 5)
    go(page, "live")
    assert page.locator("#scenes .scene-tile").count() == len(live)  # the Live grid is untouched


def test_play_highlights_and_preview_counts_down(ui):
    page, app, *_ = ui
    go(page, "live")
    tile = "#scenes .scene-tile[data-scene=opera]"
    page.wait_for_selector(tile)
    page.click(f"{tile} [data-act=play]")
    page.wait_for_function(f"document.querySelector('{tile}').classList.contains('playing')")
    assert app.ctl.now().scene == "opera"
    assert page.locator("#scenes .scene-tile.playing").count() == 1
    other = "#scenes .scene-tile[data-scene=blue_chase]"
    page.click(f"{other} [data-act=preview]")
    page.wait_for_function(f"document.querySelector(\"{other} [data-act=preview]\").classList.contains('on')")
    assert app.engine.previewing is not None
    page.wait_for_function(f"/Preview [0-8] s/.test(document.querySelector(\"{other} [data-act=preview]\").textContent)",
                           timeout=5000)  # counting down
    assert not page.eval_on_selector(f"{tile} [data-act=preview]", "b => b.classList.contains('on')")
    page.evaluate("fetch('/api/control', {method: 'POST', headers: {'Content-Type': 'application/json', "
                  "'X-DMX-Token': document.querySelector('meta[name=dmx-token]').content}, "
                  "body: JSON.stringify({cmd: 'preview_end'})})")
    page.wait_for_function(f"document.querySelector(\"{other} [data-act=preview]\").textContent === 'Preview 10 s'")


def test_tap_on_tile_plays_and_long_press_shows_the_name(ui):
    page, app, *_ = ui
    go(page, "live")
    tile = "#scenes .scene-tile[data-scene=opera]"
    page.wait_for_selector(tile)
    page.click(f"{tile} .st-name")  # mid-gig: one tap on the tile plays it
    page.wait_for_function(f"document.querySelector('{tile}').classList.contains('playing')")
    box = page.locator("#scenes .scene-tile[data-scene=blue_chase] .st-name").bounding_box()
    page.mouse.move(box["x"] + 5, box["y"] + 5)
    page.mouse.down()
    page.wait_for_timeout(700)
    page.mouse.up()
    assert "Blue chase" in page.inner_text("#toast")
    page.wait_for_timeout(200)
    assert app.ctl.now().scene == "opera"  # the long-press didn't play it


@pytest.mark.parametrize("width", [1280, 390])
def test_show_buttons_and_fx_tiles_wrap_instead_of_squeezing(ui, width):
    page, app, *_ = ui
    page.set_viewport_size({"width": width, "height": 900})
    go(page, "live")
    page.wait_for_selector("#shows > button")
    shows = page.eval_on_selector_all("#shows > button .bl", """els => els.map(e => ({
        lines: Math.round(e.getBoundingClientRect().height / parseFloat(getComputedStyle(e).lineHeight)),
        w: e.getBoundingClientRect().width}))""")
    assert shows and all(1 <= s["lines"] <= 2 and s["w"] > 60 for s in shows)
    go(page, "autopilot")
    page.wait_for_selector("#ride-colour .ride-fx")
    fx = page.eval_on_selector_all("#ride-move .ride-fx .lbl, #ride-colour .ride-fx .lbl", """els => els.map(e => {
        const lh = parseFloat(getComputedStyle(e).lineHeight);
        return {text: e.textContent, w: e.getBoundingClientRect().width, lines: Math.round(e.scrollHeight / lh)}; })""")
    assert len(fx) > 20
    assert all(f["w"] >= 60 for f in fx), [f for f in fx if f["w"] < 60]  # room for a word, not 1-2 letters
    # most names fit in their two lines (the longest are cut with "…" and shown in full as the tooltip)
    assert sum(f["lines"] <= 2 for f in fx) >= 0.9 * len(fx)
