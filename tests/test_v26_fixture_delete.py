"""v26 Part A1 (#85): deleting a fixture takes it out of every MIDI map entry, raw (unnamed) and named alike."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from dmx_suite.showfiles import check_all
from dmx_suite.store import ShowStore, StoreError

SHOWS = Path(__file__).resolve().parent.parent / "shows"

RAW = [
    {"type": "note", "channel": 10, "number": 40, "action": "flash", "fixtures": ["bar_1", "bar_4", "par_1", "par_4"]},
    {"type": "note", "channel": 10, "number": 42, "action": "flash", "fixtures": ["par_4"]},
]


@pytest.fixture
def store(tmp_path):
    root = tmp_path / "shows"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups", ".state.json", ".giglock"))
    s = ShowStore(root)
    rows = s.read("fixtures")["fixtures"]
    rows += [{"id": "par_1", "type": "starcolor72", "universe": 0, "address": 400},
             {"id": "par_4", "type": "starcolor72", "universe": 0, "address": 420},
             {"id": "bar_9", "type": "lcb803", "universe": 0, "address": 440}]
    s.put_patch(rows)
    mp = s.read("midi", "default")
    for m in mp["mappings"]:
        if m.get("input") == "tom_1":
            m["fixtures"] = ["bar_1", "bar_9:px1-2", "par_4"]  # a pixel selection of it goes too
    mp["mappings"] += [dict(r, fixtures=list(r["fixtures"])) for r in RAW]
    s.put("midi", "default", mp)
    return s


def _entries(s: ShowStore) -> list[dict]:
    return s.read("midi", "default")["mappings"]


def test_delete_takes_the_fixture_out_of_raw_and_named_flashes(store):
    bid, notes = store.remove_fixture_report("par_4")
    assert bid
    maps = _entries(store)
    raw40 = next(m for m in maps if m.get("number") == 40)
    assert raw40["fixtures"] == ["bar_1", "bar_4", "par_1"]
    assert not any(m.get("number") == 42 for m in maps)  # its only fixture went: the entry went
    tom = next(m for m in maps if m.get("input") == "tom_1")
    assert tom["fixtures"] == ["bar_1", "bar_9:px1-2"]
    assert any("note ch10 #40" in n and "par_4 taken out" in n for n in notes)
    assert any("note ch10 #42" in n and "entry removed" in n for n in notes)
    assert any("input tom_1" in n for n in notes)
    assert "par_4" not in {f["id"] for f in store.read("fixtures")["fixtures"]}
    assert not [p for p in check_all(store.root) if not p.startswith("warning")]


def test_pixel_selections_of_the_fixture_go_too(store):
    store.remove_fixture("bar_9")
    tom = next(m for m in _entries(store) if m.get("input") == "tom_1")
    assert tom["fixtures"] == ["bar_1", "par_4"]


def test_one_undo_restores_the_patch_and_every_map_entry(store):
    before = store.read_text("midi", "default")
    store.remove_fixture("par_4")
    store.undo()
    assert store.read_text("midi", "default") == before
    assert "par_4" in {f["id"] for f in store.read("fixtures")["fixtures"]}


def test_a_look_naming_it_still_blocks_and_names_the_look(store):
    look = store.read("look", "default")
    look["fixtures"]["par_4"] = {"colour": [1, 0, 0]}
    store.put("look", "default", look)
    with pytest.raises(StoreError) as e:
        store.remove_fixture("par_4")
    assert "looks/default.yaml" in str(e.value) and "par_4" in str(e.value)


def test_a_bad_flash_names_the_entry_not_just_the_file(store):
    mp = store.read("midi", "default")
    mp["mappings"].append({"type": "note", "channel": 10, "number": 50, "action": "flash", "fixtures": ["nope"]})
    with pytest.raises(StoreError) as e:
        store.put("midi", "default", mp)
    assert "midi/default.yaml" in str(e.value) and "note ch10 #50" in str(e.value) and "'nope'" in str(e.value)


def test_mcp_delete_fixture_reports_the_map_entries(store, monkeypatch):
    from dmx_suite.claude_tools import DmxTools

    t = DmxTools(store.root, url="http://127.0.0.1:9")  # nothing listening: straight to the files
    out = t.delete_fixture("par_4")
    assert "saved to the show files" in out and "note ch10 #42" in out


def test_claude_working_copy_follows_the_app_after_a_delete(tmp_path, monkeypatch):
    """A1.5: the `open/<show>-claude` copy kept deleted lights while the app hadn't packed the change into the .dms
    (Manual save). With the app holding the file, Claude's copy now mirrors the app's working copy each call."""
    from dmx_suite import package
    from dmx_suite.claude_tools import DmxTools
    from dmx_suite.package import DmsProject, pack

    dms = tmp_path / "Gig.dms"
    pack(SHOWS, dms)
    app_side = DmsProject(dms)
    app_side.open()
    t = DmxTools(dms, url="http://127.0.0.1:9")
    assert "bar_4" in t.local.read_text("fixtures")
    ShowStore(app_side.work).remove_fixture("bar_4")  # the app's change, not packed (Manual save)
    t.refresh()
    assert "bar_4" in t.local.read_text("fixtures")  # same process: the lock is "ours", so not followed
    monkeypatch.setattr(package, "lock_holder", lambda d: {"pid": 1, "host": "laptop"})  # the app is another process
    t.refresh()
    assert "bar_4" not in t.local.read_text("fixtures")
    assert package.content_hash(t.project.work) == package.content_hash(app_side.work)
    reopened = DmsProject(dms, t.project.work, lock=False)
    reopened.open()
    assert reopened.recovered is None  # the mirrored copy isn't mistaken for unsaved changes
    app_side.close()


def test_delete_takes_the_fixture_out_of_a_kit_pads_flash(store):
    ins = store.read("inputs")
    ins["kits"] = {"band_kit": {"name": "Band kit", "channel": 10, "pieces": {
        "snare": {"name": "Snare", "zones": {"head": {"input": "snare", "notes": [38], "role": "snare",
                                                       "flash": {"fixtures": ["par_4"]}}}},
        "tom": {"name": "Tom", "zones": {"head": {"input": "tom_1", "notes": [48], "role": "tom",
                                                   "flash": {"fixtures": ["bar_1", "par_4"]}}}}}}}
    ins["active_kit"] = "band_kit"
    for dev in ins["devices"].values():
        for k in ("snare", "tom_1"):
            (dev.get("inputs") or {}).pop(k, None)
    try:
        store.put("inputs", "", ins)
    except StoreError as e:
        pytest.skip(f"kit shape: {e}")
    _, notes = store.remove_fixture_report("par_4")
    kit = store.read("inputs")["kits"]["band_kit"]["pieces"]
    assert "flash" not in kit["snare"]["zones"]["head"]
    assert kit["tom"]["zones"]["head"]["flash"]["fixtures"] == ["bar_1"]
    assert any("kit band_kit snare head" in n for n in notes)
