# 0.05 DMX Suite — v22 brief: Axis set (WCS-style head setup), stand presets, pad channel readout, clear calibration, Move FX master size, L / M / H on FX tiles (04/12/2026)

Repo: Glen36-repo/0.05-dmx-suite. Save as `docs/v22-brief.md`. Builds on main after v21. Plan before writing code (`docs/v22-plan.md`). Rules unchanged (head limits and room zones always enforced at output — rule 8; refused under gig lock).

Why: the v14 two-mark beam match (triangulation) works but isn't how Glen thinks about setting up a head. He wants a second method alongside it, modelled on a CNC work coordinate system: set the head's origin (location + height), then touch off its axes by aiming the beam along Z, X and Y. Beam match stays as is.

Six items:
1. Axis set — new head setup method beside Beam match
2. Stand presets — remember a head's setup per stand / mounting spot
3. Pan / tilt channel readout on the jog pad — Axis set **and** Beam match
4. Clear calibration — per head and all heads
5. Move FX master size — one size in metres for all Move FX unless an effect overrides it
6. L / M / H toggles on Colour FX and Move FX tiles, like the palette tiles

---

## 1. Axis set (3D window → Setup → moving head)

Setup panel offers two buttons: **Beam match** (v14, unchanged) and **Axis set** (new). Both write the same `calibration: heads:` pose, so everything downstream (aim, stage points, zones, Follow, 3D beams, Width / Throw trim) works unchanged.

### 1a. Origin (G54)
- Set the head's position: drag it in the 3D room or type **X / Y / Z** (m, stage frame: x stage left → right audience view, y downstage → upstage, z up, origin front-centre at floor).
- Mount picker as v14 (Upright / Hung / Side). Axis set confirms or corrects it at the Z step.
- 3D shows an **axis gizmo** at the head (X red, Y green, Z blue) plus, on the floor, the head's X line and Y line (lines through the point directly below the head) and, on the walls, the head-height level line. These are what the beam is lined up on.

### 1b. Touch off
Guided, one axis at a time. The real head lights narrow white at a safe level (as beam match), all else off; the virtual beam in 3D follows the jog live so it can be lined up against the gizmo.

1. **Z**: jog until the beam is plumb.
   - Hung: straight down — the spot lands directly under the head.
   - Upright: straight up to the ceiling (decided: fine). Side: along the mount's base axis.
   - **Set Z** → tilt zero, mount check (warn if it disagrees with the picked mount).
2. **X**: jog the beam onto the head's X axis (stage-left → right direction), using either:
   - **Floor line**: spot anywhere on the floor X line through the head (same y as the head).
   - **Wall**: spot on the side wall at head height (beam level and along X).
   - **Set X** → facing (yaw).
3. **Y**: same along Y (toward the audience or upstage — the UI says which way it wants), floor line or back / front wall at head height.
   - **Set Y** → pan / tilt direction (inverts) and a squareness check.

- Floor-line touches constrain a plane (beam in the vertical plane through the axis); wall touches constrain a direction. The solver takes whichever was used — plan to confirm the maths and minimum set (assume Z + X + Y; X + Y alone allowed if Z is skipped, with a warning).
- Pan / tilt ranges from the fixture type, as beam match. Use 16-bit where the fixture has fine channels.

### 1c. Solve and check
- Solve the orientation from origin + touched axes. Report per axis how far off square the touches are (degrees and cm at the spot); over a limit (plan: ~2°) = amber with **Re-touch** for that axis.
- **Test**: click anywhere in the 3D room → the real head goes there (same as beam match step 6). Then **Save**.
- Stored as the calibration pose with `source: axis`, badge **Axis set** (beside Matched / Calibrated / Approximate). Changing the origin afterwards marks it Approximate until re-touched; changing mount clears it (warning).
- **Copy to pair**: mirror a set head's pose to its partner as a starting guess; still needs its own touches to save as Axis set.
- Resumable: leaving keeps the axes already touched.

## 2. Stand presets

- Save a head's setup as a named **stand**: e.g. "Stand L 2.1 m", "Truss centre" — origin, mount, facing and the solved pose.
- At load-in: pick the stand for the head → origin and pose loaded (badge Approximate) → re-touch **Z + X** to confirm (Y optional) → Axis set. Or just use it as is.
- Stands live in the user settings folder (work in every show) and are copied into the `.dms` when used, like v21 user profiles.
- Save / rename / delete in the Setup panel; deleting a stand doesn't change heads already set from it.

## 3. Pan / tilt channel readout on the jog pad

Applies to **every** jog pad used for head setup: Axis set, Beam match and the calibration wizard (plan to list any other pads — Heads page pad, aim panel — and whether they get it too; suggest yes).

