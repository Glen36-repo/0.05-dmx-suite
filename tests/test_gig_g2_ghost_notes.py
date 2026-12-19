# ruff: noqa: F811 - pytest fixtures imported from test_autopilot are used as arguments
"""Gig fixes 19/12/2026 G2: one kit trigger sent stray low notes in the gaps; each one reset the between-songs gap timer,
so the between-songs look never came in. Activity floor (per input, default 20), lone-input rule (one input alone needs
`song_start_hits` in 3 s, or a second input), ghost detector with Ignore for between songs, diagnostics.

The tests replay MIDI through the router (named inputs from the shipped inputs.yaml: TD-25 on channel 10), so the raw
velocity reaches the floor as it would from the kit."""

import random

import mido
import pytest
from test_autopilot import app, run  # noqa: F401 - pytest fixture

from dmx_suite.autopilot import parse_config
from dmx_suite.fixtures import ConfigError

NOTES = {"kick": 36, "snare": 38, "hihat": 42, "tom_3": 45, "side_stick": 37}


def hit(app, name, vel):
    app.router.handle_mido(mido.Message("note_on", channel=9, note=NOTES[name], velocity=vel), "TD-25")


def groove(app, seconds, step=0.25):
    """Kick / snare / hats in eighths at 120 bpm."""
    k = [0]

    def drums(t):
        i = k[0]
        k[0] += 1
        hit(app, "hihat", 80)
        if i % 4 == 0:
            hit(app, "kick", 110)
        if i % 4 == 2:
            hit(app, "snare", 115)

    return run(app, seconds, step, drums)


def ghost_pad(app, seconds, lo, hi, every=(0.5, 2.0), seed=1):
    """One pad (Tom 3) sending stray notes at a random velocity lo-hi every 0.5-2 s."""
    rnd = random.Random(seed)
    nxt = [app.t.t + rnd.uniform(*every)]

    def drums(t):
        if t >= nxt[0]:
            hit(app, "tom_3", rnd.randint(lo, hi))
            nxt[0] = t + rnd.uniform(*every)

    return run(app, seconds, 0.25, drums)


def start(app, **between):
    app.autopilot.cfg["between"].update({"min_song_s": 0, "gap_s": 4, **between})
    app.autopilot.set_on(True, app.t.t)


def test_low_ghost_notes_dont_keep_the_song_going(app):
    start(app)
    groove(app, 8)
    out = ghost_pad(app, 12, 5, 15)  # the 18/12 gap: Tom 3 at vel 5-15 every 0.5-2 s
    ends = [d for d in out if d.trigger == "song_end"]
    assert ends and app.autopilot.st.between
    assert ends[0].time - out[0].time <= 4.5 if out else True
    # the hits were still seen (MIDI monitor / Seen list), just not as activity
    assert any(e.number == 45 for e in app.monitor.query(500))


def test_louder_lone_ghost_still_lets_the_gap_end(app):
    start(app)
    groove(app, 8)
    out = ghost_pad(app, 14, 25, 60, every=(1.0, 2.0))  # above the floor, but alone and sparse
    assert [d for d in out if d.trigger == "song_end"] and app.autopilot.st.between


def test_a_real_groove_keeps_the_song(app):
    start(app)
    out = groove(app, 30)
    assert not [d for d in out if d.trigger == "song_end"] and not app.autopilot.st.between


def test_quiet_playing_with_the_floor_turned_down(app):
    start(app, activity_floor=0)
    groove(app, 8)
    out = ghost_pad(app, 12, 5, 15, every=(0.3, 0.6))  # floor 0: dense lone hits are activity again
    assert not [d for d in out if d.trigger == "song_end"]


def test_per_input_floor_wins(app):
    start(app)
    app.router.inputs.inputs["tom_3"].activity_floor = 0  # this pad's own floor
    groove(app, 8)
    out = ghost_pad(app, 12, 5, 15, every=(0.3, 0.6))
    assert not [d for d in out if d.trigger == "song_end"]


def _to_between(app):
    start(app)
    groove(app, 6)
    run(app, 6)
    assert app.autopilot.st.between


def test_single_loud_hit_on_one_pad_doesnt_start_a_song(app):
    _to_between(app)
    hit(app, "tom_3", 120)
    out = run(app, 4)
    assert not [d for d in out if d.trigger == "song_start"] and app.autopilot.st.between


