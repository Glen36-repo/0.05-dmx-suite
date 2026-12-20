# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""G9 (gig 19/12/2026): energy sat at 0.99-1.0 through an ordinary 137 BPM groove. Mood energy is now a weighted rate
(kick 1, snare 1, hat 0.5, tom 0.6, cymbal 0.4, scaled by velocity) over `full_rate`; song energy is relative to the
song's own groove (learned over its first 8 bars): 0.6 at the groove, 1.0 at 1.5 x, and drives builds / breakdowns."""

import pytest
from test_autopilot import app  # noqa: F401
from test_gig_g8_fill import BEAT, groove, tick_through

from dmx_suite.autopilot import parse_config
from dmx_suite.drums import DrumBus
from dmx_suite.groove import Groove, weight, weighted_rate


def _start(app, mood=None):
    ap = app.autopilot
    ap.cfg["drum_mode"] = True
    ap.cfg["variation"] = 0.0
    ap.set_on(True, app.t.t)
    ap.set_mood(mood, app.t.t)
    return ap


def play(app, seconds, **kw):
    """Feed the 19/12 groove (hats 8ths at full velocity, kick, snare, ride; about 9 hits / s) in 10 s slices (the bus
    keeps 30 s) and tick through it."""
    kw.setdefault("ghosts", False)
    ds = []
    end = app.t.t + seconds
    while app.t.t < end - 0.01:
        stop = groove(app.bus, app.t.t + 0.01, min(10.0, end - app.t.t), **kw)
        ds += tick_through(app, stop)
    return ds


def test_weights_and_velocity():
    assert weight(("kick", "activity")) == 1 and weight(("hat", "activity")) == 0.5 and weight(("tom",)) == 0.6
    assert weight(("cymbal", "activity")) == 0.4 and weight(("activity",)) == 1.0
    bus = DrumBus()
    for k in range(8):
        bus.add("hh", ["hat", "activity"], 1.0, k * 0.5)
        bus.add("hh2", ["hat", "activity"], 0.0, k * 0.5)
    hits = bus.recent(None, 4.0, 4.0)
    loud = weighted_rate([h for h in hits if h.input == "hh"], 4.0)
    soft = weighted_rate([h for h in hits if h.input == "hh2"], 4.0)
    assert loud == pytest.approx(1.0) and soft == pytest.approx(0.5)  # a soft hit counts half


def test_groove_baseline_learns_then_drifts():
    g = Groove()
    g.reset(0.0)
    t = 0.0
    while t < 30:
        t += 0.25
        g.update(t, 4.0, 1.0, bar_s=2.0, warm_s=4.0)
    assert g.learned and g.base == pytest.approx(4.0) and g.song_energy(4.0) == 0.6 and g.song_energy(6.0) == 1.0
    assert g.song_energy(0.0) == 0.0 and g.song_energy(1.2) < 0.3
    while t < 90:
        t += 0.25
        g.update(t, 8.0, 1.0, bar_s=2.0)
    assert 4.0 < g.base < 8.0  # a slow drift (about a minute), not a jump
    g.reset(t)
    assert not g.learned and g.base is not None  # the old baseline stays until the new one is in


def test_before_learned_14_weighted_hits_is_full():
    g = Groove()
    assert g.song_energy(14.0) == 1.0 and g.song_energy(14.0 / 1.5) == 0.6


def test_the_19_12_groove_has_headroom(app):
    ap = _start(app)
    play(app, 40)
    st = ap.status(app.t.t)
    assert st["groove"]["learned"]
    assert 0.5 <= st["song_energy"] <= 0.7  # the groove itself: about 0.6, room above for a build
    assert st["energy"] < 0.95 and st["mood"] in ("mid", "high")  # mood energy no longer pinned at 1.0
    assert st["groove"]["hits_s"] > 6  # the raw rate the old full_rate 6 saturated on


def test_a_build_rises_and_triggers(app):
    ap = _start(app)
    play(app, 30)
    ds = []
    end = app.t.t + 12
    while app.t.t < end:  # double time: 16th hats, kick on every beat, snare 2 + 4, toms
        t0 = app.t.t + 0.01
        for b in range(8):
            t = t0 + b * BEAT
            for q in range(4):
                app.bus.add("hh", ["hat", "activity"], 1.0, t + q * BEAT / 4)
            app.bus.add("kick", ["kick", "activity"], 1.0, t)
            app.bus.add("snare" if b % 2 else "tom1", ["snare" if b % 2 else "tom", "activity"], 1.0, t + BEAT / 2)
        ds += tick_through(app, t0 + 8 * BEAT)
    assert ap.energy.song_level(app.t.t) >= 0.9
    assert [d for d in ds if d.trigger == "build"]


def test_a_breakdown_drops_below_0_3(app):
    ap = _start(app)
    play(app, 30)
    ds = []
    end = app.t.t + 12
    while app.t.t < end:  # hats on the quarters only, soft
        t0 = app.t.t + 0.01
        for b in range(8):
            app.bus.add("hh", ["hat", "activity"], 0.4, t0 + b * BEAT)
        ds += tick_through(app, t0 + 8 * BEAT)
    assert ap.energy.song_level(app.t.t) < 0.3
    assert [d for d in ds if d.trigger == "breakdown"]


def test_quiet_song_low_loud_song_high(app):
    ap = _start(app)
    ds = []
    end = app.t.t + 30
    while app.t.t < end:  # a ballad: 70 BPM, soft hats on the quarters, kick 1, snare cross-stick 3
        beat = 60 / 70
        t0 = app.t.t + 0.01
        for b in range(8):
            t = t0 + b * beat
            app.bus.add("hh", ["hat", "activity"], 0.4, t)
            if b % 4 == 0:
                app.bus.add("kick", ["kick", "activity"], 0.5, t)
            if b % 4 == 2:
                app.bus.add("snare", ["snare", "activity"], 0.4, t)
        ds += tick_through(app, t0 + 8 * beat)
    assert ap.st.mood == "low"
    end = app.t.t + 30
    while app.t.t < end:  # a loud fast song: 170 BPM, 8th hats, kick and snare on every beat, crash each bar
        beat = 60 / 170
        t0 = app.t.t + 0.01
        for b in range(16):
            t = t0 + b * beat
            app.bus.add("hh", ["hat", "activity"], 1.0, t)
            app.bus.add("hh", ["hat", "activity"], 1.0, t + beat / 2)
            app.bus.add("kick", ["kick", "activity"], 1.0, t)
            app.bus.add("snare", ["snare", "activity"], 1.0, t + beat / 2)
            if b % 4 == 0:
                app.bus.add("crash", ["cymbal", "activity"], 1.0, t)
        ds += tick_through(app, t0 + 16 * beat)
    assert ap.st.mood == "high"


def test_full_rate_default_and_status(app):
    assert parse_config(None)["energy"]["full_rate"] == 8.0
    ap = _start(app)
    st = ap.status(app.t.t)
    assert {"song_energy", "groove"} <= set(st)
    assert {"baseline", "learned", "weighted_s", "hits_s"} <= set(st["groove"])
