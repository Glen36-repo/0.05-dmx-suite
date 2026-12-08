# ruff: noqa: F811 - pytest fixtures imported from test_ui are used as arguments
"""v8 Part A in the browser: stage centrelines on the Layout and Live pages."""

import yaml
from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures


def rig_layout(root):
    return yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8")).get("layout") or {}


def line_x(page, grid="#layout-grid"):
    return float(page.get_attribute(f"{grid} .centrelines .cl[data-axis=x]", "x1")) / 24


def test_centrelines_type_drag_save_reset(ui):
    page, app, root, _ = ui
    go(page, "layout")
    page.wait_for_selector("#layout-grid .centrelines.auto .cl[data-axis=x]", state="attached")
    auto = app.engine.rig.layout_centre()
    assert abs(line_x(page) - auto[0]) < 1e-6
    assert float(page.input_value("#centre-x")) == auto[0] and page.is_disabled("#centre-reset")
    page.fill("#centre-x", "6.3")
    page.press("#centre-x", "Tab")
    page.wait_for_selector("#layout-grid .centrelines:not(.auto)", state="attached")
    assert line_x(page) == 6.5  # snapped to half cells
    page.wait_for_selector("#layout-dirty:not(.hidden)")
    page.click("#layout-save")
    page.wait_for_selector("#layout-dirty.hidden", state="attached")
    assert rig_layout(root)["centre"]["x"] == 6.5
    assert app.engine.rig.centre[0] == 6.5
    page.wait_for_load_state("networkidle")  # the catalogue refresh after Save rebuilds the grid: not mid-drag
    page.wait_for_timeout(300)
    # drag the vertical line two cells right
    cell = page.evaluate("() => { const r = document.querySelector('#layout-grid svg').getScreenCTM(); return r.a * 24; }")
    # a spot on the line with nothing over it (no light, no corner button)
    x, y = page.evaluate("""() => { const h = document.querySelector('#layout-grid').getBoundingClientRect();
        const b = document.querySelector('#layout-grid .cl-hit[data-centre=x]').getBoundingClientRect(), x = b.x + b.width / 2;
        for (let y = h.y + 40; y < h.bottom - 10; y += 4)
          if (document.elementFromPoint(x, y)?.matches('.cl-hit[data-centre=x]')) return [x, y];
        return [x, h.y + h.height / 2]; }""")
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 2 * cell, y, steps=6)
    page.mouse.up()
    assert abs(line_x(page) - 8.5) <= 0.5
    assert abs(float(page.input_value("#centre-x")) - line_x(page)) < 1e-6
    page.click("#centre-reset")
    page.wait_for_selector("#layout-grid .centrelines.auto", state="attached")
    page.click("#layout-save")
    page.wait_for_selector("#layout-dirty.hidden", state="attached")
    assert "centre" not in rig_layout(root) and app.engine.rig.centre is None


def test_live_toggle(ui):
    page, *_ = ui
    assert page.locator("#live-grid .centrelines .cl").count() == 0  # off by default
    page.check("#live-centre")
    page.wait_for_selector("#live-grid .centrelines .cl[data-axis=y]", state="attached")
    assert page.locator("#live-grid .cl-hit").count() == 0  # can't be dragged on Live
    page.reload()
    page.wait_for_selector("body.ready")
    page.wait_for_selector("#live-grid .centrelines .cl", state="attached")  # remembered


# ---------------------------------------------------------------- FX settings panel (item 14)


def rig_ap(root):
    return yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8")).get("autopilot") or {}


def wait_rig(page, root, fn):
    for _ in range(120):
        if fn(rig_ap(root)):
            return True
        page.wait_for_timeout(25)
    return False


