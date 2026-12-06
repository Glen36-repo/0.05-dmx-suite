# 0.05 DMX Suite — v21 brief: MIDI outputs (gear, device profiles, stored messages) (04/12/2026)

Repo: Glen36-repo/0.05-dmx-suite. Builds on main after v20. Plan before writing code (`docs/v21-plan.md`). Rules unchanged.

Why: on 04/12 the HX Stomp override buttons took raw MIDI typed into `panels.yaml` (`{type: pc, port: HX, channel: 4, number: 5}`) and there was nowhere in the app to see or edit them (no MCP tool for panels either). The channel, the PC number and which preset it is lived only in Glen's head and the MIDI Map Sheet. Inputs already have a home (inputs.yaml, MIDI page tiles, MIDI Seen); outputs don't. v21 gives MIDI out the same: named gear, named messages, one place to map and store them, picked by name everywhere.

The app is for general use (not just the 0.05 rig): nothing is hard-coded to HX Stomp / Kemper. Gear types come from **device profiles** that are data, so a band with an Axe-FX, Quad Cortex or a digital mixer gets the same helpers.

---

## A. Gear (named MIDI targets)

- A1. New show file `outputs.yaml` (beside `inputs.yaml`, per show): `gear:` entries, each `{name, port: <MIDI out alias>, channel, profile, colour}`. E.g. `hx: {name: HX Stomp, port: HX, channel: 4, profile: line6_hx_stomp}`.
- A2. Gear on the same port and channel as other gear, or on a channel that a mapped input uses on a radio MIDI node (all-to-all), raises a warning: it would also answer that traffic.
- A3. A gear's port missing (node offline, USB unplugged) shows on its tile and in alerts once, not per message (as v18).

## B. Device profiles (not locked to one setup)

- B1. A profile is a YAML file describing how a piece of gear is addressed: name, maker, default channel, and **message helpers**, each a small form (fields) and the bytes it makes, e.g.
  ```yaml
  id: line6_hx_stomp
  name: Line 6 HX Stomp
  helpers:
    preset:   {fields: {bank: 1-42, slot: [A, B, C]}, pc: "(bank - 1) * 3 + slot"}
    snapshot: {fields: {n: 1-3}, cc: 69, value: "n - 1"}
  ```
  Expressions are a small safe arithmetic language (fields, + − × ÷, integer); no code.
