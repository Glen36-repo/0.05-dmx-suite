0.05 DMX Suite — bug run 09/12/2026
Repo: Glen36-repo/0.05-dmx-suite (checked at 5bf1ac9, PR #96 merged). Brief for Claude Code: one branch `fix/bugs-2026-12-09`, one commit per bug, CHANGELOG entry each. Rules unchanged.
B1. Drum page always scrolls sideways; doesn't grow with the window
Seen: Drum page kit table (Piece / Zone / Notes / Role / Weight / Floor / Tempo / Flash / Trigger / buttons) always shows a horizontal scroll bar, at any window width.
Cause:

* `style.css:95` `main { max-width: 1200px }`. Autopilot, Live, Layout and Monitor are released with `body:has(#page-X.on) main { max-width: none; }` (lines 506, 507, 628, 715). Drum isn't, so the page is capped at 1200 px however wide the window.
* The table is wider than 1200 px: `input.wide { min-width: 260px }` (lines 407 / 455) beats `.kit-table input.wide { width: 130px }` (line 740), so the Trigger field is 260 px+; the Flash cell (`.kit-flash`: light picker + % field) doesn't wrap.

Fix:

1. `body:has(#page-drum.on) main { max-width: none; }` next to the others.
2. `.kit-table input.wide { min-width: 0; width: 100%; }` and give the Trigger column the spare width (`.kit-table td:has(input.wide) { width: 100%; }` or equivalent).
3. Flash cell: picker text ellipsis, max-width ~200 px; % field stays beside it.
4. Keep `.table-scroll` as the fallback for genuinely narrow windows.

Accept: no sideways scroll at 1280, 1600, 1920 px; table widens with the window (Trigger field takes the extra room); at 760 px scroll is allowed. Other pages unchanged.
B2. Drum page Flash drop-downs cut off
Seen: opening a Flash light picker in the kit table, the list is clipped by the table's box (only All / None, "Moving heads", mh_a visible, with a tiny inner scroll). Worst on the bottom rows.
Cause: `picker.js` builds a `<details class="picker">`; `.picker-body` is `position: absolute` (`style.css:904`). The kit table sits in `.table-scroll` (`overflow-x: auto`, line 645) and is itself `.grid-table` (`display: block; overflow-x: auto`, line 421). Any overflow other than visible clips on both axes, so the absolute list is cut at the table edge.
Fix (in the shared picker, so every table benefits — Fixtures, Autopilot, Palettes use it too):

1. On open, position `.picker-body` `position: fixed` from the summary's `getBoundingClientRect()`; width = max(summary width, content), clamped to the viewport.
2. Open downward if there's room, else upward; `max-height` = the room on that side minus 8 px (floor ~200 px).
3. Reposition on window resize and on scroll of any ancestor (capture-phase `scroll` listener while open); close if the summary scrolls out of view.
4. Keep the existing phone rule (`style.css:920`, bottom sheet) and the in-place `.does-target` rule (line 1300) unchanged.
5. The table's poll redraw (`kit.js:76`, `busy()`) must treat an open picker as "in use" so a redraw doesn't close it mid-pick (check it already does).

Accept: on the Drum page every Flash picker opens fully visible, including the last row (opens upward); scrolling the page or table keeps it attached or closes it cleanly; same picker in Fixtures › Groups and Autopilot still works; phone sheet unchanged.
B3. Move FX master size doesn't change most Move FX
Seen: moving the Master size (slider / CC) changes nothing on most Move FX.
Cause (checked on the live rig via `list_fx`, 09/12): the v22 format-20 migration (`versions.py` `_rig_19_to_20`) pinned every pre-v22 shape FX to `size: as_before`. `movemaster.kind()` → `as_before` → `fxbanks._apply_ride` skips the Master path, so Master is ignored. Live rig: 17 Move FX pinned `as_before` (pan_sweep, tilt_sweep, circle, figure8, fan, swim, float, crossfire, audience, ballyhoo, mirror, pendulum, spiral, shape, lissajous, tilt_nod, contrast); only the 4 added after v22 follow Master (random_points, searchlight, beat_step, can_can). Code works as briefed; the migration default is wrong for how Glen uses it.
Decision (Glen, 09/12): proper fix only; don't switch the live rig by hand.
Fix:

1. Migration `_rig_20_to_21` (format 21): every Move FX at `size: as_before` → key removed (follows Master). FX with a size in metres keep it. Report lists what moved. Backup as usual.
2. Autopilot page Master size control: line under it "Following Master: n of m Move FX"; if any don't, a Put all on Master button (clears `as_before` and metre overrides after confirm).
3. Each FX tile / panel shows its size source clearly: `Master`, `4.0 m (own)`, `As before (ignores Master)`.
4. MCP: `set_fx_size {fx: "all", size: "master"}` for the bulk case; `autopilot_status` reports how many follow Master.
5. Tests: rig at format 20 with `as_before` loads at 21 with Master on all shape FX; Master 1 m vs 6 m changes the drawn size of circle / pan_sweep; metre override untouched; `.dms` round trip.

Accept: on the rig, Master slider / CC visibly resizes every shape Move FX the Autopilot runs; an FX given its own metres still ignores it and says so.
Open: should Master also override FX with their own metres (i.e. a hard master)? Assumed no: own metres win, "Put all on Master" is the way to clear them.
F1. New Move FX: Random positions moving (`random_moving`)
Want (Glen): picks random spots and moves to each over a set time (e.g. 2 s), then straight on to the next, so the heads are always moving — never stopping, never dark.
Why the existing ones don't do it:

* Random positions (`random_points`): moves dark (`dark_move_s` 0.6) and holds at each spot.
* Searchlight (`searchlight`): lit, but holds for `hold_ratio` (0.45) and eases to a stop at every spot (smoothstep), even at hold 0.

Decisions (Glen, 09/12): curve through the spots (no stop); available in low mood too, slower there.
Build (new pattern in `effects/ride.py`, item in `fxbanks.py`):

1. Item `_m("random_moving", "Random positions moving", "random_moving", 0.4, "mid", ("low", "mid", "high"), 2, 0.25, spread=1.0)` — period 2 s = time per spot.
2. Path: a smooth curve through the random spots (centripetal Catmull-Rom through spot k-1, k, k+1, k+2), so the beam passes through each spot without stopping. Speed never drops to zero. Stateless from the seed like `_random` / `_searchlight` (use `_disc_spot` for spots, so footprint, stage / head space and calibrated heads behave the same).
3. Params: Time per spot (`period_s`, 0.5–10 s, default 2); Low mood time per spot (default 5 s; the Autopilot uses it when it picks this FX in low mood); beats (0 = use the time; n = one spot every n beats, follows tempo; low mood doubles n); spread (heads out of step, default 1 = each head its own path); mirror (right heads mirror left); tags / points (optional: only these saved points, as `random_points`).
4. Never dark; Ride speed scales the time per spot; Master size sets the footprint (`FACTOR["random_moving"] = 0.5`, follows Master from the start — add to `AFTER_20`); head trim, limits and zones apply after (rule 8).
5. Head speed guard: if the move between two spots is faster than the head's `move_speed` (fixture type pan_s / tilt_s), shorten that hop toward the target so the real head keeps up (no lag / overshoot vs the 3D view).
6. FX settings panel, Autopilot bank tile, 3D preview, `list_fx` / `save_fx` / `get_fx` all pick it up like the other Move FX; i18n label + help line.
7. Tests: position changes every frame (no two consecutive frames equal over 10 s); passes through spot k at t = k × period (± one frame); never adds to `run.dark`; beats mode steps on tempo; low mood uses the low time per spot; same seed → same path; limits / keep-out zone clamp still applies.

Accept (on the rig): with 2 s, both MHL36s and the uKing minis drift continuously round the stage, a new spot every ~2 s, no pauses, no blackout, staying inside head limits and out of the audience zone; in a low-mood song the same FX drifts at ~5 s per spot; slider / CC Master size makes the area bigger / smaller.
