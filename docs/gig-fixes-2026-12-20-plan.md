# Gig fixes round 2 (20/12/2026) plan

Brief `docs/gig-fixes-2026-12-20.md`, evidence `docs/gig-fixes-2026-12-20-context.md`, approved haze design
`docs/design/haze-page-D.html`. Branch `fix/gig-2026-12-20` from main at d8e2395, one commit per item in the order
G5 → G6 → G10 → H → G7 → G8 → G9 → G11 → G12, each with its tests, a `CHANGELOG.md` entry, manual pages and
`docs/SCOPE.md` decisions. One PR to `main` ("Fixes #100", "Fixes #101"). Written 20/12/2026.

Rules for every item:
- Rules unchanged, nothing in `dmx_suite/rules.py` loosened. Rule 5: scenes, shows, the Autopilot, presets, the
  generator and Flash FX never write the haze or haze-fan channel; only the haze controller does (rule matrix in
  `tests/rulecheck.py` keeps checking both channels under both profiles).
- Every show-file write goes through the store (backup first). Settings saves refused under gig lock; performance
  controls (haze tiles, faders, presets, Less / More, Pulse now, Boost, Drum mode, Between songs, alert mute,
  release held heads) stay live under it.
- UI text in `web/static/i18n/en.json`. No show files in `shows/` touched, no firmware flashed.
- Gate per commit: `ruff check dmx_suite tests installer`, `mypy dmx_suite`, `pytest -q` (firmware isn't changed this
  round, so no `pio run`).
- No rig, Windows or gig PC here: the Windows mutex, process kill and window raise are behind small seams tested with
  fakes; the rig checks are at the end of the brief.

## G5 — single instance

**Cause (context):** two copies started 6 s apart. The only guard was "is the UI already answering on port 8505",
which the second copy checked before the first was serving, so both started engines and fought over COM3 / COM4.

**Fix:** new `dmx_suite/instance.py`.
1. `InstanceGuard`: on Windows a named mutex `Global\0.05DMXSuite` (ctypes `CreateMutexW`, `ERROR_ALREADY_EXISTS`);
   everywhere an engine lock file `engine.lock` in the app data folder (`%LOCALAPPDATA%\0.05 DMX Suite`) holding
   `{pid, exe, shows, port, started}`. A lock whose PID is gone (or isn't ours) is stale: cleared and logged.
2. Desktop start: guard first. Held by a live copy → wait (up to 20 s) for its UI, POST `/api/instance/second`
   `{shows}`; the running app raises its window (`front_hook`) and shows **DMX Suite is already open**; with a
   different show file it shows **Switch to <file>?** (Yes → the existing project open/restart; no switch without
   it). The second process exits without an engine, window or ports. `run` (console) takes the same guard.
3. Port held: an output whose open fails with access denied / busy looks up the holder (engine lock of another live
   copy, else the process list): alert **COM4 held by 0.05 DMX Suite.exe, PID 20664** with **Close the other copy**
   (confirm, then `instance.kill(pid)`; only a PID that is one of ours).
4. Output guard (`instance.port_kind_conflict`): an Open DMX / DMX Pro output can't use a port whose USB VID is
   0x303A (0.05 node) and a node output can't use an FTDI (0x0403) port; refused in `set_output` and skipped (with a
   problem line) at start-up.
5. Start-up log: `start-up: PID n, show <file>, instance lock <taken | stale lock from PID n cleared>`.
Tests: double start → second gets one window / no engine / no ports (fake webview + guard); stale lock cleared;
mutex seam; Open DMX on MAIN's port refused and vice versa; held-port alert names the holder; kill refuses a PID
that isn't ours; switch prompt only switches on yes.

## G6 — MCP and the app on the same show

**Cause:** `DmxTools` reads and writes `--shows` (GIG.dms) directly for many tools even when the app is running on
another file (shows.dms); only tools that call the API reached the live engine.
1. `DmxTools.refresh()` asks the running app (`GET /api/instance`) for its show (the `.dms` path or folder). If it
   differs from `--shows`, the tools re-point at the app's show (re-open the project / store), log
   `mcp: following the app's show <app> (started with <arg>)`, and `get_status` (new MCP tool) reports `app_show`,
   `mcp_show`, `followed`.
2. The MCP never starts an engine or opens ports (it has none; asserted by a test that no driver / serial module is
   opened).
