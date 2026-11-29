# ruff: noqa: F811 - pytest fixtures imported from test_autopilot are used as arguments
"""v10 item 12 "Editing an FX or its priority turns the Autopilot off": an edit to the rig's `autopilot:` block is
applied live (no rig swap, no replay); any other rig edit rebuilds the Ride / Autopilot look in place. Only a real
hand pick turns the Autopilot off."""

from test_autopilot import app, run  # noqa: F401 - pytest fixture

from dmx_suite.fxbanks import Pick


def on(a):
    a.autopilot.set_on(True, a.t.t)
    run(a, 3)
    assert a.autopilot.st.on and a.ctl.mode == "ride"
    return a.autopilot.st.pick


def test_fx_settings_edit_keeps_the_autopilot(app):
    a = app
    pick = on(a)
    item = pick.colour or "colour_chase"
    swapped = []
    a.engine.swap_rig = lambda *x: swapped.append(x)  # an autopilot-only edit never swaps the rig
    a.save_fx(item, {"priority": 4})
    assert not swapped
    assert a.autopilot.st.on and a.ctl.mode == "ride"
    assert a.autopilot.st.pick == pick
    assert a.autopilot.cfg["fx"][item]["priority"] == 4
    assert a.engine.rig.autopilot["fx"][item]["priority"] == 4


def test_priority_and_palette_settings_and_timing(app):
    a = app
    pick = on(a)
    clock = a._ride_player.clock(a.t.t)
    a.set_fx_priority(pick.colour or "colour_chase", 5)
    a.set_fx_priority(pick.palette, 2, palette=True)
    a.save_autopilot({"timing": "staggered"})
    assert a.autopilot.st.on and a.ctl.mode == "ride"
    assert a.autopilot.cfg["timing"] == "staggered"
    assert a._ride_player.clock(a.t.t) >= clock  # rebuilt on its own clock, not restarted


def test_rig_edit_keeps_the_autopilot(app):
    a = app
    on(a)
    data = a.store.read("rig", a.names[0])
    data["release_fade_s"] = 0.25  # a real rig change: swapped in live
    a.store.put("rig", a.names[0], data, "test")
    notes = a.reload()
    assert any("updated live" in n for n in notes)
    assert a.autopilot.st.on and a.ctl.mode == "ride"
    assert a._ride_live() is not None


def test_patch_edit_keeps_the_autopilot(app):
    a = app
    on(a)
    data = a.store.read("fixtures", "fixtures")
    for f in data["fixtures"]:
        if f["id"] == "kick":
            f["address"] = 200
    a.store.put("fixtures", "fixtures", data, "test")
    a.reload()
    assert a.autopilot.st.on and a.ctl.mode == "ride"


def test_hand_picked_ride_look_survives_an_edit(app):
    a = app
    a.ride_play({"colour": "rainbow", "palette": "warm"}, by="ride")
    a.save_autopilot({"timing": "staggered"})
    live = a._ride_live()
    assert live is not None and live[0].colour == "rainbow"


def test_hand_pick_still_turns_it_off(app):
    a = app
    on(a)
    a.ctl.select_scene(next(iter(a.files.scenes)))
    assert not a.autopilot.st.on


def test_between_scene_survives_a_rig_edit(app):
    a = app
    on(a)
    key = next(iter(a.files.scenes))
    a._autopilot_scene(key, 0.0)
    data = a.store.read("rig", a.names[0])
    data["release_fade_s"] = 0.3
    a.store.put("rig", a.names[0], data, "test")
    a.reload()
    assert a.autopilot.st.on and a.ctl.mode == "ride"
    assert a._ride_scene[0] == key
    assert isinstance(Pick(), Pick)
