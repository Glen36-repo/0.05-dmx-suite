"""Haze controls: off / manual / pulse (Auto), plus boost. Separate from scenes, shows, MASTER and the
grand master (rule 5). Safety: max continuous on-time, then a rest; boost cooldown; auto-off timer.

v12.1 (the Haze tab): Auto pulses are scheduled one gap at a time, so the countdown is exact and a preset change
takes effect at the next pulse (G12, 20/12/2026: the Vary and Follow mood scaling of the interval were removed).
Also: start delay, minimum gap between outputs, warm-up after the app starts, the
machine's minimum useful level, pause between songs / under MASTER off or BLACKOUT (linking, off by default),
Auto presets with Less / More, Pulse now, and on-time counters. Everything here only ever drives the haze
channel through the haze controller; scenes, shows, the autopilot and Flash FX never do (rule 5).
"""

from __future__ import annotations

import logging
import random
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import Enum
from typing import Any

from .rig import LONG_PULSE, STARTER_PRESETS, HazeConfig

log = logging.getLogger(__name__)

STEP_INTERVAL = 1.15  # Less / More: the interval x / / 1.15 (+/- 15 %)
STEP_LEVEL = 0.10  # and the level -/+ 10 points
TEST_S = 3.0  # the Test burst
ON_RESET_S = 5.0  # G4: the max on-time counts across off gaps shorter than this (60 s on / 0.2 s off is "always on")
DUTY_WINDOW_S = 600.0  # G4: the on-share alert looks back this far
HISTORY_S = 300.0  # G12: the Haze page timeline shows the last 5 min
DUTY_ALERT = 0.5  # and warns above this share


class HazeMode(str, Enum):
    OFF = "off"
    MANUAL = "manual"
    PULSE = "pulse"


@dataclass
class HazeStatus:
    enabled: bool
    mode: HazeMode
    output_on: bool
    level: float
    boosting: bool
    resting: bool  # forced off by the max on-time limit
    auto_off_in_s: float | None
    next_pulse_in_s: float | None
    boost_cooldown_s: float  # 0 = boost available
    testing: str | None = None  # v4: a one-cycle test running (manual / pulse / boost)
    preset: str | None = None  # v4: the haze preset last picked
    # v12.1
    pulse_left_s: float | None = None  # a pulse is firing: its on-time left
    rest_left_s: float | None = None  # resting after the max on-time
    boost_left_s: float | None = None  # a timed boost: its time left (None while held or not boosting)
    warm_left_s: float | None = None  # warming up after the app started
    modified: bool = False  # Less / More since the preset was picked (or saved)
    paused: str | None = None  # linking: "between" / "blackout" while it holds the output back
    on_time_s: float = 0.0  # this session
    since_output_s: float | None = None  # since the machine last had output
    duty_10min_pct: float = 0.0  # G4: % of the last 10 min the machine had output
    fan_level: float = 0.0  # G1: a 2-ch machine's fan level 0-1 (0 = its minimum)


