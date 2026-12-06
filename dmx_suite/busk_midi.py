"""Override buttons and faders that send MIDI (v10 item 12).

Every Override widget may carry a `midi:` block in panels.yaml (one message or a list, sent in order),
and the `midi` widget type does nothing else:

    widgets:
      - id: intro
        type: midi
        label: Intro
        mode: held                     # held (press = on, let go = off) | latch (on when latched)
        midi:
          - {type: pc, port: Mixer, channel: 1, number: 5}
          - {type: note, port: Sampler, channel: 10, number: 36, value: 110}
      - {id: red, type: colour, fixtures: [all], colour: red,
         midi: {type: cc, port: Mixer, channel: 2, number: 20, value: 127, off: 0}}
      - {id: vol, type: fader, target: grand,
         midi: {type: cc, port: Mixer, channel: 1, number: 7, min: 0, max: 100}}

Message types: note (Note on with `value` as velocity at press, Note off at let go), cc (`value` at
press, `off` at let go; `off: none` sends nothing), pc (program `number`, at press only). Faders send
a cc scaled to `min`-`max` (default 0-127), rate-limited like other fader output. `port` is the alias
of a MIDI output set up in Setup (or a part of its port name); `channel` is 1-16.
"""

from __future__ import annotations

import functools
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .fixtures import ConfigError

KINDS = ("note", "cc", "pc")
MAX_PARTS = 16
MAX_DELAY_MS = 2000  # v18 Send MIDI: a part's delay after the press
FADER_INTERVAL_S = 0.04  # the Override page sends fader moves at most every 40 ms; the server keeps to it too


@dataclass(frozen=True)
class MidiPart:
    type: str  # note | cc | pc
    port: str  # output alias (or port-name fragment)
    channel: int = 1  # 1-16
    number: int = 0  # note, controller or program 0-127
    value: int = 127  # note velocity / cc on value
    off: int | None = 0  # cc off value (None = send nothing at let go)
    min: int = 0  # fader range
    max: int = 127
    pass_value: bool = False  # v18 Send MIDI (`value: pass`): the incoming velocity / CC value instead of `value`
    delay_ms: int = 0  # v18 Send MIDI: sent this long after the press
    send: str = ""  # v21: type "send": a stored gear message (gear.msg, outputs.yaml), expanded when sent


def _int(d: dict[str, Any], key: str, default: int, lo: int, hi: int, what: str) -> int:
    v = d.get(key, default)
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        raise ConfigError(f"{what}: {key} must be a whole number {lo}-{hi}")
    try:
        n = int(v)
    except ValueError as e:
        raise ConfigError(f"{what}: {key} must be a whole number {lo}-{hi}") from e
    if not lo <= n <= hi or float(v) != n:
        raise ConfigError(f"{what}: {key} must be a whole number {lo}-{hi}")
    return n


def parse_midi(d: Any, what: str, fader: bool = False, input_part: bool = False) -> list[MidiPart]:
    """A widget's `midi:` block: one message or a list. Faders take cc messages only. `input_part` (v18 Send MIDI on
    an input) also takes `value: pass` (note / cc) and `delay_ms` 0-2000."""
    if d is None:
        return []
    items = d if isinstance(d, list) else [d]
    if len(items) > MAX_PARTS:
        raise ConfigError(f"{what}: midi has {len(items)} messages; up to {MAX_PARTS}")
    out: list[MidiPart] = []
    for i, x in enumerate(items):
        w = f"{what} midi {i + 1}" if isinstance(d, list) else f"{what} midi"
        if not isinstance(x, dict):
            raise ConfigError(f"{w}: needs type, port, channel and number")
        if "send" in x:  # v21: a stored gear message
            out.append(_send_part(x, w, fader, input_part))
            continue
        typ = x.get("type")
        if typ not in KINDS:
            raise ConfigError(f"{w}: type must be note, cc or pc")
        if fader and typ != "cc":
            raise ConfigError(f"{w}: a fader sends a cc (type: cc)")
        allowed = {"type", "port", "channel", "number"} | (
            {"min", "max"} if fader else {"value"} if typ == "note" else {"value", "off"} if typ == "cc" else set())
        if input_part:
            allowed |= {"delay_ms"}
        bad = set(x) - allowed
        if bad:
            raise ConfigError(f"{w}: unknown keys {sorted(bad)} for a {'fader ' if fader else ''}{typ}")
        port = x.get("port")
        if not isinstance(port, str) or not port.strip():
            raise ConfigError(f"{w}: port must name a MIDI output (its alias in Setup)")
        ch = _int(x, "channel", 1, 1, 16, w)
        num = _int(x, "number", 0, 0, 127, w)
        passed = input_part and typ in ("note", "cc") and x.get("value") == "pass"
        val = 0 if passed else _int(x, "value", 127 if typ == "cc" else 100, 0, 127, w)
        delay = _int(x, "delay_ms", 0, 0, MAX_DELAY_MS, w) if input_part else 0
        off: int | None = 0
        if typ == "cc" and "off" in x:
            off = None if x["off"] in (None, "none", "") else _int(x, "off", 0, 0, 127, w)
        lo, hi = _int(x, "min", 0, 0, 127, w), _int(x, "max", 127, 0, 127, w)
        out.append(MidiPart(str(typ), port.strip(), ch, num, val, off, lo, hi, passed, delay))
    return out


