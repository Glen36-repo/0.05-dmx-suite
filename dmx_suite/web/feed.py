"""The live feed behind every open screen (server-sent events).

One thread takes a snapshot of the engine 10 times a second and turns it into JSON once, however
many screens are open; screens are only sent a new state when it has changed. A screen with nothing
new still gets a small heartbeat every few seconds, so it can tell a quiet show from a dead link.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any

log = logging.getLogger(__name__)

TICK_S = 0.1
HEARTBEAT_S = 5.0
POKE_S = 1 / 30  # v16: at most ~30 early wakes a second for new MIDI lines (coalesced)


class LiveFeed:
    def __init__(self, snapshot: Any, tick_s: float = TICK_S) -> None:
        self.snapshot = snapshot
        self.tick_s = tick_s
        self.version = 0
        self.payload = ""  # the latest state as JSON
        self.cond = threading.Condition()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.builds = 0  # snapshots taken (tests)
        # v16: new MIDI lines wake the streams early (the MIDI page's tiles light within ~35 ms), rate-capped and
        # coalesced; the MIDI thread only sets an event, so it never waits on the feed
        self.pokes = 0
        self._poke = threading.Event()
        self._poker: threading.Thread | None = None

    def start(self) -> None:
        self._stop.clear()
        self.build()
        self._thread = threading.Thread(target=self._run, name="live-feed", daemon=True)
        self._thread.start()
        self._poker = threading.Thread(target=self._poke_run, name="live-feed-poke", daemon=True)
        self._poker.start()

    def stop(self) -> None:
        self._stop.set()
        self._poke.set()
        with self.cond:
            self.cond.notify_all()

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    def build(self) -> None:
        try:
            payload = json.dumps(self.snapshot(), default=str)
        except Exception:  # never let a snapshot bug stop every screen
            log.exception("live feed snapshot failed")
            return
        self.builds += 1
        with self.cond:
            if payload != self.payload:
                self.payload = payload
                self.version += 1
                self.cond.notify_all()

    def _run(self) -> None:
        while not self._stop.wait(self.tick_s):
            self.build()

    def request_poke(self, *_: Any) -> None:
        """New MIDI lines to send: wake the streams soon. Never blocks (a monitor listener on the MIDI thread)."""
        self._poke.set()

    def _poke_run(self) -> None:
        while not self._stop.is_set():
            self._poke.wait()
            if self._stop.is_set():
                return
            self._poke.clear()
            with self.cond:
                self.pokes += 1
                self.cond.notify_all()
            self._stop.wait(POKE_S)  # the cap: everything that arrives meanwhile goes out with the next wake

    def wait(self, seen: int, timeout: float) -> tuple[int, str]:
        """The latest (version, state JSON), waiting up to `timeout` for one newer than `seen`."""
        end = time.monotonic() + timeout
        with self.cond:
            pokes = self.pokes
            while self.version == seen and self.pokes == pokes and not self._stop.is_set():
                left = end - time.monotonic()
                if left <= 0:
                    break
                self.cond.wait(left)
            return self.version, self.payload
