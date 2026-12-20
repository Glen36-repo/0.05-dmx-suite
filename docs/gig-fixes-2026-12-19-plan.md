# Gig fixes 19/12/2026 plan

Brief `docs/gig-fixes-2026-12-19.md` (from the 18/12 gig). Branch `fix/gig-2026-12-19`, one commit per item in the order
G4 → G2 → G1 → G3, a `CHANGELOG.md` entry with each, one PR to `main`. Written 19/12/2026.

Rules for every item:
- Rule 5 unchanged: scenes, shows, the Autopilot, presets, the generator and Flash FX never write either haze channel
  (haze output or the new fan channel). Only the haze controller does. The rule matrix (`tests/rulecheck.py`) checks
  both channels under both profiles.
- Every show-file write goes through the store (backup first). Settings saves are refused under gig lock as now;
  performance controls (mode, presets, Less / More, Pulse now, Boost, Ignore for between songs) still work under it.
- UI text in `web/static/i18n/en.json`. Manual pages updated (`haze.md`, `auto-show.md`, `drum.md`,
  `troubleshooting.md`, `fixtures.md`).
- Gate per commit: `ruff check dmx_suite tests installer`, `mypy dmx_suite`, `pytest -q`; `pio run -d firmware` for G3
  (CI runs it; not installed here).
- No rig, no Windows and no gig PC here: hardware paths (USB events, power settings, DTR / RTS reset) are tested with
  fakes. The real checks are in the rig test list at the end.

## G4 — Haze settings found wrong (first)

**What was seen:** Auto pulse at 100 % / 60 s every 60.2 s (≈ always on for 2 h 20 min) while the saved level was 41 %.

**Where those numbers come from (code trace; the gig PC's log and rig backups aren't reachable from here):**
- 60.2 s is the signature of **Less / More** (`Haze.nudge`): More divides the interval by 1.15 and clamps it to
  `pulse_on_s + max(min_gap_s, 0.2)`. With `pulse_on_s` 60 that clamp is exactly 60.2. Nothing else writes x.2.
- 100 % is More's other half: +10 points a press on both `level` and `pulse_level`, clamped at 100. From 41 %, six
  presses. Less / More is live only (not saved), which fits "the saved level was 41 %".
- 60 s on-time: nudge never changes `pulse_on_s`, so 60 came from settings or a preset. Paths that can set it:
  the Haze tab field (its input clamps silently to its max, **60**, so any entry over 60 saves as 60), an MCP
  `set_haze` / `save_haze_settings` call, or a preset saved with **Update preset** after a nudge. No upgrade step
  touches haze timings (checked 2→22). The MIDI actions can't set it.
- Why the machine never rested: `max_on_s` (60) counts continuous output, and the 0.2 s gap between pulses reset that
  counter every minute.
- Pin it on the gig PC: `shows/.backups/*/NOTE.txt` lines `haze settings for rig …` show when the rig's haze block was
  saved (with the old file beside it), and the MIDI monitor / log shows `haze more` presses.

**Fix:**
1. Every haze change is logged with its source (`haze: more (midi) -> pulse 100 % 60 s every 60.2 s`, `haze settings
   saved (ui / claude) …`, `haze preset Heavy (midi)`): app log, so the next one can be traced.
2. Guard: Auto pulse on-time must be **< interval × 0.5** unless confirmed.
   - Saves (Haze tab, Claude, presets) with a longer on-time are refused with the reason unless they carry
     `confirm_long_pulse: true`, which is saved as `long_pulse_ok: true` in the rig's `haze:` block (the Haze tab asks
     first). A rig that already has one loads (never refused at a gig) and gets the alert below.
   - Less / More keeps the interval ≥ 2 × on-time (≥ on-time + 0.2 s only when `long_pulse_ok`).
   - An Auto preset with a long on-time is refused unless `long_pulse_ok`.
3. `max_on_s` counts across short gaps: an off gap under 5 s doesn't reset the continuous-on timer, so 60 s on /
   0.2 s off hits the max on-time and rests.
4. `get_alerts` (and the alert banner) warn **"Haze machine on N % of the last 10 min"** when the output has been on
   for more than 50 % of the last 10 min. `now_playing` haze block adds `duty_10min_pct`.
5. Haze tab number fields: a value outside the field's range is refused with a message (not silently clamped), and
   the mouse wheel no longer changes a focused field.

