# v20 build plan (03/12/2026)

Brief: `docs/v20-brief.md`. Base: `main` after v19 (`1fa423f`). One part, one branch `v20-stack`, one PR. `ruff`, `mypy`, `pytest` green before push; CHANGELOG, SCOPE, `docs/manual/auto-show.md` (Stack), `get_guide` updated. Rules unchanged: Stack still lights only its own pixels (no background glow, rule 4); `trail` defaults to 0.

## What the code says (read 03/12)
- **A (flicker):** confirmed. `Stack.render` (`effects/v8colour.py`) gives every block one `drop` whatever it falls: `falling = landed + round((n-1-landed) * (1-f))`. On an 8-px bar the first block crosses 7 cells in one drop (0.25 s at 120 BPM, 0.2 s at speed 1.25), so cells are lit ~1 frame and some are skipped.
- **B (two piles):** two causes, one confirmed and one to pin down with the sim first.
  1. **Confirmed:** a same-FX change is `kind = "blend"` in `App.play_ride_pick` and keeps the full mood fade (`pick.ride.fade * 4`, LOW = 4 s); only a new Colour FX goes through `_fx_change_fade`, so `crossfade_cap_s` never applies to blends. That is why breaks showed up to 3.9 s after the change.
  2. **Why the piles differ:** `ScenePlayer.carry` keeps the layer's time continuous (rescaled by `period()`, which for Stack is one `drop`). That is exact when only tempo / speed changes. But Stack's state is `(t + off) mod cycle` per stack, with `cycle = n·drop + hold + gap` and `off` a seeded fraction **of the cycle**. Anything that changes the cycle without changing `drop` — hold / gap from the mood's FX variant, Darkness lit (it lengthens the gap), a different stack layout from a Feel size change — moves every stack to a different point in its cycle at the same time. One per-layer time offset can't fix that, because each stack's cycle length differs (it depends on its own `n`). The first build step reproduces the brief's sim as a test (C1) and records which of these the 03/12 settings hit.

## The smallest change for each item
| Item | Change |
|---|---|
| A1 constant speed | A block falls at `fall` cells per beat; one block's time = `max(d, 1) / fall` beats for `d` cells (a block landing straight on the pile still takes one cell's time). Fill time = the sum over the pile, worked out per stack; `cycle = fill + hold + gap` as now, so hold / gap / Darkness behave as before. `period()` returns one cell's time (the shortest thing that moves), so `carry` rescaling and palette cycling still line up. |
| A2 ≥ 2 frames per cell | `Run` gains `frame_s` (the engine's measured frame time, default 1/40 s). A cell's time is never less than `2 · frame_s`: at a higher speed the block takes longer rather than skipping cells. |
| A3 `fall` param, old scenes | New `fall` (cells per beat). Not set: worked out per stack so a full fill takes what it takes today (`n · drop`): `fall = Σ max(d,1) / (n · drop_beats)` (8 px: 29 cells in 4 beats ≈ 7.25). So old scenes with `drop_beats` / `drop_s` keep their full-fill time; `drop_beats` stays as the fallback. Set: used as given (open item 1). |
| A4 `trail` | `trail` 0–1 (default 0): the cell the block just left at `trail ×` its level, fading over one cell's time. Only cells the block has passed through this fall; nothing else lights (rule 4). |
| B1 keep the pile | An FX may declare `phase_shaped = True` (Stack, Fill, Random fill, Bounce, Comet — the ones whose look is a shape in time, from the effects list). On a same-FX Autopilot change, `carry` already keeps the time; the pile stays exactly when the cycle is unchanged (tempo / speed / colours / palette only). New `Effect.same_cycle(old_p, new_p)` (Stack: compares drop / fall / hold / gap and the lit it was given) says whether that holds. |
| B2 cut when it can't | Same-FX change on a `phase_shaped` FX whose cycle **does** change: a cut on the next beat (the `_fx_change_fade` cut path with `cut_at`), never a blend of two piles. Colours / palette-only changes still ease through the colours (B1). Open item 2. |
| B3 cap every blend | `crossfade_cap_s` (and the one-bar cap when a BPM is known) applies to every Autopilot fade that blends two players, same-FX blends included: `play_ride_pick` sends blends through the same cap. |
| C1 sim test | `tests/test_v20_stack.py`: headless App + Autopilot on `shows/` full rig, 40 fps and 32 fps, the 03/12 settings (staggered timing, auto Darkness on HIGH, cap 2 s, Stack darkness-exempt), each Colour FX through LOW / MID / HIGH. Counts one-frame on-off-on pixel blinks per 1,000 bar-frames (Stack must drop from ~72 to the pack, under 5; the others must not get worse) and, for Stack, pile jumps other than +1 landing, the moving block, or a clear to 0, outside the first frame of a cut. Kept quick (sim time, not real time). |
| C2 `autopilot_status` | The crossfade block gains `last: {kind: crossfade \| blend \| cut, fade_s (asked), ran_s (real), at}`. |

## Also seen live (brief: maybe not v20)
- **`preview_look` 60 s replaced after ~30 s:** check whether the Autopilot's timer still fires during a Claude preview (the preview should pause it like a held look). If it's a one-line fix with a test, it goes in this PR; otherwise a note for Glen.
- **Tap tempo with no BPM ran beat FX at the 120 default:** expected until the first two taps; check the UI says "no tempo yet (120 assumed)". Same rule: small fix here or a note.

## Tests
`tests/test_v20_stack.py`: every cell a block passes lit ≥ 2 frames at 32 and 40 fps, speed 1.0 and 1.25 (8 px and 16 px bars); MID → HIGH → LOW → MID with carry: pile count only +1 / moving block / clear to 0; same-FX blend capped at `crossfade_cap_s`; cycle-changing same-FX change is a cut on the beat; old `drop_beats` and `drop_s` scenes fill in the same time as before (±1 cell); `trail` lights only passed cells; the C1 sim; `autopilot_status` `last`. Rule tests under both profiles (`tests/rulecheck.py`) for Stack with `trail`.

## Acceptance (brief) — here vs Glen
| Item | Here | Glen |
|---|---|---|
| Blocks visibly fall at MID / HIGH, no flicker over wireless | frame-count tests at 32 / 40 fps | the rig |
| Footswitch LOW / MID / HIGH while Stack plays: no broken piles | sim test | the rig |

## Open items (assumed answer first)
1. Default `fall`: match today's full-fill time (assumed), so a pile fills as fast as now but the falls look even.
2. Cycle-changing same-FX change: a cut on the next beat (assumed, as the brief's B2), not a ≤ 0.5 s fade (a fade of two piles is the glitch).
3. If the sim shows the 03/12 breaks came only from the uncapped blend (B3) and never from a cycle change, B2 still goes in (cheap) — assumed.
