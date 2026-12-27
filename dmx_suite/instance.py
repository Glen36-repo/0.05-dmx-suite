"""One copy of the app per laptop (gig fixes 20/12/2026 G5).

At the 19/12 gig two copies of `0.05 DMX Suite.exe` started 6 s apart: the old guard (is the UI already answering on
its port?) ran before the first copy was serving, so both started engines and fought over COM3 (MAIN) and COM4 (Open
DMX). Now:

- `InstanceGuard`: a named mutex `Global\\0.05DMXSuite` on Windows (taken before anything else starts) and, on every
  platform, an engine lock file in the app data folder (`run/engine.lock`, JSON: pid, exe, shows, port, started). A
  lock whose PID is gone is stale: cleared (and said so in the start-up log).
- `port_holder`: who holds a serial port that won't open (another copy of this app, by its lock file, else a process
  name), so the alert can say "COM4 held by 0.05 DMX Suite.exe, PID 20664" and offer to close that copy.
- `port_kind_conflict`: an Open DMX / DMX Pro output can't use a 0.05 node's port (USB VID 303A) and a node output
  can't use an FTDI DMX interface's port (VID 0403) - at the gig the Open DMX ended up pointed at MAIN's COM3.

Windows calls (mutex, process names, kill) sit behind small functions the tests replace.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

MUTEX_NAME = "Global\\0.05DMXSuite"
APP_EXE = "0.05 DMX Suite.exe"
ALREADY_OPEN = "DMX Suite is already open"
NODE_VID = "303a"  # Espressif: the 0.05 nodes
FTDI_VID = "0403"  # USB DMX (Open) / DMX Pro interfaces
DMX_USB_DRIVERS = ("usb_dmx_open", "usb_dmx_pro", "enttec_open", "enttec_pro")
NODE_DRIVERS = ("node", "node_serial")


def lock_file() -> Path:
    from .paths import data_dir

    return data_dir() / "run" / "engine.lock"


def pid_alive(pid: int) -> bool:
    """True if a process with this id is running (Windows: OpenProcess; elsewhere: signal 0)."""
    if pid <= 0:
        return False
    if sys.platform == "win32":  # pragma: no cover - Windows only
        import ctypes

        k32 = getattr(ctypes, "windll").kernel32  # noqa: B009 - windll only exists on Windows
        h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k32.GetExitCodeProcess(h, ctypes.byref(code))
        k32.CloseHandle(h)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def process_name(pid: int) -> str:
    """The program a process runs ("0.05 DMX Suite.exe"), or "" if it can't be read."""
    if sys.platform == "win32":  # pragma: no cover - Windows only
        try:
            import ctypes
            from ctypes import wintypes

            k32 = getattr(ctypes, "windll").kernel32  # noqa: B009 - windll only exists on Windows
            h = k32.OpenProcess(0x1000, False, pid)
            if not h:
                return ""
            buf = ctypes.create_unicode_buffer(1024)
            n = wintypes.DWORD(1024)
            ok = k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n))
            k32.CloseHandle(h)
            return Path(buf.value).name if ok else ""
        except Exception:  # noqa: BLE001
            return ""
    try:
        return Path(os.readlink(f"/proc/{pid}/exe")).name
    except OSError:
        try:
            return Path(f"/proc/{pid}/comm").read_text(encoding="utf-8").strip()
        except OSError:
            return ""


def _kill(pid: int) -> None:
    if sys.platform == "win32":  # pragma: no cover - Windows only
        import ctypes

        k32 = getattr(ctypes, "windll").kernel32  # noqa: B009 - windll only exists on Windows
        h = k32.OpenProcess(0x0001, False, pid)  # PROCESS_TERMINATE
        if not h:
            raise OSError(f"couldn't open process {pid}")
        try:
            if not k32.TerminateProcess(h, 1):
                raise OSError(f"couldn't stop process {pid}")
        finally:
            k32.CloseHandle(h)
        return
    import signal

    os.kill(pid, signal.SIGTERM)


