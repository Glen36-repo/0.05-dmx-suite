# Calibrating moving heads

Calibration teaches the app where each moving head is in the room and how it's mounted (upright on a stand, hung from a truss, or on its side). You aim every head at a few tape marks on the stage; the app works out the rest. It takes about five minutes at load-in.

What it's for: later in v9, points, movement effects and "never into the audience" zones can be set once in metres on the stage and work on every head, whatever way it's mounted. Until then a calibration is saved and checked but nothing else uses it yet, so it changes nothing in a show.

A calibration is saved in the rig, so it belongs to the venue. The previous one is kept in the backups (Files > Backups) whenever you save a new one.

The wizard has five steps: **Stage**, **Tape marks**, **Aim**, **Solve** and **Quick check**. Stage points, room zones and Safe park are set in the 3D window's **Setup › Points & zones** (see [3D view](3d-view.md)); after **Save** the wizard shows a **Next** line with **Open Points & zones in 3D**.

Already set heads with [Set up head](axis-set.md) (Axis set) or Beam match? You don't need the tape marks: the page opens on **Solve**, and the first four steps show a **Points & zones in 3D** button.

## Before you start

- Stop the show and the Autopilot. Calibration is off under gig lock.
- Turn **MASTER** on: the wizard lights the head you're aiming (white, gobo open) and MASTER still owns on and off (rule 1). Nothing else is lit, and haze is never touched (rule 5).
- You need a tape measure and some gaffer tape.

## The stage and where things are measured from

Everything is measured in metres from the **front edge of the stage at its centre, at floor level**:

- **Across**: to the right as the audience sees it is positive, to the left negative.
- **Back**: towards the drums (upstage).
- **Up**: height above the stage floor (0 for a mark on the floor).

Open **Heads › Other calibration methods** (folded; v24) and press **Calibrate heads**, then type the stage's width and depth. This is the one stage size, the same as Layout and 3D **Setup › Stage** (the size shows as "8 × 3 m" and the picture redraws as you type); changing it never moves a light.

## Tape marks

You need at least 4 marks. **Use the standard square** puts them 2 m apart, with the front pair 1 m back from the front edge:

| Mark | Across | Back |
|---|---|---|
| M1 | -1 m (front left) | 1 m |
| M2 | 1 m (front right) | 1 m |
| M3 | 1 m (back right) | 3 m |
| M4 | -1 m (back left) | 3 m |

Tick **Add a fifth mark** for M5 at the back centre (3.5 m back). With 5 or more marks the app can tell you which mark was aimed badly.

Or type your own marks. A mark can be off the floor (on a riser or the back wall): give its height under **Up**. The drawing moves as you type; two marks with the same name are flagged and Save waits until they're different.

**Wall and ceiling marks** (v10): floor-standing heads often can't reach floor marks near them. Each head needs at least 3 marks it can reach, not in a straight line and spread wide, so add a few off the floor:

- **Above mark**: pick a mark (e.g. M1) and a height: a new mark `M1-up` straight above it (a plumb line or laser up from the tape).
- **On back wall**: across (x) and height; it sits on the back wall at the stage depth (change it if the wall isn't there). Named W1, W2 …

They're drawn with their own symbol and height on the top view, and a small side view shows the heights. A good set: the standard square plus 2-3 back-wall marks at about head height.

### Measuring the heads' real ranges

The app normally takes each head's pan and tilt range from its fixture type (the BeamZ MHL36 uses 540° and 270° unless the type says otherwise). To measure the real ranges too, use **6 or more marks spread at least 4 m across, with one at least 1 m up** (for example the four stage corners, the front centre and a mark 2.5 m up the back wall). The wizard says when your marks are spread wide enough. With the standard square the ranges can't be measured reliably, so they're left as the type says.

## Aiming

The grid shows each head against each mark (✓ = aimed). Tap a square to aim that head at that mark: every head already aimed at that mark goes there too, lit, so all the aimed beams land on the mark together and a bad aim stands out. The head you tapped is the one the pad moves (to its saved aim if it has one, else where it was); re-aim it to overwrite. Heads not aimed at the mark, or that skipped it (the square says *skipped*; tap to aim anyway), stay dark.

- Drag the pad until the spot sits on the tape. **Fine** makes a drag move a tenth as far.
- Arrow keys nudge it; **Shift** with an arrow key is the smallest step.
- **Aim here** stores the head's position and moves on to the next mark.
- **Skip this mark** if a head can't reach a mark (its limits, or something in the way). Each head needs at least 3 marks; 4 or more lets the app check the result.

Heads with fine (16-bit) pan / tilt channels give the best result; the wizard warns when a head has none.

## Solve, check and save

**Solve** shows each head's mount, where it is (on the picture of the stage), and its **error**: how far, in centimetres, the beams would miss the marks. Under 5 cm is good; over 10 cm, look for a mis-aimed or mis-measured mark.

- A mark shown in red with **re-aim** doesn't fit with the others: tap it to aim at it again.
- **Check** sends every calibrated head to one mark: the beams should land on the same spot.
- **Save** keeps it. You can close the wizard part-way: the marks and aims are kept, and it carries on where you left off.

## Stage points

A stage point is a spot on the stage in metres, saved once for every head: each calibrated head works out how to hit it. Use them like any head point (scenes, Move FX, Position, Point tour). If you move a head and re-calibrate, its stage points follow; heads that aren't calibrated keep the pan / tilt you stored for them.

Stage points are listed and edited in 3D **Setup › Points & zones** (v26.1; the wizard's Stage points step went):

- **Convert** turns a point you aimed head by head into a stage point: where the calibrated heads' beams meet. It shows how far apart they were; a few cm is fine, more means one head was aimed at a different spot.
- **New stage point from a head's beam**: pick a calibrated head, aim its spot with the pad, type a name and the **height** of the spot (0 for the floor, about 1.6 for a singer's face), then **Save here**.

On the Heads page, a head that aims from a stage point shows that point's crosshair in green. Tap it to send the head there; it can't be dragged (move the stage point, or re-calibrate the head).

A spot a head can't reach inside its limits holds it at the nearest it can; checking the show files (Files page) warns about it.

A point keeps its place unless you give it a new one: saving a point's name, tags or angles (or Claude's `save_point` without `x` / `y` / `z`) never moves it, and old word places (centre, middle, low) are only used for a point that has no place yet. When points end up sharing one place, Points & zones shows **Restore places from backup <id>**: it puts back each point that moved onto the spot (the one that was there first keeps it), from the newest backup where they were apart. Only their places change, and it's backed up first. Claude: `list_points` gives `restore_places`, `restore_point_places` puts them back.

