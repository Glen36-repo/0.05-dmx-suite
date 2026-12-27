"""Audit 27/12/2026 M1 + M2. The haze limits only run from the engine loop, and a USB DMX interface, an Art-Net or
sACN node goes on putting out the last frame it was given. M1: the loop stalls -> one frame with the haze off.
M2: the app quits (or updates, or switches show file) with the haze on -> a last frame with the haze off."""

import threading
import time

from dmx_suite import engine as engine_mod
from dmx_suite.engine import Engine
from dmx_suite.output import LogDriver
from tests.test_open_dmx import RecordingSerial, driver, wait_frames

HAZE = 69  # conftest: smoke at address 70


def hazing(engine):
    engine.haze_mode("manual")
    engine.tick()
    assert engine.frames[0][HAZE] > 0
    return engine


def test_haze_off_frames_is_the_last_frame_with_only_the_haze_changed(engine, out):
    assert engine.haze_off_frames() is None  # nothing on: nothing to send
    hazing(engine)
    before = bytes(engine.frames[0])
    off = engine.haze_off_frames()
    assert off[0][HAZE] == 0
    assert off[0][:HAZE] == before[:HAZE] and off[0][HAZE + 1:] == before[HAZE + 1:]  # the lights stay as they were
    assert engine.frames[0][HAZE] > 0  # the engine's own frame isn't touched


def test_a_stalled_loop_turns_the_haze_off_once(engine, out):
    hazing(engine)
    engine._thread = threading.current_thread()  # as if started
    engine._beat = 100.0
    assert not engine.check_stall(now=100.0 + engine_mod.STALL_S - 0.1)
    assert out.last[0][HAZE] > 0
    sent = out.frames
    assert engine.check_stall(now=100.0 + engine_mod.STALL_S + 0.1)
    assert out.last[0][HAZE] == 0 and out.frames == sent + 1 and engine.stalls == 1
    assert not engine.check_stall(now=110.0) and out.frames == sent + 1  # once per stall
    engine._beat = 120.0  # the loop is back: the next stall counts again
    assert not engine.check_stall(now=120.5)
    engine.tick()
    assert out.last[0][HAZE] > 0
    assert engine.check_stall(now=130.0) and engine.stalls == 2
    engine._thread = None


def test_a_running_loop_is_never_taken_for_a_stall(rig, look):
    out = LogDriver()
    e = Engine(rig, [out], look)
    e.start()
    try:
        e.haze_mode("manual")
        time.sleep(0.3)
        assert not e.check_stall() and e.stalls == 0
        assert e._watchdog is not None and e._watchdog.is_alive()
        assert out.last[0][HAZE] > 0
    finally:
        e.stop()
    assert e._watchdog is None


def test_the_watchdog_catches_a_loop_stuck_on_the_lock(rig, look, monkeypatch):
    monkeypatch.setattr(engine_mod, "STALL_S", 0.3)
    out = LogDriver()
    e = Engine(rig, [out], look)
    e.start()
    try:
        e.haze_mode("manual")
        time.sleep(0.15)
        assert out.last[0][HAZE] > 0
        with e.lock:  # something holds the engine's lock and never lets go
            end = time.monotonic() + 3
            while e.stalls == 0 and time.monotonic() < end:
                time.sleep(0.05)
            assert e.stalls == 1 and out.last[0][HAZE] == 0
    finally:
        e.stop()


def test_stopping_with_the_haze_on_sends_a_last_frame_with_it_off(rig, look):
    out = LogDriver()
    e = Engine(rig, [out], look)
    e.start()
    e.haze_mode("manual")
    time.sleep(0.15)
    assert out.last[0][HAZE] > 0
    lights = bytes(out.last[0][:HAZE])
    e.stop()
    assert out.last[0][HAZE] == 0 and out.last[0][:HAZE] == lights


def test_stopping_with_the_haze_off_sends_nothing_more(engine, out):
    sent = out.frames
    engine.stop()
    assert out.frames == sent


def test_open_dmx_puts_the_last_frame_on_the_wire_before_it_closes():
    ser = RecordingSerial()
    d, _ = driver(ser)
    try:
        d.send(0, bytes([10]) * 512)
        wait_frames(ser, 2)
        last = bytearray([10]) * 512
        last[HAZE] = 0
        d.send(0, bytes(last))
        assert d.flush(1.0)
    finally:
        d.close()
    written = [v for _, v in ser.events("write")]
    assert written[-1][70] == 0  # channel 70 (start code at index 0): the haze-off frame went out before the close
