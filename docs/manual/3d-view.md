# 3D view

v13. A real-time 3D picture of the rig in the room: every light where it really is, lenses lit in the colour actually leaving the output, moving-head beams through haze landing where they land. Build and check looks without the rig set up, check aim and room zones by eye, or put it on a second screen or projector.

The 3D view is a **viewer**. It never changes a frame and never sends DMX; it works under gig lock (you can move the camera, nothing else).

## Opening it

- The **3D** button in the top bar, the **3D view** entry in the menu, **Ctrl+3**, or a pedal mapped to the MIDI action `open_3d`.
- Desktop app: it opens as its own window (title "0.05 DMX Suite — 3D") with its own taskbar entry. Drag it to the second screen, make it full screen (**F11**, or **Full screen**; **Esc** leaves). Next time it opens where it was; if that screen isn't there any more it opens on the main screen. **More › Always on top** keeps it above other windows; **More › Reopen with the app** opens it every time the app starts.
- In a browser: one named pop-up window (pressing the button again brings it to the front, never a second copy). Allow pop-ups for the page if the browser asks.
- On a phone or tablet: a full-screen tab at Low quality.
- **More › New 3D window** opens another one (for example Audience on one screen, Top on another); each keeps its own camera.
- Closing the 3D window stops its feed; closing the app closes it. If its graphics stop it says **3D stopped — Reload**; the lights and the main window carry on. A computer without WebGL gets a link to the 2D stage view instead.

## What you see

