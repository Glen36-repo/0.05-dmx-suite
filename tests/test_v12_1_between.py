# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v12.1 item 5: Between songs on / off is one switch right of the energy bar on the Autopilot page only; it flips
autopilot_status between_on, is saved in the rig (survives a restart), works under gig lock and from MIDI."""

import mido
import yaml
from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures

from dmx_suite.app import App
from dmx_suite.midi.map import Mapping
from dmx_suite.output import LogDriver
from dmx_suite.showfiles import load_show


def _rig(app, root):
    return yaml.safe_load((root / "rigs" / f"{app.names[0]}.yaml").read_text(encoding="utf-8"))["autopilot"]["between"]


def _wait(page, check, n=200):
    for _ in range(n):
        if check():
            return True
        page.wait_for_timeout(25)
    return check()


def test_switch_by_the_energy_bar_only_on_the_autopilot_page(ui):
    page, app, root, errors = ui
    assert page.query_selector_all("#ap-between-on") and len(page.query_selector_all("[role=switch]#ap-between-on")) == 1
    assert page.eval_on_selector("#ap-between-on", "e => e.closest('section').id") == "page-autopilot"
    assert page.query_selector("#bt-on") is None  # the old tick box is gone
    go(page, "autopilot")
    e = page.locator(".energy").bounding_box()
    s = page.locator("#ap-between-on").bounding_box()
    assert s["x"] >= e["x"] + e["width"] and abs((s["y"] + s["height"] / 2) - (e["y"] + e["height"] / 2)) < 20
    for other in ("live", "drum", "masters"):
        go(page, other)
        assert not page.is_visible("#ap-between-on")


def test_toggle_saves_survives_restart_and_works_under_gig_lock(ui):
    page, app, root, errors = ui
    go(page, "autopilot")
    page.wait_for_selector("#ap-between-on.on")  # on by default (lit)
    page.click("#ap-between-on")
    assert _wait(page, lambda: app.autopilot.status(app.engine.clock())["between_on"] is False)
    assert _rig(app, root)["on"] is False
    page.wait_for_selector("#ap-between-on:not(.on)")
    assert page.get_attribute("#ap-between-on", "aria-checked") == "false"
    app.set_gig_lock(True)
    page.click("#ap-between-on")  # a performance control: works under gig lock
    assert _wait(page, lambda: app.autopilot.status(app.engine.clock())["between_on"] is True)
    assert _rig(app, root)["on"] is True
    app.set_gig_lock(False)
    app2 = App(load_show(root), [LogDriver()])  # restart
    assert app2.autopilot.status(app2.engine.clock())["between_on"] is True
    assert not errors


def test_midi_between_toggle(ui):
    page, app, root, errors = ui
    app.router.map.add(Mapping("note", 10, 90, "between_toggle", {}))
    before = app.autopilot.cfg["between"]["on"]
    app.set_gig_lock(True)
    app.router.handle_mido(mido.Message("note_on", channel=9, note=90, velocity=100), "TD-25")
    assert app.autopilot.cfg["between"]["on"] is (not before)
    app.set_gig_lock(False)
    assert "between_toggle" in app.catalogue()["actions"]
