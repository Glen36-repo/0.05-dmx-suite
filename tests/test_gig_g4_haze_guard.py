"""Gig fixes 19/12/2026 G4: haze found running Auto 100 % / 60 s every 60.2 s (about always on) while the saved level was
41 %. 60.2 s is Less / More's clamp (on-time + 0.2 s), 100 % six Mores from 41 %, and the max on-time never tripped
because each 0.2 s gap reset it. Guard: an Auto pulse on for half its interval or more needs confirming; Less / More
keep the interval >= 2 x on-time; the max on-time counts across short gaps; alert when on > 50 % of 10 min; every
haze change is logged with who made it."""

import logging

import pytest
import yaml
from test_haze import cfg
from test_haze_settings import running  # noqa: F401 - pytest fixture
from test_web import CLAUDE, call

from dmx_suite.claude_tools import DmxTools
from dmx_suite.fixtures import ConfigError
from dmx_suite.haze import Haze
from dmx_suite.rig import haze_change, parse_haze
from dmx_suite.store import StoreError

from rulecheck import rule_matrix


def test_more_never_takes_the_interval_below_twice_the_on_time():
    # the 18/12 settings: Auto 1 s every 61 s with the on-time somehow at 60, then More pressed six times
    h = Haze(cfg(level=0.41, pulse_level=0.41, pulse_on_s=60, pulse_every_s=61, max_on_s=60, rest_s=30), 0)
    for _ in range(6):
        h.nudge(1, 0)
    assert h.cfg.pulse_level == 1.0  # More still raises the level
    assert h.cfg.pulse_every_s >= 2 * h.cfg.pulse_on_s  # but never 60.2 s again
    h.set_mode("pulse", 0)
    for t in range(0, 1200):
        h.tick(t * 0.5)
    assert h.duty(600) <= 0.5


def test_less_more_with_long_pulses_confirmed_keeps_the_old_clamp():
    h = Haze(cfg(pulse_on_s=60, pulse_every_s=61, long_pulse_ok=True), 0)
    h.nudge(1, 0)
    assert h.cfg.pulse_every_s == pytest.approx(60.2)


def test_drawn_intervals_never_go_below_twice_the_on_time():
    h = Haze(cfg(pulse_on_s=5, pulse_every_s=12), 0)  # G12: no Vary any more; the floor still holds
    assert all(h._interval() >= 10 for _ in range(200))


def test_max_on_time_counts_across_short_gaps():
    # 60 s on / 0.2 s off used to reset the max on-time every pulse: the machine never rested
    h = Haze(cfg(pulse_level=1.0, pulse_on_s=60, pulse_every_s=60.2, max_on_s=60, rest_s=30, long_pulse_ok=True), 0)
    h.set_mode("pulse", 0)
    out = [h.tick(t / 10) for t in range(0, 2000)]  # 200 s at 10 Hz
    rest = [i for i, v in enumerate(out) if v == 0 and i > 610]
    assert len(rest) >= 250  # a real 30 s rest, not just the 0.2 s gaps
    # a normal Auto pulse (5 s every 60 s) is never cut short
    h2 = Haze(cfg(pulse_on_s=5, pulse_every_s=60, max_on_s=6), 0)
    h2.set_mode("pulse", 0)
    assert all(h2.tick(t) > 0 for t in (0, 1, 2, 3, 4, 4.9)) and not h2.status(4.9).resting
    assert h2.tick(60.5) > 0 and not h2.status(60.5).resting


def test_long_pulse_needs_confirming():
    with pytest.raises(ConfigError, match="confirm_long_pulse"):
        haze_change({"pulse_on_s": 1, "pulse_every_s": 61}, {"pulse_on_s": 60})
    block, c = haze_change({"pulse_on_s": 1, "pulse_every_s": 61}, {"pulse_on_s": 60, "confirm_long_pulse": True})
    assert block["long_pulse_ok"] is True and c.long_pulse_ok and "confirm_long_pulse" not in block
    assert parse_haze(block).to_dict()["long_pulse_ok"] is True
    # under half: fine as before
    haze_change({}, {"pulse_on_s": 30, "pulse_every_s": 61})
    # an Auto preset with a long pulse is a long pulse too
    with pytest.raises(ConfigError, match="preset Hot"):
        haze_change({}, {"presets": [{"name": "Hot", "pulse_level": 90, "pulse_on_s": 40, "pulse_every_s": 50}]})
    # a rig that already has one (from before the guard) still loads and takes other changes
    old = {"pulse_on_s": 60, "pulse_every_s": 61}
    assert parse_haze(old).long_pulses() == ["60 s every 61 s"]
    haze_change(old, {"pause_between": True})


