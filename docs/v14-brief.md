# 0.05 DMX Suite — v14 brief: beam match, head trim sliders, fixes (30/11/2026)

Repo: Glen36-repo/0.05-dmx-suite. Save as `docs/v14-brief.md`. Builds on v13 (3D view, merged and working). Plan before writing code (`docs/v14-plan.md`). Rules unchanged.

Five items:
1. Two-mark beam match — set a moving head's orientation from the 3D window (new)
2. Autopilot head trim — Width and Throw sliders per head (new)
3. 3D: fixture names can be turned off (fix)
4. Palette panel wraps down instead of scrolling sideways (fix)
5. 3D: invert a bar that's mounted upside down (new, small)

---

## 1. Two-mark beam match (3D window → Setup → moving head)

Goal: at load-in, get a head's beam direction right in under a minute per head, without the full calibration wizard. Position comes from Setup (x / y / z, already there); this solves orientation.

### 1a. Mount direction — asked first, shown clearly
The solver can't tell a hung head from an upright one from two marks alone, so mount is set by the user before matching and is always visible.

- **Mount** picker at the top of the head's Setup panel, big picture buttons (not a dropdown):
  - **Upright** — base down (floor, case, stand)
  - **Hung** — base up (under truss)
  - **Side** — base on a vertical face; extra field: which way the base faces (deg)
- **Front of base**: which way the fixture's display / front panel faces — rotate ring on the model plus a typed Facing (°) field, 0 = toward the audience. A coarse value is enough; the match refines it.
- The 3D model shows it: base drawn at the mount, a clear **front arrow** on the base and a small "display" face, so the picture can be checked against the real light by eye.
- Mount is written to the rig `mount:` for that head (the same value calibration uses — one source, plan to confirm the field). Changing mount after a match clears the match (with a warning).
- A head with no mount confirmed can't start a match: "Set how this light is mounted first".

### 1b. The match
1. Pick the head → **Match beam**. Head lights at a safe level (white, narrow), show stopped, not under gig lock.
2. **Mark 1**: jog the real beam onto a spot you can find in the 3D room — on-screen pan / tilt pad, arrow keys (Shift = fine), or MIDI. Then click the same spot in 3D (floor, wall, prop, a stage point or a calibration mark; snaps to points / marks / centrelines). x / y / z of the click can be typed instead.
3. **Mark 2**: same again, at least ~1.5 m from mark 1 and not in line with the head (refused with the reason if too close).
4. **Solve**: from position + mount + two (pan, tilt → x, y, z) pairs, solve facing (yaw), tilt zero, pan invert and tilt invert. Pan / tilt ranges come from the fixture type.
5. **Check**: the virtual beam is drawn on both marks with the miss distance shown per mark. Under 15 cm = good (green). Over = amber with **Add a third mark** (least-squares over three, also corrects a slightly wrong position) or **Redo**.
6. **Test**: click anywhere in the room → the real head goes there. Then **Save**.

- Suggested marks offered as buttons: stage front centre, kit / kick, any saved stage point.
- **Copy to pair**: after matching `mh_a`, offer "mirror to `mh_b`" as a starting guess (same mount, mirrored facing) — still needs its own two marks to save as matched.
- Result is stored in the same `calibration: heads:` pose the wizard writes (`pos, rot, tilt_zero, pan_range, tilt_range`) with `source: match` and the residual, so everything downstream (aim, zones, Follow, 3D beams) just works. Badge on the head: **Matched** (vs **Calibrated** / **Approximate**).
- v13 change: a calibrated or matched head's pose is no longer read-only in the 3D window — the Setup panel shows it with **Re-match**. Position edits after a match mark it **approximate** until re-matched.
- The full wizard stays for when accuracy matters more than time; `calibration_quick` — plan to say whether the match replaces it or shares its solver.
- Rules: head limits and room zones apply during jogging and the test click (rule 8); backup on save; refused under gig lock.

