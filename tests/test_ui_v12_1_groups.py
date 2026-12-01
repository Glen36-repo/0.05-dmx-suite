# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v12.1 item 3: every part of MIDI Seen grouping on the MIDI page with simulated input - create, rename, recolour,
delete, Set group on one row and several, auto-group rules (device / channel / note range, most specific wins,
unmatched -> Unknown), a drum role's sub-group, collapsible headers, Clear group, hide, colours on the Drum page,
MIDI monitor, kit and MIDI-map list, gig lock - checked in the page and in midi_seen.yaml, then after a restart."""

import mido
import yaml
from test_ui import TOKEN, browser, go, ui  # noqa: F401 - pytest fixtures

from dmx_suite.app import App
from dmx_suite.output import LogDriver
from dmx_suite.showfiles import load_show
from dmx_suite.web.server import WebServer

_STYLED = "[...document.querySelectorAll('%s')].some(e => (e.getAttribute('style') || '').includes('%s'))"


def _note(app, n, ch=10, port="TD-25"):
    app.router.handle_mido(mido.Message("note_on", channel=ch - 1, note=n, velocity=100), port)


def _pc(app, n, ch=1, port="FCB1010"):
    app.router.handle_mido(mido.Message("program_change", channel=ch - 1, program=n), port)


def _doc(root):
    p = root / "midi_seen.yaml"
    return yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else {}


def _wait(page, check, n=400):
    for _ in range(n):
        if check():
            return True
        page.wait_for_timeout(25)
    return check()


def _new_group(page, name, rules="", colour=None):
    page.click("#seen-new-group")
    page.fill("#seen-group-name", name)
    if rules:
        page.fill("#seen-group-rules", rules)
    if colour:
        page.eval_on_selector("#seen-group-colour", "(e, c) => { e.value = c; }", colour)
    page.click("#seen-group-save")
    page.wait_for_selector("#seen-group-name", state="detached")  # saved: the editor closes


def _row_group(page, rid):
    return page.eval_on_selector(f"#seen-list [data-row='{rid}']", "e => e.closest('[data-group]').dataset.group")


def test_every_grouping_step_and_a_restart(ui, tmp_path):
    page, app, root, errors = ui
    go(page, "midi")
    page.evaluate("document.querySelector(\'#seen-more\').open = true")  # v15: the Seen list folds under the inputs
    for n in (36, 38, 45):
        _note(app, n)
    _pc(app, 3)
    _pc(app, 4)
    _note(app, 60, ch=5, port="Keys")
    page.wait_for_selector("#seen-list [data-row='Keys|note|5|60']")

    # create with a device rule and a colour
    _new_group(page, "Drums", "device=TD-25", "#2f7bff")
    page.wait_for_selector("#seen-list [data-group=drums] [data-row='TD-25|note|10|38']")
    assert _doc(root)["groups"]["drums"] == {"name": "Drums", "colour": "#2f7bff", "rules": [{"device": "TD-25"}], "mute": False}
    # a channel + type rule, and a note-range rule that beats the broader device rule (most specific wins)
    _new_group(page, "FCB", "channel=1 type=program_change")
    _new_group(page, "Toms", "device=TD-25 low=41 high=50")
    assert _wait(page, lambda: _row_group(page, "TD-25|note|10|45") == "toms")
    assert _row_group(page, "TD-25|note|10|38") == "drums" and _row_group(page, "FCB1010|program_change|1|3") == "fcb"
    assert _row_group(page, "Keys|note|5|60") == "unknown"  # unmatched
    # a second group with the same name gets its own id (never takes over the first)
    _new_group(page, "Drums", "channel=16")
    assert _wait(page, lambda: "drums_2" in _doc(root).get("groups", {}))
    assert _doc(root)["groups"]["drums"]["rules"] == [{"device": "TD-25"}]
    # a bad rule says why and keeps the editor open
    page.click("#seen-new-group")
    page.fill("#seen-group-name", "Bad")
    page.fill("#seen-group-rules", "channel=x")
    page.click("#seen-group-save")
    page.wait_for_selector("#toast.err")
    assert page.is_visible("#seen-group-name")
    page.click(".seen-group-edit button:has-text('Cancel')")

    # rename + recolour
    page.click("#seen-list [data-edit-group=drums]")
    page.fill("#seen-group-name", "Kit")
    page.eval_on_selector("#seen-group-colour", "e => { e.value = '#ff0000'; }")
    page.click("#seen-group-save")
    assert _wait(page, lambda: _doc(root)["groups"]["drums"]["name"] == "Kit")
    assert _doc(root)["groups"]["drums"]["colour"] == "#ff0000"
    page.wait_for_function("document.querySelector('#seen-list [data-group=drums] .seen-group-head b').textContent === 'Kit'")

    # Set group: one row, then several at once
    page.check("#seen-list [data-row='Keys|note|5|60'] .seen-pick")
    page.select_option("#seen-to-group", "fcb")
    page.click("#seen-set-group")
    assert _wait(page, lambda: _doc(root).get("rows", {}).get("Keys|note|5|60") == "fcb")
    page.wait_for_selector("#seen-list [data-group=fcb] [data-row='Keys|note|5|60']")
    page.check("#seen-list [data-row='FCB1010|program_change|1|3'] .seen-pick")
    page.check("#seen-list [data-row='FCB1010|program_change|1|4'] .seen-pick")
    page.select_option("#seen-to-group", "drums")
    page.click("#seen-set-group")
    assert _wait(page, lambda: _doc(root).get("rows", {}).get("FCB1010|program_change|1|4") == "drums")
    assert _doc(root)["rows"]["FCB1010|program_change|1|3"] == "drums"

    # tagging a drum role puts the row in its sub-group
    page.click("#seen-list [data-tag='TD-25|note|10|36']")
    page.fill("#seen-tag-name", "Kick")
    page.select_option("#seen-tag-role", "kick")
    page.click("#seen-tag-save")
    page.wait_for_selector("#seen-list [data-group=kick] [data-row='TD-25|note|10|36']")
    assert _doc(root)["groups"]["kick"]["name"] == "Kick"

    # collapsible header (rows hidden, header with its count stays), then open again
    page.click("#seen-list [data-fold=drums]")
    page.wait_for_selector("#seen-list [data-row='TD-25|note|10|38']", state="detached")
    assert "3 ·" in page.inner_text("#seen-list [data-group=drums] .seen-group-head")
    page.click("#seen-list [data-fold=drums]")
    page.wait_for_selector("#seen-list [data-row='TD-25|note|10|38']")
    # hide (mute) toggle saved in the group
    page.click("#seen-list [data-mute=toms]")
    assert _wait(page, lambda: _doc(root)["groups"]["toms"]["mute"] is True)
    page.wait_for_selector("#seen-list [data-row='TD-25|note|10|45']", state="detached")
    page.click("#seen-list [data-mute=toms]")
    page.wait_for_selector("#seen-list [data-row='TD-25|note|10|45']")
    # Clear group: rows only (the group, its rules and tags stay)
    page.click("#seen-list [data-clear-group=toms]")
    page.wait_for_selector("#seen-list [data-row='TD-25|note|10|45']", state="detached")
    assert "toms" in _doc(root)["groups"]

    # colours: MIDI monitor, MIDI-map list, Drum page notes heard, kit rows
    _note(app, 38)
    page.wait_for_function(_STYLED % ("#monitor td", "#ff0000"))
    assert app.input_colours()  # the TD-25 inputs heard have their group's colour
    go(page, "drum")
    page.wait_for_function(_STYLED % ("#drum-heard li", "inset"))
    page.wait_for_function(_STYLED % ("#kit-rows tr", "inset"))
    go(page, "midi")
    page.evaluate("document.querySelector(\'#seen-more\').open = true")  # v15: the Seen list folds under the inputs

    # delete: the list redraws (v12 stuck here), rows go back to their rules
    page.on("dialog", lambda d: d.accept())
    page.click("#seen-list [data-edit-group=fcb]")
    page.click("#seen-list [data-delete-group=fcb]")
    page.wait_for_selector("#seen-list [data-group=fcb]", state="detached")
    assert "fcb" not in _doc(root)["groups"] and "Keys|note|5|60" not in _doc(root).get("rows", {})
    assert _row_group(page, "Keys|note|5|60") == "unknown"

    # gig lock: edits refused with a message, the list keeps counting
    app.set_gig_lock(True)
    page.wait_for_selector("#seen-locked:not(.hidden)")
    assert page.is_disabled("#seen-new-group") and page.is_disabled("#seen-list [data-edit-group=drums]")
    import pytest

    with pytest.raises(Exception, match="gig lock"):
        app.save_midi_group("x", "X")
    app.set_gig_lock(False)

    # restart: a fresh app on the same show has every group, colour, rule, row choice and tag
    app.seen.save(force=True)
    app2 = App(load_show(root), [LogDriver()])
    web2 = WebServer(app2, "127.0.0.1", 0, token=TOKEN)
    web2.start()
    try:
        doc = app2.seen.doc
        assert doc["groups"]["drums"]["name"] == "Kit" and doc["groups"]["drums"]["colour"] == "#ff0000"
        assert doc["groups"]["toms"]["rules"] == [{"device": "TD-25", "low": 41, "high": 50}]
        assert doc["rows"]["FCB1010|program_change|1|4"] == "drums" and doc["tags"]["TD-25|note|10|36"]["role"] == "kick"
        for n in (38, 45):
            _note(app2, n)
        page.goto(f"http://127.0.0.1:{web2.port}/?t={TOKEN}")
        page.wait_for_selector("body.ready")
        go(page, "midi")
        page.evaluate("document.querySelector(\'#seen-more\').open = true")  # v15: the Seen list folds under the inputs
        page.wait_for_selector("#seen-list [data-group=toms] [data-row='TD-25|note|10|45']")
        page.wait_for_selector("#seen-list [data-group=drums] [data-row='TD-25|note|10|38']")
    finally:
        web2.stop()
    assert not [e for e in errors if "409" not in e and "403" not in e]
    errors.clear()
