# 0.05 DMX Suite — v11 brief: DRUM mode (29/11/2026)

Repo: Glen36-repo/0.05-dmx-suite. Branch `v11` (from `v10-build` at `b3fba6c`). Builds on v7 Part D (MIDI / drum flash) and the v7 tick-box picker. Plan before writing code (`docs/v11-plan.md`). Rules unchanged: haze never automated, no background glow, kick light MASTER-exempt.

Today: drum flash is used by switching MASTER off — every light goes dark and the drum notes (MIDI ch 10) flash them. All or nothing.

**v11 change: drum flash moves from MASTER off to the new DRUM button. MASTER off becomes a blackout (except the kick light) — drum flashes do not work with MASTER off. The Autopilot Drum FX bank is removed — DRUM mode is the only drum-driven lighting.**

**Rule change: CLAUDE.md / SCOPE.md profile rule 2 ("MASTER off → mapped drum hits open their lights…") becomes "DRUM on → mapped drum hits open their (non-excluded) lights onto the playing look, then cut / fade to black; MASTER off → no drum flash". Update the rule text, rule-layer tests (both profiles) and the manual.**

---

## 0. Remove the Drum FX bank from Autopilot (do first — fixes a live bug)
- Bug found 29/11 (v10-build `2f9b871`): the Autopilot picks a Drum FX with every look even with no drums connected. **Velocity colour** has no `blend: max` and holds `colours[0]` at full when there's no hit (`decay_s: 0`), so it paints every light one solid colour over the Colour FX until the drum layer changes — colour FX look "stuck" / "all lights the same colour" (seen on Rainbow). 15-min simulated soak (High, staggered, auto Darkness, no hits): 102 freezes ≥ 3 s, all with `velocity_colour`.
- Change: the Autopilot no longer has a Drum layer. Remove the Drum bank (`kick_pump`, `snare_hit`, `tom_roll`, `cymbal_shimmer`, `fill_build`, `velocity_colour`) from the Autopilot page, picking, quality rules, `autopilot_status` pick / log, MIDI / MCP bank actions, and saved rig settings (`fx` / exclusions for drum items load without error and are dropped, with a note).
- The effects stay available for hand-built scenes (Scenes page), unchanged.
- Fill / energy detection from drum hits stays (it drives mood / looks), only the drum layer goes.
- Test: a soak with no MIDI input — no light's output stays unchanged for > 3 s while a moving Colour FX plays; no Autopilot look contains a drum effect.

## 1. DRUM button (blue) next to MASTER
- New **DRUM** toggle beside MASTER on the Perform page, blue when on.
- DRUM on: **drum lights** (all lights not excluded, item 3) are dark except when a drum hit flashes them.
- **Excluded lights** are unaffected by DRUM and keep running under Autopilot (e.g. moving heads).
- MASTER over everything (kick light exception — item 4):

| MASTER | DRUM | Drum lights | Excluded lights |
|---|---|---|---|
| on | off | Autopilot | Autopilot |
| on | on | drum flash only | Autopilot |
| off | off | off | off |
| off | on | off (no drum flash) | off |

- **DRUM off: drum hits do nothing** to the lights.
- DRUM is MIDI-learnable like any other action (FCB1010 or the drummer's Alesis pad — a note learnt to the DRUM toggle). MCP / API: `set_drum {on}`.
- Shown on the stage view: drum lights tinted / badged blue while DRUM is on.
- Migration: the old "MASTER off = drum flash" behaviour is removed; manual + CHANGELOG note it.

## 2. Perform → Drum tab
- New **Drum** tab under Perform holding everything drum-related. Existing drum flash settings (v7 Part D: note → light mapping, e.g. 38 kick → bar_2/3 + par_2/3, 40 snare → bar_1/4 + par_1/4, 42 hi-hat → stars + MHL36s) move here from wherever they live now.
- MIDI input / channel for drums, note learn, live hit monitor (which notes are arriving).
- **Flash time** (ms) — how long a hit holds the light on.
- **Fade tail** — on / off, with tail length (ms): after the flash time the light fades to black instead of cutting.
- **Colour follows the scene**: a hit shows each light's colour from the running look (Autopilot palette / Colour FX output at that moment, per light / per pixel). DRUM never sets or overrides colour — it only gates the light on/off. No flash colour setting.
- Retrigger: a new hit during the flash or tail restarts the flash.

## 3. Excluded lights (DRUM mode)
- Tick-box picker (v7 shared component) on the Drum tab: **Excluded from DRUM mode** — default none.
- Example: tick Moving heads → MHL36s keep moving / colouring under Autopilot while everything else is drum-flash.
- Saved **per rig** (not per set).
- An excluded light that is also in a drum note mapping **ignores hits** while DRUM is on — it just keeps running Autopilot.

## 4. Kick-drum logo light
- **MASTER off: stays on** (MASTER-exempt, unchanged), following the scene colour.
- DRUM on: treated the same as every other light — mapped to drum notes and flashed, following the scene colour.
- Can be excluded from DRUM like any other light (then stays lit under Autopilot).
- MASTER off + DRUM on: stays on (MASTER exemption wins; no drum flash with MASTER off).

---

## Open items
None — ready for `docs/v11-plan.md`. Item 0 can ship on its own ahead of the rest.
