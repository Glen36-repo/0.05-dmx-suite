# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v14 item 4 in the browser: the Autopilot page's palette bank wraps to the panel's width and grows down - no
sideways scroll at 1200, 1600 or 390 px, every palette tile inside the panel, no palette name or LOW · MID · HIGH line
cut off; the Move FX and Colour FX grids the same."""

import pytest
from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures

GRIDS = ("#ride-palettes", "#ride-move", "#ride-colour")


@pytest.mark.parametrize("width", [1200, 1600, 390])
def test_palette_bank_wraps_down(ui, width):
    page, app, root, errors = ui
    page.set_viewport_size({"width": width, "height": 900})
    go(page, "autopilot")
    page.wait_for_selector("#ride-palettes [data-palette]")
    page.wait_for_timeout(200)
    for sel in GRIDS:
        sw, cw = page.eval_on_selector(sel, "e => [e.scrollWidth, e.clientWidth]")
        assert sw <= cw, (width, sel, sw, cw)
    outside = page.eval_on_selector("#ride-palettes", """box => { const r = box.getBoundingClientRect();
      return [...box.querySelectorAll("[data-palette]")].filter((b) => { const q = b.getBoundingClientRect();
        return q.left < r.left - 0.5 || q.right > r.right + 0.5; }).map((b) => b.dataset.palette); }""")
    assert outside == [], (width, outside)
    # v15: a palette name sits on one line with an ellipsis (full name in the tooltip); the L M H line is never cut
    cut = page.eval_on_selector("#ride-palettes", """box => [...box.querySelectorAll(".tags")]
      .filter((e) => e.scrollWidth > e.clientWidth + 1).map((e) => e.textContent)""")
    assert cut == [], (width, cut)
    rows = page.eval_on_selector_all("#ride-palettes [data-palette]",
                                     "bs => new Set(bs.map(b => Math.round(b.getBoundingClientRect().top))).size")
    n = page.eval_on_selector_all("#ride-palettes [data-palette]", "bs => bs.length")
    assert rows > 1 or n <= 2  # grows down, not sideways
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width  # no page scroll either
    assert not errors
