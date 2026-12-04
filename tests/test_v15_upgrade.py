"""v15 Part A item 0: show file format 15 - per-head head_trim -> whole rig, rig output curves -> the fixture type,
MIDI map one entry per input. The .dms fixture is built here from the old per-head shape (no user files)."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest
import yaml

from dmx_suite.package import DmsProject, pack
from dmx_suite.showfiles import load_show
from dmx_suite.store import ShowStore
from dmx_suite.versions import FORMAT, upgrade

from conftest import unpinned

SHOWS = Path(__file__).resolve().parents[1] / "shows"


def _trim(ht):
    return upgrade({"version": 14, "name": "x", "autopilot": {"head_trim": ht}}, "rig", "rigs/x.yaml")["autopilot"]


def test_format_15():
    assert FORMAT >= 15  # v16: 16


@pytest.mark.parametrize("old, new", [
    ({"mh_a": {"width": 20, "throw": -10}, "mh_b": {"width": 20, "throw": -10}, "link": True}, {"width": 20.0, "throw": -10.0}),
    ({"mh_a": {"width": 30, "throw": 0}, "mh_b": {"width": 30, "throw": 0}, "link": False}, {"width": 30.0}),
    ({"mh_a": {"width": 0, "throw": 0}, "link": True}, {}),
])
def test_per_head_trim_linked_or_equal(old, new):
    assert _trim(old)["head_trim"] == new


def test_per_head_trim_different_uses_the_mean(caplog):
    ap = _trim({"mh_a": {"width": 20, "throw": 40}, "mh_b": {"width": -10, "throw": 40}, "link": False})
    assert ap["head_trim"] == {"width": 5.0, "throw": 40.0}
    assert "heads differed" in caplog.text and "mean 5" in caplog.text


def test_whole_rig_trim_and_missing_unchanged():
    assert _trim({"width": 12, "throw": -3})["head_trim"] == {"width": 12, "throw": -3}
    assert unpinned(upgrade({"version": 14, "name": "x"}, "rig", "rigs/x.yaml")) == {"name": "x"}


def test_midi_duplicates_keep_the_last(caplog):
    up = upgrade({"version": 14, "name": "m", "mappings": [
        {"input": "snare", "action": "flash", "fixtures": ["bars"]},
        {"input": "kick", "action": "master_toggle"},
        {"input": "snare", "action": "next_song"},
        {"type": "note", "channel": 10, "number": 40, "action": "flash"},
        {"type": "note", "channel": 10, "number": 40, "action": "blackout_toggle"}]}, "midi", "midi/m.yaml")
    assert up["mappings"] == [{"input": "kick", "action": "master_toggle"}, {"input": "snare", "action": "next_song"},
                              {"type": "note", "channel": 10, "number": 40, "action": "blackout_toggle"}]
    assert "dropped" in caplog.text


def _old_folder(tmp_path: Path) -> Path:
    """The shipped shows as the first v14 Part B build left them: format 14, per-head trim, rig curve overrides."""
    root = tmp_path / "old"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups", ".state.json", ".giglock"))
    for p in root.rglob("*.yaml"):
        p.write_text(re.sub(r"^version: \d+$", "version: 14", p.read_text(encoding="utf-8"), flags=re.M), encoding="utf-8")
    full = root / "rigs" / "full.yaml"
    d = yaml.safe_load(full.read_text(encoding="utf-8"))
    d.setdefault("autopilot", {})["head_trim"] = {"mh_a": {"width": 20, "throw": -10}, "mh_b": {"width": 20, "throw": -10},
                                                 "link": True}
    d["curves"] = {"lcb803": {"output": "square"}}
    full.write_text(yaml.safe_dump(d, sort_keys=False), encoding="utf-8")
    small = root / "rigs" / "small.yaml"
    s = yaml.safe_load(small.read_text(encoding="utf-8"))
    s["curves"] = {"lcb803": {"output": "log"}}  # disagrees with the running rig
    small.write_text(yaml.safe_dump(s, sort_keys=False), encoding="utf-8")
    return root


def test_old_dms_opens_upgrades_and_round_trips(tmp_path, caplog):
    dms = tmp_path / "old shows.dms"
    pack(_old_folder(tmp_path), dms)
    proj = DmsProject(dms, work=tmp_path / "work", lock=False)
    proj.open()
    work = proj.work
    store = ShowStore(work)
    bid, names = store.upgrade("full")
    assert bid and "rigs/full.yaml" in names and "fixtures.yaml" in names
    show = load_show(work, "full")  # v14 main refused this file ("the whole rig")
    assert show.rig.autopilot["head_trim"] == {"width": 20.0, "throw": -10.0}
    assert show.rig.output_curve("bar_1") == "square"  # the running rig's override, now on the type
    assert "kept rig full's" in caplog.text  # small's different curve reported
    for name in ("full", "small"):
        assert "curves" not in yaml.safe_load((work / "rigs" / f"{name}.yaml").read_text(encoding="utf-8"))
    fx = yaml.safe_load((work / "fixtures.yaml").read_text(encoding="utf-8"))
    assert fx["version"] == FORMAT and fx["types"]["lcb803"]["output_curve"] == "square"
    assert store.upgrade("full") == (None, [])  # done once
    proj.save()  # round trip through the .dms
    again = DmsProject(dms, work=tmp_path / "work2", lock=False)
    again.open()
    show2 = load_show(tmp_path / "work2", "full")
    assert show2.rig.autopilot["head_trim"] == {"width": 20.0, "throw": -10.0}
    assert show2.rig.output_curve("bar_1") == "square"


def test_small_rig_running_keeps_its_curve(tmp_path):
    root = _old_folder(tmp_path)
    ShowStore(root).upgrade("small")
    assert load_show(root, "small").rig.output_curve("bar_1") == "log"
