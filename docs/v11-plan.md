# v11 build plan (29/11/2026)

Brief: `docs/v11-brief.md`. Base: `v10-build` (b3fba6c). One branch `v11`, one PR aimed at `v10-build`. One commit (or a few) per brief item, tests in the same commit. Item 0 first: it fixes a live bug and can ship on its own.
Rules unchanged except rule 2 (below): colour only, never haze (5), MASTER owns on/off (1), kick light MASTER-exempt (3), head limits / zones at output (8), no background glow (4). Every rule keeps its tests under both profiles (`tests/rulecheck.py`).

Baseline on `v10-build` (29/11/2026): `pytest` 2018 passed, 3 skipped (Playwright browser tests included); `ruff` and `mypy` clean.

## Rule 2 (CLAUDE.md, SCOPE.md, `profile.py`, `claude_tools.py` guide)
Was: "MASTER off → mapped drum hits open their lights onto the playing look for the hit (v7: a gate, no colour of its own), then cut to black. A hit sends a frame immediately, not on the next 40 Hz tick."
Becomes: "DRUM on → mapped drum hits open their (non-excluded) lights onto the playing look for the hit (a gate, no colour of its own), then cut / fade to black. MASTER off → no drum flash. A hit sends a frame immediately, not on the next 40 Hz tick."

