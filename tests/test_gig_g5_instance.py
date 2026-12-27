"""Gig fixes 20/12/2026 G5: one copy per laptop (two copies fought over COM3 / COM4 at the 19/12 gig)."""

import json
import os

import pytest

from dmx_suite import desktop, instance
from dmx_suite.cli import build_parser, resolve_shows, start_session
from tests.test_desktop import SHOWS, FakeWebview, app_args, running  # noqa: F401 - fixtures / fakes


class FakeMutex:
    def __init__(self, free=True):
        self.free = free
        self.released = 0

    def take(self):
        return self.free

    def release(self):
        self.released += 1


def guard(tmp_path, pid, alive, free=True):
    return instance.InstanceGuard(tmp_path / "engine.lock", mutex=FakeMutex(free), alive=alive, pid=pid)


def test_first_copy_takes_the_lock_and_releases_it(tmp_path):
    g = guard(tmp_path, 100, lambda p: False)
    assert g.acquire("show.dms", 8505)
    assert g.state == "taken"
    lock = json.loads((tmp_path / "engine.lock").read_text())
    assert lock["pid"] == 100 and lock["shows"] == "show.dms" and lock["port"] == 8505
    g.release()
    assert not (tmp_path / "engine.lock").exists()


def test_second_copy_is_refused_and_told_who_holds_it(tmp_path):
    first = guard(tmp_path, 100, lambda p: True)
    assert first.acquire("a.dms", 8505)
    second = guard(tmp_path, 200, lambda p: p == 100)
    assert not second.acquire("b.dms", 8505)
    assert second.holder["pid"] == 100 and second.holder["shows"] == "a.dms"
    assert second.state == "held by PID 100"
    second.release()
    assert (tmp_path / "engine.lock").exists()  # the second copy never removes the first's lock


def test_stale_lock_after_a_crash_is_cleared(tmp_path):
    (tmp_path / "engine.lock").write_text(json.dumps({"pid": 17760, "shows": "x"}))
    g = guard(tmp_path, 300, lambda p: False)  # PID 17760 is gone
    assert g.acquire("y", 8505)
    assert g.state == "stale lock from PID 17760 cleared"
    assert json.loads((tmp_path / "engine.lock").read_text())["pid"] == 300


def test_mutex_held_while_the_other_copy_is_still_starting(tmp_path):
    g = guard(tmp_path, 300, lambda p: False, free=False)  # mutex exists, lock file not written yet
    assert not g.acquire("y", 8505)
    assert g.holder["pid"] is None


def test_pid_alive_and_name_for_this_process():
    assert instance.pid_alive(os.getpid())
    assert not instance.pid_alive(0)
    assert instance.process_name(os.getpid())


@pytest.fixture
def no_tray(monkeypatch):
    monkeypatch.setattr(desktop, "make_tray", lambda *a: None)


def test_double_start_gives_one_window_one_engine_no_ports(tmp_path, no_tray, monkeypatch):
    """The second launch finds the lock, tells the running copy and quits: no engine, no window, no ports."""
    first = desktop.Desktop(app_args(), FakeWebview(), start_session)
    first.guard_sim = True
    first.make_guard = lambda: guard(tmp_path, 100, lambda p: True)
    assert first.create() == 0
    try:
        assert running(first.session) or first.session.engine is not None
        told = []
        monkeypatch.setattr(desktop, "running_ui", lambda port, timeout=1.0: True)
        monkeypatch.setattr(desktop, "tell_running", lambda port, shows: told.append(shows) or True)
        started = []
        wv = FakeWebview()
        second = desktop.Desktop(app_args(), wv, lambda a: started.append(a))
        second.guard_sim = True
        second.make_guard = lambda: guard(tmp_path, 200, lambda p: p == 100)
        assert second.run() == 0
        assert not started and not wv.windows  # no engine, no window
        assert [str(x) for x in told] == [str(SHOWS)]  # its --shows: the running copy only asks when it differs
    finally:
        first.session.stop()
        first.guard.release()


def test_second_launch_brings_front_and_asks_before_switching(no_tray):
    s = start_session(app_args())
    try:
        app = s.app
        fronted = []
        app.front_hook = lambda: fronted.append(1)
        r = app.second_launch("")
        assert r == {"already_open": True, "switch": False, "file": None}
        assert fronted == [1] and app.instance_view()["notice"] == instance.ALREADY_OPEN
        r = app.second_launch("/somewhere/else.dms")
        assert r["switch"] and app.instance_view()["switch"]["file"] == "/somewhere/else.dms"
        assert app.instance_switch_answer(False) is None  # no: stays on this show
        assert app.instance_view()["switch"] is None
        app.second_launch("/somewhere/else.dms")
        assert app.instance_switch_answer(True)["file"] == "/somewhere/else.dms"
        assert app.second_launch(app.current_show_path())["switch"] is False  # same show: no prompt
    finally:
        s.stop()


def test_second_launch_api_and_switch_needs_yes(no_tray):
    import urllib.request

    from dmx_suite.paths import app_token_file

    s = start_session(app_args())
    try:
        restarted = []
        s.app.on_restart = lambda target: restarted.append(target)
        port = s.web.port
        tok = app_token_file().read_text().split()[1]

        def post(path, body):
            req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method="POST", data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json", "X-DMX-Token": tok})
            with urllib.request.urlopen(req, timeout=5) as r:
                return json.loads(r.read())

        assert desktop.tell_running(port, None)
        assert post("/api/instance/switch", {"yes": True}) == {"ok": True, "switched": False}  # nothing asked
        post("/api/instance/second", {"shows": str(SHOWS.parent / "other.dms")})
        assert post("/api/instance/switch", {"yes": False})["switched"] is False
        assert not restarted
    finally:
        s.stop()


