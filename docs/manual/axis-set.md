# Set up a moving head (3D window)

Tell the app where a moving head is, how it's mounted and which way its beam goes, without tape marks. It takes one panel and four steps (v24; was five). The beam direction comes from three touches (**Axis set**): each one is a jog and a button press.

Use this when there's no time or room for marks. Use [Beam match](beam-match.md) (under **Other methods ▸**) when you can see two spots on the floor clearly, and the full wizard (Heads › Other calibration methods › Calibrate heads) when accuracy matters most. All three save the same kind of calibration, so aiming, room zones, Follow, stage-space Move FX and the 3D beams use the head straight away.

## Which way is which

- **x**: + is **stage left** (the performer's left, the audience's right). 0 is the centreline.
- **y**: from the front edge of the stage; + is upstage.
- **z**: up from the floor.
- **Front centre** is x 0, y 0 on the floor: the front edge of the stage, in the middle.

## Before you start

- **Level the stand or truss.** The head's base is taken as level (the yoke hangs plumb). Each degree off level costs up to about 25 cm at 6 m, and the touches can't show it.
- Stop the show and the Autopilot. Set up head is off under gig lock.

## Open it

**Heads › Set up heads in 3D** (v24) opens the 3D window with Setup on and this panel open on the first moving head not yet set up. Or, in the 3D window, press **Setup** and click the head. Its block shows the badge (Axis set, Matched, Calibrated or Approximate), **Set up head** (**Resume set up** if you left it part way), **Clear** and **Other methods ▸**.

Pose, Face and Tilt aren't shown for moving heads: step 2 sets them. Bars, PARs and other lights keep those fields.

The panel's tabs show the four steps, with ✓ on the ones done. **Back** and **Next** move between them, or click a tab. ✕ cancels; – hides the panel and **Resume set up** brings it back.

## 1 Place

**From a stand…** (at the top, once a stand is saved): pick a stand and **Apply** to fill the place and the mount from it and go straight to Point (see Stands below). **Rename** and **Delete** sit beside it.

Otherwise: x and y in metres, typed or with **Click the floor under the head** (then click the floor under the head), and the height (**Height (z, m)**): floor to the middle of the yoke (hung: about 0.3 m under the truss pipe). Each is saved at once; the head moves in the room.

## 2 Mount

**Upright**, **Hung**, **Side left** or **Side right**. One setting: it's the mount the maths uses and how the 3D model is drawn. Changing it on a calibrated head clears that head (you're asked first). Picking a mount goes on to step 3. Point and Check stay greyed until a mount is set.

Side left: the yoke (out of the base) points toward stage left. Side right: toward stage right.

## 3 Point

The head lights white and holds still. The room shows a gizmo at the head: **X** red, **Y** green, **Z** blue (down for a hung head), labelled at their tips, with dashed floor lines through the point under the head. The tabs, the instruction and **Set** are coloured like the arrow you aim along.

For each touch, jog the beam with the pad (drag; **Fine** for small moves; arrow keys move one coarse DMX step, Shift or **Fine** one fine step) or type the DMX values in the readout, then press **Set**. With the pad focused (click it or Tab to it), **Enter** is Set, so the whole touch can be done from the keyboard.

| Touch | Hung / upright head | Side-mounted head |
|---|---|---|
| **Z** (first) | Hung: the spot straight under the head. Upright: the beam straight up at the ceiling | the beam straight along the base (the yoke axis) |
| **X** | along the red arrow, toward **stage left**: anywhere on that line, the wall straight ahead or the red dashed floor line | not used |
| **Y** | along the green arrow, toward the audience or upstage (the panel says which): the wall or the green dashed floor line | as for hung / upright |
| **Down** | not used | the beam straight down |

Aim far enough out along X and Y: a touch almost straight under the head is refused ("aim further out along the line").

A touch takes where the head really points (after head limits and zones). If a limit or zone is holding the head back the touch is refused: move the limit or pick another spot.

After the last touch it solves by itself and goes to step 4. The touches are kept per head until you save, cancel or clear, so you can switch heads and come back.

## 4 Check and save

Each touch shows its error in degrees and in cm at the spot: green 2° or under, amber over 2° with **Re-touch**.

**Point at front centre** aims the real head at x 0, y 0 on the floor with the unsaved result, and the 3D view marks that spot with an orange ring. Did the spot land there?