- Beside the pad: **Pan** and **Tilt** channel values shown live — DMX value (coarse, and fine where the fixture has 16-bit) plus degrees.
- Each value is editable: type a number, or step it with ± buttons / mouse wheel (coarse and fine) for fine tune without dragging.
- **Compare**: the other moving heads' current pan / tilt shown underneath (same format) so two heads can be matched by number. A **Copy from** button takes another head's values as a start point.
- Values shown are what's leaving the output after limits / zones (rule 8); if a limit is clamping, show it next to the number ("limited").

## 4. Clear calibration

- **Clear** on each head's Setup panel (3D window and Heads page): removes that head's pose (any source — Axis set, Matched, Calibrated, Approximate) and any part-done Axis set / match. The head goes back to uncalibrated behaviour (head angles, v8), badge **Not set**.
- **Clear all** (Setup / calibration page): every head plus the wizard's marks. Mount and origin (X / Y / Z) are kept by default, with a tick box to clear them too.
- Confirm dialog says what goes and what's affected: stage points, Follow and room zones can't aim an uncalibrated head — list the heads / points / FX that will fall back or stop aiming. Width / Throw trim falls back to angle mode (as v14).
- Backup taken before clearing; **Undo** straight after, and restorable from `list_backups`.
- Doesn't touch stand presets, stage points themselves, room zones, head limits or fixture types.
- Refused under gig lock.

## 5. Move FX master size

Today each Move FX has its own `size` param (v8 item 14 settings panel, stored as an override only when changed), and the Ride page **size** fader scales everything on top. There's no single place to say "all head movement this big" for a room.

### 5a. Master (metres, absolute — decided)
- **Master size** slider at the top of the Move FX section (Autopilot bank, Move FX group), in **metres**, e.g. 3.0 m. Typed value or slider; double-click = default.
- It's the effect's footprint on its target plane (floor / back wall / height, v9): circle and spiral diameter, figure 8 / square / Lissajous width, pan / tilt sweep and pendulum length, fan width, drift radius on Position. Plan to list every Move FX and what "size" means for it.
- **Absolute**: every effect on Master draws at exactly that size — a circle and a sweep both 3 m.
- 3D window shows the result live (a faint outline of the size on the target plane while the slider is moved).

### 5b. Per effect
- The size field in each Move FX settings panel defaults to **Master** (shows the master value greyed, with a "Master" tag). Typing a value = **Override** for that effect, in metres (dot on the tile, as v8 overrides); **Use master** puts it back.
- Variants (v8 Duplicate) work the same way — each follows Master or overrides.
- **Set all to Master** button in the Move FX section (with confirm listing the overrides it removes).
- Effects with no size (Point tour, Beat stabs, Follow, Sky scan, Position with drift 0) ignore Master and show "no size".

### 5c. Heads without calibration
- Metres need a distance. Uncalibrated heads turn metres into pan / tilt degrees using the distance from the head to the target: the head's Setup position (x / y / z) if entered, else a **default throw** (m) setting beside the Master slider (assume 5 m). Badge "approx size" on those effects.
- Calibrated / matched / Axis set heads use real geometry (exact).

### 5d. Order and limits
- Effect size (Master or override) → Ride **size** fader → Width / Throw head trim (v14) → head limits / room zones (rule 8 always wins, clamps and shows "limited").
- Changes glide in over ~1 s while lit (no jump), like Width / Throw.

### 5e. Existing shows
- Loading an older show must give the same output: every Move FX keeps its current size as an override (converted to metres), and Master is set but nothing follows it until the user presses **Use master** on an effect or **Set all to Master**. So no look changes until he chooses.

### 5f. Live and storage
- Master is allowed under gig lock (performance control, like the Autopilot energy controls and head trim) and MIDI-mappable (`move_size_master`, CC → metres over a set min / max range). Editing per-effect overrides stays refused under gig lock.
- Stored per rig: `autopilot: move_master: {size_m, default_throw_m}`; overrides as today, in metres.

## 6. L / M / H on Colour FX and Move FX tiles

Glen (04/12): "palette has LMH for if it works in low, med, high — colour and moves need that too." This was v16 item 7 (part B, `v16-fx-moods`); the data is there (`list_fx` shows `moods` on every Move and Colour FX, 04/12) but the tiles don't show the toggles. Plan to check whether v16 part B was built / merged and why it isn't showing; finish it here.

