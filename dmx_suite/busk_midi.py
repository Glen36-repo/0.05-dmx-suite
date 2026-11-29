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

import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .fixtures import ConfigError

KINDS = ("note", "cc", "pc")
MAX_PARTS = 16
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


def parse_midi(d: Any, what: str, fader: bool = False) -> list[MidiPart]:
    """A widget's `midi:` block: one message or a list. Faders take cc messages only."""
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
        typ = x.get("type")
        if typ not in KINDS:
            raise ConfigError(f"{w}: type must be note, cc or pc")
        if fader and typ != "cc":
            raise ConfigError(f"{w}: a fader sends a cc (type: cc)")
        allowed = {"type", "port", "channel", "number"} | (
            {"min", "max"} if fader else {"value"} if typ == "note" else {"value", "off"} if typ == "cc" else set())
        bad = set(x) - allowed
        if bad:
            raise ConfigError(f"{w}: unknown keys {sorted(bad)} for a {'fader ' if fader else ''}{typ}")
        port = x.get("port")
        if not isinstance(port, str) or not port.strip():
            raise ConfigError(f"{w}: port must name a MIDI output (its alias in Setup)")
        ch = _int(x, "channel", 1, 1, 16, w)
        num = _int(x, "number", 0, 0, 127, w)
        val = _int(x, "value", 127 if typ == "cc" else 100, 0, 127, w)
        off: int | None = 0
        if typ == "cc" and "off" in x:
            off = None if x["off"] in (None, "none", "") else _int(x, "off", 0, 0, 127, w)
        lo, hi = _int(x, "min", 0, 0, 127, w), _int(x, "max", 127, 0, 127, w)
        out.append(MidiPart(str(typ), port.strip(), ch, num, val, off, lo, hi))
    return out


def on_messages(parts: list[MidiPart]) -> list[tuple[MidiPart, str, int]]:
    """What a press (or latching on) sends, in order: (part, mido type, value)."""
    out: list[tuple[MidiPart, str, int]] = []
    for p in parts:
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
    """'loopMIDI Port 1' and 'loopMIDI Port 0' (the in and out ends of one loop) compare equal."""
    return re.sub(r"[\s\d:-]+$", "", name.strip().lower())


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
