# v27 plan: STANDBY master key (10/12/2026)

Brief: `docs/v27-brief.md`. Branch `v27-standby` from `main`, one PR "v27 — STANDBY master key".

## Findings before building

- **Between-songs scene playback** (v7 A6): `Autopilot._play_look(look)` takes either `{scene: id}` (→ `App._autopilot_scene`, a
  `ScenePlayer` as authored, no Darkness) or a generated pick (→ `Autopilot._play` → `App.ride_play`, which adds Darkness
  and the Ride FX clock). The picker on the Autopilot page is `lookSelect()` + `lookBuilder()` in `views/autopilot.js`,
  keyed by `which` (`look`, `walk_on`, `walk_off`); looks are checked by `parse_config`'s look loop.
- **Held Look** (v15): `Autopilot.hold_look / release`, `st.hold` blocks between-songs detection and look changes, so
  held Look > between-songs > Autopilot already holds inside the Autopilot.
- **Output priority today**: there is no single layer list. BLACKOUT / MASTER / DRUM are decided per light in
  `RuleLayer._fixture`; what plays is whatever last called `Engine.set_source`; `App.priority()` reports a list for the
  page. Nothing sits above the playing source except the operator tools (find, channel test, test pattern).
- MIDI: `AUTOPILOT_ACTIONS` go to `App.ride_action`, which works under gig lock (only store edits are refused).
- Start-up (v7 E3): `App.start_up("autopilot_low")` turns the Autopilot on once a DMX output connects (`waiting_for_output`).
- Setlist gear messages (v21): `ShowControl.go_song` → `App.song_send`.
- Haze link: `HazeConfig.pause_between` / `pause_blackout`, read through `engine.haze.context()`.

## Design

### One priority list, in the output layer (`engine.py`)

```python
PRIORITY = ("blackout", "master_off", "standby", "drum", "held_look", "between", "autopilot")
def active_layers(*, blackout, master_off, standby, drum, held_look=False, between=False, autopilot=False) -> list[str]
def top_layer(**same) -> str
```

`Engine` uses it for everything it decides, and `App.priority()` reports it (the page / MCP list), so the order lives
in one place:

- **STANDBY layer** — `Engine.standby: StandbyLayer | None` (`source`, `scene`, `slot`, `name`, `since`). In
  `Engine.output()` the look comes from the standby source when the standby layer is on (or fading out), otherwise from
  `self.source` as now. Whatever plays underneath (Autopilot look, held Look, between-songs scene, show, setlist song)
  keeps running and keeps changing `self.source` invisibly — so **Resume previous look** is just a crossfade back.
- `Engine.set_standby(source, scene, slot, name, fade_s)` crossfades in from what is visible; swapping slots while on
  crossfades standby → standby; `Engine.end_standby(fade_s)` crossfades back to the live underlying source (a dynamic
  source, so a new look started at exit is what it fades to).
- **DRUM suspended**: `_state()` passes `drum = self.drum and top_layer(...) != "standby"` (with MASTER on and no
  blackout, which the rule layer already puts above DRUM); `Engine.flash()` ignores hits while STANDBY is on (router
  says "flash ignored (STANDBY)"). `self.drum` itself is never touched, so DRUM resumes as it was.
- **MASTER off / BLACKOUT** stay in `RuleLayer` (above STANDBY): MASTER off → dark but the kick light, which takes the
  standby look's colour (the look it reads is the standby look). Grand master, subs, head limits, zones, curves,
  safety rules apply unchanged (STANDBY is only a look source under the rule layer).
- Override panel holds (busking) sit below STANDBY (as they sit below DRUM today): kept, not laid over the standby
  look, back when STANDBY ends.
- A render fault clears STANDBY with everything else (the static look), as for any source.

### Standby settings (`standby.py`, rig file `standby:`)

```yaml
standby:
  slots:                              # always 4
    - {name: Pre-show, look: {scene: walk_in}}            # a saved scene, played as authored
    - {name: Break, look: {colour: static, palette: warm, move: kit, feel: {speed: 0.5, fade: 1.0}}}  # generated
    - {name: Post-show, look: {...}}
    - {name: House, look: {...}}
  default: 2                          # slot 1-4 played by the key's tap
  fade_in: 2.0                        # s, 0-30
  fade_out: 3.0                       # s, 0-30
  on_exit: resume                     # resume | next
  startup: autopilot_low              # autopilot_low | standby
```

- Looks are checked by the same check as the between-songs look (factored out of `parse_config` into
  `autopilot.check_look`), so a slot takes exactly what the between-songs picker writes.
