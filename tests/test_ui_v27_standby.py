# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v27: the STANDBY key in the top bar (off / on / DRUM suspended), its quick menu, the Moments tile and the
settings dialog - at 1366 / 1920 / 2560 wide and phone width. Gig lock: the key and the menu work, settings refused."""

import pytest
from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures

KEY = "#standby-btn"
MAGENTA = "rgb(224, 64, 200)"


def _wait(page, check, n=400):
    for _ in range(n):
        if check():
            return True
        page.wait_for_timeout(25)
    return check()


def _long_press(page, sel):
    box = page.locator(sel).bounding_box()
    page.mouse.move(box["x"] + 10, box["y"] + 10)
    page.mouse.down()
    page.wait_for_timeout(650)
    page.mouse.up()


@pytest.mark.parametrize("size", [(1000, 800), (1366, 768), (1920, 1080), (2560, 1440), (390, 844)])
def test_key_off_on_drum_suspended_at_every_size(ui, size):
    page, app, root, errors = ui
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.wait_for_selector(KEY)
    assert page.is_visible(KEY) and page.is_visible("#drum")
    key, drum = page.locator(KEY).bounding_box(), page.locator("#drum").bounding_box()
    assert key["x"] + key["width"] <= size[0] + 1 and key["width"] >= 44 and key["height"] >= 32  # in view, finger size
    assert abs(key["y"] - drum["y"]) < drum["height"]  # beside DRUM, same row
    # off: a dim magenta outline, the name only
    assert page.get_attribute(KEY, "aria-pressed") == "false"
    border = page.eval_on_selector(KEY, "e => getComputedStyle(e).borderTopColor")
    assert "0.878431 0.25098 0.784314" in border or border.startswith("rgba(224, 64, 200")  # magenta, dimmed
    assert page.is_hidden("#standby-state")
    # DRUM on first, then STANDBY: DRUM keeps its state, shown hatched (suspended)
    app.engine.set_drum(True)
    page.click(KEY)
    assert _wait(page, lambda: app.engine.standby is not None)
    page.wait_for_selector(f"{KEY}.on")
    assert page.eval_on_selector(KEY, "e => getComputedStyle(e).backgroundColor") == MAGENTA  # solid while on
    assert page.get_attribute(KEY, "aria-pressed") == "true"
    page.wait_for_function("document.querySelector('#standby-state').textContent.startsWith('Break · 0:')")
    page.wait_for_selector("#drum.suspended")
    assert app.engine.drum and "suspended" in (page.get_attribute("#drum", "title") or "").lower()
    assert page.locator(KEY).bounding_box()["x"] + page.locator(KEY).bounding_box()["width"] <= size[0] + 1
    # the stage view shows a badge while it's on
    page.wait_for_selector(".stage-badge.standby")
    page.click(KEY)
    assert _wait(page, lambda: app.engine.standby is None)
    page.wait_for_selector(f"{KEY}:not(.on)")
    page.wait_for_selector("#drum:not(.suspended)")
    assert app.engine.drum  # still on: back to drum flash
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")  # the bar still fits
    if size[0] > 1200:  # the now-playing text keeps its room beside the extra key
        assert page.locator("#now").bounding_box()["width"] >= 120
    assert page.query_selector(".stage-badge.standby") is None
    assert not errors


def test_needs_master_shows_on_the_key(ui):
    page, app, root, errors = ui
    app.engine.set_master(False)
    app.set_standby(True)
    page.wait_for_selector(f"{KEY}.on.needs-master")
    page.wait_for_function("document.querySelector('#standby-state').textContent.includes('MASTER')")
    app.set_standby(False)
    app.engine.set_master(True)


@pytest.mark.parametrize("size", [(1366, 768), (390, 844)])
def test_quick_menu_slots_fades_and_edit(ui, size):
    page, app, root, errors = ui
    page.set_viewport_size({"width": size[0], "height": size[1]})
    _long_press(page, KEY)
    page.wait_for_selector("#standby-menu:not(.hidden) [data-sb-slot='4']")
    texts = [page.inner_text(f"#standby-menu [data-sb-slot='{n}']") for n in range(1, 5)]
    assert texts[0].startswith("1. Pre-show") and "★" in texts[1] and texts[3].startswith("4. House")
    fades = page.inner_text("#standby-menu [data-sb-menu=fades]")
    assert "2" in fades and "3" in fades
    menu = page.locator("#standby-menu").bounding_box()
    assert menu["x"] >= -1 and menu["x"] + menu["width"] <= size[0] + 1  # in view
    page.click("#standby-menu [data-sb-slot='3']")
    page.wait_for_selector("#standby-menu.hidden", state="attached")  # a pick closes the menu
    assert _wait(page, lambda: app.engine.standby is not None and app.engine.standby.slot == 3)
    page.wait_for_function("document.querySelector('#standby-state').textContent.startsWith('Post-show')")
    # right-click opens it too: the playing slot is marked, Off is offered
    page.click(KEY, button="right")
    page.wait_for_selector("#standby-menu:not(.hidden) [data-sb-slot='3'].sel")
    page.click("#standby-menu [data-sb-slot='1']")  # swap slots while on
    assert _wait(page, lambda: app.engine.standby is not None and app.engine.standby.slot == 1)
    page.click(KEY, button="right")
    page.wait_for_selector("#standby-menu:not(.hidden) [data-sb-menu=off]")
    page.click("#standby-menu [data-sb-menu=off]")
    assert _wait(page, lambda: app.engine.standby is None)
    page.click(KEY, button="right")
    page.click("#standby-menu [data-sb-menu=edit]")
    page.wait_for_selector("#standby-dialog[open] #sb-save")
    assert page.is_visible("#page-autopilot.on")
    assert not errors


@pytest.mark.parametrize("size", [(1366, 768), (1920, 1080), (2560, 1440), (390, 844)])
def test_moments_tile_and_settings_dialog(ui, size):
    page, app, root, errors = ui
    page.set_viewport_size({"width": size[0], "height": size[1]})
    go(page, "autopilot")
    tile = "#look-moments [data-moment=standby]"
    page.wait_for_selector(tile)
    assert "STANDBY" in page.inner_text(tile) and "Break" in page.inner_text(tile)
    page.click(f"{tile} .look-hit")  # tap = the default slot on
    assert _wait(page, lambda: app.engine.standby is not None and app.engine.standby.slot == 2)
    page.wait_for_selector(f"{tile}.playing")
    page.click(f"{tile} .look-hit")
    assert _wait(page, lambda: app.engine.standby is None)
    page.click(f"{tile} [data-edit=standby]")
    page.wait_for_selector("#standby-dialog[open] #sb-name-4")
    box = page.locator("#standby-dialog").bounding_box()
    assert box["x"] >= -1 and box["x"] + box["width"] <= size[0] + 1
    assert page.locator("#standby-dialog fieldset.sb-slot").count() == 4
    page.fill("#sb-name-1", "Doors")
    page.check("#standby-dialog input[name=sb-default][value='1']")
    page.fill("#sb-fade-out", "5")
    page.select_option("#sb-on-exit", "next")
    page.click("#sb-save")
    assert _wait(page, lambda: app.standby_cfg().slot(1)["name"] == "Doors")
    cfg = app.standby_cfg()
    assert cfg.default == 1 and cfg.fade_out == 5 and cfg.on_exit == "next"
    page.wait_for_selector("#standby-dialog:not([open])", state="attached")
    page.wait_for_function("document.querySelector('#look-moments [data-moment=standby]').textContent.includes('Doors')")
    assert not errors


def test_gig_lock_key_and_menu_work_settings_refused(ui):
    page, app, root, errors = ui
    app.set_gig_lock(True)
    page.click(KEY)
    assert _wait(page, lambda: app.engine.standby is not None)
    page.click(KEY, button="right")
    page.click("#standby-menu [data-sb-slot='4']")
    assert _wait(page, lambda: app.engine.standby is not None and app.engine.standby.slot == 4)
    page.click(KEY)
    assert _wait(page, lambda: app.engine.standby is None)
    go(page, "autopilot")
    page.click("#look-moments [data-moment=standby] [data-edit=standby]")
    page.wait_for_selector("#standby-dialog[open] #sb-locked")
    assert page.is_disabled("#sb-save")
    app.set_gig_lock(False)
    assert not errors


def test_3d_window_shows_the_standby_badge(ui):
    from test_ui_v13_view3d import open3d

    page, app, root, errors = ui
    open3d(page)
    assert page.query_selector("#v3d-standby") is None
    app.set_standby(True, 1)
    page.wait_for_selector("#v3d-status #v3d-standby")
    assert "Pre-show" in page.inner_text("#v3d-standby")
    app.set_standby(False)
    page.wait_for_selector("#v3d-standby", state="detached")
    assert not errors
