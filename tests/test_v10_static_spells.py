# ruff: noqa: F811 - pytest fixtures imported from test_autopilot are used as arguments
"""v10 item 12 "FX work most of the time, then go static": an Autopilot change that keeps the Colour FX carries
its clock (no jump back to the start, no crossfade of the FX with itself at another phase); a new Colour FX
crossfades for at most the cap (or 1 bar), or cuts on the beat; the time spent in crossfades is shown."""

import pytest
from test_autopilot import app, run  # noqa: F401 - pytest fixture

from dmx_suite.autopilot import parse_config
from dmx_suite.fade import Crossfade, Cut, top
from dmx_suite.fixtures import ConfigError
from dmx_suite.fxbanks import Pick


def pick(colour="colour_chase", palette="warm", move="swim", speed=0.5):
    return {"colour": colour, "palette": palette, "move": move, "feel": {"speed": speed, "fade": 0.5}}


def frame(a):
    a.engine.tick()
    return bytes(a.engine.frames[0])


def test_same_colour_fx_keeps_its_clock(app):
    a = app
    a.ride_play(pick(), by="autopilot")
    p1 = a._ride_player
    a.t.advance(7.3)
    a.engine.tick()
    a.ride_play(pick(palette="cool"), by="autopilot")
    p2 = a._ride_player
    assert p2 is not p1
    assert p2.start == p1.start  # carried, not restarted at 0
    assert p2.clock(a.t.t) == pytest.approx(p1.clock(a.t.t))


def test_palette_change_blends_at_the_same_phase(app):
    """Old and new renders mixed over the fade are at the same FX time, so the chase pattern (which lights are
    lit) never smears into a wash: the lit / dark split of the blend is the split of either look."""
    a = app
    a.ride_play(pick(colour="theatre_chase"), by="autopilot")
    a.t.advance(3.1)
    a.engine.tick()
    a.ride_play(pick(colour="theatre_chase", palette="cool"), by="autopilot")
    src = a.engine.source
    assert isinstance(src, Crossfade)
    a.t.advance(src.seconds / 2)
    now = a.t.t
    old, new, mid = src.old(now), src.new(now), src(now)

    def lit(lk):
        return {f for f, fl in lk.fixtures.items() if fl.is_on()}

    assert lit(old) == lit(new) == lit(mid)


def test_move_only_change_leaves_colour_untouched(app):
    a = app
    a.ride_play(pick(move="swim"), by="autopilot")
    a.t.advance(5.0)
    a.engine.tick()
    a.ride_play(pick(move="circle"), by="autopilot")
    src = a.engine.source
    now = a.t.t + 0.4
    old, new = src.old(now), src.new(now)
    colour_lights = [f for f, fl in old.fixtures.items() if f.startswith(("bar", "wash", "kick"))]
    assert colour_lights
    for f in colour_lights:
        assert old.fixtures[f].colour == new.fixtures[f].colour
        assert old.fixtures[f].pixels == new.fixtures[f].pixels


def test_nothing_changed_is_no_fade(app):
    a = app
    a.ride_play(pick(), by="autopilot")
    a.t.advance(2)
    a.ride_play(pick(), by="autopilot")  # a darkness-only change re-plays the same pick
    assert not isinstance(a.engine.source, Crossfade)


def test_new_colour_fx_crossfade_is_capped(app):
    a = app
    a.ride_play(pick(colour="colour_chase"), by="autopilot")
    a.t.advance(4)
    a.ride_play(pick(colour="rainbow"), fade_s=6.0, by="autopilot")
    src = a.engine.source
    assert isinstance(src, Crossfade) and src.seconds == pytest.approx(2.0)


def test_cap_is_one_bar_at_a_fast_tempo(app):
    a = app
    a.ctl.tempo.set_bpm(180, a.t.t)
    a.ride_play(pick(colour="colour_chase"), by="autopilot")
    a.t.advance(4)
    a.ride_play(pick(colour="rainbow"), fade_s=6.0, by="autopilot")
    assert a.engine.source.seconds == pytest.approx(4 * 60 / 180, rel=0.02)


def test_cut_on_the_beat(app):
    a = app
    a.autopilot.cfg = parse_config({"crossfade_cut_on_beat": True})
    a.ride_play(pick(colour="colour_chase"), by="autopilot")
    a.t.advance(4.1)
    a.ride_play(pick(colour="rainbow"), fade_s=6.0, by="autopilot")
    src = a.engine.source
    assert isinstance(src, Cut)
    assert a.t.t < src.start <= a.t.t + 0.5 + 1e-6  # the next beat at 120 bpm
    assert top(src) is a._ride_player


def test_first_look_after_a_scene_is_a_normal_fade(app):
    a = app
    a.ctl.select_scene(next(iter(a.files.scenes)))
    a.ride_play(pick(), fade_s=3.0, by="autopilot")
    assert a.engine.source.seconds == pytest.approx(3.0)  # nothing to carry: plain fade, no cap


@pytest.mark.parametrize("bad, msg", [({"crossfade_cap_s": 40}, "0-30"), ({"crossfade_cut_on_beat": "yes"}, "true or false")])
def test_bad_settings(bad, msg):
    with pytest.raises(ConfigError, match=msg):
        parse_config(bad)


def test_staggered_run_rarely_in_a_crossfade(app):
    """10 simulated minutes of staggered layer changes (Low mood: long fades): FX keep their clock through every
    palette / move / darkness change, and the share of time in crossfades stays small."""
    a = app
    a.autopilot.cfg = parse_config({"timing": "staggered", "fade": {"low": 6.0, "mid": 6.0, "high": 6.0},
                                    "layers": {"move": {"every_s": 8}, "colour": {"every_s": 60},
                                               "palette": {"every_s": 10}, "darkness": {"every_s": 6}}})
    a.autopilot.set_mood("low", a.t.t)
    a.autopilot.set_on(True, a.t.t)
    restarts, last = 0, a._ride_player
    for _ in range(600 * 4):
        a.t.advance(0.25)
        a.autopilot.tick(a.t.t)
        a.engine.tick()
        p = a._ride_player
        if p is not last:
            if p.clock(a.t.t) < 0.5:
                restarts += 1
            last = p
    st = a.crossfade_status(a.t.t)
    assert restarts == 0
    assert st["share"] < 0.25, st
    assert st["fx_clock_s"] is not None


def test_status_shows_crossfade(app):
    a = app
    a.ride_play(pick(colour="colour_chase"), by="autopilot")
    a.t.advance(3)
    n = a.crossfade_status(a.t.t)["count"]
    a.ride_play(pick(colour="colour_chase", palette="cool"), fade_s=1.5, by="autopilot")
    assert a.crossfade_status(a.t.t)["count"] == n  # a palette blend isn't a crossfade
    a.t.advance(3)
    a.ride_play(pick(colour="rainbow"), fade_s=1.5, by="autopilot")
    s = a.snapshot()["autopilot"]["crossfade"]
    assert s["running"] and 0 < s["left_s"] <= 1.5 and s["count"] == n + 1 and s["blends"] >= 1
    assert isinstance(Pick.from_dict(pick()), Pick)
