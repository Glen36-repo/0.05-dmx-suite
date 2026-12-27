"""What Claude can do with the show, as plain Python (the MCP server in mcp_server.py wraps these).

Talks to the running engine's local API when it's up (gig lock, live reload, preview, haze, nodes);
otherwise edits the show folder directly through the same validated, backed-up store.
"""

from __future__ import annotations

import json
import logging
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml

from . import effects
from .fixtures import ConfigError, load_patch
from .look import INTENSITY_RULE1
from .paths import default_shows, giglock_on
from .rig import load_rig
from .scenes import parse_scene_strict
from .showfiles import folder_palettes
from .store import ShowStore, StoreError
from .versions import upgrade

log = logging.getLogger(__name__)

DEFAULT_URL = "http://127.0.0.1:8505"

GUIDE = """\
0.05 DMX Suite: how shows are built, and the rules every change is checked against.

RULES (a write that breaks one is rejected with the reason).
Safety rules, always on:
4. No background glow: anything not lit by the scene is fully off.
5. Haze is never set by scenes or shows, only by the haze controls (set_haze).
6. The grand master scales brightness only (not position, colour choice or haze).
8. Moving-head pan/tilt limits from the rig are always enforced at output.
Profile rules: each rig file has a `profile:` ("0.05_band", or "generic"); now_playing shows it.
1. "0.05 band": MASTER owns on/off. Scenes never set dimmers or `intensity`; switch a light on/off
   with its colour (off = "off"). "generic": lights follow the scene; a layer may set
   `intensity: 0-1`. A scene is checked against every rig's profile.
2. "0.05 band" (v11): DRUM on = drum hits open their (non-excluded) lights onto the playing look (a gate, no
   colour of its own; level from the pad's min_level, default 0.6, to full), then cut / fade to black; MASTER
   off = no drum flash (a blackout but the kick light). Lights excluded from DRUM mode (rig `drum: exclude`)
   keep the look. set_drum turns it on / off; set_drum_exclude sets the lights left out (e.g. [kick] keeps the
   kick logo light lit under DRUM). "generic": no drum flash, no DRUM.
3. "0.05 band": MASTER never affects the kick-drum light (`master_exempt`); under DRUM it flashes like any
   other light unless excluded.
Fixture definition:
7. A fixture type can be colour only (`colour_only`): no position, sweep or random_move on its heads (the
   0.05 band has none since v23). Use the `movers` group for movement, `heads` for colour.

STANDBY (v27): a master key that plays one of 4 standby slots (rig `standby:`; a scene or a generated look, as
  the between-songs look) over the show until it's turned off. Priority, top wins: BLACKOUT > MASTER off > STANDBY >
  DRUM > held Look > between songs > Autopilot. DRUM is suspended (keeps its state); the Autopilot waits underneath;
  only set_standby / the key / MIDI standby_toggle, standby_slot_1-4 end it. Settings: save_standby_settings.

STEP SCENE (v3.2, `type: steps`): hand-programmed steps. Scene step_s / step_beats / fade_s defaults,
  playback loop|once|bounce, advance timer|manual|{input: <named input>}, move dark|lit (default
  from the profile: 0.05 band dark, generic lit), dark_s. steps: [{name, set: {lights or group:
  {colour, position, gobo, colour_wheel, strobe, zoom, focus, frost, prism, speed}}, step_s,
  step_beats, fade_s, move}]. Tracking: a step keeps everything from the step before, so only list
  what changes. Optional `layers` are effects over the steps. move: lit glides heads (inside limits).
  v4: a set: key may be a pixel selection (colour only): bar_1:px3, bar_1:px1-4, bars:px1,8, bars:odd /
  even / first3 / last3, or a saved pixel group (fixtures.yaml pixel_groups:, e.g. bar_tips). Edit one
  step with add_step / update_step / move_step / delete_step instead of rewriting the scene.
SCENE (scenes/<name>.yaml): layers applied in order; later layers override earlier ones.
  name: Blue kit
  show_colour: blue            # Flash FX "show" colour (drum hits show the look itself, v7)
  layers:
    - {fixtures: [bars], effect: pixel_chase, colour: blue, background: off, width: 3, period_s: 2}
    - {fixtures: [washes], colour: deep_blue}
    - {fixtures: [heads], effect: colour_chase, colours: [blue, white], period_s: 4, spread: 1}
    - {fixtures: [movers], position: drum_kit, gobo: dots}
    - {fixtures: [washes], colour: red, fallback: [bars]}   # used when the rig has no washes
  `fixtures` takes fixture ids and/or groups ("all" too). Colours: palette names, "#rrggbb",
  [r, g, b] 0-1, or {red, green, blue, white, amber, uv} 0-1. Positions: palette names or
  {pan, tilt} 0-1. Timing: period_s = one cycle; spread 0-1 = how much of a cycle is spread
  across the layer's fixtures (0 in step, 1 evenly round). Static keys: colour, pixels,
  position, gobo, colour_wheel, strobe, speed (0-1, 1 = fastest); they can sit alongside an effect
  (not a position with a movement effect). Layer keys: level 0-1, blend replace|max|add, mute.
  Effects that run across lights also take: mapping order|spatial (spatial = by where the lights
  are on the layout, each pixel where it's drawn), direction forward|reverse|centre_out|out_centre|
  random|angle, angle (degrees, 0 = left to right, 90 = top to bottom), groups_of N.
  Scene `length_s` = one cycle (default: the longest effect period).
EFFECTS (name: what it does. Settings):
{effects}
SHOW (shows/<name>.yaml): sets; each set has `steps` [{scene, repeats N | hold_s | hold_beats |
  hold_bars, fade_s}] with set `fade_s`, `order` sequence|random, `loop`; or `auto` {colours,
  energy: low|mid|high, head_mix: [matching, white, contrast], patterns: [all, heads_only,
  bars_only, kit], movement: [random, sweep, static], flash, fades} with `step_s`.
  (Old files with `scenes` + `step_s` still load.) Layers may time effects in `beats`.
STAGE AND PATCH (v4): get_layout / set_layout place lights on the stage plan ({x, y} in 25 cm cells from
  the top left, back of the stage at the top; rot degrees; z height in metres; reverse for a bar mounted
  backwards). Spatial effects use these places, so lights in one place show the same part of an effect:
  get_layout lists overlaps and touching lights - spread them. delete_fixture takes a light out of the
  patch, every rig and every MIDI map / kit flash (v26: an entry left with no lights goes; one undo).
  RAW MIDI MAPPINGS (v26): list_raw_mappings = old map entries tied to a message, not a named input (flagged
  when a named input already does the same); edit_raw_mapping delete / fixtures / convert (to an input).
ROUTING AND DEVICES (v4): list_outputs = which universe goes out which interface (USB DMX by device
  identity, Art-Net/sACN, the 0.05 node link, each wireless node) with fps, frames, errors, last frame and
  an all-zero flag, plus problems (a universe with lights but no output ...). set_output changes one output
  (applied live). list_devices / set_device: what's plugged in as each device reports itself (product,
  serial, VID:PID, COM port; MIDI port names), aliases, and what each is used for.
FAULT-FINDING (v4): "software running, rig dark": list_outputs, then monitor_dmx (the frame an interface
  really sent: no frames / all zero / values per channel with names), then check MASTER, blackout, grand
  master. "Pedal does nothing": monitor_midi (each event, the named input it matched, what it did or
  'unmapped'); fix the input with save_input.
DRUM KIT (v6): the drummer's kit defined once in inputs.yaml `kits:` (one active): pieces (kick, snare,
  hi-hat, toms, cymbals, extra pads, tap pad) with zones (head / rim / x_stick, closed / pedal / open, bow /
  bell / edge), each a named input with notes, role (kick, snare, hat, tom, cymbal, tap, count_in,
  trigger_only), tempo weight, velocity floor, tempo y/n, drum flash target (fixtures / min_level; Flash time: Drum page:
  the kit owns them, not the MIDI map) and an optional drummer trigger (scene / preset / flash_fx). Tempo,
  drum flash and autopilot energy all read it. list_kits / get_kit (with unmapped notes heard), set_kit_piece,
  set_active_kit, kit_learn_status (arm a zone, the next hit is its note). A show without kits shows
  band_kit as a view of its drum inputs; the first change writes it (inputs and flash mappings move in,
  backed up).
TEMPO FROM THE DRUMS (v6): the band plays without a click, so the module's MIDI clock isn't used. Source
  `drums` (set_tempo_source; v3 `kick` = drums) tracks every drum hit weighted (kick 1, snare 1, hat 0.5,
  tom 0.6, cymbal 0.4; ghost notes under the velocity floor ignored), seeded by a tap (tap_tempo, FCB tap,
  a tap-role pad) or a count-in (4 even hits on a count_in pad after 2 s quiet), searching only +-15 % of
  the seed (no half / double time lock). Output: median of 8 beats, moves only when > 3 % off for 4 beats
  (then glides), a > 15 % change only after 8 beats (re-seed); phase nudged <= 10 % a beat. Low confidence
  (fills, breakdowns, drums stopped) = freewheel at the last tempo, never timers. tempo_status: BPM, beat,
  bar, confidence, freewheel, seed source. v26.2 groove seed (auto_seed, on by default): with no tap / count-in,
  or after a stop, the playing alone seeds it (folded into bpm_min-bpm_max, default 70-180, once it holds for
  auto_seed_beats, default 8; seed source `groove`); a tap or count-in still wins at once. tempo_status adds
  candidate_bpm, candidate_confidence, waiting_for. set_tempo_params tunes it live (save to keep). step_beats steps
  and beat-synced effects follow it; step_s scenes stay on timers. Source off: last BPM (120 if none).
DARKNESS AND LIT (v6): darkness puts BLACK INTO THE AUTOPILOT'S EFFECTS, it is not a dimmer. Under the 0.05
  band profile black is always colour off (RGB/W/A/UV 0), never intensity or the dimmer; MASTER keeps on/off;
  no glow. A layer's `lit:` (0-100 %, also on a whole scene) shapes its own black: narrower bands in sweeps
  and chases, black slots in palettes and colour cycles (50 % = colour, black ...), gaps between gradient /
  rainbow segments, a regular black pattern on still colours (moves with shift). Autopilot looks render
  lit x (1 - darkness); hand-made scenes and shows play as authored; Override ignores it; the kick light is
  exempt; heads keep moving dark; drum flash (MASTER off) leaves black slots black. set_autopilot {darkness; v15: look
  = a saved look id to play and hold, or exit; hold = exit | song | look; #104: on = true / false starts / stops the
  Autopilot (refused under gig lock); autopilot_status shows held_look, held_for_s, hold_mode}
  sets it live (eased over the look's fade; holds until the next LOW / MID / HIGH change), set_set_darkness
  stores a set's value, autopilot_status shows it with its source and CC, preview_look takes darkness.
DMX DIAGNOSTICS (v5): "rig dark, lights in auto / sound mode, frames counting" = no valid DMX reaches
  them. fault_find (start, then answer) walks the same steps as the Monitor page wizard. check_outputs:
  USB DMX (Open) checklist (VCP / D2XX, latency timer > 1 ms, port held by Daslight / QLC+ / FreeStyler,
  250k 8N2, USB selective suspend, measured timing) with fixes. test_output_methods: cycle break methods
  (d2xx, serial_break, baud_drop, long break) with All full; the band taps Lights responded, or tell it
  save_step. run_test_pattern / stop_test_pattern: all_full, chase, find, ramp, keep_alive straight to the
  interface (bypasses MASTER and masters; head limits apply; haze always 0). set_output takes break_method,
  break_us, mab_us, fps, channels. Measured timing is host-side: the wire can't be verified on an Open DMX.
HAZE SETTINGS (v4): set_haze / save_haze_settings tune the haze controller only (level, pulse_level,
  pulse_on_s, pulse_every_s, boost_level, boost_s, boost_cooldown_s, max_on_s, rest_s, auto_off_min,
  default_mode, presets [{name, mode, level}]). Scenes and shows still never set haze (rule 5).
  v12.1: Auto presets are how haze is run live: set_haze {preset: Small pub} (Auto stays on, the next pulse uses
  it), set_haze {action: more | less | next | prev | toggle}; presets [{name, pulse_level, pulse_on_s,
  pulse_every_s, boost_level, boost_s}] (Light / Medium / Heavy and room ones until a rig has its
  own); settings start_delay_s, min_gap_s, warm_up_s, pause_between, pause_blackout, machine (fixture), min_useful,
  test_level. now_playing haze shows preset,
  modified, next_pulse_s, pulse_left_s, rest_left_s, on_time_s, duty_10min_pct.
  G4 (19/12/2026): an Auto pulse (or Auto preset) on for half its interval or more is refused unless the settings
  carry confirm_long_pulse: true (saved as long_pulse_ok) - ask the band before confirming. Less / More keep the
  interval at least twice the on-time. get_alerts warns when the machine was on > 50 % of the last 10 min.
  G1 (19/12/2026): a haze type is 1ch (output) or 2ch (output + fan, role haze_fan); built-in antari_z350 (haze
  5-255 = 1-100 %, fan 0-4 = 20 %, 5-255 = 21-100 %). set_haze_machine picks the type / mode; settings fan: {mode
  fixed|follow|pulse, level, min, run_on_s, idle}; now_playing haze fan_pct. Scenes and shows never write either.
  G12 (20/12/2026): Vary (variation_pct) and Follow mood (mood_link, mood_every) were removed: refused in a change,
  dropped from old files on load. now_playing haze adds history (pulses and fan above idle, last 5 min).
OVERRIDE PANELS (panels.yaml; "busk" before v4): panels of widgets (colour, flash, solo, effect, go, fader, haze)
  played by hand over the show; Override sits above the show and the autopilot (control priority).
  MIDI action `override` (panel, widget); `busk` still works. v10: type `midi` (mode held | latch) sends MIDI
  only, and any widget may carry `midi:` (one message or a list, sent in order): {type: note | cc | pc,
  port: <MIDI out alias from Setup>, channel: 1-16, number: 0-127, value: velocity / cc on value,
  off: cc off value or none}; a fader's midi is cc only with min / max (default 0-127). Press = on,
  let go = off (Note off, cc off, nothing for pc); latching widgets send on when latched, off when released.
MIDI OUT GEAR (v21, outputs.yaml): gear: {id: {name, port: <MIDI out alias>, channel, profile, colour,
  messages: {id: {name, parts: [{type, number, value?, off?, delay_ms?, port?, channel?}] or helper + fields}}}}.
  A part leaves out port / channel to use the gear's. Override `midi:` and an input's send_midi part may be
  {send: gear.msg} (looked up when sent). Device profiles (built-in, the laptop's, the show's profiles/) give
  helpers: a form (fields) + a formula for the bytes, e.g. HX Stomp preset {bank: 2, slot: C} -> PC 5. Only the
  HX Stomp and Generic built-ins are confirmed on hardware; tell the user to check the others against the manual.
SETLIST (setlists/<name>.yaml): songs: [{name, show, set} or {name, scene}, optional master: on/off,
  optional send: [gear.msg] (v21: sent when the song starts)]; send_gear: false turns the sends off.
PALETTES: colours / gobos (DMX value, or per fixture type) / palettes (named colour sets with tags).
HEAD POINTS (v3, per rig file `positions:`): named aim points, e.g. drum_kit, audience_l, each with a
  description, tags (band, audience, safe, floor, ceiling...), a rough stage place {x, y, z} and
  per-head pan/tilt 0-1. Scenes name them (`position: drum_kit`, sweep from/to). list_points shows
  them with descriptions: use them to work out where to aim. A head a point doesn't cover stays put.
PRESETS AND GENERATOR (v3.5): presets.yaml {presets: {id: {name, tags, pick: {move, colour,
  palette, feel}}}} (starter presets built in). Show step {preset: id, hold_s}; setlist song
  {name, preset: id} or {name, presets: [ids], mood} (the autopilot plays only those for that song).
  generate kind scenes {mood, style rock|ballad|acoustic|opera|dance, palette, count, prefix, seed},
  show {name, plan: [{section, mood, length}], style, palette, hold_s}, setlist {setlist, style}:
  writes plain scenes/shows with a `generated:` note (seed etc.); same seed = same files. Then refine
  them like any scene. ratings.yaml holds look ratings from the review page (liked looks favoured).
AUTOPILOT (v3.4): changes looks on a timer per mood (rig `autopilot:` moods {low, mid, high} seconds,
  variation, no_repeat, fade per mood, energy {window_s, full_rate}, fill {window_s, hits, crash_s},
  between {on, gap_s, start first_hit|count_in, count_in, min_song_s, fade_in, fade_out, ignore [input ids],
  look} for between songs (v7; look and walk_on / walk_off take a generated look or {scene: id}), palettes). Energy comes
  from named input roles. autopilot_status shows what it's doing and the decision log (why each look
  was chosen); save_autopilot_settings tunes it, e.g. "less movement, more blue in the verses" ->
  palettes: [cool, ice], and quality busy scores for the move items. Darkness (v7): set_darkness mode manual | auto
  (between Min and Max markers, time_at_max % at Max, a minimum hold; a slider / pedal move goes back to Manual).
  Layer timing (v7): save_autopilot_settings timing together | staggered, layers {move, colour, palette,
  darkness: {every_s | every_looks | on: song|set, spread, locked}}. Palette bank (v7): play_palette plays one
  now; exclude_palette leaves one out of the autopilot's picks (v8: priority 0), like FX types.
  Head trim (v14): save_autopilot_settings head_trim {width, throw} - one pair for the whole rig: width -100 (x0.5) ...
  100 (x2) and throw -100 (toward the stage) ... 100 (out to the crowd, 3 m on a calibrated head), on the
  Autopilot's shape Move FX only (not points, Follow, Position, manual aim); limits and room zones still win.
  autopilot_status shows it with `clamping` (heads held back). The band trims live from the app / MIDI.
  MOVE FX MASTER SIZE (v22): every Autopilot Move FX that draws a shape is S metres on Master (a circle's diameter,
  a sweep's length, a figure 8's width); save_autopilot_settings move_master {size_m 0.5-10, default_throw_m,
  midi_range_m} (works under gig lock, live). Per FX: set_fx_size {fx, size: master | metres} or save_fx size;
  set_fx_size {fx: "all", size: master} puts every shape Move FX on Master (own metres win over Master until then).
  autopilot_status move_master.following = {master: n, of: m, own, as_before}. `as_before` (pre-v22 size params)
  was pinned on old shows by format 20 and is dropped by format 21 (09/12/2026); list_fx / get_fx show size
  master | <m> | as_before | none (point FX, Sky scan, Position). Ride size scales on top (x1 at 0.5), then head
  trim; limits and zones still win. Uncalibrated heads use their 3D place, else default_throw_m ("approx size").
HEADS (v8): set_head_limits {fixture, pan: [lo, hi], tilt: [lo, hi]} in % (the Heads page sliders). Points can have a
  "*" entry for every head. Move FX fly_out, converge, beat_stabs, pendulum, spiral, shape, lissajous, tilt_nod,
  sky_scan, contrast use kit / singer / audience_l / audience_r points if saved; position and point_tour take
  params point / points / head_points (names of saved points) via save_fx. v25: searchlight (lit glide + hold,
  hold_ratio), beat_step (fixed spots, steps / beats) and can_can (tilt_sweep alternate) need no saved points.
  random_moving (09/12/2026, "Random positions moving"): lit, never stopping, a smooth curve through random spots,
  one spot every period_s (time per spot, 0.5-10 s; low_period_s in a low-mood Autopilot look; beats = n beats,
  doubled in low mood), spread, mirror, points / tags optional; follows Master; a hop too fast for the head type's
  move_speed is shortened. Limits and zones still win.
CURVES (v10): output curve = what is sent (linear default; square law evens a fade on an LED), light curve = what the
  fixture does with DMX (simulator and Darkness only). list_curves; set_curve {type, which light | output, curve:
  linear | square | log | s_curve | [2-11 points %]} (v15: on the type, every rig); set_min_on {type, value %}; fade_test
  {fixture | type, mode ramp | steps, seconds} (stop with mode stop); match_start {type}, match_set {step 0-3,
  value light %}, match_save fit the light curve from the person's matches (show stopped, no gig lock). Autopilot
  Darkness is perceived brightness: 50 % looks half as bright (a quarter of the light). set_fixture_look {fixture |
  type, size 0.5-3, shape square | circle} sets how lights are drawn on the layout (display only).
CALIBRATION (v9): calibration_status; calibration_start {width, depth, standard 2 m square or marks_yaml} sets the
  stage and tape marks (metres: x left -> right, y downstage -> upstage, z up, origin front-centre at floor level);
  move a head onto a mark (Heads page pad, or pan / tilt here), then calibration_aim {fixture, mark}; 3+ marks per
  head (4+ to check the error, 5+ to catch a mis-aimed mark); calibration_solve shows each head's position, mount
  and error (cm); calibration_save keeps it. calibration_quick re-anchors a calibrated rig in a new room from aims
  at 2 marks. Needs the app running, the show stopped and no gig lock.
  BEAM MATCH (v14): one head in under a minute without the wizard, from its measured 3D place: set its mount first
  (save_fixture {id: mh_a, mount: upright | hung | side_l | side_r, facing: deg} - never guessed); beam_match_start
  {head} (lit, held); move it onto a spot (the Heads page pad / position), beam_match_set {head, mark: 1, at: [x, y,
  z]}; the same for mark 2 (1.5 m+ apart, the head turned and tilted between them); beam_match_solve -> miss per mark
  (15 cm or under = good; `ambiguous` or over 15 cm: add mark 3; still over with 3: check the measured position);
  beam_match_test {head, at}; beam_match_save (calibration pose with source: match). Changing the mount clears it.
  AXIS SET (v22; v22.2 the 3D window's Set up head): no tape marks - from the head's measured place and mount (set
  them first): axis_set_start {head} (lit, held); jog the beam onto each axis and axis_set_touch {head, axis}:
  z (straight down for hung, the ceiling for upright, along the base for a side mount), then x (+x = STAGE LEFT, the
  audience's right) and y (toward the audience or upstage, whichever wall is further; `y_dir` in the status), each
  anywhere along the axis's line (the wall ahead or the floor line under it); side mounts touch z, y, down. A touch
  takes the head's output pan / tilt (refused if a limit / zone holds it back). axis_set_solve -> error per touch in
  degrees and cm (over 2 degrees = re-touch it; over 10 the solve names the touch); axis_set_check_front {head}
  aims at front centre (0, 0, 0) with the unsaved pose - ASK the person whether the spot landed there before saving
  (a mirrored x or a wrong mount fits the touches perfectly; only this shows it); axis_set_test {head, at};
  axis_set_save (source: axis);
  axis_set_copy_pair {head, to, how: mirrored | same} copies the pose onto the partner at its own place (badged
  Approximate until touched): mirrored = mounted as mirror images (pan the other way); same = hung the same way round.
  Without how it reads the pair's mount / facing, else asks: ask the person, never guess.
  The yoke must hang plumb: level the stand / truss first (1 degree off level costs up to ~25 cm at 6 m).
  HEAD SETUP FROM CHAT (#107): setup_status shows the open setup (started here or in the 3D window): touches, still
  to touch, can_solve, the pending solve and its change from the saved pose. head_setup_place {head, x, y, z, mount}
  (or stand) is the Place / Mount step. head_jog {head, pan, tilt, step: coarse | fine} moves the head being set up
  by whole DMX steps (to_pan / to_tilt 0-1, to_dmx bytes) and returns the pad readout - "left a bit" = a few coarse
  pan steps; ask the person to look after each move. ONE AXIS OFF on a saved head: axis_set_start {head, from_: pose}
  (the saved pose stands in for every axis), head_jog onto the axis that's off, axis_set_touch it, axis_set_solve,
  test_point / axis_set_check_front (they use the unsaved solve) - ask the person - then axis_set_save (reports the
  change in degrees and cm). edit_head_pose {head, facing | tilt_zero | pan_invert | tilt_invert} changes one value on
  a saved pose (Approximate, backed up; undo_last_change puts it back): "mh_a pan is backwards" = pan_invert.
  STANDS (v22): list_stands; save_stand {name, head} keeps a posed head's place, facing, mount and pose on this
  laptop (and a copy in the show, so the .dms carries it); apply_stand {head, stand} puts it on a head at the next
  gig (badged Approximate) - then axis_set_start {head, from_: stand} and touch Z + X to confirm. rename_stand,
  delete_stand (heads set from it keep their pose).
  CLEAR (v22): clear_calibration {heads: [mh_a] | "all", keep_position: true, dry_run: true} first - it lists what
  goes and what it affects (stage points, stage-space Move FX, Follow, head trim, and the room zones that stop
  protecting those heads: say that one to the person). Then dry_run: false (backed up; undo restores it).
  Stage points: a point's `at: [x, y, z]`
  (save_point) is hit by every calibrated head; convert_point / point_from_beam make one; aim {fixture | group,
  x, y, z} points calibrated heads at a spot now. Move FX (v9): params space auto | head | stage (auto = stage on
  calibrated heads: shapes and directions in metres, the same on every head), plane floor | wall | height,
  height, size_m, centre_point, floor_speed (m/s); pattern follow tracks a path through stage points (points,
  beats per leg) or the live target set with follow {x, y, z} (or MIDI follow_x / follow_y on a fader).
  Room zones (rule 8): save_room_zone / delete_room_zone / list_room_zones - boxes in metres no calibrated
  head's beam may pass through (e.g. the audience at eye height, z 1-2 m); safe park (wizard) points heads at
  the floor in front of them under blackout.
  v26 POINTS & ZONES ARE SHOW-WIDE (points.yaml, every rig): a point is {name, x, y, z (metres), tags, fine:
  {head: {pan, tilt}} (an offset on the solved aim), fallback: {head: {pan, tilt}} (used while a head has no pose)}.
  A head with a pose (calibrated / matched / axis set, or approximate once its mount is set) solves its own aim to
  x / y / z; one without uses fallback. list_points shows each head's aim; save_point {name, x, y, z, tags, fine,
  fallback} (the old {description, at, heads} still works); starter_points adds Front L / C / R, Kit, Jamie, Chris,
  Stew, Glen, Audience L / R, Ceiling from the stage size; test_point sends every head to a point (held).
  Zones have type keep_out (beam slides round) | black (colour off) | allowed (beams stay inside), in
  save_room_zone. A new show / the migration gets an Audience keep-out zone (1.0-2.0 m) and safe park on;
  migrate_points shows the migration report (or a preview). G10: save_point without x / y / z keeps the point's
  place (at: null unplaces it). Points sharing one place: list_points gives restore_places, restore_point_places puts
  them back from the newest backup where they were apart. A head aims from its 3D place (+ lens height); a pose is
  only its axes, so axis_set_copy_pair copies axes and set_place3d on a calibrated head moves where it aims from.
  calibration_status pose_check / get_view3d aim_mismatch: sent DMX vs the 3D beam, flagged over 1 degree.
FX SETTINGS (v8): get_fx / save_fx per Move, Colour or Drum FX type (and palette): priority 0-5 (pick
  weight; 0 = excluded), darkness follow | exempt | 0-1, moods, min_s / max_s on screen, params (the
  effect's own settings, see get_fx). duplicate_fx makes a variant (its own tile, picked as its own type,
  never right after its original); delete_fx removes a variant. set_fx_priority sets 0-5 or steps 1-5.
AUTO SHOW (v3.3): list_fx shows the FX banks for this rig (Move, Colour; v12.1: Flash FX are hand-played only), how the
  lights are classified, and the palettes. v11: the Autopilot has no drum FX (DRUM mode is the only
  drum-driven lighting; the drum effects stay for hand-built scenes). preview_look tries a pick {move, colour, palette, feel:
  {speed, fade, fan, size, shift}, mood} and says what the look quality rules think (get_quality_rules,
  save_quality_rules tune them: busy scores, one lead at a time, mood speeds, contrast, palettes).
3D VIEW (v13): a pop-out window showing the rig in the room. Each light has a true place in metres separate
  from the 2D layout (which spatial effects keep using): get_view3d; set_place3d {fixture: {at: [x, y, z], pose,
  face, tilt, flip}}, confirm (flip, v14: a pixel bar upside down / reversed in the room - 3D picture only; effects
  running backwards on the real bar are the layout's reverse flag instead); save_prop / delete_prop; set_room
  {stage_width, stage_depth, width, ceiling, walls} (v26: stage width / depth are the stage plan's size, one source
  with Layout and stored separately - changing them never moves a light; width is the room's own width).
  Seeded places (x from the layout, y / z by kind) are flagged not confirmed until the band
  confirms them; a calibrated head uses its calibration.
  Fixture types take size_m, beam_deg, lens (spot / wash / pixel), move_speed {pan_s, tilt_s} (save_fixture_type).
  open_3d {camera: audience | front | top | side | drummer} opens / focuses the 3D window (desktop app only);
  snapshot_3d {camera, width, height} returns a picture of the current look as an open 3D window draws it, so
  you can check a look by eye (with none open it says so: call open_3d first). The view is a viewer: it never
  changes a frame, and open_3d / snapshot_3d work under gig lock; the place / prop / room writes don't.
V12: palettes have moods (low / mid / high; set_palette_moods, save_palette_entry moods:); the Autopilot only
  picks palettes for the current mood (none -> any, with a warning). Colour FX cycle their colour slots
  through the whole palette (save_fx palette_cycle: {cycle, lock_primary, random_pct, every, every_n}; the rig
  default is save_autopilot_settings palette_cycle) and can fade like PAR lamps (save_fx filament: {rise_ms,
  fall_ms, warm_dim} or false). PAR chase / PAR bump are whole-fixture Colour FX that prefer the par_* palettes.
  The MIDI Seen list (list_midi_seen, tag_midi_seen, clear_midi_seen, save_midi_group, delete_midi_group)
  shows every message heard; tag turns one into a named input (and a mapping) in one step.
V22: Move FX and Colour FX have L / M / H letters on their tiles (set_fx_moods {fx, moods}; the same as save_fx
  moods). A set with no Move FX (or Colour FX) on plays any of that bank and warns (autopilot_status warnings).
NAMED INPUTS (v3, inputs.yaml): MIDI/OSC inputs defined once in devices (e.g. td25: kick, snare,
  crash; fcb1010: pedals) with roles (kick, snare, tom, cymbal, count_in, activity). MIDI maps
  name them: `{input: snare, action: flash, fixtures: [bars]}`. To change a note, change the input.
  v18: MIDI out over the radio: the output `0.05 MIDI Out` (list_devices, alias it with set_device) reaches
  every MIDI node whose DIN OUT source includes the laptop (set_device node:<MAC> din_out laptop|nodes|both|off;
  node_health shows it). Override `midi:` parts can name it like any MIDI out. An input can also send MIDI:
  set_input_does(input, [..., {id: send_midi, params: {messages: [{type, port, channel, number, value|pass,
  delay_ms}]}}]); monitor_midi direction=out shows "from <input>".
  v20: autopilot_status crossfade.last says whether the last change was a crossfade, blend or cut (a Stack-like FX
  given new timing by a mood change cuts on the beat; every blend is capped at crossfade_cap_s).
  v19: our boards need no setup: the node on USB is an output by its MAC, boards are remembered in the rig
  (forget_node), list_devices splits `interfaces` / `nodes`, set_node_midi_out(false) stops laptop MIDI out.
  v16: the MIDI page shows each device as tiles (device `layout: grid|pedal_board|drum_kit`); list_inputs
  gives each input's count_tonight, count_total and last_heard_s ("which pads fired tonight").

Every save keeps the previous file in .backups/ (list_backups, restore_backup); undo_last_change
undoes your own last change (never one made at the laptop).
Gig lock (set by the band at the laptop): read only, no preview, no haze changes.

SHOW AND APP (G6): the tools work on the show the running app has open (a different --shows is followed away
from and logged); get_status gives app_show, mcp_show and followed. With no app running they edit the show file
itself. Every save ends (live) = the running app has it, or (file only) = written to the file, the app picks it up
when it opens. The tools never start an engine or open a port: only one copy of the app runs per laptop.
TOOLS (every tool you have; after an app update, restart the Claude app so new ones load):
  read: get_status, get_guide, list_fixtures, get_palettes, list_items, get_item, get_midi_map, list_fx,
    get_quality_rules, autopilot_status, list_kits, get_kit, kit_learn_status, tempo_status, list_presets,
    get_alerts, list_inputs,
    list_points, migrate_points, restore_point_places, list_room_zones, list_head_zones, list_curves, list_backups,
    now_playing, get_layout,
    list_outputs, list_devices, node_health, calibration_status, monitor_dmx, monitor_midi, validate_scene
  alerts G11: set_alert_sound, mute_alert
  shows: save_item, duplicate_item, delete_item, add_step, update_step, move_step, delete_step, preview_scene,
    preview_look, generate, save_preset, undo_last_change, restore_backup
  palettes: save_palette_entry, set_palette_moods, delete_palette_entry, play_palette, exclude_palette
  autopilot: set_autopilot, set_darkness, set_set_darkness, save_autopilot_settings, save_quality_rules, get_fx,
    save_fx, set_fx_priority, set_fx_size, set_fx_moods, duplicate_fx, delete_fx
  standby v27: set_standby, save_standby_settings
  heads H: release_positions
  drums / MIDI: set_drum, set_drum_exclude, set_kit_piece, set_active_kit, tap_tempo, set_tempo_source,
    set_tempo_params, save_input, rename_input, set_input_does, list_midi_seen, tag_midi_seen, clear_midi_seen,
    save_midi_group, delete_midi_group, list_raw_mappings, edit_raw_mapping
  MIDI out gear v21: list_midi_outputs, save_midi_output, rename_midi_output, delete_midi_output,
    list_device_profiles, save_device_profile, send_midi_output, get_panels, save_panel
  fixtures / rig: save_fixture_type, save_fixture, delete_fixture, set_layout, save_layout_position,
    set_fixture_look, set_curve, set_min_on, fade_test, match_start, match_set, match_save, save_head_zone,
    delete_head_zone, set_head_limits
  heads / stage: calibration_start, calibration_aim, calibration_solve, calibration_save, calibration_quick,
  beam_match_start, beam_match_set, beam_match_solve, beam_match_test, beam_match_save, beam_match_cancel,
    axis_set_start, axis_set_touch, axis_set_solve, axis_set_test, axis_set_check_front, axis_set_save, axis_set_cancel,
    axis_set_copy_pair, setup_status, head_jog, head_setup_place, edit_head_pose,
    list_stands, save_stand, apply_stand, rename_stand, delete_stand, clear_calibration,
    save_point, convert_point, point_from_beam, aim, follow, save_room_zone, delete_room_zone, starter_points,
    test_point
  haze: set_haze, save_haze_settings, set_haze_machine
  outputs: set_output, set_device, assign_node, forget_node, set_node_midi_out, run_test_pattern,
    stop_test_pattern, fault_find, check_outputs, test_output_methods
  3D view: get_view3d, set_place3d, save_prop, delete_prop, set_room, open_3d, snapshot_3d
"""


