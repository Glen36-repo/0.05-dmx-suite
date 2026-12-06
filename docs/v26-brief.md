# v26: Setup and editing usability (06/12/2026)

Repo: Glen36-repo/0.05-dmx-suite. Builds on `main` **after v24 (head setup UX) is merged**. v24 changes `view3d/headsetup.js`, `pointszones.js` and `setup.js`, which Part B builds on. Plan before writing code (`docs/v26-plan.md`). Rules unchanged: rule 8 (head limits and room zones enforced at output), gig lock refuses edits, every change backed up.

Covers GitHub issues **#85–#91**. Mockups (interactive): https://claude.ai/artifact/GeKskoXXEbTtV92T1zvSXo

| Part | Branch | Issues | Main files |
| --- | --- | --- | --- |
| A | `v26-a-fixes` | #85, #90 | `store.py`, `fixtures.py`, `midi/`, `views/midi.js`, `views/wizard.js`, `settings.py` |
| B | `v26-b-3d-setup` | #86, #87, #88 | `place3d.py`, `stagegeo.py`, `stagepoints.py`, `roomzones.py`, `zones.py`, `migrate.py`, `view3d/*` |
| C | `v26-c-editors` | #91, #89 | `stepedit.js`, `views/scenes.js`, `stageview.js`, `steps.py`, `views/heads.js`, `padreadout.js`, `headmount.js`, `clearcal.js` |

The three parts touch different files and can run in parallel. Before each PR: `git merge origin/main`, keeping both sides of `CHANGELOG.md` / `en.json` conflicts.

## Scope and constraints (all parts)
- Plain ES-module frontend: no build step, no new dependencies. All user-facing strings go in `dmx_suite/web/static/i18n/en.json`.
- Gate after every commit: `ruff check dmx_suite tests installer`, `mypy dmx_suite`, `pytest -q` (including `tests/test_v13_js_syntax.py` and the Node tests under `tests/js/`). Install Playwright + Chromium so the UI tests actually run (`pip install playwright && playwright install --with-deps chromium`, or `PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers` if it exists).
- MCP tools (`mcp_server.py`, `claude_tools.py`) follow every data change; `get_guide` updated.
- One `CHANGELOG.md` line per item under **v26**. Bump `dmx_suite/__version__` to `0.26.0` and tag after all three parts merge.
- Each PR body says `Closes #N` for its issues.

---

# Part A: fixes

## A1. Deleting a fixture is blocked by raw MIDI map entries (#85)
**Seen:** deleting `par_1`–`par_4` failed with `rejected: midi/default.yaml: unknown fixture or group 'par_4'`. The map held legacy raw mappings (`{type: note, channel: 10, number: 40, action: flash, fixtures: [bar_1, bar_4, par_1, par_4]}`, and the same for notes 38 and 42) that are not tied to a named input, don't show on the MIDI page, and can't be edited by `set_input_does`. They also duplicate the Band kit Snare / Hi-hat flashes.

**Fix:**
1. `delete_fixture` (UI and MCP) removes the fixture from every MIDI map `fixtures:` list, the same way it already removes it from rigs (layout, head limits). An entry whose list ends up empty is removed, and the result lists what was removed. One backup, one undo.
2. Where a reference still has to block a delete (a scene or look naming it), the error names the item and the entry (input / note / channel), not just the file.
3. Raw (unnamed) mappings show on the MIDI page as their own rows ("Raw: note 40 ch 10 → flash …") and can be edited or deleted there. On load, offer **Convert to an input** for each one; flag any that duplicate a Band kit pad ("also flashed by Snare").
4. Remove the three legacy ch 10 note 38 / 40 / 42 flashes from the 0.05 starter show (`starters.py` / the shipped `midi/default.yaml`).
5. The `open/<show>-claude` working copy kept the deleted fixtures after the delete. Check what writes that copy and that it syncs with the live show, or stops being left behind.

