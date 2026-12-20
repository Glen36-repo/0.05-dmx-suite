# ruff: noqa: F811 - pytest fixtures imported from test_ui are used as arguments
"""Gig fixes 20/12/2026 G12 UI: the Haze page follows design D (docs/design/haze-page-D.html) at 1280 px: two 96 px
faders (FAN only on a 2-ch machine), the 5-minute timeline, four mode tiles (the one in use yellow with ON), 44 px
preset buttons, three settings cards and More (machine). Vary and Follow mood are gone."""

from test_ui import browser, go, ui  # noqa: F401,F811 - pytest fixtures

from dmx_suite.haze import HazeMode


def _box(page, sel):
    return page.eval_on_selector(sel, "e => { const r = e.getBoundingClientRect(); return [r.width, r.height, r.x, r.y]; }")


def _style(page, sel, prop):
    return page.eval_on_selector(sel, f"e => getComputedStyle(e).{prop}")


def test_layout_matches_design_d(ui):
    page, app, root, errors = ui
    go(page, "haze")
    page.wait_for_selector("#hz-modes [data-hz-mode=pulse]")
    page.wait_for_selector("#hz-presets .hz-preset")
    # header chips
    for sel in ("#hz-machine-line", "#hz-rig", "#hz-duty", "#hz-today"):
        assert page.is_visible(sel)
    # faders: HAZE 96 px wide and tall; FAN hidden on the 1-ch show machine
    w, h, *_ = _box(page, "#hz-level-strip")
    assert w == 96 and h >= 420
    assert not page.is_visible("#hz-fan-strip")
    # four tiles in one row, at least 150 px tall
    tiles = page.eval_on_selector_all("#hz-modes .hz-tile",
                                      "ts => ts.map(t => [t.getBoundingClientRect().y, t.getBoundingClientRect().height])")
    assert len(tiles) == 4 and len({round(y) for y, _ in tiles}) == 1 and all(th >= 150 for _, th in tiles)
    # the tile in use: yellow 2 px border and the ON badge
    page.click("#hz-modes [data-hz-mode=pulse]")
    page.wait_for_selector("#hz-modes [data-hz-mode=pulse].on")
    assert app.engine.haze.mode == HazeMode.PULSE
    page.hover("#hz-modes [data-hz-mode=pulse]")  # still yellow under the pointer (hover doesn't win)
    assert _style(page, "#hz-modes [data-hz-mode=pulse].on", "borderTopColor") == "rgb(255, 210, 58)"
    assert _style(page, "#hz-modes [data-hz-mode=pulse].on", "borderTopWidth") == "2px"
    assert page.is_visible("#hz-modes [data-hz-mode=pulse] .badge-on")
    # presets 44 px; timeline bar 34 px with a countdown
    heights = page.eval_on_selector_all("#hz-presets button:not(.hz-admin)", "bs => bs.map(b => b.offsetHeight)")
    assert heights and all(bh >= 44 for bh in heights)
    assert round(_box(page, "#hz-tl-bar")[1]) == 34
    assert page.is_visible("#hz-next")
    # three cards side by side (Auto, Fan hidden on 1-ch, Protect) and More (machine) closed
    cards = page.eval_on_selector_all("#hz-tab > .hz-block", "bs => bs.map(b => b.dataset.block)")
    assert cards[:3] == ["auto", "fan", "protect"]
    assert not page.is_visible('#hz-tab [data-block="fan"]')
    assert page.eval_on_selector("#hz-more-machine", "d => d.open") is False
    # Vary / Follow mood are gone
    assert page.query_selector("[data-hz=variation_pct], [data-hz=mood_link]") is None
    # the HAZE fader sets the level of the mode in use (Auto: the pulse level)
    page.eval_on_selector("#hz-level", "i => { i.value = 37; i.dispatchEvent(new Event('change')); }")
    for _ in range(200):
        if abs(app.engine.haze.pulse_level - 0.37) < 1e-6:
            break
        page.wait_for_timeout(25)
    assert abs(app.engine.haze.pulse_level - 0.37) < 1e-6
    assert not errors
