"""Laptop side of the node link: send frames, read status/heartbeats, track health."""

from __future__ import annotations

import itertools
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from . import protocol as p
from .health import HealthTracker

log = logging.getLogger(__name__)


class Transport(Protocol):
    def write(self, data: bytes) -> None: ...
    def read(self) -> bytes:
        """Return whatever bytes are available (may be empty). Must not block long."""
        ...
    def close(self) -> None: ...


class SerialTransport:
    """USB CDC serial port (pyserial)."""

    def __init__(self, port: str, timeout: float = 0.01) -> None:
        import serial  # imported here so sim/tests run without pyserial

        # v21: DTR / RTS held low before the port opens. pyserial raises both on open by default, and an ESP32-S3's
        # USB serial reads that toggle as "reset" (a MIDI node or receiver probed on USB rebooted every time).
        s = serial.Serial(baudrate=115200, timeout=timeout, write_timeout=0.5)
        s.port = port
        s.dtr = False
        s.rts = False
        s.open()
        self._s = s

    def write(self, data: bytes) -> None:
        self._s.write(data)

    def read(self) -> bytes:
        n = self._s.in_waiting
        return self._s.read(n or 1)

    def close(self) -> None:
        self._s.close()

    def reset(self) -> None:
        """G3: restart the board the way esptool's hard reset does on an ESP32-S3's USB serial: DTR low (a normal
        boot, not download mode) and a pulse on RTS (EN low)."""
        s = self._s
        s.dtr = False
        s.rts = True
        time.sleep(0.1)
        s.rts = False


class ReconnectingSerial:
    """The node's USB port, surviving an unplug: writes are dropped and reads return nothing while
    it's gone, and it's reopened every couple of seconds (Windows keeps the COM number for a device)."""

    REOPEN_S = 2.0

    def __init__(self, port: str, opener: Callable[[str], Transport] | None = None) -> None:
        self.port = port
        self._opener = opener or SerialTransport
        self._t: Transport | None = None
        self._last_try = -1e9
        self.opened_at: float | None = None  # #106: when the port was last opened (the handshake clock starts)
        self.reopens = 0  # #106: handshake retries (a port reopened because the node didn't answer)
        self.connected_once = False
        self.errors = 0
        self.last_error = ""
        self.resets = 0  # G3: DTR / RTS resets sent
        self.present: Callable[[str], bool] | None = None  # G3: is the port in Windows' USB list now (the app sets it)
        self._open_fail_logged = False
        self._lock = threading.Lock()
        self._ensure()

    @property
    def gone(self) -> bool:
        """G3: closed and not in the USB device list (Windows removed it: only a replug brings it back)."""
        if self._t is not None or self.present is None:
            return False
        try:
            return not self.present(self.port)
        except Exception:  # noqa: BLE001 - the registry is a nicety here
            return False

    @property
    def is_open(self) -> bool:
        return self._t is not None

    def _ensure(self) -> Transport | None:
        if self._t is not None:
            return self._t
        now = time.monotonic()
        if now - self._last_try < self.REOPEN_S:
            return None
        self._last_try = now
        try:
            self._t = self._opener(self.port)
            self.opened_at = time.monotonic()
            if self._open_fail_logged or self.errors:
                log.info("%s open again", self.port)  # G3: when the port came back
            self.connected_once = True
            self._open_fail_logged = False
        except Exception as e:
            self.last_error = str(e) or type(e).__name__
            if not self._open_fail_logged:  # G3: once per outage, not every 2 s
                self._open_fail_logged = True
                log.warning("%s can't be opened: %s", self.port, self.last_error)
        return self._t

    def _fail(self, e: Exception) -> None:
        self.errors += 1
        self.last_error = str(e) or type(e).__name__
        log.warning("%s lost: %s", self.port, self.last_error)  # G3: the time of each drop
        try:
            if self._t is not None:
                self._t.close()
        except Exception:
            pass
        self._t = None

    def write(self, data: bytes) -> None:
        with self._lock:
            t = self._ensure()
            if t is None:
                return
            try:
                t.write(data)
            except Exception as e:
                self._fail(e)

    def read(self) -> bytes:
        with self._lock:
            t = self._ensure()
        if t is None:
            time.sleep(0.05)
            return b""
        try:
            return t.read()
        except Exception as e:
            with self._lock:
                self._fail(e)
            return b""

    def reopen(self) -> None:
        """#106: close and open the port again now, as an unplug / replug would (the node didn't answer)."""
        with self._lock:
            if self._t is not None:
                try:
                    self._t.close()
                except Exception:
                    pass
                self._t = None
            self._last_try = -1e9
            self.reopens += 1
            self._ensure()

    def reset(self) -> bool:
        """G3: reset the board on the open port (DTR / RTS). False when the port is closed or can't."""
        with self._lock:
            t = self._t
            if t is None or not hasattr(t, "reset"):
                return False
            try:
                t.reset()
            except Exception as e:  # noqa: BLE001 - a dead port: the reopen loop carries on
                log.warning("%s: reset (DTR / RTS) failed: %s", self.port, e)
                return False
            self.resets += 1
            log.warning("%s: no reply from the node after 2 reopens: reset it (DTR / RTS)", self.port)
            return True

    def close(self) -> None:
        with self._lock:
            if self._t is not None:
                try:
                    self._t.close()
                except Exception:  # noqa: BLE001 - G3: an unplugged port may not close cleanly
                    pass
                self._t = None


