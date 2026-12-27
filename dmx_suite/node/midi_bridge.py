"""MIDI from the 0.05 MIDI nodes (firmware 0.3) into the app's MIDI router, and (firmware 0.4) MIDI out to
their DIN OUT through the node: the output "0.05 MIDI Out".

A MIDI node (AtomS3 Lite + Unit MIDI) sends what it hears on its DIN IN over the radio; the node
passes it up the USB link as MSG_MIDI. Here each one becomes an ordinary MIDI input message on a
port named after the MIDI node, so the monitor, MIDI learn, named inputs and the drum kit treat it
like any other interface.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from . import protocol as p
from .link import NodeLink

log = logging.getLogger(__name__)

PORT_PREFIX = "0.05 MIDI"
OUT_PORT = "0.05 MIDI Out"
MIN_FW = (0, 4, 0)


class NodeMidiOut:
    """The "0.05 MIDI Out" port: send() puts whole messages on the USB link (MIDI_SEND); the node broadcasts them
    and every MIDI node whose DIN OUT source includes the laptop plays them. With no such MIDI node online the
    message is dropped and counted (no queue): `undelivered` drives one alert until one is back."""

    def __init__(self, link: NodeLink) -> None:
        self.link = link
        self.sent = 0
        self.dropped = 0
        self.undelivered = False

    def players(self) -> list[str]:
        """Online MIDI nodes playing laptop MIDI."""
        from .health import State

        return [r.mac for r in self.link.health.records() if r.heartbeat and r.heartbeat.node_type == p.NodeType.MIDI
                and r.state != State.OFFLINE and r.heartbeat.din_out is not None and r.heartbeat.din_out.plays_laptop]

    def send(self, msg: Any) -> None:
        if not self.players():
            self.dropped += 1
            self.undelivered = True
            return
        self.undelivered = False
        self.link.send_midi(bytes(msg.bytes()))
        self.sent += 1


def _always() -> bool:
    return True


enabled: Callable[[], bool] = _always  # v19: the rig's "laptop MIDI out to the nodes" switch (set by the app)


def node_out(link: NodeLink) -> NodeMidiOut | None:
    """The link's MIDI out port while a 0.4 node is connected, else None."""
    if link.node_fw is None or tuple(link.node_fw) < MIN_FW:
        return None
    # kept on the link itself (audit L5: a table by id(link) held every closed link for good, and a new link that
    # was given a closed one's id got its port, sending to the dead link)
    out: NodeMidiOut | None = getattr(link, "_midi_out", None)
    if out is None:
        out = NodeMidiOut(link)
        link._midi_out = out  # type: ignore[attr-defined]
    return out


def port_name(link: NodeLink, mac: bytes) -> str:
    """"0.05 MIDI <name>" once the MIDI node is named, else the end of its MAC."""
    key = p.mac_str(mac)
    rec = link.health.nodes.get(key)
    return f"{PORT_PREFIX} {(rec.name if rec else '') or key[-5:]}"


def attach(link: NodeLink, handler: Callable[[Any, str], Any]) -> None:
    """Send every MIDI message that arrives on `link` to `handler(mido message, port name)`."""

    def on_message(m: p.Message) -> None:
        if not isinstance(m, p.Midi):
            return
        import mido

        try:
            msgs = mido.parse_all(m.data)
        except Exception:  # noqa: BLE001 - a bad byte must not stop the link's reader
            log.warning("bad MIDI from node %s: %s", p.mac_str(m.mac), m.data.hex())
            return
        port = port_name(link, m.mac)
        for msg in msgs:
            try:
                handler(msg, port)
            except Exception:  # noqa: BLE001
                log.exception("MIDI from %s not handled", port)

    link.on_message.append(on_message)
    from ..midi import outputs

    # one node link per rig: the latest one; switched off in Setup it isn't there at all (v19)
    outputs.VIRTUAL[OUT_PORT] = lambda: node_out(link) if enabled() else None
