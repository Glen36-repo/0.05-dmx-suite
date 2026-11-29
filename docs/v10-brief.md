# 0.05 DMX Suite — v10 brief (28/11/2026)

Repo: Glen36-repo/0.05-dmx-suite. Saved as `docs/v10-brief.md` on branch `v10` (briefs only, like `v8` / `v9`). Code base: `v9-f-views` (top of the v8 / v9 PR stack) — start once v8 / v9 testing is done.

Scope: **intensity curves** — make the simulator show what the lights actually do, let fades look even on the real rig, make Autopilot darkness work in perceived brightness, set fixture size and shape on the layout (item 10), add a Sound bars colour FX (item 11), and fix the bugs and gaps found testing v8 / v9 on the rig (item 12). Plan before writing code (`docs/v10-plan.md`, same style as v7–v9). Rules unchanged (colour only, never haze, MASTER owns on/off, head limits always enforced at output — rule 8, no background glow: lights not in an effect are fully off).

Background (28/11):
- On the rig, fades and dull parts look much brighter on the real lights than in the simulator.
- Likely cause: the simulator paints the DMX value straight to screen as an sRGB colour. Screens are non-linear (light ≈ value^2.2, sRGB) while PWM LED fixtures are close to linear, so 50 % DMX shows as ~22 % light on screen vs ~50 % on the fixture; 25 % → ~5 % vs 25 %; 10 % → ~0.6 % vs 10 %.
- The eye is non-linear too (square law: perceived ≈ √light), so on the real rig linear fades sit bright for most of their travel and drop off fast near black ("dead travel" at the top).
- Not yet confirmed in code: how the simulator maps DMX to screen colour. **Plan step 1 — read and report this before changing anything.**

---

## 1. Intensity pipeline (one place, documented)
- Define the chain once and use it everywhere (output, simulator, Stage view, Heads page swatches):
  `engine level (0–1) → darkness / effects / colour mix → output curve → DMX (8 or 16-bit) → [fixture's own light curve] → light`
- The output curve is applied **once**, at output, after Autopilot darkness, fades, effects and colour mixing, before head limits and the DMX frame. Nothing upstream applies its own curve.
- RGB(W/A) colour: the curve scales all colour channels of a fixture together so hue is kept (no hue shift through a fade).
- Drum flash / MASTER-off strobe: flash levels go through the same curve (full = full, so no change at 100 %).

## 2. Fixture light curve (what the fixture does)
- New per fixture **type** setting in `fixtures.py`: `light_curve: linear | square | s_curve | custom` (custom = up to 11 points, 0–100 %). Default **linear** for LED types.
- Used by the simulator to show real light output; not sent to the fixture.
- Fixtures with their own selectable curve (menu or channel): note it in the type (`fixture_curve_mode`) so the type's `light_curve` matches the menu setting. Check the MHL36, LCB803, SlimPar 35, StarColor 72 and U'King menus / manuals.

## 3. Output curve (what the software sends)
- Per fixture type, with a per-rig override: **Linear (default)** / Square law / Log / S-curve / Custom.
- Default Linear everywhere so v9 shows output exactly as before.
- Square law = DMX = level² (on a linear LED gives an even-looking fade).
- Settings: Rig page → fixture type row → Output curve dropdown with a small curve graph.

## 4. Low-end resolution
- Where a fixture has fine (16-bit) dimmer or colour channels, use them for curved output.
- 8-bit only + non-linear curve: warn on the Rig page (few steps near black, fades may step).
- **Minimum on** per fixture type (default 0): any computed level below it outputs 0 — a fade goes to true black rather than flickering at 1–2 DMX. Respects the no-background-glow rule.

## 5. Simulator display correction
- Simulator and every on-screen fixture swatch: DMX → fixture light curve (item 2) → linear light → sRGB encode (proper sRGB OETF, not raw DMX) → draw.
- **Glow**: lit fixtures get a soft bloom proportional to light output, so a dim light in a dark room reads as lit.
- **Dark room** background option (near-black stage) — default on.
- **Display gain** slider (−1 to +1 stop) on the simulator page for different screens / ambient light; saved per laptop, not in the rig.