- Default slot looks: the between-songs default generated look (warm palette for Break / Post-show, white for
  Pre-show / House) — a rig with no `standby:` block gets these.
- `parse_standby(d)` → `StandbyConfig`; `merge_standby(cur, changes)` for saves; `Rig.standby`.
- **Format 22**: `FORMAT = 22`; upgrade step `_rig_21_to_22` writes the default `standby:` block (and `haze:
  pause_standby: false` only if a `haze:` block exists) into older rigs so the file says what runs. Test: a format-21
  rig loads with the defaults and is written back as format 22 with them.
- Haze link: `haze: pause_standby: false` (new `HazeConfig.pause_standby`; Haze tab tick box beside "pause between
  songs"); the haze context gets `standby`. Haze is otherwise untouched (rule 5).

### Playback — reuse the between-songs path (`app.py`)

- Factor `App._autopilot_scene` into `App.moment_player(look) -> (player, scene, label)`: `{scene}` → the same
  `ScenePlayer` as now; generated → `compose(pick)` + `ScenePlayer` without Darkness (the between-songs rule: no
  Darkness, no layer timing). `_autopilot_scene` and STANDBY both call it; no second picker or player path.
- `App.set_standby(on, slot=None, by="ui")`:
  - on: refuse with MASTER off? No — the brief puts MASTER above STANDBY; turning STANDBY on with MASTER off is allowed
    and stays dark until MASTER is on (the key says so). Plays the slot's look with `fade_in`; swaps with a crossfade if
    already on.
  - off: `on_exit: resume` → crossfade back (fade_out); `next` → with the Autopilot on and no held Look, the Autopilot
    makes a new look (`trigger: standby_exit`), then the crossfade; otherwise as resume.
  - `standby_slot(n)`: off → on with n; on with another slot → swap; on with n → off.
- **No auto exit**: nothing but the key, quick menu, MIDI `standby_*`, MCP / API calls `set_standby`.
- **While on**:
  - `Autopilot.pause(on, now)`: `tick()` returns before energy following, held-Look timers, between-songs and song-start
    detection; on resume every clock (`next_change`, `layer_next`, `held_since`) is moved on by the time paused and
    `last_activity` is cleared, so a stale gap doesn't fire between-songs the moment STANDBY ends.
  - `App.song_send` skips gear messages (Monitor note "not sent: STANDBY") — setlist song changes still change what's
    underneath.
- **Start-up**: `standby: startup: standby` → once a DMX output connects (the v7 E3 wait, both start-up modes) STANDBY
  comes on in the default slot; the Autopilot starts LOW underneath as usual.
- Status (`App.standby_status()`): `standby`, `standby_slot`, `standby_name`, `standby_scene`, `standby_for_s`,
  `drum_suspended`, `fading` — in `/api/state` (`standby` block), `now_playing`, `autopilot_status`, `view3d_live`.

### Control

- MIDI actions (map + Does list + strings): `standby_toggle` (`on` optional), `standby_slot_1` … `standby_slot_4`, in
  `AUTOPILOT_ACTIONS` (→ `ride_action`, works under gig lock).
- API: `POST /api/standby {action: set, on, slot?}` (performance; also for Claude under gig lock, like `/api/drum`),
  `{action: settings, settings}` (store edit: refused under gig lock), `GET /api/standby` (config + status).
- MCP: `set_standby(on, slot=None)`, `save_standby_settings(slots_yaml, default, fade_in, fade_out, on_exit,
  startup)`; `now_playing` and `autopilot_status` report the standby fields. Tool docs in `mcp_server.py`,
  `claude_tools.GUIDE`.

### UI

- **Top-bar key** `#standby-btn` between DRUM and BLACKOUT, built like the AUTOPILOT key (name on top, state under):
  off `STANDBY`; on `STANDBY · Break · 4:12`. **Colour: magenta `#e040c8`** (`--standby`) — not amber (Look), blue
  (DRUM), yellow (HAZE), and clear of green (MASTER), red (BLACKOUT) and the accent (AUTOPILOT). Dim outline off,
  solid with black text on (v23.1 style). With MASTER off it shows a "needs MASTER" hint (outline + text).
- **DRUM suspended**: while STANDBY is on and DRUM is on, the DRUM key keeps its colour with diagonal hatching and the
  title "suspended by STANDBY" (`.suspended`).
- **Quick menu** (`keyMenu`, long-press / right-click): the 4 slots (default marked ★, playing marked), fade in / out
  readout, Edit (opens the Autopilot page with the STANDBY dialog).
- **Moments**: a STANDBY tile beside Walk-on / Walk-off / Between songs (default slot name + what it plays; tap =
  toggle) with Edit → the **STANDBY settings** dialog: 4 slot rows (name, `lookSelect` + `lookBuilder` from the
  between-songs card, default radio), fade in / out, On exit, Start-up, Save (refused under gig lock with the store's
  message).
- Stage view (Autopilot / Live) and 3D window: a magenta `STANDBY · <slot>` badge while on.
- Strings in `en.json`; manual `docs/manual/auto-show.md` (STANDBY section), `masters.md`/`midi-osc.md` actions,
  `haze.md` link; CHANGELOG; SCOPE.md decision line.

## Files

| File | Change |
|---|---|
| `dmx_suite/engine.py` | `PRIORITY`, `active_layers`, `top_layer`, `StandbyLayer`, `set_standby`, `end_standby`, output / `_state` / `flash` |
| `dmx_suite/standby.py` (new) | `StandbyConfig`, `parse_standby`, `merge_standby`, defaults |
| `dmx_suite/autopilot.py` | `check_look` factored out; `pause()`; tick early return; `standby_exit` trigger |
| `dmx_suite/rig.py` | `Rig.standby`; `HazeConfig.pause_standby` |
| `dmx_suite/haze.py` | pause on `standby` context |
| `dmx_suite/versions.py` | FORMAT 22, `_rig_21_to_22` |
| `dmx_suite/app.py` | `moment_player`, `set_standby`, `standby_slot`, `save_standby`, status, start-up, `song_send`, `priority()`, `ride_action` |
| `dmx_suite/midi/map.py`, `midi/does.py`, `midi/router.py` | actions, Does items, "flash ignored (STANDBY)" |
| `dmx_suite/web/server.py` | `/api/standby`, Claude writes |
| `dmx_suite/claude_tools.py`, `mcp_server.py` | `set_standby`, `save_standby_settings`, status fields, GUIDE |
| `web/static/index.html`, `style.css`, `js/views/standby.js` (new), `top.js`, `looks.js`, `autopilot.js` (exports), `stageview.js`, `view3d/live.js`, `haze.js`, `main.js`, `i18n/en.json` | key, menu, tile, dialog, badges |
| docs | manual, CHANGELOG, SCOPE decision |

## Tests (brief §6, plus the suite)

`tests/test_v27_standby.py`:
1. Priority table: every combination of BLACKOUT × MASTER × STANDBY × DRUM × held Look (32) — `top_layer` gives the
   §3 order, and the engine's frames match it (blackout dark; MASTER off dark but kick; STANDBY → standby colour on
   drum and excluded lights, hits ignored; DRUM → drum lights dark; held Look colour otherwise). Both profiles via
   `rulecheck.rule_matrix` for the safety rules.
