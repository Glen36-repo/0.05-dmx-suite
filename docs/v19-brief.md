# 0.05 DMX Suite — v19 brief: nodes need no setup; interfaces and nodes side by side (03/12/2026)

Repo: Glen36-repo/0.05-dmx-suite. Builds on main after PR #53 (radio node on USB is not a new interface; MCP `device_id`). Plan before writing code (`docs/v19-plan.md`). Rules unchanged.

Why: after flashing all 8 boards to 0.4 (03/12), Glen plugged a MIDI node into USB and was asked to "assign" it. His call: a board with the band key is already ours. Our nodes should need no setup; traditional DMX / MIDI interfaces keep their manual setup; both run in parallel.

What already works (keep): a rig holds several outputs, so a USB DMX interface and the node can both be live (different universes, or the same one as a wired backup). Node MIDI shows as ordinary ports beside USB MIDI ports. An unnamed receiver outputs universe 0; an unnamed MIDI node passes MIDI.

---

## A. Setup › Devices in two sections

### A1. Interfaces (traditional)
USB DMX interfaces and USB / DIN MIDI ports. Unchanged: manual, universe per interface, tick MIDI in / out, alias, "New ... assign it?" alert for a new one.

### A2. 0.05 nodes
MAIN (any `node` / `node_atom` board), receivers, MIDI nodes. No assign step, no "new" state, no "assign it?" alert. The pairing key is the only gate.

| Board | Automatic | Selectable |
| --- | --- | --- |
| Node (MAIN) on USB | Used as an output as soon as it answers hello | Universes it carries (A4), name |
| Receiver | Outputs universe 0 | Universe, name |
| MIDI node | MIDI in open; plays laptop MIDI and other nodes' MIDI (Both) | DIN OUT source (Laptop / Other MIDI nodes / Both / Off), name |

- Name is optional; default is the MAC ending (as the MIDI port name already does). State `new` goes; a node is online, offline or forgotten.
- One row per board: name, type, firmware, signal, universe / DIN OUT source, identify, forget. A board that is also on USB says so on its row (PR #53's row moves here).
- Firmware older than the app expects: an "update" badge on the row, not a blocker.

### A3. Remembered nodes (Glen: yes)
Every node seen in a rig is remembered in that rig file (`nodes:` — mac, name, type, universe / din_out), written on first sight, backed up like any change. A remembered node that is not heard raises the existing missing-node alert. **Forget** on the row removes it (and its alert). Gig lock: new nodes still join and work; remembering and forgetting wait until the lock is off (shown as "not saved yet").

### A4. More than one node, on different universes (Glen's idea)
- Each node on USB carries a chosen set of universes (default: the first node carries all, as today).
- A second node plugged in is offered the universes no other output carries; if none are free it is held as a **spare** (not sending) with one info alert, not an error.
- Two nodes are never allowed to carry the same universe: the second is refused with the reason.
- Receivers follow their universe as now, whichever node sends it.
- **Bench first:** two nodes on air together (same key, same radio channel) — packet loss and frame rate on each universe. If they fight, the fallback is one node carrying every universe and the second as hot spare. Record the result in `firmware/README.md` before building the UI for it.
- Check in the firmware whether the node broadcasts every universe it is sent or only its own; a per-node universe list may need firmware 0.5.

### A5. Laptop MIDI out switch (Glen)
One switch in the 0.05 nodes section: **Laptop MIDI out to the nodes: On / Off** (per rig, default On).
- Off: `0.05 MIDI Out` is not offered as an output; nothing is sent as `MIDI_SEND`; anything mapped to it shows "off in Setup" (not an error, no alert). Node-to-node MIDI (pedal board → HX Stomp) and MIDI in are unaffected.
- On: `0.05 MIDI Out` is available without ticking or aliasing it (alias still optional, e.g. "HX").
- Per-node DIN OUT source stays as the finer control.

### A6. MIDI in from nodes
A MIDI node's port (`0.05 MIDI <name>`) is always opened, whether or not the rig lists other MIDI inputs. Renaming a node keeps its named inputs and map entries (they follow the MAC, not the port name).

---

## B. Parallel running

- Interfaces and nodes are independent lists; neither blocks the other. Same universe on a USB interface and a node is allowed (wired backup) and shown as such on both rows.
- `list_outputs`, `check_outputs`, Monitor and alerts name which path a universe is going out on.
- Rig file: `outputs:` keeps interfaces; nodes on USB are found by MAC, not by COM port, and need no `outputs:` entry. Old rigs with a `driver: node` output load unchanged (upgrade test).

## C. Claude / MCP
- `list_devices`: `interfaces` and `nodes` as separate lists; `new` only ever holds interfaces.
- `set_device(device_id=node:<MAC>, alias, universe | din_out)`; `forget_node(mac)`; `set_node_midi_out(on)`.
- `node_health`: remembered / forgotten, universes carried per node on USB, laptop MIDI out on / off.

## Tests
- A keyed board appears, works and is remembered with no call to assign; gig lock defers the write.
- Remembered node missing → alert; forget → alert gone, rig file updated.
- Node on USB with no `outputs:` entry sends; old rig with `driver: node` still loads and sends.
- Second node: takes free universes; same universe refused; none free → spare + one info alert.
- Laptop MIDI out Off: no `MIDI_SEND`, port not offered, mapped sends not errors; node-to-node MIDI still passes (sim).
- Node MIDI in opens with other MIDI inputs listed; rename keeps inputs.
- Interface + node on one universe both send.

## Acceptance (on the rig)
- Fresh rig file, all 8 boards powered: lights follow on universe 0 and FCB1010 → app works with nothing touched in Setup.
- Unplug a receiver → missing alert names it; Forget clears it.
- USB DMX interface on universe 1 and nodes on universe 0 run together through a song.
- Laptop MIDI out Off: an Override set to CC 40 does nothing at the HX; FCB1010 → HX Stomp still works.

## Decisions (03/12/2026)
1. Nodes seen are remembered per rig, with Forget — **yes**.
2. More than one node on USB: allowed on different universes, never the same one; bench check first — **yes (Glen)**.
3. Receivers default to universe 0, selectable per receiver — **yes**.
4. A switch to turn laptop MIDI out to the nodes off — **yes (Glen)**.

## Open
- Does a remembered node belong to the rig (as written) or to the laptop for every rig? Written as per rig; confirm.
- Radio channel with two nodes: both must be on the same channel for receivers to hear either; who sets it?
