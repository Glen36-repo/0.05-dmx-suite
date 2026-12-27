"""Show engine: owns control state, runs the 40 Hz output loop, sends immediately on drum hits.

The show must go on: an error while rendering (a bad value in a show file, a bug in an effect)
never stops output. The engine logs it, drops to the static look, and if even that can't render
keeps sending the last good frame. `fault` says what happened for the status bar.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from . import testpattern
from .busk import Override, apply_with_releases
from .fade import Crossfade
from .faders import Masters
from .fixtures import DMX_CHANNELS, Kind
from .haze import Haze, HazeMode, HazeStatus
from .look import Colour, FixtureLook, Look
from .output import NodeSerialDriver, OutputDriver
from .output.timer import high_res
from .rig import HazeConfig, Rig
from .rules import ControlState, Flash, RuleLayer
from .scenes import Scene, ScenePlayer
from .testpattern import TestPattern

log = logging.getLogger(__name__)

FRAME_HZ = 40
STALL_S = 2.0  # audit M1: the loop silent this long = stalled (the 0.05 node's own fallback time)
WHITE: Colour = {"red": 1.0, "green": 1.0, "blue": 1.0, "white": 1.0}


FLASH_MIN_LEVEL = 0.6  # v7: a soft drum hit still opens the light this far


def flash_level(velocity: int, min_level: float = FLASH_MIN_LEVEL) -> float:
    """v7 drum flash level: velocity 1 = the pad's min level, 127 = full, in a straight line between."""
    lo = max(0.0, min(1.0, float(min_level)))
    v = max(1, min(127, int(velocity)))
    return lo + (1 - lo) * (v - 1) / 126


# v27: what wins, top first - the one place the order is written down. BLACKOUT, MASTER off and DRUM are applied per
# light by the rule layer below; STANDBY replaces the playing look here (Engine.output); a held Look, between songs
# and the Autopilot are what's playing underneath (the Autopilot keeps that order: a held Look stops between-songs
# detection and look changes, a between-songs look stops look changes). App.priority() reports this list.
PRIORITY = ("blackout", "master_off", "standby", "drum", "held_look", "between", "autopilot")


def active_layers(*, blackout: bool = False, master_off: bool = False, standby: bool = False, drum: bool = False,
                  held_look: bool = False, between: bool = False, autopilot: bool = False) -> list[str]:
    """The control layers that are on, top first (PRIORITY order)."""
    on = {"blackout": blackout, "master_off": master_off, "standby": standby, "drum": drum, "held_look": held_look,
          "between": between, "autopilot": autopilot}
    return [k for k in PRIORITY if on[k]]


def top_layer(**layers: bool) -> str:
    """The layer in charge: the first one on in PRIORITY, or "show" (a scene, show or the static look by hand)."""
    return next(iter(active_layers(**layers)), "show")


@dataclass
class StandbyLayer:
    """v27: the STANDBY key's scene, played over whatever runs underneath until the key is turned off."""

    source: Callable[[float], Look]  # the slot's player (a scene as authored, or a generated look without Darkness)
    scene: Scene | None
    slot: int
    name: str
    since: float  # clock time it came on (a slot swap keeps it)
    shown: Callable[[float], Look]  # what's drawn: a crossfade into `source` while it fades in, then `source`
    label: str = ""  # what it plays: the scene's name, or the generated look in a few words