class Haze:
    def __init__(self, cfg: HazeConfig, now: float) -> None:
        self.cfg = cfg
        self.mode = HazeMode.OFF
        self._mode_since = now
        self._born = now  # v12.1: warm-up counts from here (the app can't see the machine's power)
        self._boost_until: float | None = None  # inf while held
        self._boost_end = -1e9
        self._on_since: float | None = None
        self._rest_until = -1e9
        self._out = 0.0
        self.fan_out = 0.0  # G1: the fan level for a 2-ch machine (0-1; 0 = the machine's minimum)
        self._test: tuple[str, float, float, float] | None = None  # (mode, start, end, level)
        self.preset: str | None = None
        self.modified = False
        self._next_pulse = now  # v12.1: when the next Auto pulse starts
        self._pulse_start: float | None = None  # the pulse firing now (or the last one)
        self._last_off: float | None = None  # when the output last went to 0
        self._last_tick: float | None = None
        self.on_time_s = 0.0
        self._last_on: float | None = None  # G4: the last tick with output (the max on-time resets ON_RESET_S after it)
        self._runs: deque[list[float]] = deque(maxlen=2000)  # G4: [start, end] of each output run (end = now while on)
        self._fan_runs: deque[list[float]] = deque(maxlen=2000)  # G12: [start, end] of the fan above its idle level
        self.source = "app"  # G4: who made the change being made (ui / midi / claude / app), for the log
        self._rng = random.Random(0x4A2E)  # seeded: a session replays the same intervals
        # v12.1 linking: the app hands in {mood, between, blackout} (None = no linking information)
        self.context: Callable[[], dict[str, Any]] | None = None
        self.set_mode(HazeMode(cfg.default_mode) if cfg.enabled else HazeMode.OFF, now)

    def reconfigure(self, cfg: HazeConfig, now: float) -> None:
        """New settings (Haze tab, a reload) without losing the mode the band picked."""
        self.cfg = cfg
        self.modified = False
        p = next((x for x in self.presets if x["name"] == self.preset and "pulse_every_s" in x), None)
        if p is not None:  # v12.1: the Auto preset in use stays in use over a settings save / reload
            keys = ("pulse_level", "pulse_on_s", "pulse_every_s", "boost_level", "boost_s")
            self.cfg = replace(cfg, **{k: p[k] for k in keys if k in p})
        if not cfg.enabled:
            self.stop(now)
        self._log("settings")

    # ------------------------------------------------------------------ G4: change log, duty

    def describe(self) -> str:
        c = self.cfg
        return (f"mode {self.mode.value}, level {c.level * 100:.0f} %, Auto pulse {self.pulse_level * 100:.0f} % "
                f"{c.pulse_on_s:g} s every {c.pulse_every_s:g} s" + (f", preset {self.preset}" if self.preset else "")
                + (" (modified)" if self.modified else ""))

    def _log(self, what: str) -> None:
        """G4: every haze change goes to the app log with who made it, so a wrong setting can be traced."""
        log.info("haze %s (%s): %s", what, self.source, self.describe())

    def duty(self, now: float, window_s: float = DUTY_WINDOW_S) -> float:
        """G4: the share (0-1) of the last `window_s` the machine had output."""
        lo = now - window_s
        on = sum(max(0.0, min(e, now) - max(s, lo)) for s, e in self._runs if e > lo)
        return min(1.0, on / window_s) if window_s > 0 else 0.0

    # ------------------------------------------------------------------ presets (v4; v12.1 Auto presets)

    @property
    def presets(self) -> list[dict[str, Any]]:
        """The rig's presets, or the starters (Light / Medium / Heavy and room ones) when it has none."""
        return self.cfg.presets or [dict(p) for p in STARTER_PRESETS]

    def apply_preset(self, name: str, now: float) -> None:
        """A named preset. v4 (mode + level): its level and mode. v12.1 Auto preset: its pulse level, on-time,
        interval, variation (and boost); switching while Auto runs keeps Auto on, the next pulse uses it and the
        countdown starts again from now."""
        p = next((x for x in self.presets if x["name"] == name), None)
        if p is None:
            raise ValueError(f"no haze preset {name!r}; have {', '.join(x['name'] for x in self.presets) or 'none'}")
        if "pulse_every_s" in p:
            if p.get("pulse_on_s", 5) >= LONG_PULSE * p["pulse_every_s"] and not self.cfg.long_pulse_ok:
                raise ValueError(f"haze preset {name}: on {p.get('pulse_on_s', 5):g} s every {p['pulse_every_s']:g} s is "
                                 "on for half the time or more; confirm long pulses on the Haze tab first")
            keys = ("pulse_level", "pulse_on_s", "pulse_every_s", "boost_level", "boost_s")
            self.cfg = replace(self.cfg, **{k: p[k] for k in keys if k in p})
            self.preset, self.modified = name, False
            if self.mode == HazeMode.PULSE:
                if not self._pulsing(now):
                    self._next_pulse = now + self._interval()
            else:
                self.set_mode(p.get("mode", "pulse"), now)
            self._log(f"preset {name}")
            return
        self.cfg = replace(self.cfg, level=p["level"]) if p["mode"] != "pulse" else replace(self.cfg, pulse_level=p["level"])
        self.preset, self.modified = name, False
        self.set_mode(p["mode"], now)
        self._log(f"preset {name}")

    def step_preset(self, d: int, now: float) -> str:
        """Next / previous preset (MIDI haze_preset_next / prev), wrapping round."""
        names = [p["name"] for p in self.presets]
        if not names:
            raise ValueError("no haze presets")
        i = names.index(self.preset) + d if self.preset in names else (0 if d > 0 else -1)
        name = names[i % len(names)]
        self.apply_preset(name, now)
        return name

    def nudge(self, d: int, now: float) -> None:
        """Less (-1) / More (+1) haze right now: the interval -/+ 15 % and the level +/- 10 points, clamped to the
        machine-protection limits. Marks the setup modified until it's saved or a preset is picked."""
        c = self.cfg
        lo = max(self.cfg.min_useful, 0.01)
        every = c.pulse_every_s / STEP_INTERVAL if d > 0 else c.pulse_every_s * STEP_INTERVAL
        every = max(every, c.pulse_on_s + max(c.min_gap_s, 0.2))
        if not c.long_pulse_ok:  # G4: never on for half the interval or more (60 s every 60.2 s at the 18/12 gig)
            every = max(every, c.pulse_on_s / LONG_PULSE + 0.01)
        self.cfg = replace(c, pulse_every_s=round(every, 2),
                           pulse_level=round(min(1.0, max(lo, self.pulse_level + d * STEP_LEVEL)), 3),
                           level=round(min(1.0, max(lo, c.level + d * STEP_LEVEL)), 3))
        self.modified = True
        if self.mode == HazeMode.PULSE and not self._pulsing(now):
            self._next_pulse = min(self._next_pulse, now + self._interval())
        self._log("more" if d > 0 else "less")

    def set_level(self, level: float, target: str = "manual") -> None:
        """The Haze tab's live level fader, not saved. G12: target "mode" = the level of the mode in use (Auto: the
        pulse level, marking a preset modified; else the manual level)."""
        v = min(1.0, max(0.0, level))
        if target == "mode" and self.mode == HazeMode.PULSE:
            self.cfg = replace(self.cfg, pulse_level=v)
            self.modified = self.modified or self.preset is not None
        else:
            self.cfg = replace(self.cfg, level=v)

    def set_fan_level(self, level: float) -> None:
        """G12: the FAN fader (2-ch machines): the fan's level, live and not saved; never under the machine's
        minimum."""
        f = self.cfg.fan
        self.cfg = replace(self.cfg, fan=replace(f, level=min(1.0, max(f.min, level))))

    def test(self, mode: str, now: float) -> float:
        """Run one cycle of a mode now (manual: 3 s; pulse: one pulse; boost: its time or 3 s; machine: the Test
        burst at the test level), on top of whatever is set; max-on and rest still apply. Returns how long it runs."""
        c = self.cfg
        if not c.enabled:
            raise ValueError("haze is disabled in this rig")
        if mode == "manual":
            span, level = min(TEST_S, c.max_on_s), c.level
        elif mode == "pulse":
            span, level = c.pulse_on_s, self.pulse_level
        elif mode == "boost":
            span, level = (c.boost_s or TEST_S), c.boost_level
        elif mode == "machine":
            span, level = min(TEST_S, c.max_on_s), (c.level if c.test_level is None else c.test_level)
        else:
            raise ValueError("test manual, pulse, boost or machine")
        self._test = (mode, now, now + span, level)
        return span

    def pulse_now(self, now: float) -> None:
        """Pulse now (Haze tab, a performance control): one pulse at the pulse level, outside the schedule."""
        if not self.cfg.enabled:
            raise ValueError("haze is disabled in this rig")
        self._test = ("pulse_now", now, now + self.cfg.pulse_on_s, self.pulse_level)

    @property
    def pulse_level(self) -> float:
        return self.cfg.level if self.cfg.pulse_level is None else self.cfg.pulse_level

    # ------------------------------------------------------------------ controls

    def set_mode(self, mode: HazeMode | str, now: float) -> None:
        mode = HazeMode(mode)
        if not self.cfg.enabled:
            mode = HazeMode.OFF
        if mode == HazeMode.PULSE and self.mode != HazeMode.PULSE:
            self._next_pulse = now + self.cfg.start_delay_s  # v12.1: first pulse after the start delay
            self._pulse_start = None
        changed = mode != self.mode
        self.mode = mode
        self._mode_since = now
        if changed:
            self._log("mode")

    def toggle(self, now: float) -> HazeMode:
        """The HAZE button's tap (v12.1): off <-> the default mode (the rig's default if it's manual or Auto, else Auto)."""
        if self.mode != HazeMode.OFF:
            self.stop(now)
        else:
            d = self.cfg.default_mode
            self.set_mode(d if d in ("manual", "pulse") else "pulse", now)
        return self.mode

    def toggle_manual(self, now: float) -> None:
        self.set_mode(HazeMode.OFF if self.mode == HazeMode.MANUAL else HazeMode.MANUAL, now)

    def boost_press(self, now: float) -> bool:
        """Footswitch down. Returns False if refused (disabled or cooling down)."""
        if not self.cfg.enabled or self._boost_until is not None:
            return False
        if now - self._boost_end < self.cfg.boost_cooldown_s:
            return False
        self._boost_until = now + self.cfg.boost_s if self.cfg.boost_s > 0 else float("inf")
        return True

    def boost_release(self, now: float) -> None:
        """Footswitch up. Ends a held boost; a timed boost runs its time."""
        if self._boost_until == float("inf"):
            self._end_boost(now)

    def _end_boost(self, now: float) -> None:
        self._boost_until = None
        self._boost_end = now

    def stop(self, now: float) -> None:
        """Everything off now."""
        self.set_mode(HazeMode.OFF, now)
        if self._boost_until is not None:
            self._end_boost(now)

    # ------------------------------------------------------------------ Auto pulse schedule (v12.1)

    def _ctx(self) -> dict[str, Any]:
        if self.context is None:
            return {}
        try:
            return self.context() or {}
        except Exception:  # noqa: BLE001 - linking is a nicety; haze must never stop because of it
            return {}

    def _interval(self) -> float:
        """The next gap: the interval (G12: no Vary / Follow mood any more)."""
        c = self.cfg
        every = c.pulse_every_s
        if not c.long_pulse_ok:  # G4: a drawn interval never puts the machine on for half the time or more
            every = max(every, c.pulse_on_s / LONG_PULSE)
        return max(every, c.pulse_on_s + 0.2)

    def _pulsing(self, now: float) -> bool:
        return self._pulse_start is not None and self._pulse_start <= now < self._pulse_start + self.cfg.pulse_on_s

    def _pulse_want(self, now: float) -> float:
        c = self.cfg
        if self._pulsing(now):
            return self.pulse_level
        if now >= self._next_pulse:
            if now - self._next_pulse > 100 * c.pulse_every_s:  # a long jump (tests, a stalled clock): catch up
                self._next_pulse = now
            while now >= self._next_pulse:
                start = self._next_pulse
                if self._last_off is not None and c.min_gap_s and start < self._last_off + c.min_gap_s:
                    start = self._last_off + c.min_gap_s  # v12.1: keep the minimum gap after the last output
                    if now < start:
                        self._next_pulse = start
                        return 0.0
                self._next_pulse = start + self._interval()
                if now < start + c.pulse_on_s:
                    self._pulse_start = start
                    return self.pulse_level
        return 0.0

    # ------------------------------------------------------------------ output

    def tick(self, now: float) -> float:
        """Output level 0..1 for the haze channel."""
        c = self.cfg
        dt = 0.0 if self._last_tick is None else max(0.0, min(1.0, now - self._last_tick))
        self._last_tick = now
        if not c.enabled:
            self._out = 0.0
            self._on_since = None
            self.fan_out = c.fan.idle or 0.0
            return 0.0
        if self._boost_until is not None and now >= self._boost_until:
            self._end_boost(now)
        if c.auto_off_s and self.mode != HazeMode.OFF and now - self._mode_since >= c.auto_off_s:
            self.set_mode(HazeMode.OFF, now)

        ctx = self._ctx()
        paused = ((c.pause_between and ctx.get("between")) or (c.pause_blackout and ctx.get("blackout"))
                  or (c.pause_standby and ctx.get("standby")))  # v27
        want = 0.0
        if self._boost_until is not None:
            want = c.boost_level
        elif self.mode == HazeMode.MANUAL and not paused:
            want = c.level
        elif self.mode == HazeMode.PULSE:
            pulse = self._pulse_want(now)  # the schedule keeps running while paused, it just doesn't fire
            want = 0.0 if paused else pulse
        if self._test is not None:
            if now >= self._test[2]:
                self._test = None
            else:
                want = max(want, self._test[3])

        if now < self._born + c.warm_up_s:  # v12.1: not warm yet
            want = 0.0
        # safety: max continuous on-time, then a forced rest
        if now < self._rest_until:
            want = 0.0
        if want > 0:
            if self._last_on is not None and now - self._last_on >= ON_RESET_S:
                self._on_since = None  # G4: back on after a real break (>= ON_RESET_S off): a new continuous run
            self._last_on = now
            if self._on_since is None:
                self._on_since = now
            if now - self._on_since >= c.max_on_s:
                self._rest_until = now + c.rest_s
                if self._boost_until is not None:
                    self._end_boost(now)
                want = 0.0
        if want > 0 and c.min_useful:
            want = max(want, c.min_useful)  # v12.1: below this the machine makes nothing
        if want == 0:
            if self._out > 0:
                self._last_off = now
            if self._last_on is None or now - self._last_on >= ON_RESET_S:
                self._on_since = None  # G4: only a real break resets the max on-time (not a 0.2 s gap)
        else:
            self.on_time_s += dt if self._out > 0 else 0.0
            if self._out > 0 and self._runs:
                self._runs[-1][1] = now
            else:
                self._runs.append([now, now])
        self._out = want
        before = self.fan_out
        self.fan_out = self._fan(now, want, bool(paused))
        idle = self.cfg.fan.idle or 0.0
        if self.fan_out > idle + 1e-6:  # G12: the timeline's fan band (above idle)
            if before > idle + 1e-6 and self._fan_runs:
                self._fan_runs[-1][1] = now
            else:
                self._fan_runs.append([now, now])
        return want

    def history(self, now: float, back_s: float = HISTORY_S) -> dict[str, Any]:
        """G12 (the Haze page timeline): output runs (pulses) and fan-above-idle runs in the last `back_s`, as
        [seconds ago at the start, seconds ago at the end] (0 = still on), and the next pulse in seconds."""
        def runs(src: deque[list[float]]) -> list[list[float]]:
            return [[round(now - max(s, now - back_s), 1), round(max(0.0, now - e), 1)] for s, e in src if e > now - back_s]

        st = self.status(now)
        return {"window_s": back_s, "pulses": runs(self._runs), "fan": runs(self._fan_runs),
                "next_pulse_s": st.next_pulse_in_s, "pulse_on_s": self.cfg.pulse_on_s}

    def _fan(self, now: float, out: float, paused: bool) -> float:
        """G1: the fan level for this frame. With output: Fixed = its level, Follow = the output (never under its
        min), Pulse = its level. Without: Pulse / Follow run on for `run_on_s` after the output stops; Fixed keeps its
        level while the haze is in use (on, not resting, paused or warming up); else the idle level (default the
        machine's minimum - never forced off)."""
        f = self.cfg.fan
        idle = f.idle or 0.0
        on_level = max(f.min, out) if f.mode == "follow" else f.level
        if out > 0:
            return on_level
        if self._last_off is not None and now - self._last_off < f.run_on_s:
            return f.min if f.mode == "follow" else f.level
        in_use = (self.mode != HazeMode.OFF and not paused and now >= self._rest_until
                  and now >= self._born + self.cfg.warm_up_s)
        if f.mode == "fixed" and in_use:
            return f.level
        return idle

    def status(self, now: float) -> HazeStatus:
        c = self.cfg
        auto = None
        if c.auto_off_s and self.mode != HazeMode.OFF:
            auto = max(0.0, c.auto_off_s - (now - self._mode_since))
        nxt = left = None
        if self.mode == HazeMode.PULSE:
            if self._pulsing(now):
                nxt = 0.0
                left = round(self._pulse_start + c.pulse_on_s - now, 2) if self._pulse_start is not None else None
            else:
                nxt = max(0.0, self._next_pulse - now)
        cool = 0.0
        if self._boost_until is None:
            cool = max(0.0, c.boost_cooldown_s - (now - self._boost_end))
        ctx = self._ctx()
        paused = ("between" if c.pause_between and ctx.get("between")
                  else "blackout" if c.pause_blackout and ctx.get("blackout")
                  else "standby" if c.pause_standby and ctx.get("standby") else None)  # v27
        return HazeStatus(
            enabled=c.enabled,
            mode=self.mode,
            output_on=self._out > 0,
            level=self._out,
            boosting=self._boost_until is not None,
            resting=now < self._rest_until,
            auto_off_in_s=auto,
            next_pulse_in_s=nxt,
            boost_cooldown_s=cool,
            testing=self._test[0] if self._test is not None and now < self._test[2] else None,
            preset=self.preset,
            pulse_left_s=left,
            rest_left_s=round(self._rest_until - now, 1) if now < self._rest_until else None,
            boost_left_s=(round(self._boost_until - now, 1) if self._boost_until not in (None, float("inf"))
                          and self._boost_until is not None else None),
            warm_left_s=round(self._born + c.warm_up_s - now, 1) if now < self._born + c.warm_up_s else None,
            modified=self.modified,
            paused=paused,
            on_time_s=round(self.on_time_s, 1),
            since_output_s=(0.0 if self._out > 0 else round(now - self._last_off, 1) if self._last_off is not None else None),
            duty_10min_pct=round(self.duty(now) * 100, 1),
            fan_level=self.fan_out,
        )
