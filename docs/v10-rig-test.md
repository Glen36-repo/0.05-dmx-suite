# v10 on-rig test list

From the brief's Acceptance section (`docs/v10-brief.md`). Gig laptop, real rig, dark room where it says so. Tick each, note anything off.

## Intensity and the simulator
- [ ] **Match**: Fixtures > Rig > LCB803 > Match, then MHL36 > Match. Afterwards, the simulator vs the real light at 10 / 25 / 50 / 75 % (Fade test > Steps) is a close match by eye in a dark room for both.
- [ ] Autopilot fades and dull passages look about as bright in the simulator as on the rig (Live page, Dark room on; adjust Display gain if the screen needs it).
- [ ] **Linear = v9**: output curve Linear everywhere; record 60 s of DMX from the same show on v9 and v10 (Monitor frames or the log driver): byte-identical.
- [ ] **Square law on the LCB803** (Rig > Intensity curves > Square law), Fade test > Ramp: the fade looks even top to bottom, no dead travel above 50 %, no flicker or step at the bottom, reaches true black (set Minimum on if it flickers near black; note the 8-bit warning).
- [ ] **Darkness** slider at 25 / 50 / 75 % reads as roughly ¾ / ½ / ¼ brightness on the rig. A show saved in v9 looks the same as it did.
- [ ] A colour fade on an RGB fixture holds its hue to black.
- [ ] Check the fixture menus for their own dimmer curves (MHL36, LCB803, SlimPar 35, StarColor 72, U'King); note them in the type (Fixture's own curve setting) and set the Light curve to match. Tune the Glow slider.

## Layout look
- [ ] Resize and change the shape of one light, a multi-selection and a fixture type (Types tab); the change shows on the Layout page, Stage view and Live simulator, and survives a restart.
- [ ] A v9 rig file opens unchanged (no size / shape until set).

## Sound bars
- [ ] With drums: the kick jumps the left bars, cymbals the right; levels fall back smoothly with peak hold.
- [ ] Without drums it moves with the tempo; with no tempo it still moves.
- [ ] Cells above the level are fully off; the simulator matches. Check which end of each LCB803 is its bottom on the layout (rotate / Reverse on the Layout page if not).

## v8 / v9 fixes
- [ ] **Stack**: on horizontal and vertical bars, blocks drop smoothly along each bar and pile from its bottom; bars out of step; follows the tempo and the speed fader.
- [ ] **Ripple**: rings start on a light, spread as circles over the whole rig, every light they pass clearly lights, fade at the end.
- [ ] **Radial**: clear rings travel out from centre stage (in, with inward on), on the rig and in the simulator; speed fader and tempo change the speed.
- [ ] **Directional sweep** on Cycle: four sweeps go L→R, R→L, U→D, D→U, each a new palette colour wiping over the last; Random never repeats a direction back to back.
- [ ] **Kick light**: run every Colour FX for a minute each (incl. Theatre chase, Stack, Rain, Ripple, Sparkle on a one-colour palette): it never goes white or black unless the palette is white; holds its colour through the FX's dark steps.
- [ ] **Fire**: on a red / orange palette and on a mixed-hue palette (blue / green / pink), flames climb the bars and flicker without jumping across hues or going grey; on a one-colour palette it flickers in brightness.
- [ ] **No static spells**: Autopilot on staggered timing, Low and High mood, 10 min each: colour FX keep moving through palette / move / darkness changes (no jump back to the start, no flat wash); crossfades only when the Colour FX changes, and no longer than the cap (Now playing / `autopilot_status` crossfade share).
- [ ] **FX settings live**: with the Autopilot running, change an FX's priority, settings, a palette's priority and the layer timing: the Autopilot stays on and the look keeps playing. Same with a hand-picked Ride look. A rig edit (e.g. a fixture address) also leaves the Autopilot on.
- [ ] **Calibration marks**: typing x / y in the table moves the mark on the drawing as you type, without losing focus; a duplicate name is flagged and Save is blocked.
- [ ] **Aim step**: with 3 heads aimed at M1, clicking any M1 cell puts all 3 beams on M1; the clicked head moves with the pad; heads not aimed at M1, or that skipped it, are dark.
- [ ] **Wall / ceiling marks**: add `M1-up` above M1 at 3.2 m and two back-wall marks; they show on the drawing with heights; a floor-standing head calibrated on wall / ceiling marks only lands in the same stage frame as the hung heads (Check step: all beams on one spot).
- [ ] **Zones**: on a tablet and a laptop, draw, move, resize (every handle) and type exact values for a rectangle and a circle; switch shape; copy to another head; Undo; a missed click never makes a new zone; changes survive a restart without pressing Save; room zones work the same.
- [ ] **Override MIDI**: a button sends a PC and a note (on / off) to a set port and channel, a fader sends a CC; all show in Monitor > MIDI out; a lighting + MIDI button does both; an unplugged port warns and the lighting still works. (Note what it's sent to - mixer, sampler, backing tracks - for a matching test: brief open item 9.)
- [ ] **Scene tiles**: every scene name readable (2 lines max), detail line under it, Play and Preview along the bottom, on a laptop and a phone; no text squeezed beside a button.
- [ ] **Between songs**: set the generated gap look to a moving Colour FX + palette + Move FX, and another time to Static; stop drumming past the gap: the rig fades to that look; first hit / count-in brings the show back; Preview plays it; same for walk on / off.
- [ ] The speed fader changes the speed of every timed Colour FX in the bank.

## Notes for open items
- Static spells by hand on the Ride page too? (brief open item 8)
- Which Fire palettes looked wrong before? (brief open item 10)