## Defaults for the brief's gaps (no stop to ask)
| # | Gap | Default used |
|---|---|---|
| 1 | Where "Perform" is | The Perform menu group (Live, Autopilot, Override). The **Drum** tab is a new page in that group, after Autopilot. The DRUM button sits beside MASTER in the top bar (MASTER lives there today) |
| 2 | Flash time vs the per-pad `length_ms` (kit zone / MIDI map entry, v6 / v7) | New rig setting `drum: flash_ms` (default 120) is the flash time for every hit. A pad that sets its own `length_ms` keeps it (the shipped map's crash 250 ms etc.); the Drum tab's mapping table shows it and can clear it. The kit no longer fills in 150 ms for a zone without one |
| 3 | Fade tail | `drum: tail: false`, `tail_ms: 250` (20-2000). Level falls in a straight line from the hit level to 0 over the tail; the light is dark (rule 4) once it ends |
| 4 | DRUM at start-up | Off on every launch (lights run as today); "Resume last state" restores it with MASTER. Not saved in the rig |
| 5 | DRUM under the Generic profile | Rule 2 is off in Generic (`drum_flash: false`): the button is hidden, `set_drum` is refused with a message, hits do nothing. Same as MASTER, which Generic also hides |
| 6 | Autopilot while DRUM is on | Keeps running (excluded lights need it and drum lights show its colours on a hit). While MASTER is off it still pauses as today (nothing is lit to change) |
| 7 | Saved drum FX picks | Format 10 → 11 drops them with a log note (item 0) |
| 8 | Drum FX in presets / generator / Review page | Gone from all three (they all build Autopilot looks). `Pick` loses `drum`; a pick with `drum:` from an old client / Claude loads with it dropped. Rating keys keep the `move|colour|-|palette` shape so existing ratings of looks without a drum FX still match |
| 9 | Stage view badge | Drum lights get a blue outline (cell stroke) while DRUM is on; excluded lights none |

## Conflicts with SCOPE.md / code (brief wins; SCOPE updated in the same commit as the change)
| SCOPE / code today | Brief | Change |
|---|---|---|
| Rule 2: MASTER off → drum hits flash the rig; "MASTER on: drum hits do not flash the rig" | DRUM on → drum flash; MASTER off → no flash | Rewrite rule 2 everywhere (above); `Engine.flash` needs DRUM on + MASTER on |
| "Kick light and flashes: drum flashes never drive the kick light"; exempt lights never flash (v7 gate row) | Item 4: DRUM on treats the kick light like any other light | Kick light is a drum light under DRUM (unless excluded); MASTER off still leaves it on |
| Layer timing (v7): "colour (+ drum item)"; FX banks (V3.3): "drum item on top"; Excluded types: "Move, Colour, Drum" | Item 0: no Drum layer | Rows rewritten; drum items stay in the effect registry / Scenes page only |
| Ratings / generator rows name `drum` in the pick | Item 0 | Pick = move, colour, palette, feel |
| Drum Kit on the MIDI page | Item 2: everything drum-related on Perform → Drum | Kit section moves to the Drum page (same ids, `kit.js` unchanged in behaviour) |
| Priority list: "MASTER off (drum flash)" | MASTER off = blackout except kick | Text: "MASTER off" / "DRUM (drum flash)" |

## Show file format change (10 → 11), item 0
Bump `FORMAT` to 11 (`dmx_suite/versions.py`). Steps (each logs what it dropped):
- rig: `autopilot: fx:` / `variants:` entries for drum items dropped; `between: look`, `walk_on`, `walk_off` lose `drum`; `layers:` unchanged.
- presets: each `pick` loses `drum`.
- midi: `autopilot_fx` mappings with `bank: drum` dropped.
- other kinds: restamp.

Additive (no step; defaults when missing), rig (`rigs/*.yaml`), items 1-3:
```yaml
drum:
  flash_ms: 120        # 10-2000; a pad's own length_ms still wins
  tail: false          # fade to black after the flash time instead of cutting
  tail_ms: 250         # 20-2000
  exclude: [movers]    # fixture ids / groups / kinds left out of DRUM mode (default none)
```

## Order of work (and files touched)

**0. Remove the Drum FX bank from the Autopilot** (one commit)
- `fxbanks.py`: `Pick` without `drum` (`from_dict` ignores it, `key()` keeps four parts with `-`); `compose()` loses the drum layer and its darkness share; drum items stay in `ITEMS` / the registry (Scenes page) but `available()` / `list_fx` banks for the Autopilot skip bank `drum` (`AUTO_BANKS = ("move", "colour")`).
- `autopilot.py`: no `drums` candidates (one fewer random draw: seeded runs change, the v6 decisions golden is regenerated), busy sum move + colour, `LOOK_KEYS` / between checks without drum, `autopilot_status` / log label.
- `quality.py`, `generator.py` (styles lose `drum`, `LOCKS` without it), `presets.py` (shipped presets, `look_key`, check), `app.py` (`autopilot_fx` bank move / colour, label), `web/server.py`, `midi/map.py` (`autopilot_fx` bank move / colour), `claude_tools.py` / `mcp_server.py` (docs, preview_look), `versions.py` (format 11 steps above).
- UI: `views/autopilot.js` (Drum FX row, Drum fader tab, "No drum FX"), `views/review.js`, `index.html` (`#ride-drum`), `en.json` strings.
- Tests: soak with no MIDI (15 simulated minutes, High, staggered, auto Darkness): no light's output unchanged > 3 s while a moving Colour FX plays; no Autopilot / generator / preset look contains a drum effect; format 10 rig / presets / MIDI map with drum entries upgrade with them dropped and a note; Scenes can still use `velocity_colour` etc.; `autopilot_fx {bank: drum}` refused.

**1. DRUM button and rule 2** (one commit)
- `rules.py`: `ControlState.drum`; a **drum light** = present, not in `drum: exclude`, profile `drum_flash`. With MASTER on and DRUM on a drum light is dark except while flashed (gate onto the playing look, tail fade); kick light: same under DRUM unless excluded; MASTER off: non-exempt dark (no flash), kick on (rule 3). `Flash` gains `tail` (s).
- `engine.py`: `drum` state, `set_drum` / `toggle_drum` (refused without `drum_flash`), `flash()` needs DRUM on + MASTER on + not blackout, skips excluded lights, retrigger restarts, flash lives until `until + tail`.
- `rig.py`: `drum:` block parse / validate, `Rig.drum_lights` (resolved ids).
- `midi/map.py` / `router.py`: actions `drum_on`, `drum_off`, `drum_toggle` (MIDI learnable like `master_*`). `web/server.py` cmd `drum`; `app.py` state `drum`; settings Resume restores it.
- MCP: `set_drum {on}` (`claude_tools.py`, `mcp_server.py`), status shows `drum`.
- UI: `#drum` button beside `#master` (blue when on, hidden without drum flash); `top.js`; stage view blue outline on drum lights while DRUM is on (`fixture_view` `drum: true`, `grid.js`).
- Tests (rule layer, both profiles via `rulecheck.py`): the brief's MASTER × DRUM table for drum lights, excluded lights and the kick light; DRUM off → hits do nothing; MASTER off + DRUM on → no flash, kick lit; Generic: DRUM refused, hits nothing; hit sends a frame immediately; rule 4 after the flash; colour from the look (no flash colour).

**2. Perform → Drum tab** (one commit)
- New page `page-drum` (Perform group): DRUM on / off, Flash time, Fade tail + length, the Drum Kit (moved from the MIDI page: channel, port, note learn, mapping with per-pad time, live hit lights, unmapped notes), a live hit monitor strip (notes arriving).
- `views/drum.js` (new) for the settings; `kit.js` shows on the Drum page. API `GET/POST /api/drum` (settings, gig-locked writes, store-backed). Tail in `engine` / `rules` from item 1.
- Tests: settings round trip (API, store, validation); tail level at mid-tail ≈ half, 0 after; retrigger during tail restarts at full; flash time default vs a pad's own `length_ms`.

**3. Excluded lights** (one commit, may join 2)
- Tick-box picker (`picker.js`) on the Drum tab: "Excluded from DRUM mode", saved to the rig `drum: exclude`.
- Tests: excluded light keeps the Autopilot look with DRUM on, ignores hits even if mapped; groups / kinds resolve; per rig.

**4. Kick light** — covered in item 1's rule code; own tests: MASTER off → on (look colour); DRUM on → flash only; DRUM on + excluded → lit by the look; MASTER off + DRUM on → on.

**5. Docs** — CLAUDE.md (rule 2, v11 phase line), SCOPE.md (rule 2, rows above, v11 section), `profile.py` docstring, `claude_tools.py` guide, manual (`midi-osc.md` drum flash → DRUM mode, `auto-show.md` banks, new `drum.md`, `getting-started.md` if it mentions MASTER-off flash), CHANGELOG (v11, migration note: MASTER off is now a blackout).

## Risks
1. **Seeded Autopilot runs change** (one fewer random draw per candidate): the v6 decisions golden and any test pinned to a seeded pick are regenerated, checked by hand that the only difference is the drum item and what follows from the RNG.
2. **Goldens with drum layers** (`golden_v3_fx.json` composes drum picks): drum items are no longer Autopilot picks; their golden entries move to plain Scenes renders so the effects stay covered.
3. **Old clients / Claude sending `drum`** in a pick: dropped, never an error, so a cached page or saved prompt keeps working.
4. **MASTER-off habit**: the band is used to MASTER off = drum flash. CHANGELOG / manual lead with it; MASTER off is now a full blackout except the kick light.
5. **Kick light under DRUM**: it is MASTER-exempt but a drum light; the rule code checks MASTER first so the exemption wins with MASTER off (brief item 4).
6. **Tail frames**: the loop renders at 40 Hz anyway; the flash deadline becomes `until + tail` so the end is exact.

## Tests (summary)
- Full suite + `ruff` + `mypy` before every commit; UI tests (Playwright) where the browser is available.

## Changes on build (29/11/2026)
1. **Item 0**: the six drum items left `fxbanks` entirely (not just the Autopilot's picking), so the generator, presets, Review page and `autopilot_fx` lose them too; their effects stay in the registry for scenes. Golden `golden_v3_fx.json` lost the 11 drum entries, all others unchanged. The seeded-session golden (`v6_autopilot_decisions.json`) was re-recorded (one fewer random draw per candidate). Two statistical tests were seed-noise sensitive after the draw change and got longer samples (`test_priority_is_pick_weight` 2000 → 4000 picks: long run 5.1×; staggered spread 600 → 1800 s: long run 3 %). Re-roll with move + colour + palette all locked now only changes the feel (there's no drum part left to make the key differ).
2. **Soak test** measures the whole set of colour lights: the remaining ≥ 3 s holds after item 0 are all fully dark (Darkness Auto at max between effect gaps), so the test counts lit holds only. v10-build: 37 lit holds, every one with a drum item.
3. **Rule layer**: one DRUM branch before the exempt branch; the kick light uses `KickHold` for its colour while gated, so it shows the held scene colour on a hit. MASTER off still clears every flash.
4. **Rule matrix** (`tests/rulecheck.py`): rule 3 is checked with DRUM off; a new rule 2 check runs DRUM on (drum lights dark, excluded lights unchanged), then MASTER off (hits refused, everything but exempt dark), and checks Generic refuses DRUM.
5. **v1 golden frames**: the `flash` scenario now runs DRUM on, MASTER on (was MASTER off); only `full|flash` and `small|flash` changed.
6. **Test hits** (asked for during the build): buttons per pad and All drum lights on the Drum page, through the real MIDI route. Not in the brief; added to item 2.
7. **Per-pad flash time removed** (Glen, 29/11/2026: Flash time belongs on the Drum page, not the MIDI map): `length_ms` is no longer a flash mapping or kit zone setting; format 10 → 11 drops it (logged) and the shipped MIDI map lost its 120-250 ms values. Every hit uses rig `drum: flash_ms`.
9. **Test hits never feed the tempo** (Glen, 29/11/2026): `MidiRouter.test_hit` is set while a test hit is routed; the tempo tracker (named drum inputs and the rig kick note) skips it. Energy, triggers and the monitor still see it.
8. **Python Playwright** was installed in this session so the 190 browser tests run (they were skipped in the baseline here); 3 v5 / v8 UI tests are timing-flaky under 8 parallel workers and pass on their own (also on v10-build).

## Open items after the build
- On the rig: flash time / tail defaults.
- Test hits still count towards Autopilot energy (mood); skip that too if it gets in the way.