### MCP
- `match_start {head}`, `match_set {head, mark, at: [x, y, z]}` (takes the head's current pan / tilt), `match_solve {head}` → pose + residuals, `match_save {head}`. Plan to check the existing `match_*` tool names first and not collide — rename to `beam_match_*` if they're already used for something else.
- `save_fixture` / `set_place3d` accept `mount` and `facing`.

### Tests
- Solver: 200 random poses × mounts (upright / hung / side) × inverts, two marks with 2 cm noise → recovered beam within 10 cm at 6 m. Marks too close / collinear refused.
- Hung vs upright with the same marks give different poses (mount is honoured, never guessed).
- Third mark reduces the residual when the position is 20 cm out.
- UI: no mount → Match disabled with the reason; mount buttons change the model; front arrow follows Facing; gig lock = no match; zones respected while jogging.
- Saved match survives reload and a `.dms` round trip; changing mount clears it.

---

## 2. Autopilot head trim — Width and Throw

Goal: nudge what Autopilot's Move FX do per room without editing any FX — a small stage needs narrower, a deep room needs more throw to the crowd.

- Two sliders **per moving head**, in the menu that opens when you bring up that light (Live stage view and the 3D window — same menu, same values):
  - **Width**: Narrower ↔ Wider, −100 … +100, 0 = as written. Scales the head's pan movement about its own centre aim.
  - **Throw**: Stage ↔ Crowd, −100 … +100, 0 = as written. Shifts the head's aim toward upstage (−) or out to the audience (+).
- **Link heads** toggle (default on): moving one head's slider moves the other(s) the same; off = each head on its own.
- Double-click a slider = back to 0. Value shown as a number; a small "trimmed" dot on the head while either is non-zero.
- Also listed on the Autopilot settings page (all heads in one table) so they can be seen and reset together.
- Stored per rig in the Autopilot settings (`save_autopilot_settings`): `head_trim: {mh_a: {width: 0, throw: 0}, …, link: true}`.

### How it's applied
- Applies to **Autopilot Move FX output only** — not to manual aim, stage points, Follow, Position or Point tour (those go where they're told). Plan to list each Move FX and confirm which side it falls on.
- Calibrated / matched heads: applied in room space — Width scales the aim point's sideways distance from the head's centre aim (±100 = ×0.5 … ×2), Throw moves the aim point along y (±100 = ±3 m, plan to confirm the figure). Uncalibrated heads: applied to pan span and tilt offset directly, same feel.
- Applied **before** head limits and room zones, so rule 8 always wins: a wide / crowd setting can never push a beam into the audience zone or past a limit — it clamps, and the slider shows "limited by zone" when it's clamping.
- Changes glide in over ~1 s (no jump while lit).
- **Live control**: allowed under gig lock (it's a performance trim, like the Autopilot energy controls) and MIDI-mappable (`trim_width`, `trim_throw`, all heads). Open item 2.
- 3D window shows the result as it happens (it reads the output frame — nothing to add).

### MCP
- `save_autopilot_settings` accepts `head_trim`; `autopilot_status` reports it and whether any head is clamping.

### Tests
- Width +100 / −100 doubles / halves the pan span of Pan sweep about the same centre; Throw ±100 moves the pool centre the set distance on a calibrated head.
- Trim 0 = byte-identical frames to v13.
- With Throw +100 and an audience zone set, no frame puts a beam in the zone (both profiles).
- Manual aim / Follow / stage points unchanged by trim.
- Link on / off; reset; survives restart; under gig lock the sliders work and nothing else unlocks.

---

## 3. 3D: turn off fixture names
- The fixture labels in the 3D window must be switchable: **Names** toggle in the 3D toolbar's overlays (key N), saved per window like the other overlays.
- Off hides every light label (and the "approximate" / "size not set" text tags — badges become outline colour only); hover still shows the id.
- The toggle is the only thing that controls it (full screen doesn't change it).
- v13 listed fixture labels as an overlay toggle; plan to say whether it was missing or just not reachable, and fix that.
- Test: toggle off → no label elements drawn; state comes back after restart; screenshot honours it.

## 4. Palette panel: wrap down, no sideways scroll
Seen on the Autopilot page (30/11): the Palette panel lays its cards out in three rows and scrolls horizontally, cutting names off ("PAR Cong…", "LOW · MID · H…").

- Cards wrap to the panel's width and the panel grows **down** — no horizontal scroll bar at any window width.
- Column count follows the width (min card width so the name and the LOW · MID · HIGH line fit without truncating; long names wrap to two lines rather than cut).
- If the panel gets taller than the page section, the page scrolls as normal (or the panel scrolls vertically) — never sideways.
- Same check on the Move FX and Colour FX grids and on phone width.
- Test (Playwright, 1200 / 1600 / 390 px wide): palette container `scrollWidth <= clientWidth`; every palette card visible without horizontal scrolling; no text ellipsis on card names.

## 5. 3D: invert a bar that's upside down
A bar stood on its other end (or laid the other way round) shows its pixels running the wrong way in the 3D view. Needs a per-bar switch.

- **Upside down** toggle in the bar's Setup panel in the 3D window (pixel lights only; labelled "Upside down" for `standing`, "Reversed" for `flat` / `hung`). Works on a multi-selection — "All bars standing" helper gets a matching "Flip selected".
- Stored per light in the rig: `place3d: bar_2: {…, flip: true}`. Additive, default false.
- Effect in 3D: pixel 1 is drawn at the other end (top for `standing`); the body model turns over with it so the cable / label end is drawn at the right end. Pixel 1 is marked with a small dot in Setup mode so the direction can be checked against the real bar.
- **3D picture only**: it does not change the 2D layout, any effect or the output. If the real bar's effects also run the wrong way, that's the layout `reverse` flag — the panel says so with a link ("Effects running backwards on the real bar? Reverse it in Layout").
- `flip` combines with the layout `reverse` flag (v13: `standing` = pixel 1 at the bottom unless `reverse`) — plan to state the truth table so the two never cancel by accident.
- MCP: `set_place3d` accepts `flip`; `get_view3d` returns it.
- Tests: bar_1 px1 red, flip off → bottom segment red; flip on → top segment red, output frame identical; flip + `reverse` per the truth table; survives reload and `.dms` round trip; refused under gig lock.

---

## Parts (one branch and PR each)
- **A — fixes and small 3D**: items 3, 4 and 5.
- **B — head trim**: item 2 (engine, settings, light menu sliders, Autopilot page table, MIDI, MCP, tests).
- **C — beam match**: item 1 (mount picker and model arrow, jog pad, solver, check / test / save, MCP, tests, manual page `docs/manual/beam-match.md`, `get_guide` section).
- CHANGELOG and SCOPE updated in each.

## Acceptance (on the rig)
- Both MHL36s matched from the 3D window in under 2 minutes total; after saving, click-to-aim lands the real beams within ~20 cm at the kit and at stage front.
- Turning one head upside down on a stand and picking **Hung** → re-match works and the 3D model shows it hung with the front arrow the right way.
- Autopilot running: Width to Narrower pulls both heads' sweeps in; Throw to Crowd pushes them out and stops at the audience zone; back to 0 = as before.
- Names off in 3D → clean picture on the second screen.
- Palette panel shows every palette with no sideways scroll bar.
- One bar stood upside down, **Upside down** ticked → a chase runs the same way in 3D as on the real bar.

## Open items (assumed answer first)
1. Match result is stored as a calibration pose with `source: match` (assumed), not a separate record.
2. Trim sliders work under gig lock and are MIDI-mappable (assumed).
3. Trim applies to Autopilot Move FX only (assumed), not manual aim / Follow / points.
4. Trim ranges: Width ×0.5 … ×2, Throw ±3 m (assumed) — adjust after trying on the rig.
5. Side mount is included (assumed) even though the current rig only uses upright.
6. Sliders are per head with Link on by default (assumed); no separate global slider.
7. Bar flip is 3D picture only (assumed); it doesn't touch the layout `reverse` flag or the output.
