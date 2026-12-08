"""v26.2 tempo from the groove: with source drums and no tap / count-in, the playing alone seeds the tracker
(brief docs/tempo-auto-seed-brief.md, 08/12/2026)."""

import random

import pytest
from groove import fill, groove, run

from dmx_suite.beat import BeatParams, BeatTracker
from dmx_suite.tempo import TempoClock, TempoConfig


def play(hits, until=None, params=None):
    tr = BeatTracker(0.0, params)
    log = []
    run(tr, hits, until=until or hits[-1][0], t0=0.0, probe=lambda t: log.append((t, tr.status(t))))
    return tr, log


def locked_at(log, source="groove"):
    return next((t, s) for t, s in log if s["bpm"] is not None and s["seed_source"] == source)


@pytest.mark.parametrize("bpm, kw", [
    (120, {}),  # straight rock eighths
    (140, {"feel": "half"}),  # half time: 140, not 70
    (96, {"hats": "shuffle"}),
    (128, {"feel": "four"}),
    (72, {}),  # ballad: eighth hats don't double it
])
def test_grooves_lock_within_4_bars(bpm, kw):
    tr, log = play(groove(bpm, 12, **kw))
    t, s = locked_at(log)
    assert t <= 4 * 4 * 60 / bpm, t
    assert abs(s["bpm"] - bpm) <= bpm * 0.02, s
    end = log[-1][1]
    assert abs(end["bpm"] - bpm) <= bpm * 0.02 and not end["freewheel"]


def test_groove_seed_lines_up_the_beat():
    tr, log = play(groove(120, 12))
    errs = [min(s["phase"], 1 - s["phase"]) for t, s in log if t >= 12 and abs(t / 0.5 - round(t / 0.5)) < 0.03]
    assert errs and max(errs) < 0.12


def test_fill_alone_never_seeds():
    hits = fill(120, 4, 0.5) + [(0.5 + k * 0.37, ("kick",), 100) for k in range(0, 20, 3)]  # toms + odd kicks
    tr, log = play(hits, until=10.0)
    assert all(s["bpm"] is None for t, s in log)


def test_random_hits_never_seed():
    rnd = random.Random(7)
    hits, t = [], 0.0
    while t < 20:
        t += rnd.uniform(0.08, 0.7)
        hits.append((t, (rnd.choice(["kick", "snare", "tom", "hat", "cymbal"]),), 100))
    tr, log = play(hits)
    assert all(s["bpm"] is None for t, s in log)
    assert any(s["waiting_for"].startswith(("confidence", "8 steady")) for t, s in log)


def test_waiting_for_explains():
    tr = BeatTracker(0.0)
    assert tr.status(0.0)["waiting_for"] == "drums"
    tr.hit(("hat",), 100, 0.1)
    tr.update(0.5)
    assert tr.status(0.5)["waiting_for"] == "no kick/snare in window"
    tr.p = tr.p.update({"auto_seed": False})
    assert "auto_seed off" in tr.status(0.5)["waiting_for"]


def test_tap_overrides_a_groove_seed_at_once():
    hits = groove(120, 12)
    tr = BeatTracker(0.0)
    run(tr, [h for h in hits if h[0] < 10], until=10.0, t0=0.0)
    assert tr.seed_source == "groove"
    tr.seed(100, 10.0, "tap", beat_at=10.0)
    assert tr.status(10.0)["bpm"] == 100 and tr.seed_source == "tap"


def test_tap_before_the_drums_is_not_replaced_by_the_groove():
    tr = BeatTracker(0.0)
    tr.seed(120, 0.0, "tap", beat_at=0.0)
    run(tr, groove(120, 8, start=1.0), until=17.0, t0=0.0)
    assert tr.seed_source == "tap"


def test_count_in_still_seeds():
    tr = BeatTracker(0.0)
    for k in range(4):
        tr.count_in_hit(3.0 + k * 0.5)
    assert tr.seed_source == "count-in" and tr.out_bpm == pytest.approx(120)


