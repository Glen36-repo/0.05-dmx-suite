# 0.05 DMX Suite — v12 brief: PAR Colour FX, palette cycling, palette moods, Masters tab, MIDI seen list (29/11/2026)

Repo: Glen36-repo/0.05-dmx-suite. Save as `docs/v12-brief.md`. Builds on v11 (DRUM mode). Plan before writing code (`docs/v12-plan.md`). Rules unchanged: haze never automated, no background glow, kick light MASTER-exempt, 0.05 band profile — scenes never set dimmers / intensity (all fades are done in colour, black = colour off).

Goals:
1. Colour FX that make the rig look like an old-school tungsten PAR64 rig — gelled colours, whole-fixture looks, slow filament fades, on the beat.
2. Colour FX use the whole palette, not just its first colours.
3. Each palette easily set to play in Low / Mid / High.
4. Masters in their own tab under Perform.
5. MIDI page keeps a list of every MIDI message seen, to group / colour-code / tag / map / clear.
6. Fix the v10 / v11 curve bugs (item 7).

---

## 0. PAR palettes (already in the live palettes.yaml, added 29/11)

| id | Colours | Tags |
|---|---|---|
| par_rock | `#ff2200 #3a2cff #ff8a3a #ffc489` (Lee 106 / 119 / 134 / open) | par, contrast |
| par_primaries | `#ff2200 #2ecc1f #3a2cff #ffd23a` (106 / 139 / 119 / 101) | par, contrast |
| par_congo | `#3a00c8 #ffd23a` (181 / 101) | par, contrast |
| par_pub | `#d4000a #ff6a10 #ff9a5a #ffc489` (027 / 158 / 147 / open) | par, warm, tonal |
| par_glam | `#ff2a8a #c2307a #3a00c8 #ffc489` (128 / 126 / 181 / open) | par, contrast |
| par_cool | `#2f6bff #00b0a0 #3a2cff #ffc489` (132 / 115 / 119 / open) | par, cool, tonal |

`#ffc489` = open white (~3200 K tungsten).

## 1. Filament emulation (shared)
- New layer / FX option `filament: {rise_ms, fall_ms}` — asymmetric colour slew per light: fast-ish rise (default 120 ms), slow fall (default 450 ms), like a PAR64 lamp heating / cooling.
- Optional `warm_dim: true` — as a light's level falls, its colour shifts toward amber (tungsten red-shift) before black. Done in colour only (profile rule 1).
- Available on any Colour FX and hand-built scene layer; default on for the PAR FX, off elsewhere.

## 2. New Colour FX: PAR chase and PAR bump
Both **whole-fixture only**: pixel bars act as one fixture (all pixels the same colour — the bar reads as a PAR batten), no per-pixel effects. Both prefer `par`-tagged palettes when the Autopilot picks them.

**PAR chase** — classic light-desk chase.
- Each light steps through the palette colours on the beat (`step_beats` 1 / 2 / 4, default 2), with `filament` fades.
- Patterns: all together, left / right alternate, odd / even, round the rig (spread).
- Moods: low (step 4, wide spread), mid (step 2), high (step 1).

**PAR bump** — 80s desk bump buttons.
- Groups (left, right, centre, back) slam on in a palette colour on the beat and decay with the filament fall; next group / next colour on the next beat.
- In DRUM mode (v11) works as normal (DRUM only gates). Otherwise follows tempo.
- Moods: mid, high.

Both go in the Colour FX bank with priority, moods, busy scores like the others, and `preview_look` support.

## 3. Palette cycling in every Colour FX
**Problem:** effects with fewer colour slots than the palette has colours (e.g. Split, Alternate, Collide, Wave, Bounce, Police, Pulse, Comet, Fill — anything with `colour` + `background` or a 2-colour pair) only ever use the first 1–2 palette colours. A 4-colour palette shows as 2 colours for the whole look.

**Change:** every Colour FX gets three shared palette settings (per FX in `save_fx` params, with a default for all in Autopilot settings; also on hand-built scene layers that take a palette):

1. **Cycle** (default on) — at each change point the effect's colour slots move to the next palette colours, so every colour in the palette gets used over the look. E.g. 4-colour palette on a 2-slot effect: A+B → B+C → C+D → D+A (rolling — decided 29/11).
   - Change point: once per effect cycle by default; setting for every N beats / bars.
   - Transition uses the effect's own fade (or `filament` if on), never a hard jump unless the effect is a hard-cut type.
2. **Lock primary** (default off) — colour 1 of the palette (the primary) stays fixed in its slot; only the other slot(s) cycle through the remaining colours. E.g. A+B → A+C → A+D…
   - If the primary is black (`#000000`), lock is ignored for that palette.
