# v27 brief — STANDBY master key

Agreed 10/12/2026. Builds on the between-songs moment (v7 A6, v12.1 §5, v15 §4–5).

## Why
Between-songs works well. Glen wants the same idea as a master control: one key that plays a chosen scene and overrides the show (breaks, pre-show, post-show, faults), until he turns it off.

## 1. STANDBY key (top bar)
- New **STANDBY** key in the top-bar group with MASTER, DRUM, BLACKOUT, HAZE, AUTOPILOT. Same style as the v23.1 keys: dim outline off, solid colour on. Colour is the plan's choice — it must differ from the existing keys (amber = Look, blue = DRUM, yellow = HAZE).
- Key text shows the scene name and time on, e.g. `STANDBY · Break · 4:12`. Off: `STANDBY`.
- **Tap** = toggle the default standby scene. **Long-press / right-click** = quick menu: the 4 slots (§2), fade times, Edit (opens the settings, §4).
- Picking a slot from the menu while STANDBY is on swaps straight to that scene (crossfade).

## 2. Standby scenes — 4 slots
- 4 named slots (defaults: Pre-show, Break, Post-show, House). Each slot plays **a saved scene or a generated look**, using the same picker as the between-songs look.
- One slot is the default (tap). Slots saved **per rig**.
- The scene plays as authored: no Darkness, no layer timing, no Autopilot changes (same as the between-songs scene rule, v7 A6).

## 3. Behaviour and priority
Top wins:

1. BLACKOUT
2. MASTER off → standby is dark too (**STANDBY needs MASTER on**). Kick-drum logo light keeps its MASTER exemption and shows the standby scene's colour.
3. **STANDBY**
4. DRUM
5. Held Look
6. Between-songs / walk-on / walk-off
7. Autopilot

- **DRUM is suspended** while STANDBY is on: drum hits never flash lights. The DRUM key keeps its on/off state and shows it's suspended (e.g. hatched). DRUM resumes as it was when STANDBY turns off.
- **No auto exit.** Drum hits, count-in, between-songs detection, setlist song changes and MIDI song-start never end STANDBY. Only these do: the key, the quick menu, MIDI `standby_toggle`, MCP / API.
- While on: between-songs / song-start detection is paused, and setlist gear messages (v21) are not sent by song starts.
- Autopilot keeps its state underneath (mood, set, held Look, layer clocks paused). On exit it fades back to what was playing before (setting, §4).
- Still applied to the standby scene: grand master and subs, head limits, exclusion zones, intensity curves, output safety rules.
- Haze: untouched (scenes never set haze, rule 5). Optional haze link "pause haze while STANDBY" on the Haze tab, default off.

## 4. Settings
On the Autopilot page **Moments** card (v15 §5) as a STANDBY tile beside Walk-on / Walk-off / Between songs; Edit opens:
- The 4 slots (name, scene / generated look) and which is the default
- Fade in (default 2 s) / fade out (default 3 s)
- On exit: **Resume previous look** (default) / Next look
- Start-up: Autopilot LOW (default, v7 E3) / **Start in STANDBY** (default slot)
- Saved per rig; refused under gig lock (settings only — the key itself works under gig lock).

## 5. Control
- MIDI-learnable actions: `standby_toggle`, `standby_slot_1` … `standby_slot_4` (slot action: off → on with that slot; on with another slot → swap; on with the same slot → off).
- Works under **gig lock** (performance control, like MASTER / DRUM / HAZE).
- MCP / API: `set_standby {on, slot?}`, `save_standby_settings {slots, default, fade_in, fade_out, on_exit, startup}`. `now_playing` and `autopilot_status` report `standby`, `standby_slot`, `standby_scene`, `standby_for_s`, `drum_suspended`.
- Stage view and 3D window: STANDBY badge while on.

## 6. Tests
- Priority table: every combination of BLACKOUT / MASTER / STANDBY / DRUM / held Look gives the order in §3 (unit test on the output layer).
- MASTER off with STANDBY on → all dark except the kick light (standby colour).
- DRUM on + STANDBY on → hits do nothing; STANDBY off → drum flash works again without touching DRUM.
- Drum hits, count-in, setlist next, between-songs gap → STANDBY stays on.
- Exit with Resume → same look / palette / held Look as before; with Next → a new look.
- Slot swap while on crossfades; slot actions and toggle work from MIDI under gig lock; settings refused under gig lock.
- Start in STANDBY setting: launch comes up in the default slot once DMX output connects.
- Settings and slots survive restart; old rig files load with defaults.

## Open items
None — ready for `docs/v27-plan.md`.