def test_stop_and_restart_at_a_new_tempo_reseeds_without_a_glide():
    hits = groove(120, 8) + groove(150, 12, start=16.0 + 5.0)
    tr, log = play(hits)
    t, s = next((t, s) for t, s in log if t > 21 and s["seed_source"] == "groove" and abs(s["bpm"] - 150) < 3)
    assert t <= 21 + 16 * 60 / 150, t
    between = [s["bpm"] for tt, s in log if 16 <= tt < t]
    assert set(between) == {120.0}  # freewheeled at the old tempo, then straight to the new: no glide
    assert abs(log[-1][1]["bpm"] - 150) <= 3


def test_same_tempo_song_after_a_stop_reseeds_too():
    hits = groove(120, 8) + groove(120, 8, start=21.0, seed=3)
    tr, log = play(hits)
    assert sum(1 for (a, s0), (b, s1) in zip(log, log[1:]) if s1["seed"] != s0["seed"] or
               (s1["seed_source"] == "groove" and s0["waiting_for"])) >= 1
    assert abs(log[-1][1]["bpm"] - 120) <= 1 and not log[-1][1]["freewheel"]


def test_fill_after_a_groove_seed_does_not_move_it():
    hits = groove(120, 8) + fill(120, 2, 16.0) + groove(120, 6, start=20.0)
    tr, log = play(hits)
    assert all(abs(s["bpm"] - 120) <= 1 for t, s in log if t >= 8)


def test_auto_seed_off_waits_for_a_seed():
    tr, log = play(groove(120, 8), params=BeatParams(auto_seed=False))
    assert all(s["bpm"] is None for t, s in log)


def test_params_checked_and_saved_with_the_rig():
    p = BeatParams().update({"auto_seed": False, "bpm_min": 80, "bpm_max": 160, "auto_seed_beats": 6})
    assert (p.auto_seed, p.bpm_min, p.bpm_max, p.auto_seed_beats) == (False, 80.0, 160.0, 6)
    for bad in ({"auto_seed": 1}, {"bpm_min": 30}, {"bpm_min": 120, "bpm_max": 150}, {"auto_seed_beats": 1}):
        with pytest.raises(ValueError):
            BeatParams().update(bad)
    from dmx_suite.rig import _tempo
    assert _tempo({"source": "drums", "auto_seed": False, "bpm_max": 200}).beat.auto_seed is False


def test_tempo_clock_follows_the_groove_with_no_seed():
    clk = TempoClock(0.0, TempoConfig("drums"))
    seeds = []
    clk.tracker.on_seed = lambda bpm, src, now: seeds.append(src)
    last = -1.0
    for t, roles, vel in groove(120, 8):
        clk.hit(list(roles), vel, t)
        e = clk.eff(t)
        assert e >= last - 1e-9  # effect time never runs backwards
        last = e
    st = clk.status(16.0)
    assert st["bpm"] == pytest.approx(120, abs=1) and st["seed_source"] == "groove" and st["waiting_for"] == ""
    assert seeds == ["groove"]


def test_autopilot_logs_the_tempo_lock(tmp_path):
    from dmx_suite.autopilot import Autopilot
    ap = Autopilot.__new__(Autopilot)  # only the log path
    ap.__init__ = None
    from collections import deque
    ap._tempo_notes, ap.decisions, ap.log_dir = deque(), deque(), tmp_path
    ap.energy = type("E", (), {"level": lambda self, t: 0.0})()
    ap.st = type("S", (), {"mood": "low"})()
    ap.note_tempo(120.0, "groove", 5.0)
    ap._log_tempo()
    d = ap.decisions[-1]
    assert d.trigger == "tempo" and "groove" in d.why and "120.0" in d.why


@pytest.mark.parametrize("auto_seed", [False, True])
def test_tap_and_count_in_replays_match_the_v6_golden(auto_seed):
    """Tap and count-in paths, status every 0.25 s, against tests/data/golden_tempo_seeds.json (captured from
    the tracker before the groove seed). With auto_seed on, a replay with a stop re-seeds, so it's skipped."""
    import json

    import tempo_golden as g

    gold = json.loads(g.GOLDEN.read_text())
    for name in g.names():
        if auto_seed and g.stops(name):
            continue
        assert g.replay(name, auto_seed) == gold[name], name