SEND_REF = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}\.[a-z0-9][a-z0-9_-]{0,39}$")


def _send_part(x: dict[str, Any], w: str, fader: bool, input_part: bool) -> MidiPart:
    """v21: `{send: gear.msg}` (+ `delay_ms` on an input). Checked against outputs.yaml when the show loads."""
    if fader:
        raise ConfigError(f"{w}: a fader sends a cc; it can't send a stored message")
    bad = set(x) - ({"send", "delay_ms"} if input_part else {"send"})
    if bad:
        raise ConfigError(f"{w}: a stored message part takes only send{' and delay_ms' if input_part else ''} "
                          f"(not {sorted(bad)})")
    ref = x.get("send")
    if not isinstance(ref, str) or not SEND_REF.match(ref):
        raise ConfigError(f"{w}: send names a gear message as gear.message (e.g. hx.blink)")
    delay = _int(x, "delay_ms", 0, 0, MAX_DELAY_MS, w) if input_part else 0
    return MidiPart("send", "", 1, 0, 0, None, 0, 127, False, delay, ref)


def on_messages(parts: list[MidiPart]) -> list[tuple[MidiPart, str, int]]:
    """What a press (or latching on) sends, in order: (part, mido type, value)."""
    out: list[tuple[MidiPart, str, int]] = []
    for p in parts:
        if p.type == "send":
            continue  # v21: expanded by the app (Outputs.expand) before it gets here
        if p.type == "note":
            out.append((p, "note_on", p.value))
        elif p.type == "cc":
            out.append((p, "control_change", p.value))
        else:
            out.append((p, "program_change", 0))
    return out


def off_messages(parts: list[MidiPart]) -> list[tuple[MidiPart, str, int]]:
    """What a let go (or latching off) sends: Note off, the cc off value; never a program change."""
    out: list[tuple[MidiPart, str, int]] = []
    for p in parts:
        if p.type == "note":
            out.append((p, "note_off", 0))
        elif p.type == "cc" and p.off is not None:
            out.append((p, "control_change", p.off))
    return out


def fader_value(p: MidiPart, level: float) -> int:
    """Fader level 0-1 scaled to the part's range (min may be above max: an upside-down fader)."""
    level = min(1.0, max(0.0, level))
    return max(0, min(127, round(p.min + (p.max - p.min) * level)))


# --------------------------------------------------------------------------- loop guard


def _port_key(name: str) -> str:
    """'loopMIDI Port 1' and 'loopMIDI Port 0' (the in and out ends of one loop) compare equal; so do the radio
    out "0.05 MIDI Out" and the MIDI nodes' inputs "0.05 MIDI <node>" (v18: a thru loop comes back on one of those)."""
    n = name.strip().lower()
    if n.startswith("0.05 midi"):
        return "0.05 midi"
    return re.sub(r"[\s\d:-]+$", "", n)


class EchoGuard:
    """Our own MIDI sends, for a short window: an incoming message that matches one (same message, on a
    port that looks like the one we sent on) is our own send coming back round a loop and is never routed."""

    def __init__(self, window_s: float = 0.25, clock: Callable[[], float] = time.monotonic) -> None:
        self.window_s = window_s
        self.clock = clock
        self._sent: list[tuple[float, str, tuple[Any, ...]]] = []
        self._lock = threading.Lock()

    @staticmethod
    def fingerprint(kind: str, channel: int, number: int, value: int) -> tuple[Any, ...]:
        if kind in ("note_on", "note_off", "note"):
            return ("note", channel, number, kind == "note_on" and value > 0)
        if kind == "control_change":
            return ("control_change", channel, number, value)
        return (kind, channel, number)

    def sent(self, port: str, kind: str, channel: int, number: int, value: int) -> None:
        now = self.clock()
        with self._lock:
            self._sent = [s for s in self._sent if now - s[0] < self.window_s]
            self._sent.append((now, _port_key(port), self.fingerprint(kind, channel, number, value)))

    def is_echo(self, port: str, kind: str, channel: int, number: int, value: int, pressed: bool | None = None) -> bool:
        """True (and the matching send is used up) when this incoming message is one of ours."""
        if kind == "note" and pressed is not None:
            fp: tuple[Any, ...] = ("note", channel, number, pressed)
        else:
            fp = self.fingerprint(kind, channel, number, value)
        key, now = _port_key(port), self.clock()
        with self._lock:
            self._sent = [s for s in self._sent if now - s[0] < self.window_s]
            for i, (_, p, f) in enumerate(self._sent):
                if f == fp and (not key or not p or key in p or p in key):
                    del self._sent[i]
                    return True
        return False


class RelayGuard:
    """#72: a MIDI node plays other nodes' MIDI out of its DIN OUT; gear there with MIDI THRU on (wired IN + OUT to that
    node) sends it straight back in, so the message arrives again on that node's port a few ms after the first copy.
    A message on a `0.05 MIDI <node>` port that matches one heard on a *different* node port within `window_s` is that
    relay echo: never routed. Works with any node firmware (0.4.3 also drops it on the node)."""

    def __init__(self, window_s: float = 0.05, clock: Callable[[], float] = time.monotonic) -> None:
        self.window_s = window_s
        self.clock = clock
        self._heard: list[tuple[float, str, tuple[Any, ...]]] = []
        self.loops: dict[tuple[str, str], dict[str, Any]] = {}  # (first port, echo port) -> {count, first, last}
        self.on_loop: Callable[[str, str], None] | None = None  # called once per pair per session
        self._lock = threading.Lock()

    @staticmethod
    def is_node_port(port: str) -> bool:
        n = port.strip().lower()
        return n.startswith("0.05 midi") and n != "0.05 midi out"

    def check(self, port: str, kind: str, channel: int, number: int, value: int, pressed: bool | None = None) -> str | None:
        """None: a new message (remembered). Else the node port it was first heard on: this one is its echo."""
        if not self.is_node_port(port):
            return None
        fp = ("note", channel, number, pressed) if kind == "note" and pressed is not None \
            else EchoGuard.fingerprint(kind, channel, number, value)
        now = self.clock()
        new = None
        with self._lock:
            self._heard = [h for h in self._heard if now - h[0] <= self.window_s]
            first = next((p for _, p, f in self._heard if f == fp and p != port), None)
            if first is None:
                self._heard.append((now, port, fp))
                return None
            rec = self.loops.get((first, port))
            if rec is None:
                rec = self.loops[(first, port)] = {"from": first, "to": port, "count": 0, "first": time.time()}
                new = (first, port)
            rec["count"] += 1
            rec["last"] = time.time()
        if new is not None and self.on_loop is not None:
            try:
                self.on_loop(*new)
            except Exception:  # noqa: BLE001 - an alert never stops the MIDI
                pass
        return first

    def view(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self.loops.values()]


# --------------------------------------------------------------------------- fader rate limit


class FaderLimiter:
    """At most one send per widget every `interval` seconds; the last value always lands (a trailing send
    after the interval), and a value the same as the last one sent isn't sent again."""

    def __init__(self, send: Callable[[str, list[MidiPart], float], None], interval: float = FADER_INTERVAL_S,
                 clock: Callable[[], float] = time.monotonic,
                 timer: Callable[[float, Callable[[], None]], Any] | None = None) -> None:
        self.send = send
        self.interval = interval
        self.clock = clock
        self.timer = timer or self._thread_timer
        self._last: dict[str, float] = {}
        self._pending: dict[str, tuple[list[MidiPart], float]] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _thread_timer(delay: float, fn: Callable[[], None]) -> Any:
        t = threading.Timer(delay, fn)
        t.daemon = True
        t.start()
        return t

    def move(self, key: str, parts: list[MidiPart], level: float) -> bool:
        """Returns True when sent now, False when held for the trailing send."""
        now = self.clock()
        with self._lock:
            last = self._last.get(key)
            if last is not None and now - last < self.interval:
                arm = key not in self._pending
                self._pending[key] = (parts, level)
                if arm:
                    self.timer(self.interval - (now - last), lambda: self.flush(key))
                return False
            self._last[key] = now
            self._pending.pop(key, None)
        self.send(key, parts, level)
        return True

    def flush(self, key: str | None = None) -> None:
        with self._lock:
            keys = [key] if key is not None else list(self._pending)
            todo = [(k, self._pending.pop(k)) for k in keys if k in self._pending]
            for k, _ in todo:
                self._last[k] = self.clock()
        for k, (parts, level) in todo:
            self.send(k, parts, level)


# --------------------------------------------------------------------------- v18 Send MIDI from an input


SendFn = Callable[[list[tuple[MidiPart, str, int]], str], list[str]]


