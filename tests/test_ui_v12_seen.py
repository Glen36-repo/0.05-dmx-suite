# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v12 item 6 in the browser: the MIDI page's Seen list - rows grouped and colour-coded, Tag (name / role / map),
Clear, a new group with a rule, Set group, gig lock; the group colour on the Drum page."""

import mido
from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures


def _note(app, n, ch=10, vel=100, port="TD-25"):
    app.router.handle_mido(mido.Message("note_on", channel=ch - 1, note=n, velocity=vel), port)


def _wait(page, check, n=400):
    for _ in range(n):
        if check():
            return True
        page.wait_for_timeout(25)
    return check()


def test_seen_list_tag_clear_groups(ui):
    page, app, root, errors = ui
    go(page, "midi")
    page.evaluate("document.querySelector(\'#seen-more\').open = true")  # v15: the Seen list folds under the inputs
    _note(app, 99)
    _note(app, 36)
    row = "#seen-list [data-row='TD-25|note|10|99']"
    page.wait_for_selector(row)
    assert "unmapped" in page.inner_text(row)
    # Tag it: a name, a role and an action in one step
    page.click(f"{row} [data-tag]")
    page.fill("#seen-tag-name", "Cowbell")
    page.select_option("#seen-tag-role", "tap")
    page.select_option("#seen-tag-map", "tap_tempo")
    page.click("#seen-tag-save")
    assert _wait(page, lambda: (app.seen.doc["tags"].get("TD-25|note|10|99") or {}).get("name") == "Cowbell")
    _note(app, 99)
    page.wait_for_function("document.querySelector(\"#seen-list [data-row='TD-25|note|10|99']\")"
                           "?.textContent.includes('Cowbell')")
    # a new group with a rule: every TD-25 message lands in it, in its colour
    page.click("#seen-new-group")
    page.fill("#seen-group-name", "Drums")
    page.fill("#seen-group-rules", "device=TD-25")
    page.click("#seen-group-save")
    page.wait_for_selector("#seen-list [data-group=drums] [data-row='TD-25|note|10|36']")
    # Clear a row: gone from the list, the mapping stays, and it comes back on the next hit
    page.click("#seen-list [data-clear='TD-25|note|10|36']")
    page.wait_for_selector("#seen-list [data-row='TD-25|note|10|36']", state="detached")
    _note(app, 36)
    page.wait_for_selector("#seen-list [data-row='TD-25|note|10|36']")
    # the group colour on the Drum page's notes heard
    go(page, "drum")
    page.wait_for_function("[...document.querySelectorAll('#drum-heard li')]"
                           ".some(li => li.getAttribute('style')?.includes('inset 4px'))")
    assert not errors


def test_seen_list_under_gig_lock(ui):
    page, app, root, errors = ui
    go(page, "midi")
    page.evaluate("document.querySelector(\'#seen-more\').open = true")  # v15: the Seen list folds under the inputs
    _note(app, 70)
    page.wait_for_selector("#seen-list [data-row='TD-25|note|10|70']")
    app.set_gig_lock(True)
    _note(app, 71)
    page.wait_for_selector("#seen-list [data-row='TD-25|note|10|71']")  # still counting
    page.wait_for_selector("#seen-locked:not(.hidden)")
    assert page.is_disabled("#seen-clear-all") and page.is_disabled("#seen-list [data-tag='TD-25|note|10|71']")
    app.set_gig_lock(False)
    assert not errors


def test_monitor_rows_have_every_column(ui):
    page, app, root, errors = ui
    go(page, "midi")
    page.evaluate("document.querySelector(\'#seen-more\').open = true")  # v15: the Seen list folds under the inputs
    _note(app, 38)
    page.wait_for_selector("#monitor tr")
    cells = page.eval_on_selector("#monitor tr", "tr => [...tr.cells].map(c => c.textContent)")
    assert len(cells) == 8 and cells[1] == "TD-25" and cells[2] == "10" and cells[4] == "38", cells
    assert not errors
