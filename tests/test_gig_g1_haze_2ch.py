"""Gig fixes 19/12/2026 G1: the rig now has an Antari Z-350 (2 ch: haze + fan) where the 1-ch smoke machine was; it was
patched as `smoke` with ch2 {role: fixed} (an interim fan hack). Haze types are now 1ch or 2ch (role `haze_fan`), the
Z-350 is built in (haze 5-255 = 1-100 %, fan 0-4 = 20 %, 5-255 = 21-100 %), the fan has its own settings (Fixed /
Follow / Pulse + run-on, idle), and format 23 upgrades the fixed-ch2 type. Rule 5: only the haze controller writes
either channel."""

import copy
import shutil

import pytest
import yaml
from test_autopilot import SHOWS
from test_haze import cfg
from test_haze_settings import running  # noqa: F401 - pytest fixture
from test_web import call

from dmx_suite import versions
from dmx_suite.fixtures import ConfigError, _type, parse_patch
from dmx_suite.fixtypes import builtin
from dmx_suite.haze import Haze
from dmx_suite.rig import FanConfig, parse_fan, parse_haze
from dmx_suite.store import ShowStore
from dmx_suite.versions import FORMAT, upgrade

from conftest import PATCH
from rulecheck import PROFILES, _value, build, rule_matrix

Z350 = _type("antari_z350", builtin("antari_z350"))


def patch_2ch() -> dict:
    p = copy.deepcopy(PATCH)
    p["types"]["antari_z350"] = builtin("antari_z350")
    for f in p["fixtures"]:
        if f["id"] == "smoke":
            f["type"] = "antari_z350"
    return p


def hz(e):
    return _value(e, "smoke", "haze"), _value(e, "smoke", "haze_fan")


# --------------------------------------------------------------------------- the type and its DMX ranges

def test_z350_scaling():
    assert Z350.haze_mode == "2ch" and Z350.min_useful == 0.05
    assert [Z350.haze_byte(x) for x in (0, 0.01, 1.0)] == [0, 5, 255]
    assert [Z350.fan_byte(x) for x in (0, 0.2, 0.21, 1.0)] == [0, 0, 5, 255]
    assert (Z350.fan_pct(0), Z350.fan_pct(4), Z350.fan_pct(5), Z350.fan_pct(255)) == (20, 20, 21, 100)
    smoke = _type("smoke", {"kind": "haze", "channels": ["haze"]})
    assert smoke.haze_mode == "1ch" and smoke.haze_byte(0.5) == 128


@pytest.mark.parametrize("bad, msg", [
    ({"kind": "wash", "channels": ["red", "haze_fan"]}, "only haze fixtures"),
    ({"kind": "haze", "channels": ["haze", "haze_fan", "haze_fan"]}, "one haze_fan"),
    ({"kind": "haze", "channels": ["haze"], "fan_dmx": {"start": 5}}, "needs a haze_fan"),
    ({"kind": "haze", "channels": ["haze"], "haze_dmx": {"start": 300}}, "0-254"),
    ({"kind": "haze", "channels": ["haze", "haze_fan"], "fan_dmx": {"start": 5, "floor_pct": 120}}, "floor_pct"),
    ({"kind": "wash", "channels": ["red"], "min_useful": 5}, "haze types only"),
])
def test_bad_haze_types_refused(bad, msg):
    with pytest.raises(ConfigError, match=msg):
        _type("x", bad)


def test_fan_settings_parse():
    assert parse_fan(None) == FanConfig()
    f = parse_haze({"fan": {"mode": "pulse", "level": 60, "run_on_s": 8, "idle": 30}}).fan
    assert (f.mode, f.level, f.run_on_s, f.idle) == ("pulse", 0.6, 8, 0.3)
    assert parse_haze({"fan": f.to_dict()}).fan == f
    for bad in ({"mode": "spin"}, {"level": 150}, {"speed": 3}):
        with pytest.raises(ConfigError, match="fan"):
            parse_haze({"fan": bad})


# --------------------------------------------------------------------------- outputs, 1 ch and 2 ch

@pytest.mark.parametrize("prof", PROFILES)
def test_one_channel_machine_unchanged(prof):
    e, _, clock = build(prof)
    e.haze_mode("manual")
    clock.advance(0.1)
    e.tick()
    assert _value(e, "smoke", "haze") == 128  # 50 % straight, as before
    e.haze_boost(True)
    e.tick()
    assert _value(e, "smoke", "haze") == 255


