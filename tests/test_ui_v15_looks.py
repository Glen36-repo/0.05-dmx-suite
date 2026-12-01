# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v15 Part B in the browser: Looks replaces Presets. The banner says who's choosing; tapping a saved look holds it
(amber banner, amber PLAYING tile, the top-bar key amber LOOK / name on every page, Playing-now greyed); it's exited
from the banner, the tile, the top-bar key or Next look; the Hold mode; the ⋯ menu; + Save this look; Moments."""

import pytest
import yaml
from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures
from test_ui_v13_setup import _wait


def _page(page, app, on=True):
    if on:
        app.ride_action("autopilot", {"state": "on"})
    go(page, "autopilot")
    page.wait_for_selector("#look-tiles [data-look=band_groove]")


def _held(page, app, key="band_groove"):
    page.click(f"#look-tiles [data-look={key}] .look-hit")
    assert _wait(page, lambda: app.autopilot.st.held_look == key)
    page.wait_for_selector("#look-banner.held")


def test_banner_hold_and_obvious_everywhere(ui):
    page, app, root, errors = ui
    _page(page, app)
    page.wait_for_selector("#look-banner.choosing")
    assert "choosing the looks" in page.inner_text("#look-banner")
    _held(page, app)
    assert "Holding" in page.inner_text("#look-banner")
    page.wait_for_selector("#look-tiles [data-look=band_groove].playing .badge.playing")
    assert "tap again to exit" in page.inner_text("#look-tiles [data-look=band_groove]")
    assert page.locator("#look-chips .look-chip:disabled").count() == 4 and page.is_disabled("#look-reroll")
    for other in ("live", "fixtures"):  # the key is amber with the look's name on every page
        go(page, other)
        page.wait_for_function("document.querySelector('#ap-btn').classList.contains('held')")
        assert page.inner_text("#ap-btn .hz-name") == "LOOK" and page.inner_text("#ap-btn-state") == app.autopilot.st.held_name
    assert not errors


@pytest.mark.parametrize("how", ["banner", "tile", "key", "next"])
def test_exit_from_each_place(ui, how):
    page, app, root, errors = ui
    _page(page, app)
    _held(page, app)
    if how == "banner":
        page.click("#look-back")
    elif how == "tile":
        page.click("#look-tiles [data-look=band_groove] .look-hit")
    elif how == "key":
        page.click("#ap-btn")
    else:
        page.click("#ap-next")
    assert _wait(page, lambda: app.autopilot.st.held_look is None and not app.autopilot.st.hold)
    assert app.autopilot.st.on  # back to the Autopilot, not off
    page.wait_for_selector("#look-banner.choosing")
    page.wait_for_function("!document.querySelector('#ap-btn').classList.contains('held')")
    assert not errors


def test_swap_and_hold_mode(ui):
    page, app, root, errors = ui
    _page(page, app)
    _held(page, app)
    page.click("#look-hold-mode [data-mode=song]")
    assert _wait(page, lambda: app.autopilot.st.hold_mode == "song")
    page.click("#look-tiles [data-look=cool_drift] .look-hit")  # another look: swaps straight to it
    assert _wait(page, lambda: app.autopilot.st.held_look == "cool_drift")
    assert app.autopilot.st.hold_mode == "song"
    assert "1 look (" in page.inner_text("#look-hold-mode")
    assert not errors


def test_autopilot_off_banner_and_exit_back_to_the_show(ui):
    page, app, root, errors = ui
    app.ctl.select_show("band", "low")
    _page(page, app, on=False)
    page.wait_for_selector("#look-banner.off")
    _held(page, app)
    assert "Exit look" in page.inner_text("#look-back")
    page.click("#look-back")
    assert _wait(page, lambda: app.ctl.mode == "show" and app.ctl.set_name == "low")
    assert not app.autopilot.st.on
    assert not errors


def test_gig_lock_hold_and_exit(ui):
    page, app, root, errors = ui
    _page(page, app)
    app.set_gig_lock(True)
    _held(page, app)
    page.click("#look-back")
    assert _wait(page, lambda: app.autopilot.st.held_look is None)
    assert not errors


def _presets(root):
    p = root / "presets.yaml"
    return (yaml.safe_load(p.read_text(encoding="utf-8")) or {}).get("presets", {}) if p.exists() else {}


def test_save_and_menu(ui):
    page, app, root, errors = ui
    _page(page, app)
    page.once("dialog", lambda d: d.accept("Late set"))
    page.click("#look-save")
    page.wait_for_selector("#look-tiles [data-look=late_set]")
    assert _presets(root)["late_set"]["name"] == "Late set"
    menu = "#look-tiles [data-look=late_set] .look-more"
    page.click(menu)
    page.once("dialog", lambda d: d.accept("Encore"))
    page.click("#look-menu [data-act=rename]")
    assert _wait(page, lambda: _presets(root)["late_set"]["name"] == "Encore")
    page.wait_for_selector("#look-tiles [data-look=late_set] .look-name:has-text('Encore')")
    page.click(menu)
    page.once("dialog", lambda d: d.accept("encore_scene"))
    page.click("#look-menu [data-act=scene]")
    assert _wait(page, lambda: (root / "scenes" / "encore_scene.yaml").exists())
    page.click(menu)
    page.click("#look-menu [data-act=setlist]")
    sl = next((root / "setlists").glob("*.yaml"))
    songs = lambda: yaml.safe_load(sl.read_text(encoding="utf-8"))["songs"]  # noqa: E731
    assert _wait(page, lambda: any(s.get("preset") == "late_set" for s in songs()))
    app.ride_play({"move": "swim", "colour": "colour_fade", "palette": "ice"})  # something else playing now
    page.click(menu)
    page.click("#look-menu [data-act=update]")
    assert _wait(page, lambda: _presets(root)["late_set"]["pick"].get("palette") == "ice")
    page.click(menu)
    page.once("dialog", lambda d: d.accept())
    page.click("#look-menu [data-act=delete]")
    # used by the setlist now: refused (the server says 400). Check the refusal itself, not the toast, which a slow
    # runner can miss between redraws
    assert _wait(page, lambda: any("400" in e for e in errors))
    page.wait_for_timeout(300)
    assert "late_set" in _presets(root)
    errors.clear()  # the refused delete logs a 400
    assert not errors


def test_menu_stays_on_screen_near_the_bottom(ui):
    page, app, root, errors = ui
    page.set_viewport_size({"width": 1280, "height": 900})
    _page(page, app)
    # the tile at the very bottom of the window (queried fresh: the tiles redraw with the live state)
    page.evaluate("""() => { const t = document.querySelector('#look-tiles [data-look=band_groove]');
      t.scrollIntoView({ block: 'end' }); window.scrollBy(0, t.getBoundingClientRect().bottom - innerHeight + 4); }""")
    page.click("#look-tiles [data-look=band_groove] .look-more")
    box = page.locator("#look-menu").bounding_box()
    assert box["y"] >= 0 and box["y"] + box["height"] <= 900  # flipped up: every item reachable
    page.click("#look-menu [data-act=update]")
    assert not errors


def test_moments(ui):
    page, app, root, errors = ui
    _page(page, app)
    page.wait_for_selector("#look-moments [data-moment=walk_on]")
    for m in ("walk_on", "walk_off", "between"):
        assert page.inner_text(f"#look-moments [data-moment={m}] .look-sub").strip()
    page.click("#look-moments [data-edit=between]")
    page.wait_for_function("document.querySelector('#ap-settings').open")
    page.wait_for_selector("#bt-look", state="visible")
    before = len(app.autopilot.decisions)
    page.click("#look-moments [data-moment=walk_on] .look-hit")
    assert _wait(page, lambda: len(app.autopilot.decisions) > before)
    assert not errors


@pytest.mark.parametrize("width", [1200, 1600, 390])
def test_card_fits(ui, width):
    page, app, root, errors = ui
    page.set_viewport_size({"width": width, "height": 900})
    _page(page, app)
    _held(page, app)
    sw, cw = page.eval_on_selector("#looks", "e => [e.scrollWidth, e.clientWidth]")
    assert sw <= cw + 1, (width, sw, cw)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors
