# 0.05 DMX Suite — v10 brief (28/11/2026)

Repo: Glen36-repo/0.05-dmx-suite. Saved as `docs/v10-brief.md` on branch `v10` (from `v9`). Builds on v9 — start once v9 is merged.

Scope: **intensity curves** — make the simulator show what the lights actually do, let fades look even on the real rig, make Autopilot darkness work in perceived brightness, set fixture size and shape on the layout (item 10), add a Sound bars colour FX (item 11), and fix v8 Colour FX bugs found on the rig (item 12). Plan before writing code (`docs/v10-plan.md`, same style as v7–v9). Rules unchanged (colour only, never haze, MASTER owns on/off, head limits always enforced at output — rule 8, no background glow: lights not in an effect are fully off).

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

## 12. v8 Colour FX fixes (found on the rig, 29/11)
Code: `dmx_suite/effects/v8colour.py` and `matrix.py` (branch `v8-d-colour-fx`), bank items in `fxbanks.py`. Fix in v8/v9 if they're still open, otherwise here.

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
- Speed fader changes the speed of every timed Colour FX in the bank.

## Open items
1. Simulator mapping: confirm in code how DMX is currently drawn (plan step 1).
2. Existing shows: perceived darkness makes the same slider setting darker than in v9 (50 % → 25 % mean light, was ~50 %). Convert saved darkness values on load so shows look the same, or leave as is and re-tune.
3. Fixture menus: which rig fixtures have their own dimmer curve setting, and what they're set to now.
4. Glow / bloom strength default — tune on the rig.
5. Sound bars: LCB803 bars mounted vertical or horizontal on stage, and which end is the bottom.
6. Sound bars: drum-to-band mapping above OK, or set per kit in the kit settings.
7. Branches: `v8` and `v9` don't contain `v8colour.py` — check the v8 part branches (`v8-a` … `v8-e`) are merged into `v8`, and `v8` into `v9`, before testing v9 or starting v10.
8. Static spells: seen with the Autopilot only, or also when picking looks by hand on the Ride page (hand picks are whole looks, so they'd point at a different cause)?