**Tests:** nudge never takes the interval below 2 × on-time; 60 s / 61 s nudged six times stays ≤ 50 % duty; saving
on 60 / every 61 is refused without confirm and saved with it; a long-pulse preset refused; max on-time rests through
0.2 s gaps; duty alert above 50 % and none at 40 %; change log lines; rule 5 matrix with haze on.

## G2 — Ghost notes keep Between songs from firing

**Cause:** `Autopilot.tick` takes the newest `activity` hit (`Energy.last`) and resets `last_activity` with it, at any
velocity, from any single input.

**Fix:**
1. **Activity velocity floor.** `Hit` keeps the raw velocity and the input's own `activity_floor`. Between songs
   `activity_floor` (default 20, 0–127) is the default; a named input / kit zone can set its own (`activity_floor:` in
   inputs.yaml, Kit page column, inputs tools). Hits below it are not activity (gap timer, song start, energy); they
   still show in the MIDI monitor, the Seen list and the Drum page.
2. **Lone-input rule.** A hit counts as activity only if another (not ignored) input played within the last `gap_s`, or
   it is one of `song_start_hits` (default 4, 2–16) hits from that input within 3 s. Between songs, a song starts on a
   count-in, a second input joining within 3 s, or `song_start_hits` from one input in 3 s. Kick + snare or a count-in
   start a song as now; one loud hit doesn't.
3. **Ghost detector.** Between songs, an input that has sent hits (any velocity) with no other kit input for > 10 s is
   flagged: amber on the Drum page pad and its MIDI tile, "possible ghost / crosstalk", with **Ignore for between
   songs** (adds it to Between songs › Ignore inputs: a performance control, saved with the gig lock lifted for that
   one change like the Between songs switch). Also an info alert.
