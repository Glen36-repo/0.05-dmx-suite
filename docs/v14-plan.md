# v14 build plan (30/11/2026)

Brief: `docs/v14-brief.md`. Base: `main` after `v13-build` is merged into it (v13 was only on `v13-build` when the brief was written). Parts as the brief: **A** fixes and small 3D (items 3, 4, 5), **B** head trim (item 2), **C** beam match (item 1). One branch and PR each, stacked A → B → C (`v14-a-fixes`, `v14-b-trim`, `v14-c-match`); **stop after each part for a rig test**. One commit per item with its tests; `ruff`, `mypy`, `pytest` green before each push. CHANGELOG and SCOPE updated in each part.
Rules unchanged. Every rule keeps its tests under both profiles (`tests/rulecheck.py`). New rule tests: trim never puts a beam in a room zone or past a limit (rule 8); match jogging and the test click go through the rule layer (rule 8); bar flip and Names change no frame (viewer).

Reuse first: `stagegeo.py` (LM solver, `aim`, `beam`), the v9 calibration session (`calibration.py`: head lighting, held positions, guard, backups), the v13 3D Setup panel / click-to-room / snaps (`js/view3d/setup.js`), `approxPose` (`js/view3d/models.js`), the calibrate page's aim pad (`js/views/calibrate.js`), the existing overlay toggle, and `set_between`'s gig-lock lift. New modules only where nothing fits: `dmx_suite/headtrim.py`, `dmx_suite/beammatch.py`, `js/view3d/match.js`.

## Answers to the brief's "plan to confirm" points
| Point | Answer |
|---|---|
| `match_*` MCP names | **They clash.** `match_start {type}`, `match_set {step, value}`, `match_save` are the v10 light-curve match wizard (`mcp_server.py`, `/api/curves/match`). Beam match uses **`beam_match_start`, `beam_match_set`, `beam_match_solve`, `beam_match_test`, `beam_match_save`, `beam_match_cancel`**; the same names as actions on `/api/calibration` (the session already has `quick_*`) |
| Replace or share `calibration_quick`? | **Share the solver, keep both.** `quick_recal` re-fits where a whole calibrated rig stands in a new room (x, y shift + turn; poses fixed relative to each other; needs a full calibration first). Beam match fits one head's orientation from a measured position with no prior calibration. Different unknowns, so neither replaces the other. Beam match reuses `stagegeo.levenberg_marquardt`, `head_dir` / `beam`, `_mark_error_cm` and `HeadPose`; new `stagegeo.match_pose()` sits beside `quick_recal`. A matched head can later use the quick re-cal like a calibrated one |
| Which rig field holds mount | **Rig top-level `mount: {head: upright \| hung \| side_l \| side_r}`** (v9: `stagecal.parse_mounts`, `Rig.mount`, read through `Rig.head_mount()`); the Calibrate page's Mount dropdown already writes it (`Calibration.set_mount`). The picker writes there. A calibration pose's `mount` stays derived from `rot` (written for reading); the match fixes the yoke axis from `mount:`, so the two always agree. **Facing** = the existing `place3d.<head>.face` (MCP also accepts `facing`). Side mounts use the existing `side_l` / `side_r` only: no extra angle |
| Flip / reverse truth table | Part A item 5. The two are **independent**: `reverse` = 2D layout / spatial effects / output; `flip` = the 3D picture only. They can't cancel. v13 used `reverse` for the 3D `standing` picture; the 13 → 14 upgrade copies that into `flip` so no existing picture changes |
| Which Move FX the head trim applies to | Part B table: the 18 shape FX yes; the 8 point FX no |
| Why the 3D labels toggle was missing / unreachable | **Present, not reachable in practice.** v13 Part B shipped a "Labels" checkbox (`data-ov=labels`, `scene.js` `OVERLAYS`, default on, saved per window; `test_ui_v13_live.py` unchecks it). It's hard to get to: (1) it's inside a dropdown titled **"Show"** (`v3d.overlays`), which doesn't read as overlays or names; (2) no key; (3) full screen auto-hides the toolbar with `pointer-events: none`, so on a second screen it has to be woken there first; (4) "Labels" mixes three things: the id sprite, the "≈" approximate mark in the same text, and the amber not-confirmed box outlines (all in one `labels` group). Fixed in Part A item 3 |
| Throw figure | ±100 = ±3 m along y on calibrated / matched heads; ±0.1 of the tilt channel (≈ ±27° on a 270° head) on uncalibrated heads. Module constants, adjusted after the rig (open item 4) |