## Effects in stage space

Once heads are calibrated, the Move FX draw in metres on the stage instead of in pan / tilt: a hung head and one on a stand draw the same circle on the same spot, "left" is stage left on every head, Sky scan always goes up into the ceiling and Tilt nod always dips down. Set it per effect in its FX settings (hold the tile):

- **Space**: **auto** (the default: stage on calibrated heads, pan / tilt on the others), **head** (pan / tilt, as before calibration) or **stage**.
- **Plane**: where shapes are drawn: the **floor**, the **back wall**, or a level **height** up.
- **Height** and **size** in metres; **centre point**: a stage point the shape goes round (default: the middle of the stage).
- **Floor speed** (m/s): circles, figure 8s and shapes move along at that speed on the plane, so near and far heads move their spots at the same speed (0 = by the period as before).

**Follow** moves the heads together along a path through the stage points (or the ones you pick), a leg every few beats. Claude can also give it a live target (`follow`), e.g. the singer's spot, and send it back to the path.

Moves that use points (Centre / kit, Random positions when given points, Fly-out, Converge, Beat stabs, Position, Point tour) use stage points directly when the points have them. Head limits and exclusion zones still hold every head at output.

## Room zones

Room zones are boxes in the room that no head's beam may pass through: the audience at eye height, a mirror, the bar, a doorway. They're part of the always-on safety rules (rule 8), like the head limits, so every scene, effect, Override button and Claude obeys them.

Draw them in 3D **Setup › Points & zones** (v26.1; the wizard's Room zones step went):

- **+ Draw zone**: drag a rectangle on the floor, drag the handle on its top for the height, then Enter (or **Save zone**) and name it. **⋯ › Draw a circle** for a round one.
- Select a zone in the list to change its From / To (metres) or delete it.
- **Colour off**: the head isn't steered round this box; it goes dark while its beam crosses it.

A head heading into a zone goes round it (never faster than the zone speed, and always the same way round, so it doesn't flip across), and while what it's aiming at is inside a zone it waits at the edge it came from. The zones are drawn on the stage picture.

Room zones guard **calibrated heads only**: checking the show files warns about a moving head that isn't calibrated. Head limits and the exclusion zones drawn on each head's pad still apply to every head.

## Safe park

Tick **Safe park** (3D **Setup › Points & zones**) and, on **BLACKOUT**, each calibrated head points at the floor half a metre in front of itself (or the nearest spot it can reach), never through a room zone. When blackout ends it goes back to what it was doing. It's off unless you turn it on.

## Seeing it

- **Layout** and **Live**: the stage in metres over the lights, with the heads, their beams to the floor, stage points (drag them on Layout) and room zones (drag them by the edge on Layout). See [Layout: the stage in metres](layout.md#the-stage-in-metres-v9).
- **Heads**: a small top / side view per calibrated head, and a hung head's pad turned the right way up.
- **Follow** by dragging on the floor in the 3D window (tick **Follow** in its toolbar), or from a CC (`follow_x` / `follow_y`, see [MIDI and OSC](midi-osc.md)).

## Readout and Clear all (v22)

The aim pad has the pan / tilt **readout** beside it (DMX coarse / fine and degrees as sent, editable; see [Axis set › The readout](axis-set.md#the-readout)).

**Clear all calibration** (top of the wizard) drops every head's pose and the marks and aims; tick **Also clear positions and mounts** to clear the 3D places too. The confirm lists what's affected, including room zones that stop protecting the heads. Stands, stage points, room zones and limits are kept. **Undo** puts it back.

## Mount without calibration

For a head that isn't calibrated, the **Solve** step has a **Mount** setting (Floor, Hung, Side-mounted left or right). It's kept in the rig. A calibrated head's mount comes from the calibration instead.

## Quick re-cal in a new room

Same rig on the same stands or truss, in a new room: use **Quick re-cal**. Put down at least 2 of the same marks, aim each head at 2 of them, **Solve**, then **Save**. The app works out how far the rig has moved and turned, and keeps how the heads sit relative to each other. A quick re-cal needs a full calibration first.

## With Claude

Claude can run the same steps (`calibration_status`, `calibration_start`, `calibration_aim`, `calibration_solve`, `calibration_save`, `calibration_quick`), with the app running and the show stopped. Someone still has to look at where the spot lands.

## Back and Skip (v12)

Every step of **Calibrate heads** has **Back** and **Skip this step** under it (the step tabs still jump anywhere). In the focus walk on the Heads page, **Back** returns to the previous head.
