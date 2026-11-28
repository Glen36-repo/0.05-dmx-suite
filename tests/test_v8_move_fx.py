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
