# v15 build plan (01/12/2026)

Brief: `docs/v15-brief.md`, mock-ups `docs/v15-mockups/01`–`10`. Base: `main` (v14 A, B, C merged; node_atom firmware). Parts as the brief: **A** fixes and small layout (items 0, 1, 2, 3, 4, 6, 7), **B** Looks (item 5), **C** Fixtures (items 8, 9), **D** MIDI (item 10). One branch and PR each, stacked A → B → C → D (`v15-a-layout`, `v15-b-looks`, `v15-c-fixtures`, `v15-d-midi`); **stop after each part for review**. One commit per item with its tests; `ruff`, `mypy`, `pytest` green before each push. CHANGELOG, SCOPE, the manual pages and `get_guide` updated in each part; every string in `i18n/en.json`. Playwright at 1200 / 1600 / 390 px for every changed page (no sideways scroll; screenshots kept in the PR).
Rules unchanged. Every rule keeps its tests under both profiles (`tests/rulecheck.py`). New rule tests: a held look leaves MASTER, DRUM, haze and the safety rules alone (rules 1–6, 8, both profiles); the curve fold-in gives byte-identical frames (golden); "layout only" items (2, 3, 4, 6, 7, 9 apart from the haze picker) change no frame (golden frames identical).

Reuse first: the HAZE key and its menu (`index.html` `#haze-btn` / `#haze-menu`, `views/haze.js`) for the AUTOPILOT key; the Autopilot's own `hold` (`autopilot.State.hold`, `set_hold`) for a held look; `app.play_preset`, `reroll`, `more_like_this`, `save_preset`, `delete_preset`; `ShowStore.duplicate` / `delete` and the `rig` control command for rigs; the folder migration pattern (`ShowStore._migrate_v5`) for the curve fold-in; the tick-box picker (`js/picker.js`) for the Does list and rig light chips; the Seen list (`midi/seen.py`) and named inputs (`midi/named.py`) for the MIDI list. No new modules apart from `js/views/looks.js` (Part B) and `js/views/inputs.js` (Part D, replaces `seen.js` + the mapping half of `midi.js`).