## 6. Match wizard (fit the display to the real lights)
- Rig page → fixture type → **Match**. Show stopped, not under gig lock.
- One fixture of that type to white (or a chosen colour) at 10 / 25 / 50 / 75 %, all others off.
- At each step, adjust a slider until the on-screen swatch matches the real light; **Next**.
- Fits the type's `light_curve` (custom points) and saves it to the type. Undo = previous curve kept as a backup.

## 7. Perceived darkness (Autopilot)
- Autopilot **Darkness** and the light / dark slider (v6 / v7 Manual and Auto modes) now work in **perceived brightness**: slider at 50 % looks half as bright, not half the light.
- Darkness still puts black into the effects (patchy, not a dimmer). The amount of black is chosen so the scene's mean light output = perceived² (square law). Exponent configurable in advanced settings (default 2.0).
- Applies to darkness min / max points (Auto mode) and any Autopilot intensity moves.
- Uses the fixture light curve (item 2) to work out light from DMX, so it stays right if a type's curve changes.
- MASTER, drum flash and head limits unaffected.

## 8. Fade test page
- Per fixture (or type): 0 → 100 % → 0 ramp over a set time (default 8 s), and steps at 10 / 25 / 50 / 75 / 100 %.
- Simulated swatch beside the fixture name, so screen and real light can be compared live.
- Shows the curve in use (output and light) with the current point moving along it.

## 9. MCP / API
- `list_curves` — every fixture type's light and output curve, minimum on, fine-channel status.
- `set_curve {type, light | output, curve, points?}`, `set_min_on {type, value}`.
- `fade_test {fixture | type, mode: ramp | steps, seconds}`.
- `match_start {type}`, `match_set {step, value}`, `match_save`.

## 10. Layout — fixture size and shape
- Each fixture on the layout gets **Size** and **Shape** settings, used wherever the layout is drawn (layout editor, Stage view, simulator, Heads page map).
- **Size**: scale 0.5–3× (default 1×), slider plus drag handle on the selected fixture in the layout editor.
- **Shape**: Circle / Square.
- Default per fixture type (Rig page → type row), with a per-fixture override; multi-select on the layout sets several at once.
- Bars (e.g. LCB803): size scales the whole bar; shape applies to each segment cell, bar stays in a line.
- Glow (item 5) follows the shape and size.
- Saved per rig: `layout: {<fixture>: {..., size, shape}}`; missing = 1× and the type default (existing layouts look unchanged).
- Under gig lock: read-only.
- MCP / API: `set_fixture_look {fixture | type, size?, shape?}`.

## 11. Colour FX — Sound bars (EQ meter)
- New Colour FX in the Colour bank: the rig looks like a jumping graphic-EQ display.
- Each bar fixture (e.g. LCB803) = one band. Its segment cells light from one end up to the band's current level; cells above the level are fully off (no background glow).
- Band order follows the layout, left → right = low → high.
- Level per band jumps up on a hit, then falls back cell by cell (decay). Optional **peak hold**: the top cell stays lit briefly, then drops.
- Drive (no audio input — uses what the suite already has):
  - Drum hits (v6 drum MIDI): kick → low bands, snare / toms → mid, hats / cymbals → high; hit velocity sets jump height.
  - No drum hits: tempo-synced random levels each beat, with small random wobble between beats.
  - No tempo: free-running random.
- Colour: gradient across the bands from the active palette (like cyan → blue → purple → magenta). Option: gradient up each bar instead (classic green → yellow → red meter).
- Non-bar fixtures (pars, heads): one cell; brightness steps with its band level and colour comes from the gradient. Option to exclude them from the FX.
- FX panel settings (v8 item 14 panel): direction (from bottom / top / centre-out), decay speed, peak hold on/off + time, sensitivity, gradient mode (across / up).
- Colour only — no movement. Goes through darkness (item 7), output curve (item 3), MASTER and head limits like every other FX.
- Simulator draws it with the layout size / shape (item 10), so it looks like the EQ display.

