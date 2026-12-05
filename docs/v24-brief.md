# v24: Moving-Head Setup & Aiming Usability Pass

Repo: Glen36-repo/0.05-dmx-suite. **Builds on v23** (U'Kings become moving heads in v23 A2 and join Head setup; v23 B2 adds `disposeTree` and touches the same `view3d/` files).

## Scope & Constraints
- **Frontend only**, with one exception: the 3D deep link in B2.2 may need `dmx_suite/desktop.py` to pass a query string through `open_3d`. No engine or rule-layer changes; all writes continue through the existing `/api/calibration`, `/api/view3d/place`, `/api/store/point` and `/api/aim` endpoints.
- Keep the plain ES-module architecture (no build step, no new dependencies).
- All user-facing strings go in `dmx_suite/web/static/i18n/en.json` (no hardcoded English in JS/HTML). Remove keys that become unused.
- Branch: `v24-head-setup-ux` on top of the merged v23 (or on `v23-b-frontend-hardening` if v23 isn't merged yet). One commit per batch.
- Gate after every batch: `ruff check dmx_suite tests installer`, `mypy dmx_suite` (if `desktop.py` changes) and `pytest -q` (including `tests/test_v13_js_syntax.py` and the Node tests under `tests/js/`).
- One `CHANGELOG.md` entry per batch under **v24 — Moving-head setup usability**.

---

## Batch 1: Streamline 3D "Set up head" (`headsetup.js`, `match.js`, `en.json`, `view3d.css`)

### 1. Combine Steps 1 & 2 into a single "1. Place" step and move Stands to it
- In `dmx_suite/web/static/js/view3d/headsetup.js`:
  - Change `STEPS` from `["loc", "height", "mount", "point", "check"]` to `["place", "mount", "point", "check"]`.
  - Merge `stepLoc()` and `stepHeight()` into `stepPlace()`:
    - At the top (when `Object.keys(H.stands).length > 0`), render the **From a stand...** picker + Apply / Rename / Delete controls (moved from `stepMount()`). Applying a stand still fills X / Y / Z / mount and jumps straight to `"point"`.
    - Below that, the `X`, `Y` and `Height (Z)` number inputs (`#v3d-hs-x`, `#v3d-hs-y`, `#v3d-hs-z`) and the **Pick on floor** button (`#v3d-hs-pick`).
  - Update for the 4-step list:
    - `open(id)`: `"loc"` → `"place"`.
    - Step tabs: `j >= 3` → `j >= 2` (Point / Check disabled until the mount is set).
    - Next button: `i < 3` → `i < 2` (Next on Place and Mount, as before on Location / Height / Mount), and `i === 2 && !mount_set` → `i === 1 && !mount_set`.
    - `done(s)` and `stepCheck`'s "Check location" fix button go to `"place"`.
  - `en.json`: add `hs.step_place` and `hs.place_help`; remove `hs.step_loc` / `hs.step_height` (and their help keys) once unused.

### 2. Keyboard Enter to Set axis while jogging
- `dmx_suite/web/static/js/view3d/match.js`: `jogPad(S, send, { onEnter } = {})`. In the existing pad `keydown` handler, when `ev.key === "Enter"` call `ev.preventDefault(); onEnter?.();`. Beam match callers pass nothing and behave as before.
- `dmx_suite/web/static/js/view3d/headsetup.js`: pass `{ onEnter: () => !blocked() && H.axis && touch() }` to `jogPad(...)` in `stepPoint()`. Add "Enter = Set" to the point-step hint in `en.json`.

### 3. Target ring at front centre during the Check step
- `checkFront()` aims at `FRONT_CENTRE = (0, 0, 0)` (`axisset.py`); the 3D scene is z-up. While `H.step === "check"` and `H.checked` is set, add a high-contrast target to `view.stageScene.scene`: `THREE.RingGeometry(0.18, 0.24, 32)` plus a small centre dot at `(0, 0, 0.012)`, colour `#ffb020`, `depthWrite: false` so it doesn't z-fight the floor.
- Remove it with v23's `disposeTree` when leaving the Check step, cancelling, saving or closing the panel.

### 4. Tests (Batch 1)
- Update `tests/test_ui_v22_axisset.py` / `tests/test_ui_v13_setup.py` / `tests/test_project.py` for the 4 steps (`loc` / `height` → `place`).
- Source checks: `jogPad` takes `onEnter`; the target ring is created in the Check step and disposed on leave / cancel / save / close.

---

## Batch 2: Unify 3D aiming & make 3D Head setup the main way in

### 1. Fold "Click room to aim" into the 3D Points & zones panel
- In `dmx_suite/web/static/js/view3d/pointszones.js`:
  - Add an **Aim** mode (`P.mode === "aim"`) beside Add point / Add zone. Disabled when no calibrated heads exist or under gig lock (same rule as the other modes).
  - **Head picker in the panel:** a row of tick boxes, one per calibrated head (U'Kings included after v23), plus All / None. **Default: none ticked**, so a click aims nothing until heads are chosen; the help line says so. If heads are selected in Setup when the panel opens, pre-tick those. Remember the ticks for the session.
  - Clicking the floor / wall / prop in Aim mode aims the ticked heads there via `/api/aim`. Shift-click saves the spot as a stage point (move the existing `prompt()` + `/api/store/point` code from `setup.js`).
- In `dmx_suite/web/static/js/view3d/setup.js`: remove the `#v3d-aim` toolbar button, `S.aim` and `aimAt()` (including its gig-lock handling at the toolbar), so the 3D toolbar has one **Points & zones** button for all aiming, stage points and room zones after calibration.

### 2. "Set up heads in 3D" on the 2D Heads page
- **Deep link:** `open3d(view, opts)` takes `{ setup: "heads", head }` and opens `/3d?setup=heads&head=<id>` (browser and phone paths). `view3d/main.js` reads `setup` / `head` from its existing `URLSearchParams`, enters Setup and opens the Head setup panel on that head (or the first moving head without a saved setup). Desktop app: `window.pywebview.api.open_3d` must accept and pass the query through (`dmx_suite/desktop.py`); if the 3D window is already open, bring it forward and send it to the panel instead of opening a second window.
- `dmx_suite/web/static/index.html`, `js/views/heads.js`, `js/views/calibrate.js`:
  - Replace the top-level **Calibrate heads** button (`#cal-open`) with a primary **Set up heads in 3D** button using the deep link.
  - Move `#cal-open` and `#calibrate` into a collapsed `<details class="section" data-remember="heads.other_cal">` titled **Other calibration methods**. It holds the v9 tape-mark wizard *and* the v14 two-mark beam match (`cal-beam-head`), both kept.
  - **Phones / tablets:** on `(pointer: coarse) and (max-width: 1100px)` keep `#cal-open` visible outside the fold until the 3D Head setup has been checked usable by touch (B2.3).
  - `en.json`: `heads.setup_3d`, `heads.other_cal_title`.

### 3. Touch check
- Run 3D Head setup on a phone and tablet viewport (Low quality, `phone=1`): stand picker, X / Y / Z inputs, Pick on floor, jog pad, Set, Check front, Save. List what doesn't work by touch in the PR; fix small things, raise the rest as issues. If it all works, drop the coarse-pointer exception in B2.2.

### 4. Tests (Batch 2)
- Update tests referencing `#v3d-aim` (`test_ui_v13_setup.py` and any others).
- Source / Node checks: Aim mode exists in `pointszones.js`; no heads ticked by default; `/api/aim` is called with only the ticked heads; `setup.js` no longer has `v3d-aim` / `aimAt`; `open3d` builds the `setup=heads` URL; `main.js` reads it.
- If `desktop.py` changes: a Python test that `open_3d` passes the query through.

---

## Verification
- `ruff`, `mypy` (if Python changed) and `pytest -q` green after each batch.
- On the rig: set up mh_a from the Heads page button in one go (stand → point → check → save), aim two ticked heads from Points & zones, confirm an unticked head doesn't move.
