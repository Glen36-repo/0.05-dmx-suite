# 0.05 DMX Suite — Scope

Nov 26, 2026 · @Glen Mahony

## Purpose and goals

A general-use live lighting program for Windows: build scenes and shows on screen, run them from MIDI or OSC with no operator at the laptop, and output DMX through USB interfaces, Art-Net/sACN or the 0.05 ESP32 nodes. No subscription, no locked hardware, and the show rules are written into the software instead of worked around.

The band 0.05 is the reference setup: it replaces their Daslight 5 and LR512, and the "0.05 band" rule profile matches their rig rules.

- Everything can be done in the UI with no YAML or Claude; Claude (MCP) is an optional extra
- Run a rig live from MIDI (e.g. FCB1010, TD-25, SamplePad) or OSC with no operator at the laptop
- Automatic shows that follow the active rule profile out of the box
- Laptop talks straight to the CoreS3 node by USB serial; node handles DMX out and wireless to the receivers
- Simple enough for one person to maintain, edit and fix at a gig

Out of scope: video, timecode and audio-reactive BPM (v1, v2 and v3: v3 energy comes from MIDI only); macOS/Linux builds.

## Rig and I/O

One DMX universe (512 ch) covers the rig now; the engine supports more for phase 2. DMX addresses and channel maps to be copied from the current Daslight patch.

| Fixture | Qty | Use in software |
| --- | --- | --- |
| BeamZ MHL36 moving head | 2 | Pan/tilt, colour, gobo; speed ch 0 = fastest; MH-A tilt limit |
| LCB803 8-pixel LED bar | 4 | Per-pixel RGB (32 pixels total) |
| StarColor 72 | 2 | Colour wash |
| ~~U'King mini moving head~~ | 0 | Removed from the rig 05/12/2026 (v23 A2); the `uking_mini` type stays in the library, colour only |
| Kick-drum RGB light | 1 | Logo light, own rules |
| Smoke machine (1 ch) | 1 | Manual HAZE only |

**Inputs (MIDI):**

- FCB1010 program changes, ch 1 (via UM-ONE, later wireless)
- TD-25 drum notes, ch 10 (through the FCB1010 chain)
- SamplePad 4 via USB MIDI (phase 2, H2MIDI Pro merge)
- Guitar boards later (phase 2)

**Output:** laptop → USB serial → CoreS3 SE + Unit DMX → wired DMX + wireless TX → AtomS3 Lite receivers.

## Functional requirements

The engine enforces the rules itself in the rule layer, so no look can break them. From v2 the rules are split in two.

