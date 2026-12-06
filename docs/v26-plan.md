# v26 plan (setup and editing usability)

Brief: `docs/v26-brief.md` (#85–#91). Three parts built in parallel on `main`; each part owns its own section
below so the three plans merge cleanly.

## Part A: fixes (`v26-a-fixes`, #85, #90)

One commit per item, gate after each (`ruff check dmx_suite tests installer`, `mypy dmx_suite`, `pytest -q` with
Playwright + Chromium so the UI tests run). CHANGELOG lines under **v26**.

### A1. Fixture delete vs MIDI map entries (#85)
1. **Delete strips MIDI maps** (`store.remove_fixture`, so the UI and MCP `delete_fixture` both get it): every
   `midi/*.yaml` mapping with a `fixtures:` list (named or raw) loses the fixture, including pixel selections of it
   (`bar_1:px3`). An entry whose list ends up empty is removed. It is the same single `apply` as the patch and rig
   edits, so one backup and one undo restore everything. The UI / MCP result lists what was removed (`notes`).
2. **Blocked deletes name the entry**: MIDI map flash fixture errors carry the entry (`input snare`,
   `note ch10 #40`) as well as the file; looks and scenes already name the item.
3. **Raw mappings on the MIDI page**: `/api/inputs` returns `raw` rows (message, label, and `also` = named inputs
   on the same message that already do the same action, e.g. "also flashed by Snare"). A "Raw mappings" card lists
   them with **Convert to an input**, **Edit** (flash fixtures) and **Delete**. Store methods
   `raw_mapping_delete / _convert / _edit` (backed up, refused under gig lock); convert reuses
   `migrate.mappings_to_inputs` for the one entry and refuses when the target input already has that action
   (delete the duplicate instead). MCP `list_raw_mappings` / `edit_raw_mapping`.
4. **Starter show**: neither the shipped `shows/midi/default.yaml` nor `starters.py` holds the legacy ch 10
   note 38 / 40 / 42 flashes on `main` any more; a test now keeps it that way. Shows that still carry them get the
   Raw mappings card (3) to convert or delete them.
5. **`open/<show>-claude` working copy**: written by `DmxTools` (MCP) for a `.dms` show; it only re-unpacked when the
   `.dms` file changed, so with Manual save (v7) or before the app packed a change, Claude kept reading the old
   fixtures. Fix: before each tool call, when the app has the show open (its lock is live), mirror the app's own
   working copy into Claude's when their content differs (state hash updated so it is not later taken for unsaved
   changes).

### A2. Wizard-done state in app settings (#90)
- `settings.py` gains `wizard_done` (app settings, not the browser). `/api/state` (or the wizard endpoint) reports
  it with whether the open show is set up (has outputs and fixtures).
- `views/wizard.js` offers the wizard uninvited only when the setting is off **and** the show is not set up; the
  browser `localStorage` flag is no longer consulted. Setup › "Run setup wizard" still opens it. "Close (don't
  show again)" and finishing write the setting.
- Tests: fresh browser context + set-up show → no wizard; empty new show → wizard; setting persists across a
  restart (settings file).

### Decisions
- Raw mapping **Edit** is limited to the flash fixture list; other raw actions are converted or deleted (a
  converted entry gets the full Does editor).
- No automatic removal of legacy raw flashes from existing shows: they show as raw rows flagged as duplicates, so
  nothing changes without the user seeing it.
