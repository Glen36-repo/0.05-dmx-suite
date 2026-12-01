# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v12.1 item 6 in the browser: the HAZE button (yellow when active, Auto countdown matching now_playing, the pulse's
on-time during a pulse, tap toggles, long-press menu with presets, Less / More and Open Haze tab) and Perform ›
Haze (presets, Less / More, modified mark, settings save at once, old haze controls gone from Live / Autopilot)."""

import yaml
from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures

from dmx_suite.haze import HazeMode


def _wait(page, check, n=200):
    for _ in range(n):
        if check():
            return True
        page.wait_for_timeout(25)
    return check()


def _secs(text):
    m, s = text.replace("ON ", "").split(":")
    return int(m) * 60 + int(s)


def test_haze_button_states_tap_and_menu(ui):
    page, app, root, errors = ui
    b = "#haze-btn"
    page.wait_for_selector(b)
    assert page.inner_text("#haze-btn-state") == "OFF" and "on" not in page.get_attribute(b, "class")
    page.click(b)  # tap: on in the default mode (the shipped rig: Auto)
    assert _wait(page, lambda: app.engine.haze.mode != HazeMode.OFF)
    page.wait_for_selector("#haze-btn.on")
    bg = page.eval_on_selector(b, "e => getComputedStyle(e).backgroundColor")
    assert bg == "rgb(255, 210, 58)"  # yellow
    if app.engine.haze.mode == HazeMode.PULSE:
        page.wait_for_function("document.querySelector('#haze-btn-state').textContent.startsWith('ON')")  # first pulse
        app.engine.haze._pulse_start = None  # end it: the box shows the countdown to the next
        page.wait_for_function("/^\\d+:\\d\\d$/.test(document.querySelector('#haze-btn-state').textContent)")
        shown = _secs(page.inner_text("#haze-btn-state"))
        assert abs(shown - app.snapshot()["haze"]["next_pulse_s"]) <= 1.5
    # long-press: the quick menu with the presets, Less / More and Open Haze tab
    box = page.locator(b).bounding_box()
    page.mouse.move(box["x"] + 10, box["y"] + 10)
    page.mouse.down()
    page.wait_for_timeout(650)
    page.mouse.up()
    page.wait_for_selector("#haze-menu:not(.hidden) [data-hz-menu-preset=Heavy]")
    assert page.is_visible("#haze-menu [data-hz-menu=less]") and page.is_visible("#haze-menu [data-hz-menu=more]")
    page.click("#haze-menu [data-hz-menu-preset=Heavy]")
    assert _wait(page, lambda: app.engine.haze.preset == "Heavy")
    page.click("#haze-menu [data-hz-menu=more]")
    assert _wait(page, lambda: app.engine.haze.modified)
    page.click("#haze-menu [data-hz-menu=open]")
    page.wait_for_selector("#page-haze.on")
    page.wait_for_selector("#hz-modified")
    # right-click opens it too; tap turns haze off
    page.click(b, button="right")
    page.wait_for_selector("#haze-menu:not(.hidden)")
    page.keyboard.press("Escape")
    page.click(b)
    assert _wait(page, lambda: app.engine.haze.mode == HazeMode.OFF)
    page.wait_for_selector("#haze-btn:not(.on)")
    assert not errors


def test_manual_shows_the_level_and_pulse_shows_on_time(ui):
    page, app, root, errors = ui
    app.engine.haze_mode("manual")
    page.wait_for_function("document.querySelector('#haze-btn-state').textContent.endsWith('%')")
    app.engine.haze_mode("pulse")
    page.wait_for_function("document.querySelector('#haze-btn-state').textContent.startsWith('ON')")
    assert not errors


def test_haze_tab_presets_settings_and_one_place(ui):
    page, app, root, errors = ui
    # the old haze controls are gone from Live and Autopilot (one place only)
    assert page.query_selector("#page-live [data-haze], #page-live #boost, #hz-save") is None
    assert page.query_selector("#page-autopilot [data-haze], #ride-boost") is None
    go(page, "haze")
    page.wait_for_selector("#hz-presets [data-hz-preset=Light]")
    page.click("#hz-modes [data-hz-mode=pulse]")
    assert _wait(page, lambda: app.engine.haze.mode == HazeMode.PULSE)
    page.click("#hz-presets [data-hz-preset='Small pub']")
    assert _wait(page, lambda: app.engine.haze.preset == "Small pub" and app.engine.haze.mode == HazeMode.PULSE)
    page.wait_for_selector("#hz-presets [data-hz-preset='Small pub'].sel")
    page.click("#hz-less")
    page.wait_for_selector("#hz-modified")
    # a setting saves at once (backed up), and the status panel reads the controller
    page.fill("#hz-tab [data-hz=variation_pct]", "25")
    page.dispatch_event("#hz-tab [data-hz=variation_pct]", "change")
    rig = root / "rigs" / f"{app.names[0]}.yaml"
    assert _wait(page, lambda: (yaml.safe_load(rig.read_text(encoding="utf-8")).get("haze") or {}).get("variation_pct") == 25)
    page.check("#hz-tab [data-hz=pause_between]")
    assert _wait(page, lambda: yaml.safe_load(rig.read_text(encoding="utf-8"))["haze"].get("pause_between") is True)
    assert "this session" in page.inner_text("#hz-status")
    # every setting has its one-line hint
    fields = page.eval_on_selector_all("#hz-tab .hz-field", "fs => fs.map(f => !!f.querySelector('.hz-hint[title]'))")
    assert fields and all(fields)
    # Save current as... (a new preset, in use)
    page.once("dialog", lambda d: d.accept("Back bar"))
    page.click("#hz-save-as")
    assert _wait(page, lambda: app.engine.haze.preset == "Back bar")
    assert "Back bar" in [p["name"] for p in yaml.safe_load(rig.read_text(encoding="utf-8"))["haze"]["presets"]]
    # gig lock: presets / Less / More still work, settings are refused
    app.set_gig_lock(True)
    page.click("#hz-presets [data-hz-preset=Heavy]")
    assert _wait(page, lambda: app.engine.haze.preset == "Heavy")
    page.fill("#hz-tab [data-hz=variation_pct]", "30")
    page.dispatch_event("#hz-tab [data-hz=variation_pct]", "change")
    page.wait_for_selector("#toast.err")
    app.set_gig_lock(False)
    errors.clear()  # the refused save logs a 423 in the console
