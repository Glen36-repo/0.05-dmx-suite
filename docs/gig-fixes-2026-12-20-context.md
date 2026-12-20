# Gig fixes round 2 — context and evidence (19/12/2026 gig, v0.24.0)

What was seen at the gig, behind each item in `docs/gig-fixes-2026-12-20.md`. The brief holds the decisions (Glen, 20/12); this file is the evidence.

## Gig 19/12 findings
- Ghost pads (no one playing, 5 min): **Tom 3** (note 43) bursts of ~15 hits in 0.5 s, vel 12–26; **Snare** (note 38) bursts of 5–6 hits, vel 15–41, with CC16, about 55 s apart. Snare bursts triggered 2 false song starts. The G2 ghost detector didn't flag them (bursts shorter than its 10 s window).
- Set on the night: Between songs ignore [tom_3], activity_floor 45.
- Haze: Z-350 repatched at address 1 as type antari_z350 (2 ch); Medium pulse settings; fan pulse mode, 60 %, 5 s run-on, idle 20 %.
- Tempo source drums; locked at 136.8 BPM from the groove, correct.
- ~16:46 "no DMX going out": two copies of 0.05 DMX Suite.exe running (see G5).

## G5. Two copies of the app ran at once
Two copies of `0.05 DMX Suite.exe` (PIDs 17760 and 20664, started 6 s apart at 16:06, same `--shows` file, both with a "0.05 shows.dms - DMX Suite" window). Each ran its own engine and they fought over the ports: COM3 (MAIN) and COM4 (Open DMX) both gave `PermissionError(13, Access is denied)`, banner "no DMX is going out", MAIN dropped off, and the Open DMX output ended up pointed at COM3. Closing one copy freed COM4 straight away; MAIN needed a replug. Settings changed in the closed copy were lost when the remaining copy reloaded its own file.

## G6. MCP and app on different show files
The MCP server (`dmx-suite.exe mcp`, launched by Claude) ran with `--shows "C:\Users\glenm\OneDrive\Music\0.05 DMX studio\0.05 GIG.dms"`; the app ran `"C:\Users\glenm\OneDrive - Project Lighting and Electrical Queensland\Music\0.05 DMX Suite\0.05 shows.dms"`. After the second copy was closed, save_fixture / save_haze_settings / tempo source landed in the GIG file only; the live app reverted to its own (haze 1 s / 61 s, fan fixed, smoke 1-ch, tempo tap). set_haze settings_yaml, set_tempo_source and save_autopilot_settings did reach the live engine.

## G7. Autopilot never changed look without drum hits
Acoustic set, no drums: Between songs off, mood LOW manual, layers on clock timers (move every_s 30, colour 45, palette 90, darkness 30), Autopilot restarted, tempo on tap at 136.8. After 90 s every layer's `next_s` was 0.0 (overdue), `next_change_s` 0.0, but no new look was picked (log stays at "autopilot on"). `between_now: true` even though `between.on: false`. Next look (pedal) picked a new LOW look, but the timers still didn't fire after it (no change 100 s later, every `next_s` 0.0).
Also: save_autopilot_settings with `yaml_text: {fx: {...}}` replaced the whole `fx` and `palette_settings` blocks. Check the G4 deep-merge covers `yaml_text` too.

## G8. Fill + crash re-triggered with no cooldown
~19:43: `fill_crash` fired 9 times in 1.5 s (new look every 0.12–0.3 s) during a normal groove at 137 BPM. The default `fill: {window_s: 1.2, hits: 5, crash_s: 1.0}` is met by ordinary playing (hats + kick + snare ≈ 6–7 hits / 1.2 s). Interim on the night: `fill: {window_s: 1.0, hits: 12, crash_s: 0.5}`.

## G9. Energy sat at max with normal playing
Energy 0.99–1.0 through an ordinary groove at 137 BPM (hi-hat at vel 127 constantly). Config `energy: {window_s: 4.0, full_rate: 6.0}`: straight-8ths hat alone at 137 BPM is ~4.6 hits/s, plus kick and snare ≈ 7–9 hits/s, so energy saturates on any groove and low / mid / high and breakdown logic has no headroom.

## G10. #100 and #101 still showing
- **#101:** the "mirrored or same" choice on Copy to pair is in, but mh_a only has a copy (status Approximate) and flipped after reloads. "Same" at 17:19 put it on the drums; by 19:52 it was pointing the same way as mh_b (parallel, not converging on the kit). Glen: with the 3D place set and axes copied from a fitting mounted the same way, the 3D view is right but the real head isn't.
- **#100:** drums, drum_kit, centre, audience_l, audience_r and ceiling all at [0, 2.55, 0.5] again (list_points warns).
- **Copy to pair position (~19:57):** (a) a calibrated head's pose keeps its own position, so set_place3d didn't move mh_a off x −2.09 (it had drifted from −1.3 on an earlier copy); clear_calibration mh_a was needed first. (b) After the clear, copy_pair mirrored mh_b onto mh_a at x −1.3, y 3.0 but z **1.125** instead of 1.4625 (0.3375 m lower = 0.75 × body height). A second copy after setting the place to z 1.8 still gave 1.125: the copy ignores the place's z. Result: pan mirrors mh_b exactly (0.799 at the drums) but mh_a's tilt ~0.04 low.
- Likely cause: the pose stores its own position; the DMX solve aims from it, the 3D view draws from `place3d`.

## H. Heads stayed held after test_point
test_point / aim hold the heads with no MCP release; Autopilot off/on doesn't clear it. The docs already name a `release_positions` tool.

## G11. Alert beep all night
Main source: the unnamed receiver E8:F6:0A:98:EF:94 flapping between weak / offline and OK, **359 episodes** by 21:13. Also Open DMX "under 80 % of 40 fps" (15 episodes) and the haze duty alert.

## G12. Haze page
Glen: with the 2-ch machine there's no second fader for the fan; wants the modes boxed up like the Autopilot (bigger, as there are few); Vary and Follow mood are over-complicated. Approved design: `docs/design/haze-page-D.html`.
