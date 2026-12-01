# ruff: noqa: F811 - pytest fixtures imported from test_autopilot are used as arguments
"""v15 Part B (item 5): saved looks held. A held look stops the Autopilot changing the look until it's exited; every
exit point goes back to the Autopilot (or, with the Autopilot off, to what was playing before); Hold off while a look
is held is an exit (review 1); "This song" ends at the next between-songs gap and "1 look" after the set's time;
MASTER, DRUM, haze and the rules are untouched (both profiles); Claude can hold / exit but not under gig lock."""

import shutil

import pytest
import yaml
from test_autopilot import SHOWS, app, run  # noqa: F401 - pytest fixture
from test_v6_darkness import running  # noqa: F401 - pytest fixture

from conftest import Clock
from rulecheck import _haze, check_frame


def _on(app):
    app.ride_action("autopilot", {"state": "on"})
    run(app, 1)


def _clear(app):
    ap = app.autopilot
    return ap.st.held_look is None and not ap.st.hold


def test_hold_stops_changes_and_reports_status(app):
    _on(app)
    ap = app.autopilot
    app.hold_look("band_groove")
    pick = app.ride_pick.to_dict()
    assert ap.st.hold and ap.st.held_look == "band_groove"
    n = len(ap.decisions)
    run(app, 600, step=0.5, drums=lambda t: app.bus.add("x", ["snare", "activity"], 0.9, t))  # 10 min with drums
    assert len(ap.decisions) == n and app.ride_pick.to_dict() == pick
    st = ap.status(app.t.t)
    assert st["held_look"] == "band_groove" and st["held_name"] and st["hold_mode"] == "exit" and st["held_for_s"] >= 599


@pytest.mark.parametrize("how", ["exit", "hold_off", "hold_toggle", "next", "mood", "autopilot_off", "tile_swap_then_exit"])
def test_every_exit_point(app, how):
    _on(app)
    ap = app.autopilot
    app.hold_look("band_groove")
    n = len(ap.decisions)
    if how == "exit":
        app.ride_action("look_exit", {})
    elif how == "hold_off":  # review 1: Hold off = exit, so the banner and the state agree
        app.ride_action("hold", {"on": False})
    elif how == "hold_toggle":
        app.ride_action("hold", {})
    elif how == "next":
        app.ride_action("look_next", {})
    elif how == "mood":
        app.ride_action("mood", {"mood": "high"})
    elif how == "autopilot_off":
        app.ride_action("autopilot", {"state": "off"})
    elif how == "tile_swap_then_exit":
        app.ride_action("look_hold", {"preset": "cool_drift"})
        assert ap.st.held_look == "cool_drift" and ap.st.hold
        app.ride_action("look_exit", {})
    assert _clear(app), how
    if how != "autopilot_off":
        assert ap.st.on and len(ap.decisions) > n  # the Autopilot is choosing again (a new look now)
        run(app, 1)
        assert not ap.st.hold


def test_hold_pedal_on_without_a_look_is_unchanged(app):
    _on(app)
    app.ride_action("hold", {"on": True})
    assert app.autopilot.st.hold and app.autopilot.st.held_look is None
    app.ride_action("hold", {"on": False})
    assert not app.autopilot.st.hold


def test_midi_look_exit_under_gig_lock(app):
    import mido

    from dmx_suite.midi.map import ACTIONS, AUTOPILOT_ACTIONS, Mapping

    assert "look_exit" in ACTIONS and "look_exit" in AUTOPILOT_ACTIONS and "look_hold" in AUTOPILOT_ACTIONS
    _on(app)
    app.hold_look("fire_wave")
    app.set_gig_lock(True)  # a pedal still gets out of a held look
    app.router.map.add(Mapping("note", 10, 90, "look_exit", {}))
    app.router.handle_mido(mido.Message("note_on", channel=9, note=90, velocity=100), "TD-25")
    assert _clear(app)
    assert "look_exit" in app.catalogue()["actions"]


@pytest.mark.parametrize("before", ["show", "scene", "static"])
def test_autopilot_off_exit_returns_to_what_was_playing(app, before):
    """Review 2: held with the Autopilot off, exit puts back the show / scene / static look, not the Autopilot."""
    if before == "show":
        app.ctl.select_show("band", "mid")
    elif before == "scene":
        app.ctl.select_scene(next(iter(app.files.scenes)))
    else:
        app.ctl.select_look()
    want = (app.ctl.mode, getattr(app.ctl.show, "key", None), app.ctl.set_name, app.ctl.scene_key)
    app.hold_look("band_groove")
    assert app.ctl.mode == "ride" and not app.autopilot.st.on
    app.exit_look()
    assert _clear(app) and not app.autopilot.st.on
    assert (app.ctl.mode, getattr(app.ctl.show, "key", None), app.ctl.set_name, app.ctl.scene_key) == want


def test_autopilot_off_swap_keeps_the_first_thing_playing(app):
    app.ctl.select_show("band", "low")
    app.hold_look("band_groove")
    app.hold_look("cool_drift")  # swap: the show from before the first look is still what comes back
    app.exit_look()
    assert app.ctl.mode == "show" and app.ctl.set_name == "low"


