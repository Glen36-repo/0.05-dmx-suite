# 0.05 DMX Suite — v16 brief: MIDI page as device tiles (02/12/2026)

Repo: Glen36-repo/0.05-dmx-suite. Save as `docs/v16-brief.md`. Builds on v15 (A–D merged). Plan before writing code (`docs/v16-plan.md`). Rules unchanged.

Why: the v15 MIDI page has every part Glen wants but isn't friendly to use — long tables where most rows do nothing, names like "PC 0", a Device column repeating the card heading, the Does drop-down cut off, three buttons on every row. Glen chose the tile layout from three options and approved the mock-up `16-midi-tiles.png` (Glen attaches it to the build session; save it as `docs/v16-mockups/16-midi-tiles.png` in the plan commit). Names and counts in it are sample values; the brief wins over the picture. Same data and same actions as v15 — this is the page's layout and how you work it.

Six items:
1. Device tiles replace the per-device tables
2. Tiles light up when their message arrives
3. One side panel edits the selected input
4. Counts on every input, not just unknown ones
5. "Heard, not named yet" list moves to the bottom, with better assigning
6. "Listen for new" on a device

---

## 1. Device tiles
Each device is a card; each input is a tile instead of a table row.

- **Tile**: message (small, top left, e.g. `PC 9`, `note 38`), tonight's count (top right), name (bold), what it does on one or two lines (`Blackout toggle`, `Drum flash, Tempo`, `—` for nothing). Left edge colour as v15's dots: green = known and does something, blue = known and does nothing. The legend stays in the page header.
- **Order and shape** follow the gear:
  - **FCB1010**: two rows of five pedals, the two expression pedals as tall tiles at the right, and a **Bank** switch in the card header (segmented, one per bank that has inputs). Expression (CC) tiles show the live value as a bar.
  - **Drum kit**: a pad grid (cymbals and toms on the top row, hat / snare / kick below — plan to give the order from the kit's roles).
  - **Any other device**: a plain wrapping grid in message order.
  - The layout is picked from the device's profile; plan to say where that is stored (assumed: a `layout:` key on the device profile, `grid` by default) and how a user sets it for their own gear (assumed: a picker in the device's ⋯ menu: Grid / Pedal board 2×5 / Drum kit).
- Card header: device name, channel tag, input count, Bank switch where it applies, **+ Listen for new** (item 6), ⋯ (Rename device, Layout, Save as profile, Add input by hand, Delete device).
- No "spare" folding: every input is a tile; the blue edge is enough.
- Tiles wrap; no sideways scroll at 1200 / 1600 / 390 px. On a phone the side panel (item 3) opens as a sheet.

## 2. Tiles light up on a message
- When a message for an input arrives, its tile lights (green fill and outline) and its count goes up. It fades back over about 300 ms; a held note / pedal stays lit until released where the message type has a release (note off). Note velocity sets how bright the flash is (floor so a soft hit still shows).
- CC / expression tiles move their value bar and pulse the outline instead of flashing the whole tile.
- Rows in the "Heard, not named yet" list (item 5) flash the same way.
- Driven by the existing live feed (plan to name the frame / event used and its rate); a message must show on its tile within 100 ms on the laptop. No cost when the MIDI page isn't showing.
- Works under gig lock (read-only display). Honours the reduced-motion setting (count still updates, no animation).

## 3. Side panel
Click a tile → it is outlined as selected and one panel at the right shows everything about it. Replaces the per-row Learn / ⋯ / ✕ buttons.

- Name (edit in place), Device (drop-down — changing it moves the input), **Does** as chips with **+** (the v15 Does picker, with a search box; click a chip to change or remove it; targets shown, e.g. `Drum flash → bar_2, bar_3`).
- **Tonight**: count and last heard. **All time**: count and first seen (item 4).
- Buttons: **Learn (press it)** (re-learn the message), **Test** (fire what it does once — plan to confirm this exists or drop it), **Move to…**, **Remove**. Drum-kit inputs also get calibration and **+ note** here (they were under ⋯ in v15).
- Gig lock: the panel opens read-only.
- Nothing selected: the panel shows the legend and a one-line hint.

## 4. Counts on every input
- Every input, known or not, keeps: **tonight** count, **last heard**, **all-time** count, **first seen**. Shown on tiles (tonight), in the side panel (all four) and on the unknown rows (tonight + last heard).
- **Tonight** = since the app started or since **Reset counts** (button in the page header, beside "Counts: tonight since 19:02"). Reset zeroes tonight for every input; all-time is untouched. Allowed under gig lock (it changes no show data).
- Plan to say where counts live: v15's Seen list already counts unknown messages (`midi/seen.py`) — extend it rather than add a second counter. Assumed: all-time and first-seen saved with the Seen data, written in batches (not on every hit); tonight in memory only. Counts are not part of undo and don't mark the show as changed.
- CC inputs count messages but the tile shows the count compactly (`1.2k`).
- MCP: `list_inputs` adds `count_tonight`, `count_total`, `last_heard_s`.

