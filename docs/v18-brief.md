# 0.05 DMX Suite — v18 brief: MIDI out through the nodes + Send MIDI from an input (02/12/2026)

Repo: Glen36-repo/0.05-dmx-suite. Save as `docs/v18-brief.md`. Builds on v17 and main after PR #49 (v16 + firmware 0.3 MIDI bridge). Plan before writing code (`docs/v18-plan.md`). Rules unchanged.

Why: firmware 0.3 brings MIDI in from a wireless MIDI node, but nothing goes out. Glen wants the laptop to drive the HX Stomp (and later other gear) over the radio: an Override that sends CC 40, and a pad or pedal that, when it arrives, also fires several MIDI messages out. Today an Override's `midi:` needs a real MIDI output port, and the only one on the laptop is Microsoft GS Wavetable Synth ("port must name a MIDI output (its alias in Setup)").

Two parts, each its own PR:

* A. MIDI out through the nodes (firmware 0.4 + app)
* B. Send MIDI — an input can send one or more mapped MIDI messages out

## A. MIDI out through the nodes

### A1. Path
Laptop → USB → MAIN node → radio (broadcast) → every MIDI node whose DIN OUT source includes the laptop → its Unit MIDI DIN OUT → HX Stomp (or whatever is plugged in).

Glen's call (02/12): no picking a node. The laptop sends once; each MIDI node decides by its own DIN OUT source setting whether to play it. Different gear is kept apart by MIDI channel, not by node.

### A2. Protocol (firmware 0.4.0, protocol v1.2)
* USB, laptop → node: `MIDI_SEND` (0x0A): length, MIDI bytes (1..MIDI_MAX, whole messages only, no running status).
* Radio: `MIDI_TO` (0x12): header, seq, target MAC, len, data. v18 always sends target `FF:FF:FF:FF:FF:FF` (all); the field is kept so per-node targeting can be added later without a protocol change. Sent `MIDI_REPEATS` (3) times with one seq, repeats dropped by the receiver's existing dedupe, as MIDI_MSG does.
* Existing `MIDI_MSG` (0x11) is unchanged. A 0.3.0 MIDI node ignores the unknown kind 0x12, so mixed firmware is safe; it just won't play laptop MIDI.
* A MIDI node plays `MIDI_TO` on its DIN OUT when its DIN OUT source is Laptop or Both (and the target is broadcast or its MAC). It does not send it back up as MIDI in, and does not re-broadcast it (no loops).
* No `ACK` (fire and forget, like MIDI_MSG). Each MIDI node counts `midi_out_sent` / `midi_out_dropped` (ring full) and reports them in STATUS.
* Update `docs/PROTOCOL.md`, `proto.h`, `protocol.py` and the firmware / Python protocol match test.

