# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v12.1 item 6: the haze controller behind the Haze tab and the HAZE button - Auto presets (switching keeps Auto
on, next pulse uses it), Less / More (step and clamp), variation, start delay, minimum gap, warm-up, auto-off,
linking (off by default), the machine fixture and minimum useful level, on-time; settings save and survive a
restart; MIDI haze_toggle / preset / next / prev / more / less under gig lock; scenes still never set haze."""

import mido
import pytest
import yaml
from test_web import CLAUDE, call, running  # noqa: F401 - pytest fixture

from dmx_suite.haze import Haze, HazeMode
from dmx_suite.midi.map import Mapping
from dmx_suite.rig import STARTER_PRESETS, HazeConfig, parse_haze


def cfg(**kw):
    base = dict(level=0.5, boost_level=1.0, pulse_on_s=5, pulse_every_s=60, boost_s=0, max_on_s=60, rest_s=30,
                boost_cooldown_s=10, auto_off_s=0)
    base.update(kw)
    return HazeConfig(**base)


def first_pulse_after(h, start, end, step=0.05):
    t = start
    while t < end:
        if h.tick(t) > 0:
            return t
        t += step
    return None


def test_starters_and_linking_off_by_default():
    c = parse_haze({})
    assert c.mood_link is False and c.pause_between is False and c.pause_blackout is False
    h = Haze(c, 0)
    assert [p["name"] for p in h.presets][:3] == ["Light", "Medium", "Heavy"] and len(h.presets) == len(STARTER_PRESETS)


def test_preset_switch_in_auto_keeps_auto_and_next_pulse_uses_it():
    h = Haze(cfg(), 0)
    h.set_mode("pulse", 0)
    assert h.tick(0) == 0.5  # first pulse at once
    h.tick(6)
    h.apply_preset("Heavy", 10)  # pulse 70 % for 8 s every 60 s +/- 10 %
    assert h.mode == HazeMode.PULSE and h.preset == "Heavy" and not h.modified
    nxt = h.status(10).next_pulse_in_s
    assert 54 - 1e-6 <= nxt <= 66 + 1e-6  # the countdown starts again from now with Heavy's interval
    t = first_pulse_after(h, 10.05, 100)
    assert t is not None and abs((t - 10) - nxt) < 0.1
    assert h.tick(t + 0.1) == pytest.approx(0.7)
    assert h.status(t + 0.1).pulse_left_s == pytest.approx(7.9, abs=0.15)


def test_less_more_step_and_clamp():
    h = Haze(cfg(min_useful=0.2, pulse_level=0.5), 0)
    h.nudge(+1, 0)
    assert h.cfg.pulse_every_s == pytest.approx(60 / 1.15, abs=0.01) and h.pulse_level == pytest.approx(0.6) and h.modified
    for _ in range(40):
        h.nudge(+1, 0)
    assert h.pulse_level == 1.0 and h.cfg.pulse_every_s >= h.cfg.pulse_on_s + 0.2
    for _ in range(40):
        h.nudge(-1, 0)
    assert h.pulse_level == pytest.approx(0.2)  # never below the machine's minimum useful level
    h.apply_preset("Light", 1)
    assert not h.modified  # picking a preset clears "modified"


def test_variation_start_delay_and_min_gap():
    h = Haze(cfg(variation_pct=20, start_delay_s=8), 0)
    h.set_mode("pulse", 0)
    assert h.tick(1) == 0 and h.status(1).next_pulse_in_s == pytest.approx(7)
    gaps, last = [], None
    t = 0.0
    while t < 2000:
        on = h.tick(t) > 0
        if on and last is not None and not last[1]:
            gaps.append(t - last[0])
        if last is None or on != last[1]:
            last = (t, on)
        t += 0.1
    gaps = gaps[1:]  # the first is the start delay
    assert all(60 * 0.8 - 5 - 1 < g < 60 * 1.2 - 5 + 1 for g in gaps) and max(gaps) - min(gaps) > 5  # interval varies +/- 20 %
    g = Haze(cfg(min_gap_s=30, pulse_on_s=5, pulse_every_s=10), 0)
    g.set_mode("pulse", 0)
    starts, prev = [], False
    for i in range(0, 2000):
        now = i * 0.1
        on = g.tick(now) > 0
        if on and not prev:
            starts.append(now)
        prev = on
    assert all(b - a >= 35 - 0.2 for a, b in zip(starts, starts[1:]))  # 5 s on + 30 s minimum gap


def test_warm_up_auto_off_and_min_useful():
    h = Haze(cfg(warm_up_s=20, min_useful=0.3, level=0.1, auto_off_s=60), 0)
    h.toggle_manual(0)
    assert h.tick(10) == 0 and h.status(10).warm_left_s == pytest.approx(10)
    assert h.tick(20.1) == pytest.approx(0.3)  # warm; below the useful level -> raised to it
    assert h.tick(59) > 0 and h.tick(60.1) == 0 and h.mode == HazeMode.OFF


def test_max_on_and_rest_and_on_time():
    h = Haze(cfg(max_on_s=10, rest_s=5), 0)
    h.toggle_manual(0)
    for i in range(0, 101):
        h.tick(i * 0.1)
    assert h.tick(10.0) == 0 and h.status(10.0).rest_left_s == pytest.approx(5)
    assert h.tick(15.1) > 0
    assert 9.5 < h.on_time_s < 10.5


def test_linking_moods_and_pauses():
    ctx = {"mood": "high", "between": False, "blackout": False}
    h = Haze(cfg(mood_link=True, mood_every={"low": 2.0, "mid": 1.0, "high": 0.5}, pause_between=True,
                 pause_blackout=True), 0)
    h.context = lambda: ctx
    h.set_mode("pulse", 0)
    h.tick(0)
    h.tick(6)
    assert h.status(6).next_pulse_in_s == pytest.approx(24)  # 60 s x 0.5 in High
    ctx["between"] = True
    assert h.tick(30.1) == 0 and h.status(30.1).paused == "between"
    ctx["between"] = False
    h.toggle_manual(31)
    ctx["blackout"] = True
    assert h.tick(32) == 0
    assert h.boost_press(32) and h.tick(33) == 1.0  # boost still works (a deliberate press)


def test_toggle_uses_the_default_mode():
    h = Haze(cfg(default_mode="off"), 0)
    assert h.toggle(0) == HazeMode.PULSE  # default off -> Auto
    assert h.toggle(1) == HazeMode.OFF
    m = Haze(cfg(default_mode="manual"), 0)
    m.stop(0)
    assert m.toggle(0) == HazeMode.MANUAL


def test_machine_fixture_and_settings_round_trip(running):
    app, url, root = running
    hz = [f.id for f in app.engine.rig.patch.fixtures.values() if f.type.kind.value == "haze"]
    assert hz
    changes = {"variation_pct": 12, "start_delay_s": 3, "min_gap_s": 4, "warm_up_s": 0, "mood_link": True,
               "mood_every": {"low": 1.4, "mid": 1.0, "high": 0.6}, "pause_between": True, "pause_blackout": False,
               "machine": hz[0], "min_useful": 15, "test_level": 70, "auto_off_min": 30}
    app.haze_settings(changes, True)
    saved = yaml.safe_load((root / "rigs" / f"{app.names[0]}.yaml").read_text(encoding="utf-8"))["haze"]
    for k, v in changes.items():
        assert saved[k] == v
    c = app.engine.rig.haze
    assert c.variation_pct == 12 and c.machine == hz[0] and c.min_useful == pytest.approx(0.15) and c.auto_off_s == 1800
    with pytest.raises(Exception, match="isn't a haze fixture"):
        app.haze_settings({"machine": "bar_1"}, True)
    from dmx_suite.app import App
    from dmx_suite.output import LogDriver
    from dmx_suite.showfiles import load_show

    again = App(load_show(root), [LogDriver()])  # a restart
    assert again.engine.rig.haze.mood_every == {"low": 1.4, "mid": 1.0, "high": 0.6} and again.engine.rig.haze.pause_between


def test_presets_save_update_delete_survive_restart(running):
    app, url, root = running
    app.engine.haze_mode("pulse")
    app.engine.haze_call("nudge", 1)
    app.haze_save_preset("Pub back room")
    h = app.engine.haze
    assert h.preset == "Pub back room" and not h.modified
    names = [p["name"] for p in yaml.safe_load((root / "rigs" / f"{app.names[0]}.yaml").read_text())["haze"]["presets"]]
    assert names[:3] == ["Light", "Medium", "Heavy"] and names[-1] == "Pub back room"  # the starters are kept
    with pytest.raises(ValueError, match="already"):
        app.haze_save_preset("Pub back room")
    app.engine.haze_call("nudge", 1)
    app.haze_save_preset("Pub back room", update=True)
    every = next(p for p in app.engine.haze.presets if p["name"] == "Pub back room")["pulse_every_s"]
    assert every < 120 / 1.15
    presets = [p for p in app.snapshot()["haze"]["presets"] if p["name"] != "Outdoor"]
    app.haze_settings({"presets": presets}, True)  # delete one
    from dmx_suite.app import App
    from dmx_suite.output import LogDriver
    from dmx_suite.showfiles import load_show

    again = App(load_show(root), [LogDriver()])
    got = [p["name"] for p in again.engine.haze.presets]
    assert "Outdoor" not in got and "Pub back room" in got


def test_midi_haze_actions_under_gig_lock(running):
    app, url, root = running
    m = app.router.map
    for n, action, params in ((80, "haze_toggle", {}), (81, "haze_preset", {"preset": "Heavy"}), (82, "haze_preset_next", {}),
                              (83, "haze_preset_prev", {}), (84, "haze_more", {}), (85, "haze_less", {})):
        m.add(Mapping("note", 10, n, action, params))
    app.set_gig_lock(True)
    hit = lambda n: app.router.handle_mido(mido.Message("note_on", channel=9, note=n, velocity=100), "TD-25")  # noqa: E731
    h = app.engine.haze
    hit(80)
    assert h.mode != HazeMode.OFF
    hit(81)
    assert h.preset == "Heavy" and h.mode == HazeMode.PULSE
    hit(82)
    assert h.preset == "Small pub"
    hit(83)
    assert h.preset == "Heavy"
    lvl = h.pulse_level
    hit(84)
    assert h.pulse_level > lvl and h.modified
    hit(85)
    assert h.pulse_level == pytest.approx(lvl)
    hit(80)
    assert h.mode == HazeMode.OFF
    # settings stay locked
    code, body = call(url + "/api/haze/settings", "POST", {"changes": {"variation_pct": 5}, "save": True})
    assert code == 423 or code >= 400
    app.set_gig_lock(False)


def test_now_playing_haze_block_and_claude_preset(running):
    from dmx_suite.claude_tools import DmxTools

    app, url, root = running
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    assert "Medium" in t.set_haze("preset", "Medium")
    h = yaml.safe_load(t.now_playing())["haze"]
    assert h["preset"] == "Medium" and h["mode"] == "pulse"
    for k in ("next_pulse_s", "pulse_left_s", "rest_left_s", "modified", "on_time_s"):
        assert k in h
    assert "modified" in t.set_haze("more")


def test_scenes_still_cannot_set_haze():
    from dmx_suite.rules import __doc__ as rules_doc

    assert "Haze channel comes only from the haze controller" in rules_doc
