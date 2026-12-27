# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""Audit 27/12/2026 H1: a manual pick (show lock, then the Autopilot's) and an Autopilot look change (the Autopilot's
lock, then the show lock) took two locks in opposite orders and could wait on each other forever: the lights held,
the screen and the pedals froze until a restart. The Autopilot now works under the show controller's lock."""

import threading

from test_autopilot import app  # noqa: F401


def _both_finish(a, b, timeout=5.0):
    ta, tb = threading.Thread(target=a, daemon=True), threading.Thread(target=b, daemon=True)
    ta.start()
    tb.start()
    ta.join(timeout)
    tb.join(timeout)
    return not ta.is_alive() and not tb.is_alive()


def test_a_scene_pick_during_an_autopilot_change_does_not_deadlock(app):
    ap, ctl = app.autopilot, app.ctl
    ap.set_on(True, app.t.t)
    in_play, picked = threading.Event(), threading.Event()
    real_play = ap.play

    def slow_play(pick, fade):  # the Autopilot is mid-change (its lock held) when the pick arrives
        in_play.set()
        picked.wait(0.3)
        return real_play(pick, fade)

    ap.play = slow_play

    def change():
        ap.next(app.t.t)

    def pick():
        assert in_play.wait(2)
        picked.set()
        ctl.select_scene(next(iter(app.files.scenes)))

    assert _both_finish(change, pick), "the Autopilot and the scene pick are waiting on each other"


def test_a_look_pick_during_a_mood_change_does_not_deadlock(app):
    ap, ctl = app.autopilot, app.ctl
    ap.set_on(True, app.t.t)
    in_play, picked = threading.Event(), threading.Event()
    real_play = ap.play

    def slow_play(pick, fade):
        in_play.set()
        picked.wait(0.3)
        return real_play(pick, fade)

    ap.play = slow_play

    def pick():
        assert in_play.wait(2)
        picked.set()
        ctl.select_look()

    assert _both_finish(lambda: ap.set_mood("high" if ap.st.mood != "high" else "low", app.t.t), pick)
