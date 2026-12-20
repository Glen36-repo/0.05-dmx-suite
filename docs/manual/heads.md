# Moving heads and head points

Each head needs different pan/tilt values to hit the same spot, so aim points are stored **per head**, as named **head points** in the rig file. Scenes, busk buttons and the auto show use the point's name, so re-aiming a point updates everything that uses it. Rooms differ, so points belong to a rig config.

## The Heads page (v26)

The Heads page is for live control; a head's mount, facing and place are set in the 3D window (**Set up in 3D**). The line at the top says when the Autopilot or a show is driving the heads.

- **Head cards** sit in a grid (two across on a laptop, one on a phone). Each card's header has the head's name, its live angles, its mount and set-up status (e.g. "Upright · Approximate", read-only), and a **state chip**: **Show** (green, following the show), **Held by you** (amber, with **Release** beside it) or **Limited** (a limit or zone is holding it back).
- **⋯** holds **Clear calibration…** (the v22 confirm listing what's affected, then **Undo**) and **Calibrate…** (opens Set up head in the 3D window for that head). Clear no longer sits next to Release.
- The **pad** is drawn in room directions: up is up, the audience is at the bottom and, on a head with a pose, the sides are marked **stage L** / **stage R**. Grey is outside the pan extent; the dot is the head; crosshairs are your points.
- **Beam is near** names the stage point closest to the beam (heads with a pose, points placed in metres).
- **Go to** buttons send the head to each point it has.
- Under the extent sliders the **values** are a labelled table: **Coarse 0–255**, **Fine** and **Angle**. On a head with a pose the angle reads from the front (pan: 0° = straight at the audience, + towards stage left; tilt: degrees below level); otherwise from centre. The extent labels give degrees of the full range ("257–469° of 540°"), and tilt says **no audience limit set** when the head has no tilt limit and the rig has no room zone.
- The toolbar works on every head: **All to** \<point\> + **Go**, **Fan** (spread across the middle of each head's pan extent, left to right on the layout), **Converge** (heads set up in 3D aim at centre stage, 1 m up; others go where the first head points), **Mirror pairs** (in layout order, the second head of each pair mirrors the first's pan), **Fine**, **Release all** and **Zones**.

## Aiming

On the **Heads** page, drag on a head's pad to hold it at a spot. **Fine** makes a drag move the head a tenth as far, for small adjustments. Where a head type has its pan/tilt range set, the pad shows degrees. **Release** hands the head back to the show.

**Held heads let go (H, 20/12/2026).** A held head keeps its spot over the show and the Autopilot. With the Autopilot running, **Test** on a point (or Claude's `test_point` / `aim`) holds only the heads it sends; the rest keep following the Autopilot. A hold lets go by itself:

- after **Held heads let go after** seconds with no new aim (Autopilot › Settings, default 60, 0 = never), but never while a head is being set up (calibration, Set up head, beam match)
- when the Autopilot starts, and on **Next look**
- when you tap its **Held** badge (Live page under the stage view, and the 3D window's status bar), or **Release all**

Claude: `release_positions` (some heads, or all); `now_playing` and `autopilot_status` list `held_heads` with how long each has been held and when it lets go. Gig lock and a running show still refuse Test and aim; releasing works under gig lock.

Beside each pad (v22) the **readout** shows the head's pan and tilt as actually sent: DMX coarse / fine and degrees from centre, with **limited** in amber when a limit or zone is holding it back. Type a value and press Enter, use − / +, or the mouse wheel over a number (Shift = the fine byte). **Other heads** lists the other moving heads live, with **Copy from**. The Heads page readout works under gig lock, like the pad.

**Clear calibration** (under **⋯** on the card since v26; v22) drops that head's calibration (any kind) so it goes back to head angles. The confirm lists what changes, including any room zones that stop protecting it; **Undo** puts it back. See [Axis set › Clear](axis-set.md#clear).

The pads fill their card (v26: 220 px high): full width on a phone, two across on a wide screen. On each pad, from the bottom up: the area outside the head's limits (shaded), exclusion zones (red hatch), your saved points (crosshairs) and the head itself (the dot).

## Head limits (v8)

Under each pad are two sliders, **Pan** and **Tilt**, each with two arrows: the lowest and highest the head may go, in % and degrees. The head can never go outside them (rule 8): not from a scene, the Autopilot, a test or Claude. A drag on the pad stops at them.

- **Drag or click an arrow** and the head goes straight to that limit (the other axis stays where it is), so you can see exactly where the edge lands in the room and fine-tune it.
- **Arrow keys** move the selected arrow 1 % (**Shift**: 0.1 %).
- Saved to the rig file as soon as you let go (`head_limits`, the same data as before). The Fixtures page no longer has number fields for them: the Heads page is the one place.
- Claude: `set_head_limits {fixture, pan: [lo, hi], tilt: [lo, hi]}`.

## Points on the pad (v8)

Every saved point is a labelled **crosshair** on the pad of each head it covers. Red means it's outside the head's limits or inside a zone (the head would be held at the edge there).

- **Tap a crosshair**: the head goes there (handy for checking at load-in).
- **Drag it** (or select it and use the **arrow keys**; **Shift** = finer): the head follows so you see where it lands; let go and the point is saved for that head. The toast has **Undo**.
- A point stored **for every head** (`*`) shows on every pad; moving it asks whether to move it for all heads or give this head its own.
- Under **gig lock** you can look but not change limits or points; tapping a crosshair still moves the head unless a show or the Autopilot is running.
- While drawing **Zones** the crosshairs step out of the way.

## Storing a point

Hold the heads where you want them, type a name (e.g. `singer`), a description ("lead singer mic, centre front, head height"), tags (`band, safe`) and, if you like, a rough place on stage (across, depth, height). **Store to point** saves the held heads into it; heads you didn't hold keep what the point had.

A point doesn't need every head. A scene that asks for a point a head doesn't have leaves that head where it is, and the show check says so.

If limits change later, points outside them are listed in yellow and their crosshairs turn red; they're held at the limit until you re-aim them.

## Focus mode and the re-focus walk

**Focus** on a point lights up one head at a time: aim it, **Store and next**, and so on. **Re-focus walk** does that for every point, head by head: quick to do at load-in.

## In the rig file

```yaml
positions:
  drum_kit:
    description: Drum kit, centre back, cymbal height
    tags: [band, safe]
    stage: {x: centre, y: back, z: mid}
    heads:
      mh_a: {pan: 0.42, tilt: 0.30}
      mh_b: {pan: 0.58, tilt: 0.30}
  ceiling:
    heads:
      "*": {pan: 0.5, tilt: 0.95}       # v8: every head without its own entry
head_limits:
  mh_a: {pan: [10, 90], tilt: [0, 75]}  # %, set with the sliders on the Heads page
```

pan and tilt are 0-1 of the head's range, sent at 16-bit on heads with fine channels. Tags let the auto show (from v3.3) pick only some points, e.g. `band` and `safe`. Claude reads the descriptions and tags to know where to aim.

## Exclusion zones

Areas a head must never point into: a mirror, a glass wall, the front row's eyes. They're part of the safety rules (rule 8, with the head limits), so no scene, show, Autopilot look, test pattern or Claude can get round them. Zones are kept in the rig file, so each venue's rig has its own.

The zone editor (v10):

1. Tap **Zones** above the pads. **Select** is the tool to start with: tap a zone (red hatch) to select it; a tap on empty pad only deselects, so a missed handle never makes a new zone.
2. **Add rectangle** or **Add circle**, then drag on a head's pad to draw one (pan left to right, tilt bottom to top, as for aiming). A tap makes a standard-size zone. The tool goes back to Select.
3. Drag a zone to move it. A rectangle has handles on all four corners and edges; a circle has its middle (move) and one radius handle. Handles are big enough for a finger whatever the zone's size, and the cursor shows what a drag will do.
4. Or type exact values beside the pad: pan / tilt from and to (a circle's centre and radius), in % and in degrees where the head's range is known. The drawing and the numbers follow each other.
5. **Rectangle / Circle** switches the shape, keeping its size. Arrow keys move the selected zone, **Shift** + arrows resize it, **Delete** removes it (Undo on the message).
6. Every change **saves itself** (with a backup); **Undo** / **Redo** step back through your edits and the editor shows *Saved*. There's no Save button.
7. The **zone list** beside each pad: name, **Black** (colour off inside), who it's for (**this head**, **all heads of its type**, **all heads**), **Copy to…** other heads, delete.

While you edit, the head's live dot stays on the pad and goes hollow (dark) when it's inside a black zone, as it would in the show. Under gig lock the editor is read-only. Room zones (in metres) are drawn in the 3D window's **Setup › Points & zones** (v26.1).

What happens at output:

- A move into a zone stops at its edge **on the side the head came from**, and stays on that side while the target is inside, even when the target crosses the zone's middle (no snapping across).
- A sweep that goes through a zone slides round its edge instead, and catches up once the way is clear. While it does, the head never moves faster than the zone speed (rig `zone_speed`, % of the range a second, default 100), and the line between two frames never cuts into the zone.
- **Colour off inside** zones don't stop the head: it goes where it's told, dark, while the target is inside.
- A pad shows **held at <zone>** (and an amber outline) while its head is held at an edge.
- Head points and scene positions inside a zone are flagged, like ones outside the head limits.

```yaml
zone_speed: 100           # % of the range a second while going round a zone
head_zones:
  mh_a:
    - {name: Mirror, shape: rect, pan: [40, 55], tilt: [10, 30]}
    - {name: Front row, shape: ellipse, centre: [50, 80], radius: [20, 8], black: true}
```

A zone with `scope: type` or `scope: all` is kept on every head it covers (a head added later gets it too).

Claude: `list_head_zones`, `save_head_zone` (scope `head`, `type` or `all`), `delete_head_zone`.

## Calibrating heads

**Set up heads in 3D** (above the pads, v24) is the main way to tell the app where each head is and how it's mounted: it opens the 3D window on Setup › Moving heads, where **Full wizard** and **Match beam** open inside the head's card (v26.1), no tape marks. See [Set up a moving head](axis-set.md). **Other calibration methods** (folded underneath) holds **Calibrate heads**, the five-step tape-mark wizard (v26.1): see [Calibrating moving heads](calibration.md). A head that aims from a **stage point** shows that point's crosshair in green: tap it to send the head there; it doesn't drag (see [Stage points](calibration.md#stage-points)). Two heads mounted as mirror images show their crosshairs mirrored too: a stage point's aim takes the low-tilt way round whenever the head's limits allow it (v26.1).

## The pad and how a head is mounted (v9)

A **hung** head (from its calibration, or the manual Mount setting in the calibration wizard) has its pad turned upside down, so dragging towards the top of the pad moves it the way an upright head's would. Its crosshairs, limits and zones turn with it. Heads with no mount set look as before.

Each calibrated head also has a small **top and side view** next to its name: where it is on the stage and where its beam lands, live.
