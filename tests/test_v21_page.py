# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v21 Part B (server side): the MIDI page's Outputs API: view, gear / message edits, Learn (the gear's channel only,
bank select + PC as one message), Seen row -> message, Convert raw blocks, user profiles (save, check, export),
gig lock (sends work, edits refused)."""

import time

import mido
import pytest
import yaml
from test_web import call, running  # noqa: F401 - pytest fixture

from dmx_suite.midi.gear import GearLearn
from dmx_suite.midi.outputs import MidiOutputs


class Port:
    def __init__(self):
        self.got = []

    def send(self, msg):
        self.got.append(msg)


@pytest.fixture
def hx(running, tmp_path, monkeypatch):
    from dmx_suite.midi import profiles

    monkeypatch.setattr(profiles, "user_dir", lambda: tmp_path / "userprofiles")
    app, url, root = running
    port = Port()
    app.midi_outputs = MidiOutputs(["HX Stomp"], app.midi_out_monitor, lister=lambda: ["HX Stomp"], opener=lambda n: port)
    app.set_device("midi-out:HX Stomp", alias="HX")
    gear = {"name": "HX Stomp", "port": "HX", "channel": 4, "profile": "line6_hx_stomp"}
    st, r = call(url + "/api/midi_out", "POST", {"action": "put_gear", "gear": "hx", "value": gear})
    assert st == 200, r
    return app, url, root, port


def post(url, body):
    return call(url + "/api/midi_out", "POST", body)


def test_view_edit_and_send(hx):
    app, url, root, port = hx
    st, r = post(url, {"action": "put_message", "gear": "hx", "message": "blink",
                       "value": {"name": "02C Blink Bass", "helper": "preset", "fields": {"bank": 2, "slot": "C"}}})
    assert st == 200, r
    st, v = call(url + "/api/midi_out")
    g = v["gear"][0]
    assert g["online"] and g["messages"][0]["label"] == "02C · PC 5"
    assert any(p["id"] == "line6_hx_stomp" and not p["check"] for p in v["profiles"])
    st, r = post(url, {"action": "preview", "profile": "line6_hx_stomp", "helper": "preset", "fields": {"bank": 3, "slot": "A"}})
    assert r == {"label": "03A", "parts": [{"type": "pc", "number": 6}]}
    st, r = post(url, {"action": "send", "gear": "hx", "message": "blink"})
    assert st == 200 and "sent" in r["result"]
    assert [(m.type, m.channel, m.program) for m in port.got] == [("program_change", 3, 5)]
    st, v = call(url + "/api/midi_out")
    assert v["gear"][0]["messages"][0]["count"] == 1
    st, r = post(url, {"action": "used", "gear": "hx", "message": "blink"})
    assert r == {"used": []}


def test_learn_takes_the_gears_channel_only(hx):
    app, url, root, port = hx
    st, r = post(url, {"action": "learn", "gear": "hx", "message": "a3"})
    assert st == 200 and "channel 4" in r["message"]
    assert app.snapshot()["midi_out_learning"] == "hx.a3"
    app.router.handle_mido(mido.Message("program_change", channel=0, program=9), "FCB1010")  # channel 1: ignored
    assert app._gear_learn is not None
    app.router.handle_mido(mido.Message("program_change", channel=3, program=6), "FCB1010")
    assert app._gear_learn is None and app.midi_out_learned == "hx.a3"
    doc = yaml.safe_load((root / "outputs.yaml").read_text())
    assert doc["gear"]["hx"]["messages"]["a3"]["parts"] == [{"type": "pc", "number": 6}]


def test_learn_bank_select_then_pc_is_one_message():
    gl = GearLearn("axe", "p300", 1, 0.0)
    assert not gl.feed("control_change", 1, 0, 2, 0.01)
    assert gl.feed("program_change", 1, 44, 0, 0.05)
    assert gl.parts == [{"type": "cc", "number": 0, "value": 2, "off": None}, {"type": "pc", "number": 44}]
    lone = GearLearn("axe", "b", 1, 0.0)
    lone.feed("control_change", 1, 32, 1, 0.0)
    assert lone.expire(0.5) and lone.parts == [{"type": "cc", "number": 32, "value": 1, "off": None}]
    late = GearLearn("axe", "c", 1, 0.0)
    late.feed("control_change", 1, 0, 1, 0.0)
    assert late.feed("program_change", 1, 3, 0, 0.5) and late.parts[0]["number"] == 0 and len(late.parts) == 1
    note = GearLearn("s", "n", 10, 0.0)
    assert not note.feed("note", 10, 36, 0, 0.0)  # a note off: wait for the note on
    assert note.feed("note", 10, 36, 90, 0.0) and note.parts == [{"type": "note", "number": 36, "value": 90}]


def test_learn_bank_select_alone_over_the_router(hx):
    app, url, root, port = hx
    post(url, {"action": "learn", "gear": "hx", "message": "bank"})
    app.router.handle_mido(mido.Message("control_change", channel=3, control=0, value=1), "FCB1010")
    end = time.monotonic() + 2
    while not app.midi_out_learned and time.monotonic() < end:
        time.sleep(0.02)
    assert app.midi_out_learned == "hx.bank"


def test_seen_row_saved_as_output_message(hx):
    app, url, root, port = hx
    app.router.handle_mido(mido.Message("control_change", channel=3, control=69, value=2), "FCB1010")
    rid = next(k for k, r in app.seen.rows.items() if r["type"] == "control_change" and r["number"] == 69)
    st, r = post(url, {"action": "from_seen", "id": rid, "gear": "hx", "message": "snap3", "name": "Snapshot 3"})
    assert st == 200, r
    msg = yaml.safe_load((root / "outputs.yaml").read_text())["gear"]["hx"]["messages"]["snap3"]
    assert msg == {"name": "Snapshot 3", "parts": [{"type": "cc", "number": 69, "value": 2, "off": None}]}


def test_convert_raw_blocks(hx):
    app, url, root, port = hx
    pc5 = {"type": "pc", "port": "HX", "channel": 4, "number": 5}
    panels = {"panels": {"band": {"name": "Band", "widgets": [
        {"id": "blink", "type": "midi", "label": "02C Blink Bass", "midi": dict(pc5)},
        {"id": "blink2", "type": "midi", "label": "Blink again", "midi": [dict(pc5)]},
        {"id": "other", "type": "midi", "label": "Other ch", "midi": {**pc5, "channel": 2}},
        {"id": "gm", "type": "fader", "label": "GM", "target": "grand",
         "midi": {"type": "cc", "port": "HX", "channel": 4, "number": 7}}]}}}
    app.store.put("panels", "", panels)
    app.reload()
    st, r = post(url, {"action": "convert_list"})
    assert sorted(f["label"] for f in r["found"]) == ["02C Blink Bass", "Blink again"]
    st, v = call(url + "/api/midi_out")
    assert v["convert"] == 2
    port.got.clear()
    app.busk("band", "blink", True)
    before = [(m.type, m.channel, m.program) for m in port.got]
    st, r = post(url, {"action": "convert"})
    assert st == 200 and r["converted"] == 2 and r["messages"] == 1  # the same bytes share one message
    doc = yaml.safe_load((root / "panels.yaml").read_text())["panels"]["band"]["widgets"]
    assert doc[0]["midi"] == {"send": "hx.02c_blink_bass"} and doc[1]["midi"] == {"send": "hx.02c_blink_bass"}
    assert doc[2]["midi"]["channel"] == 2 and doc[3]["midi"]["number"] == 7  # other channel and the fader stay raw
    port.got.clear()
    app.busk("band", "blink", True)
    assert [(m.type, m.channel, m.program) for m in port.got] == before  # the same bytes as before
    assert call(url + "/api/midi_out")[1]["convert"] == 0


def test_user_profile_save_check_export_and_builtin_refused(hx, tmp_path):
    app, url, root, port = hx
    text = ("id: my_amp\nname: My amp\nhelpers:\n"
            "  scene: {fields: {scene: [A, B, C]}, cc: 50, value: scene + 1, label: 'Scene {scene}'}\n")
    st, r = post(url, {"action": "check_profile", "value": text})
    assert r["examples"][0]["parts"] == [{"type": "cc", "number": 50, "value": 1, "off": None}]
    st, r = post(url, {"action": "check_profile", "value": text.replace("scene + 1", "import_os")})
    assert st == 400 and "isn't one of the fields" in r["error"]
    st, r = post(url, {"action": "save_profile", "value": text})
    assert st == 200 and (tmp_path / "userprofiles" / "my_amp.yaml").exists()
    st, r = post(url, {"action": "save_profile", "value": text.replace("id: my_amp", "id: line6_hx_stomp")})
    assert st == 400 and "built-in" in r["error"]
    st, v = call(url + "/api/midi_out")
    assert next(p for p in v["profiles"] if p["id"] == "my_amp")["source"] == "user"
    st, r = call(url + "/api/midi_out/profile/line6_hx_stomp")
    assert "02C" in r["text"] or "line6_hx_stomp" in r["text"]
    post(url, {"action": "put_gear", "gear": "amp", "value": {"name": "Amp", "port": "HX", "channel": 5, "profile": "my_amp"}})
    assert (root / "profiles" / "my_amp.yaml").exists()  # travels with the show
    st, r = post(url, {"action": "delete_profile", "profile": "my_amp"})
    assert st == 400 and "used by Amp" in r["error"]


def test_gig_lock_sends_but_refuses_edits(hx):
    app, url, root, port = hx
    post(url, {"action": "put_message", "gear": "hx", "message": "a",
               "value": {"name": "A", "parts": [{"type": "pc", "number": 1}]}})
    app.set_gig_lock(True)
    st, r = post(url, {"action": "send", "gear": "hx", "message": "a"})
    assert st == 200 and port.got
    b = {"name": "B", "parts": [{"type": "pc", "number": 2}]}
    for body in ({"action": "put_message", "gear": "hx", "message": "b", "value": b},
                 {"action": "learn", "gear": "hx", "message": "b"}, {"action": "delete_gear", "gear": "hx"},
                 {"action": "convert"}, {"action": "save_profile", "value": "id: x\n"}):
        st, r = post(url, body)
        assert st in (400, 403, 423) and "lock" in r["error"].lower(), (body, r)
    assert call(url + "/api/midi_out")[1]["locked"] is True
