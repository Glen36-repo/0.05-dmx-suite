# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""G11 (gig 19/12/2026): the unnamed receiver E8:F6:0A:98:EF:94 flapped weak / offline / OK 359 times and the alert
beeped all night. The sound is now its own decision: Off / Critical only / All, flap debounce, unstable, badge-only
kinds, Open DMX low fps, unnamed devices asked once, ignore, per-device mute."""

import pytest
from test_alerts import OUT_BAD, OUT_OK, UM_BAD, UM_OK, T
from test_web import running  # noqa: F401

from dmx_suite.alerts import AlertCenter

MAC = "E8:F6:0A:98:EF:94"
RX_OFF = {"kind": "node", "name": MAC, "state": "bad", "detail": f"{MAC} offline", "unnamed": True}
RX_WEAK = {"kind": "node", "name": MAC, "state": "warn", "detail": f"{MAC} weak", "unnamed": True}
HAZE = {"kind": "haze", "name": "Haze machine", "state": "warn", "detail": "on 62 % of the last 10 min"}
MAIN_BAD = {"kind": "output", "name": "MAIN", "state": "bad", "detail": "COM3 · no reply from node"}


@pytest.fixture
def clock():
    return T()


@pytest.fixture
def ac(tmp_path, clock):
    return AlertCenter(tmp_path / "alerts.json", tmp_path / "logs", clock, rig="gig")


def feed(ac, clock, devices, dt=1.0, gig_lock=False):
    clock.t += dt
    ac.update(devices, gig_lock=gig_lock)
    return ac.snapshot()


def test_the_359_flap_night_beeps_at_most_once(ac, clock):
    for k in range(359):  # weak / offline for a few seconds, OK for a few, all night
        feed(ac, clock, [RX_WEAK if k % 2 else RX_OFF], dt=3.0)
        feed(ac, clock, [], dt=4.0)
    assert ac.beeps <= 1
    for sound in ("all", "critical"):
        ac.set_sound(sound)
        before = ac.beeps
        for _ in range(30):
            feed(ac, clock, [RX_OFF], dt=5.0)
            feed(ac, clock, [], dt=5.0)
        assert ac.beeps == before  # back within 10 s / unstable: never


def test_unstable_one_silent_banner_then_quiet_until_steady(ac, clock):
    key = f"node:{MAC}"
    ac.ignore(key, False)
    for _ in range(3):
        feed(ac, clock, [RX_OFF], dt=2.0)
        feed(ac, clock, [], dt=2.0)
    a = ac.alerts[key]
    assert a.unstable and ac.beeps == 0
    s = feed(ac, clock, [RX_OFF], dt=2.0)
    assert key not in [b["id"] for b in s["banners"]]  # 4th episode: no banner
    assert "unstable" in a.message
    feed(ac, clock, [], dt=2.0)
    feed(ac, clock, [], dt=301.0)
    assert not a.unstable  # steady for 5 min


def test_node_offline_over_30_s_is_critical(ac, clock):
    ac.set_sound("critical")
    feed(ac, clock, [RX_OFF], dt=1.0)
    feed(ac, clock, [RX_OFF], dt=20.0)
    assert ac.beeps == 0
    s = feed(ac, clock, [RX_OFF], dt=11.0)
    assert ac.beeps == 1 and s["beep_at"] == clock.t
    feed(ac, clock, [RX_OFF], dt=60.0)
    assert ac.beeps == 1  # once an episode


def test_no_dmx_out_beeps_at_once_even_under_gig_lock(ac, clock):
    feed(ac, clock, [MAIN_BAD], gig_lock=True)
    assert ac.beeps == 1
    feed(ac, clock, [], gig_lock=True)
    ac.set_sound("off")
    feed(ac, clock, [MAIN_BAD], dt=20, gig_lock=True)
    assert ac.beeps == 1  # Sound off: nothing


def test_gig_lock_and_weak_signal_are_silent(ac, clock):
    ac.set_sound("all")
    for _ in range(40):
        s = feed(ac, clock, [RX_WEAK, HAZE], gig_lock=True)
    assert ac.beeps == 0
    assert not s["banners"] or all(b["kind"] == "name" for b in s["banners"])  # badge only (and the name prompt)
    assert s["count"] >= 2  # still counted on the bell
    for _ in range(15):
        feed(ac, clock, [UM_BAD], gig_lock=True)
    assert ac.beeps == 0  # a warning under gig lock: no sound
    feed(ac, clock, [UM_OK])
    for _ in range(15):
        feed(ac, clock, [UM_BAD])
    assert ac.beeps == 1  # Sound: all, unlocked, still bad after 10 s


def test_warning_back_within_10_s_no_beep(ac, clock):
    ac.set_sound("all")
    feed(ac, clock, [UM_BAD])
    feed(ac, clock, [UM_BAD], dt=8)
    feed(ac, clock, [UM_OK])
    assert ac.beeps == 0
    ac.set_sound("critical")
    feed(ac, clock, [UM_BAD], dt=30)
    feed(ac, clock, [UM_BAD], dt=30)
    assert ac.beeps == 0  # critical only: a MIDI input isn't critical


def test_open_dmx_low_fps_beeps_only_under_50_for_10_s(ac, clock):
    ac.set_sound("all")
    low = {"kind": "output", "name": "Open DMX", "state": "warn", "detail": "30 fps, under 80 % of 40", "fps_pct": 75}
    for _ in range(30):
        feed(ac, clock, [low])
    assert ac.beeps == 0
    lower = {**low, "fps_pct": 40}
    for _ in range(8):
        feed(ac, clock, [lower])
    assert ac.beeps == 0
    for _ in range(4):
        feed(ac, clock, [lower])
    assert ac.beeps == 1


def test_unnamed_device_asked_once_then_ignored_never_alerts(ac, clock, tmp_path):
    s = feed(ac, clock, [RX_OFF])
    names = [b for b in s["banners"] if b["kind"] == "name"]
    assert len(names) == 1 and names[0]["action"] == {"id": "name_or_ignore", "device": f"node:{MAC}"}
    feed(ac, clock, [])
    s = feed(ac, clock, [RX_OFF])
    assert sum(1 for a in s["list"] if a["kind"] == "name") == 1  # asked once
    ac.ignore(f"node:{MAC}")
    for _ in range(40):
        s = feed(ac, clock, [RX_OFF], dt=2)
    assert not [a for a in s["list"] if a["state"] != "cleared"] and ac.beeps == 0
    again = AlertCenter(tmp_path / "alerts.json", tmp_path / "logs", clock, rig="other")
    assert f"node:{MAC}" in again.ignored and f"node:{MAC}" in again.prompted  # kept across rigs and restarts


def test_sound_setting_persists_and_toggles(ac, clock, tmp_path):
    assert ac.sound == "critical"
    with pytest.raises(ValueError, match="alert sound"):
        ac.set_sound("loud")
    ac.set_sound("all")
    assert ac.toggle_mute() == "alert sound off"
    assert ac.toggle_mute() == "alert sound all"
    ac.toggle_mute()
    again = AlertCenter(tmp_path / "alerts.json", tmp_path / "logs", clock, rig="gig")
    assert again.sound == "off" and again.toggle_mute() == "alert sound all"


def test_mute_by_device_name(ac, clock):
    ac.set_sound("all")
    feed(ac, clock, [OUT_BAD])
    feed(ac, clock, [OUT_OK])
    feed(ac, clock, [UM_BAD])
    key = ac.find("MIDI UM-ONE")
    assert key == "midi:MIDI UM-ONE"
    ac.mute(key)
    for _ in range(15):
        feed(ac, clock, [UM_BAD])
    assert ac.beeps == 1  # only the output (critical, at once); the muted MIDI input never
    with pytest.raises(ValueError):
        ac.find("nothing here")


def test_midi_action():
    from dmx_suite.midi.does import _ITEMS
    from dmx_suite.midi.map import ACTIONS, AUTOPILOT_ACTIONS

    assert "alert_mute_toggle" in AUTOPILOT_ACTIONS and "alert_mute_toggle" in ACTIONS
    assert any(row[0] == "alert_mute_toggle" for row in _ITEMS)


def test_mcp_tools(running):
    from test_web import CLAUDE

    from dmx_suite.claude_tools import DmxTools

    app, url, root = running
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    assert t.set_alert_sound("all") == "alert sound all" and app.alert_center.sound == "all"
    app.alert_center.update([UM_BAD])
    assert "muted" in t.mute_alert("MIDI UM-ONE") and "midi:MIDI UM-ONE" in app.alert_center.muted
    assert app.ride_action("alert_mute_toggle", {}) == "alert sound off"

