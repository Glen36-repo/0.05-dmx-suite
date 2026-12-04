# v22 build plan (04/12/2026)

Brief: `docs/v22-brief.md`. Base: `main` after v21 (`5479e23`; v21 A / B / C merged as #60, #61, #62). Three branches off `main`, one PR each, built in this order: `v22-fx-moods` (item 6) → `v22-axis-set` (items 1–4) → `v22-move-master` (item 5). `ruff`, `mypy`, `pytest` green before each push. Each PR updates CHANGELOG, SCOPE (v22 section), the manual pages, `get_guide` (`claude_tools.py`) and `i18n/en.json`. Rules unchanged: head limits, exclusion zones and room zones are always applied at output (rule 8). Setup, calibration, stands, clear, per-effect size and mood edits are refused under gig lock. Master size is a live control and is allowed under gig lock.

## What the code says (read 04/12)

### v16 item 7 (L / M / H on FX tiles): never built
- **v16 had no item 7.** `docs/v16-brief.md` and `docs/v16-plan.md` list six items, all for the MIDI page as device tiles. There has never been a `v16-fx-moods` branch on the remote, and no PR (#1–#62) touches FX moods on tiles. No commit on `main` mentions it. So it wasn't left unmerged and it didn't regress: it was never planned or built. The brief's reference is wrong.
- What exists today:
  - **FX moods data**: each bank item has `moods` (v3.3, `fxbanks.Item.moods`), and a per-rig override `autopilot: fx: <id>: moods:` (v8, `fxoverrides.KEYS`). `list_fx` shows them.
  - **Moods ticks**: in the v8 FX settings panel (`autopilot.js` `.fxp-moods`). This is currently the only place to change an FX's moods.
  - **Palette tile L M H**: v15 A2 (`2dcd42a`, `palTile`). It is **display only**: tapping the tile plays the palette, and the letters can't be tapped. The brief says "same tap behaviour as the palette tiles", but there is none to copy, so this plan makes the letters tappable on palette tiles too (D1).
  - **MCP**: `set_palette_moods` exists. `set_fx_moods` doesn't.
- **Fallback.** When no Move FX is on for the set, `autopilot.py` already uses `[None]` (heads still, no Move FX at all), not "all non-excluded". When no Colour FX is on, it already falls back to every non-excluded Colour FX, but gives no warning. Both change in Part A.

### Other findings
- **Unmerged calibration work.** Branch `ccr-541d94c6-th5iw6` (29/11) has three calibration commits that aren't on `main`: "aim wide beams by their edges; mount on every Heads pad and in the wizard", "3 standard marks as an option; the mount picks between fits" and "literal string keys for How many". Its tests (`tests/test_cal_wide_mount.py`) aren't on main either. It branched from v10/v11 and is stale. **v22 doesn't depend on it.** It's mentioned here because it touches the same calibration code. Your call whether to revive it (open item 9).
- **Calibration data.** `rig.calibration` holds `{stage, marks, aims, heads: {fid: pose + source}}`. `stagecal.SOURCES` has `wizard`, `match` and `edited`. The 3D badge is set in `match.js`: `match` → Matched, `edited` → Approximate, else Calibrated. A head with no pose uses place3d + mount (`approx_pose`) in 3D only, and head angles in the engine.
- **The existing calibration action `clear` is taken**: it means "drop the wizard's aims". The new action is `clear_heads`.
- **Room zones apply only to heads with a pose** (`roomzones.py`: "for every calibrated head"). Clearing a head therefore takes it out of room-zone protection. Head limits and exclusion zones still apply. The Clear confirm has to say this (C4).
- **Jog pads in use today:**
  - Heads page: `heads.js` `.pad`.
  - Calibrate wizard: `calibrate.js` `#cal-pad`, in the aim step and in quick recal.
  - 3D beam match: `view3d/match.js` `.match-pad`.
  - The v9 "aim" for stage points runs through the Heads page pad, so there's no separate aim-panel pad.
  - All of them send 0–1 pan / tilt through `engine.override_position`. None of them shows DMX values.
- **Move FX size today: two separate params, and the Ride fader reaches only one of them.**
  - `size`: 0–0.5, a share of the pan / tilt range. Used in head space, on uncalibrated heads.
  - `size_m`: metres, default 1.5, used as a **radius**. Used in stage space, on calibrated heads.
  - `fxbanks._apply_ride` scales only `size`. So on a calibrated head the Ride **size** fader and the item's own `size` have no effect today: every stage-space shape draws with `size_m` = 1.5 m (a 3 m circle) unless a variant changes `size_m`.
  - This matters for 5d and 5e (B1, B5).
- **Gig-lock lift.** Head trim already runs under gig lock (`set_between`-style lift). Master size uses the same path.
- **Format.** `FORMAT = 18`. Part B goes to 19 (new pose sources, stands). Part C goes to 20 (Move master, plus an upgrade step that pins old sizes).

## Answers to the brief's "plan to…" points
| Point | Answer |
|---|---|
| Item 6: why v16 item 7 isn't showing | Never built (above). Built here in Part A. |
| 1b: confirm the solver maths and the minimum set | Maths in **B-solver** below. **Minimum sets:** <br>• Fresh head: Z + X + Y (any mix of floor / wall). <br>• X + Y with Z skipped: allowed, with a warning. Tilt zero is fitted from the X / Y touches and the yoke is assumed exactly plumb from the picked mount. With two floor lines there are no spare equations, so there's no squareness check and the warning says so. <br>• Z + X only: **not enough on a fresh head**, because the pan direction (invert) can't be told from one horizontal touch. It's enough when the head starts from a stand or an earlier pose, which supplies the pan direction. That's exactly the brief's load-in flow (re-touch Z + X, Y optional). |
| 1c: squareness limit | **2°** per touch (amber, with Re-touch). Shown as degrees and as cm at the spot. |
| 3: which pads get the readout | **All four**: Axis set, Beam match, the calibrate wizard (aim and quick recal) and the Heads page pad. One shared component, `js/padreadout.js`. There's no separate aim-panel pad (stage-point aim uses the Heads page pad). |
| 5a: what "size" means per Move FX | Table in **C1**. |
| 5c: default throw | **5 m** |
| 4: Clear all keeps positions | **Yes** by default, with a tick box to clear them too. |
| 5f: master live under gig lock, MIDI | **Yes, both.** MIDI action `move_size_master`: CC → 1–6 m by default (the min / max can be changed). |
| MCP names | No clashes: `axis_set_*`, `*_stand(s)`, `clear_calibration` and `set_fx_moods` are all free. |

## Conflicts with SCOPE / earlier decisions (brief wins; SCOPE updated)
| Earlier | v22 | Change |
|---|---|---|
| v14 decision 6: no "Copy to pair" | 1c: Copy to pair | Added for Axis set: it mirrors the pose as a starting guess only, saved as Approximate. |
| v15: palette tile L M H is display only | Item 6: "same tap behaviour" | The letters become their own tap targets on palette tiles too (D1). |
| Autopilot with no Move FX in the set: heads still | Item 6 fallback: all non-excluded Move FX, plus a warning | `autopilot.py` / `generator.py` fall back to the bank (not to `None`) and warn. |
| Move FX: `size` (pan / tilt share) and `size_m` (radius, metres); Ride size only on head space | 5: one footprint in metres, Ride on top everywhere | New `size` override (C2). Old shows pinned "as before" (C5). |

---

## A. L / M / H on FX tiles (`v22-fx-moods`, item 6)
| Item | Change |
|---|---|
| A1 data | No format change. Tapping a letter writes the existing override `autopilot: fx: <id>: moods:`, stored only when it differs from the item's default (the same rule the settings panel uses). Variants carry their own `moods`. |
| A2 route + app | `App.set_fx_moods(fx: str \| list[str], moods)`, beside `set_palette_moods`: checks the ids (built-ins and variants), writes through `fxoverrides`, backs up and adds an undo step (`store.put`), and returns `{fx, moods, backup}`. Route: `POST /api/autopilot/fx {action: moods, items, moods}` (an action on the existing FX settings route, already open to Claude and gig-locked). Refused under gig lock (store). An empty `moods` is allowed: the effect then never plays in a set, which is the same as the panel's ticks except that the panel needs at least one tick. Open item 1. |
| A3 tile row | New `moodRow(item, onToggle)` in `autopilot.js`, used by `fxButton` for Move and Colour tiles and by `palTile`. It reuses the palette tile's `.tags` look and place (bottom-left; lit = on, dim = off). Each letter is a `<button>` with `pointerdown` / `click` `stopPropagation`, so tapping a letter never plays the tile, starts the long-press or toggles exclude. The hit target is at least 28 × 24 px (as the priority badge). It's shown on built-ins and variants. Under gig lock the letters are shown but disabled (`aria-disabled`, title "gig lock"). |
| A4 one setting, two places | A tap updates `fx.items[i].moods` and redraws that tile. An open settings panel for the same FX re-reads its ticks. Saving the panel redraws the tile. Palette letters go through `/api/palettes/moods`, as the panel does. |
| A5 fallback + warning | `autopilot.py` pick: Move FX with nothing on for the set → every available non-excluded Move FX (was `[None]`). Colour FX is unchanged (it already falls back). Both add a warning to `autopilot_status.warnings`, beside v12's palette warning, e.g. "No Move FX set to play in HIGH: using all of them". `generator.py` `_items` gets the same rule. |
| A6 MCP | `set_fx_moods(fx: list[str] \| str, moods: list[str])` in `mcp_server.py` / `claude_tools.py`. `get_guide` gets a line. |

Tests (`tests/test_v22_fx_moods.py`, `tests/test_ui_v22_fx_moods.py`):
- Tapping L on Float turns it off, and `moods` plus the panel ticks agree.
- The Autopilot in LOW never picks an effect with L off (seeded, 500 picks).
- No Move FX on for HIGH → it falls back to the bank and the warning shows.
- Tapping a letter doesn't play the tile or change `pick`.
- Palette letter tap → `palettes.yaml` moods.
- Under gig lock: the letters are disabled, and the route and the MCP tool are refused.
- Undo restores the moods.
- Rule tests under both profiles: a mood change changes no frame until the next pick.

Manual: `auto-show.md` (tiles, L M H, fallback). i18n: `autopilot.mood_tap`, `autopilot.no_move_in_set`, `autopilot.no_colour_in_set`, `autopilot.moods_saved`.

---

## B. Axis set, stands, pad readout, clear (`v22-axis-set`, items 1–4)

### B-solver: Axis set maths (`stagegeo.axis_pose`)
**Head model (unchanged, v9):**
- `d = R · h(p, t)`, where `h = (sin θ cos φ, sin θ sin φ, cos θ)`.
- `φ = (p − ½) · P` and `θ = (t − t₀) · T`.
- `P` is negative when pan is inverted (v14).
- At θ = 0 the beam lies along the yoke axis, whatever the pan.

**Unknowns.** The origin `O` is measured (Setup) and isn't solved. The solve finds:
- `x = (ψ, t₀, α, β)`, with `R = L(α, β) · F(mount, ψ)`.
- `F` is the existing `mount_frame` (yoke axis from the picked mount, ψ = facing).
- `L` is a small level correction: rotation vector `(α, β, 0)` about stage x and y, for a stand or truss that isn't level.
- `s = sign(P)` is discrete, so the solve runs once for s = +1 and once for s = −1.

**Touch residuals.** Each touch stores the head's output pan / tilt at the moment Set is pressed (after rule 8, so it's where the head actually is), as 16-bit where the fixture has fine channels.

| Touch | Target | Residual |
|---|---|---|
| Z, hung | beam straight down: `z* = −ẑ` | `d − z*` (3 components, 2 degrees of freedom) |
| Z, upright | ceiling: `z* = +ẑ` | same |
| Z, side_l / side_r | along the base axis: `z* = ±x̂` (the yoke direction of the mount) | same |
| X / Y, wall | `a* = +x̂` for X (stage right). For Y, `−ŷ` (toward the audience; the UI says which, from the head's y: whichever wall is further away) | `d − a*` |
| X / Y, floor line | the beam in the vertical plane through O that contains `a*`, with the spot on the side the UI asks for | `d · n`, where `n = a* × ẑ` (1 component). The side is fixed by the start value and checked after the solve (`d · a* > 0`). |

**Cost.**
- `Σ |r|²` over the touches, plus a level prior `λ² (α² + β²)` with λ chosen so that 1° of level costs the same as 1° of touch error.
- With only exact-count touches (floor lines), the prior keeps the head level.
- With wall touches, the data wins and the level is solved.
- Tilt zero is kept inside the channel by the same soft bound `match_pose` uses.

**Start values (closed form) and solve:**
1. **t₀.** With a Z touch, `t₀ = t_z`, because at θ = 0 the beam is the yoke whatever the pan. With no Z touch, use the fixture type's tilt zero (0.5).
2. **ψ.** Work out the head-frame beam `h_X = h(p_X, t_X)` with that t₀. ψ is the turn that puts `F(mount, ψ) · h_X` at the azimuth of `a*`. A wall touch and a floor-line touch give the **same** azimuth equation (a vertical plane through O containing `a*` has `a*`'s azimuth), so one formula covers both. With no X touch, use Y with `a*` rotated by 90°.
3. **Pan direction.** Repeat steps 1–2 for s = ±1. Run `levenberg_marquardt` (existing) from each start, plus 3 starts at ψ ± 30°. Keep the lowest cost.
   - If the two signs' costs are within 4× of each other and there's no Y touch → **refuse**: "Touch Y too: one horizontal touch can't tell which way pan turns".
   - When starting from a stand or an earlier pose, its sign is used, and Y isn't needed.
4. **Mount check.** Re-solve with each other mount. If one fits 4× better, warn: "These touches fit Upright better than Hung". The picked mount is never changed automatically.
5. **Output:** `HeadPose(O, rotvec(R), t₀, s · |P_type|, T_type)`, plus the facing ψ, the level `(α, β)` and the per-touch error.

**Per-axis check.**
- Angle error per touch: for a wall touch, `angle(d, a*)`; for a floor line, `asin(|d · n|)`; for Z, `angle(d, z*)`.
- cm at the spot: the angle × the distance from O to where that beam meets the floor, wall or ceiling (room size from the 3D room).
- Over **2°** → amber, with **Re-touch** on that axis.
- A level tilt over 2° gets its own amber line: "Stand / truss is X° off level". This is information only; the solve already corrects for it.
- With X + Y floor lines only there are no spare equations: the panel says "No check: touch Z or use a wall to check this".

**Copy to pair (mirror about the centreline x = 0):**
- `O' = (−Ox, Oy, Oz)`, `R' = S · R · S_h` and `P' = −P`, where `S = diag(−1, 1, 1)` (stage) and `S_h = diag(1, −1, 1)` (head frame). `R'` is a proper rotation. Proof: `S · R · h(φ, θ) = (S R S_h) · h(−φ, θ)`.
- Saved with `source: approx` (badge Approximate) until the partner is touched.

**Noise target (test definition, open item 3).**
- One degree of touch error is 10.5 cm at 6 m, so "within 10 cm at 6 m with 1° noise" only holds on average. Spare equations help a little; exact sets don't.
- **The test:** each touch direction is perturbed by a random angle uniform in 0–1°, over 300 random cases (mounts × inverts × level ±2° × positions). Then, at 6 m: **95 % of aims within 10 cm, all within 15 cm**.

### B1 Axis set session (`dmx_suite/axisset.py`, beside `beammatch.py`)
- `AxisSet(cal)` rides on the calibration session, like `BeamMatch`: guard, lighting (narrow white at a safe level, all else off), held position through `engine.override_position` (so rule 8 applies to every jog) and backups.
- Actions on `/api/calibration`: `axis_set_start {fixture, from?: stand|pose}`, `axis_set_origin {fixture, pos?, mount?}`, `axis_set_touch {fixture, axis: z|x|y, ref: floor|wall, pan?, tilt?}`, `axis_set_solve`, `axis_set_test {at}`, `axis_set_save`, `axis_set_cancel`, `axis_set_copy_pair {fixture, to}`.
- **Resumable.** Touches are kept per head in `self.touches[fid]`, which survives switching heads and closing the panel. Touches are dropped by Save, by Cancel and by **Clear** (B5).
- A touch stores the output pan / tilt (after rule 8), as 16-bit where the fixture has fine channels. If rule 8 held the head back at Set (it isn't where the pad asked), the touch is refused: "This head is limited here: move the limit or pick another spot".
- **Save** writes `calibration: heads: <fid>: {pose…, source: axis, touches: {z: floor, x: wall, …}, error_deg: [...], date}`. It also writes `place3d.<fid>.face = ψ` and `mount` (unchanged). `stagecal.SOURCES` gains `axis` (badge **Axis set**), `stand` (badge **Approximate**) and `approx` (Copy to pair; badge **Approximate**).
- **Origin edits.** Moving the origin of a head saved as Axis set marks it `edited` (badge Approximate). This is the existing `app.py` path, extended to `axis`. Changing the mount drops the pose and warns first ("Changing the mount clears this head's Axis set").
- Refused without a mount, while a show or the Autopilot is running, and under gig lock (as beam match).

### B2 Axis set panel (`js/view3d/axisset.js`)
- **Setup → moving head:** two buttons, **Beam match** and **Axis set**, and the badge. Plus **Clear** (B5) and the stand picker (B3).
- **Origin step:**
  - X / Y / Z number fields, drag in the room (existing Setup drag) and the mount picker (existing).
  - The 3D **gizmo** goes in `view3d/extras.js`: X red, Y green and Z blue arrows at the head; the head's floor X and Y lines (dashed, through the point under the head); and the head-height level line on the side and back walls.
- **Touch steps:**
  - Z → X → Y, with tabs showing done / to do.
  - Each step shows a one-line instruction ("Jog until the spot is straight under the head"), a **Floor line / Wall** choice (X / Y), the jog pad + readout (B4), and **Set Z / Set X / Set Y**.
  - Y names its direction: "toward the audience" or "upstage", whichever wall is further from the head.
  - The 3D virtual beam follows the live output (as beam match does).
- **Solve card:**
  - One row per axis: degrees, cm and a green / amber dot, with **Re-touch** on amber rows.
  - Warnings: mount, level, no check.
  - **Test** (click in the room → the head goes there, using the unsaved pose), **Save**, and **Copy to pair** (a picker of the other heads, defaulting to the mirrored head of the same type).

### B3 Stands (`dmx_suite/stands.py`)
- **What a stand holds:** `{name, type, mount, pos, face, pose: {rot, tilt_zero, pan_range, tilt_range}, from_head, date}`.
- **Where stands live:**
  - User-wide: `data_dir()/stands.yaml` (like v21 user profiles).
  - Per show: `stands.yaml` in the show (`versions.FILES`), holding copies of the stands it uses. When a show is packaged, the stands its heads use are copied into the `.dms`. On another laptop a stand is read from the show if that laptop doesn't have it.
  - A head records which stand it came from: `calibration: heads: <fid>: stand: <name>`.
- **Actions:**
  - `save_stand {name, head}`: from the head's current setup (it needs a pose).
  - `apply_stand {head, stand}`: writes place3d pos / face, `mount`, and the pose with `source: stand` (badge Approximate). Then it offers "Re-touch Z + X to confirm" (Axis set starts with the stand's pan direction).
  - `rename_stand`, `delete_stand`.
  - A stand saved from a different fixture type can still be applied, with a warning ("made for MHL36: check the ranges"). The type's ranges are used.
  - Deleting a stand leaves heads already set from it unchanged (their pose is a copy).
- **UI:** a stand picker in the Setup panel, with Save as stand…, Rename and Delete.

### B4 Pan / tilt readout (`js/padreadout.js`)
- **Shared component:** `padReadout({fid, getLive, send})`. It is mounted beside the pad on all four pads: `heads.js`, `calibrate.js` (aim and quick recal), `view3d/match.js` and `view3d/axisset.js`.
- **Live data.** `live.state.heads` gets, per moving head:
  - `out: {pan, tilt}`: 0–1 as sent, after the rule layer.
  - `dmx: {pan: [coarse, fine?], tilt: [coarse, fine?]}`.
  - `limited: bool` (from `rules.clamped`).
  - `deg: {pan, tilt}`: from centre, using the fixture type's ranges.

  These come from the engine's last output frame, not from what the pad asked for.
- **Display:** Pan and Tilt rows, each with the coarse value, the fine value (16-bit fixtures only) and degrees, plus "limited" in amber when rule 8 is clamping.
- **Editing:**
  - Each number is an input. Enter sets it.
  - ± buttons step by 1. On a 16-bit fixture, coarse ± steps the coarse byte and fine ± steps the fine byte.
  - The mouse wheel over a field steps that field; Shift + wheel steps the fine byte.
- **Exact values.** A typed DMX value is sent as `pan = (c·256 + f) / 65535` on 16-bit, or `c / 255` on 8-bit, through the same `position` override. The engine's 16-bit split is checked so that it puts out exactly `c, f` (test). If rule 8 changes it, the readout shows the value actually sent, with "limited".
- **Compare.** Underneath: every other moving head's live pan / tilt in the same format, with **Copy from** on each row (sends that head's DMX values to this head).
- **Gig lock.** The Heads page pad keeps working as it does today. Setup pads aren't open under gig lock.

### B5 Clear calibration
- **App and route:** `App.clear_calibration(heads: list[str] | "all", keep_position=True)` → `POST /api/calibration {action: clear_heads}`.
- **One head:**
  - Removes `calibration.heads[fid]` (any source) and its stand link.
  - Drops any in-progress beam match / Axis set touches for that head.
  - The head then uses head angles, exactly like a head with no pose (byte-identical: test).
- **All:**
  - Every head, plus the wizard's `marks` and `aims`.
  - `keep_position=False` also clears each head's place3d x / y / z and its `mount`.
- **Never touched:** stands, stage points, room zones, head limits, exclusion zones, fixture types.
- **Dry run first.** `clear_heads {dry_run: true}` returns what goes and what is affected:
  - Stage points that can no longer be aimed by these heads (points with no stored pan / tilt for them).
  - Move FX that fall back to head space (Follow stops; stage-space shapes switch to pan / tilt).
  - Head trim falling back to angle mode.
  - **Room zones no longer protecting these heads.** Head limits and exclusion zones still apply. Named explicitly because it's a safety change.
- **Confirm dialog.** It lists the dry-run results and has the "Also clear positions and mounts" tick box (Clear all only).
- **Undo.** A backup is taken first (`store.put`). An **Undo** toast is shown straight after, and the backup is restorable from `list_backups`.
- **Where:** Clear on the 3D Setup panel and on each Heads page pad's menu. Clear all on the Calibrate page.
- Refused under gig lock.

### B6 MCP
- `axis_set_start {head, from?}`, `axis_set_touch {head, axis, ref}` (takes the head's current output pan / tilt), `axis_set_solve {head}` → pose + per-axis error + warnings, `axis_set_test {head, at}`, `axis_set_save {head}`, `axis_set_cancel`, `axis_set_copy_pair {head, to}`.
- `list_stands`, `save_stand {name, head}`, `apply_stand {head, stand}`, `rename_stand`, `delete_stand`.
- `clear_calibration {head | "all", keep_position: true, dry_run: false}` → what was cleared and what is affected.
- `beam_match_*` and `axis_set_*` responses include `dmx: {pan, tilt}` and `limited`.
- All of these are refused under gig lock.

### B7 Format 18 → 19
- New sources (`axis`, `stand`, `approx`), a `stand:` / `touches:` field on head poses, and `stands.yaml`.
- No upgrade step: old files load as they are. The FORMAT bump is because an older app can't read a show that uses them.

Tests (`tests/test_v22_axisset.py`, `test_v22_stands.py`, `test_v22_clear.py`, `test_ui_v22_readout.py`, `test_ui_v22_axisset.py`):
- **Solver.**
  - Random poses × mounts (upright / hung / side_l / side_r) × pan invert × level ±2°, with 0–1° noise → the noise target above.
  - Floor-line and wall touches both solve.
  - X + Y only solves, with the warning. With two floor lines it also says "no check".
  - Z + X only on a fresh head is refused; from a stand pose it solves.
- **Mount.** Upright Z (ceiling) and hung Z (floor) agree with the mount. A hung head touched as if upright warns.
- **Squareness.** A touch pushed 4° off flags that axis only.
- **Same head, both methods.** Axis set and Beam match on the same synthetic head give poses within 5 cm at 6 m over a stage grid. Stage points and room zones give identical output frames from either pose.
- **Copy to pair.** It mirrors exactly (a synthetic mirrored pair) and saves as Approximate.
- **Stands.**
  - Save → apply → reload.
  - `.dms` round trip on a second data dir with no user stands.
  - Deleting a stand leaves the head unchanged.
  - Applying a stand gives badge Approximate. Re-touching Z + X gives Axis set.
- **Readout.**
  - A typed coarse / fine value puts out exactly that DMX on 16-bit and 8-bit types (log driver).
  - Fine stepping.
  - A limit gives "limited" and the clamped value is shown.
  - The compare list updates live for every other head.
  - Copy from.
  - Present on all four pads (Playwright).
- **Clear.**
  - One head: pose gone, frames byte-identical to a head that never had one, other heads untouched, Undo restores.
  - All: marks and aims gone, positions kept unless ticked. Stands, points and zones unchanged.
  - The dry-run lists the room-zone loss.
- **Gig lock** refuses every Axis set / stand / clear route and MCP tool.
- **Rule tests under both profiles:** every jog, touch, Test click and readout edit goes through rule 8. A typed value outside the limits is clamped and reported.

Manual:
- New `docs/manual/axis-set.md`.
- `beam-match.md`: the readout, and the choice between Beam match and Axis set.
- `heads.md`: the readout and Clear.
- `calibration.md`: the readout and Clear all.
- `3d-view.md`: the gizmo.

---

## C. Move FX master size (`v22-move-master`, item 5)

### C1 What "size" means per Move FX
S = the size in metres (Master or override). The existing code uses `r` (`size_m`, a radius). The mapping is chosen so that "every effect on Master draws at exactly S".

| Move FX | Size S is… | r from S | Follows Master |
|---|---|---|---|
| Pan sweep | sweep length across | S / 2 | yes |
| Mirror sweep | sweep length across (each side mirrored) | S / 2 | yes |
| Tilt sweep | sweep length up / down stage | S / 2 | yes |
| Circle | diameter | S / 2 | yes |
| Figure 8 | width (height is half) | S / 2 | yes |
| Fan out / in | total spread of the heads at full | S / 2 | yes |
| Swim | width of the area it wanders in | S / 2 | yes |
| Float | width of the area it wanders in (absolute, so as big as Swim on Master; still slower) | S / 2 ÷ 0.35 | yes (open item 4) |
| Ballyhoo | width (depth 0.8 of it) | S / 2 | yes |
| Audience sweep | sweep length across the audience | S / 4 | yes |
| Crossfire | total width the crossing beams cover | S / 2 | yes |
| Pendulum | swing length | S / 2 | yes |
| Spiral | full diameter | S / 2 | yes |
| Square / triangle / star | width across the points | S / 2 | yes |
| Lissajous search | width of the box it searches | S / 2 | yes |
| Tilt nod | drift width (the dip is ¼ of S) | S / 2 | yes |
| Contrast | circle diameter / figure 8 width | S / 2 | yes |
| Position | drift diameter (0 = still) | drift = S / 2 | **only when drift is on**; drift 0 → "no size" |
| Centre / kit, Random positions, Fly-out, Converge / split, Beat stabs, Point tour, Follow | — (points) | — | no: "no size" |
| Sky scan | — (ceiling sweep, at least 2 m) | — | no: "no size" (as the brief) |

### C2 Data (format 20)
- **Rig:** `autopilot: move_master: {size_m: 3.0, default_throw_m: 5.0, midi_range_m: [1.0, 6.0]}`.
- **Per FX:** a top-level override key `size` (beside `priority` and `moods`; not under `params`). It is one of:
  - `master`, or no key: follows Master.
  - a number: an override in metres.
  - `as_before`: the pre-v22 `size` / `size_m` params, untouched (C5).
- Variants work the same way.
- `size` / `size_m` stay as effect params for scenes and hand-made layers. Master only drives the Autopilot's Move FX.

### C3 Engine
- `fxbanks._apply_ride` gets the effective S for the item (override, else Master; `None` for "as before" or no size) and sets:
  - **Calibrated heads (stage space):** `size_m = r(S) × k_ride`, where `k_ride = 0.4 + 1.2 × ride.size`. That's ×1.0 at the default 0.5, so the Ride fader now scales stage space too (5d).
  - **Uncalibrated heads (head space):** the effect is given `size_m` plus a new `size_from_m: true`. `Move.render` turns metres into pan / tilt per head: `amp_pan = atan(r / D) / |pan_range|` and `amp_tilt = atan(r / D) / tilt_range`, where D is the distance from the head to the shape's centre. The head position comes from place3d if it's entered; otherwise D = `default_throw_m`. The tile gets the "approx size" badge.
- **Order:** S → Ride size → head trim (v14) → rule 8 (it clamps and shows "limited").
- **Glide.** Each Move layer keeps its last r per head and slews toward the new one at full scale per 1 s (headtrim's `GLIDE_S` pattern). A change while lit eases in; a new look starts at its size.
- **3D outline.** While the Master slider (or an override field) is being moved, the 3D window draws a faint circle of diameter S on the playing Move FX's plane, at its centre, for 2 s after the last change (`frames3d` extra).

### C4 UI (`autopilot.js` Move FX section)
- **Master size row:** a slider (0.5–10 m) plus a number field (m). Double-click = 3.0 m. Default throw (m) sits beside it.
- **Set all to Master:** a button with a confirm that lists the overrides and "as before" items it removes.
- **Settings panel size field:**
  - Shows the Master value greyed with a **Master** tag.
  - Typing a value makes it an **Override** (the tile gets the existing override dot), with **Use master** beside it.
  - "As before" items show "As before (≈ X m)", with Use master.
  - "No size" effects show "no size".
- **Gig lock:** the Master row stays live; per-effect fields are read-only.
- **MIDI:** `move_size_master` in the Does picker (CC → `midi_range_m`).

### C5 Existing shows (format 19 → 20 upgrade step)
- For every rig with an `autopilot:` block, the upgrade writes `size: as_before` on every Move FX that has a size (built-ins and variants) and that doesn't already override `size_m`. Master is set to 3.0 m. So **output is byte-identical**: the same params, and no Ride scaling in stage space, exactly as before.
- **Why not convert to metres as the brief says.**
  - On uncalibrated heads the old size is a share of the pan / tilt range. Turning it into metres and back through a guessed throw changes the output.
  - On calibrated heads the old output ignored the Ride fader, and the new order applies it.
  - Either way the frames would change. "As before" keeps them identical. The panel shows the metres equivalent (calibrated: from `size_m` and the C1 factor; uncalibrated: at the head's throw), and **Use master** / typing a value moves the effect onto the new model.
  - Open item 2.
- New rigs (and new variants) start on Master.

### C6 Live, MCP
- `save_autopilot_settings` accepts `move_master: {size_m, default_throw_m, midi_range_m}`. This one is allowed under gig lock, through the head-trim lift; other keys are still refused.
- `autopilot_status` reports `move_master`.
- `get_fx` / `list_fx` show `size: master | <m> | as_before | none`.
- `save_fx` accepts `size: master | <m>` (refused under gig lock).

Tests (`tests/test_v22_move_master.py`, `test_ui_v22_move_master.py`):
- **Calibrated hung head at 4 m, Master 3 m:**
  - A circle measured on the floor is 3.00 ± 0.02 m in diameter.
  - A pan sweep is 3 m long.
  - An audience sweep is 3 m.
  - A figure 8 is 3 m wide.
  - One test per C1 row that follows Master.
- **Overrides:** a 4 m override doesn't move with Master. Use master and Set all restore.
- **Old show:** frames byte-identical, golden over 10 s on the 0.05 rig and a Generic rig, calibrated and not.
- **Uncalibrated head:** the default throw is used and the badge shows "approx size". With a Setup position, the distance from it is used.
- **Ride size and trim** still scale on top. Limits and room zones still clamp ("limited").
- **Glide:** a Master step while lit reaches the new size in about 1 s, with no frame jump over 2 % of range.
- **Gig lock:** Master and MIDI work; overrides and Set all are refused.
- Rule tests under both profiles.

Manual: `auto-show.md` (Master size, overrides, as before, no size) and `midi-osc.md` (`move_size_master`).

---

## Acceptance (brief): here vs Glen
| Item | Here | Glen |
|---|---|---|
| Both MHL36 Axis set in under a minute, converge within ~15 cm | solver tests, synthetic convergence | the rig |
| Wall X on one head, floor line on the other, same point | solver test, mixed refs | the rig |
| Stand L / R + re-touch Z + X within ~15 cm | stand tests | next gig |
| Pan / tilt numbers match from mirrored stands | readout + mirror tests | the rig |
| Clear one, redo with Beam match, the other with Axis set | clear + both-methods tests | the rig |
| Set all to Master 2 m, one effect at 4 m | master tests | small room |
| H off on Ballyhoo from its tile, HIGH never picks it | moods test | the rig |

## Open items (assumed answer first)
1. Tapping a mood letter can turn the last one off (the effect then never plays). The panel still needs at least one tick. Assumed **allowed on tiles**, the same as a dim palette.
2. Old shows get `size: as_before` (byte-identical, shown with the metres equivalent), not a literal conversion to metres. Assumed **yes**.
3. Solver test: noise uniform 0–1° per touch, with 95 % of aims within 10 cm and all within 15 cm at 6 m. A strict "every aim within 10 cm" isn't reachable with 1° noise. Assumed **yes**.
4. Float on Master draws as wide as Swim (absolute), so on Master it's distinguished only by being slower. The alternative is that Float follows at 35 % of Master. Assumed **absolute, as decided**.
5. Squareness limit 2°, level warning 2°. Assumed **yes**.
6. Palette tile letters become tappable too (consistency with item 6). Assumed **yes**.
7. Master range 0.5–10 m, default 3.0 m. MIDI range 1–6 m. Assumed **yes**.
8. Part C is built after Part B and rebased onto main once B merges (format 19 → 20). If C merges first, it takes 19. Assumed **build order A → B → C**.
9. The stale branch `ccr-541d94c6-th5iw6` (three calibration commits from 29/11, not on main) is left alone. Assumed **leave it; revisit after v22**.