**Tests:** delete a fixture named in a raw and a named MIDI flash → the delete succeeds, both lists lose it, and undo restores both; an empty list → entry removed; a blocked delete names the entry; raw mappings round-trip through the MIDI page.

## A2. First-run wizard pops up again in a new browser tab (#90)
**Seen:** opening `http://localhost:8505` in a fresh Chrome tab (show set up and running) showed "Step 1 of 5 · How do your lights connect?".

**Fix:** keep wizard-done state in app settings (`settings.py`), not browser storage. Never offer the wizard uninvited when the open show already has outputs and fixtures. Setup › "Run setup wizard" still opens it on demand. "Close (don't show again)" writes the setting.

**Tests:** fresh browser context + a set-up show → no wizard; empty new show → wizard; the setting persists across restarts.

---

# Part B: 3D Setup (Stage / Moving heads / Points & zones)

## B1. Stage size: width changes depth; stage drawn about twice as deep (#86)
**Seen (Full rig):** stage plan 32 × 12 cells = 8.0 × 3.0 m; 3D stage 4.0 × 2.0 m; room width 4.0. The 3D depth is always width / 2, and it draws about twice as deep.

**Fix:**
1. Store and edit width and depth independently. One source of truth for stage size: the stage plan (metres = cells / `cells_per_m`). The 3D view reads it; editing in either place updates both.
2. Draw the floor from y = 0 (front edge) to y = depth and from x = −w/2 to +w/2 (origin front-centre, as `get_view3d` documents). Find and fix the half / full extent mix-up.
3. Room width is its own value, defaulting to at least the stage width.
4. Lights placed off the stage are valid (front-of-house fixtures pointing back at it). Changing the stage size never moves, clamps or warns about fixture places.

**Tests:** set width only → depth unchanged (3D and plan); 8 × 3 m → 3D floor 8 × 3 m with its front edge at y = 0; plan → 3D → plan round-trip equal; resizing leaves every `place3d` unchanged, including off-stage lights.

