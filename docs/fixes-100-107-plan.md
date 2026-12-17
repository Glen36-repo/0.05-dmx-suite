# Fixes #100–#107 plan

Issues found 16–17/12/2026 on the real rig and gig PC, build 0.24.0+6385cdf0. Four batches, one branch and PR each, each
cut from `main` after the previous one merged. Written 17/12/2026.

Rules for every batch:
- Rule 8 stays: head limits, exclusion zones and room zones are enforced at output for every move made here (jog,
  test, aim, check). Every new action is refused under gig lock.
- No saved show data is overwritten without a backup (every write goes through the store, which backs up first).
  Migrations never change an existing point's `at`.
- User-facing strings go in `web/static/i18n/en.json`.
- Each fix has a regression test that fails before it. Gate: `ruff check dmx_suite tests installer`, `mypy dmx_suite`,
  `pytest -q`. A `CHANGELOG.md` entry per batch.
- No rig here: hardware behaviour (#105 Open DMX, #106 node link) is tested with fakes only. The real checks are in
  the rig test list at the end.

## Batch 1 — `fix/points-and-poses` (#100, #101, #103)

### #100 Stage points collapsed to [0, 1.5, 0]
Cause (the only code path found that writes this spot): `migrate.points_to_show` gave a rig point with neither `at` nor `stage:` words the
default place "centre stage, middle, floor" = [0, 0.5 × depth, 0]. On a 3 m deep stage that is [0, 1.5, 0]: `drums`,
`centre`, `audience_l`, `audience_r` and `ceiling` on the gig rig most likely had no place (the test copy of the live
show has `drums` like that; the gig PC's rig file isn't here to check), so they all landed there. `drum_kit`
(stage words) and `stage_front` (`at`) were placed properly. The migration never overwrote an existing `at`; it
invented one where there was none.

Fix:
- `points_to_show`: a point with no `at` and no `stage:` words stays unplaced (no x / y / z; its fallback angles still
  drive the heads), with a report line "no place given: left unplaced, set it in 3D Setup › Points & zones". A point
  already in points.yaml is never touched (only fallback angles merged, as now). Test: the migration on a rig with an
  unplaced point leaves it unplaced; an existing point's `at` is unchanged.
- `list_points` / the Points & zones tab warn:
  - two or more points at the same place (within 1 cm): "points drums, centre, … are all at 0.00, 1.50, 0.00";
  - a point the v26 migration placed by default (its report line says "no place given: centre stage") and still at
    that spot: "point drums: the v26 move gave it a default place (centre stage, floor); set its real place".
- Existing shows are NOT rewritten: the collapsed points keep their `at` until the user sets them (rule above).
  Positions lost on the rig can't be derived from code. Rig workaround from the issue: set `drums` to drum_kit's
  [0, 2.55, 0.5]; centre / audience_l / audience_r / ceiling need real positions from the band.

### #101 Pair heads share one pose; Copy to pair assumes mirrored mounts
Cause: `AxisSet.copy_pair` always writes `stagegeo.mirror_pose` (mirror about x = 0, pan reversed). For heads hung
the same way round the partner's pan runs backwards. A mirrored pair also gives identical DMX for every point on the
centreline, which is what `test_point drum_kit` showed.

Fix:
- `copy_pair` takes `how: mirrored | same`. Without it, it reads the two heads' 3D facing (place3d `face`) and mount:
  same mount and same facing → same; same mount and mirrored facing (face_b = −face_a) → mirrored; when both fit
  (facing 0 / 180) or neither does, it is refused: "say mirrored or same way round". Same way round = the same
  rotation, tilt zero and pan direction at the partner's own position (its 3D place, else the mirrored x). Mirrored =
  as now, but at the partner's own position when it has one. Both stay `source: approx`. The 3D card asks the
  question (two buttons); MCP `axis_set_copy_pair {head, to, how}`.
- Warnings in `calibration_status`, the Moving heads card and `get_view3d`: two heads at least 0.3 m apart whose
  poses have the same rotation (or exact mirror images) and the same tilt zero: "mh_a and mh_b have the same pose
  (or its mirror image) though they're 2.60 m apart: one was copied or set from the same touches; re-touch one
  unless they really hang identically".
- Status: a saved pose counts as Calibrated only with a measured error (`error_cm` from the wizard / beam match, or
  `error_deg` from an Axis set) and a source that isn't approximate (edited / stand / approx). Otherwise it's
  Approximate. `HeadCal.approximate`, used by place3d, the Heads page badge and `calibration_status` (which also
  reports `source`, `status` and `error_deg`).

### #103 3D place pose / face disagrees with calibration mount
Fix: every calibration save (wizard, beam match, Axis set, Copy to pair) writes the head's place3d `pose` (hung /
upright from the pose's mount; side mounts leave `pose` alone) and `face` (from the pose's rotation,
`stagegeo.facing_of`) in the same backed-up write. `get_view3d` (and the 3D Setup head card) flags any remaining
mismatch: "mh_b: 3D place says floor, calibration says hung". Existing mismatches show the flag until the head is
saved again (or the place is edited); no silent rewrite on load.

