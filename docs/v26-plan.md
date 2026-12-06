# v26 plan (setup and editing usability)

Brief: `docs/v26-brief.md` (#85–#91). Three parts built in parallel on `main`; each part owns its own section
below so the three plans merge cleanly.

## Part A: fixes (`v26-a-fixes`, #85, #90)

One commit per item, gate after each (`ruff check dmx_suite tests installer`, `mypy dmx_suite`, `pytest -q` with
Playwright + Chromium so the UI tests run). CHANGELOG lines under **v26**.

### A1. Fixture delete vs MIDI map entries (#85)
1. **Delete strips MIDI maps** (`store.remove_fixture`, so the UI and MCP `delete_fixture` both get it): every
   `midi/*.yaml` mapping with a `fixtures:` list (named or raw) loses the fixture, including pixel selections of it
   (`bar_1:px3`). An entry whose list ends up empty is removed. It is the same single `apply` as the patch and rig
   edits, so one backup and one undo restore everything. The UI / MCP result lists what was removed (`notes`).
2. **Blocked deletes name the entry**: MIDI map flash fixture errors carry the entry (`input snare`,
   `note ch10 #40`) as well as the file; looks and scenes already name the item.
3. **Raw mappings on the MIDI page**: `/api/inputs` returns `raw` rows (message, label, and `also` = named inputs
   on the same message that already do the same action, e.g. "also flashed by Snare"). A "Raw mappings" card lists
   them with **Convert to an input**, **Edit** (flash fixtures) and **Delete**. Store methods
   `raw_mapping_delete / _convert / _edit` (backed up, refused under gig lock); convert reuses
   `migrate.mappings_to_inputs` for the one entry and refuses when the target input already has that action
   (delete the duplicate instead). MCP `list_raw_mappings` / `edit_raw_mapping`.
4. **Starter show**: neither the shipped `shows/midi/default.yaml` nor `starters.py` holds the legacy ch 10
   note 38 / 40 / 42 flashes on `main` any more; a test now keeps it that way. Shows that still carry them get the
   Raw mappings card (3) to convert or delete them.
5. **`open/<show>-claude` working copy**: written by `DmxTools` (MCP) for a `.dms` show; it only re-unpacked when the
   `.dms` file changed, so with Manual save (v7) or before the app packed a change, Claude kept reading the old
   fixtures. Fix: before each tool call, when the app has the show open (its lock is live), mirror the app's own
   working copy into Claude's when their content differs (state hash updated so it is not later taken for unsaved
   changes).

### A2. Wizard-done state in app settings (#90)
- Found: the done / closed state was already in app settings (`settings.json` `wizard`: done / skipped), not the
  browser. The wizard still opened in a new tab because it was offered whenever that setting was unset, whatever
  the open show (closing it with Esc never writes it). So the fix is the second half of the brief: never offer it
  over a set-up show.
- `App.show_set_up()`: lights and outputs, and not an untouched copy of the starter show (a new show file is made
  from the shipped show, which has placeholder outputs and lights, so "has outputs and fixtures" alone would never
  offer the wizard to a new user). `/api/settings` adds `show_set_up` and `offer_wizard`; `views/wizard.js` uses
  `offer_wizard`. Setup › "Run setup wizard" still opens it; "Close (don't show again)" writes the setting.
- Tests: fresh browser context + set-up show → no wizard; empty new show → wizard; setting persists across a
  restart (settings file).

### Decisions
- Raw mapping **Edit** is limited to the flash fixture list; other raw actions are converted or deleted (a
  converted entry gets the full Does editor).
- No automatic removal of legacy raw flashes from existing shows: they show as raw rows flagged as duplicates, so
  nothing changes without the user seeing it.
- The Fixtures page **Save** of the whole patch table (`put_patch`) still refuses a patch that drops a light a MIDI
  entry names; the per-row ✕ (`remove_fixture`) is the delete and now cleans up. Left as is: Save is an edit of
  the table, not a delete.
