"""v21: MIDI out gear and their stored messages (`outputs.yaml`, per show, beside `inputs.yaml`).

    gear:
      hx:
        name: HX Stomp
        port: HX                  # a MIDI out alias from Setup (or part of its port name)
        channel: 4
        profile: line6_hx_stomp   # a device profile (midi/profiles.py); none = generic
        colour: "#2f9e6e"
        messages:
          blink:
            name: 02C Blink Bass
            helper: preset                     # worked out by the profile ...
            fields: {bank: 2, slot: C}
            parts: [{type: pc, number: 5}]     # ... and kept as bytes (what is sent)
          snap2: {name: Snapshot 2, parts: [{type: cc, number: 69, value: 1}]}

A message's `parts` are what is sent (the Override / `send_midi` part format, up to 16, `delay_ms`); a part
leaves out `port` / `channel` to use the gear's. `helper` + `fields` are kept for editing; a message with only
those is worked out by its profile when the file loads. Changing a gear's profile keeps its stored bytes.

Override `midi:`, an input's `send_midi` and setlist songs name a message as `{send: hx.blink}`; it is looked up
when it is sent, so editing a message changes every button that uses it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Any

from ..busk_midi import MAX_PARTS, MidiPart, parse_midi
from ..fixtures import ConfigError
from .profiles import GENERIC, Profiles

ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
REF = re.compile(r"^([a-z0-9][a-z0-9_-]{0,39})\.([a-z0-9][a-z0-9_-]{0,39})$")
PART_KEYS = {"type", "port", "channel", "number", "value", "off", "delay_ms"}


@dataclass
class Message:
    id: str
    name: str
    parts: list[dict[str, Any]]  # as stored (port / channel only where they override the gear's)
    helper: str | None = None
    fields: dict[str, Any] | None = None

    def info(self) -> dict[str, Any]:
        d: dict[str, Any] = {"id": self.id, "name": self.name, "parts": self.parts}
        if self.helper:
            d["helper"], d["fields"] = self.helper, self.fields
        return d


@dataclass
class Gear:
    id: str
    name: str
    port: str
    channel: int
    profile: str = GENERIC
    colour: str = ""
    messages: dict[str, Message] = field(default_factory=dict)

    def filled(self, part: dict[str, Any]) -> dict[str, Any]:
        return {"port": self.port, "channel": self.channel, **part}

    def parts(self, mid: str) -> list[MidiPart]:
        if mid not in self.messages:
            raise ConfigError(f"gear {self.id} has no message {mid!r}")
        return parse_midi([self.filled(p) for p in self.messages[mid].parts], f"{self.id}.{mid}", input_part=True)


@dataclass
class Outputs:
    gear: dict[str, Gear] = field(default_factory=dict)

    def message(self, ref: str) -> tuple[Gear, Message]:
        m = REF.match(str(ref))
        if m is None:
            raise ConfigError(f"{ref!r}: name a gear message as gear.message (e.g. hx.blink)")
        g = self.gear.get(m.group(1))
        if g is None:
            raise ConfigError(f"no MIDI out gear {m.group(1)!r} in outputs.yaml")
        if m.group(2) not in g.messages:
            raise ConfigError(f"gear {g.id} ({g.name}) has no message {m.group(2)!r}")
        return g, g.messages[m.group(2)]

    def resolve(self, ref: str, delay_ms: int = 0) -> list[MidiPart]:
        g, msg = self.message(ref)
        parts = g.parts(msg.id)
        return [replace(p, delay_ms=p.delay_ms + delay_ms) for p in parts] if delay_ms else parts

    def expand(self, parts: list[MidiPart]) -> list[MidiPart]:
        """Parts with every `{send: gear.msg}` replaced by the message's parts (a missing one is skipped: the
        show loaded with it, so it was deleted since; the rest still go)."""
        out: list[MidiPart] = []
        for p in parts:
            if p.type != "send":
                out.append(p)
                continue
            try:
                out += self.resolve(p.send, p.delay_ms)
            except ConfigError:
                continue
        return out

    def info(self) -> list[dict[str, Any]]:
        return [{"id": g.id, "name": g.name, "port": g.port, "channel": g.channel, "profile": g.profile,
                 "colour": g.colour, "messages": [m.info() for m in g.messages.values()]} for g in self.gear.values()]


def _parts(raw: Any, what: str) -> list[dict[str, Any]]:
    items = raw if isinstance(raw, list) else [raw]
    if not items or len(items) > MAX_PARTS:
        raise ConfigError(f"{what}: parts needs 1 to {MAX_PARTS} messages")
    out = []
    for i, p in enumerate(items):
        if not isinstance(p, dict):
            raise ConfigError(f"{what} part {i + 1}: needs type and number")
        if "send" in p:
            raise ConfigError(f"{what} part {i + 1}: a stored message can't send another one")
        bad = set(p) - PART_KEYS
        if bad:
            raise ConfigError(f"{what} part {i + 1}: unknown keys {sorted(bad)}")
        out.append(dict(p))
    return out


def parse_outputs(d: Any, profiles: Profiles | None = None) -> Outputs:
    if not d:
        return Outputs()
    if not isinstance(d, dict):
        raise ConfigError("outputs.yaml: expected a mapping")
    bad = set(d) - {"gear"}
    if bad:
        raise ConfigError(f"outputs.yaml: unknown keys {sorted(bad)}")
    gear = d.get("gear") or {}
    if not isinstance(gear, dict):
        raise ConfigError("outputs.yaml: gear must be a mapping of id: {name, port, channel, ...}")
    out: dict[str, Gear] = {}
    for gid, gd in gear.items():
        w = f"outputs.yaml gear {gid}"
        gid = str(gid)
        if not ID.match(gid):
            raise ConfigError(f"{w}: id must be lower case letters, digits, _ or - (up to 40)")
        if not isinstance(gd, dict):
            raise ConfigError(f"{w}: needs name, port and channel")
        badk = set(gd) - {"name", "port", "channel", "profile", "colour", "messages"}
        if badk:
            raise ConfigError(f"{w}: unknown keys {sorted(badk)}")
        port = gd.get("port")
        if not isinstance(port, str) or not port.strip():
            raise ConfigError(f"{w}: port must name a MIDI output (its alias in Setup)")
        pid = str(gd.get("profile") or GENERIC)
        prof = None
        if profiles is not None:
            if pid not in profiles:
                raise ConfigError(f"{w}: no device profile {pid!r}")
            prof = profiles.get(pid)
        ch = gd.get("channel", prof.channel if prof else 1)
        if isinstance(ch, bool) or not isinstance(ch, int) or not 1 <= ch <= 16:
            raise ConfigError(f"{w}: channel must be 1-16")
        g = Gear(gid, str(gd.get("name") or gid), port.strip(), ch, pid, str(gd.get("colour") or ""))
        msgs = gd.get("messages") or {}
        if not isinstance(msgs, dict):
            raise ConfigError(f"{w}: messages must be a mapping of id: {{name, parts}}")
        for mid, md in msgs.items():
            mw = f"{w} message {mid}"
            mid = str(mid)
            if not ID.match(mid):
                raise ConfigError(f"{mw}: id must be lower case letters, digits, _ or - (up to 40)")
            if not isinstance(md, dict):
                raise ConfigError(f"{mw}: needs name and parts (or helper + fields)")
            badm = set(md) - {"name", "parts", "helper", "fields"}
            if badm:
                raise ConfigError(f"{mw}: unknown keys {sorted(badm)}")
            helper = md.get("helper")
            fields = md.get("fields")
            if "parts" in md:
                parts = _parts(md["parts"], mw)
            elif helper:
                if prof is None:
                    raise ConfigError(f"{mw}: helper {helper!r} needs the device profiles loaded")
                parts = prof.helper(str(helper)).make(fields, mw)
            else:
                raise ConfigError(f"{mw}: needs parts (or helper + fields)")
            if helper and prof is not None and str(helper) not in prof.helpers:
                helper = None  # the profile changed: the bytes stay, the helper form doesn't apply (B5)
            msg = Message(mid, str(md.get("name") or mid), parts, str(helper) if helper else None,
                          dict(fields) if helper and isinstance(fields, dict) else None)
            g.messages[mid] = msg
            g.parts(mid)  # check the bytes with the gear's port / channel
        out[gid] = g
    return Outputs(out)


def parts_text(parts: list[dict[str, Any]]) -> str:
    """A message's bytes in a few words: "CC0 2 · PC 44", "Note 36", "CC 69 = 1"."""
    out = []
    for p in parts:
        t, n = p.get("type"), p.get("number", 0)
        if t == "pc":
            out.append(f"PC {n}")
        elif t == "cc":
            out.append(f"CC{n} {p.get('value', 127)}" if n in (0, 32) else f"CC {n} = {p.get('value', 127)}")
        else:
            out.append(f"Note {n}")
    return " · ".join(out)