def tools_build() -> str:
    """This build's tool set, as a short id: the MCP server and the engine each work it out when they start, so a
    Claude app still running the tools from before an update can be told apart (v12.1)."""
    import hashlib

    from . import __version__

    return f"{__version__}+{hashlib.sha1(GUIDE.encode()).hexdigest()[:8]}"


def guide_tool_names() -> list[str]:
    """The tool names in the guide's TOOLS section (a test checks them against the MCP server, both ways)."""
    import re

    part = GUIDE.split("\nTOOLS (", 1)[1].split("\n", 1)[1]
    return re.findall(r"[a-z][a-z0-9_]*[a-z0-9]", re.sub(r"^\s*[A-Za-z0-9 /]+:", "", part, flags=re.M))


def guide() -> str:
    return GUIDE.replace("{effects}", effects.guide())


class Offline(Exception):
    pass



def _channel_list(text: str) -> list[int]:
    """'1-14, 300' -> [1, 2, ... 14, 300]."""
    out: list[int] = []
    for part in (text or "").replace(" ", "").split(","):
        if not part:
            continue
        a, _, b = part.partition("-")
        try:
            out += list(range(int(a), int(b or a) + 1))
        except ValueError as e:
            raise StoreError(f"channels: numbers or ranges like 1-14, 300 (not {part!r})") from e
    return out

