"""v19: our nodes need no setup. A USB serial port with Espressif's vendor id (the ESP32-S3 boards) that the rig
doesn't already use is opened as a 0.05 node and given a moment to say hello: a node (DMX_TX heartbeat) becomes an
output, known by its MAC whatever COM port it is on; anything else (a receiver or MIDI node on USB for power or
flashing, or a board without our firmware) is closed again and left alone (Glen 03/12: answer 4).

v21: the port is opened with DTR / RTS low (`SerialTransport`) so probing doesn't reset the board; a port whose USB
serial number is a board the rig knows isn't a node (a MIDI node or receiver: its serial number is its MAC) isn't
opened at all, and a port that didn't answer isn't tried again until it's plugged in again.
"""

from __future__ import annotations

import time
from typing import Any

ESPRESSIF_VID = "303a"
PROBE_S = 2.0
KNOWN_PROBE_S = 15.0  # #106: a MAIN node the rig lists gets time to reboot (opening its port resets the Atom) and retry


def is_candidate(d: dict[str, Any]) -> bool:
    return d.get("kind") == "serial" and str(d.get("vid_pid") or "").lower().startswith(ESPRESSIF_VID + ":")


def _hex(s: str) -> str:
    return "".join(c for c in s.upper() if c in "0123456789ABCDEF")


def known_other(d: dict[str, Any], node_types: dict[str, str]) -> bool:
    """A board the rig file lists as a receiver or MIDI node (USB serial number = its MAC): never probed."""
    sn = _hex(str(d.get("serial_number") or ""))
    return bool(sn) and any(_hex(mac) == sn and kind != "node" for mac, kind in node_types.items())


def known_node(d: dict[str, Any], node_types: dict[str, str]) -> bool:
    """#106: the rig's own MAIN node (a `type: node` entry whose MAC is this port's USB serial number)."""
    sn = _hex(str(d.get("serial_number") or ""))
    return bool(sn) and any(_hex(mac) == sn and kind == "node" for mac, kind in node_types.items())


def probe(driver: Any, timeout: float = PROBE_S) -> str | None:
    """The node's MAC once it has said hello, or None (not a 0.05 node, or it didn't answer in time)."""
    link = driver.link
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if getattr(link, "_thread", None) is None:  # the simulator: no reader thread
            driver.send(0, bytes(512)) if getattr(driver, "port", "") == "sim" else link.poll()
        if link.node_mac:
            return str(link.node_mac)
        time.sleep(0.02)
    return None