def test_badge_cycles_without_playing_and_exclude_mode_restores(ui):
    page, app, root, _ = ui
    go(page, "autopilot")
    tile = "#ride-colour [data-fx=rainbow]"
    page.wait_for_selector(f"{tile} .prio")
    before = app.ride_pick.colour
    assert page.text_content(f"{tile} .prio") == "3"
    size = page.eval_on_selector(f"{tile} .prio", "e => { const r = e.getBoundingClientRect(); return [r.width, r.height]; }")
    assert size[0] >= 28 and size[1] >= 32  # its own touch target
    page.click(f"{tile} .prio")
    page.wait_for_function(f"document.querySelector('{tile} .prio').textContent === '4'")
    page.click(f"{tile} .prio")
    page.wait_for_function(f"document.querySelector('{tile} .prio').textContent === '5'")
    page.click(f"{tile} .prio")
    page.wait_for_function(f"document.querySelector('{tile} .prio').textContent === '1'")  # 5 -> 1, never 0
    assert app.ride_pick.colour == before  # the badge never plays the tile
    page.click(f"{tile} .prio")  # 2
    page.wait_for_function(f"document.querySelector('{tile} .prio').textContent === '2'")
    page.click("#ride-exclude")
    page.click(f"{tile} .lbl")
    page.wait_for_selector(f"{tile}.excluded")
    page.wait_for_function(f"document.querySelector('{tile} .prio').textContent === '0'")
    assert wait_rig(page, root, lambda a: a.get("fx", {}).get("rainbow") == {"priority": 0, "restore": 2})
    page.click(f"{tile} .lbl")  # put back: its old priority
    page.wait_for_function(f"document.querySelector('{tile} .prio').textContent === '2'")
    page.click("#ride-exclude")


def test_panel_params_duplicate_and_gig_lock(ui):
    page, app, root, _ = ui
    go(page, "autopilot")
    tile = "#ride-move [data-fx=fan]"
    page.wait_for_selector(tile)
    page.click(f"{tile} .lbl", button="right")
    page.wait_for_selector("#fx-panel[open] #fxp-p-period_s")
    assert page.get_attribute("#fxp-p-period_s", "placeholder") == "6"  # the default shows, empty = default
    page.fill("#fxp-p-period_s", "9")
    page.select_option("#fxp-dark", "exempt")
    page.uncheck("#fx-panel [data-mood=high]")
    page.click("#fxp-save")
    page.wait_for_selector("#fx-panel:not([open])", state="attached")
    assert wait_rig(page, root, lambda a: a.get("fx", {}).get("fan") == {"darkness": "exempt", "moods": ["mid"],
                                                                         "params": {"period_s": 9}})
    page.wait_for_selector(f"{tile} .ovr:not(.hidden)", state="attached")
    page.click(f"{tile} .lbl", button="right")
    page.wait_for_selector("#fx-panel[open] #fxp-dup")
    assert page.input_value("#fxp-p-period_s") == "9" and page.input_value("#fxp-dark") == "exempt"
    page.click("#fxp-dup")
    page.wait_for_selector("#fx-panel[open] #fxp-name")  # the new variant's panel
    page.wait_for_selector("#ride-move [data-fx=fan_v1]")
    page.fill("#fxp-name", "Fan slow")
    page.click("#fxp-save")
    page.wait_for_selector("#ride-move [data-fx=fan_v1]:has-text('Fan slow')")
    assert rig_ap(root)["variants"]["fan_v1"]["params"] == {"period_s": 9}
    app.set_gig_lock(True)
    page.wait_for_selector("#giglock.on")  # the page has heard
    page.click("#ride-move [data-fx=fan_v1] .lbl", button="right")
    page.wait_for_selector("#fx-panel[open] #fxp-save")
    assert page.is_disabled("#fxp-save") and page.is_disabled("#fxp-preview") and page.is_disabled("#fxp-p-period_s")
    page.click("#fxp-close")


def test_fixtures_rig_tab_has_no_limit_fields(ui):
    page, app, root, _ = ui
    go(page, "fixtures")
    page.click("#fx-tabs [data-tab=rig]")
    page.wait_for_selector("#fx-rig h3")
    assert "Heads page" in page.text_content("#fx-rig")
    assert page.locator("#fx-rig table.grid-table td:has-text('mh_a')").count() == 0


# ---------------------------------------------------------------- Heads page (item 13)