def test_picking_a_show_by_hand_ends_the_hold(app):
    app.hold_look("band_groove")
    app.ctl.select_show("band", "low")
    assert _clear(app)


def test_this_song_ends_at_the_between_songs_gap(app):
    _on(app)
    ap = app.autopilot
    assert ap.cfg["between"]["on"]
    app.hold_look("band_groove", "song")
    run(app, 30, drums=lambda t: app.bus.add("x", ["snare", "activity"], 0.9, t))  # the song plays: still held
    assert ap.st.held_look == "band_groove"
    run(app, ap.cfg["between"]["gap_s"] + 1)  # the gap
    assert _clear(app) and ap.st.between  # the between-songs look follows


def test_one_look_ends_after_the_sets_time(app):
    _on(app)
    ap = app.autopilot
    app.ride_action("mood", {"mood": "mid"})  # a set picked by hand, so the drums can't change the look time
    app.ride_action("look_hold", {"preset": "band_groove", "mode": "look"})
    t = float(ap.cfg["moods"][ap.st.mood])
    run(app, t - 2, drums=lambda x: app.bus.add("x", ["activity"], 0.9, x))
    assert ap.st.held_look == "band_groove"
    run(app, 3, drums=lambda x: app.bus.add("x", ["activity"], 0.9, x))
    assert _clear(app) and ap.st.on


def test_hold_mode_and_bad_values(app):
    app.hold_look("band_groove")
    app.ride_action("look_mode", {"mode": "song"})
    assert app.autopilot.st.hold_mode == "song"
    with pytest.raises(ValueError):
        app.ride_action("look_mode", {"mode": "forever"})
    with pytest.raises(ValueError):
        app.hold_look("nope")
    assert app.exit_look() and app.exit_look() == "no saved look held"


def test_gig_lock_band_controls_work(app):
    _on(app)
    app.set_gig_lock(True)
    app.ride_action("look_hold", {"preset": "band_groove"})
    assert app.autopilot.st.held_look == "band_groove"
    app.ride_action("look_exit", {})
    assert _clear(app)


def test_presets_file_and_setlists_unchanged(app):
    before = (app.files.root / "presets.yaml").read_text(encoding="utf-8") if (app.files.root / "presets.yaml").exists() else None
    _on(app)
    app.hold_look("band_groove")
    app.exit_look()
    after = (app.files.root / "presets.yaml").read_text(encoding="utf-8") if (app.files.root / "presets.yaml").exists() else None
    assert before == after


@pytest.mark.parametrize("profile", ["0.05_band", "generic"])
def test_rules_master_drum_haze_untouched(tmp_path, profile):
    from dmx_suite.app import App
    from dmx_suite.output import LogDriver
    from dmx_suite.showfiles import load_show

    root = tmp_path / "shows"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups"))
    p = root / "rigs" / "full.yaml"
    rig = yaml.safe_load(p.read_text(encoding="utf-8"))
    rig["profile"] = profile
    p.write_text(yaml.safe_dump(rig))
    clock = Clock()
    a = App(load_show(root), [LogDriver()], log_dir=tmp_path / "logs", clock=clock)
    a.engine.tick()
    a.engine.haze.set_mode("manual", clock.t)  # haze on: a held look may not change it (rule 5)
    a.engine.tick()
    haze0 = _haze(a.engine)
    master0 = a.engine.master
    a.ride_action("autopilot", {"state": "on"})
    a.hold_look("neon_hits")
    for k in range(80):
        clock.advance(0.1)
        a.autopilot.tick(clock.t)
        a.engine.tick()
        check_frame(a.engine, haze0, f"{profile} held k={k}")
    assert a.engine.master == master0
    if a.engine.rig.profile.master_gate:  # MASTER off still blacks out the rig with a look held
        a.engine.set_master(False)
        for k in range(10):
            clock.advance(0.1)
            a.engine.tick()
            check_frame(a.engine, haze0, f"{profile} master off k={k}")
        assert a.autopilot.st.held_look == "neon_hits"
    a.exit_look()
    clock.advance(0.1)
    a.engine.tick()
    check_frame(a.engine, haze0, f"{profile} after exit")


def test_claude_look_tools(running):
    from dmx_suite.claude_tools import DmxTools
    from dmx_suite.store import StoreError

    app, url, root, claude = running
    t = DmxTools(shows=root, url=url, token=claude)
    assert "holding" in t.set_autopilot(look="band_groove", hold="song")
    assert app.autopilot.st.held_look == "band_groove" and app.autopilot.st.hold_mode == "song"
    assert "back" in t.set_autopilot(look="exit")
    assert app.autopilot.st.held_look is None
    app.set_gig_lock(True)
    with pytest.raises(StoreError, match="gig lock"):
        t.set_autopilot(look="band_groove")
    assert app.autopilot.st.held_look is None
    assert t.set_autopilot(55).startswith("darkness 55")  # darkness still a live control under gig lock
