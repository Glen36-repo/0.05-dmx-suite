# Safety and troubleshooting

## Safety rules (always on)

- **No background glow:** a light that isn't part of the current look is fully off.
- **Haze** only comes from the Haze controls, never from scenes or shows.
- **Grand master** changes brightness only, never position or colour choice.
- **Moving-head limits**, exclusion zones and **room zones** (no calibrated head's beam passes through them, e.g. the audience at eye height) from the rig file are always kept to.

## Alerts and banners

When something drops out (a MIDI interface unplugged, a DMX output down, a node offline or weak, an engine fault) a banner appears over the top of the page and the laptop beeps. Banners lie over the page, so buttons never move under your finger. A receiver that has missed 3 heartbeats (3 s) turns amber and shows **late** in the status strip and on Setup, with no banner: a busy radio loses the odd heartbeat. It's offline (red, with a banner) only after 5 missed (5 s).

- **✕** dismisses a banner. It stays hidden while the problem lasts and comes back only if the device recovers and then drops out again
- **10 min** hides it for ten minutes; the alerts list also has 1 hour and the rest of the gig
- banners clear by themselves when the problem is fixed
- **Critical** alerts (engine fault, a DMX output down, every output lost) can only be minimised (**–**) to the red bell while the fault lasts
- the **bell** shows how many alerts are open and opens the alerts list: time, device, message and state
- **Not using this today** mutes a device's alerts for this rig config (greyed in the status strip); switching rig clears it
- **Quiet** (in the alerts list): only critical alerts make banners; the rest go quietly to the list
- **Sound** (in the alerts list, from 20/12/2026): **Off**, **Critical only** (the default) or **All**. Critical = no DMX going out (an output down, every output lost, the engine) or a node offline for over 30 s; with gig lock on only these beep. With **All**, other alerts beep once they're still bad after 10 s (back within 10 s = no beep). Weak signal and the haze duty alert never beep or show a banner: they're on the bell and in the list. Open DMX running slow beeps only under 50 % of its frame rate for 10 s. A pedal can switch the sound off and back (MIDI action `alert_mute_toggle`); Claude: `set_alert_sound`, `mute_alert {device}`
- a device that drops out 3 times in 5 minutes is **unstable**: one banner (no beep), then it stays quiet until it's been steady for 5 minutes (at the 19/12 gig an unnamed receiver did this 359 times and beeped all night)
- a receiver known only by its MAC asks once: **Name it** (Monitor › Setup › 0.05 nodes › Rename…) or **Ignore** (it never alerts again, on any rig; kept in `alerts.json` in app data)

Every alert is kept in the gig log (`logs/alerts-YYYY-MM-DD.jsonl` in app data), and Claude can read the list.

## Lists while the show is live

Pages update live (signal, state, MIDI heard) without closing a dropdown you have open or clearing a field you're typing in. If a list's choices change while you're in it (a device plugged in, a group added), it updates once you've picked or clicked away.

## When something goes wrong

| What you see | What it means | What to do |
| --- | --- | --- |
| The software runs but **the rig is dark** | | Monitor page, DMX out: **No frames** = nothing goes out that interface (check the routing table and the device); **every channel is 0** = MASTER, blackout, grand master or the look; values going out = the cable, the fixture's DMX mode or its address. See [Monitor](monitor.md). A USB DMX (Open DMX) interface can't report the DMX line itself: "ok" means the USB side is taking frames. Lights dropping to auto / sound mode = no valid DMX reaching them: use **Rig not responding** on the Monitor page, which runs the interface checks (latency timer 1 ms, port not held by another program, USB power saving off) and the break-method cycle test |
| A pedal or pad **does nothing** | | Monitor page, MIDI in: no event = the port or cable; *unmapped* = map the named input (Learn); an action listed = check what that action does |
| Amber **missing: Stage DMX (…)** | A USB interface the rig uses isn't plugged in | Plug it in, or Setup > Plugged in: **Use this instead** on another one (works under gig lock) |
| **Layout: … in the same place** | Lights share a spot, so spatial effects show them the same | Layout page: move them apart |
| Status bar: **Engine: fault** | Something in the current scene or show couldn't be drawn; the static look is on | Pick another scene or show; check the log |
| Status bar: **Show files: running the last good version** | A show file has a mistake; the version from before the last change is running | `dmx-suite check` names the file; fix it or restore it from the Files tab |
| "made by a newer 0.05 DMX Suite" | A show file was saved by a newer app | Update the app, or restore the file from `.backups` |
| An output or MIDI device "unplugged" | Cable or USB dropped | Plug it back in; it reconnects by itself (a new COM number doesn't matter: it's known by its serial number) |
| **Lost the connection to the lighting laptop** (phone or window) | Wi-Fi dropped, or the laptop is asleep | Nothing: the lights keep running and the screen reconnects by itself |
| Status bar: **Show file … read-only** | The `.dms` is open in the app on another computer | Close it there, or work on that computer |
| A "(recovered DD-MM-YYYY).dms" file appeared | The app stopped before a change reached the show file; the change was kept in that file | Open it if you want that change, or delete it |
| Status bar: **Show file: couldn't save** | The `.dms` couldn't be written (disk, OneDrive busy) | The change is kept on the laptop and saved with the next one; check the disk and OneDrive |
| A phone says **wrong PIN** then **wait** | Five wrong PINs in a row | Wait 30 s; the PIN is set on the laptop's Setup page |
| Status bar: **node firmware … is older** | The node runs firmware 0.1 | It still works; flash firmware 0.2 for fallback on every universe and the radio fixes (`firmware/README.md`) |
| Status bar: **development pairing key** | The node was built without the band's key | Rebuild and flash it with `PAIRING_KEY` set; until then, any other development build nearby can join |
| Every light went to full white by itself | The receivers have heard nothing from the main node for 60 seconds (firmware 0.5), so they light the stage; the haze machine stays off | Check the main node has power. The lights go back to the show as soon as it's back. Packing up: switch the lights or receivers off first |
| A receiver blinks purple | It lost the node and is looking on every radio channel | Wait about 15 s; if it doesn't find it, check the node is on and the pairing key matches |
| Claude says **Refused: …** | The app turned the call down (gig lock, a missing setting, a step out of order) | The reason follows *Refused:*; fix that and ask again. Only a malformed call shows a bare error |
| Node shows **no reply from node, retrying (n)** after the Atom resets | The node rebooted when the port opened, or the port went stale | Nothing to do: the link asks for status every 0.5 s and reopens the port after 3 s, then 6, 12, 24 s; a known MAIN is given 15 s to answer and is added as a live output when it does. Still nothing after a minute: unplug and replug |
| Node shows **no reply from node: unplug and replug it** | The port was reopened twice and the board reset (DTR / RTS) once, and it still didn't answer | Unplug the node's USB and plug it back in. Then see [USB drops](#usb-drops) |
| Node shows **gone from USB (Windows removed it)** | Windows took the device off its USB list (power saving, a brownout, a bad cable or hub) | Unplug and replug it. See [USB drops](#usb-drops) |
| Alert: **USB power saving** | The start-up check found USB selective suspend, or a USB hub / node allowed to power off | Do the fix in the alert (below), then restart the app |
| Alert: **reset by a brownout: check USB power / hub** | The node's supply dipped and it restarted | Another USB port (on the laptop, not a hub), a shorter / better cable or a powered hub |
| Claude says a tool **doesn't exist**, or `get_guide` starts with **WARNING: the app was updated** | The Claude app is still running the tools from before the 0.05 DMX Suite update | Quit the Claude app completely (tray icon too) and start it again: it starts the 0.05 tools fresh. `get_guide` shows `Build: tools … app …` and both should match |
| **DMX Suite is already open** | The app was started again while it was running | Nothing: the running window comes to the front. If you opened a different show file it asks **Switch to …?**; No keeps the show that's running. Only one copy runs per laptop |
| Banner: **COM4 held by 0.05 DMX Suite.exe, PID …** | Another program has the port; here, a second copy of the app | **Close the other copy** (asks first, then closes only that copy). Another program named: close it yourself |
| Output refused: **COM… is a 0.05 node (MAIN), not a USB DMX interface** (or the reverse) | The node's COM port was picked for an Open DMX output, or the reverse | Pick the right device: Setup › Outputs. At start-up such an output isn't opened and the log says why |
| A receiver died mid-gig | | Switch on a spare; Setup page: **Replace with spare…** on the dead one. The spare takes its name and universe |

## USB drops

At the 18/12/2026 gig the MAIN node and the Open DMX dropped off USB; MAIN only came back on a replug. Windows USB power saving is the usual cause. Turn it off on the gig laptop:

1. Control Panel › Power Options › Change plan settings › Change advanced power settings › **USB settings › USB selective suspend setting**: Disabled, for **Plugged in** and **On battery**
2. Device Manager › Universal Serial Bus controllers › each **USB Root Hub** (and the node's own USB device): Properties › Power Management, untick **Allow the computer to turn off this device to save power**
3. Restart the app: the start-up check runs again and the alert clears

Monitor › **USB** shows the power check, each node's last reset reason and the last 50 USB arrive / remove events (also in the log, `usb arrive` / `usb remove`). What the reset reason means:

- **POWERON**: switched on or plugged in
- **USB** / **SW**: reset over USB (the app's DTR / RTS reset, or opening the port)
- **BROWNOUT**: the supply dipped: cable, hub or port
- **PANIC**, **WDT**, **TASK_WDT**, **INT_WDT**: the firmware crashed or locked up: send the log

## Log file

`%LOCALAPPDATA%\0.05 DMX Suite\logs\dmx-suite.log` (the last five are kept). An unhandled error in any part of the app is written here as `CRITICAL … unhandled exception` with its traceback.

The first line of each start is `start-up: PID …, show …, instance lock …`: which process ran, which show it opened and whether it was the only copy (`taken`, `stale lock from PID n cleared`, or `not taken` in the simulator).