- **Yes**: **Save** is now on. Save badges the head **Axis set**, and the toolbar's **Points & zones** lights up as the next step (below).
- **No**: the panel lists the likely causes, each with a button:
  - landed on the other side of the head, left / right mirrored: X was touched the wrong way (**Re-touch X**);
  - nowhere near: check the mount (step 2), re-touch Z, or check the place (step 1).

Save waits for this check because the touches alone can't show a mirrored X or a wrong mount: both fit perfectly.

Other messages from the solve:

- "Z doesn't fit the hung mount": re-touch Z, or check the mount.
- "X is 12° off: re-touch it": one touch is well out.
- "Touch Y too": one sideways touch can't tell which way pan turns (not needed from a stand).
- "Two ways round fit these touches": re-touch Y and check it's on the side asked for.

**Test** then click anywhere in the room: the real head goes there with the unsaved result (limits and room zones still apply).

**Copy to pair** puts the result on the other head (the head of the same type nearest the mirrored place), at that head's own 3D place. Pick how the pair hangs:

- **Copy same way round**: both heads hang the same way (e.g. both with the front of the base to the audience). The partner gets the same turn and pan direction, so for a point between them its pan comes out the other way.
- **Copy mirrored**: the heads are mounted as mirror images. The pose is mirrored about the centreline and pan runs the other way.

Claude asks the same question (`axis_set_copy_pair {how: mirrored | same}`); without it the app reads the two heads' mount and facing and refuses when they don't say (both facing the audience fits either). The copy is badged **Approximate** until you set that head up itself.

When two heads at different places end up with the same pose (or its exact mirror image), the heads' cards, `calibration_status` and `get_view3d` warn: one was copied the wrong way round or set from the same touches. A saved pose only counts as **Calibrated** with a measured error (cm from the wizard or a beam match, degrees from an Axis set); otherwise it shows as **Approximate**.

Saving a calibration (wizard, beam match, Axis set, Copy to pair) also sets the head's 3D place pose (hung / upright) and facing from it, so the 3D view draws it the way it's calibrated. An older place that still disagrees is drawn as calibrated and flagged on the card.

**Where a head aims from (G10, 20/12/2026).** A pose is only the head's axes: which way it hangs and turns, tilt zero, and the pan / tilt ranges. Where the beam leaves the head always comes from its **3D place** (the base, plus the lens height up the yoke), the same spot the 3D view draws it at. So:

- **Copy to pair** copies the axes only, never the position: *same way round* as-is, *mirrored* about the head's own vertical axis (pan the other way). The partner aims from its own 3D place.
- Moving a calibrated head's 3D place (Setup › Lights, or `set_place3d`) moves where it aims from. It's then badged **Approximate** until it's matched or set up again.
- Saving a calibration writes the head's 3D place from where the solve put it, so the two can't drift apart.
- `calibration_status` (`pose_check`) and `get_view3d` (`aim_mismatch`) check every head against every placed stage point: the beam the DMX sends must be within 1° of the 3D view's beam. Over that, the head's card warns: save its calibration or 3D place again.

A head saved before 20/12/2026 with no 3D place keeps aiming from its saved position until its next save.

Moving a saved head's position marks it **Approximate**.

## Next: stage points and room zones

Once heads are calibrated (Set up head, Beam match or the wizard), set stage points and room zones in metres. Either:

- **3D window › Points & zones** (toolbar):
  - **Aim** (v24): tick the heads (none to start), then click the floor, a wall or a prop: only the ticked heads aim there. Shift-click saves the spot as a stage point.
  - **Add point**: click the floor, a wall or a prop, then name it. Every calibrated head can aim there; **Go** aims them now.
  - **Add zone**: pick **Box** or **Circle** and the **From / To** heights (m), then click two spots on the floor: opposite corners for a box, the centre then the edge for a circle. Name it. No calibrated head's beam passes through it (rule 8; head limits and exclusion zones still apply).
  - **✕** deletes a point or zone (Undo in Files › Backups).
- **Heads › Other calibration methods › Calibrate heads**: when heads are already calibrated it opens on **Stage points**; the wizard steps show **Stage points** / **Room zones** buttons to skip the marks.

Both places edit the same points and zones. Off under gig lock.

## Stands

A stand keeps a head's place, facing, mount and pose so you can set it up the same way at every gig.

