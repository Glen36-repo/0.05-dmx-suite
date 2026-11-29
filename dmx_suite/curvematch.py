"""Match wizard (v10 item 6): fit a fixture type's light curve so the simulator looks like the real light.

Rig page -> fixture type -> Match. One fixture of the type goes to white (or a chosen colour) at 10 / 25 / 50 /
75 %, everything else off. At each step the person moves a slider until the on-screen swatch matches the real
light, then Next. Save fits the type's `light_curve` (custom points) from those matches and keeps the previous
curve as `light_curve_backup` (Undo swaps them back).

- The light goes through the rule layer as a preview (MASTER on is needed under the 0.05 profile, rule 1; nothing
  else glows, rule 4; haze untouched, rule 5); closing puts back what was playing.
- What's measured is light against the DMX actually sent: the step level through the type's output curve, so
  the fit is right whatever the output curve is.
- Refused under gig lock and while a show or the Autopilot runs (it lights one fixture on its own).
"""

from __future__ import annotations

from typing import Any

STEPS = (0.10, 0.25, 0.50, 0.75)
POINTS = 11  # the fitted custom curve: 0, 10, ... 100 % DMX
PREVIEW_S = 300.0  # the engine preview is renewed on every action, so an idle wizard ends itself


def fit_points(pairs: list[tuple[float, float]], n: int = POINTS) -> list[float]:
    """Custom light-curve points (%) at n evenly spaced DMX levels through the measured (dmx, light) pairs, plus
    (0, 0) and (1, 1); straight lines between, never falling."""
    pts = sorted({(0.0, 0.0), (1.0, 1.0), *((max(0.0, min(1.0, d)), max(0.0, min(1.0, v))) for d, v in pairs)})
    # never falling: a match below an earlier one is lifted to it (an eye can't see a dimmer step brighter)
    fixed, top = [], 0.0
    for d, v in pts:
        top = max(top, v)
        fixed.append((d, top))
    out = []
    for i in range(n):
        x = i / (n - 1)
        for (d0, v0), (d1, v1) in zip(fixed, fixed[1:]):
            if d0 <= x <= d1:
                out.append(v0 + (v1 - v0) * ((x - d0) / (d1 - d0) if d1 > d0 else 1.0))
                break
    out[-1] = max(out[-1], 1e-3)
    return [round(v * 100, 2) for v in out]


