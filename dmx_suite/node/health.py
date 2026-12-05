"""Node health tracking from heartbeats. States per docs/PROTOCOL.md §2."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from enum import Enum

from .protocol import Heartbeat, mac_str


class State(str, Enum):
    ONLINE = "online"
    WEAK = "weak"
    LATE = "late"  # v23: 3 heartbeats missed; amber, still counted as connected, no alert
    OFFLINE = "offline"


@dataclass
class Thresholds:
    late_after_s: float = 3.5  # 3 missed 1 s heartbeats: late (amber)
    offline_after_s: float = 5.5  # v23: 5 missed: offline (a busy radio loses a few beats; 3 flapped receivers)
    weak_rssi_dbm: int = -80
    weak_loss_pct: int = 10


@dataclass
class NodeRecord:
    mac: str
    expected: bool = False
    expected_name: str = ""
    heartbeat: Heartbeat | None = None
    last_seen: float | None = None  # monotonic seconds
    state: State = State.OFFLINE

    @property
    def name(self) -> str:
        if self.heartbeat and self.heartbeat.name:
            return self.heartbeat.name
        return self.expected_name


@dataclass
class HealthEvent:
    time: float  # wall clock (time.time())
    mac: str
    name: str
    old: State | None
    new: State


class HealthTracker:
    """Keeps one record per node MAC; call `update()` on each heartbeat and `tick()` regularly."""

    def __init__(
        self,
        thresholds: Thresholds | None = None,
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], float] = time.time,
    ) -> None:
        self.t = thresholds or Thresholds()
        self._clock = clock
        self._wall = wall_clock
        self.nodes: dict[str, NodeRecord] = {}
        self.log: list[HealthEvent] = []
        self.listeners: list[Callable[[HealthEvent], None]] = []
        self._seen: set[str] = set()  # macs with a logged first state
        # heartbeats arrive on the node reader thread; the UI, CLI and app read from others
        self._lock = threading.RLock()

    def records(self) -> list[NodeRecord]:
        """A copy of the node list, safe to loop over while heartbeats keep arriving."""
        with self._lock:
            return list(self.nodes.values())

    def forget(self, mac: str) -> None:
        """v19 Forget: drop a board's record (and so its offline alert); heard again, it comes back."""
        with self._lock:
            self.nodes.pop(mac.upper(), None)
            self._seen.discard(mac.upper())

    # rig config lists the expected nodes: missing ones show offline straight away
    def expect(self, nodes: Iterable[tuple[str, str]]) -> None:
        with self._lock:
            self._expect(nodes)

    def _expect(self, nodes: Iterable[tuple[str, str]]) -> None:
        for mac, name in nodes:
            rec = self.nodes.setdefault(mac.upper(), NodeRecord(mac.upper()))
            rec.expected = True
            rec.expected_name = name

    def update(self, hb: Heartbeat) -> NodeRecord:
        with self._lock:
            mac = mac_str(hb.mac)
            rec = self.nodes.setdefault(mac, NodeRecord(mac))
            rec.heartbeat = hb
            rec.last_seen = self._clock()
            self._set(rec, self._classify(rec))
            return rec

    def tick(self) -> None:
        with self._lock:
            for rec in list(self.nodes.values()):
                self._set(rec, self._classify(rec))

    def _classify(self, rec: NodeRecord) -> State:
        if rec.last_seen is None:
            return State.OFFLINE
        age = self._clock() - rec.last_seen
        if age > self.t.offline_after_s:
            return State.OFFLINE
        if age > self.t.late_after_s:
            return State.LATE  # before WEAK: how long it's been quiet is the newer news
        hb = rec.heartbeat
        assert hb is not None  # v19: an unnamed board is just online (its name defaults to its MAC end)
        if (hb.rssi is not None and hb.rssi < self.t.weak_rssi_dbm) or (
            hb.loss_pct is not None and hb.loss_pct > self.t.weak_loss_pct
        ):
            return State.WEAK
        return State.ONLINE

    def _set(self, rec: NodeRecord, state: State) -> None:
        first = rec.mac not in self._seen
        if state == rec.state and not first:
            return
        ev = HealthEvent(self._wall(), rec.mac, rec.name, None if first else rec.state, state)
        rec.state = state
        self._seen.add(rec.mac)
        self.log.append(ev)
        del self.log[:-1000]  # keep the last thousand changes (the app writes them to the gig log)
        for fn in self.listeners:
            fn(ev)

    def alerts(self) -> list[NodeRecord]:
        """Nodes needing attention: expected but offline, or weak. Late isn't one (v23: it only turns amber)."""
        return [
            r
            for r in self.records()
            if (r.state == State.OFFLINE and (r.expected or r.heartbeat)) or r.state == State.WEAK
        ]