- Gate: ruff + mypy + the touched / related tests after each commit, and the full `pytest` (Playwright UI tests
  included) on each committed head in a separate worktree (the cloud box has 2 CPUs; the full suite takes ~40 min).

---

# Part B: 3D Setup (Stage / Moving heads / Points & zones) — #86, #87, #88

Branch `v26-b-3d-setup` from `main` (v24 merged: `view3d/headsetup.js` has the four-step place flow). Three batches,
one commit each, gate after each (`ruff`, `mypy`, `pytest -q` with Playwright + Chromium).

## B1. Stage size: one source of truth (#86)

**What was wrong.** The 3D stage size came from `room: {width, depth}` (which the 3D panel's "Stage width / depth"
fields wrote), else the calibration's `stage`, else a guess from where the lights are. The stage plan (Layout) has no
stored size at all: it is the extent of the lights in cells. So the two never agreed (Full rig: plan 32 × 12 cells =
8 × 3 m, 3D 4 × 2 m) and "room width" and "stage width" were one value. The floor geometry itself is drawn correctly
(`PlaneGeometry(W, D)` at y = D / 2, so y = 0 … D, x = −W/2 … +W/2); the wrong size was the input.

**Data.** A rig gets `stage_size: {width, depth}` in metres (both stored, each 1–50 m). It is the stage plan's size:
the plan shows it as cells (`× cells_per_m`, 4). `place3d.stage_size(rig)` reads, in order:
1. `stage_size:` (set from the 3D Stage tab or the Layout page),
2. the stage plan's extent (lights on the layout grid, cells / 4) when the rig has a layout,
3. the calibration's `stage`, then legacy `room: width / depth`, then the old guess from the lights.

`layout_view` (Layout, `get_layout`) reports the same size in cells, flagged `set` when stored. Editing either place
writes the one `stage_size:` key, so plan → 3D → plan round-trips exactly.

**Room width** is its own value: `room.width` is now the room's width (walls), shown as at least the stage width;
missing = stage width + 2 m. `room.depth` (legacy) is kept as read but no longer used for the stage.
No format bump: `stage_size:` is additive and old rigs keep working (they read the plan's extent).

**Places are never touched**: changing the stage size doesn't move, clamp or warn about any `place3d` (lights off the
stage, e.g. front of house, are valid).

**API / MCP.** `POST /api/view3d/room` takes `stage_width`, `stage_depth` (→ `stage_size:`), `width` (room width),
`ceiling`, `walls`; MCP `set_room` documents the same; `get_view3d` returns `stage` (from the one source) and
`room.width` (effective). Backed up; refused under gig lock (store).

**Tests.** width only → depth unchanged (3D and plan); 8 × 3 m → 3D floor 8 × 3 m with its front edge at y = 0;
plan → 3D → plan equal; resizing leaves every `place3d` unchanged (an off-stage light included); room width separate.

## B2. Setup panel tabs, Moving heads cards (#87, option A)

**Tabs** at the top of the 3D Setup side panel: **Stage · Moving heads · Points & zones** (remembered per window).
- **Stage**: Stage width / depth (B1, "Same size as the stage plan"), Room: ceiling, room width, walls (None / Back /
  Back and sides); the selected light's block (x / y / z, pose, face, flip, Set up head), helpers, props
  (Add prop), Stage points (→ Points & zones tab), Centrelines (overlay toggle). Undo / Save / Confirm / Tape stay for
  the light places (unchanged behaviour).