## Answers to the brief's "plan to say / decide / check" points
| Point | Answer |
|---|---|
| Item 1: `autopilot_toggle` already there? | **Yes, as `autopilot {state: toggle}`** (`midi/map.py` ACTIONS, `state` on / off / toggle). No new action; the key's tap sends it. The Does list shows it as "Autopilot on / off" |
| Item 1: where Follow drag and the metres view stay reachable | **Follow drag**: the 3D window (`js/view3d/setup.js`, "Follow" tick, drag on the floor → `/api/follow`), already there since v13. **Metres view**: the 3D window, and the Layout page keeps the stage layer for editing stage points and room zones (`views/layout.js` uses `stagelayer.js` with `edit`). Calibrate page unchanged |
| Item 1: dead code / strings removed | `live.js` Stage / Follow / Dark room handlers; `stagelayer.js` `grid.stageFollow`, `bindFollow()` (Live only); `grid.js` `sim.dark` getter, `setDarkRoom`, `refreshSim`'s dark part and the `.dark-room` CSS; `index.html` `#live-stage`, `#live-follow`, `#sim-dark`; strings `live.stage_metres`, `live.stage_metres_tip`, `live.follow`, `live.follow_tip`, `sim.dark`, `sim.dark_tip`; `remember` keys `live.stage`, `sim.dark` ignored. `StageView`'s `stage: { show }` option goes (Live passes nothing; Layout keeps its own). Display gain and Glow stay |
| Item 5: `set_autopilot` or the preset tool? | **Neither plays a preset today**: MCP has `list_presets` / `save_preset` only; play is the UI's `/api/autopilot` `preset` act. `set_autopilot` gains optional `look` (preset id, or `"exit"`) and `hold` (`exit` / `song` / `look`); `darkness` becomes optional. Claude stays read-only under gig lock for looks (as the v14 trim); the band's controls aren't |
| Item 8: curve data | **As assumed**: on the fixture type only. Rig `curves: {type: {output}}` is folded into the type on upgrade; two rigs overriding one type differently → the running rig's wins (the rig the app starts with: `--rig`, else the resume state's, else the first) and the other is reported in the upgrade log and a start-up note. Details in Format |
| Item 10: Does list | Built from `midi/map.py` ACTIONS (minus internal ones) + the role items + kit flash. Full table in Part D |
| Item 10: roles / groups → device tag + Does | **Device tag** = the input's device in `inputs.yaml` (unchanged). **Roles**: drum roles (kick, snare, hat, tom, cymbal) = Does "Tempo (counts as a beat)" with a drum picker; `count_in` = "Song start (count-in)"; `tap` = "Tap tempo" (the role, so a pad works as the v6 tap); `darkness` (CC) = "Darkness"; `activity` stays implied by the drum roles; `pedal` / `button` / `fader` are labels with no behaviour: kept in the file, not shown. **Groups** (`midi_seen.yaml` groups / rules / mute): unchanged data; the colour stays on the Monitor and kit rows, rules still pre-fill the Device for a heard row, muted groups' rows stay out of "Heard, not named yet"; the group editor moves behind a **Groups…** button in the Inputs header (the v12.1 dialog, reused) |
| Item 10: format bump? | **Yes, one step for the MIDI map** (part of the single format 15 bump in Part A): `MidiMap` holds one mapping per input today (`_by_key`, add = replace), so "more than one ticked" needs the key to be (input, action). A file with two entries for one input played only the last; the 14 → 15 step keeps only the last per input (logged), so nothing changes on load |
| Item 10: MCP tools that change | `list_inputs` adds `does` per input (actions + role items) and its status dot; `save_input` unchanged; `list_midi_seen` / `tag_midi_seen` unchanged (Tag = Add); `get_midi_map` returns several entries per input where set; new `set_input_does {input, does: [..]}` (the Does column, one checked change to `inputs.yaml` + the MIDI map; gig-locked). `set_curve` loses `scope` (`rig` refused with "curves live on the fixture type since v15"). `set_autopilot` as above. Guide TOOLS section and its two-way test updated |

## Picture vs brief (brief wins)
| Mock-up | Picture | Built to |
|---|---|---|
| 3 Head trim | no "Limited by zone" | brief: shown (v14 strip text) |
| 8 Intensity curve | no 8-bit-with-curve warning; Resolution as plain text | warning kept; Resolution read-only (it comes from the `_fine` channels, as now) |
| 9 Rig tiles | no Delete | Delete beside Duplicate / Rename (refused for the only rig, as `ShowStore.delete`) |
| 9 Haze card | At start, Level / Boost fields | brief's one addition is the machine picker; the existing rig haze defaults move into the card unchanged |
| 10 Rows | no ⋯ menu; kick note 38 / snare 40 | ⋯ menu holds calibration / "+ note" (brief); note numbers are whatever the show has (illustrative) |
| 10 Does drop-down | 8 items | the full list (Part D table) |
| 5 Hold | "1 look (40 s)" | label shows the current set's look time |

## Decisions (01/12/2026, assumed until review)
1. Four stacked PRs A → B → C → D; stop after each for review.
2. **One format bump (14 → 15), all steps in Part A** (as v8): `head_trim` convert (item 0), rig curve fold-in (item 8 data), MIDI map one-per-input (item 10). So no Part A build can save a file a later part has to fix. The data side of item 8 (`set_curve` scope rig folds into the type) lands with it in Part A; the UI move is Part C.
3. Held look = the Autopilot's existing `hold` plus the look's id, start and hold mode. No new engine path.
4. `look_exit` is a new MIDI action (no params); "Back to Autopilot" in the Does list.
5. MIDI list replaces `seen.js` and the Mapping / MIDI learn sections; the Monitor stays.

