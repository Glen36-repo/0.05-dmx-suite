# v26 plan

Brief: `docs/v26-brief.md`. Three parts built in parallel on their own branches; each part owns its section here.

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