class Matcher:
    def __init__(self, app: Any) -> None:
        self.app = app
        self.type: str | None = None
        self.fixture: str | None = None
        self.colour: dict[str, float] = {"red": 1.0, "green": 1.0, "blue": 1.0, "white": 1.0}
        self.step = 0
        self.values: dict[int, float] = {}  # step index -> light 0-1 the person matched
        self.skipped: set[int] = set()  # v12 7.2: steps left out of the fit (e.g. too dim to see)

    # ------------------------------------------------------------------ guards

    def _guard(self) -> None:
        a = self.app
        if a.gig_lock:
            raise ValueError("the match wizard is off under gig lock")
        if getattr(a.autopilot.st, "on", False) or a.ctl.now().mode == "show":
            raise ValueError("stop the show and the Autopilot first: the match wizard lights one fixture on its own")

    def _blocked(self) -> str | None:
        try:
            self._guard()
        except ValueError as e:
            return str(e)
        return None

    # ------------------------------------------------------------------ state

    def dmx(self, i: int) -> float:
        """The DMX level (0-1) sent at step i: the step through the type's output curve."""
        from .intensity import apply

        assert self.fixture is not None
        return apply(self.app.engine.rig.output_curve(self.fixture), STEPS[i])

    def status(self) -> dict[str, Any]:
        from .intensity import apply, to_yaml

        out: dict[str, Any] = {"active": self.type is not None, "blocked": self._blocked(),
                               "steps": [round(s * 100) for s in STEPS]}
        if self.type is None:
            return out
        t = self.app.engine.rig.patch.types[self.type]
        cur = t.light_curve
        out.update({
            "type": self.type, "name": t.name, "fixture": self.fixture, "step": self.step,
            "colour": self.colour,
            "dmx": [round(self.dmx(i), 4) for i in range(len(STEPS))],
            "guess": [round(apply(cur, self.dmx(i)), 4) for i in range(len(STEPS))],  # the slider's start
            "values": {str(k): round(v, 4) for k, v in self.values.items()},
            "skipped": sorted(self.skipped),
            "light_curve": to_yaml(cur), "backup": to_yaml(t.light_curve_backup) if t.light_curve_backup is not None else None,
        })
        return out

    # ------------------------------------------------------------------ actions

    def start(self, type_key: str, colour: dict[str, float] | None = None) -> dict[str, Any]:
        self._guard()
        rig = self.app.engine.rig
        if type_key not in rig.patch.types:
            raise ValueError(f"no fixture type {type_key!r}")
        fids = [f.id for f in rig.fixtures if f.type.key == type_key and f.id not in rig.exempt]
        fids = fids or [f.id for f in rig.fixtures if f.type.key == type_key]
        if not fids:
            raise ValueError(f"no {type_key} fixture in this rig to match")
        if rig.patch.types[type_key].kind.value == "haze":
            raise ValueError("haze is only run from the Haze controls (rule 5)")
        self.type, self.fixture, self.step, self.values, self.skipped = type_key, fids[0], 0, {}, set()
        if colour:
            self.colour = {k: max(0.0, min(1.0, float(v))) for k, v in colour.items()}
        self._light()
        return self.status()

    def set(self, step: int, value: float) -> dict[str, Any]:
        """The person's match for a step: the swatch's light, 0-1."""
        self._need()
        if not 0 <= step < len(STEPS):
            raise ValueError(f"step is 0-{len(STEPS) - 1}")
        v = float(value)
        if not 0 <= v <= 1:
            raise ValueError("value is the matched light, 0-1")
        self.values[step] = v
        self.skipped.discard(step)
        return self.status()

    def skip(self, step: int) -> dict[str, Any]:
        """v12 7.2: leave a step out of the fit (a light that can't be judged at that level) and move on;
        the fit uses the other steps."""
        self._need()
        if not 0 <= step < len(STEPS):
            raise ValueError(f"step is 0-{len(STEPS) - 1}")
        self.values.pop(step, None)
        self.skipped.add(step)
        return self.go(step + 1) if step < len(STEPS) - 1 else self.status()

    def go(self, step: int) -> dict[str, Any]:
        """Move to a step (Next / Back): the fixture goes to that level."""
        self._need()
        self._guard()
        self.step = max(0, min(len(STEPS) - 1, int(step)))
        self._light()
        return self.status()

    def save(self) -> dict[str, Any]:
        """Fit the light curve from the matched steps and save it to the type (previous curve kept as the backup)."""
        from .intensity import to_yaml

        self._need()
        self._guard()
        if not self.values:
            raise ValueError("match at least one step first (every step was skipped)" if self.skipped
                             else "match at least one step first")
        assert self.type is not None
        pts = fit_points([(self.dmx(i), v) for i, v in self.values.items()])
        t = self.app.engine.rig.patch.types[self.type]
        bid = self._write({"light_curve": pts, "light_curve_backup": to_yaml(t.light_curve)}, f"match: {self.type} light curve")
        self.close()
        return {**self.status(), "saved": pts, "backup": bid}

    def undo(self, type_key: str) -> dict[str, Any]:
        """Swap the type's light curve and its backup (the curve before the last match)."""
        from .intensity import to_yaml

        if self.app.gig_lock:
            raise ValueError("the match wizard is off under gig lock")
        t = self.app.engine.rig.patch.types.get(type_key)
        if t is None:
            raise ValueError(f"no fixture type {type_key!r}")
        if t.light_curve_backup is None:
            raise ValueError(f"{t.name} has no earlier light curve")
        bid = self._write({"light_curve": to_yaml(t.light_curve_backup), "light_curve_backup": to_yaml(t.light_curve)},
                          f"match: {type_key} light curve undone", key=type_key)
        return {"light_curve": to_yaml(t.light_curve_backup), "backup": bid}

    def close(self) -> None:
        if self.type is not None:
            self.type = self.fixture = None
            self.values = {}
            self.skipped = set()
            try:
                self.app.engine.end_preview()
            except Exception:  # noqa: BLE001 - closing must never fail
                pass

    def action(self, b: dict[str, Any]) -> dict[str, Any]:
        a = str(b.get("action", "status"))
        if a == "status":
            return self.status()
        if a == "start":
            return self.start(str(b.get("type", "")), b.get("colour"))
        if a == "skip" or (a == "set" and b.get("skip")):
            return self.skip(int(b.get("step", self.step)))
        if a == "set":
            out = self.set(int(b.get("step", self.step)), float(b["value"]))
            if b.get("next"):
                out = self.go(self.step + 1)
            return out
        if a == "go":
            return self.go(int(b["step"]))
        if a in ("next", "back"):  # v12: relative to where the wizard is, so a double click can't repeat a step
            self._need()
            return self.go(self.step + (1 if a == "next" else -1))
        if a == "save":
            return self.save()
        if a == "undo":
            return self.undo(str(b.get("type", "")))
        if a == "close":
            self.close()
            return self.status()
        raise ValueError(f"unknown match action {a!r}")

    # ------------------------------------------------------------------ helpers

    def _need(self) -> None:
        if self.type is None:
            raise ValueError("start the match wizard on a fixture type first")

    def _light(self) -> None:
        """The fixture at this step's level (white or the chosen colour), everything else off: a preview through
        the rule layer, so closing puts back what was playing. The output curve turns the step's level into the
        DMX sent, self.dmx(step), which is what the match is measured against."""
        from .look import FixtureLook, Look

        assert self.fixture is not None
        lvl = STEPS[self.step]
        on = FixtureLook(colour={k: v * lvl for k, v in self.colour.items()}, intensity=1.0)
        look = Look(fixtures={self.fixture: on}, solo=True)  # solo: the kick light dark too
        self.app.engine.preview(lambda now, lk=look: lk, PREVIEW_S)

    def _write(self, changes: dict[str, Any], note: str, key: str | None = None) -> str:
        key = key or self.type
        assert key is not None
        data = self.app.store.read("fixtures", "fixtures")
        data["types"][key] = {**data["types"][key], **changes}
        bid = self.app.store.put("fixtures", "fixtures", data, note)
        self.app.reload()
        return bid