3. **Random %** (slider 0–100 %, default 0) — at each change point, this % of the time the next colours are picked at random from the palette instead of the next in order.
   - Never the same colour in two slots at once; never repeat the exact previous set.
   - Respects Lock primary (random only applies to the unlocked slots).
   - Effects that already use every palette colour (Palette, Colour chase, Rainbow over a palette, Random flash mixed…) use Random % to shuffle the order instead.

- Shown on the Autopilot page per FX tile (Cycle / Lock primary toggles, Random % slider) and in `get_fx` / `save_fx` / `preview_look`.
- Plan must list **every** Colour FX with its number of colour slots and how cycling applies to it.

## 4. Palette moods (Low / Mid / High per palette)
**Problem:** which moods a palette plays in is buried in its tags (`low`, `mid`, `high` mixed in with `warm`, `cool` etc.), only set on a few built-ins, and not editable from the palette tiles.

**Change:**
- Each palette gets its own `moods: [low, mid, high]` field (separate from tags). Default all three.
- Migration: existing `low` / `mid` / `high` tags move into `moods`; palettes with none get all three. Tags keep everything else. (29/11: every palette now carries `mid, high` tags; Warm, Cool, White also `low`.)
- **Long-press a palette tile** (Autopilot palette bank / Perform) → options menu with **Low / Mid / High** tick boxes, alongside the existing priority / exclude.
- **Palettes page:** each palette row gets a **Moods** multi-select drop-down (Low / Mid / High), plus a mood filter at the top (show palettes for Low / Mid / High) and bulk set (select several rows → set moods).
- Autopilot picks only palettes enabled for the current mood (then priority as now). If a mood has no palettes enabled, fall back to all non-excluded palettes and show a warning on the Autopilot page.
- MCP / API: `save_palette_entry` accepts `moods`; `get_palettes` / `list_fx` show them; new `set_palette_moods {palette | [palettes], moods}`.
- `autopilot_status` decision log shows the palette's moods when a palette is picked.

## 5. Perform → Masters tab
- New **Masters** tab under Perform (alongside the v11 Drum tab) holding all the master controls in one place:
  - **Grand master** fader (brightness only, rule 6)
  - **Group subs**: Head, Bar, Wash, Kick (and any other subs the rig defines) — a fader each with level readout, plus flash / solo buttons where they exist today
  - Per-sub **reset to 100 %** and an **All to 100 %** button
- Masters move **out** of wherever they sit now; the main Perform view keeps the big gig buttons (MASTER, DRUM, BLACKOUT) and a compact grand-master readout (decided 29/11) that opens the Masters tab when tapped.
- Values, MIDI learn and MIDI / FCB mappings unchanged — only the layout moves.
- Gig lock: the Masters tab is read-only under gig lock like the rest of Perform.
- MCP: `now_playing` already reports `grand` and `subs`; no API change.

## 6. MIDI page: Seen list
- New **Seen** list in the MIDI section: one row for **every distinct MIDI message ever received** — device / port, type (note / CC / program change), channel, number.
- Each row shows: first seen, last seen, hit count, last velocity / value, and what it's mapped to now (named input / kit zone / MIDI-map action, or **unmapped**). Row flashes when the message arrives.
- **Tag** a row: give it a name and role (kick, snare, hat, tom, cymbal, tap, pedal, …) and / or map it in one step — creates or updates the named input / kit zone / MIDI-map action (same as Learn). Tagged rows show the tag.
- **Clear** button on each row (removes it from the list only — it does not remove a mapping; if the message arrives again it comes back). **Clear all** and **Clear unmapped** buttons at the top.
- Filters: device, channel, type, group, mapped / unmapped / tagged. Sort by last seen (default), number or group.
- Persists across restarts (own file, e.g. `midi_seen.yaml`); capped (e.g. 500 rows, oldest unmapped dropped first).
- Replaces / absorbs the kit's `unmapped_notes` (get_kit keeps reporting them from this list).
- Under gig lock: list still updates, Tag / Clear / group edits disabled.

