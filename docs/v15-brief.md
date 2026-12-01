# 0.05 DMX Suite — v15 brief: layout pass from the screenshot review (01/12/2026)

Repo: Glen36-repo/0.05-dmx-suite. Save as `docs/v15-brief.md`. Builds on v14 (A, B, C merged) and the node_atom firmware (PR #39). Plan before writing code (`docs/v15-plan.md`). Rules unchanged.

Source: Glen's mark-up of the full screenshot set and the approved mock-ups, `0.05 DMX Suite - layout mock-ups v2.pdf` (OneDrive › Music › Claude outputs). Put the ten mock-up pictures in `docs/v15-mockups/` and build to them. Mock-ups 1–3 are the real app restyled; 4–10 are drawn with sample values (rig names, numbers and some fields are illustrative — the brief text wins over the picture).

Eleven items:
0. Show file upgrade for `head_trim` (bug, do first)
1. Top bar, status strip, Live stage bar
2. Autopilot banks: palette tiles and heading alignment
3. Autopilot: Feel, Darkness and Head trim boxed
4. Autopilot settings: Layers and Between songs boxed
5. Autopilot: Presets become Looks (playing state and exit)
6. Shows: Auto style tidy
7. Palettes: Named colours folded swatch row
8. Fixture types: compact cards, intensity curve moves here
9. Rig settings: rig tiles, grouped cards, haze machine picker
10. MIDI: one list for Inputs, Seen and Mapping

---

## 0. `head_trim` upgrade (bug)
A show saved by the first v14 Part B build has per-head trim:
`head_trim: {mh_a: {width, throw}, mh_b: {width, throw}, link: true}`. Current main expects `{width, throw}` for the whole rig and refuses the file: "show file error: autopilot head_trim: {width, throw} each -100 to 100 (the whole rig)". Glen's `0.05 shows.dms` is in this state.

- Loader accepts the per-head shape and converts it: linked or all heads equal → that value; otherwise the mean, with a one-line notice. `link` dropped. Backup first, as other upgrades.
- Test: the old shape loads, converts and round-trips; Glen's file (copy in `tests/data/`) loads.

## 1. Top bar, status strip, Live stage bar (mock-up 1)
- **AUTOPILOT key** in the top bar beside HAZE, built like the HAZE key: name on top, state under it (`LOW · 0:33` = set and time to the next look; `OFF`; `BETWEEN`). Green outline when on.
  - Tap = Autopilot on / off. Long-press / right-click = quick menu: LOW / MID / HIGH, Auto mood, Hold, Next look, Open Autopilot page.
  - While a saved look is held (item 5): amber, reads `LOOK` / the look's name; tap = back to Autopilot.
  - Works under gig lock. MIDI action `autopilot_toggle` (check for an existing one first).
- **Status strip**: each tile is dot + name only. Engine keeps its fps. The detail text ("no DMX hardware", "simulated input", "not set up: Setup > Connect to Claude", "1 open") moves to the tile's tooltip and the expanded panel. A tile that is warn / bad still shows its short reason.
- **Live stage bar**: remove the **Dark room**, **Stage** and **Follow** controls. Plan to say where Follow drag and the metres view stay reachable (3D window covers both) and remove dead code / strings. Dark room off = the current non-dark rendering on every stage view.

## 2. Autopilot banks (mock-up 2)
- Move FX, Colour FX and Palette headings sit on one line (same heading height with or without the ⓘ).
- Palette tiles are the same width as Colour FX tiles (same `minmax` as `.ride-col`), swatch strip on top, name on one line (ellipsis, full name in the tooltip), then `L M H` — three letters, lit for the sets the palette plays in, dim for the rest. Priority number unchanged.
- v14's rule still holds: no sideways scroll at any width.

## 3. Feel, Darkness, Head trim boxed (mock-up 3)
- Three cards side by side in the place the full-width sliders are now; they stack under ~1100 px.
- **Feel**: the Everything / Move / Colour tabs, then the sliders as label-left rows.
- **Darkness**: slider, value and source, Manual / Auto, Store for set. Auto's Min / Max / Time at Max open inside the card.
- **Head trim**: Width and Throw rows, Reset, "Limited by zone".
- Live controls keep their large hit targets.

## 4. Autopilot settings boxed (mock-up 4)
- **Layers** card: Together / Staggered in the card header; one table row per layer (changes every … looks, value, spread ± %). One short note instead of the paragraph.
- **Between songs** card: fields in a two-column grid; the between-songs look picker inside the card.
- Same values, same save behaviour; layout only.

## 5. Presets → Looks (mock-up 5 v2)
Replaces the Presets section on the Autopilot page.

- **Playing now**: one chip per layer (Move, Colour, Palette, Feel) naming what is playing, each with a padlock. Locked = kept on re-roll. **Re-roll unlocked** and **More like this**. Replaces the "Re-roll, keeping" tick boxes.
- **Saved looks**: a tile per saved preset — palette swatch, name, "Move · Colour" line, ⋯ menu (Update with now, Rename, Save as a scene, Add to setlist…, Delete). **+ Save this look** tile at the end. Existing presets carry over unchanged (same store, same ids; setlists that name a preset keep working).
- **Moments**: Walk-on, Walk-off, Between songs tiles with what they play and Edit.
- **Playing state** (how you know):
  - Amber banner across the card: `Holding "Band groove" · 1:12 · Autopilot is paused and won't change the look until you exit`.
  - The tile is amber with ▶, a PLAYING badge and the timer, and reads "tap again to exit".
  - Top-bar AUTOPILOT key amber, `LOOK` / name, on every page.
  - Playing-now chips and Re-roll are greyed while a look is held.
  - When Autopilot is choosing: green banner `Autopilot is choosing the looks. Next look in 33 s. Tap a saved look to hold it.`
- **Exit** (any of): **✕ Back to Autopilot** in the banner; tap the playing tile again; tap the top-bar key; Next look ▶; pick LOW / MID / HIGH; MIDI action `look_exit`. Tapping another saved look swaps straight to it.
- **Hold**: Until I exit (default) / This song / 1 look. "This song" exits at the next between-songs gap; "1 look" after the set's look time.
- Works under gig lock (performance control). MASTER, DRUM, haze and the safety rules are untouched by a held look.
- MCP: `autopilot_status` reports `held_look`, `held_for_s`, `hold_mode`; `set_autopilot` (or the existing preset tool — plan to check) can play / exit a look.

## 6. Shows › Auto style (mock-up 6)
- One card. Labels in one column; every option is the same chip (lit = allowed).
- Energy: Low / Mid / High segmented. Colours: chips with the colour's swatch, plus All / None. Head colours, Patterns, Movement: chips. Flash effects: Off / On.
- Same data; layout only.

## 7. Palettes › Named colours (mock-up 7)
Needed (palettes and Auto style refer to colours by name), but it shouldn't be a 13-row list.

- Folding section at the bottom of Palettes, shut by default (remembered per screen), header shows the count.
- Swatch chips in a wrapping row. Tap a chip → small editor: colour, value, Rename, Delete, "Used by n palettes" (delete refused or confirmed when in use, as now).
- **+ New colour** in the header.

## 8. Fixtures › Fixture types (mock-up 8)
- Three compact cards above the Channels table instead of one column of full-width dropdowns: **Type** (name, kind, sub-master, colour mixing, colour only, checked on the real light), **Movement and layout** (pan / tilt range, layout shape and size, and the v13 3D keys `size_m`, `beam_deg`), **Intensity curve**.
- **Intensity curve moves here from Rig settings**: output curve with its thumbnail, light curve, minimum on, 8 / 16-bit, the fixture's own curve setting, **Match…** and **Fade test**, and the 8-bit-with-a-curve warning.
  - Plan to decide the data: today the rig can override the type default ("Type default: Linear"). Assumed: the curve is stored on the type only and any rig override is folded into the type on upgrade (format bump + upgrade step + test). If two rigs override the same type differently, keep the running rig's and report it.
- Dropdowns sized to their content, not the page width.

## 9. Fixtures › Rig settings (mock-up 9)
Goal: several set-ups (full rig, small pub, acoustic) are easy to see, switch and copy.

- **Rig tiles** along the top: name, lights count, output, rule profile; the running rig marked RUNNING; others have **Run this rig** and **Edit**. **+ New rig** (blank or duplicate). Duplicate, Rename, Delete, Save for the rig being edited; "Editing: <rig>" always visible so it's clear when the edited rig isn't the running one.
- **Lights in this rig**: chips grouped by kind (Heads, Bars, Washes, Other), All / None, count in the header.
- Settings in cards: **General** (rule profile, grand master at start, master fade, scene / show fade), **Levels** (heads, bars, washes, kick, drum flash), **Haze**, **DMX outputs** (one row per output with its state dot), **Inputs**, **Tempo**.
- **Haze machine picker** in the Haze card (which light is the machine, shown with its universe and channel). Same setting as Perform › Haze › Machine — one value, two places. The address itself is still set in Patch.
- Intensity curves leave this tab (item 8); one line says where they went. Moving head limits stay on Heads.

## 10. MIDI: one list (mock-up 10)
Inputs, Seen and Mapping become one list. Monitor stays underneath.

- **Status dot on every input**: green = known and triggers something; blue = known, triggers nothing; yellow = heard, not named yet. Legend at the top; filter by device.
- **Heard, not named yet** box at the top (the Seen list's unmapped entries): message, times heard and how long ago, then inline **Name**, **Device** (existing device or new) and **Does**, with **Add** and **Ignore**. Adding moves it into its device's list. Clear stays. Gig lock: the list keeps filling, nothing can be added (as now).
- **Device cards** (FCB1010, Band kit, …): rows of dot, name, message, device tag, **Does**, detail (e.g. the lights a drum flash opens), Learn, ✕. Save as profile per device as now.
- **Does** is a multi-select drop-down of every action an input can drive (plan to build the list from the existing MIDI actions and drum-kit triggers, e.g. MASTER / DRUM / BLACKOUT toggles, grand master, haze actions, next / prev song, next step, tap tempo, autopilot actions, play scene…, flash FX…, drum flash → lights…, tempo beat, song start). Items with a target open a picker. More than one can be ticked.
- This replaces the separate MIDI learn row and the Mapping section: the map is what the Does column says. Existing maps, named inputs, roles, groups and drum-kit rows load unchanged; plan to state how roles / groups map onto device tag + Does and what, if anything, needs a format bump.
- Drum-kit calibration and "+ note" stay reachable from the row (in ✕'s neighbour ⋯ menu if the row gets crowded).
- MCP tools (`list_inputs`, `save_input`, `list_midi_seen`, `tag_midi_seen`, `get_midi_map`, …) keep working; plan to list any that change.

---

## Parts (one branch and PR each)
- **A — fixes and small layout**: items 0, 1, 2, 3, 4, 6, 7.
- **B — Looks**: item 5.
- **C — Fixtures**: items 8 and 9.
- **D — MIDI**: item 10.
- CHANGELOG, SCOPE, the manual pages and `get_guide` updated in each. UI text in `i18n/en.json`. Playwright checks at 1200 / 1600 / 390 px for every changed page.

## Acceptance
- Glen's current `0.05 shows.dms` opens on the new build.
- Top bar shows AUTOPILOT with the set and countdown; status strip is dots and names with fps on Engine.
- Autopilot page: palette tiles match Colour FX tiles; Feel / Darkness / Head trim are three boxes; settings boxed.
- A saved look can be started, is obviously playing from any page, and can be exited from the banner, the tile, the top-bar key and a pedal.
- A second rig can be duplicated from the full rig, edited and run without touching the first.
- A new drum pad hit shows yellow, is named, given a device and "Drum flash", and flashes lights without leaving the MIDI page.
- Nothing in the output changes where the brief says "layout only" (golden frames identical).

## Open items (assumed answer first)
1. Tap on the top-bar AUTOPILOT key exits a held look (assumed, approved in the mock-up); otherwise it's on / off.
2. Hold modes Until I exit / This song / 1 look are included (assumed).
3. Intensity curve is stored on the fixture type only; rig overrides are folded in on upgrade (assumed).
4. Dark room is removed outright, not moved to Setup › Appearance (assumed).
5. Stage (metres) and Follow drag leave the Live page; the 3D window is where they live (assumed).
6. MIDI learn and Mapping sections are removed once Does covers every action (assumed) — not kept as a folded "advanced" section.
7. Haze machine can be picked on both the Haze tab and Rig settings (assumed).
