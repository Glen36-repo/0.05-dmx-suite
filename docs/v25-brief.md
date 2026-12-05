# v25: New Move & Colour FX + Aim Performance

Repo: Glen36-repo/0.05-dmx-suite. **Start after v23 Part A is merged** (A1 changes `random_points` in `effects/ride.py`, `fxbanks.py` and `movemaster.py`; A5 fixes `palcycle.py`). Read `CLAUDE.md` first.

## Scope & Constraints
- No rule changes: `rules.py` untouched. Black = colour off, no dimmers in scenes, haze never touched, colour-only heads never move (rule 7, per type), head limits and room zones enforced at output (rule 8).
- Branch: `v25-new-fx` from `main`. One commit per batch.
- Gate after every batch: `ruff check dmx_suite tests installer`, `mypy dmx_suite`, `pytest -q` (including `rule_matrix` under both profiles).
- One `CHANGELOG.md` entry per batch under **v25 — New Move & Colour FX**; user-visible FX in `docs/manual/`.
- New bank items need `en.json` labels / help like the existing ones.
- The palette-cycling fixes originally in this batch moved to v23 A5.

---

## Batch 1: Aim performance (`dmx_suite/stagegeo.py`)

Measured on main: `aim()` for a head whose target is outside its limits takes ~2.3 ms per head per frame (`_nearest_reachable`: 49 × 49 grid + refine, each point calling `pose.matrix`).

1. Cache `HeadPose.matrix` (`functools.cached_property` works on the frozen dataclass, it has no `__slots__`), so `rotation(self.rot)` runs once per pose.
2. Remember the last `_nearest_reachable` result per pose: if the target direction `d` (rounded, e.g. 1e-4), the limits and the pose are the same as last call, return the cached `Aim`. Stage-point targets don't move frame to frame. Bounded cache (a few entries per head).
3. **Keep the grid at `n = 48`.** Pan has two solutions across 540°, so a much coarser grid can lock onto the wrong one. If the grid is reduced at all, use 24 and prove it with a test against n = 48 over a few hundred random targets / limits / poses (same pan / tilt within 0.5°, or an equal error).
4. Tests: cached and uncached results identical; a repeated clamped aim is under 0.1 ms after the first.

---

## Batch 2: New Move FX

Move FX are **patterns in `dmx_suite/effects/ride.py`** (`MOVE_PATTERNS`, the pattern branch in `render`) with bank entries via `_m(...)` in `dmx_suite/fxbanks.py`, and sizes in `movemaster.py` `FACTOR`. Each new pattern works in head space and, on calibrated heads, stage space (`stagemove.py`), follows the v22 Move master size (metres, per-FX override, `size_info` reports it) and `spread`.

1. **`searchlight` ("Searchlight"): lit glide and hold.**
   - Glides *lit* (no dark travel) from one random target to the next with smoothstep easing, holds still for `hold_ratio` (default 0.45) of each step, then glides on. Targets random within the Master size around `centre_point` (stage space) or within the size in pan / tilt (head space), deterministic per step seed.
   - Differs from `point_tour` (needs saved points, `dark_travel`) and `random_points` (dark moves): say so in its help text.
   - Bank: `busy 0.35`, `speed "slow"`, moods `("low", "mid")`, `period_s 10`, needs `{"heads": 1}`.
2. **`beat_step` ("Beat step"): snaps between fixed positions.**
   - Snaps between `steps` (default 4) positions in a diamond around the centre, one step every `beats` (default 2; seconds via `period_s` without a tempo), still between snaps. `spread` phase-offsets heads across the steps.
   - Differs from `beat_stabs` (role points: kit / singer / left / right): needs no saved points.
   - Bank: `busy 0.65`, `speed "fast"`, moods `("mid", "high")`, `beats 2`, needs `{"heads": 1}`.
3. **"Can-can": `tilt_sweep` with a new `alternate` option**, not a new pattern.
   - `tilt_sweep` today offsets heads by `spread * un.u` (their left-to-right place), so 4 heads can't go odd vs even. Add `Param("alternate", "bool", False, help="odd / even heads in opposition")`: when on, heads alternate half a cycle (sorted by stage X, so it reads left-to-right), with pan held at centre plus the existing fan.
   - Bank item `can_can` ("Can-can") = `_m("can_can", "Can-can", "tilt_sweep", 0.55, "mid", ("mid", "high"), 4, ..., needs={"heads": 2}, alternate=True)`.

**Tests:** all three give pan / tilt in [0, 1], follow the Move master size, never move a colour-only type, stay inside head limits / room zones, and pass `compose()` + `parse_scene()` on every shipped rig; Searchlight is still during the hold and lit during travel; Beat step changes position exactly once per step; Can-can odd / even heads are 180° apart.

---

## Batch 3: Colour FX

1. **No "Colour wipe".** It already exists as `dir_fill` ("Directional sweep": a colour sweeps across, holds, the next palette colour sweeps over it; directions include centre out and cycle). If a soft edge is wanted, add an `edge` / `soft` option to `dir_fill` instead (optional; ask Glen).
2. **"Paparazzi" is a bank item on `random_flash`**, no new effect. `random_flash` already has `background`, `rate_hz`, `count`, `tail_s` (min 0.05), `bit` (pixels per flash) and `mixed`.
   - `_c("paparazzi", "Paparazzi", {"effect": "random_flash", "colour": "$colour", "colours": "$palette", "background": "off", "rate_hz": 5.0, "count": 1, "tail_s": 0.05, "bit": 1, "mixed": True}, 0.45, "fast", MOODS, {"colour": 2})`.
   - Check Darkness / `ride.size` already thin `random_flash` out; if not, scale `rate_hz` with them in `_apply_ride`.
3. **`bar_mirror` ("Bar mirror"): new effect** (in `effects/v8colour.py` or `effects/barline.py`).
   - A pulse / chase from the centre of each pixel bar out to both tips (`bounce: True`: tips → centre and back), using `abs(px - (n - 1) / 2)` per fixture, so every bar is mirrored around its own centre.
   - Darkness narrows the lit width (black, not dimming); `ride.size` sets pulse width; `ride.fade` soft vs crisp edges; `$colour` / `$colour2` / `$palette` with palette cycling.
   - Targets `"pixel"`, so non-pixel lights hold the palette (like `bounce` / `comet` / `fill`).
   - Bank: `_c("bar_mirror", "Bar mirror", {"effect": "bar_mirror", "colour": "$colour", "colours": "$palette", "background": "$colour2", "period_s": 2.5}, 0.55, "mid", ("mid", "high"), {"pixels": 8}, "pixel")`.

**Tests:** Bar mirror pixel `i` equals pixel `n - 1 - i` on an 8-pixel bar; Darkness 1 (`lit == 0`) is full black for Paparazzi and Bar mirror; Paparazzi is sparse on a dark bed; all new items appear in `list_fx` / `compose()` and pass the full `rule_matrix`.
