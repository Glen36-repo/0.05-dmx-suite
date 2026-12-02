# v16 build plan (02/12/2026)

Brief: `docs/v16-brief.md`. Mock-up: `docs/v16-mockups/16-midi-tiles.png` (saved in the plan commit). Base: `main` after v15 (A–D merged, `350230a`). One part, one branch `v16-midi-tiles`, one PR. Commits per item with their tests; `ruff`, `mypy`, `pytest` green before each push; Playwright at 1200 / 1600 / 390 px for the MIDI page. CHANGELOG, SCOPE, `docs/manual/midi-osc.md`, `get_guide` and `i18n/en.json` updated.
Rules unchanged. No rule-layer change: the MIDI map, router and actions are the same, so MIDI replay output is identical (golden replay test kept); the Test button routes through the same path as a pad (`MidiRouter.handle`, test flag: never the tempo).

Reuse first: v15's `js/doespicker.js` (Does chips' **+**), `App.seen_add` / `seen_ignore` / `set_input_does` / `input_does`, `ShowStore.put_input` (moves an input between devices), `/api/midi/learn_input` (Learn, + note), the calibration flow in `views/midi.js`, `App.drum_hit` + `MidiRouter.test_hit` (Test), `midi/named.suggest` + `GM_DRUMS` (names), `midi/seen.py` (counts), the live feed's MIDI lines (`onMidi`), `reducedMotion()` (`js/dom.js`). New only: `js/miditiles.js` (tile layouts + light-up), `js/views/midi.js` rewritten around tiles and the side panel.

