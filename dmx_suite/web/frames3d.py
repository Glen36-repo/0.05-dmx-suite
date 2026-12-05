"""The 3D view's frame feed (v13 Part C): every universe exactly as the rule layer made it - the same bytes every
output driver gets (after MASTER, DRUM, the masters, curves, head limits, zones, safe park) - for the 3D windows.

Engine first: the engine's frame listener only copies the latest frame (bytes per universe) and sets an event; no
encoding and nothing else happens under the engine lock. Each `/api/frames3d` client thread waits on the event,
encodes its own copy and sends it on change, capped at its rate (10 / 20 / 40 a second, default 20). A frame where a
drum flash started skips the cap (rule 2 sends a hit at once, so the view shows it at once). A slow client just
misses frames: only the latest is kept, nothing queues. The listener is only attached while a stream is open.
"""

from __future__ import annotations

import threading
import time
from typing import Any

RATES = (10, 20, 40)


class Frames3D:
    def __init__(self, engine: Any) -> None:
        self.engine = engine
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._attach_lock = threading.Lock()
        self.frames: dict[int, bytes] = {}
        self.seq = 0
        self.urgent_seq = 0  # the last frame where a drum flash started
        self.at = 0.0
        self.clients = 0
        self._flashes: frozenset[str] = frozenset()
        self.commands: list[dict[str, Any]] = []  # v13 F: requests for an open window (snapshot_3d)
        self.cmd_seq = 0

    # ---------------------------------------------------------------- the engine side (under its lock: copy only)

    def on_frame(self, frames: dict[int, bytearray]) -> None:
        flashes = frozenset(getattr(self.engine, "flashes", {}) or {})
        copy = {u: bytes(f) for u, f in frames.items()}
        with self._cond:
            self.frames = copy
            self.seq += 1
            if flashes - self._flashes:
                self.urgent_seq = self.seq
            self._flashes = flashes
            self.at = time.time()
            self._cond.notify_all()

    # ---------------------------------------------------------------- clients

    # The engine calls on_frame holding engine.lock, then takes _cond: so the listener list is changed
    # through the engine (engine.lock) with _cond released. _attach_lock keeps attach / detach in order.
    def attach(self) -> None:
        with self._attach_lock:
            with self._cond:
                self.clients += 1
            self.engine.add_frame_listener(self.on_frame)

    def detach(self) -> None:
        with self._attach_lock:
            with self._cond:
                self.clients = max(0, self.clients - 1)
                last = not self.clients
                self._cond.notify_all()
            if last:
                self.engine.remove_frame_listener(self.on_frame)

    def wait(self, seen: int, timeout: float) -> tuple[int, int, dict[int, bytes], float]:
        """(seq, urgent seq, frames, time) once there's a frame newer than `seen`, or the latest after `timeout`."""
        with self._cond:
            if self.seq == seen:
                self._cond.wait(timeout)
            return self.seq, self.urgent_seq, self.frames, self.at

    def command(self, cmd: dict[str, Any]) -> int:
        """Queue a request for the open 3D windows (e.g. a snapshot); returns its id."""
        with self._cond:
            self.cmd_seq += 1
            self.commands = [*self.commands[-20:], {**cmd, "id": self.cmd_seq}]
            self._cond.notify_all()
            return self.cmd_seq

    def commands_after(self, n: int) -> list[dict[str, Any]]:
        with self._cond:
            return [c for c in self.commands if c["id"] > n]
