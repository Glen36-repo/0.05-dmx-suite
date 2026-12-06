"""Hardening pass batch 2: MIDI and output driver fault tolerance."""

import json
import os
import socket
import threading
import time

import pytest

from dmx_suite import atomicio
from dmx_suite.midi.monitor import MidiMonitor
from dmx_suite.midi.seen import SeenList
from dmx_suite.output.enttec import EnttecOpenDriver
from dmx_suite.output.network import ArtNetDriver, SacnDriver
from tests.test_open_dmx import RecordingSerial, wait_frames

# ---------------------------------------------------------------- atomic writes


def test_write_atomic_retries_a_held_file(tmp_path, monkeypatch):
    p = tmp_path / "f.json"
    p.write_text("old")
    real, calls = os.replace, []

    def flaky(src, dst):
        calls.append(1)
        if len(calls) <= 2:
            raise PermissionError("held by OneDrive")
        real(src, dst)

    monkeypatch.setattr(atomicio.os, "replace", flaky)
    monkeypatch.setattr(atomicio.time, "sleep", lambda s: None)
    atomicio.write_atomic(p, "new")
    assert p.read_text() == "new" and len(calls) == 3
    assert [x.name for x in tmp_path.iterdir()] == ["f.json"]  # no temp file left


def test_write_atomic_gives_up_and_keeps_the_old_file(tmp_path, monkeypatch):
    p = tmp_path / "f.json"
    p.write_text("old")

    def held(src, dst):
        raise PermissionError("held")

    monkeypatch.setattr(atomicio.os, "replace", held)
    monkeypatch.setattr(atomicio.time, "sleep", lambda s: None)
    with pytest.raises(PermissionError):
        atomicio.write_atomic(p, b"new")
    assert p.read_text() == "old"
    assert [x.name for x in tmp_path.iterdir()] == ["f.json"]


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_write_atomic_mode_before_the_file_appears(tmp_path):
    p = tmp_path / "token"
    atomicio.write_atomic(p, "secret", mode=0o600)
    assert p.read_text() == "secret" and (p.stat().st_mode & 0o777) == 0o600


def test_package_replace_is_the_shared_helper():
    from dmx_suite import package

    assert package._replace is atomicio.replace_retry


# ---------------------------------------------------------------- Enttec Open DMX


class ThreadSerial(RecordingSerial):
    def close(self):
        self.closed_on = threading.current_thread().name
        super().close()


def test_configure_reopens_on_the_driver_thread():
    ser, port = ThreadSerial(), ThreadSerial()
    d = EnttecOpenDriver("COM9", serial_factory=lambda *a: ser, serial_number="SN1", break_method="serial_break",
                         d2xx_factory=lambda sn: port, d2xx_available=lambda: True)
    try:
        wait_frames(ser, 1)
        d.configure(break_method="d2xx")
        wait_frames(port, 2)
        assert ser.closed and ser.closed_on == "enttec-open"  # never the caller's thread, mid-frame
        assert d.timing()["backend"] == "d2xx"
    finally:
        d.close()


