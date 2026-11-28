# v8 on-rig test (gig laptop)

Rig: full rig (`shows/rigs/full.yaml`): mh_a / mh_b (MHL36), bar_1–bar_4 (LCB803), washes. Profile "0.05 band". Install the build from Glen36-repo/0.05-dmx-suite#26 (v8-e-flash). Tick each box; note the time and what you saw against any fail.

**Before you start**
- [ ] Show opens with no upgrade error (format 8); Haze off; MASTER on; Grand master 100 %
- [ ] Autopilot page → each test: tap the tile, hold (or right-click) → **Preview 10 s**

**1. Fire palette** (Autopilot → Palette: Fire, Darkness 0 %)
- [ ] Rainbow: reds / oranges / ambers only, no blue, green or white
- [ ] Lightning: flashes in fire colours, not white
- [ ] Fire: darkest to brightest fire colours, flickering

**2. 50 % Darkness** (Darkness slider 50 %, palette Band)
- [ ] Wave: black moves with the wave; no bar or pixel stays off the whole preview
- [ ] Comet: black travels with the comet; every pixel lit at some point
- [ ] Sparkle: about half the sparks gone; black spots keep changing
- [ ] Back to 0 %: all three look as before (full sparkle / wave)

**3. Rain on the LCB803 bars**
- [ ] Drops fall top to bottom over the whole rig, lighting pixels in turn as they pass
- [ ] Order matches the Layout grid (top row first); drops vary in speed; tail visible

**4. Random fill (mixed)** (palette with 3+ colours)
- [ ] Pixels pop on one at a time until full, hold, then empty
- [ ] Mixed: no pixel the same colour as its neighbour; several palette colours at once
- [ ] On a one-colour palette the Autopilot doesn't pick the mixed tile

**5. Heads limit sliders** (Heads page, each head)
- [ ] Drag Pan low / high and Tilt low / high: the head goes to each limit as you drag
- [ ] Shaded area on the pad matches; a drag outside it stops at the limit
- [ ] "limits saved" shows; reload the app → limits kept
- [ ] Run a fast Move FX (Sky scan): neither head passes its limits or enters a zone
- [ ] Fixtures page shows no limit fields (note pointing to Heads)

**6. Point tour on both MHL36** (Heads: store at least 3 points, e.g. drum_kit, singer, crowd)
- [ ] Crosshairs on the pad for each point; tap one → head goes there
- [ ] Point tour settings: pick the points in order, Preview: both heads hold ~4 s, travel ~1.5 s eased, dark while travelling
- [ ] Heads: Together / Offset / Mirrored / Per head each behave as named
- [ ] Order: In order, Ping-pong, Random
- [ ] Position (single point, small drift) holds both heads on the point

**7. Centrelines** (Layout page)
- [ ] Live page → Centrelines toggle shows the dashed lines
- [ ] Drag the vertical line one cell left; save
- [ ] Collide / Split / centre-out effects now meet at the new line; Autopilot left / right looks split there
- [ ] Mirror / Crossfire moves: heads mirror while the line is between them; drag it past both heads → they move the same way
- [ ] Reset to middle → back to the middle of the lights

**Also check**
- [ ] FX priority badge: tap cycles 1–5; 0 in the panel excludes it (tile greyed, never picked)
- [ ] Flash FX: Hit plays once from a tap; Hold runs only while held; Blinder hit is a short full-white pop
- [ ] Drum hits with MASTER off still open lights and cut to black (rule 2); kick light unaffected by MASTER (rule 3)
- [ ] Haze never changes during any of the above (rule 5)

Pass = all ticked. Then merge #22 → #26 in order.