class Engine:
    def __init__(
        self,
        rig: Rig,
        drivers: list[OutputDriver],
        look: Look | None = None,
        clock: Callable[[], float] = time.perf_counter,  # high resolution on Windows too
    ) -> None:
        self.rig = rig
        self.drivers = drivers
        self.hint_drivers()
        self.clock = clock
        self.lock = threading.RLock()
        now = clock()
        self.master = rig.startup_master  # safe default on (re)start
        self.drum = False  # v11 DRUM mode (rule 2): off on every start
        self.standby: StandbyLayer | None = None  # v27: the STANDBY key's scene (over everything but MASTER / BLACKOUT)
        self._standby_out: Crossfade | None = None  # v27: STANDBY fading back to what plays underneath
        self.blackout = False
        self.look = look or Look()  # what's on the rig: the base look with positions and busking laid over
        self.base_look = self.look  # the static look playing when no scene or show is
        self.static_look = self.look  # what the engine falls back to after a fault
        self.source: Callable[[float], Look] | None = None  # scene player
        self.scene: Scene | None = None
        # setup/test page: find one fixture, raw channel tester
        self.find: str | None = None
        self.channel_test: dict[tuple[int, int], int] = {}  # (universe, 1-based channel) -> value
        self.test: TestPattern | None = None  # v5 test pattern, straight to the interface(s)
        self.test_log: list[dict[str, Any]] = []  # started / stopped, for the Monitor DMX pane
        # position picker: hold a head at a spot over whatever the show does (limits still apply)
        self.position_override: dict[str, tuple[float, float]] = {}
        self.held_at: dict[str, float] = {}  # H: when each hold was last aimed (auto-release after hold_release_s)
        self.hold_keep: Callable[[], bool] | None = None  # H: True while a calibration / head setup session holds heads
        self.hold_log: list[dict[str, Any]] = []  # H: the last releases (why), for the decision log / tests
        # preview: play something for a while, then put back what was running
        self._preview: tuple[float, Callable[[float], Look] | None, Scene | None, Look] | None = None
        self.flashes: dict[str, Flash] = {}
        self.overrides: list[Override] = []  # busking: laid over the show, under the rules
        self.masters = Masters(rig.grand_master, rig.sub_masters, rig.flash_level, rig.fade_s)
        self.haze = Haze(rig.haze, now)
        self.rules = RuleLayer(rig)
        self.frames: dict[int, bytearray] = {}
        self.frames_sent = 0
        self.driver_errors = 0
        self.fault: str | None = None  # last render error, for the status bar
        self.fault_at: float | None = None
        self.faults = 0
        self._logged: dict[str, float] = {}  # message -> when last logged (rate limit)
        self.on_frame: list[Callable[[dict[int, bytearray]], None]] = []
        self._last_tick = now
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._beat = time.monotonic()  # audit M1: when the loop last went round (real time, not the show clock)
        self._stalled = False
        self.stalls = 0
        self._watchdog: threading.Thread | None = None
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------------ live rig changes (R7)

    def swap_rig(self, rig: Rig, look: Look) -> None:
        """Run on a changed patch or rig from the next frame: new rule layer (heads keep where they
        are), static look, haze settings; MASTER, masters and what's playing stay. Anything aimed at
        a fixture that's gone (flash, find, held position) is dropped."""
        with self.lock:
            old = self.rig
            self.rig = rig
            held, kick = self.rules.position, self.rules.kick
            self.rules = RuleLayer(rig)
            self.rules.kick = kick  # v10: the kick light keeps the colour it holds
            for fid in self.rules.position:
                if fid in held and fid in old.present:
                    self.rules.position[fid] = held[fid]
            if rig.haze != old.haze:
                self.haze.reconfigure(rig.haze, self.clock())  # the mode the band picked carries on
            if self.source is None:  # the static look is what's playing
                self.base_look = look
            self.static_look = look
            if not rig.profile.drum_flash:  # v11: DRUM mode needs rule 2
                self.drum = False
            present = set(rig.present)
            lights = rig.drum_lights
            self.flashes = {f: v for f, v in self.flashes.items() if f in lights}
            self.position_override = {f: v for f, v in self.position_override.items() if f in present}
            self.held_at = {f: v for f, v in self.held_at.items() if f in self.position_override}
            if self.find not in present:
                self.find = None
            self.frames = {}
            for d in self.drivers:
                if isinstance(d, NodeSerialDriver):
                    d.link.health.expect(rig.nodes)
            self.hint_drivers()
        self._wake.set()

    def hint_drivers(self) -> None:
        """Tell drivers that can send short frames (`channels: patched`) the last patched channel per universe."""
        last: dict[int, int] = {}
        for fx in self.rig.fixtures:
            last[fx.universe] = max(last.get(fx.universe, 0), fx.address + fx.type.footprint - 1)
        for d in self.drivers:
            if hasattr(d, "patched_slots"):
                d.patched_slots = dict(last)

    # ------------------------------------------------------------------ output

    def _state(self, now: float) -> ControlState:
        gate, gate_all = 1.0, False
        start = getattr(self, "_gate_start", None)
        fade = self.rig.release_fade_s
        if start is not None and fade > 0 and now - start < fade:
            gate, gate_all = max(0.0, (now - start) / fade), self._gate_all
        return ControlState(self.master, self.blackout, self.flashes, self.haze.tick(now), now, gate, gate_all,
                            self.drum_live, fan_level=self.haze.fan_out)

    # ------------------------------------------------------------------ v27 control layers

    def layers(self, held_look: bool = False, between: bool = False, autopilot: bool = False) -> list[str]:
        """The control layers on now, top first (PRIORITY). The engine knows the top four; the app adds the rest."""
        prof = self.rig.profile
        return active_layers(blackout=self.blackout, master_off=prof.master_gate and not self.master,
                             standby=self.standby is not None, drum=prof.drum_flash and self.drum and self.master,
                             held_look=held_look, between=between, autopilot=autopilot)

    @property
    def drum_live(self) -> bool:
        """DRUM gating the drum lights this frame: DRUM on and nothing above it in PRIORITY but BLACKOUT / MASTER off,
        which the rule layer applies per light (the kick light keeps its MASTER exemption). STANDBY suspends it;
        `drum` keeps its state, so DRUM carries on as it was when STANDBY ends."""
        return self.drum and "standby" not in self.layers()

    def _under(self, now: float) -> Look:
        """What plays underneath STANDBY (and with it off): the source, or the static look."""
        return self.source(now) if self.source is not None else self.base_look

    def _visible(self) -> Callable[[float], Look]:
        """What's drawn right now, as a source a new crossfade can start from."""
        if self.standby is not None:
            return self.standby.shown
        if self._standby_out is not None:
            return self._standby_out
        return self._under

    def set_standby(self, source: Callable[[float], Look], scene: Scene | None, slot: int, name: str,
                    fade_s: float = 0.0, label: str = "") -> None:
        """v27: play the STANDBY scene over everything below it in PRIORITY, crossfading from what's drawn now over
        `fade_s` (a slot swap fades standby -> standby). What plays underneath carries on, out of sight."""
        with self.lock:
            now = self.clock()
            shown = Crossfade(self._visible(), source, now, fade_s) if fade_s > 0 else source
            since = self.standby.since if self.standby is not None else now
            self.standby = StandbyLayer(source, scene, slot, name, since, shown, label)
            self._standby_out = None
            self.flashes.clear()  # DRUM suspended: a flash that was running stops with it
        self._changed()

    def end_standby(self, fade_s: float = 0.0) -> bool:
        """v27: STANDBY off - crossfade back over `fade_s` to whatever plays underneath now (a look started at the
        same moment is what it fades to). False if it wasn't on."""
        with self.lock:
            if self.standby is None:
                return False
            if fade_s > 0:
                self._standby_out = Crossfade(self.standby.shown, self._under, self.clock(), fade_s)
            self.standby = None
        self._changed()
        return True

    def output(self) -> dict[int, bytearray]:
        """Render and send now. Called by the loop and directly by anything that must not wait."""
        with self.lock:
            now = self.clock()
            for fid in [f for f, fl in self.flashes.items() if fl.ends <= now]:
                del self.flashes[fid]
            if self._preview is not None and now >= self._preview[0]:
                _, self.source, self.scene, self.base_look = self._preview
                self._preview = None
            if isinstance(self.source, Crossfade) and self.source.done(now):
                self.source = self.source.new  # fade finished: drop the old look
            # start from the clean base every frame: overrides are laid over it, never baked in
            sb = self.standby
            if sb is not None:  # v27: STANDBY wins over everything below it in PRIORITY (the rule layer does the rest)
                if isinstance(sb.shown, Crossfade) and sb.shown.done(now):
                    sb.shown = sb.source
                look = sb.shown(now)
            elif self._standby_out is not None:
                if self._standby_out.done(now):
                    self._standby_out = None
                    look = self._under(now)
                else:
                    look = self._standby_out(now)
            else:
                look = self._under(now)
            if self.position_override:
                look = self._with_positions(look)
            if self.overrides and sb is None:  # Override holds sit below STANDBY: kept, laid over again after it
                look, self.overrides = apply_with_releases(look, self.overrides, now)
            self.look = look
            if self.find is not None:
                frames = self._render_find(now)
            else:
                frames = self.rules.render(self.look, self._state(now), self.masters)
            for (uni, ch), val in self.channel_test.items():
                if uni in frames:
                    frames[uni][ch - 1] = val
            self.frames = frames  # only a frame that rendered completely replaces the last good one
            self._send(frames, self._test_frame(now))
            return frames

    def _test_frame(self, now: float) -> tuple[int, int | None, bytearray] | None:
        tp = self.test
        if tp is None:
            return None
        if now >= tp.until():
            self._end_test("timed out")
            return None
        return tp.universe, tp.output, testpattern.render(self.rig, tp, self.rules.out_position, now)

    def _send(self, frames: dict[int, bytearray], test: tuple[int, int | None, bytearray] | None = None) -> None:
        for i, drv in enumerate(self.drivers):
            out = frames
            if test is not None and (test[1] is None or test[1] == i):  # the test replaces its universe there
                out = {**frames, test[0]: test[2]}
            for uni, frame in out.items():
                try:
                    drv.send(uni, bytes(frame))
                except Exception:
                    self.driver_errors += 1
                    self._log_once(f"output driver {drv.name} failed", exc=True)
        self.frames_sent += 1
        for fn in tuple(self.on_frame):
            try:
                fn(frames)
            except Exception:
                self._log_once(f"frame listener {getattr(fn, '__name__', fn)} failed", exc=True)

    def _log_once(self, msg: str, exc: bool = False, every_s: float = 60.0) -> None:
        """Log a repeating problem once a minute, not 40 times a second."""
        now = self.clock()
        if now - self._logged.get(msg, -math.inf) >= every_s:
            self._logged[msg] = now
            (log.exception if exc else log.error)(msg)

    def _safe_output(self) -> None:
        """Render and send, and never let an error stop the show."""
        try:
            self.output()
        except Exception as e:  # noqa: BLE001 - anything at all: the lights must keep going
            self._fault(e)

    def _fault(self, e: Exception) -> None:
        with self.lock:
            self.faults += 1
            self.fault = f"{type(e).__name__}: {e}"
            self.fault_at = self.clock()
            self._log_once(f"render failed, back to the static look: {self.fault}", exc=True)
            # drop whatever was playing and fall back to the static look
            self._preview = None
            self.source, self.scene = None, None
            self.standby = self._standby_out = None  # v27: STANDBY too (the app reads its state from here)
            self.look = self.base_look = self.static_look
            try:
                self.output()
                return
            except Exception:  # noqa: BLE001 - not the look, then: something laid over it
                pass
            # audit L4: an Override hold, a drum flash, Find, a channel test or a held head is laid over whatever
            # plays, so one of those failing would fail the static look as well, on every tick, for good
            self.overrides, self.find = [], None
            self.flashes.clear()
            self.channel_test.clear()
            self.position_override.clear()
            try:
                self.output()
                self._log_once("render: Override holds, flashes, Find, the channel test and held heads were cleared")
            except Exception as e2:  # noqa: BLE001
                self.fault = f"{type(e2).__name__}: {e2} (holding the last good frame)"
                self._log_once(f"static look failed too, holding the last good frame: {e2}", exc=True)
                if self.frames:
                    self._send(self.frames)

    def tick(self) -> None:
        """One loop step: advance fades, then render and send. Never raises (see _fault)."""
        with self.lock:
            now = self.clock()
            self.masters.tick(max(0.0, now - self._last_tick))
            self._last_tick = now
            if self.position_override:
                self._auto_release(now)
            self._safe_output()

    @property
    def hold_release_s(self) -> float:
        """H: a held head with no new aim this long lets go (rig autopilot `hold_release_s`, 0 = never)."""
        try:
            return float((getattr(self.rig, "autopilot", None) or {}).get("hold_release_s", 60.0))
        except (TypeError, ValueError):
            return 60.0

    def _auto_release(self, now: float) -> None:
        limit = self.hold_release_s
        if limit <= 0:
            return
        keep = self.hold_keep
        try:
            if keep is not None and keep():
                return
        except Exception:  # noqa: BLE001 - a broken hook must not stop the loop; holds stay
            return
        old = [f for f in self.position_override if now - self.held_at.get(f, now) >= limit]
        if old:
            self.release_positions(old, f"no new aim for {limit:g} s", send=False)  # the tick sends

    def release_positions(self, fids: list[str] | None = None, why: str = "released", send: bool = True) -> list[str]:
        """H: let held heads go back to the show / Autopilot (None = every held head). Returns the heads let go."""
        with self.lock:
            out = [f for f in (list(self.position_override) if fids is None else fids) if f in self.position_override]
            for f in out:
                self.position_override.pop(f, None)
                self.held_at.pop(f, None)
            if out:
                self.hold_log = (self.hold_log + [{"at": self.clock(), "heads": out, "why": why}])[-20:]
                log.info("held heads released (%s): %s", why, ", ".join(out))
        if out and send:
            self._changed()
        return out

    def held_view(self) -> list[dict[str, Any]]:
        """H: each held head with how long it's been held and when it lets go by itself (None = it won't)."""
        now = self.clock()
        limit = self.hold_release_s
        keep = False
        try:
            keep = bool(self.hold_keep()) if self.hold_keep is not None else False
        except Exception:  # noqa: BLE001
            keep = False
        out = []
        for f, (pan, tilt) in sorted(self.position_override.items()):
            age = max(0.0, now - self.held_at.get(f, now))
            out.append({"id": f, "pan": round(pan, 4), "tilt": round(tilt, 4), "held_s": round(age, 1),
                        "releases_in_s": None if limit <= 0 or keep else round(max(0.0, limit - age), 1)})
        return out

    def flash_deadline(self) -> float:
        """When the earliest running flash ends (inf if none), so the loop can cut it exactly."""
        with self.lock:
            # v11: a tail fades on the 40 Hz grid; the exact wake is where the light goes black
            return min((f.ends for f in self.flashes.values()), default=float("inf"))

    # ------------------------------------------------------------------ loop thread

    def start(self) -> None:
        if self._thread:
            return
        self._stop.clear()
        self._end_timer = high_res()  # 1 ms timer on Windows while running
        self._beat = time.monotonic()
        self._thread = threading.Thread(target=self._run, name="engine", daemon=True)
        self._thread.start()
        self._watchdog = threading.Thread(target=self._watch, name="engine-watchdog", daemon=True)
        self._watchdog.start()

    def loop_step(self, next_tick: float) -> tuple[float, float]:
        """One pass of the loop: tick if a frame is due (the 40 Hz grid) or a flash has just ended.
        Returns (next grid time, how long to wait). Early wakes (control changes, fader moves)
        never move the grid, so a burst of changes can't push frames into the future."""
        now = self.clock()
        due = now >= next_tick
        if due or self.flash_deadline() <= now:
            self.tick()
        if due:
            period = 1 / FRAME_HZ
            next_tick += period * (math.floor((now - next_tick) / period) + 1)  # next grid point after now
        return next_tick, max(0.0, min(next_tick, self.flash_deadline()) - self.clock())

    def _run(self) -> None:
        next_tick = self.clock()
        while not self._stop.is_set():
            self._beat = time.monotonic()
            self._wake.clear()  # before looking, so a change made meanwhile wakes the wait at once
            try:
                next_tick, wait = self.loop_step(next_tick)
            except Exception as e:  # noqa: BLE001 - tick never raises; this is the last line of defence
                self._fault(e)
                next_tick, wait = self.clock() + 1 / FRAME_HZ, 1 / FRAME_HZ
            self._wake.wait(wait)

    # ------------------------------------------------------------------ haze when the loop isn't there (audit M1, M2)

    def haze_off_frames(self) -> dict[int, bytes] | None:
        """The last good frame with every haze output at off, or None when none is on. The haze limits (max on,
        rest, auto off) only run from the loop, and a USB DMX interface, an Art-Net or sACN node keeps putting out
        the last frame it was given: without the loop, nothing else would ever turn the machine off. Takes no lock
        (the watchdog calls it while the loop may be stuck holding one)."""
        frames = {u: bytearray(f) for u, f in dict(self.frames).items()}
        on = False
        for fx in self.rig.fixtures:
            if fx.type.kind != Kind.HAZE or fx.universe not in frames:
                continue
            for ch in fx.type.channels:
                if ch.role != "haze":
                    continue
                off, slot = fx.type.haze_byte(0), fx.slot(ch)
                if slot < len(frames[fx.universe]) and frames[fx.universe][slot] != off:
                    frames[fx.universe][slot] = off
                    on = True
        return {u: bytes(f) for u, f in frames.items()} if on else None

    def _haze_off_now(self, flush_s: float = 0.0) -> bool:
        frames = self.haze_off_frames()
        if frames is None:
            return False
        for drv in self.drivers:
            for uni, frame in frames.items():
                try:
                    drv.send(uni, frame)
                except Exception:  # noqa: BLE001 - one dead interface must not keep the frame from the others
                    self.driver_errors += 1
        end = time.monotonic() + flush_s
        for drv in self.drivers:  # let it reach the wire (stopping: the interfaces close straight after)
            left = end - time.monotonic()
            if left <= 0:
                break
            try:
                drv.flush(left)
            except Exception:  # noqa: BLE001
                pass
        return True

    def check_stall(self, now: float | None = None) -> bool:
        """Audit M1: the loop hasn't gone round for STALL_S (stuck on a lock or in a call that never returns): send
        one frame with the haze off, once per stall. True when it did. The 0.05 node needs none of this (no frames
        for 2 s and it runs its fallback look), but it does no harm there."""
        now = time.monotonic() if now is None else now
        if self._thread is None or now - self._beat < STALL_S:
            self._stalled = False
            return False
        if self._stalled:
            return False
        self._stalled = True
        self.stalls += 1
        sent = self._haze_off_now()
        log.error("the engine loop has not run for %.1f s%s", now - self._beat,
                  ": haze turned off on every output" if sent else "")
        return sent

    def _watch(self) -> None:
        while not self._stop.wait(0.5):
            try:
                self.check_stall()
            except Exception:  # noqa: BLE001 - the watchdog itself must never die
                log.exception("engine watchdog")

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=1)
            self._thread = None
        if self._watchdog:
            self._watchdog.join(timeout=1)
            self._watchdog = None
        getattr(self, "_end_timer", lambda: None)()
        self._end_timer = lambda: None
        # audit M2: quitting, updating or switching show file with the haze on: an interface that holds its last
        # frame (and a machine that holds its last level when the DMX stops) would leave it on with nothing watching
        self._haze_off_now(flush_s=0.5)
        for d in self.drivers:
            d.close()

    def _changed(self) -> None:
        """Control change: send now rather than on the next tick. The loop only re-plans its wait
        (a new flash end), it doesn't render the same frame again."""
        self._safe_output()
        self._wake.set()

    # ------------------------------------------------------------------ controls

    def set_look(self, look: Look) -> None:
        with self.lock:
            self._preview = None
            self.source, self.scene = None, None
            self.look = self.base_look = look
        self._changed()

    def _with_positions(self, look: Look) -> Look:
        fixtures = dict(look.fixtures)
        for fid, (pan, tilt) in self.position_override.items():
            base = fixtures.get(fid, FixtureLook())
            fixtures[fid] = FixtureLook(**{**base.__dict__, "pan": pan, "tilt": tilt})
        return Look(fixtures=fixtures, show_colour=look.show_colour)

    def override_position(self, fid: str, pan: float | None = None, tilt: float | None = None) -> None:
        """Hold a moving head at pan/tilt (0-1); call with pan=None to release."""
        with self.lock:
            if pan is None or tilt is None:
                self.position_override.pop(fid, None)
                self.held_at.pop(fid, None)
            else:
                fx = self.rig.patch.fixtures.get(fid)
                if fx is None or fid not in self.rig.present:
                    raise ValueError(f"{fid} is not in this rig")
                if fx.type.colour_only or not fx.type.has("pan"):
                    raise ValueError(f"{fid} can't move (rule 7)")
                if not (0 <= pan <= 1 and 0 <= tilt <= 1):
                    raise ValueError("pan and tilt are 0-1")
                self.position_override[fid] = (pan, tilt)
                self.held_at[fid] = self.clock()
        self._changed()

    def preview(self, source: Callable[[float], Look], seconds: float, scene: Scene | None = None) -> None:
        """Play `source` for `seconds`, then go back to what was running. Rules still apply."""
        if not 0 < seconds <= 300:
            raise ValueError("preview 0-300 s")
        with self.lock:
            prev = self._preview[1:] if self._preview else (self.source, self.scene, self.base_look)
            self._preview = (self.clock() + seconds, *prev)
            self.source, self.scene = source, scene
        self._changed()

    @property
    def previewing(self) -> float | None:
        """Seconds of preview left, or None."""
        with self.lock:
            return max(0.0, self._preview[0] - self.clock()) if self._preview else None

    def end_preview(self) -> None:
        with self.lock:
            if self._preview:
                _, src, self.scene, look = self._preview
                self._preview = None
                back = src if src is not None else (lambda now, lk=look: lk)
                fade = self.rig.change_fade_s
                self.source = Crossfade(self.source, back, self.clock(), fade) if fade and self.source else back
                self.look = self.base_look = look
        self._changed()

    def queue_under_preview(self, source: Callable[[float], Look], scene: Scene | None = None) -> bool:
        """v20: while a preview plays, an Autopilot look change goes underneath it (played when the preview ends)
        instead of ending it. False if no preview is running (the caller plays it as usual)."""
        with self.lock:
            if not self._preview:
                return False
            end, _src, _scene, look = self._preview
            self._preview = (end, source, scene, look)
            return True

    def set_source(self, source: Callable[[float], Look], scene: Scene | None = None, fade_s: float = 0.0) -> None:
        """Play any look source (a show, a scene with tap tempo), crossfading from what's on now
        over `fade_s` seconds (0 = cut). The rule layer still applies."""
        with self.lock:
            self._preview = None  # a real selection ends any preview
            if fade_s > 0:
                old = self.source if self.source is not None else (lambda now, lk=self.base_look: lk)
                source = Crossfade(old, source, self.clock(), fade_s)
            self.source, self.scene = source, scene
        self._changed()

    def set_scene(self, scene: Scene) -> None:
        """Play a scene from its start. The rule layer still applies to every frame."""
        with self.lock:
            self.scene = scene
            self.source = ScenePlayer(scene, self.rig, self.clock())
        self._changed()

    # ------------------------------------------------------------------ setup / test page
    # Operator tools, not show output: `find` lights one fixture regardless of MASTER and the
    # masters; the channel tester sets raw values. Neither can drive a haze channel (rule 5),
    # and head limits still apply to `find`.

    def _render_find(self, now: float) -> dict[int, bytearray]:
        full = Masters(1.0, {}, 1.0, 0.0)
        white = {e: 1.0 for e in ("red", "green", "blue", "white")}
        look = Look(fixtures={self.find: FixtureLook(colour=white)} if self.find else {})
        state = ControlState(True, False, {}, self.haze.tick(now), now, fan_level=self.haze.fan_out)
        frames = self.rules.render(look, state, full)
        for fx in self.rig.fixtures:  # exempt fixtures (kick light) ignore MASTER: dark them explicitly
            if fx.id in self.rig.exempt and fx.id != self.find:
                for ch in fx.type.channels:
                    frames[fx.universe][fx.slot(ch)] = 0
        return frames

    def find_fixture(self, fid: str | None) -> None:
        with self.lock:
            if fid is not None and fid not in self.rig.present:
                raise ValueError(f"{fid} is not in this rig")
            if fid is not None and self.rig.patch.fixtures[fid].kind == Kind.HAZE:
                raise ValueError("haze is only run from the Haze controls (rule 5)")
            self.find = fid
        self._changed()

    def haze_slots(self) -> set[tuple[int, int]]:
        out = set()
        for fx in self.rig.patch.fixtures.values():
            for ch in fx.type.channels:
                if ch.role in ("haze", "haze_fan"):  # G1: the fan is the haze controller's too (rule 5)
                    out.add((fx.universe, fx.slot(ch) + 1))
        return out

    def test_channel(self, channel: int, value: int | None, universe: int = 0) -> None:
        if not 1 <= channel <= DMX_CHANNELS:
            raise ValueError("channel 1-512")
        if (universe, channel) in self.haze_slots():
            raise ValueError("that's the haze channel: use the Haze controls (rule 5)")
        with self.lock:
            if value is None:
                self.channel_test.pop((universe, channel), None)
            else:
                if not 0 <= value <= 255:
                    raise ValueError("value 0-255")
                self.channel_test[(universe, channel)] = value
        self._changed()

    # ------------------------------------------------------------------ test patterns (v5)

    def run_test(self, tp: TestPattern) -> dict[str, Any]:
        """Start a test pattern (replacing one running). Bypasses scenes, autopilot, Override, the grand
        master and MASTER on that universe / interface; head limits still apply, haze stays 0."""
        with self.lock:
            testpattern.check(self.rig, tp, self.haze_slots())
            if tp.output is not None:
                if not 0 <= tp.output < len(self.drivers):
                    raise ValueError(f"no output {tp.output}")
                drv = self.drivers[tp.output]
                if drv.universe is not None:
                    tp.universe = drv.universe
            tp.started = self.clock()
            self.test = tp
            self._log_test("start", tp)
        self._changed()
        return tp.view(self.clock())

    def stop_test(self, why: str = "stopped") -> bool:
        with self.lock:
            had = self.test is not None
            self._end_test(why)
        if had:
            self._changed()
        return had

    def _end_test(self, why: str) -> None:
        if self.test is not None:
            self._log_test(why, self.test)
            self.test = None

    def _log_test(self, what: str, tp: TestPattern) -> None:
        self.test_log = (self.test_log + [{"time": time.time(), "what": what, "pattern": tp.pattern,
                                            "universe": tp.universe, "output": tp.output, "by": tp.by}])[-50:]
        log.info("TEST %s: %s on U%s%s", what, testpattern.NAMES[tp.pattern], tp.universe,
                 f" output {tp.output}" if tp.output is not None else "")

    def test_status(self) -> dict[str, Any] | None:
        with self.lock:
            return self.test.view(self.clock()) if self.test is not None else None

    def clear_setup(self) -> None:
        with self.lock:
            self.find = None
            self.channel_test.clear()
        self._changed()

    # ------------------------------------------------------------------ busking

    def hold(self, o: Override) -> None:
        """Lay an override over the show (replacing one with the same key)."""
        with self.lock:
            self.overrides = [x for x in self.overrides if x.key != o.key] + [o]
        self._changed()

    def release(self, key: str, fade_s: float = 0.0) -> bool:
        with self.lock:
            found = False
            for o in self.overrides:
                if o.key == key and o.released_at is None:
                    o.released_at, o.fade_s, found = self.clock(), fade_s, True
            if fade_s <= 0:
                self.overrides = [o for o in self.overrides if o.key != key]
        self._changed()
        return found

    def release_all(self, fade_s: float = 0.0) -> None:
        with self.lock:
            now = self.clock()
            for o in self.overrides:
                if o.released_at is None:
                    o.released_at, o.fade_s = now, fade_s
            if fade_s <= 0:
                self.overrides = []
        self._changed()

    def held(self) -> list[Override]:
        with self.lock:
            return [o for o in self.overrides if o.released_at is None]

    def set_master(self, on: bool) -> None:
        with self.lock:
            if on and not self.master:  # control priority: MASTER back on fades the show in (release_fade_s)
                self._gate_start, self._gate_all = self.clock(), False
            self.master = on
            self.flashes.clear()  # v11: no drum flash with MASTER off; MASTER back on starts clean
        self._changed()

    def toggle_master(self) -> None:
        self.set_master(not self.master)

    def set_drum(self, on: bool) -> bool:
        """v11 DRUM mode (rule 2): drum lights go dark but for drum hits. Refused (False) when the rig's
        profile has no drum flash (Generic)."""
        with self.lock:
            if on and not self.rig.profile.drum_flash:
                return False
            self.drum = bool(on)
            self.flashes.clear()
        self._changed()
        return True

    def toggle_drum(self) -> bool:
        return self.set_drum(not self.drum)

    def set_drum_config(self, cfg: Any) -> None:
        """v11: new DRUM mode settings (flash time, tail, excluded lights) from the next hit; a light that
        is now excluded stops flashing at once."""
        with self.lock:
            self.rig.set_drum(cfg)
            lights = self.rig.drum_lights
            self.flashes = {f: v for f, v in self.flashes.items() if f in lights}
        self._changed()

    def set_blackout(self, on: bool) -> None:
        with self.lock:
            if self.blackout and not on:  # blackout released: everything fades back in (release_fade_s)
                self._gate_start, self._gate_all = self.clock(), True
            self.blackout = on
        self._changed()

    def toggle_blackout(self) -> None:
        self.set_blackout(not self.blackout)

    def flash(
        self,
        fixtures: list[str],
        velocity: int = 127,
        length_ms: int | None = None,
        min_level: float = FLASH_MIN_LEVEL,
    ) -> bool:
        """Drum hit (v7: a gate; v11: DRUM mode). Only with DRUM on and MASTER on, and only if the rig's
        profile has drum flash (rule 2): the mapped drum lights (not excluded from DRUM mode; the kick light
        too) open for the hit and show what the playing look has on them right now (colour, pixels, wheel,
        gobo, shutter), at a level from the pad's min level (soft hit) to full (hardest). Nothing is added: a
        light the look leaves dark stays dark. Held for the rig's flash time (Drum page; `length_ms` only for tests), then
        cut or faded over the tail. A new hit restarts it. Sends a frame immediately; the loop wakes to cut
        exactly. Returns False if ignored (DRUM off, MASTER off, blackout)."""
        with self.lock:
            if not self.rig.profile.drum_flash or not self.drum_live or not self.master or self.blackout:
                return False  # v27: STANDBY suspends DRUM (drum_live)
            level = flash_level(velocity, min_level)
            ms = self.rig.drum.flash_ms if length_ms is None else length_ms
            until = self.clock() + max(0, ms) / 1000
            lights = self.rig.drum_lights
            for fid in fixtures:
                if fid in lights:  # excluded lights ignore hits and keep the look
                    self.flashes[fid] = Flash(level, until, self.rig.drum.tail_s)
        self._changed()
        return True

    def set_grand(self, level: float, instant: bool = False) -> None:
        with self.lock:
            self.masters.grand.set(level, instant)
        self._wake.set()

    def set_sub(self, kind: Kind | str, level: float, instant: bool = False) -> None:
        with self.lock:
            self.masters.subs[Kind(kind)].set(level, instant)
        self._wake.set()

    def set_flash_level(self, level: float) -> None:
        with self.lock:
            self.masters.flash.set(level)

    # haze: separate controls (rule 5)

    def haze_mode(self, mode: HazeMode | str, source: str = "app") -> None:
        with self.lock:
            self.haze.source = source  # G4: who changed it, for the haze log
            self.haze.set_mode(mode, self.clock())
        self._changed()

    def haze_toggle_manual(self, source: str = "app") -> None:
        with self.lock:
            self.haze.source = source
            self.haze.toggle_manual(self.clock())
        self._changed()

    def haze_boost(self, pressed: bool) -> bool:
        with self.lock:
            now = self.clock()
            if pressed:
                ok = self.haze.boost_press(now)
            else:
                self.haze.boost_release(now)
                ok = True
        self._changed()
        return ok

    def haze_preset(self, name: str, source: str = "app") -> None:
        with self.lock:
            self.haze.source = source
            self.haze.apply_preset(name, self.clock())
        self._changed()

    def haze_call(self, fn: str, *args: Any, source: str = "app") -> Any:
        """v12.1: one of the Haze controller's live controls (toggle, step_preset, nudge, pulse_now, set_level),
        under the engine lock, now. G4: `source` (ui / midi / claude / app) goes in the haze log."""
        with self.lock:
            self.haze.source = source
            live = fn in ("set_level", "set_fan_level")  # no clock argument
            out = getattr(self.haze, fn)(*args) if live else getattr(self.haze, fn)(*args, self.clock())
        self._changed()
        return out

    def haze_test(self, mode: str) -> float:
        with self.lock:
            span = self.haze.test(mode, self.clock())
        self._changed()
        return span

    def haze_settings(self, cfg: HazeConfig, source: str = "app") -> None:
        """Try haze settings live (the Haze settings panel) without saving them."""
        with self.lock:
            self.haze.source = source
            self.haze.reconfigure(cfg, self.clock())
        self._changed()

    def haze_stop(self, source: str = "app") -> None:
        with self.lock:
            self.haze.source = source
            self.haze.stop(self.clock())
        self._changed()

    def haze_status(self) -> HazeStatus:
        """The haze state for the UI, read under the engine lock (the engine thread changes it)."""
        with self.lock:
            return self.haze.status(self.clock())

    def add_frame_listener(self, fn: Callable[[dict[int, bytearray]], None]) -> None:
        """Call `fn(frames)` after every frame sent. Safe from any thread."""
        with self.lock:
            if fn not in self.on_frame:
                self.on_frame.append(fn)

    def remove_frame_listener(self, fn: Callable[[dict[int, bytearray]], None]) -> None:
        with self.lock:
            if fn in self.on_frame:
                self.on_frame.remove(fn)