3. With no app running the MCP edits the file; every save answer ends `(live)` or `(file only)`.
4. Real show path: documented in the manual; app shortcut / last-opened is set from the running app's file (the
   existing `settings.last_file`). Retiring `0.05 shows.dms` is a rig task (left open).
Tests: app on A, MCP started on B → MCP follows A, saves land live and say `(live)`; no app → `(file only)`, no ports
opened; `get_status` shows both paths.

## G10 — copied pose works like the 3D view (#100, #101)

**Cause:** a pose stores its own position. The DMX solve aims from the pose's `pos`, the 3D view draws an uncalibrated
head from `place3d`, `set_place3d` doesn't move a calibrated head, and Copy to pair took the partner position from
`approx_pose` (lens offset) while the source kept its solved `pos`.
1. Pose = axis geometry only (rotation, tilt zero, pan range / direction, tilt range). The beam origin is always
   worked out from the head's place3d `at` and the pose's yoke axis (`place3d.beam_origin`, the same lens offset the
   3D view's `placeHead` uses). `Rig.pose()` returns the pose at that origin, so the solver, Test, points, Move FX
   and the 3D view (`placements` → `calib`) all use one pose.
2. Copy to pair copies axis geometry only: same = as-is; mirrored = about the head's own vertical axis (pan reversed,
   facing mirrored), never about the stage centreline. No position, no extra body offset.
3. One solver: the 3D beam is drawn from the DMX actually sent through that one pose.
4. Check: for every calibrated head and placed point, the beam back-solved from the DMX the solver sends is compared
   with the 3D beam; > 1° is flagged in `calibration_status` (`pose_check`) and `get_view3d` (`aim_mismatch`).
5. Migration (show file format 24): a calibrated head with no saved place3d gets one from its old `pos` (minus the
   lens offset, so nothing moves); every calibration entry drops `pos`. Backed up first, listed at start-up.
6. `set_place3d` on a calibrated head now moves where it aims from (follows from 1).
7. #100: nothing writes a point's `at` unless given: `put_point` without x / y / z keeps the old place; the points
   migration never invents one. On load, points sharing one place warn and offer **Restore places from backup <id>**
   (the newest backup where they were distinct; `restore_point_places` MCP / API, backed up).
Tests: copy mh_b → mh_a ("same") then aim drum_kit → both beams converge on the kit; save / reload → identical DMX;
pre-v26 and 19/12 files keep every point's `at`; migration keeps every head's beam origin; set_place3d moves the aim;
check flags a > 1° mismatch.

## H — held heads release

1. MCP `release_positions {heads: [] = all}` (and API).
2. Auto-release: a hold with no new aim for `hold_release_s` (rig autopilot setting, default 60, 0 = never) lets go;
   not while a calibration / Axis set / Beam match session is open.
3. Autopilot start and Next look release every hold.
4. `test_point` / `aim` with the Autopilot running hold only those heads (no longer refused); still refused under gig
   lock and while a show runs.
5. **Held** badge per head on Live and in the 3D window, tap to release; `now_playing` and `autopilot_status` list
   `held_heads`.
Tests: aim mh_a with Autopilot on → only mh_a held; 60 s → released; Next look → released; Autopilot start releases.

## G7 — Drum mode and Between songs as separate toggles

**Cause of "no look change without drums":** `st.between` stayed true after Between songs was switched off (it was
set at an earlier gap), and `tick` returns early while between, so no timer ever fired, also after Next look.
1. **Drum mode** (`autopilot: drum_mode`, live toggle, MIDI action `drum_mode_toggle`, MCP `set_autopilot
   {drum_mode}`): new shows off; a show with drum inputs (kit or drum-role inputs) loads with it on.
   Off: layer timers on the clock at the manual mood, no tempo from drums (FX at their own speed), drum activity,
   energy, fills / crashes ignored. On: tempo, song start / stop, energy, fills, drum flash. Drum flash (rule 2) is
   unchanged and independent of Between songs.
2. **Between songs** its own toggle: Drum mode on = kit gap detection (with G2); off = manual: the pedal / button
   (`between_toggle`) holds the between look until pressed again or Next look.
