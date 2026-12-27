"""Updates: asks the release page which version is newest, and installs it when the user presses Update.

The installed app looks shortly after it opens, then every four hours; no internet is not an error. Nothing is downloaded
until the user presses Update, and it's refused while lights are live (`App.update_blocked`), before and after the download.
The installer's SHA-256 has to match the one GitHub gives. Nothing is sent but the request itself (no telemetry).
The address can be changed with DMX_SUITE_UPDATE_URL (a GitHub "latest release" API address).

Hand-over (Windows): `run_installer` starts the installer silently with /UPDATE=1. Once the user has said Yes to
Windows it makes the mutex STARTED_MUTEX (installer/dmx-suite.iss), waits for this app to close, installs, and opens
the app again on the same show file. If the user says No, nothing has changed and this app stays open.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import __version__

RELEASES_URL = "https://api.github.com/repos/Glen36-repo/0.05-dmx-suite/releases/latest"
URL_ENV = "DMX_SUITE_UPDATE_URL"
AGENT = "0.05-DMX-Suite-update-check"
ASSET = re.compile(r"0\.05-DMX-Suite-Setup-[\d.]+\.exe")
STARTED_MUTEX = "0.05DMXSuiteUpdate"
CHECK_AFTER_S = 15.0  # let the show start first
CHECK_EVERY_S = 4 * 3600.0  # the app can stay open for days

log = logging.getLogger(__name__)


def parse_version(v: str) -> tuple[int, ...]:
    """'v1.2.3' / '1.2.3-beta' -> (1, 2, 3)."""
    m = re.match(r"v?(\d+(?:\.\d+)*)", v.strip())
    if not m:
        raise ValueError(f"not a version: {v!r}")
    return tuple(int(x) for x in m.group(1).split("."))


def check(current: str = __version__, url: str | None = None, timeout: float = 5.0) -> dict[str, Any]:
    url = url or os.environ.get(URL_ENV) or RELEASES_URL
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json",
                                               "User-Agent": AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
        latest = str(data["tag_name"])
        newer = parse_version(latest) > parse_version(current)
    except (urllib.error.URLError, OSError, ValueError, KeyError, TypeError) as e:
        return {"ok": False, "current": current, "message": f"couldn't check for updates ({e})"}
    page = data.get("html_url") or ""
    files = [{k: a.get(k) for k in ("name", "size", "digest", "browser_download_url")} for a in data.get("assets") or []
             if ASSET.fullmatch(str(a.get("name")))]
    msg = f"{latest} is available (you have {current})" if newer else f"up to date ({current})"
    return {"ok": True, "current": current, "latest": latest, "newer": newer, "url": page, "message": msg,
            "file": files[0] if files else None}


def download(file: dict[str, Any], folder: Path) -> Path:
    """Fetch the installer into `folder` (emptied first). ValueError if it isn't exactly the file GitHub lists."""
    kind, _, want = str(file.get("digest") or "").partition(":")
    if kind != "sha256" or not want:
        raise ValueError("the release has no checksum")
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.iterdir():
        old.unlink()
    part = folder / "download.part"
    got = hashlib.sha256()
    req = urllib.request.Request(str(file["browser_download_url"]), headers={"User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=30) as r, open(part, "wb") as f:
        while chunk := r.read(1 << 18):
            got.update(chunk)
            f.write(chunk)
    if got.hexdigest() != want.lower():
        part.unlink()
        raise ValueError("the download was damaged")
    return part.rename(folder / str(file["name"]))


def _installer_started() -> bool:  # pragma: no cover - Windows only
    import ctypes

    k32 = getattr(ctypes, "WinDLL")("kernel32", use_last_error=True)  # noqa: B009 - only exists on Windows
    k32.OpenMutexW.restype = ctypes.c_void_p
    h = k32.OpenMutexW(0x00100000, False, STARTED_MUTEX)  # SYNCHRONIZE
    if h:
        k32.CloseHandle(ctypes.c_void_p(h))
        return True
    return getattr(ctypes, "get_last_error")() != 2  # noqa: B009 - not "not found": it's there, but it's an administrator's


def run_installer(setup: Path, show: str, wait_s: float = 150.0, started: Callable[[], bool] = _installer_started) -> bool:
    """Start the installer and wait for the user's Yes to Windows. True once it's running: this app has to close now."""
    p = subprocess.Popen([str(setup), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/FORCECLOSEAPPLICATIONS",
                          "/NORESTARTAPPLICATIONS", "/UPDATE=1", f"/SHOW={show}"])
    end = time.monotonic() + wait_s
    while p.poll() is None:
        if started():
            return True
        if time.monotonic() > end:
            p.kill()
            break
        time.sleep(0.25)
    return False


class Updater:
    """What the screen shows about updates, and the one install at a time."""

    def __init__(self, blocked: Callable[[], str | None]) -> None:
        self.blocked = blocked  # why it can't install now, or None
        self.install_hook: Callable[[Path], bool] | None = None  # set by the window: runs the installer, then closes the app
        self.found: dict[str, Any] | None = None
        self.state = "idle"  # idle | downloading | installing
        self.error = ""
        self._lock = threading.Lock()

    def check(self) -> dict[str, Any]:
        r = check()
        if r["ok"]:
            self.found = r if r["newer"] and r["file"] else None
        return r

    def check_later(self, after_s: float = CHECK_AFTER_S, every_s: float = CHECK_EVERY_S) -> None:
        def go() -> None:
            time.sleep(after_s)
            while True:
                if self.state == "idle":
                    log.info("update check: %s", self.check()["message"])
                time.sleep(every_s)

        threading.Thread(target=go, name="update-check", daemon=True).start()

    def view(self) -> dict[str, Any] | None:
        if self.found is None:
            return None
        return {"latest": self.found["latest"].lstrip("v"), "state": self.state, "error": self.error,
                "can_install": self.install_hook is not None}

    def install(self, before: Callable[[], Any] = lambda: None) -> None:
        """Download, check and hand over, in the background. `before` runs just before the installer (saves the show)."""
        found, hook = self.found, self.install_hook
        if found is None or hook is None:
            raise ValueError("no update to install here")
        why = self.blocked()
        if why:
            raise ValueError(why)
        with self._lock:
            if self.state != "idle":
                raise ValueError("already updating")
            self.state, self.error = "downloading", ""

        def go() -> None:
            from .paths import data_dir

            try:
                setup = download(found["file"], data_dir() / "updates")
                late = self.blocked()  # the show may have started meanwhile
                if late:
                    raise ValueError(late)
                before()
                self.state = "installing"
                if not hook(setup):
                    raise ValueError("Windows wasn't given the OK, so nothing was changed")
            except Exception as e:  # noqa: BLE001 - whatever went wrong, the app carries on and says so
                log.warning("update failed: %s", e)
                self.error = f"Not updated: {e}"
                self.state = "idle"

        threading.Thread(target=go, name="update", daemon=True).start()
