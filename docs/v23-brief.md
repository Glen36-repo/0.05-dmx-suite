# v23: Live fixes from 05/12 + Frontend Hardening

Repo: Glen36-repo/0.05-dmx-suite. Builds on `main` after v22.2 (c2af2e6).

Two parts:
- **Part A: the v22.1 live fixes** found on the rig 05/12/2026 (build 0.1.0+5753df14, Full rig, Autopilot HIGH, move layer locked to random_points). These change the engine, show data and firmware. Do Part A first.
- **Part B: frontend hardening** (live-gig safety, 10 Hz render hygiene, 3D memory, polish). Part B is frontend only.

Rule 8 unchanged (head limits and room zones always enforced at output). Rule 7 unchanged as a per-type option; the 0.05 rig drops its U'Kings (A2).

## Scope & Constraints
- Keep the plain ES-module frontend (no build step, no new dependencies).
- Part B makes no engine or rule changes: frontend files, frontend tests and `CHANGELOG.md` only.
- Branches: `v23-a-live-fixes` (Part A) and `v23-b-frontend-hardening` (Part B), both from `main`. One commit per item / batch.
- Gate after every commit: `ruff check dmx_suite tests installer` and `pytest -q` (including `tests/test_v13_js_syntax.py` and the Node tests under `tests/js/`).
- `CHANGELOG.md`: one line per item / batch under **v23**.
- Bump `dmx_suite/__version__` to `0.23.0` and tag `v0.23.0` when both parts are merged (see A4).

---

# Part A: v22.1 live fixes (05/12/2026)

## A1. Random positions (`random_points`) doesn't move the heads

**Symptom:** with Random positions as the Autopilot move, mh_a / mh_b pan / tilt never change. They hold whatever the previous Move FX left (engine frame: mh_a 128/89, mh_b 138/89 for minutes; after a pan_sweep preview they froze at 103/222 and 181/78). Heads stay lit (dimmer 255), so `dark_move_s` isn't blacking them out. There's just no move.

**Checked:**
- `size` param was 0.0 (its default). Set to 0.5 (max): no change.
- `space: head` (instead of auto / stage on calibrated heads): no change. Reverted.
- Preview of `pan_sweep` with the same feel moved both heads immediately, so engine, output and head limits are fine. The fault is in random_points.
- `get_fx random_points` reports `size_info: {kind: none}`, so it isn't on the v22 Move FX master size either (`movemaster.py` lists it in `NO_SIZE`).

**Fix:**
- Random positions picks a new random pan / tilt (or stage point when `space: stage`) per head every `period_s` (or `beats`), staggered by `spread`, glides / snaps with dark move per `dark_move_s`, all within head limits / room zones (rule 8).
- `size` default must not be 0 (a no-movement default is wrong). Follow the v22 Move master (metres, footprint around `centre_point`) with per-effect override, like the other Move FX; take it out of `NO_SIZE` so `size_info` reports it.
- `points` param: if given, jump between those stage points only (default = random positions, not "all points").
- Check whether it ever worked (git blame / tests) or regressed with v22 master size / v9 stage space.

**Tests:** random_points on calibrated and uncalibrated heads changes pan / tilt at least once per period; positions vary (not the same point twice in a row unless only one candidate); size 0 means no move only if explicitly set; respects limits / zones; a locked move layer still animates.

## A2. U'Kings removed from the 0.05 rig

**Was:** uking_l / uking_r parked at 128/128 through every Move FX: the `uking_mini` type has `colour_only: true` (rule 7) and the fixtures weren't in `movers`. On 05/12 09:37 they were hand-edited into movers in the live show `0.05 shows.dms` (backup `0.05 shows.dms.pre-uking-20261205_0937.bak`).

**Glen 05/12/2026 (21:48): the U'Kings are being removed from the rig.** So they are not becoming moving heads.