3. `between_now` is false whenever Between songs is off (and `st.between` is cleared when it's switched off).
4. `every_s` timers fire with no input, also after Next look.
5. Timers snap to the next bar when a tempo is known (Drum mode on), on the clock otherwise.
Tests: Drum mode off, 120 s no MIDI → every layer changed; stray pad hits change nothing; manual Between songs holds
and releases; between off → `between_now` false; bar snap.

## G8 — fill + crash cooldown (Drum mode)

1. Cooldown 4 bars (tempo known), else 8 s.
2. Fill = tom + snare hits only, at > 1.5 × the groove's own tom + snare rate, with ≥ 2 tom hits in the window.
3. Crash = crash-role inputs only (`cymbal` role and a crash name / zone; ride / hats never).
4. Shares the groove baseline with G9 (`groove.py`).
5. Suppressed-trigger counter on the Autopilot page and `autopilot_status`.
Tests: 19/12 groove replay → 0 triggers; tom fill + crash → 1; second fill inside the cooldown → 0, counted.

## G9 — energy (Drum mode)

1. Song energy (relative): weighted hits × velocity vs the groove baseline; 1.0 = 1.5 × baseline. Drives builds /
   breakdowns.
2. Mood energy (absolute): weighted rate × velocity. Drives LOW / MID / HIGH.
3. Baseline: the first 8 bars of each song, then a slow drift (~60 s). Before it's learned: 14 hits/s = 1.0.
4. Weights as the tempo tracker (kick 1, snare 1, hat 0.5, tom 0.6, cymbal 0.4); velocity scales each hit.
5. Autopilot page meter: both energies, hits/s, baseline.
Tests: 19/12 groove → song energy ~0.5–0.6; build rises; breakdown < 0.3; quiet song LOW, loud song HIGH.

## G11 — alert sound

1. Alerts › Sound: Off / Critical only / All (default Critical only), MIDI action `alert_mute_toggle`, MCP
   `set_alert_sound`.
2. Critical = no DMX out, MAIN lost, any node offline > 30 s. Gig lock beeps only on these.
3. Flap debounce: back within 10 s → no beep; 3 flaps in 5 min → one silent **unstable** alert until steady 5 min.
4. Weak signal, haze duty: badge only. Open DMX low fps: badge; beep only under 50 % for 10 s.
5. Unknown / unnamed devices: prompt once to name or ignore; ignored never alert.
6. MCP per-device mute (`mute_alert {device, on}` sets `muted`).
The alert centre gets a `beep_at` (sound decision) separate from the banner; the page beeps on `beep_at`.
Tests: 359-flap replay of E8:F6:… → ≤ 1 beep; gig lock + weak signal → silent; settings and mute.

## G12 — haze page redesign (design D)

Layout, sizes and theme 005 colours from `docs/design/haze-page-D.html` (1280 px: 96 px faders, ~70 px timeline,
4 tiles min 150 px, 44 px preset buttons, 3 settings cards).
1. Full-height HAZE and FAN desk faders (`deskfader.js`); HAZE sets the level of the mode in use; FAN (2-ch only)
   sets the fan level with a dashed line at the machine minimum.
2. Timeline strip: next-pulse countdown, last 5 min of pulses and fan above idle (from a new pulse / fan history in
   `haze.py`), next pulse dashed, output % and fan % now.
3. Mode tiles Off / Manual / Auto pulse / Boost (press-and-hold), selected yellow with ON badge.
4. Preset row: presets, Less / More, Pulse now (save as / update / manage as now).
5. Settings cards: Auto pulse; Fan (2-ch only); Machine & safety with **More machine settings…**.
6. Header: machine · channels · address; Duty 10 min; On today.
7. Vary (`variation_pct`) and Follow mood (`mood_link`, `mood_every`) removed from the page, MCP and presets; show
   file format 25 upgrade sets them off / 0 (starter presets too).
8. Gig lock: tiles, faders, presets, Less / More, Pulse now and Boost stay live.
Tests: 1-ch hides the FAN fader / card, 2-ch shows both; FAN drives ch2 above the minimum; timeline matches the pulse
history; an old show with variation / mood link loads with both off; browser test of the page at 1280 px.

## Left open (needs the rig or a decision)
- Rig checks in the brief (G10 copy / aim / reload on mh pair and uking_mini pair; G6 merge into GIG.dms; TD-25
  thresholds; gig PC USB power).
- Windows-only paths (named mutex, raising the window, killing the other copy) are tested with fakes only.