def test_start_up_log_has_pid_show_and_lock(no_tray):
    lines = []
    args = app_args()
    args.instance_lock = "taken"
    s = start_session(args, out=lambda *a: lines.append(" ".join(map(str, a))))
    try:
        first = lines[0]
        assert first.startswith(f"start-up: PID {os.getpid()}, show ") and first.endswith("instance lock taken")
        assert s.app.instance_view()["lock"] == "taken"
    finally:
        s.stop()


# ---------------------------------------------------------------- held port, output guard

DEVICES = [{"port": "COM3", "vid_pid": "303a:1001", "kind": "serial", "name": "0.05 node"},
           {"port": "COM4", "vid_pid": "0403:6001", "kind": "serial", "name": "USB DMX"}]


def test_open_dmx_on_mains_port_refused_and_vice_versa():
    assert "0.05 node" in instance.port_kind_conflict("usb_dmx_open", "COM3", DEVICES)
    assert "0.05 node" in instance.port_kind_conflict("enttec_pro", "com3", DEVICES)
    assert "FTDI" in instance.port_kind_conflict("node", "COM4", DEVICES)
    assert instance.port_kind_conflict("usb_dmx_open", "COM4", DEVICES) is None
    assert instance.port_kind_conflict("node", "COM3", DEVICES) is None
    assert instance.port_kind_conflict("usb_dmx_open", "COM9", DEVICES) is None  # not plugged in: the rig decides


def test_set_output_refuses_the_nodes_port(no_tray):
    s = start_session(app_args())
    try:
        class Reg:
            def all(self):
                return DEVICES

            def port_for(self, dev):
                return None

        s.app.registry = Reg()
        with pytest.raises(ValueError, match="0.05 node"):
            s.app.set_output(-1, {"driver": "usb_dmx_open", "port": "COM3", "universe": 0})
    finally:
        s.app.registry = None
        s.stop()


def test_held_port_names_the_other_copy(tmp_path):
    lock = tmp_path / "engine.lock"
    lock.write_text(json.dumps({"pid": 20664, "exe": "0.05 DMX Suite.exe"}))
    h = instance.port_holder("PermissionError(13, 'Access is denied.', None, 5)", lock, alive=lambda p: p == 20664,
                             name=lambda p: "0.05 DMX Suite.exe")
    assert h == {"pid": 20664, "exe": "0.05 DMX Suite.exe", "ours": True}
    assert instance.held_message("COM4", h) == "COM4 held by 0.05 DMX Suite.exe, PID 20664"
    assert instance.port_holder("could not open port: FileNotFoundError", lock, alive=lambda p: True) is None
    assert instance.port_holder("Access is denied", lock, alive=lambda p: False) is None  # not ours: ftdi check names it


def test_close_other_copy_only_kills_the_other_copy(tmp_path):
    lock = tmp_path / "engine.lock"
    lock.write_text(json.dumps({"pid": 20664}))
    killed = []
    with pytest.raises(ValueError, match="isn't another copy"):
        instance.kill_other(4242, lock, alive=lambda p: True, kill=killed.append)
    instance.kill_other(20664, lock, alive=lambda p: True, kill=killed.append)
    assert killed == [20664]


def test_held_port_alert_has_close_the_other_copy(no_tray, monkeypatch):
    s = start_session(app_args())
    try:
        app = s.app

        class Busy:
            cfg = {"port": "COM4"}
            port = "COM4"

            def state(self):
                return {"kind": "output", "name": "USB DMX (Open)", "state": "bad",
                        "detail": "COM4 not found, retrying (Access is denied)"}

            def status(self):
                return {"last_error": "PermissionError(13, 'Access is denied.')"}

            def carries(self, u):
                return True

        monkeypatch.setattr(instance, "other_copy", lambda path=None, alive=None: {"pid": 20664, "exe": "x"})
        monkeypatch.setattr(instance, "process_name", lambda pid: "0.05 DMX Suite.exe")
        app.engine.drivers.append(Busy())
        try:
            d = next(x for x in app.devices() if x.get("name") == "USB DMX (Open)")
        finally:
            app.engine.drivers.pop()
        assert "COM4 held by 0.05 DMX Suite.exe, PID 20664" in d["detail"]
        assert d["action"] == {"id": "close_other", "pid": 20664}
        with app.alert_center._lock:  # the live feed's thread updates the alerts too (the real devices, each tick):
            app.alert_center.update([d])  # between these two lines it cleared this one, now and then
            banner = app.alert_center.snapshot()["banners"][0]
        assert banner["action"]["id"] == "close_other"
        with pytest.raises(ValueError, match="confirm"):
            app.close_other_copy(20664)
        killed = []
        app.instance_alive = lambda p: True
        app.instance_kill = killed.append
        assert app.close_other_copy(20664, confirm=True) == {"closed": 20664}
        assert killed == [20664]
    finally:
        s.stop()


def test_run_refuses_a_second_engine(tmp_path, monkeypatch, capsys):
    from dmx_suite import cli

    (tmp_path / "engine.lock").write_text(json.dumps({"pid": 1, "shows": "a"}))
    monkeypatch.setattr(instance, "lock_file", lambda: tmp_path / "engine.lock")
    monkeypatch.setattr(instance, "pid_alive", lambda p: p == 1)
    monkeypatch.setattr(instance.InstanceGuard.__init__, "__defaults__", (None, FakeMutex(), lambda p: p == 1, None, None))
    args = resolve_shows(build_parser().parse_args(["--shows", str(SHOWS), "run", "--headless"]))
    assert cli.cmd_run(args) == 4
    assert "already running (PID 1" in capsys.readouterr().err
