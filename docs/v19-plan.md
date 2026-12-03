# v19 build plan (03/12/2026)

Brief: `docs/v19-brief.md` (PR #54). Base: `main` **after PR #53** (radio node on USB isn't a new interface; MCP `device_id`), which is still open: it merges first, then v19 builds on it. Rules unchanged: no DMX output path changes beyond which driver carries which universe.

## The finding that changes A4 (read first)
Checked in `firmware/src/node/main.cpp`: a node **broadcasts every universe it is sent** (keep-alive for 10 s after the last frame, plus any universe with a stored fallback look) **and always its own universe** (`my_universe`, default 0): in FALLBACK mode, which is how it boots and where it goes 2 s after the laptop stops, it sends the fallback (black if none) on its own universe at 40 Hz whether or not the laptop ever opened its port.

So:
1. **Two nodes on different universes: no firmware change needed.** The app sends each node only its universes, sets each node's own universe (ASSIGN to the node itself) to one it carries, and stores fallback looks only for its universes.
2. **A spare that is "not sending" is not possible on 0.4.** A powered second node broadcasts its own universe (black at boot) and fights whoever carries it: receivers on that universe flicker between the two. This is true today too, with any second MAIN board powered. A real spare needs **firmware 0.5**: a node stays radio-silent on a universe until the laptop has sent it that universe or it holds a fallback look for it (own universe no longer special on the radio; the wired DMX socket keeps it), plus a "clear fallback" message so a demoted node forgets its looks.
3. Receivers report to every node in range, and every node relays MIDI_MSG: **with two nodes on USB the app hears every MIDI node message twice and would send laptop MIDI twice** (MIDI nodes dedupe by sender MAC). The app takes MIDI in and sends MIDI out through **one node only** (the primary: the one carrying universe 0, else the first by MAC) and merges the receiver lists by MAC.

Proposal: A4 is its own part (D) after the bench check, with firmware 0.5 for the spare. Parts A–C (nodes need no setup, two sections, remembered nodes, MIDI out switch, MIDI in, parallel running, MCP) need no firmware change.

## Answers / where the brief needs a call
| Point | Answer |
|---|---|
| Node on USB with no `outputs:` entry (A2, B) | The device registry already lists serial ports with their USB serial number; an ESP32-S3 node's is its MAC. For each serial port with Espressif's VID (0x303A) that isn't an interface the rig uses, the app opens a `NodeSerialDriver` on it and waits ~2 s for its announce: a `DMX_TX` heartbeat keeps it as an output (by MAC, re-found on any COM port); a receiver / MIDI node on USB is closed again (PR #53's row); no answer: closed, offered nowhere (a USB board without our firmware is an interface question, not ours). `rebuild_outputs` gains these "found" node drivers beside the rig's `outputs:`. |
| Old rigs with `driver: node` (B) | Load unchanged: that entry's node is used as today (by its port / device) and is not opened a second time when found by MAC. Test with the shipped placeholder and a `driver: node` rig. |
| "New" state goes (A2) | `health.State.NEW` (unnamed) is dropped: unnamed = online, the name defaults to the MAC end. The Setup spare-swap (`replaceNode`) used "new" to find spares: it now offers boards heard but not remembered in the rig. |
| Remembered nodes (A3) | Rig `nodes:` entries gain `type` (node / receiver / midi), and `universe` (receiver), `din_out` (MIDI node, v18), `universes` (node on USB, part D). Written on first sight (`App._remember_node`, one backed-up store change per new board; several boards seen together = one change). Gig lock: kept in memory, rows say "not saved yet", written when the lock goes off. **Forget** removes the entry (one change) and the health record, so its missing alert clears. The missing alert is the existing one (expected node offline). No format bump: older apps read `mac` / `name` and ignore the rest. |
| Per rig or per laptop (Open 1) | **Per rig, as written.** The rig file travels with the show (OneDrive), so another laptop running it knows the boards; a board in two rigs is two entries. Assumed. |
| Receiver universe default 0, selectable (A2) | As today (unnamed receiver outputs 0). The row's universe picker = ASSIGN with the current name (or none). |
| Laptop MIDI out switch (A5) | Rig `node_midi_out: false` (missing = on; top-level rig keys are read leniently, no format bump). Off: the `0.05 MIDI Out` virtual port returns None (not listed, not openable), so Setup › Devices doesn't offer it; `_send_midi` to it returns "off in Setup" as a note, not a warning (no toast, no alert, Monitor line "not sent: off in Setup"); the "no MIDI node playing" alert is suppressed. On: the port is always opened (no tick or alias needed; alias still optional). |
| MIDI in from nodes always open (A6) | Already true: node MIDI goes `midi_bridge` → `router.handle_mido` directly, never through `MidiInputs`' port list. **Rename**: inputs and Seen rows that name a node's port (`port: 0.05 MIDI FCB`) are rewritten to the new name in the same change as the rename (inputs.yaml, rig `midi_aliases`), so they follow the board, not the text. Most node inputs don't name a port (channel only) and are unaffected. |
| Firmware older than the app (A2) | "Update" badge on the row when below `MIN_NODE_FW` (0.2) or, for MIDI out, below 0.4; never a blocker. |
| Radio channel with two nodes (Open 2) | The app already sends the rig's `radio_channel` to a node on connect (`setup_node`); it will do so for every node on USB, so both sit on the rig's channel. A rig without `radio_channel` with two nodes: the second is moved to the first's channel (from its STATUS) and Setup says so. |
| A4 second node (bench first) | See the finding. Bench on 0.4 before part D: two nodes, each sent a different universe by the app (Monitor › test), receivers on both — loss and frame rate per universe for 5 minutes; then power a third node with nothing sent and watch universe 0 flicker (expected). Results in `firmware/README.md`. |

