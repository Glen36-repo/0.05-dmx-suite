# Changelog

Notable changes, newest first. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow [Semantic Versioning](https://semver.org/).

## Unreleased

### Added
- **Lights come on if the wireless nodes lose the main node (firmware 0.5.0).** A receiver that has heard nothing from the main node for 60 seconds puts every light it feeds to full on every colour, until the main node is back. The smoke or haze machine stays off, strobe and reset channels stay where they're safe, and heads keep their limits. It still goes dark after 5 seconds, as before, until then. A receiver switched on with no main node about stays dark. The main node and every receiver need firmware 0.5.0; older boards carry on as they did.

### Changed
- The app keeps looking for updates while it's open, every four hours. Before, it only looked once, after opening.

## 0.25.2 (27/12/2026)

### Audit fixes, 27/12/2026

#### Fixed
- **The screen and pedals could freeze when a scene, show, look or setlist song was picked just as the Autopilot changed look.** The two took their locks in opposite orders and waited on each other: the lights held their look, but nothing answered until the app was restarted. Show picks and Autopilot changes now share one lock.
- **The app could refuse to open after a crash or a power cut.** The lock left behind names a process number that Windows may since have given to another program; the app took that for a running copy, waited 20 seconds and closed with no window. A lock is now only honoured when that process can be DMX Suite (by its name, and on Windows by the app's mutex), and **Close the other copy** is never offered for another program. If a real copy holds the lock but never answers, a window now says so and how to end it.
- **Haze could be left on with nothing watching it.** The haze limits (max on-time, rest, auto-off) run from the engine, and a USB DMX interface, an Art-Net or sACN node keeps sending the last frame it was given. Quitting, updating or switching show file with the haze on now sends one last frame with the haze off (the lights stay as they were), and the Open DMX waits for it to go out before its port closes. If the engine ever stops running for 2 seconds, a watchdog sends that frame to every output and logs it.
- **The backups folder grew for ever.** Every saved change leaves a folder in `.backups`. At start-up the app now removes those that are both older than 30 days and beyond the newest 1,000; the originals kept by a file-format upgrade are never removed.
- **A failing Override, flash or channel test could hold the rig on its last frame until a restart.** When a look fails the app falls back to the static look; anything laid over it (an Override hold, a drum flash, Find, a channel test, a held head) was kept, so if that was the cause the static look failed as well, every tick. Those are now cleared and the static look plays.
- **One bad MIDI action no longer ends the message.** An action that hit an error (a show that was deleted, a light that's gone) stopped the input's other actions and left no row in the monitor. It's now logged, shown as the result and the rest still run. The same for a message from a node that the app can't read, and for anything listening to the nodes.
- **Web connections that go quiet are closed after 2 minutes**, so a phone that wandered off can't hold one for good, and other websites can't show the app's screens inside a frame.
- **sACN:** closing the output (quit, a rig or output change) now tells receivers the stream has ended, so they go to their no-signal setting at once and not after the 2.5 second timeout.
- **Claude's tools could go missing when Claude started two copies of its DMX Suite side at once.** Both unpacked the show file into one working folder, each over the other, and one quit ("... has no show files to save"). Each copy now has its own working copy (removed once that copy has gone; changes it never saved are kept as a "(recovered ...)" file, as before), and a show file that's being saved by another copy at that instant is waited for.
- **A backup id is checked** before Restore uses it: only the name of a folder in `.backups`.

#### Changed
- **A new version is published only after every check has passed.** The installer build ran the tests on Windows only; the browser tests, the Linux tests and the firmware build could be failing and the release still went out to every installed copy. It now waits for those on the same commit. A browser test that fails is run once more by itself before the run counts as failed (two of them fail now and then with no code changed).
- Less work per look: the look quality rules (`quality.yaml`) are read when the file changes, not for every look the Autopilot plays.
- Manual: which Wi-Fi to use for phones (the link is plain `http`), and OSC's `allow` on shared networks.

## 0.25.1 (27/12/2026)

### Fixed
- **Setup could freeze while Claude was open.** Claude keeps copies of the 0.05 tools running in the background. Installing, updating or uninstalling now ends them first. Restart Claude afterwards to get its tools back.

## 0.25.0 (27/12/2026)

### Added
- **Update from inside the app.** With internet, the app looks for a new version shortly after it opens and offers **Update to …** beside the status strip and on Setup. It downloads, checks the file, updates and opens again on the same show file. It never updates by itself, and refuses while lights are on, with gig lock on, or from a phone. No internet: nothing happens. This version still has to be installed by hand; the ones after it don't.

### Gig fixes round 2, 20/12/2026 (from the 19/12 gig; plan `docs/gig-fixes-2026-12-20-plan.md`)

#### Fixed
- **G5 — Two copies of the app ran at once and fought over the COM ports.** One copy per laptop now: the app takes an instance lock (a Windows mutex plus `run/engine.lock` in the app data folder with the PID, show and port). Opening it again brings the running window to the front with **DMX Suite is already open** and, if a different show file was opened, asks **Switch to …?** (nothing changes on No). A stale lock from a crashed copy is cleared. `dmx-suite run` refuses a second engine (exit 4). A port held by another program names it (**COM4 held by 0.05 DMX Suite.exe, PID 20664**) and, when that's another copy of this app, the banner offers **Close the other copy** (asks first; only ever that copy). The node port can't be set as an Open DMX output and the reverse (refused, and skipped at start-up). The first log line at start-up gives the PID, the show and whether the lock was taken.
- **G6 — Claude edited GIG.dms while the app ran shows.dms.** The 0.05 tools now follow the show the running app has open (`--shows` only while no app runs; the switch is logged), new tool `get_status` gives `app_show`, `mcp_show` and `followed`, and every save Claude makes ends **(live)** or **(file only)**. The tools never start an engine or open a port.
- **G10 — a copied pose didn't aim the real head like the 3D view (#100, #101).** A pose is now the head's axes only (rotation, tilt zero, ranges); the head always aims from its 3D place plus the lens height up the yoke, the point the 3D view draws it at, so the solver, Test, stage points, Move FX and the picture use one pose. Copy to pair copies the axes only (same = as-is, mirrored = about the head's own vertical axis) onto the partner's own 3D place. Moving a calibrated head's 3D place moves where it aims from (it used to save the base height as the lens). Every calibration save writes the head's 3D place. `calibration_status` (`pose_check`), `get_view3d` (`aim_mismatch`) and the heads' cards flag any head whose sent DMX is over 1° off the 3D view's beam. Stage points: a save without `x` / `y` / `z` keeps the point's place (Claude's `save_point` used to drop it) and v3 word places only fill a point with none; points that end up on one place get **Restore places from backup <id>** (Points & zones; Claude `restore_point_places`). A head saved before with no 3D place keeps its saved position until its next save; no show file format change.
- **H — heads held by Test / aim stayed held all night.** With the Autopilot running, Test on a point and Claude's `test_point` / `aim` are no longer refused: they hold only the heads they move. Holds let go after **Held heads let go after** (Autopilot › Settings, rig `autopilot: hold_release_s`, default 60 s, 0 = never; not during a head setup), when the Autopilot starts and on Next look. **Held** badges on the Live page and in the 3D window's status bar release a head with a tap. Claude: new `release_positions {heads}`; `now_playing` and `autopilot_status` list `held_heads`.
- **G7 — no look changes all night without drums (stuck between songs).** The Autopilot was still between songs from an earlier gap after Between songs was switched off, so no timer fired, even after Next look. Between songs off now clears it (a walk-off look still holds), `autopilot_status` `between` is false while it's off, and Next look ends between songs and restarts the timers. New **Drum mode** switch beside Between songs (rig `autopilot: drum_mode`; empty = on when the show has drum inputs; works under gig lock; MIDI action `drum_mode_toggle`): off = plain Autopilot, the layer timers change looks on the clock at the mood you pick and drum hits change nothing (no tempo, energy, fills, song start / stop from the kit); on = as before. With Drum mode on and a tempo known, a due timer waits for the next bar. With Drum mode off, Between songs is by hand: the new **Between look** button (MIDI action `between_look`) plays the between-songs look and holds it until pressed again or Next look. Drum flash (rule 2, the DRUM button) is unchanged. Claude: `set_autopilot` takes `drum_mode` and `between_look`; `autopilot_status` adds `drum_mode` and `between_why`.
- **G8 — fill + crash re-triggered 9 times in 1.5 s on a normal groove.** A fill is now toms + snare only (by strength, so soft ghost notes count little), faster than half again the song's own tom + snare rate (learned over the first 8 bars, `groove.py`), with at least two tom hits; the crash must be a cymbal named / zoned crash (ride and hats never; an unnamed cymbal still counts). One fill + crash change per cooldown: 4 bars with a tempo, else 8 s (`fill: cooldown_bars`, `cooldown_s`); the rest are counted (`autopilot_status` `groove.fill_suppressed`). Drum mode only.
- **G9 — energy sat at 0.99–1.0 through an ordinary 137 BPM groove.** Two energies now. **Mood energy** (LOW / MID / HIGH) is a weighted rate (kick 1, snare 1, hat 0.5, tom 0.6, cymbal 0.4, other inputs 1; a soft hit counts half) over `energy: full_rate`, default now 8 weighted hits / s (an old saved 6 still works but reads higher). **Song energy** is against the song's own groove (first 8 bars, then a slow drift): 0.6 at the groove, 1.0 at 1.5 x, and drives builds / breakdowns (none until the groove is learned). The Autopilot page shows both bars, hits / s, the groove and suppressed fills (G8); `autopilot_status` adds `song_energy` and `groove {baseline, learned, weighted_s, hits_s, fill_s, fill_suppressed, fill_cooldown_s}`.
- **G11 — the alert beeped all night (an unnamed receiver flapping 359 times).** The sound is now its own decision. Alerts › **Sound**: Off / Critical only (default) / All. Critical = no DMX out, MAIN lost, a node offline over 30 s; gig lock beeps only on these. Other alerts beep (All) only when still bad after 10 s; 3 drop-outs in 5 min make one silent **unstable** banner, quiet until steady for 5 min. Weak signal and haze duty are badge only; Open DMX low fps beeps only under 50 % for 10 s. Unnamed receivers ask once to **Name it** or **Ignore** (ignored never alert). MIDI action `alert_mute_toggle`; Claude `set_alert_sound`, `mute_alert {device, on}`.
- **G12 — the Haze page was hard to read at a glance.** Redesigned to the approved design D: header with the machine (type · channels · DMX address), rig, **Duty 10 min** and **On today**; big **HAZE** and **FAN** faders (FAN on a 2-ch machine only; HAZE sets the level of the mode in use); a 5-minute timeline of pulses and fan runs with a big countdown to the next pulse; four mode tiles (Off, Manual, Auto pulse, Boost; the one in use yellow with ON); the presets row with Less / More / Pulse now; three settings cards (Auto, Fan, Machine protection) and **More (machine)** for the rest. **Vary** (`variation_pct`) and **Follow mood** (`mood_link`, `mood_every`) are removed: an older rig loads with them dropped and a change that sets them is refused. No show file format change. Claude: `now_playing` haze adds `history`, `machine_name`, `machine_channels`, `machine_address`.

### Gig fixes, 19/12/2026 (from the 18/12 gig; plan `docs/gig-fixes-2026-12-19-plan.md`)

#### Fixed
- **G4 — Haze ran Auto 100 % / 60 s every 60.2 s (about always on) while the saved level was 41 %.** The 60.2 s is Less / More's clamp (on-time + 0.2 s) and the 100 % is More pressed six times from 41 %; the 60 s on-time came from the settings (the Haze tab field saved anything over 60 as 60, or a Claude / preset save). The max on-time never tripped because each 0.2 s gap reset it. Now an Auto pulse or Auto preset on for half its interval or more needs a yes (Haze tab asks; Claude sends `confirm_long_pulse: true`; saved as `long_pulse_ok`), Less / More keep the interval at least twice the on-time, the max on-time counts across gaps under 5 s, out-of-range settings are refused instead of clamped (and the mouse wheel can't change them), the Haze tab shows **Machine on N % of the last 10 min** and an alert (and `get_alerts`) warns above 50 %, and every haze change is logged with who made it (`ui` / `midi` / `claude`). `now_playing` haze adds `duty_10min_pct`.
- **G2 — The between-songs look never came in (ghost notes on a kit trigger).** Stray low notes from one trigger reset the gap timer every time. Now hits under an **activity floor** (velocity, default 20; per pad / input `activity_floor`) don't count as playing; one input on its own needs **4 hits in 3 s** (`song_start_hits`) to start or keep a song going, while two inputs together (kick + snare) or a count-in always do. The Autopilot page shows what last reset the gap timer (input, velocity, how long ago) and the seconds to go; between songs, an input hitting alone for over 10 s is flagged amber on the Drum page (with **Ignore for between songs**, works under gig lock) and its MIDI page tile. `autopilot_status` returns `between: {state, gap_left_s, last_activity, ghosts, activity_floor, song_start_hits}`; `set_kit_piece` and `save_input` take `activity_floor`.

- **G3 — USB drops (18/12: MAIN on COM3 and the Open DMX on COM4 dropped; MAIN came back only on a replug).** Every USB serial arrive / remove is logged with the time, port, VID:PID and serial number (last 50 on Monitor › USB and in `node_health` as `usb_events`), and each port drop, failed open and return is logged once. At start-up the app checks Windows USB power saving (power plan selective suspend, plugged in and on battery, and power-off on the USB root hubs and 0.05 / FTDI devices) and raises an alert with the fix when it's on. A node that still doesn't answer after two reopens gets one DTR / RTS reset; still nothing, the output says **no reply from node: unplug and replug it**, and a port Windows removed says **gone from USB**. The node firmware sends its reset reason (power-on, brownout, watchdog, panic) at boot and after the port reopens: kept per node (`node_health` `reset_reasons`) and a brownout raises **reset by a brownout: check USB power / hub**. A thread that dies now goes to the log with its traceback (it used to go to stderr, which the desktop app throws away), the device scan survives an error, and a failed node probe closes its port. The 18/12 log wasn't reachable from the build session: see the PR for what to look for.
#### Added
- **G1 — 1-ch / 2-ch haze machines and the Antari Z-350.** Haze types are now 1 ch (haze) or 2 ch (haze + fan, new role `haze_fan`), picked on Perform › Haze › Machine and Fixtures › Fixture types (2 ch re-checks the patch; an overlap is refused naming the light). Built-in **Antari Z-350** type (haze 5–255 = 1–100 %, fan 0–4 = 20 %, 5–255 = 21–100 %, lowest useful 5 %), added to the show when picked. New **Fan** card (2-ch only): Fixed / Follow output / Pulse + run-on, fan min, run-on (default 5 s) and fan while idle (default the machine's minimum: never forced off). Test fires haze and fan together. Claude: `set_haze` / `save_haze_settings` take `fan: {mode, level, min, run_on_s, idle}`, new `set_haze_machine`, `now_playing` haze adds `fan_pct`. Scenes and shows still never write either channel (rule 5). **Show file format 23**: a haze type with a `fixed` second channel (the Z-350 patched as `smoke`) becomes the Z-350 and each rig gets `haze: fan:` from the fixed value (backed up first); plain 1-ch types load unchanged. Blackout still leaves haze running unless the pause link is on (SCOPE decision kept; the brief asked for haze to 0, flagged).

### Fixes from the rig, 16–17/12/2026 (plan `docs/fixes-100-107-plan.md`)

#### Fixed
- **Stage points collapsed to one spot** (#100): moving a rig's points into the show-wide list gave a point with no place a made-up one, centre stage on the floor ([0, 1.5, 0] on a 3 m deep stage), so `drums`, `centre`, `audience_l`, `audience_r` and `ceiling` all ended up there and the Autopilot's `kit` move aimed at the floor. A point with no place now stays unplaced (its saved angles still aim the heads). Saved places are never rewritten: `list_points` and each point's card warn when points share a place, or when one still sits on the made-up spot, so you can set the real places.
- **Copy to pair assumed mirror-image mounts** (#101): it always mirrored the pose, so for heads hung the same way round the copy's pan ran backwards and both heads got the same DMX for a centre point. Copy to pair now copies onto the partner's own 3D place and asks **same way round** or **mirrored** (3D card: two buttons; Claude: `axis_set_copy_pair {how: mirrored | same}`; without it, read from the two heads' mount and facing, refused when they don't say).
- Two heads at different places with the same pose (or its exact mirror image) are flagged on the heads' cards, in `calibration_status` and `get_view3d`. A saved pose without a measured error (or copied / from a stand / edited) shows as **Approximate**, not Calibrated; `calibration_status` reports each head's `status`, `source` and `error_deg`.
- **3D place disagreed with the calibration** (#103): saving a calibration (wizard, quick re-cal, beam match, Axis set, Copy to pair) now sets the head's 3D place pose (hung / upright) and facing from it. An older mismatch is drawn as calibrated and flagged (`pose_mismatch` in `get_view3d`), not rewritten on load.
- **Claude got a bare "Error executing tool"** (#104): the MCP tools now answer a refused call with `Refused: <the reason>` (gig lock, a show or the Autopilot running, a missing touch, a bad value), so Claude can say what to fix. `set_autopilot {on: true | false}` starts and stops the Autopilot (refused under gig lock).
- **Open DMX on the gig PC sent nothing with `break_method: auto`** (#105): when FTDI's D2XX driver is installed but can't open the interface, auto now falls back to serial break (logged; `fallback` shows in the output's timing). `d2xx` picked by name still fails loudly.
- **The node link stalled after the Atom reset** (#106): with no reply the link asks for status every 0.5 s and reopens the port after 3, 6, 12, then every 24 s, so the node answers without a replug; the output shows *no reply from node, retrying (n)*. A USB board that's a known MAIN gets 15 s to answer the probe (it reboots when the port opens) and is shown as a found node.
- **Head setup over MCP** (#107): Claude can run the whole head setup from chat. `setup_status` (the open Axis set / Beam match, started in chat or the 3D window: touches, still to touch, the pending solve and its change from the saved pose), `head_jog` (whole DMX steps, coarse / fine, or to a value; answers with the pad readout, LIMITED under rule 8), `head_setup_place` (place / mount / stand), `edit_head_pose` (facing, tilt zero, pan / tilt invert; backed up, undoable, Approximate). `axis_set_start {from_: pose}` on a set-up head lets one axis be re-touched: the saved pose stands in for the rest, the save reports the change in degrees and cm. `test_point` uses an Axis set's unsaved solve.
- **Head setup jog** (#102): the Beam match pad now starts where its head is (its first nudge sent the previous head's pan / tilt, or centre, to the new head); both pads pick up moves made elsewhere (Test, Check front, the Heads page) instead of jumping back; arrow keys step one coarse DMX byte (Shift / Fine: one fine byte; an 8-bit head moves a whole byte); the readout's fine + / − carries into the coarse byte instead of sticking at 255 / 0.

## 0.24.0 (14/12/2026)

First tagged release since 0.1.0: everything from v2 R1 to v27 (show file format 22). The sections below are the build notes, newest first.

### v27 — STANDBY master key

Brief `docs/v27-brief.md`, plan `docs/v27-plan.md`. **Show file format 22.**

#### Added
- **STANDBY key** in the top bar beside DRUM (magenta: dim outline off, solid on). Plays a chosen look over the show until you turn it off: breaks, pre-show, post-show, faults. The key shows `STANDBY · Break · 4:12`. **Tap** = the default slot on / off; **long-press / right-click** = quick menu with the 4 slots, Off, the fade times and Edit. Picking another slot while on crossfades to it.
- **4 standby slots** per rig (Pre-show, Break, Post-show, House), each any scene or a generated look, chosen with the between-songs look picker. Played as authored: no Darkness, no layer timing, no Autopilot changes.
- **Priority**: BLACKOUT > MASTER off > STANDBY > DRUM > held Look > between songs > Autopilot. STANDBY needs MASTER on (the kick light keeps its exemption, in the standby colour). DRUM is suspended while STANDBY is on (hatched key, state kept). Grand master, subs, head limits, zones and curves still apply; haze is never touched.
- **No auto exit**: drum hits, count-in, the between-songs gap, setlist Next and MIDI song starts leave STANDBY on; song starts don't send setlist gear messages. The Autopilot waits underneath (mood, set, palette, held Look kept, clocks paused). **On exit**: Resume previous look (default) or Next look.
- **Autopilot › Moments**: a STANDBY tile (tap = on / off) and its settings: slot names and looks, default slot, fade in (2 s) / out (3 s), on exit, start-up (Autopilot LOW or **Start in STANDBY**, once DMX output connects). Settings refused under gig lock; the key, menu and MIDI actions still work.
- MIDI actions `standby_toggle`, `standby_slot_1` … `standby_slot_4`. Haze tab: **Pause while STANDBY** link (off by default). STANDBY badge on the stage view and in the 3D window.
- Claude: `set_standby {on, slot}`, `save_standby_settings {slots, default, fade_in, fade_out, on_exit, startup}`; `now_playing` and `autopilot_status` report `standby`, `standby_slot`, `standby_name`, `standby_scene`, `standby_for_s`, `drum_suspended`. API: `GET/POST /api/standby`.

#### Changed
- Show file format 22: older rigs load with the default `standby:` block and `haze.pause_standby: false` (upgrade step, original backed up as usual).

### v26.3 — bug run 09/12/2026

Brief `docs/bugs-2026-12-09-brief.md`, plan `docs/bugs-2026-12-09-plan.md`.

#### Added
- **New Move FX: Random positions moving** (`random_moving`, F1; LOW / MID / HIGH): the heads drift lit round the stage and never stop, on a smooth curve (centripetal Catmull-Rom) through random spots, passing through a new spot every **time per spot** (period, 2 s by default). Never dark, no hold (unlike Random positions and Searchlight). In a low-mood song the Autopilot plays it at its **low mood time per spot** (5 s). **Beats** steps on the tempo (doubled in low mood); **spread** (1 = each head its own path), **mirror**, optional **points** / tags. Follows the Move FX master size from the start; Feel speed scales the time per spot; head trim, limits and room zones still apply. A hop faster than the head type's move speed is shortened so the real head keeps up with the 3D view. In the FX settings panel, the Autopilot bank, the 3D view and `list_fx` / `get_fx` / `save_fx` like the other Move FX.

#### Fixed
- **Drum page scrolled sideways at every window width** (B1): the page was capped at 1200 px and the kit table was wider than that (the Trigger field's 260 px minimum, headers that never wrapped). The Drum page now uses the whole window like Autopilot, Live, Layout and Monitor; the long headers wrap, the Flash light picker is at most 200 px (its summary ellipsises) with the % field beside it, and the Trigger field takes the spare width, so the table grows with the window. A narrow window (760 px) still scrolls the table.
- **Drum page Flash light pickers were cut off** (B2): the list opened inside the kit table's scroll box, which clipped it (worst on the bottom rows). Every tick-box picker (Drum page, Fixtures › Groups, Autopilot, Palettes) now opens its list beside the summary, above the page: downward when there's room, else upward, as tall as the room allows (at least 200 px), never wider than the window. It stays attached while the page or table scrolls and closes when its summary scrolls out of sight. An open picker isn't redrawn away by the kit table's refresh. Phones keep the bottom sheet; the light picker inside an input's Does list still opens in place.
- **Move FX master size did nothing to most Move FX** (B3): the v22 upgrade (file format 20) pinned every older shape Move FX to **As before**, which ignores Master; on the live rig that was 17 of the 21. **Show file format 21**: every As before is dropped when the show opens, so those FX follow Master; an FX with its own size in metres keeps it (own metres still win over Master). The original is backed up first and the start-up line lists the FX moved (also in the log and the backup's note).
- **Autopilot › Move FX**: under the Master size, **Following Master: n of m Move FX**; when some don't, **Put all on Master** (was Set all to Master) lists them, asks, and clears their own sizes. Every shape Move FX tile says where its size comes from: **Master**, **4.0 m (own)** or **As before (ignores Master)**.
- Claude: `set_fx_size {fx: "all", size: "master"}` puts every shape Move FX on Master; `autopilot_status` › `move_master.following` = {master, of, own, as_before}.
- **Heads › dragging a point crosshair could let go mid-drag**: a points or catalogue load landing during the drag redrew the crosshairs and dropped it, so the point wasn't saved. The redraw now waits for the release.

### v26.2 — tempo from the groove

#### Added
- **Tempo from the groove** (brief `docs/tempo-auto-seed-brief.md`): with the tempo source on **Drums**, the drums alone now set the tempo — no tap or count-in needed. The app estimates the tempo from the kick and snare (hats, toms and cymbals at their weights), folds it into **Slowest BPM**–**Fastest BPM** (default 70–180, so a half-time groove reads at its real tempo and a ballad's eighth hats don't double it) and locks once it holds for **Steady beats to lock** (default 8) at the confidence threshold. The seed source reads `groove`. After the drums stop (longer than the count-in silence) or stay lost, the next groove sets it again, so every song starts clean. A fill alone never sets or moves it. A tap or count-in still wins at once.
- **Monitor › Tempo › Settings**: a **Tempo from the groove** group (**Seed from the groove** tick box, Slowest BPM, Fastest BPM, Steady beats to lock), saved to the rig with the rest. Under the readout, **Waiting for** says what it still needs ("no kick/snare in window", "confidence 0.31 < 0.4", "8 steady beats (3 so far)") and the candidate tempo.
- `tempo_status` adds `candidate_bpm`, `candidate_confidence` and `waiting_for`; `set_tempo_params` takes `auto_seed`, `bpm_min`, `bpm_max`, `auto_seed_beats`. The Autopilot decision log notes each tempo lock and its source.

#### Fixed
- **Monitor › Tempo › Save to rig** saved the last drawn values, missing a value still being typed.

#### Unchanged
- Tap and count-in tracking is unchanged (replay golden from the v6 tracker). Not in this release: the Drum mode trigger on note 27 and the Open DMX D2XX open (they need the rig).

### v26.1 — 3D Setup and calibration pages, as designed

#### Changed
- **3D toolbar is one row** (item 1): it ends at the Setup panel's left edge and never wraps. When it doesn't fit, the camera presets fold into a **Camera ▾** menu first, then Follow, travel, haze, quality and Overlays (in that order) into a **⋯** menu; on a phone everything but Camera, Setup and ⋯ goes into ⋯ and the Setup panel opens under the toolbar. One toolbar menu is open at a time. The **Simulator — no DMX output** badge moved to the status bar, beside fps.
- **3D zones no longer tint the picture** (item 2): a zone is drawn as its edges plus a dashed footprint on the floor. A faint floor fill shows only while Setup › Points & zones is open, and never for a zone the camera is inside. The **Audience** camera preset is lifted above (or stepped behind) any zone it would stand in — with the Audience keep-out zone that's 2.4 m high.
- **Migrated point names** (item 3): a point moved from a rig is named from its id ("Drum kit", "Audience L", "Stage front"); its old Daslight description is kept as the point's new **note**, shown in its card. A show already migrated by v26 is tidied once when it opens: a migrated name longer than 18 characters gets the short name and keeps the old one as its note (backed up, listed in the migration report). Point dots for the old Daslight tags take a colour (audience / ceiling = room, safe / floor = stage).
- **3D Setup tabs are Stage · Lights · Moving heads · Points & zones** (item 4): Stage holds only the stage (width and depth separate, the same size as the stage plan), the room and props, with a **Stage points** link to the Points & zones tab. **Lights** holds the selected light (pick list, X / Y / Height, pose, facing, tilt, flip, the helpers, Confirm, Tape list). Every edit saves at once (backed up) and goes through the app's **Undo / Redo** (Ctrl+Z / Ctrl+Y); there is no Save button any more. Under gig lock the panel opens read-only instead of closing. Selecting a moving head opens its card on the Moving heads tab.
- **Head wizard inside its card** (item 5): **Full wizard** and **Match beam** open inside the head's card on Setup › Moving heads (replacing the card until Done / Cancel), never as a panel over the 3D view. The card has the badge as a pill, the facing row (dial, "Front of base faces · audience = 0°", −45 / degrees / +45), X / Y / Height with the labels above (−10.00 shows in full), 44 px buttons, and **Clear calibration** / **Save as stand** for a set head.
- **Points & zones laid out as P1** (item 6): one panel, in Setup's Points & zones tab only (the toolbar button opens Setup on it; the floating panel is gone; `/3d?setup=pz` opens it too). A **Points** header (**+ Add**, **Starter set**) stays at the top; 36 px rows (dot by tag, name, tag) with no per-row Go; the selected point's card has X / Y / Height, its note, **Test: all heads here**, **Fine-tune** and Delete in a **⋯** menu. **+ Draw zone**: drag a rectangle on the floor, then drag the handle on its top face for the height (0.1 m steps, 0–2.2 m to start), Enter (or Save zone) names and saves it; **⋯ › Draw a circle**. Zone rows read "Keep out · 1.0–2.0 m high" with the type; From / To show only while drawing or for the selected zone. Then Safe park, the Migration report, and **Aim by clicking** (v24 Aim mode) folded at the bottom. Under gig lock the tab is read-only. Point labels are half a light name's size, move clear of light names and of each other, or hide behind a "+n" count (the selected point's label always shows).
- **Preview beams** (item 7): the selected point draws a dashed beam from each head that aims by itself, in that head's colour, ending on the point; red and stopping short when the head can't reach it inside its limits ("mh_b can't reach this inside its limits" in the card). The beams follow a marker while it's dragged. Nothing moves until **Test**.
- **Calibrate heads is five steps** (item 8): Stage, Tape marks, Aim, Solve, Quick check. The Stage step edits the one stage size (Layout, 3D Setup › Stage) and redraws as you type; the Stage points and Room zones steps went to 3D Setup › Points & zones, and after **Save** a **Next** line opens it (`/3d?setup=pz`). `calibration_status` reports the stage size and `points_and_zones` instead of the point and zone lists.
- **Layout always draws the stage** (item 10): the stage outline from Stage (m) (8 × 3 m = 32 × 12 cells), the points (dot by tag, small name) and the zones (outline by type) show on an uncalibrated rig too, and drag as before. Heads and their beams still show only when calibrated.

#### Fixed
- **Heads page pads of mirrored heads** (item 9): two heads mounted as mirror images drew their point crosshairs in different places (spread along the bottom on one pad, bunched at the top of the other). A stage point's aim has two equivalent solutions (pan, tilt) and (pan + 180°, tilt over the top); a tilt limit on only one head (the shipped mh_a 0–75 %) put the pair on opposite solutions. Stage-point aims now take the low-tilt solution whenever the limits allow it, so mirrored heads get mirrored aims (same spot on stage; a calibrated head may now go there the other way round). Head limits and zones still apply (rule 8).

### v26 — Setup and editing usability

#### Changed
- **3D Setup panel tabs** (#87): **Stage · Moving heads · Points & zones**. Stage holds the stage and room sizes, walls, the selected light, props, **Stage points** and **Centrelines**; Points & zones hosts the Points & zones panel (the toolbar button still opens it as its own panel). The tab is remembered for the window.
- **Moving heads tab** (#87): one card per moving head with a **Not set / Approximate / Matched / Calibrated** badge, **Mounted** as Upright / Hung / Side picture buttons (Side then left / right; the same rig mount the wizard and beam match use), a **Facing** dial (audience at the bottom, arrow = front of the base) with a degrees field and −45 / +45 (wraps 0–359), X / Y / Height, and **Match beam (2 marks)** / **Full wizard** as optional buttons. Every change saves at once (backed up, refused under gig lock). Changing the mount or facing of a matched / calibrated head asks first and clears the match (the head becomes Approximate). **Mirror mh_a → mh_b** copies the place mirrored (x and facing; side mounts swap left / right), same mount, depth and height.
- **Points & zones** (#88): stage points are **show-wide** (every rig uses them, `points.yaml`) and in metres (x / y / height), with a display name and tags. A head with a pose (calibrated, matched, or approximate once its mount is set) aims at the point itself; a head with no mount uses the point's saved angles (its fallback). Per-head **Fine-tune** offsets are saved with the point. Setup › **Points & zones**: the list (colour dot by tag), **+ Add**, **Starter set** (Front L / C / R, Kit (Callen), Jamie, Chris, Stew, Glen, Audience L / R, Ceiling from the stage size), the selected point's card (X / Y / Height, **Test: all heads here**, Fine-tune), markers drag in the 3D view.
- **One zone model** (#88): room zones are show-wide with a type, **Keep out** (beams slide round, as before), **Black** (colour off) or **Allowed** (new: beams stay inside), chosen in the zone list. A point inside a zone is flagged. **Safe park on blackout** is a show setting in the same tab.
- **Safe by default** (#88): a new show, and every show the first time it opens with this version, gets an **Audience** keep-out zone (in front of the stage, 1.0–2.0 m high, from the stage size) and safe park on.
- **Points migration** (#88): the first start with v26 moves every rig's points and room zones into the show-wide list (backed up): duplicates merge by name, word places (centre / back / mid) become metres from the stage size, the angles are kept as the fallback; the Daslight edge points (`pan_in_extent`, `pan_out_extent`, `front_edge`, `straight_down`) become head limits on their rig instead of points. The report is in the Points & zones tab and MCP `migrate_points` (a preview before it has run).
- MCP: `list_points` / `save_point` / `list_room_zones` / `save_room_zone` use the show-wide model and zone types; new `starter_points`, `test_point` and `migrate_points` (read-only).
- **Heads page for live control** (#89): compact head cards in a grid that wraps, each with a **state chip** (Show / Held by you / Limited) and **Release** while held, mount and status read-only ("Upright · Approximate"), a smaller pad drawn in room directions (up, audience ↓, stage L / R from the head's pose), **Beam is near** \<point\> and **Go to** point buttons.
- **Heads values are labelled**: Coarse 0–255 / Fine / Angle, with the angle from the front on heads with a pose; extent labels give degrees of the full range and tilt warns **no audience limit set** when nothing keeps the beam out of the audience. The extent sliders work exactly as before.
- **Clear calibration and Calibrate moved under ⋯** on each head card (Clear keeps its confirm and Undo; Calibrate opens Set up head in 3D).
- **Heads toolbar**: All to \<point\>, Fan, Converge, Mirror pairs, Release all and Zones work on every head at once.

#### Fixed
- **Deleting a fixture named in a MIDI flash** (#85): the delete took the light out of the patch and rigs but was refused by raw MIDI map entries ("midi/default.yaml: unknown fixture or group 'par_4'"). It now also takes the light out of every MIDI map entry (raw and named, pixel selections included) and every drum kit pad flash; an entry left with no lights goes. The result lists what came out; one Undo restores everything. A delete that is still blocked names the entry (e.g. `note ch10 #40 flash`), not just the file.
- **Raw MIDI mappings are visible** (#85): old entries tied to a message rather than a named input show on the MIDI page in a **Raw mappings** card, with **Convert to an input**, **Edit lights** and **Delete**, and a flag when a named input already does the same ("also flashed by Snare"). Claude: `list_raw_mappings`, `edit_raw_mapping`. The shipped show and starter show carry none of the legacy ch 10 note 38 / 40 / 42 flashes (now tested).
- **Claude's copy of a `.dms` show kept deleted lights** (#85): Claude's working copy (`open/<show>-claude`) only refreshed when the `.dms` file changed, so with Manual save it kept the old patch. While the app has the show open, Claude's copy now follows the app's working copy before every tool call.
- **Setup wizard popping up in a new browser tab** (#90): the wizard opened over a show that was already set up and running. Whether to offer it now comes from the app (`/api/settings` `offer_wizard`): only when this laptop's app settings say it wasn't finished or closed **and** the open show isn't set up (no lights or outputs, or the untouched starter show). Nothing is read from browser storage. **Run setup wizard** on the Setup page still opens it; **Close (don't show again)** writes the app setting.
- **3D stage size** (#86): stage width and depth are stored separately (`stage_size:` in the rig, metres), and the stage plan (Layout) and the 3D view read the same size: change one, the other follows (Layout › **Stage (m)** W / D, 3D Setup › Stage width / depth). With no size set both use the stage plan's extent, so the 3D stage no longer comes from the room width or a guess (Full rig: 8 × 3 m, was 4 × 2 m). The floor runs from the front edge (y = 0) to the depth. **Room width** is its own value (at least the stage width; unset = stage + 2 m). Resizing the stage never moves a light, on or off the stage. MCP `set_room` takes `stage_width` / `stage_depth`.
- **Step scene editor edits the step** (#91): with **Changes go to: This step** (the default) every colour, Lit %, beam, position and pixel change goes straight into the selected step, one undo per change; **Programmer** keeps the buffer and Record for building from it.
- **Step editor stage view shows the step**: each light is drawn with the selected step's colour and level (tracked values and the programmer included), live while you pick, whether or not Live is on. A recorded colour no longer looks like the light vanished.
- **No silent loss in the step editor**: going to another step or scene with values only in the programmer asks **Record into step N / Discard / Cancel**; a step switch clears the programmer, and the panel shows the step's own values (**set in this step** / **from step N**), not what was left in the programmer.
- **Swatches set the colour faders**: the red / green / blue / white faders run 0–255 and show the current colour.
- **Lit % works on its own**: a step that sets only Lit % cuts the colour the light has from earlier steps (it did nothing before), and a later colour keeps the tracked Lit %. Checked on bars, washes, the kick light and heads.
- **The step editor names the lights being edited** ("Editing: bar_2, bar_3"); Shift / Ctrl-click adds lights.

### v24 — Moving-head setup usability

#### Changed
- **3D Set up head is four steps**: **1 Place** (From a stand… at the top, then x, y, height and Click the floor under the head), **2 Mount**, **3 Point**, **4 Check**. Location and Height were two steps; the stand picker moved from Mount to the top of Place (Apply still fills the place and mount and goes straight to Point).
- **Enter = Set** while jogging in Point: with the jog pad focused, Enter sets the current axis (Beam match's pad is unchanged).
- **Aim lives in Points & zones**: the 3D toolbar's **Aim** button is gone; **Points & zones › Aim** aims only the heads you tick (none ticked to start, so a click aims nothing until you pick; heads selected in Setup are pre-ticked; All / None; kept for the session). Shift-click still saves a stage point.
- **Heads › Set up heads in 3D** is the main way in: it opens the 3D window (or brings it forward, desktop app included) with Setup on and Set up head open on the first moving head not yet set up (`/3d?setup=heads&head=<id>`). The tape-mark wizard and the two-mark beam match moved under a folded **Other calibration methods**. Checked by touch on a phone and a tablet.
- **Target ring in Check**: after **Point at front centre** the 3D view marks front centre (x 0, y 0) with an orange ring and dot, so you can see where the beam should land. It goes when you leave Check, cancel, save or close.

### v25 — New Move & Colour FX

#### Added
- **Searchlight** (Move FX, LOW / MID): glides lit from one random spot to the next, eased, holds still for **hold** (0.45 of each step), then glides on. Spots round the centre inside the Move master size (metres on calibrated heads, pan / tilt on the others). Needs no saved points and never goes dark (unlike Point tour and Random positions).
- **Beat step** (Move FX, MID / HIGH): snaps between fixed spots round the centre (**steps**, 4 = a diamond) every 2 beats (the period without a tempo), still between; spread puts heads on different spots. Needs no saved points (unlike Beat stabs).
- **Can-can** (Move FX, MID / HIGH, 2+ heads): tilt sweep with odd / even heads (left to right on stage) half a cycle apart. Scene builder: `tilt_sweep` with the new **alternate** setting.
- **Paparazzi** (Colour FX, every mood): crisp single-pixel camera flashes on black, each a palette colour (a `random_flash` bank item). Feel size sets how many; Feel fade doesn't lengthen them. Darkness gates them out (full Darkness: black).
- **Bar mirror** (Colour FX, MID / HIGH, pixel bars): a pulse from the middle of each bar out to both tips (**bounce**: and back), every bar mirrored round its own centre. Feel size = pulse width, Feel fade / **soft** = soft edges; Darkness narrows it with black. Other lights hold the palette.

#### Changed
- **Directional sweep** soft edge: **edge: soft** now fades across about 15 % of the rig (was 12 %), the whole edge crosses (the last few lights were left half-blended through the hold), and it works with every **clear** setting (was only "over"). Black from Darkness stays black inside the edge. **hard** (crisp) is still the default and unchanged.
- **Aim performance**: a head aimed at a stage point outside its limits (pan / tilt or zones clamp it) worked out the nearest reachable spot again every frame (~2.3 ms per head). Each head's position matrix is now worked out once, and the last few clamped results per head are remembered, so a held stage-point target costs well under 0.1 ms per frame after the first. Results are identical; the search grid is unchanged.

### #71: dropdowns stay open

#### Fixed
- **Dropdowns closing on their own while you pick** (Setup receiver Universe and MIDI node DIN OUT, Setup › Devices Use and alias, Fixtures address-map source, MIDI Seen group filter and Set group, Monitor universe / interface and tempo settings, Drum kit picker, Monitor Send port): the page no longer rebuilds them every poll. Live readings (signal, state, last data) update in place; the list is rebuilt only when what's in it changes, and never while you're using it (focused, or opened in the last 10 s). An alias typed on Setup › Devices stays until you save it, even after you click away.

### #73: quick MIDI page edits

#### Fixed
- **MIDI › Heard › Add** takes a fraction of a second (was about 5 s): the row leaves the list at once with its buttons off, and comes back if the add is refused, so a second press can't fail with "already this message". The input and its Seen list tag are saved as one change, checked against the input files and MIDI maps only (not a copy of the whole show), and only the inputs and MIDI map are loaded again. Tag, Ignore, groups, Does and Learn are quicker the same way.
- **Auto-save** packs the `.dms` about a second after the last change (and straight away on Save, opening another file or quitting), so quick edits don't each re-zip the whole show.
- **Monitor › Rig not responding** lists recent saves that took longer than 300 ms, by stage (copy, check, backup, write, pack).

### v23.1: faders and top-bar keys

#### Changed
- **Masters and Haze faders look like console faders**: a moulded cap (shaded grip, ridges, white centre line) in a dark slot with tick marks every 10 %, a cyan fill from the bottom up to the cap, and a 0 / 50 / 100 scale (Speed: ×¼ / ×1 / ×4; hidden beside narrow faders on a phone). The Haze level fader uses the same style and now fits its strip. How the faders work is unchanged.
- **Top-bar keys show their colour when off**: MASTER, DRUM, BLACKOUT, HAZE and AUTOPILOT are a dim outline in their own colour while off and solid while on. AUTOPILOT is now solid accent while on (was a green outline). The tempo readout is an amber key the same size as the others.

### #72: MIDI thru loops, firmware 0.4.3

Re-flash the MIDI nodes for the node-side fix; the app-side guard works with any firmware.

#### Fixed
- **Toggles from the pedal board looked dead** (DRUM, MASTER, blackout, haze, Autopilot): with gear that has MIDI THRU on (HX Stomp, Kemper...) wired IN and OUT to one MIDI node, every pedal note came back in on that node a few ms later and fired twice. MIDI nodes (firmware 0.4.3) now drop their own DIN OUT coming back on DIN IN within 250 ms. The app also ignores a message that arrives on a second 0.05 MIDI node within 50 ms of the first: logged on Monitor › MIDI in as "relayed back by <node> (thru loop)", counted as relayed (not a press) in the Seen list, one alert per loop, and a **MIDI loop** warning on the MIDI page.

### v23: live fixes from 05/12

#### Fixed
- **Random positions** moves the heads: a new random spot per head every period (or beats), staggered by spread, round the centre inside the Move master size (metres on calibrated heads, pan / tilt on the others), dark while moving (glides lit at dark move 0). It no longer needs saved head points; set **points** to jump between those only. Its size follows the Move master (was size 0 / no size).
- **Palette cycling with Random %** on a long held look: whole-palette effects (Rainbow, Sparkle...) slowed every frame and crashed after about an hour (RecursionError at ~1500 change points), and two-colour effects slowed and lost their place after 4096 change points. Both now cost the same every frame however long the look runs.
- **save_fixture (Claude)**: a key the patch doesn't use (e.g. `colour_only`, a fixture type setting) is refused instead of written and ignored; a mount for a light that can't take one is refused before anything is saved (it saved the patch, then failed); the reply says what mount / facing changed (it said "saved 0 3D place(s)").
- **Removing a light** clears it from every rig setting (3D place, mount, head zones, calibration, Autopilot classes and excludes, drum exclude, MASTER exempt, head points).

#### Changed
- **U'Kings off the 0.05 rig**: uking_l / uking_r and the `ukings` group are gone from the shipped show and the Blue chase scene. The U'King Mini type stays in the library, colour only (rule 7).
- **Lights no longer in the patch**: a saved scene naming a light or group that's gone loads and plays without it (a warning, not an error), so old shows that still name the U'Kings keep working and a light or group can be deleted while scenes use it. The scene editor and saves still refuse unknown names.
- **Version 0.23.0** (was 0.1.0 for every build): the installer (`0.05-DMX-Suite-Setup-0.23.0.exe`), About and the update check now tell builds apart. Not tagged until Parts A and B are merged.

### firmware 0.4.2: radio hardening

Re-flash the node, receivers and MIDI nodes. The wire protocol is unchanged (v1.2).

#### Fixed
- **Torn frames (receivers)**: a receiver now builds each frame from its 171-channel chunks and sends it to the lights only once every chunk of that frame has arrived, so a changing look never goes out part new, part old. A frame with a lost chunk is skipped; the next one (25 ms later) replaces it.
- **Receivers flagged offline while working**: receiver heartbeats are spread out (±100 ms) so boards that started together don't keep talking at the same instant, and the node counts any packet from a board as a sign it's alive, not only its heartbeat.
- **New boards on a full node**: with 16 boards already known, the board offline the longest gives up its slot, so a new receiver or MIDI node can still announce and be assigned.
- **First laptop MIDI after a node reboot** is no longer dropped as a repeat (the MIDI send counter starts at a random value).
- Receiver and MIDI node: channel moves and the MIDI node's out counters are read under the radio lock; signal strength readings ignore frames too short to hold an address and wait until the node has been heard. The receiver's status LED is only rewritten when its colour changes.
- The node counts USB messages it had to skip because the laptop wasn't reading, in its own counter (shown on the node screen as "USB skipped N"), separate from radio / output errors.
- The node counts a receiver online until 5 missed heartbeats (5.5 s, was 3.5 s), matching the app's offline: its receivers-online count, screen and full-table slot reuse agree with the app.
- Includes firmware 0.4.1: a longer DMX break on the Unit DMX output (225 µs break, 50 µs MAB; `DMX_BREAK_BAUD`, default 40 kbaud) for fixtures that wouldn't lock to the shorter one.

### reliability hardening

#### Fixed
- **Crashes and races (batch 1)**: a malformed OSC packet (zero / negative bundle sizes, bad blob lengths, bundles nested more than 8 deep) is refused instead of hanging the OSC listener or overflowing the stack. The 3D window's frame feed, the haze status, latched Override MIDI buttons, USB node discovery, MIDI out Learn, node alerts, Listen for new, the head trim / Move FX save timers and the autopilot's Ride page picks are now safe when the MIDI, OSC, web, engine and autopilot threads touch them at once.
- **MIDI and outputs (batch 2)**: switching USB DMX (Open) between COM and D2XX reopens the interface on its own thread, never mid-frame. The MIDI page's tile ids, MIDI clock rate and the MIDI Seen list save are safe across threads (Seen list saves no longer collide on Windows). A MIDI test send's note off can't crash its timer if the port goes. Art-Net / sACN outputs with a bad bind address, priority or TTL no longer leave a socket open. Show files, the Seen list and other app files are written atomically, retried while OneDrive or an antivirus holds them.
- **Files, server and alerts (batch 3)**: show saves, the gig lock, haze-today, alerts, the Claude and app tokens (owner-only before they land) and the show lock file are written atomically and retried on Windows. Alert history writes no longer hold the alerts lock, so a slow disk can't stall the live feed. A bad `Content-Length` gets a 400. Failed PIN logins are forgotten after the lockout window. Claude's MCP calls time out (10 s, 15 s for a 3D snapshot) instead of hanging. The Clear calibration Undo toast stays up its full 8 s and Undo can only be pressed once. Checking a show change no longer fails now and then because another save's temp file vanished mid-copy.
- **Live pages (v23 B1)**: leaving Scenes ends its preview (unticks Preview, so it no longer overrides the rig from other pages); leaving Look review stops Auto step; Setup polls for plugged-in devices only while it's open. Hidden pages skip the 10-a-second state redraw, and the status strip, setlist, look banner, Autopilot / Haze quick menus, haze status and Setup devices table are only rebuilt when something in them changes, so buttons aren't swapped out under a finger.
- **3D window memory (v23 B2)**: rebuilding the 3D view (a rig change, Setup, beam match, head setup, stage points) frees the old models', beams', labels' and marks' GPU memory instead of leaving it behind; the shared materials every light reuses are kept. The beams' per-frame maths no longer allocates, so long gigs with the 3D window open don't stutter on garbage collection.
- **Readability and touch (v23 B3)**: on the dark theme, grey labels are lighter (5.3:1, up from 4.2:1) and there's a brighter red for warning text. On phones and tablets the Autopilot L / M / H mood toggles, FX priority buttons and the head pad's step / number readouts are bigger. The Heads and room zone Undo toasts stay up 8 s, and a newer toast can't be hidden early by an older one. Downloaded MIDI map, Monitor CSV and palette files free their memory after saving.
- **Receivers late, not offline (v23 A3 item 6)**: a receiver that misses 3 heartbeats now shows amber **late** in the status strip and on Setup, with no banner; it's offline only after 5 missed (5.5 s). On 05/12 receivers that were receiving fine flapped to offline because a few heartbeats were lost in the radio traffic.

### v22.2: Set up head, reworked and simplified

#### Changed
- **Set up head** replaces Axis set in the 3D window: one panel, five steps (Location, Height, Mount, Point, Check), with Back / Next and tabs that tick off as they're done. Location and height save as you type; **Click the floor under the head** picks x / y.
- **Mount is one setting**: step 3 sets both the calibration mount and how the 3D model is drawn. Pose, Face and Tilt are no longer shown for moving heads (bars, PARs and other lights keep them). **From a stand…** is in step 3.
- **X and Y touches**: anywhere along the arrow's line, on the wall or the dashed floor line. No Floor / Wall choice.
- **X is stage LEFT** (the audience's right) everywhere: the touch text, the gizmo, the manual and the side-mount tooltips now match the maths.
- A bad fit says which touch is out and by how much ("X is 12° off: re-touch it", "Z doesn't fit the hung mount"). The "fits upright: check the mount" message is gone: the mount is the one you set.
- **Beam match** moved under **Other methods ▸** in the head's Setup block (unchanged otherwise).

#### Added
- **Point at front centre** (step 5): aims the real head at x 0, y 0 on the floor with the unsaved result. **Save** waits until you answer Yes; No lists the likely causes (X touched the wrong way, mount, Z, location) with a button for each. The touches alone can't show a mirrored X or a wrong mount.
- Claude: `axis_set_check_front`; `axis_set_touch` `ref` is optional (`line`).

### v22.1: stage points and room zones after Axis set

#### Added
- **Points & zones** in the 3D window toolbar: add a stage point by clicking the room, **Go** aims every calibrated head at it, add a **Box** or **Circle** room zone with two floor clicks and from / to heights, delete either. Lights up after an Axis set or Beam match save.

#### Changed
- **Heads › Calibrate heads** opens on **Stage points** when heads are already calibrated (Axis set, Beam match), and the wizard steps offer **Stage points** / **Room zones** buttons instead of the tape marks.
- **Axis set colours**: the tabs, the instruction and **Set** are red / green / blue like the gizmo's X / Y / Z arrows, the arrows are labelled X / Y / Z at their tips, and a hung head's Z arrow points down (the way its Z touch goes).
- Calibrate page badges: **Axis set**, and **Approximate** for a stand or Copy to pair (they all showed Calibrated).

#### Fixed
- The 3D window broke (nothing drawn) when the rig had a **circle** room zone, and its red "beam crosses a zone" check missed circles.
- Beam match **Save** showed "Light curve saved…" (two strings had the same name).

### v22 Part C: Move FX master size

#### Added
- **Move FX master size** (Autopilot page, under Move FX): one size in metres (0.5–10 m, default 3 m) for every Autopilot Move FX that draws a shape: a circle's diameter, a sweep's length, a figure 8's width. Calibrated heads draw it exactly in the room; other heads use their 3D place, else the **Default throw** (approx size). Feel size scales it on top, then the head trim; limits and room zones still win. Glides in; the 3D window shows the new size for 2 s. Works under gig lock.
- Per-FX size in the FX settings: Master (greyed), **Override** in metres, **Use master**; "no size" for the point FX and Sky scan. **Set all to Master** with a confirm.
- MIDI `move_size_master` (a CC across 1–6 m).
- Claude: `set_fx_size`; `save_autopilot_settings move_master` (live, works under gig lock); `list_fx` / `get_fx` show each FX's size.

#### Changed
- Show file format 20. Rigs from before v22 are pinned: every shape Move FX gets `size: as_before` (exactly the old output, shown as "As before (≈ X m)") and Master 3 m. New rigs start on Master.
- Feel size now scales Move FX on calibrated heads too (it used to change only head-space moves), for FX on Master.

### v22 Part B: Axis set, stands, pan / tilt readout, clear calibration

#### Added
- **Axis set** (3D window, a moving head's Setup panel): set a head's direction with no tape marks, from its measured place and mount and three touches: Z (straight down for a hung head, the ceiling for an upright one, along the base for a side mount), then X and Y, each on a wall or on the head's floor line (side mounts: Z, Y, down). A gizmo at the head shows the axes, floor lines and a level line. **Solve** shows each touch's error in degrees and cm (amber over 2°, with Re-touch), then **Test**, **Save** (badge **Axis set**) and **Copy to pair** (mirrored about the centreline, badged Approximate). Touches are kept per head until Save, Cancel or Clear.
- **Stands**: save a posed head's place, facing, mount and pose as a stand (this laptop, plus a copy in the show so the `.dms` carries it). Apply it to a head at the next gig (badge Approximate), then touch Z and X to confirm. Rename, delete; a stand from another fixture type warns.
- **Pan / tilt readout** beside every head pad (Heads, Calibrate, Beam match, Axis set): DMX coarse / fine and degrees as sent after head limits and zones, **limited** when held back, editable (type, − / +, wheel, Shift = fine), and the other heads live with **Copy from**.
- **Clear calibration**: one head (Setup panel, each Heads pad) or all (Calibrate page, optionally with positions and mounts). The confirm lists what changes, including room zones that stop protecting the heads; Undo straight after.
- Claude: `axis_set_*`, `list_stands`, `save_stand`, `apply_stand`, `rename_stand`, `delete_stand`, `clear_calibration` (dry run first). All refused under gig lock.

#### Changed
- Show file format 19 (calibration sources `axis`, `stand`, `approx`; head `stand:` / `touches:` / `error_deg:`; `stands.yaml`). No upgrade step: older files load as they are.
- `beam_match` status includes the head's readout (DMX as sent, limited).

### v22 Part A: L / M / H on FX tiles

#### Added
- **L M H on Move FX and Colour FX tiles**: every Move FX and Colour FX tile on the Autopilot page (and your duplicates) shows **L M H** like the palette tiles, lit for the sets it plays in. Tap a letter to switch that set on or off: saved at once, undoable, and it never plays the tile. It's the same setting as the Moods ticks in the FX settings panel.
- Palette tile letters can be tapped the same way (they only showed the moods before).
- Claude tool `set_fx_moods {fx, moods}` (refused under gig lock).

#### Changed
- An FX can have no set at all (all letters off): the Autopilot never picks it, but tapping the tile still plays it.
- If a set has no Move FX on, the Autopilot now plays any Move FX that isn't excluded (it used to play no movement), and warns on the Autopilot page. A set with no Colour FX on already fell back like this, and now warns too.

### v20.1: Stack with real frame timing

#### Fixed
- **Stack** jumped and flickered on the live rig instead of piling up: its cycle followed the measured frame time, which jitters every frame on Windows, so with the effect clock in the thousands of seconds the pile landed somewhere new each frame. The cycle now comes from the settings and tempo only; a fast fall jumps whole cells (each lit at least 2 frames at 25 fps) instead of following the frame time.

### v21 Part C: setlist sends, Claude tools, USB MIDI node fix

#### Added
- **Setlist sends**: a song can send gear messages when it starts (`send: [hx.blink]`), e.g. the right HX Stomp preset for each song. The setlist builder has a **Send** picker per song. A setlist switch, **Send gear messages on song change**, sits in the builder and on the Live page. With it off nothing is sent, and Monitor › MIDI out says "not sent". Going back to a song sends its messages again.
- **Claude tools**: `list_midi_outputs`, `save_midi_output`, `rename_midi_output`, `delete_midi_output`, `list_device_profiles`, `save_device_profile`, `send_midi_output`, `get_panels`, `save_panel`. Edits are refused under gig lock. `send_midi_output` is a live action, so it still works under gig lock, and Monitor shows it as "from Claude".

#### Fixed
- **USB MIDI node / receiver kept resetting**: the app looks for nodes on every Espressif USB port, and opening a port raised DTR / RTS, which resets an ESP32-S3. Ports now open with both held low. A board the rig knows is a MIDI node or receiver isn't opened at all, and a port that didn't answer isn't tried again until it's plugged in again.
- The "MIDI node drops after about 15 s on its own power" report: the app isn't the cause (offline after 3.5 s without a heartbeat). `firmware/README.md` has a bench checklist for the two likely causes (the MIDI node scanning channels after 10 s without hearing the node, or a power bank switching off).

### v21 Part B: MIDI page Outputs

#### Added
- **MIDI page › Outputs**: one card per gear (name, profile, port, channel, online / offline, overlap warnings). Its messages are tiles that light when sent and show the count tonight and when last sent. Tap a tile to send it now.
- The side panel edits the gear (port, channel, profile, colour, rename, delete) and its messages. A message is made through the profile's helper form, with a live preview ("02C → PC 5"), or from raw parts. It also shows where each message is used, and the tile order can be changed.
- **Learn**: press Learn, then send the message from the gear's own controller. The next message on the gear's channel is stored, and a bank select followed by a program change is kept as one message. The MIDI Seen list has **→ Out** to save a heard message onto a gear.
- **Pick by name**: the Override MIDI editor and the Send MIDI rows have **Gear message** (gear → message) beside note / CC / PC.
- **Convert**: when raw Override or Send MIDI blocks all go to one gear's port and channel, a button turns them into gear messages named from the button or input (one backed-up change; faders stay raw).
- **Profile editor**: copy a built-in or start blank, Check (each helper's first values → bytes), save on this laptop, export / import a profile file.
- Gig lock: tiles still send; editing is refused.

### v21 Part A: MIDI out gear and stored messages

#### Added
- **Gear** (`outputs.yaml`, per show, beside `inputs.yaml`): named MIDI out targets, each with a port, channel, device profile and colour, holding **named messages** (one or more parts, up to 16, with `delay_ms`). Override buttons and an input's Send MIDI can name a message as `{send: hx.blink}` instead of raw bytes. The message is looked up when it's sent, so editing it changes every button that uses it. Raw `midi:` blocks work as before.
- **Device profiles**: how a piece of gear is addressed, as data. Each helper has a small form (e.g. bank 1-42, slot A/B/C) and a formula that works out the bytes (`(bank - 1) * 3 + slot`). Formulas are whole-number arithmetic only, never code. Gear with more than 128 presets can send a bank select (CC0 / CC32) first. Built-in profiles: Generic, Line 6 HX Stomp (confirmed on the unit: 02C → PC 5, 03A → PC 6), Helix / HX Effects, Kemper, Axe-FX III / FM3 / FM9, Quad Cortex, Boss GT / Katana and Strymon. Every built-in except HX Stomp and Generic says "check against your manual". User profiles live in the app data folder, and a show carries copies of the ones its gear uses, so it still works on another laptop.
- Renaming a gear or message rewrites every reference to it. Deleting one that's still in use is refused, with a list of where it's used.
- A gear whose MIDI out is missing shows as one alert per gear. Two gear on the same port and channel, or gear on 0.05 MIDI Out on a channel a MIDI node's input uses, gives a warning.
- Show file format 18 (no upgrade step: older files open as they are).

### v20: Stack glitch fixes

#### Fixed
- **Stack flicker:** every block used to get the same time to land however far it fell, so the first block on a bar crossed 7 cells in a quarter of a second and each cell flashed for one frame. Blocks now fall at one even speed and every cell stays lit at least two frames (at the real frame rate). A full fill takes as long as before; old scenes with `drop_beats` / `drop_s` look the same speed. In a sim of the 03/12 settings, one-frame blinks went from 66 per 1,000 bar-frames to none.
- **Two piles on a mood change:** a LOW / MID / HIGH change that kept Stack blended the old and new Stack for the whole mood fade (4 s at LOW) at different speeds, so two piles showed. Now a same-FX change that gives a shape-in-time FX (Stack, Fill, Random fill, Bounce, Comet) new timing cuts on the next beat, carrying on from where it was; colour-only changes still ease through the colours. Every Autopilot blend is now capped at `crossfade_cap_s` (or one bar), not just new Colour FX. Sim: 211 broken frames over 6 mood changes before, none after.
- **`preview_look` cut short:** an Autopilot look change during a preview (e.g. a 60 s `preview_look`) now waits underneath it and plays when the preview ends; picking a look by hand still ends it.

#### Added
- Stack settings **fall** (cells per beat) and **trail** (a short fade in the cell just left, off by default).
- `autopilot_status`: the crossfade block's `last` says whether the last change was a crossfade, blend or cut, the fade asked for and how long it really ran.

### v19 Part C: interfaces and nodes side by side

#### Added
- The routing table (and Claude's `list_outputs`) says which **path** each universe goes out on (interface or node) and marks a universe on both as a **wired backup**; a node found on USB is marked so.
- Claude: `list_devices` gives `interfaces` and `nodes` separately (`new` only ever holds interfaces); `set_device(node:<MAC>)` takes `alias` (name), `universe` (a receiver) and `din_out` (a MIDI node); new `forget_node(mac)` and `set_node_midi_out(on)`; `node_health` adds remembered / unsaved / on USB per board, universes per node on USB, laptop MIDI out and boards forgotten this session.

### v19 Part B: MIDI and the nodes

#### Added
- **Laptop MIDI out to the nodes: on / off** (Setup › 0.05 nodes, per rig, default on). Off: **0.05 MIDI Out** isn't offered and nothing is sent to it; anything mapped to it shows "not sent: off in Setup" on Monitor (no warning, no alert). MIDI in from the nodes and pedal board → HX through the nodes are unaffected. On: **0.05 MIDI Out** is available without ticking it (a name such as "HX" is still optional).

#### Changed
- Renaming a MIDI node keeps the inputs that name its port (`0.05 MIDI <name>`): they're rewritten to the new name.

### v19 Part A: our nodes need no setup

#### Added
- **The node is an output as soon as it's plugged in**, found by its MAC on any COM port; no `outputs:` entry and nothing to assign. Old rigs with a `driver: node` output work as before.
- **Setup: Interfaces and 0.05 nodes** as two lists. Our boards (node, receivers, MIDI nodes) never get "assign it?"; each row shows name (MAC end until renamed), type, firmware with an **update** badge, state, signal, a receiver's universe picker or a MIDI node's DIN OUT, **on USB**, Identify, **Rename…**, **Forget**.
- **Remembered boards**: every board seen is written to the rig file (`nodes:` with type, universe / DIN OUT) with no assign step, so a missing one alerts; **Forget** removes it and its alert. Under gig lock new boards still work and are written when the lock goes off ("not saved yet").

#### Changed
- An unnamed board is online, not "new". Renaming a MIDI node no longer touches its DIN OUT.
- An ESP32 board on USB that doesn't answer as a 0.05 node is left alone (not offered as an interface).

### v18 Part B: Send MIDI from an input

#### Added
- **Send MIDI…** in the Does list (MIDI page side panel): a pad, pedal or any input also sends up to 16 MIDI messages out — note, CC or program change, to any MIDI out (including **0.05 MIDI Out**), with a fixed value or **pass** (the incoming velocity / pedal value) and an optional delay after the press. Press sends them in order; release sends the note offs and CC offs (never before the delayed ones). A CC pedal presses leaving 0, releases back at 0 and its pass messages follow it while down. Rows editor with + Add, ✕, drag to reorder and **Test**; the tile reads "Send MIDI ×3 → HX". Works under gig lock (editing doesn't).
- Claude: `set_input_does` takes `{id: send_midi, params: {messages: [...]}}`; `monitor_midi direction=out` shows "from <input>".

#### Changed
- The MIDI loop guard also recognises a message coming back through a MIDI node's thru (sent on **0.05 MIDI Out**, back on **0.05 MIDI <node>**).
- Show file format 17 (the new MIDI map action; older files open as they are).

### v18 Part A: MIDI out through the nodes, firmware 0.4

#### Added
- **0.05 MIDI Out**: a MIDI output that goes laptop → node → radio → the MIDI nodes' DIN OUT (e.g. to the HX Stomp). It's listed on Setup › Devices whenever a 0.4 node is connected; tick it, give it a name (e.g. "HX") and Override MIDI parts, Monitor test sends and anything else that sends MIDI can use it.
- **DIN OUT source per MIDI node** (Setup › Nodes): Laptop + MIDI nodes (default), Laptop, Other MIDI nodes or Off. Kept on the node and in the rig file (`nodes: [{mac, name, din_out}]`); the app puts a node back to the rig's setting if it reports another. Different gear is kept apart by MIDI channel.
- **Send test** on every MIDI out in Setup › Devices: a note (channel and number editable), off 300 ms later.
- If no MIDI node playing laptop MIDI is online, sends are dropped and one amber alert says so ("No MIDI node is playing laptop MIDI: MIDI out not delivered").
- Claude: `set_device` takes `node:<MAC>` with `din_out`; `node_health` shows each MIDI node's DIN OUT source and MIDI out counts.
- Protocol v1.2: `MIDI_SEND` (0x0A, laptop to node), radio `MIDI_TO` (0x12, node to MIDI nodes, sent 3 times), a MIDI node's DIN OUT source in ASSIGN's universe byte and a 5-byte heartbeat tail (source, sent, dropped).

#### Changed
- MIDI outputs ticked in Setup open without a restart, and one plugged in after the app started is found when it's first used.
- A MIDI node's DIN OUT takes a radio packet whole or not at all (0.3 could cut a message short when its buffer was full).

#### Known
- Flash the node and every MIDI node with 0.4 together: a 0.3 node drops a 0.4 MIDI node's heartbeats.
- Bench checks before the gig: firmware/README.md "MIDI out from the laptop" (OUT pin, switch, Line 6 TRS adapter type, HX channel, latency).

### firmware 0.3: wireless MIDI nodes

#### Added
- **`midi` firmware build: an AtomS3 Lite + Unit MIDI (U187) as a wireless MIDI node.** MIDI arriving on its DIN IN goes over the radio to the node and on to the laptop, where it appears as a MIDI input port called `0.05 MIDI <name>`: the monitor, MIDI learn, named inputs and the drum kit use it like any other interface. Every other MIDI node also plays it out of its DIN OUT, so a pedal board can drive another MIDI device with no laptop in between. Each message is sent 3 times and the repeats dropped, because the radio link is not acknowledged. The button sends a test note. See `firmware/README.md`.
- Protocol: MIDI (`0x87`, node to laptop) and the radio kind MIDI_MSG (`0x11`). Nothing existing changed; an older app ignores the new message. Node, receivers and MIDI nodes are firmware 0.3.0.

#### Known
- Not yet proven on the bench: the Unit MIDI pins (G1 in, G2 out) and which position of its BYPASS / SEPARATE switch passes DIN IN to the Atom.
- A CoreS3 SE that has run the node firmware needs `esptool --no-stub` for its next flash (`firmware/README.md`).

### fixes after v16

#### Fixed
- MIDI page: the ⋯ **Layout** picker and **Rename device** didn't save (they sent the device without its inputs). They now change only the device's own settings.
- MIDI page: **Clear** on the Heard list left some rows behind (ones a MIDI map entry or a colour tag claimed). It now clears every row the list shows; named inputs keep their counts.

#### Added
- MIDI page: each device card has a **sort** picker: Layout order, By number, or A–Z (remembered on this screen).

#### Fixed (earlier)
- The status strip's chips were tall with a blue edge (the v16 MIDI tile style leaked onto them).
- Live uses the whole window like Autopilot, and the stage view on both grows taller on wide windows.

### v16: MIDI page as device tiles

#### Added
- **Device tiles.** Each device is a card and each input a tile: message, tonight's count, name and what it does; green edge = does something, blue = does nothing. The FCB1010 shows two rows of five pedals with a **Bank** switch and the expression pedals as tall tiles with a live bar; the kit shows cymbals and toms on top, hi-hat / snare / kick below; other gear a plain grid. Pick a device's layout in its ⋯ menu (Grid / Pedal board 2×5 / Drum kit).
- **Tiles light up** when their message arrives (brighter for harder hits, ~300 ms fade, a held note stays lit; CC tiles move their bar and pulse). A pedal in a bank that isn't showing switches the Bank to it. Reduced motion: the count still updates, no animation.
- **Side panel** for the selected tile: name, device (change it to move the input), **Does** as chips with **+**, tonight / all-time counts, **Learn (press it)**, **Test**, **Move to…**, **Remove**, and Calibrate / + note for drum pads. Read-only under gig lock; a sheet on phones.
- **Counts on every input**: tonight, last heard, all time, first seen. **Reset counts** in the page header zeroes tonight (allowed under gig lock). Claude's `list_inputs` adds `count_tonight`, `count_total`, `last_heard_s`.
- **Heard, not named yet** moved under the device cards: a suggested name (GM drum map, "Bank 2 · 5", "CC 4") and a guessed device chip on each row; **Add**, tick several and **Add ticked to <device>**, or drag a row onto a device card. The new tile is selected.
- **+ Listen for new** on a device card: unnamed messages on that device's channel / port become its tiles straight away; ends on **Done**, leaving the page or 60 s with nothing new. Refused under gig lock.

#### Changed
- The MIDI page's per-device tables and device filter are gone (replaced by the tiles). Show file format 16 (the device `layout:` key; no upgrade step needed).
- The Heard list's **Clear** never removes a named input's row, so its all-time count is kept.

### v15 Part D: MIDI, one list

#### Added
- **MIDI page: one list.** A legend (green = does something, blue = does nothing, yellow = heard, not named yet), a device filter, and **Heard, not named yet** at the top: name a message, give it a device and what it **Does**, and **Add** it (or **Ignore** it); it works at once.
- **Does**: a drop-down of everything an input can drive, with a search box, more than one tickable (a pad can flash lights and count for the tempo). Items that need a target show a picker under them. Faders only for CC / OSC inputs.
- An input can drive several actions (one MIDI map entry each).
- Claude: `set_input_does`; `list_inputs` shows each input's `does` when the app is running.

#### Changed
- The MIDI page's **MIDI learn** row and **Mapping** table are replaced by the Does column. The v12 Seen list (groups, colours, rules) folds away under **Groups and every message heard**.

### v15 Part C: Fixtures

#### Added
- **Rig tiles** on Fixtures › Rig settings: every rig with its lights, output and rules; the running one marked RUNNING; **Run this rig**, **Edit**, **+ New rig** (blank or a copy). **Duplicate**, **Rename** and **Delete** for the rig being edited, and "Editing: <rig>" always shown. Renaming the running rig keeps it running; the running rig can't be deleted.
- **Haze machine** picker on Rig settings (the light that is the machine, with its universe and channel): the same setting as Perform › Haze › Machine.

#### Changed
- **Fixture types**: three compact cards above the Channels table (Type, Movement and layout with the 3D size and beam, Intensity curve); dropdowns sized to their content.
- **Intensity curves moved from Rig settings to Fixture types** (output curve and graph, light curve, minimum on, resolution, the fixture's own curve, Match, Fade test, the 8-bit warning).
- **Rig settings**: lights as chips by kind with All / None, settings in cards (General, Levels, Haze, DMX outputs, Inputs, Tempo).
- Claude's `set_curve` has no `scope` (curves are on the type); a `scope: rig` request is refused.

### v15 Part B: Looks

#### Added
- **Looks** replace Presets on the Autopilot page. **Playing now**: Move / Colour / Palette / Feel chips with padlocks, **Re-roll unlocked**, **More like this**. **Saved looks**: tap a tile to **hold** that look (the Autopilot won't change the look until you exit); ⋯ = Update with now, Rename, Save as a scene, Add to setlist, Delete; **+ Save this look**. **Moments**: Walk-on, Walk-off, Between songs with what they play and Edit.
- A held look is obvious: amber banner with the timer, amber PLAYING tile, and the top-bar key amber with **LOOK** / the name on every page. Exit from the banner, the tile, the key, Next look, a LOW / MID / HIGH pick, Hold off or MIDI `look_exit`. **Hold**: Until I exit / This song / 1 look.
- Holding with the Autopilot off puts back what was playing (show, scene, look) when you exit.
- MIDI actions `look_hold` and `look_exit`; Claude's `set_autopilot` takes `look` and `hold`, and `autopilot_status` reports `held_look`, `held_for_s`, `hold_mode` (Claude can't hold or exit under gig lock).

#### Changed
- The "Re-roll, keeping" tick boxes, Save as preset, Save this look as a scene and the Walk-on / Walk-off buttons are replaced by the Looks card (Save as a scene is on each saved look's ⋯ menu).

### v15 Part A: fixes and layout

#### Fixed
- **A show saved by the first v14 Part B build wouldn't open** ("autopilot head_trim: {width, throw} each -100 to 100 (the whole rig)"). Its per-head trim is converted to the whole-rig trim when the file opens: linked or equal heads keep their value, different heads get the mean (noted in the log). The file is backed up first, as every upgrade.

#### Added
- **AUTOPILOT key** in the top bar beside HAZE: the set and the time to the next look (`LOW · 0:33`), `HOLD`, `BETWEEN` or `OFF`, green while on. Tap = on / off; long-press or right-click = LOW / MID / HIGH, Auto mood, Hold, Next look, Open Autopilot page. Works under gig lock.

#### Changed
- **Status strip**: a dot and a name per device. Engine keeps its frames a second; a device in trouble keeps its short reason; the rest is in the tooltip (and the opened strip on a phone).
- **Autopilot page**: the Move FX, Colour FX and Palette headings sit on one line; palette tiles are as wide as Colour FX tiles, with the name on one line (full name on hover) and **L M H** lit for the sets the palette plays in.
- **Autopilot page**: Feel, Darkness and Head trim are three cards side by side where the full-width sliders were (stacked under about 1100 px). Feel's sliders are label-left rows; Darkness's Auto Min / Max / Time at Max open inside its card.
- **Autopilot settings**: **Layers** is a card with Together / Staggered in its header and one table row per layer; **Between songs** is a card with its fields in two columns and the between-songs look picker inside. Same values, same Save.
- **Shows › Auto style** is one card: labels in a column and every option the same chip (lit = allowed); Energy and Flash effects are Low / Mid / High and Off / On buttons; colours show their swatch, with All / None. Same data.
- **Palettes › Named colours** folds away at the bottom of the page (shut by default, remembered per screen; the count in its header) as one wrapping row of colour chips. Tap a chip for a small editor: the colour, its value, Rename, Delete and how many palettes use it. **+ New colour** is in the header.
- **Live page**: **Dark room**, **Stage** and **Follow** are gone. Stage views always draw as Dark room off did. The stage in metres is on the Layout page and in the 3D window; Follow drag is in the 3D window (**Follow** in its toolbar).
- **Show file format 15.** Older files are upgraded when opened (backed up first).
- **Intensity curves belong to the fixture type**, the same in every rig. A rig's own output curve is moved onto the type when an older show opens; if two rigs disagreed, the running rig's is kept and the other noted in the log. The Rig tab's curve table still works and saves on the type (it moves to Fixture types in a later part). Claude's `set_curve` `scope: rig` does the same as `scope: type`.
- A MIDI map entry repeated for the same input: only the last one ever played; older files keep just that one (logged), ready for inputs that drive several actions.

### firmware: AtomS3 Lite as the node

#### Added
- **`node_atom` firmware build.** An AtomS3 Lite + Unit DMX can do the node's job (USB from the laptop → wired DMX + radio to the receivers, fallback looks, channel moves), for testing before the CoreS3 arrives or as a spare at a gig. The LED stands in for the screen: green LIVE, amber FALLBACK, red BLACKOUT, fast red blink DMX output failed, white flashing identify, cyan blip development pairing key. Press the button to flash it for 3 s. Flash `receiver` to turn it back. See `firmware/README.md`.
- The node says which board it is (STATUS flag bit 2; no protocol version change). The output badge shows "AtomS3 Lite", `list_outputs` / output status has `node_board`, and `dmx-node-test check` prints `board=`.

#### Fixed
- **Firmware 0.2.1: the node dropped to its fallback look, and receivers went black or went looking for the node, while frames were arriving.** A time stamped by a message handler (or the radio task) could be a millisecond later than the loop's own clock reading, and the unsigned subtraction read that as a 49-day silence. Found on the first bench test with real boards: the node flipped LIVE → FALLBACK about 25 times a second at 40 fps, and receivers were flagged offline. Node and receivers both need re-flashing.

- **Firmware 0.2.2: no DMX out of the Unit DMX.** The DMX library's signal made a bar leave its no-signal mode but it could not read the data. The output is now a plain UART sender (250 kbaud 8N2, break sent as one 0x00 at 80 kbaud), proven on an AtomS3 Lite + Unit DMX with an LCB803 bar. Pins confirmed: G2 transmit, G1 receive. The Unit DMX's 120 Ω switch matters (one unit worked with it off, another only with it on): if a light shows no DMX, flip it.
### v14 Part C: two-mark beam match

#### Added
- **Beam match** (3D window › Setup › a moving head): set a head's direction from two marks in about a minute, without the calibration wizard. Set the **Mount** first (Upright / Hung / Side left / Side right, picture buttons; never guessed) and a rough **Facing** (shown by an arrow and a display face on the model's base). Then jog the real beam onto a spot, click it in the 3D room (it snaps to points, marks and the centreline), and do the same for mark 2. **Solve** shows the miss per mark (15 cm or under = good); a third mark settles a doubtful fit. **Test** sends the real head where you click. **Save** writes a calibration pose with `source: match`; the head is badged **Matched**. Pan and tilt inverts are found too. Refused without a mount, with a show / the Autopilot running, and under gig lock. Manual page `beam-match.md`.
- A calibrated or matched head's place can now be edited in the 3D Setup (it's then **Approximate** until re-matched). Changing a calibrated head's mount clears its calibration (asked first, backed up).
- Claude: `beam_match_start`, `beam_match_set`, `beam_match_solve`, `beam_match_test`, `beam_match_save`, `beam_match_cancel`; `save_fixture` and `set_place3d` take `mount` and `facing`.

#### Changed
- Calibration poses may carry `source` (`match`, `quick`, `edited`; none = the wizard) and a negative `pan_range` (pan runs the other way).

### v14 Part B: Autopilot head trim

#### Added
- **Head trim** on the Autopilot page (under Darkness): one **Width** (Narrower ↔ Wider) and one **Throw** (Stage ↔ Crowd) for the whole rig. They fit the Autopilot's Move FX to the room without editing any FX.
  - Double-click a slider or press **Reset** to go back to 0. Changes glide in and are saved with the rig.
  - Head limits and room zones still win ("Limited by zone").
  - Works under gig lock. MIDI: `trim_width` / `trim_throw`.
  - Only the shape Move FX are trimmed, not points, Follow, Position, manual aim or Override / scene FX.
  - Claude: `save_autopilot_settings` takes `head_trim: {width, throw}`; `autopilot_status` shows it and which heads are held back.

### v14 Part A: 3D names, bar flip, palette wrap

#### Added
- **3D: Upside down / Reversed per pixel bar** (Setup, also on several bars and as **Flip selected**): the bar is drawn the other way up or round, pixel 1 marked with a dot in Setup. 3D picture only: the 2D layout, effects and output don't change (that's the Layout page's Reverse). Claude: `set_place3d` takes `flip`, `get_view3d` returns it.

#### Fixed
- **3D: light names can be turned off.** The v13 Labels switch was hidden in a dropdown called "Show" with no key, and also hid the not-confirmed outlines. Now **Names** (key **N**) is first in **Overlays**, hides every light name (hover still shows it), and the not-confirmed (amber) / approximate (blue) outlines stay. Saved per window; full screen doesn't change it.
- **Autopilot page: the palette bank wraps down** to the panel's width instead of three rows scrolling sideways; names and the LOW · MID · HIGH line are no longer cut off. The banks stack on a phone.

#### Changed
- Show file format 14: a bar's `place3d` may carry `flip`. The 3D view no longer reads the Layout Reverse flag; upgrading copies it into `flip` for placed standing bars, so the picture is unchanged. An older app refuses a format 14 file.

### v13: 3D view

#### Added
- **3D view**: a real-time 3D picture of the rig in the room, in its own window (the **3D** button, the menu, **Ctrl+3** or the MIDI action `open_3d`). Every light where it really is, lenses glowing in the colour leaving the outputs (the same frame the outputs get, through the Live page's display chain), moving heads turning to their pan / tilt and taking the time real ones do, soft beams as visible as the haze, light pools where beams meet the floor, back wall, ceiling or a prop, wash spill on the floor, strobe, and a status strip that explains a dark picture. Camera presets (Audience, Front, Top, Side, Drummer, Free) and saved views; overlays (centrelines, calibration marks, stage points, room zones, head limits, labels, grid, axes); Low / Medium / High / Auto quality; haze Auto (follows the machine, picture only) or Fixed; full screen with an auto-hiding toolbar; more windows; Always on top and Reopen with the app (desktop app); slow auto-orbit; Screenshot. The desktop app opens it as a second window that comes back where it was (or on the main screen if that screen has gone). A viewer only: it never changes a frame or sends DMX and works under gig lock. Simulator banner when there's no real output.
- **True 3D places**: each light has a place in metres, separate from the 2D layout (which spatial effects keep using). Seeded from the layout (left / right) and kind defaults, flagged not confirmed until checked. **Setup** in the 3D window: stage and room, x / y / height, pose, face and tilt per light (drag on the floor, nudge, several at once), Row / Mirror / Copy height / All bars standing, props, Undo / Redo / Save / Revert, Confirm, and a printable tape-measure list for load-in. Calibrated heads use their calibration; others are badged approximate.
- **Interaction**: click to select (the Layout page's selection follows, and the other way round), hover for a light's details, click the floor / a wall / a prop to aim calibrated heads there (Shift-click saves a stage point), drag stage points and the Follow target. A beam through a room zone is drawn red with a warning.
- Fixture types take `size_m`, `beam_deg`, `lens` and `move_speed` (kind defaults until set).
- Claude: `get_view3d`, `set_place3d`, `save_prop`, `delete_prop`, `set_room`, `open_3d`, `snapshot_3d` (a picture of the current look from an open 3D window); `save_fixture_type` takes the new type keys.
- three.js r170 (MIT) ships with the app for the 3D window only (`installer/THIRD-PARTY-NOTICES.txt`).

#### Changed
- Show file format 13: rigs may carry `place3d`, `props` and `room`; fixture types the new keys. Older files load as before; an older app refuses a format 13 file.

### v12.1 fixes

#### Fixed
- **Claude's tools after an update.** `get_guide` and `now_playing` now say which build of the tools Claude is running and which build the app is, and warn when they differ: an app updated while the Claude app kept running its old tools (so v12's MIDI Seen list, `set_palette_moods` and `set_drum_exclude` looked missing). Restart the Claude app after updating. Every tool the guide names is checked against the tools Claude has, both ways, so the two can't drift apart again.
- **Tag from the Seen list no longer rejected.** The Tag dialog offered roles (Pedal, Trigger only) the input check didn't accept, so tagging an FCB1010 pedal failed with "roles are kick, snare…". The dialog and the check now use one list (adds Pedal, Button, Fader; Trigger only is a Drum Kit pad setting, not a role), the role is optional, and the message names the role sent. Tagging a message a named input already covers renames that input instead of failing with a clash, and a refused Tag writes nothing.
- **Seen list groups.** Deleting a group left the list frozen until the page was reopened; a new group with the same name as an existing one overwrote it; tagging a row as Kick (or another drum) kept it in its old group instead of the Kick sub-group; a note-range rule lost to a broader device rule. Fixed: the most specific rule wins, the editor stays open with the reason when a save is refused, group headers fold, and the group colour now also shows in the MIDI page's monitor, the MIDI map list and the Drum Kit rows.
- **Live page stage view now looks the same as the Autopilot's.** Both pages draw the lights with one shared stage view (same sizing, glow, pixels, names and haze badge). The Live page keeps its own extras on top: centrelines, the stage in metres (points, zones, beams), Follow drag, lights held by Override marked, and Hide stage.

#### Added
- **HAZE button** in the top bar beside MASTER, DRUM and BLACKOUT: yellow while haze is active, and it shows what the machine is doing - the Auto countdown to the next pulse (`0:42`), the pulse's on-time left (`ON 0:03`), the manual level, boost, rest or warm-up time, or `OFF`. Tap turns haze on in the default mode or off; long-press (or right-click) opens a quick menu with the Auto presets, **Less** / **More** and **Open Haze tab**. Works under gig lock. MIDI: `haze_toggle`.
- **Perform › Haze**: every haze control in one place (they've left the Live and Autopilot pages and Setup). **Auto presets** along the top - Light, Medium, Heavy and room ones (Small pub, Big room, Outdoor, Aircon on) to start with - switch at once without turning Auto off; **Less** / **More** nudge the interval and level within the safety limits, with a *modified* mark; **Save current as…**, **Update preset**, rename / delete / reorder. Live controls (mode, level fader, Pulse now, Boost, status with the machine's on-time this session and today) and every setting with a one-line ⓘ, saved as soon as it changes: pulse variation (± %), start delay, minimum gap between outputs, warm-up after power-on, auto-off, linking to the Autopilot mood / pausing between songs or under MASTER off / BLACKOUT (all off by default), which light is the haze machine, the lowest level that makes haze, and a Test burst. MIDI: `haze_preset_next`, `haze_preset_prev`, `haze_more`, `haze_less` (and `haze_preset`), all under gig lock. Claude: `set_haze {preset}`, `set_haze` more / less / next / prev / toggle, `save_haze_settings` with the new settings; `now_playing` shows `pulse_left_s`, `rest_left_s`, the preset and *modified*.

#### Changed
- **Autopilot page: Flash FX bank removed, palettes in three rows, uses the window's width.** Colour hit, Flash and decay, Blinder hit, Blinder, Strobe, Blackout and Freeze are no longer on the Autopilot page, never picked or fired by the Autopilot (it used to fire Colour hit on a drum fill), and not in Claude's `list_fx`. Rig settings saved for them load and are dropped. They are still played by hand: a new **Flash FX** button type on Override pages, the MIDI action `flash_fx` (pads, pedals) and drum-kit triggers. The freed space holds the palette bank in three rows (scrolling sideways when there are more), and the page now fills the window: a wider window shows more Move FX, Colour FX and palette tiles per row. The stage view at the top is unchanged.
- **Between songs on / off is a switch beside the energy bar** at the top of the Autopilot page (lit when on), instead of a tick box inside Autopilot settings. It works under gig lock (a performance control) and from a pedal: new MIDI action `between_toggle`. The other between-songs settings stay in Autopilot settings.
- **Masters page is a mixing desk.** One upright fader per master across the page (Grand master first, wider and highlighted, then Drum flash, the subs and Speed), filling the page height with a finger-sized handle; level above, name and reset below, **All to 100 %** top right. Mouse wheel and arrow keys nudge 1 % (Shift 10 %), double-click = 100 %. On a narrow window or phone the row scrolls sideways. Values and MIDI mappings are unchanged.

### UI polish: Perform pages

#### Changed
- **Three text sizes.** Interface text uses 12 px (details, chips, counts), 14 px (body, buttons, labels, headings) and 18 px (MASTER, DRUM, BLACKOUT and the DRUM page key) instead of about twenty sizes. Readouts on the Monitor test screens and the diagrams keep their own sizes. Bold text is at most semi-bold.
- **Menu and bell icons** are one set of thin line icons instead of mixed symbols and an emoji.
- **Section headings** are in sentence case (Scenes, Move FX, Drum kit) instead of spaced capitals.
- **Live page:** the stage toolbar is one aligned row that wraps on a phone instead of running off the screen. Scene tiles have more room, and their Play button is a dark key; only the playing tile lights up.
- **Header:** Gig lock and the bell are the same height as MASTER, DRUM and BLACKOUT. MASTER (green) and DRUM (blue) keep their place and colours.
- **Autopilot:** Learn and Exclude match the height of the other buttons in the top row. **Override:** the "no panels yet" message uses the page width.

### v12: PAR Colour FX, palette cycling, palette moods, Masters, MIDI Seen list

#### Added
- **Palette moods.** Each palette has its own **Low / Mid / High** setting for which Autopilot moods it plays in (all three by default), separate from its tags. Set it by long-pressing a palette tile on the Autopilot page (**Plays in**), or on the Palettes page: a **Plays in** drop-down per palette, a mood filter, and **Set moods** for several ticked palettes at once. The Autopilot only picks palettes enabled for the current mood; if none are, it plays any palette and says so on the Autopilot page. The decision log shows the picked palette's moods. Claude: `set_palette_moods`; `save_palette_entry` takes `moods`; `get_palettes` lists every palette's moods.
- **PAR palettes** built in: PAR rock, PAR primaries, PAR congo, PAR pub, PAR glam, PAR cool (gel colours, open white = 3200 K tungsten).
- **Palette cycling in every Colour FX.** Effects with fewer colours than the palette (Wave, Bounce, Comet, Fill, Bars, Split, Police, Pulse, Collide…) used to show only the palette's first one or two colours for the whole look. Now their colours move on through the palette at each change point (A+B, then B+C, C+D, D+A), so every colour gets used. FX settings panel › **Palette**: **Cycle**, **Lock primary** (colour 1 stays, the other cycles), **Random** % (some changes pick at random; never the same colour twice at once) and **Change every** (effect cycle, or N beats / bars). The rig default is in the Autopilot settings (`palette_cycle`); hand-built scene layers can use `palette_cycle:` too.
- **Lamp fades (filament).** Any Colour FX or scene layer can fade like a PAR64 lamp: a fast-ish rise (120 ms) and a slow fall (450 ms), with optional **Warm dim** (the light reddens as it goes out). Done in colour only. FX settings panel › **Lamp fades**; scene layers `filament:` / `warm_dim:`.
- **Perform › Masters**: every master fader in one place — Grand master, Drum flash, the Head / Bar / Wash / Kick sub-masters and Speed — each with its level and a reset, plus **All to 100 %**. They moved here from the Live page, which now shows a compact **Grand master %** readout (tap it to open Masters). MIDI and pedal mappings move the same faders as before, and like every Perform control they work under gig lock.
- **MIDI page › Seen**: one row for every different MIDI / OSC message ever heard, with device, type, channel, number, first and last seen, hits, last value and what it's mapped to (or **unmapped**). Rows flash when the message arrives. **Tag** a row to name it, give it a role and map it to an action in one step (it becomes a named input, like Learn). **Clear** a row, **Clear unmapped** or **Clear all** (rows only: mappings stay, and a message comes back when it's heard again). Filter by device, channel, type, group and mapped / unmapped / tagged; sort by last seen, number or group. Kept across restarts (up to 500 rows).
- **Seen list groups**: name and colour groups (e.g. Drums blue, FCB1010 amber), with auto-group rules by device, channel, type or note range; tick rows and **Set group** to override. Tagged drum pads get their own sub-group (Kick, Snare…). Each group can be hidden or cleared. The group colour shows on the Drum page's notes heard and in the MIDI monitor. Groups, rules and tags are saved in the show (`midi_seen.yaml`). The Drum Kit's unmapped notes now come from this list. Claude: `list_midi_seen`, `tag_midi_seen`, `clear_midi_seen`, `save_midi_group`, `delete_midi_group`.
- **PAR chase** (slow / normal / fast) and **PAR bump** (normal / fast) Colour FX: an old-school tungsten PAR rig. Whole fixtures only (a pixel bar is one colour), on the beat, with lamp fades on. PAR chase steps each light through the palette (together, left / right alternate, odd / even or round the rig); PAR bump slams a group (left, right, centre, back) on in a palette colour each beat and lets it decay. The Autopilot prefers the PAR palettes for them.

#### Changed
- Show file format 12: a palette's `low` / `mid` / `high` tags move into its `moods` (a palette with none gets all three); other tags stay.

#### Fixed
- **Curves no longer go back to Linear.** On Fixtures › Rig (Intensity curves) and in the fixture type editor, the output curve, light curve and minimum on only changed the page until **Save rig** / **Save type** was pressed, so leaving the page lost them. They now save as soon as you pick them (backed up like every save), are applied to the output at once, and the page always shows what's saved. A curve picked for another rig than the running one is saved to that rig.
- Two quick edits to the same show file (e.g. a curve and Save type together) can no longer undo each other.
- **Skip and Back on every step-by-step flow.**
  - **Match** (light curve): a **Skip** button leaves a step out (a light you can't judge at that level); the curve is fitted from the other steps. Claude: `match_set(skip=True)`.
  - **Rig not responding**: **Skip this step** moves on without counting it as a fail; **Back** undoes the last answer.
  - **Cycle break methods**: **Skip** goes to the next method now; **Back** shows the previous one again.
  - **Calibrate heads**: **Back** and **Skip this step** on every step.
  - **Heads focus walk**: **Back** to the previous head.
  - **Drum Kit learn**: **Cancel** an armed learn.
- Claude: `set_drum` works again (it was refused); new `set_drum_exclude` sets the lights left out of DRUM mode. `save_autopilot_settings` names an unknown setting and says how to leave palettes out, and accepts `excluded_palettes: [..]` (stored as priority 0; each palette must exist).
- A palette with a black slot (`#000000`) no longer leaves the kick light black: it takes the first colour that isn't black. Black slots still play as colour off.

### v11: DRUM mode

#### Added
- **Drum page** (Perform › Drum): DRUM on / off, **Flash time**, **Fade tail**, lights **Left out of DRUM**, **Test hits** (a button per drum pad plus All drum lights, at a chosen velocity, sent through the real MIDI route so you can check DRUM without the kit; they never change the tempo), the drum notes heard, and the **Drum Kit** (moved from the MIDI page).

#### Changed
- **Drum flash moved from MASTER off to the new DRUM button.** The blue **DRUM** button sits beside MASTER: with DRUM on, the drum lights are dark and each mapped drum hit flashes them onto the playing look (its colours, never a colour of its own); with DRUM off, drum hits do nothing. **MASTER off is now a blackout**: everything is dark but the kick light, and drum hits don't flash. If you used MASTER off for drum flash, use DRUM.
- Under DRUM the **kick light** is flashed like any other light (in the scene's colour); with MASTER off it stays on as before.
- MIDI / OSC actions `drum_on`, `drum_off`, `drum_toggle` (learnable); Claude `set_drum`; console `drum on|off`. The stage view outlines the drum lights in blue while DRUM is on. DRUM is off at every start; Resume brings it back with MASTER.
- Rig `drum:` settings: `flash_ms` (default 120 ms, every pad: per-pad flash times in the MIDI map and drum kit are dropped when a show is opened), `tail` / `tail_ms` (fade to black instead of cutting), `exclude` (lights left out of DRUM mode, e.g. the moving heads: they keep playing the Autopilot and ignore hits).

#### Fixed
- **A quick tap on an Override button is handled in order.** Press and let-go could reach the app the wrong way round on a busy laptop, so a MIDI button sent its off message first, or a held light stayed on. Each button now sends one at a time.
- **Rig changes made in quick succession all take effect.** Two saves close together (for example Flash time then Fade tail on the Drum page) could leave the second one written to the show but not used until the next edit.
- **Colour FX no longer freeze on one colour with no drums.** The Autopilot used to add a Drum FX to most looks; **Velocity colour** held its first colour at full on every light when no drum was hit, so the Colour FX underneath looked stuck ("all lights the same colour", seen on Rainbow). The Autopilot no longer has a Drum FX layer.

#### Removed
- **Drum FX bank** from the Autopilot page, picking, Re-roll / More like this, presets, the generator, the Review page and the `autopilot_fx` action (MIDI, API, Claude). Kick pump, Snare hit, Tom roll, Cymbal shimmer, Fill build and Velocity colour are still effects for scenes you build by hand. Saved drum picks, drum FX settings, ratings and `autopilot_fx` drum mappings are dropped when a show is opened (the log says what). Mood and look changes from drum fills and energy work as before.
- Show file format 11.

### v10: intensity curves, layout look, Sound bars, v8 / v9 fixes

#### Added
- **The simulator shows real light.** It used to paint the DMX value straight to the screen, so 50 % looked like about 22 % light. Now it works out the light (DMX → the fixture's light curve → light → screen), so fades and dim passages look about as bright as on the rig. Lit lights get a soft **glow**, the stage is a near-black **Dark room** (default on), and the Live page has **Display gain** (±1 stop) and **Glow** sliders, kept on each screen, never in the rig.
- **Intensity curves** (Fixtures > Rig > Intensity curves): per fixture type an **Output curve** (what the software sends: Linear, Square law, Log, S-curve or custom), with an override for this rig, and a **Light curve** (what the fixture does with DMX, for the simulator and Darkness). Linear is the default and sends exactly what v9 sent. Square law makes a fade on an LED look even top to bottom. A colour fade keeps its hue. 16-bit colour or dimmer channels are used where the fixture has them, and an 8-bit fixture with a curve is warned. **Minimum on**: a level below it is sent as 0, so a fade ends at true black, no flicker.
- **Match**: fit a fixture type's light curve so the screen matches the real light. One fixture lights at 10 / 25 / 50 / 75 %; move a slider until the swatch matches it; Save. **Undo** puts back the previous curve.
- **Fade test**: a 0 → 100 → 0 % ramp or 10 / 25 / 50 / 75 / 100 % steps on a light or a whole fixture type, with each light's simulated swatch and the curves with the point moving along them.
- **Layout size and shape**: each light can be drawn 0.5–3× and as a square or a circle (Layout page > Look, or drag the handle on the selection; several at once). Fixture types have a default. Bars scale as a whole and each segment takes the shape. The Stage view and simulator draw it the same way, and the glow follows it.
- **Sound bars** Colour FX: a jumping graphic-EQ meter. Each pixel bar is a band (left = low), lit from its own bottom. Drum hits jump the bands: kick on the left, snare and toms in the middle, hats and cymbals on the right. Levels fall back a cell at a time, with optional peak hold. With no drums it moves with the tempo, or free-running. Colours come from the palette, across the bands or up each bar.
- **Override page MIDI**: a MIDI button type, and a MIDI part on every button and fader. Note, CC or Program change to a MIDI out port and channel; several messages per button, sent in order. A fader sends a scaled CC. **Test** sends it. An unplugged port warns, and the lighting still works. Sent messages show in Monitor > MIDI out.
- **Between songs builder**: the generated gap, walk-on and walk-off looks are built from the FX tiles: Colour FX, palette, Move FX (or park on the kit), speed, fade, Static / Moving, with **Preview**.
- **Calibration**: **Above mark** (e.g. `M1-up` at 3.2 m over M1) and **On back wall** marks, drawn with their heights and a small side view.
- Claude: `list_curves`, `set_curve`, `set_min_on`, `fade_test`, `match_start`, `match_set`, `match_save`, `set_fixture_look`.

#### Changed
- **Autopilot Darkness is in perceived brightness**: 50 % looks half as bright, 25 % about ¾, 75 % about ¼ (square law; exponent in the advanced settings). Saved darkness values are converted on load, so existing shows look as they did.
- **Autopilot changes no longer restart the FX.** A palette, move, darkness or Feel change keeps the Colour FX running on its own clock; a new palette blends its colours in. Only a new Colour FX crossfades, for at most 2 s or 1 bar, or cuts on the beat. Now playing shows when a crossfade runs.
- **Editing an FX (settings, priority, palette settings, layer timing), or any rig edit, leaves the Autopilot on** and the look playing; only a real hand pick turns it off.
- **Stack**: each pixel bar stacks along its own pixels from its own bottom, whichever way it's mounted; other lights stack in layout columns. Drops are in beats and follow the tempo and the speed fader; bars run out of step.
- **Ripple**: rings start on a light, spread as true circles to the farthest light, light every light they pass at full, and fade only at the end. **Radial**: clear rings of palette colour on black, two at a time, travelling out (or in).
- **Directional sweep**: a new **Cycle** direction (L→R, R→L, down, up by default; tick which; in turn or random, never the same twice in a row), each sweep a new palette colour wiping over the last.
- **Kick light** no longer goes white or black at random: through the FX's dark steps it holds its last colour; white sparkles never land on it.
- **Fire** looks like flames on any palette: a heat flicker that climbs the bars, no grey blends between different hues.
- The speed fader now changes the speed of every timed Colour FX.
- **Exclusion zone editor** reworked (Heads pads and room zones): Select / Add rectangle / Add circle tools (a missed click never makes a zone), big handles, typed values, rectangle ↔ circle, arrow keys, auto-save with Undo / Redo, a zone list per head with scope (this head / its type / all heads) and Copy to….
- **Calibration**: typing in the marks table moves the mark on the drawing as you type; duplicate names block Save. In the Aim step, clicking a cell sends every head aimed at that mark to it, lit; heads not aimed at it (or that skipped it) are dark.
- **Scene tiles**: the whole name on up to two lines, a detail line under it, and Play and Preview 10 s always visible, on a laptop or a phone. The playing tile is highlighted and Preview counts down.
- Show file format 10.

### v9 Part F: views

#### Added
- The stage views show the stage in metres once heads are calibrated: the outline, room zones, stage points, where each head is, and its beam to the floor. On **Layout**, drag a stage point (the heads follow; saved on release) or a room zone by its edge. On **Live**, **Stage** shows or hides it and **Follow** turns a drag on the stage into the Follow target.
- **Heads**: a hung head's pad is upside down, so dragging up works the same on every head; a small top / side view per calibrated head.
- MIDI / OSC actions `follow_x` and `follow_y`: move the Follow target across and back with a fader or pedal.

### v9 Part E: room zones and safe park

#### Added
- **Room zones** (safety rule 8): boxes in the room in metres that no calibrated head's beam passes through, such as the audience at eye height, a mirror or the bar. A head heading into one goes round it, never faster than the zone speed and never flipping across, and waits at the edge while its target is inside. **Colour off** zones turn the head dark instead. Calibrate heads > **Room zones**: a table, an **audience box** preset, and the zones drawn on the stage picture.
- **Safe park**: on BLACKOUT, calibrated heads point at the floor just in front of them, never through a room zone (off unless turned on).
- Claude: `save_room_zone`, `delete_room_zone`, `list_room_zones`.

### v9 Part D: Move FX in stage space

#### Added
- Move FX **Space** setting (FX settings panel): **auto** (stage on calibrated heads), **head** (pan / tilt, as before) or **stage**: circles, figure 8s, sweeps, fans, spirals, shapes, Pendulum, Tilt nod, Sky scan, Crossfire and the rest are drawn in metres in the room, the same on every head whatever its mount. **Plane** (floor / back wall / a height), **size** in metres, **centre point**, and **floor speed** (constant speed on the plane).
- **Follow** Move FX: the heads travel together along the stage points, or track a live target from Claude (`follow`). Needs a calibrated head.

#### Changed
- On a calibrated rig the Move FX use stage space unless set to **head**. A rig without a calibration plays exactly as before.

### v9 Part C: stage points and aiming

#### Added
- **Stage points**: a head point can be a spot on the stage in metres (`at: [x, y, z]`). Every calibrated head works out how to hit it, so it's saved once for all heads and stays right after a re-calibration. Scenes, Move FX, Position and Point tour use it like any point. Heads that aren't calibrated keep their own pan / tilt for the point.
- Calibrate heads > **Stage points**: **Convert** turns a point aimed head by head into a stage point (shows how far apart the beams were); **New stage point from a head's beam** saves where a head's spot lands (on the floor, or at a height such as a singer's face).
- A manual **Mount** (Floor / Hung / Side-mounted) for heads that aren't calibrated, in the wizard's Solve step.
- Claude: `aim` points calibrated heads (a light, a group or all) at a spot in metres; `convert_point`, `point_from_beam`; `save_point` takes `at`.

#### Changed
- On the Heads page, a crosshair for a head that aims from a stage point is green and can be tapped (the head goes there) but not dragged: move the stage point, or re-calibrate.

### v9 Part B: calibration wizard

#### Added
- **Calibrate heads** on the Heads page: give the stage size, put down tape marks (or use the standard 2 m square), aim each moving head at each mark with its own pad (Fine, arrow keys), then **Solve** to see where each head is, how it's mounted (upright, hung, side-mounted) and how far its beams miss the marks in cm. A badly aimed mark is shown in red with **re-aim** (5 or more marks). **Check** sends every head to one mark; **Save** keeps it in the rig (the old one stays in the backups). Leaving part-way keeps the marks and aims.
- **Quick re-cal**: same rig, new room: aim each head at 2 marks and the app works out how far the rig moved and turned.
- While aiming, only the head being aimed is lit (white, gobo open; MASTER still owns on / off, haze untouched). Off under gig lock and while a show or the Autopilot runs.
- Claude: `calibration_status`, `calibration_start`, `calibration_aim`, `calibration_solve`, `calibration_save`, `calibration_quick`.
- Manual: [Calibrating moving heads](docs/manual/calibration.md).

### v9 Part A: stage geometry and calibration data

#### Added
- Groundwork for **moving-head calibration** (the wizard comes in v9 Part B): rig files can hold where each moving head is in the room (`calibration:`), **room zones** no beam may pass through (`room_zones:`), a manual **mount** per head (Floor / Hung / Side-L / Side-R) and **stage points** in metres (`at: [x, y, z]` on a point). Nothing uses them at output yet; a rig without them works exactly as before.

#### Changed
- Show file **format 9**. Nothing is rewritten when a show opens (the new settings are all optional); an older 0.05 DMX Suite refuses a format 9 file instead of ignoring its room zones.

### v8 Part E: Flash FX Hit / Hold

#### Changed
- **Flash FX in two rows**: **Hit** (colour hit, flash and decay, and the new **blinder hit**) plays through once from a press, whatever the button does; **Hold** (blinder, strobe, blackout, freeze) runs while held and stops on release. Each tile is marked. MIDI pads and pedals follow the type.

### v8 Part D: new Colour FX

#### Added
- **Nineteen Colour FX tiles**: Rain, Stack, Random fill, Random fill (mixed), Directional sweep (fill-style), Random flash (mixed), Bounce (mixed), Wave (mixed), Ripple, Sparkle dark, Glitter, Aurora / ocean, Candle, Theatre chase, Alternate, Collide (vertical / horizontal), Collide blend (vertical / horizontal). All on the palette; Darkness puts moving black into them.
- Rain, Stack and Collide run over the whole rig by where each light and pixel is on the Layout grid (top of the grid = top).

#### Fixed
- When every look is refused (a locked layer whose combination breaks the new mood's rules), the Autopilot still changes something instead of playing the same look again.

### v8 Part C: palette and Darkness

#### Changed
- **Every Autopilot Colour FX takes the palette**: Rainbow goes round the palette's colours, Lightning flashes a palette colour each burst, Fire flickers between the palette's colours (darkest to brightest), Police swaps the palette's first two. In the scene builder they keep their own colours unless given `colours`.
- **Darkness moves with the effect**: Wave, Comet, Bounce, Fill, Sparkle, Twinkle, Pulse, Fire, Lightning, Police and Plasma put black into the effect itself (black background, each pulse a palette colour or black) instead of the same lights or bar segments staying off for the whole look.
- **Twinkle** is a starfield: palette-coloured points fading in and out on black.

### v8 Part B: Heads page and Move FX

#### Added
- **Heads page**: pads at least twice the size. **Pan / Tilt limit sliders** under each pad: drag or click an arrow and the head goes to that limit; arrow keys nudge. **Saved points as crosshairs** on each pad: tap to send the head there, drag (or arrow keys) to move and save the point, with Undo; red when outside the limits or in a zone. Read-only under gig lock.
- **Ten Move FX**: Fly-out, Converge / split, Beat stabs, Pendulum, Spiral, Square / triangle / star, Lissajous search, Tilt nod, Sky scan, Contrast.
- **Position** and **Point tour** on your saved points, for any number of heads (together, offset, mirrored, per head; hold, travel, dark while travelling, stagger), set up in the FX settings panel with point pickers.
- Head points can have an entry for every head (`*`).
- Claude: `set_head_limits`.

#### Changed
- Head limits are set on the Heads page only; the Fixtures page's number fields are gone (same `head_limits` data).
- Mirror sweep and Crossfire split the heads at the stage centreline (by their own middle when they're all on one side).

### v8 Part A: FX settings and stage centrelines

#### Added
- **FX settings panel** on the Autopilot page: hold (or right-click) a Move, Colour, Drum or Palette tile. Darkness **Follow / Exempt / Reduced**, the effect's own settings, moods, **priority 0-5**, min / max time on screen, **Preview 10 s**, **Reset to defaults**. Read-only under gig lock.
- **Priority** as pick weight: a 5 comes up about five times as often as a 1 (default 3; 0 = excluded). A **badge** on each tile shows it; tap the badge to step 1 → 5 → 1 without playing the tile. A dot marks tiles with changed settings.
- **Variants**: **Duplicate** a type into its own tile with its own settings (e.g. a slow wide Fan and a fast tight Fan). The autopilot picks it as its own type but never straight after its original. Variants can be renamed and deleted.
- **Stage centrelines** on the Layout page: drag the dashed lines or type X / Y; **Reset to middle**. Centre-out effects, Radial, Split's sides and the autopilot's left / right looks use them instead of the middle of each layer's lights. **Centrelines** toggle on the Live page.
- Claude: `get_fx`, `save_fx`, `set_fx_priority`, `duplicate_fx`, `delete_fx`; `get_layout` / `set_layout` carry `centre`.

#### Changed
- Holding a tile opens its settings instead of excluding it; **Exclude…** mode still excludes with a tap, and putting a type back restores its priority.
- **Directional sweep** is now **Directional wave** (same look). A new fill-style Directional sweep comes in v8 Part D.
- **Chase hit** and **Rig split hit** are removed from the Flash FX. Pads and pedals that used them fire **Colour hit**; the log says which.
- **Radial** on the full rig runs from the rig's centre (it used the middle of the colour lights). Every other built-in look is unchanged.
- Show file **format 8**: `auto: exclude_fx / exclude_palettes` become priority 0 under `autopilot: fx / palette_settings`; `sweep` / `sweep_dark` become `dir_wave` / `dir_wave_dark` in rigs, presets, ratings and MIDI maps. Older shows upgrade once when opened, with a backup.

### v7 Part E: files and start-up

#### Added
- **Save** beside Open / Save as / New, and **Ctrl+S** on any page (on Layout it saves the layout, then the file).
- **Saving** setting on the Files page (per laptop): **Auto-save** (every change written to the show file, as before; the default) or **Manual save** (changes wait for Save; **●** in the title; Save / Don't save / Cancel before opening another file, and a question on Quit).
- **Start-up** setting under Setup: **Autopilot on, LOW, MASTER on** (default; haze off, the Autopilot comes on once a DMX output is connected) or **Resume what was playing** (as before).

#### Changed
- The app opens the last show file used on this laptop. If it's missing (e.g. OneDrive hasn't synced it yet), it says so and opens the default show folder.

### v7 Part D: drum flash

#### Changed
- **A drum hit is a gate on the playing look.** With MASTER off, a hit opens only its lights for the hit and they show what the playing scene or look has on each of them at that moment (colour, chase, pixels, position, gobo, shutter). Nothing is added: no flash colour, no white. With MASTER on a hit does nothing visible to lit lights.
- Hit level runs from the pad's **softest hit %** (default 60 %) to full, so soft hits still flash clearly. Set per pad on the Drum Kit page (`min_level` in the kit or the MIDI map).
- Drum Kit page and MIDI learn: flash targets are a tick-box picker of lights and groups instead of a typed list.
- Show file format 7 removes the old flash `colour` (show / white) from MIDI maps and kits; a white one is noted in the log.

### v7 Part C: Heads

#### Added
- **Exclusion zones** on the Heads page: draw rectangles and circles / ellipses on a head's pad (several per head; move, resize, rename, delete), on one head or every head of that type, saved in the rig. A head that would point into one is held at its edge on the side it came from (no snapping across), slides round it no faster than the zone speed, and catches up when the way is clear; or, with **Colour off inside**, goes there dark. Part of rule 8 with the head limits.
- Pads show the zones (red hatch) and when a head is held at one. Head points and scene positions inside a zone are flagged.
- Claude: `list_head_zones`, `save_head_zone`, `delete_head_zone`.

### v7 Part B: Layout and Fixtures

#### Changed
- **Fixtures is the one place for universes, addresses and groups** (reverses the 28/11 "addresses on Layout"). Each light's row has Universe and Address fields with the channels it uses (e.g. 33-48); overlaps turn red and block saving as before. **Change → Layout** is gone.
- The **address map** (live values) and the **routing table** moved to a folded **Address map and routing** panel on Fixtures (it opens where you left it); **Print** for the patch sheet is there too.
- **Groups** on Fixtures is a tick-box picker of the existing groups with **+ New group**. A group left with no lights is flagged with whatever uses it, and saving is refused while scenes or MIDI maps still name it; an unused one goes when you save.
- **Layout**: the stage takes the width; beside it a narrow list of the lights (name, type, **Find**, **Test**). Universe tabs, the status strip, groups from a selection and the PNG patch sheet stay.
- Claude: `list_fixtures` gives each light's channel range.

### v7 Part A: Autopilot

Show file format 7: older shows upgrade once when opened, with a backup. The rig's autopilot `gap_s`, `count_in` and `talking` move into `between:`; a comment on one of those three lines doesn't move with it.

#### Added
- **Palette bank** on the Autopilot page, beside Move / Flash / Colour FX: a tile per palette with its colours and moods. Tap to play; **Exclude…** or a hold leaves it out of the autopilot's picks (red, saved per rig, works under gig lock). MIDI action `exclude_palette`; Claude `play_palette` and `exclude_palette`.
- **Layer timing**: a look's four layers (Move FX, Colour FX with the drum FX, Palette, Darkness) change **Together** (as before) or **Staggered**, each on its own clock (seconds, looks, or only on a new song / set, with a random spread) so the show is always moving without hard cuts. Each layer's countdown is on the page; tap one to **lock** it. MIDI action `autopilot_lock`.
- **Darkness Auto**: Min and Max markers on the Darkness slider; it moves between them on the Darkness layer, spending **Time at Max** of the time at Max, holding each marker at least one layer interval. Moving the slider or pedal goes back to Manual. Saved per rig and per LOW / MID / HIGH set. Claude `set_darkness`.
- **Between songs** settings on the page (Autopilot settings): on/off, no-activity time, minimum song length, song start (first hit or count-in only), count-in hits, fade in / out, inputs to ignore. The between-songs, walk-on and walk-off looks can be **any of your scenes**, played as made (no Darkness, no layer timing). A badge shows the time since the last hit.
- Tick-box picker for choosing lights, groups or inputs (used first for the inputs to ignore).
- Claude: `save_autopilot_settings` takes `timing`, `layers` and `between`.

#### Changed
- The **kick light** takes the look's colour under the Autopilot (the palette, or the colour FX running) instead of white. Still exempt from MASTER and Darkness.
- FX and palette tiles are 75 % of their old size (text stays at 12 px; phones and touch screens keep 44 px).
- **Lock palette** is replaced by the Palette layer's lock (the `palette_lock` action still works).
- A gap in the first 20 s of a song no longer ends it (Min song length).

### v6: Darkness, tempo from the drums, drum kit

#### Fixed
- Setup wizard: pressing **Next** straight after choosing an interface saved the one ticked before (on a computer with a serial port listed first, the port instead of the simulator).

#### Changed (addresses, text size, motion)
- Universes and addresses are changed in one place, the Layout page; Fixtures › Patch shows them with **Change**, which opens Layout with that light's address ready to type.
- No text under 12 px apart from numbers in dense grids (DMX channels, the address map); stage-view names are larger.
- **Motion** (Setup › Appearance, per screen) and the device's "reduce motion" setting stop beat pulses, activity glows and fades.

#### Changed (phones and live use)
- Phones and touch tablets always get finger-sized controls (44 px; MASTER and BLACKOUT 52 px), whatever the laptop's button size.
- Phone status strip: one chip (**All OK** or how many need attention) that opens every device; what's playing shows under MASTER.
- Live: **Hide stage / Show stage** folds the stage view so shows, scenes and the setlist start at the top (folded by default on a phone, remembered per screen).
- Override with no panels: a short explanation and **Make a panel**, instead of an empty dropdown.

#### Changed (UI polish, 28/11/2026 review)
- The header shows what's playing in one short line (show / set · step · song); the tempo stays in its own box, and the full line is on hover.
- Monitor DMX grid: each value sits under its channel number and cells never get too narrow to read (fewer per row in a narrow pane).
- MIDI page: what an input does reads as words ("Flash · bars · 120 ms · colour show"), not code.
- Layout: arrange fields fit "auto" and three-digit values; fixture types show in full on hover.
- Red text (delete, ban, ✕, warnings) meets 4.5:1 contrast in the Neutral theme.
- Autopilot: "Auto mood" matches LOW / MID / HIGH; the energy meter is labelled and marked in thirds.
- Tempo pane says what to do when there's no tempo yet.
- Every field has a name screen readers announce; checkboxes are 20 px.

#### Added (Part A: Darkness)
- **Darkness** on the Autopilot page: puts black into the Autopilot's effects (narrower bands, black palette slots, gaps between colours, a regular black pattern on still colours), never a dimmer. The kick light is exempt; hand-made scenes, shows and Override are untouched; heads keep moving dark; with MASTER off a drum hit only flashes what's lit. Eases in over the look's fade. **Store for set** keeps a value per LOW / MID / HIGH.
- `lit:` (0-100 %) on scene layers, whole scenes and step-scene lights (step editor: Colour › Lit %).
- MIDI: the `darkness` role on a CC input (`range: [heel, toe]` %, calibration curve) and the `darkness` map action, so the FCB1010 expression pedal can ride it.
- Claude: `set_autopilot {darkness}`, `set_set_darkness`, darkness in `autopilot_status`, `preview_look` with a darkness to see a look at.

#### Added (Part B: tempo from the drums)
- Tempo source **Drums**: a beat clock (BPM, beat, bar, confidence) from every drum hit, weighted (kick, snare, hat, toms, cymbals; ghost notes ignored), seeded by a tap (FCB1010, a tap pad, the Tap button) or a count-in (4 even hits after 2 s quiet). Held steady: the median of 8 beats, moving only when the band is more than 3 % off for 4 beats (with a glide), a jump over 15 % only after 8 beats, phase nudged gently. Through fills, breakdowns and stops it freewheels at the last tempo. `kick` now means drums.
- Input Monitor **Tempo** pane: hits by drum with the beat grid, raw vs output BPM, confidence, where the seed came from, and every tracker setting live. Sources: Drums, Tap only, MIDI clock, Off.
- `step_beats` steps and beat-synced effects follow it; `step_s` scenes stay on timers. New input roles `hat` and `tap`.
- Claude: `tempo_status`, `tap_tempo`, `set_tempo_source`, `set_tempo_params`.

#### Added (Part C: Drum Kit)
- **Drum Kit** on the MIDI page: the drummer's kit defined once, so tempo, drum flash and trigger pads all read one map. Pieces (kick, snare, hi-hat, toms 1-4, crashes, ride, china / splash, extra pads, tap pad) with zones (head / rim / cross-stick, closed / pedal / open, bow / bell / edge). Per zone: notes (**Learn**: hit the pad), role, tempo weight, velocity floor, in tempo or not, drum flash target, and a drummer trigger (scene, preset or Flash FX). Hits light their row; notes heard that aren't in the kit are listed.
- Start from a General MIDI kit, add / rename / remove pieces, several named kits with one active, Export / Import as YAML.
- A show without a kit shows its drum inputs as `band_kit`; the first change saves it as a kit, moving the drum inputs and their flash mappings in (inputs.yaml and the MIDI map backed up first). Input ids stay the same, so nothing else changes.
- Claude: `list_kits`, `get_kit`, `set_kit_piece`, `set_active_kit`, `kit_learn_status`.

### v5: DMX output diagnostics

Brief and plan: `docs/v5-v6-brief.md`, `docs/v5-v6-plan.md`.

#### Added
- USB DMX (Open): per-output break method (`auto`, `d2xx`, `serial_break`, `baud_drop`) and timings (`break_us`, `mab_us`, `fps`, `channels: 512 | patched`). FTDI's D2XX driver is used when installed (no extra package). Break, MAB, fps, write time and jitter are measured on the laptop and shown beside the targets (amber when out of range) in the routing table, Monitor and Claude's `list_outputs` / `node_health`.
- Test patterns on the Monitor page: All full, Fixture chase, Find fixture, Channel ramp, Keep-alive, to a universe or one interface, bypassing scenes, autopilot, Override, grand master and MASTER (head limits still apply, haze and strobe stay off). Stop test, leaving the page or the timeout brings the show back. Claude: `run_test_pattern`, `stop_test_pattern`.
- Cycle break methods: All full while each break method runs for 5 s, the step shown large; **Lights responded** saves it to the output. Claude: `test_output_methods`.
- Interface checks at start, on plug / unplug and every minute: VCP or D2XX, FTDI latency timer, port held by another program (Daslight, QLC+, FreeStyler named), 250k 8N2, USB selective suspend, timing. Problems go to the status bar and alerts with the fix. Claude: `check_outputs`.
- **Rig not responding** wizard on the Monitor page (and from a red / amber DMX tile): interface checks, then the auto / sound-mode question and the likely causes in order, with tests, Pass / Fail, and a copyable summary written to the log. Claude: `fault_find`.

### v4.1: information buttons

#### Added
- ⓘ buttons by every section and tricky control (61 of them): tap for a few lines on what it is and what it does to the lights, and **More in the manual** for the right section. A tap elsewhere closes it and still reaches the button under it; Esc closes only the popover; shortcuts, MIDI and MASTER / BLACKOUT keep working with one open; works under gig lock.
- The user manual inside the app, offline (`/manual`): in a browser it opens in a new tab, in the desktop window in a side panel over the page, so Live never navigates away. Web links in it open in the system browser. The installer now includes it.

#### Changed
- The grey help paragraphs on most pages are now ⓘ popovers, so pages are shorter. Warnings stay where they are.

#### Added (Autopilot)
- **Exclude…** on the Autopilot page (or hold a type down): leave Move, Colour or Drum FX types out of the autopilot. They turn red and stay on the page to play by hand; the autopilot, Re-roll and More like this never pick them. Saved per rig (`auto: exclude_fx`); works under gig lock. The type running now is shown green.
- New types: **Directional sweep** (a band of colour crossing the rig, one direction per pass: left to right, right to left, top to bottom, bottom to top), **Sweep, dark between** (the same over black with the rig dark between passes) and **Random flash** (pulses through random bits of the rig, several at once, each with a fading tail). Also scene-builder effects: `dir_sweep`, `random_flash`.

#### Fixed
- Live, Autopilot and every other open screen (phones, a second window) update straight away when the layout or any show file changes, from any screen, from Claude, an undo or a restore; before, only the screen that saved saw it until a reload. Leaving the Layout page with unsaved changes now says so (they're kept).
- USB DMX (Open DMX / FTDI): the next frame's break no longer cuts off the end of the previous one when a new frame arrives early (drum hits): it waits for the frame's wire time (~22.6 ms). Steady rate ~37-38 fps.
- USB DMX (Open DMX / FTDI): RTS and DTR are kept low when the port opens and cleared again after it (Enttec's setup), and both buffers are purged. Some FTDI clones use RTS as the RS-485 transmit enable, so RTS raised on open is a possible cause of "connected, packets counting, rig dark"; to be confirmed on the real rig at the R9 hardware check.
- USB DMX (Open DMX / FTDI): frames are always 512 channels; a short write counts as an error, not a sent frame; the port is opened on the driver's own thread; the last error shows in the status bar and the log.

### v4: stage view, Layout / Patch, routing, Monitor, step editor

Scope and decisions: `docs/archive/V4-SCOPE.md`. Show file format 6 (old files upgrade once, with backups).

#### Added
- Layout / Patch page: full width, universe tabs, Stage and Addresses views (each light's channels and the value going out on every channel, from what the interface really sent), a fixture list with inline address / universe edits checked for clashes, the routing table and a status strip; Print and PNG patch sheet.
- Stage view: zooms to fit the rig (wheel zoom, pan, Fit); a pixel bar is one outlined object; names never overlap (nudged, short name, leader line; full id on hover); the haze machine is a corner indicator, not a square among the lights.
- Warnings for lights in the same place or touching (show check, status bar, alerts, the Layout page): spatial effects use where the lights are.
- ARRANGE panel: Align / Distribute / Shape / Rotate (step, angle, flip) / Pixels (shape, reverse order) as grouped icon buttons, disabled with the reason when they can't be used, shortcuts; Redo and Revert to saved.
- Universe routing: every output has `universe:`; one universe can go out several outputs; problems flagged both ways; outputs change live (no restart).
- Devices by what they report (product, serial number, VID:PID; MIDI port names), kept by serial number so a new COM port doesn't matter; your own names; missing and new device notices; **Use this instead** for a missing interface works under gig lock.
- Monitor page: DMX out (the frame an interface sent, per channel with names, flags for no frames / all zero), MIDI in (each event with the named input and what it did, filters, heat map, rates, Learn), MIDI out (log, test send).
- Step editor: step list, stage and programmer; set vs tracked per value; Record / Record over / as new step / Update step; Live or blind; play, loop a range, tap; undo / redo; YAML panel; problems pinned to their step.
- Single pixels of a bar in the scene editor (click, shift, ctrl, shift-drag, lasso, double-click, helpers), written as `bar_1:px1-4`, `bars:px1,8`, `bars:odd`; saved pixel groups.
- Haze settings per mode (pulse has its own level), live, saved per rig; Test; haze presets (and MIDI `haze_preset`).
- Show and scene buttons as aligned grids in a fixed order; a Starter / generated section.
- Button size setting: Compact (new default) or Comfortable; MASTER, BLACKOUT, haze boost, moods and pads stay big.
- Claude: get_layout, set_layout, save_layout_position, delete_fixture, list_outputs, set_output, list_devices, set_device, monitor_dmx, monitor_midi, add_step, update_step, move_step, delete_step, save_haze_settings; set_haze takes settings; preview_scene can hold a step; save_input takes device_info.

#### Changed
- **Ride** is now **Autopilot** (its controls are **Feel**); **Busk** is now **Override**. Old file keys, MIDI actions and API routes still work; files are written with the new ones (`feel:`, `override`, `autopilot_fx`, `feel_speed` ...). `panels.yaml` keeps its name.
- Driver ids say what the interface does: `usb_dmx_open`, `usb_dmx_pro`, `node` (`enttec_open`, `enttec_pro`, `node_serial` still load). The status bar no longer names a brand.
- Reloading the rig keeps the haze mode the band picked.

#### Fixed
- Renaming a group also renames it in step scenes' `set:` and in pixel selections.
- Haze machines no longer stretch where a spatial effect runs.
- `save_input` over Claude needs the device and keeps it (tested through the MCP layer); if Claude Desktop still drops it, reconnect it (Setup > Connect to Claude > Update) and restart Claude Desktop.

### UI tidy

#### Changed
- Scene builder: the lights in the picker are about twice the size and fill the box; the group buttons show how many lights each has, with **None** and **Invert**. On a phone the picker scrolls sideways rather than shrink the lights.
- Live and Ride: the lights fill the picture; scenes sit on their own line under the shows.
- The menu is grouped (Perform, Build, Rig, System). On a phone the bottom bar has Live, Ride, Busk, Scenes and Shows, and **More** opens the other pages (before, four pages couldn't be reached).
- Ride: smaller FX buttons with the colour bank four wide, so the page is about 15% shorter.
- MIDI: each named input fits on one line (long mappings are cut short; hover for the full text); the full mapping table is folded away.
- Setup: Devices and Nodes side by side; Addresses folded (its summary stays in the heading); Connect to Claude folds away once Claude is connected.
- Heads: each point on one line. Shows: short settings side by side. Review: the generator folds away.
- Phones: the top bar fits on one line and the status strip shows just the lights.

#### Fixed
- Alert banners: ✕ and Snooze work with a normal press. The banners were redrawn about ten times a second, so the button changed under your finger and the press was lost. The same goes for the buttons in the bell's list.
- Fixtures: the empty red bar under the patch no longer shows when nothing clashes.
- MIDI: the TD-25 buttons no longer run off the side of the card.

### Connect to Claude

#### Added
- Setup page: Connect to Claude, with a checklist for a new laptop, whether Claude Desktop and Claude Code are connected to this show, Connect / Update / Disconnect, and when Claude last checked in. The status strip's Claude light opens it.
- Claude Code is connected too (`~/.claude.json`), not only Claude Desktop.

#### Fixed
- Alert banners no longer cover the status strip.
- The setup wizard no longer redraws over the next step when the port scan answers late.
- The Scenes page ignores taps made while it's still loading.

### v3, release V3.5

#### Added
- Presets: save a Ride look, play it from the Ride page or a pedal, use it as a show step or setlist cue, or limit the autopilot to some presets for a song; six starter presets.
- Look review page: every look the rig can do, filtered by mood, bank or palette; thumbs up / down or ban; auto-advance; open a look from the decision log. The autopilot and generator favour liked looks and never use banned ones.
- Generator: scenes from a mood, style and palette; a show from a mood plan; a starter show for every song in a setlist (from its mood and BPM); plain YAML with a `generated:` note; same seed, same files.
- Lock and re-roll, "more like this", and save the current look as a scene, on the Ride page.
- Claude: generate scenes and shows, list and save presets.

### v3, release V3.4

#### Added
- Ride page: autopilot, mood, hold, previous/next look; Move FX, Flash FX and Colour FX banks with big touch targets; drum FX; palettes with a lock; ride faders for everything or per bank; haze controls alongside; layout strip; "Why did it do that?"; lights in the auto show; Learn any control from a pad or pedal.
- Autopilot: looks change on a timer per mood (low 60 s / mid 40 s / high 20 s, with variation), no repeats, contrast with the last look; energy from named input roles (MIDI only); mood follows the energy or a pedal; fill + crash changes early with a colour hit; build and breakdown; pauses while MASTER is off.
- Between songs: silence fades to a talking look, a count-in or first hit starts the show again; walk-on and walk-off looks from buttons or the setlist.
- Control priority (blackout > MASTER-off drum flash > Flash FX and busk > hold > autopilot / show) shown on the Ride page; `release_fade_s` fades back in when a higher level lets go.
- Decision log: every look change with its reason, on screen and per gig in app data.
- MIDI/OSC actions for all of it; Claude can read what the autopilot is doing and why, and tune its settings.

### v3, release V3.3

#### Added
- Auto classification: every light sorted into head, wash, pixel, strobe, effect or kick by what it can do; override or leave lights out per rig (`auto:`). Haze never joins.
- FX banks: Move FX (13), Colour FX (23), drum-reactive (6) and Flash FX (8), each with what it needs, how busy it is, its speed and moods. 18 new registry effects, also in the scene builder.
- Drum-reactive effects driven by named input roles (kick pump, snare hit, tom roll, cymbal shimmer, fill build, velocity colour).
- Flash FX from pads and pedals (`flash_fx`): blinder, colour hit, strobe, blackout, freeze, flash and decay, chase hit, rig split hit.
- Ride controls: speed, fade, fan, size, shift, global and per bank; layer `shift` (phase offset) on any effect.
- Look quality rules as data (`quality.yaml`): busy scores, one lead at a time, mood speeds, speed matching, contrast between looks, palette theory.
- Rig size scaling: only what the rig can do is offered.
- Claude: list the FX banks, preview a look with its quality notes, read and tune the quality rules.

### v3, release V3.2

#### Added
- Step scenes: steps programmed by hand with a step time and fade time each (or the scene's), tracking (a step only sets what changes), loop / once / bounce, next step on the timer, a pedal or a named input (e.g. every snare hit), beats with beat sync.
- Heads move dark (the 0.05 band default) or glide lit (the generic default), per scene or step; glides are 16-bit with the head's speed channel at fastest, and stay inside the head limits.
- Step scene editor in the scene builder: set the selected lights, capture what they show, add/duplicate/reorder steps, preview one step, play from a step; effects on top.
- Live step speed and fade faders (busk faders and MIDI `step_speed` / `step_fade`), and `step_next` / `step_back` actions.

### v3, release V3.1

#### Added
- Named inputs: define each pad, pedal, key or OSC control once (`inputs.yaml`), grouped into devices, with roles (kick, snare, tom, cymbal, count-in, activity), velocity range and calibrated velocity curve; MIDI maps name them. Learn an input from the gear; device profiles for the TD-25, SamplePad 4, FCB1010 and GM drums; save your own.
- Head points: named aim points per rig config with a description, tags and a rough stage place; store held heads to a point on the Heads page, fine mode, focus mode and a re-focus walk.
- Colour wheel: hue/saturation, brightness, hex and RGB, white/amber/UV for lights that have them, white temperature presets, recent and named swatches, pick from a light, what each light can make, live preview.
- Palettes page: palettes with tags (seven built in), generate from a colour by colour theory, preview on the rig, rename, duplicate, import and export; named colours renamed everywhere at once.
- Alerts: banners over the page (no layout jumps) with dismiss, snooze and minimise; a bell with the alerts list; mute a device for this rig; quiet mode; critical alerts can't be dismissed while they last; an alerts log.
- Claude: list and edit inputs and head points, read alerts; the guide explains inputs and points.

#### Changed
- Show file format 5: MIDI mappings become named inputs and palette positions become head points in each rig, once, with a backup. Everything looks and reacts exactly as before.
- MIDI learn makes (or reuses) a named input.
- Deleting a named colour that's in use says where it's used.

### v2, release R8

#### Added
- Node firmware 0.2: fallback looks for up to 4 universes, sent by the app whenever the node connects (each universe's static look); fallback, blackout and keep-alive reach every universe.
- Radio channel: move the node and its receivers from the Setup page or the rig file; receivers that missed it find the node again by themselves.
- Node status screen on the CoreS3 (mode, universe, frame rate, receivers, channel, firmware, warnings); identify and tap flash it.
- Replace a dead node or receiver with a spare from the Setup page.
- Warnings for old node firmware, the development pairing key, and a DMX output that didn't start.

#### Changed
- Naming a node or receiver waits for it to confirm, and says if it didn't.
- Requests to the node carry an id, so a late answer can't be taken for the wrong request.

#### Fixed
- Receivers on a two-universe rig no longer report about 50 % packet loss.
- Receivers on other universes no longer go dark 5 s after the laptop goes away; they run their fallback look.

### v2, release R7

#### Added
- Fixtures page: patch (add lights, auto-patch, overlaps marked, find, remove from every rig), fixture types (channel table, colour mixing, wheel and gobo slots, test each channel) and rig settings (profile, masters, lights in the rig, head limits, haze, tempo, outputs, inputs).
- Setup wizard on first run: DMX interface (spots the 0.05 node and Enttec interfaces), lights, rule profile, starter show, PIN.
- Starter shows made for any rig.
- Colour mixing for RGBW, RGBA, white-only, dimmer-only and colour-wheel lights; named colour wheel and gobo slots; zoom, focus, frost and prism; 16-bit dimmer, zoom and focus; inverted pan, tilt, zoom, focus and frost; a light can follow another sub-master than its kind's.
- Open Fixture Library: wheel slots, pixel bars and 16-bit channels on import; export a fixture type (`export-ofl`, Fixtures page).

#### Changed
- Fixture and rig changes, and switching rigs, apply live without a restart (except outputs, MIDI inputs and OSC).
- Show file format 4: existing fixture types get `colour_mix: off`, so shows look exactly the same.

### v2, release R6

#### Added
- `.dms` show files: the whole show in one file, saved on every change, double-click to open; open, save as, new, download, upload and recent files on the Files page; `pack` and `unpack` commands.
- PIN for phones and other computers, with a sign-in page; phone/LAN access turned on from the Setup page, with the address and a QR code; optional PIN on the laptop too.
- Undo and redo for every change since the app started (Files page, Ctrl+Z / Ctrl+Y); Claude can undo its own last change.
- Copy and paste a look between lights in the scene builder (Ctrl+C / Ctrl+V).
- Lost-connection box; screens stay awake while the app is showing.

#### Changed
- Claude has its own key and can no longer turn gig lock off or change settings; its edits respect gig lock even with the app closed.
- MIDI learn and removing a mapping are blocked by gig lock.
- Screens share one live feed and only get changes, with a heartbeat.
- `--lan` turns phone access on (needs a PIN) instead of printing a token link.

#### Fixed
- Faders stuck after a finger slid off them mid-drag.
- Two "off" swatches in the scene builder; the group tab now follows the layer being edited.

### v2, release R5

#### Added
- Show steps: repeat a scene a number of times, hold for seconds, beats or bars, and fade into the next step; sets play in order or at random, looped or once.
- Crossfades between steps, and optionally when picking a scene, show or look (`change_fade_s`); busk releases fade back to the show.
- Shows page: build shows, sets and steps on screen; setlist editor.
- Live page: the set's steps (tap to jump), repeat count and time left, typed BPM, speed fader.
- Beat sync: tempo from tap, the kick drum or MIDI clock; layers timed in beats; speed control; tempo and beat pulse in the top bar.
- Busk page: your own panels of colour, flash, solo, effect, go, fader and haze buttons over the running show, each mappable to MIDI or OSC; Release all; held lights marked on the layout.

#### Changed
- Changing tempo no longer makes effects jump.
- MIDI clock is no longer shown in the MIDI monitor.

### v2, release R4

#### Added
- Art-Net and sACN outputs, with a universe map; send to network nodes, visualisers or other software alongside USB.
- OSC input: map TouchOSC or desk faders and buttons in the MIDI map; OSC learn; OSC in the monitor and status bar.

#### Changed
- USB outputs write on their own thread: a slow or unplugged interface can't hold up the show.
- Show control, node health and the MIDI monitor are safe to use from several places at once (MIDI, OSC, web, Claude).

### v2, release R3

#### Added
- Scene builder (Scenes page): pick lights on the layout, add layers, choose colours, positions, gobos and effects from forms, see it live on the rig, save.
- 11 new effects: rainbow, sparkle, wave, strobe, circle, figure 8, and across the layout: linear wave, radial, gradient sweep, bars, noise.
- Effects can run across the layout as one picture (`mapping: spatial`) and take direction, angle, groups and waveform settings.
- Layers mix with the layers under them (`level`, `blend`); layers can be muted; scenes have a length.
- Claude's guide lists every effect and its settings.

#### Changed
- Effects are now a registry (`dmx_suite/effects/`); existing scenes look exactly the same.

### v2, release R2

#### Added
- Pages in a menu down the left (a bar along the bottom on phones); MASTER, blackout, gig lock and status stay along the top.
- Light layout: every light and pixel is a square with its live colour (Live page). The Layout page arranges them: select by tap, box, lasso or group; move, align, space out, make a row/ring/grid, rotate, lay out a bar's pixels; undo; save.
- Groups: make, change, rename (updates everything that uses the group) and delete from the Layout page.
- Themes: Neutral (default) and 0.05, picked on the Setup page.
- Tap a setlist song to jump to it; "Check for updates" on the Setup page.

#### Changed
- Show file format 3: layouts are in grid cells; existing stage plans convert automatically.
- All UI text is in one strings file (`i18n/en.json`).
- Faders and head pads send at most 25 updates a second.

### v2, release R1

#### Added
- Rule profiles: rules split into safety rules (always on) and profile rules (per rig file). Profiles "generic" (standard dimmer behaviour, scenes may set `intensity`, no drum flash) and "0.05 band" (v1 behaviour).
- Show file format versions (`version:`): older files upgrade automatically at start-up with a backup; files from a newer app are refused.
- Saving show files keeps comments and layout.
- If the show folder won't load at start-up, the last good version from the backups runs and the status bar says so.
- Log file and resume state in app data (`%LOCALAPPDATA%\0.05 DMX Suite`), not the OneDrive show folder.
- `dmx-suite update-check` and `/api/update`: says if a newer version has been released (check only).
- MIT licence, contributing guide, code of conduct, issue and pull request templates, user manual (`docs/manual/`), CI (tests on Windows and Linux, lint, type-check, firmware build).

#### Changed
- The output loop stays on a fixed 40 Hz grid; pedal sweeps and drum rolls no longer delay frames. A control change sends one frame, not two.
- Rendering errors never stop output: the engine falls back to the static look (or the last good frame) and shows the fault.
- Raw DMX values, times and levels in show files are checked when loaded; broken files are named in the error.
- MIDI map saves are validated and backed up like other edits.

## 0.1.0 (26/11/2026)

First version: phases 1-6 of `docs/SCOPE.md` (node link, engine, effects and scenes, auto shows, browser UI and Claude tools, second universe and SamplePad prep), Windows installer and desktop app.
