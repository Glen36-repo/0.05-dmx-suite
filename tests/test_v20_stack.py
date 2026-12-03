# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v20: Stack glitch fixes. Blocks fall at one even speed and every cell they pass is lit at least two output frames
(32 and 40 fps, speed 1.0 and 1.25); a mood change that keeps a phase-shaped FX never blends two piles (a cut on the
beat with the phase carried); every same-FX blend is capped at crossfade_cap_s; old drop_beats / drop_s scenes fill
in the same time; `trail` lights only the cell the block just left; autopilot_status says what the last change was;
a sim of every Colour FX through the moods (the brief's diagnostic) keeps one-frame blinks down."""

import shutil
from pathlib import Path

import pytest
from test_v10_colour_fx import files, player, rig  # noqa: F401 - pytest fixtures

from dmx_suite.app import App
from dmx_suite.effects.v8colour import Stack
from dmx_suite.output import LogDriver
from dmx_suite.showfiles import load_show
from dmx_suite.tempo import BEAT_S

from conftest import Clock

SHOWS = Path(__file__).resolve().parents[1] / "shows"
BARS = ("bar_1", "bar_2", "bar_3", "bar_4")


@pytest.fixture
def ap(tmp_path):
    root = tmp_path / "shows"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups", ".state.json", ".giglock"))
    c = Clock()
    a = App(load_show(root), [LogDriver()], clock=c)
    a.t = c
    yield a
    a.engine.stop()


# The Autopilot's own picking (presets, rules, random palettes) is not what v20 changes, and on CI it sometimes swapped
# Stack for another look under these tests; v20 changes how a look change is *played*. So the tests play set looks as
# the Autopilot would (by="autopilot"), with the Feel of each mood: speed 1.0 / 1.25 / 0.8 and its fade.
FEEL = {"mid": {"speed": 1.0, "fade": 0.5}, "high": {"speed": 1.25, "fade": 0.2}, "low": {"speed": 0.8, "fade": 1.0}}


def _play(a, colour="stack", mood="mid", palette="band"):
    a.ride_play({"move": None, "colour": colour, "palette": palette, "feel": dict(FEEL[mood]), "bank_feel": {}},
                by="autopilot")


def _bars(a):
    out = {}
    for fid in BARS:
        fl = a.engine.look.fixtures.get(fid)
        out[fid] = [1 if any(v > 0.02 for v in p.values()) else 0 for p in ((fl.pixels if fl else None) or [])]
    return out


def _run(a, secs, fps, rec):
    for _ in range(int(secs * fps)):
        a.t.advance(1 / fps)
        a.engine.tick()
        rec.append(_bars(a))


def _runs(rec):
    """Every lit run (frames in a row) of every cell, ignoring runs cut by the start or end of the recording."""
    out = []
    for fid in BARS:
        seq = [r[fid] for r in rec]
        for i in range(max((len(x) for x in seq), default=0)):
            cell = [x[i] if i < len(x) else 0 for x in seq]
            n = 0
            for k, on in enumerate(cell):
                if on:
                    n += 1
                elif n:
                    if k - n > 0:
                        out.append(n)
                    n = 0
    return out


def _blinks(rec):
    frames = len(rec) * len(BARS)
    return sum(1 for n in _runs(rec) if n == 1) * 1000 / max(frames, 1)


def _broken(rec):
    """Frames where a stack isn't a pile plus at most one falling block (two piles blended, or a torn shape)."""
    bad = 0
    for d in rec:
        for v in d.values():
            pile = 0
            while pile < len(v) and v[pile]:
                pile += 1
            bad += sum(v[pile:]) > 1
    return bad


@pytest.mark.parametrize("fps", [32, 40])
@pytest.mark.parametrize("mood", ["mid", "high"])  # speed 1.0 and 1.25
def test_every_passed_cell_lit_two_frames(ap, fps, mood):
    _play(ap, mood=mood)
    _run(ap, 3, fps, [])  # past the change
    rec = []
    _run(ap, 15, fps, rec)
    assert ap.ride_pick.colour == "stack"
    runs = _runs(rec)
    assert runs and min(runs) >= 2, sorted(runs)[:5]  # no cell lit for one frame only
    assert _broken(rec) == 0


def test_mood_changes_keep_the_pile_and_cut_on_the_beat(ap):
    _play(ap, mood="mid")
    _run(ap, 4, 40, [])
    rec = []
    def stack_params():
        return [(i, ly.params) for i, (ly, _f) in enumerate(ap._ride_live()[1]._layers) if ly.effect == "stack"]

    for m in ("high", "low", "mid", "high", "low", "mid"):
        before = stack_params()
        _play(ap, mood=m)
        last = ap.crossfade_status(ap.t.t)["last"]
        assert ap.ride_pick.colour == "stack", ap.ride_pick.to_dict()
        assert last["kind"] == "cut" and last["fade_s"] == 0.0, (m, last, before, stack_params(),
                                                                   ap.ride_pick.to_dict(), ap.ctl.tempo.bpm)
        _run(ap, 6, 40, rec)
    assert _broken(rec) == 0  # the brief's sim: 8-10 broken frames per 6 mood changes before


def test_same_fx_blend_is_capped(ap):
    _play(ap, mood="low")  # LOW's fade: 4 s
    _run(ap, 2, 40, [])
    _play(ap, mood="low", palette=next(k for k in ap.files.palettes.sets if k != "band"))  # colours only: a blend
    last = ap.crossfade_status(ap.t.t)["last"]
    assert last["kind"] == "blend" and 0 < last["fade_s"] <= float(ap.autopilot.cfg["crossfade_cap_s"]), last


def test_old_scenes_fill_in_the_same_time():
    for p in ({"drop_beats": 0.5}, {"drop_beats": 1.0}, {"drop_s": 0.2, "drop_beats": 0.5}):
        drop = p.get("drop_s") or p["drop_beats"] * BEAT_S
        for n in (1, 4, 8, 16):
            fill = Stack.cell_time(p, n, 0.001) * n * (n + 1) / 2
            assert abs(fill - n * drop) < 1e-9, (p, n)
    assert Stack.cell_time({"fall": 8.0, "drop_beats": 0.5}, 8, 0.001) == pytest.approx(BEAT_S / 8)
    assert Stack.cell_time({"fall": 64.0, "drop_beats": 0.5}, 8, 0.025) == pytest.approx(0.0625)  # 2.5 frames at least


def test_trail_lights_only_the_cell_just_left(files, rig):
    pl = player(files, rig, {"effect": "stack", "colours": ["#ff0000"], "trail": 0.7, "drop_beats": 2})
    seen_trail = False
    for i in range(1200):
        look = pl(i / 40)
        px = look.fixtures["bar_1"].pixels
        lv = [max(c.values()) if c else 0.0 for c in px]
        on = [v > 0.004 for v in lv]
        pile = 0
        while pile < len(on) and on[pile]:
            pile += 1
        above = [k for k in range(pile, len(on)) if on[k]]
        assert len(above) <= 2, (i, lv)
        if len(above) == 2:  # the falling block and, just above it, its fading trail
            assert above[1] == above[0] + 1 and lv[above[1]] < lv[above[0]], (i, lv)
            seen_trail = True
    assert seen_trail


def test_trail_keeps_the_rules():
    from dmx_suite.palettes import parse_palettes
    from dmx_suite.scenes import ScenePlayer, parse_scene

    from rulecheck import rule_matrix

    def play(e, clock):
        sc = parse_scene({"layers": [{"fixtures": ["bar_1", "bar_2"], "effect": "stack", "colours": ["#ff0000"],
                                      "trail": 0.8}]}, e.rig.patch, parse_palettes({}, e.rig.patch), "t")
        e.set_source(ScenePlayer(sc, e.rig, clock()))

    rule_matrix(play, seconds=2.0, unused=("wash", "uk"))


def test_sim_every_colour_fx_through_the_moods(ap):
    """C1: one-frame on-off-on blinks per 1,000 bar-frames stay low for every Colour FX (Sound bars' hard steps are
    by design); Stack, 72 before, is now among the cleanest."""
    items = [i.id for i in ap.rig_auto().items.values() if i.bank == "colour"]
    rates = {}
    for fx in items:
        _play(ap, colour=fx)
        _run(ap, 2.5, 40, [])  # past the crossfade from the FX before
        rec = []
        for m in ("mid", "high", "low"):
            _play(ap, colour=fx, mood=m)
            _run(ap, 3, 40, rec)
        rates[fx] = _blinks(rec)
        if fx == "stack":
            assert _broken(rec) == 0
    assert rates["stack"] < 5.0, rates["stack"]  # 72 before v20 (a step of the carried phase at a cut: ~1)
    assert max(rates.values()) < 40, sorted(rates.items(), key=lambda kv: -kv[1])[:3]


def test_autopilot_change_waits_under_a_preview(ap):
    """Seen live 03/12: a 60 s preview_look was replaced by the Autopilot's next timed look after ~30 s. Now the
    Autopilot's change goes underneath the preview and plays when it ends."""
    _play(ap)
    _run(ap, 1, 40, [])
    key = next(iter(ap.files.scenes))
    ap.preview_scene(key, 60)
    assert ap.engine.previewing
    pick = ap.ride_pick.to_dict()
    pick["colour"] = "rainbow"
    ap.ride_play(pick, by="autopilot")  # the timer's next look
    assert ap.engine.previewing and ap.engine.previewing > 55  # still the preview
    ap.t.advance(61)
    ap.engine.tick()
    assert not ap.engine.previewing
    assert ap.engine.source is ap._ride_player  # then the Autopilot's look
    ap.preview_scene(key, 30)
    ap.ride_play({**pick, "colour": "stack"}, by="ride")  # picked by hand: that ends the preview, as before
    assert not ap.engine.previewing
