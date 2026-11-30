# v13 build plan (30/11/2026)

Brief: `docs/v13-brief.md`. Base: `v13-build` after the v12.1 fixes (part 0 of the same branch, see the v12.1 section of `docs/v12-plan.md`). One branch `v13-build`, one PR into `main` (the user's call for this build, in place of the brief's "one branch and PR each, stacked"); one commit per part A–F with its tests, full suite + `ruff` + `mypy` green before each.
Rules unchanged. The 3D view is a **viewer**: it never changes a frame, never writes DMX, and works under gig lock (camera only). Every rule keeps its tests under both profiles (`tests/rulecheck.py`); a new rule test checks that frames are byte-identical with the 3D window open or closed.

## Where v12.1 and v13 touch (v12.1 first)
| Point | Decision |
|---|---|
| Live page stage view | Stays 2D and is the shared `js/stageview.js` component (v12.1 item 8). No 3D in the main window, no 2D / 3D switch |
| 3D | A separate pop-out page `/3d` with its own entry module; nothing of it (three.js included) loads in the main window |
| Haze | The view's haze model reads the haze controller's state (v12.1 item 6) and never drives it (rule 5) |
| Top bar | The 3D button sits after the v12.1 HAZE button |

## Conflicts with SCOPE.md / the code (brief wins; SCOPE updated in Part F)
| SCOPE / code today | Brief | Change |
|---|---|---|
| The 2D layout is the only placement | Item 4: a true 3D position per light | New rig key `place3d` (+ `props`, `room`); the 2D layout is untouched and still drives every spatial effect (open item 2) |
| Fixture types: pan / tilt ranges only | Item 4: `size_m`, `beam_deg`, `lens`, `move_speed` | Optional type keys, defaults by kind, flagged as defaults |
| Brief: "one branch and PR each, stacked" | User's build instruction: one branch, one PR | One branch, one commit per part |
| Brief item 8: Monitor's frame feed | Item 8: say if it can be reused | Not reused (below) |
| No third-party JS | Item 9: three.js vendored | `web/static/js/vendor/three.module.min.js` (r170) + its MIT licence; `installer/THIRD-PARTY-NOTICES.txt` lists it |