# ---------------------------------------------------------------------------- references


def send_refs(data: Any) -> list[str]:
    """Every `{send: gear.msg}` and setlist `send: [..]` reference in a show file's data, in order."""
    found: list[str] = []

    def walk(v: Any, parent_key: str = "") -> None:
        if isinstance(v, dict):
            s = v.get("send")
            if isinstance(s, str) and REF.match(s):
                found.append(s)
            elif isinstance(s, list):
                found.extend(x for x in s if isinstance(x, str) and REF.match(x))
            for k, x in v.items():
                if k != "send":
                    walk(x, str(k))
        elif isinstance(v, list):
            for x in v:
                walk(x, parent_key)

    walk(data)
    return found


def where_used(data: Any, ref: str) -> list[str]:
    """Labels of the places in a show file's data that use `ref` (gear.msg, or any message of gear `ref`): the
    nearest widget / input / song name above each reference ("" when there's none)."""
    def hit(s: Any) -> bool:
        return isinstance(s, str) and (s == ref or ("." not in ref and s.startswith(ref + ".")))

    out: list[str] = []

    def walk(v: Any, label: str) -> None:
        if isinstance(v, dict):
            here = next((str(v[k]) for k in ("label", "name", "input", "id") if isinstance(v.get(k), (str, int))
                         and not isinstance(v.get(k), bool)), label)
            s = v.get("send")
            if hit(s) or (isinstance(s, list) and any(hit(x) for x in s)):
                out.append(here)
            for k, x in v.items():
                if k != "send":
                    walk(x, here)
        elif isinstance(v, list):
            for x in v:
                walk(x, label)

    walk(data, "")
    return out


