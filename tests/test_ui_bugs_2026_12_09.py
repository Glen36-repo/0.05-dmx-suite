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


# ---- B2: pickers float clear of the table's scroll box

def _body_box(page, sel):
    return page.evaluate(f"""() => {{
      const p = document.querySelector('{sel}'), b = p.querySelector('.picker-body'), s = p.querySelector('summary');
      const r = b.getBoundingClientRect(), q = s.getBoundingClientRect();
      // every tick box can be hit where it's drawn (nothing clips or covers it)
      const hit = [...b.querySelectorAll('input[type=checkbox]')].every((c) => {{
        c.scrollIntoView({{block: 'nearest'}});
        const k = c.getBoundingClientRect();
        const at = document.elementFromPoint(k.left + k.width / 2, k.top + k.height / 2);
        return at === c || c.parentElement.contains(at);
      }});
      return {{top: r.top, bottom: r.bottom, left: r.left, right: r.right, sTop: q.top, sBottom: q.bottom,
               vh: innerHeight, vw: document.documentElement.clientWidth, open: p.open, hit,
               floating: b.classList.contains('floating'), dir: b.dataset.dir || ''}};
    }}""")


def _open(page, sel):
    page.click(f"{sel} summary")
    page.wait_for_function(f"document.querySelector('{sel} .picker-body').classList.contains('floating')")


def _flash(page, i):
    return f"#kit-rows tr:nth-child({i}) details.picker"


def test_b2_flash_picker_fully_visible_first_and_last_row(ui):
    page, *_ = ui
    go(page, "drum")
    page.wait_for_selector("#kit-rows tr[data-input=snare] details.picker")
    n = page.locator("#kit-rows tr").count()
    first, last = _flash(page, 1), _flash(page, n)
    page.evaluate(f"document.querySelector('{first} summary').scrollIntoView({{block: 'start'}})")
    _open(page, first)
    b = _body_box(page, first)
    assert b["open"] and b["floating"] and b["dir"] == "down" and b["top"] >= b["sBottom"]
    assert 0 <= b["top"] and b["bottom"] <= b["vh"] and 0 <= b["left"] and b["right"] <= b["vw"] and b["hit"]
    page.keyboard.press("Escape")
    page.evaluate(f"document.querySelector('{last} summary').scrollIntoView({{block: 'end'}})")
    _open(page, last)
    b = _body_box(page, last)
    assert b["open"] and b["dir"] == "up" and b["bottom"] <= b["sTop"]  # the bottom row opens upward
    assert 0 <= b["top"] and b["bottom"] <= b["vh"] and b["hit"]


def test_b2_scroll_keeps_it_attached_or_closes_and_poll_keeps_it_open(ui):
    page, *_ = ui
    page.set_viewport_size({"width": 1280, "height": 700})
    go(page, "drum")
    page.wait_for_selector("#kit-rows tr[data-input=snare] details.picker")
    pk = _flash(page, 2)
    page.evaluate(f"document.querySelector('{pk} summary').scrollIntoView({{block: 'center'}})")
    _open(page, pk)
    page.wait_for_timeout(2500)  # past a kit poll: the redraw leaves an open picker alone
    assert page.evaluate(f"document.querySelector('{pk}').open")
    page.mouse.move(640, 650)
    page.mouse.wheel(0, 40)  # the page scrolls a little: the list moves with its summary
    page.wait_for_timeout(150)
    b = _body_box(page, pk)
    assert not b["open"] or abs(b["top"] - (b["sBottom"] + 4)) < 2 or abs(b["bottom"] - (b["sTop"] - 4)) < 2


def test_b2_closes_when_its_summary_scrolls_out_of_sight(ui):
    page, *_ = ui
    page.set_viewport_size({"width": 1280, "height": 500})
    go(page, "drum")
    page.wait_for_selector("#kit-rows tr[data-input=snare] details.picker")
    pk = _flash(page, page.locator("#kit-rows tr").count())
    page.evaluate(f"document.querySelector('{pk} summary').scrollIntoView({{block: 'end'}})")
    _open(page, pk)
    page.evaluate("document.scrollingElement.scrollTop = 0")  # back to the top: the last row is below the window
    page.wait_for_function(f"document.querySelector('{pk} summary').getBoundingClientRect().top > innerHeight")
    page.wait_for_function(f"!document.querySelector('{pk}').open")
    assert not page.evaluate(f"document.querySelector('{pk} .picker-body').classList.contains('floating')")


def test_b2_groups_picker_and_phone_sheet_unchanged(ui):
    page, *_ = ui
    go(page, "drum")
    pk = "#drum-exclude-picker"
    page.wait_for_selector(pk)
    _open(page, pk)
    page.keyboard.press("Escape")
    page.set_viewport_size({"width": 390, "height": 800})  # phone: the bottom sheet, not floating
    page.wait_for_timeout(50)
    page.click(f"{pk} summary")
    page.wait_for_function(f"document.querySelector('{pk}').open")
    page.wait_for_timeout(50)
    got = page.evaluate(f"""() => {{ const b = document.querySelector('{pk} .picker-body'), cs = getComputedStyle(b);
      return [b.classList.contains('floating'), cs.position, cs.bottom]; }}""")
    assert got == [False, "fixed", "16px"]


# ---- B3: Following Master line, Put all on Master, size source on every Move FX tile

def test_b3_following_line_put_all_and_tile_size_sources(ui):
    page, app, root, _ = ui
    go(page, "autopilot")
    page.wait_for_selector("#ride-move [data-fx=circle] .fx-size")
    page.wait_for_function("document.querySelector('#mm-following').textContent.startsWith('Following Master:')")
    f = app.master_status()["following"]
    assert page.inner_text("#mm-following") == f"Following Master: {f['of']} of {f['of']} Move FX"
    assert not page.is_visible("#mm-all")  # all follow: nothing to put on Master
    assert page.inner_text("#ride-move [data-fx=circle] .fx-size") == "Master"
    assert page.locator("#ride-move [data-fx=kit] .fx-size").count() == 0  # a point FX has no size
    app.set_fx_size("circle", 4)
    data = app.store.read("rig", app.names[0])
    data["autopilot"]["fx"]["swim"] = {"size": "as_before"}
    app.store.put("rig", app.names[0], data, "old")
    app.reload()
    page.reload()
    go(page, "autopilot")
    page.wait_for_selector("#ride-move [data-fx=circle] .fx-size[data-size=own]")
    assert page.inner_text("#ride-move [data-fx=circle] .fx-size") == "4.0 m (own)"
    assert page.inner_text("#ride-move [data-fx=swim] .fx-size") == "As before (ignores Master)"
    page.wait_for_function(f"document.querySelector('#mm-following').textContent === "
                           f"'Following Master: {f['of'] - 2} of {f['of']} Move FX'")
    page.once("dialog", lambda d: d.accept())
    page.click("#mm-all")
    page.wait_for_selector("#ride-move [data-fx=circle] .fx-size[data-size=master]")
    page.wait_for_function("document.querySelector('#mm-all').classList.contains('hidden')")
    assert app.master_status()["following"]["master"] == f["of"]