- **Moving heads**: one card per moving head (not colour-only), in patch order:
  - header: id, fixture type name, badge **Not set** (no mount) / **Approximate** / **Matched** / **Calibrated**
    (`match.badgeOf`, plus Not set);
  - **Mounted**: three picture buttons Upright / Hung / Side (Side then shows L / R), writing the rig `mount:` through
    the same path as the wizard and beam match (`/api/view3d/place` `mount` → `calibration.set_mount`). On a matched /
    calibrated head it asks first ("clears the match"), then the head is Approximate (v14 rule);
  - **Facing dial**: SVG circle, audience marked at the bottom, an arrow for the front of the base, a Facing ° field and
    −45 / +45 buttons (wraps 0–359). Saves `place3d.face`. On a matched / calibrated head it also asks first and clears
    the match (the pose was solved for the old facing) — server side: a `face` change on a head with a pose drops it;
  - X / Y / Height (m) → `place3d.at` (a calibrated head's position moves its pose, badged Approximate, as v14);
  - **Match beam (2 marks)** and **Full wizard** (v24 Set up head) as optional buttons;
  - every edit saves at once (no Save button), backed up, refused under gig lock (the store), the 3D model updates
    on the static reload.
- **Mirror mh_a → mh_b** under the cards (pairs `_a/_b`, `_l/_r`, `_1/_4`, `_2/_3`): mirrored x and facing, same
  mount, y and height — one `/api/view3d/place` write.
- The haze stays in the 3D view (no change to `live.js` haze).

**Tests (Playwright + API).** Hung without the wizard → `mount: {mh_a: hung}` written, the model's pose hung, badge
Approximate; mount change on a matched head → confirm, match cleared; facing ±45 wraps; mirror; gig lock refuses.

## B3. Points & zones (#88, layout P1)

### Data model: `points.yaml` (new optional show file, kind `points`)

```yaml
version: 20
points:                       # show-wide: every rig uses them
  kit:
    name: Kit (Callen)
    x: 0.0                    # metres, origin front-centre at floor level (stage frame)
    y: 2.6
    z: 0.8
    tags: [band]
    fine: {mh_a: {pan: 0.004, tilt: -0.002}}       # optional per-head offset (0-1 of the range) on the solved aim
    fallback: {mh_a: {pan: 0.42, tilt: 0.30}}      # per-head angles while a head has no pose
zones:                        # one zone model, metres
  - {name: Audience, type: keep_out, x: [-5.0, 5.0], y: [-6.0, -0.5], z: [1.0, 2.0]}
  - {name: Pillar, type: black, shape: circle, centre: [2, 1], radius: 0.5, z: [0, 3]}
safe_park: true               # blackout points calibrated heads at the floor near them
migration: {date: 06/12/2026, report: [...]}       # written once by the migration (below)
```

- Point ids are the old point-name rule (`a-z0-9_-`, ≤ 40), so scenes' `position: <point>` and Move FX `points`
  params keep working. `name` is the display name.
- **Aim per head**: a head **has a pose** when it is calibrated / matched / axis-set (`rig.pose`) or when its mount
  has been set (`mount:`; the approximate pose from its 3D place + mount, `place3d.approx_pose`). With a pose the head
  solves its own pan / tilt to (x, y, z) inside its limits (`stagegeo.aim`), then adds `fine`. Without one (badge
  Not set) it uses `fallback`. Solved once per load (the existing `with_stage_points` path), so every effect that
  reads `Palettes.position` is unchanged.
- **Loading**: `load_rig` reads `points.yaml` beside `rigs/` and lays it over the rig: show-wide points become rig
  `Point`s (`at` = x / y / z, `heads` = fallback, `fine`, `label` = name) — they win over a rig's legacy `positions:`
  of the same id; zones are appended to `room_zones` (legacy rig zones still load, by name, show-wide wins); the
  show's `safe_park` (if given) replaces the calibration's. No format bump: the file is additive.
- **Zones**: `stagegeo.Box` gains `type` (`keep_out` | `black` | `allowed`; `black: true` still reads as type black).
  Keep out = the beam slides round (existing hysteresis, `roomzones.RoomFollower`); Black = colour off while the
  beam crosses it; Allowed = while any allowed zone exists, the beam's end (where it meets the floor, else 30 m out)
  must be inside one (x / y footprint) — the follower treats leaving as blocked, so heads stop at the edge. Room zones
  guard heads with a real pose (calibrated / matched / axis), as rule 8 says today: an approximate pose is a guess
  and could block the wrong place. The v7 per-head % pad zones stay on the Heads page as the advanced option
  (unchanged).
- **Warnings**: a point inside a zone → `point <id> is inside zone <name>` (show check and the panel).
- **Writes**: `ShowStore.put_point` / `delete_point` / `rename_point` now write `points.yaml` (one write path for the
  Heads page, Calibrate page, 3D panel and MCP). `at` → x / y / z, `heads` → fallback (merged on "store"),
  `description` → name. Deleting removes the show-wide point and any legacy rig copy. Room zones
  (`calibration room_zone / room_zone_delete`, MCP `save_room_zone`) and safe park write `points.yaml` too.
  Gig lock refuses all of them (the store); every write is backed up.

### Starter set (from the stage size W × D)

| id | name | x | y | z | tag |
| --- | --- | --- | --- | --- | --- |
| front_l / front_c / front_r | Front L / C / R | −W/3, 0, +W/3 | 0.25 | 0 | stage |
| kit | Kit (Callen) | 0 | 0.87 D | 0.8 | band |
| jamie | Jamie | −0.31 W | 0.4 D | 1.6 | band |
| chris | Chris | +0.31 W | 0.4 D | 1.6 | band |
| stew | Stew | 0 | 0.33 D | 1.6 | band |
| glen | Glen | −0.15 W | 0.53 D | 1.6 | band |
| audience_l / audience_r | Audience L / R | ∓W/4 | −3.0 | 2.6 | room |
| ceiling | Ceiling | 0 | D / 2 | ceiling | room |

(The mockup's 8 × 3 m positions, scaled.) **Starter set** adds the missing ones; existing ids are left alone.

### Safe by default

**Audience** keep-out zone: x = ±(W/2 + 1), y = −max(3, 2 D) … −0.5, z = 1.0–2.0 m. Written with `safe_park: true` by
the migration, which also runs on a brand-new show (a new show is a copy of the starter shows, migrated at its first
start).

### Migration (`migrate.points_to_show`, `ShowStore.migrate_points`)

Runs at start-up after the format upgrade (`cli.start_session`), once: when `points.yaml` has no `migration:` record.
One backed-up commit (`.backups`, the originals of every file it changes). Steps:
1. Every rig's `positions:` → show-wide points. Rigs in name order; duplicates merge by id (first rig's place and
   name win; `fallback` angles are merged per head, first wins).
2. The four edge points `pan_in_extent`, `pan_out_extent`, `front_edge`, `straight_down` are **not** copied. In the
   rig that had them, each head's pan limit becomes [min, max] of its in / out pan, and tilt [min, max] of its front
   edge / straight down tilt, intersected with any limit it already had (narrower only; an empty intersection keeps
   the old limit and is reported). Written to that rig's `head_limits:` (%).
3. A point with `at` keeps it; otherwise the word place becomes metres from that rig's stage size (x left / centre /
   right → −W/3 / 0 / +W/3; y front / middle / back → 0.15 D / 0.5 D / 0.85 D; z floor / low / mid / high / ceiling
   → 0 / 0.5 / 1.2 / 2.0 / ceiling). Angles are kept as `fallback`; tags and description (→ name) kept.