HANDSHAKE_S = 3.0  # #106: how long a node gets to answer after its port opens (the Atom may reboot on open)
HANDSHAKE_MAX_S = 24.0  # the wait doubles after each retry, up to this
ASK_S = 0.5  # while waiting, ask for its status this often
RESET_AFTER = 2  # G3: reopens before a DTR / RTS reset; still nothing after it -> "unplug and replug it"


@dataclass
class LinkStats:
    frames_sent: int = 0
    crc_errors_rx: int = 0
    decode_errors: int = 0
    last_status: p.Status | None = None
    last_status_at: float | None = None


class NodeLink:
    """Owns a transport. Call `poll()` regularly, or `start()` for a reader thread."""

    def __init__(self, transport: Transport, health: HealthTracker | None = None) -> None:
        self.t = transport
        self.parser = p.Parser()
        self.health = health or HealthTracker()
        self.stats = LinkStats()
        self._tokens = itertools.count(1)
        self._req_ids = itertools.cycle(range(1, 256))
        self._poll_lock = threading.Lock()  # the simulated node can be polled from two threads
        self.node_fw: tuple[int, int, int] | None = None  # the node's firmware, from its heartbeat
        self.node_mac: str | None = None  # v19: the node's own MAC (from its DMX_TX heartbeat): how it's known
        self.on_node_announce: list[Callable[[p.Heartbeat], None]] = []  # node (re)connected
        self._pongs: dict[int, float] = {}
        self._acks: list[p.Ack] = []
        self._cv = threading.Condition()
        self._wlock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.on_message: list[Callable[[p.Message], None]] = []
        self.last_rx: float | None = None  # #106: when anything was last heard from the node
        self.handshake_tries = 0  # #106: reopens since the node last answered
        self._asked_at = -1e9
        self.reset_at: float | None = None  # G3: the DTR / RTS reset sent since the node last answered
        self.replug = False  # G3: reset and still nothing: only unplugging it will do
        self._err_logged = -1e9

    # ------------------------------------------------------------------ send

    def _send(self, data: bytes) -> None:
        with self._wlock:
            self.t.write(data)

    def send_frame(self, channels: bytes | bytearray, universe: int = 0) -> None:
        self._send(p.dmx_frame(channels, universe))
        self.stats.frames_sent += 1

    def send_midi(self, data: bytes) -> None:
        """v1.2: whole MIDI messages to the MIDI nodes' DIN OUT (1..MIDI_MAX bytes each call)."""
        for i in range(0, len(data), p.MIDI_MAX):  # callers send one message; long data splits on message bounds
            self._send(p.midi_send_msg(data[i:i + p.MIDI_MAX]))

    def blackout(self, universe: int = p.UNIVERSE_ALL) -> None:
        self._send(p.blackout(universe))

    def request_status(self) -> None:
        self._send(p.status_req())

    def ping(self, timeout: float = 1.0) -> float | None:
        """Round-trip time in seconds, or None on timeout."""
        token = next(self._tokens) & 0xFFFFFFFF
        t0 = time.perf_counter()
        self._send(p.ping(token))
        if not self._wait(lambda: token in self._pongs, timeout):
            return None
        return self._pongs.pop(token) - t0

    @property
    def v11(self) -> bool:
        """The node speaks protocol v1.1 (firmware 0.2): request ids, per-universe fallbacks, channel."""
        return p.supports_v11(self.node_fw)

    def set_fallback(self, look: p.FallbackLook, universe: int | None = None, timeout: float = 1.0) -> p.AckCode | None:
        """Store a fallback look: for one universe (firmware 0.2), else the node's own universe."""
        if universe is not None and self.v11:
            return self._request(p.MsgType.SET_FALLBACK_UNIVERSE, lambda r: p.set_fallback_universe(universe, look, r), timeout)
        return self._request(p.MsgType.SET_FALLBACK, lambda r: p.set_fallback(look, r), timeout)

    def set_lost(self, frame: bytes, universe: int, timeout: float = 1.0) -> p.AckCode | None:
        """What this universe's receivers show once they've lost the node for a minute (firmware 0.5)."""
        if self.node_fw is None or tuple(self.node_fw) < p.LOST_FW:
            return p.AckCode.UNKNOWN_TYPE
        return self._request(p.MsgType.SET_LOST_UNIVERSE, lambda r: p.set_lost_universe(universe, frame, r), timeout)

    def set_channel(self, channel: int, timeout: float = 1.0) -> p.AckCode | None:
        if not self.v11:
            return p.AckCode.UNKNOWN_TYPE  # firmware 0.1 has a fixed channel
        return self._request(p.MsgType.SET_CHANNEL, lambda r: p.set_channel(channel, r), timeout)

    def assign(self, mac: bytes, universe: int, name: str, timeout: float = 1.0) -> p.AckCode | None:
        return self._request(p.MsgType.ASSIGN, lambda r: p.assign(mac, universe, name, r), timeout)

    def assign_confirmed(self, mac: bytes, universe: int, name: str, timeout: float = 1.0,
                         confirm_s: float = 4.0) -> tuple[p.AckCode | None, bool]:
        """ASSIGN, then wait for that node's own heartbeat to show the new name and universe (the
        radio link to a receiver is one-way, so its heartbeat is the only proof it took it)."""
        since = time.monotonic()
        code = self.assign(mac, universe, name, timeout)
        if code != p.AckCode.OK:
            return code, False
        want_uni = None if universe == p.UNIVERSE_NONE else universe
        key = p.mac_str(mac)

        def took() -> bool:
            rec = self.health.nodes.get(key)
            hb = rec.heartbeat if rec else None
            return (rec is not None and hb is not None and rec.last_seen is not None and rec.last_seen >= since
                    and hb.name == name and (hb.universe == want_uni or hb.node_type == p.NodeType.DMX_TX))

        return code, self._wait(took, confirm_s)

    def identify(self, mac: bytes, seconds: int = 5, timeout: float = 1.0) -> p.AckCode | None:
        return self._request(p.MsgType.IDENTIFY, lambda r: p.identify(mac, seconds, r), timeout)

    def _request(self, msg_type: int, build: Callable[[int | None], bytes], timeout: float) -> p.AckCode | None:
        """Send a request that gets an ACK. To firmware 0.2 it carries a request id, so an ACK for an
        earlier request of the same type (one that timed out) can't be taken for this one's."""
        req = next(self._req_ids) if self.v11 else None
        with self._cv:
            self._acks = [a for a in self._acks if a.acked_type != msg_type]
        self._send(build(req))
        found: list[p.Ack] = []

        def got() -> bool:
            for a in self._acks:
                if a.acked_type == msg_type and (req is None or a.req is None or a.req == req):
                    found.append(a)
                    self._acks.remove(a)
                    return True
            return False

        return found[0].code if self._wait(got, timeout) else None

    def _wait(self, pred: Callable[[], bool], timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        if self._thread is None:  # no reader thread: poll inline
            while True:
                self.poll()
                with self._cv:
                    if pred():
                        return True
                if time.monotonic() >= deadline:
                    return False
                time.sleep(0.001)
        with self._cv:
            return self._cv.wait_for(pred, timeout=max(0.0, deadline - time.monotonic()))

    # ------------------------------------------------------------------ receive

    def poll(self) -> list[p.Message]:
        with self._poll_lock:
            return self._poll()

    def _poll(self) -> list[p.Message]:
        data = self.t.read()
        msgs: list[p.Message] = []
        if not data:
            self.health.tick()
            return msgs
        for pkt in self.parser.feed(data):
            try:
                msgs.append(p.decode(pkt))
            except ValueError:  # ProtocolError, and a value no enum has (audit L2: an unknown mode byte in a Status)
                self.stats.decode_errors += 1
        if msgs:
            self.last_rx = time.monotonic()
            self.handshake_tries = 0
            if self.replug or self.reset_at is not None:
                log.info("node answered again%s", " after a reset" if self.reset_at is not None else "")
            self.reset_at, self.replug = None, False
        self.stats.crc_errors_rx = self.parser.crc_errors
        now = time.perf_counter()
        with self._cv:
            for m in msgs:
                if isinstance(m, p.Pong):
                    self._pongs[m.token] = now
                elif isinstance(m, p.Ack):
                    self._acks.append(m)
                elif isinstance(m, p.Status):
                    self.stats.last_status = m
                    self.stats.last_status_at = time.monotonic()
                elif isinstance(m, p.Heartbeat):
                    self.health.update(m)
                    if m.node_type == p.NodeType.DMX_TX:
                        self.node_fw = m.fw
                        self.node_mac = m.mac_str
                elif isinstance(m, p.Announce):
                    self.health.update(m.heartbeat)
                    if m.heartbeat.node_type == p.NodeType.DMX_TX:
                        self.node_fw = m.heartbeat.fw
                        self.node_mac = m.heartbeat.mac_str
            self._cv.notify_all()
        self.health.tick()
        for m in msgs:
            for fn in list(self.on_message):
                self._tell(fn, m)
            if isinstance(m, p.Announce) and m.heartbeat.node_type == p.NodeType.DMX_TX:
                for hook in list(self.on_node_announce):  # node plugged in or restarted
                    self._tell(hook, m.heartbeat)
        return msgs

    def _tell(self, fn: Callable[[Any], Any], arg: Any) -> None:
        """Audit L2: one listener that raises must not lose the rest of this batch (the other listeners, the messages
        after it: MIDI from the nodes comes this way) or reach the reader's loop."""
        try:
            fn(arg)
        except Exception:  # noqa: BLE001
            now = time.monotonic()
            if now - self._err_logged >= 60:
                self._err_logged = now
                log.exception("node link listener %s", getattr(fn, "__name__", fn))

    def start(self) -> None:
        if self._thread:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="node-link-rx", daemon=True)
        self._thread.start()

    def check_handshake(self, now: float | None = None) -> str | None:
        """#106: opening the COM port resets the AtomS3 (ESP32-S3 native USB), so the node may not answer the port
        we opened (on the gig PC: "no reply from node" until a replug). While nothing has been heard since the port
        opened: ask for its status every ASK_S; after HANDSHAKE_S (doubling per retry, up to HANDSHAKE_MAX_S) reopen
        the port, as a replug would. Returns "ask" / "reopen" when it did one (tests), else None."""
        t = self.t
        opened = getattr(t, "opened_at", None)
        if opened is None or not hasattr(t, "reopen") or not getattr(t, "is_open", True):
            return None
        now = time.monotonic() if now is None else now
        if self.last_rx is not None and self.last_rx >= opened:
            return None  # it answered on this port
        if self.reset_at is not None:
            opened = max(opened, self.reset_at)  # G3: the reset rebooted it: its wait starts again
        wait = min(HANDSHAKE_S * 2 ** self.handshake_tries, HANDSHAKE_MAX_S)
        if now - opened >= wait:
            self.handshake_tries += 1
            # G3: after the second reopen, reset the board over DTR / RTS once; still nothing after that -> replug
            if self.handshake_tries == RESET_AFTER + 1 and self.reset_at is None and hasattr(t, "reset"):
                if t.reset():
                    self.reset_at = now
                    self._asked_at = -1e9
                    return "reset"
            if self.reset_at is not None and not self.replug:
                self.replug = True
                log.warning("no reply from node on %s after a reset: unplug and replug it", getattr(t, "port", "?"))
            t.reopen()
            self._asked_at = -1e9
            return "reopen"
        if now - self._asked_at >= ASK_S:
            self._asked_at = now
            try:
                self.request_status()
            except Exception:  # noqa: BLE001 - a dead port: the transport reopens it
                pass
            return "ask"
        return None

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                if not self.poll():
                    time.sleep(0.002)
                self.check_handshake()
            except Exception:  # a bad read must never stop the status/heartbeat reader
                now = time.monotonic()
                if now - self._err_logged >= 60:  # G3: logged (once a minute at most), not silent
                    self._err_logged = now
                    log.exception("node link reader on %s", getattr(self.t, "port", "?"))
                time.sleep(0.1)

    def close(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=1)
            self._thread = None
        self.t.close()
