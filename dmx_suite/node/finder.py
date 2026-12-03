"""v19: our nodes need no setup. A USB serial port with Espressif's vendor id (the ESP32-S3 boards) that the rig
doesn't already use is opened as a 0.05 node and given a moment to say hello: a node (DMX_TX heartbeat) becomes an
output, known by its MAC whatever COM port it is on; anything else (a receiver or MIDI node on USB for power or
flashing, or a board without our firmware) is closed again and left alone (Glen 03/12: answer 4).
"""

from __future__ import annotations

import time
from typing import Any

ESPRESSIF_VID = "303a"
PROBE_S = 2.0


def is_candidate(d: dict[str, Any]) -> bool:
    return d.get("kind") == "serial" and str(d.get("vid_pid") or "").lower().startswith(ESPRESSIF_VID + ":")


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
