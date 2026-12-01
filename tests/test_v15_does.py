# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v15 Part D (item 10): the MIDI page's Does column. Every MIDI action is on the Does list; an input may drive several
actions (all fire); setting an input's Does writes its map entries and its Tempo / Song start / Tap roles in one
checked change (other roles kept; CC-only items refused for a note; gig lock refused); a heard message is named,
put in a device and given "Drum flash" + Tempo, and flashes lights; Ignore; Claude's tool."""

import mido
import pytest
import yaml
from test_web import CLAUDE, running  # noqa: F401 - pytest fixture

from dmx_suite.claude_tools import DmxTools
from dmx_suite.midi import does as D
from dmx_suite.midi.map import ACTIONS, Mapping, MidiMap
from dmx_suite.store import StoreError


def test_every_action_is_on_the_list():
    ids = {d["id"] for d in D.items()}
    assert D.actions_covered() == set(ACTIONS)
    assert {"tempo", "count_in", "tap", "flash", "look_exit", "autopilot_toggle"} <= ids
    assert D.item_for("autopilot", {"state": "on"}) == "autopilot_on" and D.item_for("flash", {"fixtures": ["bars"]}) == "flash"


def test_map_holds_several_actions_per_input():
    m = MidiMap("t", [Mapping("input", 0, 0, "flash", {"fixtures": ["bars"]}, input="snare"),
                      Mapping("input", 0, 0, "next_song", {}, input="snare"),
                      Mapping("input", 0, 0, "flash", {"fixtures": ["washes"]}, input="snare")])  # same action: replaced
    assert sorted(x.action for x in m.inputs_for("snare")) == ["flash", "next_song"]
    assert {"fixtures": ["washes"]} in [x.params for x in m.inputs_for("snare")]
    m.remove(("input", 0, 0, "snare", "next_song"))
    assert [x.action for x in m.inputs_for("snare")] == ["flash"]
    m.remove(("input", 0, 0, "snare"))
    assert m.inputs_for("snare") == []


def _hit(app, note, port="TD-25", vel=110):
    return app.router.handle_mido(mido.Message("note_on", channel=9, note=note, velocity=vel), port)


def test_two_actions_on_one_input_both_fire(running):
    app, url, root = running
    app.engine.set_drum(True)
    app.set_input_does("snare", [{"id": "flash", "params": {"fixtures": ["bars"]}}, {"id": "tempo", "params": {"drum": "snare"}},
                                 {"id": "next_song"}])
    app.ctl.load_setlist(next(iter(app.files.setlists)))
    song = app.ctl.song
    _hit(app, 38)
    assert app.ctl.song == song + 1  # next_song fired
    assert any(f in app.engine.flashes for f in ("bar_1", "bar_2", "bar_3", "bar_4"))  # and the flash
    m = yaml.safe_load((root / "midi" / "default.yaml").read_text(encoding="utf-8"))["mappings"]
    assert sorted(x["action"] for x in m if x.get("input") == "snare") == ["flash", "next_song"]


def test_set_does_roles_and_refusals(running):
    app, url, root = running
    app.set_input_does("tom_1", [{"id": "count_in"}])  # Tempo off, Song start on
    inp = app.router.inputs.inputs["tom_1"]
    assert "count_in" in inp.roles and "tom" not in inp.roles and "activity" in inp.roles  # activity kept
    assert {d["id"] for d in app.input_does("tom_1")} == {"count_in"}
    app.set_input_does("tom_1", [{"id": "tempo"}])  # back to a drum: tom (the default drum)
    assert "tom" in app.router.inputs.inputs["tom_1"].roles
    with pytest.raises(ValueError, match="needs a CC"):
        app.set_input_does("tom_1", [{"id": "grand_master"}])
    with pytest.raises(ValueError, match="unknown Does item"):
        app.set_input_does("tom_1", [{"id": "launch_rocket"}])
    app.set_gig_lock(True)
    with pytest.raises(StoreError, match="gig lock"):
        app.set_input_does("tom_1", [])


def test_heard_pad_named_given_flash_and_flashes(running):
    """Acceptance: a new pad hit shows as heard, is named, given a device and Drum flash, and flashes lights."""
    app, url, root = running
    app.engine.set_drum(True)
    _hit(app, 61)
    rid = next(k for k, r in app.seen.rows.items() if r["type"] == "note" and r["number"] == 61)
    row = next(x for x in app.seen_view()["rows"] if x["id"] == rid)
    assert row["named"] is None and not row["tag"]  # heard, not named yet
    out = app.seen_add(rid, "Big floor", "Band kit", [{"id": "flash", "params": {"fixtures": ["washes"]}},
                                                       {"id": "tempo", "params": {"drum": "tom"}}])
    iid = out["input"]
    assert iid == "big_floor" and out["device"] == "band_kit"
    inp = app.router.inputs.inputs[iid]
    assert inp.device == "band_kit" and "tom" in inp.roles and inp.name == "Big floor"
    assert app.seen.doc["tags"][rid]["input"] == iid
    app.engine.flashes.clear()
    _hit(app, 61)
    assert any(f in app.engine.flashes for f in ("wash_l", "wash_r"))
    _hit(app, 43)  # the floor tom: already a named input, so it can't be added again
    claimed = next(k for k, r in app.seen.rows.items() if r["type"] == "note" and r["number"] == 43)
    with pytest.raises(ValueError, match="already this message"):
        app.seen_add(claimed, "Another", "Band kit")


def test_ignore(running):
    app, url, root = running
    _hit(app, 44)
    rid = next(k for k, r in app.seen.rows.items() if r["type"] == "note" and r["number"] == 44)
    app.seen_ignore(rid)
    assert app.seen.doc["tags"][rid]["ignore"] is True


def test_claude_tools(running):
    app, url, root = running
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    inputs = yaml.safe_load(t.list_inputs())
    assert any(i.get("does") is not None for i in inputs["inputs"])
    assert t.set_input_does("tom_3", ["next_song", {"id": "tempo", "params": {"drum": "tom"}}]).startswith("saved")
    assert {d["id"] for d in app.input_does("tom_3")} >= {"next_song", "tempo"}
    app.set_gig_lock(True)
    with pytest.raises(StoreError, match="gig lock"):
        t.set_input_does("tom_3", [])