def rename_send_refs(data: Any, old: str, new: str) -> Any:
    """`data` with every reference to `old` (gear.msg, or a whole gear id `gear`) renamed to `new`."""
    def swap(s: str) -> str:
        if "." in old:
            return new if s == old else s
        g, _, m = s.partition(".")
        return f"{new}.{m}" if g == old else s

    def walk(v: Any) -> Any:
        if isinstance(v, dict):
            out: dict[Any, Any] = {}
            for k, x in v.items():
                if k == "send" and isinstance(x, str) and REF.match(x):
                    out[k] = swap(x)
                elif k == "send" and isinstance(x, list):
                    out[k] = [swap(s) if isinstance(s, str) and REF.match(s) else s for s in x]
                else:
                    out[k] = walk(x)
            return out
        if isinstance(v, list):
            return [walk(x) for x in v]
        return v

    return walk(data)


# ---------------------------------------------------------------------------- warnings (A2)


def warnings(outputs: Outputs, node_channels: set[int] | None = None, node_port: str = "") -> list[str]:
    """Gear that would also answer other traffic: two gear on the same port + channel, or gear on the nodes' MIDI
    out on a channel a radio MIDI node's input uses (all-to-all: that node's traffic reaches the same DIN OUTs)."""
    out: list[str] = []
    seen: dict[tuple[str, int], Gear] = {}
    for g in outputs.gear.values():
        key = (g.port.lower(), g.channel)
        if key in seen:
            o = seen[key]
            out.append(f"{g.name} and {o.name} are both on {g.port} channel {g.channel}: each will answer the "
                       f"other's messages")
        else:
            seen[key] = g
        if node_channels and node_port and g.port.lower() == node_port.lower() and g.channel in node_channels:
            out.append(f"{g.name} is on {g.port} channel {g.channel}, which a MIDI node's input also uses: it will "
                       f"answer that traffic too (set a different channel, or that node's DIN OUT to Laptop)")
    return out


# ---------------------------------------------------------------------------- Learn (C2)


