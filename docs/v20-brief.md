# 0.05 DMX Suite — v20 brief: Stack glitch fixes (03/12/2026)

Repo: Glen36-repo/0.05-dmx-suite. Save as `docs/v20-brief.md`. Builds on main after v19 (PR #57). Plan before writing code (`docs/v20-plan.md`). Rules unchanged.

Why: Glen saw Stack "glitching bad" in the Autopilot. An offline simulation (headless App + Autopilot, `shows/` full rig, 40 fps, Glen's live Autopilot settings: staggered timing, auto Darkness on HIGH, crossfade cap 2 s, Stack darkness-exempt) ran every Colour FX through MID / HIGH / LOW. Stack was the only FX with real faults. Everything else was in line (hard steps in Bars / Glitter / Sparkle / Fire / Sound bars are by design).

---

## A. Falling block flickers (Stack render)

**Found:** every block gets one `drop` (0.5 beat ≈ 0.25 s at 120 BPM, 0.2 s at HIGH's speed 1.25) whatever distance it falls. `falling = landed + round((n-1-landed)*(1-f))` in `effects/v8colour.py` `Stack.render`. The first block on an 8-px bar travels 7 cells in 0.2–0.25 s, so each cell is lit about 1 frame (25–31 ms at 32–40 fps) and cells get skipped. Later blocks fall 1–2 cells in the same time, so they look slow. Sim: 72 one-frame pixel blinks per 1,000 bar-frames (most FX 0–3; Sound bars 35, the next worst). Wireless nodes make a 1-frame pixel worse.

**Fix:**
- A1. Blocks fall at a constant speed (cells per second, from the tempo and speed fader), not a constant time. The fill time then depends on the pile; keep the cycle timing (fill + hold + gap) worked out from that, so `period()` and the cycle still line up.
- A2. A cell the block passes stays lit at least 2 output frames (at the engine's real fps). If the speed would beat that, the block moves fewer cells per step rather than skipping frames.
- A3. New param `fall` (cells per beat), default chosen so a full 8-px fill takes about what it takes now. `drop_beats` stays for old scenes (mapped across).
- A4. Optional `trail` (0–1): a short fade behind the falling block. Default 0. It's off by default because of the no-background-glow rule.

## B. Two stacks blended on a mood change

**Found:** a LOW / MID / HIGH change that keeps Stack crossfades Stack into Stack out of step. Piles jump (full → 1, 8 → 2) and broken shapes show for 1–4 s. Sim: 8–10 broken frames per 6 mood changes, 49–50 broken frames per 2 min of LOW → MID → HIGH. Changes to move, palette or colour on their timers didn't break (carry keeps phase).

Likely causes (confirm in the plan):
- `ScenePlayer.carry` rescales time by `period()` ratio when speed changes, but Stack's `period()` returns one `drop`, not the cycle. Its per-stack seeded offsets and hold / gap may not scale the same way, so the new player is out of step.
- A same-FX change is a "blend", not a "crossfade" (`_xfade_note`), so `_fx_change_fade` doesn't cap it. It runs the full mood fade (LOW 4 s), which is why breaks were seen up to 3.9 s after the change with the cap set to 2 s.

**Fix:**
- B1. Stack (and any FX flagged `phase_shaped`: Stack, Fill, Random fill, Bounce, Comet — check the list in the plan) keeps its pile across a Feel / speed / mood change. The new player starts at the same fill state, not just the same scaled time.
- B2. If B1 can't be exact, a same-FX change on a `phase_shaped` FX is a cut on the next beat (colour / palette change still eases through the colours, not through two piles).
- B3. `crossfade_cap_s` applies to every Autopilot fade that blends two players, including same-FX blends on a mood change.

## C. Diagnostics

- C1. A `tests/sim_autopilot_glitch.py` style test: run each Colour FX through the moods and assert no one-frame on-off-on blinks above a set rate, and (Stack) no broken pile outside the first frame of a cut.
- C2. `autopilot_status` crossfade block: say whether the last change was a crossfade, blend or cut, and how long it really ran.

## Tests
- Stack 8-px bar: every cell the block passes lit ≥ 2 frames at 32 fps and 40 fps, speed 1.0 and 1.25.
- Stack MID → HIGH → LOW → MID with carry: pile count never jumps (other than +1 landing, −1 moving block, or clear to 0).
- Same-FX blend on a mood change is capped at `crossfade_cap_s`.
- Old scene with `drop_beats` / `drop_s` loads and looks the same speed for a full fill.

## Acceptance (on the rig)
- Stack at MID and HIGH over the wireless nodes: blocks visibly fall, no flicker.
- Footswitch LOW / MID / HIGH while Stack plays: no broken piles.

## Also seen live on 03/12 (check, maybe not v20)
- `preview_look` for 60 s was replaced by the Autopilot within about 30 s.
- Tempo source tap with no BPM, so beat FX ran at the 120 BPM default.

## Open
- A1 default `fall`: match today's full-fill time, or faster?
- B2 cut on the beat vs a short (≤ 0.5 s) fade?
