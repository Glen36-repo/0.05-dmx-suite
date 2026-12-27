"""Install a build for real, open it, and have it update itself to a second one from a pretend release page.

For the build machine only: `python installer/try_update.py <setup.exe> <newer setup.exe>`.
"""

import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import winreg
from collections.abc import Callable
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from dmx_suite.paths import app_token_file

APP = Path(os.environ["ProgramFiles"]) / "0.05 DMX Suite" / "0.05 DMX Suite.exe"
KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{6E3C1B52-0D5A-4F7B-9C61-005D4A1E0505}_is1"
PORT = 8505


def installed_version() -> str:
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, KEY, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
        return str(winreg.QueryValueEx(k, "DisplayVersion")[0])


def call(path: str, body: dict[str, Any] | None = None, token: str = "") -> Any:
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "X-DMX-Token": token})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def wait(what: str, ok: Callable[[], Any], seconds: float = 120) -> Any:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            if got := ok():
                return got
        except (OSError, ValueError):
            pass
        time.sleep(0.5)
    raise SystemExit(f"waited {seconds:.0f} s for: {what}")


def claudes_copies(show: Path) -> list[subprocess.Popen[bytes]]:
    """Two copies running in the background, the way Claude keeps them."""
    # started together, as Claude does: each has its own working copy of the show (0.25.2; they used to share one,
    # clash over it and one quit)
    two = [subprocess.Popen([str(APP.with_name("dmx-suite.exe")), "--shows", str(show), "mcp"],
                            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL) for _ in range(2)]
    time.sleep(6)
    assert all(p.poll() is None for p in two), "Claude's copies didn't stay open, so this tests nothing"
    return two


def main() -> int:
    setup, newer = (Path(a).resolve() for a in sys.argv[1:3])
    # the app starts it without administrator rights, which Windows refuses if the file itself demands them (error 740)
    assert b"asInvoker" in newer.read_bytes() and b"requireAdministrator" not in newer.read_bytes(), "wrong manifest"

    class Page(SimpleHTTPRequestHandler):
        def __init__(self, *a: Any) -> None:
            super().__init__(*a, directory=str(newer.parent))

        def do_GET(self) -> None:
            if self.path != "/latest":
                return super().do_GET()
            digest = "sha256:" + hashlib.sha256(newer.read_bytes()).hexdigest()
            body = json.dumps({"tag_name": "v99.0.0", "assets": [
                {"name": newer.name, "size": newer.stat().st_size, "digest": digest,
                 "browser_download_url": f"http://127.0.0.1:{srv.server_port}/{newer.name}"}]}).encode()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    subprocess.run([str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], check=True)
    show = Path(os.environ["TEMP"]) / "try update" / "my gig.dms"  # not the installer's own show file, and with a space
    show.parent.mkdir(exist_ok=True)
    subprocess.run([str(APP.with_name("dmx-suite.exe")), "--shows", str(show), "check"], check=True)  # makes it
    copies = claudes_copies(show)
    # without Windows' own closing of programs, so only our step can clear the way
    subprocess.run([str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOCLOSEAPPLICATIONS"], check=True)
    for p in copies:
        p.wait(5)
    print("installed over Claude's copies")
    before = installed_version()
    subprocess.Popen([str(APP), "--shows", str(show)],
                     env={**os.environ, "DMX_SUITE_UPDATE_URL": f"http://127.0.0.1:{srv.server_port}/latest"})
    old = wait("the app to open", lambda: call("/api/instance"))
    print("opened", old, "version", before)
    key = app_token_file().read_text(encoding="utf-8").split()[1]
    copies = claudes_copies(show)
    print(wait("the offer", lambda: call("/api/update").get("newer") and call("/api/state")["update"]))
    try:
        print(call("/api/update/install", {"save": True}, key))
    except urllib.error.HTTPError as e:
        raise SystemExit(f"refused: {e.read().decode()}") from e
    new = wait("the new version to open", lambda: (i := call("/api/instance"))["pid"] != old["pid"] and i)
    after = installed_version()
    for p in copies:
        p.wait(5)
    print("reopened", new, "version", after)
    if after != "99.0.0" or Path(new["show"]) != Path(old["show"]):
        raise SystemExit("it didn't come back as the new version on the same show file")
    print("updated itself")
    return 0


if __name__ == "__main__":
    sys.exit(main())
