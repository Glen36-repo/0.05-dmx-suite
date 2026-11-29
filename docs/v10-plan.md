# v10 build plan (29/11/2026)

Brief: `docs/v10-brief.md`. Base: `v9-f-views` (f2a7ca1, top of the v8 / v9 PR stack #23–#32: v7 + v8 + v9). One branch `v10-build`, one PR aimed at `v9-f-views`. One commit (or a few) per brief item, tests in the same commit.
Rules unchanged: colour only, never haze (5), MASTER owns on/off (1), head limits / zones at output (8), no background glow (4). Every rule keeps its tests under both profiles (`tests/rulecheck.py`).

Baseline on `v9-f-views` (29/11/2026): `pytest` 2012 passed, 2 skipped (with the Playwright browser tests); `ruff` and `mypy` clean.

## Step 1 — how the simulator draws DMX today (brief item 5, open item 1)

Read before changing anything. **Confirmed: DMX values are painted straight to the screen as sRGB.**

- `App.fixture_view()` (`dmx_suite/app.py`, the `fixtures` list in the 10 Hz `/api/events` snapshot) reads each fixture's channels back out of `engine.frames` (the DMX that was sent) and builds a hex colour per light / pixel:
  - per emitter: `e = DMX / 255`;
  - `r = red + white + amber + 0.4·uv`, `g = green + white + 0.6·amber`, `b = blue + white + uv`;
  - × the fixture's dimmer channel (`dim = DMX / 255`, 1 with no dimmer);
  - `#rrggbb = round(min(1, c·dim) · 255)` — i.e. the DMX fraction is used **as the sRGB-encoded screen value**.
- Every on-screen fixture swatch uses that hex as-is:
  - Layout / Live simulator: `LightGrid.update()` (`web/static/js/grid.js`) sets each cell's `fill` to it (black → empty cell, background shows).
  - Stage beams: `grid.js drawBeam` and `stagelayer.js` stroke with it.
  - Heads page live dot: `views/heads.js` `pt.style.background = f.colour`.
  - Colour wheel "from fixture": `colourwheel.js` `setHex(f.colour)`.
- No curve anywhere: the engine writes `_byte(level · scale)` (`rules._write` / `_byte`), linear.
- So a 50 % DMX LED (≈ 50 % light on a PWM LED) is drawn as sRGB 128 ≈ 21.6 % screen light; 25 % → 5.1 %; 10 % → 1.0 % (the sRGB EOTF, ≈ value^2.2). That matches the rig report (dim parts much brighter on the real lights). No glow: a dim cell on the dark-grey page background is nearly invisible.

Fix (item 5): the server keeps the DMX, the display chain becomes DMX → fixture light curve (item 2) → linear light → sRGB OETF → hex, plus a `light` value (0–1) per light / pixel for the glow; the browser applies display gain in linear light (decode → ×2^gain → encode), per screen.

## Defaults for the open items (no stop to ask)
| # | Open item | Default used |
|---|---|---|
| 1 | Simulator mapping | Confirmed above (raw DMX as sRGB) |
| 2 | Saved darkness values | **Converted on load** so existing shows look the same as v9: format 9 → 10 step, `d_new = 1 − √(1 − d_old)` (exact for the default exponent 2.0: v9 lit 1 − d_old = v10 light (1 − d_new)²). Applies to `autopilot.darkness`, `set_darkness` (plain and `value`), `darkness_auto` min / max |
| 3 | Fixture menus / own curves | All shipped types `light_curve: linear`, `fixture_curve_mode` left empty. **Flag for on-rig tuning** (check MHL36, LCB803, SlimPar 35, StarColor 72, U'King menus) |
| 4 | Glow strength | Moderate default (`glow: 0.5` of the max bloom). **Flag for on-rig tuning** |
| 5 | Bar orientation / bottom end | From the layout: each bar's own pixel line (placement `rot`, `reverse`, pixel shape) gives the direction; "bottom" = the pixel end lower on the layout (larger y) for a bar that runs up / down, the left end for a bar that runs across. No fixed assumption |
| 6 | Drum-to-band mapping | Fixed as in the brief (kick → low, snare / toms → mid, hats / cymbals → high), stored as a table in `effects/soundbars.py` (`DRUM_BANDS`) and as an FX param, so it can move to per-kit later |
| 7 | Branches | As the brief: build on `v9-f-views`, PR aimed at it |
| 8 | Static spells by hand too? | Not blocking. Hand Ride picks are whole new looks (crossfade as now, capped); the carry-over fix covers Autopilot layer changes and a hand pick that keeps the same Colour FX |
| 9 | Override MIDI target | Not blocking; built to the brief, generic test (PC + note + CC to a named port) |
| 10 | Fire palettes | Not blocking; tests use red / orange / amber, blue / green / pink and one-colour palettes |

## Conflicts with SCOPE.md / code (brief wins; SCOPE updated in the same commit as the change)
| SCOPE / code today | Brief | Change |
|---|---|---|
| `layout: <fid>: shape` = how a pixel light's pixels are laid out (row / ring / grid, v4) | Item 10: `shape` = Circle / Square | New key **`cell: circle | square`** for the look; `shape` keeps its v4 meaning (no format break). `size` as the brief |
| Darkness: lit = look lit × (1 − darkness) (v6) | Item 7: perceived | lit = look lit × (1 − darkness)^exponent (2.0); saved values converted (open item 2) |
| Output linear, one `_byte()` per channel | Items 1, 3, 4 | One curve at output in `rules.py` (after colour mix, before the frame); Linear = byte-identical |
| `replay()` drops `ride` mode to the static look | Item 12 | Rebuilds the current Ride / Autopilot pick |
| Every Autopilot change = new scene + crossfade | Item 12 | Same Colour FX carries its clock; palette-only change blends colours inside one render |

## Show file format change (9 → 10)
Bump `FORMAT` to 10 (`dmx_suite/versions.py`). Steps: rig 9 → 10 converts saved darkness (open item 2); other kinds no-op (restamp). Everything else is additive (missing = v9 behaviour).

Fixture type (`fixtures.yaml`):
```yaml
types:
  lcb803:
    light_curve: linear            # linear | square | s_curve | [0, 4, 10, ..., 100] (custom, 2-11 points, %)
    light_curve_backup: square     # previous curve, kept by the match wizard (Undo)
    fixture_curve_mode: ""         # the fixture's own dimmer-curve menu setting, for people (item 2)
    output_curve: linear           # linear | square | log | s_curve | [points]
    min_on: 0                      # %, below it the level outputs 0 (item 4)
    look: {size: 1.0, cell: square}   # layout default (item 10)
```
Rig (`rigs/*.yaml`):
```yaml
curves: {lcb803: {output: square}}         # per-rig output curve override (item 3)
layout:
  bar_1: {x: 4, y: 6, size: 1.5, cell: circle}   # item 10 (missing = 1x and the type's cell)
autopilot:
  darkness_exponent: 2.0                   # item 7, advanced
  crossfade_cap_s: 2.0                     # item 12 static spells (or 1 bar, whichever is shorter)
  crossfade_cut_on_beat: false
```

## Order of work (and files touched)

**1. Item 12 early fixes** (other items depend on them)
- 1a **FX go static**: `autopilot._play` / `app.ride_play` know the last pick; a change that keeps the same Colour FX (palette, move, darkness, Feel only) builds the new scene with the old player's clock (`ScenePlayer(start=old.start)`, same beat phase); same FX + new palette = one render whose colours blend old → new (`ScenePlayer.blend_from`, palette mix inside the effect's colour list), never `Crossfade` of two renders; move-only / darkness-only leave the colour layers as they are; a Colour FX change crossfades, capped at `min(crossfade_cap_s, 1 bar)` or cut on the beat. Diagnostics: `autopilot_status` gets `crossfade` (running, left), per-layer FX clock, share of time in crossfades. Files: `app.py`, `autopilot.py`, `scenes.py`, `fade.py`, `showctl.py`, `claude_tools.py` (status).
- 1b **Editing an FX turns the Autopilot off**: `App._edit_fx` (and every write that only changes `autopilot:`) applies the new config live (`autopilot.cfg`, `darkness.configure`) without a rig swap / replay; `showctl.replay()` handles `ride` (rebuild the current pick on the new rig via a hook, never `on_manual`). Files: `app.py`, `showctl.py`.

**2. Item 1 Intensity pipeline** — new `dmx_suite/intensity.py` (curves: linear, square, log, s_curve, custom points; `apply(curve, x)`, `inverse`, `srgb_encode/decode`), documented chain in its docstring and SCOPE. `rules.py`: the emitter / dimmer write goes through `intensity.out(fx, level)` once, after colour mix, before head limits and the frame; RGB(W/A): one factor for all colour channels (hue kept: the curve is applied to the fixture's peak emitter level and the others scaled by the same ratio); flash levels go through it (full = full).
**3. Item 2 Fixture light curve** — `fixtures.py` `light_curve`, `light_curve_backup`, `fixture_curve_mode`; parse / validate; OFL import default linear.
**4. Item 3 Output curve** — `fixtures.py` `output_curve` + rig `curves:` override (`rig.py`), `Rig.output_curve(fid)`; Rig page (Fixtures view, type row) dropdown + small SVG curve graph (`views/fixtures.js`).
**5. Item 4 Low-end** — 16-bit for curved output where `<role>_fine` exists (new `red_fine` … roles allowed), 8-bit + non-linear warning (`rig` problems + Rig page), `min_on`.
**6. Item 5 Simulator** — `app.fixture_view` display chain + `light`; new `web/static/js/light.js` (sRGB, gain); `grid.js` glow (SVG blur filter, follows size / shape later), Dark room toggle (default on), Display gain slider on the Live page (localStorage, per screen); Heads page dot and beams use the same colours.
**7. Item 7 Perceived darkness** — `darkness.py` `lit_for(d, exponent)`; `scenes.ScenePlayer` uses it; `autopilot` intensity moves; `versions.py` FORMAT 10 + conversion (open item 2); light curve used for the mean light of partial (soft-edge) levels.
**8. Item 6 Match wizard** — `dmx_suite/curvematch.py` (session: steps 10 / 25 / 50 / 75 %, fit custom points, save with backup); app `/api/curves/match`; Rig page Match dialog. Show stopped, not under gig lock.
**9. Item 8 Fade test page** — `dmx_suite/fadetest.py` (ramp / steps over the engine like the calibration aim light: through the rule layer, MASTER rule 1); new view `views/fadetest.js` (swatch, curve graph with moving point).
**10. Item 9 MCP / API** — `list_curves`, `set_curve`, `set_min_on`, `fade_test`, `match_start`, `match_set`, `match_save` (`claude_tools.py`, `mcp_server.py`, `web/server.py`); gig lock refuses writes.
**11. Item 10 Layout size / shape** — `rig.Placement.size`, `.cell`; type `look:` default; `grid.js` draws circles / squares at size (bars: whole bar scaled, each segment shaped); layout editor slider + drag handle, multi-select; Rig page type default; `set_fixture_look` tool; read-only under gig lock.
**12. Item 11 Sound bars** — new `dmx_suite/effects/soundbars.py` (`SoundBars`), bank item `sound_bars` in `fxbanks.py` (colour bank, layout); bars = bands left → right; drum bus drive / tempo random / free random; peak hold; gradient across / up; non-bar lights one cell (option exclude); FX panel params (direction, decay, peak hold + time, sensitivity, gradient).
**13. Item 12 rest**
- Effects (`effects/v8colour.py`, `effects/matrix.py`, `effects/ride.py`, `fxbanks.py`, new helper `effects/barline.py` for "a bar's own pixels, bottom → top"): Stack, Ripple, Radial, Directional sweep Cycle, Fire heat model, `period_s` on every timed Colour FX.
- Kick light (`rules.py` exempt branch, `fxbanks.compose` kick layer, `rig.kick_colour` default): hold last colour on black, no white-only accents.
- Calibration (`views/calibrate.js`, `calibration.py`, `app.py`): marks redraw while typing + duplicate names; aim step lights every aimed head at the mark; above-mark / back-wall marks with side view.
- Exclusion zone editor rework (`views/heads.js` Zones, shared editor module `js/zoneedit.js`, `stagelayer.js` room zones; `zones.py` scope / copy; auto-save + undo).
- Override MIDI (`views/override.js`, `busk.py` / panels parse, `app.py` `midi_send`, loop guard).
- Scene tiles (`views/shows.js`, `views/scenes.js`, `style.css`; other tile grids).
- Between songs builder (`views/autopilot.js`, `autopilot.py` `between.look` / `walk_on` / `walk_off`, preview).
**14. Docs** — CHANGELOG, SCOPE (decisions + rows), manual (`intensity.md` new, `layout.md`, `auto-show.md`, `heads.md`, `calibration.md`, `override.md`, `shows.md`), CLAUDE.md phase list, `get_guide`, `docs/v10-rig-test.md`.

Front-end-only parts of item 12 (calibration, zone editor, Override MIDI, scene tiles, between-songs builder) touch separate files from the engine work and are built alongside on their own branches, then laid onto `v10-build` in the brief's order before the PR.

## Risks
1. **Byte-identical Linear output** (acceptance): the curve path must be skipped for Linear with no `min_on` and 8-bit — guarded by a golden test over every bank item and the shipped shows (DMX before / after).
2. **Hue through curves**: per-channel curves shift hue; applying the curve to the peak and scaling the rest keeps the ratio. Test: RGB fade to black keeps r:g:b within 1 DMX step.
3. **Clock carry-over** changes when effects restart; anything that relied on "new pick = phase 0" (tests, step scenes) must still restart on a real Colour FX change. Beat-phase test.
4. **Darkness conversion** runs once on upgrade; a v10 app reading a v9 rig converts, a v10 rig is never converted twice (format stamp). Test round trip.
5. **Display gain / glow are screen-only**: never reach DMX. Test: frames identical with and without simulator settings.
6. **Replay in ride mode** must not fight the Autopilot's own timers (no double change). Test: edit during a staggered run, pick unchanged, timers unchanged.
7. **Zone editor auto-save** writes the rig on every drag end; rate-limited, backed up, undo stack client side; gig lock stays read-only.
8. **MIDI loop**: our own sends never re-enter the router (port + message fingerprint ignore window).
9. Size of the change: one PR; commits per item so it can be reviewed in order.

## Tests (per item)
- **12a static spells**: palette-only / move-only / darkness-only changes keep the Colour FX clock (frame at t+Δ equals the uninterrupted render's colours with the new palette); same FX + new palette never builds a `Crossfade`; FX change crossfade ≤ cap and ≤ 1 bar; cut-on-beat; status shows crossfade + share; 10 min staggered run spends ≤ cap × FX changes in crossfades.
- **12b live edit**: FX settings / priority / palette settings / timing edits with the Autopilot on: still on, same pick, no `on_manual`; rig edit (fixture address) with the Autopilot on: still on, current pick rebuilt; hand-picked Ride look survives a rig edit; a real hand pick still turns it off.
- **1 pipeline**: Linear = byte-identical goldens (every bank item, shipped scenes / shows, both profiles); curve applied once (rules only: grep test that no effect imports `intensity`); RGB hue kept through a fade; flash at full = full.
- **2 light curve**: parse / validate (names, custom 2–11 points, monotonic, 0–100); default linear; never changes DMX.
- **3 output curve**: square = level² on DMX; per-rig override wins; log / s-curve endpoints 0 → 0, 1 → 1, monotonic; Rig page dropdown saves (UI test).
- **4 low end**: 16-bit colour where `_fine` channels exist (value split hi / lo); 8-bit + curve warning; `min_on` → below it exactly 0, above it unchanged; no-glow rule with min_on.
- **5 simulator**: 50 % DMX on a linear LED → hex ≈ sRGB(0.5) = #bcbcbc; light curve square → sRGB(0.25); `light` field; gain ±1 stop in JS (UI test); dark room default on; DMX unaffected.
- **7 darkness**: slider 50 % → mean light ≈ 25 % of undarkened (exponent 2), exponent setting; kick exempt; v9 rig upgrade converts so v9 and v10 lit match (≤ 1 %); MASTER / flash / limits unaffected; rulecheck both profiles.
- **6 match**: session flow; fit from 4 slider values to custom points (monotonic, 0 / 100 ends); save keeps backup; undo restores; gig lock / show running refused; only that fixture lit (rule 4), MASTER rule 1.
- **8 fade test**: ramp value at t; steps; through the rule layer (MASTER off → dark under 0.05 profile); stop restores.
- **9 MCP**: each tool round trip; gig lock refuses writes.
- **10 layout look**: parse / validate size 0.5–3, cell; missing = unchanged (v9 rig loads identical); type default + per-fixture override; multi-select set; gig lock read-only; UI: drag handle and slider change the drawing on layout / live.
- **11 sound bars**: band order by layout x; cells above level exactly 0; kick hit raises low bands, cymbal high; decay falls cell by cell; peak hold; tempo mode moves each beat; free mode moves; gradient across / up; non-bar one cell / excluded; colour only, no pan / tilt writes; rulecheck both profiles; can_run needs bars.
- **12 effects**: Stack per bar along its own pixels (horizontal and vertical bars), evenly spaced cells, drop time in beats × speed, bar offsets differ, darkness → gaps; Ripple start on a unit, circular distance, radius to farthest, width ≥ spacing, full until last 30 %; Radial distinct rings on black, ranked distance, beats; DirFill Cycle order / random never repeats, clear follows direction; Kick never white / black from FX across every colour item, holds last colour, `kick_colour` default = palette colour 1; Fire heat walk, ramp vs non-ramp palettes (no grey blends: every output is a palette hue × level), climbs bars, one-colour flicker; every timed colour bank item reacts to the speed fader.
- **12 UI** (Playwright): calibration marks move while typing, focus kept, duplicate name blocks Save; aim click lights all aimed heads; above / wall marks drawn; zone editor tools, handles, typed values, shape switch, keys, auto-save + undo, copy to; Override MIDI button / fader sends (LogDriver MIDI out), test button, unplugged warning; scene tiles: name width ≥ tile width − padding, buttons visible at 1280 and 390 px; between-songs builder saves a `look` pick, preview.
- Full suite + `ruff` + `mypy` before every push.

## Changes on build
(filled in as the build goes)