## Conflicts with SCOPE.md / earlier briefs (brief wins; SCOPE updated in each part)
| Today | v14 | Change |
|---|---|---|
| v12.1 item 7: palette bank is 3 rows running sideways (`#ride-palettes` `grid-auto-flow: column; overflow-x: auto`) | Item 4: wrap down, never sideways | `#ride-palettes` becomes a wrapping grid; the v12.1 "3 rows" test changes to the v14 check |
| v13: a calibrated head's pose is read-only in 3D (`v3d.calibrated_ro`) | Item 1: Setup shows it with Re-match; position edits mark it approximate | Setup edits a calibrated / matched head's position (pose moved, `source: edited`) |
| v13: `standing` bar = pixel 1 at the bottom unless the layout `reverse` | Item 5: `flip` per bar | 3D reads `flip` only; the upgrade copies `reverse` → `flip` for standing bars |
| Calibration poses are proper rotations only (a pan-inverted head can't be represented) | Item 1: solve pan invert | Signed `pan_range` (negative = pan runs the other way); parse allows −1080 … −10 |
| No per-light menu anywhere | Item 2: "the menu that opens when you bring up that light" | New menu in the 3D window only (click a head outside Setup); the Live stage view gets none (decision 3) |

## Decisions (30/11/2026)
1. `v13-build` merged into `main` first; v14 builds on `main`.
2. Three stacked PRs A → B → C; stop after each for a rig test.
3. Head trim: one Width and one Throw for the whole rig, on the Autopilot page (revised after review; was a per-head 3D menu + table).
4. Side mount: the existing `side_l` / `side_r` only. No base angle, no extra solver unknown.
5. Match jogging: on-screen pad and arrow keys only (no MIDI jog).
6. No "Copy to pair".
7. Fly-out, Converge / split and Beat stabs stay untrimmed.
8. A third mark refines orientation only; the position stays as measured. Still over 15 cm after three marks → "Check this light's measured position" (no position solve).

## Show file format change (13 → 14)
Additive; one upgrade step.
```yaml
place3d:
  bar_2: {at: [-1.25, 1.5, 0], pose: standing, flip: true}       # A: 3D picture only
  mh_a:  {at: [-2.5, 3.0, 1.8], pose: upright, face: 0}           # face = front of base (exists)
mount: {mh_a: upright, mh_b: hung}                                 # exists (v9)
calibration:
  heads:
    mh_a: {pos: [...], rot: [...], tilt_zero: 0.5, pan_range: -540, tilt_range: 270,      # C: signed pan_range
           mount: upright, source: match, error_cm: 6.1, marks_used: 2, date: 05/12/2026}   # C: source
autopilot:
  head_trim: {width: 0, throw: 0}                                                       # B: the whole rig
```
- `source`: `wizard` (default when missing), `match`, `quick`, `edited` (position changed by hand since; badge Approximate). `error_cm` holds the match residual (no new key).
- Upgrade 13 → 14 (Part A): each `standing` bar with layout `reverse: true` and no `flip` gets `place3d.<bar>.flip: true` (the v13 picture is kept); otherwise a restamp. Shipped `shows/` restamped (no bar uses `reverse`). Parts B and C add their keys under format 14 (one release).

## Part A: fixes and small 3D (items 3, 4, 5)
**3. Names toggle**
1. Overlay `labels` → `names` (a saved `labels` value is read as `names`); text "Names", key **N** (ignored while typing), first in the overlay menu; the dropdown "Show" → "Overlays".
2. Only the sprites (id + "≈") are in the `names` group. Not-confirmed / approximate move to a new always-on `outlines` group (amber = not confirmed, blue = approximate), so Names off leaves outline colour only. Hover still shows the id.
3. Full screen never touches it.
- Tests (Playwright, `/3d`): N and the checkbox hide the `names` group, outlines stay; state back after reload; full screen on / off leaves it; screenshot with Names off has no label pixels where a label was; an old saved `labels: false` loads as Names off.

**4. Palette panel wraps**
1. `#ride-palettes`: no 3-row column flow; `repeat(auto-fill, minmax(min(100%, 150px), 1fr))`, `overflow-x: hidden`. Min width fits "LOW · MID · HIGH" at the 12 px floor.
2. Palette name wraps to two lines; the moods line wraps, no ellipsis.
3. `.ride-banks`: one column under 600 px so Move / Colour / Palette stack on a phone.
- Tests (Playwright, 1200 / 1600 / 390 px): palette, Move FX and Colour FX grids `scrollWidth <= clientWidth`; every palette tile inside the container; no card name or moods line with hidden overflow. v12.1 test updated.

**5. Bar flip**
| Layout `reverse` | 3D `flip` | 2D layout / effects / output | 3D `standing` | 3D `flat` / `hung` |
|---|---|---|---|---|
| off | off | pixel 1 at the layout start | pixel 1 bottom | pixel 1 at the usual end |
| on | off | reversed | pixel 1 bottom | as off |
| off | on | as off | pixel 1 top | other end |
| on | on | reversed | pixel 1 top | other end |
1. `place3d.parse_place3d` accepts `flip` (bool, default false; written only when true); `set_place3d` takes it; `get_view3d` returns it.
2. `models.js` `pose()`: `flip` turns the bar end for end (the body turns with it, so the cable / label end follows); `reverse` no longer read. Setup mode marks pixel 1 with a small dot.
3. Setup panel (pixel lights only): "Upside down" (`standing`) / "Reversed" (`flat`, `hung`); multi-select; "Flip selected" beside "All bars standing"; note "Effects running backwards on the real bar? Reverse it in Layout" with a link.
4. Edits go through the Setup draft / Save (backed up, refused under gig lock).
- Tests: bar_1 px1 red, flip off → lowest segment red; flip on → top segment red; frames byte-identical both ways (rule check, both profiles); all four truth-table rows; the 13 → 14 upgrade writes `flip` for a reversed standing bar only; reload and `.dms` round trip; gig lock refuses; `set_place3d` / `get_view3d` round trip.

## Part B: head trim (item 2)
| Trimmed (shapes about a centre) | Not trimmed (go where they're told) |
|---|---|
| Pan sweep, Tilt sweep, Circle, Figure 8, Fan out / in, Swim, Float, Ballyhoo, Audience sweep, Crossfire, Mirror sweep, Pendulum, Spiral, Square / triangle / star, Lissajous search, Tilt nod, Sky scan, Contrast | Centre / kit, Random positions, Fly-out, Converge / split, Beat stabs, Follow, Position, Point tour |
Never trimmed: manual aim, click-to-aim, stage points, Follow drag, and Override / scenes / shows playing the same effects.

1. `dmx_suite/headtrim.py`: `HeadTrim` holds the rig's (width, throw) target and its glided value; glides at full scale per ~1 s; `apply_stage(fid, tgt, centre)` (Width: x distance from the shape centre × 2^(w/100); Throw: y − 3 m × t/100) and `apply_head(fid, pan, tilt, cp, ct)` (Width: `cp + (pan − cp) × 2^(w/100)`; Throw: tilt ± 0.1 × t/100, sign from the head's approximate pose so + is toward the audience). Exactly identity at 0.
2. `fxbanks.compose()` marks the Autopilot's Move layer `trim: true` (hidden `move` param, default false), so only Autopilot output is trimmed. `effects/ride.py` `MoveRide.render` applies it after `stagemove.target()` (stage space) and before `run.aim` for the shape patterns (head space). The trim reaches the effect the way the drum bus does (`run` attribute).
3. Rule 8 after, unchanged. `rules._position` records heads whose output differs from the request (`clamped`); `autopilot_status` reports `head_trim` and `clamping` (when the trim is non-zero); the strip shows "limited by zone".
4. Python twin of `approxPose` in `place3d.py` (`approx_pose`, parity-tested with the JS) for the uncalibrated Throw sign and Part C's seed.
5. Settings: `autopilot.parse_config` / `merge_settings` accept `head_trim: {width, throw}` (−100 … 100). Live: `POST /api/autopilot/trim {width, throw}` applies at once and saves debounced through `store.recovery()` like `set_between` — allowed under gig lock, nothing else unlocks.
6. UI: a Head trim strip on the Autopilot page under Darkness: Width and Throw sliders (number shown, double-click = 0), Reset, "Limited by zone".
7. MIDI: `trim_width`, `trim_throw` (CC 0–127 → −100 … +100, all heads).
8. MCP: `save_autopilot_settings` accepts `head_trim` (Claude stays read-only under gig lock); `autopilot_status` returns it with `clamping`.
- Tests: Width ±100 = pan span ×2 / ×0.5 about the same centre (Pan sweep, head and stage space); Throw ±100 moves the pool centre 3 m on a calibrated head; trim 0 → frames byte-identical to v13 for every Move FX, both profiles; Throw +100 with an audience zone → no beam in the zone (both profiles); manual aim / Follow / stage points / Position / Point tour / an Override Pan sweep unchanged; glide; link on / off; reset; restart keeps values; gig lock: slider and MIDI work, a store edit is still refused; MCP round trip; Playwright: 3D menu and Autopilot table show the same values.

## Part C: beam match (item 1)
**Solver** — `stagegeo.match_pose(pos, mount, face_deg, marks, aims, ranges, tilt_zero)`
- Unknowns: yaw about the yoke axis and `tilt_zero`; pan sign (±1) tried both ways. The yoke axis comes from `mount` (upright +z, hung −z, side_l +x, side_r −x) — never guessed. Seeds from `face` plus a ring of 8; LM on the existing direction residuals.
- 2 marks = 4 equations for 2 unknowns, so the residual is a real check. A 3rd mark refines the same unknowns (position stays as measured); still > 15 cm → "Check this light's measured position".
- **Tilt invert** gives the same beam as yaw + 180° with `tilt_zero → 1 − tilt_zero`, so it isn't stored: the solution nearer the user's `face` wins and "tilt runs the other way" is reported when that needs the flipped one. **Pan invert** is stored as a negative `pan_range`; `aim`, `beam` and `stagegeo.js` already handle a signed range.
- Refused with the reason: marks under 1.5 m apart, or within 10° of each other as seen from the head ("in line with the head").
- `pos` = `place3d.at` + the lens offset along the yoke axis (`size_m` h × 0.75, as `approxPose`).

**Session** — `dmx_suite/beammatch.py`, actions on the v9 `Calibration` session (shares its guard, lighting and backups)
1. `beam_match_start {head}`: refused without a mount — "Set how this light is mounted first"; refused with a show running, the Autopilot on or gig lock. Lights the head (white, gobo open, zoom narrow where the type has it) and holds it through `engine.override_position`, so rule 8 applies while jogging.
2. Jog: the calibrate page's pad (moved to `js/aimpad.js`, imported by both) and arrow keys (Shift = fine).
3. `beam_match_set {head, mark: 1 | 2 | 3, at: [x, y, z]}` takes the held pan / tilt. In 3D: click the floor / wall / prop, snapping to stage points, calibration marks and centrelines within 15 cm; x / y / z typable. Suggested marks: stage front centre, kit (stage point `kit`, else the kick's place), each saved stage point.
4. `beam_match_solve {head}` → pose, miss per mark (cm), pan / tilt invert, refined facing. Check: virtual beams to each mark; ≤ 15 cm green, else amber with Add a third mark / Redo.
5. `beam_match_test {head, at}`: `stagegeo.aim` with the unsaved pose → held position (rule 8 applies).
6. `beam_match_save {head}`: writes `calibration: heads: <head>` with `source: match`, `error_cm`, `marks_used`, date (backed up, refused under gig lock); refined facing written to `place3d.face`.
7. Mount change on a calibrated / matched head (picker, `set_mount`, `save_fixture` / `set_place3d` `mount`): warning, then its calibration entry is removed (backed up) and it goes back to approximate.
8. Position edit in Setup on a calibrated / matched head: the pose's `pos` moves with it, `source: edited`, badge Approximate, Re-match offered.

**UI** — 3D window Setup panel, moving head selected
- Mount picker at the top: picture buttons Upright / Hung / Side (Side: left / right); Facing ° field and a rotate ring on the model.
- Model: base at the mount, a front arrow and a small display face on the base following Facing; `approxPose` handles side mounts.
- Badge per head: Matched / Calibrated / Approximate (Setup panel, hover tip, Calibrate page head list).
- Match flow in `js/view3d/match.js` (Mark 1, Mark 2, Check, Test, Save; Skip / Back as v12 7.2); Match disabled with the reason when there's no mount, a show is running or gig lock is on.
- MCP: the `beam_match_*` tools; `save_fixture` and `set_place3d` accept `mount` and `facing`. `get_guide` beam-match section; manual page `docs/manual/beam-match.md`.
- Tests: solver — 200 random poses × upright / hung / side × pan / tilt invert, 2 marks with 2 cm noise → recovered beam within 10 cm at 6 m; too close / in line refused; same aims as hung vs upright give different poses; with `at` 20 cm out, three marks → the "check measured position" message; signed `pan_range` through `aim` and `stagegeo.js` (Node parity). Session — no mount refused with the reason; gig lock / show running refused; jog and test click clamped by limits and a room zone (rule 8, both profiles); saved match survives reload and `.dms` round trip; mount change clears it; position edit marks it edited. Playwright — Match disabled with the reason; mount buttons change the model; the front arrow follows Facing; the full flow on the simulator.

## Acceptance (brief) — here vs on the rig
| Item | Here | Rig |
|---|---|---|
| Both MHL36s matched in < 2 min, click-to-aim within ~20 cm at kit and stage front | Solver accuracy test; flow on the simulator | Timing and landing |
| Upside-down head on a stand + Hung → re-match; model hung, arrow right | Mount picker / model tests | By eye |
| Width / Throw on a running Autopilot; stops at the audience zone; 0 = as before | Engine + rule tests | By eye |
| Names off → clean second screen | Playwright | Projector |
| Palette panel, no sideways scroll | Playwright, 3 widths | Gig laptop |
| Bar upside down + flag → chase runs the same way in 3D as on the real bar | Pixel test | By eye |

## Changes on build
**Part A (30/11/2026)**
1. `v13-build` merged into `main` locally (no conflicts) as the base.
2. The 13 → 14 upgrade can only copy `reverse` → `flip` for bars that have a `place3d` entry; a bar still seeded (no entry) with `reverse` set now draws pixel 1 at the bottom. No shipped rig uses `reverse`.
3. A flat / hung bar's flip turns it end for end about the lens normal (the lens still faces the same way); hung keeps hanging below its point.
4. The "Reverse it in Layout" note is text only: the bar is already selected on the Layout page through the v13 selection link, and the 3D window can't drive the main window's page.
5. The live spill meshes were parented through the old `labels` group's parent; now added to the scene directly (same place).

**Part B (30/11/2026)**
1. `TRIM` is a module-level instance (like `drums.BUS`): the effect reads it, the app loads it from the rig and resets it when an app starts.
2. A clock that goes back (a new player) snaps the glide to the set value; the engine's clock never goes back.
3. `/api/autopilot/trim` is routed as `/api/ride/trim` (the server maps `/api/autopilot/*` to the Ride routes). Not a Claude route: Claude trims through `save_autopilot_settings` (gig-locked).
4. A save that fails (show file open read-only elsewhere) leaves the trim live and reports `unsaved` in the status.
5. "Limited by zone" = the rule layer moved the head from where the look asked (limits, exclusion or room zones) on the last frame, shown only for heads with a non-zero trim.
6. ~~The trimmed dot is drawn in the 3D window only.~~

**Part B after review (30/11/2026, Glen)**: the trim is **one Width and one Throw for the whole rig**, on the
**Autopilot page** (a strip under Darkness), not per head. `head_trim: {width, throw}` (merges one level down like
`between`); the 3D light menu, the per-head table in Autopilot settings, Link heads and the trimmed dot are gone. The
maths is unchanged (each head still gets its own Throw direction from its pose).

**Part C (30/11/2026)**
1. Two marks can occasionally fit two different orientations equally well (about 1 in 100 random mark pairs in the tests). The solver keeps the fit with tilt zero nearest the type's, then facing nearest the one given, and flags `ambiguous` when another good fit points the head elsewhere: the panel asks for a third mark, which settles it.
2. Added a refusal: the head must turn (pan) and tilt by 5 degrees or more between marks; with marks at nearly the same tilt, tilt zero is guesswork (one test case missed by 12 cm at 6 m).
3. The brief's accuracy test is measured as click-to-aim: the solved pose aims at random reachable stage-floor spots and the true beam lands within 10 cm at 6 m (worst seen 8.8 cm over 800 cases).
4. The jog pad is a small pad in `js/view3d/match.js` sending the same `position` command as the calibrate page's pad, not a shared module: the calibrate pad is tied to that page's state.
5. "Narrow" while matching is not set (the shipped types have no zoom channel); the head is lit white with its gobo open, as the wizard does.
6. Side mounts use the existing `side_l` / `side_r` (decision 4); for them Facing turns the front about the yoke axis (0 = toward the audience, 90 = up).
7. A head's place with only a `facing` (no saved place yet) starts from its seeded place.
8. Fixed on the way: the Setup panel's Face / Tilt fields didn't enable Save until something else redrew the panel.

## Open items (brief), answers taken
1. Match stored as a calibration pose with `source: match` — yes.
2. Trim works under gig lock and is MIDI-mappable — yes (UI and MIDI; Claude stays read-only under gig lock).
3. Trim on Autopilot Move FX only — yes, the shape FX in the Part B table.
4. Width ×0.5 … ×2, Throw ±3 m — yes; constants in `headtrim.py`.
5. Side mount included — yes, as `side_l` / `side_r` (decision 4).
6. Per-head sliders, Link on by default, no global slider — yes.
7. Bar flip is 3D only — yes; independent of `reverse` (truth table).