## B2. Setup panel: Stage and Moving heads tabs (#87, option A)
Mockup artboard **A**. The 3D Setup side panel gets tabs: **Stage · Moving heads · Points & zones** (B3).
- **Stage tab:** width, depth (B1), ceiling, room width, walls (None / Back / Back and sides), Add prop, Stage points, Centrelines.
- **Moving heads tab:** one card per moving head:
  - Header: name, fixture type, status badge (Approximate / Matched / Calibrated / Not set).
  - **Mounted:** three picture buttons, Upright / Hung / Side (not a dropdown). Writes the same rig `mount:` field the wizard / beam match / axis set use (one source). Changing the mount on a matched or calibrated head warns first, since it clears the match (v14 rule); the head becomes Approximate.
  - **Facing dial:** a circle with the audience marked at the bottom and an arrow for the front of the base, plus a Facing ° field and −45 / +45 buttons. Updates the 3D model live.
  - X / Y / Height (m).
  - **Match beam (2 marks)** and **Full wizard** stay as optional buttons (v24's head setup). Nothing on this card needs the wizard.
  - **Mirror mh_a → mh_b** under the cards (mirrored X and facing, same mount and height).
- Edits save straight away (no Save button), backed up, refused under gig lock.
- **Keep the haze** in the 3D view.

**Tests:** set Hung without the wizard → the rig `mount:` is written, the 3D model flips, the badge reads Approximate; mount change on a matched head → warning then match cleared; facing ±45 wraps 0–359; mirror works; gig lock refuses.

## B3. Points & zones rework (#88, layout P1: list in the panel)
**Seen:** points are per rig (the usable 10 live in `2_bars`; Full has only `drums`, angles only); points are stored as per-head pan / tilt with a word place (`x: centre, y: back, z: low`); some "points" are really limits (`pan_in_extent`, `pan_out_extent`, `front_edge`, `straight_down`); no room zones, no head zones, safe park off.

**Data:**
1. **Show-wide stage points in metres:** `points: <id>: {name, x, y, z, tags, fine: {<head>: {pan, tilt}}, fallback: {<head>: {pan, tilt}}}`, shared by every rig. Each head with a pose (matched / calibrated / approximate) solves its own aim every frame (existing stage-point code in `stagepoints.py`). `fine` = optional per-head offset; `fallback` = per-head angles used while a head has no pose. Scenes' `position: <point>` keeps working.
2. **Starter set** made from the stage size: Front L / C / R, Kit (Callen), Jamie, Chris, Stew, Glen, Audience L / R, Ceiling. Tagged band / stage / room. Draggable. Used by Follow and the Move FX `points` params.
3. **One zone model in metres** (`roomzones.py`): box (x, y range) + height band, `type: keep_out | black | allowed`. Keep out = beam slides round (existing hysteresis); Black = colour off inside; Allowed = beams stay inside. The v7 per-head % pad zones stay as an advanced option on the Heads page and are converted where possible.
4. **Safe by default:** a new show (and the migration) gets an **Audience** keep-out zone (in front of the stage, 1.0–2.0 m high, made from the stage size) and safe park on. A point inside a zone gets a warning.
5. **Migration** (`migrate.py`, backed up): copy every rig's points into the show-wide list (merge duplicates by name; word places become metres from the stage size; keep the angles as `fallback`). The 2_bars edge points (`pan_in_extent`, `pan_out_extent`, `front_edge`, `straight_down`) become head limits and are dropped as points (listed in the migration report).

**UI (P1):** the third tab in the 3D Setup panel:
- **Points:** list (colour dot, name, tag), **+ Add** (then click the floor), **Starter set**. The selected point's card has X / Y / Height (m), **Test: all heads here**, **Fine-tune** (per-head jog, saved to `fine`).
- **Zones:** list with a type dropdown (Keep out / Black / Allowed), **+ Draw zone** (drag a box on the floor, drag its top edge for the height band).
- **Safe park on blackout** tick.
- 3D view: markers with labels, zone boxes, both beams on the selected point; drag a marker to move it (heads follow live if previewing).
- The v24 Aim mode stays in this panel.

**MCP:** `list_points` / `save_point` / `list_room_zones` / `save_room_zone` reflect the new model; new `migrate_points` report tool (read-only preview).

**Tests:** a point made on Full shows on 2_bars; a head with a pose aims at x / y / z; a head without one uses `fallback`; fine offset applied; starter set from 8 × 3 m; Audience zone blocks a sweep through it; migration of the live show (fixture in `tests/`) gives the expected points, limits and report; gig lock refuses.

---

# Part C: editors

## C1. Step scene editor: colours vanish, edits lost when changing steps (#91)
**Reproduced** on a new step scene:
1. Select bar_2, pick red, **Record** → "Recorded into step 1" and the step chip gets a red dot, but the stage view still draws bar_2 dark. The stage view never shows programmer or step colours, so the light "disappears".
2. Unrecorded changes are silently lost when you click another step. The programmer carries across steps: after Add step, step 2 showed step 1's red bar_2, an earlier Lit % and an unrecorded wash_l blue ("2 in the programmer"). Back on step 1 (recorded red) the panel showed **green**, the leftover programmer, not the step.
3. Picking a swatch leaves the Red / Green / Blue sliders at 0.
4. Clicking another light silently drops the previous selection.

**Fix** (`stepedit.js`, `views/scenes.js`, `stageview.js`, `steps.py` as needed):
1. **Editing a step edits that step.** Colour, level, beam and pixel changes on the selected step write to that step as you make them (one undo entry per change, debounced). Record / Record over / Record as new step remain for building from the programmer.
2. If anything is still only in the programmer when you switch steps or scenes, ask **Record into step N / Discard / Cancel**. Never silently drop it.
3. Switching steps clears the programmer. The panel shows the selected step's values, labelled **set in this step** vs **from step N** (inherited).
4. The stage view draws each light with the selected step's resulting colour and level (including inherited values), live while picking, and shows the programmer on top while it holds something.
5. A swatch sets the RGB(W) sliders; the sliders show the current colour.
6. Selection: clicking a light selects only it (as now), but the panel heading names the light(s) being edited; Shift / Ctrl-click adds to the selection.
7. Lit % worked in testing; check it with no colour set and on every fixture type (bars, washes, pars, kick, heads). Glen reported he couldn't set a level.

**Tests (Playwright):** pick red on step 1 → click step 2 → click step 1 → red still there and drawn on stage; step 2 opens with an empty programmer and shows step 1's colour as inherited; switching with programmer-only changes → prompt; swatch red → sliders R 255 / G 0 / B 0; Lit % on each fixture kind is saved in the step.

## C2. Heads page: live control (#89)
Mockup artboard **Heads page**. **Keep the pan / tilt extent sliders** (two-handle range per axis) exactly as they work now.

**Seen:** with Autopilot running the pad dots jump around and nothing says whether a head is following the show or held; **Clear** (wipes the calibration) sits next to **Release** and looks the same; pan / tilt values are two unlabelled boxes (coarse, fine); no tilt limit on either head; mount and status don't show; "Store the held heads to a point" uses the old Across / Depth / Height words; two full-width pads already fill the page.

**Fix (`views/heads.js`, `padreadout.js`, `headmount.js`, `clearcal.js`):**
1. The Heads page is for live control. Mount, facing and position move to the 3D Setup Moving heads tab (B2). One **Set up in 3D** link (v24 deep link).
2. A state chip per head: **Show** (green), **Held by you** (amber, with **Release**), **Limited** (when a limit / zone is clamping).
3. Compact head cards in a grid (`repeat(auto-fill, minmax(420px, 1fr))`):
   - Header: name, mount and status (read-only, e.g. "Upright · Approximate"), state chip, ⋯ menu.
   - A smaller pad drawn in room directions using the mount (up = up, audience at the bottom, stage L / R), grey = outside the pan extent, the live dot, point markers.
   - "Beam is near <point>" (nearest stage point to the beam spot when the head has a pose).
   - **Go to** point buttons (show-wide points from B3; until B3 merges, the rig's points).
   - Pan and tilt extent sliders (unchanged). Show "no audience limit set" on tilt when there's no tilt limit and no Audience zone.
   - Values table: Coarse 0–255 / Fine / Angle for pan and tilt. The extent stays in % with degrees of the full range (e.g. "257–469° of 540°"); the live angle reads relative to front.
4. **Clear** and **Calibrate** move into the ⋯ menu, with a confirm listing what is affected (v22) and undo.
5. Group toolbar: **All to <point>**, **Fan**, **Converge**, **Mirror pairs**, **Release all**, **Zones**.
6. "Store the held heads to a point" saves a show-wide point (B3) from the held heads' beam spot. Until B3 merges, keep the current behaviour.

**Tests:** pad click → Held chip + Release; Release all → Show; Clear only from ⋯ with confirm; labelled values update from the engine frame; extent sliders behave exactly as before (existing tests stay green); cards wrap at narrow widths.

---

## Acceptance (on the rig)
- Delete a fixture that a drum pad flashes → it goes, the pad keeps flashing the rest.
- Second browser / phone → no wizard.
- 3D: set the stage to 8 × 3 m → floor 8 × 3 m; set mh_a Hung and facing 180° without the wizard → the model matches the real head.
- Points & zones: the starter set appears; Test on Stew → both heads land on Stew once matched; a sweep stops at the audience zone.
- Step scene: three steps, each with different bar colours, built without pressing Record → all three play back correctly, and the stage view shows each step's colours.
- Heads page: Autopilot running, grab mh_a → "Held by you"; Release → back to "Show"; extent sliders unchanged.