## Batch 2 — `fix/mcp-and-outputs` (#104, #105, #106)

### #104 MCP refusals are a bare "Error executing tool"; no Autopilot on / off
Cause: the MCP SDK (mcp 2.3) only passes the text of a `ToolError` to the client; any other exception (our
`StoreError`, `ValueError`, `ConfigError`) is treated as a crash and the model sees only "Error executing tool".
Fix: the `tool` wrapper in `mcp_server.py` turns `StoreError` / `ConfigError` / `ValueError` into a normal result
"Refused: <reason>". `axis_set_solve` with only a Y touch then says "Touch Z first: tilt zero comes from it".
`set_autopilot` gains `on: true / false` (start / stop, through the same API as the Autopilot page; refused under
gig lock like the other Autopilot controls). Tests through the MCP server's `call_tool`.

### #105 Open DMX `auto` stuck on D2XX "device not found"
Fix: in `EnttecOpenDriver`, when the method was chosen by `auto` and the D2XX open fails, the driver drops to
`serial_break` on the COM port, logs "D2XX open failed (…): using serial break" once, and reports
`break_method: auto → serial_break (D2XX failed)` in its timing / status. An explicit `d2xx` keeps failing loudly.
Tested with a fake D2XX factory that raises and a fake serial port.

### #106 Node link not auto-added; no reply until replug
Fix:
- Auto-add: when a known 0.05 MAIN node (its MAC in the rig's `nodes:` list, or a node that answers the handshake on
  an Espressif 303a:1001 port) appears on USB and the rig has no node output for it, the app adds a `node` output on
  universe 0 (backed up, logged, alert "Node link added on COM3"). Never under gig lock (then an alert says to add it).
- Handshake retry: opening the COM port resets the Atom. After open, the link waits for the boot (up to ~3 s), then
  retries the hello / status request a few times with back-off before reporting "no reply from node"; a later reply
  clears the alert without a replug.
- Tests with the node simulator / a fake transport that ignores the first N requests.

## Batch 3 — `feat/mcp-calibration` (#107)

1. Single-axis update: `axis_set_start {from: pose}` on a head with a saved pose seeds its touches from the saved pose
   (the axis directions the pose gives); a re-touch replaces one axis; solve keeps the pose's pan direction and the
   others; save reports the change in degrees (facing, tilt zero) and cm at the touch.
2. MCP jog: `head_jog {head, pan, tilt, step: coarse | fine, to_pan, to_tilt, to_dmx}` on the head being set up;
   returns the readout the pad shows (DMX coarse / fine, degrees, limited / held). Rule 8 at output as always.
3. `setup_status`: the open Axis set / Beam match session, touches, what's still needed, the pending solve and its
   errors (the same state the 3D card reads, so a session started in the app finishes in chat and back).
4. Every wizard step as a tool: place (x / y / z, mount, stand), point, check, save, Copy to pair (mirrored / same),
   clear; each refusal names its reason (batch 2 wrapper).
5. Direct edits on a saved pose: facing (yaw), tilt zero, pan invert, tilt invert; backed up, undoable, source
   `edited` (Approximate).
Acceptance tests (headless, simulator): re-touch Y on mh_a → solve → `test_point drum_kit` lands on the kit → save;
full Z / X / Y Axis set on a new head with MCP jog only.

## Batch 4 — `fix/wizard-jog` (#102)

No symptoms written yet. Reproduce first, headless and in the browser test: (a) does the pad move only the selected
head; (b) does pad pan direction follow the head's `pan_sign` / mount; (c) coarse / fine ± and the wheel on 16-bit
channels; (d) readout vs `monitor_dmx`. A failing test per fault found, then the fix. Findings commented on #102.

## Rig test list (after all four merge)

1. `list_points`: the collapsed points are flagged; set `drums` to [0, 2.55, 0.5] and the real centre / audience /
   ceiling places; Autopilot `kit` lands on the kit.
2. Copy to pair mh_b → mh_a with "same way round": `test_point drum_kit` puts both heads on the kit. Same for the
   U'Kings. `calibration_status` shows the copied head as Approximate.
3. Save an Axis set on mh_b: the 3D view draws it hung, facing as the real head.
4. From Claude: `aim` with the Autopilot running gives the reason; `set_autopilot on: false` stops it.
5. Gig PC, Open DMX on COM4 with `break_method: auto`: frames go out at 40 fps; the log says D2XX failed and serial
   break is used.
6. Gig PC fresh start with MAIN plugged in: node output added on its own; node replies without a replug; wireless
   nodes and `0.05 MIDI Out` appear.
7. #107 acceptance on the real heads: re-touch Y on mh_a from chat only.
8. #102: head wizard jog pad on mh_a / mh_b (direction, steps, readout vs Monitor).
