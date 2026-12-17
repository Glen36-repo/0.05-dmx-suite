# Beam match (3D window)

Get a moving head's beam direction right at load-in in about a minute per head, without the full calibration wizard. The head's **position** comes from Setup in the 3D window (x / y / height). The beam match works out **which way it faces**: the turn about its base, tilt zero, and whether pan or tilt runs the other way.

Use the full wizard (Heads › Other calibration methods › Calibrate heads) when accuracy matters more than time. No room for marks? [Set up a moving head](axis-set.md) (v22.2) needs no marks: three touches along the head's axes from its measured place. In the 3D window Beam match is under the head's **Other methods ▸**. The beam match and the wizard write the same kind of calibration, so aiming, room zones, Follow, stage-space Move FX and the 3D beams all use a matched head straight away.

## 1. Mount first

Open the 3D window, press **Setup** and click the head. Set its mount in **Set up head** step 3 (v22.2): **Upright** (base down: floor, case, stand), **Hung** (base up: under a truss), **Side left** or **Side right** (base on a vertical face). The beam match can't tell a hung head from an upright one from two marks, so it never guesses: until a mount is set, **Match beam** (under **Other methods ▸**) stays off and says "Set how this light is mounted first".

Facing isn't asked for: the match works it out. The amber arrow and the small blue "display" face on the model's base show the result, so you can check the picture against the real light by eye.

Changing the mount of a head that's already calibrated or matched clears that calibration (you're asked first; it stays in the backups).

## 2. The match

1. Click **Match beam**. The head lights white and holds still. The show and the Autopilot must be stopped, and it's off under gig lock.
2. **Mark 1**: move the real beam onto a spot you can find in the 3D room. Use the pad in the panel (drag; **Fine** for small moves; arrow keys one coarse DMX step, Shift one fine step; the pad starts where this head is). Then click the same spot in the 3D room: the floor, a wall or a prop. It snaps to stage points, calibration marks and the centreline within 15 cm. You can also type x / y / z, or pick **Stage front centre**, **Kit** or a saved stage point. Then **Set mark 1**.
3. **Mark 2**: the same again. It must be at least 1.5 m from mark 1, not in line with the head, and the head has to turn **and** tilt between the two. Each refusal says why.
4. **Solve**: the panel shows how far the solved beam misses each mark. Lines in the room run from the head to each mark: green for 15 cm or under, amber for over.
   - Over 15 cm, or "Two ways round fit these marks": set a **third mark**, or **Redo**.
   - Still over 15 cm with three marks: check the head's measured position (x / y / height in Setup). The match doesn't move the position.
5. **Test: click anywhere**: the real head goes to the spot you click (head limits and room zones still apply).
6. **Save**. The head is badged **Matched** in the 3D window and on the Calibrate page.

The pad has the v22 **readout** beside it: the head's DMX pan / tilt as sent, editable (type, − / +, wheel), with **limited** when a limit or zone holds it back, and the other heads' values with **Copy from**.

After a save, the head's place in the Setup panel can still be edited. Moving it marks the head **Approximate** until you **Re-match** it.

## What's saved

The head's pose goes in the rig's `calibration: heads:` like the wizard's, with `source: match`, the miss (`error_cm`) and the number of marks. A head whose pan runs the other way gets a negative `pan_range`. The refined facing goes to the head's 3D place, and the mount to the rig's `mount:`.

## Claude

`save_fixture {id, mount, facing}`, then `beam_match_start {head}`, `beam_match_set {head, mark, at: [x, y, z]}` (uses the head's held pan / tilt), `beam_match_solve`, `beam_match_test {head, at}`, `beam_match_save`, `beam_match_cancel`. All refused under gig lock (`beam_match_cancel` always works).