## 12. Bugs from v8 / v9 testing (on the rig, 29/11)
Code refs per bug (read on branches `v8-d-colour-fx`, `v8-e-flash`, `v9-b-wizard`, `v9-e-room-zones`, `v9-f-views`). Fix in v8 / v9 if they're still open, otherwise here.

**Stack**
- Each pixel bar is its own stack, along the bar's own pixels (its own top / bottom — v8 item 11), whatever way it's mounted. Today it stacks by layout height over 4 fixed strips, so a horizontal bar fills as one block and a bar crossing a strip edge splits in two.
- Non-bar lights: one stack per layout column, bottom-up by layout height (as the v8 brief says).
- Blocks fall through evenly spaced cells (not every distinct height in the strip, which made drops jump and cycles very long).
- Drop time in beats (follows the tempo) and scaled by the Feel speed fader; today it's a fixed 0.35 s.
- Each bar keeps its own offset so bars don't stack in sync.
- Darkness: shorter hold and longer empty gap rather than black blocks in the pile.

**Ripple**
- Rings start at a random light / pixel on the layout, not a random point (today rings often start in empty space and miss the lights).
- Distance kept to the layout's real aspect (scale by the larger of width / height); today x and y are each stretched to 0–1, so rings are squashed ellipses and a short rig gets its small height differences blown up.
- Ring reaches the farthest light before it ends (radius from the start light to the farthest unit), not a fixed 1.2.
- Ring width at least the typical spacing between lights, so every light the ring passes lights properly (today 0.12 is narrower than the gaps on a sparse rig, so it reads as random dim blinks).
- Brightness: full for most of the travel, fade only over the last 30 % (today it fades linearly from the start, so far lights barely light — and look darker still in the simulator, item 5).
- Settings per the v8 brief: rate, ring speed, ring width; rate and speed follow the Feel speed fader.

**Radial** (looks static)
- Today: one sine wave across the whole radius (count 1), blending between palette colour 1 and colour 2, so every light sits somewhere mid-blend and the rig reads as a slow colour morph, not rings. Distances are scaled to the farthest light, so if most lights sit near the centre they all move in phase and the rig just breathes.
- Default to distinct rings: narrow pulse (width ~0.25) of palette colour on **black** (not colour 2), 2 rings across the rig at once, each ring the next palette colour.
- Spread lights by their ranked distance from the centre (equal distances stay together), so a clustered rig still shows rings travelling out.
- Ring timing in beats (follows the tempo), scaled by the Feel speed fader.

**Directional sweep** (`DirFill`) — direction cycle
- New direction **Cycle**: each sweep takes the next direction from a list, default L→R, R→L, U→D, D→U (in that order).
- Settings: tick which directions are in the cycle (incl. centre out / out to centre); order **In turn** or **Random** (never the same direction twice in a row).
- Each sweep still brings the next palette colour, so the new colour wipes over the old one from the new side (clear `over`); with `wipe` / `back` / `all` the clear follows that sweep's direction.
- Up / down use the layout height over the whole rig; on pixel bars they run along each bar's own pixels (as Stack).
- Default for the bank item: Cycle, in turn.

**Kick light goes white at random** (`rules.py`, rule 3 exempt branch; `fxbanks.compose` kick layer)
- Cause: the kick light gets its own copy of the Colour FX (v7). Whenever that FX puts black on it (chase gaps, Theatre chase off steps, Stack / Rain / Ripple / Random fill empty, Sparkle on a one-colour palette, black pulses), the output falls back to `rig.kick_colour`, which defaults to **white**: `colour = fl.colour if fl and fl.colour else self.rig.kick_colour` — an empty colour `{}` counts as "no colour".
- Fix: the kick light never goes black or white from the FX. When the FX gives black, it **holds its last colour**; it changes colour only when the FX gives it a new (non-black) colour.
- White-only accents (Glitter sparkles, Lightning, Strobe class, snare / cymbal white) never land on the kick light.
- `kick_colour` is only used when there's no look at all (nothing running); default = first colour of the current palette, white only if set.
- Still MASTER-exempt and Darkness-exempt (rule 3); drum flash and Flash FX still skip it.

