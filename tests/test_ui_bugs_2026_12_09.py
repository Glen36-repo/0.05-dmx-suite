# ruff: noqa: F811 - pytest fixtures imported from test_ui are used as arguments
"""Bug run 09/12/2026 in the browser. B1: the Drum page's kit table doesn't scroll sideways at desktop widths and
grows with the window (the Trigger field takes the room)."""

from test_ui import browser, go, ui  # noqa: F401,F811 - pytest fixtures

SCROLL = "#page-drum .table-scroll"


def _kit(page, width):
    page.set_viewport_size({"width": width, "height": 900})
    page.wait_for_timeout(50)
    return page.evaluate(f"""() => {{
      const box = document.querySelector('{SCROLL}'), trig = document.querySelector('#kit-rows input.wide');
      const tbl = box.querySelector('table');
      return {{sw: box.scrollWidth, cw: box.clientWidth, tsw: tbl.scrollWidth, tcw: tbl.clientWidth,
               trigger: trig.getBoundingClientRect().width, main: document.querySelector('main').clientWidth}};
    }}""")


def test_b1_drum_table_no_sideways_scroll_and_grows(ui):
    page, *_ = ui
    go(page, "drum")
    page.wait_for_selector("#kit-rows tr[data-input=snare] input.wide")
    got = {w: _kit(page, w) for w in (1280, 1600, 1920)}
    for w, g in got.items():
        assert g["sw"] <= g["cw"] and g["tsw"] <= g["tcw"], (w, g)  # no sideways scroll
    assert got[1920]["main"] > 1200  # the page isn't capped at 1200 px any more
    assert got[1920]["trigger"] > got[1600]["trigger"] > got[1280]["trigger"]  # Trigger takes the room
    g = _kit(page, 760)  # a narrow window may scroll; the page still works
    assert g["cw"] > 0


def test_b1_other_pages_unchanged(ui):
    page, *_ = ui
    page.set_viewport_size({"width": 1920, "height": 900})
    go(page, "autopilot")
    assert page.evaluate("getComputedStyle(document.querySelector('main')).maxWidth") == "none"
    go(page, "shows")
    assert page.evaluate("getComputedStyle(document.querySelector('main')).maxWidth") == "1200px"
