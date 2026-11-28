"""v8 Part B: Move FX. Every Move FX writes pan / tilt through `Run.aim` (one place for v9's stage space);
the new Move FX, Position and Point tour."""

import re
from pathlib import Path

EFFECTS = Path(__file__).resolve().parents[1] / "dmx_suite" / "effects"


def test_every_move_fx_aims_through_run_aim():
    """No effect writes a head's pan / tilt itself (v9 adds stage space in Run.aim)."""
    bad = []
    for f in EFFECTS.glob("*.py"):
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"\.(pan|tilt)\s*(,\s*\w+\.(pan|tilt))?\s*=(?!=)", line) and not (
                    f.name == "base.py" and "def aim" in f.read_text(encoding="utf-8")
                    and line.strip().startswith(("fl.pan = min", "fl.tilt = min"))):
                bad.append(f"{f.name}:{i}: {line.strip()}")
    assert bad == []


def test_mirror_and_crossfire_split_at_the_centreline():
    from dmx_suite.effects.base import Unit
    from dmx_suite.effects.ride import _right_side

    # three heads, stage centre left of their own middle: two on the right of the line
    us = [Unit("a", None, 0, 0.0, 0.5, cx=0.3, cy=0.5), Unit("b", None, 1, 0.4, 0.5, cx=0.3, cy=0.5),
          Unit("c", None, 2, 1.0, 0.5, cx=0.3, cy=0.5)]
    assert _right_side(us) == {"b", "c"}
    # every head on one side of the line: split by their own middle (so Mirror still mirrors)
    one_side = [Unit(u.fid, None, u.index, u.x, 0.5, cx=1.5, cy=0.5) for u in us]
    assert _right_side(one_side) == {"c"}
    no_rig = [Unit(u.fid, None, u.index, u.x, 0.5) for u in us]
    assert _right_side(no_rig) == {"c"}


def test_point_setting_kinds():
    import pytest

    from dmx_suite.effects.base import Param, ParseCtx, known_points, parse_value
    from dmx_suite.fixtures import ConfigError
    from dmx_suite.fxoverrides import _point_names
    from dmx_suite.look import LookError
    from dmx_suite.showfiles import load_show

    files = load_show(Path(__file__).resolve().parents[1] / "shows")
    ctx = ParseCtx(files.patch, files.palettes, ["mh_a", "mh_b"], "t")
    assert parse_value(Param("p", "point"), "kit", ctx) == "kit"
    assert parse_value(Param("p", "points"), "kit, singer", ctx) == ["kit", "singer"]
    got = parse_value(Param("p", "head_points"), {"mh_a": "kit", "mh_b": ["a", "b"]}, ctx)
    assert got == {"mh_a": ["kit"], "mh_b": ["a", "b"]}
    for kind, bad, msg in (("point", "Kit!", "isn't a point name"), ("points", 3, "list"),
                           ("head_points", {"uking_l": "kit"}, "isn't one of this layer's heads")):
        with pytest.raises(LookError, match=msg):
            parse_value(Param("p", kind), bad, ctx)
    first = sorted(files.palettes.positions)[0]
    assert known_points(ctx, [first, "nowhere"], "t") == [first]
    assert any("nowhere" in w for w in files.palettes.warnings)
    assert _point_names("head_points", {"mh_a": "kit"}, "x") == {"mh_a": ["kit"]}
    with pytest.raises(ConfigError):
        _point_names("points", [], "x")


# ---------------------------------------------------------------- the ten new Move FX (item 11)

import copy  # noqa: E402

import pytest  # noqa: E402

from dmx_suite.engine import Engine  # noqa: E402
from dmx_suite.fixtures import parse_patch  # noqa: E402
from dmx_suite.look import parse_look  # noqa: E402
from dmx_suite.output import LogDriver  # noqa: E402
from dmx_suite.palettes import parse_palettes  # noqa: E402
from dmx_suite.rig import parse_rig  # noqa: E402
from dmx_suite.scenes import ScenePlayer, parse_scene  # noqa: E402

V8_PATTERNS = ["fly_out", "converge", "beat_stabs", "pendulum", "spiral", "shape", "lissajous", "tilt_nod", "sky_scan",
               "contrast"]
ZONE = {"name": "Mirror", "shape": "ellipse", "centre": [65, 15], "radius": [8, 6]}  # clear of the role points
POINTS = {"kit": {"heads": {"*": {"pan": 0.5, "tilt": 0.35}}}, "singer": {"heads": {"*": {"pan": 0.45, "tilt": 0.2}}},
          "audience_l": {"heads": {"*": {"pan": 0.2, "tilt": 0.6}}}, "audience_r": {"heads": {"*": {"pan": 0.8, "tilt": 0.6}}}}


def rig_with(n_heads, profile="0.05_band", points=True):
    from conftest import PATCH, RIG

    patch = copy.deepcopy(PATCH)
    for i, h in enumerate(["mh_b", "mh_c", "mh_d"][: n_heads - 1]):
        patch["fixtures"].append({"id": h, "type": "head", "address": 80 + 20 * i, "groups": ["heads", "movers"]})
    p = parse_patch(patch)
    heads = ["mh_a", "mh_b", "mh_c", "mh_d"][:n_heads]
    rig = parse_rig({**RIG, "profile": profile, "head_limits": {h: {"pan": [10, 90], "tilt": [5, 75]} for h in heads},
                     "head_zones": {h: [ZONE] for h in heads}, **({"positions": POINTS} if points else {})}, p)
    return p, rig, heads


