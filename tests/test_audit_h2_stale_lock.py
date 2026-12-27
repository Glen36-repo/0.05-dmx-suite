"""Audit 27/12/2026 H2: after a crash or a power cut the engine lock stays behind. Windows hands the dead copy's PID
to other programs, and the old check (is any process alive with that PID?) then refused to start: the app waited
20 s and closed with no window. The lock is now only honoured when that process can be this app."""

import json

import pytest

from dmx_suite import desktop, instance
from tests.test_desktop import FakeWebview, app_args
from tests.test_gig_g5_instance import FakeMutex

APP = instance.APP_EXE


def lock(tmp_path, pid=20664, exe=APP):
    p = tmp_path / "engine.lock"
    p.write_text(json.dumps({"pid": pid, "exe": exe, "shows": "x.dms", "port": 8505}))
    return p


def guard(path, name, mutex=None):
    return instance.InstanceGuard(path, mutex=mutex or FakeMutex(), alive=lambda p: True, pid=300, name=name)


def test_a_lock_whose_pid_is_now_another_program_is_cleared(tmp_path):
    g = guard(lock(tmp_path), lambda p: "chrome.exe")
    assert g.acquire("y.dms", 8505)
    assert g.state == "stale lock from PID 20664 cleared (that PID is now chrome.exe)"
    assert json.loads((tmp_path / "engine.lock").read_text())["pid"] == 300


def test_a_lock_held_by_a_running_copy_is_still_honoured(tmp_path):
    g = guard(lock(tmp_path), lambda p: "0.05 dmx suite.EXE")  # Windows names don't keep their case
    assert not g.acquire("y.dms", 8505)
    assert g.state == "held by PID 20664" and g.holder["shows"] == "x.dms"


@pytest.mark.parametrize("name, held", [("python.exe", True), ("python3.13", True), ("pythonw.exe", True),
                                         ("dmx-suite", True), ("svchost.exe", False)])
def test_a_copy_run_from_source_is_python(tmp_path, name, held):
    g = guard(lock(tmp_path, exe="python"), lambda p: name)
    assert g.acquire("y.dms", 8505) is not held


def test_an_unreadable_process_is_decided_by_the_windows_mutex(tmp_path):
    sure = FakeMutex()
    sure.sure = True  # the real Windows mutex: this copy created it, so no other copy is running
    g = guard(lock(tmp_path), lambda p: "", sure)
    assert g.acquire("y.dms", 8505) and "another program" in g.state
    held = FakeMutex(free=False)
    held.sure = True
    assert not guard(lock(tmp_path), lambda p: "", held).acquire("y.dms", 8505)
    assert not guard(lock(tmp_path), lambda p: "").acquire("y.dms", 8505)  # no mutex to ask (not Windows): keep it


def test_another_program_on_the_old_pid_is_never_closed_as_the_other_copy(tmp_path):
    p = lock(tmp_path)
    assert instance.other_copy(p, alive=lambda pid: True, name=lambda pid: "chrome.exe") is None
    assert instance.other_copy(p, alive=lambda pid: True, name=lambda pid: APP)["pid"] == 20664
    killed = []
    monkey = lambda pid: "chrome.exe"  # noqa: E731
    assert instance.port_holder("Access is denied", p, alive=lambda pid: True) is not None  # faked PIDs: no name check
    with pytest.raises(ValueError, match="isn't another copy"):
        real, instance.process_name = instance.process_name, monkey
        try:
            instance.kill_other(20664, p, alive=instance.pid_alive, kill=killed.append)
        finally:
            instance.process_name = real
    assert killed == []


def test_a_copy_that_never_answers_gets_a_message_not_a_silent_exit(tmp_path, monkeypatch):
    monkeypatch.setattr(desktop, "make_tray", lambda *a: None)
    monkeypatch.setattr(desktop, "running_ui", lambda port, timeout=1.0: False)
    wv = FakeWebview()
    started = []
    d = desktop.Desktop(app_args(), wv, lambda a: started.append(a))
    d.guard_sim, d.second_wait_s = True, 0.0
    d.make_guard = lambda: guard(lock(tmp_path), lambda p: APP)
    assert d.run() == 4
    assert not started and len(wv.windows) == 1
    assert "already open" in wv.windows[0].html and "PID 20664" in wv.windows[0].html