def _dump(data: Any) -> str:
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, default_flow_style=None, width=110)


def _yaml(text: str | dict, what: str) -> dict:
    if isinstance(text, dict):
        return text
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise StoreError(f"{what}: not valid YAML: {e}") from e
    if not isinstance(data, dict):
        raise StoreError(f"{what}: expected a YAML mapping")
    return data


def _same_path(a: str | None, b: str | None) -> bool:
    if not a or not b:
        return a == b
    try:
        return Path(a).resolve() == Path(b).resolve()
    except OSError:
        return os.path.normcase(a) == os.path.normcase(b)


def tag_save(result: Any, mode: str | None) -> Any:
    """G6: every save answer says whether it reached the running app or only the show file."""
    if not isinstance(result, str) or mode is None:
        return result
    low = result.lower()
    if not (low.startswith(("saved", "undone", "deleted", "removed", "renamed", "restored")) or "(backup" in low):
        return result
    return result + (" (live)" if mode == "live" else " (file only)")


class DmxTools:
    def __init__(self, shows: Path | None = None, url: str | None = None, token: str | None = None) -> None:
        self.url = (url or os.environ.get("DMX_SUITE_URL") or DEFAULT_URL).rstrip("/")
        self._token = token
        self.call_label: str | None = None  # which Claude tool is running, for the status bar
        # G6: the show Claude was started on (--shows); the running app's show wins while it runs
        self.arg_show = str(Path(shows or default_shows()))
        self.app_show: str | None = None
        self.write_mode: str | None = None  # "live" / "file" for the current call's save (G6)
        self._open(self.arg_show)

    def _open(self, show: str) -> None:
        """Point the tools at a show (.dms file or folder); a .dms is read from Claude's own unpacked copy."""
        from .package import DmsProject, claude_work_dir, is_dms, sweep_claude_copies

        self.source = show
        self.shows = Path(show)
        self.project = None
        if is_dms(self.shows):
            swept = sweep_claude_copies(self.shows)  # copies left by Claude processes that have gone
            self.project = DmsProject(self.shows, claude_work_dir(self.shows), lock=False)  # this process's own
            self.project.open()
            self.project.notes[:0] = swept
            self.shows = self.project.work
        self.local = ShowStore(self.shows, giglock_on)  # the app's gig lock binds offline edits too
        if self.project is not None:
            self.local.after_commit = self.project.save

    # ------------------------------------------------------------------ transport

    @property
    def token(self) -> str:
        if self._token is None:
            from .access import claude_token

            try:
                self._token = claude_token()
            except OSError:
                self._token = ""
        return self._token

    def _call(self, method: str, path: str, body: Any = None, timeout: float = 10.0) -> Any:
        data = None if body is None else json.dumps(body).encode()
        headers = {"Content-Type": "application/json", "X-DMX-Token": self.token, "X-DMX-Client": "claude"}
        if self.call_label:
            headers["X-DMX-Call"] = self.call_label
        req = urllib.request.Request(self.url + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                out = json.loads(r.read() or b"null")
            if method != "GET":
                self.write_mode = "live"
            return out
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read()).get("error", str(e))
            except (ValueError, AttributeError):
                msg = str(e)
            raise StoreError(msg) from None
        except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
            raise Offline(str(e)) from None

    def ping(self) -> bool:
        """Tell the engine Claude Desktop has the 0.05 tools loaded. False if the engine isn't running."""
        saved, self.call_label = self.call_label, None
        try:
            self._call("GET", "/api/ping")
            return True
        except (Offline, StoreError):
            return False
        finally:
            self.call_label = saved

    def _live(self, method: str, path: str, body: Any = None, timeout: float = 10.0) -> Any:
        try:
            return self._call(method, path, body, timeout)
        except Offline:
            raise StoreError("the engine isn't running (start `dmx-suite run`), so this live action isn't available") from None

    def _write(self, method: str, path: str, body: Any, local: Any) -> str:
        """Through the running engine (gig lock + live reload) if it's up, else straight to the files."""
        try:
            r = self._call(method, path, body)
            notes = "; ".join(r.get("notes") or [])
            return f"saved (backup {r['backup']})" + (f". {notes}" if notes else "")
        except Offline:
            bid = self._offline(local)
            return f"saved to the show files (backup {bid}); the engine isn't running"

    def running_show(self) -> str | None:
        """G6: the show the running app has open (its .dms file or folder); None when no app answers."""
        saved, self.call_label = self.call_label, None
        try:
            v = self._call("GET", "/api/instance", timeout=1.0)
        except (Offline, StoreError):
            return None
        finally:
            self.call_label = saved
        return (v or {}).get("show") or None

    def follow_app(self) -> None:
        """G6: the MCP works on the running app's show; `--shows` only while no app runs."""
        self.app_show = self.running_show()
        want = self.app_show or self.arg_show
        if _same_path(want, self.source):
            return
        if self.app_show:
            log.info("mcp: following the app's show %s (started with %s)", self.app_show, self.arg_show)
        else:
            log.info("mcp: no app running, back on %s", self.arg_show)
        self._open(want)

    def get_status(self) -> str:
        """G6: which show the app and the MCP are on, and whether saves go live."""
        self.follow_app()
        return _dump({"app_running": self.app_show is not None, "app_show": self.app_show,
                      "mcp_show": self.source, "started_with": self.arg_show,
                      "followed": self.app_show is not None and not _same_path(self.app_show, self.arg_show),
                      "saves": "live" if self.app_show else "file only",
                      "engine_and_ports": "the MCP never starts an engine or opens a port"})

    def refresh(self) -> None:
        """Pick up a .dms show file saved by the app since the last call; v26 A1 (#85): while the app has the file
        open (its lock is live), follow the app's own working copy, saved into the .dms or not. G6: first follow
        the running app onto its show."""
        self.write_mode = None
        self.follow_app()
        if self.project is not None:
            self.project.refresh()
            from .package import lock_holder, work_dir

            if lock_holder(self.project.dms) is not None:
                self.project.mirror(work_dir(self.project.dms))

    def _offline(self, change: Any) -> Any:
        """An edit with the app closed; a .dms show file is locked while it's written."""
        self.write_mode = "file"
        if self.project is None:
            return change()
        from .package import drop_lock, take_lock

        other = take_lock(self.project.dms)
        if other is not None:
            raise StoreError(f"{self.project.name} is open on {other.get('host', '?')}: start the app there "
                             "and make the change through it")
        try:
            self.project.refresh()
            return change()
        finally:
            drop_lock(self.project.dms)

    # ------------------------------------------------------------------ read

    def build_check(self) -> dict[str, Any]:
        """This tool set's build against the running engine's (v12.1): a stale Claude app shows as a warning."""
        mine = tools_build()
        try:
            engine = (self._call("GET", "/api/state").get("build") or {}).get("tools")
        except Exception:  # noqa: BLE001 - the engine isn't running: nothing to compare
            engine = None
        out: dict[str, Any] = {"tools": mine, "engine": engine}
        if engine and engine != mine:
            out["warning"] = ("the app was updated since Claude started its tools (tools " + mine + ", app " + engine
                              + "): quit and restart the Claude app so the new tools load")
        return out

    def get_guide(self) -> str:
        b = self.build_check()
        head = f"Build: tools {b['tools']}" + (f", app {b['engine']}" if b["engine"] else "")
        if b.get("warning"):
            head += f"\nWARNING: {b['warning']}"
        return head + "\n\n" + guide()

    def list_fixtures(self) -> str:
        patch = load_patch(self.shows / "fixtures.yaml")
        out = {
            "fixtures": [{"id": f.id, "type": f.type.key, "kind": f.kind.value, "address": f.address,
                          "channels": f"{f.address}-{f.address + len(f.type.channels) - 1}",  # v7: the range it uses
                          "universe": f.universe, "groups": f.groups, "colour_only": f.type.colour_only,
                          "moves": f.type.has("pan") and not f.type.colour_only, "pixels": f.type.pixels}
                         for f in patch.fixtures.values()],
            "groups": patch.groups(),
            "types": {k: {"name": t.name, "kind": t.kind.value, "verified": t.verified,
                          "channels": [c.role + (f"[px{c.pixel + 1}]" if c.pixel is not None else "") for c in t.channels]}
                      for k, t in patch.types.items()},
        }
        return _dump(out)

    def get_palettes(self) -> str:
        """palettes.yaml, plus every palette set (built-ins too) with its moods (v12)."""
        from .palettes import CURATED

        text = self.local.read_text("palettes")
        own = (self.local.read("palettes") or {}).get("palettes") or {}
        moods = {k: list((own.get(k) or v).get("moods") or ["low", "mid", "high"]) for k, v in {**CURATED, **own}.items()}
        return text + "\n# palette moods (built-ins included):\n" + yaml.safe_dump({"moods": moods}, sort_keys=True)

    def set_palette_moods(self, palettes: Any, moods: Any) -> str:
        if isinstance(moods, str):
            moods = [m.strip() for m in moods.split(",") if m.strip()]
        r = self._live("POST", "/api/palettes/moods", {"palettes": palettes, "moods": list(moods or [])})
        each = "; ".join(f"{k}: {', '.join(v) or 'no mood'}" for k, v in r["palettes"].items())
        return f"saved (backup {r['backup']}): {each}"

    def set_fx_moods(self, fx: Any, moods: Any) -> str:
        if isinstance(fx, str):
            fx = [x.strip() for x in fx.split(",") if x.strip()]
        if isinstance(moods, str):
            moods = [m.strip() for m in moods.split(",") if m.strip()]
        r = self._live("POST", "/api/autopilot/fx", {"action": "moods", "items": list(fx or []), "moods": list(moods or [])})
        each = "; ".join(f"{k}: {', '.join(v) or 'no set (never picked)'}" for k, v in r["fx"].items())
        return f"saved (backup {r['backup']}): {each}"

    def list(self, kind: str) -> str:
        names = self.local.names(kind)
        rows = []
        for n in names:
            try:
                title = self.local.read(kind, n).get("name", "")
            except (StoreError, yaml.YAMLError):
                title = "(unreadable)"
            rows.append(f"{n}: {title}")
        return "\n".join(rows) or f"no {kind}s"

    def get(self, kind: str, name: str) -> str:
        return self.local.read_text(kind, name)

    def get_midi_map(self) -> str:
        names = self.local.names("midi")
        return "\n---\n".join(f"# midi/{n}.yaml\n" + self.local.read_text("midi", n) for n in names)

    def list_fx(self) -> str:
        r = self._live("GET", "/api/fx")
        items = [{k: i[k] for k in ("id", "bank", "label", "busy", "speed", "moods", "available", "size") if k in i}
                 for i in r["items"]]
        items = [{k: v for k, v in i.items() if not (k == "size" and v == "none")} for i in items]
        return _dump({"rig": r["rig"], "items": items, "palettes": r["palettes"]})

    def quality_rules(self) -> str:
        from .quality import load_rules

        return _dump(load_rules(self.shows))

    def save_quality_rules(self, yaml_text: str) -> str:
        data = _yaml(yaml_text, "quality rules")
        return self._write("PUT", "/api/store/quality/", {"data": data}, lambda: self.local.put("quality", "", data))

    def preview_look(self, pick_yaml: str, seconds: float = 10, darkness: float | None = None) -> str:
        """Compose an FX pick for this rig, say what the quality rules think, and play it for a while."""
        pick = _yaml(pick_yaml, "pick")
        r = self._live("POST", "/api/autopilot/check", {"pick": pick, "mood": pick.get("mood", "mid")})
        body: dict[str, Any] = {"scene_data": r["scene"], "seconds": seconds}
        if darkness is not None:
            body["darkness"] = darkness
        msg = self._live("POST", "/api/preview", body)["message"]
        issues = r["issues"]
        return msg + (". Quality: " + "; ".join(issues) if issues else ". Quality: fine")

    def autopilot_status(self, n: int = 20) -> str:
        r = self._live("GET", f"/api/autopilot?n={int(n)}")
        st = r.get("status") or {}
        if "between_detail" in st:  # G2: between: {state, gap_left_s, last_activity: {input, velocity, t}, ghosts}
            st["between_now"] = st.get("between")
            st["between"] = st.pop("between_detail")
        return _dump(r)  # includes darkness: {darkness, now, source, set_darkness, cc}

    def release_positions(self, heads: Sequence[str] | None = None) -> str:
        """H: held heads (test_point, aim, the Heads page) go back to the show / Autopilot; none named = all."""
        body: dict[str, Any] = {"action": "release"}
        if heads:
            body["heads"] = list(heads)
        gone = self._live("POST", "/api/points/show", body).get("released") or []
        return f"released {', '.join(sorted(gone))}" if gone else "no head was held"

    def list_kits(self) -> str:
        r = self._live("GET", "/api/kits")
        rows = {k: {"name": v["name"], "channel": v.get("channel"), "pieces": len(v.get("pieces") or {})}
                for k, v in r["kits"].items()}
        note = "band_kit is a view of the drum inputs until the first kit change saves it" if r["derived"] else ""
        return _dump({"active": r["active"], "kits": rows, **({"note": note} if note else {})})

    def get_kit(self, kit: str = "") -> str:
        r = self._live("GET", "/api/kits")
        kid = kit or r["active"]
        if kid not in r["kits"]:
            raise StoreError(f"no kit {kid!r}")
        return _dump({"kit": kid, "active": kid == r["active"], **r["kits"][kid], "unmapped_notes": r["unmapped"]})

    def set_kit_piece(self, kit: str, piece: str, zone: str = "head", notes: str = "", role: str = "",
                      weight: float | None = None, velocity_floor: int | None = None, tempo: bool | None = None,
                      flash_yaml: str = "", trigger_yaml: str = "", name: str = "", piece_name: str = "",
                      remove: bool = False, activity_floor: int | None = None) -> str:
        changes: dict[str, Any] = {}
        if notes:
            changes["notes"] = [int(x) for x in str(notes).replace(",", " ").split()]
        for k, v in (("role", role), ("weight", weight), ("velocity_floor", velocity_floor), ("tempo", tempo),
                     ("name", name), ("piece_name", piece_name), ("activity_floor", activity_floor)):
            if v not in ("", None):
                changes[k] = v
        if flash_yaml:
            changes["flash"] = _yaml(flash_yaml, "flash") if flash_yaml.strip() not in ("none", "off") else None
        if trigger_yaml:
            changes["trigger"] = _yaml(trigger_yaml, "trigger") if trigger_yaml.strip() not in ("none", "off") else None
        body = {"action": "piece", "kit": kit, "piece": piece, "zone": zone, "changes": changes, "remove": remove}
        r = self._live("POST", "/api/kits", body)
        return f"saved (backup {r['backup']})"

    def set_active_kit(self, kit: str) -> str:
        r = self._live("POST", "/api/kits", {"action": "active", "kit": kit})
        return f"active kit {r['active']} (backup {r['backup']})"

    def kit_learn_status(self, kit: str = "", piece: str = "", zone: str = "head", arm: bool = False,
                         add: bool = False) -> str:
        if arm:
            r = self._live("POST", "/api/kits", {"action": "learn", "kit": kit, "piece": piece, "zone": zone, "add": add})
            return _dump({**r["learning"], "note": "ask the drummer to hit that pad (zone) once"})
        r = self._live("GET", "/api/kits")
        return _dump(r["learning"] or {"armed": False, "note": "nothing armed"})

    def tempo_status(self) -> str:
        r = self._live("GET", "/api/tempo")
        return _dump({**r["status"], "params": r["params"]})

    def tap_tempo(self) -> str:
        r = self._live("POST", "/api/tempo", {"action": "tap"})
        return f"tap: {r['bpm']:.1f} BPM" if r.get("bpm") else "tap noted (one more tap sets the tempo)"

    def set_tempo_source(self, source: str, save: bool = False) -> str:
        r = self._live("POST", "/api/tempo", {"action": "source", "source": source, "save": save})
        return _dump({**r["status"], **({"saved": r["backup"]} if save else {})})

    def set_tempo_params(self, params_yaml: str, save: bool = False) -> str:
        changes = _yaml(params_yaml, "tempo settings")
        r = self._live("POST", "/api/tempo", {"action": "params", "params": changes, "save": save})
        return _dump({"params": r["params"], **({"saved": r["backup"]} if save else {})})

    def set_standby(self, on: bool, slot: int | None = None) -> str:
        """v27 STANDBY key: on plays a standby slot's scene (None = the default slot) over the show; off fades back."""
        body: dict[str, Any] = {"action": "set", "on": bool(on)}
        if slot is not None:
            body["slot"] = int(slot)
        r = self._live("POST", "/api/standby", body)
        tail = " (MASTER is off: dark until it's back on)" if r.get("standby_needs_master") else ""
        tail += " · DRUM suspended" if r.get("drum_suspended") else ""
        return r["result"] + tail

    def save_standby_settings(self, slots: Any = None, default: int | None = None, fade_in: float | None = None,
                              fade_out: float | None = None, on_exit: str | None = None,
                              startup: str | None = None) -> str:
        """v27: the running rig's STANDBY settings (refused under gig lock)."""
        changes: dict[str, Any] = {}
        if isinstance(slots, str):
            slots = _yaml(slots, "standby slots")
        for k, v in (("slots", slots), ("default", default), ("fade_in", fade_in), ("fade_out", fade_out),
                     ("on_exit", on_exit), ("startup", startup)):
            if v is not None:
                changes[k] = v
        if not changes:
            raise StoreError("no standby settings given")
        r = self._live("POST", "/api/standby", {"action": "settings", "settings": changes})
        c = r["config"]
        slots_txt = ", ".join(f"{i}. {x['name']}" for i, x in enumerate(c["slots"], 1))
        return (f"saved (backup {r['backup']}): {slots_txt}; default {c['default']}, fade in {c['fade_in']:g} s / out "
                f"{c['fade_out']:g} s, on exit {c['on_exit']}, start-up {c['startup']}")

    def set_drum(self, on: bool) -> str:
        """v11 DRUM mode (rule 2): on = drum lights dark but for drum hits, excluded lights keep the look."""
        v = self._live("POST", "/api/drum", {"action": "set", "on": bool(on)})  # v12: /api/control isn't Claude's
        tail = "" if v.get("master") else " (MASTER is off: no drum flash until it's back on)"
        return f"DRUM {'on' if v.get('drum') else 'off'}{tail}"

    # v12: the MIDI Seen list
    def list_midi_seen(self, filter: str = "", group: str = "") -> str:  # noqa: A002 - the API's word
        q = {"group": group}
        for part in [p.strip() for p in (filter or "").split(",") if p.strip()]:  # "device=TD-25, channel=10, unmapped"
            k, _, v = part.partition("=")
            if v:
                q[k.strip()] = v.strip()
            elif k in ("mapped", "unmapped", "tagged"):
                q["state"] = k
        from urllib.parse import urlencode

        r = self._live("GET", "/api/midi/seen?" + urlencode({k: v for k, v in q.items() if v}))
        keys = ("id", "port", "type", "channel", "number", "note", "count", "value", "to", "names", "group", "tag")
        rows = [{k: x[k] for k in keys if x.get(k) not in (None, "", {})} for x in r["rows"][:200]]
        return _dump({"rows": rows, "groups": {k: {"name": g["name"], "colour": g["colour"], "rules": g["rules"]}
                                               for k, g in r["groups"].items()}, "total": r["total"]})

    def tag_midi_seen(self, id: str, name: str = "", role: str = "", map: str = "", group: str = "") -> str:  # noqa: A002
        body = {"action": "tag", "id": id, "name": name, "role": role, "map": map, "group": group}
        r = self._live("POST", "/api/midi/seen", body)
        made = (f": input {r['input']}" if r.get("input") else "") + (f" -> {r['action']}" if r.get("action") else "")
        return f"tagged {id}{made}"

    def clear_midi_seen(self, what: str = "row", id: str = "", group: str = "") -> str:  # noqa: A002
        r = self._live("POST", "/api/midi/seen", {"action": "clear", "what": what, "id": id or None, "group": group or None})
        return f"cleared {r['cleared']} row(s); {r['total']} left (mappings, groups and tags are kept)"

    def save_midi_group(self, name: str, colour: str = "", rules: Any = None, label: str = "", mute: bool | None = None) -> str:
        r = self._live("POST", "/api/midi/seen", {"action": "save_group", "group": name, "name": label, "colour": colour,
                                                  "rules": rules, "mute": mute})
        return f"saved group {r['group']} (backup {r['backup']})"

    def delete_midi_group(self, name: str) -> str:
        r = self._live("POST", "/api/midi/seen", {"action": "delete_group", "group": name})
        return f"deleted group {name} (backup {r['backup']}); its rows go back to the rules"

    # v21: MIDI out gear, stored messages, device profiles, Override panels
    def list_midi_outputs(self) -> str:
        try:
            v = self._call("GET", "/api/midi_out")
        except Offline:
            return self.local.read_text("outputs", "") if self.local.path("outputs", "").exists() else "no MIDI out gear"
        keep = ("id", "name", "port", "channel", "profile", "online")
        gear = [{**{k: g[k] for k in keep if g.get(k) not in (None, "")},
                 "messages": [{k: m[k] for k in ("id", "name", "label", "parts", "count") if m.get(k)} for m in g["messages"]]}
                for g in v["gear"]]
        return _dump({"gear": gear, "warnings": v.get("warnings") or []})

    def save_midi_output(self, gear: str, message: str = "", value_yaml: str = "{}") -> str:
        value = _yaml(value_yaml, "gear" if not message else "message")
        if message:
            body = {"action": "put_message", "gear": gear, "message": message, "value": value}
            local = lambda: self.local.put_midi_output(gear, message, value)  # noqa: E731
        else:
            body = {"action": "put_gear", "gear": gear, "value": value}
            local = lambda: self.local.put_gear(gear, value)  # noqa: E731
        return self._write("POST", "/api/midi_out", body, local)

    def rename_midi_output(self, old: str, new: str) -> str:
        return self._write("POST", "/api/midi_out", {"action": "rename", "old": old, "new": new},
                           lambda: self.local.rename_midi_output(old, new))

    def delete_midi_output(self, gear: str, message: str = "") -> str:
        if message:
            return self._write("POST", "/api/midi_out", {"action": "delete_message", "gear": gear, "message": message},
                               lambda: self.local.delete_midi_output(gear, message))
        return self._write("POST", "/api/midi_out", {"action": "delete_gear", "gear": gear},
                           lambda: self.local.delete_gear(gear))

    def list_device_profiles(self) -> str:
        v = self._live("GET", "/api/midi_out")
        return _dump({"profiles": v["profiles"]})

    def save_device_profile(self, value_yaml: str) -> str:
        value = _yaml(value_yaml, "device profile")
        r = self._live("POST", "/api/midi_out", {"action": "save_profile", "value": value})
        return f"saved profile {r.get('profile', value.get('id', ''))} to this laptop's profiles"

    def send_midi_output(self, ref: str) -> str:
        r = self._live("POST", "/api/midi_out", {"action": "send", "gear": ref})
        return f"sent {ref}: {r['result']}"

    def get_panels(self) -> str:
        p = self.local.path("panels", "")
        return p.read_text(encoding="utf-8") if p.exists() else "no Override panels (panels.yaml)"

    def save_panel(self, id: str, value_yaml: str) -> str:  # noqa: A002 - the API's word
        value = _yaml(value_yaml, "panel")
        p = self.local.path("panels", "")
        data = (yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None) or {}
        data.setdefault("panels", {})
        data["panels"][id] = value
        return self._write("PUT", "/api/store/panels", {"data": data}, lambda: self.local.put("panels", "", data))

    def set_drum_exclude(self, fixtures: Any) -> str:
        """v12 8: lights left out of DRUM mode (fixture ids / groups / kinds); [] = none."""
        if isinstance(fixtures, str):
            fixtures = [f.strip() for f in fixtures.split(",") if f.strip()]
        r = self._live("POST", "/api/drum", {"action": "settings", "settings": {"exclude": list(fixtures or [])}})
        return (f"saved (backup {r.get('backup')}): left out of DRUM mode: {', '.join(r['excluded']) or 'none'}; "
                f"{len(r['drum_lights'])} drum lights")

    def set_autopilot(self, darkness: float | None = None, look: str = "", hold: str = "", on: bool | None = None,
                      drum_mode: bool | None = None, between_look: bool | None = None) -> str:
        out = []
        if on is not None:  # #104: start / stop (refused under gig lock, like the other Autopilot controls)
            out.append(self._live("POST", "/api/autopilot/power", {"on": bool(on)})["result"])
        mode: dict[str, Any] = {}
        if drum_mode is not None:  # G7
            mode["drum_mode"] = bool(drum_mode)
        if between_look is not None:
            mode["between_look"] = bool(between_look)
        if mode:
            out.append(self._live("POST", "/api/autopilot/mode", mode)["result"])
        if look or hold:  # v15 Looks: hold a saved look / exit / change the hold mode
            out.append(self._live("POST", "/api/autopilot/look", {"look": look, "hold": hold})["result"])
        if darkness is not None:
            r = self._live("POST", "/api/darkness", {"value": darkness})
            back = " (Auto darkness is off: back to Manual)" if r.get("dropped") else ""
            out.append(f"darkness {r['darkness']:g} % (eases in over the look's fade; holds until the next set change){back}")
        if not out:
            raise StoreError("give on, drum_mode, between_look, darkness, look or hold")
        return "; ".join(out)

    def set_darkness(self, mode: str | None = None, mn: float | None = None, mx: float | None = None,
                     time_at_max: float | None = None, hold_s: float | None = None, value: float | None = None,
                     set: str | None = None) -> str:
        given = {k: v for k, v in (("mode", mode), ("min", mn), ("max", mx), ("time_at_max", time_at_max),
                                   ("hold_s", hold_s), ("value", value)) if v is not None}
        if not given:
            raise StoreError("give a mode, markers or a value")
        if set:
            r = self._live("POST", "/api/darkness/set", {"set": set, "value": given})
            return f"saved (backup {r['backup']}): {set} darkness {_dump(given).strip()}"
        r = self._live("POST", "/api/darkness", given)
        if r["mode"] == "auto":
            return (f"darkness Auto: {r['min']:g}-{r['max']:g} %, {r['time_at_max']:g} % of the time at Max, "
                    f"hold {r['hold_s']:g} s (now {r['now']:g} %)")
        return f"darkness Manual {r['darkness']:g} % (eases in over the look's fade; holds until the next set change)"

    def set_set_darkness(self, set: str, value: float | None) -> str:
        r = self._live("POST", "/api/darkness/set", {"set": set, "value": value})
        return f"saved (backup {r['backup']}): {set} darkness {'cleared' if value is None else f'{value:g} %'}"

    def play_palette(self, palette: str) -> str:
        r = self._live("POST", "/api/autopilot/palette", {"palette": palette, "play": True})
        return r.get("message", "ok")

    # ---- v8 FX settings (the Autopilot page's long-press panel)

    def get_fx(self, item: str = "", palette: str = "") -> str:
        return _dump(self._live("POST", "/api/autopilot/fx", {"action": "get", "item": item, "palette": palette or None}))

    def save_fx(self, item: str = "", overrides_yaml: str = "{}", palette: str = "") -> str:
        ov = _yaml(overrides_yaml or "{}", "FX settings")
        action = "save" if ov else "reset"
        r = self._live("POST", "/api/autopilot/fx", {"action": action, "item": item, "palette": palette or None,
                                                     "overrides": ov})
        it = r["item"]
        return (f"saved (backup {r['backup']}): {it['label']} priority {it['priority']}, darkness {it['darkness']}"
                + (f", settings {it['overrides']}" if it.get("overrides") else ", defaults"))

    def set_fx_priority(self, item: str = "", priority: int | None = None, palette: str = "") -> str:
        r = self._live("POST", "/api/autopilot/fx", {"action": "priority", "item": item, "palette": palette or None,
                                                     "priority": priority})
        return f"{palette or item}: priority {r['priority']}{' (excluded)' if r['priority'] == 0 else ''} (backup {r['backup']})"

    def set_fx_size(self, fx: Any, size: str | float = "master") -> str:
        r = self._live("POST", "/api/autopilot/fx", {"action": "size", "items": fx if isinstance(fx, list) else [fx],
                                                     "size": size})
        what = "Master" if r["size"] == "master" else f"{float(r['size']):g} m"
        if not r["fx"]:
            return "every shape Move FX already follows Master: nothing changed"
        return f"{', '.join(r['fx'])}: size {what} (backup {r['backup']})"

    def duplicate_fx(self, item: str, name: str = "") -> str:
        r = self._live("POST", "/api/autopilot/fx", {"action": "duplicate", "item": item, "name": name or None})
        return f"made {r['id']} ({r['item']['label']}), a copy of {item} with its settings (backup {r['backup']})"

    def delete_fx(self, item: str) -> str:
        r = self._live("POST", "/api/autopilot/fx", {"action": "delete", "item": item})
        return f"deleted {item} (backup {r['backup']})"

    def exclude_palette(self, palette: str, excluded: bool = True) -> str:
        r = self._live("POST", "/api/autopilot/palette", {"palette": palette, "excluded": excluded})
        return (f"palette {palette} {'left out of' if excluded else 'back in'} the autopilot's picks "
                f"(backup {r['backup']}); excluded now: {', '.join(r['excluded']) or 'none'}")

    def save_autopilot_settings(self, rig: str, yaml_text: str = "{}", timing: str | None = None,
                                layers: dict[str, Any] | None = None, between: dict[str, Any] | None = None) -> str:
        from .autopilot import merge_settings

        data = _yaml(yaml_text or "{}", "autopilot settings")
        for k, v in (("timing", timing), ("layers", layers), ("between", between)):
            if v is not None:
                data[k] = v
        if not data:
            raise StoreError("no autopilot settings given")
        if set(data) == {"move_master"} and isinstance(data["move_master"], dict):  # v22: live, works under gig lock
            r = self._live("POST", "/api/autopilot/move_master", data["move_master"])
            return f"Move FX master size {r['size_m']:g} m (default throw {r['default_throw_m']:g} m)"
        if rig not in self.local.names("rig"):
            raise StoreError(f"no rig {rig!r} (rigs: {', '.join(self.local.names('rig'))})")
        cur = self.local.read("rig", rig)
        if "excluded_palettes" in data:  # v12 8: shorthand for palette_settings priority 0
            data = self._palette_exclusions(data, cur.get("autopilot") or {})
        try:
            cur["autopilot"] = merge_settings(cur.get("autopilot"), data)
        except ConfigError as e:
            raise StoreError(str(e)) from e
        return self._write("PUT", f"/api/store/rig/{rig}", {"data": cur}, lambda: self.local.put("rig", rig, cur))

    def _palette_exclusions(self, data: dict[str, Any], cur: dict[str, Any]) -> dict[str, Any]:
        from .palettes import CURATED

        names = data.pop("excluded_palettes")
        if isinstance(names, str):
            names = [names]
        if not isinstance(names, list):
            raise StoreError("excluded_palettes is a list of palette names, e.g. [gold, nrl_bears]")
        known = set(CURATED) | set((self.local.read("palettes") or {}).get("palettes") or {})
        unknown = [n for n in names if n not in known]
        if unknown:
            raise StoreError(f"no palette {', '.join(map(repr, unknown))} (palettes: {', '.join(sorted(known))})")
        ps = {**(cur.get("palette_settings") or {}), **(data.get("palette_settings") or {})}
        for n in names:
            old = dict(ps.get(n) or {})
            if old.get("priority", 3) != 0:
                old.update(restore=old.get("priority", 3), priority=0)
            ps[n] = old
        return {**data, "palette_settings": ps}

    def generate(self, kind: str, settings_yaml: str) -> str:
        b = {**_yaml(settings_yaml or "{}", "generator settings"), "kind": kind}
        r = self._live("POST", "/api/generate", b)
        return _dump({k: r[k] for k in ("seed", "scenes", "shows", "backup")})

    def list_presets(self) -> str:
        return _dump(self._live("GET", "/api/presets"))

    def save_preset(self, name: str, yaml_text: str) -> str:
        d = _yaml(yaml_text, "preset")
        body = {"action": "put", "id": name, "name": d.get("name"), "tags": d.get("tags"), "pick": d.get("pick", d)}
        return self._write("POST", "/api/store/preset", body, lambda: self._save_preset_offline(name, body))

    def _save_preset_offline(self, name: str, body: dict) -> str:
        data = self.local.read("presets")
        data.setdefault("presets", {})[name] = {k: v for k, v in (("name", body["name"] or name), ("tags", body["tags"] or []),
                                                                  ("pick", body["pick"]))}
        return self.local.put("presets", "", data)

    # ------------------------------------------------------------------ layout (v4)

    def _rig_name(self, rig: str = "") -> str:
        if rig:
            return rig
        names = self.local.names("rig")
        return "full" if "full" in names else names[0]

    def get_layout(self, rig: str = "") -> str:
        try:
            if not rig:
                return _dump(self._call("GET", "/api/layout"))
        except Offline:
            pass
        from .layout import layout_view

        name = self._rig_name(rig)
        r = load_rig(self.shows / "rigs" / f"{name}.yaml", load_patch(self.shows / "fixtures.yaml"))
        return _dump({"rig": name, **layout_view(r)})

    def set_layout(self, positions_yaml: str, rig: str = "") -> str:
        positions = _yaml(positions_yaml, "positions")
        if rig:  # a named rig: straight to its file (the running rig picks it up on its next reload)
            return f"saved to rigs/{rig}.yaml (backup {self._set_layout_offline(rig, positions)})"
        return self._write("POST", "/api/layout/positions", {"positions": positions},
                           lambda: self._set_layout_offline(self._rig_name(), positions))

    def _set_layout_offline(self, rig: str, positions: dict) -> str:
        from .layout import merge_positions

        r = load_rig(self.shows / "rigs" / f"{rig}.yaml", load_patch(self.shows / "fixtures.yaml"))
        data = self.local.read("rig", rig)
        data["layout"] = merge_positions(r, data.get("layout"), positions)
        return self.local.put("rig", rig, data, f"place {', '.join(sorted(positions))} on rig {rig}")

    def list_outputs(self) -> str:
        try:
            return _dump(self._call("GET", "/api/routing"))
        except Offline:
            from .rig import routing_problems

            name = self._rig_name()
            r = load_rig(self.shows / "rigs" / f"{name}.yaml", load_patch(self.shows / "fixtures.yaml"))
            return _dump({"rig": name, "outputs": r.outputs, "universes": r.universes, "problems": routing_problems(r),
                          "note": "the engine isn't running: no live stats"})

    def set_output(self, index: int, driver: str = "", port: str = "", universe: int | None = None, mac: str = "",
                   alias: str = "", break_method: str = "", break_us: float | None = None, mab_us: float | None = None,
                   fps: float | None = None, channels: str = "") -> str:
        if mac:  # a wireless node: its universe is set on the node itself
            if universe is None:
                raise StoreError("a node needs universe")
            return self.assign_node(mac, alias or mac, universe)
        ch: int | str | None = int(channels) if channels.isdigit() else (channels or None)
        given = (("driver", driver), ("port", port), ("universe", universe), ("alias", alias),
                 ("break_method", break_method), ("break_us", break_us), ("mab_us", mab_us), ("fps", fps), ("channels", ch))
        changes = {k: v for k, v in given if v not in ("", None)}
        r = self._live("POST", "/api/routing/output", {"index": index, "set": changes})
        notes = "; ".join(r.get("notes") or [])  # outputs are rebuilt live
        return f"saved (backup {r['backup']})" + (f". {notes}" if notes else "")

    def run_test_pattern(self, pattern: str, universe: int | None = None, output: int | None = None, fixture: str = "",
                         channel: int | None = None, value: int | None = None, dwell_s: float | None = None,
                         timeout_s: float | None = None, patched_only: bool = False, role: str = "") -> str:
        body = {"pattern": pattern, "universe": universe, "output": output, "fixture": fixture, "channel": channel,
                "value": value, "dwell_s": dwell_s, "timeout_s": timeout_s, "patched_only": patched_only, "role": role}
        r = self._live("POST", "/api/test/run", {k: v for k, v in body.items() if v not in (None, "")})
        return _dump({"running": r["test"], "note": "stop it with stop_test_pattern (or it stops itself at timeout_s)"})

    def fault_find(self, action: str = "start", answer: str = "", fixture: str = "") -> str:
        r = self._live("POST", "/api/faultfind", {"action": action, "answer": answer, "fixture": fixture})
        keep = ("stage", "step", "number", "of", "instruction", "answers", "test", "test_allowed", "flag", "outcome",
                "running", "cycle")
        out = {k: r[k] for k in keep if r.get(k) not in (None, "", [])}
        if r.get("stage") == "done":
            out["summary"] = r["summary"]
        return _dump(out)

    def check_outputs(self) -> str:
        r = self._live("GET", "/api/outputs/check")["outputs"]
        if not r:
            return "no USB DMX (Open) outputs in this rig: the checks are for FTDI interfaces"
        return _dump(r)

    def test_output_methods(self, output: int, save_step: int = 0) -> str:
        """Run the break-method cycle on an Open DMX output and wait for it; or save_step N afterwards."""
        if save_step:
            r = self._live("POST", "/api/cycle/save", {"output": output, "step": save_step})
            return _dump({"saved": r["saved"]})
        c = self._live("POST", "/api/cycle/start", {"output": output})["cycle"]
        end = time.monotonic() + c["step_s"] * c["of"] + 15
        last = None
        while time.monotonic() < end:
            time.sleep(0.5)
            c = self._live("GET", "/api/cycle")["cycle"]
            last = c
            if c["state"] != "running":
                break
        out = {k: last[k] for k in ("state", "result", "steps", "original")} if last else c
        if out.get("state") == "no_response":
            out["note"] = ("no step was confirmed: the output is back as it was. If the band saw one work, "
                           "call again with save_step = its number (1-based, from steps).")
        return _dump(out)

    def stop_test_pattern(self) -> str:
        r = self._live("POST", "/api/test/stop", {"why": "stopped by Claude"})
        return "stopped: normal output is back" if r["stopped"] else "no test pattern was running"

    def monitor_dmx(self, universe: int = 0, output: str = "", channels: str = "") -> str:
        """What one interface really sent on a universe: stats and channel values with names."""
        import base64

        q = f"/api/frame?u={int(universe)}" + (f"&out={output}" if output != "" else "")
        v = self._live("GET", q)
        names = {int(k): n for k, n in self._live("GET", f"/api/monitor/channels?u={int(universe)}").items()}
        out: dict[str, Any] = {k: v[k] for k in ("universe", "out", "source", "no_frames", "stats")}
        if v.get("frame"):
            frame = base64.b64decode(v["frame"])
            want = _channel_list(channels) or sorted(set(names) | {i + 1 for i, x in enumerate(frame) if x})
            out["channels"] = {c: {"value": frame[c - 1], "name": names.get(c, "")} for c in want if 1 <= c <= 512}
            out["non_zero"] = sum(1 for x in frame if x)
        else:
            out["channels"] = {}
            out["note"] = "this interface hasn't sent a frame on this universe: nothing is going out"
        return _dump(out)

    def monitor_midi(self, direction: str = "in", n: int = 50, port: str = "", channel: int = 0, type: str = "",
                     unmapped_only: bool = False) -> str:
        qs = f"dir={direction}&n={int(n)}&unmapped={'1' if unmapped_only else '0'}"
        if port:
            qs += f"&port={urllib.parse.quote(port)}"
        if channel:
            qs += f"&channel={int(channel)}"
        if type:
            qs += f"&type={urllib.parse.quote(type)}"
        rows = self._live("GET", f"/api/monitor/midi?{qs}")
        status = self._live("GET", "/api/monitor/status")
        keep = ("time", "port", "channel", "type", "number", "note", "value", "input", "roles", "result")
        return _dump({"events": [{k: r[k] for k in keep} for r in rows], "ports_in": status["midi_in"],
                      "ports_out": status["midi_out"], "rates": status["rates"], "energy": status["energy"]})

    def list_devices(self) -> str:
        r = self._live("GET", "/api/devices/list")
        r["interfaces"] = r.pop("devices", [])  # v19: interfaces (set up by hand) and our nodes (no setup) apart
        if not r.get("scanning"):
            r["note"] = "the engine runs in simulator mode: no hardware is scanned"
        return _dump(r)

    def set_device(self, device: str, alias: str = "", universe: int | None = None, driver: str = "", use: bool = True,
                   din_out: str = "") -> str:
        body = {"id": device, "alias": alias or None, "universe": universe, "driver": driver or None, "use": use,
                "din_out": din_out or None}
        r = self._live("POST", "/api/devices/set", body)
        notes = "; ".join(r.get("notes") or [])
        return f"saved (backup {r['backup']})" + (f". {notes}" if notes else "")

    def delete_fixture(self, fixture: str) -> str:
        notes: list[str] = []
        r = self._write("POST", "/api/store/fixture/remove", {"id": fixture}, lambda: self.local.remove_fixture(fixture, notes))
        return r + (". " + "; ".join(notes) if notes else "")  # offline: what came out of the MIDI maps (v26 A1)

    def get_alerts(self) -> str:
        return _dump(self._live("GET", "/api/alerts"))

    def set_alert_sound(self, sound: str) -> str:
        """G11: Alerts › Sound: off / critical (no DMX out, MAIN lost, a node offline > 30 s) / all."""
        r = self._live("POST", "/api/alerts", {"action": "sound", "sound": sound})
        return f"alert sound {r.get('sound', sound)}"

    def mute_alert(self, device: str, on: bool = True) -> str:
        """G11: mute (on) / unmute one device's alerts for this rig (by name or alert id, e.g. node:E8:F6:0A:98:EF:94)."""
        r = self._live("POST", "/api/alerts", {"action": "mute_device", "device": device, "on": bool(on)})
        return f"{device} alerts {'muted' if on else 'unmuted'} (muted now: {', '.join(r.get('muted') or []) or 'none'})"

    def list_inputs(self) -> str:
        try:  # v15: with the engine running, each input with its Does (what it drives) and the Does item ids
            r = self._call("GET", "/api/inputs")
            rows = [{k: i.get(k) for k in ("id", "name", "device", "describe", "roles", "does", "count_tonight",
                                            "count_total", "last_heard_s", "first_seen")} for i in r["inputs"]]
            devices = {d["id"]: {"name": d["name"], "layout": d.get("layout", "grid")} for d in r.get("devices") or []}
            return _dump({"inputs": rows, "devices": devices, "does_items": [d["id"] for d in r.get("does_items") or []]})
        except Offline:
            return self.local.read_text("inputs") if (self.shows / "inputs.yaml").exists() else "no inputs.yaml yet"

    def set_input_does(self, input: str, does: Any) -> str:  # noqa: A002 - the API's word (a list of items)
        items = [{"id": x} if isinstance(x, str) else dict(x) for x in does]
        r = self._live("POST", "/api/midi/does", {"input": input, "does": items})
        return f"saved (backup {r['backup']}): {input} does {', '.join(x['id'] for x in items) or 'nothing'}"

    def list_raw_mappings(self) -> str:
        """v26 A1 (#85): MIDI map entries tied to a raw message, not a named input."""
        try:
            rows = self._call("GET", "/api/inputs").get("raw") or []
        except Offline:
            rows = [{"key": {k: m[k] for k in ("type", "channel", "number", "port", "address") if k in m},
                     "action": m.get("action"), "fixtures": m.get("fixtures") or []}
                    for m in self.local.raw_mappings("default")]
        return _dump(rows) if rows else "no raw MIDI mappings: every entry names an input"

    def edit_raw_mapping(self, action: str, type: str, channel: int = 0, number: int = 0, address: str = "",  # noqa: A002
                         port: str = "", fixtures: Any = None) -> str:
        key = {"type": type, "channel": channel, "number": number, "port": port, "address": address}
        try:
            r = self._call("POST", "/api/midi/raw", {"action": action, "key": key, "fixtures": fixtures})
            return f"saved (backup {r['backup']}): {r['done']}"
        except Offline:
            out: list[str] = []

            def change() -> str:
                bid, done = self.local.edit_raw_mapping("default", action, key, fixtures)
                out.append(done)
                return bid

            bid = self._offline(change)
            return f"saved to the show files (backup {bid}): {out[0] if out else action}; the engine isn't running"

    def list_points(self) -> str:
        """v26 B3: the show-wide points (points.yaml) with each head's aim, the zones, safe park, warnings; and any
        legacy per-rig points not moved yet."""
        try:
            v = self._call("GET", "/api/points/show")
        except Offline:
            from .rig import load_rig
            from .showpoints import view

            v = view(load_rig(self.shows / "rigs" / f"{self._rig_name()}.yaml", load_patch(self.shows / "fixtures.yaml")))
        legacy = {r: pts for r in self.local.names("rig") if (pts := self.local.read("rig", r).get("positions"))}
        if not v["points"] and not legacy:
            return "no points yet (3D Setup > Points & zones: + Add or Starter set; or save_point)"
        out: dict[str, Any] = {"points": {p["id"]: {k: p[k] for k in ("name", "at", "tags", "fine", "fallback", "aims")}
                                          for p in v["points"] if p["shared"]},
                               "zones": v["zones"], "safe_park": v["safe_park"], "heads": v["heads"]}
        if v["warnings"]:
            out["warnings"] = v["warnings"]
        offer = v.get("restore_places") if "restore_places" in v else self.local.point_places_backup()
        if offer:  # G10 (#100): restore_point_places puts them back
            out["restore_places"] = offer
        if legacy:
            out["legacy_rig_points"] = legacy
        return _dump(out)

    def restore_point_places(self, backup: str = "") -> str:
        """G10 (#100): points sharing one place get their places back from a backup where they were apart (the newest,
        or `backup`). Only those points' x / y / z change."""
        try:
            r = self._call("POST", "/api/points/show", {"action": "restore_places", "backup": backup})
            return f"saved (backup {r['backup']}): point places restored"
        except Offline:
            bid = self._offline(lambda: self.local.restore_point_places(backup or None))
            return f"saved to the show files (backup {bid}): point places restored; the engine isn't running"

    def migrate_points(self) -> str:
        """v26 B3: the points migration's report - what it did (stored in points.yaml), or a read-only preview."""
        doc = self.local.points_doc()
        if doc.get("migration"):
            m = doc["migration"]
            return _dump({"migrated": m.get("date"), "report": m.get("report") or []})
        r = self.local.migrate_points(self._rig_name(), dry_run=True)
        return _dump({"preview (nothing written; it runs when the app next starts)": r["report"]})

    def starter_points(self) -> str:
        r = self._live("POST", "/api/points/show", {"action": "starter"})
        if not r["added"]:
            return "the starter points are all there already"
        return f"added {', '.join(r['added'])} (backup {r['backup']})"

    def test_point(self, name: str) -> str:
        r = self._live("POST", "/api/points/show", {"action": "test", "id": name})
        return "heads at " + name + ": " + ", ".join(f"{f} ({a['by']})" for f, a in r["aims"].items())

    def save_input(self, device: str, name: str, value_yaml: str, device_info_yaml: str = "") -> str:
        if not device:
            raise StoreError("save_input needs device (the device id the input belongs to, e.g. td25)")
        value = _yaml(value_yaml, "input")
        info = _yaml(device_info_yaml, "device info") if device_info_yaml.strip() else None
        body = {"action": "put", "device": device, "name": name, "value": value, "device_info": info}
        return self._write("POST", "/api/store/input", body, lambda: self.local.put_input(device, name, value, info))

    def rename_input(self, name: str, new_name: str) -> str:
        return self._write("POST", "/api/store/input", {"action": "rename", "name": name, "new_name": new_name},
                           lambda: self.local.rename_input(name, new_name))

    def list_head_zones(self) -> str:
        out = {r: z for r in self.local.names("rig") if (z := self.local.read("rig", r).get("head_zones"))}
        return _dump(out) if out else "no exclusion zones yet (Heads page: Zones, then draw on a head's pad)"

    def save_head_zone(self, rig: str, head: str, zone_yaml: str, scope: str = "head", old_name: str = "") -> str:
        zone = _yaml(zone_yaml, "zone")
        body = {"action": "put", "rig": rig, "head": head, "zone": zone, "scope": scope, "old_name": old_name or None}
        return self._write("POST", "/api/store/zone", body,
                           lambda: self.local.put_head_zone(rig, head, zone, scope, old_name or None))

    def delete_head_zone(self, rig: str, head: str, name: str, scope: str = "head") -> str:
        body = {"action": "delete", "rig": rig, "head": head, "name": name, "scope": scope}
        return self._write("POST", "/api/store/zone", body, lambda: self.local.delete_head_zone(rig, head, name, scope))

    def set_head_limits(self, fixture: str, pan: Any = None, tilt: Any = None, rig: str = "") -> str:
        body = {"rig": rig or None, "fixture": fixture, "pan": pan, "tilt": tilt}  # none: the running rig
        return self._write("POST", "/api/store/head_limits", body,
                           lambda: self.local.put_head_limits(self._rig_name(rig), fixture, pan, tilt))

    # ------------------------------------------------------------------ v10 intensity curves

    def list_curves(self) -> str:
        return _dump(self._live("GET", "/api/curves"))

    def set_curve(self, type: str, which: str, curve: Any) -> str:  # noqa: A002 - the API's word
        r = self._live("POST", "/api/curves", {"type": type, "which": which, "curve": curve, "scope": "type"})
        return f"saved (backup {r['backup']}): {type} {which} curve {r['light_curve' if which == 'light' else 'output_curve']}"

    def set_min_on(self, type: str, value: float) -> str:  # noqa: A002
        r = self._live("POST", "/api/curves", {"action": "set_min_on", "type": type, "value": value})
        return f"saved (backup {r['backup']}): {type} minimum on {r['min_on']} %"

    def set_fixture_look(self, fixture: Any = None, type: str = "", size: Any = None, shape: str = "") -> str:  # noqa: A002
        body = {"fixture": fixture or None, "type": type or None, "size": size, "cell": shape or None}
        r = self._live("POST", "/api/layout/look", body)
        return f"saved (backup {r['backup']}): {r.get('type') or ', '.join(r.get('fixtures', []))} look {r['look']}"

    def fade_test(self, **kw: Any) -> str:
        return _dump(self._live("POST", "/api/fadetest", {k: v for k, v in kw.items() if v is not None}))

    def match(self, action: str, **kw: Any) -> str:
        body = {"action": action, **{k: v for k, v in kw.items() if v is not None}}
        return _dump(self._live("POST", "/api/curves/match", body))

    def calibration(self, action: str, **kw: Any) -> str:
        """v9 calibration wizard, on the running app only (it moves and lights the heads)."""
        try:
            r = self._call("POST", "/api/calibration", {"action": action, **{k: v for k, v in kw.items() if v is not None}})
        except Offline:
            return "the app isn't running: calibration needs the heads (start the app, then try again)"
        keep = ("stage", "marks", "aims", "skipped", "solved", "quick", "blocked", "room_zones", "safe_park", "warnings")
        heads = {h["id"]: {"mount": h["mount"], "calibrated": h["saved"] is not None,
                           **({"status": h.get("status"), "source": h["saved"].get("source", "wizard"),
                               "error_cm": h["saved"].get("error_cm"),
                               **({"error_deg": h["saved"]["error_deg"]} if h["saved"].get("error_deg") else {})}
                              if h["saved"] else {"status": "not_set"})} for h in r.get("heads", [])}
        return _dump({**{k: r[k] for k in keep if r.get(k)}, "heads": heads})

    def beam_match(self, action: str, head: str, **kw: Any) -> str:
        """v14 two-mark beam match, on the running app only (it lights and moves the head)."""
        body = {"action": action, "fixture": head or None, **{k: v for k, v in kw.items() if v is not None}}
        try:
            r = self._call("POST", "/api/calibration", {k: v for k, v in body.items() if v is not None})
        except Offline:
            return "the app isn't running: a beam match needs the head (start the app, then try again)"
        return _dump(r.get("beam_match") or {})

    def axis_set(self, action: str, head: str, **kw: Any) -> str:
        """v22 Axis set, on the running app only (it lights and moves the head)."""
        body = {"action": action, "fixture": head or None, **{k: v for k, v in kw.items() if v is not None}}
        try:
            r = self._call("POST", "/api/calibration", {k: v for k, v in body.items() if v is not None})
        except Offline:
            return "the app isn't running: an Axis set needs the head (start the app, then try again)"
        st = r.get("axis_set") or {}
        return _axis_line(st) + _dump(st)

    def head_jog(self, head: str, pan: int = 0, tilt: int = 0, step: str = "coarse", to_pan: float | None = None,
                 to_tilt: float | None = None, to_dmx: Any = None) -> str:
        """#107: jog the head being set up; returns the pad's readout (DMX, degrees, limited / held)."""
        body = {"action": "head_jog", "fixture": head, "pan": pan, "tilt": tilt, "step": step, "to_pan": to_pan,
                "to_tilt": to_tilt, "to_dmx": to_dmx}
        try:
            r = self._call("POST", "/api/calibration", {k: v for k, v in body.items() if v is not None})
        except Offline:
            return "the app isn't running: the jog needs the head (start the app, then try again)"
        return _readout_line(r.get("jog") or {}) + "\n" + _axis_line(r.get("axis_set") or {}).rstrip()

    def setup_status(self) -> str:
        """#107: the open head setup (Axis set / Beam match): head, touches, what's still needed, the pending solve."""
        try:
            r = self._call("POST", "/api/calibration", {"action": "status"})
        except Offline:
            return "the app isn't running: no head setup is open (start the app, then try again)"
        ax, bm = r.get("axis_set") or {}, r.get("beam_match") or {}
        out: dict[str, Any] = {"blocked": r.get("blocked"), "held": r.get("held")}
        if ax.get("head"):
            out["axis_set"] = ax
        if bm.get("head"):
            out["beam_match"] = bm
        if not ax.get("head") and not bm.get("head"):
            out["open"] = "none: axis_set_start {head} (from_ pose to re-touch one axis) or beam_match_start"
            if ax.get("touches"):
                out["kept_touches"] = ax["touches"]
        if ax.get("last_saved"):
            out["last_saved"] = ax["last_saved"]
        return _axis_line(ax) + _dump(out)

    def edit_head_pose(self, head: str, facing: float | None = None, tilt_zero: float | None = None,
                       pan_invert: bool = False, tilt_invert: bool = False) -> str:
        """#107: one direct change on a saved pose, backed up (undo_last_change puts it back)."""
        body = {"action": "edit_pose", "fixture": head, "facing": facing, "tilt_zero": tilt_zero,
                "pan_invert": pan_invert or None, "tilt_invert": tilt_invert or None}
        try:
            r = self._call("POST", "/api/calibration", {k: v for k, v in body.items() if v is not None})
        except Offline:
            return "the app isn't running: start it, then try again"
        return _dump(r.get("result") or {})

    def head_setup_place(self, head: str, x: float | None = None, y: float | None = None, z: float | None = None,
                         mount: str = "", stand: str = "") -> str:
        """#107 the wizard's Place and Mount steps: the head's measured place (m) and mount, or a stand preset."""
        if stand:
            return self.stands("apply_stand", fixture=head, stand=stand)
        if mount and mount not in ("upright", "hung", "side_l", "side_r"):
            raise ValueError("mount: upright, hung, side_l or side_r")
        if x is None and y is None and z is None and not mount:
            raise ValueError("give x, y, z (metres) and / or mount, or a stand")
        entry: dict[str, Any] = {}
        if x is not None or y is not None or z is not None:
            cur = self._live("GET", "/api/view3d").get("fixtures") or []
            at = list(next((f.get("place", {}).get("at") for f in cur if f.get("id") == head), None) or [0.0, 0.0, 0.0])
            for i, v in enumerate((x, y, z)):
                if v is not None:
                    at[i] = round(float(v), 3)
            entry["at"] = at
        if mount:
            entry.update(mount=mount, pose="hung" if mount == "hung" else "upright")
        r = self._live("POST", "/api/view3d/place", {"positions": {head: entry}})
        return f"{head}: " + ", ".join(f"{k} {v}" for k, v in entry.items()) + f" (backup {r['backup']})"

    def clear_calibration(self, heads: Any = "all", keep_position: bool = True, dry_run: bool = False) -> str:
        """v22: clear heads' poses through the running app (dry_run first says what it affects)."""
        try:
            r = self._call("POST", "/api/calibration", {"action": "clear_heads", "heads": heads,
                                                         "keep_position": keep_position, "dry_run": dry_run})
        except Offline:
            return "the app isn't running: start it, then try again"
        return _dump(r.get("result") or {})

    def stands(self, action: str, **kw: Any) -> str:
        """v22 stand presets, through the running app (this laptop's stands file is the app's)."""
        body = {"action": "stands" if action == "list" else action, **{k: v for k, v in kw.items() if v is not None}}
        try:
            r = self._call("POST", "/api/calibration", body)
        except Offline:
            return "the app isn't running: stands need it (start the app, then try again)"
        st = r.get("stands") or {}
        if action == "list":
            if not st.get("stands"):
                return "no stands yet: save one from a head with a pose (save_stand {name, head})"
            return _dump({k: {x: v[x] for x in ("type", "mount", "at", "face", "where", "date")}
                          for k, v in st["stands"].items()} | {"used by heads": st.get("used") or {}})
        res = r.get("result") or {}
        return _dump(res)

    def aim(self, fixture: str, x: float, y: float, z: float = 0.0) -> str:
        try:
            r = self._call("POST", "/api/aim", {"fixture": fixture, "x": x, "y": y, "z": z})
        except Offline:
            return "the app isn't running: aiming needs the heads"
        out = f"moved {', '.join(r['moved']) or 'nothing'}"
        if r["not_calibrated"]:
            out += f"; not calibrated (didn't move): {', '.join(r['not_calibrated'])}"
        if r["out_of_reach"]:
            out += f"; held at the nearest they can reach: {', '.join(r['out_of_reach'])}"
        return out

    def room_zones(self) -> str:
        try:
            r = self._call("GET", "/api/calibration")
        except Offline:
            return "the app isn't running"
        return _dump({"room_zones": r.get("room_zones") or [], "safe_park": r.get("safe_park", False)})

    def follow(self, x: float | None, y: float | None, z: float = 0.0) -> str:
        body: dict[str, Any] = {"clear": True} if x is None or y is None else {"x": x, "y": y, "z": z}
        try:
            r = self._call("POST", "/api/follow", body)
        except Offline:
            return "the app isn't running: Follow needs the heads"
        return f"Follow target {r['follow']} m" if r["follow"] else "Follow back on its path through the stage points"

    def point_action(self, action: str, name: str, **kw: Any) -> str:
        try:
            r = self._call("POST", "/api/store/point", {"action": action, "name": name, **kw})
        except Offline:
            return "the app isn't running: this needs the calibrated heads"
        spread = f", beams {r['spread_cm']} cm apart" if "spread_cm" in r else ""
        return f"point {name} at {r['at']} m{spread} (backup {r['backup']})"

    def save_point(self, rig: str, name: str, value_yaml: str) -> str:
        value = _yaml(value_yaml, "point")
        return self._write("POST", "/api/store/point", {"action": "put", "rig": rig, "name": name, "value": value},
                           lambda: self.local.put_point(rig, name, value))

    def list_backups(self) -> str:
        return _dump(self.local.backups(30)) or "no backups yet"

    def save_haze_settings(self, settings_yaml: str, rig: str = "") -> str:
        """Haze controller settings (levels %, seconds, auto_off_min, presets) into the rig's haze: block."""
        changes = _yaml(settings_yaml, "haze settings")
        if not rig:
            try:
                r = self._call("POST", "/api/haze/settings", {"changes": changes, "save": True})
                return f"saved (backup {r['backup']}) for rig {r['rig']}"
            except Offline:
                rig = self._rig_name()
        from .rig import haze_change

        data = self.local.read("rig", rig)
        data["haze"], _ = haze_change(dict(data.get("haze") or {}), changes)  # G4: long pulses need confirming
        return f"saved to rigs/{rig}.yaml (backup {self.local.put('rig', rig, data, f'haze settings for rig {rig}')})"

    def now_playing(self) -> str:
        s = self._live("GET", "/api/state")
        keep = {k: s[k] for k in ("describe", "master", "drum", "blackout", "gig_lock", "grand", "subs", "haze", "preview_s",
                                  "rig")}
        keep["held_heads"] = s.get("held_heads") or []  # H: heads held by test_point / aim (release_positions)
        sb = s.get("standby") or {}  # v27
        keep.update({k: sb.get(k) for k in ("standby", "standby_slot", "standby_scene", "standby_for_s", "drum_suspended")})
        keep["standby_name"] = sb.get("standby_name")
        b = self.build_check()
        keep["build"] = {"tools": b["tools"], "app": b["engine"]}
        if b.get("warning"):
            keep["build"]["warning"] = b["warning"]
        return _dump(keep)

    def forget_node(self, mac: str) -> str:
        r = self._live("POST", "/api/nodes/forget", {"mac": mac})
        return f"forgotten (backup {r['backup']})" if r.get("backup") else "forgotten (it wasn't in the rig file)"

    def set_node_midi_out(self, on: bool) -> str:
        r = self._live("POST", "/api/nodes/midi_out", {"on": on})
        return f"laptop MIDI out to the nodes {'on' if on else 'off'} (backup {r['backup']})"

    def node_health(self) -> str:  # v18: MIDI nodes add din_out, midi_out_sent, midi_out_dropped
        s = self._live("GET", "/api/state")
        outs = [{k: r.get(k) for k in ("output", "universe", "interface", "port", "state", "detail", "timing")}
                for r in self._live("GET", "/api/routing")["rows"] if r.get("timing")]
        carried: dict[str, list[int]] = {}
        for r in self._live("GET", "/api/routing")["rows"]:
            if r.get("node_mac"):
                carried.setdefault(r["node_mac"], []).append(r["universe"])
        return _dump({"nodes": s["nodes"], "universes_per_node_on_usb": carried,
                      "laptop_midi_out": s.get("node_midi_out", True), "forgotten": s.get("nodes_forgotten", []),
                      "usb_dmx": outs, "recent_alerts": s["alerts"],
                      # G3: USB arrive / remove (last 50), each node's last reset reason, the USB power check
                      "usb_events": s.get("usb_events", []), "reset_reasons": s.get("node_resets", []),
                      "usb_power": s.get("usb_power")})

    # ------------------------------------------------------------------ validate (dry run)

    def validate_scene(self, scene_yaml: str) -> str:
        data = _yaml(scene_yaml, "scene")
        patch = load_patch(self.shows / "fixtures.yaml")
        pal = folder_palettes(self.shows, patch)
        try:
            data = upgrade(data, "scene", "scene")
            sc = parse_scene_strict(data, patch, pal, data.get("name", "scene"))
            if sc.uses_intensity:  # rule 1: only rigs whose profile doesn't use MASTER on/off
                gated = [rp.stem for rp in sorted((self.shows / "rigs").glob("*.yaml"))
                         if load_rig(rp, patch).profile.master_gate]
                if gated:
                    return f"rejected: {sc.name} {INTENSITY_RULE1} (rig {', '.join(gated)})"
        except ConfigError as e:
            return f"rejected: {e}"
        return f"ok: {sc.name}, {len(sc.layers)} layers"

    # ------------------------------------------------------------------ write

    def save(self, kind: str, name: str, text: str) -> str:
        data = _yaml(text, kind)
        return self._write("PUT", f"/api/store/{kind}/{name}", {"data": data},
                           lambda: self.local.put(kind, name, data, f"claude: put {kind} {name}"))

    def delete(self, kind: str, name: str) -> str:
        return self._write("DELETE", f"/api/store/{kind}/{name}", {}, lambda: self.local.delete(kind, name))

    def duplicate(self, kind: str, src: str, dst: str) -> str:
        return self._write("POST", f"/api/store/{kind}/{src}/duplicate", {"to": dst},
                           lambda: self.local.duplicate(kind, src, dst))

    def save_entry(self, kind: str, section: str, name: str, value_yaml: str | None) -> str:
        value = None if value_yaml is None else yaml.safe_load(value_yaml)
        method = "DELETE" if value is None else "PUT"
        return self._write(method, f"/api/store/{kind}/{section}/{name}", {"value": value},
                           lambda: self.local.put_entry(kind, section, name, value))

    def save_fixture(self, entry_yaml: str) -> str:
        entry = _yaml(entry_yaml, "fixture")
        if not isinstance(entry, dict) or not entry.get("id"):
            raise StoreError("fixture needs an id")
        fid = str(entry["id"])
        place = {k: entry.pop(k) for k in ("mount", "facing") if k in entry}  # v14: a head's mount / facing (3D place)
        if "mount" in place:  # v23 A2: checked before anything is written (it used to save the patch, then refuse)
            self._check_mount_target(fid, entry.get("type"))
        if place and set(entry) <= {"id"}:  # only those: no patch change
            return self._place_note(fid, place, self.set_place3d({fid: place}))
        out = self._write("POST", "/api/store/fixture", {"entry": entry}, lambda: self.local.put_fixture(entry))
        if place:
            out += "; " + self._place_note(fid, place, self.set_place3d({fid: place}))
        return out

    def _check_mount_target(self, fid: str, type_key: Any = None) -> None:
        """A mount is for a moving head: pan / tilt, not a colour-only type."""
        data = self.local.read("fixtures")
        if type_key is None:
            type_key = next((f.get("type") for f in data.get("fixtures") or [] if f.get("id") == fid), None)
        t = (data.get("types") or {}).get(type_key)
        if t is None:
            raise StoreError(f"{fid}: no fixture with that id (give its type to add it)")
        roles = {c if isinstance(c, str) else c.get("role") for c in t.get("channels") or []}
        if "pan" not in roles or t.get("colour_only"):
            raise StoreError(f"{fid}: mount is for moving heads; {type_key} "
                             f"{'is colour only (rule 7)' if t.get('colour_only') else 'has no pan / tilt'}")

    @staticmethod
    def _place_note(fid: str, place: dict[str, Any], saved: str) -> str:
        """What changed (set_place3d's own text counts the rig's 3D places, which read as if nothing was saved)."""
        import re

        m = re.search(r"backup ([^)]+)\)", saved)
        what = ", ".join(f"{k} {v}" for k, v in place.items())
        return f"{fid}: {what} set" + (f" (backup {m.group(1)})" if m else "")

    def restore_backup(self, backup: str, file: str) -> str:
        return self._write("POST", "/api/store/restore", {"backup": backup, "file": file},
                           lambda: self.local.restore(backup, file))

    # ------------------------------------------------------------------ live (engine must be running)

    def undo_last_change(self) -> str:
        """Undo Claude's own last change (never one made at the laptop)."""
        try:
            r = self._call("POST", "/api/undo/claude", {})
            c = r["change"]
        except Offline:
            c = self._offline(self.local.undo)
        return f"undone: {c['note']} ({', '.join(c['files'])})"

    def preview_scene(self, scene: str, seconds: float = 10, step: int = 0) -> str:
        """`scene` is a scene name, or a whole scene in YAML (try it before saving). step: a step scene's
        step number (1 = first) to hold on."""
        body: dict[str, Any] = {"seconds": seconds}
        if step:
            body["step"] = int(step) - 1
        if "\n" in scene or ":" in scene:
            body["scene_data"] = _yaml(scene, "scene")
        else:
            body["scene"] = scene
        return self._live("POST", "/api/preview", body)["message"]

    # ------------------------------------------------------------------ step scenes, one step at a time (v4)

    def _step_op(self, op: str, scene: str, body: dict[str, Any]) -> str:
        b = {"op": op, "scene": scene, **body}

        def offline() -> str:
            s = self.local
            raw = body.get("step_ref")
            ref: int | str = raw if isinstance(raw, (int, str)) else 0
            if op == "add":
                return s.add_step(scene, body["step"], body.get("at"))
            if op == "update":
                return s.update_step(scene, ref, body.get("set"), body.get("timing"), bool(body.get("replace")))
            if op == "move":
                return s.move_step(scene, ref, int(body["to"]))
            return s.delete_step(scene, ref)

        return self._write("POST", "/api/steps/edit", b, offline)

    @staticmethod
    def _ref(step: str | int) -> int | str:
        return int(step) if isinstance(step, int) or str(step).isdigit() else str(step)

    def add_step(self, scene: str, step_yaml: str, at: int = 0) -> str:
        return self._step_op("add", scene, {"step": _yaml(step_yaml, "step"), "at": at or None})

    def update_step(self, scene: str, step: str | int, set_yaml: str = "", timing_yaml: str = "", replace: bool = False) -> str:
        body: dict[str, Any] = {"step_ref": self._ref(step), "replace": replace}
        if set_yaml.strip():
            body["set"] = _yaml(set_yaml, "set")
        if timing_yaml.strip():
            body["timing"] = _yaml(timing_yaml, "timing")
        if "set" not in body and "timing" not in body:
            raise StoreError("update_step needs set_yaml and/or timing_yaml")
        return self._step_op("update", scene, body)

    def move_step(self, scene: str, step: str | int, to: int) -> str:
        return self._step_op("move", scene, {"step_ref": self._ref(step), "to": int(to)})

    def delete_step(self, scene: str, step: str | int) -> str:
        return self._step_op("delete", scene, {"step_ref": self._ref(step)})

    # ------------------------------------------------------------------ v13: the 3D view

    def get_view3d(self, rig: str = "") -> str:
        """Stage, room, every light's 3D place (confirmed / seeded / calibrated / approximate), props, cameras, type
        figures and whether a 3D window is open."""
        try:
            v = self._call("GET", "/api/view3d" + (f"?rig={urllib.parse.quote(rig)}" if rig else ""))
            st = self._call("GET", "/api/state").get("view3d") or {}
        except Offline:
            from .place3d import aim_check, counts, placements, stage_size, type_figures

            r = load_rig(self.shows / "rigs" / f"{rig or self._rig_name()}.yaml", load_patch(self.shows / "fixtures.yaml"))
            pl = placements(r)
            from .stagecal import pose_warnings

            v = {"rig": r.name, "stage": stage_size(r), "room": r.room, "props": r.props, "counts": counts(pl),
                 "pose_warnings": pose_warnings(r), "aim_mismatch": [c for c in aim_check(r) if not c["ok"]],
                 "fixtures": [{"id": f.id, "place": pl[f.id]} for f in r.fixtures],
                 "types": {f.type.key: type_figures(f.type) for f in r.fixtures}}
            st = {}
        out = {"rig": v["rig"], "stage": v["stage"], "room": v["room"], "props": v["props"], "counts": v["counts"],
               "place3d": {f["id"]: {k: f["place"][k] for k in ("at", "pose", "face", "tilt", "flip", "confirmed", "seeded",
                                                                  "calibrated", "approximate", "source", "pose_mismatch")
                                         if k in f["place"]}
                           for f in v["fixtures"]},
               **({"warnings": v["pose_warnings"]} if v.get("pose_warnings") else {}),
               **({"aim_mismatch": v["aim_mismatch"]} if v.get("aim_mismatch") else {}),  # G10
               "types": {k: {x: t.get(x) for x in ("size_m", "beam_deg", "lens", "move_speed", "defaults")}
                         for k, t in v["types"].items()},
               "window_open": bool(st.get("open")), "cameras": st.get("cameras", {})}
        return _dump(out)

    def set_place3d(self, positions: Any, confirm: bool = False, rig: str = "") -> str:
        body = {"positions": _yaml(positions, "positions") if isinstance(positions, str) else positions,
                "confirm": confirm, "rig": rig or None}
        r = self._live("POST", "/api/view3d/place", body)
        return f"saved {r['count']} 3D place(s) (backup {r['backup']})"

    def save_prop(self, prop: Any, rig: str = "") -> str:
        p = _yaml(prop, "prop") if isinstance(prop, str) else prop
        r = self._live("POST", "/api/view3d/prop", {"prop": p, "rig": rig or None})
        return f"saved prop {p.get('name')} (backup {r['backup']})"

    def delete_prop(self, name: str, rig: str = "") -> str:
        r = self._live("POST", "/api/view3d/prop", {"delete": name, "rig": rig or None})
        return f"deleted prop {name} (backup {r['backup']})"

    def set_room(self, changes: Any, rig: str = "") -> str:
        c = _yaml(changes, "room") if isinstance(changes, str) else changes
        r = self._live("POST", "/api/view3d/room", {"changes": c, "rig": rig or None})
        return f"room {r['room']} (backup {r['backup']})"

    def open_3d(self, camera: str = "") -> str:
        return self._live("POST", "/api/view3d/open", {"camera": camera})["message"]

    def snapshot_3d(self, camera: str = "", width: int = 1280, height: int = 720) -> bytes:
        import base64

        # longer than the engine's 10 s wait for the 3D window, so its "didn't send a picture" message gets through
        r = self._live("POST", "/api/view3d/snapshot", {"camera": camera, "width": width, "height": height}, timeout=15)
        return base64.b64decode(r["png"])

    def set_haze_machine(self, type_key: str = "", mode: str = "", fixture: str = "") -> str:
        r = self._live("POST", "/api/haze/machine", {"type": type_key, "mode": mode, "fixture": fixture})
        if not r.get("changed"):
            return f"haze machine {r.get('machine_id')}: already {r.get('machine_type')} ({r.get('machine_mode')})"
        return f"haze machine {r['machine_id']}: {r['machine_type']} ({r['machine_mode']}), backup {r.get('backup')}"

    def set_haze(self, action: str, preset: str = "") -> str:
        acts = {"off": "off", "manual": "manual", "pulse": "pulse", "auto": "pulse", "toggle": "toggle", "more": "more",
                "less": "less", "next": "preset_next", "prev": "preset_prev", "preset": "preset"}
        if action not in acts:
            raise StoreError("haze action: off, manual, pulse (auto), toggle, more, less, next, prev or a preset "
                             "(boost stays on the footswitch)")
        self._live("POST", "/api/claude/haze", {"action": acts[action], "preset": preset})
        h = self._live("GET", "/api/state")["haze"]
        return f"haze {h['mode']}" + (f", preset {h['preset']}" + (" (modified)" if h.get("modified") else "")
                                      if h.get("preset") else "")

    def assign_node(self, mac: str, name: str, universe: int = 0) -> str:
        self._live("POST", "/api/nodes/assign", {"mac": mac, "name": name, "universe": universe})
        return f"named {mac} {name!r} on universe {universe}"


