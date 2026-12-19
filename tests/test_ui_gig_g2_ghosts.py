# ruff: noqa: F811 - pytest fixtures imported from test_ui are used as arguments
"""Gig fixes 19/12/2026 G2 UI: what last reset the between-songs gap timer (Autopilot page), a possible ghost pad
flagged amber on the Drum page with Ignore for between songs, and amber on its MIDI page tile."""

from test_ui import browser, go, ui  # noqa: F401,F811 - pytest fixtures

GHOST = {"input": "snare", "name": "Snare", "hits": 9, "since_s": 14.0, "velocity": 12}


def _wait(page, check, n=400):
    for _ in range(n):
        if check():
            return True
        page.wait_for_timeout(25)
    return check()


def _fake(app, ghosts):
    real = app.autopilot._between_detail

    def detail(now):
        d = real(now)
        d.update({"state": "between", "ghosts": list(ghosts),
                  "last_activity": {"input": "snare", "name": "Snare", "velocity": 12, "t": now - 3, "ago_s": 3.0}})
        return d
    app.autopilot._between_detail = detail


def test_drum_page_flags_a_ghost_pad_and_ignores_it(ui):
    page, app, root, _ = ui
    _fake(app, [GHOST])
    go(page, "drum")
    page.wait_for_selector("#drum-ghosts:not(.hidden)")
    page.wait_for_selector("#drum-tests [data-hit=snare].maybe-ghost")
    assert "Snare" in page.text_content("#drum-ghosts")
    page.click("#drum-ghosts button")
    assert _wait(page, lambda: "snare" in (app.autopilot.cfg["between"].get("ignore") or []))
    _fake(app, [])
    page.wait_for_selector("#drum-ghosts.hidden", state="attached")
    page.wait_for_selector("#drum-tests [data-hit=snare]:not(.maybe-ghost)")


def test_autopilot_shows_what_reset_the_gap_timer(ui):
    page, app, root, _ = ui
    _fake(app, [GHOST])
    app.autopilot.set_on(True, app.engine.clock())
    go(page, "autopilot")
    page.wait_for_selector("#ap-between-reset:not(.hidden)")
    page.wait_for_function("document.querySelector('#ap-between-reset').textContent.includes('Gap timer reset by Snare, vel 12')")
    assert "ghost" in page.text_content("#ap-between-reset")
    page.wait_for_selector("#bt-act-floor", state="attached")
    assert page.input_value("#bt-act-floor") == "20"


def test_midi_tile_goes_amber(ui):
    page, app, root, _ = ui
    _fake(app, [GHOST])
    go(page, "midi")
    page.wait_for_selector('#inputs .tile[data-input="snare"].maybe-ghost')
