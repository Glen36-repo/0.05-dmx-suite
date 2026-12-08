# DMX Suite — tempo from the groove (auto-seed) brief (08/12/2026)

## Problem
Tempo source `drums` never locks unless it is seeded by a tap or a count-in. On the rig 08/12/2026 19:15, with Callen playing:
- Hits arriving ~12/s on ch 10 via the Midi Rack node, kick / snare / toms all mapped
- `tempo_status`: bpm null, raw_bpm null, confidence 0, freewheel true, seed_source ''
- The Band kit has no `count_in` role (side stick 37 sits in Snare, hi-hat pedal 44 is `hat`), so a count-in can never fire
- Beat FX run on the free beat, not the band

Glen wants the drums alone to set the tempo — no tap or count-in needed.

## Requirement
A1. With source `drums` and no seed, estimate BPM from the playing (kick + snare onsets weighted as now, hats / toms / cymbals at their weights) over `window_s`. Inter-onset interval histogram or autocorrelation — pick in the plan.
A2. Octave / half-time resolution: fold candidates into `bpm_min`–`bpm_max` (default 70–180). Prefer the kick/snare backbeat period (snare on 2 and 4) over hat 8ths/16ths.
A3. Lock only when the candidate holds within `lock_pct` for `auto_seed_beats` (default 8) and confidence ≥ `confidence`. Then hand over to the existing tracker (deadband, jump, glide unchanged). `seed_source: groove`.
A4. Tap and count-in still win: either one overrides a groove seed straight away.
A5. Re-seed: after freewheel (drums stopped > `count_in_silence_s` or lost), the next groove re-seeds the same way — every song starts clean without a count-in.
A6. Fills: no seed or jump from a fill alone (tom-heavy, irregular IOIs) — confidence stays under the threshold.
A7. New params (set_tempo_params, saved to the rig): `auto_seed` (default true), `bpm_min`, `bpm_max`, `auto_seed_beats`.

## Diagnostics
C1. `tempo_status` adds `candidate_bpm`, `candidate_confidence`, and `waiting_for` (e.g. "8 steady beats", "confidence 0.31 < 0.4", "no kick/snare in window").
C2. `autopilot_status` decision log notes the seed source when the tempo locks.

## Tests
- MIDI replay of recorded grooves at known BPM: straight rock 8ths 120, half-time 140 (expect 140 not 70), shuffle 96, four-on-floor 128, ballad 72. Lock within 4 bars, ±2 %.
- Fill-only and random-hit replays: no lock.
- Tap after a groove seed overrides at once; count-in still works when a `count_in` input exists.
- Stop 5 s, restart at a new tempo: re-seeds within 4 bars, no glide from the old tempo.
- Replay golden for existing tap / count-in paths unchanged.

## Acceptance (on the rig)
- Callen plays a song cold, no count-in: beat FX on the band within ~2 bars of the groove settling.
- Songs back to back at different tempos: each locks without anyone touching anything.

## Also seen 08/12/2026
- Note 27 (D#1, vel 127) arrived from the kit mid-fill and hit the **Drum mode trigger** input → DRUM off, next hits ignored. Find which kit zone sends 27 and move the trigger off ch 10 / to an unused note.
- Open DMX COM3 wouldn't open with the D2XX break ("device not found"); `serial_break` works (40 fps, 0 errors). Look at why D2XX open fails while VCP sees the FTDI.
