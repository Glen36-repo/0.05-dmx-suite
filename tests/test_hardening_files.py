"""Hardening pass batch 3: atomic writes, store / alerts / access locking, web server and MCP timeouts, toast."""

import http.client
import json
import shutil
import threading
import time
from pathlib import Path

import pytest

from dmx_suite import atomicio
from dmx_suite.access import LOCKOUT_S, MAX_FAILS, Access, claude_token
from dmx_suite.alerts import AlertCenter
from dmx_suite.store import ShowStore

ROOT = Path(__file__).resolve().parents[1]
SHOWS = ROOT / "shows"
GOOD = {"name": "Teal", "layers": [{"fixtures": ["bars"], "colour": "#00a090"}]}


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def held_once(monkeypatch):
    """os.replace refused once (OneDrive / an antivirus holding the file), then allowed."""
    real, refused = atomicio.os.replace, []

    def flaky(src, dst):
        if not refused:
            refused.append(str(dst))
            raise PermissionError("held")
        real(src, dst)

    monkeypatch.setattr(atomicio.os, "replace", flaky)
    monkeypatch.setattr(atomicio.time, "sleep", lambda s: None)
    return refused


# ---------------------------------------------------------------- atomic writes at each site


def test_store_commit_survives_a_held_file(tmp_path, held_once):
    root = tmp_path / "shows"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups", ".state.json"))
    store = ShowStore(root)
    store.put("scene", "teal", GOOD)
    assert held_once and "Teal" in (root / "scenes" / "teal.yaml").read_text(encoding="utf-8")
    assert not list((root / "scenes").glob("*.tmp"))


@pytest.mark.skipif(not hasattr(Path, "symlink_to") or __import__("os").name == "nt", reason="POSIX symlink")
def test_store_validation_skips_atomic_temp_files(tmp_path):
    """A save elsewhere (haze-today, alerts) leaves its temp file in the show folder for a moment; the store's scratch
    copy listed it, then failed when it was gone. A dangling link stands in for a temp file replaced mid-copy."""
    root = tmp_path / "shows"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups", ".state.json"))
    (root / "..state.haze_time.json.abc123.tmp").symlink_to(tmp_path / "gone")
    store = ShowStore(root)
    store.put("scene", "teal", GOOD)
    assert "Teal" in (root / "scenes" / "teal.yaml").read_text(encoding="utf-8")


def test_seed_shows_skips_atomic_temp_files(tmp_path):
    from dmx_suite.paths import seed_shows

    src = tmp_path / "src"
    src.mkdir()
    (src / "a.yaml").write_text("version: 1\n", encoding="utf-8")
    (src / ".a.yaml.xyz.tmp").write_text("half", encoding="utf-8")
    assert seed_shows(tmp_path / "dst", src)
    assert sorted(p.name for p in (tmp_path / "dst").iterdir()) == ["a.yaml"]


def test_alerts_state_survives_a_held_file(tmp_path, held_once):
    ac = AlertCenter(tmp_path / "alerts.json", None, Clock(), rig="full")
    ac.set_quiet(True)
    assert held_once and json.loads((tmp_path / "alerts.json").read_text())["quiet"] is True


def test_claude_token_survives_a_held_file(tmp_path, held_once):
    tok = claude_token(tmp_path / "claude_token")
    assert held_once and (tmp_path / "claude_token").read_text(encoding="utf-8") == tok
    assert claude_token(tmp_path / "claude_token") == tok


def _app(tmp_path):
    from dmx_suite.app import App
    from dmx_suite.output import LogDriver
    from dmx_suite.showfiles import load_show

    root = tmp_path / "shows"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups", ".state.json", ".giglock"))
    return App(load_show(root, "full"), [LogDriver()], state_path=root / ".state.json")


def test_gig_lock_survives_a_held_file(tmp_path, held_once):
    app = _app(tmp_path)
    app.set_gig_lock(True)
    assert held_once and app._lock_path.read_text() == "on"