def is_app_process(name: str, exe: Any) -> bool:
    """Audit H2: can the live process called `name` be the copy that wrote a lock naming `exe`? Windows hands a dead
    copy's PID to other programs, so a lock left by a crash or a power cut can name a live process that isn't this
    app. "" (the name can't be read) = can't tell: True, so a running copy's lock is never cleared on a guess."""
    n, e = (name or "").strip().lower(), str(exe or "").strip().lower()
    if not n:
        return True
    if e and e != "python":  # the installed app: its own exe
        return n == e
    return n == APP_EXE.lower() or n.startswith(("python", "dmx-suite"))  # run from source


def _names(alive: Callable[[int], bool], name: Callable[[int], str] | None) -> Callable[[int], str]:
    if name is not None:
        return name
    # the real check goes with the real PIDs: a caller (a test) that fakes `alive` fakes the PIDs too
    return (lambda pid: process_name(pid)) if alive is pid_alive else (lambda pid: "")


class _Mutex:
    """The Windows named mutex. `take()` is True when this process created it (no other copy holds it)."""

    sure = sys.platform == "win32"  # audit H2: only there does a free mutex prove no other copy is running

    def __init__(self, name: str = MUTEX_NAME) -> None:
        self.name = name
        self.handle: Any = None

    def take(self) -> bool:
        if sys.platform != "win32":
            return True  # the lock file does the work elsewhere
        import ctypes  # pragma: no cover - Windows only

        k32 = getattr(ctypes, "windll").kernel32  # noqa: B009 - windll only exists on Windows
        self.handle = k32.CreateMutexW(None, False, self.name)
        return bool(self.handle) and k32.GetLastError() != 183  # ERROR_ALREADY_EXISTS

    def release(self) -> None:
        if self.handle is not None and sys.platform == "win32":  # pragma: no cover - Windows only
            import ctypes

            getattr(ctypes, "windll").kernel32.CloseHandle(self.handle)  # noqa: B009
        self.handle = None


class InstanceGuard:
    """Taken by the desktop app and `dmx-suite run` before an engine starts. `acquire()` -> True when this is the only
    copy; otherwise `holder` names the copy that is running ({pid, exe, shows, port, started})."""

    def __init__(self, path: Path | None = None, mutex: Any = None, alive: Callable[[int], bool] = pid_alive,
                 pid: int | None = None, name: Callable[[int], str] | None = None) -> None:
        self.path = path or lock_file()
        self.mutex = mutex if mutex is not None else _Mutex()
        self.alive = alive
        self.name = _names(alive, name)
        self.pid = os.getpid() if pid is None else pid
        self.holder: dict[str, Any] | None = None
        self.state = "not taken"  # for the start-up log: taken | stale lock from PID n cleared | held by PID n
        self.taken = False

    def read(self) -> dict[str, Any] | None:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else None
        except (OSError, ValueError):
            return None

    def acquire(self, shows: Any = None, port: int | None = None) -> bool:
        mutex_free = self.mutex.take()
        cur = self.read()
        if cur is not None and int(cur.get("pid") or 0) != self.pid:
            pid = int(cur.get("pid") or 0)
            reused = ""
            if self.alive(pid):
                reused = self._not_a_copy(cur, pid, mutex_free)
                if not reused:
                    self.holder = cur
                    self.state = f"held by PID {cur.get('pid')}"
                    self.mutex.release()
                    return False
            self.state = f"stale lock from PID {cur.get('pid')} cleared" + (f" ({reused})" if reused else "")
            log.info("instance: %s", self.state)
        elif not mutex_free:  # the mutex says another copy is starting, though it hasn't written its lock yet
            self.holder = {"pid": None, "shows": None, "port": port}
            self.state = "held (another copy is starting)"
            self.mutex.release()
            return False
        else:
            self.state = "taken"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        exe = Path(sys.executable).name if getattr(sys, "frozen", False) else "python"
        self.path.write_text(json.dumps({"pid": self.pid, "exe": exe, "shows": str(shows) if shows else None,
                                         "port": port, "started": time.time()}), encoding="utf-8")
        self.taken = True
        return True

    def _not_a_copy(self, cur: dict[str, Any], pid: int, mutex_free: bool) -> str:
        """Audit H2: why the live process `pid` isn't the copy that wrote the lock ("" = it is, or it can't be told)."""
        name = self.name(pid)
        if name:
            return "" if is_app_process(name, cur.get("exe")) else f"that PID is now {name}"
        if getattr(self.mutex, "sure", False) and mutex_free:  # Windows: this copy made the mutex, so no other copy runs
            return "that PID is another program now"
        return ""

    def release(self) -> None:
        if self.taken:
            cur = self.read()
            if cur is not None and int(cur.get("pid") or 0) == self.pid:
                try:
                    self.path.unlink()
                except OSError:
                    pass
            self.taken = False
        self.mutex.release()