4. **Diagnostics.** The Autopilot page shows what last reset the gap timer ("Gap timer reset by Tom 3, vel 9, 0:02
   ago · 2 s to go"); `autopilot_status` adds `between: {state, gap_left_s, last_activity: {input, name, velocity, t},
   ghosts}`.
5. MCP: `save_autopilot_settings {between: {activity_floor, song_start_hits}}`; per-input `activity_floor` through
   `save_input` / `set_kit_piece` (`activity_floor`).

**Tests:** MIDI replay of a gap with one pad at vel 5–15 every 0.5–2 s → the between-songs look comes in after `gap_s`;
the same pad at vel 30–60 every 1–2 s (above the floor, lone) → still comes in; a real groove → the song continues
(no `song_end`); a count-in starts a song; one loud hit on one pad doesn't; kick + snare does; ghost flagged after
10 s and Ignore adds it; status fields; rule matrix.

**Rig (not code):** TD-25 pad Threshold / Xtalk Cancel (Mask Time on the kick). Which pad: the Seen list counts and the
new ghost flag.

## G1 — 1-ch / 2-ch haze machines, Antari Z-350

1. New role `haze_fan`. A haze type's **mode** is `1ch` (haze) or `2ch` (haze + fan), shown as `haze_mode` on the type.
   Picker on Fixtures › Fixture types (haze types) and Perform › Haze › Machine: switching rewrites the type's channels
   through the store; a 2-ch type re-checks the patch (overlap → refused with the light it overlaps).
2. Haze types get optional DMX ranges: `haze_dmx: {start}` (below `start` = off, `start`–255 = 1–100 %) and
   `fan_dmx: {start, floor_pct}` (below `start` = the machine's minimum fan, `start`–255 = floor+1 … 100 %), and
   `min_useful` (%) as the rig's default minimum level. Built-in **Antari Z-350** (`antari_z350`: haze 5–255 = 1–100 %,
   fan 0–4 = 20 %, 5–255 = 21–100 %, `min_useful` 5) ships in `dmx_suite/fixtypes.py`, offered by the type picker and
   added to fixtures.yaml when picked. The generic 1-ch `smoke` type stays.
3. Fan settings in the rig's `haze: fan:` block: `mode` fixed / follow / pulse (Pulse + run-on), `level` % (Fixed),
   `min` % (Follow), `run_on_s` (default 5), `idle` % (between pulses; default the machine's minimum). Haze tab
   card, shown only for a 2-ch machine.
4. MASTER off / BLACKOUT / auto-off / rest: haze output 0, fan at its idle level (never forced off).
5. Test fires output + fan together on a 2-ch machine.
6. MCP: `set_haze` / `save_haze_settings` take `fan: {mode, level, min, run_on_s, idle}`; `now_playing` haze adds
   `fan_pct`.
7. **Show file format 23.** fixtures.yaml: a haze type whose channels are `[haze, {role: fixed}]` becomes the Z-350:
   its fixtures change to `antari_z350` (added to `types:`), the old type is removed if nothing else uses it.
   Cross-file (store upgrade, like v15): each rig with that machine gets `haze: fan: {mode: fixed, level}` from the
   fixed DMX value through the Z-350 fan range (0 → 20 %). Original files backed up first (store `_commit`). Plain 1-ch
   `smoke` rigs load unchanged.

**Tests:** 1-ch and 2-ch rigs output correctly in Manual / Auto pulse / Boost; fan Fixed / Follow / Pulse + run-on
timing and idle; MASTER off / BLACKOUT keep the fan idle; Z-350 scaling (1 % → 5, 100 % → 255, fan 20 % → 0,
21 % → 5, 100 % → 255); upgrade of the fixed-ch2 type (fixtures + rig fan level, backup); 2-ch overlap refused;
rule matrix: scenes / shows / Autopilot never move either channel.

## G3 — MAIN node needs a replug after a USB drop

5 (first). **App log 18/12 ~23:00–23:45:** not reachable from this session (cloud container; the log is in
`%APPDATA%\0.05 DMX Suite\logs\dmx-suite.log*` on the gig PC). Reported in the PR as open, with what to look for.
Code review of the drop path instead (reader thread, sender thread, registry callbacks, probe) for anything that can
raise out of a thread; fix what's found.

1. **USB arrive / remove log:** every serial device the registry sees come or go is logged (`usb arrive COM3 303a:1001
   "M5Stack CoreS3" SN …` / `usb remove COM3 …`) with wall-clock time, kept as the last 50 in the app and shown in
   `node_health` (`usb_events`) and on the Monitor page.
2. **Start-up power check (Windows only):** reads USB selective suspend (`powercfg /q` on the active scheme, AC and DC)
   and the per-device "allow the computer to turn off this device" for the USB hubs / root hubs (read-only registry).
   On → a warning alert with how to turn it off (manual troubleshooting page). Tested with captured `powercfg`
   output and a fake registry.
3. **DTR / RTS reset:** when MAIN's COM port is there but the handshake fails after the second reopen, the link pulses
   RTS (EN low) with DTR low (normal boot, not download mode) to reset the CoreS3, then keeps asking. Still no answer
   after the reset → the output says "no reply from node: unplug and replug it". Port gone from the USB list → "COM3
   gone from USB (Windows removed it)".
4. **Firmware reset reason:** node (and receiver / MIDI) firmware logs `reset reason: <POWERON / BROWNOUT / PANIC /
   WDT / SW / USB …>` over USB at boot and again in reply to the first status request after a port open (the boot
   line is lost when the port isn't open yet). The app records it (`reset_reason` in `node_health`), logs it, and a
   BROWNOUT gives a warning alert ("MAIN reset by a brownout: check USB power / hub").

**Tests:** registry events logged and kept (fake scanner); power check parses captured output (on / off / missing)
and alerts; handshake → reopen ×2 → reset pulse → "replug" message (fake transport records DTR / RTS); LOG message
parsing to `reset_reason` and the brownout alert; firmware protocol parity unchanged.

## Rig test (after merge, on the gig PC)

1. Z-350 on address 1: Perform › Haze › Machine shows 2-ch; Test runs haze + fan; Monitor shows ch1 5–255, ch2 at
   the fan level; MASTER off keeps ch2 at idle.
2. Upgrade: the start-up backup in `shows/.backups/` has the old fixtures.yaml and rig; fan level is 20 %.
3. Haze tab: on-time 60 / interval 61 refused; More × 6 keeps on-time ≤ half the interval.
4. Between songs: leave the kit silent with the ghosting pad: the look comes in after `gap_s`; the Drum page flags
   the pad; Ignore for between songs adds it.
5. Start-up power warning if selective suspend is still on; fix it, restart, warning gone.
6. Pull MAIN's USB: log shows `usb remove`; replug: `usb arrive`, reset reason in `node_health`.
