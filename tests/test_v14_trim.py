# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v14 Part B: Autopilot head trim. Width doubles / halves a head's movement about the same centre (pan / tilt and
in the room), Throw moves a calibrated head's pool 3 m; trim 0 = exactly as written; only layers marked `trim`
(the Autopilot's Move layer) and only the shape Move FX; glide, no jump; the rule layer still holds the heads in
their limits and out of room zones (both profiles); settings checked; the app's live control, link, saving,
gig lock, MIDI and status. v14 after review: one Width / Throw for the whole rig (not per head)."""

import math

import pytest
import yaml
from test_stage_fx import floor_hit, play
from test_web import SHOWS, call, running  # noqa: F401 - pytest fixture

from dmx_suite import headtrim
from dmx_suite.autopilot import merge_settings, parse_config
from dmx_suite.fixtures import ConfigError
from dmx_suite.fxbanks import Pick, compose
from dmx_suite.headtrim import TRIM

from rulecheck import PROFILES, build


@pytest.fixture(autouse=True)
def _clean_trim():
    TRIM.reset()
    yield
    TRIM.reset()


def _span(frames, fid, i):
    vals = [f[fid][i] for f in frames]
    return max(vals) - min(vals), (max(vals) + min(vals)) / 2


def test_width_doubles_and_halves_pan_span_head_space():
    base, _ = play({"pattern": "pan_sweep", "period_s": 4, "size": 0.1, "trim": True}, calibrated=False, seconds=4)
    s0, c0 = _span(base, "mh_a", 0)
    for w, k in ((100, 2.0), (-100, 0.5)):
        TRIM.reset()
        TRIM.set(width=w)
        got, _ = play({"pattern": "pan_sweep", "period_s": 4, "size": 0.1, "trim": True}, calibrated=False, seconds=4)
        s, c = _span(got, "mh_a", 0)
        assert s == pytest.approx(s0 * k, rel=0.02) and c == pytest.approx(c0, abs=1e-3)


def test_width_and_throw_in_the_room():
    layer = {"pattern": "pan_sweep", "period_s": 4, "size_m": 1.0, "spread": 0, "trim": True}
    base, pal = play(layer, seconds=4)
    TRIM.set(width=100, throw=100)
    got, _ = play(layer, seconds=4)
    c = pal.stage.centre
    xs0 = [floor_hit("mh_a", f["mh_a"])[0] - c[0] for f in base]
    xs = [floor_hit("mh_a", f["mh_a"])[0] - c[0] for f in got]
    assert max(xs) - min(xs) == pytest.approx(2 * (max(xs0) - min(xs0)), rel=0.03)  # twice as wide
    y0 = sum(floor_hit("mh_a", f["mh_a"])[1] for f in base) / len(base)
    y1 = sum(floor_hit("mh_a", f["mh_a"])[1] for f in got) / len(got)
    assert y0 - y1 == pytest.approx(headtrim.THROW_M, abs=0.05)  # 3 m toward the audience (-y)
    yb0 = sum(floor_hit("mh_b", f["mh_b"])[1] for f in base) / len(base)
    yb1 = sum(floor_hit("mh_b", f["mh_b"])[1] for f in got) / len(got)
    assert yb0 - yb1 == pytest.approx(headtrim.THROW_M, abs=0.05)  # the whole rig: every head the same


def test_zero_trim_and_unmarked_layers_are_exactly_as_written():
    layer = {"pattern": "circle", "period_s": 4, "size": 0.1}
    plain, _ = play(layer, calibrated=False, seconds=2)
    marked, _ = play({**layer, "trim": True}, calibrated=False, seconds=2)
    assert plain == marked  # trim 0: identical
    TRIM.set(width=80, throw=-50)
    unmarked, _ = play(layer, calibrated=False, seconds=2)
    assert unmarked == plain  # not the Autopilot's layer (an Override / scene): never trimmed


def test_point_move_fx_are_not_trimmed():
    TRIM.set(width=100, throw=100)
    for pat in ("follow",):
        a, _ = play({"pattern": pat, "period_s": 4, "trim": True}, seconds=1)
        TRIM.reset()
        b, _ = play({"pattern": pat, "period_s": 4, "trim": True}, seconds=1)
        assert a == b, pat
    assert "follow" not in headtrim.TRIMMED_PATTERNS and "point" not in headtrim.TRIMMED_PATTERNS
    for pat in ("fly_out", "converge", "beat_stabs", "random_points"):
        assert pat not in headtrim.TRIMMED_PATTERNS


def test_glide_has_no_jump():
    TRIM.value(0.0)  # starts at 0
    TRIM.set(width=100)
    steps = [TRIM.value(k / 40)[0] for k in range(1, 60)]
    jumps = [b - a for a, b in zip([0.0] + steps, steps, strict=False)]
    assert max(jumps) <= 2 * headtrim.RANGE / headtrim.GLIDE_S / 40 + 1e-9
    assert steps[-1] == 100.0  # there within GLIDE_S / 2 for a half-range change


def test_compose_marks_only_the_move_layer():
    from dmx_suite.classify import auto_rig
    from dmx_suite.showfiles import load_show

    files = load_show(SHOWS)
    ar = auto_rig(files.rig)
    _, sc = compose_pick(ar, files)
    moves = [ly for ly in sc["layers"] if ly.get("effect") == "move"]
    assert moves and all(ly.get("trim") is True for ly in moves)
    assert not any(ly.get("trim") for ly in sc["layers"] if ly.get("effect") != "move")


def compose_pick(ar, files):
    pick = Pick("pan_sweep", "static", "warm")
    return None, compose(pick, ar, ["red", "blue"])


def test_rule_8_wins_with_full_throw_both_profiles():
    """Throw +100 and Width +100 on every head: no frame leaves the head limits (rule 8, both profiles)."""
    for profile in PROFILES:
        TRIM.reset()
        e, _, clock = build(profile, look={"fixtures": {"mh_a": {"colour": [1, 1, 1]}}})
        TRIM.set(width=100, throw=100)
        from dmx_suite.palettes import Palettes
        from dmx_suite.scenes import ScenePlayer, parse_scene

        sc = parse_scene({"name": "t", "layers": [{"fixtures": ["mh_a"], "effect": "move", "pattern": "audience",
                                                   "period_s": 2, "size": 0.5, "trim": True}]}, e.rig.patch, Palettes())
        player = ScenePlayer(sc, e.rig, clock())
        lim = e.rig.limit("mh_a")
        seen = set()
        for _ in range(120):
            clock.advance(0.025)
            e.set_look(player(clock()))
            e.tick()
            pan, tilt = e.rules.out_position["mh_a"]
            assert lim.pan[0] - 1e-6 <= pan <= lim.pan[1] + 1e-6 and lim.tilt[0] - 1e-6 <= tilt <= lim.tilt[1] + 1e-6
            seen |= e.rules.clamped
        assert "mh_a" in seen  # held back: the slider says "limited by zone"


def test_settings_checked():
    cfg = parse_config({"head_trim": {"width": -40, "throw": 30}})
    assert cfg["head_trim"] == {"width": -40.0, "throw": 30.0}
    assert parse_config(None)["head_trim"] == {}
    for bad in ({"width": 101}, {"wide": 1}, {"mh_a": {"width": 10}}, ["width"], {"throw": True}):
        with pytest.raises(ConfigError, match="head_trim"):
            parse_config({"head_trim": bad})
    assert merge_settings({}, {"head_trim": {"width": 10}})["head_trim"] == {"width": 10}
    both = merge_settings({"head_trim": {"width": 10, "throw": 20}}, {"head_trim": {"throw": -5}})["head_trim"]
    assert both == {"width": 10, "throw": -5}  # one changed, the other kept


def test_app_live_trim_save_gig_lock_and_midi(running):
    app, url, root = running
    heads = app.trim_heads()
    assert heads and all(not app.engine.rig.patch.fixtures[h].type.colour_only for h in heads)
    code, st = call(url + "/api/autopilot/trim", "POST", {"width": -50, "throw": 20})
    assert code == 200 and st["width"] == -50.0 and st["throw"] == 20.0 and TRIM.target == (-50.0, 20.0)
    code, st = call(url + "/api/autopilot/trim", "POST", {"width": 0})
    assert st["width"] == 0.0 and st["throw"] == 20.0  # only what's sent changes
    app._trim_pending.cancel()
    app._trim_save()  # what the 1 s timer does
    saved = yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8"))["autopilot"]["head_trim"]
    assert saved == {"width": 0.0, "throw": 20.0}
    # gig lock: the trim (and its save) still work, other edits don't
    app.set_gig_lock(True)
    code, st = call(url + "/api/autopilot/trim", "POST", {"throw": 40})
    assert code == 200 and st["throw"] == 40.0
    app._trim_pending.cancel()
    app._trim_save()
    saved = yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8"))["autopilot"]["head_trim"]
    assert saved["throw"] == 40.0
    with pytest.raises(Exception, match="gig lock"):
        app.save_autopilot({"darkness": 10})  # nothing else unlocks
    msg = app.ride_action("trim_width", {}, level=1.0)  # MIDI CC 127: +100, the whole rig
    assert "+100" in msg and TRIM.target[0] == 100.0
    app._trim_pending.cancel()
    app.set_gig_lock(False)
    code, r = call(url + "/api/autopilot")
    assert r["head_trim"]["width"] == 100.0 and "clamping" in r["head_trim"]


def test_restart_keeps_the_trim(tmp_path):
    import shutil

    from dmx_suite.app import App
    from dmx_suite.output import LogDriver
    from dmx_suite.showfiles import load_show

    shutil.copytree(SHOWS, tmp_path / "s")
    rig = tmp_path / "s" / "rigs" / "full.yaml"
    d = yaml.safe_load(rig.read_text(encoding="utf-8"))
    d.setdefault("autopilot", {})["head_trim"] = {"width": 30, "throw": -20}
    rig.write_text(yaml.safe_dump(d, sort_keys=False), encoding="utf-8")
    app = App(load_show(tmp_path / "s"), [LogDriver()], log_dir=tmp_path / "logs")
    try:
        assert TRIM.target == (30.0, -20.0)
        st = app.trim_status()
        assert (st["width"], st["throw"]) == (30.0, -20.0)
    finally:
        app.engine.stop()
    assert math.isfinite(TRIM.target[0])


def test_full_throw_never_puts_a_beam_in_the_audience_zone_both_profiles():
    """A calibrated head on an Autopilot sweep with Throw +100 (and Width +100): the room zone holds (rule 8)."""
    import copy

    from test_stage_fx import UPRIGHT

    from dmx_suite import stagegeo as g
    from dmx_suite.palettes import Palettes
    from dmx_suite.scenes import ScenePlayer, parse_scene
    from dmx_suite.stagepoints import with_stage_points

    zone = {"name": "Audience eyes", "x": [-6, 6], "y": [-8, 0], "z": [1.0, 2.2]}
    for profile in PROFILES:
        TRIM.reset()
        rig = {"head_limits": {}, "calibration": {"stage": {"width": 6, "depth": 4}, "heads": {"mh_a": UPRIGHT.to_dict()}},
               "room_zones": [zone]}
        e, _, clock = build(profile, rig=copy.deepcopy(rig), look={"fixtures": {"mh_a": {"colour": [1, 1, 1]}}})
        pal = with_stage_points(Palettes().with_points(e.rig.points), e.rig)
        TRIM.set(width=100, throw=100)
        sc = parse_scene({"name": "t", "layers": [{"fixtures": ["mh_a"], "effect": "move", "pattern": "pan_sweep",
                                                   "period_s": 3, "size_m": 2.0, "plane": "height", "height": 1.6,
                                                   "trim": True}]}, e.rig.patch, pal)
        player = ScenePlayer(sc, e.rig, clock())
        box = e.rig.room_zones[0]
        asked_in = 0
        for _ in range(200):
            clock.advance(0.025)
            look = player(clock())
            fl = look.fixtures["mh_a"]
            asked_in += bool(g.beam_crosses(UPRIGHT, fl.pan, fl.tilt, [box]))
            e.set_look(look)
            e.tick()
            pan, tilt = e.rules.out_position["mh_a"]
            assert not g.beam_crosses(UPRIGHT, pan, tilt, [box]), (profile, pan, tilt)
        assert asked_in > 0  # the trim really did ask for the audience: the zone held it back


def test_every_autopilot_move_fx_unchanged_at_zero_trim():
    """Trim 0: every Move FX in the bank gives exactly the frames it gave before v14 (with and without the mark),
    on calibrated and uncalibrated heads."""
    from dmx_suite.fxbanks import ITEMS

    for it in [i for i in ITEMS if i.bank == "move" and i.layer.get("effect") == "move"]:
        layer = {k: v for k, v in it.layer.items() if k != "effect"}
        for cal in (False, True):
            a, _ = play(layer, calibrated=cal, seconds=1)
            b, _ = play({**layer, "trim": True}, calibrated=cal, seconds=1)
            assert a == b, (it.id, cal)