- **Save as stand…** (the head's block, once it's badged Axis set): saved on this laptop, with a copy in the show so the `.dms` carries it to another laptop.
- Step 1 (Place) › **From a stand…**: pick one and **Apply**. The head is badged **Approximate** and the panel goes to step 3 (Point): touch only **Z** and **X** (the stand already knows which way pan turns), check front centre and save.
- **Rename** and **Delete** are beside it. Deleting a stand leaves the heads set from it alone. A stand made for another fixture type can be applied, with a warning: that type's ranges are used.

## Clear

**Clear** (the head's block, each Heads page pad) puts one head back to head angles, exactly as if it had never been calibrated. **Clear all calibration** (Calibrate page) does every head and the wizard's marks and aims, and can also clear positions and mounts.

The confirm lists what changes: stage points the head can't aim at any more, stage-space Move FX that won't play, Follow, head trim, and **room zones that stop protecting the head** (head limits and exclusion zones still apply). Stands, stage points, room zones, limits and fixture types are kept. **Undo** in the message straight after puts it back (also Files › Backups).

## The readout

Every head pad (Heads page, Calibrate, Beam match, Set up head) shows the head's pan and tilt as sent: DMX coarse / fine and degrees from centre, with **limited** in amber when a limit or zone is holding it back. Type a value and press Enter, use − / +, or the mouse wheel (Shift = fine); fine + at 255 carries on to the next coarse step. **Other heads** lists the rest, live, with **Copy from** (it sends that head's exact values: both heads then point the same way only if they hang the same way round). The pad starts from where its head is held and picks up any move made elsewhere (Test, Check front, the Heads page), so a nudge never jumps the head back.

## What's saved

`calibration: heads: <head>` with `source: axis`, `touches: {z: z, x: line, y: line}` (older saves say `wall` or `floor`; they still load), `error_deg` and the date. The mount is the rig's `mount:` and the model's `place3d` pose follows it. A stand-set head has `source: stand` and `stand: <name>`; a Copy to pair has `source: approx`. Stands live in the app data folder (`stands.yaml`) and in the show's `stands.yaml`. Show file format 20.

## Claude

`axis_set_start {head, from_}`, `axis_set_touch {head, axis}` (`ref` optional: `line`, the default; `wall` and `floor` still work), `axis_set_solve`, `axis_set_check_front {head}`, `axis_set_test {head, at}`, `axis_set_save`, `axis_set_copy_pair {head, to}`, `axis_set_cancel`; `list_stands`, `save_stand`, `apply_stand`, `rename_stand`, `delete_stand`; `clear_calibration {heads, keep_position, dry_run}`. Claude should run `axis_set_check_front` and ask you whether the spot landed on front centre before saving. All refused under gig lock (cancel and dry runs always work).

### The whole setup from chat

Claude can run every step without the 3D window; you only watch the rig and say where the beam is.

- **Where it's up to**: `setup_status` shows the open setup, started in chat or in the 3D window: the head, its touches, what's still to touch, whether it can solve, and the pending solve with its error per touch and how far it moved from the saved pose. A setup started in one carries on in the other.
- **Place and mount**: `head_setup_place {head, x, y, z, mount}` (or `stand`).
- **Jog**: `head_jog {head, pan, tilt, step}` moves the head being set up by whole DMX steps: `coarse` is one coarse byte, `fine` one fine byte on a 16-bit head (it carries into the coarse byte). Or `to_pan` / `to_tilt` (0-1) or `to_dmx` (the bytes as on the wire). It answers with the readout the pad shows: DMX, degrees from centre, **LIMITED** when a head limit or zone holds it back, held. So "left a bit, down a touch" works in chat.
- **One axis off**: on a head that's already set up, `axis_set_start {head, from_: pose}`: the saved pose stands in for every axis. Jog onto the axis that's off and touch it; the saved pose's other sideways axis steps aside (it carries the old facing being corrected), its Z and pan direction stay. Solve, then `test_point` (it uses the unsaved solve) or `axis_set_check_front`, then save. The save says what changed: facing and tilt zero in degrees, and cm at the touch.
- **One value**: `edit_head_pose {head, facing | tilt_zero | pan_invert | tilt_invert}` changes one thing on a saved pose (for "mh_a pan is backwards": `pan_invert`). Backed up (`undo_last_change` puts it back) and badged **Approximate** until the head is touched again.

Each refusal says why (gig lock, show running, a missing touch). Rule 8 applies to every jog: limits and zones hold the head at output.
