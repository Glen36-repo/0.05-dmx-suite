# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v12 item 6: the MIDI Seen list - one row per distinct message, counts, groups (rules, by hand, drum roles),
Clear (rows only), the cap, persistence; in the app: router, Tag (input + mapping), Clear, gig lock, Claude tools."""

import asyncio

import mido
import pytest
import yaml
from test_web import CLAUDE, SHOWS, running  # noqa: F401 - pytest fixture

from dmx_suite.claude_tools import DmxTools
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


# ------------------------------------------------------------------ in the app (router, API, Claude tools)


def _note(app, n, ch=10, vel=100, port="TD-25"):
    app.router.handle_mido(mido.Message("note_on", channel=ch - 1, note=n, velocity=vel), port)


def test_router_feeds_the_list_and_tag_maps_it(running):
    app, url, root = running
    for n in (36, 36, 38, 99):
        _note(app, n)
    app.router.handle_mido(mido.Message("control_change", channel=0, control=7, value=64), "FCB1010")
    app.router.handle_mido(mido.Message("program_change", channel=0, program=3), "FCB1010")
    v = app.seen_view()
    by = {r["id"]: r for r in v["rows"]}
    assert by["TD-25|note|10|36"]["count"] == 2 and by["TD-25|note|10|38"]["count"] == 1
    assert {"FCB1010|control_change|1|7", "FCB1010|program_change|1|3"} <= set(by)
    assert by["TD-25|note|10|36"]["mapped"]  # the shipped kit maps the kick
    assert not by["TD-25|note|10|99"]["mapped"] and by["TD-25|note|10|99"]["group"] == "unknown"
    assert app.seen_view(state="unmapped")["rows"][0]["id"] == "TD-25|note|10|99"
    # Tag the unknown pad and map it to tap tempo in one step
    r = app.seen_tag("TD-25|note|10|99", name="Cowbell", role="tap", action="tap_tempo")
    assert r["input"] == "cowbell" and r["action"] == "tap_tempo"
    inputs = yaml.safe_load((root / "inputs.yaml").read_text(encoding="utf-8"))
    assert any("cowbell" in (d.get("inputs") or {}) for d in inputs["devices"].values())
    _note(app, 99)
    row = next(x for x in app.seen_view()["rows"] if x["id"] == "TD-25|note|10|99")
    assert row["mapped"] and row["tag"]["name"] == "Cowbell"
    # Clear removes the row, not the mapping; the next hit brings it back
    assert app.seen_clear("row", "TD-25|note|10|99")["cleared"] == 1
    _note(app, 99)
    row = next(x for x in app.seen_view()["rows"] if x["id"] == "TD-25|note|10|99")
    assert row["count"] == 1 and row["mapped"] and row["tag"]["name"] == "Cowbell"


def test_groups_colours_and_gig_lock(running):
    app, url, root = running
    _note(app, 36)
    _note(app, 42)
    app.router.handle_mido(mido.Message("program_change", channel=0, program=3), "FCB1010")
    app.save_midi_group("drums", name="Drums", colour="#2f7bff", rules=[{"device": "TD-25"}])
    app.save_midi_group("fcb", name="FCB1010", colour="#e0a526", rules=[{"channel": 1, "type": "program_change"}])
    v = {r["id"]: r for r in app.seen_view()["rows"]}
    assert v["TD-25|note|10|36"]["group"] == "drums" and v["TD-25|note|10|36"]["colour"] == "#2f7bff"
    assert v["FCB1010|program_change|1|3"]["group"] == "fcb"
    app.seen_set_group(["TD-25|note|10|42"], "fcb")  # by hand beats the rule
    assert {r["id"]: r for r in app.seen_view()["rows"]}["TD-25|note|10|42"]["group"] == "fcb"
    doc = yaml.safe_load((root / "midi_seen.yaml").read_text(encoding="utf-8"))
    assert doc["groups"]["drums"]["rules"] == [{"device": "TD-25"}] and doc["rows"] == {"TD-25|note|10|42": "fcb"}
    assert app.seen_clear("group", group="drums")["cleared"] == 1  # rows only
    assert "drums" in app.seen.doc["groups"]
    app.set_gig_lock(True)
    _note(app, 50)
    assert any(r["id"] == "TD-25|note|10|50" for r in app.seen_view()["rows"])  # the list still counts
    with pytest.raises(Exception, match="gig lock"):
        app.seen_tag("TD-25|note|10|50", name="x")
    with pytest.raises(Exception, match="gig lock"):
        app.seen_clear("all")
    app.set_gig_lock(False)


def test_list_survives_a_restart(running):
    app, url, root = running
    _note(app, 61)
    app.seen.save(force=True)
    from dmx_suite.app import App
    from dmx_suite.output import LogDriver
    from dmx_suite.showfiles import load_show

    again = App(load_show(root), [LogDriver()], state_path=root / ".state.json")
    try:
        assert again.seen.rows["TD-25|note|10|61"]["count"] == 1
    finally:
        again.engine.stop()


def test_kit_unmapped_notes_come_from_the_list(running):
    app, url, root = running
    _note(app, 99)
    assert [u["note"] for u in app.kit_view()["unmapped"]] == [99]


def test_claude_tools(running):
    app, url, root = running
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    _note(app, 99)
    out = yaml.safe_load(t.list_midi_seen("unmapped"))
    assert out["rows"][0]["id"] == "TD-25|note|10|99"
    assert "input cowbell" in t.tag_midi_seen("TD-25|note|10|99", name="Cowbell", role="tap")
    assert "saved group drums" in t.save_midi_group("drums", colour="#2f7bff", rules=[{"device": "TD-25"}], label="Drums")
    assert yaml.safe_load(t.list_midi_seen(group="drums"))["rows"]
    assert "cleared" in t.clear_midi_seen("unmapped")
    assert "deleted group drums" in t.delete_midi_group("drums")


def test_seen_tools_are_tools():
    pytest.importorskip("mcp")
    from dmx_suite.mcp_server import build_server

    server = build_server(DmxTools(shows=SHOWS, url="http://127.0.0.1:9", token=CLAUDE))
    names = {x.name for x in asyncio.run(server.list_tools())}
    assert {"list_midi_seen", "tag_midi_seen", "clear_midi_seen", "save_midi_group", "delete_midi_group"} <= names


def test_most_specific_rule_wins():
    """v12.1: a note-range rule beats a broader device rule whatever the group order; ties go to file order."""
    s = sl.SeenList()
    s.doc = sl.check_doc({"groups": {"drums": {"rules": [{"device": "TD-25"}]},
                                     "toms": {"rules": [{"device": "TD-25", "low": 41, "high": 50}]},
                                     "ch10": {"rules": [{"channel": 10}]}}})
    a = s.hit("TD-25", "note_on", 10, 45, 100)
    b = s.hit("TD-25", "note_on", 10, 38, 100)
    c = s.hit("Pad", "note_on", 10, 38, 100)
    assert s.group_of(a, s.rows[a]) == "toms"
    assert s.group_of(b, s.rows[b]) == "drums"  # one condition each: the first group in the file
    assert s.group_of(c, s.rows[c]) == "ch10"
