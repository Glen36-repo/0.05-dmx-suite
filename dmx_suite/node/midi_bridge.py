"""MIDI from the 0.05 MIDI nodes (firmware 0.3) into the app's MIDI router.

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
