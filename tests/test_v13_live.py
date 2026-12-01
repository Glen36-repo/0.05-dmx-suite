# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v13 Part C: the 3D frame feed - the viewer changes nothing (identical frames with a window open or closed, both
profiles, every rule still holds), the feed carries every universe as the outputs get it, a drum hit skips the rate
cap, a closed window's stream stops within a second, and the engine's tick rate / jitter don't move with three open."""

import base64
import json
import statistics
import threading
import time
import urllib.request

from test_web import running  # noqa: F401 - pytest fixture

from dmx_suite.web.frames3d import Frames3D

from rulecheck import PROFILES, build, rule_matrix


def test_viewer_changes_nothing_both_profiles():
    for profile in PROFILES:
        a, _, ca = build(profile)
        b, _, cb = build(profile)
        hub = Frames3D(b)
        hub.attach()  # a 3D window open on b only
        for i in range(120):
            ca.advance(0.025)
            cb.advance(0.025)
            if i == 30:
                for e in (a, b):
                    e.set_master(False)
            if i == 60:
                for e in (a, b):
                    e.set_master(True)
                    e.set_blackout(True)
            fa, fb = a.output(), b.output()
            assert fa == fb, (profile, i)
            assert hub.frames == {u: bytes(f) for u, f in fb.items()}  # exactly the bytes the drivers got
        hub.detach()
        assert hub.on_frame not in b.on_frame


def test_rules_hold_with_a_window_open():
    rule_matrix(lambda e, clock: Frames3D(e).attach(), seconds=1.5)


def _stream(url, n, out, stop, rate=20):
    with urllib.request.urlopen(f"{url}/api/frames3d?rate={rate}", timeout=5) as r:
        buf = b""
        while not stop.is_set() and len(out) < n:
            line = r.readline()
            if line.startswith(b"data: "):
                out.append((time.monotonic(), json.loads(line[6:])))
            buf += line


def test_feed_payload_rate_and_drum_hit(running):
    app, url, root = running
    app.engine.start()
    try:
        got, stop = [], threading.Event()
        th = threading.Thread(target=_stream, args=(url, 30, got, stop, 10), daemon=True)
        th.start()
        th.join(6)
        stop.set()
        assert len(got) >= 20
        first = got[-1][1]
        assert set(first["u"]) == {str(u) for u in app.engine.frames}
        assert base64.b64decode(first["u"]["0"]) and {"master", "drum", "blackout", "grand", "haze", "describe"} <= set(first)
        gaps = [b[0] - a[0] for a, b in zip(got, got[1:])]
        assert statistics.median(gaps) > 0.07  # 10 a second asked for: capped
    finally:
        app.engine.stop()


def test_closed_window_stops_its_stream(running):
    app, url, root = running
    app.engine.start()
    try:
        r = urllib.request.urlopen(f"{url}/api/frames3d", timeout=5)
        r.readline()
        for _ in range(40):
            if app.frames3d.clients == 1:
                break
            time.sleep(0.05)
        assert app.frames3d.clients == 1 and app.snapshot()["view3d"]["open"] == 1
        r.close()
        t0 = time.monotonic()
        while app.frames3d.clients and time.monotonic() - t0 < 3:
            time.sleep(0.05)
        assert app.frames3d.clients == 0 and time.monotonic() - t0 < 1.5
        assert app.frames3d.on_frame not in app.engine.on_frame
    finally:
        app.engine.stop()


def test_urgent_frame_on_a_drum_hit(running):
    app, url, root = running
    hub = app.frames3d
    hub.attach()
    e = app.engine
    e.set_drum(True)
    before = hub.urgent_seq
    lights = list(e.rig.drum_lights)
    assert e.flash(lights[:2], 120)
    assert hub.urgent_seq > before  # sent at once, past the rate cap
    hub.detach()


def _tick_stats(app, seconds=2.0):
    stamps = []
    fn = lambda frames: stamps.append(time.perf_counter())  # noqa: E731
    app.engine.on_frame.append(fn)
    time.sleep(seconds)
    app.engine.on_frame.remove(fn)
    gaps = [b - a for a, b in zip(stamps, stamps[1:])]
    return len(stamps) / seconds, statistics.pstdev(gaps) * 1000


def test_engine_unchanged_with_three_windows_open(running):
    app, url, root = running
    app.engine.start()
    try:
        time.sleep(0.5)
        fps0, jit0 = _tick_stats(app)
        stop = threading.Event()
        streams = [threading.Thread(target=_stream, args=(url, 10_000, [], stop, 40), daemon=True) for _ in range(3)]
        for s in streams:
            s.start()
        time.sleep(0.5)
        fps3, jit3 = _tick_stats(app)
        stop.set()
        assert app.frames3d.clients >= 1
        assert fps3 >= fps0 * 0.9 and fps3 >= 35, (fps0, fps3)
        assert jit3 <= jit0 + 5, (jit0, jit3)  # ms
    finally:
        app.engine.stop()
