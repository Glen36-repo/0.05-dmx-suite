# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v22 item 6 in the browser: L / M / H on every Move FX, Colour FX and palette tile (same row as the palette tiles),
a tap toggles that set and saves at once (rig override / palettes.yaml), never plays the tile or opens the panel, the
settings panel ticks agree, read-only under gig lock, letters fit the tile on a laptop and a phone."""

import pytest
from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures


def _wait(page, check, n=400):
    for _ in range(n):
        if check():
            return True
        page.wait_for_timeout(25)
    return check()


def _lit(page, tile):
    return page.eval_on_selector_all(f"{tile} .fx-moods .lit", "ss => ss.map(s => s.dataset.mood)")


def test_every_fx_tile_has_l_m_h(ui):
    page, app, root, errors = ui
    go(page, "autopilot")
    page.wait_for_selector("#ride-move [data-fx=float] .fx-moods")
    for bank in ("move", "colour"):
        n = page.locator(f"#ride-{bank} [data-fx]:not([data-fx=''])").count()
        assert n > 3 and page.locator(f"#ride-{bank} [data-fx] .fx-moods").count() == n  # every tile but "No movement"
        assert page.locator(f"#ride-{bank} [data-fx] .fx-moods [data-mood]").count() == 3 * n
    pals = page.locator("#ride-palettes [data-palette]").count()
    assert page.locator("#ride-palettes [data-palette] .fx-moods").count() == pals
    assert _lit(page, "#ride-move [data-fx=float]") == ["low"]
    assert _lit(page, "#ride-move [data-fx=ballyhoo]") == ["high"]
    letters = page.locator("#ride-move [data-fx=float] .fx-moods [data-mood]").all_inner_texts()
    assert [x.strip() for x in letters] == ["L", "M", "H"]
    assert not errors


def test_tapping_a_letter_saves_and_doesnt_play(ui):
    page, app, root, errors = ui
    go(page, "autopilot")
    tile = "#ride-move [data-fx=ballyhoo]"
    page.wait_for_selector(f"{tile} .fx-moods")
    before = app.autopilot.status(app.engine.clock())["pick"]
    page.click(f"{tile} [data-mood=mid]")
    assert _wait(page, lambda: app.rig_auto().item("ballyhoo").moods == ("mid", "high"))
    page.click(f"{tile} [data-mood=high]")
    assert _wait(page, lambda: app.rig_auto().item("ballyhoo").moods == ("mid",))
    assert _lit(page, tile) == ["mid"]
    assert not page.is_visible("#fx-panel[open]")  # a tap isn't a long-press
    assert not page.eval_on_selector(tile, "b => b.classList.contains('sel')")  # nor a play
    assert app.autopilot.status(app.engine.clock())["pick"] == before
    # the settings panel shows the same setting
    page.click(tile, button="right")
    page.wait_for_selector("#fx-panel[open] #fxp-save")
    assert page.is_checked("#fx-panel [data-mood=mid]") and not page.is_checked("#fx-panel [data-mood=high]")
    page.check("#fx-panel [data-mood=low]")
    page.click("#fxp-save")
    assert _wait(page, lambda: app.rig_auto().item("ballyhoo").moods == ("low", "mid"))
    page.wait_for_selector("#fx-panel[open]", state="detached")
    assert _wait(page, lambda: _lit(page, "#ride-move [data-fx=ballyhoo]") == ["low", "mid"])  # the tile follows
    # a Colour FX and a palette tile
    page.click("#ride-colour [data-fx=rainbow] [data-mood=low]")
    assert _wait(page, lambda: app.rig_auto().item("rainbow").moods == ("low", "mid", "high"))
    page.click("#ride-palettes [data-palette=ice] [data-mood=high]")
    assert _wait(page, lambda: app.files.palettes.sets["ice"]["moods"] == ["low", "high"])
    assert not errors


def test_last_letter_off_is_allowed(ui):
    page, app, root, errors = ui
    go(page, "autopilot")
    page.wait_for_selector("#ride-move [data-fx=float] .fx-moods")
    page.click("#ride-move [data-fx=float] [data-mood=low]")
    assert _wait(page, lambda: app.rig_auto().item("float").moods == ())
    assert _lit(page, "#ride-move [data-fx=float]") == []
    assert not errors


def test_gig_lock_letters_read_only(ui):
    page, app, root, errors = ui
    go(page, "autopilot")
    tile = "#ride-move [data-fx=swim]"
    page.wait_for_selector(f"{tile} .fx-moods")
    app.set_gig_lock(True)
    page.wait_for_function("document.querySelector('#ride-move [data-fx=swim] [data-mood=high]')"
                           ".getAttribute('aria-disabled') === 'true'")
    page.click(f"{tile} [data-mood=high]", force=True)  # tapped anyway: a toast, nothing saved
    page.wait_for_timeout(300)
    assert app.rig_auto().item("swim").moods == ("low", "mid")
    assert _lit(page, tile) == ["low", "mid"]
    app.set_gig_lock(False)
    page.wait_for_function("document.querySelector('#ride-move [data-fx=swim] [data-mood=high]')"
                           ".getAttribute('aria-disabled') === 'false'")
    assert not errors


@pytest.mark.parametrize("width", [1200, 1600, 390])
def test_letters_fit_and_are_touch_targets(ui, width):
    page, app, root, errors = ui
    page.set_viewport_size({"width": width, "height": 900})
    go(page, "autopilot")
    page.wait_for_selector("#ride-move [data-fx=float] .fx-moods")
    boxes = page.evaluate("""() => [...document.querySelectorAll('#page-autopilot .ride-fx .fx-moods')].map((row) => {
      const tile = row.closest('.ride-fx').getBoundingClientRect();
      const prio = row.closest('.ride-fx').querySelector('.prio')?.getBoundingClientRect();
      return [...row.children].map((s) => { const r = s.getBoundingClientRect();
        return {w: r.width, h: r.height, l: r.left, r: r.right, b: r.bottom, tl: tile.left, tr: tile.right, tb: tile.bottom,
                pl: prio ? prio.left : 1e9}; }); }).flat()""")
    assert boxes
    for b in boxes:
        assert b["w"] >= 22 and b["h"] >= 22, b  # their own touch targets
        assert b["l"] >= b["tl"] - 0.5 and b["r"] <= b["pl"] + 0.5 and b["b"] <= b["tb"] + 0.5, b  # inside, clear of the badge
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1")
    # a tap on the middle of a tile plays it: the centre is never on a letter
    on_letter = page.evaluate("""() => [...document.querySelectorAll('#page-autopilot .ride-fx:has(> .fx-moods)')]
      .filter((b) => b.offsetParent).filter((b) => { const r = b.getBoundingClientRect();
        return document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)?.closest('.fx-moods'); }).length""")
    assert on_letter == 0
    assert not errors