def other_copy(path: Path | None = None, alive: Callable[[int], bool] = pid_alive,
               name: Callable[[int], str] | None = None) -> dict[str, Any] | None:
    """The other running copy of this app (its engine lock), or None. Audit H2: a lock whose PID now belongs to
    another program isn't a copy (so it is never offered for closing either)."""
    g = InstanceGuard(path, mutex=_NoMutex(), alive=alive, name=name)
    cur = g.read()
    pid = int((cur or {}).get("pid") or 0)
    if cur is None or pid == os.getpid() or not alive(pid) or not is_app_process(g.name(pid), cur.get("exe")):
        return None
    return cur


class _NoMutex:
    def take(self) -> bool:
        return True

    def release(self) -> None:
        pass


BUSY = ("access is denied", "permission", "busy", "in use", "errno 13", "errno 16", "resource temporarily")


def port_busy(err: str) -> bool:
    e = (err or "").lower()
    return any(w in e for w in BUSY)


def port_holder(err: str, path: Path | None = None, alive: Callable[[int], bool] = pid_alive,
                name: Callable[[int], str] | None = None) -> dict[str, Any] | None:
    """Who holds a port that won't open with `err`: another copy of this app ({pid, exe, ours: True}) by its engine
    lock, or None when it isn't one of ours (ftdi.check_interface names Daslight / QLC+ / FreeStyler)."""
    if not port_busy(err):
        return None
    other = other_copy(path, alive)
    if other is None or not other.get("pid"):
        return None
    pid = int(other["pid"])
    return {"pid": pid, "exe": (name or process_name)(pid) or other.get("exe") or APP_EXE, "ours": True}


def held_message(port: str, holder: dict[str, Any]) -> str:
    return f"{port} held by {holder['exe']}, PID {holder['pid']}"


def kill_other(pid: int, path: Path | None = None, alive: Callable[[int], bool] = pid_alive,
               kill: Callable[[int], None] = _kill) -> None:
    """Close the other copy (after the person confirmed): only a PID that is the other copy's engine lock."""
    other = other_copy(path, alive)
    if other is None or int(other.get("pid") or 0) != int(pid):
        raise ValueError(f"PID {pid} isn't another copy of 0.05 DMX Suite: not closed")
    log.warning("instance: closing the other copy, PID %s (asked from the alert)", pid)
    kill(int(pid))


def _vid(dev: dict[str, Any] | None) -> str:
    vp = str((dev or {}).get("vid_pid") or (dev or {}).get("usb") or "")
    return vp.split(":")[0].lower() if vp else ""


def port_kind_conflict(driver: str, port: str, devices: list[dict[str, Any]]) -> str | None:
    """G5 output guard: why an output can't use `port` (None = fine). `devices` = the device registry's list."""
    if not port or str(port).lower() == "sim":
        return None
    dev = next((d for d in devices if str(d.get("port") or "").lower() == str(port).lower()), None)
    vid = _vid(dev)
    if driver in DMX_USB_DRIVERS and vid == NODE_VID:
        return f"{port} is a 0.05 node (MAIN), not a USB DMX interface: pick the Open DMX's own port"
    if driver in NODE_DRIVERS and vid == FTDI_VID:
        return f"{port} is a USB DMX interface (FTDI), not a 0.05 node: pick the node's own port"
    return None