**Fix:**
- Remove `uking_l` / `uking_r` from the 0.05 band show in the repo (`shows/fixtures.yaml` fixtures list, the `ukings` group, and any scenes / palettes / layout / place3d / calibration / stage-point / MIDI-map / starter entries that name them). Old shows that still have them must load cleanly (a missing fixture referenced by a scene is skipped, not an error); add a test.
- Keep the `uking_mini` **type** in the fixture library for other users, still `colour_only: true` (its channel map is unverified, so don't offer it as a mover).
- **Rule 7 stays** as a per-type option (colour-only heads and speed-channel direction set per fixture type). Update the 0.05 wording in `docs/SCOPE.md`, `CLAUDE.md` (done in the brief PR) and `claude_tools.py` rule text: the 0.05 band no longer has colour-only heads; the example becomes "a type can be colour only". Rule 7 tests keep running on `uking_mini` or a test-only colour-only type, under both profiles.
- `save_fixture` MCP errored when editing these fixtures on 05/12, even without the colour_only key. Find out why and fix it (not U'King specific).
- Glen removes them from the live show in the app (Fixtures page), which also drops the hand-edited 09:37 change.

**Tests:** 0.05 starter show has no U'Kings and passes every rule test under both profiles; an old show with uking_l / uking_r and scenes naming them still loads and plays; `save_fixture` round-trips a fixture.

## A3. Whole rig flickers; DMX 1 / DMX 2 flap online ↔ offline

**Symptom (05/12, ~10:50):** every fixture flickers, in Autopilot **and** on the `all_full` test pattern (steady frame, strobes at default 0, bypasses the engine). Alerts: DMX 2 offline 5+ times in a few minutes, DMX 1 too.

**Glen 05/12:** only one receiver was connected at a time (he swapped DMX 1 and DMX 2 to test) and both flickered, so two transmitters on one line is ruled out. **The full chain worked steady on these receivers before**; the versions since were all MIDI work (v18–v22), and DMX hadn't been used since.

**Readings:**
- Laptop → MAIN (COM9): 45–46 fps, 0 errors, jitter 7.6 ms, frames not all zero. Engine frame and the frame sent on output 0 both sane (dimmers 255, strobes 0).
- DMX 1 / DMX 2: 0 % loss, RSSI −63 (−33 when DMX 1 was on USB), last data 5–21 ms old, **while marked offline**. DMX 2 uptime kept rising (212 → 310 s), so it isn't rebooting. DMX 1 on USB power still flapped and the rig still flickered, so it isn't power.
- Frames reach both receivers. App offline = 3 missed heartbeats (`node/health.py offline_after_s 3.5`, firmware `RECEIVER_ONLINE_MS 3500`), so heartbeats are being lost at the node, not the DMX.

**Repo check (main e0c5b9b, 05/12 09:43), diffed against firmware 0.2.2 (6f0151a, 30/11) and the app at 358e1c1 (01/12):**
- Node / link / output / protocol / firmware tests: 127 passed.
- Receiver firmware source (`src/receiver/main.cpp`, `include/dmx_out.h`, `radio.h`) identical to 0.2.2 apart from a comment; `proto.h` DMX_CHUNK layout / CHUNK_SIZE 171 unchanged; `platformio.ini` still `espressif32@6.9.0` (only the midi env added).
- Node `radio_frame` (3 × 171-byte chunks per frame, sent as each USB frame arrives) unchanged. Node changes: MIDI relay + MIDI_TO (×3 repeats), heartbeat queue with MIDI tail, screen redrawn per changed row every 500 ms.
- App DMX send path (`output/node.py`, `node/link.py`) unchanged apart from DTR / RTS held low on open (v21) and `send_midi`.
- **Nothing in the DMX path changed in the code.**
- Installed build 0.1.0+5753df14: the `+xxxx` is a hash of the Claude tools guide (`claude_tools.tools_build`), not a git SHA. It matches main from bc7bdd3 (v22, 04/12) to HEAD, so the installed app is at least v22.

**Leads, in order:**
1. **Bisect by firmware:** flash one receiver (and if needed MAIN) back to 0.2.2 (`git checkout 6f0151a -- firmware`, build `receiver` / `node` with the band PAIRING_KEY). Steady means the 0.4 build is the cause even though the source matches (toolchain / library cache, wrong env or key, a board flashed with another env); still flickering means hardware / line.
2. **Something physical changed** since it last worked: Unit DMX 120 Ω switch position (README: "not settled"), terminator, leads, fixture DMX modes / addresses (a fixture knocked into another mode or address can corrupt the chain), fixture power.
3. **U'Kings as movers** (05/12 09:37) was the only show change that day. Ruled out once the U'Kings are removed from the rig (A2); if the flicker stops after that, note it.
4. **Receiver DMX timing on a full rig:** the break was made by sending 0x00 at 80 kbaud (≈112 µs break, 25 µs MAB) via `updateBaudRate`. **Branch `fw-longer-dmx-break` (05/12 17:17, not merged)** already has fw 0.4.1: 225 µs break / 50 µs MAB and a `DMX_BREAK_BAUD` setting (default 40 kbaud). Test it on the rig; merge if steady.
5. **Torn frames** (real bug, separate from the static flicker): the receiver sends a DMX packet whenever *any* 171-byte chunk lands (`frame_dirty` per chunk), so a changing look goes out part-new / part-old. Mark dirty only after the last chunk of a seq, or double-buffer per seq.
6. **Heartbeat loss** (the offline flapping): receivers broadcast heartbeats while the node blasts 3 chunks × 40 Hz + 100 ms keep-alives + MIDI_TO ×3; the node loop also redraws screen rows. Jitter the heartbeat, count any packet heard as alive, widen the app's offline window (5 missed beats, amber "late" state).

**Isolating tests:**
- Same chain fed by a known-good wired source (USB DMX dongle, or MAIN's own wired Unit DMX): steady means receivers; flickers means cable / termination / a fixture.
- Receiver into one bar on a short lead, terminator in.
- Flip the 120 Ω switch on the receiver under test.

**Code to do regardless of the bisect result:** items 5 and 6 (torn frames, heartbeat tolerance + amber "late" state), and item 4 if the rig test confirms it.

### A3.1 Firmware 0.4.2 (hardening, with items 5 and 6)
Merge `fw-longer-dmx-break` (fw 0.4.1) first, then build this on top as **0.4.2** (`FW_PATCH 2`). Wire protocol unchanged (`proto.h` stays v1.2). Build all four envs (`node`, `receiver`, `node_atom`, `midi`) with no new warnings; `pytest tests/test_firmware_proto.py -q`; `CHANGELOG.md` entry for 0.4.2.

- **Receiver (`src/receiver/main.cpp`):**
  - Torn frames (item 5) and heartbeat jitter / alive-on-any-packet (item 6).
  - Cache the LED colour in `led()` (`static uint32_t last = 0xFFFFFFFF`, return if unchanged) like `node` and `midi` already do, so `neopixelWrite()` doesn't run every `loop()` pass in the DMX output loop.
  - Read and clear `move_to` inside `portENTER_CRITICAL(&mux)`.
  - `on_promisc()`: return unless `type == WIFI_PKT_MGMT && have_data && pkt->rx_ctrl.sig_len >= 16` before the `memcmp`.
- **MIDI node (`src/midi/main.cpp`):**
  - Read and clear `move_to` inside `mux`; snapshot `out_sent`, `out_dropped`, `din_out` under `mux` in `send_beat()`; `sig_len >= 16` check in `on_promisc()`.
  - **Do not change channel scanning.** Any valid packet (including other MIDI nodes' heartbeats) already keeps a MIDI node on channel; gating the scan on `have_node` would stop a new DIN_NODES node ever finding the rig.
- **Main node (`src/node/main.cpp`):**
  - Move `midi_seq` to file scope and seed it with `esp_random()` in `setup()`, so the first `MSG_MIDI_SEND` after a reboot isn't dropped by `MidiDedupe` as a repeat.
  - `usb_send()`: count USB TX skipped because `availableForWrite() < n` in its **own** counter (not `other_errors`, which the app shows as radio / output errors). If adding it to the status message would change `proto.h`, keep it on the node screen only.
  - When `receivers[]` is full (`MAX_RECEIVERS` 16), evict the offline receiver with the longest `elapsed(now, last_seen_ms)` so a new board can still announce and be assigned.
  - **No `delayMicroseconds()` between universes** (it blocks the loop that reads USB). Rely on the existing `radio_link::send` failure count instead.

## A4. Repo housekeeping
- Merge `claude/zen-noether-ici3rz` (2 commits, 04/12: three flaky CI tests fixed, v13 geometry on the shared Node worker fixture) and `docs/v21` (v21 brief + MIDI node bench results; not in main).
- Delete `docs/v22-plan` and `docs/v22.2-plan` (already in main).
- Decide on `ccr-541d94c6-th5iw6` (29/11, never merged): wide-beam aim by edges, mount menu on every Heads pad, 3 standard marks as a calibration option. Likely overlaps v14 Beam match / v22 Axis set / v22.2 Head setup. Port what's still wanted, then delete.
- Old branches whose work landed through other branches (v4-screenshots, v8, v8-rig-test, v9*, v10, v15-*, v16–v22 feature branches, fix-*): check each is merged or a leftover, then delete.
- Version is still `0.1.0` with no tags or releases, so every installer is `0.05-DMX-Suite-Setup-0.1.0.exe`. Bump `dmx_suite/__version__` per release (this one → 0.23.0) and tag it, so the installer, the app's About screen and the firmware check can tell builds apart.
- The installer is built by the Windows installer workflow on every push to any branch (artifact `dmx-suite-installer`). Download the one from a **main** run.

## A5. Palette cycling fixes (`dmx_suite/palcycle.py`), added 05/12 21:56

Both reproduced on main (73e4399):
- `Cycler._order(k)` recurses back to 0 every frame when `random_pct > 0` (palette-list effects: Rainbow, Sparkle...): 2.8 ms per call at k=100, 14 ms at k=900, `RecursionError` at k≈1500. `colours(k)` runs every frame (twice during a crossfade), so a held look with Random % starves the 25 ms frame long before it crashes (4 s cycle: ~1 h). Make it iterative with a memo of recent orders (bounded window + base offset) so steady-state calls are O(1).
- `Cycler.indices(k)`: past 4096 entries the list is trimmed to 2048 and the loop breaks; every later call then rebuilds ~2000 entries (19 ms per call) and the returned set no longer lines up with k. Keep a `_sets_base` offset when trimming so the index is `k - base`.

**Tests:** k = 5000 with `random_pct = 50`: no RecursionError, each call under 1 ms after warm-up, same result as an untrimmed reference for k < 4096.

## Temporary state on the rig (05/12), undo after A1 / A2
- `random_points` saved with `priority: 0` (excluded from Autopilot) and `params: {size: 0.5}` until fixed. Backups 2026-12-05_085829 / _085849 / _085857 / _085935.
- Autopilot move layer was **locked** to random_points. Unlock or lock to another move.
- U'Kings: remove them from the live show in the app (A2).

---

# Part B: Frontend hardening

## B1. Live-gig timer leaks & 10 Hz DOM thrashing

### 1. Stop background timers when leaving pages
- **`dmx_suite/web/static/js/views/review.js`** (priority #1):
  - Register `onLeave("review", () => auto(false))` so Auto-step stops immediately on page switch and cannot keep firing `/api/autopilot/play` while on Live.
- **`dmx_suite/web/static/js/views/scenes.js`**:
  - Register `onLeave("scenes", ...)`: clear `keepAlive` and `previewTimer`; if `#scene-preview` is checked, untick it and send `api("POST", "/api/control", { cmd: "preview_end" })` so a 5-minute preview does not keep overriding the rig after leaving Scenes.
- **`dmx_suite/web/static/js/views/setup.js`** (tidy-up):
  - Replace the permanent `setInterval(..., 2000)` (already page-gated) with `onShow("setup", ...)` / `onLeave("setup", ...)` for consistency with `midi.js` and `monitor.js`.

### 2. Stop 10 Hz `replaceChildren()` thrashing on interactive controls
- **`dmx_suite/web/static/js/views/top.js`**:
  - Signature-check `#health` (devices, nodes, and `#health.open` state) before calling `$("#health").replaceChildren(...)` so status tiles and the phone summary chip are not recreated 10 times/sec under a finger.
  - Cache `#health`'s bottom offset (recomputed on `ResizeObserver` and whenever `#health` rebuilds) instead of calling `getBoundingClientRect()` on every 10 Hz tick in `renderAlerts()`.
- **`dmx_suite/web/static/js/views/live.js`**:
  - Return early in `render()` when `!$("#page-live").classList.contains("on")`, and run `live.state && render(live.state)` on `onShow("live", ...)`.
  - Signature-check `#songs` (setlist key + songs list) before `replaceChildren()`, and toggle `.cur` in place when only `s.now.song` changes.
- **`dmx_suite/web/static/js/views/looks.js`**:
  - In `banner(a)`, signature-check structural state (`held_look`, `on`, `mood`, `hold_mode`, `held_name`, `between`, `hold`) before `replaceChildren()`, and update the ticking elapsed/countdown text in place so `#look-back` and `#look-hold-mode` buttons are not destroyed 10 times/sec.
- **`dmx_suite/web/static/js/views/apkey.js` & `haze.js`**:
  - Signature-check `#ap-menu` and `#haze-menu` in `renderMenu()` so open quick-menus are not rebuilt 10 times/sec while tapping.
  - In `haze.js` `refresh()`, signature-check `#hz-status` before `replaceChildren()`.
- **`dmx_suite/web/static/js/views/setup.js`, `masters.js`, `override.js`, `heads.js`**:
  - Skip DOM work in `onState` callbacks when the page does not have `.on`, and run one render on `onShow(...)`.
  - In `setup.js`, signature-check `#devices` before `replaceChildren()`.
- A1 touches head movement only; no Heads page changes from Part A.

### 3. Tests (B1)
- Add source/syntax checks (in `tests/test_v13_js_syntax.py` or a dedicated frontend check) verifying `onLeave` cleanup in `review.js`, `scenes.js` (including `preview_end`), and `setup.js`, and signature-gated renders where added. There is no Playwright harness; use source checks or Node checks via `tests/js/run_module.mjs`.

## B2. 3D view WebGL disposal & frame-loop allocation cleanup

### 1. Tag shared resources & dispose non-shared GPU objects
- Tag every module-level shared Three.js geometry and material with `userData.shared = true` (e.g. `CONE`, `DISC` in `view3d/beams.js`; `SPILL` in `view3d/live.js`; `BODY`, `DARK`, `PROP` in `view3d/models.js`; `FLOOR`, `AUDIENCE`, `WALL` in `view3d/scene.js`, plus any other shared or cached geometries/materials, including per-type caches in `models.js`).
- Add a `disposeTree(obj)` helper (e.g. in `view3d/scene.js`) that traverses an `Object3D` and disposes any `geometry`, `material` (single or array), and `material.map` / `material.emissiveMap` textures **only if** `!resource.userData?.shared`.
- Call `disposeTree` before `.clear()` or removal in:
  - `view3d/scene.js`: `StageScene.build()` (`room`, `props`, `rigGroup`, `outlines`, and all `overlays`, freeing `textSprite` `CanvasTexture`s).
  - `view3d/beams.js`: static rebuild of `B.items` (including removing `spot.target`).
  - `view3d/live.js`: static rebuild of `spills`.
  - `view3d/match.js`: `group.clear()` calls.
  - `view3d/headsetup.js` & `view3d/pointszones.js`: when removing `gizmo` or `marker`.

### 2. Remove per-frame object allocations in `view3d/beams.js`
- Pre-allocate scratch `THREE.Vector3` and `THREE.Quaternion` instances outside the `tick` callback instead of allocating `new THREE.Vector3(...)` and `.clone()` per fixture on every frame.

### 3. Tests (B2)
- Run `tests/test_v13_js_syntax.py` and the existing `view3d` Node/Python tests. Add a Node unit check for `disposeTree` confirming shared (`userData.shared = true`) resources are skipped and non-shared geometries, materials and textures are disposed.

## B3. Dark-stage contrast, touch ergonomics, toast coordination & Blob cleanup

### 1. Dark-stage contrast (`dmx_suite/web/static/themes/005/theme.css`)
- Add `--bad-text: #f06066;` (5.4:1+ on `--panel` / `--panel-2`, matching `neutral/theme.css`'s red-text token).
- Lighten `--muted` from `#7c7c8c` to `#8d8d9e` (5.3:1 on `--panel-2`, up from 4.2:1; clears WCAG AA 4.5:1 for 12 px `--fs-meta` labels).

### 2. Touch targets on phones & tablets (`dmx_suite/web/static/style.css`)
- Inside `@media (max-width: 760px), (pointer: coarse) and (max-width: 1100px)`:
  - Increase `.ride-fx .fx-moods span` (L/M/H toggles) from `22px` to `30px` min-width/min-height with `gap: 4px`.
  - Increase `button.ride-fx .prio` width to `36px` and `button.ride-fx:has(> .prio)` `padding-right` to `38px`.
  - Scale `.pad-readout .ro-step` and `.pad-readout .ro-num` to `min-height: 40px`.

### 3. Shared toast timer & Blob URL cleanup
- **`dmx_suite/web/static/js/api.js`**: add and export `holdToast(ms)` that clears the shared `toastTimer` and schedules hiding `#toast` after `ms`.
- **`dmx_suite/web/static/js/clearcal.js`**: replace the bare `setTimeout(..., 8000)` in `undoToast()` with `holdToast(8000)` (its own timer can currently hide a newer toast) and disable the Undo button on click.
- **`dmx_suite/web/static/js/views/heads.js`** (`undoToast`) & **`dmx_suite/web/static/js/zoneedit.js`** (delete-undo toast): call `holdToast(8000)` so Undo buttons aren't cut short by `toast()`'s 2.5 s default.
- **`dmx_suite/web/static/js/views/midiout.js`, `monitor.js`, `palettes.js`**: revoke `URL.createObjectURL(url)` via `setTimeout(() => URL.revokeObjectURL(url), 1000)` after download clicks.

### 4. Tests (B3)
- Verify `api.js` exports `holdToast`, `clearcal.js` / `heads.js` / `zoneedit.js` use it (no bare `setTimeout` hiding `#toast`), and `ruff` + `pytest -q` are green.