def test_gig_lock_write_failure_keeps_the_lock_on(tmp_path, monkeypatch):
    app = _app(tmp_path)

    def held(src, dst):
        raise PermissionError("held")

    monkeypatch.setattr(atomicio.os, "replace", held)
    monkeypatch.setattr(atomicio.time, "sleep", lambda s: None)
    app.set_gig_lock(True)  # logged, not raised
    assert app.gig_lock


def test_haze_day_survives_a_held_file(tmp_path, held_once):
    app = _app(tmp_path)
    app._haze_day_saved = (-1e9, -1.0)
    app._haze_today(12.0)
    assert held_once and json.loads(app._haze_day_path.read_text()) != {}


def test_web_app_token_file_is_atomic_and_private(tmp_path, held_once):
    from dmx_suite.paths import app_token_file
    from dmx_suite.web.server import WebServer

    app = _app(tmp_path)
    web = WebServer(app, None, 0, token="t" * 32, claude_token="c" * 32)
    web.start()
    try:
        p = app_token_file()
        assert held_once and p.read_text(encoding="utf-8").split()[1] == web.app_token
    finally:
        web.stop()
        app.engine.stop()


def test_dms_lock_uses_the_atomic_write(tmp_path, held_once):
    from dmx_suite import package

    dms = tmp_path / "show.dms"
    dms.write_bytes(b"")
    assert package.take_lock(dms) is None
    assert held_once and package.read_lock(dms)


# ---------------------------------------------------------------- store history