class GearLearn:
    """Learn one stored message: the next message on the gear's channel (from any MIDI input) is kept. A bank select
    (CC0 / CC32) followed within 200 ms by a program change is one message (Axe-FX / Quad Cortex boards send them so);
    a bank select with nothing after it is kept on its own. Anything on other channels is ignored."""

    WINDOW_S = 10.0
    BANK_S = 0.2

    def __init__(self, gear: str, message: str, channel: int, now: float) -> None:
        self.gear, self.message, self.channel = gear, message, channel
        self.until = now + self.WINDOW_S
        self._bank: list[dict[str, Any]] = []
        self._bank_at = 0.0
        self.parts: list[dict[str, Any]] | None = None  # set when learned

    def feed(self, kind: str, channel: int, number: int, value: int, now: float) -> bool:
        """One incoming message (`kind` note | control_change | program_change). True once learned."""
        if self.parts is not None or channel != self.channel:
            return False
        if self._bank and now - self._bank_at > self.BANK_S:
            self.parts = self._bank
            return True
        if kind == "control_change" and number in (0, 32):
            self._bank = [b for b in self._bank if b["number"] != number] + [
                {"type": "cc", "number": number, "value": value, "off": None}]
            self._bank_at = now
            return False
        if kind == "program_change":
            self.parts = self._bank + [{"type": "pc", "number": number}]
        elif kind == "control_change":
            self.parts = self._bank + [{"type": "cc", "number": number, "value": value, "off": None}]
        elif kind == "note":
            if not value:
                return False  # a note off: wait for the note on
            self.parts = self._bank + [{"type": "note", "number": number, "value": value}]
        else:
            return False
        return True

    def expire(self, now: float) -> bool:
        """A lone bank select once its 200 ms are up (True: learned it)."""
        if self.parts is None and self._bank and now - self._bank_at > self.BANK_S:
            self.parts = self._bank
            return True
        return False


def part_from_seen(row: dict[str, Any]) -> dict[str, Any]:
    """A Seen list row as a stored message part (C2: "Save as output message")."""
    kind, num = str(row.get("type")), int(row.get("number") or 0)
    raw = row.get("value")
    val = int(raw) if raw is not None else 100
    if kind == "program_change":
        return {"type": "pc", "number": num}
    if kind == "control_change":
        return {"type": "cc", "number": num, "value": val, "off": None}
    if kind == "note":
        return {"type": "note", "number": num, "value": val or 100}
    raise ConfigError("only notes, CCs and program changes can be stored as a MIDI out message")


# ---------------------------------------------------------------------------- Convert raw parts (D5)


def _slug(text: str, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9_]+", "_", text.lower()).strip("_")[:36] or "message"
    if not base[0].isalnum():
        base = "m" + base
    out, n = base, 2
    while out in taken:
        out, n = f"{base}_{n}", n + 1
    taken.add(out)
    return out


def _matches(block: list[Any], g: Gear, alias_of: Any) -> bool:
    return bool(block) and all(
        isinstance(p, dict) and "send" not in p and p.get("value") != "pass" and p.get("type") in ("note", "cc", "pc")
        and alias_of(str(p.get("port") or "")) == alias_of(g.port) and int(p.get("channel", 1) or 1) == g.channel
        for p in block)


def convert_plan(outputs: Outputs, panels: dict[str, Any], maps: dict[str, dict[str, Any]],
                 alias_of: Any = lambda s: s.strip().lower()) -> list[dict[str, Any]]:
    """Raw MIDI blocks that are all for one gear's port + channel: [{where, file, label, gear, parts, path}].
    Override widget `midi:` blocks (not faders) and MIDI map `send_midi` messages."""
    out: list[dict[str, Any]] = []
    for pk, panel in ((panels or {}).get("panels") or {}).items():
        for i, w in enumerate((panel or {}).get("widgets") or []):
            if not isinstance(w, dict) or w.get("type") == "fader" or not w.get("midi"):
                continue
            block = w["midi"] if isinstance(w["midi"], list) else [w["midi"]]
            for g in outputs.gear.values():
                if _matches(block, g, alias_of):
                    out.append({"file": "panels.yaml", "label": str(w.get("label") or w.get("id") or pk),
                                "gear": g.id, "parts": block, "path": ["panels", pk, "widgets", i, "midi"]})
                    break
    for fname, doc in (maps or {}).items():
        for i, m in enumerate((doc or {}).get("mappings") or []):
            if not isinstance(m, dict) or m.get("action") != "send_midi":
                continue
            got = (m.get("params") or {}).get("messages") if isinstance(m.get("params"), dict) else m.get("messages")
            if not isinstance(got, list):
                continue
            block = got
            if not block:
                continue
            for g in outputs.gear.values():
                if _matches(block, g, alias_of):
                    key = (["mappings", i, "params", "messages"] if isinstance(m.get("params"), dict)
                           else ["mappings", i, "messages"])
                    out.append({"file": f"midi/{fname}", "label": str(m.get("input") or f"mapping {i + 1}"),
                                "gear": g.id, "parts": block, "path": key})
                    break
    return out


def strip_part(p: dict[str, Any]) -> dict[str, Any]:
    """A raw part as a stored message part: port / channel come from the gear."""
    return {k: v for k, v in p.items() if k not in ("port", "channel")}