def test_kick_and_snare_start_a_song(app):
    _to_between(app)
    hit(app, "kick", 110)
    run(app, 0.5)
    assert app.autopilot.st.between  # one hit: not yet
    hit(app, "snare", 110)
    out = run(app, 0.5)
    started = [d for d in out if d.trigger == "song_start"]
    assert started and not app.autopilot.st.between


def test_one_pad_played_starts_a_song(app):
    _to_between(app)
    out = run(app, 2, 0.25, lambda t: hit(app, "tom_3", 90))  # 4+ hits in 3 s from one input
    assert [d for d in out if d.trigger == "song_start"]


def test_count_in_still_starts_a_song(app):
    _to_between(app)
    k = [0]

    def sticks(t):
        if k[0] < 4 and abs((t * 2) % 1) < 1e-9:  # every 0.5 s
            hit(app, "side_stick", 90)
            k[0] += 1

    out = run(app, 3, 0.25, sticks)
    started = [d for d in out if d.trigger == "song_start"]
    assert started and not app.autopilot.st.between


def test_ghost_flagged_and_ignored(app):
    _to_between(app)
    ghost_pad(app, 12, 5, 15)
    st = app.autopilot.status(app.t.t)["between_detail"]
    assert st["state"] == "between"
    assert [g for g in st["ghosts"] if g["input"] == "tom_3" and g["name"] == "Tom 3" and g["since_s"] > 10]
    assert app.ride_action("between_ignore", {"input": "tom_3"}).endswith("ignored for between songs")
    assert "tom_3" in app.autopilot.cfg["between"]["ignore"]
    assert not app.autopilot.status(app.t.t)["between_detail"]["ghosts"]
    with pytest.raises(ValueError, match="no input"):
        app.between_ignore("nope")


def test_ignore_works_under_gig_lock(app):
    _to_between(app)
    app.set_gig_lock(True)
    app.between_ignore("tom_3")
    assert "tom_3" in app.autopilot.cfg["between"]["ignore"]


def test_diagnostics_say_what_reset_the_timer(app):
    start(app)
    groove(app, 3)
    hit(app, "tom_3", 9)  # below the floor: not a reset
    run(app, 0.5)
    d = app.autopilot.status(app.t.t)["between_detail"]
    assert d["state"] == "song" and d["last_activity"]["input"] in ("hihat", "kick", "snare")
    assert d["last_activity"]["velocity"] >= 20 and 0 < d["gap_left_s"] <= 4
    assert d["activity_floor"] == 20 and d["song_start_hits"] == 4


def test_settings_checked_and_saved(app):
    assert parse_config({"between": {"activity_floor": 30, "song_start_hits": 6}})["between"]["activity_floor"] == 30
    for bad in ({"activity_floor": 200}, {"activity_floor": True}, {"song_start_hits": 1}, {"song_start_hits": 40}):
        with pytest.raises(ConfigError):
            parse_config({"between": bad})
    app.save_autopilot({"between": {"activity_floor": 25, "song_start_hits": 5}})
    assert app.autopilot.cfg["between"]["activity_floor"] == 25 and app.autopilot.cfg["between"]["song_start_hits"] == 5


def test_input_and_kit_zone_floor_parse():
    from dmx_suite.kits import parse_zone
    from dmx_suite.midi.named import Device, parse_input

    i = parse_input("tom_3", {"type": "note", "notes": [45], "roles": ["tom", "activity"], "activity_floor": 30},
                    Device("td25", "TD-25"))
    assert i.activity_floor == 30 and i.to_dict()["activity_floor"] == 30
    with pytest.raises(ConfigError, match="activity_floor"):
        parse_input("x", {"type": "note", "notes": [45], "activity_floor": 300}, Device("td25", "TD-25"))
    z = parse_zone("tom3", "head", {"notes": [45], "role": "tom", "activity_floor": 35}, "kit x")
    assert z.to_dict()["activity_floor"] == 35


def test_rule5_haze_untouched_through_gap_ghosts_and_song_start(app):
    start(app)
    haze = lambda: [app.engine.frames[u][c] for u, c in sorted(app.engine.haze_slots())]  # noqa: E731
    seen = set()
    for chunk in (lambda: groove(app, 5), lambda: ghost_pad(app, 12, 5, 40), lambda: groove(app, 3)):
        chunk()
        seen.add(tuple(haze()))
    assert seen == {tuple(0 for _ in haze())}  # haze off throughout: the Autopilot never set it (rule 5)