### A3. MIDI node DIN OUT source
Per MIDI node: Laptop, Other MIDI nodes (today's behaviour: pedal board → HX Stomp with no laptop), Both or Off. Default Both. Stored in the node's flash via `ASSIGN`-style config and in the rig file; set from Setup › Devices and `set_device`. On the MIDI node, the laptop's messages and the radio thru share the one 256-byte out ring; whole messages only, so they never interleave mid-message.

### A4. App
* One MIDI output for the radio: `0.05 MIDI Out`, present whenever a 0.4 node (MAIN) is connected. It shows in Setup › Devices, `list_devices` (kind `midi_out`, driver `node`), `set_device` (alias, e.g. "HX"), `midi_outputs:` in the rig.
* Anything that sends MIDI today (Override `midi:` parts, Monitor test send, part B) can pick it like any other output; `midi/outputs.py` gets a node-backed port alongside mido ports.
* Monitor › MIDI out logs it like other outputs; `monitor_midi direction=out` shows port `0.05 MIDI Out`.
* If no MIDI node with Laptop / Both source is online, sends are dropped, counted, and raise one amber alert ("No MIDI node is playing laptop MIDI: MIDI out not delivered"), not one per message.
* `node_health`: per MIDI node `midi_out_sent`, `midi_out_dropped`, DIN OUT source.
* Setup › Devices: Send test on `0.05 MIDI Out` (note 60 vel 100 ch 1, off after 300 ms; channel / note editable).

### A5. Bench first
* Confirm the Unit MIDI OUT pin (G2 assumed from M5Stack's pin map) and the BYPASS / SEPARATE switch position that lets the Atom drive DIN OUT; record both in `firmware/README.md`.
* HX Stomp MIDI IN is a 3.5 mm TRS jack, not 5-pin DIN: needs a TRS-to-DIN adapter of the right type. Confirm Line 6's TRS type before buying.
* Set the HX Stomp's MIDI receive channel so it only answers what's meant for it.

### A tests
* Protocol round trip (`MIDI_SEND` / `MIDI_TO` packing) in Python and the C++ host check (CI).
* Router: Override part with port `0.05 MIDI Out` → one `MIDI_SEND` frame with the right bytes; no eligible MIDI node online → dropped + one alert.
* Node sim: broadcast `MIDI_TO` is played by Laptop / Both nodes and ignored by Other-nodes-only / Off nodes; repeats played once; laptop MIDI never comes back as input.
* DIN OUT source setting round-trips (rig file, `set_device`, node STATUS).

### A acceptance (on the rig)
* Press an Override button set to CC 40 on `0.05 MIDI Out` → the HX Stomp does its CC 40 thing.
* Send test from Setup → the HX Stomp's MIDI monitor / footswitch reacts.
* FCB node set to Other MIDI nodes / Off: laptop MIDI doesn't come out of it; HX node set to Both: it does.
* FCB1010 → MIDI node → HX Stomp still works with the laptop off (Other MIDI nodes thru).
* 50 sends in a row: none lost at band-room distance; latency laptop → DIN OUT under 10 ms typical (log it).

## B. Send MIDI from an input
An input (pad, pedal, any MIDI in) can also send one or more MIDI messages out, alongside whatever else it does.

### B1. New Does item `send_midi`
* Params: `messages` — a list of up to 16 parts, the same shape the Override `midi:` block already uses (`busk_midi.parse_midi`): `type` note / cc / pc, `port` (output alias), `channel`, `number`, `value`; cc `off`.
* Extra per part:
  * `value: pass` — use the incoming velocity (note in) or value (CC in) instead of a fixed value.
  * `delay_ms` 0–2000 (default 0) — so one hit can send a short sequence.
* Press sends the parts in order. Release (incoming note off, or CC back to 0) sends note off for each note part and cc `off` for cc parts, as an Override button does. PC parts send on press only.
* Several messages in one go are fine: e.g. snare → note 38 ch 1, CC 40 127 ch 1 and PC 3 ch 2, all on `0.05 MIDI Out`.

### B2. Loop guard
A message that arrives on an input within 50 ms of the app sending the same bytes out is ignored, so a thru path can't feed back. Logged once in Monitor.

### B3. MIDI page (v16 tiles)
* Side panel › Does › + Send MIDI opens a small editor: one row per message (Type, Port, Ch, Number, Value / pass, Delay) with + Add, row delete, drag to reorder, Test (sends the rows once, then the release).
* Tile's "does" line: `Send MIDI ×3 → HX` (count and port aliases).
* Gig lock: sends work; editing refused (panel read-only), as v16.

### B4. Claude / MCP
* `set_input_does(input, ['flash', {id: send_midi, params: {messages: [...]}}])`.
* `list_inputs` shows each input's send_midi parts; `monitor_midi direction=out` shows `from: <input name>`.

### B tests
* Parse / validate: 16 parts max, bad port, `pass`, `delay_ms` range; the same error text as Override for a missing port.
* Press / release order and values (note off, cc off, pc press only); `pass` velocity; delays in order.
* Several Does on one input: flash + send_midi both fire.
* Loop guard.
* MIDI replay golden still identical for maps with no send_midi.

### B acceptance (on the rig)
* Map an FCB pedal to send CC 40 127 then CC 41 0 to the HX → both arrive; release sends the CC offs.
* Map snare to flash + send note 38 with `pass` velocity to the HX → hard and soft hits arrive with different velocities while the bars still flash.

## Decisions (02/12/2026)
1. DIN OUT source default is Both — yes.
2. MIDI clock out — not in v18 (see Later).
3. Laptop MIDI with no eligible node online is dropped, not queued — yes.
4. `send_midi` is a Does item on inputs; Overrides keep their own `midi:` block; one parser shared by both — yes.
5. Loop guard window 50 ms — yes.
6. No SysEx out — yes (not needed: the HX is switched by PC / CC).
7. Part A ships before B; B also works with ordinary USB MIDI outputs — yes.
8. Laptop MIDI goes to every MIDI node whose DIN OUT source includes the laptop; no per-node picking (Glen) — yes.

## Later (not v18)
* Tempo to the HX: rather than full MIDI clock (24 messages a beat over the radio; jitter would wobble the HX's delay times), send a tap-tempo CC on each beat from the app's tempo (drums / tap). Confirm the HX Stomp's tap-tempo CC number from Line 6's MIDI table first.
* Per-node targeting (the `MIDI_TO` target field is already there).