def play(pattern, n_heads=2, profile="0.05_band", seconds=60.0, points=True, **extra):
    from conftest import Clock

    p, rig, heads = rig_with(n_heads, profile, points)
    pal = parse_palettes({"colours": {"red": [1, 0, 0]}}, p).with_points(rig.points)
    sc = parse_scene({"layers": [{"fixtures": heads, "colour": "red"},
                                 {"fixtures": heads, "effect": "move", "pattern": pattern, "period_s": 4, "size": 0.3,
                                  **extra}]}, p, pal, "t")
    clock = Clock()
    e = Engine(rig, [LogDriver()], parse_look({}, p), clock=clock)
    e.set_source(ScenePlayer(sc, rig, clock()))
    out = []
    for _ in range(int(seconds * 40)):
        clock.advance(1 / 40)
        e.tick()
        out.append({h: (_axis(e, h, "pan"), _axis(e, h, "tilt")) for h in heads + ["uk"]})
    return e, out, heads


def _axis(e, fid, role):
    from rulecheck import _axis as ax

    return ax(e, fid, role)


@pytest.mark.parametrize("profile", ["0.05_band", "generic"])
@pytest.mark.parametrize("pattern", V8_PATTERNS)
def test_new_move_fx_keep_limits_and_zones(pattern, profile):
    """Rule 8 at output: 60 s of each new Move FX, every head inside its limits and never inside its zone."""
    e, frames, heads = play(pattern, 4 if pattern in ("contrast", "pendulum") else 2, profile)
    z = e.rig.head_zones["mh_a"][0]
    tol = 1 / 65535 * 2
    uk0 = frames[0]["uk"]
    moved = set()
    for f in frames:
        assert f["uk"] == uk0  # rule 7: colour-only heads never move
        for h in heads:
            pan, tilt = f[h]
            assert 0.1 - tol <= pan <= 0.9 + tol and 0.05 - tol <= tilt <= 0.75 + tol, (pattern, h, pan, tilt)
            assert not z.inside((pan, tilt), margin=1e-3), (pattern, h, pan, tilt)
            if f[h] != frames[0][h]:
                moved.add(h)
    assert moved == set(heads), pattern  # every head moves


def test_fly_out_goes_out_to_the_sides_and_back():
    _, frames, heads = play("fly_out", 2, seconds=4, points=True)
    a, b = [f["mh_a"] for f in frames], [f["mh_b"] for f in frames]
    out = frames[int(0.4 * 160)]  # held out
    assert abs(out["mh_a"][0] - 0.2) < 0.01 and abs(out["mh_b"][0] - 0.8) < 0.01  # left head left, right head right
    home = frames[-2]
    assert abs(home["mh_a"][0] - 0.5) < 0.01 and abs(home["mh_a"][1] - 0.35) < 0.01  # back on the kit
    assert a and b


def test_converge_alternates_kit_and_singer():
    _, frames, _ = play("converge", 2, seconds=8)
    first, second = frames[int(0.375 * 160)], frames[160 + int(0.375 * 160)]
    assert first["mh_a"] == pytest.approx(first["mh_b"], abs=0.002) and abs(first["mh_a"][1] - 0.35) < 0.01  # kit
    assert abs(second["mh_a"][1] - 0.2) < 0.01  # then the singer


def test_role_points_fall_back_to_defaults():
    _, frames, _ = play("fly_out", 2, seconds=4, points=False)  # no saved points: default spots
    out = frames[int(0.4 * 160)]
    assert abs(out["mh_a"][0] - 0.3) < 0.01 and abs(out["mh_b"][0] - 0.7) < 0.01


def test_beat_stabs_on_beats_and_on_snare_hits():
    _, frames, _ = play("beat_stabs", 2, seconds=4, beats=1)
    held = {(round(f["mh_a"][0], 2), round(f["mh_a"][1], 2)) for f, g in zip(frames, frames[1:]) if f["mh_a"] == g["mh_a"]}
    spots = {(round(v["heads"]["*"]["pan"], 2), round(v["heads"]["*"]["tilt"], 2)) for v in POINTS.values()}
    assert len(held) >= 2 and held <= spots  # 120 BPM: a saved spot each beat, held between jumps
    from dmx_suite import drums
    from dmx_suite.drums import DrumBus

    old = drums.BUS
    drums.BUS = DrumBus()
    try:
        _, quiet, _ = play("beat_stabs", 2, seconds=2, on="snare")
        assert len({f["mh_a"] for f in quiet}) == 1  # no snare: it holds
    finally:
        drums.BUS = old


def test_shapes_and_sky_scan():
    for shape in ("square", "triangle", "star"):
        _, frames, _ = play("shape", 2, seconds=4, shape=shape)
        assert len({round(f["mh_a"][0], 3) for f in frames}) > 20
    _, frames, _ = play("sky_scan", 2, seconds=4)
    assert all(f["mh_a"][1] >= 0.74 for f in frames)  # up at the ceiling (the tilt limit, 75 %)
    assert any(f["mh_a"][0] < 0.4 for f in frames) and any(f["mh_a"][0] > 0.6 for f in frames)  # wide


def test_new_items_in_the_bank():
    from dmx_suite.fxbanks import BY_ID

    for k in ["fly_out", "converge", "beat_stabs", "pendulum", "spiral", "shape", "lissajous", "tilt_nod", "sky_scan",
              "contrast"]:
        it = BY_ID[k]
        assert it.bank == "move" and it.layer["pattern"] == k and it.label
    assert BY_ID["lissajous"].moods == ("low",) and BY_ID["fly_out"].needs["heads"] == 2
