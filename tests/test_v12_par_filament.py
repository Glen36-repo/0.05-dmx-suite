# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v12 items 1 and 2: filament emulation (rise / fall / warm dim, colour only) and the PAR chase / PAR bump Colour
FX (whole fixtures only, on the beat, preferring the PAR palettes)."""

import pytest
from test_autopilot import app  # noqa: F401 - pytest fixture

from dmx_suite.filament import Filament, parse
from dmx_suite.fixtures import ConfigError
from dmx_suite.fxbanks import BY_ID, Pick
from dmx_suite.scenes import ScenePlayer, parse_scene
from dmx_suite.tempo import BEAT_S

FRAME = 1 / 40


def _time_to(fil, target, cond, key=("a", -1)):
    t = 0.0
    while t < 5:
        c = fil.step(key, target, FRAME)
        t += FRAME
        if cond(c):
            return t
    return None


def test_filament_rise_and_fall_times():
    fil = Filament(parse({"rise_ms": 120, "fall_ms": 450}, None, "t"))
    fil.step(("a", -1), {}, FRAME)  # starts dark
    rise = _time_to(fil, {"red": 1.0}, lambda c: c.get("red", 0) >= 0.999)
    assert rise == pytest.approx(0.12, rel=0.1)
    fall = _time_to(fil, {}, lambda c: c.get("red", 0) <= 0.001)
    assert fall == pytest.approx(0.45, rel=0.1)


def test_warm_dim_reddens_on_the_way_down():
    fil = Filament(parse({"fall_ms": 1000, "warm_dim": True}, None, "t"))
    fil.step(("a", -1), {"red": 1.0, "green": 1.0, "blue": 1.0}, FRAME)
    for _ in range(4):
        fil.step(("a", -1), {"red": 1.0, "green": 1.0, "blue": 1.0}, FRAME)
    for _ in range(20):  # half way down
        c = fil.step(("a", -1), {}, FRAME)
    assert c["red"] > c["green"] > c["blue"]  # toward amber as it falls
    cold = Filament(parse({"fall_ms": 1000}, None, "t"))
    cold.step(("a", -1), {"red": 1.0, "green": 1.0, "blue": 1.0}, FRAME)
    for _ in range(20):
        c2 = cold.step(("a", -1), {}, FRAME)
    assert c2["red"] == pytest.approx(c2["blue"])  # no warm dim: the colour just falls


def test_filament_settings_checked():
    assert parse(True, None, "t") == {"rise_s": 0.12, "fall_s": 0.45, "warm_dim": False}
    assert parse({"rise_ms": 50}, True, "t")["warm_dim"] is True
    for bad, warm, msg in (({"rise_ms": -1}, None, "0-10000"), ({"speed": 1}, None, "rise_ms, fall_ms"),
                           (None, True, "needs filament on")):
        with pytest.raises(ConfigError, match=msg):
            parse(bad, warm, "t")


def _player(app, layer):
    sc = parse_scene({"name": "t", "layers": [layer]}, app.files.patch, app.files.palettes, "t")
    return ScenePlayer(sc, app.engine.rig, 0.0)


def test_filament_on_a_scene_layer_colour_only(app):
    # a colour chase between red and off, one step a second: the falls are slewed, never a dimmer
    pl = _player(app, {"fixtures": ["wash_l"], "effect": "colour_chase", "colours": ["red", "off"], "period_s": 2.0,
                       "filament": {"rise_ms": 120, "fall_ms": 450}})
    levels = []
    t = 0.0
    while t < 2.0:
        look = pl(t)
        fl = look.fixtures["wash_l"]
        assert fl.intensity is None  # profile rule 1: colour only
        levels.append(fl.colour.get("red", 0.0))
        t += FRAME
    off_at = next(i for i, v in enumerate(levels) if i > 0 and v < levels[i - 1])  # the step to off
    fall = next(i for i in range(off_at, len(levels)) if levels[i] <= 0.001) - off_at + 1
    assert fall * FRAME == pytest.approx(0.45, rel=0.1)


def test_par_fx_are_in_the_bank():
    for k, moods in (("par_chase_slow", ("low",)), ("par_chase", ("mid",)), ("par_chase_fast", ("high",)),
                     ("par_bump", ("mid",)), ("par_bump_fast", ("high",))):
        it = BY_ID[k]
        assert it.bank == "colour" and it.moods == moods and it.layer["filament"]  # filament on by default
        assert it.layer["colours"] == "$palette"


@pytest.mark.parametrize("fx", ["par_chase", "par_chase_fast", "par_chase_slow", "par_bump", "par_bump_fast"])
def test_par_fx_light_whole_fixtures(app, fx):
    sc, _ = app.compose(Pick(colour=fx, palette="par_rock"))
    pl = ScenePlayer(sc, app.engine.rig, 0.0)
    bars = [f.id for f in app.engine.rig.fixtures if f.type.pixels]
    assert bars
    lit = 0
    t = 0.0
    while t < 8 * BEAT_S * 4:
        look = pl(t)
        for b in bars:
            fl = look.fixtures.get(b)
            if fl is None:
                continue
            assert not fl.pixels or all(px == fl.pixels[0] for px in fl.pixels), (fx, b, t)  # one colour per bar
            lit += bool(fl.colour or fl.pixels)
        t += 0.05
    assert lit


def test_par_chase_steps_on_the_beat(app):
    pl = _player(app, {"fixtures": ["wash_l", "wash_r"], "effect": "par_chase", "colours": ["red", "blue"],
                       "step_beats": 1, "pattern": "together"})
    a = pl(0.1).fixtures["wash_l"].colour
    b = pl(BEAT_S + 0.1).fixtures["wash_l"].colour
    c = pl(2 * BEAT_S + 0.1).fixtures["wash_l"].colour
    assert a != b and a == c


def test_par_bump_groups_and_decay(app):
    from dmx_suite.effects.par import groups

    pl = _player(app, {"fixtures": ["all"], "effect": "par_bump", "colours": ["red", "blue"], "step_beats": 1,
                       "filament": {"rise_ms": 50, "fall_ms": 400}})
    on = {f for f, fl in pl(0.05).fixtures.items() if fl.colour or fl.pixels}
    assert on  # a group slams on at the beat
    later = {f for f, fl in pl(BEAT_S + 0.05).fixtures.items() if fl.colour or fl.pixels}
    assert later and later - on  # the next group on the next beat
    mid_beat = pl(BEAT_S * 0.9)  # after the hold: decaying through the filament fall, not cut
    assert any(0 < max((fl.colour or {}).values(), default=0) < 1 for f, fl in mid_beat.fixtures.items() if f in on)
    assert groups([]) == []


def test_autopilot_prefers_par_palettes_for_par_fx(app):
    ap = app.autopilot
    ar = app.rig_auto()
    assert ap._par_bonus(ar, Pick(colour="par_chase", palette="par_pub")) > 0
    assert ap._par_bonus(ar, Pick(colour="par_chase", palette="warm")) == 0
    assert ap._par_bonus(ar, Pick(colour="wave", palette="par_pub")) == 0


def test_filament_and_cycle_per_fx_settings(app):
    it = app.fx_item("par_chase")
    assert it["filament"]["fall_ms"] == 450 and it["filament_default"] is True
    assert it["palette_cycle"]["cycle"] is True and it["palette_slots"] == ["list"]
    assert app.fx_item("wave")["filament"] is None
    app.save_fx("wave", {"filament": {"fall_ms": 800, "warm_dim": True}})
    _, data = app.compose(Pick(colour="wave", palette="neon"))
    lay = next(x for x in data["layers"] if x.get("effect") == "wave")
    assert lay["filament"] == {"fall_ms": 800, "warm_dim": True}
    app.save_fx("par_chase", {"filament": False})
    _, data = app.compose(Pick(colour="par_chase", palette="par_rock"))
    assert not any("filament" in x for x in data["layers"] if x.get("effect") == "par_chase")
    with pytest.raises(Exception, match="only Colour FX"):
        app.save_fx("fan", {"filament": True})
    with pytest.raises(Exception, match="0-10000"):
        app.save_fx("wave", {"filament": {"rise_ms": -5}})