**Fire** (`effects/ride.py`; wrong on some palettes)
- Today: every light / pixel picks a new random point along the whole palette (sorted dark → bright) 6 times a second and blends to it. With red / orange / amber that reads as flicker; with a palette of different hues (blue, green, pink …) or of similar brightness, each step jumps across the palette, blending through greys — random colour noise, not fire. Nothing rises: every pixel is independent.
- Heat model (Fire2012 style): each unit has a heat 0–1 that flickers as a small random walk (no jumps across the whole range); heat maps to colour through the palette as a ramp, darkest = cool, brightest = hot, with black below a low heat.
- Pixel bars: heat sparks at the bar's bottom and rises along its own pixels, cooling as it goes, so flames climb the bar (own top / bottom, as Stack).
- Palettes that aren't a ramp (adjacent colours, by brightness, more than ~60° apart in hue): each light / bar takes one palette colour and flickers in brightness only, so hues never jump or blend through grey.
- One-colour palette: brightness flicker of that colour (as now).
- Rate and speed follow the Feel speed fader; Darkness gives more dark embers.

**FX work most of the time, then go static** (`autopilot._play` → `ride_play` → `engine` scene + `fade.Crossfade`)
- Cause (from the code, to confirm on the rig): every Autopilot change rebuilds the whole look as a new scene — including the v7 staggered changes that only swap the palette, the move or the darkness. The new scene starts its FX clock at 0, and the engine crossfades old → new by mixing the two rendered looks.
  - Restart: the colour FX jumps back to its start every time any layer changes, so with frequent staggered changes it keeps replaying its first moment.
  - Crossfade of the same FX at two different phases: a chase mixed with itself, offset, averages out to an even wash; rings, sweeps and stacks smear flat. For the whole fade time (long in Low mood) the rig looks static.
  - With staggered layers changing every few seconds and multi-second fades, the rig can spend much of the time in a crossfade.
- Fix:
  - A change that keeps the same Colour FX (palette, move, darkness or Feel only) **doesn't restart it**: the new scene carries over the FX clock (and beat phase).
  - Same Colour FX, new palette: one FX running, its colours blended old → new over the fade — never two renders mixed.
  - Move-only or darkness-only change: the colour layers are left untouched.
  - Colour FX itself changes: crossfade as now, but capped (default 2 s or 1 bar, whichever is shorter), or cut on the beat (setting).
- Diagnostics: Now playing / `autopilot_status` shows when a crossfade is running and each layer's FX clock; the log counts the share of time spent in crossfades.

**Editing an FX or its priority turns the Autopilot off** (`app._edit_fx` → `reload` → `showctl.replay`)
- Cause (confirmed in code, `v8-e-flash`): every FX settings / priority / palette-settings edit saves the rig file and reloads. The rig signature changes, so the app swaps the rig and calls `ctl.replay()`. `replay()` only rebuilds `show` and `scene` modes; anything else — including `ride`, which is what the Autopilot and the Ride page play in — falls through to `select_look()`, which calls `on_manual()`: the Autopilot steps aside and the rig drops to the static base look.
- Same thing happens for any other rig edit made while the Autopilot or a Ride look is running.
- Fix:
  - An edit that only changes the rig's `autopilot:` block (FX settings, priority, variants, palette settings, timing) is applied live: new config to the Autopilot, no rig swap, no replay. The look playing carries on; the change shows from the next pick (or now, if it changes the FX playing — without restarting its clock, see "FX go static").
  - `replay()` handles `ride` mode: rebuild the current pick on the new rig and keep playing; never calls `on_manual()`. The Autopilot stays on, a hand-picked Ride look stays.
  - Only a real hand pick (Ride tile, scene, show, look, pedal) turns the Autopilot off.

**Calibration marks don't move when edited in the table** (v9, `web/static/js/views/calibrate.js`, `marksStep`)
- Cause: the x / y / z inputs update the draft (`oninput: m[k] = +e.target.value`) but nothing redraws the stage drawing; it only refreshes on the next full render (add / remove / save). A full render on each keystroke would rebuild the inputs and lose focus, so that's not the fix either.
- Fix: on each input, redraw only the stage drawing (swap the SVG) from the draft, keeping the table and focus as they are; name edits relabel the mark too.
- Also: the drawing is built with `Object.fromEntries` keyed by name, so two marks with the same name draw as one and save as one — flag duplicate names in the table and block Save until they're unique.

