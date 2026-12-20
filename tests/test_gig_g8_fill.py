# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""G8 (gig 19/12/2026): fill + crash fired 9 times in 1.5 s during a normal 137 BPM groove. A fill is now toms + snare
only, over 1.5 x the groove's own tom + snare rate with 2+ toms; a crash is a cymbal named / zoned crash (ride and
hats never); one fill + crash change per cooldown (4 bars with a tempo, else 8 s), the rest counted."""

from test_autopilot import app  # noqa: F401

from dmx_suite.autopilot import DEFAULTS, Energy
from dmx_suite.drums import DrumBus

BPM = 137.0
BEAT = 60.0 / BPM


def groove(bus, start, seconds, vel=1.0, ghosts=True, crash_every_bars=4):
    """The 19/12 groove: hats 8ths at full velocity, kick 1 + 3, snare 2 + 4 (with ghost notes), ride on the
    quarters, a crash on the 1 every few bars."""
    beats = int(seconds / BEAT)
    for b in range(beats):
        t = start + b * BEAT
        bus.add("hh", ["hat", "activity"], vel, t)
        bus.add("hh", ["hat", "activity"], vel, t + BEAT / 2)
        bus.add("ride", ["cymbal", "activity"], 0.7 * vel, t + 0.01)
        if b % 2 == 0:
            bus.add("kick", ["kick", "activity"], vel, t)
        else:
            bus.add("snare", ["snare", "activity"], vel, t)
        if ghosts:  # busy ghost notes: two a beat
            bus.add("snare", ["snare", "activity"], 0.3, t + BEAT * 0.25)
            bus.add("snare", ["snare", "activity"], 0.3, t + BEAT * 0.75)
        if crash_every_bars and b % (4 * crash_every_bars) == 0:
            bus.add("crash", ["cymbal", "activity"], vel, t + 0.005)
    return start + beats * BEAT


def tom_fill(bus, start, n=8, every=BEAT / 4):
    """A 16th-note fill around the toms with snare, then a crash on the 1."""
    for k in range(n):
        bus.add("tom1" if k % 3 else "snare", ["tom" if k % 3 else "snare", "activity"], 0.9, start + k * every)
    end = start + n * every
    bus.add("crash", ["cymbal", "activity"], 1.0, end)
    return end


def tick_through(app, until, step=0.05):
    out = []
    while app.t.t < until:
        app.t.advance(step)
        d = app.autopilot.tick(app.t.t)
        if d is not None:
            out.append(d)
    return out


def _start(app):
    ap = app.autopilot
    ap.cfg["drum_mode"] = True
    ap.set_mood("mid", app.t.t)
    ap.set_on(True, app.t.t)
    return ap


def test_the_19_12_groove_never_fires_a_fill(app):
    ap = _start(app)
    probe = DrumBus()
    groove(probe, 0.0, 10, crash_every_bars=1)
    crash = [h for h in probe.recent("cymbal", 10, 10) if h.input == "crash"][2]
    old_rule = [h for h in probe.recent(None, crash.time, 2.2) if {"snare", "tom"} & set(h.roles) and h.time < crash.time]
    assert len(old_rule) >= 5  # the old rule (5 snare / tom hits in 1.2 s + 1 s, then a cymbal) fired on this groove
    end = groove(app.bus, app.t.t + 0.1, 25, crash_every_bars=1)
    ds = tick_through(app, end)
    end = groove(app.bus, app.t.t + 0.01, 25, crash_every_bars=1)  # past the 30 s the bus keeps: feed as we go
    ds += tick_through(app, end)
    assert not [d for d in ds if d.trigger == "fill_crash"]
    assert ap.st.fill_suppressed == 0


def test_a_tom_fill_and_crash_fires_once(app):
    _start(app)
    end = groove(app.bus, app.t.t + 0.1, 20, crash_every_bars=0)
    tick_through(app, end)
    end = tom_fill(app.bus, app.t.t + 0.01)
    ds = tick_through(app, end + 0.3)
    fills = [d for d in ds if d.trigger == "fill_crash"]
    assert len(fills) == 1 and "fill" in fills[0].why


def test_a_second_fill_inside_the_cooldown_is_counted_not_played(app):
    ap = _start(app)
    end = groove(app.bus, app.t.t + 0.1, 20, crash_every_bars=0)
    tick_through(app, end)
    end = tom_fill(app.bus, app.t.t + 0.01)
    tick_through(app, end + 0.3)
    end = tom_fill(app.bus, app.t.t + 0.5)  # ~3 s later: inside 8 s (no tempo)
    ds = tick_through(app, end + 0.3)
    assert not [d for d in ds if d.trigger == "fill_crash"]
    st = ap.status(app.t.t)
    assert ap.st.fill_suppressed == 1 and st["groove"]["fill_suppressed"] == 1
    assert st["groove"]["fill_cooldown_s"] == 8.0
    app.t.advance(8.5)
    end = tom_fill(app.bus, app.t.t + 0.01)
    ds = tick_through(app, end + 0.3)
    assert [d for d in ds if d.trigger == "fill_crash"]  # after the cooldown it plays again


def test_cooldown_is_4_bars_with_a_tempo(app):
    ap = _start(app)
    ap.bar_len = lambda: 4 * BEAT
    ap.tick(app.t.t + 0.01)
    assert abs(ap._fill_cooldown() - 16 * BEAT) < 1e-6
    ap.bar_len = None
    ap.tick(app.t.t + 0.02)
    assert ap._fill_cooldown() == DEFAULTS["fill"]["cooldown_s"]


def test_crash_is_crash_only():
    e = Energy(DrumBus(), DEFAULTS)
    names = {"c1": "c1 Crash", "r": "r Ride", "h": "h Hi-hat", "cym": "cym Cymbal 2", "bell": "bell Ride bell"}
    e.label = lambda iid: names.get(iid, iid)

    class H:
        def __init__(self, inp, roles):
            self.input, self.roles = inp, roles

    assert e.is_crash(H("c1", ("cymbal", "activity")))
    assert e.is_crash(H("cym", ("cymbal",)))  # a generic kit's cymbal
    assert not e.is_crash(H("r", ("cymbal", "activity")))
    assert not e.is_crash(H("bell", ("cymbal",)))
    assert not e.is_crash(H("h", ("cymbal", "hat")))
    assert not e.is_crash(H("c1", ("snare",)))


def test_snare_rolls_alone_are_not_a_fill():
    bus = DrumBus()
    e = Energy(bus, DEFAULTS)
    for k in range(10):
        bus.add("snare", ["snare", "activity"], 0.9, 10 + k * 0.08)
    bus.add("crash", ["cymbal", "activity"], 1.0, 10.85)
    assert e.fill_then_crash(11.0, 10.0) is None  # no toms
    for k in range(6):
        bus.add("tom", ["tom", "activity"], 0.9, 20 + k * 0.1)
    bus.add("ride", ["cymbal", "activity"], 1.0, 20.65)
    e.label = lambda iid: iid
    assert e.fill_then_crash(20.8, 20.0) is None  # the ride isn't a crash


def test_status_and_app_label(app):
    ap = _start(app)
    st = ap.status(app.t.t)
    assert {"fill_suppressed", "fill_cooldown_s", "fill_s"} <= set(st["groove"])
    assert "Crash" in app._input_label("crash") or app._input_label("crash") == "crash"