## 5. "Heard, not named yet" at the bottom
The list stays, under the device cards (above Monitor), amber outline as now. Empty = one muted line.

- Row: tick box, dot, message, tonight count and last heard, **Name** (pre-filled with a suggestion), **Device** chips, **Add**, **Ignore**.
- **Device is guessed** and shown as the lit chip: from the channel a known device already uses, then the v12.1 group rules. Other devices are chips beside it — one tap to change — plus **+ New device**.
- **Name is suggested**: drum notes from the standard (GM) drum map (note 43 = "Floor tom"), anything else from its type and number on that device ("Pedal 6", "Bank 2 · 5", "CC 4"). Marked "suggested" until typed over.
- **Three ways to assign**:
  1. **Add** on the row (device and name already filled, so usually one tap).
  2. **Tick several → Add ticked to <device>** in the list header.
  3. **Drag** a row onto a device card: it becomes a tile there (a dashed "drop here" tile shows while dragging). Keyboard / touch users have 1 and 2.
- After Add the new tile is selected, so its side panel is open to set what it does.
- **Ignore** and **Clear** as v15. Gig lock: the list keeps filling and counting; Add / drag are disabled.

## 6. Listen for new
- **+ Listen for new** on a device card puts that device into listening (blue outline, LISTENING tag, "hit each new pad once — it's added here as a tile", **Done**).
- While listening, any message that isn't already a known input is added straight to that device as a tile with its suggested name — it never goes to the unknown list. Messages that are already known just light their tile.
- One device listens at a time. Ends on **Done**, on leaving the page, or after 60 s with no new message. Refused under gig lock.
- Last tile added is selected (side panel open).

---

## Kept as is
Groups… dialog, Monitor, device profiles (load / save), Add device, the Drum page's kit, every MIDI action and the Does list, MCP tools (`list_inputs` gains the counts; plan to list any other change). No show file format change expected — plan to confirm (device `layout` and stored counts are the two candidates).

## Removed
The v15 per-device tables on the MIDI page (assumed: removed outright, no "list view" switch — open item 1).

## Build
One part, one branch (`v16-midi-tiles`), one PR. CHANGELOG, SCOPE, `docs/manual/midi-osc.md` and `get_guide` updated. UI text in `i18n/en.json`.

### Tests
- A known note arrives → its tile has the lit class within one feed frame and loses it after the fade; count +1; CC moves the bar.
- Counts: known and unknown inputs both count; Reset zeroes tonight only; all-time survives a restart; a hit doesn't mark the show changed or enter undo.
- Unknown row: device guessed from channel; name suggested (note 43 ch 10 → "Floor tom"); Add → tile on that device, row gone, tile selected; Add ticked moves several; drag does the same; Ignore.
- Listen: new messages become tiles on the listening device and never reach the unknown list; known ones only light; ends on Done / timeout / leaving the page.
- Side panel: rename, change device (Move), Does add / remove, Learn, Remove — each round-trips to `inputs.yaml` / the MIDI map as v15's table did; existing v15 MIDI tests pass with selectors updated; MIDI replay output identical (golden).
- Gig lock: tiles light and count; panel read-only; Add / drag / Listen refused; Reset counts allowed.
- Layouts: FCB1010 profile → 2×5 + two tall expression tiles + Bank switch; kit → pad grid; unknown device → plain grid. Playwright at 1200 / 1600 / 390 px, no sideways scroll.

## Acceptance (on the rig)
- Walk the FCB1010: every pedal lights its tile and its count goes up; the expression pedals move their bars.
- Play the kit: each pad's tile flashes in time, harder hits brighter.
- A pad that isn't set up shows at the bottom with the right device already picked; one tap adds it; picking what it does is in the panel.
- Listen for new on the kit, hit three new pads, Done → three named tiles, nothing left in the unknown list.
- After a set, every tile shows how many times it fired tonight; Reset counts before the next gig.

## Open items (assumed answer first)
1. The v15 tables are removed, not kept behind a List / Tiles switch (assumed).
2. Tonight = since app start or Reset counts (assumed); all-time also kept and shown in the side panel (assumed).
3. Flash brightness follows note velocity (assumed).
4. Device layout is picked per device (Grid / Pedal board 2×5 / Drum kit), with FCB1010 and the band kit set by their profiles (assumed); no free drag-to-arrange of tiles in this version.
5. Names are suggested from the GM drum map and pedal numbers (assumed).
6. Listen times out after 60 s without a new message (assumed).
7. Test button in the side panel: included if a "fire this input's actions once" call already exists; otherwise dropped (assumed).
