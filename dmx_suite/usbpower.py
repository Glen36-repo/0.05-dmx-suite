"""Start-up USB power check (gig fixes 19/12/2026 G3, Windows only).

At the 18/12 gig the MAIN node (CoreS3 on COM3) dropped off USB and Windows didn't bring it back until it was
replugged; the Open DMX interface dropped too. USB power saving is the likely cause (selective suspend was still on
as of 17/12). This reads, without changing anything:

- the power plan's USB selective suspend, plugged in (AC) and on battery (DC): `powercfg /query`
- for the USB root hubs and the 0.05 boards (Espressif VID 303A) and FTDI interfaces: the device's own power saving
  in the registry (`Device Parameters`: SelectiveSuspendEnabled / EnhancedPowerManagementEnabled, and
  `PnPCapabilities` without the 0x10 "don't allow power off" flag = "Allow the computer to turn off this device")

Registry value names for power saving vary by Windows build: a value that isn't there reads as unknown, not as off.
Confirm on the gig PC. Everything that reads the OS goes through `output.ftdi.Probe`, so tests give a fake one.
"""

from __future__ import annotations

import re
import subprocess
from typing import Any

from .output.ftdi import USB, USB_SUBGROUP, USB_SUSPEND, Probe

FIX = ("Control Panel › Power Options › Change plan settings › Change advanced power settings › USB settings › USB "
       "selective suspend setting = Disabled (Plugged in and On battery); Device Manager › Universal Serial Bus "
       "controllers › each USB Root Hub (and the node's USB device) › Power Management: untick 'Allow the computer to "
       "turn off this device to save power'. See the manual: Troubleshooting › USB drops.")
WATCH = ("ROOT_HUB", "VID_303A", "VID_0403")  # root hubs, Espressif (0.05 boards), FTDI (Open DMX)
NO_POWER_OFF = 0x10  # PnPCapabilities: CM_DEVCAP_... "don't allow the computer to turn this off" (24 = 0x18 is usual)


def parse_powercfg(text: str) -> dict[str, bool | None]:
    """{ac, dc}: True = USB selective suspend on, False = off, None = not in the output."""
    out: dict[str, bool | None] = {}
    for key, label in (("ac", "AC"), ("dc", "DC")):
        m = re.search(rf"Current {label} Power Setting Index:\s*0x([0-9a-f]+)", text, re.I)
        out[key] = None if m is None else int(m.group(1), 16) != 0
    return out


def powercfg_text(probe: Probe) -> str | None:
    if probe.platform != "win32":
        return None
    try:
        r = subprocess.run(["powercfg", "/query", "SCHEME_CURRENT", USB_SUBGROUP, USB_SUSPEND], capture_output=True,
                           text=True, timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout


def _device_power(probe: Probe, key: str) -> bool | None:
    """One USB device instance: True = Windows may power it down, False = not, None = can't tell."""
    params = probe.reg_values(rf"{key}\Device Parameters") or {}
    vals = [params[k] for k in ("SelectiveSuspendEnabled", "EnhancedPowerManagementEnabled") if k in params]
    inst = probe.reg_values(key) or {}
    caps = inst.get("PnPCapabilities")
    if isinstance(caps, int) and caps & NO_POWER_OFF:
        return False  # "Allow the computer to turn off this device" unticked
    if vals:
        return any(bool(v) for v in vals)
    return None


def check(probe: Probe | None = None, powercfg: str | None = None) -> dict[str, Any]:
    """{result: pass | warn | unknown | skipped, plan: {ac, dc}, devices: [{device, power_off}], detail, fix}."""
    probe = probe or Probe()
    if probe.platform != "win32":
        return {"result": "skipped", "detail": "Windows only", "plan": {}, "devices": [], "fix": ""}
    plan = parse_powercfg(powercfg if powercfg is not None else (powercfg_text(probe) or ""))
    devices: list[dict[str, Any]] = []
    for dev in probe.reg_subkeys(USB) or []:
        if not dev.upper().startswith(WATCH):
            continue
        for inst in probe.reg_subkeys(rf"{USB}\{dev}") or []:
            devices.append({"device": f"{dev}\\{inst}", "power_off": _device_power(probe, rf"{USB}\{dev}\{inst}")})
    on = [f"power plan ({', '.join(k.upper() for k in ('ac', 'dc') if plan.get(k))})"] if any(plan.values()) else []
    on += [d["device"] for d in devices if d["power_off"]]
    if on:
        return {"result": "warn", "plan": plan, "devices": devices, "fix": FIX,
                "detail": "USB power saving is on: Windows can switch a node or DMX interface off mid-gig ("
                          + "; ".join(on[:4]) + (f"; +{len(on) - 4} more" if len(on) > 4 else "") + ")"}
    if all(v is None for v in plan.values()) and not any(d["power_off"] is False for d in devices):
        return {"result": "unknown", "plan": plan, "devices": devices, "fix": FIX,
                "detail": "couldn't read the USB power settings"}
    return {"result": "pass", "plan": plan, "devices": devices, "fix": "", "detail": "USB selective suspend off"}