## Review (01/12/2026, Glen)
1. Hold pedal off while a look is held = `exit_look()` (banner and state can't disagree); test.
2. Holding a look with the Autopilot off remembers what was playing (show / scene / nothing); exit returns to that, not the Autopilot; test.
3. Part A: the Rig tab curve table keeps working and writes to the type until Part C removes it.
4. No user show file in the repo: the head_trim fixture is built from the old per-head shape.
5. Part D: the Does picker has a search box.

## Show file format change (14 → 15)
```yaml
# rig: per-head trim (first v14 Part B build) -> the whole rig
autopilot:
  head_trim: {width: 20, throw: -10}        # was {mh_a: {width: 20, throw: -10}, mh_b: {...}, link: true}
# rig: `curves:` goes; the output curve lives on the type
fixture_types:                               # fixtures.yaml
  lcb803: {output_curve: square, ...}        # was rig curves: {lcb803: {output: square}}
# midi map: one entry per (input, action); a second entry for the same input now also fires
mappings:
  - {input: snare, action: flash, fixtures: [bar_1, bar_4]}
```
- **rig 14 → 15** (`_rig_14_to_15`, single file): `head_trim` with head keys → linked, or every head equal → that pair; otherwise the mean per key, logged "head trim: heads differed (mh_a 20 / mh_b -10), using the mean 5". `link` dropped. Already `{width, throw}` → unchanged.
- **Curve fold-in** (folder move, `ShowStore._migrate_v15` beside `_migrate_v5`, same backed-up change): for each type a rig overrides, the running rig's value (else the first rig's, by name) becomes the type's `output_curve`; other rigs' different values are reported (log + `upgrade` notes shown at start-up). Every rig's `curves:` removed. Frames identical for the running rig (golden). The parser keeps reading a stray rig `curves:` with a load warning and ignores it (a file edited by hand).
- **midi 14 → 15** (single file): duplicates of one input (or raw message) → keep the last, log the dropped ones.
- Glen's `0.05 shows.dms` goes through `ShowStore.upgrade` on open: backed up first, as every upgrade. Shipped `shows/` restamped (no rig has `curves:` or a per-head trim).

