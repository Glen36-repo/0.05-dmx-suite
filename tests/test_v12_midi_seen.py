"""v12 item 6: the MIDI Seen list - one row per distinct message, counts, groups (rules, by hand, drum roles),
Clear (rows only), the cap, persistence."""

import pytest

from dmx_suite.fixtures import ConfigError
from dmx_suite.midi import seen as sl


def test_rows_count_and_fold_note_on_off(tmp_path):
    s = sl.SeenList(tmp_path / "seen.json")
    a = s.hit("TD-25", "note_on", 10, 36, 100, now=1.0)
    assert s.hit("TD-25", "note_off", 10, 36, 0, now=2.0) == a  # note on / off: one row
    s.hit("FCB1010", "program_change", 1, 3, 0, now=3.0)
    s.hit("TD-25", "control_change", 10, 4, 64, now=4.0)
    s.hit("phone", "osc /grand", 0, 0, 0, address="/grand", now=5.0)
    assert len(s.rows) == 4
    r = s.rows[a]
    assert r["count"] == 2 and r["first"] == 1.0 and r["last"] == 2.0 and r["value"] == 0 and r["type"] == "note"
    s.save(force=True)
    again = sl.SeenList(tmp_path / "seen.json")  # survives a restart
    assert again.rows[a]["count"] == 2


def test_groups_rules_hand_and_roles():
    s = sl.SeenList()
    s.doc = sl.check_doc({"groups": {"drums": {"name": "Drums", "colour": "#2f7bff", "rules": [{"device": "td-25"}]},
                                     "fcb": {"name": "FCB", "colour": "#e0a526",
                                             "rules": [{"channel": 1, "type": "program_change"}]},
                                     "kick": {"name": "Kick"}},
                          "tags": {"TD-25|note|10|36": {"name": "Kick", "role": "kick"}},
                          "rows": {"TD-25|note|10|42": "fcb"}})
    for args in (("TD-25", "note_on", 10, 36), ("TD-25", "note_on", 10, 38), ("FCB1010", "program_change", 1, 3),
                 ("TD-25", "note_on", 10, 42), ("Other", "note_on", 5, 60)):
        s.hit(*args, 100)
    g = {rid: s.group_of(rid, r) for rid, r in s.rows.items()}
    assert g["TD-25|note|10|36"] == "kick"  # a tagged drum role: its own sub-group
    assert g["TD-25|note|10|38"] == "drums"  # auto-group rule
    assert g["FCB1010|program_change|1|3"] == "fcb"
    assert g["TD-25|note|10|42"] == "fcb"  # by hand beats the rules
    assert g["Other|note|5|60"] == "unknown"
    assert s.clear("group", group="drums") == 1 and "TD-25|note|10|38" not in s.rows
    assert s.clear("unmapped", mapped={"FCB1010|program_change|1|3"}) == 2  # tagged and mapped rows stay
    assert set(s.rows) == {"TD-25|note|10|36", "FCB1010|program_change|1|3"}
    assert s.clear("all") == 2 and not s.rows
    assert s.doc["groups"] and s.doc["tags"]  # groups and tags survive Clear


def test_cap_drops_the_oldest_unmapped_untagged_first():
    s = sl.SeenList()
    s.doc["tags"] = {"x|note|1|0": {"name": "keep"}}
    s.hit("x", "note_on", 1, 0, 1, now=0.0)
    for i in range(sl.CAP + 10):
        s.hit("y", "control_change", 1 + i // 128, i % 128, 1, now=1.0 + i)
    assert len(s.rows) == sl.CAP and "x|note|1|0" in s.rows


def test_doc_checked():
    for bad, msg in (({"groups": {"Bad Id": {}}}, "lower case"), ({"groups": {"g": {"colour": "blue"}}}, "#rrggbb"),
                     ({"groups": {"g": {"rules": [{"channel": 20}]}}}, "1-16"), ({"rows": {"a": "nope"}}, "no group")):
        with pytest.raises(ConfigError, match=msg):
            sl.check_doc(bad)
