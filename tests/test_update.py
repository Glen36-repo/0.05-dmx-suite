"""Updates from inside the app: only the exact file GitHub lists, never while lights are live, and a failure leaves
the app running."""

import hashlib
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from test_web import call, running  # noqa: F401 - pytest fixture

from dmx_suite import update

SETUP = b"MZ pretend installer" * 1000
NAME = "0.05-DMX-Suite-Setup-9.0.0.exe"


@pytest.fixture
def releases(monkeypatch):
    state = {"digest": "sha256:" + hashlib.sha256(SETUP).hexdigest(), "names": ["notes.txt", NAME]}

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            here = f"http://127.0.0.1:{srv.server_port}/"
            body = SETUP if self.path.endswith(".exe") else json.dumps({"tag_name": "v9.0.0", "assets": [
                {"name": n, "size": len(SETUP), "digest": state["digest"], "browser_download_url": here + n}
                for n in state["names"]]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv(update.URL_ENV, f"http://127.0.0.1:{srv.server_port}/latest")
    yield state
    srv.shutdown()


def settle(u):
    end = time.monotonic() + 5
    while u.state != "idle" and time.monotonic() < end:
        time.sleep(0.01)
    return u.error


def test_downloads_checks_and_hands_over(releases):
    got, order = [], []
    u = update.Updater(lambda: None)
    assert u.view() is None and u.check()["newer"]
    assert u.view() == {"latest": "9.0.0", "state": "idle", "error": "", "can_install": False}
    with pytest.raises(ValueError):  # no installed app around it
        u.install()
    u.install_hook = lambda p: order.append("run") or got.append((p.name, p.read_bytes())) or True
    u.install(lambda: order.append("save"))
    end = time.monotonic() + 5
    while not got and time.monotonic() < end:
        time.sleep(0.01)
    assert got == [(NAME, SETUP)] and order == ["save", "run"] and u.state == "installing"
    with pytest.raises(ValueError, match="already"):
        u.install()


@pytest.mark.parametrize("digest, says", [("sha256:" + "0" * 64, "damaged"), (None, "no checksum")])
def test_wrong_file_is_never_run(releases, digest, says):
    releases["digest"] = digest
    ran = []
    u = update.Updater(lambda: None)
    u.check()
    u.install_hook = lambda p: ran.append(p) or True
    u.install()
    assert says in settle(u) and not ran


def test_a_release_without_an_installer_is_not_offered(releases):
    releases["names"] = ["notes.txt"]
    u = update.Updater(lambda: None)
    assert u.check()["newer"] and u.view() is None


def test_lights_coming_on_during_the_download_stop_it(releases):
    answers, ran = [None, "the lights are on"], []
    u = update.Updater(lambda: answers.pop(0))
    u.check()
    u.install_hook = lambda p: ran.append(p) or True
    u.install()
    assert "lights are on" in settle(u) and not ran


def test_saying_no_to_windows_leaves_the_app_running(releases):
    u = update.Updater(lambda: None)
    u.check()
    u.install_hook = lambda p: False
    u.install()
    assert "nothing was changed" in settle(u) and u.view()["state"] == "idle"


def test_run_installer(tmp_path, monkeypatch):
    real = update.subprocess.Popen
    seen = []
    monkeypatch.setattr(update.subprocess, "Popen", lambda argv: seen.append(argv) or real([sys.executable, "-c", code]))
    code = "raise SystemExit(1)"  # No to Windows: the installer just ends
    assert update.run_installer(tmp_path / "s.exe", "C:/my gig.dms", started=lambda: False) is False
    assert "/SHOW=C:/my gig.dms" in seen[0] and "/UPDATE=1" in seen[0]
    code = "import time; time.sleep(5)"
    assert update.run_installer(tmp_path / "s.exe", "x", started=lambda: True) is True
    assert update.run_installer(tmp_path / "s.exe", "x", wait_s=0.1, started=lambda: False) is False  # nobody answered


def test_never_while_lights_are_live(running, releases):  # noqa: F811
    app, url, _ = running
    app.updater.install_hook = lambda p: True
    assert call(url + "/api/update")[1]["newer"]
    assert call(url + "/api/state")[1]["update"]["latest"] == "9.0.0"
    app.output_connected = lambda: True
    app.engine.master, app.engine.blackout = True, False
    code, r = call(url + "/api/update/install", "POST", {})
    assert code == 400 and "BLACKOUT" in r["error"] and app.updater.state == "idle"
    app.engine.blackout = True
    assert app.update_blocked() is None
    app.gig_lock = True
    assert "gig lock" in app.update_blocked()


def test_it_keeps_looking_while_open_but_not_during_an_update():
    u, seen = update.Updater(lambda: None), []

    def look():
        seen.append(u.state)
        if len(seen) == 3:
            raise SystemExit  # ends the thread
        return {"message": ""}

    u.check = look
    u.state = "downloading"
    u.check_later(0, 0.02)
    time.sleep(0.2)
    assert not seen
    settle_by = time.monotonic() + 5
    u.state = "idle"
    while len(seen) < 3 and time.monotonic() < settle_by:
        time.sleep(0.01)
    assert len(seen) == 3