def _readout_line(ro: dict[str, Any]) -> str:
    """#107: the pad readout in one line: DMX coarse / fine and degrees per axis, limited / held."""
    if not ro.get("dmx"):
        return ""
    parts = [f"{ro.get('fixture', '')}"]
    for a in ("pan", "tilt"):
        d = ro["deg"][a]
        parts.append(f"{a} {' / '.join(str(v) for v in ro['dmx'][a])} ({'+' if d > 0 else ''}{d}°)")
    if ro.get("limited"):
        parts.append("LIMITED by head limits / zones (rule 8)")
    parts.append("held" if ro.get("held") else "not held")
    return " · ".join(parts)


def _axis_line(st: dict[str, Any]) -> str:
    """The Axis set in one line: head, what's left to touch, the saved pose standing in, solve."""
    if not st.get("head"):
        return ""
    todo = [a.upper() for a in st.get("still_to_touch", [])]
    seeded = [a.upper() for a in st.get("seeded", [])]
    line = f"Axis set on {st['head']}: " + (f"touch {', '.join(todo)}" if todo else "all touched: solve")
    if seeded:
        line += f" (saved pose stands in for {', '.join(seeded)}: re-touch any of them, then solve)"
    elif st.get("can_solve") and todo:
        line += " (or solve now)"
    return line + "\n"