def test_configure_from_many_threads_while_sending():
    ser, port = RecordingSerial(), RecordingSerial()
    d = EnttecOpenDriver("COM9", serial_factory=lambda *a: ser, serial_number="SN1", break_method="serial_break",
                         d2xx_factory=lambda sn: port, d2xx_available=lambda: True)
    errors = []

    def poke(i):
        try:
            for k in range(20):
                d.configure(break_us=150 + (i + k) % 50)
                d.timing()
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    try:
        wait_frames(ser, 1)
        ts = [threading.Thread(target=poke, args=(i,)) for i in range(4)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(10)
        assert errors == []
        assert d.errors == 0  # no frame was cut by a close from another thread
    finally:
        d.close()


# ---------------------------------------------------------------- MIDI


def test_monitor_clock_while_rates_read():
    mon = MidiMonitor()
    errors, stop = [], threading.Event()

    def clocks():
        while not stop.is_set():
            mon.clock()

    def reads():
        try:
            for _ in range(3000):
                mon.rates()
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    ts = [threading.Thread(target=clocks) for _ in range(2)]
    for t in ts:
        t.start()
    reads()
    stop.set()
    for t in ts:
        t.join(5)
    assert errors == []


def test_seen_list_saves_from_two_threads(tmp_path, monkeypatch):
    """hit() (MIDI thread) and clear() (web) both save: the writes never share a temp file or overlap."""
    path = tmp_path / "midi_seen.json"
    seen = SeenList(path)
    busy, overlaps, real = threading.Lock(), [], os.replace

    def guarded(src, dst):
        if not busy.acquire(blocking=False):
            overlaps.append(1)  # Windows refuses a replace onto a file another replace holds
            raise PermissionError("in use")
        try:
            time.sleep(0.001)
            real(src, dst)
        finally:
            busy.release()

    monkeypatch.setattr(atomicio.os, "replace", guarded)
    monkeypatch.setattr("dmx_suite.midi.seen.SAVE_EVERY_S", 0.0)
    errors = []

    def hits(i):
        try:
            for n in range(60):
                seen.hit(f"port{i}", "note_on", 1, n % 30, 100)
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    def clears():
        try:
            for _ in range(30):
                seen.clear("all")
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    ts = [threading.Thread(target=hits, args=(i,)) for i in range(3)] + [threading.Thread(target=clears)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(20)
    seen.save(force=True)
    assert errors == [] and overlaps == []
    assert "rows" in json.loads(path.read_text())
    assert [p.name for p in tmp_path.iterdir()] == ["midi_seen.json"]


def test_router_returns_ids_per_message():
    from dmx_suite.midi import router

    assert not hasattr(router.MidiRouter, "_last_ids")
    src = open(router.__file__, encoding="utf-8").read()
    assert "self._last_ids" not in src


def test_midi_send_note_off_failure_is_caught(monkeypatch):
    """The 0.3 s note off runs on a daemon Timer and a port gone by then is logged, not raised."""
    from pathlib import Path

    from dmx_suite.app import App
    from dmx_suite.output import LogDriver
    from dmx_suite.showfiles import load_show

    app = App(load_show(Path(__file__).resolve().parents[1] / "shows", "full"), [LogDriver()])
    timers = []

    class FakeTimer:
        def __init__(self, delay, fn):
            self.fn, self.daemon = fn, False
            timers.append(self)

        def start(self):
            pass

    calls = []

    def midi_out(port, kind, *a):
        calls.append(kind)
        if kind == "note_off":
            raise ValueError("MIDI out isn't on")
        return "sent"

    monkeypatch.setattr("dmx_suite.app.threading.Timer", FakeTimer)
    monkeypatch.setattr(app, "_midi_out", midi_out)
    app.midi_send("Sampler", "note_on", 1, 36, 100)
    assert len(timers) == 1 and timers[0].daemon
    timers[0].fn()  # no exception
    assert calls == ["note_on", "note_off"]


# ---------------------------------------------------------------- network sockets


class _Sockets:
    def __init__(self, monkeypatch):
        self.made = []
        real = socket.socket

        def make(*a, **k):
            s = real(*a, **k)
            self.made.append(s)
            return s

        monkeypatch.setattr("dmx_suite.output.network.socket.socket", make)

    def all_closed(self):
        return all(s.fileno() == -1 for s in self.made)


def test_bad_bind_closes_the_socket(monkeypatch):
    socks = _Sockets(monkeypatch)
    with pytest.raises(OSError):
        ArtNetDriver(bind="203.0.113.250")  # not this computer's address
    assert socks.made and socks.all_closed()


def test_bad_sacn_settings_leave_no_socket(monkeypatch):
    socks = _Sockets(monkeypatch)
    with pytest.raises(ValueError):
        SacnDriver(priority=500)
    with pytest.raises(ValueError):
        SacnDriver(ttl="x")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        ArtNetDriver(port="x")  # type: ignore[arg-type]
    assert socks.all_closed()


def test_bad_sacn_ttl_after_bind_closes(monkeypatch):
    socks = _Sockets(monkeypatch)
    with pytest.raises(OSError):
        SacnDriver(ttl=-5)  # refused by the OS after the socket is open
    assert socks.made and socks.all_closed()