4. Rig `room_zones:` → show-wide `zones:` (`black: true` → type black, else keep_out; duplicates by name, first wins).
5. The Audience zone is added (from the running rig's stage size) unless a zone named Audience exists;
   `safe_park: true`.
6. Rigs lose `positions:`, `room_zones:` and `calibration.safe_park`.
7. The report (one line per point moved / merged, limit set, point dropped, zone moved / added) is stored under
   `migration:` and shown in the Points & zones tab; MCP `migrate_points` returns it (a read-only preview of what
   would happen when it hasn't run yet).

**Fixture**: `tests/data/v26_live_show/` — the shipped show plus a `2_bars` rig with the ten Daslight-era points
(edge points included, word places, angles only) and Full with `drums`; the test copies it, migrates, and checks
points, limits, zones, report, backup and that a second run does nothing.

### UI: the Points & zones tab (P1)

The tab hosts the Points & zones panel (`pointszones.js`); the toolbar's Points & zones button opens Setup on that tab
when Setup is open, else the floating panel as before (so it still shows, read-only, under gig lock).
- **Points**: list (colour dot by tag, name, tag), **+ Add** (then click the floor; name it), **Starter set**. The
  selected point's card: X / Y / Height (m), **Test: all heads here** (each head to its own aim / fallback, held like
  the Heads page), **Fine-tune** (per-head pan / tilt jog, saved to `fine`), Delete; "inside zone" warning.
- **Zones**: list with a type dropdown (Keep out / Black / Allowed) and delete; **+ Draw zone** (box: two corners on
  the floor; circle: centre then edge) with the From / To height band.
- **Safe park on blackout** tick.
- **Migration report** (collapsed) when there is one.
- 3D: markers with labels, coloured by tag, the selected one larger; zone boxes coloured by type; drag a marker to move
  it (saves x / y).
- The v24 Aim mode stays in this panel.

### MCP

`list_points` (show-wide model, per-head aims), `save_point` (x / y / z, name, tags, fine, fallback; `rig` ignored),
`list_room_zones` / `save_room_zone` (type), new `migrate_points` (read-only preview / the stored report),
`starter_points`; `get_guide` updated.

### Tests

A point made on Full shows on 2_bars; a head with a pose aims at x / y / z; a head without one uses `fallback`; fine
offset applied; starter set from 8 × 3 m; the Audience zone blocks a sweep through it; allowed zone holds a head
inside; migration of the fixture show (points, limits, report, idempotent, backed up); gig lock refuses; UI: tabs,
list, Test, Starter set, zone type.

## Decisions taken overnight (for Glen to check)
1. Points are shared by every rig (the open item's assumed answer).
2. `stage_size:` is the stored source; rigs without it read the stage plan's extent, so Full's 3D stage becomes 8 × 3 m.
3. Room zones and safe park act on heads with a real pose (calibrated / matched / axis), not approximate ones.
4. Approximate heads (mount set, not matched) solve points from their 3D place; heads with no mount use `fallback`.
5. The edge points become limits only on the rig that had them (2_bars); copy them to Full on the Heads page if wanted.
6. Allowed zones test where the beam lands (x / y footprint).
7. The zone height band is typed (From / To) rather than dragged.
8. Migration runs at start-up once, backed up; no format bump (all keys additive).

---

## Part C: editors (`v26-c-editors`, closes #91, #89)

Built unattended overnight (06/12/2026). Decisions made without Glen are marked **Decision** and repeated in the PR.

### C1. Step scene editor (#91)

Reproduce first: `tests/test_ui_v26_steps.py` (Playwright) written before the fix, red on `main`:
- red picked + Record on step 1 → the stage view still draws bar_2 dark;
- unrecorded programmer values silently dropped / carried on a step switch;
- the panel shows the leftover programmer, not the step;
- a swatch leaves the RGB sliders at 0;
- Lit % on each fixture kind.

Fix:
1. **Write target** (`stepedit.js`): a two-way switch above the programmer, **This step** (default) / **Programmer**. In This step mode every colour, level, beam, position and pixel change writes straight into `steps[current].set[target]`; the step list, thumbnails and set / tracked labels update at once. Undo: one entry per burst of changes (debounced 400 ms, so a slider drag is one undo). Programmer mode keeps the v4 buffer and the four Record buttons (Capture and Paste values always fill the programmer).
   **Decision:** a switch rather than removing the programmer, so Record / Record over / Record as new step / Update step keep working for people who build from the programmer (brief: "remain for building from the programmer").
2. **Guard** on leaving a step (list click, ◀ ▶, PageUp / PageDown, go-to box, add / insert / duplicate / delete / drag), opening another scene, New, or turning steps off: when the programmer holds anything, a dialog asks **Record into step N / Discard / Cancel**. Nothing is dropped silently.
3. **Switching steps clears the programmer.** The panel shows the selected step's values: **set in this step** vs **from step N** (inherited, was "tracked from step N").
4. **Stage view = the step** (`/api/steps/render`, `app.step_render`): the scene with the programmer laid over the selected step is parsed and rendered once (only that step, tracking included) through a fresh rule layer with MASTER on and full masters, and returned in the same per-light shape as the live feed (`fixture_view` factored into `_fixture_items(frames)`). The Scenes page grid draws that while a step scene is open, re-asked (debounced 80 ms) after every change, so it is live while picking and shows the programmer on top. Nothing is sent to the rig (Live still does that).
   **Decision:** server-side render rather than a JS copy of colour / lit / pixel maths, so the stage view can't drift from playback.
5. **Swatches drive the faders**: the RGB(W) / amber / UV faders are 0–255 and show the current colour (a named or hex colour is converted; `off` = all 0).
6. **Selection heading**: the panel heading names the light(s) being edited ("Editing: bar_2, bar_3"); Shift / Ctrl-click on the stage adds (the grid already does; the heading makes it visible).
7. **Lit %**: tracked per target in `steps.parse_steps` - a step that sets `lit` without a colour uses the colour that target tracks from earlier steps (and a colour without `lit` keeps the tracked `lit`). That was why a level couldn't be set: a lone `lit` had no colour to cut. The Lit % row is shown for every fixture kind (bars, washes, pars, kick, heads).
   **Decision:** tracking is by target name (`bars`, `bar_2`), as the editor writes them; a group and its member are separate targets.

Tests: `tests/test_ui_v26_steps.py` (browser) and `tests/test_v26_steps.py` (lit tracking, `/api/steps/render`). Existing step-editor tests that drive the programmer switch to Programmer mode first; "tracked from step 2" → "from step 2".

### C2. Heads page: live control (#89)

Mockup: Heads page artboard. Pan / tilt **extent sliders unchanged** (same elements, same handlers, existing tests green).

1. Header: "Autopilot is driving the heads" / "The show is driving the heads" status and **Set up in 3D** (the v24 deep link, unchanged id).
2. **Group toolbar** (`#heads-toolbar`): **All to** \<point\> + Go, **Fan**, **Converge**, **Mirror pairs**, **Release all**, **Zones**, Fine.
   - Fan: heads in layout order (stage left to right) spread evenly across the middle 60 % of each head's pan extent, tilt kept.
   - Converge: heads with a pose aim at the stage centre (x 0, y depth / 2, z 1 m) through `/api/aim`; heads without one copy the first head's pan / tilt.
   - Mirror pairs: heads in layout order taken in pairs; the second of each pair gets the first's pan mirrored round the middle of its pan extent, same tilt.
3. **Head cards** in a grid (`repeat(auto-fill, minmax(420px, 1fr))`), `data-pad` kept on each card:
   - header: name, live status (held / show + angles, zone note), "Upright · Approximate" (mount and badge from the 3D places, read-only), **state chip** (Show green / Held by you amber / Limited), **Release** (only while held), **⋯** menu with **Clear calibration…** (v22 confirm listing what's affected, then Undo) and **Calibrate…** (opens Set up head in 3D for this head).
   - a smaller pad (220 px) with room directions: up, audience ↓, and stage L / R on the sides worked out from the head's pose (hidden when the head has no pose). Grey = outside the pan extent (the v8 shading), the live dot, point crosshairs.
   - "Beam is near \<point\>": the stage point nearest the beam's floor spot (heads with a pose and points with metres); "—" otherwise.
   - **Go to** buttons for the rig's points that hold this head (show-wide points arrive with Part B).
   - Extent sliders as now; the labels add "of 540°"; tilt adds "no audience limit set" when the tilt extent is the full range and there is no room zone.
   - Values: the v22 readout as a labelled table: **Coarse 0–255 / Fine / Angle**; Angle reads from the front (pan 0° = straight at the audience, + towards stage left; tilt = degrees below level) on heads with a pose, else from centre.
4. "Store the held heads to a point" keeps the current behaviour until Part B's show-wide points merge.

Tests: `tests/test_ui_v26_heads.py` - pad click → Held chip + Release, Release all → Show, Clear only from ⋯ with its confirm, labelled values follow the engine frame, toolbar buttons move the heads, cards wrap at narrow widths, the existing extent-slider tests unchanged.
