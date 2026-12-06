# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v26 Part A2 (#90): whether the first-run wizard is offered comes from the app (its settings and the open show), not
the browser: a set-up show never gets it uninvited, a new (starter) or empty show does, and Close (don't show again)
is kept in the app settings across restarts."""

from __future__ import annotations

import json

import pytest
from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures
from test_web import call, running  # noqa: F401 - pytest fixture

from dmx_suite import settings


def _settings(url):
    st, r = call(url + "/api/settings")
    assert st == 200
    return r


def test_starter_copy_is_offered_the_wizard_a_set_up_show_is_not(running):
    app, url, root = running
    r = _settings(url)
    assert r["first_run"] and not r["show_set_up"] and r["offer_wizard"]  # an untouched copy of the starter show
    app.store.remove_fixture("bar_4")  # someone's own show now
    app.reload()
    r = _settings(url)
    assert r["first_run"] and r["show_set_up"] and not r["offer_wizard"]


def test_a_show_with_no_outputs_is_offered_the_wizard(running):
    app, url, root = running
    app.store.remove_fixture("bar_4")
    for name in app.store.names("rig"):
        rig = app.store.read("rig", name)
        rig["outputs"] = []
        app.store.put("rig", name, rig)
    app.reload()
    assert _settings(url)["offer_wizard"]


def test_changed_outputs_count_as_set_up(running):
    app, url, root = running
    for name in app.store.names("rig"):
        rig = app.store.read("rig", name)
        rig["outputs"] = [{"driver": "log", "universe": 0}]
        app.store.put("rig", name, rig)
    app.reload()
    assert not _settings(url)["offer_wizard"]


def test_closing_is_kept_in_the_app_settings_across_restarts(running):
    app, url, root = running
    st, _ = call(url + "/api/settings", "POST", {"wizard": "skipped"})
    assert st == 200
    saved = json.loads(settings.path().read_text(encoding="utf-8"))  # on disk: what a restarted app reads
    assert saved["wizard"] == "skipped"
    assert not settings.first_run() and not _settings(url)["offer_wizard"]


@pytest.mark.first_run
def test_fresh_browser_on_a_set_up_show_gets_no_wizard(ui, browser):
    page, app, root, _ = ui
    page.wait_for_function("document.querySelector('#wizard').open")  # the untouched starter copy: offered
    app.store.remove_fixture("bar_4")
    app.reload()
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})  # a new browser: no storage at all
    try:
        p2 = ctx.new_page()
        p2.goto(page.url)
        p2.wait_for_selector("body.ready", timeout=10000)
        p2.wait_for_timeout(1500)  # the wizard is offered 0.8 s after the page is up
        assert not p2.evaluate("document.querySelector('#wizard').open")
        go(p2, "setup")
        p2.click("#wizard-open")  # still opens on demand
        p2.wait_for_function("document.querySelector('#wizard').textContent.includes('How do your lights connect?')")
        p2.click("#wizard button.link")  # Close (don't show again)
        p2.wait_for_function("!document.querySelector('#wizard').open")
    finally:
        ctx.close()
    assert settings.load()["wizard"] == "skipped"