- **Room**: the stage floor, the audience floor, the back wall (and side walls / ceiling if set). Dark surfaces so light pools read.
- **Lights** true to size and place: moving heads (the yoke turns with pan, the head with tilt), pixel bars (one glowing segment per pixel), wash and par cans, the kick drum (front head lit; put a `kick_logo.png` in the show folder for the band's logo), the haze machine (a box, no light).
- **Light**: every lens glows in its output colour through the same display chain as the Live page (display gain too) - black means dark, so rule 4 is visible. Soft beams from heads, washes and pars, as visible as the haze; **pools** where beams meet the floor, back wall, ceiling or a prop; washes and bars tint the floor in front of them.
- **Status strip** along the bottom: MASTER, DRUM, BLACKOUT, grand master, haze, what's playing, frames a second and the feed's age - so a dark picture explains itself ("MASTER off").
- A **Simulator — no DMX output** banner when the app has no real outputs, so it's never mistaken for live.

Honest limits: no gobos, prisms or colour-wheel optics yet (a colour wheel shows as flat colour), no shadows between lights, and brightness is relative, not photometric.

## Set up a moving head (v22.2)

A moving head's card on Setup › **Moving heads** has its badge, **Full wizard** (Set up head), **Match beam**, and **Clear calibration** / **Save as stand** once it's set; Pose, Face and Tilt aren't shown for heads. v26.1: the wizard and Match beam open inside the head's card (until Done / Cancel), never over the 3D view. Set up head has four steps: Place (a stand, or x / y / height), Mount, Point (three axis touches; the gizmo shows X red toward stage left, Y green, Z blue, down for a hung head) and Check (**Point at front centre**, then Save). See [Set up a moving head](axis-set.md).

**Points & zones** (toolbar) opens Setup on its Points & zones tab (v26.1; `/3d?setup=pz` does the same): add, test and delete stage points, draw room zones, and aim the ticked heads by clicking (**Aim by clicking**, folded at the bottom). Read-only under gig lock. See [Set up a moving head › Next](axis-set.md#next-stage-points-and-room-zones).

## Camera and display

- Drag to orbit, right-drag (or Shift-drag, or two fingers) to pan, wheel or pinch to zoom; double-click a light or point to centre on it. The camera never goes under the floor.
- Presets **1–6**: Audience (eye height, 6 m in front), Front, Top (as the Layout page), Side, Drummer (from the kit looking out), Free (your last view). **Save view** keeps the current view by name for this rig.
- **Overlays**: **Names** (key N: every light's name; off for a clean picture on a second screen or projector — the hover tip still shows the name, and a light that isn't confirmed or is approximate keeps its amber / blue outline), centrelines, calibration marks, stage points, room zones (the audience box edged red), head limits (a fan per head), 1 m grid, axes. Full screen doesn't change them.
- **Quality**: Low (lenses and pools, 20 fps), Medium (beams too, 30 fps), High (full resolution, 60 fps, a real light per head so props light up), Auto (drops a level when drawing gets slow, climbs back when it's clear).
- **Haze**: Auto follows the real haze machine (the picture only - it never runs the machine, rule 5); Fixed sets it with the slider (for example to check beams without running haze).
- **Head travel**: Real travel moves the heads as fast as the real ones (the type's travel time, slower with the pan / tilt speed channel), so "moving while lit" shows; Instant jumps straight there.
- **More › Reduce flashing** shows strobe as a steady 50 % (on by default on phones); **Slow auto-orbit** for a display screen; **Feed rate** 10 / 20 / 40 a second.
- **Screenshot** saves a PNG of the view as shown (with a rig / look caption if **More › Caption** is ticked).

## Where the lights are (Setup)

The 2D layout stays exactly as it is (spatial effects use it). Each light also has a real place in the room, in metres from the front-centre of the stage at floor level: x left (−) to right (+) as the audience sees it, y from the stage front upstage, z up.

The first time, places are **seeded**: left / right from the 2D layout through the centrelines, and the depth and height by kind (heads upstage at 1.8 m, bars standing mid-stage, washes downstage on the floor, the kick centre upstage). Seeded lights have an amber outline and are counted as **not confirmed** until you check them.

**Setup** (toolbar) opens a panel with four tabs (v26.1): **Stage**, **Lights**, **Moving heads** and **Points & zones**. Every edit saves straight away (backed up like every rig save); **Ctrl+Z / Ctrl+Y** (or the main window's Undo / Redo) undo and redo it. Under gig lock the panel still opens, read-only: the tabs show everything, nothing can be changed.

The **Stage** tab has three blocks: **Stage** (width and depth, separate values, the same size as the stage plan on the Layout page: change either, both follow; resizing never moves a light, on or off the stage), **Room** (ceiling, room width - its own value, at least the stage width - and walls) and **Props and points** (add a prop, **Stage points** opens the Points & zones tab, **Centrelines** shows them). The floor runs from the stage front (y = 0) to the depth.

The **Lights** tab (every light that isn't a moving head):

- Pick a light from the list, or click it in the 3D view (Ctrl / Shift adds more; a moving head opens its card on Moving heads instead), to set **x / y / height, pose** (on the floor, on a stand, bar standing, bar lying flat, hung, upright, kick drum), **face** (degrees, 0 = toward the audience, + = turned to stage right) and **tilt**. Drag a selected light on the floor (it lands on a 5 cm grid; hold Shift for free), PageUp / PageDown for height, arrow keys nudge.
- Helpers: **Row** (spread the selection evenly between two x values), **Mirror** (copies to the partner light across the centreline: _l / _r, _a / _b, 1 / 4, 2 / 3), **Copy height**, **All bars standing**, **Flip selected**.
- **Upside down** (a standing bar) / **Reversed** (a bar lying flat or hung): tick it when the real bar is the other way up or round, so pixel 1 is at the other end. In Setup a white dot marks pixel 1 on every bar, to check against the real one. This changes the 3D picture only. If the real bar's effects run the wrong way too (a chase going down instead of up), that's **Reverse** on the Layout page, which the effects use; the two are separate, so ticking both never cancels out.
- **Confirm all** (clears the not-confirmed flags) and **Tape list**: a printable load-in list (light, x from centre, y from the stage front, height).

**Props** (boxes, a person, drum kit, amp, mic stand..., on the Stage tab) catch light pools, so "aimed at the drum kit" is visible.

A calibrated moving head takes its place from the calibration. v14: its place can still be edited here, which marks it **approximate** until it's matched again. An uncalibrated head is badged **approximate**: its beam direction is a guess until it's set up (Set up head, or Heads › Other calibration methods › Calibrate heads) or matched.

**Moving heads (v14)**: the head's card has its **Mount** (Upright, Hung, Side left / right) and badge (**Matched**, **Calibrated** or **Approximate**). **Facing** is the way the front of the base points, shown by the amber arrow and blue display face on the model. **Match beam** / **Re-match** sets its direction from two marks: see [Beam match](beam-match.md).

**Moving heads tab (v26)**: a card per moving head: badge (**Not set** until the mount is chosen, then **Approximate**, **Matched** or **Calibrated**), **Mounted** (Upright / Hung / Side picture buttons; Side then left / right), the **Facing** dial (audience at the bottom, the arrow is the front of the base) with a degrees box and −45 / +45, and X / Y / Height (labels above the boxes). Everything saves as you change it. Changing the mount or facing of a matched / calibrated head asks first: its match is cleared and it becomes Approximate. **Match beam (2 marks)** and **Full wizard** are there when you want them and open inside the card; nothing on the card needs them. A head set by the wizard has **Save as stand**; a calibrated head has **Clear calibration**. **Mirror mh_a → mh_b** copies a head's place to its partner, mirrored.

**Points & zones tab (v26, laid out as P1 in v26.1)**: stage points are **show-wide** (every rig uses them) and in metres. The **Points** header stays at the top while the list scrolls: **+ Add** then click the floor; **Starter set** adds Front L / C / R, Kit (Callen), Jamie, Chris, Stew, Glen, Audience L / R and Ceiling from the stage size (drag the markers to where everyone really stands). Pick a point in the list or click its marker for its card: X / Y / Height, its note (a migrated point keeps its old Daslight description here), **Test: all heads here** (each head goes to it, held until you Release on the Heads page), **Fine-tune** (nudge one head's aim; saved with the point) and **⋯ › Delete**. While a point is selected, a dashed **preview beam** runs from each head that aims by itself to the point, in the head's colour; it's red and stops short when the head can't reach the point inside its limits (the card says which). The beams follow the marker while you drag it; the real heads don't move until Test. Point labels are half the size of light names and move out of their way; where labels would overlap, one hides behind a "+n". A head with a pose (calibrated, matched, or approximate once its mount is set) works out its own aim; a head with no mount yet uses the point's saved angles. **Zones** have a type: **Keep out** (beams go round it), **Black** (the head's colour is off while its beam crosses it) or **Allowed** (beams stay inside), shown as "Keep out · 1.0–2.0 m high". **+ Draw zone**: drag a rectangle on the floor, then drag the handle on its top face up or down for the height (0.1 m steps; it starts at 0–2.2 m), or type From / To; **Enter** (or **Save zone**) asks for a name. **⋯ › Draw a circle** drags from the centre to the edge. Pick a zone for its From / To and Delete. A new show gets an **Audience** keep-out zone (in front of the stage, 1.0–2.0 m high) and **Safe park on blackout**. When a show is opened the first time with this version, each rig's points and zones move into the show-wide list (backed up): the Daslight edge points (pan in / out extent, front edge, straight down) become head limits instead, and the tab shows the **Migration report**. A rig point with no place (no metres and no stage words) stays unplaced: its saved angles still aim the heads, and its card says it has no place until you set one. Each point's card warns when it sits at exactly the same place as other points, or when an older version gave it a made-up place (centre stage, floor) during that move: set its real place (#100).

Fixture types can carry their real size, beam angle, lens and travel time (Fixtures › Types, or `size_m`, `beam_deg`, `lens`, `move_speed` in fixtures.yaml); until they do, kind defaults are used.

## Using it

- **Select**: click a light; the Layout page's selection follows, and the other way round. Hover for its id, type, address, colour and pan / tilt.
- **Aim** (v24: in **Points & zones**, was its own toolbar button; calibrated heads, show stopped, not under gig lock): press **Aim**, tick the heads to aim (none are ticked to start, so a click aims nothing until you tick some; heads selected in Setup are ticked for you; **All** / **None**; the ticks are kept until the window closes), then click the floor, a wall or a prop - only the ticked heads point there. Shift-click saves the spot as a stage point.
- **Follow**: with the Follow Move FX running, tick **Follow** and drag the target on the floor.
- **Stage points** can be dragged on the floor (calibrated heads follow). Room zones (boxes and circles) are drawn here; add and delete them with **Points & zones**, and edit them in the calibration wizard / zone editor.
- A beam drawn **red** with a warning crosses a room zone: rule 8 should never let that happen - report it.

## Claude

`get_view3d`, `set_place3d`, `save_prop` / `delete_prop`, `set_room`, `open_3d` (desktop app), `snapshot_3d` (a picture of the current look from an open 3D window), and `save_fixture_type` with the new type keys. The writes are refused under gig lock; reading, `open_3d` and `snapshot_3d` aren't.