def heads_setup(app):
    app.store.put_point("full", "kit", {"heads": {"mh_a": {"pan": 0.5, "tilt": 0.3}, "mh_b": {"pan": 0.45, "tilt": 0.35}}})
    app.store.put_point("full", "sky", {"heads": {"*": {"pan": 0.6, "tilt": 0.7}}})
    app.reload()


def open_heads(page):
    go(page, "heads")
    page.wait_for_selector("#heads [data-pad=mh_a] .xh[data-xh=kit]", state="attached")
    page.wait_for_load_state("networkidle")  # the catalogue refresh after the setup rebuilds the pads: let it land
    page.wait_for_timeout(300)


def head_at(app, fid):
    f = next(x for x in app.fixture_view() if x["id"] == fid)
    return f["pan"], f["tilt"]


def wait_for(page, fn, n=120):
    for _ in range(n):
        if fn():
            return True
        page.wait_for_timeout(25)
    return False


def test_big_pads_and_layers(ui):
    page, app, root, _ = ui
    heads_setup(app)
    open_heads(page)
    w = page.eval_on_selector("#heads [data-pad=mh_a] .area", "e => e.getBoundingClientRect().width")
    assert w >= 440  # at least double the v7 pad
    kids = page.eval_on_selector("#heads [data-pad=mh_a] .area", "e => [...e.children].map((c) => c.getAttribute('class'))")
    assert kids == ["limits", "zones", "crosshairs", "pt"]  # bottom to top


def test_limit_arrow_sends_the_head_and_saves(ui):
    page, app, root, _ = ui
    heads_setup(app)
    open_heads(page)
    arrow = "#heads [data-pad=mh_a] .range[data-axis=pan] .arrow[data-end='0']"
    page.wait_for_selector(arrow)
    track = page.locator("#heads [data-pad=mh_a] .range[data-axis=pan] .track").bounding_box()
    box = page.locator(arrow).bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.move(track["x"] + track["width"] * 0.2, box["y"] + box["height"] / 2, steps=6)
    page.mouse.up()
    assert wait_for(page, lambda: abs(app.engine.rig.limit("mh_a").pan[0] - 0.2) < 0.02)
    assert abs(head_at(app, "mh_a")[0] - 0.2) < 0.02  # the head went to the limit
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(300)
    before = app.engine.rig.limit("mh_a").pan[0]
    page.focus(arrow)
    page.keyboard.press("ArrowRight")  # nudge 1 %
    assert wait_for(page, lambda: abs(app.engine.rig.limit("mh_a").pan[0] - before - 0.01) < 0.002)
    assert yaml.safe_load((root / "rigs" / "full.yaml").read_text())["head_limits"]["mh_a"]["pan"][0] == \
        round(app.engine.rig.limit("mh_a").pan[0] * 100, 2)
    shade = page.eval_on_selector("#heads [data-pad=mh_a] svg.limits rect", "r => +r.getAttribute('width')")
    assert abs(shade - app.engine.rig.limit("mh_a").pan[0] * 100) < 0.5  # left of the pan limit is shaded


def test_crosshairs_go_move_undo_and_flag(ui):
    page, app, root, _ = ui
    heads_setup(app)
    app.store.put_head_limits("full", "mh_b", tilt=[0, 60])
    app.reload()
    open_heads(page)
    xh = "#heads [data-pad=mh_a] .xh[data-xh=kit]"
    page.wait_for_selector(xh, state="attached")
    assert page.locator("#heads [data-pad=mh_b] .xh[data-xh=sky].bad").count() == 1  # tilt 70 % > its 60 % limit
    assert page.locator("#heads [data-pad=mh_a] .xh[data-xh=sky].bad").count() == 0
    page.click(xh)
    assert wait_for(page, lambda: abs(head_at(app, "mh_a")[0] - 0.5) < 0.01 and abs(head_at(app, "mh_a")[1] - 0.3) < 0.01)
    area = page.locator("#heads [data-pad=mh_a] .area").bounding_box()
    b = page.locator(xh).bounding_box()
    page.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    page.mouse.down()
    page.mouse.move(area["x"] + area["width"] * 0.3, area["y"] + area["height"] * 0.5, steps=6)
    page.mouse.up()
    assert wait_for(page, lambda: abs(app.engine.rig.points["kit"].heads["mh_a"][0] - 0.3) < 0.02)
    assert app.engine.rig.points["kit"].heads["mh_b"] == (0.45, 0.35)  # the other head kept
    page.click("#toast button:has-text('Undo')")
    assert wait_for(page, lambda: app.engine.rig.points["kit"].heads["mh_a"] == (0.5, 0.3))