@pytest.mark.parametrize("prof", PROFILES)
def test_two_channel_manual_auto_boost(prof):
    rig = {"haze": {"enabled": True, "level": 50, "boost_level": 100, "boost_cooldown_s": 10, "max_on_s": 60,
                    "rest_s": 30, "pulse_on_s": 5, "pulse_every_s": 60, "fan": {"mode": "fixed", "level": 60}}}
    e, _, clock = build(prof, rig, patch=patch_2ch())
    assert e.rig.haze.min_useful == 0.05  # the Z-350's own minimum useful level
    assert hz(e) == (0, 0)  # off: haze 0, fan at the machine's minimum
    e.haze_mode("manual")
    clock.advance(0.1)
    e.tick()
    assert hz(e) == (Z350.haze_byte(0.5), Z350.fan_byte(0.6))
    e.haze_mode("off")
    e.haze_mode("pulse")
    seen = set()
    for _ in range(40 * 8):
        clock.advance(1 / 40)
        e.tick()
        seen.add(hz(e))
    assert (Z350.haze_byte(0.5), Z350.fan_byte(0.6)) in seen  # the pulse, fan on
    e.haze_mode("off")
    e.haze_boost(True)
    e.tick()
    assert hz(e) == (255, Z350.fan_byte(0.6))


def test_fan_pulse_run_on_and_idle():
    h = Haze(cfg(pulse_on_s=2, pulse_every_s=20, fan=FanConfig(mode="pulse", level=0.8, run_on_s=5, idle=0.3)), 0)
    h.set_mode("pulse", 0)
    t, fans = 0.0, {}
    while t < 12:
        h.tick(t)
        fans[round(t, 2)] = (h._out, h.fan_out)
        t = round(t + 0.25, 2)
    assert fans[1.0] == (0.5, 0.8)  # pulsing
    assert fans[2.5] == (0.0, 0.8) and fans[6.75] == (0.0, 0.8)  # run-on, 5 s after the pulse ends
    assert fans[7.25] == (0.0, 0.3)  # then idle
    f = Haze(cfg(fan=FanConfig(mode="follow", min=0.3)), 0)
    f.set_mode("manual", 0)
    f.tick(0)
    assert f.fan_out == 0.5  # follows the output
    f.cfg.level = 0.1
    f.tick(1)
    assert f.fan_out == 0.3  # never under its min
    off = Haze(cfg(enabled=False, fan=FanConfig(idle=0.25)), 0)
    off.tick(0)
    assert off.fan_out == 0.25


@pytest.mark.parametrize("prof", PROFILES)
def test_master_off_and_blackout_keep_the_fan_idle(prof):
    rig = {"haze": {"enabled": True, "level": 50, "pause_blackout": True,
                    "fan": {"mode": "fixed", "level": 70, "idle": 30}}}
    e, _, clock = build(prof, rig, patch=patch_2ch())
    e.haze_mode("manual")
    clock.advance(0.1)
    e.tick()
    assert hz(e) == (Z350.haze_byte(0.5), Z350.fan_byte(0.7))
    e.haze.context = lambda: {"blackout": True}  # the app hands in MASTER off / BLACKOUT
    e.set_master(False)
    clock.advance(6)  # past the fan run-on
    e.tick()
    assert hz(e) == (0, Z350.fan_byte(0.3))  # haze 0, the fan idles (never forced off)


def test_test_fires_output_and_fan_together():
    rig = {"haze": {"enabled": True, "level": 40, "fan": {"mode": "fixed", "level": 50}}}
    e, _, clock = build("generic", rig, patch=patch_2ch())
    e.haze_test("machine")
    clock.advance(0.1)
    e.tick()
    assert hz(e) == (Z350.haze_byte(0.4), Z350.fan_byte(0.5))


def test_rule5_scenes_and_autopilot_never_move_either_channel():
    rig = {"haze": {"enabled": True, "level": 50, "fan": {"mode": "fixed", "level": 60}}}
    look = {"fixtures": {"bars": {"colour": [1, 0, 0]}, "wash": {"colour": [0, 0, 1]}}}
    rule_matrix(lambda e, c: None, rig=rig, look=look, patch=patch_2ch())
    for prof in PROFILES:
        e, _, clock = build(prof, rig, look, patch_2ch())
        assert hz(e) == (0, 0)
        assert len(e.haze_slots()) == 2  # the channel tester refuses both
        with pytest.raises(ValueError, match="haze"):
            e.test_channel(71, 200)