## Part A: fixes and small layout (items 0, 1, 2, 3, 4, 6, 7)
**0. `head_trim` upgrade** — `versions.py` (FORMAT 15, the three steps above), `store.py` (`_migrate_v15`), `headtrim.parse` unchanged (it only ever sees the converted shape).
- Tests: per-head linked / equal / different (mean + log) / already-whole / missing; the old shape loads, converts, saves and round-trips through `.dms`; a `.dms` fixture built in the test from the old per-head shape (open item 8; nothing of Glen's in `tests/data/`) opens on the new build and its trim reads back; curve fold-in: one rig, two rigs agreeing, two rigs differing (running rig wins, note reported), frames identical; midi duplicates keep the last.

**Rig tab curve table until Part C** (review 3): stays on the Rig tab and keeps working, but writes to the type: `App.set_curve` treats `scope: rig` as `scope: type` (old clients and Claude's `set_curve` keep working), the row shows the type's curve (no "Type default" option) and one line says "Saved on the fixture type (every rig)". The rig parser reads a leftover `curves:` with a load warning and ignores it. Test: picking a curve on the Rig tab changes the type's `output_curve` in `fixtures.yaml`, the rig file gets no `curves:`, and frames follow.

**1. Top bar, status strip, Live stage bar**
1. AUTOPILOT key: `index.html` button `#ap-btn` built like `#haze-btn` (name + `.ap-state`), new `js/views/apkey.js` (state from the live feed's `autopilot` status: `LOW · 0:33` = mood + `next_change_s`; `OFF`; `BETWEEN`; held look → amber, `LOOK` / name, Part B). Tap = `autopilot {state: toggle}` (Part B: exits a held look instead). Long-press / right-click = menu (`#ap-menu`, the haze menu's code path): LOW / MID / HIGH, Auto mood, Hold, Next look, Open Autopilot page. Same `/api/autopilot` acts as the page; allowed under gig lock like the page's live controls.
2. Status strip (`views/top.js`): each tile = dot + name; Engine adds its fps. The detail moves to the tooltip (already in `title`) and the open strip (`#health.open`, phone) shows it; warn / bad tiles keep `short(d)`.
3. Live stage bar: remove Dark room, Stage, Follow and the dead code / strings listed above. `grid.js` renders as Dark room off on every stage view.
- Tests (Playwright): key reads `LOW · 0:33` style text and counts down; tap toggles; menu items act; works with gig lock on; status tiles have no detail text when ok, a short reason when warn / bad, the detail in `title`; Engine shows fps; Live has no `#sim-dark` / `#live-stage` / `#live-follow`; stage views have no `.dark-room`; i18n unused-string test passes; 3D Follow drag still sets `/api/follow`.

**2. Autopilot banks** — `style.css`, `views/autopilot.js`
1. `.ride-bank h3` fixed height (with or without ⓘ) so Move FX / Colour FX / Palette headings share one line.
2. `#ride-palettes` uses `.ride-col`'s `minmax(min(100%, 104px), 1fr)`; tile = swatch strip, name on one line (ellipsis, full name in `title`), then `L M H` (lit = in `moods`, dim otherwise); priority badge unchanged.
- Tests (Playwright, 3 widths): heading tops equal; palette tile width = Colour FX tile width (±1 px); `L M H` lit per `moods`; names one line with `title`; no `scrollWidth > clientWidth` (v14 test kept).

**3. Feel, Darkness, Head trim boxed** — `index.html`, `autopilot.js`, `style.css`
1. `.ap-cards` grid of three `.card`s in place of the full-width sliders; one column under 1100 px.
2. Feel: tabs then label-left slider rows. Darkness: slider, value + source, Manual / Auto, Store for set; Auto's Min / Max / Time at Max open inside the card. Head trim: Width / Throw rows, Reset, "Limited by zone". Same element ids, so handlers don't change; touch hit targets kept (44 px tokens).
- Tests: three cards side by side at 1600, stacked at 1000 / 390; every control still drives its API (existing v7 / v14 tests pass unchanged); golden frames identical.

**4. Autopilot settings boxed** — same files
1. Layers card: Together / Staggered segmented in the header; a table row per layer (changes, value, spread ± %); one-line note.
2. Between songs card: two-column grid; the between-songs look picker inside.
- Tests: same saves (existing between / layer tests pass); layout at 3 widths; golden identical.

**6. Shows › Auto style** — `views/shows.js`, `style.css`
1. One card, labels in a column; every option a `.chip` (lit = allowed). Energy segmented; Colours chips with swatch + All / None; Head colours, Patterns, Movement chips; Flash effects Off / On.
- Tests: toggling chips writes the same style data as before (round trip); All / None; 3 widths; golden identical.

**7. Palettes › Named colours** — `views/palettes.js`, `style.css`
1. `<details>` at the bottom of Palettes, shut by default (`remember` per screen), header shows the count and **+ New colour**.
2. Wrapping swatch chips; tap → popover editor (colour wheel, value, Rename, Delete, "Used by n palettes" counted from the palettes already on the page). Delete / rename through the existing store calls (in-use delete refused with its reason, as now).
- Tests: folded by default, remembered; count right; edit / rename / delete round trip; delete of a used colour refused; 3 widths.

## Part B: Looks (item 5)
**Engine / app** — `autopilot.py`, `app.py`
1. `State` adds `held_look: str | None`, `held_since`, `hold_mode` (`exit` | `song` | `look`).
2. `App.hold_look(preset, mode="exit")`: plays the preset (`play_preset`), `set_hold(True)`, records the three fields. Tapping another look swaps (same call). `App.exit_look()`: clears them, `set_hold(False)`, `autopilot.change(now, "look_exit")`. Holding with the Autopilot **off** (review 2): `held_from` remembers what was playing (show + set / scene / nothing, from `showctl`); the Autopilot stays off and exit puts that back (`nothing` = the static look), not the Autopilot.
3. Exit points call `exit_look()`: banner button, tile re-tap, top-bar key tap, `next()`, `set_mood()` (a LOW / MID / HIGH pick), MIDI `look_exit`, `set_on(False)` (clears without a change), and the **Hold pedal / button off** (`hold` toggle or `set_hold(False)` while a look is held = `exit_look()`, review 1), so the banner and the state never disagree.
4. `song`: the between-songs gap check runs while held in this mode (`not st.hold` → `not (st.hold and st.hold_mode != "song")`) and exits there; `look`: exits at `held_since` + the set's look time (tick).
5. `status()` adds `held_look`, `held_for_s`, `hold_mode`; the plain `hold` toggle with no look held is unchanged.
6. MIDI `look_exit` (ACTIONS, AUTOPILOT_ACTIONS). API `/api/autopilot` acts `look_hold {preset, mode}`, `look_exit`, `look_mode {mode}`. Allowed under gig lock (performance control). MCP `set_autopilot` `look` / `hold` (gig-locked for Claude).
7. Preset menu: Update with now (`save_preset` same id, current pick), Rename (name only, same id), Save as a scene (the v3.5 capture), Add to setlist… (appends `{preset: id}` to a picked setlist), Delete (`delete_preset`, refused while used, as now). Same store, same ids.

**UI** — new `js/views/looks.js`, `index.html` (replaces `#ride-presets`, the Re-roll keeping ticks and `#ride-save-preset`)
1. Banner: green (choosing, next look in n s) / amber (holding name · timer · Hold segmented · ✕ Back to Autopilot).
2. Playing now: chips Move / Colour / Palette / Feel with padlocks (the v7 `autopilot_lock` layers; Feel = the reroll `feel` lock), Re-roll unlocked, More like this; greyed while held.
3. Saved looks tiles: swatch, name, "Move · Colour", ⋯ menu; playing tile amber with ▶, PLAYING badge + timer, "tap again to exit"; **+ Save this look**.
4. Moments: Walk-on, Walk-off, Between songs with what they play and Edit (opens the existing between-songs / walk builders).
5. Top-bar key (Part A) goes amber with `LOOK` / name on every page.
- Tests: hold → Autopilot makes no change for 10 min of fake clock and drum activity; each exit point (banner, tile, key, Next, mood pick, MIDI `look_exit`, Autopilot off, Hold off) returns to choosing; Hold off while held → `held_look` cleared and the banner gone (state and banner agree); held with the Autopilot off → exit plays the show / scene / nothing that was playing and the Autopilot stays off; swap between looks; `song` exits at the next gap, `look` after the set time; MASTER off / DRUM / haze / blackout behave as without a hold (rule matrix, both profiles); gig lock: hold / exit work from UI and MIDI, Claude refused; setlist naming a preset still plays; presets file unchanged after hold / exit; `autopilot_status` fields; Playwright: banner states, amber tile, key amber on Live and Fixtures pages, chips greyed, ⋯ menu actions, 3 widths.

## Part C: Fixtures (items 8, 9)
**8. Fixture types** — `views/fixtures.js`, `views/curvetools.js`, `style.css`
1. Three cards above Channels: Type (name, kind, sub-master, colour mixing, colour only, checked on the light), Movement and layout (pan / tilt range, layout shape / size, `size_m`, `beam_deg`), Intensity curve (output curve + thumbnail, light curve, minimum on, Resolution read-only, the fixture's own curve, Match…, Fade test, 8-bit-with-a-curve warning). Match / Fade test buttons move from the Rig tab, same calls.
2. Output curve saves on the type (`set_curve` scope type). The Rig tab's curve table and `scope: rig` are removed here (Part A kept them working, writing to the type). Dropdowns `width: auto; max-width: 100%`.
- Tests: curve picked on the type saves at once and survives reload; Match / Fade test start from the type card; warning shows for 8-bit + curve; 3 widths; whole form above Channels at 1600 without scrolling.

**9. Rig settings** — `views/fixtures.js`, `app.py`, `web/server.py`, `store.py`
1. Rig tiles: name, lights count, output, rule profile; RUNNING on the running rig; others Run this rig (`rig` control) and Edit; **+ New rig** (blank or duplicate, `ShowStore.duplicate`). Editing row: "Editing: <rig>", Duplicate, Rename, Delete, Save rig. Rename = new `ShowStore.rename_rig(old, new)`: one change (put new + delete old), refused for the running rig under gig lock, resume state follows if it was running.
2. Lights in this rig: picker chips by kind (Heads, Bars, Washes, Other), All / None, count.
3. Cards: General, Levels, Haze (with the machine picker = rig `haze.machine`, the same value Perform › Haze writes; options = haze fixtures with universe and channel), DMX outputs (row per output + state dot), Inputs, Tempo. Same fields and saves.
4. One line: "Intensity curves are on Fixture types"; head limits stay on Heads.
- Tests: duplicate full → small, edit, run it; the full rig file unchanged; rename / delete; "Editing" shown when it isn't the running rig; haze machine set here shows on Perform › Haze and the other way round; golden identical for layout-only edits; 3 widths.

## Part D: MIDI (item 10)
**Does list** (one source: `midi/does.py`, a table over ACTIONS; served to the page and to Claude)
| Group | Items (target picker where …) |
|---|---|
| Controls | MASTER / DRUM / BLACKOUT on · off · toggle, Grand master, Sub master…, Drum flash level |
| Haze | Off, Manual, Auto, Boost, Toggle, Preset…, Next / previous preset, More, Less |
| Shows | Play show…, Set…, Play scene…, Next step, Next song, Previous song, Tap tempo, Speed |
| Autopilot | On / off, Hold, Next look, Previous look, Mood…, Walk-on, Walk-off, Between songs on / off, Play look…, **Back to Autopilot** (`look_exit`), FX…, Palette…, Exclude palette…, Lock layer…, Feel speed / fade / fan / size / shift, Darkness, Follow x / y, Trim width / throw |
| Drums | Drum flash → lights…, Tempo (counts as a beat: drum…), Song start (count-in) |
| Other | Flash FX…, Override widget…, Step next / back / speed / fade, Open 3D |
Continuous items only offered for CC / OSC inputs (CONTINUOUS). Role items write the input's `roles`; action items write MIDI map entries keyed (input, action); kit flash rows write the kit zone's targets as now.

**UI** — `js/views/inputs.js` (replaces `seen.js` and the learn / mapping parts of `midi.js`), `index.html`, `style.css`
1. Header: legend (green known + does something, blue known + nothing, yellow heard + not named), device filter, Add device, Load a device profile…, Groups….
2. Heard, not named yet: Seen rows without a tag: message, times, ago; Name, Device (existing or new), Does; Add (= Tag + the Does writes, one store change) / Ignore; Clear. Gig lock: list fills, Add disabled.
3. Device cards: rows dot, name, message, device tag, Does (multi-select picker with a **search box** at the top filtering the items as you type; review 5), detail (e.g. flash lights), Learn, ✕, ⋯ (kit calibration, + note). Save as profile per device.
4. Monitor stays underneath.
- Tests: a new pad note shows yellow → named, device Band kit, Does Drum flash + Tempo (snare) → Add → it flashes lights and feeds the tempo without leaving the page; two map actions on one input both fire; existing maps / inputs / roles / groups / kits load and behave the same (MIDI replay identical); gig lock refuses Add; profile save; `set_input_does` / `list_inputs` round trip; Playwright 3 widths.

## Acceptance (brief) — here vs Glen
| Item | Here | Glen |
|---|---|---|
| `0.05 shows.dms` opens | test with the copy in `tests/data/` | his laptop |
| AUTOPILOT key + strip | Playwright | by eye |
| Autopilot page boxes, palette tiles | Playwright, 3 widths | gig laptop |
| Look start / obvious / exit four ways | engine + Playwright + MIDI replay | FCB1010 pedal |
| Second rig duplicated, edited, run | store + Playwright | by eye |
| New pad → yellow → named → flashes | simulator MIDI + Playwright | TD-25 |
| Layout-only changes no output | golden frames | — |

## Changes on build
**Part A (01/12/2026)**
1. The curve fold-in's "running rig" is the rig the app starts with (`--rig`, default `full`), else the first by name; the resume state isn't read at upgrade time (the upgrade runs before the app picks it).
2. Part A only dedupes repeated MIDI map entries (format step); `MidiMap` still holds one entry per input until Part D lets an input drive several actions.
3. A rig `curves:` written by hand after the upgrade is ignored with a log warning (not a load error), so a stray key can't stop a show opening.
4. The HAZE and AUTOPILOT keys share one tap / long-press / menu helper (`js/keymenu.js`); HAZE behaves as before. The AUTOPILOT key sits left of HAZE, as in mock-up 1.
5. Status strip: there's no desktop "expanded panel"; the detail is in the tooltip and in the opened strip on a phone. On a phone the AUTOPILOT / HAZE keys get smaller names so the top bar stays two rows.
6. Live loses the whole stage-in-metres layer (with Stage), so calibrated heads' beams on Live are the plain layout beam lines; the solved-position beams are on Layout and in 3D. No test covered 3D Follow drag; one was added.
7. Dark room was on by default, so Live and Autopilot stage views now look lighter than before (the non-dark drawing).
8. Item 4: the walk-on / walk-off builders stay under the two cards until Part B's Moments.
9. Item 7: "Used by n palettes" counts palettes only (the built-ins use colour values, so most read 0); a colour scenes use is still refused on Delete with the server's reason.

**Part B (01/12/2026)**
1. The Playing-now padlocks are the Re-roll keeps (move / colour / palette / feel, remembered on that screen), as the brief says ("kept on re-roll"), not the v7 layer locks the plan named.
2. Holding with the Autopilot on plays the look outside the Autopilot (`ride_play` by `look`), so its own pick, history and clocks are left as they were; exit asks for a fresh look.
3. A held look also ends when a show or scene is picked by hand, or the Autopilot is switched on / off.
4. "This song" counts a gap only after a hit since the hold started (holding between songs doesn't exit at once), and works with Between songs off (no between-songs look then).
5. The old "Save this look as a scene" for the playing look is now each saved look's ⋯ › Save as a scene (save the look first). Tapping Walk-on / Walk-off in Moments plays it, replacing the two buttons.
6. Claude holds / exits through a new `/api/autopilot/look` route (Claude's writes are allow-listed); the page uses `/api/autopilot/action` like every live control.

**Part C (01/12/2026)**
1. Duplicate and + New rig copy the rig in the browser (read + save under the new name); only Rename needed a server route, so the running rig can follow its new name in one change.
2. + New rig asks for a name, then "Start from a copy of <rig>?" (Cancel = a blank rig: all lights, Generic rules, a log output).
3. The output state dot shows only for the running rig (outputs of other rigs aren't open).
4. The Rig tab's "curves" help paragraph went with the table; the type card carries the curves.

**Part D (01/12/2026)**
1. The page code stays in `views/midi.js` (rewritten) with a new `js/doespicker.js`, rather than a separate `inputs.js`; `seen.js` is unchanged and its list (groups, rules, colours, clear) folds under **Groups and every message heard** instead of a Groups… dialog.
2. MIDI learn (Autopilot page, an input row's Learn) still sets what the input does, replacing its other entries, as before; only the Does column adds several.
3. "Add" refuses a message an input already claims (it isn't "not named"), and the Heard box doesn't list those.
4. Adding to a device picked by name resolves to the existing device (id or name), so "TD-25 kit" goes into `td25`.
5. A picker can now open inside another (the Does list's light picker); the "one picker open at a time" rule skips the picker it sits in.

## Open items (assumed answer first)
1. Tap on the top-bar AUTOPILOT key exits a held look; otherwise on / off — yes.
2. Hold modes Until I exit / This song / 1 look included — yes.
3. Intensity curve on the fixture type only; rig overrides folded in on upgrade, running rig wins — yes.
4. Dark room removed outright — yes.
5. Stage (metres) and Follow drag leave Live; the 3D window has both (Layout keeps the stage layer for editing) — yes.
6. MIDI learn and Mapping sections removed once Does covers every action — yes (Part D table covers every ACTIONS entry).
7. Haze machine on both the Haze tab and Rig settings, one value — yes.
8. Glen's `0.05 shows.dms` is not used (review 4): the test builds its own `.dms` from the old per-head `head_trim` shape; nothing of Glen's goes in `tests/data/`. Glen checks his file on the build.
9. Several Does actions on one input: assumed allowed (format 15 MIDI step); the alternative is one action + role items only (no MIDI format change).
10. Claude can play / exit a look but not under gig lock — assumed (same as the v14 trim).
11. Moments' Edit opens the existing between-songs / walk builders — assumed; no new editor.
