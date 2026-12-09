# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v22 Part C: Move FX master size. Every shape Move FX on Master draws S metres (a circle's diameter, a sweep's
length ...) on calibrated heads; head space turns metres into pan / tilt from the head's distance (3D place, else
the default throw); overrides and Use master; old shows pinned "as before" (format 20 step, layers identical);
Ride size on top; glide; the app's live control, saving, gig lock, MIDI, status, Claude; rule 8 under both
profiles."""

import copy
import math

import pytest
import yaml
from test_stage_fx import floor_hit, play
from test_web import SHOWS, call, running  # noqa: F401 - pytest fixture

from dmx_suite import movemaster as mm
from dmx_suite.autopilot import merge_settings, parse_config
from dmx_suite.fixtures import ConfigError
from dmx_suite.fxbanks import BY_ID, ITEMS, RideSettings, _apply_ride
from dmx_suite.fxoverrides import parse as parse_fx
from dmx_suite.fxoverrides import rig_items
from dmx_suite.headtrim import TRIM
from dmx_suite.movemaster import MASTER
from dmx_suite.versions import AFTER_20, FORMAT, _rig_19_to_20

from rulecheck import PROFILES, build


@pytest.fixture(autouse=True)
def _clean():
    MASTER.reset()
    TRIM.reset()
    yield
    MASTER.reset()
    TRIM.reset()


def _layer(item_id, ride=None, size=None):
    it = BY_ID[item_id]
    if size is not None:
        from dataclasses import replace

        it = replace(it, size=size)
    return _apply_ride(copy.deepcopy(it.layer), it, ride or RideSettings())


def _extent(frames, fid, axis):
    vals = [floor_hit(fid, f[fid])[axis] for f in frames]
    return max(vals) - min(vals)


SIZED = [i.id for i in ITEMS if i.bank == "move" and mm.has_size(i.layer)]


def test_c1_table_every_shape_fx_follows_master_and_the_rest_have_no_size():
    assert set(SIZED) == {"pan_sweep", "tilt_sweep", "circle", "figure8", "fan", "swim", "float", "crossfire",
                          "audience", "ballyhoo", "mirror", "pendulum", "spiral", "shape", "lissajous", "tilt_nod",
                          "contrast", "random_points",  # v23 A1: Random positions' footprint follows Master
                          "searchlight", "beat_step", "can_can",  # v25
                          "random_moving"}  # bug run 09/12/2026 F1
    for i in ITEMS:
        if i.bank != "move":
            continue
        assert mm.kind(i) == ("master" if i.id in SIZED else "none"), i.id
    for fid in SIZED:  # Ride size at the middle: r = S x the C1 factor exactly
        lay = _layer(fid)
        assert lay["size_master"] == "master" and lay["size_k"] == pytest.approx(mm.FACTOR[lay["pattern"]])


@pytest.mark.parametrize("item,axis,want", [
    ("circle", 0, 3.0), ("circle", 1, 3.0), ("pan_sweep", 0, 3.0), ("mirror", 0, 3.0), ("tilt_sweep", 1, 3.0),
    ("figure8", 0, 3.0), ("figure8", 1, 1.5), ("ballyhoo", 0, 3.0), ("audience", 0, 3.0), ("spiral", 0, 3.0),
    ("lissajous", 0, 3.0), ("contrast", 0, 3.0)])
def test_calibrated_head_draws_the_master_size_on_the_floor(item, axis, want):
    MASTER.set(3.0)
    lay = _layer(item)
    lay.pop("trim", None)
    frames, pal = play({**lay, "spread": 0}, seconds=lay["period_s"] * 3, fps=40)  # contrast's 8 takes 1.5 periods
    if item == "spiral":  # the spiral's size is its widest ring: twice the furthest it gets from the centre
        c = pal.stage.centre
        for fid in ("mh_a", "mh_b"):
            far = max(math.hypot(*(floor_hit(fid, f[fid])[k] - c[k] for k in (0, 1))) for f in frames)
            assert 2 * far == pytest.approx(want, abs=0.03)
        return
    assert _extent(frames, "mh_a", axis) == pytest.approx(want, abs=0.03)
    assert _extent(frames, "mh_b", axis) == pytest.approx(want, abs=0.03)  # an upright head draws the same


def test_pendulum_swings_the_master_size_across():
    """The pendulum's spot rises at each end (off the floor), so its swing is measured as the target's x."""
    from dmx_suite.effects import stagemove

    MASTER.set(3.0)
    lay = _layer("pendulum")
    assert lay["size_k"] == 0.5
    xs = [stagemove.target({"pattern": "pendulum", "size_m": 3.0 * lay["size_k"], "_geo": _Geo(), "spread": 0},
                           _Un(), k / 100, 2 * math.pi * k / 100, 1, False, None)[0] for k in range(101)]
    assert max(xs) - min(xs) == pytest.approx(3.0, abs=0.01)


class _Geo:
    size = (6.0, 4.0)
    at: dict = {}


class _Un:
    fid, index, u = "mh_a", 0, 0.0


def test_float_is_as_wide_as_swim_on_master_and_ride_size_scales_on_top():
    MASTER.set(2.0)
    swim = _layer("swim")
    flt = _layer("float")
    assert flt["size_k"] * 0.35 == pytest.approx(swim["size_k"])  # Float's drift reaches Swim's radius
    big = _layer("circle", RideSettings(size=1.0))
    assert big["size_k"] == pytest.approx(0.5 * 1.6)  # Feel size full: x1.6
    frames, _ = play({**big, "spread": 0, "trim": None}, seconds=6, fps=40)
    assert _extent(frames, "mh_a", 0) == pytest.approx(2.0 * 1.6, abs=0.04)


def test_override_doesnt_follow_master_and_use_master_restores():
    MASTER.set(2.0)
    lay = _layer("circle", size=4.0)
    assert lay["size_master"] == "4.0"
    frames, _ = play({**lay, "spread": 0, "trim": None}, seconds=6, fps=40)
    assert _extent(frames, "mh_a", 0) == pytest.approx(4.0, abs=0.04)
    MASTER.set(6.0)  # Master moves: the override stays
    frames, _ = play({**lay, "spread": 0, "trim": None}, seconds=6, fps=40)
    assert _extent(frames, "mh_a", 0) == pytest.approx(4.0, abs=0.04)
    fx, _, _ = parse_fx({"circle": {"size": 4.0}, "ballyhoo": {"size": "master"}}, {})
    assert fx == {"circle": {"size": 4.0}, "ballyhoo": {}}  # master = no key
    items = rig_items({"fx": fx})
    assert mm.kind(items["circle"]) == "4.0" and mm.kind(items["ballyhoo"]) == "master"
    for bad in ({"circle": {"size": 11}}, {"circle": {"size": "big"}}, {"kit": {"size": 2}}, {"rainbow": {"size": 2}}):
        with pytest.raises(ConfigError, match="size"):
            parse_fx(bad, {})


def test_uncalibrated_head_uses_its_place_else_the_default_throw():
    MASTER.set(3.0)
    lay = {**_layer("pan_sweep"), "spread": 0, "trim": None}
    frames, _ = play(lay, calibrated=False, seconds=8, fps=40)
    pans = [f["mh_a"][0] for f in frames]
    want = 2 * math.degrees(math.atan(1.5 / 5.0)) / 540  # r 1.5 m at the 5 m default throw, MHL36 pan 540
    assert max(pans) - min(pans) == pytest.approx(want, rel=0.02)
    assert MASTER.distance("mh_a") == (5.0, False)
    MASTER.places = {"mh_a": (0.0, 2.0, 2.5)}  # a Setup place 2.5 m above mid-stage
    MASTER.centre = (0.0, 2.0, 0.0)
    frames, _ = play(lay, calibrated=False, seconds=8, fps=40)
    pans = [f["mh_a"][0] for f in frames]
    assert max(pans) - min(pans) == pytest.approx(2 * math.degrees(math.atan(1.5 / 2.5)) / 540, rel=0.02)
    tilts = [f["mh_a"][1] for f in play({**_layer("tilt_sweep"), "spread": 0, "trim": None}, calibrated=False,
                                        seconds=6, fps=40)[0]]
    assert max(tilts) - min(tilts) == pytest.approx(2 * math.degrees(math.atan(1.5 / 2.5)) / 270, rel=0.02)


def test_head_trim_still_scales_on_top():
    MASTER.set(2.0)
    lay = {**_layer("pan_sweep"), "spread": 0, "trim": True}  # compose marks the Autopilot's layer
    TRIM.set(width=100)
    frames, _ = play(lay, seconds=8, fps=40)
    assert _extent(frames, "mh_a", 0) == pytest.approx(4.0, abs=0.05)  # Master 2 m, Width x2


def test_glide_reaches_the_new_size_in_about_a_second_with_no_jump():
    MASTER.value(0.0)
    MASTER.set(10.0)
    vals = [MASTER.value(k / 40) for k in range(1, 50)]
    steps = [b - a for a, b in zip([3.0] + vals, vals, strict=False)]
    assert max(steps) <= (mm.SIZE_RANGE[1] - mm.SIZE_RANGE[0]) / mm.GLIDE_S / 40 + 1e-9
    assert vals[40] == 10.0  # 7 m of a 9.5 m range: there within 1 s
    # while lit: a frame-to-frame pan step stays small (2 % of range)
    MASTER.reset()
    MASTER.set(1.0)
    lay = {**_layer("pan_sweep"), "spread": 0, "trim": None, "period_s": 30}
    from test_stage_fx import setup

    from dmx_suite.scenes import ScenePlayer, parse_scene

    patch, rig, pal = setup(False)
    sc = parse_scene({"name": "t", "layers": [{"fixtures": ["mh_a"], "effect": "move", **lay}]}, patch, pal)
    player = ScenePlayer(sc, rig, 0.0)
    last = None
    for k in range(200):
        if k == 40:
            MASTER.set(10.0)
        look = player(k / 40)
        pan = look.fixtures["mh_a"].pan
        if last is not None:
            assert abs(pan - last) < 0.02
        last = pan


def test_format_20_upgrade_pins_old_rigs_as_before_and_their_layers_are_unchanged():
    """The 19 -> 20 step on its own (bug run 09/12/2026 B3: format 21 drops the pins again, test_bugs_2026_12_09)."""
    assert FORMAT >= 20
    old = {"name": "r", "profile": "generic",
           "autopilot": {"fx": {"circle": {"priority": 4}, "ballyhoo": {"size": 4.0}},
                         "variants": {"fan_v1": {"of": "fan", "params": {"period_s": 12}},
                                      "kit_v1": {"of": "kit"}}}}
    new = _rig_19_to_20(copy.deepcopy(old))
    ap = new["autopilot"]
    assert ap["fx"]["circle"] == {"priority": 4, "size": "as_before"}
    assert ap["fx"]["ballyhoo"] == {"size": 4.0}  # a size already set is kept
    assert all(ap["fx"][i]["size"] in ("as_before", 4.0) for i in SIZED if i not in AFTER_20)
    assert not any(i in ap["fx"] for i in AFTER_20)  # v23 A1: sized after format 20, nothing to keep
    assert "kit" not in ap["fx"] and ap["variants"]["fan_v1"]["size"] == "as_before"
    assert "size" not in ap["variants"]["kit_v1"]
    assert ap["move_master"] == {"size_m": 3.0}
    assert _rig_19_to_20({"name": "r"})["autopilot"]["fx"]["circle"] == {"size": "as_before"}
    cfg = parse_config(ap)
    items = rig_items(cfg)
    # "as before" = the v21 layer: old size scaling, no Master keys
    for i in (x for x in SIZED if x != "ballyhoo" and x not in AFTER_20):
        for ride in (RideSettings(), RideSettings(size=0.9)):
            it = items[i]
            lay = _apply_ride(copy.deepcopy(it.layer), it, ride)
            assert "size_master" not in lay and "size_k" not in lay
            assert lay["size"] == round(min(0.5, float(it.layer.get("size", 0.2)) * (0.4 + 1.2 * ride.size)), 4)


def test_as_before_frames_are_byte_identical_both_spaces():
    it = rig_items(parse_config({"fx": {"circle": {"size": "as_before"}}}))["circle"]
    lay = _apply_ride(copy.deepcopy(it.layer), it, RideSettings())
    old = {**copy.deepcopy(BY_ID["circle"].layer), "size": round(0.15 * 1.0, 4), "spread": 0.5}  # what v21 composed
    for cal in (True, False):
        a, _ = play(lay, calibrated=cal, seconds=10)
        MASTER.set(9.0)  # Master doesn't touch an "as before" FX
        b, _ = play(old, calibrated=cal, seconds=10)
        assert a == b


def test_settings_checked_and_merged():
    assert parse_config({"move_master": {"size_m": 2.5}})["move_master"] == {"size_m": 2.5}
    assert parse_config(None)["move_master"] == {}
    for bad in ({"size_m": 0.1}, {"size_m": 11}, {"size": 2}, {"midi_range_m": [6, 1]}, {"default_throw_m": True}):
        with pytest.raises(ConfigError, match="move_master"):
            parse_config({"move_master": bad})
    got = merge_settings({"move_master": {"size_m": 2.0, "default_throw_m": 6}}, {"move_master": {"size_m": 4}})
    assert got["move_master"] == {"size_m": 4, "default_throw_m": 6}
    assert MASTER.from_midi(0) == 1.0 and MASTER.from_midi(1) == 6.0


def test_app_live_master_save_gig_lock_midi_overrides(running):
    app, url, root = running
    code, st = call(url + "/api/autopilot/move_master", "POST", {"size_m": 2.5})
    assert code == 200 and st["size_m"] == 2.5 and MASTER.target == 2.5
    app._master_pending.cancel()
    app._master_save()
    saved = yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8"))["autopilot"]["move_master"]
    assert saved["size_m"] == 2.5
    code, _ = call(url + "/api/autopilot/move_master", "POST", {"size_m": 99})
    assert code == 400
    # per-FX override and Use master
    code, r = call(url + "/api/autopilot/fx", "POST", {"action": "size", "items": ["circle"], "size": 4})
    assert code == 200
    code, it = call(url + "/api/autopilot/fx", "POST", {"action": "get", "item": "circle"})
    assert it["size"] == "4.0" and it["size_info"]["kind"] == "override" and it["size_info"]["size_m"] == 4.0
    code, it = call(url + "/api/autopilot/fx", "POST", {"action": "get", "item": "kit"})
    assert it["size_info"]["kind"] == "none"
    # gig lock: Master and MIDI still work, overrides / Set all are refused
    app.set_gig_lock(True)
    code, st = call(url + "/api/autopilot/move_master", "POST", {"size_m": 3.5})
    assert code == 200 and st["size_m"] == 3.5
    app._master_pending.cancel()
    app._master_save()
    saved = yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8"))["autopilot"]["move_master"]
    assert saved["size_m"] == 3.5
    msg = app.ride_action("move_size_master", {}, level=1.0)
    assert "6 m" in msg and MASTER.target == 6.0
    app._master_pending.cancel()
    code, _ = call(url + "/api/autopilot/fx", "POST", {"action": "size", "items": ["circle"], "size": "master"})
    assert code != 200
    app.set_gig_lock(False)
    code, r = call(url + "/api/autopilot/fx", "POST", {"action": "size", "items": ["circle"], "size": "master"})
    assert code == 200
    code, it = call(url + "/api/autopilot/fx", "POST", {"action": "get", "item": "circle"})
    assert it["size"] == "master"
    code, r = call(url + "/api/autopilot")
    assert r["move_master"]["size_m"] == 6.0 and r["move_master"]["midi_range_m"] == [1.0, 6.0]
    # undo puts an override back
    call(url + "/api/autopilot/fx", "POST", {"action": "size", "items": ["ballyhoo"], "size": 5})
    call(url + "/api/undo", "POST", {})
    code, it = call(url + "/api/autopilot/fx", "POST", {"action": "get", "item": "ballyhoo"})
    assert it["size"] == "master"


def test_guide_and_tools_list():
    from dmx_suite.claude_tools import GUIDE, guide_tool_names

    assert "MOVE FX MASTER SIZE" in GUIDE and "set_fx_size" in guide_tool_names()


def test_rule_8_still_clamps_a_big_master_both_profiles():
    """Master 10 m with Feel size full on every head: no frame leaves the head limits (rule 8, both profiles)."""
    from dmx_suite.palettes import Palettes
    from dmx_suite.scenes import ScenePlayer, parse_scene

    for profile in PROFILES:
        MASTER.reset()
        e, _, clock = build(profile, look={"fixtures": {"mh_a": {"colour": [1, 1, 1]}}})
        MASTER.set(10.0)
        MASTER.throw = 0.5  # a head very close to the shape: huge angles
        lay = _layer("ballyhoo", RideSettings(size=1.0))
        sc = parse_scene({"name": "t", "layers": [{"fixtures": ["mh_a"], **lay}]}, e.rig.patch, Palettes())
        player = ScenePlayer(sc, e.rig, clock())
        lim = e.rig.limit("mh_a")
        seen = set()
        for _ in range(160):
            clock.advance(0.025)
            e.set_look(player(clock()))
            e.tick()
            pan, tilt = e.rules.out_position["mh_a"]
            assert lim.pan[0] - 1e-6 <= pan <= lim.pan[1] + 1e-6 and lim.tilt[0] - 1e-6 <= tilt <= lim.tilt[1] + 1e-6
            seen |= e.rules.clamped
        assert "mh_a" in seen  # held back: shown as "limited"


def test_a_master_change_changes_no_haze_or_colour_both_profiles():
    """Rule 5 / 6: the Master size moves heads only."""
    from dmx_suite.palettes import Palettes
    from dmx_suite.scenes import ScenePlayer, parse_scene

    for profile in PROFILES:
        MASTER.reset()
        e, _, clock = build(profile, look={"fixtures": {"mh_a": {"colour": [1, 0, 0]}}})
        lay = _layer("circle")
        sc = parse_scene({"name": "t", "layers": [{"fixtures": ["mh_a"], **lay}]}, e.rig.patch, Palettes())
        player = ScenePlayer(sc, e.rig, clock())
        e.set_look(player(clock()))
        e.tick()
        before = {k: v.colour for k, v in player(clock()).fixtures.items()}
        MASTER.set(8.0)
        clock.advance(0.5)
        after = {k: v.colour for k, v in player(clock()).fixtures.items()}
        assert before == after