**Aim step: other heads should go to the mark too** (v9, `calibrate.js` `aimStep` / `pick`; app `/api/calibration` `select`)
- Today: clicking a cell (head × mark) selects only that head and sends it to its last pad position (`pos[h]`), not to its saved aim for that mark. Other heads don't move.
- Change: clicking a cell for mark M sends **every head that has a saved aim at M** to that aim, lit, so all aimed heads land on the mark together and a bad aim stands out.
  - The clicked head: to its saved aim at M if it has one, else where it last was; it's the one the pad moves.
  - Heads not yet aimed at M: dark (they'd only add confusion).
  - Same when `next()` moves on to a new mark, and in quick re-cal (`quick_aim`).
- App: `select` takes the mark and lights / positions the aimed heads in one go (head limits still applied — rule 8).
- A head whose saved aim at M is visibly off can be re-aimed by clicking its own cell (overwrites that aim).
- A head that **skipped** M (can't reach it) stays dark when M is selected; its cell shows "skipped" (click to aim anyway).

**Marks step: wall and ceiling marks** (v9, `calibrate.js` `marksStep`)
- Floor-standing heads often can't reach floor marks near them; hung heads can. Marks on the back wall or ceiling give every head at least 3 it can reach. The z column exists, but entering 3D marks by hand is error-prone.
- **Above mark**: pick an existing mark (e.g. M1) and enter a height → new mark with the same x / y and z = height (plumb line or laser up from the floor mark). Named e.g. `M1-up`.
- **On back wall**: enter x and height → y set to the back wall (stage depth from step 1, editable). Named `W1`, `W2` …
- Drawing: wall / ceiling marks shown with their own symbol and height label on the top view; a small side view shows heights.
- Help text: each head needs 3+ reachable marks, not in a straight line, spread wide; suggested set = standard square + 2–3 back-wall marks at about head height.

**Exclusion zone editor — rework, hard to use** (v7 head-pad zones, `web/static/js/views/heads.js` Zones mode; same editor for v9 room zones on the stage drawing)
- Today: one Zones mode where a click can select, move or start a new zone; one tiny resize handle (bottom-right corner, ~6 % of the pad), so a near-miss draws a new zone; circles resize by their box from one corner; no typed values; shape can't change after drawing; nothing kept unless Save is pressed.
- Rework:
  - **Tools**: Select (default) and **Add rectangle** / **Add circle** buttons. Drawing only happens with an Add tool; in Select a click on empty pad deselects — a missed handle never creates a zone.
  - **Handles**: rectangle — all 4 corners + 4 edges; circle — drag the middle to move, one radius handle. Handles at least 24 px on screen whatever the zone size; cursor / highlight shows what a drag will do.
  - **Typed values** in the editor, live both ways: rectangle pan from / to, tilt from / to; circle centre pan / tilt + radius (%, and degrees where the head's range is known; metres for room zones).
  - **Shape switch** rectangle ↔ circle keeping the same bounds.
  - **Keys**: arrows move the selected zone, Shift + arrows resize, Delete removes (with Undo).
  - **Auto-save** each change (backed up as now) with **Undo / Redo** — no separate Save; the editor shows "saved".
  - **Zone list** per head beside the pad: name, Black on / off, scope (this head / all heads of the type / all heads), **Copy to…** other heads, delete.
  - **Live check**: the head's live dot stays on the pad while editing; the beam goes dark as it enters a black zone, as it would in the show.
  - Touch / tablet works the same (pointer events, large handles).
- Room zones (v9, stage drawing in metres) use the same editor and tools.

**Override page: buttons and faders send MIDI** (`web/static/js/views/override.js`, panels.yaml; app `midi_send` / `midi.outputs`)
- MIDI out already exists (Setup > Plugged in: tick MIDI out on a port; `midi_send`, MIDI out monitor) but the Override page can't use it.
- New **MIDI** button type, and a **MIDI** part on every existing button / fader so one press can do lighting and send MIDI:
  - Message: Note, CC or Program change; port (by alias), channel 1–16, number, value / velocity.
  - Button press / let go: Note on → Note off; CC on value → off value (or none); PC on press only. Latch: on value when latched, off value when released.
  - Fader: sends a CC, value scaled to a set range (default 0–127), rate-limited like other fader output.
  - Several messages per button (e.g. PC to the mixer + note to a sampler), sent in order.
- Editor: pick from the MIDI outputs set up in Setup; **Test** button sends it; warning if the port isn't plugged in (button still does its lighting part).
- Sent messages show in Monitor > MIDI out. MIDI in → MIDI out loops guarded (never re-trigger from our own sends).
- Gig lock: buttons play, editing locked, as now.
- MCP / API: panel buttons' `midi:` block in panels.yaml, validated like the rest.

**Scene tiles unreadable** (Shows / Scenes page, scene tile layout + `style.css`)
- Today: the "Preview 10 s" button sits beside the scene name in the same row, so the name is squeezed into a column 1–2 letters wide and cut off ("S… c… (…"); the detail line in brackets is cut the same way. Every tile looks alike.
- Fix (tile layout):
  - Name on its own line, full tile width, up to 2 lines then "…"; full name and details as a tooltip / long-press.
  - Detail line (the bracketed info) underneath, small and muted, one line.
  - Buttons in a row along the bottom: **Play** (primary) then **Preview 10 s**; both always fully visible.
  - Tiles a sensible minimum width (fit 2 lines of a typical name) and the grid reflows to fewer columns rather than squeezing text; same on a phone.
  - The playing scene's tile highlighted; previewing shows a countdown on the Preview button.
- Check the Shows row and other tile grids (palettes, presets, FX banks) for the same squeeze.

**Between songs: generated look can't be edited** (Autopilot page → Between songs, `autopilot.js` `lookSelect` / `readBetween`; `autopilot.py` `between.look`, `walk_on`, `walk_off`)
- Today: the gap look (and walk on / walk off) dropdown offers **Generated** or a saved scene. Generated is fixed in `DEFAULTS` (gap: static white, heads parked on the kit) and can only be changed in the rig YAML — anything else means building a scene first.
- Change: choosing Generated opens a small builder using the bank tiles: **Colour FX**, **Palette**, **Move FX** (incl. none / park on kit), speed and fade (Feel), and a **Static / Moving** switch (Static = Static palette colour FX, heads parked; Moving = the chosen FX). Saved as the `look` pick, as the YAML already allows.
- Same builder for Walk on and Walk off.
- **Preview** button: plays the gap look for 10 s, then back.
- Only FX the rig can run are offered (rig size scaling); colour only, never haze (rules unchanged).

**All bank items**
- Radial, Bars, Gradient sweep and Plasma bank items have no `period_s` in `fxbanks.py`, so the Feel speed fader does nothing on them. Give every timed Colour FX a period the speed fader and tempo act on (check the v8 items too).

## Acceptance (on the rig)
- Simulator vs real at 10 / 25 / 50 / 75 %: after the match wizard, each step judged a close match by eye in a dark room, for LCB803 and MHL36.
- Autopilot fades and dull passages look about as bright in the simulator as on the rig.
- Output curve Linear (default): DMX output byte-identical to v9 for the same show (recorded 60 s comparison).
- Square law on the LCB803 with the fade test ramp: fade looks even top to bottom, no dead travel above 50 %, no flicker or step at the bottom; reaches true black.
- Darkness slider at 25 / 50 / 75 % reads as roughly ¾ / ½ / ¼ brightness on the rig.
- Colour fade on an RGB fixture holds its hue to black.
- Layout: resize and change shape on one fixture, a multi-selection and a fixture type; change shows in the layout editor, Stage view and simulator, survives a restart; a v9 rig file opens unchanged.
- Sound bars: with drums, kick jumps the left bars, cymbals the right, levels fall back smoothly with peak hold; without drums it moves with the tempo; cells above the level are fully off; matches in the simulator.
- Stack: on horizontal and vertical bars, blocks drop smoothly along each bar and pile up from its bottom, bars out of step, follows tempo and speed fader.
- Ripple: rings start on a light, spread as circles over the whole rig, every light they pass clearly lights, fade at the end.
- Radial: clear rings travel out from centre stage (in, with inward on), visible on the rig and in the simulator; speed fader and tempo change the speed.
- Directional sweep on Cycle: four sweeps go L→R, R→L, U→D, D→U, each a new palette colour wiping over the last; Random never repeats a direction back to back.
- Kick light: run every Colour FX for a minute each (incl. Theatre chase, Stack, Rain, Ripple, Sparkle on a one-colour palette): it never goes white or black unless the palette is white; holds its colour through the FX's dark steps.
- Fire: on a red / orange palette and on a mixed-hue palette (e.g. blue / green / pink), flames climb the bars and flicker without jumping across hues or going grey; on a one-colour palette it flickers in brightness.
- Static spells: Autopilot on staggered timing, Low and High mood, 10 min each: colour FX keep moving through palette / move / darkness changes (no jump back to the start, no flat wash); crossfades only when the Colour FX changes, and no longer than the cap.
- FX settings: with the Autopilot running, change an FX's priority, settings, a palette's priority, and the layer timing; the Autopilot stays on and the look keeps playing. Same with a hand-picked Ride look. A rig edit (e.g. a fixture address) also leaves the Autopilot on.
- Calibration marks: typing x / y in the table moves the mark on the drawing as you type, without losing focus; a duplicate name is flagged and Save is blocked.
- Aim step: with 3 heads aimed at M1, clicking any M1 cell puts all 3 beams on M1; the clicked head moves with the pad; heads not aimed at M1, or that skipped it, are dark.
- Marks: add `M1-up` above M1 at 3.2 m and two back-wall marks; they show on the drawing with heights; a floor-standing head calibrated on wall / ceiling marks only lands in the same stage frame as the hung heads (Check step: all beams on one spot).
- Zones: on a tablet and a laptop, draw, move, resize (every handle) and type exact values for a rectangle and a circle; switch shape; copy to another head; Undo; a missed click never makes a new zone; changes survive a restart without pressing Save; room zones work the same.
- Override MIDI: a button sends a PC and a note (on / off) to a set port and channel, a fader sends a CC; all show in Monitor > MIDI out; a lighting + MIDI button does both; unplugged port warns, lighting still works.
- Scene tiles: every scene name readable (2 lines max), detail line under it, Play and Preview buttons along the bottom, on a laptop and a phone; no text squeezed beside a button.
- Between songs: set the generated gap look to a moving Colour FX + palette + Move FX, and another time to Static; stop drumming past the gap: the rig fades to that look; first hit / count-in brings the show back; Preview plays it; same for walk on / off.
- Speed fader changes the speed of every timed Colour FX in the bank.

## Open items
1. Simulator mapping: confirm in code how DMX is currently drawn (plan step 1).
2. Existing shows: perceived darkness makes the same slider setting darker than in v9 (50 % → 25 % mean light, was ~50 %). Convert saved darkness values on load so shows look the same, or leave as is and re-tune.
3. Fixture menus: which rig fixtures have their own dimmer curve setting, and what they're set to now.
4. Glow / bloom strength default — tune on the rig.
5. Sound bars: LCB803 bars mounted vertical or horizontal on stage, and which end is the bottom.
6. Sound bars: drum-to-band mapping above OK, or set per kit in the kit settings.
7. Branches: `v8`, `v9` and `v10` hold the briefs / plans only. The code is the stacked PRs #23–#32 (`v8-a` … `v9-f-views`, open, aimed at `main`), so `v9-f-views` is the latest full build (v7 + v8 + v9). v10's build branches start from `v9-f-views` (or `main` once the stack is merged). `v8-rig-test` (on-rig test list) is outside the stack.
8. Static spells: seen with the Autopilot only, or also when picking looks by hand on the Ride page (hand picks are whole looks, so they'd point at a different cause)?
9. Override MIDI: what it sends to (mixer, sampler, backing tracks …), to add a matching test.
10. Fire: which palettes looked wrong, to add to the Fire test.
