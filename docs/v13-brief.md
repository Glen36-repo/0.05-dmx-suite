# 0.05 DMX Suite — v13 brief: 3D view (30/11/2026)

Repo: Glen36-repo/0.05-dmx-suite. Save as `docs/v13-brief.md`. Builds on v12 (start once v12 is merged). Plan before writing code (`docs/v13-plan.md`, same style as v9). Rules unchanged. The 3D view is a **viewer**: it never changes a frame, never writes DMX, and works under gig lock (camera only).

Goal: a real-time 3D picture of the rig in the room — every light where it really is, lenses lit in the colour actually leaving the output, moving-head beams through haze landing where they land in the room — so looks can be built, checked and shown without the rig set up, and aim / zones can be checked by eye.

**The 3D view is a pop-out window** (decided 30/11): its own window beside or on another screen from the main app, never a page inside it. See item 2.

Background (from the code, 30/11):
- UI is plain ES modules, no build step, must work offline (`CLAUDE.md` stack). So no CDN and no bundler.
- The app runs in a desktop window (pywebview / WebView2, `desktop.py`) and in phone browsers.
- Live feed is server-sent events, one engine snapshot every 100 ms (`web/feed.py`, `TICK_S = 0.1`); engine runs at 40 Hz.
- Stage frame in metres already exists (v9): origin front-centre at floor level, x stage left → right (audience view), y downstage → upstage, z up. `stagegeo.py` / `js/stagegeo.js` hold the head model and beam maths; `js/stagelayer.js` maps metres ↔ layout cells through the v8 centrelines.
- Calibration gives each moving head a pose (`calibration: heads: {pos, rot, tilt_zero, pan_range, tilt_range}`); room zones and stage points are in metres.
- **The 2D layout is not a true plan.** On the Full rig the kick light is drawn at the front (y 11) and the heads at the back (y 2), but the kit is at the back of the real stage; bars are drawn rot 90 because they stand upright. Spatial effects depend on that picture, so it must not be changed. Only layout **x** can be trusted as a real left / right position.
- The v10 simulator display chain (output curve + fixture light curve → screen) already makes on-screen brightness match the real lights; `js/curves.js`.

---