# --------------------------------------------------------------------------- format 23 upgrade

def old_show(tmp_path, fan_value):
    root = tmp_path / "shows"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups", ".state.json"))
    fp = root / "fixtures.yaml"
    data = yaml.safe_load(fp.read_text(encoding="utf-8"))
    data["version"] = 22
    data["types"]["smoke"]["channels"] = ["haze", {"role": "fixed", "default": fan_value}]
    fp.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    for r in (root / "rigs").glob("*.yaml"):
        d = yaml.safe_load(r.read_text(encoding="utf-8"))
        d["version"] = 22
        r.write_text(yaml.safe_dump(d, sort_keys=False), encoding="utf-8")
    return root


@pytest.mark.parametrize("value, level", [(0, 20), (128, 59.9), (255, 100)])
def test_upgrade_fixed_fan_type_to_z350(tmp_path, value, level):
    assert FORMAT == 23
    root = old_show(tmp_path, value)
    versions.NOTES.clear()
    bid, names = ShowStore(root).upgrade()
    assert bid and "fixtures.yaml" in names
    fx = yaml.safe_load((root / "fixtures.yaml").read_text(encoding="utf-8"))
    assert fx["version"] == 23 and "smoke" not in fx["types"] and fx["types"]["antari_z350"]["channels"] == ["haze", "haze_fan"]
    assert next(f for f in fx["fixtures"] if f["id"] == "smoke")["type"] == "antari_z350"
    for r in ("full", "small"):
        rig = yaml.safe_load((root / "rigs" / f"{r}.yaml").read_text(encoding="utf-8"))
        assert rig["haze"]["fan"] == {"mode": "fixed", "level": level}
    backup = root / ".backups" / bid
    old = yaml.safe_load((backup / "fixtures.yaml").read_text(encoding="utf-8"))
    assert old["types"]["smoke"]["channels"][1] == {"role": "fixed", "default": value}  # original kept
    parse_patch(fx)
    # the same value through the new type: DMX unchanged
    assert Z350.fan_byte(level / 100) in (value, max(0, value - 1), value + 1) or value < 5


def test_plain_one_channel_types_load_unchanged():
    d = {"version": 22, "types": {"smoke": {"kind": "haze", "channels": ["haze"]}},
         "fixtures": [{"id": "smoke", "type": "smoke", "address": 1}]}
    assert upgrade(copy.deepcopy(d), "fixtures")["types"] == d["types"]


# --------------------------------------------------------------------------- picking the machine (UI / Claude)

def test_pick_z350_and_modes_through_the_api(running):  # noqa: F811
    app, url, root = running
    status, r = call(f"{url}/api/haze/machine", "POST", {"type": "antari_z350"})
    assert status == 200 and r["changed"] and r["backup"]
    assert (r["machine_type"], r["machine_mode"]) == ("antari_z350", "2ch")
    fx = yaml.safe_load((root / "fixtures.yaml").read_text(encoding="utf-8"))
    assert fx["types"]["antari_z350"]["fan_dmx"] == {"start": 5, "floor_pct": 20}
    assert app.snapshot()["haze"]["machine_mode"] == "2ch" and "fan_pct" in app.snapshot()["haze"]
    status, r = call(f"{url}/api/haze/machine", "POST", {"mode": "1ch"})
    assert status == 200 and r["machine_mode"] == "1ch"
    status, r = call(f"{url}/api/haze/machine", "POST", {"mode": "2ch"})
    assert status == 200 and r["machine_mode"] == "2ch"


def test_two_channels_refused_when_the_next_channel_is_taken(running):  # noqa: F811
    app, url, root = running
    fp = root / "fixtures.yaml"
    data = yaml.safe_load(fp.read_text(encoding="utf-8"))
    kick = next(f for f in data["fixtures"] if f["id"] == "kick")
    next(f for f in data["fixtures"] if f["id"] == "smoke")["address"] = kick["address"] - 1
    kick_type = data["types"][kick["type"]]
    assert len(kick_type["channels"]) <= 3
    app.store.put("fixtures", "fixtures", data, "test: smoke right before the kick light")
    app.reload()
    status, r = call(f"{url}/api/haze/machine", "POST", {"mode": "2ch"})
    assert status == 400 and "overlaps" in r["error"]
    assert yaml.safe_load(fp.read_text(encoding="utf-8"))["types"]["smoke"]["channels"] == ["haze"]
