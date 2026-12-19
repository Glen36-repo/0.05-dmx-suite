# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v27 STANDBY master key (brief docs/v27-brief.md §6).

Priority, top wins (engine.PRIORITY, the one place it's written): BLACKOUT > MASTER off > STANDBY > DRUM > held Look >
between songs > Autopilot. STANDBY needs MASTER on (the kick light keeps its exemption and shows the standby colour),
suspends DRUM without touching it, is never ended by drum hits / count-ins / setlist changes / between-songs gaps, keeps
the Autopilot waiting underneath, and comes back to what was playing (or the next look). Settings are per rig (format
22), refused under gig lock; the key and the MIDI actions work under it."""

import copy
import itertools
import shutil
import time

import mido
import pytest
import yaml
from test_autopilot import SHOWS, app, run  # noqa: F401 - pytest fixture
from test_v21_page import Port, hx, post  # noqa: F401 - pytest fixture
from test_web import CLAUDE, running  # noqa: F401 - pytest fixture

from dmx_suite import versions
from dmx_suite.claude_tools import DmxTools
from dmx_suite.engine import PRIORITY, active_layers, top_layer
from dmx_suite.fade import Crossfade
from dmx_suite.fixtures import ConfigError
from dmx_suite.look import parse_look
from dmx_suite.midi.map import ACTIONS, AUTOPILOT_ACTIONS, Mapping
from dmx_suite.standby import DEFAULTS, merge_standby, parse_standby
from dmx_suite.store import LockedError, ShowStore, StoreError
from dmx_suite.versions import FORMAT, upgrade

from conftest import Clock
from rulecheck import _emitters, build, rule_matrix

BAND = "0.05_band"
HELD = {"fixtures": {"mh_a": {"colour": [1, 1, 1], "pan": 0.5, "tilt": 0.5}, "bars": {"colour": [1, 1, 1]},
                     "wash": {"colour": [1, 1, 1]}, "kick": {"colour": [1, 1, 1]}}}
STANDBY = {"fixtures": {"mh_a": {"colour": [1, 0, 1], "pan": 0.5, "tilt": 0.5}, "bars": {"colour": [1, 0, 1]},
                        "wash": {"colour": [1, 0, 1]}, "kick": {"colour": [1, 0, 1]}}}
BASE = [0, 255, 0]  # conftest LOOK: bars green
WHITE, MAGENTA, DARK = [255, 255, 255], [255, 0, 255], [0, 0, 0]


def rgb(view, fid="bar_1"):
    return [view(fid, r, 0) for r in ("red", "green", "blue")]


def kick(view):
    return [view("kick", r) for r in ("red", "green", "blue")]


def _const(e, data):
    lk = parse_look(data, e.rig.patch)
    return lambda now, lk=lk: lk


# ------------------------------------------------------------------ §6.1 the priority table (output layer)


def test_priority_order_is_the_brief():
    assert PRIORITY == ("blackout", "master_off", "standby", "drum", "held_look", "between", "autopilot")
    for combo in itertools.product((False, True), repeat=7):
        on = dict(zip(PRIORITY, combo))
        want = next((k for k in PRIORITY if on[k]), "show")
        assert top_layer(**on) == want
        assert active_layers(**on) == [k for k in PRIORITY if on[k]]


@pytest.mark.parametrize("blackout, master, standby, drum, held", list(itertools.product((False, True), repeat=5)))
def test_every_combination_gives_the_brief_order(blackout, master, standby, drum, held):
    e, view, clock = build(BAND)
    if held:  # a held Look is what plays underneath (the Autopilot's look source)
        e.set_source(_const(e, HELD))
    e.set_drum(drum)
    e.set_master(master)
    e.set_blackout(blackout)
    if standby:
        e.set_standby(_const(e, STANDBY), None, 2, "Break", 0.0)
    hit = e.flash(["bar_1", "kick"], 127)  # a drum hit on a drum light
    e.tick()
    top = top_layer(blackout=blackout, master_off=not master, standby=standby, drum=drum and master, held_look=held)
    assert e.layers(held_look=held)[:1] == ([top] if top != "show" else [])
    under = WHITE if held else BASE
    if top == "blackout":
        assert rgb(view) == DARK and kick(view) == DARK and not hit
    elif top == "master_off":  # dark but the kick light, which shows what plays at the top (standby colour)
        assert rgb(view) == DARK and not hit
        assert kick(view) == (MAGENTA if standby else WHITE if held else [255, 128, 0])
    elif top == "standby":  # the standby scene on every light, drum hits ignored (DRUM suspended)
        assert rgb(view) == MAGENTA and rgb(view, "bar_2") == MAGENTA and not hit
        assert e.drum is drum and e.drum_live is False
    elif top == "drum":  # drum lights dark but the hit, which shows the look underneath
        assert hit and rgb(view) == under and rgb(view, "bar_2") == DARK
    else:  # held Look or the show
        assert rgb(view) == under


def test_standby_keeps_the_rules_under_both_profiles():
    def act(e, clock):
        e.set_standby(_const(e, STANDBY), None, 1, "Pre-show", 0.5)
    rule_matrix(act, seconds=2.0)


def test_master_off_with_standby_all_dark_but_the_kick_light_in_the_standby_colour():
    e, view, clock = build(BAND)
    e.set_standby(_const(e, STANDBY), None, 2, "Break", 0.0)
    e.set_master(False)
    e.tick()
    for fid in ("mh_a", "bar_1", "bar_2", "wash", "uk"):
        assert not any(_emitters(e, fid)), fid
    assert kick(view) == MAGENTA
    e.set_master(True)  # MASTER back: the standby scene everywhere
    e.tick()
    assert rgb(view) == MAGENTA


def test_grand_master_still_scales_the_standby_scene():
    e, view, clock = build("generic")
    e.set_standby(_const(e, STANDBY), None, 2, "Break", 0.0)
    e.set_grand(0.5, instant=True)
    e.tick()
    assert 120 <= view("bar_1", "red", 0) <= 135 and view("bar_1", "green", 0) == 0


def test_override_holds_wait_under_standby():
    from dmx_suite.busk import Override

    e, view, clock = build(BAND)
    e.hold(Override("o", "colour", frozenset({"bar_1"}), colour={"red": 1.0, "green": 1.0, "blue": 1.0}))
    e.tick()
    assert rgb(view) == WHITE
    e.set_standby(_const(e, STANDBY), None, 2, "Break", 0.0)
    assert rgb(view) == MAGENTA and e.held()  # kept, not shown
    e.end_standby(0.0)
    assert rgb(view) == WHITE


# ------------------------------------------------------------------ §6.3 DRUM suspended


def test_drum_on_and_standby_hits_do_nothing_then_drum_works_again(app):
    e = app.engine
    assert e.set_drum(True)
    app.set_standby(True)
    st = app.standby_status()
    assert st["standby"] and st["drum_suspended"] and e.drum is True
    lights = sorted(e.rig.drum_lights)
    assert not e.flash(lights[:2], 127) and not e.flashes
    app.router.map.add(Mapping("note", 10, 38, "flash", {"fixtures": lights[:1]}))
    assert "STANDBY" in app.router.handle_mido(mido.Message("note_on", channel=9, note=38, velocity=120), "TD-25")
    app.set_standby(False)
    assert e.drum is True and not app.standby_status()["drum_suspended"]
    assert e.flash(lights[:2], 127) and e.flashes  # DRUM as it was, untouched


# ------------------------------------------------------------------ §6.4 no auto exit


def _setlist(app):
    data = {"name": "Gig", "songs": [{"name": "One", "scene": "blue_chase", "send": ["hx.blink"]},
                                     {"name": "Two", "scene": "blue_chase", "send": ["hx.blink"]}]}
    app.store.put("setlist", "gig", data)
    app.reload()


def test_nothing_but_the_controls_ends_standby(app):
    ap = app.autopilot
    app.ride_action("autopilot", {"state": "on"})
    run(app, 1)
    app.set_standby(True)
    n = len(ap.decisions)
    # drum hits with a count-in, then a long gap (between songs), then hits again (song start)
    run(app, 20, drums=lambda t: app.bus.add("x", ["snare", "activity", "count_in"], 0.9, t))
    run(app, 60)
    run(app, 10, drums=lambda t: app.bus.add("x", ["kick", "activity"], 0.9, t))
    app.ctl.next_song() if app.ctl.setlist else None
    assert app.engine.standby is not None and len(ap.decisions) == n  # the Autopilot waited: no look changes
    assert ap.paused and not ap.st.between
    app.ride_action("standby_toggle", {})
    assert app.engine.standby is None and not ap.paused


def test_setlist_next_and_gear_messages_wait(hx):
    app, url, root, port = hx
    for mid, n in (("blink", 5),):
        st, r = post(url, {"action": "put_message", "gear": "hx", "message": mid,
                           "value": {"name": mid, "parts": [{"type": "pc", "number": n}]}})
        assert st == 200, r
    _setlist(app)
    app.ctl.load_setlist("gig")
    sent = [m for m in port.got if m.type == "program_change"]
    app.set_standby(True)
    app.ctl.next_song()  # the setlist moves on underneath; STANDBY stays and no gear message goes
    assert app.engine.standby is not None and app.ctl.song == 1
    assert [m for m in port.got if m.type == "program_change"] == sent
    assert any("STANDBY on" in e.result for e in app.midi_out_monitor.entries)


def test_autopilot_clocks_paused_and_moved_on(app):
    ap = app.autopilot
    app.ride_action("autopilot", {"state": "on"})
    run(app, 1)
    left = ap.st.next_change - app.t.t
    app.set_standby(True)
    run(app, 300)
    app.set_standby(False)
    assert ap.st.next_change - app.t.t == pytest.approx(left, abs=0.3)


# ------------------------------------------------------------------ §6.5 exit: resume / next


def test_exit_resume_puts_back_the_same_look_palette_and_held_look(app):
    ap = app.autopilot
    app.ride_action("autopilot", {"state": "on"})
    run(app, 1)
    app.hold_look("band_groove")
    run(app, 10)  # the hold's fade has settled
    pick, held = app.ride_pick.to_dict(), ap.st.held_look
    source = app.engine.source
    app.set_standby(True)
    run(app, 120, drums=lambda t: app.bus.add("x", ["snare", "activity"], 0.9, t))
    app.set_standby(False)
    assert app.ride_pick.to_dict() == pick and ap.st.held_look == held and ap.st.hold
    assert app.engine.source is source
    run(app, 4)  # the fade back finished: what plays is the held look's frame
    assert app.engine._standby_out is None and app.engine.look == app.engine._under(app.t.t)


def test_exit_next_plays_a_new_look(app):
    ap = app.autopilot
    app.save_standby({"on_exit": "next"})
    app.ride_action("autopilot", {"state": "on"})
    run(app, 1)
    pick = app.ride_pick.to_dict()
    app.set_standby(True)
    run(app, 5)
    app.set_standby(False)
    assert ap.decisions[-1].trigger == "standby_exit" and app.ride_pick.to_dict() != pick
    assert isinstance(app.engine._standby_out, Crossfade)  # fading over the rig's fade out


# ------------------------------------------------------------------ §6.6 slots, MIDI, gig lock


def test_slot_swap_while_on_crossfades(app):
    e = app.engine
    app.set_standby(True, 1)
    run(app, 3)
    assert e.standby.slot == 1 and not isinstance(e.standby.shown, Crossfade)
    since = e.standby.since
    app.set_standby(True, 3)
    assert e.standby.slot == 3 and isinstance(e.standby.shown, Crossfade) and e.standby.since == since
    a = e.standby.shown.old(app.t.t)
    run(app, 1)  # half way through the 2 s fade in
    mid = e.look
    run(app, 1.5)
    assert not isinstance(e.standby.shown, Crossfade)
    assert mid != a or mid != e.look


@pytest.mark.parametrize("seq, want", [
    ([1], 1), ([1, 3], 3), ([1, 1], None), ([2, 4, 4], None), ([4, 2], 2)])
def test_slot_actions(app, seq, want):
    for n in seq:
        app.ride_action(f"standby_slot_{n}", {})
    sb = app.engine.standby
    assert (sb.slot if sb else None) == want


def test_midi_toggle_and_slots_under_gig_lock_settings_refused(app):
    assert {"standby_toggle", "standby_slot_1", "standby_slot_4"} <= set(ACTIONS) & AUTOPILOT_ACTIONS
    app.set_gig_lock(True)
    app.router.map.add(Mapping("note", 1, 60, "standby_toggle", {}))
    app.router.map.add(Mapping("note", 1, 61, "standby_slot_3", {}))
    note = lambda n: app.router.handle_mido(mido.Message("note_on", channel=0, note=n, velocity=100), "FCB1010")  # noqa: E731
    note(60)
    assert app.engine.standby is not None and app.engine.standby.slot == app.standby_cfg().default
    note(61)
    assert app.engine.standby.slot == 3
    note(61)
    assert app.engine.standby is None
    with pytest.raises(LockedError):
        app.save_standby({"fade_in": 1.0})
    app.set_gig_lock(False)
    app.save_standby({"fade_in": 1.0})
    assert app.standby_cfg().fade_in == 1.0


def test_mcp_set_standby_under_gig_lock_and_settings_refused(running):
    app, url, root = running
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    app.set_gig_lock(True)
    assert t.set_standby(True, 2).startswith("STANDBY on")
    assert app.engine.standby.slot == 2
    with pytest.raises(StoreError):
        t.save_standby_settings(fade_out=5)
    assert "STANDBY off" in t.set_standby(False)
    app.set_gig_lock(False)
    out = t.save_standby_settings(slots={1: {"name": "Doors", "look": {"scene": "blue_chase"}}}, default=1, fade_out=5)
    assert "1. Doors" in out and app.standby_cfg().default == 1 and app.standby_cfg().slot(1)["look"] == {"scene": "blue_chase"}
    t.set_standby(True)
    np = yaml.safe_load(t.now_playing())
    assert np["standby"] and np["standby_slot"] == 1 and np["standby_name"] == "Doors" and np["standby_scene"]
    assert np["standby_for_s"] is not None and np["drum_suspended"] is False
    st = yaml.safe_load(t.autopilot_status(1))["status"]
    assert st["standby"] and st["standby_slot"] == 1 and st["standby_paused"] is False  # the Autopilot is off


def test_api_settings_and_status(running):
    from test_web import call

    app, url, root = running
    st, r = call(url + "/api/standby")
    assert st == 200 and r["config"]["default"] == 2 and r["standby"] is False
    st, r = call(url + "/api/standby", "POST", {"action": "settings", "settings": {"fade_in": 99}})
    assert st == 400 and "0-30" in r["error"]
    st, r = call(url + "/api/standby", "POST", {"action": "settings", "settings": {"slots": {2: {"look": {"scene": "nope"}}}}})
    assert st == 400 and "no scene" in r["error"]
    st, r = call(url + "/api/standby", "POST", {"action": "slot", "slot": 4})
    assert st == 200 and r["standby_slot"] == 4
    st, s = call(url + "/api/state")
    assert s["standby"]["standby"] and s["standby"]["slots"][3] == "House" and s["priority"]["top"] == "standby"


# ------------------------------------------------------------------ §6.7 start in STANDBY


def test_start_in_standby_once_dmx_connects(app, monkeypatch):
    app.save_standby({"startup": "standby", "default": 3})
    up = {"ok": False}
    monkeypatch.setattr(app, "output_connected", lambda: up["ok"])
    app.start_up("autopilot_low")
    assert app.waiting_for_output and app.engine.standby is None
    up["ok"] = True
    end = time.monotonic() + 5
    while app.engine.standby is None and time.monotonic() < end:
        time.sleep(0.05)
    assert app.engine.standby is not None and app.engine.standby.slot == 3 and app.autopilot.st.on


def test_start_up_autopilot_low_by_default(app):
    app.start_up("autopilot_low")
    assert app.engine.standby is None and app.autopilot.st.on


# ------------------------------------------------------------------ §6.8 files: restart, old rigs, checks


def test_settings_survive_restart(app, tmp_path):
    from dmx_suite.app import App
    from dmx_suite.output import LogDriver
    from dmx_suite.showfiles import load_show

    slots = copy.deepcopy(DEFAULTS["slots"])
    slots[0] = {"name": "Doors", "look": {"scene": "opera"}}
    app.save_standby({"slots": slots, "default": 1, "fade_in": 0.5, "fade_out": 6, "on_exit": "next",
                      "startup": "standby"})
    b = App(load_show(app.files.root), [LogDriver()], log_dir=tmp_path / "logs2", clock=Clock())
    assert b.standby_cfg().to_dict() == {"slots": slots, "default": 1, "fade_in": 0.5, "fade_out": 6.0,
                                         "on_exit": "next", "startup": "standby"}


def test_old_rig_loads_with_defaults_and_upgrades_to_22(tmp_path):
    assert FORMAT >= 22
    old = {"version": 21, "name": "r", "profile": "0.05_band", "haze": {"enabled": True}}
    new = upgrade(copy.deepcopy(old), "rig")
    assert new["standby"] == DEFAULTS and new["haze"]["pause_standby"] is False
    assert parse_standby(new["standby"]).to_dict() == parse_standby(None).to_dict()
    assert "standby" not in old and upgrade({"version": 21, "name": "r"}, "rig")["standby"] == DEFAULTS
    kept = {"version": 21, "name": "r", "standby": {"default": 4}}
    assert upgrade(kept, "rig")["standby"] == {"default": 4}  # a block already there is kept as it is
    # the start-up upgrade writes it back, original backed up
    root = tmp_path / "shows"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups", ".state.json"))
    rig = root / "rigs" / "small.yaml"
    data = yaml.safe_load(rig.read_text(encoding="utf-8"))
    data["version"] = 21
    data.pop("standby")
    data["haze"].pop("pause_standby")
    rig.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    versions.NOTES.clear()
    ShowStore(root).upgrade()
    back = yaml.safe_load(rig.read_text(encoding="utf-8"))
    assert back["version"] == FORMAT and back["standby"]["slots"][1]["name"] == "Break"
    assert back["haze"]["pause_standby"] is False


@pytest.mark.parametrize("bad, msg", [
    ({"slots": [{"name": "x", "look": {"scene": "a"}}]}, "4 slots"),
    ({"default": 5}, "slot 1-4"),
    ({"fade_in": -1}, "0-30"),
    ({"on_exit": "later"}, "resume or next"),
    ({"startup": "show"}, "autopilot_low or standby"),
    ({"slots": [{"name": "a", "look": {"colour": "nope"}}] * 4}, "unknown FX"),
    ({"slots": [{"name": "a", "look": {"scene": "a", "colour": "static"}}] * 4}, "on its own"),
    ({"colour": 1}, "settings are"),
])
def test_bad_settings_refused(bad, msg):
    with pytest.raises(ConfigError, match=msg):
        parse_standby(bad)


def test_merge_changes_some_slots():
    out = merge_standby(None, {"slots": {"3": {"name": "Encore"}}, "default": 3})
    assert out["slots"][2]["name"] == "Encore" and out["slots"][2]["look"] == DEFAULTS["slots"][2]["look"]
    assert out["default"] == 3
    with pytest.raises(ConfigError, match="slot"):
        merge_standby(None, {"slots": {"9": {"name": "x"}}})


def test_haze_link_pauses_haze_off_by_default(app):
    e = app.engine
    e.haze.set_mode("manual", e.clock())
    app.set_standby(True)
    e.tick()
    assert e.haze_status().level > 0 and e.haze_status().paused is None  # untouched by default (rule 5)
    e.haze.cfg.pause_standby = True
    e.tick()
    assert e.haze_status().paused == "standby" and e.haze_status().output_on is False
    app.set_standby(False)
    e.tick()
    assert e.haze_status().paused is None


def test_standby_scene_plays_as_authored_no_darkness(app):
    app.darkness.set(0.8, "slider")
    app.save_standby({"slots": {2: {"look": {"scene": "blue_chase"}}}})
    app.set_standby(True)
    sb = app.engine.standby
    assert sb.scene is app.files.scenes["blue_chase"] and sb.label == app.files.scenes["blue_chase"].name
    assert getattr(sb.source, "darkness", None) is None