## 1. What you see
1. **Room**: stage floor (calibration `stage` width × depth; else the layout's extent), back wall, audience floor in front, optional side walls and ceiling at a set height. Dark matt surfaces so light pools read.
2. **Lights**: simple solid models per kind, true to size and place —
   - moving head: base, yoke, head; yoke turns with pan, head with tilt
   - pixel bar: one body with N lens segments (LCB803 = 8), standing upright or lying flat as set
   - wash / par: short can on a floor base or stand
   - kick light: a kick-drum cylinder with the front head lit (optional logo image on it)
   - haze machine: small box; no light
3. **Light itself**, per frame:
   - **Lens glow**: each lens / segment shows its output colour through the v10 display chain. Black = dark lens (rule 4 visible: nothing glows that shouldn't).
   - **Beams**: a soft cone from every lit head and wash, brightness by level, visibility by haze (item 6).
   - **Pools**: where a beam meets the floor, back wall, ceiling or a prop, a soft ellipse in the beam's colour (true beam / surface intersection, stretched at shallow angles).
   - **Wash spill**: bars and washes tint the surface they face (floor in front, wall behind) by level and colour.
4. **Overlays** (toggle each): stage centrelines, calibration marks, stage points (labelled), room zones (translucent boxes, audience box red-edged), head limits as a faint fan per head, fixture labels, 1 m floor grid, axes.
5. **Status strip** (thin, along the bottom; hides in full screen unless the mouse moves): MASTER / DRUM / BLACKOUT state, grand master, haze level, what's playing (look / FX / palette), fps, feed age. So a dark view explains itself ("MASTER off").

## 2. The pop-out window
- **Opening it**: a **3D** button in the main app's top bar (always visible, every page) and a **3D** entry in the left menu — both open the window, or bring it to the front if it's already open. Key: Ctrl+3. MIDI-mappable action `open_3d` (toggle).
- **One window, its own page**: served at `/3d` (`web/static/view3d.html`, own small entry module — it does not load the main app's pages). Nothing of the 3D renderer loads in the main window, so the main UI stays light when 3D is closed.
- **Desktop app**: opened as a second native window by the desktop shell (`desktop.py` creates it — WebView2 doesn't allow a plain `window.open`, so the button calls the shell; the plan must confirm how). Normal resizable window with its own title ("0.05 DMX Suite — 3D") and taskbar entry.
- **Browser** (app opened in a normal browser): `window.open('/3d', 'dmx3d')` — same named window reused, never a second copy.
- **Phone / tablet**: no pop-outs — the 3D button opens `/3d` full screen in a new tab; starts at Low quality.
- **Remembers**: position, size, which screen, full-screen state, camera, overlays, quality and haze setting — per machine (`settings.py`). Reopens where it was; if that screen is gone it opens on the main screen.
- **Full screen** F11 / double-click the title area / button; Esc leaves. **Always on top** toggle (desktop app). **Reopen with the app** setting (default off).
- **Controls in the window**: a slim toolbar (camera presets, overlays, quality, haze, Setup, screenshot, full screen) that auto-hides after 3 s without mouse movement in full screen — clean picture for a second screen / projector.
- **Talking to the main window**: both read the same server, so state always agrees. Shared selection and "show this light" go over a `BroadcastChannel` when both are browser windows, and through the server feed when they aren't (desktop shell windows) — the plan picks one route that works in both.
- **Closing**: closing the 3D window stops its frame feed and frees the GPU. Closing the main app closes it too. A crash or GPU loss in the 3D window can't touch the main app or the engine (separate window / process) — it shows "3D stopped — Reload".
- Several 3D windows allowed in a browser (`/3d?view=2`, e.g. Audience on one screen, Top on another), each with its own saved camera; the desktop app offers one by default, "New 3D window" in its toolbar for more.
- No WebGL → the window says so and offers the 2D stage view (Live page) instead.
- The Live page stage view stays 2D (no embedded 3D).

## 3. Camera
- Orbit (drag), pan (right-drag / two-finger), zoom (wheel / pinch); double-click a light or point = centre on it.
- Presets (buttons 1–6, keys 1–6): **Audience** (eye height 1.6 m, 6 m in front of the stage, centred), **Front** (flat on), **Top** (matches the Layout page orientation), **Side**, **Drummer** (from the kit looking out), **Free** (last manual).
- Save own views (name, per rig); camera never goes under the floor; **Reset**.
- Optional slow auto-orbit (for a display screen).

## 4. True 3D placement (new data — the core of this brief)
The 2D layout stays as it is for effects. Each light gets a separate real position:

```yaml
place3d:
  bar_1: {at: [-3.75, 1.5, 0.0], pose: standing, face: 0}
  wash_l: {at: [-2.5, 0.6, 0.0], pose: floor, face: 0, tilt: 20}
  kick: {at: [0.0, 2.6, 0.3], pose: kick, face: 0}
  mh_a: {at: [-2.5, 3.0, 1.8], pose: upright}     # ignored once the head is calibrated
props:
  - {name: Drum riser, kind: box, at: [0, 2.6, 0], size: [2.0, 2.0, 0.3]}
room: {ceiling: 3.0, walls: back}                   # back | back+sides | none
```

- `at`: x, y, z metres in the v9 stage frame; z = the bottom of the light (or the hang point for `hung`).
- `pose`: `floor` (sits on its base, lens toward `face`), `stand` (on a pole, z = lens height), `standing` (pixel bar on end, pixel 1 at the bottom unless the layout `reverse` flag is set), `flat` (bar lying, along `face` + 90°), `hung` (from truss, lens down), `upright` (moving head on its base), `kick`.
- `face`: degrees, 0 = toward the audience, + = turned to stage right; `tilt`: lens tilted up from level (floor washes).
- **Moving heads**: a calibrated head uses its calibration pose (position, mount, ranges) — `place3d` is ignored for it and shown read-only. An uncalibrated head uses `place3d` + the rig `mount:` + the type's ranges, with pan 0.5 = facing `face` and tilt at `tilt_zero` along the yoke axis; the view badges it **approximate** (beam direction is a guess until calibrated).
- **Seeding** (first time, nothing set): x from the 2D layout through the centrelines; y and z from kind defaults (heads upstage 1.8 m up, bars mid-stage standing on the floor, washes / pars downstage on the floor, kick centre upstage). Everything seeded is flagged **not confirmed** (amber outline + a count in the window) until the user confirms or edits it.
- **Fixture type additions** (`fixtures.py`, Fixtures page): `size_m: [w, d, h]`, `beam_deg`, `lens: spot | wash | pixel`, `move_speed: {pan_s, tilt_s}` (seconds for full travel at fastest). Defaults by kind when missing (head 15°, wash 40°, par 25°, pixel 60°; flagged as defaults).
- Additive format bump (v12's format + 1, no-op upgrade step) so an older app refuses a rig it would half-read.

## 5. Setting it up (Setup mode in the 3D window, not under gig lock)
1. **Stage**: width, depth, ceiling height, walls. Pre-filled from calibration `stage`.
2. **Place lights**: pick a light (click it or the list) → side panel with x / y / z fields, pose, face, tilt. Drag on the floor moves x / y (snap 5 cm, hold Shift = free); a vertical handle sets z; arrow keys nudge. Multi-select moves together.
3. **Helpers**: "Row" (spread the selection evenly between two x values), "Mirror about the centreline" (pairs `_l` / `_r`, `_a` / `_b`, 1 ↔ 4, 2 ↔ 3), "Copy height to selection", "All bars standing".
4. **Props** (optional): boxes / cylinders / person (1.75 m) / drum kit / amp / mic stand — dark grey, catch light pools so "aimed at the drum kit" is visible.
5. **Confirm**: clears the not-confirmed flags. Undo / Redo, Save, Revert to saved (same pattern as the Layout page). Backed up like other rig saves.
- Dimensions typed in metres; a tape-measure list for load-in can be printed (light, x from centre, y from the stage front, height).
- Setup's side panel opens inside the 3D window (the window widens if it's narrow); leaving Setup hides it again.

## 6. Haze in the view
- Beams are only as visible as the haze: 0 = lenses and pools only, beams almost invisible; 100 = solid shafts.
- **Auto** (default): a simple room model fed by the real haze state — level rises while the machine is on (rate ∝ level), decays over ~3 min. Purely for the picture; never drives the machine (rule 5).
- **Fixed** slider 0–100 % to override (e.g. to check beams without running haze). Saved per window.

## 7. Truth of the picture
- Source = **the frame after the rule layer** — the same bytes the output drivers get (after MASTER, DRUM gate, grand / subs, curves, head limits, zones, safe park). Per universe; multi-universe rigs merge.
- Decode in the browser with the patch + fixture channel maps: colour (RGB / W / A / UV mixed to a screen colour — `colourmix`), dimmer and strobe where the profile uses them, pan / tilt 16-bit, pt_speed, pixels.
- **Head travel**: real heads take time to get there. Each drawn head slews toward its DMX pan / tilt at the type's `move_speed` scaled by the pt_speed channel (rule 7 direction: MHL36 0 = fastest). Toggle **Real travel / Instant**. Shows "moving while lit" problems the 2D view hides.
- **Strobe**: drawn as real flashes at the channel's rate, capped at the view fps; a **Reduce flashing** setting (default on for phones) shows strobe as a steady 50 % with a strobe badge.
- **Smoothing**: frames arrive at the feed rate; colours and positions are interpolated one frame behind so 30 fps drawing looks smooth. Drum hits (rule 2 sends a frame immediately) are pushed to the view immediately, not on the next tick.
- Beam crossing a room zone is drawn red and raises a view warning — it should never happen (rule 8); if it does it's a bug to report.
- Honest limits shown in the ⓘ: no gobos / prisms / colour-wheel optics in v13 (colour wheel = flat colour), no shadows between lights, brightness is relative not photometric.

## 8. Frame feed
- New stream for the view only: `GET /api/frames3d` (server-sent events), sent only while at least one 3D window is open and visible.
- Payload per frame: `{t, u: {<universe>: <512 bytes base64>}, haze, master, drum, blackout}`; sent on change, 20 Hz cap (setting 10 / 20 / 40), plus immediate send on a drum hit. Heartbeat as the main feed.
- Static data once per rig load: `GET /api/view3d` → stage, place3d (seeded + flags), fixture type sizes / beams / channel maps, calibration poses, zones, points, props, saved cameras. Refetched on a store write.
- The plan must say whether `js/frames.js` / the Monitor page's DMX feed can be reused instead of a new stream.
- **Engine first**: snapshot copy only, no locks held while encoding; if the web thread falls behind, frames are dropped, never queued. Test: 40 Hz tick jitter and DMX fps unchanged with three 3D windows open.

## 9. Renderer
- **three.js**, vendored as one ES module file under `web/static/js/vendor/` (MIT, licence file beside it, listed in the installer's third-party notices). No other new dependency. Loaded only by `/3d`. Plan to state the pinned version and file size.
- Modules: `js/view3d/main.js` (window entry), `scene.js` (room, lights, props), `models.js` (per-kind meshes, instanced), `beams.js` (cone meshes, additive, soft-edge shader, depth-fade where they meet surfaces), `pools.js` (beam / plane ellipses as decals), `decode.js` (universe → per-light state), `camera.js`, `setup.js` (item 5), `toolbar.js`. `js/stagegeo.js` supplies beam direction so 3D and the 2D beam layer agree.
- Real GPU lights only where they pay off: one spotlight per moving head on **High** (lights props properly); everything else is glow + cones + decals. No shadows.
- **Quality**: Low (lenses + pools, no beams' soft shader, 20 fps) / Medium (default: beams, pools, 30 fps) / High (prop lighting, bloom, 60 fps) / Auto (drops a level when frame time > 25 ms for 2 s, climbs back after 10 s clear).
- Drawing stops when the window is minimised or hidden; resumes on show. One WebGL context per window.
- Budget: Full rig (16 lights, 32 pixels) at Medium ≥ 30 fps on the gig laptop's integrated graphics, full screen on a 1080p second screen; 200 lights / 1,000 pixels ≥ 20 fps at Low (general-use target).

## 10. Using it
- **Select**: click a light = selected, and the main window's Layout / scene editor selection follows (and the other way round — item 2 link); hover = id, type, address, current colour / pan / tilt.
- **Aim by clicking the room** (calibrated heads, show stopped, not gig lock): pick heads → click the floor / wall / a prop → `aim {x, y, z}` (v9). Shift-click = save as a stage point.
- **Follow target**: with Follow running, drag the target on the floor in 3D (same as the Live page drag).
- **Stage points and room zones**: drag points on the floor; drag zone box faces to resize. Same data and rules as the v9 wizard steps 6–7; edits refused under gig lock.
- **Preview without the rig**: the app in simulator mode (`null` output) feeds the window exactly the same way — Autopilot, scenes, `preview_look`, step editor all show in 3D while you work in the main window. Banner "Simulator — no DMX output" so it's never mistaken for live.
- **Screenshot** button → PNG (view as shown, optional rig name / look name caption).

## 11. MCP / API
- `get_view3d {rig}` → stage, room, place3d (with confirmed flags), props, cameras, type sizes / beams, and whether a 3D window is open.
- `set_place3d {positions: {<fixture>: {at, pose, face, tilt}}, confirm}`; `save_prop` / `delete_prop`; `set_room {ceiling, walls, width, depth}`.
- `open_3d {camera}` → opens / focuses the 3D window on the app's machine (desktop app only; a browser session returns "open it from the 3D button").
- `snapshot_3d {camera, width, height}` → PNG of the current look, so Claude can check a look by eye. Rendered by the open 3D window (the server asks it and returns the image); with none open it returns "open the 3D window" (or call `open_3d` first) — no hidden renderer in v13.
- `save_fixture_type` accepts `size_m`, `beam_deg`, `lens`, `move_speed`.
- All writes refused under gig lock; reads, `open_3d` and `snapshot_3d` allowed.

## 12. Tests
- **Geometry**: JS beam endpoint vs `stagegeo.py` for 200 random poses / pan / tilt — within 1 cm at 10 m. Pool ellipse centre = beam / plane hit.
- **Decode**: golden frames → per-light colour / pan / tilt equal to the engine's own per-fixture values (kick B/G/R order, LCB803 pixel channels, 16-bit pan / tilt, U'King colour only).
- **Seeding**: Full rig seeds 15 lights (no haze light), x matches the layout through the centrelines, all flagged not confirmed; a calibrated head ignores `place3d`.
- **Window**: the 3D button opens one window and a second press focuses it (no duplicate); size / position / camera / full-screen come back after a restart; a saved screen that's gone falls back to the main screen; closing the main app closes it; closing it stops `/api/frames3d` within 1 s; the main window never loads three.js (network log).
- **UI (Playwright, software WebGL, on `/3d`)**: loads; light count = patch; set bar_1 px1 red → the pixel at its projected screen position is red, px2 black; MASTER off → every lens black but the kick; camera presets land; Setup drag writes `place3d`; gig lock = no edits; selection in one window shows in the other; no network requests off-host (offline); no hard-coded strings.
- **Rule checks, both profiles**: window open / closed → identical DMX frames (viewer changes nothing); haze state untouched by the view's haze model.
- **Performance**: item 8 engine test; item 9 budgets; minimised window draws 0 frames.
- **Fallback**: WebGL disabled → message + link to the 2D view; killing the 3D window's renderer leaves the main app and DMX running.

## 13. Parts (one branch and PR each, stacked)
- **A — data**: `place3d`, `props`, `room`, type fields, seeding, format bump, `get_view3d` / `set_place3d`, tests. No UI.
- **B — window and static scene**: `/3d` page, pop-out from the desktop shell and the browser, 3D button / menu / Ctrl+3, saved window state, full screen, vendored three.js, room, models at their places, cameras, overlays, labels, quality levels, fallback.
- **C — live light**: frame feed, decode, lens glow, wash spill, status strip, simulator banner.
- **D — heads and beams**: pan / tilt from calibration or approximate, travel, beams, pools, haze model, zone-crossing warning.
- **E — setup and interaction**: Setup mode, props, select / hover and the link to the main window, click-to-aim, point / zone / Follow drag.
- **F — extras and docs**: extra windows, always on top, reopen with the app, auto-orbit, screenshot, `open_3d` / `snapshot_3d`, manual page `docs/manual/3d-view.md`, ⓘ texts, `get_guide` 3D section, CHANGELOG, SCOPE.

## Acceptance (on the rig)
- 3D button → window opens; dragged to the second screen and made full screen, it comes back there after an app restart.
- Rig set up, calibrated, 3D beside it: both MHL36 beams in the view land within ~20 cm of where the real ones land on the floor at the kit and at stage front.
- Every bar segment, wash, par and the kick in the view matches the real light's colour and on / off for every Colour FX in the bank (60 s each), including DRUM mode hits with no visible lag.
- MASTER off: view dark except the kick; BLACKOUT: view dark except as rule 3 allows.
- At home, no rig: Autopilot LOW / MID / HIGH watchable in the 3D window from the Audience preset in simulator mode, while the main window is used normally.
- Autopilot running a gig-length soak with the 3D window open full screen: DMX fps and tick jitter the same as with it closed.

## Seed for the Full rig (x from the layout, centre 16.5; y / z are guesses — measure and correct)
| light | x m | y m (from stage front) | z m | pose |
|---|---|---|---|---|
| bar_1 / bar_2 / bar_3 / bar_4 | −3.75 / −1.25 / +1.25 / +3.75 | 1.5 | 0 | standing |
| mh_a / mh_b | −2.5 / +2.5 | 3.0 | 1.8 | upright (calibration replaces) |
| wash_l / wash_r | −2.5 / +2.5 | 0.6 | 0 | floor |
| uking_l / uking_r | −0.625 / +0.625 | 2.0 | 0 | upright |
| par_1 / par_4 | −2.5 / +2.5 | 2.6 | 0 | floor |
| par_2 / par_3 | −0.75 / +0.75 | 3.0 | 0 | floor |
| kick | 0 | 2.6 | 0.3 | kick |

## Decisions (30/11)
- 3D is a pop-out window only: no 3D page inside the main app, no 2D | 3D switch on the Live page.

## Open items (assumed answer first)
1. Renderer: three.js vendored (assumed) or hand-written WebGL with no dependency.
2. Spatial effects keep using the 2D layout (assumed); using `place3d` for effects is a later brief.
3. `snapshot_3d` needs the 3D window open (assumed); a headless renderer is a later option.
4. Props: simple shapes only (assumed); no model import (glTF) in v13.
5. Kick drum logo image on the kick head: on, using the band logo file from the rig folder (assumed) or plain disc.
6. Real figures needed: MHL36 and U'King beam angle and full-travel times, LCB803 length, StarColor 72 / SlimPar 35 beam angles, and the measured position / height of every light at a normal setup (table above).
7. Room: back wall only + ceiling 3.0 m (assumed default) until set per venue.
8. Desktop app: how the shell opens the second window (pywebview second window assumed) — plan to confirm it shares the login / PIN session and gets GPU acceleration.
