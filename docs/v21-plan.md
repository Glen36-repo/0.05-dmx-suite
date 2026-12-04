# v21 build plan (04/12/2026)

Brief: `docs/v21-brief.md` (PR #59). Base: `main` after v20 (`a90b9be`). Three stacked branches, one PR each: `v21-a-gear` → `v21-b-page` → `v21-c-setlist`. `ruff`, `mypy`, `pytest` green before each push; CHANGELOG, SCOPE (v21 section), `docs/manual/midi.md` (Outputs), `get_guide` updated per part. Rules unchanged: gear messages are MIDI only and never touch DMX, haze or the grand master. Show file format 17 → **18** (new `outputs.yaml`, `{send:}` parts, setlist `send:`). No upgrade step is needed, because everything new is optional and old files load as they are.

## What the code says (read 04/12)
- Every MIDI out part goes through `busk_midi.parse_midi` → `MidiPart` → `App._send_midi`. Override `midi:` and input `send_midi` both use it, and v18's `delay_ms` and `value: pass` live there. A `{send: gear.msg}` part only has to resolve into `MidiPart`s before `_send_midi`, so nothing downstream changes.
- Single show files are listed in `versions.FILES` (`inputs.yaml`, `panels.yaml`, …). `outputs.yaml` joins them. `store.rename()` and the `rename_*` helpers already rewrite references across files, which is the pattern for D4.
- Setlist songs (`shows.Song`) have no send hook. `ShowController.go_song` is the one place a song starts, so D3 goes there.
- User-wide files: `paths.data_dir()` (`%LOCALAPPDATA%/0.05 DMX Suite`, kept out of OneDrive). User profiles go in `data_dir()/profiles/`.
- Claude has no panels tools. `claude_tools.py` only documents `save_item kind: panels`.
- **USB MIDI node drop (brief "also found"):** confirmed in code. `App._usb_changed` probes **every** Espressif port the rig doesn't already use. `SerialTransport` opens with pyserial's defaults, which raise DTR/RTS, and on the AtomS3's native USB CDC that resets the board. A MIDI node on USB is reset at start-up and on every registry rescan.

## A. Gear, profiles, stored messages, `{send:}` (`v21-a-gear`)
| Item | Change |
|---|---|
| A1 `outputs.yaml` | New `midi/gear.py`: `parse_outputs(d) -> Outputs` with `gear: {id: {name, port, channel, profile, colour, messages: {id: {name, helper?, fields?, parts?}}}}`. Added to `versions.FILES`; `ShowFiles.outputs`. A missing file means no gear. |
| A2 overlap warning | `gear.warnings(outputs, inputs, rig)`: two gear on the same port + channel; gear on **0.05 MIDI Out** on a channel that an input from a radio MIDI node uses, while any MIDI node's DIN OUT takes "MIDI nodes". Shown as load warnings, and on the gear card in B. |
| A3 port missing | Each gear shows once in alerts when its port isn't plugged in, deduplicated by gear rather than by message (the v18 dedupe, keyed by gear). |
| B1 profiles | `midi/profiles.py`: profile YAML `{id, name, maker, channel, confirmed, helpers: {id: {name, fields, pc?, cc?, value?, note?, bank?}}}`. Field types: a range `"1-42"` (an int), or a list `[A, B, C]` (the 0-based index, so HX `(bank-1)*3+slot` gives 02C → 5 and 03A → 6). |
| B1 expressions | `midi/expr.py`: parsed with `ast` and walked against an allow-list: int constants, field names, `+ - * //` (and `/`, read as whole-number division), unary minus, brackets. Anything else (calls, attributes, other names, floats) is refused at load. Results are range-checked 0–127, or 0–16383 for a 14-bit bank. |
| B2 bank select | `bank: {msb: "<expr>", lsb: "<expr>"}` (either or both) sends CC0 / CC32 before the PC. |
| B3 built-ins | `dmx_suite/profiles/*.yaml`, read-only: generic, HX Stomp (`confirmed: 04/12/2026 on Glen's unit`), Helix / HX Effects, Kemper, Axe-FX III / FM3 / FM9, Quad Cortex, Boss GT / Katana, Strymon. Every one except HX Stomp has `confirmed: ""`, which shows "check against your manual". |
| B4 user profiles | `data_dir()/profiles/`, loaded after the built-ins (a user id can't shadow a built-in id). Export / import is a single file. When a show is packaged (`package.py`), the user profiles its gear uses are copied into the show's `profiles/` folder (open item 1). |
| B5 bytes kept | A message stores `parts` (the bytes, the same parser as `midi:`), plus `helper` + `fields` for editing. On load, `parts` are used as written. A message with only `helper` + `fields` (hand-written) is worked out by its profile. Changing a gear's profile leaves `parts` alone. |
| C1 messages | Message parts may omit `port` / `channel` (taken from the gear) or override them. The rules are the same as `parse_midi(input_part=True)`: up to 16 parts, `delay_ms`. |
| D1 / D2 `{send:}` | `parse_midi` accepts a part `{send: gear.msg}`. It is checked against `outputs` at load (an unknown reference is a load error with the file and widget). It is **resolved at send time**, so editing a message changes every button without a reload. The same parser covers Override `midi:` and input `send_midi`. |
| D4 rename / delete | `store.rename("gear" \| "midi_out", old, new)` rewrites `{send:}` in `panels.yaml`, `midi/*.yaml` and setlists. A delete is refused while the message is used, and the refusal lists where. |
| D5 raw blocks | Unchanged. Convert is in B. |

Tests (`tests/test_v21_gear.py`): parse and validate `outputs.yaml` and profiles. Expressions: names outside the fields, floats and calls refused, range checks. HX 02C → PC 5 and 03A → PC 6. Kemper perf 3 slot 2 → (3−1)×5+2−1 = 11. Axe-FX preset 300 → CC0 2 + PC 44 (and CC32 0 when the profile sends LSB). `{send:}` gives the same bytes as the raw form in Override and `send_midi`. Overlap warning. Rename rewrites references; delete-while-used is refused. Old raw panels load unchanged. Rule tests under both profiles (`tests/rulecheck.py`): a gear send changes no DMX.

## B. MIDI page Outputs, profile editor, Learn, Override picker (`v21-b-page`)
| Item | Change |
|---|---|
| E1 Outputs section | `views/midi.js` gets an Outputs section below the inputs, built on `miditiles.js` (the v16 tiles): one card per gear (name, profile, port, channel, online/offline, overlap warning), with its messages as tiles that light when sent and show the count tonight and when last sent. Tap = Test send. |
| E2 side panel | Edit gear; add / edit / reorder messages through the profile helper's form, with a live preview ("02C → PC 5"); raw parts editor (`sendmidi.js`); "Used by" list. |
| B4 profile editor | Opened from the gear panel ("Edit profile" / "Copy to my profiles"): fields, formula, bank select, preview, export / import. Built-ins are read-only and copy on edit. |
| C2 Learn | `POST /api/midi_out/learn {gear, message}` arms a 10 s listen. The next message on the gear's channel, from any MIDI input, is stored. A CC0 / CC32 followed within 200 ms by a PC is stored as one message with bank select (open item 2). Messages on other channels are ignored. **MIDI Seen**: "Save as output message" on a row, then pick a gear. |
| D1 Override picker | Override widget editor: Type MIDI → gear → message. Raw stays as "Raw MIDI". |
| D2 Does picker | `send_midi` rows offer the same gear → message picker. |
| D5 convert | A banner on Outputs when raw parts in panels or inputs match a gear's port + channel: **Convert** turns each into a gear message, named from the widget label, and rewrites it as `{send:}`. A backup is taken first, and nothing changes until the user presses the button. |
| E3 gig lock | Tiles still send; every edit route returns the gig-lock refusal. |
| strings | All in `i18n/en.json`. |

Tests: Playwright: the Outputs section renders, Test send reaches the log driver, the helper form preview, an Override pick by name. Learn stores only the gear's channel, and bank select + PC as one message. Seen → Save as. Convert gives the same bytes. Gig lock: send works, saves are refused.

## C. Setlist send, Claude tools, MIDI node USB fix (`v21-c-setlist`)
| Item | Change |
|---|---|
| D3 song send | `Song.send: list[str]` (`gear.msg`, checked at load). `Setlist.send_gear: bool`, which defaults to true when any song has `send:`. `go_song` calls a new `on_song_send(refs)` hook → `App._send_midi(..., "setlist <song>")`, unless the switch is off. Setlist builder: a per-song "Send" picker plus the setlist switch; the Live page setlist strip shows the switch too. |
| F1 tools | `list_midi_outputs`, `save_midi_output(gear, message?, value_yaml)`, `rename_midi_output`, `delete_midi_output`, `list_device_profiles`, `save_device_profile`. Saves, renames and deletes are refused under gig lock. |
| F2 `send_midi_output` | A live action, allowed under gig lock (decision 4). Monitor › MIDI out shows "from Claude". |
| F3 panels | `get_panels`, `save_panel(id, value_yaml)`, through the same validation as the Override editor. |
| USB MIDI node | The finder opens Espressif ports with DTR and RTS held low **before** opening (pyserial `Serial()` unopened, then `dtr = rts = False`, then `open()`), so the board isn't reset. A port whose USB serial number is a known radio node that isn't DMX_TX (a MIDI node or receiver) isn't probed at all, and a port that didn't answer is not probed again until it's replugged. |
| 15 s drop on own power | Not reproducible here. I'll check the app side (offline timeout vs the 1 s heartbeat, and whether a MIDI node's heartbeat can be dropped by the loop guard / repeat filter) and fix it if it's in the app. Otherwise I'll write a bench checklist in `firmware/README.md` for Glen. |

Tests: setlist song change sends the gear messages; the switch off sends nothing; `go_song` back to a song sends again. MCP: every tool, including a save refused under gig lock and `send_midi_output` working under it. Finder: a fake port records that DTR/RTS were low before open; a known MIDI node serial isn't probed; a failed probe isn't repeated.

## Acceptance (brief): here vs Glen
| Item | Here | Glen |
|---|---|---|
| HX gear ch 4, 02C / 03A, Override by name | tests + log driver bytes | the HX switches |
| Learn a Kemper performance from GTR A's board | Learn test with the fake input | the rig |
| Setlist song change sets the HX preset; switch off doesn't | tests | the rig |
| User profile works in a second show | test with two show folders | the laptop |
| MIDI node on USB stays online | finder tests | plug one in |

## Open items (assumed answer first)
1. User profiles a show uses travel inside the `.dms` (copied into `profiles/`), and on another laptop they're used from the show without being added to that laptop's profiles. Assumed **yes**, as the brief suggests.
2. Learn takes a bank-select CC0 / CC32 + PC that arrive within 200 ms as one message. Assumed **yes** (Axe-FX / Quad Cortex boards send them that way).
3. Convert is a button the user presses, never automatic on load. Assumed **yes**.
4. The USB MIDI node fix goes in v21 part C, not a separate fix PR. Assumed **yes**.
