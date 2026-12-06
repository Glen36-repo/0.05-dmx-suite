# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v26 Part A1 (#85): raw (unnamed) MIDI map entries show on the MIDI page as their own rows and can be converted
to an input, edited or deleted there (and by Claude); the shipped show carries none of the legacy ch 10 flashes."""

from __future__ import annotations

import asyncio
import shutil

import pytest
import yaml
from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures
from test_web import CLAUDE, SHOWS, call, running  # noqa: F401 - pytest fixture

from dmx_suite.claude_tools import DmxTools
from dmx_suite.store import ShowStore, StoreError

LEGACY = [{"type": "note", "channel": 10, "number": n, "action": "flash", "fixtures": ["bar_1", "bar_4"]}
          for n in (38, 40, 42)]


def _with_raw(s: ShowStore, entries=LEGACY) -> None:
    mp = s.read("midi", "default")
    mp["mappings"] += [dict(e) for e in entries]
    s.put("midi", "default", mp)


@pytest.fixture
def store(tmp_path):
    root = tmp_path / "shows"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups", ".state.json", ".giglock"))
    s = ShowStore(root)
    _with_raw(s)
    return s


def test_shipped_show_and_starters_have_no_legacy_raw_flashes():
    mp = yaml.safe_load((SHOWS / "midi" / "default.yaml").read_text(encoding="utf-8"))
    assert not [m for m in mp["mappings"] if "input" not in m], "the shipped MIDI map names inputs only"
    from dmx_suite import starters

    src = (starters.__file__ and open(starters.__file__, encoding="utf-8").read())
    assert "channel" not in src and "number" not in src  # the starter show writes no raw MIDI


def test_delete_and_edit_a_raw_flash(store):
    bid, done = store.edit_raw_mapping("default", "fixtures", {"type": "note", "channel": 10, "number": 42}, "bars, kick")
    assert bid and "note ch10 #42" in done
    raw = {m["number"]: m for m in store.raw_mappings("default")}
    assert raw[42]["fixtures"] == ["bars", "kick"]
    store.edit_raw_mapping("default", "delete", {"type": "note", "channel": 10, "number": 42})
    assert 42 not in {m["number"] for m in store.raw_mappings("default")}
    store.undo()
    assert 42 in {m["number"] for m in store.raw_mappings("default")}
    with pytest.raises(StoreError, match="no raw mapping note ch10 #99"):
        store.edit_raw_mapping("default", "delete", {"type": "note", "channel": 10, "number": 99})
    with pytest.raises(StoreError, match="needs fixtures"):
        store.edit_raw_mapping("default", "fixtures", {"type": "note", "channel": 10, "number": 38}, "")


def test_convert_refuses_a_duplicate_of_a_named_flash(store):
    """note 40 ch 10 is the Snare rim input, which already flashes the bars: converting would replace that flash."""
    with pytest.raises(StoreError, match="already does flash; delete this raw mapping instead"):
        store.edit_raw_mapping("default", "convert", {"type": "note", "channel": 10, "number": 40})


def test_convert_makes_a_new_input_or_uses_the_one_already_there(store):
    _with_raw(store, [{"type": "note", "channel": 10, "number": 70, "action": "flash", "fixtures": ["washes"]},
                      {"type": "note", "channel": 10, "number": 36, "action": "blackout_toggle"}])
    _, done = store.edit_raw_mapping("default", "convert", {"type": "note", "channel": 10, "number": 70})
    iid = done.rsplit(" ", 1)[1]
    maps = store.read("midi", "default")["mappings"]
    assert {"input": iid, "action": "flash", "fixtures": ["washes"]} in maps
    assert 70 not in {m["number"] for m in store.raw_mappings("default")}
    ins = yaml.safe_load(store.read_text("inputs"))
    made = [d for dev in ins["devices"].values() for k, d in (dev.get("inputs") or {}).items() if k == iid]
    assert made and made[0]["notes"] == [70]
    before = store.read_text("inputs")
    _, done = store.edit_raw_mapping("default", "convert", {"type": "note", "channel": 10, "number": 36})
    assert store.read_text("inputs") == before  # the Kick input is already note 36: it is named, nothing new
    assert {"input": "kick", "action": "blackout_toggle"} in store.read("midi", "default")["mappings"]


def test_api_lists_raw_rows_flags_duplicates_and_converts(running):
    app, url, root = running
    _with_raw(app.store)
    app.reload()
    st, r = call(url + "/api/inputs")
    assert st == 200
    rows = {x["key"]["number"]: x for x in r["raw"]}
    assert set(rows) == {38, 40, 42}
    assert rows[40]["where"] == "note ch10 #40" and rows[40]["also"]  # the Snare rim already flashes
    st, r = call(url + "/api/midi/raw", "POST", {"action": "delete", "key": rows[42]["key"]})
    assert st == 200 and "deleted raw mapping note ch10 #42" in r["done"]
    st, r = call(url + "/api/inputs")
    assert {x["key"]["number"] for x in r["raw"]} == {38, 40}
    st, r = call(url + "/api/midi/raw", "POST", {"action": "convert", "key": rows[40]["key"]})
    assert st == 400 and "delete this raw mapping instead" in r["error"]
    app.set_gig_lock(True) if hasattr(app, "set_gig_lock") else setattr(app, "gig_lock", True)
    st, r = call(url + "/api/midi/raw", "POST", {"action": "delete", "key": rows[38]["key"]})
    assert st >= 400


def test_mcp_raw_mapping_tools(running):
    pytest.importorskip("mcp")
    from dmx_suite.mcp_server import build_server

    app, url, root = running
    _with_raw(app.store)
    app.reload()
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    assert "note" in t.list_raw_mappings() and "also" in t.list_raw_mappings()
    out = t.edit_raw_mapping("fixtures", "note", 10, 38, fixtures=["washes"])
    assert "note ch10 #38: flash washes" in out
    names = {x.name for x in asyncio.run(build_server(t).list_tools())}
    assert {"list_raw_mappings", "edit_raw_mapping"} <= names


def test_midi_page_shows_raw_rows_and_deletes_one(ui):
    page, app, root, _ = ui
    _with_raw(app.store)
    app.reload()
    go(page, "midi")
    page.wait_for_selector("[data-raw-maps] tr[data-raw]")
    rows = page.locator("[data-raw-maps] tr[data-raw]")
    assert rows.count() == 3
    assert "also flashed by" in page.inner_text("[data-raw-maps]")
    page.on("dialog", lambda d: d.accept())
    page.locator("[data-raw-maps] tr", has_text="42").locator("[data-raw-delete]").click()
    page.wait_for_function("document.querySelectorAll('[data-raw-maps] tr[data-raw]').length === 2")
    assert 42 not in {m["number"] for m in app.store.raw_mappings("default")}