2. MASTER off + STANDBY on → all dark except the kick light, in the standby scene's colour.
3. DRUM on + STANDBY on → hits do nothing, DRUM still on, `drum_suspended`; STANDBY off → a hit flashes again.
4. Drum hits, count-in, setlist next song, between-songs gap, MIDI song start → STANDBY stays on; no gear message sent
   while on; Autopilot clocks paused and moved on at exit.
5. Exit with Resume → same pick / palette / held Look as before; with Next → a new look (decision `standby_exit`).
6. Slot swap while on crossfades (mid-fade frame is between the two scenes); `standby_slot_n` toggle / swap / off;
   `standby_toggle` and slots from MIDI under gig lock; `save_standby` (API + MCP) refused under gig lock;
   `set_standby` from Claude allowed under gig lock.
7. Start in STANDBY: start-up waits for an output, then comes up in the default slot.
8. Settings and slots survive a restart (reload from the files); a format-21 rig loads with defaults; upgrade step
   writes format 22; bad settings refused with clear messages; haze `pause_standby` pauses haze, default off; haze
   never set by STANDBY.

`tests/test_ui_v27_standby.py` (Playwright, 1366 / 1920 / 2560 wide and phone 390): top-bar key off / on (name ·
slot · time) / DRUM suspended (hatched), quick menu (slots, swap, Edit), Moments tile + settings dialog (save
refused under gig lock), no top-bar overflow, stage-view badge; 3D badge.

## Open (assumed as the brief)

- STANDBY can be switched on with MASTER off (stays dark until MASTER is on); the key shows it.
- "Next look" with a held Look: the held Look stays (it outranks the Autopilot), so Next behaves as Resume.
- Override panel holds wait under STANDBY (below it in the list, as below DRUM today).