## Decisions (30/11/2026, the brief's assumed answers)
1. **Renderer: three.js r170, vendored** (open item 1). `three.module.min.js` from the npm package `three@0.170.0` (released 30/10/2024): one self-contained ES module (no imports), 691,648 bytes, sha256 `08fd7545d13d2c7fb65ab691530a802dafefd638596501854f267d0fb13c39e7`; MIT licence beside it (`three.LICENSE`). r170 is the last release shipped as a single module file (r171 splits it into `three.core.js` + `three.module.js`). Loaded only by `/3d`. No other dependency.
2. **Spatial effects keep the 2D layout** (open item 2). `place3d` is for the view (and the aim-by-clicking geometry) only.
3. **`snapshot_3d` needs a 3D window open** (open item 3): the server asks an open window over its frame stream and waits for the PNG (10 s); with none open it says "open the 3D window" (or `open_3d` first). No hidden renderer.
4. **Props: simple shapes only** (open item 4): box, cylinder, person (1.75 m), drum kit, amp, mic stand - each a few primitives. No glTF.
5. **Kick drum logo** (open item 5): on, using an image file in the show folder - `kick_logo.png` (or `.jpg` / `.svg`), or `room: {kick_logo: <file>}` - served by `/api/view3d/logo`; none → a plain lit disc. Note: a `.dms` show file carries `.yaml` only, so the logo lives in the unpacked folder / beside the rig; it's cosmetic and the view falls back to the disc.
6. **Real figures** (open item 6): kind defaults until measured (head 15°, wash 40°, par 25°, pixel 60°; travel 2.5 s pan / 1.5 s tilt for a head; LCB803 1.0 m long). Every default is flagged "default" in the window and in `get_view3d`; the Full rig seed table from the brief is used as the seed and flagged **not confirmed**. Measuring is on the rig acceptance list.
7. **Room** (open item 7): back wall only, ceiling 3.0 m, until set per venue (`room: {ceiling, walls: back | back+sides | none, width, depth}`); stage width / depth from calibration `stage`, else the layout's extent.
8. **Desktop second window** (open item 8): pywebview `webview.create_window()` called from the Bridge (`window.pywebview.api.open_3d()`), after `webview.start()` - pywebview supports windows created at run time. Both windows run in the same WebView2 environment (same user-data folder), so the session cookie / PIN login is shared, and WebView2 uses GPU acceleration by default. **To confirm on the gig laptop** (rig list): GPU (`chrome://gpu` in the 3D window's DevTools shows "Hardware accelerated") and that no second PIN is asked.
9. **Window state per machine** (`settings.py` key `view3d`): per view id (`1`, `2`…): `x, y, width, height, fullscreen, on_top, camera, overlays, quality, haze, cameras` + `reopen` (default off). Saved by the page (debounced) and, in the desktop app, by the shell on move / resize / close (it knows the real screen position). On open, a saved position that isn't on any screen (`webview.screens`) falls back to the main screen (centred).
10. **One route for the main ↔ 3D link**: through the server, which works for browser windows and desktop shell windows alike (a `BroadcastChannel` doesn't cross two pywebview windows reliably). `POST /api/view3d/select {ids, by}`; the selection rides in the main state snapshot (`view3d.selected`) and in the 3D frame stream. "Show this light" = select + `focus: true`.
11. **Frame feed: a new stream, not the Monitor's.** `/api/events/frames` is one universe from one output, 10 Hz, after the driver (what an interface sent, for diagnosing wiring). The view needs every universe as the rule layer made it (identical bytes to what every driver gets), at 20 Hz, pushed at once on a drum hit, plus MASTER / DRUM / BLACKOUT / haze. So: `engine.on_frame` (already called with each completed frame) feeds a `Frames3D` hub that keeps only the latest copy (`bytes()` per universe - no encoding under the engine lock); each `/api/frames3d` client thread waits on the hub's event, encodes base64 itself and sends on change, capped at its rate (10 / 20 / 40, default 20); a frame where a drum flash started skips the cap. A slow client just misses frames (latest wins, nothing queues). Heartbeat every 15 s like the main feed. The hub only listens while a stream is open.
12. **Decode in the browser** (`js/view3d/decode.js`) from `GET /api/view3d` static data: per fixture its universe, address and channel map (role, pixel, fine, invert, wheel slots), colour mix, light curve (v10 display chain via `js/curves.js`), pan / tilt ranges and type figures. Colour → screen through the same `sim` display chain as the 2D view (`grid.js` `simColour`), so the 3D lens and the 2D cell show the same colour.
13. **Head geometry**: calibrated heads use `stagegeo.js` (`beam`) exactly as the 2D beam layer (same code); uncalibrated heads get a pose built from `place3d` + mount + type ranges (`approxPose`: pan 0.5 = `face`, tilt zero along the yoke axis) and an **approximate** badge.
14. **Software WebGL for tests**: headless Chromium with `--use-angle=swiftshader --enable-unsafe-swiftshader`. JS maths (geometry, decode, seeding helpers) is tested in Node (`node --input-type=module`) against the Python; skipped if Node is missing.
15. **Format 13**: additive. Rig keys `place3d`, `props`, `room`; fixture type keys `size_m`, `beam_deg`, `lens`, `move_speed`. The 12 → 13 step is a no-op restamp, so an older app refuses a rig it would half-read. Shipped `shows/` restamped.

## Show file format change (12 → 13)
Rig (`rigs/*.yaml`):
```yaml
place3d:
  bar_1: {at: [-3.75, 1.5, 0.0], pose: standing, face: 0, confirmed: true}
  wash_l: {at: [-2.5, 0.6, 0.0], pose: floor, face: 0, tilt: 20}
  kick: {at: [0.0, 2.6, 0.3], pose: kick, face: 0}
  mh_a: {at: [-2.5, 3.0, 1.8], pose: upright}        # ignored once the head is calibrated
props:
  - {name: Drum riser, kind: box, at: [0, 2.6, 0], size: [2.0, 2.0, 0.3]}
room: {ceiling: 3.0, walls: back}                    # back | back+sides | none; width / depth (else calibration stage)
```
- `pose`: `floor`, `stand`, `standing`, `flat`, `hung`, `upright`, `kick`. `face` degrees (0 = toward the audience, + = turned to stage right); `tilt` degrees up; `confirmed` (written by Confirm; a light with no entry, or `confirmed: false`, is seeded / not confirmed).
- Prop `kind`: `box`, `cylinder`, `person`, `kit`, `amp`, `mic`; `size: [w, d, h]` m (defaults per kind); `face`.
- Fixture types: `size_m: [w, d, h]`, `beam_deg`, `lens: spot | wash | pixel`, `move_speed: {pan_s, tilt_s}`.

## Part A: data (`dmx_suite/place3d.py`, no UI)
1. `place3d.py`: parse / check `place3d`, `props`, `room` (fixture ids exist, poses, numbers, `at` within ±50 m); type defaults by kind (`type_figures`, flagged); **seeding**: x from the 2D layout through the centrelines (`stagelayer` metres: `(cx - centre.x) / 4`), y / z / pose by kind (heads upstage 3.0 m at 1.8 m upright, bars mid-stage 1.5 m standing, washes downstage 0.6 m on the floor, pars 2.6 m floor, U'Kings 2.0 m upright, kick centre upstage 2.6 m at 0.3 m; haze machines not placed); everything seeded flagged not confirmed; calibrated heads take their calibration pose and ignore `place3d` (shown read-only).
2. `rig.py` keeps the raw blocks (`Rig.place3d`, `Rig.props`, `Rig.room`), checked at load; `fixtures.py` type keys; `versions.py` FORMAT 13, no-op step, shipped files restamped.
3. `App.view3d_static()` → `GET /api/view3d` (stage, room, place3d with flags, props, types, channel maps, calibration poses, zones, stage points, cameras); `set_place3d` / `save_prop` / `delete_prop` / `set_room` through the store (backed up, gig-locked); MCP `get_view3d`, `set_place3d`, `save_prop`, `delete_prop`, `set_room`; `save_fixture_type` accepts the new type keys.
- Tests (`test_v13_place3d.py`): parse / round trip / bad input; seeding (Full rig: 15 lights placed, no haze; x = layout x through the centrelines; all not confirmed; a calibrated head ignores `place3d`); type defaults; format 13 (an older reader refuses; 12 → 13 restamps); MCP / API round trips; gig lock refuses writes, reads allowed.

## Part B: window and static scene
1. Vendored three.js + licence + `installer/THIRD-PARTY-NOTICES.txt` (spec / iss ship it). `/3d` serves `web/static/view3d.html` (its own entry `js/view3d/main.js`; the login / PIN gate as `/`).
2. Pop-out: **3D** button in the top bar (after HAZE) and a **3D** menu entry; Ctrl+3; MIDI action `open_3d` (asks the open browser pages / the shell). Desktop: `Bridge.open_3d(view)` → `Desktop.open_3d()` (one window per view id, focus if open; saved geometry with screen fallback; title "0.05 DMX Suite — 3D"); closing the main window / Quit closes it. Browser: `window.open('/3d', 'dmx3d')`; phone / tablet: a new tab with Low quality.
3. Scene: room (stage floor, audience floor, back wall, optional side walls / ceiling, dark matt), models per kind at their places (instanced where many), labels, overlays (centrelines, calibration marks, stage points, room zones, head limit fans, labels, 1 m grid, axes), camera presets 1–6 (Audience, Front, Top, Side, Drummer, Free) with orbit / pan / zoom and no going under the floor, quality Low / Medium / High / Auto, full screen, a slim auto-hiding toolbar, "No WebGL" fallback with a link to the 2D view, "3D stopped — Reload" on context loss, drawing stops when hidden.
- Tests: Python - `/3d` page served behind the login, the main page never references three.js, settings `view3d` round trip + screen fallback (pure function), desktop `open_3d` with a fake webview (one window, second press focuses, closing main closes it). Playwright (software WebGL) - loads, light count = patch, camera presets land, overlays toggle, no network requests off-host, no hard-coded strings; WebGL disabled → fallback message.

## Part C: live light
1. `Frames3D` hub + `/api/frames3d` (decision 11) + `GET /api/view3d` refetch on a store write (`files_rev` in the stream).
2. `decode.js`: universe bytes → per light colour (RGB / W / A / UV mixed for the screen, v10 display chain), dimmer / strobe, pan / tilt 16-bit (invert), pt_speed, per pixel colour.
3. Lens glow (emissive per lens / segment; black = dark), wash spill on the facing surface, status strip (MASTER / DRUM / BLACKOUT, grand, haze, playing, fps, feed age), simulator banner when no real output.
- Tests: decode golden frames vs the engine's own per-fixture values (kick B / G / R order, LCB803 pixels, 16-bit pan / tilt, U'King colour only) in Node; Playwright: set bar_1 px1 red → that pixel's screen position is red, px2 black; MASTER off → every lens black but the kick; engine: three streams open → tick jitter and fps unchanged, stream stops within 1 s of the window closing; rule check both profiles: identical frames open / closed.

## Part D: heads and beams
1. Head pan / tilt from calibration or approximate (badge), yoke / head turned; **Real travel / Instant** (slew at `move_speed` × pt_speed scaling, MHL36 0 = fastest via the type's invert).
2. Beams: additive soft cones (shader with a soft edge and depth fade), brightness by level, visibility by the haze model; pools: beam / plane intersections (floor, back wall, ceiling, prop tops) as stretched ellipse decals; one spotlight per head on High.
3. Haze model: Auto (rises while the machine runs, ∝ level; decays over ~3 min) or Fixed slider, per window; purely for the picture.
4. A beam crossing a room zone is drawn red with a view warning.
- Tests: Node - JS beam end vs `stagegeo.py` for 200 random poses / pan / tilt within 1 cm at 10 m; pool centre = beam / plane hit; travel time; haze model rise / decay. Playwright - a calibrated head's pool lands where `stagegeo.py` says (projected).

## Part E: setup and interaction
1. Setup mode (not under gig lock): stage / room fields, place lights (side panel x / y / z, pose, face, tilt; floor drag snaps 5 cm, Shift free; height handle; arrow keys; multi-select), helpers (Row, Mirror, Copy height, All bars standing), props, Confirm, Undo / Redo / Save / Revert, tape-measure list (print).
2. Select / hover, linked with the main window (decision 10); click-to-aim (calibrated heads, show stopped, not gig lock) and Shift-click = save a stage point; Follow target drag; stage point drag and room zone face drag (same data as the v9 wizard, refused under gig lock).
- Tests: Playwright - Setup drag writes `place3d`; Confirm clears the flags; gig lock = no edits (camera still works); selection in one window shows in the other; click-to-aim calls `aim` with the floor point.

## Part F: extras and docs
1. Extra windows (`/3d?view=2`, "New 3D window"), always on top (desktop), reopen with the app (setting), slow auto-orbit, screenshot PNG (with an optional caption), MCP `open_3d` (desktop shell hook) and `snapshot_3d` (decision 3).
2. Docs: `docs/manual/3d-view.md`, ⓘ texts, `get_guide` 3D section, CHANGELOG, SCOPE (v13 table + the format), CLAUDE.md v13 line.
- Tests: Playwright - a second view keeps its own camera; screenshot PNG; `snapshot_3d` round trip through an open window; `open_3d` from a browser session says to use the button; performance - a minimised / hidden window draws 0 frames; budgets measured and logged (Full rig Medium, 200 lights / 1000 pixels Low).

## Acceptance (brief), state on 30/11/2026
| Item | State |
|---|---|
| 3D button -> window; on the second screen full screen, back there after a restart | Desktop shell logic tested with a fake webview (place kept, screen fallback, full screen restored). **Gig laptop** (real WebView2, two screens) |
| Both MHL36 beams land within ~20 cm of the real ones at the kit and stage front | JS beam vs `stagegeo.py` within 1 cm at 10 m (200 poses); pool centre = beam / plane hit. Needs calibration and measured places. **Gig laptop** |
| Every bar segment, wash, par and the kick match the real light for every Colour FX (60 s each), DRUM hits with no visible lag | Decode = the engine's own per-fixture colours (golden + real looks); drum-hit frames skip the rate cap. **Rig** |
| MASTER off: dark but the kick; BLACKOUT: dark as rule 3 allows | Browser test (MASTER off); rule check both profiles with a window open. **Rig** for BLACKOUT by eye |
| At home, no rig: Autopilot LOW / MID / HIGH in the 3D window (Audience) while the main window is used | Works in simulator mode (banner); tested with a show running. **Laptop** |
| Gig-length soak with 3D full screen: DMX fps and tick jitter as without | Three 40 Hz streams: tick rate and jitter unchanged (test). **Gig laptop** soak |

## Changes on build
**Part A (30/11/2026)**
1. The repo's Full rig has 11 lights + the smoke machine (the brief's table also has four pars from the live rig): the seeding test checks every non-haze light of the shipped rig rather than "15". Its layout centre is 16.25 cells (brief: 16.5). Wash-kind types with PAR in their key or name seed and draw as par cans (y 2.6 m).
2. A haze machine is placed (a small box upstage, flagged `haze`) but not counted as a light and never confirmed / lit.
3. Confirm writes every seeded light into `place3d` with `confirmed: true` (so the file shows what was confirmed).
4. Uncalibrated colour-only heads (U'King) aren't badged approximate: they never move, so there's no beam direction to guess.
5. `get_view3d` works with the app closed (reads the rig file), like the other read tools.

**Part B (30/11/2026)**
1. Window state is saved by the page (camera, overlays, quality, its outer size / place) and, in the desktop app, by the shell on move / resize (`events.moved` / `resized`), which knows the real screen place. `settings.place_on_screen` is the fallback rule (the saved window's centre must be on a screen that's still there).
2. The 3D page goes through the same sign-in check as `/` (`who == "ui"`): a phone that has signed in with the PIN gets it, anyone else the sign-in page.
3. MIDI / Claude `open_3d` in a browser session raises a counter in the state feed and the open main page calls `window.open` (a browser may block a pop-up that no click started: the page says so).
4. Labels are canvas sprites (three.js core has no CSS2D renderer without its add-ons); a not-confirmed light gets an amber box outline.
5. Parts C-F load as small modules (`live.js`, `beams.js`, `setup.js`, `extras.js`) that plug into the view's hooks, so each part is its own file.

**Part C (30/11/2026)**
1. The hub is fed by the engine's existing `on_frame` listener list (called with every completed frame, drum hits included); attached only while a stream is open.
2. "Urgent" = a frame where a drum flash started (new keys in `engine.flashes`): it skips the rate cap.
3. A closed window is noticed within 0.5 s: an idle stream writes an SSE comment every half second (the main feed's 15 s heartbeat is too slow for the "within 1 s" test).
4. Wash spill is an additive ellipse on the floor in front of each bar / wash / par / kick, tinted by the light's average colour (no GPU light per fixture); real GPU spotlights are only for heads on High (Part D).
5. Strobe: a strobe channel away from its "open" default (by > 8) flashes at 1-20 Hz by its value; Reduce flashing (default on for touch screens) shows it at a steady 50 %.

**Part D (30/11/2026)**
1. **No bloom on High**: three.js's bloom is in its add-ons (post-processing), not the core module that was vendored; High = full resolution, 60 fps and a GPU spotlight per head. Glow comes from emissive lenses and additive cones / pools at every level.
2. The beam / pool maths is its own DOM-free module (`geom3d.js`, using `stagegeo.js`'s `beam`) so Node tests check it against `stagegeo.py`.
3. Washes and pars get cones too (along their lens, `beam_deg` wide); bars don't (their spill covers the floor in front).
4. Travel: full-travel time × (1 + 9 × (1 − pt_speed)), so the slowest speed is ten times the type's figure (open item 6: measure the MHL36).
5. Head limit fans (overlay): a fan of 2.5 m lines across the pan limits at the tilt limit.

**Part E (30/11/2026)**
1. Selection: `POST /api/view3d/select {ids, by}`; the main window reads it from the state feed (`view3d.selected`, `by`, `select_seq`) and the 3D window from its frame feed. The **Layout page** follows and sends; the scene editor's light picker doesn't (it picks layer targets, not a selection to share) - noted for later.
2. **Room zone face drag is not built in 3D**: zones are drawn (red audience box) and edited where they already are (the v9 wizard step 7 / the v10 zone editor on the Layout page). Stage points drag on the floor; Follow drags its target.
3. Drag on the floor puts each light on the 5 cm grid (Shift = free); PageUp / PageDown set height (the "vertical handle"); arrow keys nudge 5 cm (Shift 1 cm).
4. Setup edits are a local draft (Undo / Redo) until **Save** (one backed-up write); **Confirm all** saves and marks every light confirmed.
5. The tape-measure list opens as a printable page (light, x from centre, y from the stage front, height, pose).
6. Bug found on the way: the Part C spill clean-up failed on a re-load after Save (a light without spill); fixed here.

**Part F (30/11/2026)**
1. `snapshot_3d`: the request rides the open windows' frame feed (`cmds`), every visible window answers, the server takes the first (10 s timeout).
2. The ⓘ for the 3D window is a toolbar link to the manual page `docs/manual/3d-view.md` (the window has no main-app info pop-ups) plus a tooltip on every control.
3. Draw budget measured in the tests (software WebGL here, logged): Full rig at Medium ≈ 1 ms a frame; 200 lights / 1000 pixels at Low ≈ 48 ms (≈ 21 fps) on SwiftShader. The real budgets (≥ 30 fps Full rig at Medium on the gig laptop's integrated graphics, full screen 1080p) are on the rig list.