- B2. Bank select for gear with more than 128 presets: a helper may send `cc0` / `cc32` (MSB / LSB) before the PC, with the profile saying which (Axe-FX and others need this).
- B3. Built-in profiles ship in the app (read-only): **generic** (raw PC / CC / note), **Line 6 HX Stomp** (formula confirmed on the unit 04/12/2026: 02C → PC 5, 03A → PC 6), **Line 6 Helix / HX Effects**, **Kemper Profiler** (performance + slot; confirm (performance − 1) × 5 + slot − 1 against Kemper's manual), **Fractal Axe-FX III / FM3 / FM9** (preset number with bank select), **Neural DSP Quad Cortex**, **Boss GT / Katana**, **Strymon** (generic PC/CC with names). Each built-in carries a `confirmed:` note; unconfirmed formulas show "check against your manual" in the editor.
- B4. User profiles: copy a built-in or start blank in the app (profile editor: fields, formula, preview "02C → PC 5"), saved in the user's settings folder so they work in every show; export / import a profile file to share with other bands.
- B5. A gear with no profile = generic. Changing a gear's profile keeps its stored bytes (messages store the bytes; the helper fields are kept alongside for editing).

## C. Stored messages

- C1. Each gear holds `messages:` — named, one or more parts (same parser as Override `midi:` / `send_midi`, up to 16 parts, `delay_ms`): e.g. `blink: {name: 02C Blink Bass, helper: preset, fields: {bank: 2, slot: C}}` (bytes worked out by the profile), or raw `parts: [{cc: 69, value: 1}]`. Port / channel come from the gear unless a part overrides them.
- C2. **Learn**: pick a gear message, press Learn, send the message from the gear's own controller (e.g. an FCB1010 switch); the next message seen on that gear's channel is stored. Also from the MIDI Seen list: "Save as output message".

## D. Used by name everywhere

- D1. Override `midi:` part may be `{send: hx.blink}` (gear.message). Override widget editor: Type MIDI → pick gear → pick message (raw stays available).
- D2. Inputs `send_midi` Does item accepts `{send: hx.blink}` too.
- D3. **Setlist option**: a song may send gear messages on song start: `send: [hx.blink, kemper1.perf3]`. Off unless set per song; a setlist-level switch "Send gear messages on song change" (default on when any song has `send:`) so it can be turned off for a rehearsal.
- D4. Renaming a message updates every reference (store rename, like palettes / points). Deleting one that's used is refused with the list of users.
- D5. Existing raw `midi:` blocks keep working unchanged. A one-off "convert" offers to turn raw parts that match a gear's port + channel into gear messages (the 0.05 HX panel is the first case).

## E. MIDI page: Outputs

- E1. An **Outputs** section on the MIDI page, laid out like the v16 input tiles: one card per gear (name, profile, port, channel, online / offline); its messages as tiles that light when sent, with count tonight and last sent; tap = Test send.
- E2. Side panel: edit gear (port, channel, profile), add / edit / reorder messages via the profile's helper form, Learn, and where each message is used (panels, inputs, setlist).
- E3. Gig lock: tiles still send; editing refused.

## F. Claude / MCP

- F1. `list_midi_outputs` (gear, profile, messages with bytes, where used, last sent), `save_midi_output(gear, message?, value_yaml)`, `rename_midi_output`, `delete_midi_output`, `list_device_profiles`, `save_device_profile`.
- F2. `send_midi_output(gear.message)`: a live action like an Override press — **allowed under gig lock** (decision 4); logged in Monitor as "from Claude".
- F3. Panels: `get_panels` / `save_panel` (today Claude has to use save_item kind `panels` blind).

## Tests
- outputs.yaml / profile parse and validate; expression language (no names outside the fields, integer only, range checks).
- Built-in helpers: HX 02C → 5, 03A → 6; Kemper formula; Axe-FX preset 300 → CC0 / CC32 + PC.
- `{send: gear.msg}` in Override, send_midi and setlist resolves to the same bytes as the raw form.
- Setlist send on song change; setlist switch off sends nothing.
- Duplicate port + channel warning; rename / delete with references; old raw panels load unchanged.
- Learn stores the next message on the gear's channel only.
- send_midi_output works under gig lock; save / delete refused under it.

## Acceptance (on the rig)
- HX Stomp gear on ch 4 with 02C / 03A messages; Override buttons pick them by name; HX switches.
- Learn a Kemper performance from GTR A's board; the stored message sends the same PC.
- A setlist song change sets the HX preset; with the setlist switch off it doesn't.
- A user profile made in the editor (e.g. a copy of generic with a custom formula) works in a second show.

## Decisions (04/12/2026)
1. Setlist songs can send gear messages on song start — **yes, as an option** (per song, with a setlist on / off switch).
2. `outputs.yaml` lives per show, like `inputs.yaml` — **yes**.
3. Helpers via device profiles that are data, built-ins for common gear (HX, Helix, Kemper, Axe-FX, Quad Cortex, Boss, Strymon) and user profiles, so it isn't locked to Glen's rig — **yes**.
4. Claude may send a stored message under gig lock (live action, like an Override press) — **yes**.

## Also found on the rig 04/12/2026 (check in v21 or later)
- A MIDI node plugged into the laptop's USB keeps dropping offline: opening its COM port resets the AtomS3 (USB CDC), and the app's USB scan opens it. Don't open a MIDI node's port, or open it without toggling DTR / RTS.
- The FCB1010 MIDI node dropped offline about every 15 s while on its own power; cause not found.

## Open
- Which built-in profiles' formulas can be confirmed before release (only HX Stomp is confirmed on hardware); ship the rest marked "check".
- Do user profiles also travel inside the .dms show file when used, so a show opened on another laptop still works? (Suggest yes: copy used profiles into the show.)