**Safety rules (always on, for every user; scenes can't turn them off):**

- No background glow: any channel not in the active effect is fully off (rule 4)
- HAZE is never set by scenes or auto shows; it runs only from the Haze controls (rule 5)
- Grand master scales intensity only: never pan/tilt, colour choice or haze (rule 6)
- Moving head pan/tilt limits from the active rig config are always enforced (rule 8)

**Profile rules (settings per rig config; "Generic" and "0.05 band" profiles ship):**

- MASTER owns on/off; scenes never set dimmer channels, only colour (rule 1)
- DRUM on → drum hits flash the drum lights; MASTER off → blackout but the kick light, no drum flash (rule 2, v11; see Drum flash)
- Fixtures excluded from MASTER, e.g. the kick-drum light (rule 3)
- Colour-only heads and speed-channel direction are set in the fixture definition (rule 7), e.g. a type can be colour only (the 0.05 band has no colour-only heads since v23), MHL36 speed channel 0 = fastest

The "0.05 band" profile turns on rules 1-3 with the kick light excluded from MASTER (bright most of the time, follows the active effect on bars or movers). "Generic" uses standard dimmer behaviour with no drum flash.

**Drum flash (priority feature):**

- v11: the blue **DRUM** button beside MASTER turns drum flash on. DRUM off: drum hits do nothing to the lights
- DRUM on (MASTER on): drum lights sit dark; each mapped drum hit opens them onto the playing look, then cuts (or fades over the tail) back to black; lights excluded from DRUM mode keep the look
- MASTER off: blackout except the kick light; no drum flash (was: MASTER off = drum flash, up to v10)
- Hit-to-light as fast as possible: a hit sends a DMX frame immediately, not on the next 40 Hz tick; measure total delay at rehearsal
- Pad-to-fixture map set in the MIDI map file, per show
- Velocity sets flash brightness; flash length set per pad
- Flash colour: follows the current show colour or white, per pad
- Works from the TD-25 now, the SamplePad later, triggered by the drummer
- Kick light keeps its own rules (not affected by MASTER)

**Auto shows:**

- Main band show: LOW / MID / HIGH sets, fixed-timer steps (\~60 / 40 / 20 s)
- Layers: colour + effect + movement running at once (more than two)
- Heads and colour chases synced; heads-on/bars-off and the reverse
- Heads move between positions dark; static looks (e.g. \~30 s on the kit)
- Fully random independent head moves, within limits
- Head colour mix: matching / white / contrast
- Opera show: white and incandescent yellow only, slow head scan, minimal
- Acoustic show: many colours, gently dynamic, nothing hectic

**Control:**

- FCB1010 picks show, set and MASTER; drummer triggers lights from the kit independently
- Panic/blackout and a manual override from the laptop
- Starts straight into a safe default if the laptop reboots mid-gig

**Grand master dimmer (show brightness):**

- One level (0–100 %) that scales the brightness of the whole show, independent of MASTER on/off
- Applied in the rule layer at output, so scenes never need changing; uses the dimmer channel where a fixture has one, otherwise scales its RGB values
- Sub-masters per fixture type: moving heads, LED bars, washes, kick light
- Drum flash follows the grand master, with an optional flash level of its own
- Never touches pan/tilt, colour choice or the HAZE channel
- Default levels saved per rig config (see Rig configs)
- Control from the browser UI fader, MCP, or a MIDI CC (e.g. the FCB1010 expression pedal); smooth fades, no steps

**Haze:** runs on its own controls, separate from scenes, shows, MASTER and the grand master.

| Mode | What it does |
| --- | --- |
| Off | No haze; boost still works unless the rig config blocks it |
| Manual | On while switched on (latch) |
| Pulse | Bursts of a set length at a set interval, e.g. 5 s every 2 min, to keep a steady haze |
| Boost | Footswitch: full output while held, or for a set time per press, then back to the current mode |

- Output level adjustable (machine has variable output); boost has its own level
- Safety: maximum continuous on-time, cooldown between boosts, and an auto-off timer (per rig config)
- Rig config sets the default mode, level and limits, or disables haze entirely (e.g. rooms with sensitive smoke detectors)
- Screen shows current mode, output on/off, time left on the timer and next pulse
- All haze controls mappable to FCB1010 switches via MIDI learn; Claude can change modes and settings via MCP (not during gig lock)

**Gig safety and setup:**

- Haze safety limits and timer: see Haze
- Moving head limits per rig config: pan/tilt no-go zones (audience eye level, low ceilings) saved in the rig config and enforced in the rule layer
- Setup and test page: find fixture (flash one light), channel tester, address check, node and receiver status
- Setlist mode: ordered song list, each song with its own show or cue; a pedal steps to the next song
- Tap tempo (optional): sync chases to a pedal tap or kick drum notes; fixed timers stay the default
- Simulator mode: fake MIDI in and an on-screen rig, so shows can be built and tested with no hardware

**Fixtures:**

- Import channel maps from the existing Daslight files or the Open Fixture Library
- Claude can add or edit fixtures via MCP, e.g. from a fixture manual PDF or a description of its channels
- Multiple DMX universes supported for the phase 2 receiver-per-light plan

**Rig configs:** saved setups for different rig sizes and layouts, picked at setup.

- Which fixtures are present (e.g. full rig, small rig with bars and kick light only)
- Shows adapt automatically: effects for missing fixtures are skipped or moved to what's there, no reprogramming
- Each config holds its own grand master and sub-master levels, head limits and haze settings
- Claude can create and edit configs via MCP

**Backups:** code and show files in a git repo, synced to OneDrive; any change can be rolled back

## Architecture

```
MIDI in (FCB1010, TD-25, SamplePad)     Browser UI / Claude (MCP)
              |                                   |
              v                                   v
   MIDI router  ->  Show engine  ->  Rule layer  ->  Output loop (40 Hz, 512 ch)
                                                          |
                                         USB serial / Enttec / Art-Net
                                                          |
                                                   CoreS3 SE node
                                                  /              \
                                          Wired DMX        3x AtomS3 receivers
```

Show logic lives on the laptop; the rule layer sits just before output, so no scene or effect can break the rig rules. Show files (YAML) load into the engine and the node only relays frames.

## USB serial protocol and node firmware

The laptop sends a full 512-channel frame about 40 times a second; the node only relays it. All show logic stays on the laptop.

**Frame (laptop → node):** start byte, type, length, 512 data bytes, checksum. Types: DMX frame, blackout, ping.

**Status (node → laptop):** node online, receivers online (per AtomS3), frame rate, errors. Feeds the laptop status page.

**Node health (heartbeat):** every 0.05 node, DMX and MIDI, sends a heartbeat about once a second; the laptop node relays the receivers' heartbeats over USB.

- Heartbeat holds: node name and type (DMX TX, DMX RX, MIDI), firmware version, uptime, wireless signal strength, packet loss, age of last DMX frame or MIDI message
- States: online, weak (poor signal or packet loss), offline (3 missed heartbeats)
- Health panel in the browser UI: one tile per node with state, signal and last seen; always visible as a small strip on the main screen
- Alerts: banner and sound on the laptop when a node drops or goes weak; clears when it's back
- Rig config lists the nodes expected, so a missing node shows straight away at setup
- Health log saved per gig for review afterwards
- Claude can read node health via MCP (e.g. "why did the left bars drop out?")
- Third-party interfaces (Enttec, CME H2MIDI) have no heartbeat: shown as connected/disconnected on USB only

**Adding nodes (auto-discovery):**

- All nodes run the same firmware; a new node announces itself on power-up with its unique ID (chip MAC)
- It appears in the health panel as "New node"; name it and assign it (rig config, universe, fixtures) once, and it's remembered from then on
- Settings are pushed from the laptop to the node, so no per-node firmware edits
- Only nodes with the band's pairing key join, so another band's or venue's gear can't connect
- Swap a dead node: assign the spare to the old node's slot and it takes over its settings
- Claude can list and assign new nodes via MCP

**Node firmware (CoreS3 SE + Unit DMX):**

- Appears as a USB CDC serial port, no driver needed
- Outputs wired DMX and forwards the frame to the wireless receivers
- If USB drops: holds the last frame briefly, then runs a basic stored fallback look, e.g. a slow colour fade (set from the laptop) until the laptop is back
- Status LEDs on the node and each receiver

Optional later: Enttec DMX USB Pro framing on the same port, so QLC+ could also drive it as a fallback (not confirmed it will be detected on Windows).

**Output drivers (pluggable):** the engine hands each frame to one or more output drivers, picked in settings. Same show runs on any of them, and two can run at once (e.g. node plus a backup).

| Driver | Use | Notes |
| --- | --- | --- |
| 0.05 node (USB serial) | Main output | Node handles timing and wireless |
| Enttec Open DMX USB | Backup / small gigs | PC generates the DMX timing; set the FTDI latency timer to 1 ms; possible flicker if Windows is busy |
| Enttec DMX USB Pro (and clones) | Spare | Interface handles timing; reliable |
| Art-Net / sACN | Network nodes, visualisers, other software (v2 R4) | Any network DMX node |

## Programming and editing looks

Shows are plain text files (YAML) built from reusable parts, with a browser UI for live tweaking. Text first means Claude can write and edit shows too.

- **Fixture file:** each fixture's address and channel map, set once
- **Palettes:** named colours, positions (e.g. "drum kit", "audience L") and gobos
- **Effects:** colour chase, pixel chase, random move, pan/tilt sweep, flash, with speed and spread
- **Scenes:** a set of layers (colour + effect + movement) applied to fixture groups
- **Shows:** ordered or randomised scene lists per set (LOW / MID / HIGH, opera, acoustic) with step times
- **MIDI map:** which PC / note does what, per show

Browser UI (on the laptop, viewable from a phone): live preview of the rig, set/show buttons, fader overrides, position picker for heads, node status. Save writes back to the YAML files.

**MIDI monitor and mapping screen:**

- Live list of incoming MIDI: time, source port, channel, type (note / PC / CC), number, velocity
- Each line shows what it triggered (scene, flash, MASTER) or "unmapped"
- Filter by port or channel; pause and clear
- MIDI learn: pick an action, hit the pad or press the pedal, and the mapping is set
- Mapping table per show: input → action, with velocity range and flash settings for drum pads
- Saves to the MIDI map file (same file Claude edits via MCP)

**Claude via MCP:** a local MCP server on the laptop lets Claude (Desktop) build and edit shows in plain words, e.g. "make a slow blue scene with the heads on the kit".

- Read: fixtures, groups, palettes, effects, scenes, shows, MIDI map
- Create / edit / duplicate / delete scenes, shows, palettes and fixtures
- Every write is checked against the hard rules (no dimmer in scenes, no glow, no haze) and rejected with the reason if it breaks one
- Preview: play a scene live on the rig for a set time, then return to what was running
- Save writes the YAML files, with a dated backup of the previous version so any change can be undone
- Gig lock: when on, Claude can read but not change or preview anything

**0.05 branding:**

- App name (0.05 DMX Suite), window title and browser tab carry the 0.05 name and logo (icon/favicon too)
- Browser UI in the band's colours and fonts, dark stage-friendly theme so the screen doesn't glow on stage
- 0.05 logo on the start-up screen and node status page
- CoreS3 node screen shows the 0.05 logo at boot
- Brand assets kept in one folder (logo SVG/PNG, colours, fonts) so the look can be updated in one place

## Phases and milestones

Each phase ends with something usable at rehearsal; Daslight stays as backup until phase 4 passes a gig.

1. **Node link:** firmware for USB serial → DMX + wireless; test script that sends a frame and reads status; stored fallback look; git repo set up
2. **Engine core:** fixture file, 40 Hz output loop, MASTER / blackout / HAZE, hard rules, MIDI in from the UM-ONE, Enttec Open DMX output, drum flash working end to end, basic MIDI monitor and learn, grand master dimmer, haze timer, head limits, simulator mode
3. **Effects and scenes:** layers, palettes, colour/pixel chases, head moves; fixture import; setup and test page
4. **Auto shows:** LOW / MID / HIGH, opera, acoustic; setlist mode; tap tempo option; rehearsal test, then first gig with Daslight on standby
5. **Browser UI and MCP:** preview, overrides, position picker, node status page; MCP server for Claude to read, edit, validate and preview scenes
6. **Phase 2 MIDI:** SamplePad via H2MIDI Pro, drummer triggers, guitar boards; second DMX universe for receiver-per-light

## v2 (general release)

Planned 26/11/2026. One release per branch, hardening and features side by side; every item has tests and is tested against every rule under both shipped profiles.

1. **R1 Rule profiles and safety net:** safety/profile rule split (first; later releases depend on it), Generic and 0.05 band profiles, `version:` in every show file with automatic upgrade, engine loop timing fix, crash-proof render with fallback to the last good show files, value range checks, comment-keeping YAML saves, MIT licence and project files, user manual, CI (tests, lint, type-check, firmware build), file log, signed installer and update check
2. **R2 Layout, groups, themes:** left-hand page menu; grid light layout (one square per light or pixel, live colours, group tabs, select, arrange, zoom, beam-line overlay) replacing the metre stage plan; groups made from a selection; themes (neutral default + 0.05); all UI text in one strings file
3. **R3 Effects and scene builder:** effect registry; layer level and blend; new effects; spatial (matrix) mapping across the layout; spread, direction, width, waveform and groups-of on every effect; on-screen scene builder with live preview
4. **R4 Outputs and OSC:** non-blocking driver threads; Art-Net and sACN; OSC input sharing the MIDI map and learn; thread-safety fixes
5. **R5 Fades, shows, beat sync, busking:** crossfades; Daslight super-scene style show steps (repeat a scene N times, hold for time or bars, fade per step); show and setlist builders; beat sync (tap, kick taps, MIDI Clock); Busk page of user-built buttons and faders
6. **R6 Security, undo, copy/paste:** PIN/password, localhost by default, LAN with QR code; Claude bound by gig lock server-side; shared live feed; undo/redo; copy/paste a look across fixture types
7. **R7 Fixtures and setup wizard:** colour mixing to RGBW/amber/wheel, fuller fixture model, fixture editor and patch with auto-patch, OFL import and export, live rig changes, first-run wizard, starter shows
8. **R8 Node and firmware:** per-universe radio sequence, fallback and blackout on every universe, fallback pushed by the app, firmware version check, CoreS3 screen, node LED and identify
9. **R9 Rehearsal sign-off:** the open items below that need the real rig

## v3 (auto show "Ride")

Planned 26/11/2026; full scope and release list in `docs/archive/V3-SCOPE.md`. A light show from any rig with no programming: the engine picks looks from FX banks and changes them to the band's MIDI, and the user rides it with a few big controls. Stacked branches on top of v2 R8, each with tests including rule tests under both profiles.

1. **V3.1 Foundations:** named MIDI inputs and devices, head position points, colour wheel and palette editor, alerts and banners
2. **V3.2 Step scenes:** hand-programmed steps with step/fade times, heads move dark or lit
3. **V3.3 FX and ride:** auto classification, Move/Colour/Flash/drum FX banks, ride controls, look quality rules, rig size scaling
4. **V3.4 Autopilot:** energy and moods, Ride page, between songs, control priority, decision log
5. **V3.5 Generator:** presets, scene and show generator, look review page, Claude tools

## v4 (stage view, Layout / Patch, routing, Monitor, step editor)

Brief 27/11/2026, built 26/11/2026 as one release on `v4-stage-layout`; full scope, decisions and open items in `docs/archive/V4-SCOPE.md`. Zoom-to-fit stage view with outlined pixel bars, non-overlapping names and haze as an indicator; overlap warnings; a full-page Layout / Patch page with an address map of live values; explicit universe routing; devices by USB identity; a Monitor page; a real step editor with per-segment selection; haze settings; UI density; Ride -> Autopilot, Busk -> Override.

## v7 (Autopilot, Layout + Fixtures, Heads, drum flash, files and start-up)

Brief 28/11/2026 (`docs/v7-brief.md`), plan `docs/v7-plan.md`. Show file format 7. One branch per part, stacked: A Autopilot (palette bank, layer timing, Darkness Auto, between-songs settings and scenes, kick light follows the look, smaller tiles), B Layout + Fixtures, C head exclusion zones, D drum flash as a gate on the playing scene, E Save / Auto-save, last file on launch, start-up state.

## v10 (intensity curves, layout look, Sound bars, v8 / v9 fixes)

Brief 28/11/2026 (`docs/v10-brief.md`), plan `docs/v10-plan.md`. Show file format 10. One branch `v10-build` on `v9-f-views`: intensity pipeline (output curve once at output, fixture light curve, 16-bit, minimum on), simulator display chain (light curve → sRGB, glow, dark room, display gain), match wizard, fade test, perceived Darkness, layout size / shape, Sound bars, and the v8 / v9 rig fixes (FX clock carry-over, live FX edits, Stack / Ripple / Radial / Directional sweep Cycle / Fire / kick light, calibration marks and aim, zone editor, Override MIDI, scene tiles, between-songs builder).

## v11 (DRUM mode)

Brief 29/11/2026 (`docs/v11-brief.md`), plan `docs/v11-plan.md`. Show file format 11. One branch `v11` on `v10-build`: 0 the Drum FX bank removed from the Autopilot (live bug: Velocity colour froze the Colour FX with no drums), 1 DRUM button beside MASTER (rule 2 moves from MASTER off to DRUM on; MASTER off is a blackout except the kick light), 2 Perform → Drum page (kit, flash time, fade tail), 3 lights excluded from DRUM mode, 4 the kick light under DRUM.

| v11 | |
|---|---|
| DRUM mode (items 1, 3, 4) | Rule 2 (CLAUDE.md): DRUM on → mapped drum hits open their (non-excluded) lights onto the playing look, then cut / fade to black; MASTER off → no drum flash. `Engine.drum` (off at every start; Resume restores it with MASTER), `set_drum` / `toggle_drum` refused without the profile's `drum_flash`. Drum lights = rig lights minus rig `drum: exclude` (ids, groups or kinds; haze never). Rule layer order: blackout → DRUM gate (DRUM on, MASTER on, a drum light: dark but for a flash, `Flash.factor` = 1 for the flash time then linear to 0 over the tail) → exempt (kick: MASTER off keeps it on) → MASTER. A hit holds for rig `drum: flash_ms` (default 120), every pad: per-pad `length_ms` is gone from flash mappings and kit zones (format 10 → 11 drops it, logged; decided 29/11/2026 by Glen: Flash time lives on the Drum page); a new hit restarts it; flashes cleared on DRUM / MASTER change. Excluded lights ignore hits. MIDI actions `drum_on` / `drum_off` / `drum_toggle` (learnable), API `control {cmd: drum, on}`, Claude `set_drum`, console `drum`. Stage view: drum lights outlined blue while DRUM is on (`fixtures[].drum`). Priority: blackout, MASTER off, DRUM, Flash / Override, hold, Autopilot / show. The Autopilot keeps running under DRUM (pauses only with MASTER off). Rule matrix checks rule 2 under both profiles. Decided 29/11/2026 |
| Drum page (items 2, 3) | Perform › Drum (`views/drum.js`, `page-drum`): DRUM toggle, `drum:` settings (flash time, tail, `exclude` tick-box picker; store edits through `App.save_drum`, checked, backed up, gig-locked, applied by reload), test hits, drum notes heard (MIDI monitor note-ons), the Drum Kit (`kit.js`, same ids, moved from the MIDI page). `GET /api/drum`, `POST /api/drum {action: set | settings | hit}`. Test hits (added on request 29/11/2026): `App.drum_hit(input | note + channel, velocity)` sends a note on / off through `MidiRouter.handle` on port `test` (same route as the pad: curve, flash, energy, triggers; shown in the monitor), but never the tempo (`MidiRouter.test_hit`); no pad = flash every drum light. Decided 29/11/2026 |
| No Drum FX in the Autopilot (item 0) | `fxbanks.BANKS` = move, colour, flash. The six drum items left the bank; their effects (`effects/ride.py`) are unchanged for hand-built scenes. `Pick` has no `drum` (a `drum` key from an old client / Claude is dropped; rating keys keep `-` in its place). Autopilot, generator styles, presets, quality rules, `autopilot_fx` (MIDI / API / Claude: bank move or colour), Review page and status have no drum part. Format 10 → 11 drops saved drum picks (`between` / `walk_on` / `walk_off` looks, presets), drum FX settings / variants, drum ratings and `autopilot_fx {bank: drum}` mappings, each with a log line. Fill / energy detection from drum hits unchanged. Test: 15-min no-MIDI soak (High, staggered, Darkness Auto): no lit freeze > 3 s under a moving Colour FX (v10-build: 37). Decided 29/11/2026 |

## v12 (PAR Colour FX, palette cycling, palette moods, Masters, MIDI Seen list)

Brief 29/11/2026 (`docs/v12-brief.md`), plan `docs/v12-plan.md`. Show file format 12. One branch `v12` on `main`.

| v12 | |
|---|---|
| Curves save at once (7.1) | Cause: the Fixtures › Rig output curve and the type editor's curves / minimum on only changed the page until Save rig / Save type (never saved, then reloaded on page change). They now save through `POST /api/curves` when picked; `set_curve` takes the rig shown. Curves are per fixture type (type default + rig override); there is no per-light curve. The store holds its lock across read → write (`ShowStore.edit()`), so two quick edits to one file can't undo each other. Decided 29/11/2026 |
| Skip / Back (7.2) | Match wizard: Skip drops a step from the fit (`match_set {skip}`). Fault finder: `skip` (not a fail) and `back`. Cycle break methods: Skip / Back. Calibrate heads: Back / Skip this step. Heads focus walk: Back. Kit learn: Cancel. Setup wizard already had both. Decided 29/11/2026 |
| Palette moods (4) | A palette set's `moods` (low / mid / high, default all) is its own field; format 11 → 12 moves the `low` / `mid` / `high` tags into it. The Autopilot picks palettes with the current mood (then priority); none → any palette + a warning (`status.warnings`). Built-ins carry moods; PAR palettes built in (`par_rock`, `par_primaries`, `par_congo`, `par_pub`, `par_glam`, `par_cool`). `set_palette_moods` copies a built-in into palettes.yaml. Decided 29/11/2026 |
| Palette cycling (3) | Central (`palcycle.py`): `compose()` records the palette and the template's slots (`$colour` → c1, `$colour2` → c2, `$palette` → list); the scene player swaps slot colours in per frame (effects stay stateless). Rolling order (decided 29/11), Lock primary (ignored for a black primary), Random % (seeded per look, no duplicate slot, no repeated set); change point = the effect's cycle (Split: a swap pair; rate-only effects and no-cycle effects: 4 bars) or N beats / bars; crossfade min(1.5 s, ¼ step), hard-cut effects switch. A slot overridden to a non-palette colour is left alone. Settings: rig `autopilot: palette_cycle`, per FX `fx: {id: {palette_cycle}}`, scene layer `palette_cycle:`. Decided 29/11/2026 |
| Filament (1) | Layer `filament: {rise_ms, fall_ms, warm_dim}` (`filament.py`): linear per colour channel slew (1/rise up, 1/fall down per second), warm dim mixes a falling light toward amber (up to 60 % at black). Colour only (rule 1). State per layer and light, carried across Autopilot changes that keep the FX. Per FX override `filament` (false = off). Decided 29/11/2026 |
| PAR chase / PAR bump (2) | `effects/par.py`, whole fixtures only (`units(False)`, `set_colour`: a bar is one colour). Bank items PAR chase slow (low, 4 beats) / PAR chase (mid, 2) / PAR chase fast (high, 1) and PAR bump (mid, 2) / PAR bump fast (high, 1), filament on; speed fader scales `step_beats`; the Autopilot scores a PAR FX on a `par` palette +1.5. Bump groups: left / right of the centreline, centre (within 15 %), back (rear third of the layout). Decided 29/11/2026 |
| Masters (5) | Perform › Masters (`views/masters.js`): the Live faders (grand, drum flash, subs, speed) with a reset each and All to 100 %; Live keeps a Grand readout. Same commands and MIDI actions. Perform controls aren't gig-locked (brief said read-only; the faders were never locked), so the Masters faders work under gig lock. No sub flash / solo buttons (none existed). Decided 29/11/2026 |
| MIDI Seen list (6) | `midi/seen.py`: rows (port, type, channel, number; OSC by address) counted in `MidiRouter.handle` before the monitor; stored in app data next to the resume state (written every 2 s, works under gig lock), cap 500 (oldest unmapped / untagged first). Groups (colour, rules {device, channel, type, low, high}, mute), tags and hand-set row groups in `midi_seen.yaml` (a show file kind). Tag = a named input (Learn's writer) + optional MIDI-map action; a drum role gets its sub-group. Clear = rows only. Kit unmapped notes read from it; group colours on the Drum page and MIDI monitor. Decided 29/11/2026 |
| MCP fixes (8) | `save_autopilot_settings` names an unknown key (+ palette hint) and accepts `excluded_palettes: [..]` (priority 0); `set_drum` uses `/api/drum`; new `set_drum_exclude`; the kick light takes the first non-black palette colour. The palette and curve tools were already exposed (a stale Claude Desktop install). Decided 29/11/2026 |

## v12.1 (fixes on v12)

Fixes 30/11/2026 (`docs/v12.1-fixes.md`), plan section in `docs/v12-plan.md`. Built as part 0 of the v13 build (branch `v13-build`). No format bump (additions are optional keys; v13's format 13 covers them).

| v12.1 | |
|---|---|
| MCP tools (1) | The v12 tools were registered; a Claude app keeps the tools it started with. `tools_build()` (version + guide hash) is reported by the MCP server and the engine (`/api/state build`); `get_guide` / `now_playing` warn when they differ. The guide's TOOLS section lists every tool; a test checks it against the MCP registry both ways. Decided 30/11/2026 |
| Seen list Tag (2) | One role list (`midi/named.TAG_ROLES`, served to the dialog): adds `pedal`, `button`, `fader` (labels, no behaviour); `trigger_only` stays a kit setting. Role optional. A message an existing named input claims re-tags that input. Everything is checked before anything is written. Decided 30/11/2026 |
| Seen list groups (3) | Most specific rule wins (most conditions; a note range counts once; ties by file order). Delete closes the editor and redraws; new group ids are made unique; headers fold (per browser); group colour also on the MIDI page monitor (feed), MIDI map list and kit rows (`App.input_colours`). Decided 30/11/2026 |
| Stage view (8) | `js/stageview.js` is the one stage view (Autopilot's look and box); Live adds centrelines, the stage layer (points, zones, beams, Follow drag), held-light marks and fold on top. Decided 30/11/2026 |
| Autopilot page (7) | `fxbanks.BANKS` = move, colour: Flash FX are never picked or fired by the Autopilot (the fill-and-crash Colour hit is gone), not on the page, not in `list_fx`; rig `fx:` entries for them load and are dropped (log). They stay on Override pages (new `flashfx` button type), MIDI `flash_fx` and kit triggers. Palette bank: three rows running sideways; the page uses the full window width. Decided 30/11/2026 |
| Between songs (5) | One switch right of the energy bar (Autopilot page only); `between_toggle` MIDI action; a performance control - saved through the store with the gig lock lifted for that one change (`ShowStore.recovery`). Decided 30/11/2026 |
| Masters (4) | Mixing-desk strip of upright faders (native range, `writing-mode: vertical-lr`), Grand first and wider, ≥ 300 px tall on a laptop, sideways scroll on a phone; wheel / arrows 1 % (Shift 10 %), double-click = 100 %. Decided 30/11/2026 |
| Haze (6) | HAZE button (top bar) and Perform › Haze replace the Live / Autopilot haze controls. Controller: Auto pulses scheduled one gap at a time (variation ± %, seeded; mood multiplier when linked), start delay, minimum gap, warm-up from app start, min useful level, machine fixture (others get 0), pause between songs / MASTER off or BLACKOUT (linking, off by default; Boost unaffected), Pulse now, on-time (session + today in app data). Auto presets (starters Light / Medium / Heavy / Small pub / Big room / Outdoor / Aircon on until a rig has its own; v4 presets still load); switching keeps Auto on and restarts the countdown; Less / More = interval ÷ / × 1.15 and level ± 10 points, clamped; "modified" until saved or re-picked. Presets, Less / More, mode, Pulse now, Boost and the level fader are performance controls (gig lock allowed); settings saves are store edits (gig-locked). Rule 5 unchanged. Decided 30/11/2026 |

## v13 (3D view)

Brief 30/11/2026 (`docs/v13-brief.md`), plan `docs/v13-plan.md`. Show file format 13. Built on `v13-build` after the v12.1 fixes (one branch, one PR).

| v13 | |
|---|---|
| Pop-out window | `/3d` (`view3d.html`, `js/view3d/*`), never a page in the main window; the main window never loads three.js. Desktop: pywebview second window (`Desktop.open_3d`, Bridge `open_3d`), one per view id, saved place per machine (`settings.view3d`, `place_on_screen` falls back to the main screen). Browser: one named pop-up; phone: a new tab at Low. Decided 30/11/2026 |
| Renderer | three.js r170 vendored (`js/vendor/three.module.min.js`, MIT, sha256 in the notices); no other dependency. Core only: no bloom (High = full resolution, 60 fps, GPU spotlight per head). Decided 30/11/2026 |
| Placement data | Rig `place3d` / `props` / `room` (`place3d.py`), separate from the 2D layout (spatial effects keep the layout - open item 2). Seeding: x from the layout through the centrelines, y / z / pose by kind, flagged not confirmed. Calibrated heads use calibration; uncalibrated heads approximate. Type figures `size_m`, `beam_deg`, `lens`, `move_speed` with kind defaults. Format 13 (no-op step). Decided 30/11/2026 |
| Frame feed | `/api/frames3d`: the rule layer's frames (the bytes every driver gets) via `engine.on_frame` into `Frames3D` (copy only under the engine lock, latest wins, attached only while a stream is open), 10 / 20 / 40 Hz cap, drum-hit frames skip the cap; not the Monitor's per-output feed. Decided 30/11/2026 |
| Decode | In the browser (`decode.js`), the same maths as `app.display_colour` (tested against it in Node). Decided 30/11/2026 |
| Main <-> 3D link | Through the server (`/api/view3d/select`, the state feed and the frame feed), so browser and desktop windows work the same. Layout page selection only. Decided 30/11/2026 |
| Claude | `get_view3d`, `set_place3d`, `save_prop`, `delete_prop`, `set_room` (writes gig-locked), `open_3d` (desktop shell hook; a browser session is told to use the button), `snapshot_3d` (drawn by an open window; none open = an error, no hidden renderer - open item 3). Decided 30/11/2026 |
| Not in v13 | Gobos / prisms / wheel optics (flat colour), shadows between lights, photometric brightness, glTF props (open item 4), 3D room-zone face dragging (zones are edited in the wizard / zone editor). Decided 30/11/2026 |

## v14 (beam match, head trim, 3D fixes)

Brief 30/11/2026 (`docs/v14-brief.md`), plan `docs/v14-plan.md`. Show file format 14. On `main` after `v13-build` was merged; three stacked parts, a rig test after each.

| v14 Part A | |
|---|---|
| 3D Names | The v13 `labels` overlay is `names` (key N; a saved `labels` value is read as `names`). Names holds only the light name sprites; not-confirmed (amber) / approximate (blue) outlines are always shown. Replaces v13's Labels. Decided 30/11/2026 |
| Palette bank | Wraps to the panel's width and grows down (`#ride-palettes` auto-fill grid, min 150 px); replaces v12.1 item 7's three sideways rows. Decided 30/11/2026 |
| Head trim (Part B) | `autopilot: head_trim: {width, throw}` - one pair for the whole rig (after review 30/11: not per head; no 3D menu, no Link) (`headtrim.py`). Width x0.5 ... x2, Throw +-3 m (calibrated) / +-0.1 tilt (others, sign from the approximate pose). Only the Autopilot's Move layer (`compose` marks it `trim`) and only the shape patterns; applied before the rule layer (rule 8 wins; `rules.clamped` = "limited by zone"). Live via `/api/autopilot/trim`, saved a second later through `store.recovery()` (gig lock lifted for this change only). UI: a strip on the Autopilot page under Darkness. MIDI `trim_width` / `trim_throw`. Decided 30/11/2026 |
| Beam match (Part C) | `stagegeo.match_pose` (shares the LM solver with `quick_recal`, which stays): yaw about the yoke axis + tilt zero, pan sign tried both ways; the mount (rig `mount:`) fixes the yoke axis, never guessed; side mounts are `side_l` / `side_r` only. Tilt invert is reported, not stored (the same beam as the head turned round); pan invert = negative `pan_range`. 2 marks; a 3rd refines orientation only (position as measured; still over 15 cm -> "check the measured position"); a fit with another orientation as good is flagged `ambiguous` (add a mark). Marks 1.5 m+ apart, 10 deg+ apart from the head, the head turned and tilted 5 deg+ between them. Session on the calibration session (`beammatch.py`; guard, lighting, backups); saved as `calibration: heads` with `source: match`. MCP `beam_match_*` (the v10 light-curve `match_*` names are taken). No MIDI jog, no copy to pair. Decided 30/11/2026 |
| Bar flip | `place3d.<bar>.flip`: the 3D picture only. Independent of the layout `reverse` flag (2D layout / effects / output), which the 3D view no longer reads; the 13 -> 14 step copies `reverse` into `flip` for placed standing bars. Decided 30/11/2026 |

## v15 (layout pass from the screenshot review)

Brief 01/12/2026 (`docs/v15-brief.md`, mock-ups `docs/v15-mockups/`), plan `docs/v15-plan.md`. Show file format 15. Four stacked parts: A fixes and small layout, B Looks, C Fixtures, D MIDI.

| v15 Part A | |
|---|---|
| Format 15 | One bump, every step in Part A (as v8). Rig: a per-head `head_trim` (`{head: {width, throw}, link}`, the first v14 Part B build) -> `{width, throw}` (linked / equal = that pair, else the mean, logged). Folder move (`ShowStore._migrate_v15`): rig `curves: {type: {output}}` -> the type's `output_curve`, the running rig's when rigs disagree (others logged); `curves:` removed. MIDI map: a repeated input keeps only its last entry (it was the only one that played). Decided 01/12/2026 |
| AUTOPILOT key (1) | Top bar beside HAZE, the HAZE key's shape and quick-menu code (`js/keymenu.js`, shared). State: set + time to the next look / HOLD / BETWEEN / OFF; tap = `autopilot {state: toggle}` (the existing action; no `autopilot_toggle`); menu LOW / MID / HIGH, Auto mood, Hold, Next look, Open page. Same `/api/autopilot/action` as the page: works under gig lock. Decided 01/12/2026 |
| Status strip (1) | Dot + name; Engine keeps fps; warn / bad keep the short reason; the detail in the tooltip and the opened (phone) strip. Replaces the v4 detail text on every tile. Decided 01/12/2026 |
| Live stage bar (1) | Dark room, Stage (metres) and Follow removed from Live (open items 4, 5). Stage views render as Dark room off (replaces v10's per-screen Dark room). The stage layer stays on Layout (editing points / zones) and the 3D window; Follow drag is the 3D window's (v13). Decided 01/12/2026 |
| Autopilot banks (2) | Headings one height (with or without ⓘ). `#ride-palettes` uses `.ride-col`'s track (replaces v14's 150 px minimum); name on one line with ellipsis + full name in the tooltip (replaces v14's two-line wrap); `L M H` from the palette's `moods`. No sideways scroll (v14 rule kept). Decided 01/12/2026 |
| Feel / Darkness / Head trim cards (3) | `.ap-cards` grid of three `.ap-card`s (Feel, Darkness, Head trim), one column under 1100 px; same element ids and handlers, so layout only (no frame change). Live sliders keep `--perform-h`. Decided 01/12/2026 |
| Autopilot settings cards (4) | Layers card (timing in the header, a table row per layer, one-line note) and Between songs card (two-column grid, the between-songs look inside); walk-on / walk-off builders follow below until Part B's Moments. Same `/api/autopilot/settings` save; layout only. Decided 01/12/2026 |
| Auto style card (6) | Shows › a set's Auto style: one card, label column, `.opt-chip` per option (lit = allowed), Energy / Flash segmented, colour swatches + All / None. Writes the same `auto:` keys; layout only. Decided 01/12/2026 |
| Named colours fold (7) | `<details>` at the bottom of Palettes (shut by default, `remember` per screen, count in the header, + New colour there); chips; a popover editor (wheel, value, Rename, Delete, "Used by n palettes" counted from the palettes on the page). Same store calls; an in-use delete is still refused by the server with the reason. Decided 01/12/2026 |
| Curves on the type | Replaces v10's rig override (`rig: curves:`): the output curve is the fixture type's, every rig. A hand-written rig `curves:` is ignored with a log warning. `set_curve` scope `rig` writes the type (Rig tab until Part C, Claude). Decided 01/12/2026 |

| v15 Part B | |
|---|---|
| Held looks (5) | `autopilot.State` `held_look` / `held_name` / `held_since` / `hold_mode` / `held_from` on top of the existing `hold`. `App.hold_look` plays the preset (`ride_play` by `look`, so the Autopilot's own pick and clock are left alone) and holds; `App.exit_look` releases and asks for a new Autopilot look, or with the Autopilot off puts back the show / scene / look / static look that was playing (review 01/12 item 2). Exit points: banner, tile, key, `look_next`, a LOW / MID / HIGH pick, Hold off (review item 1), `look_exit`, Autopilot off, a hand-picked show / scene. Hold modes `exit` / `song` (activity since the hold, then none for `between.gap_s`; the between-songs look follows when it's on) / `look` (`moods[mood]` seconds), checked at the top of `Autopilot.tick` and ended outside its lock. MIDI `look_hold {preset, mode}`, `look_exit`; API `/api/autopilot/action` acts `look_hold` / `look_exit` / `look_mode` (gig lock fine); Claude `/api/autopilot/look` via `set_autopilot {look, hold}` (refused under gig lock). Presets keep their store and ids. Decided 01/12/2026 |
| Looks card (5) | Replaces Presets, Re-roll keeping ticks, Save as preset, Capture and the walk buttons. Playing-now padlocks are the Re-roll keeps (this screen), not the v7 layer locks. Save as a scene takes a saved look's pick (`capture_look(pick)`). Decided 01/12/2026 |

| v15 Part C | |
|---|---|
| Fixture type cards (8) | Type / Movement and layout (+ v13 `size_m` as "w × d × h", `beam_deg`) / Intensity curve (moved from Rig: output curve + graph, light curve, minimum on, resolution read-only from the `_fine` channels, fixture curve mode, Match, Fade test, 8-bit warning). `set_curve` scope `rig` refused (format 15 already folded rig overrides; Part A's Rig-tab table is gone). Decided 01/12/2026 |
| Rig settings (9) | Rig tiles (all rig files read for the summary), Editing bar, lights chips by kind, cards. New: `ShowStore.rename(kind, old, new)` (one change), `App.rename_rig` (the running rig follows, `names[0]`), `App.delete_rig` (never the running rig), routes `POST /api/store/rig_rename`, `DELETE /api/store/rig/<name>`; duplicate / new = read + PUT. Haze machine picker writes rig `haze.machine`, the value Perform › Haze reads. Decided 01/12/2026 |

| v15 Part D | |
|---|---|
| Several actions per input (10) | `MidiMap` keys a named input's entries by (input, action); `inputs_for(id)` returns all, the router fires each; `remove(("input",0,0,id))` drops all, with an action only that one. MIDI learn still sets what an input does (its other entries go, as before). A kit pad's flash comes from the kit unless the map file has an entry for that input (as v6). Format 15 (Part A) already kept only the last entry per input in older files. Decided 01/12/2026 |
| Does list (10) | `midi/does.py`: one item per MIDI action (autopilot split into on / off / toggle) + role items Tempo (a drum role: kick / snare / hat / tom / cymbal; a kit pad's `tempo` flag), Song start (`count_in`), Tap (`tap`); a test checks every ACTIONS entry is listed. `App.set_input_does` writes the map entries and those roles as one store change (other roles kept; a drum gets `activity`); CC-only items refused for notes; gig-locked. API `POST /api/midi/does`; `/api/inputs` returns each input's `does` and the item list. Decided 01/12/2026 |
| Heard, not named yet (10) | Seen rows no input claims (`named`), untagged, not ignored, not in a muted group. Add = `App.seen_add` (input in an existing device by id or name, or a new one, then its Does; refused if an input already claims the message); Ignore = tag `{ignore: true}`. The Seen list (groups, rules, colours, clear) stays, folded under the inputs. Replaces the MIDI page's Learn row and Mapping table. Decided 01/12/2026 |

## v16 (MIDI page as device tiles)

Brief 02/12/2026 (`docs/v16-brief.md`, mock-up `docs/v16-mockups/16-midi-tiles.png`), plan `docs/v16-plan.md`. Show file format 16. One part, branch `v16-midi-tiles`.

| v16 | |
|---|---|
| Layout (1) | Device `layout: grid \| pedal_board \| drum_kit` (default grid) in `inputs.yaml` and device profiles; FCB1010 profile `pedal_board`, TD-25 `drum_kit`. Pedal board: PCs in banks of ten (bank = PC // 10 + 1), one bank shown, CC / OSC as tall tiles. Drum kit: cymbals, toms (rack to floor) on top; hat, snare, kick, rest below, from roles. Set in the card's ⋯ menu. Format 16, no upgrade step. Decided 02/12/2026 |
| Light-up (2) | The live feed's `midi` lines carry the matched input ids (`MonitorEntry.ids`). A rate-capped poke (`LiveFeed.request_poke`, at most one per `POKE_S` = 1/30 s, coalesced, never blocks the MIDI thread) wakes the feed so a line reaches the page in < 100 ms; drum flash frame timing unchanged. A firing pedal in a hidden bank switches the bank and clears the selection (review 1). Decided 02/12/2026 |
| Counts (4) | Kept in the Seen rows (app data, not the show): `hits` (presses: note-ons with velocity, PCs, CCs) saved in batches; `tonight` in memory since start / Reset. Never in undo. Named rows (`SeenList.keep`) are never removed by Clear or by the 500-row cap (the cap may be exceeded by kept rows only) (review 4). Decided 02/12/2026 |
| Heard / Add (5) | `App.seen_suggest` (device from the channel a device uses, then group rules; GM drum names, "Bank b · p", "CC n"); `App.seen_add_many` adds several rows in one store change (inputs.yaml) + one Seen tag change. Decided 02/12/2026 |
| Listen (6) | `App.listen(device)`: unnamed presses matching the device's channel / port (neither = any) become its inputs; others go to the Heard list (review 2). One device, 60 s idle timeout (`LISTEN_S`), refused under gig lock; stop always allowed. Test = `App.test_input` (notes and PCs). Decided 02/12/2026 |

## v18 (MIDI out through the nodes, Send MIDI from an input)

Brief 02/12/2026 (`docs/v18-brief.md`), plan `docs/v18-plan.md`. Part A firmware 0.4.0 / protocol v1.2; part B show file format 17.

| v18 Part A | |
|---|---|
| Path (A1) | Laptop → USB `MIDI_SEND` → node → radio `MIDI_TO` (broadcast ×3, one seq) → every MIDI node whose DIN OUT source includes the laptop. No per-node picking (target field kept). Decided 02/12/2026 |
| DIN OUT source (A3) | ASSIGN's universe byte for a MIDI node (0 Off, 1 Laptop, 2 Other MIDI nodes, 3 Both = default; 0xFF leave), kept in flash, reported in a 5-byte heartbeat tail with sent / dropped counts (MIDI nodes have no STATUS). Rig `nodes[].din_out`; `App._din_out_watch` puts a node back to the rig's value (every 5 s at most). No format bump (older apps ignore the key). Decided 02/12/2026 |
| 0.05 MIDI Out (A4) | `midi/outputs.VIRTUAL`: non-mido output ports; `node/midi_bridge.NodeMidiOut` while a ≥ 0.4 node is connected. Dropped (counted) when no online MIDI node plays laptop MIDI; one `midi_out` status entry → one alert episode. MIDI outputs now follow Setup without a restart and rescan on use. Decided 02/12/2026 |
| v18 Part B | |
| Send MIDI (B1) | Does item / MIDI map action `send_midi {messages}`: `busk_midi.parse_midi(input_part=True)` (Override's parser + `value: pass`, `delay_ms` 0-2000). `busk_midi.InputSender`: press in order (delays from the press, one scheduler thread), release offs after the delayed parts; CC input 0 -> non-zero press, -> 0 release, pass parts follow while held (40 ms cap, last value lands); PC input press only. Sent through `App._send_midi` (unplugged ports warn, lighting still happens), "from <input>" on Monitor. Works under gig lock. Format 17, no step. Decided 02/12/2026 |
| Loop guard (B2) | v10 `EchoGuard` kept at 250 ms (Glen 02/12: yes); `0.05 MIDI Out` and `0.05 MIDI <node>` count as one port. Decided 02/12/2026 |
| Mixed firmware | 0.3 MIDI nodes ignore MIDI_TO; a 0.3 node drops 42-byte heartbeats, so the node and MIDI nodes update together. Decided 02/12/2026 |

## v19 (nodes need no setup; interfaces and nodes side by side)

Brief 03/12/2026 (`docs/v19-brief.md`), plan `docs/v19-plan.md`. Parts A–C; second node (A4) is part D after the bench, with firmware 0.5.

| v19 Part A | |
|---|---|
| Found by MAC (A2, B) | `node/finder.py`: a serial port with Espressif's VID not used by a rig output is opened and given 2 s to say hello; a DMX_TX heartbeat makes it an output (`App.found_nodes`, kept across `rebuild_outputs`), anything else is closed and left alone (Glen answer 4). `NodeLink.node_mac`. Old `driver: node` outputs unchanged and never opened twice. Decided 03/12/2026 |
| No "new" state (A2) | `health.State.NEW` gone: unnamed = online, name defaults to the MAC end in the UI. Spare swap offers unnamed boards. Decided 03/12/2026 |
| Remembered nodes (A3) | Per rig (Glen answer 1): `nodes:` entries `{mac, name, type, universe?, din_out?}`, written by `App.flush_remembered` (one change, ~1 s after first sight; gig lock: held, flushed on unlock). `App.forget_node` drops the entry and the health record; a forgotten board heard again isn't re-remembered this session. No format bump (older apps read mac / name only). Decided 03/12/2026 |
| Laptop MIDI out switch (A5) | Rig `node_midi_out: false` (missing = on, no format bump). `midi_bridge.enabled` gates the virtual port (not listed / openable); `_send_midi` logs "not sent: off in Setup" on Monitor instead of a warning; on, `App.midi_out_wanted` always opens it. Decided 03/12/2026 |
| MIDI in / rename (A6) | Node MIDI never went through `MidiInputs` (always open). Renaming a MIDI node rewrites inputs.yaml `port:` values equal to its old port name. Decided 03/12/2026 |
| Parallel running (B) | Interfaces and nodes are independent drivers; routing rows carry `path` (interface / node), `wired_backup` when a universe is on both, `found_on_usb` / `node_mac`. Decided 03/12/2026 |
| Claude (C) | `list_devices` → `interfaces` + `nodes`; `set_device(node:<MAC>, alias, universe, din_out)`; `forget_node`; `set_node_midi_out`; `node_health` adds remembered / forgotten, universes per node, laptop MIDI out. Decided 03/12/2026 |
| Rename (A2) | `assign_node` sends 0xFF for a MIDI node's universe byte (its DIN OUT, v18) and updates the remembered name / receiver universe. Decided 03/12/2026 |

## v20 (Stack glitch fixes)

Brief 03/12/2026 (`docs/v20-brief.md`), plan `docs/v20-plan.md`.

| v20 | |
|---|---|
| Even fall (A1-A3) | `Stack.cell_time`: one cell time for every cell a block passes (`fall` cells per beat, or `n·drop / (n(n+1)/2)` so a full fill takes `n·drop` as before), never under `2.5 · Run.frame_s` (at least 2 frames whatever the jitter); `Run.frame_s` = the player's measured effect time per frame (capped 40 ms so sparse previews don't count as slow output). Darkness uses the exact lit share of a fill, `(n+2)/3n`. `fall` scales with the Feel speed (`fxbanks.TIMING`). Decided 03/12/2026 (Glen: default = today's fill time) |
| Trail (A4) | `trail` 0-1, default 0: only the cell the falling block just left, fading over one cell (rule 4 kept). Decided 03/12/2026 |
| Mood changes (B) | Cause found by sim: carry keeps phase at the change, but the old and new players were blended for the whole mood fade at different speeds. `Effect.phase_shaped` (Stack, Fill, Random fill, Bounce, Comet): a same-FX change with different timing params is a cut on the next beat with the clock carried to the cut (`App._shape_timing_changed`, `_next_beat`); every blend capped by `App._fade_cap` (B3). Decided 03/12/2026 (Glen: cut on the beat; cut kept even if B3 alone fixed it) |
| Preview (seen live) | `Engine.queue_under_preview`: an Autopilot (not hand-picked) look change during a preview replaces what plays after it. Decided 03/12/2026 |
| Tap tempo, no BPM (seen live) | Expected: beat FX use 120 BPM until a second tap; `tap_tempo` already says "one more tap sets the tempo". No change. |

## v21 (MIDI outputs: gear, device profiles, stored messages)

Brief 04/12/2026 (`docs/v21-brief.md`), plan `docs/v21-plan.md`. Parts A–C (stacked branches).

| v21 Part A | |
|---|---|
| Gear (A1) | `outputs.yaml` (per show): `gear: {id: {name, port, channel, profile, colour, messages}}`, parsed by `midi/gear.py`. Format 18, no upgrade step. Decided 04/12/2026 |
| Profiles (B) | `midi/profiles.py`: profile YAML with helpers (fields: range or list (0-based index); `pc` / `cc`+`value` / `note`+`value`; optional `bank: {msb, lsb}` → CC0 / CC32 first). Formulas in `midi/expr.py`: an `ast` allow-list (whole numbers, field names, + - * / // %; `/` is whole-number division). Built-ins in `dmx_suite/profiles/` (read-only; only HX Stomp and Generic confirmed), user profiles in `data_dir()/profiles/`, show copies in `profiles/`. Lookup: built-in, this laptop, the show. Decided 04/12/2026 |
| Stored bytes (B5) | A message keeps `parts` (what is sent) plus `helper` + `fields` for editing. Only helper + fields: worked out at load. A profile change keeps the bytes (the helper form drops if the new profile lacks it). Decided 04/12/2026 |
| `{send:}` (D1, D2) | `busk_midi.parse_midi` takes `{send: gear.msg}` (`MidiPart.type == "send"`), plus `delay_ms` on an input. It is checked at load (`showfiles.send_ref_problems`) and expanded when sent (`Outputs.expand`), so an edit applies at once. Override parts with a delay go through the Send MIDI scheduler. Decided 04/12/2026 |
| Rename / delete (D4) | `ShowStore.rename_midi_output` (gear or gear.msg) rewrites refs in every show file. Delete refused with the users (`midi_out_users`: file + widget / input / song label). Decided 04/12/2026 |
| Warnings / alerts (A2, A3) | `gear.warnings`: same port + channel; on 0.05 MIDI Out on a channel an input on a "0.05 MIDI <node>" port uses while a MIDI node's DIN OUT takes the nodes. Status device `midi_gear` per gear whose port is missing. Decided 04/12/2026 |
| Gig lock | `App.send_gear` is a live action (allowed); every store edit refused as before. Decided 04/12/2026 (decision 4) |

| v21 Part B | |
|---|---|
| Outputs (E1-E3) | `views/midiout.js` (cards and tiles under the inputs, own side panel `#out-panel`); `GET /api/midi_out` (`App.midi_out_view`), `POST /api/midi_out` actions (`App.midi_out_action`: put / delete gear and message, reorder, rename, send, used, preview, learn, from_seen, convert, profiles). Tiles light when a message's count goes up (refreshed after any MIDI out line). Saving closes the panel (on a phone it covers the tiles). Decided 04/12/2026 |
| Learn (C2) | `gear.GearLearn`, fed by `MidiRouter.raw_listeners` (every message before routing; routing carries on). 10 s window; the gear's channel only; CC0 / CC32 then a PC within 200 ms = one message; a lone bank select is kept after 200 ms. Decided 04/12/2026 (open item 2: yes) |
| Pick by name (D1, D2) | `js/gearpick.js` (gear → message selects) in the Override MIDI editor and Send MIDI rows; a part `{send: gear.msg}`. Decided 04/12/2026 |
| Convert (D5) | `gear.convert_plan`: Override `midi:` blocks (not faders) and `send_midi` messages whose parts all match one gear's port alias + channel (no `pass` values). Identical bytes share one message; one `store.apply` change. Only when the button is pressed. Decided 04/12/2026 (open item 3: yes) |
| Profile editor (B4) | YAML editor with Check (`check_profile`: parse + each helper at its first values) and Save (`App.save_device_profile`: built-in ids refused; a show's copy is refreshed); export `GET /api/midi_out/profile/<id>`, import = save the file's text. Decided 04/12/2026 |

| v21 Part C | |
|---|---|
| Setlist send (D3) | `Song.send: list[str]` (each `gear.msg`, checked at load like `{send:}`), `Setlist.send_gear: bool = True`. `ShowController.go_song` calls `on_song_send` → `App.song_send`. That honours the switch as saved now; off = a "not sent" line on Monitor › MIDI out. A deleted message is skipped and the rest still go. The switch: setlist builder and Live page (control `setlist_send`, a store edit; allowed under gig lock as a live switch). Decided 04/12/2026 |
| Claude tools (F1-F3) | MCP `list_midi_outputs`, `save_midi_output`, `rename_midi_output`, `delete_midi_output` (engine or, with the app closed, the files), `list_device_profiles`, `save_device_profile` (engine only: this laptop's folder), `send_midi_output` (allowed under gig lock; `why` = "from Claude"), `get_panels`, `save_panel` (one panel into `panels.yaml`, checked by the normal load). `/api/midi_out` is in Claude's writes; the server marks Claude's edits `who: claude` for undo. Decided 04/12/2026 |
| USB node probe | `SerialTransport` opens with DTR / RTS low (an unopened `serial.Serial`, then `open()`): the firmware's HWCDC (USB mode 1) sends regardless. `finder.known_other`: a USB serial number equal to a rig node's MAC whose `type` isn't `node` is never opened (`Rig.node_types`). `App.probe_failed` (USB device ids) until a `removed` event. Decided 04/12/2026 (open item 4: yes) |
| 15 s drop | App side checked: `health.offline_after_s` 3.5 s vs the 1 s heartbeat; nothing at 15 s. Likely the MIDI node's channel scan (`SCAN_AFTER_MS` 10 s with no packet from the rig) or a power bank. Bench checklist in `firmware/README.md`; firmware unchanged. Decided 04/12/2026 |

## v22 (Axis set, stands, pad readout, clear calibration, Move FX master size, L / M / H on FX tiles)

Brief 04/12/2026 (`docs/v22-brief.md`), plan `docs/v22-plan.md`. Three branches off `main`: A `v22-fx-moods`, B `v22-axis-set`, C `v22-move-master`.

| v22 Part A | |
|---|---|
| v16 item 7 | Never built: v16 had six MIDI-page items, no item 7, no `v16-fx-moods` branch. Built here. Decided 04/12/2026 |
| L / M / H on tiles (item 6) | `moodRow` in `views/autopilot.js` on Move FX, Colour FX and palette tiles: one `role=button` span per set (own touch target, at least 22 × 22 px; stops pointer events so a tap never plays, long-presses or excludes). Writes the existing `autopilot: fx / variants: <id>: moods` override, only when it differs from the FX's default; palettes write `palettes.yaml` as before. Read-only under gig lock (`aria-disabled`). Decided 04/12/2026 |
| Route / tool | `POST /api/autopilot/fx {action: moods, items, moods}` → `App.set_fx_moods` (several FX in one backup, `_edit_fx_many`). MCP `set_fx_moods`. Decided 04/12/2026 |
| No set | `moods: []` is allowed (was refused): never picked by the Autopilot or generator. The settings panel still needs one tick. Decided 04/12/2026 (open item 1) |
| Fallback | A set with no Move FX on → every non-excluded Move FX (was no movement); Colour FX unchanged. Both warn (`autopilot_status.warnings`). The generator falls back the same way. Decided 04/12/2026 |

## v22 Part B (Axis set, stands, pan / tilt readout, clear calibration)

Brief `docs/v22-brief.md`, plan `docs/v22-plan.md` (Part B). Branch `v22-axis-set`.

| v22 Part B | |
|---|---|
| Solver (B-solver) | `stagegeo.axis_pose`: unknowns facing ψ and tilt zero, for each pan sign; 12 starts per sign; per-touch error in degrees and cm (room size from the 3D room). **The level is not solved**: the yoke is assumed plumb from the mount, as Beam match does. With 1° touch noise a level fit was ill-conditioned (p95 20–35 cm at 6 m, worse than assuming level). Each degree off level costs up to ~25 cm at 6 m; the manual says to level the stand / truss. Plan deviation, decided 04/12/2026 |
| Touch rules | Without Z, X and Y must both be wall touches (floor lines alone can't fix tilt zero and the pan sign). Side mounts touch Z, Y and down. A wrong mount is detected only with a floor-line touch (the up / down mirror fits walls exactly); tilt zero outside the channel or a 10° misfit runs the mount check, which names the better mount. Ambiguity (rival pan sign within 4× cost and > 10 cm apart at 6 m) refuses with "re-touch Y". Plan deviations, decided 04/12/2026 |
| Noise target | Level heads, touch noise uniform 0–1°, 300 cases over the four mounts: 95 % of aims within 10 cm at 6 m, all within 15 cm (`test_v22_axisset`). Decided 04/12/2026 (open item 3) |
| Session (B1) | `axisset.AxisSet` on the calibration session (guard, lighting, held position, backups). Actions `axis_set_start/touch/untouch/solve/test/save/cancel/copy_pair` on `/api/calibration`. A touch is the head's output (`App.head_output`, from the last frame after the rule layer, inverted channels undone); a head in `rules.clamped` is refused. Sources `axis`, `stand`, `approx` (the last two badged Approximate). Decided 04/12/2026 |
| Stands (B3) | `stands.py`: `data_dir()/stands.yaml` and the show's `stands.yaml` (copies of stands its heads use; read when this laptop lacks one). Actions on `/api/calibration` (`stands`, `save_stand`, `apply_stand`, `rename_stand`, `delete_stand`), one `store.apply` per change. Decided 04/12/2026 |
| Readout (B4) | `GET /api/heads/output` (every moving head: out 0–1, dmx coarse / fine, degrees, limited, invert); `js/padreadout.js` polls it at 4 Hz while on screen, on all four pads. A typed value is sent as `(c·256+f)/65535` (16-bit) or `c/255` (8-bit) through the `position` override, which puts out exactly those bytes. Decided 04/12/2026 |
| Clear (B5) | `clearcal.py`, action `clear_heads {heads, keep_position, dry_run}`; dry run lists unaimable stage points, stage-space Move FX that won't play, Follow, head trim and room zones no longer protecting the heads. One backup; Undo toast. Never touches stands, points, room zones, limits, exclusion zones or types. Decided 04/12/2026 |
| Gizmo | `view3d/extras.js` `axisGizmo`, shown while an Axis set runs. Decided 04/12/2026 |
| Format | 19 (no upgrade step). Decided 04/12/2026 |

## v22 Part C (Move FX master size)

Plan: `docs/v22-plan.md` section C. Show file format 20.

- `movemaster.py`: `autopilot: move_master: {size_m, default_throw_m, midi_range_m}`, the C1 factor table (r = S x factor; Float / 0.35, Audience / 4), `MASTER` (live, glides over GLIDE_S like the head trim), head-space metres -> pan / tilt (`head_amp`, distance from the head's saved 3D place to mid-stage, else the default throw).
- Per FX `size`: none / `master` (follows), metres (override) or `as_before` (pre-v22 params). `fxbanks._apply_ride` marks the Autopilot's Move layer with `size_master` / `size_k` (factor x Ride); `Move.render` turns that into `size_m` (stage space) or per-head pan / tilt amplitudes (head space). Order: S -> Ride size -> head trim -> rule 8.
- Master and MIDI `move_size_master` are live controls (gig lock lifted for that change only); per-FX sizes are store edits (refused under gig lock).

Deviations from the plan:
1. The format 20 step pins **every** rig, with or without an `autopilot:` block (any rig can run the Autopilot with the defaults), and every shape FX that has no size yet, whatever its params (output byte-identical).
2. The glide is on the Master (one value, like the head trim), not per layer and head. An override change or a new look starts at its size.
3. Position stays "no size" (its drift is a share of pan / tilt, and is edited in its own panel).
4. The 3D outline is drawn for Master changes only, at mid-stage on the floor (not on the playing FX's own plane / centre point).
5. The "approx size" note is in the FX settings panel, not a tile badge.

## v22.1 (stage points and room zones after Axis set)

Asked 04/12/2026 after a rig test: Axis set worked, but setting stage points and room zones meant going through the Calibrate wizard's marks. Branch `v22.1-points-zones-3d`. No show file change (format 20).

| v22.1 | |
|---|---|
| 3D Points & zones | `view3d/pointszones.js`: toolbar toggle and panel. Point: one room click (floor / wall / prop) + name → `/api/store/point store {at}`. Go → `/api/aim` with every calibrated head. Zone: Box (opposite corners) or Circle (centre, edge) on the floor, from / to heights (default 0–2.2 m) → calibration `room_zone`. Delete → `delete` / `room_zone_delete`. Off under gig lock. Decided 04/12/2026 |
| After a save | Axis set and Beam match Save nudge the Points & zones button (no automatic panel). Decided 04/12/2026 |
| Calibrate page | First open goes to Stage points when a head is saved and there are no wizard aims; steps 1–4 show a skip row. Badges: axis → Axis set; stand, approx, edited → Approximate. Decided 04/12/2026 |
| Axis colours | `extras.AXIS_COLOURS` (X #e5484d, Y #30a46c, Z / Down #3e63dd) on the gizmo arrows, their tip labels (`textSprite`), the Axis set tabs, instruction chip, Set and Solve rows. Hung head: Z arrow down (display only; the solver already took Z as down). Side mounts keep Z up for now. Decided 04/12/2026 |
| Fixes | 3D scene and `segmentHitsZone` read circle zones as `{centre, radius}` (the rig's form). Beam match strings renamed `beammatch.*` (they shared names with the curve match). Decided 04/12/2026 |

## v22.2 (Set up head, reworked and simplified)

Asked 05/12/2026 after a rig test: Axis set worked but was confusing (Pose and Mount both set the mount, X said stage right but +x is stage left, a Floor / Wall choice, steps spread over three panels). Plan `docs/v22.2-plan.md`. Branch `v22.2-head-setup`. No show file change (format 20).

| v22.2 | |
|---|---|
| Wizard | `view3d/headsetup.js` replaces `axisset.js`: Setup block (badge, Set up head, Save as stand, Clear, Other methods ▸ Beam match) and a five-step panel: Location (x / y, floor pick), Height, Mount (+ From a stand), Point (Axis set session), Check. Steps 1–3 save at once through `/api/view3d/place`. Decided 05/12/2026 |
| One mount | Mount buttons post `{mount, pose}`: the rig `mount` (calibration) and `place3d.pose` (display) together. Pose / Face / Tilt hidden for moving heads in `setup.js`. Decided 05/12/2026 |
| Line touches | X / Y: residual = beam in the upright plane through the head and the axis, on the axis's side. Wall and floor touches are special cases, so old saves solve. Z required; tilt zero from Z. Default ref `line`. Decided 05/12/2026 |
| No mount search | The mount is the person's. Per-touch errors (over 10° refused, steep touch refused, Z off the tilt channel). Noise test: 95 % within ~10 cm at 6 m with 1° touch noise. Decided 05/12/2026 |
| Check front | `axis_set_check_front` aims at (0, 0, 0) with the unsaved result. A mirrored X (same as an inverted pan) and a wrong mount fit the touches perfectly, so the 3D Save is disabled until the person answers Yes. Decided 05/12/2026 |
| Wording | +x = stage LEFT (the audience's right) in the UI, gizmo, manual and side-mount tooltips; `tests/test_v22_2_wording.py` checks the text against `stagegeo`. Side-mount physical direction still to confirm on a real side-mounted head before the maths changes. Decided 05/12/2026 |

## v25 (new Move & Colour FX, aim performance)

Brief `docs/v25-brief.md`. Branch `v25-new-fx` from `main` (after v23 Part A), one commit per batch. No rule changes (`rules.py` untouched), no show file change.

| v25 | |
|---|---|
| Aim cache (Batch 1) | `HeadPose.matrix` is a `cached_property`. `_nearest_reachable` remembers its last 4 results per pose (256 poses), keyed on the head-frame direction rounded to 1e-4 and the limits; the grid stays at n = 48 (a coarser grid can lock onto the wrong one of pan's two solutions). Its result never depended on `current`. Decided 06/12/2026 |
| New Move FX (Batch 2) | `searchlight` and `beat_step` are `move` patterns (`hold_ratio`, `steps`); Can-can is `tilt_sweep` with `alternate` (odd / even by layout X). All three follow the Move master (`FACTOR` 0.5) and are in `versions.AFTER_20` (nothing "as before" to keep). Searchlight and Beat step aren't head-trimmed (like Random positions); Can-can is (a tilt sweep). Decided 06/12/2026 |
| Colour FX (Batch 3) | No "Colour wipe" (it's `dir_fill`). `dir_fill` `edge: soft` = `SOFT_EDGE` 0.15 of the rig, the edge's front runs from -0.075 to 1.075 so nothing stays half-blended, all clear modes; `hard` stays the default (golden frames unchanged). Asked 06/12/2026: yes. Paparazzi is a `random_flash` item (`fxbanks.CRISP_FLASH`: Feel size scales `rate_hz`, fade / size leave `tail_s` / `bit` alone); Darkness already thins it (auto-gate). `bar_mirror` in `effects/v8colour.py`: lit-aware, `abs(px - (n - 1) / 2)` per bar, softness = max(`soft`, the look's fade edge). Decided 06/12/2026 |

## v26.2 (tempo from the groove)

Brief `docs/tempo-auto-seed-brief.md` (rig 08/12/2026: the Band kit has no `count_in` role, so `drums` never locked). Branch `tempo-auto-seed` from `main`. No rule changes, no show file change (the new settings are optional keys in the rig `tempo:` block).

| v26.2 | |
|---|---|
| Estimator (A1) | The v6 comb score (beat + half-beat resultants), not an IOI histogram or autocorrelation: it is already tuned to kick/snare over hat 8ths / 16ths and fills, and the tracker uses the same score, so the hand-over is seamless. Window `window_s`, role weights as the tracker. At least 4 kick / snare onsets in the window, else "no kick/snare in window" |
| Octave (A2) | Best comb grid in `bpm_min`–`bpm_max` (default 70–180; `bpm_max` >= 1.5 x `bpm_min`), then x 0.5, 2/3, 1, 1.5, 2 inside the range, each refined +-3 % and weighed by confidence x eighths fit (`exp(-abs(log2(hits a beat / 2)))`), so half time reads at the snare-on-3 tempo, a ballad's eighth hats don't double it and a shuffle isn't read as its triplet. Phase from kick + snare only (swung hats don't pull it) |
| Lock (A3) | Candidate holds within `lock_pct` for `auto_seed_beats` (default 8) at `confidence`; then `seed(..., "groove", beat_at = last beat on the grid, keep_onsets)` and the v6 tracker (deadband, jump, glide) takes over. While following a groove seed the tracker takes its phase from kick + snare too (shuffle); tap / count-in seeds keep the v6 phase |
| Overrides (A4) | Any tap / count-in calls `seed()`, which replaces a groove seed at once; the groove never replaces a tap / count-in except after a stop / loss (A5) |
| Re-seed (A5) | A hit after more than `count_in_silence_s` of quiet (having played since the last seed) clears the onsets and arms the groove seed; so does staying in freewheel for 2 x `auto_seed_beats` while playing. Armed: freewheel at the old tempo, no tracking, until the new groove seeds; no glide (the seed sets the tempo directly) |
| Fills (A6) | A tom fill or random hits stay under the confidence threshold or fail the 8-beat hold (tests) |
| Settings (A7) | `auto_seed` (default true), `bpm_min`, `bpm_max`, `auto_seed_beats` in `BeatParams` (live via `set_tempo_params` / API, saved to the rig `tempo:` block, Monitor › Tempo › Settings with named labels) |
| Diagnostics (C1, C2) | `tempo_status`: `candidate_bpm`, `candidate_confidence`, `waiting_for` ("" once locked). The tracker's `on_seed` callback queues a note the Autopilot logs on its next tick ("tempo locked 120.0 BPM (groove)", trigger `tempo`) |
| Unchanged | With `auto_seed` off the tracker is exactly v6; tap / count-in replays match `tests/data/golden_tempo_seeds.json`, captured from the v6 code (`tests/tempo_golden.py`), with `auto_seed` on as well for replays without a stop |
| Not done | Rig items from the same night (note 27 Drum mode trigger on the kit, D2XX open on COM3) wait for the rig |

Decided 08/12/2026.

## Bug run 09/12/2026 (Drum page width, pickers, Move FX master size, Random positions moving)

Brief `docs/bugs-2026-12-09-brief.md`, plan `docs/bugs-2026-12-09-plan.md`. Show file format 21.

- B1 / B2: the Drum page uses the whole window; the shared tick-box picker floats its open list (position: fixed) beside its summary so a table's scroll box can't clip it (phones keep the bottom sheet, `.does-target` opens in place).
- B3: changes the v22 Part C decision "old rigs pinned as before": format 21 drops every `size: as_before`, so every shape Move FX follows Master unless it has its own metres. Own metres still win over Master (no hard master; open item, assumed by the brief). `set_fx_size {fx: all}`; the Master status reports `following`.
- F1: `random_moving` (Random positions moving): a centripetal Catmull-Rom curve through random spots, lit, never stopping; low mood uses its own time per spot (the Autopilot marks its Move layer `mood: low`). Follows Master from the start (`AFTER_20`).

## v27 (STANDBY master key)

Brief `docs/v27-brief.md`, plan `docs/v27-plan.md`. Branch `v27-standby` from `main`. Show file format 22 (rig `standby:` block, haze `pause_standby`).

- Priority BLACKOUT > MASTER off > STANDBY > DRUM > held Look > between songs > Autopilot, kept in one place: `engine.PRIORITY` with `Engine.layers()` / `drum_live` / `output()`. STANDBY is a separate engine source laid over the running one, so Resume is a crossfade back and the show underneath keeps its state. The rule layer (rules 1-8) runs on its frames as on any other.
- STANDBY suspends DRUM (`drum_live`) without changing `engine.drum`; Override holds and Flash FX wait under it.
- The slots reuse the between-songs picker and `App.moment_player` (the same path as the between-songs scene): a scene plays as authored, a generated look without Darkness.
- The Autopilot is paused (`pause()`: clocks shifted by the gap, no changes, between-songs / song-start detection off); setlist song starts don't send gear messages.
- Assumptions (brief silent): STANDBY can be turned on with MASTER off (stays dark, the key says "needs MASTER"); Next look with a held Look behaves as Resume (the hold wins); the key colour is magenta (`--standby`).

## Fixes #100–#107 (rig 16–17/12/2026)

Plan `docs/fixes-100-107-plan.md`. One branch and PR per batch.

- Points (#100): a rig point with no place stays unplaced in the v26 move (it never gets a made-up `at`); saved places are never rewritten on load; shared / made-up places are warnings only.
- Copy to pair (#101): `how: mirrored | same`, onto the partner's own 3D place; without `how` it's read from mount + facing and refused when ambiguous (never guessed). A pose is Calibrated only with a measured error and a measured source (`HeadCal.approximate`).
- 3D place (#103): every calibration save sets place3d pose (hung / upright) and face; an old mismatch is drawn from the calibration and flagged, not rewritten.
- MCP refusals (#104): StoreError / LockedError / ConfigError / ValueError / KeyError / PermissionError come back as `Refused: <reason>` text; anything else stays an SDK error. `set_autopilot on` goes through `/api/autopilot/power` (gig lock refuses).
- Open DMX (#105): `break_method: auto` falls back to serial break when D2XX can't open the interface (logged, `fallback` in the timing); `d2xx` by name still fails.
- Node link (#106): the link asks for status every 0.5 s with no reply and reopens the port after 3, 6, 12, 24 s; a USB board that's a known MAIN gets a 15 s probe.
- Head setup over MCP (#107): `axis_set_start from: pose` seeds a touch per axis from the saved pose (nothing moves); once a sideways axis is really touched the seeded sideways axes drop out of the solve (Z and pan direction stay). Only real touches are saved in `touches` (no new key, no format change). `head_jog` steps are whole DMX bytes (coarse = 256/65535 on 16-bit). `edit_head_pose` writes source `edited`; tilt invert is the head turned 180° on its yoke (tilt_range stays positive). `test_point` uses an Axis set's unsaved solve for that head.
- Head setup jog (#102): one step module (`js/dmxstep.js`) for the pad's arrow keys and the readout's ± / wheel: coarse = one coarse byte, fine = one fine byte (8-bit: one byte), fine carries into coarse. A pad starts from its head's held position and takes the head's real position before a nudge or drag when it hasn't sent for 500 ms. The pad stays in DMX terms (right = pan up) on every mount: during setup the pose that would say which way the beam goes is what's being measured.

## Gig fixes round 2 (20/12/2026)

Brief `docs/gig-fixes-2026-12-20.md`, plan `docs/gig-fixes-2026-12-20-plan.md`. One branch `fix/gig-2026-12-20`, one commit per item.

- Single instance (G5): one copy per laptop. Windows named mutex `Global\0.05DMXSuite` plus `run/engine.lock` (JSON: pid, exe, shows, port, started) in the app data folder; a lock whose PID is dead is cleared. A second launch tells the running app (`POST /api/instance/second`, local only) and exits without a window or engine; the running app comes to the front and asks before switching to a different show. `dmx-suite run` (headless) refuses a second engine; the simulator skips the lock. Close the other copy kills only a PID that holds the lock or the port and runs this app's exe, after a confirm. Node ports (VID 303a) can't be Open DMX outputs and FTDI ports (0403) can't be node outputs.
- MCP and app on one show (G6): before every tool call the MCP asks the running app for its show (`GET /api/instance`, 1 s) and re-opens on it when it differs from `--shows` (back on `--shows` once the app stops); logged. A save answer is tagged `(live)` when a non-GET call reached the app, `(file only)` when it went to the file. The MCP has no drivers: it never opens a serial or MIDI port.
- Pose and place (G10, #100 / #101): the 3D place is the authority for where a head is. On rig load each calibrated head with a place3d entry gets pos = place3d `at` + R·z·(size_m z × 0.75) (`place3d.beam_origin`, the 3D view's lens height); the stored `pos` is a record, used only when the head has no place3d (older files: nothing moves). Every calibration save (`sync_place`) writes place3d `at` from the saved pose, creating the entry if needed. Copy to pair: axes only; the mirrored rotation equals a reflection about the head's own vertical plane (same as about x = 0); position from the partner's saved place, else its own pose, else the source mirrored. Check: `place3d.aim_check`, tolerance 1°, unreachable points skipped. No format bump this round (a bump rewrites every file in `shows/`, which the brief keeps untouched); loaders stay tolerant instead.
- Points (#100): `put_point` keeps the old x / y / z when the value has none (only `at: null` unplaces); v3 `stage` words convert only for a point with no place. Restore: per point now sharing a place, the newest backup where it was elsewhere and not sharing; the first point to reach the spot keeps it.
- Held heads (H): `engine.held_at` per hold; the engine tick lets go of holds older than rig `autopilot: hold_release_s` (default 60, 0-3600, 0 = never) unless `hold_keep` (the calibrator's `session_open`: wizard heads moved, Axis set / Set up head or beam match open). The Autopilot calls `on_release_holds` after Autopilot start and Next look (outside its own lock). `stagepoints._guard(autopilot_ok)`: Test and aim allowed with the Autopilot on (show and gig lock still refuse); `fine-tuning` keeps the old guard. Releases are logged (`hold_log`, last 20). Claude releases through `/api/points/show {action: release}`.
- Drum mode (G7): rig `autopilot: drum_mode` (true / false / empty = on when the show has an input with a drum role or a kit piece). Off: the Autopilot ignores drum activity (no gap timer, energy, fill / build / breakdown, and `_input_hit` doesn't feed the tempo); layer timers run on the clock. Drum mode is not coupled to the DRUM button (rule 2 unchanged; open question for Glen whether Drum mode off should also refuse DRUM). `st.between_why` = gap / manual / walk_off; Between songs off clears gap / manual between (walk-off stays). Due timers wait for the next bar (`App._bar_wait`, 4 beats at the heard tempo) only in Drum mode. No format bump: `drum_mode` is an optional rig key.
- Fill + crash (G8): `groove.py` keeps a per-song groove baseline (weighted hit rate and tom + snare strength / s; first 8 bars after the energy window fills, then a 60 s drift; the previous song's baseline until the new one is in). Fill = tom + snare hits over 1.5 x the tom + snare baseline (default 2.0 before learned), 2+ toms, `hits` or more; crash = `cymbal` role, not `hat`, and the input's id / name / kit zone says crash, or names none of ride / hat / hh / bell / china / splash. Cooldown 4 bars (tempo) else 8 s from the last fill change; suppressed ones counted in state, not logged as decisions.
- Energy (G9): mood energy = weighted rate / `full_rate` (default 6 -> 8; the key keeps its name, now in weighted hits / s: no format bump, an old 6 reads higher); weight x (0.5 + 0.5 x strength) so a louder groove isn't a build on its own. Song energy = 0.6 x rate / baseline up to the baseline, then linear to 1.0 at 1.5 x (before any baseline: 14 weighted hits / s = 1.0); the build / breakdown trend runs on song energy only once the groove is learned (history cleared then, so the learn step isn't a build). The v6 replay (`tests/data/v6_autopilot_decisions.json`) was regenerated: its kick + snare at 2 hits / s is LOW and 4 MID (it saturated at HIGH before).
- Alert sound (G11): `AlertCenter.beep_at` (the page beeps on it; `new_at` stays the banner time). `sound` off / critical / all, `ignored` and `prompted` kept in `alerts.json` (any rig; mutes stay per rig). Per episode `beep_due`: engine / output critical at once; node offline (state bad) +30 s as critical; other warnings +10 s (Sound: all, not under gig lock); badge-only = node weak / warn and haze (no banner, no beep); an Open DMX output reports `fps_pct` and beeps (All) after 10 s under 50 %. Unstable = 3 episode starts in 300 s: banner only in that episode, no beep (except engine / output) until 300 s without a new episode. One beep per update however many alerts are due. Claude can POST /api/alerts (sound, mute_device and the banner actions).
- Haze page (G12, design `docs/design/haze-page-D.html`): one screen, theme 005 colours scoped to `#page-haze` (haze `#ffd23a`, selected `#2a2612`, fan `#2fd6e2`). HAZE fader = the level of the mode in use (`Haze.set_level(v, "mode")`: Auto -> `pulse_level`, marks a preset modified; else `level`); FAN fader = `Haze.set_fan_level` (>= fan min), both live, not saved; FAN and the Fan card only on a 2-ch machine. Timeline from `Haze.history` (last 300 s of output runs and fan-above-idle runs, next pulse). `variation_pct`, `mood_link`, `mood_every` removed: no show file format bump this round (bumping would rewrite every rig in `shows/`, which this round can't touch), so the loader keeps accepting the keys and drops them (`rig.drop_removed`, presets too), the next haze save writes the block without them, and `haze_change` refuses them. Machine settings live under **More (machine)**. Rule 5 unchanged.

## Decisions and open questions

Decided 26/11/2026:

| Item | Decision |
| --- | --- |
| Language | Python |
| Laptop | Windows only |
| Claude / MCP | Runs on the gig laptop |
| First output | Enttec Open DMX until the node firmware is ready |
| Fixture setup | Imported from the current Daslight show file |
| FCB1010 | Current program change numbers kept for now |
| Drum flash with MASTER on | v11: with DRUM on, flashes; DRUM off, none. With MASTER off: never (was: only with MASTER off) |
| Flash colour | v7: none. A hit is a gate on the playing look (see "Drum flash gate (v7)") |
| Smoke machine | Variable output; warm-up not a concern |
| App name | 0.05 DMX Suite (working name) |
| Node fallback look | Something basic |
| Presets | Rig configs (sizes / layouts), not venues |
| Show files | OneDrive Music folder, next to the Daslight files |
| Other Daslight features | None needed |
| USB protocol | `0xA5` framing with CRC-16, full spec in `docs/PROTOCOL.md` |
| Node ↔ receiver radio | ESP-NOW broadcast, 512 channels as 3 chunks, no reassembly wait |
| Pairing key | Compiled into all firmware (build flag); radio packets carry a hash of it. Filters other gear, not encryption |
| Blackout | Sticky panic: stays black, does not time out into the fallback look |
| Unassigned receivers | Follow universe 0 so a fresh rig works before naming |
| Receiver with no node | Holds the last frame 5 s, then black; after 60 s every light full on every colour, haze off, strobe / reset at default, heads within limits (firmware 0.5) |
| Blackout and haze | Blackout darkens every light including the kick light, but leaves haze running (haze has its own off) |
| 2-ch haze machines (gig fixes 19/12/2026 G1) | Haze types are `1ch` (role `haze`) or `2ch` (`haze` + `haze_fan`), with optional DMX ranges (`haze_dmx {start}`, `fan_dmx {start, floor_pct}`) and `min_useful`. Built-in Antari Z-350 (`fixtypes.py`), added to fixtures.yaml when picked. Rig `haze: fan:` {mode fixed / follow / pulse, level, min, run_on_s, idle}; the fan comes from the haze controller only (rule 5, `engine.haze_slots` covers both channels). The brief asked for haze ch1 to 0 under MASTER off / BLACKOUT; this row's decision (blackout leaves haze running, the `pause_blackout` link stops it) is kept, flagged for the band: with the link on, haze is 0 and the fan idles; never forced off. Format 23 turns a haze type with a fixed ch2 into the Z-350 and moves the fixed value into each rig's fan level (backed up). Decided 19/12/2026 |
| Startup state | v7: setting `startup` (app data, per laptop): `autopilot_low` (default) = MASTER on, haze off, mood LOW, Autopilot on once any output reports ok / warn / sim; `resume` = the v4 restore and the rig's `startup.master`. Command-line --setlist / --show / --scene win |
| Kick light and flashes | v11: under DRUM the kick light is a drum light like any other (flashed, the scene's colour) unless excluded; MASTER off it stays on (exempt), no flash. Was: never flashed |
| Drum flash while blacked out | Ignored |
| Haze max on-time | Hitting `max_on_s` forces haze off for `rest_s`, then the mode resumes |
| MIDI on Linux | `python-rtmidi` is an optional `hw` extra; the simulator works without it |
| Effect timing | Every effect is time-based (`period_s` per cycle, `spread` 0-1 across the group), independent of frame rate |
| Installing on the laptop | Windows installer (PyInstaller app + Inno Setup), no Python needed; built by GitHub Actions or `installer/build.ps1` |
| Desktop program | `0.05 DMX Suite.exe` opens the UI in its own window (pywebview on Windows' WebView2, standard on Windows 11), with a tray icon; closing hides to the tray, Quit is in the tray menu. Same screens as the browser UI so phone access stays. Console `dmx-suite.exe` kept for Claude Desktop (MCP) and fault-finding |
| Installed show folder | Picked in the installer, default `OneDrive\Music\0.05 DMX Suite\shows`; saved as `DMX_SUITE_SHOWS`; starter shows only if the folder is new; never touched by upgrade/uninstall |
| Claude Desktop hookup | Installer option (on by default) runs `dmx-suite claude-setup`, which updates every Claude Desktop config found (standard and Store installs) |
| Moving colour-only heads in scenes | A movement layer that includes a colour-only head is rejected at load, not silently skipped |
| Lights no longer in the patch (v23 A2) | A scene layer (or step target) naming a light or group the patch no longer has skips it with a warning, so an old show still loads and plays; saving a scene that names one is still refused. Removing a fixture also takes it out of every rig setting keyed by fixture (points, 3D place, calibration, mount, head zones, auto classes / exclude, drum exclude, MASTER exemptions). Decided 05/12/2026 |
| Heads move dark | `random_move` has `dark_move_s`: the head is blacked (via colour) for that long after each new position |
| Find fixture | Lights the one fixture full white, ignoring MASTER, grand master and the kick light; head limits still apply |
| Channel tester | Raw values over the show output until cleared; refuses the haze channel |
| Missing fixtures in a scene | Skipped; a layer can name a `fallback` group to use instead (see "Missing fixtures in shows") |
| Fixture import | Open Fixture Library JSON first (`dmx-suite import-ofl`, or the Fixtures page); always lands as `verified: false`. R7: wheel slots, pixel matrices, 16-bit; export with `export-ofl` |
| Setup page | Setup tab in the UI (phase 5); console commands kept |
| Auto shows | Generated per step from a style (colours, energy, head mix, patterns, movement), deterministic per seed, checked against the hard rules like any scene |
| Set steps | `step_s` steps are fixed timers; `step_beats` steps follow the beat clock (v6: drums / tap / MIDI clock; 120 BPM when none). (Was: tap changes effect speed only; superseded by v3.2 step_beats and v6 Part B, 28/11/2026) |
| Tap tempo | Effects are timed at 120 BPM reference; a tapped tempo (pedal or a mapped drum note) scales effect time and lines up on the tap (v2 R5: also kick or MIDI clock, see Beat sync) |
| Set pedal outside a show | LOW / MID / HIGH goes to the current show if it has that set, otherwise the first show that does |
| Resume after restart | Live runs save show/set/setlist song/MASTER on every change to app data (`%LOCALAPPDATA%\0.05 DMX Suite\state`, one file per show folder; v1's `shows/.state.json` is moved there once); restored on start if under 12 hours old; v7: only with Setup › Start-up = Resume (default is the Autopilot start-up) |
| Missing fixtures in shows | Auto shows only use fixtures in the rig; hand-written scene layers can name a `fallback` group |
| Kick light in auto shows | White most steps, the show colour about 30 % of steps |
| Browser UI | Standard-library web server + server-sent events; no build step, no internet needed |
| UI access | Localhost only by default; Host header must be localhost or an IP (blocks DNS-rebinding). v2 R6: PIN sign-in for phones replaces the token link (see Access (R6)) |
| Gig lock | Blocks file changes, preview, Claude haze changes, MIDI map save and node naming; the band's live controls still work; survives a restart |
| Claude haze control | off / manual / pulse only; boost stays on the footswitch |
| Preview | Plays under the current MASTER (rule 1), so with MASTER off the rig stays dark and Claude is told so |
| Edits | Staged and checked against the whole show folder (every rig) before writing; previous file kept in `shows/.backups/<date-time>/`; writing YAML drops comments |
| Live reload | Scenes, palettes, shows, setlists and MIDI map reload straight away; fixture/rig changes need a restart |
| Claude without the engine | MCP edits the show files directly with the same checks; live tools report the engine isn't running |
| Universes | 0-15 per fixture; every universe rendered and sent each frame (and on drum hits) |
| Port-specific MIDI | Mappings can name an input (`port`, part of the port name); a port-specific mapping wins, so SamplePad and TD-25 can share ch 10 notes |
| Stage plan | Replaced in v2 R2 by the grid light layout (see "Light layout" below); v1 metre stage plans upgrade to grid cells (file format 3) |
| Status bar | Engine fps, every output driver, MIDI inputs, Claude (MCP check-in every 20 s; last tool), open screens, nodes; red banner + beep when anything drops |
| USB DMX unplug | Enttec Open/Pro and the node keep the show running when unplugged and reopen the port every 2 s |
| MIDI hot-plug | Wanted ports (rig `midi_inputs`) rescanned every 2 s; reconnect under a new name; status shown as connected/unplugged |

Decided 26/11/2026 (v2):

| Item | Decision |
| --- | --- |
| Audience | General use, not just 0.05; 0.05 is the reference setup |
| Platform | Windows only |
| Licence | MIT; no telemetry |
| Name | "0.05 DMX Suite" kept for now |
| UI first | Everything can be done in the UI with no YAML or Claude; MCP is an optional extra |
| Rule profiles | Rules split into safety rules (always on) and profile rules (per rig config); "Generic" and "0.05 band" profiles ship; existing 0.05 shows run under "0.05 band" unchanged |
| Strobe limit | Not included: no rate limit on flashing (decided 26/11/2026, replacing the earlier 3 Hz safety rule). Flash effects and drum hits run at the rate set |
| File versions | `version:` in every show file; older files upgraded automatically after a backup; newer files refused with a clear message |
| Light layout | Grid layout (one square per light or pixel, group tabs, zoom) replaces the metre-based stage plan; beam lines kept as an overlay |
| Navigation | Page menu down the left-hand side; bottom bar on a phone |
| UI stack | HTML/JS in the desktop window, plain ES modules, no build step, works offline |
| Scenes and shows | Scenes built on screen from a selection; shows hold steps (Daslight super-scene style) that repeat a scene N times or hold for a time or bars, with an optional fade per step |
| v2 features | Spatial effects, effect spread, busking page, beat sync, undo/redo + copy/paste, OSC input added to v2 (26/11/2026), alongside fades, Art-Net/sACN and the fixture editor |
| Access | PIN or password on the UI and API; localhost only until LAN/phone access is turned on |
| Colour mixing for old types (R7) | Off for every type that existed before R7 so the 0.05 shows look exactly as they did; turn on per type on the Fixtures page |
| Show file (26/11/2026) | One `.dms` file per show (Glen, option 1): opened through a working copy, saved on every change, double-click to open; show folders still work; v7: setting `save_mode` auto (default) / manual: manual keeps changes in the working copy (`DmsProject.dirty`) until Save (`POST /api/project/save`, Ctrl+S); open / new / Quit with unsaved changes ask (API 409 unless `save` or `discard`). Launch opens the top Recent entry when no --shows is given; missing = a note + the default show folder |
| Set steps (v2) | Fixed timers stay the default; a step can instead follow the tempo (`hold_beats` / `hold_bars`) |
| Crossfades (R5) | `Crossfade` source mixes the old and new looks over `fade_s`: colour channels blend, wheel and gobo snap, a head whose position changes goes dark, moves and fades in, channels unused by the new look end at 0 (rule 4), haze untouched (rule 5). Used for show steps, rig `change_fade_s` (default 0 = cut, as v1) and busk release |
| Show steps (R5) | `steps:` of `{scene, repeats | hold_s | hold_beats | hold_bars, fade_s}`; set `fade_s`, `order` sequence/random, `loop`. `repeats` counts the scene's `length_s`. v1 `scenes:` + `step_s` read as steps with `hold_s` (no format bump: both forms load). Live page shows the step, repeat count and time left; tap a step to jump |
| Beat sync (R5) | Rig `tempo: {source: drums|tap|midi_clock|off, kick_note, timeout_s, + drums tracker settings}`. v6: `kick` reads as `drums` (beat.py: every drum weighted, tap / count-in seeded, comb tracker within +-15 % of the seed, 8-beat median, 3 % / 4-beat deadband with a glide, 15 % / 8-beat jump guard, phase nudged by rate <= 10 % a beat, freewheel at the last tempo under the confidence threshold, never back to timers). Without a kick-role input the rig's `kick_note` still feeds it. MIDI clock: 24 ppqn, start lines up the beat; clock messages kept out of the monitor; a lost clock keeps the last tempo for `timeout_s`, then fixed timers. `off` keeps the tempo (120 if none). Effect clock stays continuous on tempo changes (the old snap jump is gone). Global `speed` 0.25-4; layer `beats`. Ableton Link left out: no maintained Python binding for Windows |
| Busking (R5) | `shows/panels.yaml`, one panel per show or `default`; widgets colour/flash/solo/effect/go/fader/haze; MIDI/OSC action `busk`. Overrides sit above the show and below the rule layer; release crossfades back over `release_fade_s`. The static look is kept separately from what's shown, so overrides and held head positions are never baked into it |
| Show file saves (v2) | ruamel.yaml round trip: only changed data is rewritten, comments kept, unchanged lines keep their spacing; result must read back (PyYAML) as exactly the saved data, else written plainly. MIDI map saves go through the store (validated, backed up). Restore only takes `.yaml` files. Logs and resume state live in app data, not the OneDrive show folder |
| File format versions | Show files carry `version: 2` (format, not app version); no `version:` = format 1. One reader for every loader: newer formats refused, older upgraded in memory, then written back at start-up (`ShowStore.upgrade`, originals backed up, comments kept, not gig-locked). Format 1 → 2: rigs get `profile: 0.05_band`. Data from the UI/Claude is taken as the current format unless it says otherwise |
| Engine faults (v2) | Any error while rendering is caught: logged (once a minute per message), the engine drops to the static look, and if that fails too it keeps sending the last good frame; the status bar shows "Engine: fault" for 5 min. Driver and frame-listener errors never stop output |
| Loop timing (v2) | Frames on a fixed 40 Hz grid; early wakes (control changes, faders, flash ends) never move it. A control change sends once (no second frame from the loop). `time.perf_counter` clock; 1 ms Windows timer while running |
| Broken show files at start-up (v2) | Values are range-checked at load (raw DMX 0-255, seconds, %, shapes), and any malformed file is reported by name. If the folder won't load, `run` uses the newest earlier version from `.backups` that does (on a copy; the folder isn't touched), shows "Show files: running the last good version", and switches to the real files once they load again (fix or restore) |
| Project basics (v2) | MIT licence; contributing guide, code of conduct, issue/PR templates, changelog, user manual in `docs/manual/`. One app version (`dmx_suite/__init__.py`, read by pyproject and the installer); the firmware keeps its own (`config.h`, the simulator matches it). No telemetry |
| CI (v2) | GitHub Actions on every push: ruff, mypy, pytest on Windows and Linux (the firmware parity test must run on Linux, never skip), `pio run` for node and receiver; the installer workflow signs the installer when the certificate secrets exist |
| Logs (v2) | `dmx-suite.log` in app data, INFO and up, 1 MB x 5 rotating; warnings also on the console |
| Updates (v2; from inside the app since 0.25.0, Glen 27/12/2026) | The installed app reads the latest GitHub release 15 s after it opens, then every 4 hours (the repo is public, no key); offline is silent. A newer one is offered beside the status strip and on Setup. **Update** asks, downloads, checks GitHub's SHA-256, runs the installer silently and opens again on the same show file. Refused while lights are live (an output connected and neither BLACKOUT nor MASTER off), under gig lock, from a phone and from Claude; never by itself. `dmx-suite update-check` still only checks. GitHub publishes a release when a new `__version__` is merged into main and its build passes (Glen, 27/12/2026) |
| Light layout (R2) | Grid cells, not metres: `layout: {id: {x, y, rot, shape, cols}}`, x/y the light's centre from the top left (back of the stage at the top), half cells; pixel lights draw each pixel as a square laid out as a row, ring or grid. Format 2 -> 3 converts metre plans at 4 cells a metre and drops `stage:`. Defaults: heads at the back, bars end to end, washes and kick at the front, haze to the side |
| Layout editing (R2) | Select by tap/shift-tap/box/lasso/group tab; move, align, space out, make row/ring/grid, rotate 45°, pixel shape; undo; save rewrites the rig's `layout:` (validated, backed up) and applies live |
| Groups (R2) | Stored on the fixture entries in fixtures.yaml; `POST /api/store/group` set/rename/delete; rename updates every scene, look, rig and MIDI map in one change; delete refused while used; names can't be a fixture id, kind or `all`; applied live |
| Themes (R2) | Folders under `web/static/themes/` (theme.css variables, logo, name); Neutral default, 0.05 shipped; chosen per laptop in app data `settings.json`; the page names itself with `application-name` meta (desktop app and installer smoke test check that, not the title) |
| UI text (R2) | Every string in `web/static/i18n/en.json`, filled by `data-i18n*` attributes and `t()`; tests fail on missing, unused or hard-coded text |
| Information buttons (v4.1) | ⓘ by sections and tricky controls opens a small popover (`info.<key>.title` / `.text` in `en.json`, `js/info.js`); it never blocks: no backdrop, an outside tap closes it and still reaches the control, Esc closes only it, keys pass through, gig lock is fine. Help paragraphs became popovers; warnings stay inline. The manual is served offline at `/manual/<page>.md` (`dmx_suite/manual.py`, stdlib Markdown, HTML-escaped; manual links stay in-app, http(s) opens in the system browser, other schemes are dropped). Browser: a new tab; desktop window: a side panel, never in place of the page. Decided 27/11/2026 |
| Open DMX timing (v4.1) | Break and MAB from pyserial `break_condition` (Windows: SetCommBreak / ClearCommBreak, the VCP equivalent of FT_SetBreakOn/Off), with 120 µs / 16 µs busy-waits as floors; on the VCP each is a USB request, so the real break is ~1-2 ms and the MAB ~1 ms (legal: 88 µs-1 s and 8 µs-1 s). The next break waits for the previous frame's wire time (513 × 11 bits at 250 kbaud ≈ 22.6 ms + 1 ms), because flush() returns when the chip has the data, not when it is on the wire: ~37-38 fps. RTS/DTR low from open, buffers purged (Enttec sample). D2XX optional, loaded if installed (v5). Decided 27/11/2026 |
| Palette bank (v7) | Palettes are a bank on the Autopilot page with FX-bank tile states (green playing, red excluded). Excluded = priority 0 in rig `autopilot: palette_settings` (v8; format 7 `auto: exclude_palettes` upgraded); all excluded = exclusions ignored. Tap plays (excluded or not). MIDI `exclude_palette {palette, excluded?}` (no `excluded` toggles), `POST /api/autopilot/palette`, MCP `play_palette` / `exclude_palette`; allowed under gig lock like FX exclusions |
| Layer timing (v7) | Layers move, colour, palette, darkness (v11: the drum item that rode with colour is gone). Rig `autopilot: timing: together|staggered`, `layers: {name: {every_s | every_looks | on: song|set, spread 0-50 %, locked}}` (defaults every_looks 1 / 1 / 1.5 / 0.5, spread 25). Together = v6 (a seeded session replays draw for draw; the reference was re-recorded in v11 without the drum draw). Staggered: one clock per layer, clocks start a quarter apart after a whole-look change, one layer per tick, each single-layer change through the quality rules with the playing feel kept; events: start / preset all, song_start all but `on: set`, mood all but `on: song`, next / fill / build / breakdown the clocked layers. Lock per layer (live `autopilot_lock`, start-up value `locked`) in both modes; replaces the Ride palette lock (`palette_lock` = lock palette). Darkness layer steps Auto darkness |
| Darkness Auto (v7) | Rig `darkness_mode manual|auto`, `darkness_auto {min, max, time_at_max %, hold_s}`; `set_darkness.<set>` a number (Manual value) or `{mode, value, min, max, time_at_max, hold_s}`. Auto: on each Darkness-layer change go to Max while time at Max so far < time_at_max, else Min (deficit counter); never leave a marker before hold_s (default the Darkness layer's interval; together: one look). Eases with the look's fade. A slider / CC / Claude value in Auto -> Manual (`dropped` shown). MCP `set_darkness {mode, min, max, time_at_max, hold_s, value, set}` |
| Kick light under the Autopilot (v7) | Takes the look's colour: its own layer with the colour item (the palette under pixel-only items), so the chase spread over the rest is unchanged. MASTER- and Darkness-exempt as before. v1 auto shows (`auto.py`, "white most steps") unchanged |
| Drum flash gate (v7) | `engine.flash(fixtures, velocity, length_ms, min_level)`: rule 2 renders a flashed light from its live look (colour, pixels, wheel, gobo, strobe/shutter, beam; else the type's default = open) at `flash_level = min_level + (1 - min_level) x (velocity - 1) / 126` (min_level default 0.6, per kit zone / map entry) x the flash master; a light the look leaves off, or a darkness black slot, stays dark. v11: needs DRUM on and MASTER on (see DRUM mode); the kick light is flashed like any other drum light. The v6 `show_colour` / white flash and `_flash_lit` are gone; format 7 drops `colour` from flash mappings and kit zones (white logged). Flash FX keep their own colour. Drum Kit and MIDI learn use the tick-box picker (lights by kind + groups); the kit picker saves when it closes |
| Head exclusion zones (v7) | Rule 8 extended: rig `head_zones: {head: [{name, shape rect (pan, tilt [lo, hi] %) or ellipse (centre, radius %), black}]}` (moving heads only), `zone_speed` (% range/s, default 100). `zones.py`: each zone a convex polygon (ellipse = circumscribed 72-gon); per head a ZoneFollower after the limits: a segment into a zone stops at a ring 0.55 x (speed / 40 fps) outside it (rounded corners, so the chord between two frames never cuts in), holds there on the entry half while the target is inside (an off-half target goes to the near end of that half: no flip across the middle), and once the target is out goes round one way (chosen then, kept) until the line is clear, then catches up; every held / sliding / catching step <= speed x dt. `black` zones: position passes, colour and dimmer off while the target is inside. Points (`point_problems`) and scene positions (`validate_scene`) inside a zone flagged. Test patterns use the zone-held position and don't nod into a zone. Store `put_head_zone` / `delete_head_zone` (scope head / type), `POST /api/store/zone`, `GET /api/zones`, live `zones_held`; MCP `list_head_zones`, `save_head_zone`, `delete_head_zone` |
| Addresses on Fixtures (v7) | Fixtures › Patch is the one place for universes, addresses and groups: inline Universe / Address with the range, clash rows red and Save blocked; the address map (live values, `layout.out` source) and the routing table in a collapsible panel (closed by default, remembered per screen), Print there. Groups: the tick-box picker of existing groups + "+ New group"; a group left with no lights is flagged with its users (`GET /api/groups/used/<name>`, `ShowStore.group_users`); saving is then refused by validation if anything names it, an unused one goes. Layout: stage + narrow strip (name, type, Find, Test = the v5 find-fixture pattern), universe tabs, status strip, groups from a selection, PNG patch sheet; no address fields |
| Tick-box picker (v7) | `web/static/js/picker.js`: grouped ticks (by fixture kind or device), All / None, a tick per group, summary when closed; one open at a time; 44 px rows on touch. Used by Between songs › Ignore inputs, then Fixtures groups (B2) and drum flash targets (D1) |
| FX settings (v8) | Rig `autopilot: fx: {id: {priority 0-5, restore, darkness follow|exempt|0-1, moods, min_s, max_s, params}}`, `variants: {<of>_v<n>: {of, name, ...}}`, `palette_settings: {palette: {priority, restore, darkness}}` (`autopilot: palettes:` stays the v3 allowed list). Only changed values stored. `fxoverrides.py` checks params against the effect's Param list (no colours, text, positions, or a Move FX's pattern). AutoRig carries the rig's items. Darkness share as a scene layer key `darkness:` (0-1, or per light); left out when every item follows. Long-press / right-click a tile = panel; badge tap steps 1-5 (never 0). API `POST /api/autopilot/fx`; MCP get_fx, save_fx, set_fx_priority, duplicate_fx, delete_fx. Decided 28/11/2026 |
| Priority as pick weight (v8) | For a layer whose tiles aren't all at one priority, the type is drawn by priority from those with a look that passed the quality, contrast and no-repeat rules (and ratings); then the best-scoring look with it plays. All at one priority: chosen by score as before (seeded runs replay). A variant and its original never back to back. min_s / max_s clamp the look's (or the layer's) time. Decided 28/11/2026 |
| Stage centrelines (v8) | Rig `layout: centre: {x, y}` (cells, half-cell snap); missing = the middle of every light's place (not haze); no format step. `Rig.layout_centre()`. Spatial centre_out / out_centre, Radial, Split sides and AutoRig left / right use it; order mapping still uses the middle of the list. Layout page drag / type / Reset to middle, saved with the layout; Live toggle. Goldens: only ref Radial changed. Decided 28/11/2026 |
| Flash FX bank (v8) | Chase hit and Rig split hit removed; format 8 moves MIDI `flash_fx` and kit triggers using them to colour_hit with a log note. Hit / Hold (Part E): `flashfx.HITS` colour_hit 0.6 s, flash_decay 0.8 s, blinder_hit 0.15 s play through from the press (release ignored; an explicit length_ms still wins); `HOLDS` blinder, strobe, blackout, freeze run press to release (a program change gives a Hold its 400 ms burst). Bank items carry `type`; the Autopilot page shows Hit and Hold rows, each tile marked by its edge (Hit solid, Hold dashed) |
| Show file format 8 (v8) | One bump for v8, all steps in Part A: rig exclude lists -> priority 0; `sweep` / `sweep_dark` -> `dir_wave` / `dir_wave_dark` in rigs, presets, ratings, MIDI maps; chase_hit / split_hit -> colour_hit. v9 owns 8 -> 9 |
| Head limits on the Heads page (v8) | Pan / Tilt range sliders under each pad (two arrows, % and degrees; an arrow sends the head to that limit; arrow keys 1 %, Shift 0.1 %), saved on release through `ShowStore.put_head_limits` (`POST /api/store/head_limits`, MCP `set_head_limits`; moving heads only; full range clears the entry). The Fixtures rig tab's number fields removed. Same `head_limits` data; rule 8 unchanged |
| Heads pad layers (v8) | Bottom to top: out-of-limits shading, v7 zones, point crosshairs, live dot; v9 adds layers above. Crosshairs: tap = head goes there, drag / arrow keys = move and save that head's entry (a `*` point asks all heads / this head), Undo in the toast; red outside limits or in a zone; off while drawing zones; gig lock: view only, a tap still moves the head unless a show or the Autopilot runs. Rig points accept `heads: {"*": {pan, tilt}}` (every head without its own) |
| Run.aim (v8) | Every Move FX writes pan / tilt through `Run.aim(un, pan, tilt)` (`effects/base.py`, clamped 0-1); a test refuses direct writes. v9's stage space goes there. Point lookups stay in `Palettes.position` / `positions_for` |
| v8 Move FX (v8) | `move` patterns fly_out, converge, beat_stabs (`beats`, `on: beat|snare`), pendulum, spiral, shape (`shape`), lissajous, tilt_nod (`beats`), sky_scan, contrast. Role points (kit, singer, left, right): a `*_point` setting, else a point with the role's name, else tagged with the role, else a default spot. Mirror / crossfire / fly-out / pendulum / sky_scan split heads at the centreline, by their own middle when all are on one side. Tested 60 s per pattern on both profiles inside limits and zones |
| Position / Point tour (v8) | Effect `move_points` (`effects/move.py`), items `position`, `point_tour`. Param kinds `point`, `points`, `head_points` (panel pickers from the rig's points; Save refuses names the rig lacks; a missing name at play is skipped with a warning). Tour orders in_order / ping_pong / random (shuffled rounds, no repeat), hold_s or hold_beats, eased travel_s, dark_travel, heads_mode together / offset / mirrored (`_l`/`_r`, `_left`/`_right` pairs) / per_head, stagger_s. can_run greys the tile when its points aren't on the rig (a tour with none named needs 2). Feel speed scales hold / travel |
| Palette in every Colour FX (v8) | Bank Colour FX take colours from the palette only ($palette / $colour / $colour2, background off allowed; a test refuses hard-coded colours). Rainbow `colours` (smooth blend round them, saturation toward white; gapped segments under Darkness), Lightning `colours` (one per burst, seeded), Fire `order: dark_to_bright`, Police the palette's first two. Without `colours` hand scenes keep wheel / white / fire. Police following the palette decided by the user 28/11/2026 |
| Darkness moves with the effect (v8) | Replaces the v6 static pattern for Colour FX: `pulse_colour` (base.py) gives each pulse of an effect the next entry of `with_black(colours, lit)` on a black background; Fire / Plasma `blend_dark` (black for a black slot's share). Lit-aware: Sparkle, Wave, Pulse, Twinkle, Comet, Bounce, Fill, Fire, Lightning, Police, Noise (plus the v6 eight). The static pattern stays for plain still colours, Strobe, Pixel chase, Flash and drum overlays; Random flash unchanged. Tested at 50 %: black share 35-65 %, every unit still lit, no long dark runs (Sparkle / Twinkle by their own random gaps), never a fixed set of dead segments |
| Twinkle (v8) | Bank: starfield, `background: off`, each point a random palette colour per cycle (`colours`). Open item 2 decided as assumed |
| New Colour FX (v8) | `effects/v8colour.py`: rain, stack, random_fill (`mixed`, scope, holds, pop_beats), dir_fill (directions incl. centre out / in by the centrelines; clear over / wipe / back / all), ripple, sparkle_dark, glitter, aurora, candle, theatre_chase / alternate (`step_beats`, not `beats`, which every layer turns into a period), collide (`axis`, `through` = Collide blend: `light_mix` adds and scales to the brightest channel; not `blend`, the layer blend mode). `mixed` on random_flash / bounce / wave. All lit-aware on the palette; tested at 50 % Darkness |
| "Down" over the whole rig (v8) | Rain, Stack and Collide (vertical) run down the Layout grid over every light and pixel (top of the grid = top), not along each bar. Decided by the user 28/11/2026 (overrides the brief's "pixel bars keep their own top / bottom") |
| Mixed tiles (v8) | The Autopilot skips a tile with `mixed: true` when the palette has fewer than two colours (it would be its original) |
| Autopilot fallback (v8) | When every candidate is refused: the first that isn't recent and contrasts with the last look, else one that contrasts, else as before |
| Show file format 9 (v9) | Additive, no upgrade step: rig `calibration:` (stage, marks, raw aims, solved pose per head), `room_zones:` (boxes in metres), `mount:` (manual, per head) and a point's `at: [x, y, z]` (metres). The bump makes an older app refuse a calibrated rig rather than ignore its room zones (rule 8). Parsed in `stagecal.py`, geometry in `stagegeo.py` |
| Stage points (v9) | A point's `at: [x, y, z]` (metres, stage frame: origin front-centre at floor level, x left → right, y downstage → upstage, z up). `stage` stays the rough place labels. A point may have both `at` and per-head `heads`: calibrated heads aim at `at`, the others use their own values (resolved in `Palettes.position`, v9 Part C) |
| Calibration wizard (v9) | Heads > Calibrate heads, `calibration.py` over `/api/calibration` (one endpoint with `action`, as v8's FX panel). Marks / stage / aims written to the rig as taken (resumable); a solve waits for Save (old one in the backups). Aim light: `engine.set_look` with only that head white (gobo `open` slot if named) and its position override, so MASTER owns on / off (rule 1), nothing else glows (rule 4), haze untouched (rule 5). Refused under gig lock and while a show or the Autopilot runs. Own aim pad (the v8 Heads pad stays as it is) |
| Stage points resolved at load (v9) | `stagepoints.with_stage_points` lays each calibrated head's pan / tilt for every point with `at` (`stagegeo.aim` inside its head limits; out of reach = the nearest reachable, with a warning) into the palettes' point table after `with_points`, so `Palettes.position` and every effect pick it up unchanged. Calibrated heads use `at` over their own values; others keep their own / `*`. Fixed per load (every store write reloads). `/api/points` adds `at` and `stage_heads` (with their worked-out pan / tilt); those crosshairs don't drag |
| Aim (v9) | `POST /api/aim {fixture or group, x, y, z}` and MCP `aim`: calibrated heads held at the spot (position override, like the Heads page); refused under gig lock and while a show or the Autopilot runs. Point actions `convert` (where the calibrated heads' beams meet, `nearest_point`; one head: its floor hit) and `from_beam` (the held beam at a height) store `at` with the per-head values kept |
| Manual mount (v9) | Rig `mount: {head: upright / hung / side_l / side_r}` (Floor = upright), set in the wizard's Solve step for heads that aren't calibrated; `Rig.head_mount` = calibration, else this. The mount-aware Heads pad (drag up = beam up) is Part F |
| Move FX stage space (v9) | Move params `space` (auto = stage on calibrated heads / head / stage), `plane` (floor / wall / height), `height`, `size_m`, `centre_point`, `floor_speed`. `Palettes.stage` (`StageGeo`: poses, limits, stage points, stage size, Follow target) set at load; `Move.render` asks `effects/stagemove.target` for a point in metres and aims it with `stagegeo.aim` (inside the limits, nearest the head's last pan / tilt, no flips). Point-based patterns already resolve stage points through the palettes. Head space and uncalibrated rigs unchanged (goldens) |
| Follow (v9) | Move pattern / bank item `follow` (needs a calibrated head, `AutoRig.calibrated`): eased ping-pong path through stage points (`points`, `beats` per leg, else the period), or the live target from `POST /api/follow` / MCP `follow` (refused under gig lock; cleared on reload). Drag on the stage view and a MIDI CC pair: Part F |
| Room zones (v9) | Rule 8 extended: rig `room_zones: [{name, x, y, z: [from, to] m, black}]`. `roomzones.RoomFollower` per calibrated head, after the limits and pad zones (`rules._position`): the beam (head to floor) of the output and of every step between frames (checked every 0.4 % of the range) never crosses a box. Clear = the target unchanged at full speed; blocked = at most `zone_speed` x dt, straight or turned 15-165 degrees to the side it chose (kept: no flip across), only closer when the target is inside (holds at the edge), lets go when the straight move is clear. `black` boxes: no steering, colour off while the beam crosses. Heads that aren't calibrated aren't guarded (load warning). Edited in the wizard (step 7: table, audience box preset) and MCP `save_room_zone` / `delete_room_zone` / `list_room_zones` (rig edits: allowed while a show runs, not under gig lock). Layout view drawing: Part F |
| Safe park (v9) | `calibration: safe_park: true` (wizard step 7): under blackout a calibrated head points at the floor 0.5 m downstage of itself (inside its limits, the nearest reachable spot if not), then through the room zones; the look's position is kept, so it goes back when blackout ends. Off by default |
| Stage views (v9) | Catalogue `stage` (`stagepoints.view`: stage size, calibrated poses with mount, stage points, room zones, Follow target; null without calibration) and `mounts`. `js/stagegeo.js` ports the head model (beam, floor hit; checked against Python within 1 mm). `js/stagelayer.js` attaches to a `LightGrid` (no change to grid.js): its own <g> over the lights, metres -> cells with the stage middle on the v8 centrelines (4 cells / m, upstage up); calibrated heads' beams from their solved position to the floor (`drawBeam` wrapped). Layout: drag stage points (`/api/aim` while dragging, `put_point` merge on release) and room zones by a wide edge outline (`/api/calibration room_zone`). Live: Stage and Follow toggles (`/api/follow`) |
| Heads pad mount (v9) | `js/headmount.js`: a hung head (calibration mount, else manual) has `.area.flip` (scaleY(-1)); `up()` replaces the four y -> tilt conversions in heads.js and arrow-key nudges turn with it; crosshair labels counter-flipped. Others unchanged. Mini top / side view per calibrated head, updated from the live feed. MIDI / OSC `follow_x` / `follow_y` (continuous, autopilot actions -> `App.follow_axis`) |
| Intensity pipeline (v10) | `intensity.py`: engine level → darkness / effects / colour mix → output curve → DMX (8 / 16-bit) → fixture light curve → light. The output curve is applied once, in `rules.py` after colour mixing and before the frame, on each cell's peak level (all colour channels scaled by one factor: hue kept); flash levels too. Curves: linear, square, log ((100^x − 1) / 99), s_curve (smoothstep), custom 2–11 points. Fixture type `output_curve`, rig `curves: {type: {output}}` override (`Rig.output_curve`). Linear + min_on 0 + no fine colour skips the path: byte-identical to v9. `<colour>_fine` roles (per pixel) written 16-bit; a single-cell light with only `dimmer_fine` takes the whole level on the dimmer (colour at full). `min_on` (% of the level sent, after the curve) → 0. 8-bit + curve → load warning and Rig page warning |
| Fixture light curve (v10) | Type `light_curve` (linear / square / s_curve / points), `light_curve_backup` (match Undo), `fixture_curve_mode` (the fixture's own menu setting, text). Never sent. Shipped types linear, menus not yet checked on the rig (brief open item 3) |
| Simulator display (v10) | `app.display_colour`: DMX (16-bit where present) × dimmer → light curve per emitter → RGB (W / A / UV mixed in) → sRGB OETF → `#rrggbb`, plus `light` / `light_px` (0–1) for the glow. Display gain (±1 stop, in linear light), glow (default 0.5, opacity = glow × √light; brief open item 4: tune on the rig) and Dark room are per screen (`localStorage`), never in the rig or DMX |
| Perceived Darkness (v10) | Light kept = (1 − d) ^ `autopilot.darkness_exponent` (2.0) via `scenes.kept` (ScenePlayer `dark_exp`; Autopilot and previews). Black is still whole cells at the look's colour, so the light share = the lit share for any light curve (soft edges aside). Format 9 → 10 converts saved `darkness`, `set_darkness` (plain / value / min / max) and `darkness_auto` min / max: d_new = 1 − √(1 − d_old) (brief open item 2: shows look as in v9) |
| Match wizard / fade test (v10) | `curvematch.py`, `fadetest.py`: engine previews of a **solo** look (`Look.solo`: nothing else lights, the exempt kick light included) through the rule layer (MASTER rule 1, output curve, no glow, haze untouched). Match: 10 / 25 / 50 / 75 % white (or a colour); the person's swatch light per step is fitted against the DMX actually sent into 11 custom points (never falling). Refused under gig lock and while a show or the Autopilot runs. Rig page buttons per type; fade test as a panel there rather than a menu page |
| Layout look (v10) | Placement `size` (0.5–3) and `cell` (square / circle) over the type's `look: {size, cell}`, else 1× square. Key `cell`, because a placement's `shape` is the v4 pixel layout (row / ring / grid). Display only: effects keep using the light's place. Bars scale as a whole; each segment takes the cell shape; glow follows. Layout page Look group + drag handle; read-only under gig lock; `set_fixture_look` |
| Sound bars (v10) | `effects/soundbars.py`, bank item `sound_bars` (colour, needs 8 pixels + layout). Bands = pixel bars ordered by layout x; cells from each bar's own bottom (`effects/barline.py`; brief open item 5: from the layout, no fixed orientation). Drive auto: drum hits in the last 4 s (`DRUM_BANDS`: kick 0–⅓, snare / tom ⅓–⅔, hat / cymbal ⅔–1; brief open item 6, fixed table ready for per-kit), else the tempo (`step_beats`), else free (0.45 s). Stateless (level = max jump − age × decay, peak hold). Darkness blacks whole bands for half a second at random. FX TIMING: step_beats, peak_s, decay follow the speed fader |
| FX clock carry-over (v10) | `App.ride_play`: when the Ride / Autopilot look playing is the previous pick's player, the new `ScenePlayer.carry(old)` takes its clock (per-layer offsets keep phase through a speed change). Same pick = no fade; same Colour FX = a blend (both renders at the same FX time, so only colours / heads change); new Colour FX = crossfade ≤ `autopilot.crossfade_cap_s` (2 s) and ≤ 1 bar, or `crossfade_cut_on_beat` (`fade.Cut`). `crossfade` in the status: running, left, count, blends, share of time, FX clock |
| Live FX edits (v10) | The rig signature leaves out the `autopilot:` block: such an edit takes the non-swap path and `_apply_autopilot` (config to the Autopilot and Darkness, layer clocks reset on timing changes, the Ride look rebuilt on its clock). `showctl.replay()` in `ride` mode calls `on_replay_ride` (current pick, or the between-songs scene) and never `on_manual`; only hand picks turn the Autopilot off |
| Excluded autopilot types (v4.1, v8) | v8: priority 0 under rig `autopilot: fx: {id: {priority: 0}}` (format 7 `auto: exclude_fx` upgraded, with `restore` = the priority Exclude mode puts back). Move, Colour (v11: no Drum bank); not Flash FX, which are played by hand. The autopilot, Re-roll and More like this skip them; a tap still plays one; presets and the Review page / generator are unaffected. Set by the Exclude… mode (tap), the settings panel or the badge; Exclude mode allowed under gig lock (store recovery). Excluded = red, running = green. Long-press now opens the FX settings panel (v8). Decided 27/11/2026, changed 28/11/2026 |
| UI code (R2) | ES modules under `web/static/js/` (no build step); browser tests with Playwright in `tests/test_ui.py` (skipped without a browser, run in CI on Linux) |
| Effect registry (R3) | `dmx_suite/effects/`: one class per effect with a settings schema (`GET /api/effects`) and a render; the five v1 effects ported with identical output (golden frames); auto shows, the scene builder and Claude's guide read the registry |
| Layers (R3) | Static settings may sit alongside an effect (not a position with a movement effect); `level` 0-1 and `blend` replace/max/add mix colour with the layers below; `mute`; scene `length_s` (default: longest effect period) for show repeats |
| Spread controls (R3) | `mapping` order/spatial, `direction` forward/reverse/centre_out/out_centre/random (fixed per scene)/angle, `angle`, `groups_of` on every effect that runs across lights; `waveform` and `width` on the wave effects. Defaults keep v1 maths exactly |
| Spatial mapping (R3) | Positions from the layout grid, each pixel where it's drawn (same cell maths as the UI), scaled so the layer's lights span 0-1 on their longer side (angles stay true), worked out once per scene player; lights missing from the rig drop out |
| New effects (R3) | rainbow, sparkle, wave, strobe (colour channels), circle, figure8 (head limits still clamp); matrix: linear_wave, radial, gradient, bars, noise |
| Scene builder (R3) | Scenes page: selectable layout, layer list, forms from the schema, swatches, direction arrow, live preview of unsaved scenes (`/api/preview`, renewed while ticked), `POST /api/validate/scene` marks the failing layer; settings at defaults aren't written |
| Output threads (R4) | node_serial and enttec_pro write on a sender thread (newest frame per universe; an unwritten one is replaced, never queued; wakes at once for drum hits); port reopen happens there too. The simulated node stays synchronous for exact tests |
| Art-Net / sACN (R4) | Standard-library UDP, non-blocking. Art-Net: ArtDmx with sequence 1-255, broadcast or unicast, universes map to port-addresses (number or net:subnet:universe), default n -> n. sACN: E1.31, multicast 239.255.x.y or unicast, priority 0-200, CID stable per computer, default n -> n + 1. Only mapped universes are sent |
| OSC input (R4) | Rig `osc: {port, allow}`, off by default; allow defaults to this computer + private networks. Own parser (no new dependency), bundles unpacked. Mappings `{type: osc, address, action}` in the MIDI map; float 0-1 drives faders, >= 0.5 or no argument = press; learn takes MIDI or OSC. Feedback to controllers: not in v2 |
| Access (R6) | `access.json` in app data: PIN as salted PBKDF2 (200,000 rounds), `lan`, `pin_local`, `session_hours` (default 12). Phone/LAN access needs a PIN; turning it on or off moves the server between 127.0.0.1 and 0.0.0.0 on the same port. Phones sign in on a sign-in page: HttpOnly SameSite=Strict session cookie, a per-session token for changes, idle timeout, 5 wrong PINs = 30 s wait per address; all signed out when the PIN changes, phones too when LAN goes off. This computer gets in without a PIN unless `pin_local`. Access changes only from this computer. QR code from our own encoder (byte mode, level M, versions 1-10; installing a QR library wasn't possible here) |
| Claude role (R6) | Claude's token (`claude_token` in app data) is accepted only from this computer and only for store edits, preview, haze, node assign, scene validation and its own undo; never gig lock, access, settings, control, MIDI learn or layout. The page's token is new each run and never written to disk (a second launch hands over a file with a separate app token). Offline Claude edits respect the gig lock file in app data. MIDI learn and mapping removal honour gig lock |
| Live feed (R6) | One snapshot a tick (10 Hz) turned into JSON once for every screen; sent only when it changed, MIDI lines as they come, `{"beat": 1}` after 5 s of nothing. 5 s write timeout per screen; the page reconnects after 12 s of silence and shows a lost-connection box |
| Undo/redo (R6) | `ShowStore` remembers every change since start-up (files' text before and after, who: ui or claude), unlimited; a new change clears redo. Undo/redo go through the same validation, backups and gig lock; refused if a file changed another way since. Layout keeps its own undo for unsaved moves |
| Copy/paste (R6) | Scene builder: copy a layer (or the layer lighting the first selected light) without its lights; paste splits the selection by what each light has (moves, gobo, colour wheel) into one layer each, dropping position/movement effects, gobo and wheel where they don't fit. Colours copied as they are (RGB) until R7 |
| Fixture model (R7) | Show file format 4: fixture types gain `colour_mix` (auto/off; the 3 → 4 upgrade sets off on existing types so golden frames stay identical), named `wheel` slots (value + optional colour) and `gobos`, `sub` (sub-master apart from kind, on the type or a patched fixture), roles zoom/focus/frost/prism and `<role>_fine` for dimmer/pan/tilt/zoom/focus, invert on pan/tilt/zoom/focus/frost/pt_speed. Mixing: white = min(R,G,B) out of RGB, amber = min(R, 2G) − B, UV only when asked; white-only = max(R,G,B); no emitters (dimmer/wheel only): scale by brightness, nearest named wheel slot by hue. Slot names resolve per fixture at load, so looks and scenes carry DMX values |
| Live rig changes (R7) | A changed fixtures.yaml or running rig file is swapped into the engine under its lock: new rule layer (heads keep position), static look, haze; MASTER, masters and what's playing stay (show/scene rebuilt on the new rig, setlist and song kept). Outputs, MIDI inputs and OSC need a restart and say so (the running ones are kept). Rig switch (`rig` control command, Fixtures page) does the same with another rig file; refused under gig lock |
| Fixtures page (R7) | Patch, fixture types and rig settings on screen. Patch saves replace the patch list (`PUT /api/store/patch`); removing a light (`POST /api/store/fixture/remove`) also takes it out of every rig's layout, head limits and fixture list in one checked change. OFL import/export through `/api/ofl/import` and `/api/ofl/export/<type>`. Channel test uses the existing channel tester |
| Node protocol v1.1 (R8) | Firmware 0.2. Additive to v1: SET_FALLBACK_U (0x08), SET_CHANNEL (0x09), optional trailing request id on ACKed requests (echoed as a third ACK byte), STATUS 20 bytes (+flags, +channel). The app reads the node's firmware from its heartbeat and uses v1.1 only with 0.2+; 0.1 keeps working and is flagged |
| Node radio (R8) | Sequence number per universe (16 kept). Every universe the laptop sends is kept alive (last frame resent every 100 ms) for 10 s after its last frame, or for good with a fallback look. Fallback looks for up to 4 universes in NVS (`fb0`-`fb3`, firmware 0.1's single look read once as the node's own); fallback and blackout cover every kept universe, black where no look. App pushes each universe's static look (MASTER on, no haze, through the rules) on connect |
| Radio channel (R8) | Rig `radio_channel` 1-13, set on connect and from Setup. Node broadcasts SET_CHANNEL for 400 ms on the old channel, then moves; receivers follow and store it; a receiver silent for 10 s scans 1-13 at 300 ms each and stores where it finds the rig. ESP-NOW broadcast peer on channel 0 (= current) so no re-pairing |
| Node naming and spares (R8) | ASSIGN is confirmed by the target's own heartbeat (name and universe) within 4 s, reported as confirmed or not. Replace with spare: an online new node of the same kind takes an offline node's name and universe, the rig file's `nodes` swaps the MAC, the old record goes |
| Node screen (R8) | CoreS3 via M5Unified 0.2.2: name, mode, universe, fps, receivers, channel, firmware, DMX-failed and dev-key warnings; redrawn only on change, at most twice a second; identify and touch flash it. `M5.begin` with output power on for PORT.C (bench test) |
| Dev pairing key (R8) | Compile-time `#warning`, screen warning, STATUS flag shown in the app's status bar |
| Setup wizard (R7) | Opens when `settings.json` has no `wizard: done/skipped` (a new laptop), and from Setup. Interfaces from pyserial's port list: Espressif 303A = node, "DMX USB Pro" = Enttec Pro, FTDI 0403 = Open DMX. Every step skippable; writes through the store. Starter show: scenes `starter_*` and show `starter`, hex colours (no palette needed), no intensity or haze (valid under every profile), never overwritten unless asked |
| `.dms` show file (R6) | Zip: `dms.json` {dms: 1, format, app, saved} + the `.yaml` files; deflated, fixed timestamps; written to a temp file then `os.replace`. Unpack takes only safe relative `.yaml` names (no `..`, absolute, backslash, drive, hidden, links), at most 2,000 entries and 50 MB; newer `dms` or `format` refused. Runs on a working copy `app data/open/<name>-<hash>/`; `ShowStore.after_commit` packs after every commit. Recovery: a working copy whose content hash differs from the last pack is saved as "<name> (recovered DD-MM-YYYY).dms". Lock `<name>.dms.lock` {pid, host, at}: dead process on this computer or older than 12 h from another = left over. Switching files restarts the process (`os.execv`, same arguments, new `--shows`). Show file format stays 3 | Locks on ShowController (RLock on every public method), App.reload, HealthTracker (records() copies), MidiMonitor (since() copies). Measured render cost 0.1-0.3 ms a frame on the full rig, so per-frame caching was left out |
| Profile in rig files | `profile: 0.05_band`, `generic`, or a block with `base` + `master_gate` / `drum_flash` / `master_exempt`; no `profile:` = v1 file, runs as "0.05 band"; drum flash needs `master_gate` |
| Intensity | Without `master_gate`, looks and scene layers may set `intensity` (0-1), scaled by the masters; with it, `intensity` is refused at validation (checked against every rig) and ignored by the rule layer. The raw `dimmer` key stays refused everywhere |
| MASTER-exempt fixtures | Fixture ids, groups or a kind name (`kick` = every kick-kind fixture, as v1); they ignore MASTER (v11: under DRUM they are drum lights unless excluded) and use the rig's `kick_colour` when the scene leaves them off. Under "generic" nothing is exempt and a kick-kind light is an ordinary light (auto shows use it like a wash) |

Decided 26/11/2026 (v3):

| Item | Decision |
| --- | --- |
| v3 releases | V3.1 foundations (named inputs, head points, colour wheel/palettes, alerts), V3.2 step scenes, V3.3 FX banks/ride/quality/scaling (+ classification), V3.4 autopilot/between songs/priority/decision log (+ Ride page), V3.5 generator/review/presets/Claude tools. Stacked branches on v2 R8; v2 to main by one PR |
| v3 energy | MIDI only (drum MIDI, pedals, MIDI Clock); read from named-input roles, so any MIDI device can drive it. No audio input |
| Strobe limit (v3) | Still none (v2 decision kept): strobe, lightning and Flash FX run at the rate set |
| Haze (v3) | Never touched by the autopilot, presets, generator or Flash FX; rule 5 tested against every v3 feature |
| Heads moving (v3) | Autopilot, generator and Move FX always move dark. Step scenes may glide lit (`move: lit`); the profile sets the default (0.05 band dark, Generic lit) |
| Moods (v3) | Low / Mid / High drive the autopilot; v1/v2 LOW/MID/HIGH show sets keep loading and running unchanged |
| Head points (v3) | Named points per rig config with description, tags, optional stage position and per-head pan/tilt as 0-1 of the range (16-bit via fine channels) |
| Rule tests (v3) | `tests/rulecheck.py` runs every new feature under both profiles and checks every rule on every frame |
| Named inputs (V3.1) | `inputs.yaml`: devices {name, port, channel, inputs}; input {name, type note/program_change/control_change/osc, notes or number or address, channel 1-16 or any, port, velocity [lo, hi], curve {quiet, normal, loud}, roles, shared, colour}. Ids unique across devices. Port-specific input wins (as mappings did); overlapping messages need `shared` on both. MIDI maps use `{input: id, action, ...}`; raw mappings still load. Calibrated curve maps quiet/normal/loud to 0.25/0.6/1.0 strength (drum flash level now, energy in V3.4). Tempo (v6 drums source) uses inputs with drum roles (kick, snare, hat, tom, cymbal; tap = a tap pad, count_in = count-in), else the rig's kick_note for the kick. Learn reuses a matching input or makes one in device `learned`. Device profiles shipped in `dmx_suite/midi/devices/`, the show's own in `devices/` |
| Head points (V3.1) | Rig file `positions: {name: {description, tags, stage {x left/centre/right, y front/middle/back, z floor/low/mid/high/ceiling}, heads {id: {pan, tilt}}}}`, 0-1. Lookup: the running rig's points over legacy palette positions; another rig's point name loads with no heads (warning). A head a point doesn't cover holds position, with a warning. Storing outside head limits refused; existing out-of-limit points are warnings (clamped by rule 8). Rename updates scenes, looks, shows and panels (`position`, `from`, `to`) |
| Palettes (V3.1) | `palettes.yaml` gains `palettes: {key: {name, tags, colours}}`; colours are named colours or values. Seven curated built-ins (warm, cool, fire, ice, neon, white, band), replaced by a same-name palette in the file. Colour theory in `colourtheory.py` (analogous, complementary, triadic, split, mono, kelvin), shared with the V3.3 quality rules. Named colour / palette deletes refused while used |
| Alerts (V3.1) | `alerts.py`: one alert per status-bar device; each drop-out is an episode. Dismiss holds for the episode; clears on recovery; snooze 10 min / 1 h / gig; info alerts list-only; critical (engine fault, output down, all outputs lost) minimise only and can't be muted or snoozed. Mutes per rig in app data `alerts.json`, cleared on rig switch. Quiet mode: critical banners only. Log `logs/alerts-YYYY-MM-DD.jsonl`. Banners are fixed-position over the page. Claude reads only |
| Step scenes (V3.2) | `type: steps` scene: step_s / step_beats / fade_s defaults and per-step overrides; step time is the whole step, fade included (a fade longer than the step is cut to it); playback loop/once/bounce; advance timer / manual / {input}; `set` per light or group takes the static layer keys (no dimmer, no haze); tracking by laying every earlier step's set under the current one. move dark: dim out, move, fade in, at least `dark_s` (0.3 s) on a cut; move lit: eased linear glide, speed channel 1.0 (fastest); default from the profile (master_gate = dark). Head limits are a box, so glides between in-limit points stay in; ends outside are clamped along the edge. Live speed (0.05-8, faders 0.25-4) scales the step clock; fade scale (0-8) scales fades. The newest step scene drawn is the one pedals and inputs move (steps.active) |
| Classification (V3.3) | `classify.py`: head (pan+tilt, not colour-only), pixel, strobe (no RGB, white or strobe), effect (wheel/gobo, no RGB), else wash; MASTER-exempt lights are class kick and never used; haze never. Rig `auto: {classes, exclude}` overrides (a head must be able to move, a pixel class needs pixels). Left/right halves from the layout |
| FX banks (V3.3) | `fxbanks.py` items = registry effect templates with needs (heads, colour lights, pixels, lights), busy 0-1, speed still/slow/mid/fast, moods. compose(pick) -> scene: colour item over colour lights (pixel items on the bars, the rest hold the palette), strobe lights white at 60 %, effect lights the first colour, move item on heads (v11: no drum item; the drum effects stay registry effects for hand-built scenes); then parse_scene, so every rule applies. Flash FX are engine overrides (kind `fn`), timed or held, never on exempt lights or haze |
| Ride controls (V3.3) | speed 0.25-4 divides periods (rates multiply), fan sets spread, size scales movement size / pixel width / sparkle density, shift sets layer `shift` (phase), fade picks fading chases and the crossfade time (fade x 4 s). Per-bank settings ride on the global ones |
| Quality rules (V3.3) | `quality.py` defaults, overridden by `quality.yaml` (kind quality): max_busy 1.3, lead_busy 0.55 (no two leads), mood speeds, speed_gap 1, contrast (move or colour item change, or palette main hue >= 0.1 round the wheel), palette theory + no muddy, autopilot weights. Manual Ride picks are played with quality notes; the autopilot (V3.4) and generator (V3.5) skip failing picks |
| Drum bus (V3.3) | Named input note hits with roles go to `drums.BUS` (time, roles, strength after the velocity curve), kept 30 s; effects read it at the engine clock (`Run.now`) |
| Autopilot (V3.4) | `autopilot.py`; rig `autopilot:` over defaults (moods 60/40/20 s, variation 0.2, no_repeat 4, fade 4/2/0.5 s, energy window 4 s full at 6 hits/s, fill 5 snare/tom hits within 1.2 s then a crash within 1 s, gap 4 s, count-in 4 even hits 0.2-1.5 s apart). Energy = 0.65 rate + 0.3 strength + 0.1 when kick and snare both play. Mood hysteresis low>mid 0.42, mid>high 0.72, high>mid 0.55, mid>low 0.25. Candidates: 320 seeded random picks from the rig's available items for the mood; skip banned, recent, quality failures and non-contrasting; score by weights (mood, busy near the mood's target, ratings) + a random tie-break. Build/breakdown = energy +-0.35 against 8 s ago, at least 6 s after the last change. Picking a show/scene/look by hand turns it off; a Ride page pick keeps it on and restarts its timer. Runs on its own thread every 0.1 s; tests tick it on a fake clock |
| Between songs (V3.4, v7) | No `activity` input for `between.gap_s` -> the between-songs look; a count-in or any activity -> a new look at once. Setlist load = walk-on, next song past the last = walk-off (when the autopilot is on). v7 (format 7): rig `autopilot: between: {on, gap_s, start first_hit/count_in, count_in, min_song_s 20, fade_in (LOW fade), fade_out (mood fade), ignore [input ids], look}`, all on the Autopilot page; the look, walk_on and walk_off take a generated look or `{scene: id}`, a scene played as authored (no Darkness, no layer timing); unknown scene refused at load, missing at play falls back to the generated look. Ignored inputs count for neither song ends/starts nor energy |
| Control priority (V3.4) | Levels: blackout, MASTER off (gated profiles), Flash FX/busk overrides, hold, autopilot/show. Rig `release_fade_s` (default 0 = cut, as before): MASTER on and blackout off ramp the rule layer's gate 0-1 (exempt lights too after a blackout); held Flash FX release with that fade |
| Decision log (V3.4) | Each change: time, energy, mood, trigger (timer, fill_crash, mood, build, breakdown, song_end, song_start, walk_on/off, next, previous, start), look, reason, candidates and rejections; last 500 in memory, all in app data `logs/decisions-YYYY-MM-DD.jsonl`; on the Ride page and through Claude |
| Ride page (V3.4) | New left-menu page. Learn arms MIDI learn for the control's action and saves the map when learned. Classification overrides write the rig's `auto:` |
| Presets (V3.5) | `presets.yaml` {presets: {id: {name, tags, pick}}} + six built-in starters (same id replaces). Composed per running rig at load as scenes `preset:<id>`; show steps `{preset: id}`, setlist songs `{preset: id}` or `{presets: [...], mood}` (autopilot limited to them: no show or scene allowed). Song `mood` and `bpm` are optional, for the generator. Delete refused while a show or setlist uses it; starters can't be deleted |
| Ratings and review (V3.5) | `ratings.yaml` {looks: {"move|colour|-|palette": 1 / -1 / -2}} (v11: the third part was the drum FX, now always `-`; format 11 drops ratings that had one). Autopilot and generator skip -2, weight +2.5 liked, -4 disliked. Review list = palettes x colour items x (no move + move items) the rig can do, in a fixed order, paged |
| Generator (V3.5) | `generator.py`, seeded (default: the time). Styles limit items, palettes by tag and ride feel (rock, ballad, acoustic, opera, dance). Picks pass the quality rules, contrast with the one before and skip repeats; re-roll keeps locked parts (move, colour, palette, ride; v11: with move, colour and palette all locked only the feel changes); more-like-this keeps the FX and varies palette and ride. Shows: one set `song`, a scene per distinct section, step hold = hold_s x length / 2 with a 2 s fade. Per song: intro/verse/chorus/verse/chorus/outro, 8 bars of 4/4 at the song's BPM (30 s without). Everything written in one checked store change; existing files refused unless overwrite. Capture: a Ride/autopilot look as its composed layers (same frame as live), anything else as a still of every light |
| Connect to Claude (Setup page) | `claude_setup.py`: Claude Desktop configs (standard and Store) and Claude Code `~/.claude.json`, entry `dmx-suite` = the console exe (`dmx-suite.exe` beside the windowed one) or Python, `--shows <the open .dms or folder> mcp`. Status per app: installed, registered no/current/other, which show. Connect writes only to apps that have been opened; Disconnect removes the entry; others kept, `.bak` beside. API `/api/claude` (status, cached 30 s), `/api/claude/connect|disconnect` from this computer only, never with Claude's token. Status bar Claude tile opens the section |
| File format 5 (V3.1) | No single-file changes; `ShowStore.upgrade` runs `migrate.py` once on a format-4 folder: raw mappings -> named inputs (GM drum names on ch 10, one input per message across every map), tempo kick note -> a kick-role input, palette positions -> rig points. Golden frames and a MIDI replay are identical before and after |
| v4 renames (format 6) | `ride` -> `feel`, `bank_ride` -> `bank_feel`, MIDI `busk` -> `override`, `ride_fx` / `ride_palette` -> `autopilot_fx` / `autopilot_palette`, `ride_<x>` -> `feel_<x>`; old names read, new written; `panels.yaml` kept |
| v4 routing | Every output has `universe:` (missing = 0 + warning; the format 6 step doesn't add it); drivers `usb_dmx_open` / `usb_dmx_pro` / `node` (old ids alias); outputs rebuilt live |
| v4 devices | Known by `usb:VID:PID:SERIAL` (else `port:COMx`, flagged), MIDI by port name; "use this instead" allowed under gig lock, nothing else; Claude can't make the swap |
| v4 Monitor | Shows the selected interface's last-sent frame, never the engine's unless chosen and labelled; no frames = no values |
| v4 pixel selection | `fid:px..`, `group:px..`, `odd/even/firstN/lastN`, pixel groups in `fixtures.yaml` (not the rig); colour only (rule 1) |
| v5 Open DMX break methods | Per output `break_method`: `serial_break` (COM port break request), `baud_drop` (0x00 at 9/break_us baud, then 250k), `d2xx` (FT_SetBreakOn/Off through ftd2xx via ctypes, offered only when installed and the interface's serial number is known), `auto` = d2xx if available else serial_break. `break_us` 88-1000 (176), `mab_us` 8-100 (12), `fps` 1-44 (40), `channels` 24-512 or `patched`. Missing = defaults, no warning. Break / MAB / fps / write time / jitter measured on the laptop, amber under 88 µs / 8 µs / 80 % of target; baud_drop's break is computed from the baud rate. A new frame still goes as soon as the line is free (rule 2). Decided 28/11/2026 |
| v5 test patterns | Monitor page: all full, fixture chase, find fixture, channel ramp/hold, keep-alive, to one universe (every interface carrying it) or one interface. Replaces that universe's frame after the rule layer, so scenes, autopilot, Override, grand master and MASTER are bypassed (operator test, like find fixture); the show keeps rendering underneath. Head limits (rule 8) and colour-only heads' home (rule 7) still hold; haze always 0 (rule 5, no tick to include it); all full lights emitters and dimmers only, function channels (strobe, mode, macro, gobo) stay at defaults so strobe is off; ramp refuses haze and pan/tilt channels. Stops on Stop, page leave or timeout (60 s default, 600 max). Gig lock: keep-alive only; stop always allowed. Start/stop logged, status bar shows TEST. Decided 28/11/2026 |
| v5 cycle test | USB DMX (Open) outputs only. Steps: d2xx (only if installed and it sees the interface), serial_break, baud_drop at the output's break_us, then a long 500 µs break; 5 s each, one pass, all full running on that output only. "Lights responded" saves the live step's break_method and break_us to the rig (other settings kept); no tap or Stop puts the output back unchanged. Claude: test_output_methods waits for the result, or save_step N when the band names the step in chat. Not under gig lock. Decided 28/11/2026 |
| v5 output checks | Per USB DMX (Open) output: driver (VCP / D2XX), FTDI latency timer (Windows FTDIBUS `LatencyTimer`, Linux sysfs, D2XX; > 1 ms amber, set to 1 ms here only through D2XX after a confirm, people only, not Claude), port held by another program (red, names Daslight / QLC+ / FreeStyler / MagicQ from the process list), 250k 8N2 on the open port, USB selective suspend (power plan via powercfg, interface `SelectiveSuspendEnabled` / `EnhancedPowerManagementEnabled`; value names to confirm on the gig laptop, unknown when absent), measured timing. Run at start, on hot-plug, after outputs change and every 60 s, off the engine thread. Warn / fail → a status-bar tile (`dmx_check`) and alert, reason and fix on hover; shown in the routing table and Monitor. A missing port is the output's own red state, not an exclusivity fail. Decided 28/11/2026 |
| v5 fault-find | One tree (faultfind.py) for the Monitor wizard and Claude's `fault_find`. Interface checks first (a fail stops with its fix), then "lights in auto / sound mode?": yes = cycle, bypass wireless, lead / 5-to-3-pin adaptor, IN not THRU, another program (QLC+ / FreeStyler), suspect the interface; no = pick the dark light, live-frame zero flag first, then find fixture, address, channel mode, chain / termination, live values. Every step asks "does it work now?": Pass ends (found), Fail moves on. Read-only apart from the tests it starts; tests off under gig lock. Summary copyable and logged. Decided 28/11/2026 |
| v6 darkness / lit | Per-layer `lit:` 0-100 % (scene-level default; step `set` per light). Not `fill:` (fill means drum fills: Part B). Colour effects shape their own black (linear_wave / radial / bars: band = lit of each cycle round the peak; colour_chase / colour_fade / drifting palette: black slots spread evenly, starting with a colour; gradient / rainbow: segments squeezed into lit of their slot; still palette / split / static colour: regular pattern `static_on`, moving with shift; dir_sweep: band narrowed); other colour effects get the static pattern from Run (v8: only effects no Colour FX tile uses; see "Darkness moves with the effect"). Darkness only for Autopilot looks (ScenePlayer gets it from `ride_play`); hand-made scenes and shows as authored; Override above it. Exempt (kick) lights keep the layer's own lit. Black = colour 0; a light blacked this way keeps its dimmer (only colour changes, brief acceptance), so rule 4 holds by colour; dimmer-only lights go dark by brightness. Unlit units are marked on the look so a MASTER-off drum flash skips them. Soft edge = the look's feel fade. Darkness eases over 0.15-2 s (fade). Rig `autopilot: darkness` + `set_darkness {low, mid, high}` (%), loaded on mood change; slider / CC / Claude hold until the next change. CC: input role `darkness` (CC/OSC only) with `range` [heel, toe] % and the calibration curve, or the `darkness` map action. No darkness preview in the step editor (darkness never applies to hand-made scenes); preview_look has one. Decided 28/11/2026 |
| v6 tempo from the drums | New roles `hat` and `tap` (ROLES); shipped TD-25 / GM hi-hats get `hat`. Tracker weights per role (kick 1, snare 1, hat 0.5, tom 0.6, cymbal 0.4), merge 30 ms (strongest weight), velocity floor 30. Comb score = mean of the beat and half-beat resultants (eighth hats don't cancel the beat); confidence = share of hit weight on a narrow beat tooth x recent-beat coverage, so kick/snare over 8ths or 16ths hats lock and an even tom fill freewheels. Bar: snare 2/4 from on-beat snares, beat 1 = the non-backbeat with more kick velocity. Output phase corrected by rate, so effect time is continuous (switching sources and re-seeding included). No seed = no drums tempo (tap, FCB tap, tap pad or count-in; v26.2: or the groove, see below). Live params via API / Claude, saved to the rig `tempo:` block on request. Input Monitor Tempo pane: lanes, beat grid, raw vs output BPM, confidence, seed source, settings. Decided 28/11/2026 |
| v6 drum kits | `inputs.yaml` `kits: {id: {name, channel (10), port, pieces: {id: {name, zones: {id: {input, notes, role, weight, velocity_floor, tempo, flash, trigger, colour, curve, velocity}}}}}}` + `active_kit`. Roles kick / snare / hat / tom / cymbal / tap / count_in (`count-in` read) / trigger_only; drum roles add `activity`, count_in keeps `activity`, tap and trigger_only add nothing. Each zone of the active kit is a named input (id `input`, default piece or piece_zone; a zone with no notes yet makes none), so map entries, step scenes and the auto show keep their ids; inactive kits make no inputs. The kit owns drum flash targets: they become in-memory MIDI map entries (`from_kit`, never written to the map file; a pad the map file maps keeps the file's mapping). Triggers (scene / preset / flash_fx) fire from the input listener. Zone weight / floor / tempo flag go to the tracker. A show without kits: `band_kit` is a view of the device with most drum-role note inputs plus their map flashes; the first kit save migrates (drum inputs move from the device into the kit, emptied device removed, their flash mappings removed from the map) in one store change, which backs up inputs.yaml and the MIDI map. Learn: arm a zone, the next note is its note (removed from any other zone). Unmapped = notes heard on the kit channel in the last minute that no zone has. Export / import as YAML (`kit: id` + kit). Same format 6 (kits are new sections). Decided 28/11/2026 |
| Touch sizing (28/11/2026) | Density stays a per-laptop setting, but phones and touch tablets (max-width 760 px, or pointer: coarse up to 1100 px) always get touch tokens: controls 44 px, mini 40 px, MASTER / BLACKOUT 52 px, ⓘ 32 px, swatches 40 px. Phone: status strip folds to a summary chip, the now line shows under MASTER, Live's stage view folds (remembered per screen, folded by default on a phone); an empty Override page offers Make a panel instead of an empty dropdown |
| Addresses, text, motion (28/11/2026) | Universes and start addresses: v7 B2 (28/11/2026) reverses this, see "Addresses on Fixtures (v7)". Text floor: 12 px for words and labels, 10 px only for numbers in dense data grids (DMX channels, address map); stage names 10.5 units, label placement scaled to match. Reduced motion: the OS setting, or Setup › Appearance › Motion per screen (auto / reduce / full), stops pulses, glows, fades and smooth scrolling; live light state is never hidden |
| Store saves (#73, 06/12/2026) | A change to `inputs.yaml`, `midi_seen.yaml` and / or MIDI maps only is checked by `showfiles.check_light` against the files it touches (inputs, Seen list, every map's input references); a change that removes an input, changes kits or adds a map entry naming fixtures / panels / shows / scenes / gear still gets the full `check_all` on a scratch copy. One user action = one `Store.apply`. Inputs-only changes reload inputs, the MIDI map and the Seen list (`App.reload_inputs`), not the show. Auto-save packs the `.dms` 1 s after the last change (and on Save, switch, quit). Every save is timed by stage (`ShowStore.timings`) |
| Live redraws (#71, 06/12/2026) | Views split structure from telemetry: a list is rebuilt only when its structure key changes (rows, names, options), never while `busy()` (a focused select / text field in it, or a select pressed in the last 10 s); telemetry (signal, state, last data) is patched into the existing cells. `setOptions()` rewrites a select's options only when the [value, label] list differs and the select isn't busy. Unsaved text (Setup › Devices alias) holds its row until saved. A test (`tests/test_ui_redraw_guard.py`) flags any `replaceChildren` reached from `setInterval` / `onState` without `busy`, `setOptions` or a `// redraw-ok:` reason |

Open:

- [ ] Drum flash map: which pads flash which fixtures. v6: set per pad in the Drum Kit (the kit owns flash targets); the shipped targets are still placeholders until the band sets them
- [ ] Fixture channel maps and DMX addresses: copy from the Daslight patch into `shows/fixtures.yaml` (all `verified: false`)
- [ ] FCB1010 program change numbers: copy from Daslight into `shows/midi/default.yaml`
- [ ] MH-A tilt limit value (placeholder 75 % in `shows/rigs/full.yaml`)
- [ ] Daslight import: need a sample Daslight show/patch file to read its format
- [ ] Palette positions and gobo values (`shows/palettes.yaml`): set at rehearsal
- [ ] Rehearsal: tune auto-show styles (colours, step times, energy) and write the real setlist
- [ ] Brand assets: replace `dmx_suite/web/static/themes/005/logo.svg` and `theme.css` (placeholders now); app icon `static/brand/icon.svg`; CoreS3 boot logo
- [ ] Light layout: arrange the real layout at rehearsal (Layout page); set pan_range/tilt_range per head type and calibrate palette positions so beam lines point the right way
- [ ] Phase 2: node fallback look only covers the node's own universe; receivers on other universes go black 5 s after the laptop stops. Decide whether each universe needs its own fallback
- [ ] Phase 2: SamplePad note numbers and pad map, H2MIDI Pro port name, guitar board MIDI (generic PC/CC/notes already supported)
- [ ] 0.05 brand assets: logo files (SVG preferred), colours, font
- [ ] Unit DMX (U183) wiring: confirm TX/RX pins and whether a direction (DE/RE) pin is needed, before first flash (`firmware/include/config.h`)
- [ ] Node status: CoreS3 screen (0.05 logo, status) not built yet; identify on the node only logs
- [ ] v10: check the fixture menus for their own dimmer curve (MHL36, LCB803, SlimPar 35, StarColor 72, U'King) and set `fixture_curve_mode` / `light_curve`; run Match on the LCB803 and MHL36
- [ ] v10: tune the simulator glow default on the rig (now 0.5)
- [ ] v10: Sound bars drum-to-band table per kit, if the fixed one doesn't suit