## Parts (each its own branch / PR, stacked)
**A. Nodes need no setup** (`v19-a-nodes`): found-by-MAC node drivers; no "new" state, no "assign it?" for our boards; remembered nodes with Forget and gig-lock deferral; Setup › Devices in two sections (Interfaces unchanged; 0.05 nodes: name, type, firmware + update badge, signal, universe / DIN OUT, identify, forget, "also on USB"); receiver universe picker. Files: `app.py` (`_found_nodes`, `_remember_node`, `forget_node`, `devices_view` sections), `devices.py` (Espressif VID), `node/health.py` (no NEW), `rig.py` (node entries), `cli.py` (node drivers from the registry), `web/static/js/views/setup.js`, `index.html`, `i18n/en.json`.
**B. MIDI** (`v19-b-midi`): laptop MIDI out switch; `0.05 MIDI Out` always open when on; rename rewrites port references. Files: `node/midi_bridge.py`, `midi/outputs.py`, `app.py`, `rig.py`, Setup view.
**C. Parallel running + MCP** (`v19-c-parallel`): `list_outputs` / `check_outputs` / Monitor / alerts name the path per universe (interface or node, "wired backup" when both); `list_devices` → `interfaces` and `nodes`; `set_device(node:<MAC>, alias, universe | din_out)`; `forget_node(mac)`; `set_node_midi_out(on)`; `node_health` adds remembered / forgotten, universes per node, MIDI out on / off.
**D. Second node** (`v19-d-two-nodes`, after the bench, with firmware 0.5): per-node universe sets (rig `nodes[].universes`; default the first node carries all), free universes offered, same universe refused with the reason, spare with one info alert; one primary node for MIDI in / out; receivers merged by MAC; firmware 0.5 radio-silent rule + clear fallback, protocol v1.3, host check.

## Tests
- A: a keyed node on a fresh rig appears, sends and is remembered with no assign call; gig lock defers the write ("not saved yet"), written on unlock; missing → alert; Forget → alert gone, rig updated; node on USB with no `outputs:` entry sends; old `driver: node` rig loads and sends once (not twice); receiver / MIDI node on USB not opened as an output; unnamed node is online, not "new"; Setup Playwright: two sections at 1280 / 390.
- B: switch off → no `MIDI_SEND`, port not offered, mapped send says "off in Setup" with no alert; node-to-node MIDI still passes (sim); on → port open without ticking; rename keeps inputs (port rewritten).
- C: interface + node on one universe both send, shown as wired backup; MCP fields and tools.
- D (later): free universes, same refused, spare + one info alert, MIDI once with two nodes (sim with two links), firmware host check for the silent rule.

## Acceptance (brief) — here vs Glen
| Item | Here | Glen |
|---|---|---|
| Fresh rig, 8 boards, nothing touched | sim + Playwright | the rig |
| Unplug a receiver → missing names it; Forget clears | sim | the rig |
| USB DMX on U1 + nodes on U0 through a song | sim (two drivers) | the rig |
| MIDI out Off: Override CC 40 does nothing; FCB → HX works | sim | the HX |

## Decisions (03/12/2026, Glen)
1. Remembered nodes are per rig — yes.
2. A4 moves to part D (after the bench, firmware 0.5); A–C ship first with one node on USB — yes.
3. With two nodes, MIDI in / out go through one primary node — yes.
4. A USB board that doesn't answer as a 0.05 node within 2 s is left alone — yes.

## Open items (were assumed; answered above)
1. Remembered nodes are per rig — assumed (brief).
2. A4 moves to a later part D with firmware 0.5 (spare needs it); A–C ship first with one node on USB — assumed.
3. With two nodes, MIDI in / out go through one primary node — assumed.
4. A board on USB that doesn't answer as a 0.05 node within 2 s is left alone (not offered as anything) — assumed.
