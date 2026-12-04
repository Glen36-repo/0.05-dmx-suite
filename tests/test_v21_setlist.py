# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v21 Part C: setlist songs send gear messages on song change (the setlist switch off sends nothing, Monitor says
so), the Claude MCP tools for MIDI out gear / profiles / panels (edits refused under gig lock, send_midi_output
allowed and shown as from Claude)."""

import asyncio

import pytest
import yaml
from test_v21_page import Port, hx, post  # noqa: F401 - pytest fixture
from test_web import CLAUDE, SHOWS, call, running  # noqa: F401 - pytest fixture

from dmx_suite.claude_tools import DmxTools
from dmx_suite.fixtures import ConfigError
from dmx_suite.shows import parse_setlist
from dmx_suite.store import StoreError


def _gear(app, url):
    for mid, n in (("blink", 5), ("clean", 0)):
        st, r = post(url, {"action": "put_message", "gear": "hx", "message": mid,
                           "value": {"name": mid, "parts": [{"type": "pc", "number": n}]}})
        assert st == 200, r


def _setlist(app, send_gear=None):
    data = {"name": "Gig", "songs": [{"name": "One", "scene": "blue_chase", "send": ["hx.blink"]},
                                     {"name": "Two", "scene": "blue_chase", "send": ["hx.clean", "hx.blink"]},
                                     {"name": "Three", "scene": "blue_chase"}]}
    if send_gear is not None:
        data["send_gear"] = send_gear
    app.store.put("setlist", "gig", data)
    app.reload()


def pcs(port):
    return [m.program for m in port.got if m.type == "program_change"]


def test_song_change_sends_gear_messages(hx):
    app, url, root, port = hx
    _gear(app, url)
    _setlist(app)
    app.ctl.load_setlist("gig")
    assert pcs(port) == [5]  # song 1 on load
    app.ctl.next_song()
    assert pcs(port) == [5, 0, 5]
    app.ctl.next_song()  # no send: nothing
    assert pcs(port) == [5, 0, 5]
    app.ctl.go_song(0)  # back to a song sends again
    assert pcs(port) == [5, 0, 5, 5]
    assert any("setlist: One" in e.result for e in app.midi_out_monitor.entries)


def test_switch_off_sends_nothing_and_monitor_says_so(hx):
    app, url, root, port = hx
    _gear(app, url)
    _setlist(app, send_gear=False)
    app.ctl.load_setlist("gig")
    app.ctl.next_song()
    assert pcs(port) == []
    assert any("not sent: hx.blink" in e.result for e in app.midi_out_monitor.entries)
    st, r = call(url + "/api/control", "POST", {"cmd": "setlist_send", "setlist": "gig", "on": True})
    assert st == 200, r
    app.ctl.go_song(0)
    assert pcs(port) == [5]
    cat = call(url + "/api/catalogue")[1]["setlists"]["gig"]
    assert cat["send_gear"] is True and cat["sends"]


def test_setlist_send_checked(hx):
    app, url, root, port = hx
    sc, sh = app.files.scenes, app.files.shows
    with pytest.raises(ConfigError, match="send"):
        parse_setlist("x", {"name": "x", "songs": [{"name": "a", "scene": "blue_chase", "send": ["no dot"]}]}, sh, sc)
    sl = parse_setlist("x", {"name": "x", "songs": [{"name": "a", "scene": "blue_chase", "send": "hx.blink"}]}, sh, sc)
    assert sl.songs[0].send == ["hx.blink"] and sl.send_gear


def test_unknown_setlist_send_refused_at_save(hx):
    app, url, root, port = hx
    with pytest.raises(Exception, match="hx.nope"):
        app.store.put("setlist", "bad", {"name": "Bad", "songs": [{"name": "a", "scene": "blue_chase",
                                                                   "send": ["hx.nope"]}]})


def test_mcp_tools_registered():
    pytest.importorskip("mcp")
    from dmx_suite.mcp_server import build_server

    server = build_server(DmxTools(shows=SHOWS, url="http://127.0.0.1:9", token=CLAUDE))
    names = {x.name for x in asyncio.run(server.list_tools())}
    want = {"list_midi_outputs", "save_midi_output", "rename_midi_output", "delete_midi_output",
            "list_device_profiles", "save_device_profile", "send_midi_output", "get_panels", "save_panel"}
    assert want <= names
    guide = DmxTools(shows=SHOWS).get_guide()
    assert all(n in guide for n in want)


def test_mcp_gear_round_trip_and_gig_lock(hx):
    app, url, root, port = hx
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    assert "saved" in t.save_midi_output("hx", "blink", "{name: 02C Blink, helper: preset, fields: {bank: 2, slot: C}}")
    out = yaml.safe_load(t.list_midi_outputs())
    msg = out["gear"][0]["messages"][0]
    assert msg["id"] == "blink" and msg["parts"] == [{"type": "pc", "number": 5}]
    assert "line6_hx_stomp" in t.list_device_profiles()
    assert "saved" in t.rename_midi_output("hx.blink", "hx.blink2")
    assert list(app.files.outputs.gear["hx"].messages) == ["blink2"]
    app.set_gig_lock(True)
    with pytest.raises(StoreError, match="gig lock"):
        t.save_midi_output("hx", "x", "{name: X, parts: [{type: pc, number: 1}]}")
    with pytest.raises(StoreError, match="gig lock"):
        t.delete_midi_output("hx", "blink2")
    assert "sent hx.blink2" in t.send_midi_output("hx.blink2")  # a live action: allowed under gig lock
    assert pcs(port) == [5]
    assert any("from Claude" in e.result for e in app.midi_out_monitor.entries)
    app.set_gig_lock(False)
    assert "saved" in t.delete_midi_output("hx", "blink2")
    assert not app.files.outputs.gear["hx"].messages


def test_mcp_device_profile_and_panels(hx):
    app, url, root, port = hx
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    prof = "{id: my_pedal, name: My pedal, helpers: {patch: {name: Patch, fields: {n: '1-10'}, pc: n - 1}}}"
    assert "my_pedal" in t.save_device_profile(prof)
    assert "my_pedal" in t.list_device_profiles()
    with pytest.raises(StoreError, match="built-in"):
        t.save_device_profile("{id: generic, name: G, helpers: {}}")
    t.save_midi_output("hx", "blink", "{name: Blink, parts: [{type: pc, number: 5}]}")
    panel = "{name: Pedals, widgets: [{id: blink, type: midi, label: Blink, midi: {send: hx.blink}}]}"
    assert "saved" in t.save_panel("pedals", panel)
    assert "pedals" in app.files.panels and "hx.blink" in t.get_panels()
    with pytest.raises(StoreError, match="hx.nope"):
        t.save_panel("bad", "{name: Bad, widgets: [{id: x, type: midi, label: X, midi: {send: hx.nope}}]}")
