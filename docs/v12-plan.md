# v12 build plan (29/11/2026)

Brief: `docs/v12-brief.md`. Base: `main` (ec9d379, v11 merged + cleanup). One branch `v12`, one PR into `main`. One commit (or a few) per brief item, tests in the same commit. Item 7.1 first (live bug).
Rules unchanged: colour only (profile rule 1: scenes never set dimmers; every fade, filament and warm dim is done in colour), haze never automated (5), MASTER owns on/off (1), kick light MASTER-exempt (3), head limits / zones at output (8), no background glow (4). Every rule keeps its tests under both profiles (`tests/rulecheck.py`).

Baseline on `main` (29/11/2026): `pytest` 2273 passed, 13 skipped (Playwright included); `ruff` and `mypy` clean.

## Findings that change the brief's premises
| Brief | Found in the code | Plan |
|---|---|---|
| 7.1 "Curves page" | There is no separate Curves page and no per-light curve. Curves are per fixture type: the type's own `output_curve` / `light_curve` / `min_on` (fixtures.yaml) and the rig's `curves: {<type>: {output}}` override. They are set on Fixtures › Rig (Intensity curves table) and Fixtures › Types (type editor) | Cause is **(a) never saved**: both places only changed the page's copy until **Save rig** / **Save type** (far up the form); leaving the page reloaded the file. Not (b) (reload reads the saved value correctly), not (c) (no per-light level). Fix below |
| 8 "exclude_palette / play_palette and the curve tools are not exposed over MCP" | They are: `exclude_palette`, `play_palette`, `list_curves`, `set_curve`, `fade_test`, `match_start/set/save` are all MCP tools (test_v10_mcp asserts the curve ones). Likely a stale Claude Desktop install | Nothing to add for those; `set_drum_exclude` really is missing (added). Docs note to re-run Setup › Connect to Claude after updating |
| 8 `save_autopilot_settings ... {excluded_palettes: [gold]}` bare error | `excluded_palettes` was never a key (format 7 had `auto.exclude_palettes`, moved to `palette_settings` priority 0 in 7 → 8). `parse_config` lists every key but not the bad one; `gold` isn't in the repo's shows (live show only) | Error names the unknown key and says how to exclude (`palette_settings: {gold: {priority: 0}}` or `exclude_palette`). `excluded_palettes: [..]` accepted as a shorthand, stored as priority 0, each palette checked to exist |
| 5 "Masters tab read-only under gig lock like the rest of Perform" | Perform controls are **not** locked today: MASTER, DRUM, the Live faders, palette taps all work under gig lock (gig lock stops store edits and Claude). The masters sit on the Live page (`#faders`: Grand, Drum flash, Head / Bar / Wash / Kick subs, Speed). No sub has flash / solo buttons | Masters tab faders keep working under gig lock (they're live controls, as now); only settings edits on the tab are refused. No flash / solo buttons invented |
| 5 "MCP: no API change" | Claude can't set masters at all (`/api/control` isn't a Claude write); `set_drum` posts to `/api/control` and is refused with 403 | No masters tool (as the brief says). `set_drum` fixed to use `/api/drum {action: set}` (in Claude's writes) |
| 0 PAR palettes "already in the live palettes.yaml" | Not in the repo's `shows/palettes.yaml` | Added to the built-in curated palettes (`palettes.CURATED`), so every show has them; a palette of the same name in palettes.yaml still wins |
| 8 black `#000000` in a palette | Not filtered anywhere: renders as colour off (all-zero), distinct from Darkness's inserted black. But the kick light's palette colour is the palette's first colour, so a palette with a black primary leaves the kick light black until the FX lights it | Confirmed by test; kick light takes the first non-black palette colour |

## Defaults for the brief's gaps (no stop to ask)
| # | Gap | Default used |
|---|---|---|
| 1 | Filament curve shape | Linear per colour channel: up at 1/rise per second, down at 1/fall per second (rise 120 ms, fall 450 ms = 0 → full / full → 0). Measured on output for the ±10 % test |
| 2 | Warm dim | While a light is falling, its colour is mixed toward amber (1.0, 0.45, 0) in proportion to how far it has fallen (0 at its last peak, 60 % at black), scaled by its level, so it reddens then goes out. Colour only |
| 3 | Where filament runs | Per layer: the layer's colours pass through the slew before they blend with other layers. State is kept per layer and light (pixel) in the scene player and carried to the next look when the same FX keeps playing (as `carry()` does for phase) |
| 4 | PAR bump groups | Left / right of the stage centreline, centre (within 15 % of it), back (rear third by layout y). Empty groups are skipped; a rig with one group bumps it alone |
| 5 | Cycle change point | Once per effect cycle (the effect's own period, e.g. a chase loop, a sweep, a Split swap pair); effects with no cycle (Fire, Plasma, Aurora...) every 4 bars. Setting: effect cycle / every N beats / every N bars |
| 6 | Cycle transition | Slot colours crossfade over the look's fade (min 0.3 s), or through the filament when it's on; hard-cut effects (Police, Strobe, random flash) switch on the change |
| 7 | Cycle on N-colour effects | No change in order unless Random % > 0, which shuffles the order at each change point (brief) |
| 8 | Random % determinism | Seeded per look (the look's seed), so a preview and the live look match; the previous set is kept so a set never repeats immediately |
| 9 | Palette moods on built-ins | Built-ins carry `moods` (Warm / Cool / White: low, mid; Ice: low; Fire / Neon: high; Band: mid, high; PAR: all three). Editing a built-in's moods writes a same-name copy into palettes.yaml (as editing its colours does) |
| 10 | Masters tab content | Everything in today's Live "Masters" block: Grand, Drum flash level, Head / Bar / Wash / Kick subs (and any sub the rig defines), Speed. Each with a level readout and a reset (Grand / subs / flash to 100 %, Speed to 1x); All to 100 %. Live keeps MASTER / DRUM / BLACKOUT and a compact "Grand 80 %" readout that opens Masters |
| 11 | Seen list storage | Rows (counts, first / last seen, last value) in app data next to the resume state (`<show>-<sha>.midi_seen.json`, written at most every 2 s, works under gig lock). Groups, colours, rules and tags in the show folder as `midi_seen.yaml` (a new store kind: backed up, undoable, travels in the .dms). Cap 500 rows, oldest unmapped dropped first |
| 12 | Seen row identity | (port, type, channel, number); note on / off fold into `note`; OSC rows by address |
| 13 | Kit learn Skip / Back | Kit learn is one step per row (no sequence): adds **Cancel** to disarm, Skip / Back don't apply. Listed in the audit |

## Show file format change (11 → 12), item 4
Bump `FORMAT` to 12 (`dmx_suite/versions.py`). Steps (each logs what it did):
- palettes: each `palettes:` set gets `moods` from its `low` / `mid` / `high` tags (removed from `tags`); a set with none gets all three. Other tags untouched.
- other kinds: restamp. Shipped `shows/*.yaml` re-stamped to 12.

Additive (no step; defaults when missing): palette set `moods`; rig `autopilot: palette_cycle: {cycle, lock_primary, random_pct, every}` (default for all Colour FX) and per-FX `fx: {<id>: {params: {cycle, lock_primary, random_pct, filament...}}}`; `midi_seen.yaml`.

## Order of work (and files touched)

**7.1 Curves revert to Linear** (done first)
- `views/fixtures.js`: the Rig tab's output curve and the type editor's output curve, light curve and minimum on save at once through `POST /api/curves` (Save rig / Save type no longer needed for them; other unsaved edits on the form stay unsaved). The local copy changes first, so a Save in the meantime writes the same value; no form redraw after a save (it dropped typing in progress).
- `app.set_curve` takes the rig shown on the Rig tab (`rig`), not only the running rig.
- `store.py`: re-entrant lock and `edit()`; `put_entry` and the curve edits hold it across read → write, so two quick edits to one file can't undo each other (the server is threaded). The reload runs after, outside the store lock (lock order App → store, as `save_drum`). Other App read → write edits keep their current behaviour (listed as follow-up, not changed here).
- Tests: Rig tab and type editor: pick each curve, minimum on, change page, come back, reload the app: still shown, in the file and applied (`output_curve` on the engine); v10 curve tests poll the file instead of waiting for "a toast".

**7.2 Skip and Back on every multi-step flow**
| Flow | Skip before | Back before | Change |
|---|---|---|---|
| Curve Match wizard (Fixtures › Rig › Match) | no | yes | **Skip** button (`#match-skip`): drops the step from the fit (`Matcher.values.pop`) and moves on; status lists skipped steps; Save needs ≥ 1 matched step. MCP `match_set {step, skip: true}` |
| Rig not responding (Monitor fault finder) | no | no | **Skip** (answer `skip`: recorded, moves on without counting as a fail) and **Back** (previous step, its history entry removed) |
| Cycle break methods (Monitor) | no | no | **Skip** (next method now) and **Back** (previous method) |
| Calibrate heads (Heads) | per mark only | step tabs only | **Back** / **Next** buttons on every step (tabs stay); MCP status shows `skipped` |
| Heads focus walk | yes | no | **Back** (previous head / point) |
| Drum Kit learn | n/a (one step) | n/a | **Cancel** (disarm) |
| First-run setup wizard | yes | yes | unchanged (the pattern) |
| MIDI velocity calibrate, Look review | n/a | n/a | not sequential |
- Tests: each flow skips and goes back; match wizard completes with 1 and 2 steps skipped (fit uses the rest).

**8. MCP fixes**
- `save_autopilot_settings`: unknown key named in the error with the fix; `excluded_palettes` shorthand.
- `set_drum_exclude {fixtures}` (MCP + `DmxTools`) → `save_drum({exclude})`; `set_drum` through `/api/drum`.
- Kick light palette colour = first non-black palette colour; test that `#000000` slots render as colour off in Palette, Colour chase and a 2-slot FX.

**4. Palette moods** (format 12)
- `palettes.py`: `SET_KEYS` + `moods` (subset of low / mid / high, default all), CURATED moods + PAR palettes; `versions.py` step + re-stamp.
- `autopilot._palettes_for(mood)`: palettes with the mood (then priority as now); none → all non-excluded + warning (`status()["warnings"]`, shown on the Autopilot page); decision log shows the moods. `generator.py` the same.
- UI: Autopilot palette tile long-press panel gets Low / Mid / High tick boxes (beside priority / darkness); tile shows its moods. Palettes page: a Moods drop-down per card, a mood filter, select several → Set moods.
- API / MCP: `save_palette_entry` accepts `moods`; `list_fx` / `get_palettes` show them; `set_palette_moods {palette | [palettes], moods}` (`/api/palettes/moods`, Claude write).
- Tests: migration; soak in each mood (every picked palette has it); fallback + warning; UI tick boxes save.

**3. Palette cycling in every Colour FX**
- Central, not per effect: `fxbanks.compose` records, per layer, the palette and which params are palette slots (`$colour` → slot 1, `$colour2` → slot 2, `$palette` → the list). The scene player, at each change point, works out the slot colours (rolling / lock primary / random %) and hands the effect the current set, crossfading slots over the transition. Effects stay stateless.
- Shared params on every Colour FX layer (`cycle`, `lock_primary`, `random_pct`, `cycle_every`), defaults from `autopilot: palette_cycle`; in `fx_item` / `save_fx` / `get_fx` / `preview_look`; FX panel (Autopilot) gets Cycle / Lock primary toggles and a Random % slider. Hand-built scene layers that take a palette accept them too.
- Every Colour FX (colour bank, 45 items):

| FX (id) | Slots | Cycling |
|---|---|---|
| static, rainbow, colour_chase, chase_in, chase_out, carousel, twinkle, colour_fade, gradient, radial, plasma, lightning, rain, random_fill, random_fill_mixed, dir_fill, random_flash_mixed, bounce_mixed, wave_mixed, ripple, stack, sound_bars, sparkle_dark, theatre_chase, glitter, aurora, candle | N (whole palette) | already use every colour; Random % shuffles the order at each change point |
| sparkle, wave, bounce, comet, fill, bars, dir_wave | 2 (colour + background) | slots 1 + 2 roll through the palette (A+B → B+C → C+D → D+A); Lock primary keeps slot 1 |
| split, police | 2 (palette colours 1 and 2) | as above (police switches hard) |
| pulse, dir_wave_dark, random_flash | 1 | slot 1 steps through the palette (A → B → C → D); Lock primary has no effect (nothing else to cycle) |
| fire | N if the palette is a ramp, else one colour per light for good | non-ramp palettes: each light's colour moves on by one at each change point |
| collide_v, collide_h, collide_blend_v, collide_blend_h, alternate | pairs (2k, 2k+1) | pairs roll by one colour, so odd palettes no longer drift; Lock primary keeps colour 1 in the first of each pair |
| par_chase, par_bump (new) | N | step through the palette on the beat themselves; Random % shuffles |
- Tests: each 2-slot FX on a 4-colour palette shows all 4 within 4 change points; Lock primary; Random 100 % soak (1000 changes: no duplicate slot, no repeated set); preview and live match.

**1. Filament** and **2. PAR chase / PAR bump**
- `effects/filament.py`: the per-layer slew + warm dim; layer key `filament: {rise_ms, fall_ms}` (or `true` for defaults), `warm_dim: true`, accepted by every Colour FX layer and hand-built scene layers; FX panel controls.
- `effects/par.py`: `par_chase` (step_beats 1 / 2 / 4, patterns together / alternate / odd-even / round, moods low / mid / high) and `par_bump` (groups slam on the beat, decay with the filament fall; moods mid / high). Whole fixture: pixel bars take one colour (all pixels equal). Filament on by default. In the Colour FX bank with priority, moods, busy scores; prefer `par`-tagged palettes (weight ×3 when the Autopilot picks a palette for them); `preview_look` support.
- Tests: every bar's pixels identical every frame; filament rise / fall within ±10 % on output; no dimmer / intensity channel written (rule 1, both profiles); PAR FX on the beat.

**5. Perform › Masters**
- New page `#page-masters` (menu after Drum), `views/masters.js`; the Live `#faders` block moves there (same keys, same commands, same MIDI actions); resets and All to 100 %; Live shows a compact Grand readout (tap → Masters). `tests/test_ui.py` PAGES gets `masters`.
- Tests: every master / sub on the tab moves the engine; MIDI `grand_master` / `sub_master` mappings still move the same faders; readout opens the tab.

**6. MIDI Seen list + groups**
- `midi/seen.py`: rows, groups, auto-group rules, tags, cap; hook in `MidiRouter.handle` (before the monitor, so a paused monitor still counts); kit `unmapped` read from it.
- App / API: `/api/midi/seen` (GET list with filters; POST tag / clear / group / rules); Tag reuses `learn_input` / `set_kit_piece` / the MIDI-map save.
- UI: MIDI page **Seen** section: grouped rows with colour chips, flash on hit, filters, sort, Tag, Clear / Clear all / Clear unmapped / Clear group, mute group, Set group; group colour on the Drum page hit list, MIDI monitor, kit and MIDI-map list. Under gig lock the list updates, edits refused.
- MCP: `list_midi_seen`, `tag_midi_seen`, `clear_midi_seen`, `save_midi_group`, `delete_midi_group`.
- Tests: brief §9 MIDI Seen and groups list.

## Docs
CHANGELOG (v12 section), `docs/manual/` (Masters, Seen list, palette moods, cycling, PAR FX, curves save at once, Skip / Back), SCOPE.md decisions for the above, CLAUDE.md v12 line, the Claude guide in `claude_tools.py` for the new tools.

## v12.1 fixes (30/11/2026)
Brief: `docs/v12.1-fixes.md`. Built as part 0 of the v13 build: one branch `v13-build` on `main` (bc61f69), one PR. Order: 1 MCP tools, 2 Tag roles, 3 MIDI groups, 8 Live stage view, 7 Autopilot page, 5 Between-songs toggle, 4 Masters faders, 6 Haze. One commit per item with its tests; full suite, `ruff`, `mypy` before each. Rules unchanged.

Baseline (30/11/2026, this container): `pytest` 2370 passed, 2 skipped (one Playwright timing test, `test_kit_flash_picker_and_min_level`, flakes under 4 parallel workers and passes alone). End of the build (v12.1 + v13): 2529 passed, 2 skipped.

### Findings
| Item | Found in the code | Fix |
|---|---|---|
| 1 Tools missing over MCP | All seven tools (`list_midi_seen`, `tag_midi_seen`, `clear_midi_seen`, `save_midi_group`, `delete_midi_group`, `set_palette_moods`, `set_drum_exclude`) **are registered** on the v12 MCP server (listed by `build_server().list_tools()`). So a stale MCP process: the Claude app keeps the tools it started with until it's restarted | Build check: `tools_build()` (app version + a hash of the guide, which lists every tool) is worked out by the MCP server and by the engine (`/api/state` `build`); `get_guide` / `now_playing` show both and warn when they differ. Guide gets a TOOLS section; test both ways. Manual: restart the Claude app after an update. The Seen section is on the MIDI page (the v12 Playwright test sees it) |
| 2 Tag rejected | The Tag dialog offers `pedal` and `trigger_only`; `inputs.yaml` (`midi/named.py` `ROLES`) accepts neither. Also: a row an existing named input already claims (e.g. the FCB1010's PC 3 = `set_high`) is rejected as a clash, and a bad `map` action was checked after the input was written | One list `named.TAG_ROLES` (`""` + roles + `pedal`, `button`, `fader`; `trigger_only` dropped: it's a kit-pad setting) served to the dialog; message names the role sent and says it can be empty. A row an input already claims re-tags that input (new label / roles) instead of adding a second. Everything checked before anything is written |
| 3 Grouping | Store side works (create / rename / recolour / delete / Set group / rules / restart, checked by a script). UI: after **Delete** the list never redraws (the editor stays "open", so polling stops drawing); headers aren't collapsible; a new group's id can clash with an existing one and overwrite it. Rules: first group in file order wins, so a note-range rule loses to a broader device rule | Delete closes the editor; collapsible headers (saved per browser); new group ids made unique; rules: the **most specific** matching rule wins (most conditions; ties by file order); every failed save toasts the server's message |
| 8 Live vs Autopilot stage view | Both use `LightGrid`; the Autopilot one is a 230 px `.grid-host.strip`, the Live one a 42vh `.grid-host.live` with the stage layer, centrelines and sim controls on top | New `js/stageview.js` (one component: host class, size, haze badge, sim). Both pages use it; Live adds its extras (stage layer: points, zones, Follow drag, beams; centrelines; mark held lights; fold; sim controls) through options |
| 7 Autopilot Flash FX | `fxbanks.BANKS` has `flash`; Flash FX items (Colour hit, Flash and decay, Blinder hit, Blinder, Strobe, Blackout, Freeze) are picked by the autopilot, listed in `list_fx` and shown on the page | Bank removed from the Autopilot (as v11's Drum bank): picks, quality rules, `autopilot_status`, `list_fx`, bank MIDI / MCP actions. Rig `fx:` / priority entries for flash items load and are dropped with a note. Flash FX stay on Override panels (Flash buttons), hand-built scenes (`flash:` layers) and the MIDI map's flash actions |
| 5 Between songs | On / off is a tick box inside the Between songs settings panel | Toggle switch right of the energy bar; `between_toggle` MIDI action; allowed under gig lock through `/api/autopilot` (a control, not a store edit) |
| 4 Masters | Horizontal range inputs in a wrapping grid | Vertical faders strip (custom fader element, no native vertical range quirks) |
| 6 Haze | `haze.py`: off / manual / pulse + boost, max-on / rest, cooldown, auto-off, v4 presets `{name, mode, level}`. Controls sit in `hazepanel.js` on the Live page (and settings in Setup) | Haze tab (Perform), HAZE button, Auto presets; controller additions below |

### Defaults for gaps (no stop to ask)
| # | Gap | Default |
|---|---|---|
| 1 | Build id | `__version__ + "+" + sha1(guide)[:8]`: any tool added / renamed changes the guide, so the id changes |
| 2 | Roles `pedal` / `button` / `fader` | Labels only: no behaviour attached (unlike kick / snare / darkness) |
| 3 | Collapsed groups | Per browser (local storage), not in the show |
| 4 | Stage view size on Live | The Autopilot's look and box behaviour (fit tight round the lights, small names, small haze badge); Live keeps its fold button. Same height rule on both (230 px; phone: auto) |
| 5 | Fader travel | 0–100 % top = 100 %; Speed keeps its log scale (middle = ×1) |
| 6 | Haze "default mode" for tap | The rig's `default_mode` if it's manual / pulse, else Auto pulse |
| 7 | Haze variation | Each interval is drawn once at the start of the gap: interval × (1 ± variation %), seeded so tests repeat |
| 8 | Warm-up | Counted from app start (the app can't see the machine's power): no output until `warm_up_s` after start |
| 9 | Session on-time | Since app start; daily total = sum of today's sessions kept in app data |
| 10 | Haze machine fixture | Rig `haze: machine:` (fixture id); default = the patch's first haze fixture |
| 11 | Min useful % | Output below it is raised to it (0 stays 0) |
| 12 | Less / More | Interval ×1.15 / ÷1.15 (−/+ 15 %), level −/+ 10 points, clamped (interval ≥ min gap + on-time; level within min useful–100 %); "modified" until saved or a preset is picked |
| 13 | Linking moods | Interval multipliers Low / Mid / High default 1.0 (off = 1.0 for all); pause between songs and pause on MASTER off / BLACKOUT default off. In the haze controller only (rule 5) |
| 14 | Old v4 presets `{name, mode, level}` | Still load and work; Auto presets add `pulse_on_s`, `pulse_every_s`, `variation_pct`, `boost_level`, `boost_s`. Starters Light / Medium / Heavy when a rig has none |
| 15 | Format | No bump in v12.1: every addition is a new optional key; v13's bump to 13 covers them (an older app refuses a format 13 rig) |

### Changes on build (30/11/2026)
1. **Item 1**: no registration bug found; the fix is the build check + guide TOOLS section + both-ways test. A real MCP-side tool (`list_midi_seen` etc.) was always there.
2. **Item 2**: `activity` and `darkness` are offered too (they were valid roles all along); Darkness only for a CC / OSC row. A kit pad (inputs under `kits:`) is tagged by name only - the Drum Kit owns it.
3. **Item 3**: a real bug found on the way: Tag's group picker defaulted to the row's current group, which pinned the row there and kept a tagged drum out of its sub-group; it now defaults to "by the rules" unless the row was set by hand. The MIDI page's monitor never showed group colours (the feed lacked them): fixed. Drag to a group isn't built (brief: "if built").
4. **Item 8**: the two views now share a 230 px box (the Autopilot's), so the Live stage view got smaller; Live keeps Hide stage. Same frame → byte-identical screenshots (test).
5. **Item 7**: the Autopilot fired **Colour hit** on a drum fill-and-crash - removed with the bank. Flash FX had no on-screen home left, so Override pages get a **Flash FX** button type (`type: flashfx, action: <kind>`). The palette bank is three rows running sideways (scrolls beyond the width); the page's 1200 px max width is lifted. Stage view box unchanged at 1366 px (1162 × 230, recorded before the change).
6. **Item 5**: the switch saves through the store with the gig lock lifted for that change only (`store.recovery()`, as the v4 interface swap).
7. **Item 4**: native range inputs turned upright (`writing-mode`), not a custom element: touch, mouse and keyboard come free; wheel / Shift / double-click added. No flash / solo buttons (none exist, as in v12).
8. **Item 6**: the haze controls also left the Autopilot page (it had Off / Manual / Pulse / Boost) - one place only. The Live level fader is a live control (not saved), like the masters. Daily on-time is kept in app data (`<state>.haze_time.json`, today only). "Hold-to-boost vs timed" is the existing boost length (0 = held).