**6.1 Groups and colour coding**
- User-defined **groups**, each with a name and a colour (colour picker + preset swatches), e.g. Drums (ch 10, blue), Kick / Snare / Hats / Toms / Cymbals as sub-groups, FCB1010 (ch 1, amber), SamplePad, Kempers, Unknown (grey).
- A row belongs to one group: shown as a coloured stripe / chip on the row; drag rows or multi-select → **Set group**.
- **Auto-group rules** (optional, editable): by device and / or channel and / or note range (e.g. device TD-25 or ch 10 → Drums; ch 1 PCs → FCB1010). New messages land in their group automatically; anything unmatched → Unknown.
- Kit pieces auto-sub-group by role when tagged (kick → Kick, etc.).
- List view: grouped with collapsible group headers (count, last hit), each header with **Clear group** and a mute-display toggle (hide noisy groups like hi-hat pedal CC).
- The group colour is reused wherever that input shows: Drum tab hit monitor, MIDI monitor, kit page, MIDI-map list.
- Groups saved with the Seen list file; groups / rules survive Clear (only rows are cleared).
- MCP: `list_midi_seen {filter, group}`, `tag_midi_seen {id, name, role, map, group}`, `clear_midi_seen {id | group | all | unmapped}`, `save_midi_group {name, colour, rules}`, `delete_midi_group {name}`.

## 7. Bugs (live on v11, 29/11)
**7.1 Dim curve reverts to Linear (do first).**
- Changing a light's (or type's) output curve on the Curves page shows the new curve, but after moving to another page and back it shows **Linear** again.
- Find whether it is (a) never saved (UI-only state, `set_curve` not called / not written to the rig file), (b) saved but the page reloads defaults instead of the saved value, or (c) saved per light but displayed per type (or the reverse) — the plan must say which.
- Fix: the chosen curve saves immediately (backed up like other saves), is applied to output, and the Curves page always loads what's saved. Same for min-on % and the light curve.
- Test: set each curve type on a light and on a type, change page, reload the app, restart the engine — curve still shown and still applied (check `list_curves` + measured output).

**7.2 No Skip button.**
- Reported on v11 with no page named — audit **every** multi-step flow (curve match wizard, fault_find, calibration, test_output_methods, kit learn, any setup wizard) and add **Skip** and **Back** wherever missing.
- Curve match wizard: Skip on a step (e.g. a light that can't be seen at a low level) → the fit uses the remaining steps. MCP: `match_set {step, skip: true}`.
- Plan must list each flow and whether it had Skip / Back before the fix.

## 8. Fixes found 29/11 (MCP)
- `save_autopilot_settings` returned a bare error for `rig: full, yaml_text: {excluded_palettes: [gold]}`. Return the reason (bad rig id? unknown key?) and accept palette exclusions. (`autopilot_status` shows exclusions/priority live under `palette_settings`.)
- The guide mentions `exclude_palette` / `play_palette` (v7 palette bank) but they are not exposed as MCP tools — add them (exclude / priority 0 per palette, and play one now). Needed to exclude Gold, the opera bank and the `nrl_*` palettes from normal band sets.
- Curve tools (`list_curves`, `set_curve`, `fade_test`, `match_*`) are in the guide but not exposed over MCP — add them.
- DRUM-mode exclusions (rig `drum: exclude`) have no MCP tool — add `set_drum_exclude {fixtures}` (needed to keep the kick logo light lit under DRUM).
- Black (`#000000`) inside a palette is a deliberate black slot (nrl_sharks, nrl_panthers, nrl_wests_tigers, nrl_bears, nrl_chargers, neon_noir) — confirm it renders as colour off, not filtered.

## 9. Tests
- PAR chase / PAR bump: every bar's pixels identical every frame.
- Filament: rise / fall measured on output within ±10 % of the setting; no intensity / dimmer channel written (profile rule 1).
- Cycling: each 2-slot Colour FX on a 4-colour palette shows all 4 colours within 4 change points (Cycle on, Random 0 %).
- Lock primary: colour 1 present in its slot on every frame; the other slot visits every other colour.
- Random 100 %: no slot duplicates, no immediate repeat of a set, over a 1000-change soak.
- Palette moods: soak in each mood — every picked palette has that mood enabled; migration moves mood tags into `moods` and leaves other tags untouched; empty-mood fallback + warning.
- Masters tab: every master / sub present and working from the tab; existing MIDI mappings still move the same faders after the move.
- MIDI Seen: simulated notes / CCs / PCs on several channels each create one row with correct counts; Tag creates a working mapping; Clear removes the row but not the mapping, and the row returns on the next hit; list survives restart; cap respected.
- MIDI groups: auto-group rules place new messages correctly; manual Set group overrides the rule; Clear group clears rows only; group colours shown in the Drum tab monitor.
- Curves: see 7.1; match wizard completes with 1 or 2 steps skipped.

---

## Decisions (29/11)
- Cycle order for 2-slot effects: **rolling**.
- Main Perform view keeps MASTER / DRUM / BLACKOUT and the grand-master readout; faders move to the Masters tab.
- 7.2: location unknown — fix covers every multi-step flow.

## Open items
None — ready for `docs/v12-plan.md`.