def test_long_pulse_preset_refused_unless_confirmed():
    p = [{"name": "Hot", "mode": "pulse", "pulse_level": 0.9, "pulse_on_s": 40, "pulse_every_s": 50}]
    h = Haze(cfg(presets=p), 0)
    with pytest.raises(ValueError, match="half the time"):
        h.apply_preset("Hot", 0)
    h2 = Haze(cfg(presets=p, long_pulse_ok=True), 0)
    h2.apply_preset("Hot", 0)
    assert h2.cfg.pulse_on_s == 40


def test_api_refuses_then_saves_with_confirm_and_alerts(running):  # noqa: F811
    app, url, root = running
    status, r = call(f"{url}/api/haze/settings", "POST", {"changes": {"pulse_on_s": 60, "pulse_every_s": 61}, "save": True})
    assert status == 400 and "confirm_long_pulse" in r["error"]
    assert yaml.safe_load((root / "rigs" / "full.yaml").read_text())["haze"]["pulse_on_s"] == 5  # not written
    status, r = call(f"{url}/api/haze/settings", "POST",
                     {"changes": {"pulse_on_s": 60, "pulse_every_s": 61, "confirm_long_pulse": True}, "save": True})
    assert status == 200 and r["backup"]
    hz = yaml.safe_load((root / "rigs" / "full.yaml").read_text())["haze"]
    assert hz["long_pulse_ok"] is True and hz["pulse_on_s"] == 60
    # confirmed: no settings alert
    assert not [d for d in app.haze_alerts() if d["name"] == "Haze settings"]


def test_duty_alert_in_get_alerts(running):  # noqa: F811
    app, url, root = running
    h = app.engine.haze
    now = app.engine.clock()
    with app.engine.lock:
        h._runs.clear()
        h._runs.append([now - 400, now])  # on 400 s of the last 600
    assert app.snapshot()["haze"]["duty_10min_pct"] == pytest.approx(66.7, abs=0.2)
    alerts = app.alerts_view()["alerts"] if "alerts" in app.alerts_view() else app.alerts_view()
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    text = t.get_alerts()
    assert "Haze machine on 67 % of the last 10 min" in text, alerts
    with app.engine.lock:
        h._runs.clear()
        h._runs.append([now - 240, now])  # 40 %: no alert
    assert not [d for d in app.haze_alerts() if d["name"] == "Haze machine"]


def test_unconfirmed_long_pulse_in_a_rig_file_alerts(running):  # noqa: F811
    app, url, root = running
    p = root / "rigs" / "full.yaml"
    d = yaml.safe_load(p.read_text())
    d["haze"].update(pulse_on_s=60, pulse_every_s=61)  # written before the guard
    p.write_text(yaml.safe_dump(d))
    app.reload()
    assert [a for a in app.haze_alerts() if a["name"] == "Haze settings" and "60 s every 61 s" in a["detail"]]


def test_claude_needs_confirm_too(running):  # noqa: F811
    app, url, root = running
    off = DmxTools(shows=root, url="http://127.0.0.1:9", token=CLAUDE)  # offline: the same guard
    with pytest.raises(ConfigError, match="confirm_long_pulse"):
        off.save_haze_settings("{presets: [{name: Hot, pulse_level: 90, pulse_on_s: 40, pulse_every_s: 50}]}")
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    with pytest.raises(StoreError, match="confirm_long_pulse"):
        t.save_haze_settings("{pulse_on_s: 60, pulse_every_s: 61}")
    assert t.save_haze_settings("{pulse_on_s: 60, pulse_every_s: 61, confirm_long_pulse: true}").startswith("saved")


def test_every_haze_change_is_logged_with_its_source(running, caplog):  # noqa: F811
    app, url, root = running
    import mido

    from dmx_suite.midi.map import Mapping

    caplog.set_level(logging.INFO, logger="dmx_suite")
    app.router.map.add(Mapping("note", 1, 71, "haze_more", {}))
    app.router.handle_mido(mido.Message("note_on", channel=0, note=71, velocity=100), "port")
    call(f"{url}/api/control", "POST", {"cmd": "haze", "action": "pulse"})
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    t.set_haze("less")
    call(f"{url}/api/haze/settings", "POST", {"changes": {"level": 45}, "save": True})
    text = caplog.text
    assert "haze more (midi)" in text and "every" in text
    assert "haze mode (ui): mode pulse" in text
    assert "haze less (claude)" in text
    assert "haze settings saved (ui)" in text


def test_rule5_with_the_guard():
    rule_matrix(lambda e, clock: e.haze_call("nudge", 1), seconds=1.0, haze=True)