## Answers to the brief's "plan to say / confirm" points
| Point | Answer |
|---|---|
| Drum kit order from the kit's roles (1) | Top row: **cymbals** (by note, low first: crash 49, ride 51) then **toms** (by note, high first: 48, 47, 45, 43 = rack toms to floor). Bottom row: **hat**, **snare**, **kick**, then anything else (count-in, tap, trigger-only, no role) by note. Role = the input's drum role (`midi/named` roles; a kit zone's role for kit pads). |
| Where the layout is stored, how a user sets it (1) | A `layout: grid \| pedal_board \| drum_kit` key on the device in `inputs.yaml` and on device profiles (`midi/devices/*.yaml`, the show's `devices/`); missing = `grid`. Shipped profiles: `fcb1010.yaml` → `pedal_board`, `td25.yaml` / `gm_drums.yaml` / `samplepad4.yaml` → `drum_kit`; the shipped show's `fcb1010` and `td25` devices get the same. Users set it in the device card's **⋯ › Layout** (Grid / Pedal board 2×5 / Drum kit), saved through `ShowStore.put_input`'s device info (the existing device write, now taking `layout`). |
| Live feed frame / event and rate (2) | The state stream's **`midi` lines** (`/api/events`, `app.monitor.since(seq)`), which the MIDI monitor already uses. Today they only go out when the stream wakes (a state change, ~10 Hz, or its 0.2 s timeout), so a hit can wait up to 200 ms. Change: `MidiMonitor` gets an `on_add` hook that **pokes** the live feed. Review 3: the poke is **rate-capped and coalesced** (at most ~30 a second) and **never blocks the MIDI thread**: `on_add` only sets a `threading.Event`; a small feed-poker thread waits on it, clears it, wakes the streams (`cond.notify_all()` without a new state) and then waits 1/30 s before it can poke again, so a burst of messages costs one wake per 33 ms. Lines still go out within ~35 ms on the laptop. Lines gain `ids` (the named input ids it matched; today only display names). No extra cost when the MIDI page isn't showing: the lines already go to every screen; the page ignores them unless it's on screen. |
| Test exists? (3) | **Yes, for notes**: `App.drum_hit(input_id)` sends a note on / off through `MidiRouter.handle` on port `test` with `test_hit` (same route as the pad, never the tempo; shown in the monitor). v16 widens it to **program changes** (`App.test_input`, same path). **CC / OSC inputs: no Test** (firing a fader would jump e.g. Darkness or the grand master to one value) — the button is hidden for them. Refused under gig lock, as `drum_hit`'s callers are. |
| Where counts live (4) | Extend `midi/seen.py` (no second counter). Each Seen row gains **`hits`** (presses: note-on with velocity > 0, a program change, a CC message, an OSC message — the row's existing `count` counts note-offs too and stays for the Seen list) and the existing `first` / `last`. **All-time** = `hits` + `first`, saved with the rows in **app data** (the Seen file, written every 2 s as now — not show data, so no undo, no "changed" mark, no format change). **Tonight** = an in-memory `tonight` per row, zeroed at start and by Reset counts, plus `tonight_since`. A named input's counts = the sum over the rows it matches (`router.inputs.match`, so an input with two notes, e.g. hi-hat 42 / 46, adds both). Rows that existed before v16 start `hits` at 0 (their `first` is kept). Review 4: **Clear** (Heard list) removes **unnamed rows only** — rows no named input claims (`router.inputs.match`) — so a named input's all-time count is never cleared by it; Reset counts zeroes tonight only. **Cap / eviction**: `seen.py` caps the list at 500 rows (`CAP`) and evicts oldest-first, preferring rows that are untagged and not mapped; when every row is tagged or mapped it currently evicts any row, so a named input's row could go. v16: eviction only ever picks rows no named input claims (a `keep` check the app supplies: `router.inputs.match`); if none are spare the list may go over the cap (named inputs' rows are bounded by the inputs themselves). |
| MCP changes (Kept as is) | `list_inputs` adds `count_tonight`, `count_total`, `last_heard_s`, `first_seen` per input and `layout` per device; `save_input`'s `device_info_yaml` accepts `layout`. No new tools; no tool removed (Listen and Reset counts are page controls). Guide and the TOOLS test updated. |
| Show file format change? (Kept as is) | **Yes, format 16 — for `layout` only.** The device parser refuses unknown keys (`midi/named.parse_inputs`: name / port / channel / inputs), so a v15 app reading a v16 `inputs.yaml` would fail with "unknown settings ['layout']" rather than the clear "newer format" message. Format 16 = a no-op upgrade step (inputs, device), so older files open unchanged and the shipped show / profiles are restamped. Counts are in app data: no format impact. |

## Picture vs brief (brief wins)
| Mock-up | Picture | Built to |
|---|---|---|
| FCB1010 card | "Bank 2" selected but the top row shows PC 5–9 (bank 1 pedals) and the bottom PC 10–13 (bank 2) | the Bank switch shows **one bank** (brief): 2×5 of that bank's pedals; the names match the picture (bank 1 "Pedal n", bank 2+ "Bank b · n") |
| Kit card | Hi-hat on the top row; Floor tom (just added) on the bottom | the brief's order: cymbals and toms on top, hat / snare / kick below; a tile just added by Listen goes in its role's place (Floor tom → top row, after the toms) |
| Tile counts | full numbers on every tile (3105, 1840); CC 7 shows 310 | CC tiles compact over 999 (`1.2k`, brief); note / PC tiles show the full number up to 99 999, then compact (so counts stay readable on a busy kit) |
| Groups | not shown | kept as v15's folded Seen list under the Heard list (the brief's "Groups… dialog" is that fold; open item 9) |
| Monitor | not shown | stays at the bottom (brief) |
| Everything else | header legend + "Counts: tonight since 19:02" + Reset counts + Add device; Bank switch, + Listen for new, ⋯ in the card header; tall expression tiles with bars; dashed "drop here" while dragging; LISTENING tag + hint + Done + "hit a pad…" tile; side panel (name / device / Does chips with + / Tonight / All time / Learn / Test / Move to… / Remove); Heard list with ticks, suggested names, device chips, Add ticked to <device>, drag hint | as drawn |

## Decisions (02/12/2026, assumed until review)
1. One branch, one PR; no format bump for counts; format 16 for `layout`.
2. The v15 per-device tables are removed (open item 1).
3. Tile light-up is client-side from the existing MIDI lines (no new endpoint); the server only pokes the feed sooner, rate-capped (review 3).

## Review (02/12/2026, Glen)
1. Pedal board: a pedal firing in a bank that isn't shown switches the Bank shown to it and clears the selection; test.
2. Listen only takes unnamed messages matching the listening device's channel / port (a device with neither takes any); others go to the Heard list as normal; test: a ch 10 note while the FCB1010 listens does not become an FCB tile.
3. Feed poke rate-capped (~30 a second, coalesced), never blocking the MIDI thread; test: a CC stream stays under the cap and drum flash frame timing is unchanged.
4. Heard list Clear only removes unnamed rows; eviction can't drop a named input's counts; test.
4. Name and device suggestions are worked out on the server (`App.seen_suggest`) and sent with the Seen rows, so the page, Listen and Claude agree.

## 1. Device tiles
Files: `js/views/midi.js` (rewrite of the device cards), new `js/miditiles.js`, `style.css`, `index.html` (MIDI page markup), `i18n/en.json`, `midi/named.py` (+`layout`), `store.py` (`put_input` device info takes `layout`), `midi/devices/*.yaml`, `shows/inputs.yaml`, `versions.py` (FORMAT 16).
1. `miditiles.js` `layoutFor(device, inputs)` returns the tile order / grid: **grid** = message order (type, number), wrapping CSS grid; **pedal_board** = program changes grouped into banks (`bank = number // 10 + 1`, pedal `number % 10 + 1`; the FCB1010 sends PC 0–9 for bank 1's ten pedals), a 5-column grid of the bank shown, CC inputs as tall tiles in a column at the right; **drum_kit** = the role order above, two rows.
2. Card header: name, channel tag, `n inputs`, **Bank** segmented control (only banks with inputs; pedal board only; remembered per screen; review 1: a pedal firing in a bank that isn't shown switches the Bank to it and clears the selection), **+ Listen for new**, **⋯** (Rename device, Layout, Save as profile, Add input by hand, Delete device — existing calls).
3. Tile: message (`PC 9`, `note 38`, `CC 7`), tonight count (CC compact over 999, others over 99 999), name, Does summary (v15 `summary()`), left edge green / blue (`does.length`). CC tiles carry a value bar.
4. No sideways scroll: `repeat(auto-fill, minmax(…))`; the pedal board drops to 3 columns under 600 px.
- Tests: FCB1010 profile → bank 1 shows 10 PC tiles as 2×5 and two tall CC tiles; a PC in bank 2 arriving while bank 1 shows switches to bank 2 and nothing is selected (review 1); Bank switch lists only banks with inputs; kit → cymbals / toms on row 1, hat / snare / kick on row 2; a device with no layout → plain grid in message order; Layout picker writes `layout:` and survives reload; format 16 upgrade is a no-op and a v15 file opens; Playwright at 3 widths, no sideways scroll.

## 2. Tiles light up
Files: `midi/monitor.py` (`ids` on entries, `on_add` hook), `web/feed.py` (`poke`), `app.py` (wire the hook), `js/miditiles.js` (`light(entry)`), `style.css`.
1. Server: `MonitorEntry.ids`; `MidiMonitor.on_add` → `LiveFeed.poke()`.
2. Page: on each `midi` line (only while `#page-midi.on`): find the tile by `ids` (or the Heard row by row id), add `.lit` with `--lit` = 0.35 + 0.65 × velocity / 127 (floor for a soft hit), count +1, remove after 300 ms; a note-on stays lit until its note-off when one comes. CC: set the bar to value / 127 and pulse the outline. `reducedMotion()` → count and bar only, no class animation.
3. Gig lock: display only, so it just works.
- Tests: a known note → its tile gets `.lit` within one feed line (< 150 ms in the test) and loses it after the fade; count +1; a held note stays lit until note-off; a CC moves the bar; reduced motion: count changes, no `.lit`; the page off → no DOM work (a counter in the test hook); feed poke latency: a line is delivered < 100 ms after `MidiMonitor.add` (server test); review 3: 1000 CC messages in 1 s give ≤ ~32 pokes (cap + slack) and `MidiMonitor.add` never waits on the feed lock; a drum hit's DMX frame is still sent before `MidiRouter.handle` returns (rule 2 timing unchanged with the poker running).

## 3. Side panel
Files: `js/views/midi.js`, `index.html`, `style.css`, `app.py` (`test_input`), `web/server.py` (`POST /api/midi/test_input`), `i18n/en.json`.
1. Click a tile → `.selected`, panel at the right (a bottom sheet under 760 px): Name (in place → `put_input`), Device (drop-down → Move: `put_input` to the new device, explicit channel kept), **Does** chips with **+** (v15 picker with search; a chip's ✕ removes; targets shown as `Drum flash → bar_2, bar_3`), Tonight (count, last heard), All time (count, first seen), **Learn (press it)** (`learn_input`), **Test** (notes / program changes), **Move to…** (same as the drop-down), **Remove** (`delete_input`, refused while used, as now); drum inputs: Calibrate and **+ note**.
2. Gig lock: fields disabled, buttons hidden but the counts.
3. Nothing selected: legend + one-line hint.
- Tests: rename, move, Does add / remove, Learn, Test, Remove each round-trip to `inputs.yaml` / the MIDI map; gig lock read-only; Test fires the input's actions once (a flash input flashes; tempo untouched); no Test for a CC; existing v15 MIDI tests pass with selectors moved to the panel.

## 4. Counts on every input
Files: `midi/seen.py` (`hits`, `tonight`, `tonight_since`, `reset_tonight()`), `midi/router.py` (passes press / release so only presses count), `app.py` (`input_counts()`, joined into `/api/inputs` rows; Seen rows already carry theirs), `web/server.py` (`POST /api/midi/counts {action: reset}`, allowed under gig lock), `claude_tools.py` / `mcp_server.py` (`list_inputs` fields), `index.html` (header "Counts: tonight since 19:02" + Reset counts).
- Tests: known and unknown inputs both count presses (a note on + off = 1); an input with two notes sums both; Reset zeroes tonight only; all-time survives a restart (app data reload); a hit leaves the store's undo stack and the `.dms` dirty flag untouched; Reset works under gig lock; `list_inputs` returns the counts; review 4: Clear on the Heard list leaves a named input's rows (and all-time count), including a row hit before the input was named; filling the list past 500 never evicts a named input's row.

## 5. "Heard, not named yet" at the bottom
Files: `index.html` (list moves under the device cards, above the Seen fold and Monitor), `js/views/midi.js`, `app.py` (`seen_suggest(row)`: device guess + name; `seen_add_many(rows, device)` one store change), `web/server.py` (`/api/midi/seen` actions `add_many`, rows carry `suggest`), `style.css`.
1. Device guess: a device whose channel is the row's (a port match breaks a tie), then a device whose port matches, then a v12.1 group whose rules match the row and whose name is a device's name, else none lit. Chips for every device + **+ New device**.
2. Name: ch 10 notes from `GM_DRUMS` ("Floor tom" for 43); program changes on a pedal-board device "Pedal n" (bank 1) / "Bank b · n" (PC 14 → "Bank 2 · 5", as the mock-up); others "CC n", "Note n" (`named.suggest` wording). Shown with a "suggested" tag until typed over.
3. Assign: **Add** on the row; tick several → **Add ticked to <device>** (one store change); **drag** a row onto a card (HTML5 drag; a dashed "drop here" tile while dragging) → same call. After Add the new tile is selected.
4. Empty → one muted line. Ignore / Clear as v15. Gig lock: list fills and counts; Add / tick / drag disabled.
- Tests: note 43 ch 10 → device = the ch-10 device, name "Floor tom"; Add → tile there, row gone, tile selected; Add ticked moves three in one backup; drag does the same; Ignore; gig lock refuses.

## 6. Listen for new
Files: `app.py` (`listen(device | None)`, state `{device, until}` cleared on Done, timeout, page leave or gig lock), `midi/router.py` (an unnamed press while listening → app callback), `web/server.py` (`POST /api/midi/listen {device}` / `{stop}`), state feed (`listening` in the snapshot), `js/views/midi.js` (card outline, LISTENING tag, hint, Done; page leave sends stop).
1. While listening, an unnamed press (note-on / PC / CC / OSC) **that matches the device** (review 2: its channel if it has one, its port if it has one; a device with neither takes any) is added to that device with its suggested name (`seen_add` on a worker thread, never on the MIDI thread), so it never shows in the Heard list; an unnamed message that doesn't match goes to the Heard list as normal; known inputs just light. One device at a time. Ends on Done, page leave, 60 s without a new message (checked on the app's 1 s housekeeping tick), or gig lock turning on. Refused under gig lock.
2. The last added tile is selected.
- Tests: three new notes while listening → three tiles named from GM on the listening device, Heard list empty; review 2: a ch 10 note while the FCB1010 (ch 1) listens does not become an FCB tile and shows in the Heard list; a known note only lights; ends on Done / 60 s (fake clock) / leaving the page; refused under gig lock; a second device's Listen stops the first.

## Acceptance (brief) — here vs Glen
| Item | Here | Glen |
|---|---|---|
| FCB1010 walk: every pedal lights and counts, expression bars move | simulated MIDI + Playwright | the real board |
| Kit: each pad flashes in time, harder brighter | latency test + velocity class test | the TD-25 |
| Unset pad shows at the bottom with the right device, one tap adds | Playwright | the TD-25 |
| Listen on the kit, three new pads, Done | Playwright | the TD-25 / SamplePad |
| Tonight counts after a set; Reset before the next gig | store / app-data tests | by eye |

## Open items (assumed answer first)
1. The v15 tables are removed, no List / Tiles switch — yes.
2. Tonight = since app start or Reset counts; all-time also kept and shown in the panel — yes (stored as Seen row `hits` in app data).
3. Flash brightness follows velocity — yes (floor 35 %).
4. Layout per device (Grid / Pedal board 2×5 / Drum kit), FCB1010 and kit set by their profiles; no drag-to-arrange — yes (`layout:` key, format 16).
5. Names from the GM drum map and pedal numbers — yes.
6. Listen times out after 60 s without a new message — yes.
7. Test button — included (the note test path exists; widened to program changes; not for CC / OSC).
8. Banks numbered from 1 as the mock-up ("Bank 2 · 4" = PC 13); the Bank switch shows one bank at a time (brief), not the picture's mix — assumed.
9. "Groups… dialog" in the brief's Kept list: v15 has the groups as the folded Seen list, not a dialog. Assumed: keep that fold, placed under the Heard list.
10. Heard list **Clear** removes unnamed rows only, so named inputs keep their all-time counts (review 4).

## Changes on build
- Bank follow also applies when a tile is selected from outside (Listen's last tile in a hidden bank shows that bank).
- Leaving the MIDI page always sends a Listen stop (harmless when nothing listens) so a page change can't race the state feed.
- The Heard rows no longer carry a Does picker: Add, then set Does in the side panel (brief item 5 row list).
- The device filter (v15) is gone: every device is a card.
- Drag starts on the row (not the name box); keyboard / touch users use Add and Add ticked.