class InputSender:
    """An input's `send_midi` parts. Press sends them in order (each `delay_ms` after the press); release sends
    the note offs and cc offs, never before the press's delayed parts are out. A note / OSC input presses and
    releases with its note on / off; a CC input presses going 0 -> non-zero and releases back at 0, and while
    held its `pass` parts follow the value (at most every 40 ms, the last value always sent); a PC input only
    presses. Delayed sends go from one small scheduler thread; undelayed ones go at once on the caller's thread."""

    def __init__(self, send: SendFn, clock: Callable[[], float] = time.monotonic) -> None:
        self.send = send
        self.clock = clock
        self._held: dict[str, bool] = {}
        self._busy: dict[str, float] = {}  # key -> when its last delayed press part goes
        self._pass_at: dict[str, float] = {}  # key -> last pass send (CC rate cap)
        self._pass_pending: dict[str, tuple[list[MidiPart], int, str]] = {}
        self._queue: list[tuple[float, int, Callable[[], Any]]] = []
        self._n = 0
        self._cond = threading.Condition()
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------------ scheduling

    def _at(self, due: float, fn: Callable[[], Any]) -> None:
        import heapq

        with self._cond:
            self._n += 1
            heapq.heappush(self._queue, (due, self._n, fn))
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="send-midi", daemon=True)
                self._thread.start()
            self._cond.notify()

    def _run(self) -> None:
        import heapq

        while True:
            with self._cond:
                while not self._queue or self._queue[0][0] > self.clock():
                    self._cond.wait(None if not self._queue else max(0.0, self._queue[0][0] - self.clock()))
                _, _, fn = heapq.heappop(self._queue)
            try:
                fn()
            except Exception:  # noqa: BLE001 - one bad send mustn't stop the rest
                pass

    def wait_idle(self, timeout: float = 3.0) -> bool:
        """Tests: wait until nothing is scheduled."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            with self._cond:
                if not self._queue:
                    return True
            time.sleep(0.005)
        return False

    # ------------------------------------------------------------------ press / release

    def _press(self, key: str, parts: list[MidiPart], value: int, why: str) -> list[str]:
        now = self.clock()
        warn: list[str] = []
        msgs = [(p, k, value if p.pass_value else v) for p, k, v in on_messages(parts)]
        last = now
        for _i, (p, k, v) in sorted(enumerate(msgs), key=lambda e: (e[1][0].delay_ms, e[0])):
            if p.delay_ms:
                due = now + p.delay_ms / 1000
                last = max(last, due)
                self._at(due, functools.partial(self.send, [(p, k, v)], why))
            else:
                warn += self.send([(p, k, v)], why)
        self._busy[key] = last
        return warn

    def _release(self, key: str, parts: list[MidiPart], why: str) -> list[str]:
        offs = off_messages(parts)
        if not offs:
            return []
        due = self._busy.get(key, 0.0)
        if due > self.clock():  # an off never overtakes its on
            self._at(due + 0.001, functools.partial(self.send, offs, why))
            return []
        return self.send(offs, why)

    def _follow(self, key: str, parts: list[MidiPart], value: int, why: str) -> list[str]:
        passed = [p for p in parts if p.pass_value]
        if not passed:
            return []
        now = self.clock()
        wait = self._pass_at.get(key, -1.0) + FADER_INTERVAL_S - now
        if wait > 0:
            arm = key not in self._pass_pending
            self._pass_pending[key] = (passed, value, why)
            if arm:
                self._at(now + wait, lambda: self._flush_pass(key))
            return []
        self._pass_at[key] = now
        return self.send([(p, k, value) for p, k, _ in on_messages(passed)], why)

    def _flush_pass(self, key: str) -> None:
        got = self._pass_pending.pop(key, None)
        if got is not None:
            passed, value, why = got
            self._pass_at[key] = self.clock()
            self.send([(p, k, value) for p, k, _ in on_messages(passed)], why)

    def handle(self, key: str, parts: list[MidiPart], kind: str, value: int, pressed: bool, why: str) -> str:
        """One incoming message for an input with `send_midi`. `kind`: note | control_change | program_change |
        osc. Returns what happened, for the MIDI monitor."""
        if kind == "program_change":
            warn, did = self._press(key, parts, value, why), "send MIDI"
        elif kind == "control_change":
            held = self._held.get(key, False)
            if value and not held:
                self._held[key] = True
                warn, did = self._press(key, parts, value, why), "send MIDI"
            elif not value and held:
                self._held[key] = False
                warn, did = self._release(key, parts, why), "send MIDI release"
            elif value:
                warn, did = self._follow(key, parts, value, why), "send MIDI pass"
            else:
                return "send MIDI: nothing (already released)"
        elif pressed:
            warn, did = self._press(key, parts, value, why), "send MIDI"
        else:
            warn, did = self._release(key, parts, why), "send MIDI release"
        return did + (f" ({'; '.join(warn)})" if warn else "")