def test_store_history_while_editing(tmp_path):
    root = tmp_path / "shows"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups", ".state.json"))
    store = ShowStore(root)
    errors = []

    def edits():
        try:
            for i in range(15):
                store.put("scene", f"teal{i}", GOOD)
                if i % 3 == 0:
                    store.undo()
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    def reads():
        try:
            for _ in range(300):
                store.history()
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    ts = [threading.Thread(target=edits), threading.Thread(target=reads), threading.Thread(target=reads)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(60)
    assert errors == []


# ---------------------------------------------------------------- alerts log off the lock


def test_slow_alert_log_never_holds_up_snapshot(tmp_path, monkeypatch):
    ac = AlertCenter(None, tmp_path / "logs", Clock(), rig="full")
    gate, entered = threading.Event(), threading.Event()
    real_open = Path.open

    def slow_open(self, *a, **k):
        if self.suffix == ".jsonl":
            entered.set()
            gate.wait(5)  # a slow disk / a file held by OneDrive
        return real_open(self, *a, **k)

    monkeypatch.setattr(Path, "open", slow_open)
    bad = {"kind": "output", "name": "Enttec Open DMX", "state": "bad", "detail": "COM3 unplugged"}
    t = threading.Thread(target=ac.update, args=([bad],))
    t.start()
    try:
        assert entered.wait(5)
        start = time.monotonic()
        snap = ac.snapshot()  # the writer is stuck in the log write: the state lock is free
        assert time.monotonic() - start < 0.5
        assert snap["count"] >= 1
    finally:
        gate.set()
        t.join(5)
    lines = (tmp_path / "logs").glob("alerts-*.jsonl")
    assert any('"event": "new"' in p.read_text() for p in lines)


def test_alert_log_lines_stay_in_order(tmp_path):
    clock = Clock()
    ac = AlertCenter(None, tmp_path / "logs", clock, rig="full")
    bad = {"kind": "output", "name": "Enttec Open DMX", "state": "bad", "detail": "x"}
    ok = {**bad, "state": "ok"}
    for _ in range(5):
        ac.update([bad])
        clock.t += 1
        ac.update([ok])
        clock.t += 200  # G11: 3 drops inside 5 min would mark it unstable; this test is about log order
    events = [json.loads(line)["event"] for p in (tmp_path / "logs").glob("*.jsonl") for line in p.read_text().splitlines()]
    events = [e for e in events if e != "beep"]  # G11 (20/12/2026): beeps are logged too, beside their alert
    assert events == ["new", "new", "cleared", "cleared"] * 5  # as before the change: written in order, none lost


# ---------------------------------------------------------------- access


def test_access_status_under_the_lock(tmp_path):
    a = Access(tmp_path / "access.json")
    got = []
    t = threading.Thread(target=lambda: got.append(a.status()))
    with a._lock:
        t.start()
        t.join(0.2)
        assert t.is_alive()
    t.join(5)
    assert got and "sessions" in got[0]


def test_stale_failed_logins_are_pruned(tmp_path):
    clock = Clock()
    a = Access(tmp_path / "access.json", clock=clock)
    a.set_pin("2468")
    for i in range(50):
        with pytest.raises(PermissionError):
            a.login(f"10.0.1.{i}", "0000")
    assert len(a.fails) == 50
    clock.t += LOCKOUT_S * 10
    a.login("10.0.0.8", "2468")
    assert a.fails == {}


def test_lockout_still_holds_with_pruning(tmp_path):
    clock = Clock()
    a = Access(tmp_path / "access.json", clock=clock)
    a.set_pin("2468")
    for _ in range(MAX_FAILS):
        with pytest.raises(PermissionError, match="wrong PIN"):
            a.login("10.0.0.9", "0000")
    clock.t += 5
    with pytest.raises(PermissionError, match="wait"):
        a.login("10.0.0.9", "2468")


# ---------------------------------------------------------------- web server


@pytest.fixture
def served(tmp_path):
    from dmx_suite.web.server import WebServer

    app = _app(tmp_path)
    web = WebServer(app, "127.0.0.1", 0, token="t" * 32, claude_token="c" * 32)
    web.start()
    yield app, web
    web.stop()
    app.engine.stop()


@pytest.mark.parametrize("length", ["-1", "-100", "abc"])
def test_bad_content_length_is_400(served, length):
    _, web = served
    c = http.client.HTTPConnection("127.0.0.1", web.port, timeout=5)
    c.putrequest("POST", "/api/control")
    c.putheader("X-DMX-Token", "t" * 32)
    c.putheader("Content-Type", "application/json")
    c.putheader("Content-Length", length)
    c.endheaders()
    r = c.getresponse()
    assert r.status == 400
    assert "Content-Length" in json.loads(r.read())["error"]
    c.close()


def test_lan_rebind_timer_is_a_daemon(served, monkeypatch):
    _, web = served
    made = []

    class FakeTimer:
        def __init__(self, delay, fn):
            self.daemon = False
            made.append(self)

        def start(self):
            pass

    monkeypatch.setattr("dmx_suite.web.server.threading.Timer", FakeTimer)
    web.follow = True
    web.lan_changed(True)
    assert made and made[0].daemon


# ---------------------------------------------------------------- MCP


def test_snapshot_waits_longer_than_the_engine(monkeypatch):
    import urllib.request

    from dmx_suite.claude_tools import DmxTools

    seen = []

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"png": ""}'

    def urlopen(req, timeout=None):
        seen.append((req.full_url, timeout))
        return Resp()

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    tools = DmxTools(SHOWS, "http://127.0.0.1:1", "x" * 24)
    tools.snapshot_3d()
    assert seen[-1] == ("http://127.0.0.1:1/api/view3d/snapshot", 15)
    tools._call("GET", "/api/ping")
    assert seen[-1][1] == 10.0


# ---------------------------------------------------------------- toast


def test_undo_toast_shares_the_toast_timer():
    js = ROOT / "dmx_suite" / "web" / "static" / "js"
    api, clear = (js / "api.js").read_text(encoding="utf-8"), (js / "clearcal.js").read_text(encoding="utf-8")
    assert "export function holdToast" in api and "clearTimeout(toastTimer)" in api
    start = clear.index("function undoToast")
    body = clear[start:clear.index("\n}\n", start)]
    assert "holdToast(8000)" in body and "setTimeout" not in body
    assert "undo.disabled = true" in body
