"""v20.1: Stack with real frame timing. The measured frame time jitters every frame (Windows, ~7.5 ms); v20 let it set
Stack's cycle, so with the effect clock in the thousands of seconds the pile landed somewhere new each frame. Now the
cycle comes from the settings and tempo only: with jitter the pile only ever grows by one cell or clears; the steady
clock keeps v20's no-blink rule; every Colour FX through the moods with jitter stays as clean as steady."""

import shutil
from pathlib import Path

import pytest
from test_v20_stack import BARS, _bars, _blinks, _broken, _play, _runs

from dmx_suite.app import App
from dmx_suite.output import LogDriver
from dmx_suite.showfiles import load_show

from conftest import JitterClock

SHOWS = Path(__file__).resolve().parents[1] / "shows"


def _app(tmp_path, jitter, seed=1):
    root = tmp_path / "shows"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups", ".state.json", ".giglock"))
    c = JitterClock(jitter, seed)
    a = App(load_show(root), [LogDriver()], clock=c)
    a.t = c
    return a


def _run(a, frames, fps, rec):
    for _ in range(frames):
        a.t.step(fps)
        a.engine.tick()
        rec.append(_bars(a))


def _jumps(rec):
    """Frames where a bar's lit count changes by anything but +1 / 0 or a clear to 0, or goes down then back up
    within a fill (the pile landing somewhere else)."""
    bad = 0
    for fid in BARS:
        counts = [sum(r[fid]) for r in rec]
        for a, b in zip(counts, counts[1:], strict=False):
            if b != 0 and not 0 <= b - a <= 1:
                bad += 1
    return bad


@pytest.mark.parametrize("jitter", [0.007, 0.015])
@pytest.mark.parametrize("mood", ["mid", "high"])
def test_stack_never_jumps_with_jittered_frames(tmp_path, jitter, mood):
    a = _app(tmp_path, jitter)
    try:
        _play(a, mood=mood)
        _run(a, 120, 40, [])  # past the change
        a.t.advance(3000.0)  # the effect clock in the thousands of seconds, as live
        _run(a, 5, 40, [])
        rec = []
        _run(a, 400, 40, rec)
        assert a.ride_pick.colour == "stack"
        assert any(sum(r[f]) for r in rec for f in BARS)  # it's lit
        assert _jumps(rec) == 0
        assert _broken(rec) == 0
    finally:
        a.engine.stop()


@pytest.mark.parametrize("fps", [32, 40])
def test_steady_clock_still_has_no_one_frame_blinks(tmp_path, fps):
    a = _app(tmp_path, 0.0)
    try:
        _play(a, mood="high")
        _run(a, 120, fps, [])
        a.t.advance(3000.0)
        _run(a, 5, fps, [])
        rec = []
        _run(a, 480, fps, rec)
        runs = _runs(rec)
        assert runs and min(runs) >= 2, sorted(runs)[:5]
        assert _jumps(rec) == 0
    finally:
        a.engine.stop()


def test_sim_every_colour_fx_with_jitter(tmp_path):
    """v20 C1 with +-7 ms jitter as well as steady: no Colour FX gets much blinkier with real timing."""
    rates = {}
    for jitter in (0.0, 0.007):
        a = _app(tmp_path / str(jitter), jitter)
        try:
            for fx in [i.id for i in a.rig_auto().items.values() if i.bank == "colour"]:
                _play(a, colour=fx)
                _run(a, 100, 40, [])
                rec = []
                for m in ("mid", "high", "low"):
                    _play(a, colour=fx, mood=m)
                    _run(a, 120, 40, rec)
                rates[(fx, jitter)] = _blinks(rec)
                if fx == "stack":
                    assert _broken(rec) == 0 and _jumps(rec) == 0
        finally:
            a.engine.stop()
    fxs = {fx for fx, _ in rates}
    worse = {fx: (rates[(fx, 0.0)], rates[(fx, 0.007)]) for fx in fxs if rates[(fx, 0.007)] > rates[(fx, 0.0)] + 10}
    assert not worse, worse
    assert rates[("stack", 0.007)] < 5.0
