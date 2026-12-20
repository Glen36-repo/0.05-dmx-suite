"""Gig fixes 20/12/2026 G12: the Haze page redesign (design D). Two big faders (HAZE, and FAN on a 2-ch machine only),
a 5-minute timeline of pulses and fan runs, four mode tiles, presets, three settings cards and More (machine). Vary
(variation_pct) and Follow mood (mood_link, mood_every) are removed: dropped from old rig files on load, refused in
changes. No show-file format bump (the show files can't be rewritten this round)."""

# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
from dataclasses import replace

import pytest
import yaml
from test_gig_g1_haze_2ch import Z350, hz, patch_2ch
from test_haze import cfg
from test_haze_settings import running  # noqa: F401 - pytest fixture
from test_web import call

from dmx_suite.fixtures import ConfigError
from dmx_suite.haze import Haze, HazeMode
from dmx_suite.rig import haze_change, parse_haze

from rulecheck import PROFILES, build, rule_matrix

OLD = {"enabled": True, "level": 50, "pulse_on_s": 5, "pulse_every_s": 60, "variation_pct": 20, "mood_link": True,
       "mood_every": {"low": 90, "mid": 60, "high": 30},
       "presets": [{"name": "Pub", "mode": "pulse", "pulse_level": 40, "pulse_on_s": 4, "pulse_every_s": 50,
                    "variation_pct": 15}]}


def test_old_rig_block_loads_with_vary_and_mood_gone():
    c = parse_haze(OLD)
    d = c.to_dict()
    assert not {"variation_pct", "mood_link", "mood_every"} & set(d)
    assert all("variation_pct" not in p for p in d.get("presets", []))
    assert c.pulse_every_s == 60  # the rest of the block is kept


@pytest.mark.parametrize("key,value", [("variation_pct", 10), ("mood_link", True), ("mood_every", {"low": 60})])
def test_changes_with_removed_keys_are_refused(key, value):
    with pytest.raises((ConfigError, ValueError), match="removed"):
        haze_change(parse_haze({"enabled": True}).to_dict(), {key: value})


def test_interval_is_exactly_the_set_interval():
    h = Haze(cfg(pulse_on_s=5, pulse_every_s=55), 0)
    assert {h._interval() for _ in range(50)} == {55}


def test_mode_fader_sets_the_pulse_level_in_auto_and_the_level_in_manual():
    h = Haze(cfg(level=0.5, pulse_level=0.4), 0)
    h.set_mode("pulse", 0)
    h.preset = "Small pub"
    h.set_level(0.7, "mode")
    assert h.pulse_level == pytest.approx(0.7) and h.cfg.level == 0.5 and h.modified
    h.set_mode("manual", 0)
    h.set_level(0.3, "mode")
    assert h.cfg.level == pytest.approx(0.3) and h.pulse_level == pytest.approx(0.7)


def test_fan_fader_never_under_the_machine_minimum():
    h = Haze(cfg(), 0)
    h.cfg = replace(h.cfg, fan=replace(h.cfg.fan, min=0.2, level=0.6))
    h.set_fan_level(0.05)
    assert h.cfg.fan.level == pytest.approx(0.2)
    h.set_fan_level(0.9)
    assert h.cfg.fan.level == pytest.approx(0.9)


def test_timeline_history_matches_the_pulses():
    h = Haze(cfg(pulse_level=0.5, pulse_on_s=5, pulse_every_s=30, max_on_s=60), 0)
    h.set_mode("pulse", 0)
    on = []
    for i in range(0, 1300):  # 130 s at 10 Hz
        t = i / 10
        if h.tick(t) > 0:
            on.append(t)
    now = 129.9
    hist = h.history(now)
    assert hist["window_s"] == 300 and hist["pulse_on_s"] == 5
    assert len(hist["pulses"]) == len({int(t // 30) for t in on})  # one run per pulse
    for start_ago, end_ago in hist["pulses"]:
        assert start_ago >= end_ago >= 0
        assert any(abs((now - t) - start_ago) < 0.25 for t in on)  # starts where the output went on
    assert hist["next_pulse_s"] is not None and 0 <= hist["next_pulse_s"] <= 30


@pytest.mark.parametrize("prof", PROFILES)
def test_fan_fader_drives_channel_two_above_the_minimum(prof):
    rig = {"haze": {"enabled": True, "level": 50, "fan": {"mode": "fixed", "level": 60}}}
    e, _, clock = build(prof, rig, patch=patch_2ch())
    e.haze_mode("manual")
    e.haze_call("set_fan_level", 0.8, source="test")
    clock.advance(0.1)
    e.tick()
    assert hz(e) == (Z350.haze_byte(0.5), Z350.fan_byte(0.8))
    e.haze_call("set_fan_level", 0.0, source="test")
    clock.advance(0.1)
    e.tick()
    assert hz(e)[1] == Z350.fan_byte(e.haze.cfg.fan.min)  # never under the machine's minimum


def test_api_level_fan_level_history_and_header(running):
    app, url, root = running
    app.engine.haze_mode("pulse")
    status, _ = call(f"{url}/api/control", "POST", {"cmd": "haze", "action": "level", "level": 0.33, "target": "mode"})
    assert status == 200 and app.engine.haze.pulse_level == pytest.approx(0.33)
    status, _ = call(f"{url}/api/control", "POST", {"cmd": "haze", "action": "fan_level", "level": 0.7})
    assert status == 200 and app.engine.haze.cfg.fan.level == pytest.approx(0.7)
    s = app.snapshot()["haze"]
    assert set(s["history"]) >= {"window_s", "pulses", "fan", "next_pulse_s", "pulse_on_s"}
    assert s["machine_channels"] in (1, 2) and s["machine_address"].startswith(("DMX", "U"))
    assert s["machine_name"]
    # level and fan level are live only: the rig file isn't written
    assert "variation_pct" not in yaml.safe_load((root / "rigs" / "full.yaml").read_text())["haze"]
    assert app.engine.haze.mode == HazeMode.PULSE


def test_api_settings_refuse_the_removed_keys(running):
    app, url, root = running
    status, r = call(f"{url}/api/haze/settings", "POST", {"changes": {"mood_link": True}, "save": True})
    assert status >= 400 and "removed" in str(r)


def test_fan_fader_keeps_the_rules():
    rig = {"haze": {"enabled": True, "level": 50, "fan": {"mode": "fixed", "level": 60}}}
    rule_matrix(lambda e, c: (e.haze_mode("manual"), e.haze_call("set_fan_level", 0.9, source="test")),
                haze=True, rig=rig, patch=patch_2ch())
