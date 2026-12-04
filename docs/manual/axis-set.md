# Axis set (3D window)

Set a moving head's beam direction without tape marks. You measure where the head is (Setup: x / y / height), say how it's mounted, then point the beam along three axes. Each touch is one jog and one button press.

Use Axis set when there's no time or room for marks. Use [Beam match](beam-match.md) when you can see two spots on the floor clearly, and the full wizard (Heads › Calibrate heads) when accuracy matters most. All three save the same kind of calibration, so aiming, room zones, Follow, stage-space Move FX and the 3D beams use the head straight away.

## Before you start

- **Level the stand or truss.** Axis set assumes the head's base is level (the yoke hangs plumb). Each degree off level costs up to about 25 cm at 6 m, and the touches can't show it.
- **Measure the head**: in the 3D window press **Setup**, click the head, and type its x / y / height (or drag it in the room).
- **Mount**: Upright, Hung, Side left or Side right. Axis set is off until it's set.
- Stop the show and the Autopilot. Axis set is off under gig lock.

## The touches

Click **Axis set** in the head's Setup panel. The head lights white and holds still. The room shows a gizmo at the head: **X** red (stage right), **Y** green, **Z** blue (up; down for a hung head, the way its Z touch goes), each labelled at its tip, the head's two floor lines (dashed, through the point under it) and its height as a level line on the walls.

The tabs, the instruction and **Set** are coloured like the arrow you point the beam along. The tabs show which touches are done. For each one, jog the beam with the pad (drag; **Fine** for small moves; arrow keys, Shift = finer) or type the DMX values in the readout, then press **Set**.

| Touch | Hung / upright head | Side-mounted head |
|---|---|---|
| **Z** | Hung: the spot straight under the head. Upright: the beam straight up at the ceiling | the beam straight along the base (the yoke axis) |
| **X** | stage right, on the wall level with the head (**Wall**) or anywhere on the red floor line (**Floor line**) | not used |
| **Y** | toward the audience or upstage, whichever wall is further from the head (the panel says which); **Wall** or **Floor line** | as for hung / upright |
| **Down** | not used | the beam straight down |

A touch takes where the head really points (after head limits and zones). If a limit or zone is holding the head back, the touch is refused: move the limit or pick another spot.

The touches are kept per head until you save, cancel or clear, so you can switch heads or close the panel (–) and come back.

## Solve, test, save

**Solve** shows each touch's error in degrees and in cm at the spot:

- green: 2° or under;
- amber: over 2°, with **Re-touch** on that axis.

Other messages:

- "Touch Y too": one sideways touch can't tell which way pan turns. Not needed when you start from a stand (below).
- "These touches don't fit the hung mount: they fit upright": check the mount. Only a floor-line touch can show this.
- "Two ways round fit these touches": re-touch Y and check it's on the side asked for.
- "Z skipped": without Z, both X and Y must be wall touches.

**Test** then click anywhere in the room: the real head goes there with the unsaved result (limits and room zones still apply). **Save** badges the head **Axis set**.

After **Save** the toolbar's **Points & zones** button lights up: that's the next step (below).

**Copy to pair** mirrors the result about the stage centreline onto the other head (it picks the head of the same type nearest the mirrored place). The copy is badged **Approximate** until you touch that head itself.

Moving a saved head's position marks it **Approximate**. Changing its mount clears it (you're asked first).

## Next: stage points and room zones

Once heads are calibrated (Axis set, Beam match or the wizard), set stage points and room zones in metres. Either:

- **3D window › Points & zones** (toolbar), straight after Axis set:
  - **Add point**: click the floor, a wall or a prop, then name it. Every calibrated head can aim there; **Go** aims them now.
  - **Add zone**: pick **Box** or **Circle** and the **From / To** heights (m), then click two spots on the floor: opposite corners for a box, the centre then the edge for a circle. Name it. No calibrated head's beam passes through it (rule 8; head limits and exclusion zones still apply).
  - **✕** deletes a point or zone (Undo in Files › Backups).
- **Heads › Calibrate heads**: when heads are already calibrated it opens on **Stage points**; the wizard steps show **Stage points** / **Room zones** buttons to skip the marks.

Both places edit the same points and zones. Off under gig lock.

## Stands

A stand keeps a head's place, facing, mount and pose so you can set it up the same way at every gig.

- **Save as stand…** (needs a head with a pose): saved on this laptop, with a copy in the show so the `.dms` carries it to another laptop.
- Pick a stand and **Apply** to put it on a head. The head is badged **Approximate**. Then **Axis set** and touch only **Z** and **X**: the stand already knows which way pan turns. Save, and the badge becomes **Axis set**.
- **Rename** and **Delete**. Deleting a stand leaves the heads set from it alone. A stand made for another fixture type can be applied, with a warning: that type's ranges are used.

## Clear

**Clear** (Setup panel, each Heads page pad) puts one head back to head angles, exactly as if it had never been calibrated. **Clear all calibration** (Calibrate page) does every head and the wizard's marks and aims, and can also clear positions and mounts.

The confirm lists what changes: stage points the head can't aim at any more, stage-space Move FX that won't play, Follow, head trim, and **room zones that stop protecting the head** (head limits and exclusion zones still apply). Stands, stage points, room zones, limits and fixture types are kept. **Undo** in the message straight after puts it back (also Files › Backups).

## The readout

Every head pad (Heads page, Calibrate, Beam match, Axis set) shows the head's pan and tilt as sent: DMX coarse / fine and degrees from centre, with **limited** in amber when a limit or zone is holding it back. Type a value and press Enter, use − / +, or the mouse wheel (Shift = fine). **Other heads** lists the rest, live, with **Copy from**.

## What's saved

`calibration: heads: <head>` with `source: axis`, `touches: {z: z, x: wall, y: floor}`, `error_deg` and the date. A stand-set head has `source: stand` and `stand: <name>`; a Copy to pair has `source: approx`. Stands live in the app data folder (`stands.yaml`) and in the show's `stands.yaml`. Show file format 19.

## Claude

`axis_set_start {head, from_}`, `axis_set_touch {head, axis, ref}`, `axis_set_solve`, `axis_set_test {head, at}`, `axis_set_save`, `axis_set_copy_pair {head, to}`, `axis_set_cancel`; `list_stands`, `save_stand`, `apply_stand`, `rename_stand`, `delete_stand`; `clear_calibration {heads, keep_position, dry_run}`. All refused under gig lock (cancel and dry runs always work).