- Every **Move FX** and **Colour FX** tile (and their v8 variants) gets the same **L / M / H** row the palette tiles have — same look, size and place (bottom-left, lit letter = on, dim = off), same tap behaviour — wherever the tiles appear (Autopilot banks, Perform).
- Sets the effect's existing `moods` (low / mid / high), which Autopilot uses to pick effects per set. Same data as the Moods ticks in the FX settings panel (v8 item 14) — one setting, two places.
- Tap a letter = toggle; saved at once, marks the show changed, enters undo (like a palette mood change). Letters are their own touch targets so they can't be hit when playing the tile (as the priority badge).
- Built-ins start with their current moods (e.g. Float L, Ballyhoo H, PAR bump M); all can be changed.
- Fallback as palettes: if a set ends up with no Move FX (or no Colour FX) on, Autopilot falls back to all non-excluded effects of that bank and warns on the Autopilot page.
- Gig lock: shown, read-only.
- MCP: `set_fx_moods {fx | [fx], moods}` mirroring `set_palette_moods` (check whether v16 added it).

## MCP
- `axis_set_start {head}`, `axis_set_touch {head, axis: z|x|y, ref: floor|wall}` (takes the head's current pan / tilt), `axis_set_solve {head}` → pose + per-axis error, `axis_set_save {head}`. Check names don't collide with existing tools.
- `list_stands`, `save_stand {name, head?}` (from a head's current setup), `apply_stand {head, stand}`, `delete_stand`.
- `clear_calibration {head | all, keep_position: true}` → what was cleared and what's affected.
- `beam_match_*` / `axis_set_*` responses include current pan / tilt DMX values.
- `save_autopilot_settings` accepts `move_master: {size_m, default_throw_m}`; `autopilot_status` reports it; `get_fx` / `list_fx` show per effect `size: master` or the override in metres; `save_fx` accepts `size: master`.
- `set_fx_moods` (item 6).
- All setup / calibration tools refused under gig lock; master size allowed.

## Tests
- Solver: random poses × mounts (upright / hung / side) × inverts, touches with 1° noise → beam within 10 cm at 6 m; floor-line and wall touches both solve; X + Y only works with the warning.
- Upright Z (ceiling) and hung Z (floor) give the right mount; a touch that disagrees with the picked mount warns.
- Out-of-square touch flags the right axis.
- Axis set and Beam match on the same head give poses within tolerance; both feed stage points / zones identically.
- Stand save → apply → reload and `.dms` round trip.
- Pad readout: typed value moves the head to exactly that DMX value; fine channel stepping; clamped values show "limited"; compare list shows all other heads live.
- Clear one head: pose gone, head behaves byte-identical to an uncalibrated head; other heads untouched; Undo restores. Clear all: marks gone, positions kept unless ticked; stands / points / zones untouched.
- Master size: on a calibrated head a circle on Master 3 m measures 3 m on the floor, a sweep 3 m long; an override isn't moved by Master; Use master / Set all restore; old show loads byte-identical frames; uncalibrated head uses default throw; Ride size and trim still scale on top; limits / zones still clamp.
- L / M / H: tapping a letter on a Move / Colour FX tile changes `moods` and the settings panel ticks; Autopilot in LOW never picks an effect with L off; tapping a letter doesn't play the tile; read-only under gig lock.
- Gig lock refuses Axis set / stands / clear / per-effect size overrides / mood toggles; master size still works.

## Acceptance (on the rig)
- Both MHL36 set with Axis set (hung or on stands) in under a minute each; both converge on the kit within ~15 cm.
- Wall option used for X on one head, floor line on the other — both land on the same stage point.
- Next gig: pick "Stand L" / "Stand R", re-touch Z + X, convergence within ~15 cm.
- Pan / tilt numbers beside the pad match between heads when both are aimed at the same spot from mirrored stands.
- Clear one head, redo it with Beam match, the other with Axis set — both converge.
- Small room: Set all to Master, Master 2 m — every Move FX draws 2 m on the floor; one effect overridden at 4 m stays 4 m.
- Turn H off on Ballyhoo from its tile; run the HIGH set — Ballyhoo never comes up.

## Decisions (04/12/2026)
1. Upright heads touch off Z at the ceiling — fine.
2. X / Y can be touched on a floor line or on a wall at head height — **yes, both**.
3. Stand presets (remember setup per stand) — **yes**.
4. Jog with the on-screen pad, with pan / tilt channel values beside it for fine tune and comparing heads — **in Axis set and in Beam match**.
5. Clear calibration option — **yes** (per head and all).
6. Move FX section gets a master effect size; each effect follows it unless overridden in that effect — **yes**.
7. Master size is in **metres** and **absolute** (every effect on Master draws that size) — not a % scale.
8. Colour FX and Move FX tiles get L / M / H toggles like the palette tiles — **yes**.

## Open
- Squareness limit for the per-axis check (assume ~2°).
- Whether the pad readout also goes on the Heads page pad and the aim panel (suggest yes, one shared component).
- Clear all: keep positions by default (assumed).
- Default throw for uncalibrated heads (assume 5 m).
- Master size live under gig lock and MIDI-mappable (assumed yes).
- Why v16 item 7 (FX moods on tiles) isn't showing — not built, not merged, or regressed.