def test_all_heads_point_asks(ui):
    page, app, root, _ = ui
    heads_setup(app)
    open_heads(page)
    xh = "#heads [data-pad=mh_a] .xh[data-xh=sky]"
    page.wait_for_selector(xh, state="attached")
    page.once("dialog", lambda d: d.dismiss())  # Cancel: this head only
    page.focus(xh)
    page.keyboard.press("ArrowLeft")
    assert wait_for(page, lambda: "mh_a" in app.engine.rig.points["sky"].heads)
    assert app.engine.rig.points["sky"].heads["*"] == (0.6, 0.7)


def test_gig_lock_view_only(ui):
    page, app, root, _ = ui
    heads_setup(app)
    app.set_gig_lock(True)
    open_heads(page)
    page.wait_for_selector("#giglock.on")
    page.wait_for_selector("#heads [data-pad=mh_a] .range .arrow:disabled")
    page.click("#heads [data-pad=mh_a] .xh[data-xh=kit]")  # nothing running: still sends the head
    assert wait_for(page, lambda: abs(head_at(app, "mh_a")[1] - 0.3) < 0.01)


def test_panel_point_pickers_for_a_point_tour(ui):
    page, app, root, _ = ui
    heads_setup(app)
    go(page, "autopilot")
    tile = "#ride-move [data-fx=point_tour]"
    page.wait_for_selector(tile)
    page.wait_for_load_state("networkidle")
    page.click(f"{tile} .lbl", button="right")
    page.wait_for_selector("#fx-panel[open] #fxp-p-points select")
    page.select_option("#fxp-p-points select", "kit")
    page.select_option("#fxp-p-points select", "sky")
    page.select_option("#fxp-p-heads_mode", "offset")
    page.click("#fxp-save")
    assert wait_rig(page, root, lambda a: a.get("fx", {}).get("point_tour", {}).get("params") ==
                    {"points": ["kit", "sky"], "heads_mode": "offset"})
    page.click(f"{tile} .lbl", button="right")
    page.wait_for_selector("#fx-panel[open] #fxp-p-points .chip[data-name=sky]")
    page.click("#fxp-p-points .chip[data-name=sky] button[title=Earlier]")  # reorder
    page.click("#fxp-save")
    assert wait_rig(page, root, lambda a: a["fx"]["point_tour"]["params"]["points"] == ["sky", "kit"])




def test_crosshair_drag_survives_a_redraw(ui):
    # a points / catalogue load landing mid-drag rebuilt the crosshairs and dropped the drag (slow CI boxes)
    page, app, root, _ = ui
    heads_setup(app)
    open_heads(page)
    xh = "#heads [data-pad=mh_a] .xh[data-xh=kit]"
    page.wait_for_selector(xh, state="attached")
    area = page.locator("#heads [data-pad=mh_a] .area").bounding_box()
    b = page.locator(xh).bounding_box()
    page.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    page.mouse.down()
    page.mouse.move(area["x"] + area["width"] * 0.4, area["y"] + area["height"] * 0.5, steps=3)
    page.evaluate("() => document.querySelector('#menu [data-page=heads]').click()")  # onShow: points + zones reload
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(300)
    page.mouse.move(area["x"] + area["width"] * 0.3, area["y"] + area["height"] * 0.5, steps=3)
    page.mouse.up()
    assert wait_for(page, lambda: abs(app.engine.rig.points["kit"].heads["mh_a"][0] - 0.3) < 0.02)
    page.wait_for_selector("#heads [data-pad=mh_a] .xh[data-xh=kit]")  # redrawn after the save
