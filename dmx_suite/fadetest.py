"""Fade test (v10 item 8): compare a fade on screen and on the real light.

Per fixture or per fixture type: a 0 -> 100 % -> 0 ramp over a set time (default 8 s, repeating), or steps at
10 / 25 / 50 / 75 / 100 % (each held for a fifth of the time). The chosen lights go white, everything else off.
It plays as a preview through the rule layer, so the output curve, minimum on, MASTER (rule 1), no glow (rule 4)
and haze (rule 5) apply as in the show; stopping puts back what was playing. The page shows the simulated swatch
beside each light and the curves in use with the current point moving along them.

Refused under gig lock and while a show or the Autopilot runs.
"""

from __future__ import annotations

from typing import Any

STEPS = (0.10, 0.25, 0.50, 0.75, 1.0)
MAX_S = 300.0
WHITE = {"red": 1.0, "green": 1.0, "blue": 1.0, "white": 1.0}


def level_at(mode: str, seconds: float, t: float) -> float:
    """The test level (0-1) t seconds after the start."""
    seconds = max(0.5, seconds)
    f = (t % seconds) / seconds
    if mode == "steps":
        return STEPS[min(len(STEPS) - 1, int(f * len(STEPS)))]
    return 1 - abs(2 * f - 1)  # 0 -> 1 -> 0


class FadeTest:
    def __init__(self, app: Any) -> None:
        self.app = app
        self.fixtures: list[str] = []
        self.mode = "ramp"
        self.seconds = 8.0
        self.started: float | None = None
        self.label = ""

    def _guard(self) -> None:
        a = self.app
        if a.gig_lock:
            raise ValueError("the fade test is off under gig lock")
        if getattr(a.autopilot.st, "on", False) or a.ctl.now().mode == "show":
            raise ValueError("stop the show and the Autopilot first: the fade test lights fixtures on their own")

    def level(self, now: float | None = None) -> float | None:
        if self.started is None:
            return None
        now = self.app.engine.clock() if now is None else now
        return level_at(self.mode, self.seconds, now - self.started)

    def status(self) -> dict[str, Any]:
        from .intensity import apply, to_yaml

        out: dict[str, Any] = {"running": self.started is not None, "mode": self.mode, "seconds": self.seconds,
                               "fixtures": self.fixtures, "label": self.label}
        try:
            self._guard()
            out["blocked"] = None
        except ValueError as e:
            out["blocked"] = str(e)
        lv = self.level()
        if lv is not None and self.fixtures:
            rig = self.app.engine.rig
            f0 = self.fixtures[0]
            oc, lc = rig.output_curve(f0), rig.patch.fixtures[f0].type.light_curve
            sent = apply(oc, lv)
            out.update({"level": round(lv, 4), "output": round(sent, 4), "light": round(apply(lc, sent), 4),
                        "output_curve": to_yaml(oc), "light_curve": to_yaml(lc)})
        return out

    def start(self, fixture: str | None = None, type_key: str | None = None, mode: str = "ramp",
              seconds: float = 8.0) -> dict[str, Any]:
        self._guard()
        rig = self.app.engine.rig
        if mode not in ("ramp", "steps"):
            raise ValueError("mode is ramp or steps")
        if not 1 <= float(seconds) <= 120:
            raise ValueError("seconds is 1-120")
        if fixture:
            if fixture not in rig.present:
                raise ValueError(f"{fixture} is not in this rig")
            fids, label = [fixture], fixture
        elif type_key:
            fids = [f.id for f in rig.fixtures if f.type.key == type_key]
            if not fids:
                raise ValueError(f"no {type_key} fixture in this rig")
            label = rig.patch.types[type_key].name
        else:
            raise ValueError("give a fixture or a fixture type")
        if any(rig.patch.fixtures[f].kind.value == "haze" for f in fids):
            raise ValueError("haze is only run from the Haze controls (rule 5)")
        self.fixtures, self.mode, self.seconds, self.label = fids, mode, float(seconds), label
        self.started = self.app.engine.clock()
        self.app.engine.preview(self._source, MAX_S)
        return self.status()

    def stop(self) -> dict[str, Any]:
        if self.started is not None:
            self.started = None
            try:
                self.app.engine.end_preview()
            except Exception:  # noqa: BLE001 - stopping must never fail
                pass
        return self.status()

    def _source(self, now: float) -> Any:
        from .look import FixtureLook, Look

        lv = self.level(now) or 0.0
        rig = self.app.engine.rig
        fx = {f: FixtureLook(colour={"red": 0.0}) for f in rig.exempt if f not in self.fixtures}  # kick light dark too
        for f in self.fixtures:
            fx[f] = FixtureLook(colour={k: v * lv for k, v in WHITE.items()}, intensity=1.0)
        return Look(fixtures=fx)

    def action(self, b: dict[str, Any]) -> dict[str, Any]:
        a = str(b.get("action", "status"))
        if a == "status":
            return self.status()
        if a == "start":
            return self.start(b.get("fixture") or None, b.get("type") or None, str(b.get("mode", "ramp")),
                              float(b.get("seconds", 8.0)))
        if a == "stop":
            return self.stop()
        raise ValueError(f"unknown fade test action {a!r}")
