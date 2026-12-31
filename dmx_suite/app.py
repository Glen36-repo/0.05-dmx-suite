"""One running session: show files, engine, show control, MIDI, store, gig lock, health log.
Shared by the console, the browser UI and the Claude (MCP) API.
"""

from __future__ import annotations

import functools
import json
import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

from . import effects
from .alerts import AlertCenter
from .atomicio import write_atomic
from .busk import Override, Widget
from .busk_midi import (
    EchoGuard,
    FaderLimiter,
    InputSender,
    MidiPart,
    RelayGuard,
    fader_value,
    off_messages,
    on_messages,
    parse_midi,
)
from .engine import Engine
from .fixtures import EMITTERS, ConfigError, Kind
from .layout import full_layout
from .look import INTENSITY_RULE1
from .midi.map import ACTIONS, where_of
from .midi.monitor import MidiMonitor, MonitorEntry
from .midi.router import MidiRouter
from .node import midi_bridge
from .node.health import HealthEvent
from .output import NodeSerialDriver, OutputDriver
from .place3d import stage_size
from .profile import resolve_exempt
from .rig import parse_placement, preset_out
from .scenes import ScenePlayer, parse_scene, parse_scene_strict
from .showctl import ShowController
from .showfiles import ShowFiles, load_show
from .stagepoints import plan as stage_plan
from .store import LockedError, ShowStore, StoreError
from .versions import upgrade

log = logging.getLogger(__name__)
LISTEN_S = 60.0  # v16: Listen for new stops after this long with no new message


def display_colour(t: Any, vals: dict[Any, int], pixel: int | None) -> tuple[str, float]:
    """v10 item 5: what a light (or one pixel) looks like on screen, from the DMX sent: DMX (16-bit where the type
    has `_fine` channels) x dimmer -> the type's light curve -> linear light per emitter -> RGB (white, amber and
    UV mixed in) -> the sRGB OETF -> '#rrggbb'; plus the light output 0-1 (the brightest of r, g, b) for the glow.
    (v9 painted the DMX fraction straight to the screen as sRGB, so 50 % DMX looked like ~22 % light.)"""
    from .intensity import apply, srgb_encode

    def level(role: str, px: int | None) -> float:
        hi = lo = None
        for ch, v in vals.items():
            if px is not None and ch.pixel is not None and ch.pixel != px:
                continue
            if ch.role == role:
                hi = v if hi is None else max(hi, v)
            elif ch.role == role + "_fine":
                lo = v
        if hi is None:
            return 0.0
        return ((hi << 8) | lo) / 65535 if lo is not None else hi / 255

    dim = level("dimmer", None) if t.has_dimmer else 1.0
    lc = t.light_curve
    e = {r: apply(lc, level(r, pixel) * dim) for r in EMITTERS}
    r = e["red"] + e["white"] + e["amber"] + 0.4 * e["uv"]
    g = e["green"] + e["white"] + 0.6 * e["amber"]
    b = e["blue"] + e["white"] + e["uv"]
    rgb = [min(1.0, c) for c in (r, g, b)]
    return "#" + "".join(f"{round(srgb_encode(c) * 255):02x}" for c in rgb), max(rgb)


def load_rig_named(app: Any, name: str) -> Any:
    """v13: another rig file of the show, parsed (the 3D data of a rig that isn't running)."""
    from .rig import parse_rig

    return parse_rig(app.store.read("rig", name), app.files.patch)


class App:
    def __init__(self, files: ShowFiles, drivers: list[OutputDriver], state_path: Path | None = None,
                 log_dir: Path | None = None, rig: str = "full", look: str = "default", midi: str = "default",
                 clock: Any = None) -> None:
        self.files = files
        self.names = (rig, look, midi)
        self.engine = Engine(files.rig, drivers, files.look, **({"clock": clock} if clock else {}))
        self.ctl = ShowController(self.engine, files, state_path)
        self.monitor = MidiMonitor()
        self.midi_out_monitor = MidiMonitor()  # v4: everything the app sends out over MIDI
        self.midi_outputs: Any = None  # midi.outputs.MidiOutputs when the rig lists midi_outputs
        self.router = MidiRouter(self.engine, files.midimap, self.monitor, self.ctl, files.inputs)
        self.router.busk = self.busk  # MIDI / OSC action `busk`
        self.router.input_listeners.append(self._input_hit)  # step scenes waiting on an input (v3.2)
        self.router.flash_fx = self.flash_fx_input  # MIDI / OSC action flash_fx (v3.3)
        self.router.open_3d = self.open_3d  # v13: MIDI open_3d
        self.router.send_midi = self.input_send_midi  # v18: Send MIDI from an input
        self.input_midi = InputSender(self._send_midi)
        self.gear_sent: dict[str, tuple[int, float]] = {}  # v21: gear.msg -> (count tonight, last sent)
        self._gear_learn: Any = None  # v21: midi.gear.GearLearn while a stored message is being learned
        self._gear_lock = threading.RLock()  # guards gear_sent and _gear_learn (MIDI, Timer and web threads)
        self.midi_out_learned = ""  # v21: the last Learn's result (gear.msg, or "error: ...")
        self.router.raw_listeners.append(self._gear_learn_feed)
        from .web.frames3d import Frames3D

        self.frames3d = Frames3D(self.engine)  # v13: the 3D windows' frame feed (attached only while one is open)
        from .midi.seen import SeenList

        # v12: the MIDI Seen list - rows in app data next to the resume state, groups / tags in the show
        self.seen = SeenList(state_path.with_suffix(".midi_seen.json") if state_path else None)
        self.router.seen = self.seen
        self.seen.keep = self._seen_keep  # v16: a named input's rows (and counts) are never evicted or cleared
        self._listen: dict[str, Any] | None = None  # v16 Listen for new: {device, until, added, pending}
        self._listen_lock = threading.RLock()  # guards _listen and its dict (web, MIDI and listen-add threads)
        self.seen.listeners.append(self._listen_hit)
        self._load_seen_doc(files.root)
        self._din_sync_at: dict[str, float] = {}  # v18: MIDI node mac -> when its DIN OUT was last put right
        self.midi_echo = EchoGuard()  # v10: our own MIDI sends coming back round a loop are never routed
        self.router.echo = self.midi_echo
        self.midi_relay = RelayGuard()  # #72: one MIDI node's message back in on another (gear with MIDI THRU)
        self.midi_relay.on_loop = self._midi_loop
        self.router.relay = self.midi_relay
        self._midi_latched: set[str] = set()  # v10: midi widgets latched on (panel/widget)
        self._busk_lock = threading.RLock()  # guards _midi_latched (busk runs on MIDI, OSC and web threads)
        self._fader_midi = FaderLimiter(self._send_fader_midi)
        self._fader_last: dict[str, dict[int, int]] = {}
        self._busk_warn = threading.local()  # v10: per request thread (a press and its let go can overlap)
        from .drums import BUS
        from .fxbanks import Pick

        self.bus = BUS  # named input hits by role: drum-reactive effects, autopilot energy
        self.ride_pick = Pick()  # what the Ride page shows / last played (v3.3)
        self._ride_player: ScenePlayer | None = None  # v10: the Ride / Autopilot look's player (its FX clock)
        self._quality: tuple[Any, Any] | None = None  # audit L6: the quality rules, read once per file change
        self._ride_pick_live: Any = None
        self._xfade: dict[str, Any] = {"since": None, "end": 0.0, "total": 0.0, "count": 0, "blends": 0}
        from .autopilot import Autopilot
        from .classify import auto_rig

        self.autopilot = Autopilot(
            play=lambda pick, fade: self.ride_play(pick.play_dict(), fade, by="autopilot"),  # F1: with its mood
            rig_auto=lambda: auto_rig(self.engine.rig),
            palettes=lambda: self.files.palettes.sets,
            quality=self.quality, bus=self.bus, cfg=files.rig.autopilot, log_dir=log_dir,
            master_off=lambda: self.engine.rig.profile.master_gate and not self.engine.master,
            ratings=self.look_ratings, presets=self.preset_picks, playing=lambda: self.ride_pick,
            darkness_step=lambda now, why: self.darkness.step(now, why), play_scene=self._autopilot_scene,
            lock=self.ctl.lock)  # audit H1: one lock for show picks and Autopilot changes
        self.ctl.tempo.tracker.on_seed = self.autopilot.note_tempo  # v26.2: tempo locks in the decision log
        self.autopilot.input_name = self._input_name  # G2: names in the between-songs diagnostics
        self.router.ride = self.ride_action
        from .headtrim import TRIM

        TRIM.reset()  # v14: this app's head trim (from the rig's autopilot settings)
        from .movemaster import MASTER

        MASTER.reset()  # v22: this app's Move FX master size (from the rig's autopilot settings)
        self._trim_pending: Any = None
        self._master_pending: Any = None  # v22
        self._save_timer_lock = threading.Lock()  # guards _trim_pending / _master_pending
        self._load_trim()
        # v12.1 haze linking (all off by default; the haze controller only reads this, it never drives scenes)
        self.engine.haze.context = lambda: {"mood": self.autopilot.st.mood, "between": bool(self.autopilot.st.between),
                                            "blackout": bool(self.engine.blackout or not self.engine.master),
                                            "standby": self.engine.standby is not None}  # v27 (off by default)
        self._haze_day_path = state_path.with_suffix(".haze_time.json") if state_path else None
        self._haze_day: dict[str, float] = {}
        self._haze_day_saved = (0.0, 0.0)  # (when, session seconds at that time)
        from .darkness import Darkness

        self.darkness = Darkness(self.engine.clock, lambda: self.autopilot.st.mood,  # v6
                                 interval=self.autopilot.darkness_interval)  # v7: Auto's hold default
        self.darkness.configure(files.rig.autopilot)
        self.ctl.on_manual = self._manual_pick
        self.ctl.on_replay_ride = self._replay_ride
        self.autopilot.on_held_end = self._held_end  # v15: a held look's "This song" / "1 look" ran out
        from .effects import soundbars

        soundbars.tempo_known = lambda: self.ctl.tempo.bpm is not None  # v10 Sound bars: beat-synced without drums
        self.ctl.on_setlist = self._setlist_walk
        self.ctl.on_song_auto = self._song_auto
        self.ctl.on_song_send = self.song_send  # v21
        self.gig_lock = False
        self.cycle: Any = None  # v5 break-method cycle test (dmxcheck.MethodCycle)
        self.output_health: dict[int, dict[str, Any]] = {}  # v5: FTDI / port checks per Open DMX output
        # G3 (gig 18/12/2026, MAIN off USB until replugged): USB arrive / remove, the nodes' reset reasons, power check
        from collections import deque

        self.usb_events: deque[dict[str, Any]] = deque(maxlen=50)
        self.node_resets: dict[str, dict[str, Any]] = {}  # port -> {reason, time, mac}
        self.usb_power: dict[str, Any] | None = None
        self._health_wake = threading.Event()
        self._health_thread: threading.Thread | None = None
        self.health_probe: Any = None  # tests: a fake output.ftdi.Probe
        self._faultfind: Any = None  # v5 fault-find wizard (faultfind.FaultFinder)
        from collections import deque as _deque

        self.kit_hits: Any = _deque(maxlen=200)  # v6: (wall time, input id, velocity) of kit pad hits
        self.kit_learning: dict[str, Any] | None = None  # v6: {kit, piece, zone, armed, result}
        self.project: Any = None  # package.DmsProject when running a .dms show file
        self.waiting_for_output = False  # v7 start-up: the Autopilot comes on once an output is connected
        self.launch_notes: list[str] = []  # v7: e.g. the last show file wasn't found
        self.on_restart: Any = None  # restart the app on another show file (set by the cli)
        # G5 (gig 19/12/2026: two copies fought over the ports): this copy's lock state, the second-launch notice and
        # 'Switch to <file>?' prompt; the window shell sets front_hook; tests replace instance_alive / instance_kill
        from . import instance as _instance

        self.instance: dict[str, Any] = {"lock": None, "notice": None, "notice_at": None, "switch": None}
        self.front_hook: Any = None
        from .update import Updater

        self.updater = Updater(self.update_blocked)
        self.instance_alive = _instance.pid_alive
        self.instance_kill = _instance._kill
        self.store = ShowStore(files.root, self._store_locked)
        from .calibration import Calibrator

        self.calibration = Calibrator(self)  # v9 calibration wizard
        # H: held heads let go after hold_release_s, on Autopilot start and on Next look - not during a set-up session
        self.engine.hold_keep = self.calibration.session_open
        self.autopilot.bar_wait = self._bar_wait  # G7: timers snap to the next bar while a tempo is known
        self.autopilot.bar_len = lambda: 240.0 / float(self.ctl.tempo.bpm) if self.ctl.tempo.bpm else None  # G8 / G9
        self.autopilot.energy.label = self._input_label  # G8: crash = a cymbal named / zoned crash
        self.autopilot.drums_present = self._drums_present()  # G7: Drum mode's default
        self.autopilot.on_release_holds = lambda why: self.engine.release_positions(None, why)
        from .curvematch import Matcher

        self.matcher = Matcher(self)  # v10 match wizard (fixture light curves)
        from .fadetest import FadeTest

        self.fade_test = FadeTest(self)  # v10 fade test
        self.log_dir = log_dir
        self.alerts: list[dict[str, Any]] = []  # node dropped / weak, newest last
        self._alerts_lock = threading.Lock()  # node reader threads append, the web thread reads
        self.show_problem: dict[str, str] | None = None  # running the last good show files (cli start-up)
        self._pack_lock = threading.RLock()
        self._pack_timer: threading.Timer | None = None  # v24 (#73): the waiting .dms pack
        self.files_rev = 0  # up after every reload (edit, undo, restore, rig switch): open screens fetch again
        self.osc: Any = None  # osc.OscServer, when the rig turns OSC on
        self.osc_error: str | None = None
        self.midi_inputs: Any = None  # MidiInputs when running live
        self.registry: Any = None  # devices.DeviceRegistry when running live (v4: devices by USB identity)
        self.clients: dict[str, dict[str, Any]] = {}  # e.g. "claude": {first, last, calls, last_call}
        self.screens: dict[int, dict[str, Any]] = {}  # open browser streams: id -> {ip, local, since}
        self._fps = (time.monotonic(), 0, 0.0)  # (window start, frames at start, last rate)
        self._lock = threading.RLock()
        self.started = time.time()
        self.node_setup: dict[str, Any] = {}  # last node set-up: when, firmware, what was pushed, problems
        self.found_nodes: dict[str, Any] = {}  # v19: MAC -> NodeSerialDriver found on USB (no outputs: entry needed)
        self.found_ports: dict[str, str] = {}  # v19: MAC -> the COM port it was found on
        self.probe_failed: set[str] = set()  # v21: USB device ids that didn't answer a probe (until replugged)
        midi_bridge.enabled = lambda: bool(self.engine.rig.node_midi_out)  # v19: the laptop MIDI out switch
        from .midi.outputs import VIRTUAL

        VIRTUAL.pop(midi_bridge.OUT_PORT, None)  # a node link of an earlier app in this process is not ours
        self.open_node: Any = NodeSerialDriver  # v19: how a found port is opened (tests: the simulator)
        self._remember: dict[str, dict[str, Any]] = {}  # v19: boards seen, not in the rig file yet (gig lock: kept)
        self.forgotten: set[str] = set()  # v19: boards forgotten this session (not remembered again until restart)
        # guards found_nodes / found_ports / probe_failed / _remember / forgotten (USB registry, node probe, node
        # reader, Timer and web threads). A leaf lock: nothing else is called while it's held.
        self._node_lock = threading.RLock()
        for d in drivers:
            if isinstance(d, NodeSerialDriver):
                self._hook_node(d, files.rig.nodes)
                if d.link.node_fw is not None:  # it announced itself before the app was built
                    d._connected()
        self._load_lock_state(state_path)
        self._loaded_sig = self._rig_sig()
        # alerts and banners (v3.1): mutes kept in app data per rig config, changes logged
        alerts_file = state_path.with_name("alerts.json") if state_path else None
        self.alert_center = AlertCenter(alerts_file, log_dir, rig=rig)

    # ------------------------------------------------------------------ gig lock

    def _load_lock_state(self, state_path: Path | None) -> None:
        self._lock_path = state_path.with_name(".giglock") if state_path else None
        if self._lock_path and self._lock_path.exists():
            self.gig_lock = self._lock_path.read_text().strip() == "on"

    def set_gig_lock(self, on: bool) -> None:
        self.gig_lock = on
        if self._lock_path:
            try:
                write_atomic(self._lock_path, "on" if on else "off")
            except OSError:  # the lock still holds for this session; it just won't survive a restart
                log.warning("couldn't save the gig lock state", exc_info=True)
        if on:
            self.engine.end_preview()
        else:
            self.flush_remembered()  # v19: boards that joined during the gig are written now

    def _store_locked(self) -> bool | str:
        if self.gig_lock:
            return True
        if self.project is not None and self.project.read_only:
            return f"{self.project.name} is open on another computer: read-only here"
        return False

    def attach_project(self, project: Any) -> None:
        """Run on a .dms: every saved change is packed back into it (v7 Manual save: only on Save)."""
        self.project = project
        if not hasattr(project, "dirty"):
            project.dirty = False
        self.store.after_commit = self._after_commit

    def save_mode(self) -> str:
        from . import settings

        return str(settings.load().get("save_mode") or "auto")

    PACK_DELAY = 1.0  # v24 (#73): seconds after the last saved change before the .dms is packed again

    def _after_commit(self) -> None:
        p = self.project
        if p is None:
            return
        if self.save_mode() == "manual":
            p.dirty = True  # in the working copy; written to the .dms on Save
            return
        # v24 (#73): packed in the background once the edits stop (and on Save, switch and quit), so quick edits
        # don't each zip the whole show again on the request thread
        with self._pack_lock:
            if self._pack_timer is not None:
                self._pack_timer.cancel()
            self._pack_timer = threading.Timer(self.PACK_DELAY, self._pack_now)
            self._pack_timer.daemon = True
            self._pack_timer.start()

    def _pack_now(self) -> None:
        with self._pack_lock:
            self._pack_timer = None
            p = self.project
            if p is None or getattr(p, "read_only", False):
                return
            try:
                p.save()
            except Exception:  # noqa: BLE001 - save_error says so (Show file status)
                log.exception("packing the show file failed")

    def flush_pack(self) -> None:
        """Pack a waiting auto-save now (Save, switching show file, quit)."""
        with self._pack_lock:
            timer = self._pack_timer
            if timer is not None:
                timer.cancel()
        if timer is not None:
            self._pack_now()

    def save_project(self) -> dict[str, Any]:
        """v7 Save (Ctrl+S): pack the working copy into the .dms now."""
        if self.project is None:
            raise ValueError("this show is a folder: every change is saved as it's made")
        with self._pack_lock:
            if self._pack_timer is not None:
                self._pack_timer.cancel()
                self._pack_timer = None
            self.project.save()
        return self.project_info() or {}

    def unsaved(self) -> bool:
        p = self.project
        return bool(p is not None and getattr(p, "dirty", False))

    # ------------------------------------------------------------------ v7 start-up state

    def start_up(self, mode: str) -> str:
        """v7 every launch (setting `startup`, default autopilot_low): MASTER on, haze off, mood LOW (so
        Darkness comes from the LOW set), and the Autopilot switched on once a DMX output is connected.
        `resume` leaves it to the v4 restore (ctl.restore)."""
        if mode != "autopilot_low":
            return "resume"
        now = self.engine.clock()
        self.engine.set_master(True)
        try:
            self.engine.haze.set_mode("off", now)
        except Exception:  # haze off must never stop a launch
            log.exception("haze off at start-up failed")
        self.autopilot.set_mood("low", now)
        self.waiting_for_output = True
        if self.output_connected():
            self._autopilot_on_at_start()
        else:
            import threading

            def wait() -> None:
                while self.waiting_for_output and not self.output_connected():
                    time.sleep(0.5)
                if self.waiting_for_output:
                    self._autopilot_on_at_start()

            threading.Thread(target=wait, name="startup-wait", daemon=True).start()
        return "autopilot_low"

    def output_connected(self) -> bool:
        return any(d.state().get("state") in ("ok", "warn", "sim") for d in self.engine.drivers)

    def _autopilot_on_at_start(self) -> None:
        self.waiting_for_output = False
        self.autopilot.set_on(True, self.engine.clock())
        self._standby_at_start()

    def _standby_at_start(self) -> None:
        """v27 Start-up "Start in STANDBY": the default slot once a DMX output is connected."""
        if self.standby_cfg().startup != "standby" or self.engine.standby is not None:
            return
        try:
            self.set_standby(True, by="start-up")
        except Exception:  # a missing scene must not stop a launch: the Autopilot plays instead
            log.exception("start in STANDBY failed")

    def standby_at_start(self) -> None:
        """v27: Start in STANDBY for a launch that isn't Autopilot LOW (resume, or a show picked on the command line):
        waits for a DMX output like start_up does."""
        if self.standby_cfg().startup != "standby":
            return
        if self.output_connected():
            return self._standby_at_start()

        def wait() -> None:
            while self.engine.standby is None and not self.output_connected():
                time.sleep(0.5)
            self._standby_at_start()

        threading.Thread(target=wait, name="standby-wait", daemon=True).start()

    def project_info(self) -> dict[str, Any] | None:
        p = self.project
        if p is None:
            return None
        return {"name": p.name, "path": str(p.dms), "read_only": p.read_only, "error": p.save_error,
                "notes": list(p.notes), "dirty": bool(getattr(p, "dirty", False)), "save_mode": self.save_mode()}

    def require_unlocked(self, what: str) -> None:
        if self.gig_lock:
            raise LockedError(f"gig lock is on: {what} isn't allowed")

    def update_blocked(self) -> str | None:
        """Why the app can't close for an update now: never while lights are live."""
        e = self.engine
        if self.gig_lock:
            return "gig lock is on"
        dark = e.blackout or (e.rig.profile.master_gate and not e.master)
        if self.output_connected() and not dark:
            return "the lights are on: press BLACKOUT first"
        return None

    # ------------------------------------------------------------------ health

    def _recent_alerts(self, n: int = 5) -> list[dict[str, Any]]:
        with self._alerts_lock:
            return list(self.alerts[-n:])

    def _health_event(self, ev: HealthEvent) -> None:
        if ev.new.value in ("offline", "weak") and ev.old is not None:
            with self._alerts_lock:
                self.alerts.append({"time": ev.time, "mac": ev.mac, "name": ev.name, "state": ev.new.value})
                self.alerts = self.alerts[-50:]
        if self.log_dir:
            try:
                self.log_dir.mkdir(parents=True, exist_ok=True)
                path = self.log_dir / f"health-{time.strftime('%Y-%m-%d')}.jsonl"
                with path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"time": ev.time, "mac": ev.mac, "name": ev.name,
                                        "from": ev.old.value if ev.old else None, "to": ev.new.value}) + "\n")
            except OSError:
                log.exception("health log write failed")

    def nodes(self) -> list[dict[str, Any]]:
        from .node import protocol as p_

        out: list[dict[str, Any]] = []
        rig_macs = {m for m, _ in self.engine.rig.nodes}
        seen: set[str] = set()
        usb_macs = {str(x.get("serial_number") or "").upper() for x in (self.registry.all() if self.registry else [])
                    if x.get("kind") == "serial"}  # a board on USB (power, flashing): its serial number is its MAC
        for d in self.engine.drivers:
            if isinstance(d, NodeSerialDriver):
                for r in d.link.health.records():
                    if r.mac in seen:  # v19: every node in range hears a receiver; one row per board
                        continue
                    seen.add(r.mac)
                    hb = r.heartbeat
                    out.append({
                        "mac": r.mac, "name": r.name, "state": r.state.value, "expected": r.expected,
                        "type": hb.node_type.name if hb else None, "fw": hb.fw_str if hb else None,
                        "rssi": hb.rssi if hb else None, "loss_pct": hb.loss_pct if hb else None,
                        "last_data_age_ms": hb.last_data_age_ms if hb else None,
                        "universe": hb.universe if hb else None, "uptime_s": hb.uptime_s if hb else None,
                        "remembered": r.mac in rig_macs, "unsaved": r.mac in self._remember,
                        "on_usb": r.mac in self.found_nodes or r.mac == d.link.node_mac or r.mac in usb_macs,
                        "old_fw": bool(hb and tuple(hb.fw) < (self.MIN_MIDI_FW if hb.node_type == p_.NodeType.MIDI
                                                              else self.MIN_NODE_FW)),
                        **({"din_out": hb.din_out.name.lower() if hb.din_out is not None else None,
                            "rig_din_out": self.engine.rig.node_din.get(r.mac, "both"),
                            "midi_out_sent": hb.midi_out_sent, "midi_out_dropped": hb.midi_out_dropped}
                           if hb and hb.node_type == p_.NodeType.MIDI else {}),
                    })
            else:
                unis = [u for u in (sorted(set(self.engine.rig.universes)) or [0]) if d.carries(u)]
                out.append({"mac": None, "name": d.name, "state": "connected", "driver": d.status(), "universes": unis})
        return out

    # ------------------------------------------------------------------ 0.05 node set-up (R8)

    MIN_NODE_FW = (0, 2, 0)
    MIN_MIDI_FW = (0, 4, 0)  # v18: a MIDI node plays laptop MIDI from 0.4

    def fallback_frames(self) -> dict[int, bytes]:
        """What each universe shows if the laptop goes away: the static look, MASTER on, full
        masters, no haze, run through the rules like any frame."""
        from .faders import Masters
        from .rules import ControlState, RuleLayer

        rig = self.engine.rig
        frames = RuleLayer(rig).render(self.files.look, ControlState(True, False, {}, 0.0), Masters(1.0, {}, 1.0, 0.0))
        return {u: bytes(f) for u, f in frames.items()}

    def lost_frames(self) -> dict[int, bytes]:
        """What each universe's receivers show once they've lost the node for a minute: every light full on every
        colour, no haze (rule 5). Not 255 on every channel: that would strobe, reset or swing some lights, so
        heads go where the static look points them (their limits and zones kept) and the rest sits at its default."""
        from .faders import Masters
        from .fixtures import EMITTERS
        from .look import FixtureLook, Look
        from .rules import ControlState, RuleLayer

        rig, static = self.engine.rig, self.files.look.fixtures
        look = Look()
        for f in rig.fixtures:
            at = static.get(f.id)
            look.fixtures[f.id] = FixtureLook(colour=dict.fromkeys(EMITTERS, 1.0), intensity=1.0,
                                              pan=at.pan if at else None, tilt=at.tilt if at else None)
        frames = RuleLayer(rig).render(look, ControlState(True, False, {}, 0.0), Masters(1.0, {}, 1.0, 0.0))
        return {u: bytes(f) for u, f in frames.items()}

    def send_lost_looks(self, link: Any) -> dict[int, str]:
        """The lost looks to the node, which passes them on to its receivers (firmware 0.5; older: nothing sent)."""
        from .node import protocol as p

        if link.node_fw is None or tuple(link.node_fw) < p.LOST_FW:
            return {}
        out = {}
        for u, frame in sorted(self.lost_frames().items())[:p.MAX_FALLBACKS]:
            code = link.set_lost(frame, u, timeout=2.0)
            out[u] = code.name.lower() if code is not None else "no answer"
        return out

    # ------------------------------------------------------------------ v19: our nodes need no setup

    def _hook_node(self, d: Any, nodes: Any) -> None:
        """Everything the app listens to on a node link (a rig output or one found on USB)."""
        d.link.health.expect(nodes)
        d.link.health.listeners.append(self._health_event)
        midi_bridge.attach(d.link, self.router.handle_mido)  # MIDI nodes -> the MIDI router
        d.link.on_message.append(self._din_out_watch)
        d.link.on_message.append(self._remember_watch)
        d.link.on_message.append(functools.partial(self._node_log, d))  # G3: the node's own log lines
        if hasattr(d.link.t, "present"):
            d.link.t.present = self._port_present  # G3: "gone from USB" when Windows removed it
        d.on_connect = self.setup_node

    # ------------------------------------------------------------------ G3: USB drops

    def _usb_log(self, d: dict[str, Any], what: str) -> None:
        """G3: every USB serial device that comes or goes, with the time, in the app log and the last 50 here."""
        if d.get("kind") != "serial":
            return
        ev = {"time": time.time(), "event": {"added": "arrive", "removed": "remove"}.get(what, what), "port": d.get("port"),
              "id": d.get("id"), "name": d.get("name"), "vid_pid": d.get("vid_pid"), "serial_number": d.get("serial_number")}
        self.usb_events.append(ev)
        log.info("usb %s %s %s %r SN %s", ev["event"], ev["port"], ev["vid_pid"] or "-", ev["name"],
                 ev["serial_number"] or "-")

    def _port_present(self, port: str) -> bool:
        if self.registry is None:
            return True
        return any(x.get("port") == port for x in self.registry.all() if x.get("kind") == "serial")

    def _node_log(self, d: Any, m: Any) -> None:
        """G3: a node's LOG line (firmware 'reset reason: BROWNOUT' at boot and after a port opens) into the app log;
        the reset reason is kept per port for node_health and the brownout alert."""
        from .node.protocol import Log

        if not isinstance(m, Log):
            return
        text = m.text.strip()
        port = getattr(d, "port", "?")
        if text.lower().startswith("reset reason:"):
            reason = text.split(":", 1)[1].strip().upper()
            was = self.node_resets.get(port)
            self.node_resets[port] = {"reason": reason, "time": time.time(), "mac": d.link.node_mac, "port": port}
            if was is None or was["reason"] != reason:
                (log.warning if reason in ("BROWNOUT", "PANIC", "WDT", "INT_WDT", "TASK_WDT") else log.info)(
                    "node on %s: reset reason %s", port, reason)
            return
        log.info("node on %s: %s", port, text)

    def usb_alerts(self) -> list[dict[str, Any]]:
        """G3: USB power saving on (start-up check), and a node reset by a brownout."""
        out: list[dict[str, Any]] = []
        pw = self.usb_power
        if pw is not None and pw.get("result") == "warn":
            out.append({"kind": "usb_power", "name": "USB power saving", "state": "warn",
                        "detail": f"{pw['detail']}. Fix: {pw['fix']}"})
        names = {m: n for m, n in self.engine.rig.nodes}
        for port, r in list(self.node_resets.items()):
            if r["reason"] == "BROWNOUT":
                who = names.get(r.get("mac") or "", "") or f"node on {port}"
                out.append({"kind": "node_reset", "name": who, "state": "warn",
                            "detail": f"{who} reset by a brownout: check USB power / hub (cable, a powered hub, "
                                      "another USB port)"})
        return out

    def check_usb_power(self) -> dict[str, Any]:
        from . import usbpower

        self.usb_power = r = usbpower.check()
        if r["result"] == "warn":
            log.warning("usb power check: %s", r["detail"])
        elif r["result"] != "skipped":
            log.info("usb power check: %s", r["detail"])
        return r

    def start_node_finder(self) -> None:
        """Open every 0.05 node on USB as an output, now and whenever one is plugged in (registry rescans)."""
        from .node import finder

        if self.registry is None:
            return
        self.registry.on_change.append(self._usb_log)  # G3
        for d in self.registry.all():
            if d.get("kind") == "serial":
                log.info("usb present %s %s %r SN %s", d.get("port"), d.get("vid_pid") or "-", d.get("name"),
                         d.get("serial_number") or "-")
        self.registry.on_change.append(self._usb_changed)
        for d in self.registry.all():
            if finder.is_candidate(d):
                self._usb_changed(d, "added")

    def _usb_changed(self, d: dict[str, Any], what: str) -> None:
        from .node import finder

        if not finder.is_candidate(d):
            return
        port = d["port"]
        if what == "removed":
            with self._node_lock:
                self.probe_failed.discard(d["id"])  # plugged in again: worth another try
                gone = [mac for mac, at in self.found_ports.items() if at == port]
            for mac in gone:
                self._drop_found(mac)
            return
        with self._node_lock:
            failed, found_ports = d["id"] in self.probe_failed, set(self.found_ports.values())
        if failed or finder.known_other(d, self.engine.rig.node_types):
            return  # v21: didn't answer last time, or a MIDI node / receiver the rig knows: not opened (no reset)
        rig_ports = {str(o.get("port") or "") for o in self.engine.rig.outputs}
        rig_devs = {str(o.get("device") or "") for o in self.engine.rig.outputs}
        if port in rig_ports or d["id"] in rig_devs or port in found_ports:
            return  # the rig's own output (an old `driver: node` entry or an interface): not opened twice
        known = finder.known_node(d, self.engine.rig.node_types)
        threading.Thread(target=self._probe_node, args=(port, d["id"], known), name=f"node-probe {port}",
                         daemon=True).start()

    def _probe_node(self, port: str, dev_id: str = "", known: bool = False) -> None:
        """#106: a MAIN node the rig lists (`nodes:`, type node) gets finder.KNOWN_PROBE_S to answer: opening its port
        reboots the Atom, and the link reopens the port and asks again until it does (NodeLink.check_handshake)."""
        from .node import finder

        try:
            drv = self.open_node(port)
        except Exception:  # noqa: BLE001 - busy or gone: the next plug-in tries again
            return
        try:
            mac = finder.probe(drv, timeout=finder.KNOWN_PROBE_S if known else finder.PROBE_S)
        except Exception:  # noqa: BLE001 - G3: never leave the port open (held) after a failed probe
            log.exception("probing %s for a node failed", port)
            try:
                drv.close()
            except Exception:  # noqa: BLE001
                pass
            with self._node_lock:
                if dev_id:
                    self.probe_failed.add(dev_id)
            return
        if mac is None and known:
            log.warning("node on %s (in the rig's nodes) didn't answer in %.0f s: unplug and replug it", port,
                        finder.KNOWN_PROBE_S)
        elif mac is not None:
            log.info("node %s found on %s: added as a node link output", mac, port)
        taken = {getattr(getattr(x, "link", None), "node_mac", None) for x in self.engine.drivers}
        with self._node_lock:  # check and claim together: two probes can't both add the same board
            refused = mac is None or mac in self.found_nodes or mac in taken
            if refused:
                if mac is None and dev_id:
                    self.probe_failed.add(dev_id)  # v21: not again until it's replugged
            elif mac is not None:
                self.found_nodes[mac] = drv
                self.found_ports[mac] = port
        if refused:
            drv.close()  # not a 0.05 node (a receiver / MIDI node on USB, other firmware) or already in use
            return
        self._hook_node(drv, self.engine.rig.nodes)
        with self.engine.lock:
            self.engine.drivers = [*self.engine.drivers, drv]
            self.engine.hint_drivers()
        threading.Thread(target=self.setup_node, args=(drv,), daemon=True).start()  # it said hello before the hook

    def _drop_found(self, mac: str) -> None:
        with self._node_lock:
            drv = self.found_nodes.pop(mac, None)
            self.found_ports.pop(mac, None)
        if drv is None:
            return
        with self.engine.lock:
            self.engine.drivers = [x for x in self.engine.drivers if x is not drv]
            self.engine.hint_drivers()
        try:
            drv.close()
        except Exception:  # noqa: BLE001 - unplugged: may not close cleanly
            pass

    NODE_TYPES = {"DMX_TX": "node", "DMX_RX": "receiver", "MIDI": "midi"}

    def _remember_watch(self, m: Any) -> None:
        """A board heard that the rig file doesn't list yet is remembered (written in one change a moment later;
        under gig lock it waits, shown as "not saved yet")."""
        from .node.protocol import Announce, Heartbeat

        hb = m.heartbeat if isinstance(m, Announce) else m if isinstance(m, Heartbeat) else None
        if hb is None:
            return
        mac = hb.mac_str
        if any(n[0] == mac for n in self.engine.rig.nodes):
            return
        e: dict[str, Any] = {"mac": mac, "name": hb.name, "type": self.NODE_TYPES.get(hb.node_type.name, "node")}
        if hb.node_type.name == "DMX_RX" and hb.universe is not None:
            e["universe"] = hb.universe
        with self._node_lock:
            if mac in self.forgotten or mac in self._remember:
                return
            self._remember[mac] = e
        t = threading.Timer(1.0, self.flush_remembered)
        t.daemon = True
        t.start()

    def flush_remembered(self) -> int:
        """Write the boards seen but not yet in the rig file (one backed-up change). Not under gig lock."""
        with self._lock:
            with self._node_lock:
                if not self._remember or self.gig_lock:
                    return 0
                todo, self._remember = self._remember, {}
            rig_name = self.names[0]
            try:
                with self.store.edit():  # read -> write: another rig edit can't be lost in between
                    data = self.store.read("rig", rig_name)
                    nodes = list(data.get("nodes") or [])
                    have = {str(n.get("mac", "")).upper() for n in nodes}
                    add = [e for mac, e in todo.items() if mac not in have]
                    if not add:
                        return 0
                    data["nodes"] = nodes + add
                    self.store.put("rig", rig_name, data, "remember " + ", ".join(e["name"] or e["mac"] for e in add))
                self.reload()
                return len(add)
            except Exception:  # noqa: BLE001 - a read-only project or a bad file: try again next sighting
                log.warning("couldn't remember nodes", exc_info=True)
                with self._node_lock:
                    self._remember.update(todo)
                return 0

    def _forgotten_list(self) -> list[str]:
        with self._node_lock:
            return sorted(self.forgotten)

    def forget_node(self, mac: str) -> dict[str, Any]:
        """Forget a board: off the rig file and the node list (its missing alert goes). Heard again this session it
        still works but isn't remembered again until the app restarts."""
        self.require_unlocked("forgetting a node")
        mac = mac.upper()
        rig_name = self.names[0]
        bid = None
        with self.store.edit():
            data = self.store.read("rig", rig_name)
            nodes = [n for n in data.get("nodes") or [] if str(n.get("mac", "")).upper() != mac]
            if len(nodes) != len(data.get("nodes") or []):
                data["nodes"] = nodes
                bid = self.store.put("rig", rig_name, data, f"forget node {mac}")
        with self._node_lock:
            self.forgotten.add(mac)
            self._remember.pop(mac, None)
        for d in self.engine.drivers:
            if isinstance(d, NodeSerialDriver):
                d.link.health.forget(mac)
        notes = self.reload() if bid else []
        return {"backup": bid, "notes": notes}

    def setup_node(self, driver: Any) -> dict[str, Any]:
        """A node connected or restarted: store the fallback looks, move it to the rig's radio
        channel, and note anything to fix (old firmware, development pairing key)."""
        from .node import protocol as p

        link = driver.link
        out: dict[str, Any] = {"at": time.time(), "fw": ".".join(map(str, link.node_fw or ())), "fallbacks": {},
                               "problems": []}
        if link.node_fw is not None and tuple(link.node_fw) < self.MIN_NODE_FW:
            out["problems"].append(f"node firmware {out['fw']} is older than this app expects "
                                   f"({'.'.join(map(str, self.MIN_NODE_FW))}): update it (firmware/README.md)")
        own = next((r.heartbeat.universe for r in link.health.records()
                    if r.heartbeat and r.heartbeat.node_type == p.NodeType.DMX_TX), 0) or 0
        frames = self.fallback_frames()
        universes = sorted(frames, key=lambda u: (u != own, u))[:p.MAX_FALLBACKS if link.v11 else 1]
        for u in universes:
            if not link.v11 and u != own:
                continue
            look = p.FallbackLook(hold_ms=2000, period_s=0, level=0, rgb_addr=[], base=frames[u])
            code = link.set_fallback(look, universe=u if link.v11 else None, timeout=2.0)
            out["fallbacks"][u] = code.name.lower() if code is not None else "no answer"
        skipped = [u for u in frames if u not in universes]
        if skipped:
            out["problems"].append(f"universes {skipped} have no fallback look (the node keeps {p.MAX_FALLBACKS})")
        out["lost"] = self.send_lost_looks(link)
        ch = self.engine.rig.radio_channel
        if ch is not None and link.v11:
            code = link.set_channel(ch, timeout=2.0)
            out["channel"] = ch if code == p.AckCode.OK else f"not set ({code.name.lower() if code else 'no answer'})"
        self.node_setup = out
        return out

    def node_problems(self) -> list[str]:
        out = list(self.node_setup.get("problems", []))
        for d in self.engine.drivers:
            if isinstance(d, NodeSerialDriver):
                st = d.link.stats.last_status
                if st is not None and st.dev_key:
                    out.append("node built with the development pairing key: set PAIRING_KEY for the gig")
                if st is not None and st.dmx_failed:
                    out.append("node's DMX output didn't start: check the Unit DMX wiring")
        return out

    DIN_OUT = ("off", "laptop", "nodes", "both")  # v18: a MIDI node's DIN OUT source (ASSIGN's universe byte)

    def _din_out_watch(self, m: Any) -> None:
        """v18: a MIDI node's heartbeat with a DIN OUT source other than the rig's (a new or reflashed node) gets
        the rig's, at most every 5 s per node, off the link's reader thread (the ASSIGN waits for its ACK)."""
        from .node.protocol import Heartbeat, NodeType

        if not isinstance(m, Heartbeat) or m.node_type != NodeType.MIDI or m.din_out is None:
            return
        if m.din_out.name.lower() == self.engine.rig.node_din.get(m.mac_str, "both"):
            return
        last = self._din_sync_at.get(m.mac_str, 0.0)
        if time.monotonic() - last < 5.0:
            return
        self._din_sync_at[m.mac_str] = time.monotonic()
        threading.Thread(target=self._sync_din_out, args=(m.mac_str,), daemon=True).start()

    def _sync_din_out(self, mac: str) -> None:
        """v18: a 0.4 MIDI node that reports a DIN OUT source other than the rig's is sent the rig's (as the radio
        channel is). Quietly skipped when there's no node link or the node is a 0.3 one."""
        from .node.protocol import NodeType, parse_mac

        for d in self.engine.drivers:
            if not isinstance(d, NodeSerialDriver):
                continue
            r = d.link.health.nodes.get(mac.upper())
            hb = r.heartbeat if r else None
            if hb is None or hb.node_type != NodeType.MIDI or hb.din_out is None:
                continue
            want = self.engine.rig.node_din.get(mac.upper(), "both")
            if hb.din_out.name.lower() != want:
                try:
                    d.link.assign(parse_mac(mac), self.DIN_OUT.index(want), r.name if r else "", timeout=0.5)
                except Exception:  # noqa: BLE001 - the next heartbeat tries again
                    log.warning("couldn't set DIN OUT on %s", mac)

    def set_din_out(self, mac: str, din_out: str) -> dict[str, Any]:
        """v18: where a MIDI node's DIN OUT takes MIDI from: laptop, nodes (the other MIDI nodes), both or off.
        Saved on the node in the rig file and sent to the node (it keeps it in flash)."""
        self.require_unlocked("setting a MIDI node's DIN OUT")
        if din_out not in self.DIN_OUT:
            raise ValueError("DIN OUT is laptop, nodes, both or off")
        rig_name = self.names[0]
        rec = next((r for r in self.nodes() if r.get("mac") == mac.upper()), None)
        with self.store.edit():  # read -> write: remembering a board meanwhile can't undo this
            data = self.store.read("rig", rig_name)
            nodes = list(data.get("nodes") or [])
            n = next((x for x in nodes if str(x.get("mac", "")).upper() == mac.upper()), None)
            if n is None:
                if rec is None or rec.get("type") != "MIDI":
                    raise ValueError(f"no MIDI node {mac}")
                n = {"mac": mac.upper(), "name": rec.get("name") or ""}
                nodes.append(n)
            if din_out == "both":
                n.pop("din_out", None)  # the default
            else:
                n["din_out"] = din_out
            data["nodes"] = nodes
            bid = self.store.put("rig", rig_name, data, f"DIN OUT {din_out} on MIDI node {n.get('name') or mac}")
        notes = self.reload()
        self._sync_din_out(mac)
        return {"backup": bid, "notes": notes}

    def assign_node(self, mac: str, universe: int, name: str) -> dict[str, Any]:
        """Name a board (and a receiver's universe). A MIDI node's universe byte is its DIN OUT source (v18), so
        renaming one leaves that alone. A remembered board's name in the rig file follows (v19)."""
        from .node.protocol import UNIVERSE_NONE, AckCode, parse_mac

        self.require_unlocked("naming nodes")
        row = next((n for n in self.nodes() if n.get("mac") == mac.upper()), None)
        if row is not None and row.get("type") == "MIDI":
            universe = UNIVERSE_NONE
        code, confirmed = self.node_link().assign_confirmed(parse_mac(mac), universe, name)
        if code != AckCode.OK:
            raise ValueError(f"node answered {code.name if code is not None else 'nothing'}")
        if row is not None and row.get("type") == "MIDI":
            self._rename_midi_port(f"{midi_bridge.PORT_PREFIX} {row.get('name') or mac.upper()[-5:]}",
                                   f"{midi_bridge.PORT_PREFIX} {name or mac.upper()[-5:]}")
        rig_name = self.names[0]
        with self.store.edit():
            data = self.store.read("rig", rig_name)
            n = next((x for x in data.get("nodes") or [] if str(x.get("mac", "")).upper() == mac.upper()), None)
            changed = n is not None and (n.get("name") != name
                                         or (row is not None and row.get("type") == "DMX_RX" and n.get("universe") != universe))
            if n is not None and changed:
                n["name"] = name
                if row and row.get("type") == "DMX_RX":
                    n["universe"] = universe
                self.store.put("rig", rig_name, data, f"name node {name or mac}")
        if changed:
            self.reload()
        return {"ok": True, "confirmed": confirmed}

    def _rename_midi_port(self, old: str, new: str) -> None:
        """v19: a MIDI node's port is "0.05 MIDI <name>": inputs that name it follow the board when it's renamed."""
        if old.lower() == new.lower():
            return
        data = self.store.read("inputs")
        hit = False
        for dev in (data.get("devices") or {}).values():
            if not isinstance(dev, dict):
                continue
            items = [dev, *[i for i in (dev.get("inputs") or {}).values() if isinstance(i, dict)]]
            for x in items:
                if str(x.get("port") or "").lower() == old.lower():
                    x["port"] = new
                    hit = True
        if hit:
            self.store.put("inputs", "", data, f"inputs follow {old} -> {new}")

    def replace_node(self, old_mac: str, new_mac: str) -> dict[str, Any]:
        """A node or receiver died and a spare is in: give the spare the dead one's name and
        universe, and put its MAC in the rig in place of the old one."""
        self.require_unlocked("replacing a node")
        link = self.node_link()
        recs = {r.mac: r for r in link.health.records()}
        old, new = recs.get(old_mac.upper()), recs.get(new_mac.upper())
        if old is None:
            raise ValueError(f"no node {old_mac}")
        if new is None or new.heartbeat is None:
            raise ValueError(f"{new_mac} isn't heard: switch the spare on first")
        if old.heartbeat and new.heartbeat.node_type != old.heartbeat.node_type:
            raise ValueError("the spare is a different kind of board")
        name = old.name
        if not name:
            raise ValueError("the old node has no name to pass on")
        universe = old.heartbeat.universe if old.heartbeat and old.heartbeat.universe is not None else 0
        result = self.assign_node(new_mac, universe, name)
        rig_name = self.names[0]
        data = self.store.read("rig", rig_name)
        nodes = [n for n in data.get("nodes") or [] if str(n.get("mac", "")).upper() != old_mac.upper()]
        nodes.append({"mac": new_mac.upper(), "name": name})
        data["nodes"] = nodes
        self.store.put("rig", rig_name, data, f"replace node {name}: {old_mac} -> {new_mac}")
        with link.health._lock:
            link.health.nodes.pop(old_mac.upper(), None)
        self.reload()
        return {**result, "name": name, "universe": universe}

    def set_radio_channel(self, channel: int) -> dict[str, Any]:
        from .node.protocol import AckCode

        self.require_unlocked("changing the radio channel")
        link = self.node_link()
        if not link.v11:
            raise ValueError("the node's firmware can't change channel: update it to 0.2")
        rig_name = self.names[0]
        data = self.store.read("rig", rig_name)
        data["radio_channel"] = int(channel)
        self.store.put("rig", rig_name, data, f"radio channel {channel}")  # checked (1-13) like any edit
        self.reload()
        code = link.set_channel(int(channel), timeout=2.0)
        if code != AckCode.OK:
            raise ValueError(f"node answered {code.name if code is not None else 'nothing'}")
        return {"ok": True, "channel": int(channel)}

    def node_driver(self) -> Any:
        for d in self.engine.drivers:
            if isinstance(d, NodeSerialDriver):
                return d
        raise ValueError("no 0.05 node output in this rig")

    def node_link(self) -> Any:
        for d in self.engine.drivers:
            if isinstance(d, NodeSerialDriver):
                return d.link
        raise ValueError("no 0.05 node output in this rig")

    # ------------------------------------------------------------------ status bar

    def note_client(self, name: str, call: str | None = None) -> None:
        """A local client (the Claude MCP server) checked in or made a call."""
        now = time.time()
        c = self.clients.setdefault(name, {"first": now, "last": now, "calls": 0, "last_call": None, "last_call_at": None})
        c["last"] = now
        if call:
            c["calls"] += 1
            c["last_call"], c["last_call_at"] = call, now

    # ------------------------------------------------------------------ Connect to Claude (Setup page)

    def claude_shows(self) -> Path:
        """What Claude's tools open: the .dms show file when running one, else the show folder."""
        return Path(self.project.dms) if self.project is not None else Path(self.files.root)

    def claude_status(self, fresh: bool = False) -> dict[str, Any]:
        """Each Claude app on this computer and whether it has the 0.05 tools for this show; cached
        30 s (the status bar asks often), fresh after Connect / Disconnect."""
        from . import claude_setup

        now = time.time()
        cached = getattr(self, "_claude_status", None)
        if not fresh and cached is not None and now - cached[0] < 30:
            st = cached[1]
        else:
            st = claude_setup.status(self.claude_shows())
            self._claude_status = (now, st)
        c = self.clients.get("claude")
        return {**st, "last_seen": c["last"] if c else None, "last_call": c["last_call"] if c else None,
                "calls": c["calls"] if c else 0}

    def claude_connect(self, connect: bool = True) -> dict[str, Any]:
        from . import claude_setup

        changed = claude_setup.connect(self.claude_shows()) if connect else claude_setup.disconnect()
        return {"ok": True, "changed": changed, "status": self.claude_status(fresh=True)}

    def engine_fps(self) -> float:
        start, frames0, rate = self._fps
        now = time.monotonic()
        if now - start >= 1.0:
            rate = (self.engine.frames_sent - frames0) / (now - start)
            self._fps = (now, self.engine.frames_sent, rate)
        return rate

    # ------------------------------------------------------------------ devices (v4)

    def devices_view(self) -> dict[str, Any]:
        """Devices plugged in now, what each is used for, configured ones that are missing, new ones."""
        rig = self.engine.rig
        found = self.registry.all() if self.registry is not None else []
        with self._node_lock:
            found_ports = dict(self.found_ports)
        ids = {d["id"] for d in found}
        # A receiver or MIDI node plugged into USB (power, flashing) is a radio node, not a DMX output: it is
        # already in the rig by its pairing key, so it is never offered as a new interface. Only the node
        # itself (DMX_TX) sends DMX over USB.
        # v19: every 0.05 board on USB (the node, found by MAC; a receiver or MIDI node on USB for power or
        # flashing; an ESP32 board that didn't answer) is listed with the nodes, never offered as an interface.
        from .node import finder

        radio = {n["mac"]: n for n in self.nodes() if n.get("mac")}
        rows, new, node_ports = [], [], []
        for d in found:
            use: dict[str, Any] | None = None
            on_usb = radio.get(str(d.get("serial_number") or "").upper()) if d["kind"] == "serial" else None
            if on_usb is None and d["kind"] == "serial":
                on_usb = next((radio.get(m) or {"mac": m, "name": "", "type": "DMX_TX"}
                               for m, at in found_ports.items() if at == d["port"]), None)
            if on_usb is not None or finder.is_candidate(d):
                # #106: a node found on USB is a live node link output (v19: no rig entry needed); say so
                found_mac = next((m for m, at in found_ports.items() if at == d["port"]), None)
                node_use = {"driver": "node", "found": True, "mac": found_mac} if found_mac else None
                node_ports.append({**d, "use": node_use, "alias": None, "radio_node": None if on_usb is None else
                                   {"mac": on_usb["mac"], "name": on_usb["name"], "type": on_usb["type"]}})
                continue
            if d["kind"] == "serial":
                for i, o in enumerate(rig.outputs):
                    if o.get("device") == d["id"] or (not o.get("device") and o.get("port") == d["port"]):
                        use = {"output": i, "universe": o.get("universe"), "driver": o["driver"], "alias": o.get("alias")}
                        break
                if use is None and d.get("driver"):
                    new.append(d)
            elif d["kind"] == "midi_in":
                hit = next((w for w in rig.midi_inputs if w.lower() in d["port"].lower()), None)
                if hit is not None or not rig.midi_inputs:
                    use = {"midi_in": True, "alias": rig.midi_aliases.get(hit or "") or None}
                else:
                    new.append(d)
            else:
                mo = [x for x in rig.midi_outputs if x["device"] == d["id"]]
                if mo:
                    use = {"midi_out": True, "alias": mo[0].get("alias")}
            rows.append({**d, "use": use, "alias": (use or {}).get("alias") or None})
        missing = [{"output": i, "device": o["device"], "alias": o.get("alias"), "label": device_label(o["device"]),
                    "universe": o.get("universe")}
                   for i, o in enumerate(rig.outputs) if o.get("device") and o["device"] not in ids]
        missing += [{"midi_out": True, "device": o["device"], "alias": o.get("alias"), "label": device_label(o["device"])}
                    for o in rig.midi_outputs if o["device"] not in ids]
        ports_in = [d["port"].lower() for d in found if d["kind"] == "midi_in"]
        missing += [{"midi_in": True, "device": f"midi-in:{n}", "alias": a, "label": n}
                    for n, a in rig.midi_aliases.items() if not any(n.lower() in p for p in ports_in)]
        return {"devices": rows, "missing": missing if self.registry is not None else [], "new": new,
                "node_ports": node_ports, "scanning": self.registry is not None,
                "nodes": [n for n in self.nodes() if n.get("mac")]}  # v19: our boards, apart from the interfaces

    def rebuild_outputs(self, outputs: list[dict[str, Any]]) -> list[str]:
        """Swap the DMX outputs for these, live: new drivers open first, then take over between frames,
        then the old ones close. The simulator's outputs (not made from the rig) are left alone."""
        from .cli import resolve_output
        from .output import make_driver

        if any(d.cfg is None for d in self.engine.drivers):
            return ["simulator: outputs aren't rebuilt (no hardware)"]
        new = []
        try:
            for o in outputs:
                new.append(make_driver(resolve_output(o, self.registry) if self.registry is not None else dict(o)))
        except Exception as e:
            for d in new:
                d.close()
            raise ValueError(f"outputs not changed: {e}") from e
        for d in new:
            if isinstance(d, NodeSerialDriver):
                self._hook_node(d, self.engine.rig.nodes)
        with self._node_lock:
            found = list(self.found_nodes.values())  # v19: nodes found on USB stay; they aren't rig outputs
        with self.engine.lock:
            old, self.engine.drivers = self.engine.drivers, new + found
            self.engine.hint_drivers()
        for d in [d for d in old if d not in found]:
            try:
                d.close()
            except Exception:  # noqa: BLE001 - an unplugged port may not close cleanly
                log.debug("closing an old output failed", exc_info=True)
        self.engine.output()  # the new outputs get a frame now, not on the next tick
        self.output_health = {}
        self._health_wake.set()
        return [f"outputs rebuilt: {len(new)} live"]

    def replace_device(self, missing: str, use: str) -> dict[str, Any]:
        """Mid-gig recovery: a configured interface has gone (missing), use this plugged-in one instead.
        Same universe, alias and settings; allowed under gig lock (only this change)."""
        rig_name = self.names[0]
        data = self.store.read("rig", rig_name)
        d = self.registry.get(use) if self.registry is not None else None
        if d is None:
            raise ValueError(f"{use} isn't plugged in")
        changed = False
        for o in data.get("outputs") or []:
            if o.get("device") == missing:
                if use.startswith("usb:"):
                    o["device"] = use
                else:  # no serial number: it can only be kept by its port
                    o.pop("device", None)
                o["port"] = d["port"]
                if d.get("driver") in ("usb_dmx_open", "usb_dmx_pro") and o.get("driver") in ("usb_dmx_open", "usb_dmx_pro"):
                    o["driver"] = d["driver"]  # an Open DMX standing in for a Pro (or the other way)
                changed = True
        ins = data.get("midi_inputs") or []
        for i, x in enumerate(ins):
            if isinstance(x, dict) and x.get("device") == missing and use.startswith("midi-in:"):
                ins[i] = {**x, "device": use}
                changed = True
        outs = data.get("midi_outputs") or []
        for x in outs:
            if x.get("device") == missing and use.startswith("midi-out:"):
                x["device"] = use
                changed = True
        if not changed:
            raise ValueError(f"nothing in rig {rig_name} uses {missing}")
        with self.store.recovery():
            bid = self.store.put("rig", rig_name, data, f"use {d['name']} instead of {missing}")
        notes = self.reload()
        return {"backup": bid, "notes": notes}

    def set_device(self, dev_id: str, alias: str | None = None, universe: int | None = None, driver: str | None = None,
                   use: bool = True, din_out: str | None = None) -> dict[str, Any]:
        """Name a device and say what it's for: a USB interface sends a universe; a MIDI input is opened
        (role comes from its named inputs); a MIDI output is used for feedback / test sends."""
        rig_name = self.names[0]
        data = self.store.read("rig", rig_name)
        d = self.registry.get(dev_id) if self.registry is not None else None
        if dev_id.startswith(("usb:", "port:")):
            outs = list(data.get("outputs") or [])
            idx = next((i for i, o in enumerate(outs) if o.get("device") == dev_id
                        or (d and not o.get("device") and o.get("port") == d["port"])), None)
            if idx is None:
                if not use:
                    raise ValueError(f"{dev_id} isn't used by an output")
                outs.append({"driver": driver or (d or {}).get("driver") or "usb_dmx_open", "universe": 0})
                idx = len(outs) - 1
            o = dict(outs[idx])
            if dev_id.startswith("usb:"):
                o["device"] = dev_id
            if d:
                o["port"] = d["port"]
            for k, v in (("alias", alias), ("universe", universe), ("driver", driver)):
                if v not in (None, ""):
                    o[k] = v
            if use:
                outs[idx] = o
            else:
                outs.pop(idx)
            data["outputs"] = outs
        elif dev_id.startswith("midi-in:"):
            base = dev_id.split(":", 1)[1]
            ins = [x for x in (data.get("midi_inputs") or []) if not (
                (isinstance(x, dict) and x.get("device") == dev_id) or (isinstance(x, str) and x.lower() == base.lower()))]
            if use:
                ins.append({"device": dev_id, **({"alias": alias} if alias else {})})
            data["midi_inputs"] = ins
        elif dev_id.startswith("midi-out:"):
            outs = [x for x in (data.get("midi_outputs") or []) if x.get("device") != dev_id]
            if use:
                outs.append({"device": dev_id, **({"alias": alias} if alias else {})})
            data["midi_outputs"] = outs
        elif dev_id.startswith("node:"):  # v18: a MIDI node's DIN OUT source; v19: name (alias) and universe too
            mac = dev_id.split(":", 1)[1].upper()
            if not (din_out or alias is not None or universe is not None):
                raise ValueError("a node takes alias (its name), universe (a receiver) or din_out (a MIDI node)")
            out: dict[str, Any] = {}
            if alias is not None or universe is not None:
                row = next((n for n in self.nodes() if n.get("mac") == mac), None)
                if row is None:
                    raise ValueError(f"no node {mac} heard")
                out = self.assign_node(mac, universe if universe is not None else (row.get("universe") or 0),
                                       alias if alias is not None else (row.get("name") or ""))
            if din_out:
                out = {**out, **self.set_din_out(mac, din_out)}
            return out
        else:
            raise ValueError("a device id is usb:VID:PID:SERIAL, port:COM3, midi-in:<name>, midi-out:<name> or node:<MAC>")
        bid = self.store.put("rig", rig_name, data, f"device {alias or dev_id} on rig {rig_name}")
        notes = self.reload()
        return {"backup": bid, "notes": notes}

    # ------------------------------------------------------------------ routing (v4)

    def routing(self) -> dict[str, Any]:
        """Which universe goes out which interface, with live stats from what each one really sent."""
        from .rig import routing_problems

        rig = self.engine.rig
        used = sorted(set(rig.universes)) if rig.fixtures else []
        rows: list[dict[str, Any]] = []
        for i, d in enumerate(self.engine.drivers):
            st = d.state()
            cfg = d.cfg or {}
            for u in used or [0]:
                if not d.carries(u):
                    continue
                w = d.wire.stats(u)
                st_d = d.status()
                kind = "node link" if isinstance(d, NodeSerialDriver) else "wired"
                mac = getattr(getattr(d, "link", None), "node_mac", None)
                rows.append({"universe": u, "output": i, "kind": kind,
                             "path": "node" if kind == "node link" else "interface",  # v19: which way it goes out
                             "found_on_usb": mac in self.found_nodes if mac else False, "node_mac": mac,
                             "interface": cfg.get("alias") or st["name"], "driver": cfg.get("driver", d.name),
                             "port": cfg.get("port") or getattr(d, "port", None), "device": cfg.get("device"),
                             "state": st["state"], "detail": st["detail"],
                             "packets": st_d.get("packets", st_d.get("frames")), "errors": st_d.get("errors", 0),
                             "timing": st_d.get("timing"), "checks": self._health_summary(i), **w})
        for n in self.nodes():
            if n.get("mac"):
                rows.append({"universe": n.get("universe"), "output": None, "kind": "node",
                             "interface": n["name"] or n["mac"],
                             "driver": "node", "mac": n["mac"], "state": n["state"], "detail": f"rssi {n.get('rssi')}",
                             "packets": None, "errors": None, "fps": None, "frames": None, "jitter_ms": None,
                             "last_frame_age_ms": n.get("last_data_age_ms"), "all_zero": None})
        paths: dict[Any, set[str]] = {}
        for r in rows:
            if r.get("output") is not None:
                paths.setdefault(r["universe"], set()).add(r["path"])
        for r in rows:  # v19: the same universe on an interface and a node is allowed: a wired backup
            r["wired_backup"] = r.get("output") is not None and paths.get(r["universe"]) == {"node", "interface"}
        return {"universes": used, "rows": rows, "problems": routing_problems(rig)}

    # ------------------------------------------------------------------ haze settings (v4)

    def haze_settings(self, changes: dict[str, Any], save: bool, source: str = "ui") -> dict[str, Any]:
        """Haze settings panel: `changes` over the running rig's `haze:` block. save=False tries them live
        (not written, reverts on the next reload); save=True writes the rig file. Rule 5 is untouched:
        this edits the haze controller only.

        G4 (gig 18/12/2026: Auto ran 60 s every 60.2 s): a change that makes an Auto pulse (or an Auto preset) run
        half its interval or more is refused unless it carries `confirm_long_pulse: true`, saved as `long_pulse_ok`.
        A rig that already has one isn't refused for other changes (its alert says so; `rig.haze_change`). Every save
        is logged with who made it."""
        from .rig import haze_change

        rig_name = self.names[0]
        changes = dict(changes or {})
        data = self.store.read("rig", rig_name)
        try:
            block, cfg = haze_change(dict(data.get("haze") or {}), changes)
        except ConfigError as e:
            raise ValueError(str(e)) from e
        confirm = changes.pop("confirm_long_pulse", False)
        if set(changes) & {"pulse_level", "pulse_on_s", "pulse_every_s", "boost_level", "boost_s"}:
            self.engine.haze.preset = None  # v12.1: Auto settings set by hand replace the preset in use
        log.info("haze settings %s (%s) on rig %s: %s", "saved" if save else "tried", source, rig_name,
                 {**changes, **({"long_pulse_ok": True} if confirm else {})})
        if save:
            data["haze"] = block
            bid = self.store.put("rig", rig_name, data, f"haze settings for rig {rig_name} ({source})")
            self.reload()
            return {"backup": bid, "settings": cfg.to_dict(), "rig": rig_name}
        self.engine.haze_settings(cfg, source=source)
        return {"applied": True, "settings": cfg.to_dict(), "rig": rig_name}

    def haze_machine_info(self) -> dict[str, Any]:
        """G1: the haze machine (the chosen one, else the first haze fixture), its type and mode (1ch / 2ch), and the
        haze types it can be (the show's own, then built-ins like the Antari Z-350 not in the show yet)."""
        from .fixtypes import BUILTIN

        e = self.engine
        p = e.rig.patch
        hz = [f for f in p.fixtures.values() if f.type.kind == Kind.HAZE]
        m = p.fixtures.get(e.rig.haze.machine or "") or (hz[0] if hz else None)
        types: list[dict[str, Any]] = [{"key": k, "name": t.name, "mode": t.haze_mode} for k, t in p.types.items()
                                       if t.kind == Kind.HAZE]
        types += [{"key": k, "name": d["name"], "mode": "2ch" if "haze_fan" in d["channels"] else "1ch", "builtin": True}
                  for k, d in BUILTIN.items() if k not in p.types]
        n = len(m.type.channels) if m else 0
        return {"machine_id": m.id if m else None, "machine_type": m.type.key if m else None,
                "machine_mode": m.type.haze_mode if m else None, "machine_types": types,
                # G12: the Haze page header (machine · channels · address)
                "machine_name": m.type.name if m else None, "machine_channels": n,
                "machine_address": (f"U{m.universe} " if m and len(set(e.rig.universes)) > 1 else "")
                + (f"DMX {m.address}" + (f"–{m.address + n - 1}" if n > 1 else "") if m else "")}

    def haze_machine(self, fixture: str | None = None, type_key: str | None = None, mode: str | None = None) -> dict[str, Any]:
        """G1 (Perform › Haze › Machine, Fixtures › Fixture types): change the haze machine's fixture type (a built-in
        like the Antari Z-350 is added to fixtures.yaml first) and / or a haze type's mode: 1ch (output) or 2ch
        (output + fan; the next DMX channel must be free - an overlap is refused naming the light). Backed up;
        gig-locked. Only the haze type changes: scenes and shows never write either channel (rule 5)."""
        from .fixtypes import BUILTIN, builtin, haze_channels

        if mode not in (None, "1ch", "2ch"):
            raise ValueError("haze mode is 1ch or 2ch")
        with self.store.edit():
            data = self.store.read("fixtures", "fixtures")
            types = data.setdefault("types", {})
            fxs = data.get("fixtures") or []
            fid = fixture or self.haze_machine_info()["machine_id"]
            f = next((x for x in fxs if isinstance(x, dict) and x.get("id") == fid), None)
            if f is None:
                raise ValueError(f"no haze fixture {fid!r}")
            what = []
            if type_key and type_key != f.get("type"):
                if type_key not in types:
                    if type_key not in BUILTIN:
                        raise ValueError(f"no fixture type {type_key!r}")
                    types[type_key] = builtin(type_key)
                if (types[type_key] or {}).get("kind") != "haze":
                    raise ValueError(f"{type_key} isn't a haze type")
                f["type"] = type_key
                what.append(f"type {type_key}")
            key = type_key or str(f.get("type"))
            if mode:
                t = dict(types[key])
                new = haze_channels(mode, list(t.get("channels") or []))
                if new != t.get("channels"):
                    t["channels"] = new
                    if mode == "1ch":
                        t.pop("fan_dmx", None)
                    types[key] = t
                    what.append(f"{key} {mode}")
            if not what:
                return {"ok": True, "changed": False, **self.haze_machine_info()}
            try:
                from .fixtures import parse_patch

                parse_patch(data)  # an overlap (2 ch needs the next channel free) is refused before anything is written
            except ConfigError as e:
                raise ValueError(str(e)) from e
            bid = self.store.put("fixtures", "fixtures", data, f"haze machine {fid}: {', '.join(what)}")
        log.info("haze machine %s: %s", fid, ", ".join(what))
        self.reload()
        return {"ok": True, "changed": True, "backup": bid, **self.haze_machine_info()}

    def _haze_today(self, session_s: float) -> float:
        """v12.1: the machine's on-time today (earlier sessions kept in app data, plus this one), saved every 30 s."""
        import datetime
        import json as _json

        day = datetime.date.today().isoformat()
        p = self._haze_day_path
        if not self._haze_day and p is not None and p.exists():
            try:
                self._haze_day = {k: float(v) for k, v in _json.loads(p.read_text(encoding="utf-8")).items()}
            except (OSError, ValueError):
                self._haze_day = {}
            self._haze_day_base = self._haze_day.get(day, 0.0)
        base = getattr(self, "_haze_day_base", self._haze_day.get(day, 0.0))
        total = base + session_s
        now = time.monotonic()
        if p is not None and now - self._haze_day_saved[0] > 30 and session_s != self._haze_day_saved[1]:
            self._haze_day = {day: total}  # only today is kept
            try:
                write_atomic(p, _json.dumps(self._haze_day))
            except OSError:
                pass
            self._haze_day_saved = (now, session_s)
        return round(total, 1)

    def haze_save_preset(self, name: str, update: bool = False) -> dict[str, Any]:
        """v12.1: Save current as... (a new Auto preset from what's set now) or Update preset (the one in use, or
        `name`). The rig's presets (the starters when it has none) with this one added / replaced; backed up."""
        name = (name or "").strip()
        if not name:
            raise ValueError("a preset needs a name")
        h = self.engine.haze
        c = h.cfg
        new = {"name": name, "mode": "pulse", "pulse_level": round(h.pulse_level * 100, 1), "pulse_on_s": c.pulse_on_s,
               "pulse_every_s": c.pulse_every_s,
               "boost_level": round(c.boost_level * 100, 1), "boost_s": c.boost_s}
        presets = [preset_out(p) for p in h.presets]
        names = [p["name"] for p in presets]
        if name in names:
            if not update:
                raise ValueError(f"there's already a haze preset called {name!r}: use Update preset, or another name")
            presets[names.index(name)] = new
        elif update:
            raise ValueError(f"no haze preset {name!r} to update")
        else:
            presets.append(new)
        out = self.haze_settings({"presets": presets}, True)
        self.engine.haze_preset(name)  # it's the one in use now (not modified)
        return out

    def haze_revert(self) -> dict[str, Any]:
        """Back to the saved haze settings (undo the live tries)."""
        self.engine.haze_settings(self.engine.rig.haze)
        return {"settings": self.engine.rig.haze.to_dict(), "rig": self.names[0]}

    def haze_test(self, mode: str) -> float:
        self.require_unlocked("testing the haze")
        return self.engine.haze_test(mode)

    # ------------------------------------------------------------------ Monitor page (v4)

    def channel_names(self, universe: int) -> dict[int, str]:
        """Channel number (1-512) -> 'bar_2 red px5' for the lights patched on a universe."""
        out: dict[int, str] = {}
        for f in self.engine.rig.patch.fixtures.values():
            if f.universe != universe:
                continue
            for ch in f.type.channels:
                px = f" px{ch.pixel + 1}" if ch.pixel is not None else ""
                out[f.address + ch.offset] = f"{f.id} {ch.role}{px}"
        return out

    def monitor_status(self) -> dict[str, Any]:
        """MIDI ports in and out with their state, hit and clock rates, the autopilot's energy."""
        ins = self.midi_inputs.status() if self.midi_inputs is not None else []
        outs = self.midi_outputs.status() if self.midi_outputs is not None else []
        aliases = self.engine.rig.midi_aliases
        now = self.engine.clock()
        last_in: dict[str, float] = {}
        for e in self.monitor.query(200):
            last_in[e.port] = e.time
        return {"midi_in": [{**m, "alias": aliases.get(m["name"]), "last": last_in.get(m.get("port") or "")} for m in ins],
                "midi_in_sim": self.midi_inputs is None, "midi_out": outs, "midi_out_ports": self.midi_out_ports(),
                "rates": self.monitor.rates(), "energy": round(self.autopilot.energy.level(now), 3)}

    def monitor_midi(self, direction: str = "in", n: int = 200, since: int = 0, port: str | None = None,
                     channel: int | None = None, kind: str | None = None, unmapped: bool = False) -> list[dict[str, Any]]:
        from dataclasses import asdict

        mon = self.monitor if direction != "out" else self.midi_out_monitor
        rows = [asdict(e) for e in mon.query(n, port, channel, kind, unmapped, since)]
        if direction != "out":  # v12: each message's Seen list group colour (None = no group)
            for r in rows:
                r["colour"] = self.seen_colour(r["port"], r["type"], r["channel"], r["number"])
        return rows

    def seen_colour(self, port: str, kind: str, channel: int, number: int) -> str | None:
        """v12: the colour of the Seen list group a message belongs to (rules, by hand or a drum role), else None."""
        from .midi.seen import fold, row_id

        address = kind[4:] if kind.startswith("osc ") else ""
        typ = "osc" if address else fold(kind)
        rid = row_id(port, typ, channel, number, address)
        row = self.seen.rows.get(rid) or {"port": port, "type": typ, "channel": channel, "number": number}
        gid = self.seen.group_of(rid, row)
        g = self.seen.doc["groups"].get(gid)
        return g["colour"] if g else None

    def input_colours(self) -> dict[str, str]:
        """v12.1: each named input's Seen list group colour - the group of a row heard for it (kit page, MIDI map)."""
        out: dict[str, str] = {}
        groups = self.seen.doc["groups"]
        for rid, r in sorted(self.seen.rows.items(), key=lambda x: x[1].get("last", 0)):
            g = groups.get(self.seen.group_of(rid, r))
            if g is None:
                continue
            for i in self.router.inputs.match(r["type"], r["channel"], r["number"], r["port"], address=r.get("address", "")):
                out[i.id] = g["colour"]
        return out

    def midi_send(self, port: str, kind: str, channel: int, number: int, value: int = 0) -> str:
        self.require_unlocked("a MIDI test send")
        sent = self._midi_out(port, kind, channel, number, value, "test send")
        if kind == "note_on" and value:  # v18 Send test: the note off follows 300 ms later
            def note_off() -> None:
                try:
                    self._midi_out(port, "note_off", channel, number, 0, "test send")
                except (ValueError, OSError) as e:  # the port went (or MIDI out was switched off) in those 300 ms
                    log.warning("MIDI test send: note off not sent: %s", e)

            t = threading.Timer(0.3, note_off)
            t.daemon = True  # never keeps the app open on exit
            t.start()
        return sent

    def _midi_out(self, port: str, kind: str, channel: int, number: int, value: int, why: str) -> str:
        """Send one MIDI message (logged on Monitor > MIDI out) and remember it for the loop guard."""
        if self.midi_outputs is None:
            raise ValueError("no MIDI outputs are set up (Setup > Plugged in: tick MIDI out on a port)")
        sent = str(self.midi_outputs.send(port, kind, channel, number, value, why))
        self.midi_echo.sent(sent, kind, channel, number, value)
        return sent

    def midi_out_ports(self) -> list[dict[str, Any]]:
        """v10: the MIDI outputs set up in Setup (rig `midi_outputs`), by alias, and whether each is plugged in.
        v19: "0.05 MIDI Out" is offered, ticked or not, while a 0.4 node is connected and the switch is on."""
        out = []
        for o in self.engine.rig.midi_outputs:
            frag = str(o["device"]).split(":", 1)[-1]
            if frag == midi_bridge.OUT_PORT and not self.engine.rig.node_midi_out:
                continue
            out.append({"alias": str(o.get("alias") or frag), "name": frag, "connected": self._midi_plugged(frag)})
        from .midi.outputs import VIRTUAL

        node_there = midi_bridge.OUT_PORT in VIRTUAL and VIRTUAL[midi_bridge.OUT_PORT]() is not None  # off: None
        if node_there and not any(x["name"] == midi_bridge.OUT_PORT for x in out):  # a 0.4 node is connected
            out.append({"alias": midi_bridge.OUT_PORT, "name": midi_bridge.OUT_PORT,
                        "connected": self._midi_plugged(midi_bridge.OUT_PORT)})
        return out

    def midi_out_wanted(self, rig: Any) -> list[str]:
        """The MIDI outputs to open: the rig's, and (switch on) the nodes' radio out without ticking it (v19)."""
        names = [str(o["device"]).split(":", 1)[-1] for o in rig.midi_outputs]
        if rig.node_midi_out and midi_bridge.OUT_PORT not in names:
            names.append(midi_bridge.OUT_PORT)
        return names

    def set_node_midi_out(self, on: bool) -> dict[str, Any]:
        """v19: laptop MIDI out to the nodes on / off (per rig). Off: "0.05 MIDI Out" isn't offered and nothing is
        sent to it (mapped sends say "off in Setup", no alert); node-to-node MIDI and MIDI in are unaffected."""
        self.require_unlocked("the laptop MIDI out switch")
        rig_name = self.names[0]
        with self.store.edit():
            data = self.store.read("rig", rig_name)
            if on:
                data.pop("node_midi_out", None)  # the default
            else:
                data["node_midi_out"] = False
            bid = self.store.put("rig", rig_name, data, f"laptop MIDI out to the nodes {'on' if on else 'off'}")
        return {"backup": bid, "notes": self.reload()}

    def _midi_port(self, port: str) -> str:
        """An Override message's port (an output alias, or part of a port name) -> the port-name fragment."""
        for o in self.engine.rig.midi_outputs:
            frag = str(o["device"]).split(":", 1)[-1]
            if port.lower() in (str(o.get("alias") or "").lower(), frag.lower()):
                return frag
        return port

    def _midi_plugged(self, frag: str) -> bool:
        mo = self.midi_outputs
        return mo is not None and bool(mo.plugged(frag))

    def _send_midi(self, msgs: list[tuple[MidiPart, str, int]], why: str) -> list[str]:
        """Send Override MIDI in order; a port that isn't plugged in is skipped with a warning (the lighting
        part of the button still happens)."""
        warn: list[str] = []
        for p, kind, value in msgs:
            frag = self._midi_port(p.port)
            if frag.lower() == midi_bridge.OUT_PORT.lower() and not self.engine.rig.node_midi_out:
                self.midi_out_monitor.add(MonitorEntry(time.time(), midi_bridge.OUT_PORT, p.channel, kind, p.number, value,
                                                       f"not sent: off in Setup ({why})", direction="out"))
                continue  # v19: switched off on purpose: a note on Monitor, not a warning
            if not self._midi_plugged(frag):
                w = (f"MIDI out {p.port!r} isn't plugged in" if self.midi_outputs is not None
                     else "no MIDI outputs are set up (Setup > Plugged in: tick MIDI out on a port)")
                if w not in warn:
                    warn.append(w)
                continue
            try:
                self._midi_out(frag, kind, p.channel, p.number, value, why)
            except (ValueError, OSError) as e:  # unplugged mid-send
                warn.append(f"MIDI out {p.port!r}: {e}")
        return warn

    def _send_fader_midi(self, key: str, parts: list[MidiPart], level: float) -> None:
        msgs = [(p, "control_change", fader_value(p, level)) for p in parts]
        last = self._fader_last.setdefault(key, {})
        todo = [m for i, m in enumerate(msgs) if last.get(i) != m[2]]  # the same value isn't sent again
        for i, m in enumerate(msgs):
            last[i] = m[2]
        warn = self._send_midi(todo, f"Override {key}")
        if warn:
            self._busk_warn.text = "; ".join(warn)

    @property
    def busk_warning(self) -> str:
        """v10: this thread's last Override press's MIDI warning (a port not plugged in), for the page."""
        return str(getattr(self._busk_warn, "text", ""))

    # ------------------------------------------------------------------ v21 MIDI out gear (outputs.yaml)

    def _expand(self, parts: list[MidiPart], count: bool = False) -> list[MidiPart]:
        """Parts with `{send: gear.msg}` replaced by the stored message (looked up now, so an edited message is
        what goes). `count`: a press, so each message's count tonight / last sent goes up."""
        if not any(p.type == "send" for p in parts):
            return parts
        if count:
            now = time.time()
            with self._gear_lock:
                for p in parts:
                    if p.type == "send":
                        n, _ = self.gear_sent.get(p.send, (0, 0.0))
                        self.gear_sent[p.send] = (n + 1, now)
        return self.files.outputs.expand(parts)

    def _send_parts(self, key: str, parts: list[MidiPart], down: bool, why: str) -> list[str]:
        """Override MIDI press / release: stored messages expanded; parts with a delay go through the Send MIDI
        scheduler (an off never overtakes its on), the rest at once as before."""
        parts = self._expand(parts, count=down)
        if any(p.delay_ms for p in parts):
            did = self.input_midi.handle(f"override:{key}", parts, "note", 100, down, why)
            return [did[did.index("(") + 1:-1]] if "(" in did else []
        return self._send_midi((on_messages if down else off_messages)(parts), why)

    def send_gear(self, ref: str, why: str = "Test send") -> str:
        """v21: send one stored message now (a tile's Test send, Claude's send_midi_output). A live action like an
        Override press: allowed under gig lock. A note is let go 0.3 s after its last part."""
        parts = self.files.outputs.resolve(ref)
        g, msg = self.files.outputs.message(ref)
        with self._gear_lock:
            n, _ = self.gear_sent.get(ref, (0, 0.0))
            self.gear_sent[ref] = (n + 1, time.time())
        key = f"gear:{ref}:{time.monotonic()}"
        did = self.input_midi.handle(key, parts, "note", 100, True, why)
        if any(p.type == "note" for p in parts):
            last = max(p.delay_ms for p in parts) / 1000
            t = threading.Timer(last + 0.3, lambda: self.input_midi.handle(key, parts, "note", 0, False, why))
            t.daemon = True
            t.start()
        warn = did[did.index("(") + 1:-1] if "(" in did else ""
        return f"{g.name}: {msg.name} sent" + (f" ({warn})" if warn else "")

    def song_send(self, song: Any) -> list[str]:
        """v21 (D3): a setlist song's gear messages when it starts, unless the setlist's "Send gear messages on song
        change" switch is off (a note on Monitor then). Returns what happened per message."""
        sl = self.ctl.setlist
        sl = self.files.setlists.get(sl.key, sl) if sl is not None else None  # the switch as saved now
        why = f"setlist: {song.name}"
        if self.engine.standby is not None:  # v27: song starts send no gear messages while STANDBY is on
            for ref in song.send:
                self.midi_out_monitor.add(MonitorEntry(time.time(), "", 0, "gear", 0, 0,
                                                       f"not sent: {ref} (STANDBY on, {why})", direction="out"))
            return []
        if sl is not None and not sl.send_gear:
            for ref in song.send:
                self.midi_out_monitor.add(MonitorEntry(time.time(), "", 0, "gear", 0, 0,
                                                       f"not sent: {ref} (setlist switch off, {why})", direction="out"))
            return []
        out = []
        for ref in song.send:
            try:
                out.append(self.send_gear(ref, why))
            except ConfigError as e:  # deleted since the setlist loaded: the rest still go
                out.append(f"{ref}: {e}")
        return out

    def set_setlist_send(self, key: str, on: bool) -> str:
        """v21: the setlist's "Send gear messages on song change" switch (saved in the setlist file)."""
        with self.store.edit():
            data = self.store.read("setlist", key)
            data["send_gear"] = bool(on)
            r = self.store.put("setlist", key, data, f"setlist {key}: send gear messages {'on' if on else 'off'}")
        self.reload()
        return r

    def gear_view(self) -> dict[str, Any]:
        """v21: the MIDI page's Outputs: each gear (online when its port is plugged in, or in the simulator), its
        messages with count tonight and last sent, overlap warnings."""
        from .midi.gear import parts_text, warnings

        out = []
        with self._gear_lock:
            sent = dict(self.gear_sent)
        for g in self.files.outputs.gear.values():
            frag = self._midi_port(g.port)
            online = self.midi_outputs is None or self._midi_plugged(frag)
            msgs = []
            for m in g.messages.values():
                n, last = sent.get(f"{g.id}.{m.id}", (0, 0.0))
                label = parts_text(m.parts)
                prof = self.files.profiles.by_id.get(g.profile)
                if m.helper and prof is not None and m.helper in prof.helpers:
                    label = f"{prof.helpers[m.helper].describe(m.fields or {})} · {label}"
                msgs.append({**m.info(), "label": label, "count": n, "last": last or None})
            out.append({"id": g.id, "name": g.name, "port": g.port, "channel": g.channel, "profile": g.profile,
                        "colour": g.colour, "online": online, "messages": msgs})
        node_ch = self._node_input_channels()
        return {"gear": out, "warnings": warnings(self.files.outputs, node_ch, midi_bridge.OUT_PORT)}

    # v21 Part B: the MIDI page's Outputs (edit gear and messages, Learn, Seen -> message, Convert, profiles)

    def midi_out_view(self) -> dict[str, Any]:
        v = self.gear_view()
        v["profiles"] = [p.info() for p in self.files.profiles.by_id.values()]
        gl = self._gear_learn  # read once: the MIDI thread can clear it
        v["learning"] = None if gl is None else {"gear": gl.gear, "message": gl.message}
        v["convert"] = len(self.midi_out_convert(apply=False)["found"]) if self.files.outputs.gear else 0
        v["locked"] = self.gig_lock
        return v

    def midi_out_action(self, body: dict[str, Any]) -> dict[str, Any]:
        act = str(body.get("action", ""))
        gid, mid = str(body.get("gear", "")), str(body.get("message", ""))
        if act == "send":  # a live action: allowed under gig lock
            return {"ok": True, "result": self.send_gear(f"{gid}.{mid}" if mid else gid, str(body.get("why") or "Test send"))}
        if act == "used":
            return {"used": self.store.midi_out_users(f"{gid}.{mid}" if mid else gid)}
        if act == "check_profile":  # the profile editor's Check: parse it, and each helper at its first values
            import yaml as _yaml

            from .midi.profiles import parse_profile

            value = body.get("value")
            if isinstance(value, str):
                value = _yaml.safe_load(value)
            prof = parse_profile({k: v for k, v in (value or {}).items() if k != "version"}, "profile")
            ex = []
            for h in prof.helpers.values():
                fields = {f.name: (f.choices[0] if f.choices else f.lo) for f in h.fields}
                try:
                    ex.append({"helper": h.id, "name": h.name, "fields": fields, "label": h.describe(fields),
                               "parts": h.make(fields)})
                except ConfigError as e:
                    ex.append({"helper": h.id, "name": h.name, "fields": fields, "error": str(e)})
            return {"ok": True, "profile": prof.info(), "examples": ex}
        if act == "preview":  # the helper form's live preview (read-only)
            prof = self.files.profiles.get(str(body.get("profile") or "generic"))
            h = prof.helper(str(body.get("helper", "")))
            parts = h.make(body.get("fields") or {})
            return {"label": h.describe(body.get("fields") or {}), "parts": parts}
        self.require_unlocked("editing MIDI out gear")
        with self.store.acting(str(body.get("who") or "ui")):
            if act == "put_gear":
                r: Any = self.store.put_gear(gid, body.get("value"))
            elif act == "delete_gear":
                r = self.store.delete_gear(gid)
            elif act == "put_message":
                r = self.store.put_midi_output(gid, mid, body.get("value"))
            elif act == "delete_message":
                r = self.store.delete_midi_output(gid, mid)
            elif act == "reorder":
                r = self.store.reorder_midi_outputs(gid, list(body.get("order") or []))
            elif act == "rename":
                r = self.store.rename_midi_output(str(body.get("old", "")), str(body.get("new", "")))
            elif act == "learn":
                return self.midi_out_learn(gid, mid)
            elif act == "learn_cancel":
                with self._gear_lock:
                    self._gear_learn = None
                return {"ok": True}
            elif act == "from_seen":
                r = self.midi_out_from_seen(str(body.get("id", "")), gid, mid, str(body.get("name") or ""))
            elif act == "convert":
                return self.midi_out_convert(apply=True)
            elif act == "convert_list":
                return self.midi_out_convert(apply=False)
            elif act == "save_profile":
                return self.save_device_profile(body.get("value"))
            elif act == "delete_profile":
                return self.delete_device_profile(str(body.get("profile", "")))
            else:
                raise ValueError(f"unknown action {act!r}")
        self.reload()
        return {"ok": True, "backup": r}

    def midi_out_learn(self, gid: str, mid: str) -> dict[str, Any]:
        """Arm Learn for gear message `gid.mid` (a new one if it doesn't exist): the next message on the gear's
        channel within 10 s is stored."""
        from .midi.gear import ID, GearLearn

        g = self.files.outputs.gear.get(gid)
        if g is None:
            raise ValueError(f"no gear {gid!r}")
        if not ID.match(mid):
            raise ValueError("a message id is lower case letters, digits, _ or -")
        with self._gear_lock:
            self._gear_learn = GearLearn(gid, mid, g.channel, time.monotonic())
        return {"ok": True, "message": f"Send the message from {g.name}'s controller (channel {g.channel}) within 10 s"}

    def _gear_learn_feed(self, m: Any, port: str) -> None:
        """Every incoming message (router hook): Learn takes the next one on the gear's channel."""
        with self._gear_lock:  # the MIDI thread and the lone-bank Timer both feed the same GearLearn
            gl = self._gear_learn
            if gl is None:
                return
            now = time.monotonic()
            if now > gl.until:
                self._gear_learn = None
                return
            kind = m.type
            if kind not in ("note", "program_change", "control_change"):
                return
            done = gl.feed(kind, m.channel, m.number, m.value if m.pressed or kind != "note" else 0, now)
            bank = bool(gl._bank)
        if done:
            self._gear_learned(gl)
        elif bank:
            def lone_bank() -> None:
                with self._gear_lock:
                    done = gl.expire(time.monotonic())
                if done:
                    self._gear_learned(gl)

            t = threading.Timer(gl.BANK_S + 0.02, lone_bank)
            t.daemon = True
            t.start()

    def _gear_learned(self, gl: Any) -> None:
        with self._gear_lock:  # check and clear together: the MIDI thread and the Timer can both get here
            if self._gear_learn is not gl or gl.parts is None:
                return
            self._gear_learn = None
        g = self.files.outputs.gear.get(gl.gear)
        old = g.messages.get(gl.message) if g else None
        try:
            with self.store.acting("ui"):
                self.store.put_midi_output(gl.gear, gl.message, {"name": old.name if old else gl.message, "parts": gl.parts})
            self.reload()
            self.midi_out_learned = f"{gl.gear}.{gl.message}"
        except Exception as e:  # noqa: BLE001 - shown on the page, never stops the MIDI
            self.midi_out_learned = f"error: {e}"

    def midi_out_from_seen(self, rid: str, gid: str, mid: str, name: str) -> str:
        """The MIDI Seen list's "Save as output message": the row's message stored on gear `gid`."""
        from .midi.gear import part_from_seen

        r = self.seen.rows.get(rid)
        if r is None:
            raise ValueError(f"no row {rid!r} in the Seen list")
        part = part_from_seen(r)
        g = self.files.outputs.gear.get(gid)
        if g is None:
            raise ValueError(f"no gear {gid!r}")
        if int(r.get("channel") or 0) != g.channel:
            part["channel"] = int(r["channel"])  # heard on another channel: kept as an override
        return self.store.put_midi_output(gid, mid, {"name": name or mid, "parts": [part]})

    def midi_out_convert(self, apply: bool) -> dict[str, Any]:
        """D5: raw Override / Send MIDI blocks that are all for one gear's port + channel become gear messages
        (named from the widget label / input), rewritten as {send: gear.msg}. One checked, backed-up change."""
        import copy

        from .midi.gear import _slug, convert_plan, strip_part

        def alias_of(port: str) -> str:
            return self._midi_port(port).strip().lower()

        panels = self.store.read("panels")
        maps = {n + ".yaml": self.store.read("midi", n) for n in self.store.names("midi")}
        found = convert_plan(self.files.outputs, panels, maps, alias_of)
        if not apply or not found:
            return {"ok": True, "found": [{k: v for k, v in f.items() if k != "path"} for f in found]}
        out_doc = self.store.read("outputs")
        gear = out_doc.setdefault("gear", {})
        docs: dict[str, Any] = {"panels.yaml": copy.deepcopy(panels), **{f"midi/{k}": copy.deepcopy(v) for k, v in maps.items()}}
        made: dict[tuple[str, str], str] = {}
        for f in found:
            g = gear[f["gear"]]
            msgs = g.setdefault("messages", {}) or {}
            g["messages"] = msgs
            parts = [strip_part(p) for p in f["parts"]]
            key = (f["gear"], repr(parts))
            if key not in made:
                same = next((k for k, v in msgs.items() if (v or {}).get("parts") == parts), None)
                mid = same or _slug(f["label"], set(msgs))
                if not same:
                    msgs[mid] = {"name": f["label"], "parts": parts}
                made[key] = mid
            ref = f"{f['gear']}.{made[key]}"
            node = docs[f["file"]]
            for k in f["path"][:-1]:
                node = node[k]
            node[f["path"][-1]] = {"send": ref} if f["file"] == "panels.yaml" else [{"send": ref}]
        out_path = self.store.path("outputs", "")
        changes: dict[Path, str | None] = {out_path: self.store.text_for(out_path, out_doc)}
        for name, d in docs.items():
            if any(f["file"] == name for f in found):
                pth = self.store.root / name
                changes[pth] = self.store.text_for(pth, d)
        bid = self.store.apply(changes, f"convert {len(found)} raw MIDI blocks to gear messages")
        self.reload()
        return {"ok": True, "converted": len(found), "messages": len(made), "backup": bid}

    def save_device_profile(self, value: Any) -> dict[str, Any]:
        """B4: save a user profile (this laptop's profiles folder, every show). A built-in id is refused (copy it
        under a new id). A show that carries a copy of it gets the new copy too."""
        import yaml as _yaml

        from .midi.profiles import BUILTIN_DIR, parse_profile, user_dir
        from .versions import stamped

        if isinstance(value, str):
            value = _yaml.safe_load(value)
        prof = parse_profile({k: v for k, v in (value or {}).items() if k != "version"}, "profile", "user")
        if (BUILTIN_DIR / f"{prof.id}.yaml").exists():
            raise ValueError(f"{prof.id} is a built-in profile: save your copy under a new id")
        folder = user_dir()
        folder.mkdir(parents=True, exist_ok=True)
        text = _yaml.safe_dump(stamped({k: v for k, v in value.items() if k != "version"}), sort_keys=False, allow_unicode=True)
        (folder / f"{prof.id}.yaml").write_text(text, encoding="utf-8")
        show_copy = self.store.path("device_profile", prof.id)
        if show_copy.exists() and show_copy.read_text(encoding="utf-8") != text:
            self.store.apply({show_copy: text}, f"update device profile {prof.id}")
        self.reload()
        return {"ok": True, "profile": prof.id}

    def delete_device_profile(self, pid: str) -> dict[str, Any]:
        from .midi.profiles import user_dir

        used = [g.name for g in self.files.outputs.gear.values() if g.profile == pid]
        if used:
            raise ValueError(f"profile {pid} is used by {', '.join(used)}")
        p = user_dir() / f"{pid}.yaml"
        if not p.exists():
            raise ValueError(f"no profile {pid!r} on this laptop (built-in profiles can't be deleted)")
        p.unlink()
        self.reload()
        return {"ok": True}

    def _node_input_channels(self) -> set[int]:
        """Channels inputs use on radio MIDI nodes ("0.05 MIDI <name>"), when some MIDI node's DIN OUT takes the
        other nodes' MIDI (all-to-all), for the overlap warning (A2)."""
        din = self.engine.rig.node_din
        try:
            midi_nodes = [str(n.get("mac") or "").upper() for n in self.nodes() if str(n.get("type")).upper() == "MIDI"]
        except Exception:  # noqa: BLE001 - no node link (simulator without nodes)
            midi_nodes = []
        if not any(din.get(mac, "both") in ("nodes", "both") for mac in midi_nodes):
            return set()
        ins = self.files.inputs
        dev_port = {i: d.port for d in ins.devices.values() for i in d.inputs}
        out: set[int] = set()
        for iid, i in ins.inputs.items():
            port = str(i.port or dev_port.get(iid) or "")
            if port.startswith(midi_bridge.PORT_PREFIX + " ") and port != midi_bridge.OUT_PORT and i.channel:
                out.add(int(i.channel))
        return out

    def input_send_midi(self, mp: Any, m: Any, inp: Any) -> str:
        """v18: an input's `send_midi` (MIDI map entry): its parts out, by press / release / pass. Works under gig
        lock (it's playing, not editing). Monitor > MIDI out shows "from <input>"."""
        try:
            parts = self._expand(parse_midi(mp.params.get("messages"), "send_midi", input_part=True),
                                 count=bool(m.pressed or m.type in ("program_change", "control_change")))
        except Exception as e:  # noqa: BLE001 - a map that loaded is valid; this is belt and braces
            return f"send_midi: {e}"
        who = inp.name if inp is not None else f"{m.type} {m.number}"
        key = f"{inp.id if inp is not None else m.type + str(m.channel) + str(m.number)}:{id(mp)}"
        kind = "note" if m.type == "note" else m.type
        return self.input_midi.handle(key, parts, kind, m.value, m.pressed, f"from {who}")

    def midi_test_parts(self, messages: Any) -> list[str]:
        """v18: the Send MIDI editor's Test: the parts once (a `pass` value as 100), then the release 0.3 s after the
        last delayed part. Refused under gig lock (as the Override editor's Test)."""
        self.require_unlocked("a MIDI test send")
        parts = self._expand(parse_midi(messages, "test", input_part=True))
        if not parts:
            raise ValueError("no messages to test")
        key = f"test:{time.monotonic()}"
        warn = self.input_midi.handle(key, parts, "note", 100, True, "Send MIDI test")
        last = max(p.delay_ms for p in parts) / 1000
        t = threading.Timer(last + 0.3, lambda: self.input_midi.handle(key, parts, "note", 0, False, "Send MIDI test"))
        t.daemon = True
        t.start()
        return [warn] if "(" in warn else []

    def midi_test(self, part: Any, fader: bool = False) -> str:
        """v10: the Override editor's Test button: send one message (a Note on is let go 0.3 s later;
        a fader's cc goes at its top value)."""
        self.require_unlocked("a MIDI test send")
        p = parse_midi(part, "test", fader=fader)[0]
        if p.type == "send":  # v21: a stored gear message
            return self.send_gear(p.send, "Override test")
        msgs = [(p, "control_change", p.max)] if fader else on_messages([p])
        frag = self._midi_port(p.port)
        if not self._midi_plugged(frag):
            raise ValueError(f"MIDI out {p.port!r} isn't plugged in (Setup > Plugged in)")
        sent = ""
        for q, kind, value in msgs:
            sent = self._midi_out(frag, kind, q.channel, q.number, value, "Override test")
        if p.type == "note":
            t = threading.Timer(0.3, lambda: self._send_midi(off_messages([p]), "Override test"))
            t.daemon = True
            t.start()
        return sent

    def frame_view(self, universe: int, out: str | int | None = None) -> dict[str, Any]:
        """The 512 channels an interface really sent on a universe (Monitor, address map). `out` is an
        output index (default: the first that carries the universe), or "engine" for the engine's own
        frame before the outputs (labelled so). An interface that hasn't sent says so: no values."""
        import base64

        drivers = self.engine.drivers
        if out == "engine":
            f = self.engine.frames.get(universe)
            return {"universe": universe, "out": "engine", "source": "Engine (before outputs)",
                    "frame": base64.b64encode(bytes(f)).decode() if f is not None else None,
                    "no_frames": f is None, "stats": {"frames": self.engine.frames_sent}}
        if out in (None, ""):
            idx = next((i for i, d in enumerate(drivers) if d.carries(universe)), None)
        else:
            idx = int(out)
        if idx is None or not 0 <= idx < len(drivers):
            return {"universe": universe, "out": None, "source": "no output carries this universe", "frame": None,
                    "no_frames": True, "stats": {}}
        d = drivers[idx]
        frame = d.wire.frame(universe) if d.carries(universe) else None
        st = d.state()
        tst = self.engine.test_status()
        testing = tst is not None and tst["universe"] == universe and tst["output"] in (None, idx)
        return {"universe": universe, "out": idx, "test": tst if testing else None,
                "source": (d.cfg or {}).get("alias") or st["name"],
                "carries": d.carries(universe), "frame": base64.b64encode(frame).decode() if frame is not None else None,
                "checks": self._health_summary(idx), "timing": d.status().get("timing"),
                "no_frames": frame is None, "stats": {**d.wire.stats(universe), "errors": d.status().get("errors", 0),
                                                       "state": st["state"], "detail": st["detail"]}}

    def set_output(self, index: int, changes: dict[str, Any]) -> dict[str, Any]:
        """Change (or with index -1 add) one `outputs:` entry of the running rig: driver, port, universe,
        alias, device. Written to the rig file (validated, backed up, gig-locked)."""
        from .rig import parse_outputs

        rig_name = self.names[0]
        data = self.store.read("rig", rig_name)
        outs = list(data.get("outputs") or [])
        if index == -1:
            outs.append({})
            index = len(outs) - 1
        if not 0 <= index < len(outs):
            raise ValueError(f"no output {index}; the rig has {len(outs)} (index from 0, -1 adds one)")
        from .rig import TIMING_KEYS

        bad = set(changes) - {"driver", "port", "universe", "alias", "device", "host", "universes", *TIMING_KEYS}
        if bad:
            raise ValueError(f"an output takes driver, port, universe, alias, device, {', '.join(TIMING_KEYS)} "
                             f"(not {sorted(bad)})")
        outs[index] = {**outs[index], **{k: v for k, v in changes.items() if v is not None}}
        parse_outputs(outs)  # checked before writing
        why = self.output_port_conflict(outs[index])  # G5: Open DMX can't take MAIN's port, nor a node an FTDI one
        if why:
            raise ValueError(why)
        data["outputs"] = outs
        bid = self.store.put("rig", rig_name, data, f"output {index + 1} on rig {rig_name}")
        notes = self.reload()
        return {"backup": bid, "notes": notes, "outputs": outs}

    # ------------------------------------------------------------------ test patterns (v5)

    def run_test(self, args: dict[str, Any], by: str = "ui") -> dict[str, Any]:
        """Start a test pattern from the Monitor page / Claude. Gig lock allows keep-alive only."""
        from .testpattern import TIMEOUT_S, TestPattern

        pattern = str(args.get("pattern", ""))
        if pattern != "keep_alive":
            self.require_unlocked("a test pattern other than keep-alive")

        def num(k: str, cast: Any = int) -> Any:
            v = args.get(k)
            return None if v in (None, "") else cast(v)

        out = num("output")
        tp = TestPattern(pattern, universe=num("universe") or 0, output=out, fixture=args.get("fixture") or None,
                         channel=num("channel"), value=num("value"), dwell_s=num("dwell_s", float) or 2.0,
                         timeout_s=num("timeout_s", float) or TIMEOUT_S, patched_only=bool(args.get("patched_only")),
                         by=by, extra={"role": args.get("role")} if args.get("role") else {})
        return self.engine.run_test(tp)

    def stop_test(self, why: str = "stopped") -> bool:
        if self.cycle is not None and self.cycle.state == "running":
            self.cycle.stop()
        return self.engine.stop_test(why)

    # cycle test (v5 item 1): break methods in turn, "Lights responded" saves the one that worked

    def start_cycle(self, index: int, by: str = "ui", step_s: float | None = None) -> dict[str, Any]:
        from .dmxcheck import STEP_S, MethodCycle

        self.require_unlocked("the break-method cycle test")
        if self.cycle is not None and self.cycle.state == "running":
            self.cycle.stop()
        self.cycle = MethodCycle(self.engine, index, self.set_output, step_s or STEP_S, by).start()
        return self.cycle.view()

    def cycle_view(self) -> dict[str, Any] | None:
        return self.cycle.view() if self.cycle is not None else None

    def cycle_nav(self, direction: str) -> dict[str, Any]:
        """v12 7.2: Skip / Back on the break-method cycle test."""
        if self.cycle is None:
            raise ValueError("no cycle test has run")
        self.require_unlocked("the break-method cycle test")
        return self.cycle.nav(direction)

    def cycle_confirm(self) -> dict[str, Any]:
        if self.cycle is None:
            raise ValueError("no cycle test has run")
        self.require_unlocked("saving a break method")
        return self.cycle.confirm()

    def save_cycle_step(self, index: int, step: int) -> dict[str, Any]:
        """Save step `step` (1-based, as listed by the last cycle on this output) without re-running it."""
        from .dmxcheck import cycle_steps

        drv = dict(self._open_outputs()).get(index)
        if drv is None:
            raise ValueError("not a USB DMX (Open) output")
        steps = self.cycle.steps if self.cycle is not None and self.cycle.index == index else cycle_steps(drv)
        if not 1 <= step <= len(steps):
            raise ValueError(f"step 1-{len(steps)}")
        s = steps[step - 1]
        self.set_output(index, {"break_method": s["break_method"], "break_us": s["break_us"]})
        return {k: s[k] for k in ("step", "label", "break_method", "break_us")}

    # ------------------------------------------------------------------ output health checks (v5 item 2)

    def _open_outputs(self) -> list[tuple[int, Any]]:
        from .output.enttec import EnttecOpenDriver

        return [(i, d) for i, d in enumerate(self.engine.drivers) if isinstance(d, EnttecOpenDriver)]

    def check_outputs(self) -> list[dict[str, Any]]:
        """Run the checklist on every USB DMX (Open) output now (also kept for the status bar)."""
        from .output.ftdi import check_interface

        out: dict[int, dict[str, Any]] = {}
        for i, d in self._open_outputs():
            cfg = d.cfg or {}
            info = None
            if self.registry is not None:
                info = (self.registry.get(cfg["device"]) if cfg.get("device") else None) or next(
                    (x for x in self.registry.all() if x.get("port") == d.port), None)
            r = check_interface(d.port, info, d, self.health_probe)
            r.update({"output": i, "interface": cfg.get("alias") or info and info.get("name") or "USB DMX (Open)",
                      "universe": d.universe, "checked": time.time()})
            out[i] = r
        self.output_health = out
        return [out[i] for i in sorted(out)]

    def start_health_checks(self, every_s: float = 60.0) -> None:
        """Check at start, on hot-plug (device registry), after outputs change, and every minute."""
        if self._health_thread is not None:
            return
        if self.registry is not None:
            self.registry.on_change.append(lambda d, what: self._health_wake.set())

        def run() -> None:
            try:
                self.check_usb_power()  # G3: once at start (Windows)
            except Exception:  # noqa: BLE001 - a check must never take anything down
                log.warning("usb power check failed", exc_info=True)
            while True:
                try:
                    self.check_outputs()
                except Exception:  # noqa: BLE001 - a check must never take anything down
                    log.debug("output checks failed", exc_info=True)
                self._health_wake.wait(every_s)
                self._health_wake.clear()
                time.sleep(1.0)  # let a new port settle / the new driver open

        self._health_thread = threading.Thread(target=run, name="output-checks", daemon=True)
        self._health_thread.start()

    def _health_summary(self, index: int) -> dict[str, Any] | None:
        h = self.output_health.get(index)
        if h is None:
            return None
        return {"result": h["result"], "driver_type": h["driver_type"], "latency_ms": h["latency_ms"],
                "d2xx_available": h["d2xx_available"],
                "problems": [f"{c['name']}: {c['detail']}" for c in h["checks"] if c["result"] in ("fail", "warn")]}

    def fault_find(self, action: str, answer: str = "", fixture: str | None = None, by: str = "ui") -> dict[str, Any]:
        """The "Rig not responding" wizard (v5 item 3): start, answer, test, status."""
        from .faultfind import FaultFinder

        if self._faultfind is None:
            self._faultfind = FaultFinder(self)
        ff = self._faultfind
        if action == "start":
            return ff.start(by)
        if action == "answer":
            return ff.answer(answer, fixture)
        if action == "test":
            return {**ff.view(), **ff.run_test()}
        if action == "status":
            return ff.view()
        raise ValueError("fault_find action: start, answer, test or status")

    def set_output_latency(self, index: int, ms: int = 1) -> dict[str, Any]:
        self.require_unlocked("changing the latency timer")
        drv = dict(self._open_outputs()).get(index)
        if drv is None:
            raise ValueError("not a USB DMX (Open) output")
        got = drv.set_latency(ms)
        self._health_wake.set()
        return {"output": index, "latency_ms": got}

    def routing_problems_cached(self) -> list[str]:
        from .rig import routing_problems

        rig = self.engine.rig
        key = (id(rig), repr(rig.outputs), tuple(rig.universes))
        if getattr(self, "_rp_cache", (None,))[0] != key:
            self._rp_cache = (key, routing_problems(rig))
        return self._rp_cache[1]

    def layout_problems(self) -> list[dict[str, Any]]:
        """Overlapping / touching lights on the running rig's layout (worked out once per rig)."""
        from .layout import layout_problems

        rig = self.engine.rig
        key = (id(rig), repr(rig.layout), len(rig.fixtures))  # a reload may change the layout in place
        if getattr(self, "_lp_cache", (None,))[0] != key:
            self._lp_cache = (key, layout_problems(rig))
        return self._lp_cache[1]

    # ------------------------------------------------------------------ G5: one copy per laptop

    def _port_held_by(self, d: Any) -> dict[str, Any] | None:
        """A driver whose port won't open because another copy of this app holds it: {pid, exe, message}."""
        from . import instance

        try:
            status = d.status()
        except Exception:  # noqa: BLE001 - a driver's status must never break the status bar
            return None
        err = str(status.get("last_error") or "")
        t = getattr(getattr(d, "link", None), "t", None)
        err = err or str(getattr(t, "last_error", "") or "")
        holder = instance.port_holder(err, alive=self.instance_alive)
        if holder is None:
            return None
        port = str((d.cfg or {}).get("port") or getattr(d, "port", "") or "the port")
        return {**holder, "message": instance.held_message(port, holder)}

    def output_port_conflict(self, o: dict[str, Any]) -> str | None:
        """G5 output guard for one `outputs:` entry, from the devices plugged in now (None when it's fine)."""
        from .instance import port_kind_conflict

        if self.registry is None:
            return None
        port = o.get("port")
        if o.get("device"):
            port = self.registry.port_for(o["device"]) or port
        return port_kind_conflict(str(o.get("driver") or ""), str(port or ""), self.registry.all())

    def second_launch(self, shows: Any) -> dict[str, Any]:
        """Another copy was started: bring this window to the front and say so; a different show file only after a yes
        (`instance_switch`)."""
        from .instance import ALREADY_OPEN

        now = time.time()
        self.instance["notice_at"] = now
        self.instance["notice"] = ALREADY_OPEN
        hook = getattr(self, "front_hook", None)
        if hook is not None:
            try:
                hook()
            except Exception:  # noqa: BLE001 - the window may be closing
                log.exception("bring window to front failed")
        want = str(shows or "").strip()
        cur = self.current_show_path()
        switch = bool(want) and Path(want).resolve() != Path(cur).resolve()
        self.instance["switch"] = {"file": want, "at": now} if switch else None
        log.info("instance: second launch%s: brought this copy to the front", f" with {want}" if switch else "")
        return {"already_open": True, "switch": switch, "file": want if switch else None}

    def current_show_path(self) -> str:
        """The show this copy runs: its .dms file, else the show folder."""
        p = self.project
        return str(p.dms) if p is not None else str(self.files.root)

    def instance_view(self) -> dict[str, Any]:
        return {"pid": os.getpid(), "show": self.current_show_path(), "lock": self.instance.get("lock"),
                "notice": self.instance.get("notice"), "notice_at": self.instance.get("notice_at"),
                "switch": self.instance.get("switch")}

    def instance_switch_answer(self, yes: bool) -> dict[str, Any] | None:
        """The 'Switch to <file>?' answer: the file to open on yes (the server restarts on it), None on no."""
        sw = self.instance.get("switch")
        self.instance["switch"] = None
        if not yes or not sw:
            return None
        return sw

    def close_other_copy(self, pid: int, confirm: bool = False) -> dict[str, Any]:
        """G5: Close the other copy (the held-port alert). Only after a confirm, and only the other copy's PID."""
        from . import instance

        if not confirm:
            raise ValueError("close the other copy: confirm first (confirm: true)")
        instance.kill_other(int(pid), alive=self.instance_alive, kill=self.instance_kill)
        return {"closed": int(pid)}

    def devices(self) -> list[dict[str, Any]]:
        """Everything outside the engine, for the status bar: kind, name, state (ok/warn/bad/sim/idle), detail."""
        out: list[dict[str, Any]] = []
        fps = self.engine_fps()
        running = self.engine._thread is not None
        e = self.engine
        fault_age = e.clock() - e.fault_at if e.fault is not None and e.fault_at is not None else None
        if fault_age is not None and fault_age < 300:
            out.append({"kind": "engine", "name": "Engine", "state": "bad",
                        "detail": f"fault {_ago(fault_age)} ago, back to the static look: {e.fault}"})
        else:
            out.append({"kind": "engine", "name": "Engine", "state": ("ok" if fps >= 35 else "warn") if running else "warn",
                        "detail": f"{fps:.0f} fps" if running else "not running"})
        p = self.project
        if p is not None:
            state = "bad" if p.save_error else "warn" if p.read_only or p.recovered else "ok"
            detail = p.save_error or "; ".join(p.notes) or p.name
            if getattr(p, "dirty", False):  # v7 Manual save
                detail = f"● {detail}: unsaved changes"
            out.append({"kind": "files", "name": "Show file", "state": state, "detail": detail})
        for note in self.launch_notes:  # v7: the last show file couldn't be opened
            out.append({"kind": "files", "name": "Last show file", "state": "warn", "detail": note})
        if self.show_problem:
            out.append({"kind": "files", "name": "Show files", "state": "bad",
                        "detail": f"running the last good version (backup {self.show_problem['backup']}): "
                                  f"{self.show_problem['problem']}"})
        for d in self.engine.drivers:
            st = d.state()
            cfg = d.cfg or {}
            found = self.registry.get(cfg["device"]) if self.registry is not None and cfg.get("device") else None
            if cfg.get("alias") or found:  # the name the band gave it, or what the device says it is
                st["model"] = found["name"] if found else st["name"]
                st["name"] = cfg.get("alias") or (found or {}).get("name") or st["name"]
            unis = [u for u in (sorted(set(self.engine.rig.universes)) or [0]) if d.carries(u)]
            if st.get("state") == "bad":  # G5: a port held by another copy of this app says which, with a way out
                held = self._port_held_by(d)
                if held is not None:
                    st["detail"] = held["message"]
                    st["action"] = {"id": "close_other", "pid": held["pid"]}
            if unis and st.get("state") != "sim":  # which universe(s) it carries, at the front
                st["detail"] = f"U{','.join(map(str, unis))} · {st['detail']}"
            out.append(st)
        for h in list(self.output_health.values()):
            bad = [c for c in h["checks"] if c["result"] in ("fail", "warn")]
            if bad:
                worst = next((c for c in bad if c["result"] == "fail"), bad[0])
                more = f" (+{len(bad) - 1})" if len(bad) > 1 else ""
                out.append({"kind": "dmx_check", "name": f"{h['interface']} checks",
                            "state": "bad" if worst["result"] == "fail" else "warn",
                            "detail": f"{worst['name']}: {worst['detail']}{more}"
                                      + (f". Fix: {worst['fix']}" if worst["fix"] else ""),
                            "output": h["output"]})
        tst = self.engine.test_status()
        if tst is not None:
            where = f"output {tst['output'] + 1}" if tst["output"] is not None else f"U{tst['universe']}"
            out.append({"kind": "test", "name": "TEST", "state": "warn",
                        "detail": f"{tst['name']} on {where}, {tst['left_s']:.0f} s left (Monitor: Stop test)"})
        rp = self.routing_problems_cached()
        if rp:
            more = f" (+{len(rp) - 1})" if len(rp) > 1 else ""
            out.append({"kind": "routing", "name": "Routing", "state": "warn", "detail": rp[0] + more})
        lp = self.layout_problems()
        if lp:
            pairs = ", ".join(f"{p['a']}/{p['b']}" for p in lp[:4]) + (" ..." if len(lp) > 4 else "")
            n_over = sum(1 for p in lp if p["kind"] == "overlap")
            what = f"{n_over} in the same place" if n_over else f"{len(lp)} touching"
            out.append({"kind": "layout", "name": "Layout", "state": "warn", "detail": f"{what}: {pairs} (Layout page)"})
        for msg in self.node_problems():
            out.append({"kind": "node", "name": "0.05 node", "state": "warn", "detail": msg})
        dv = self.devices_view() if self.registry is not None else None
        for m in (dv or {}).get("missing", []):
            out.append({"kind": "device", "name": m["alias"] or m["label"], "state": "warn",
                        "detail": f"missing: {m['alias'] or m['label']} ({m['label']}); Setup > Devices: use another"})
        for n in (dv or {}).get("new", []):
            what = "MIDI device" if n["kind"].startswith("midi") else "USB interface"
            out.append({"kind": "device_new", "name": n["name"], "state": "warn",
                        "detail": f"New {what}: {n['name']}; assign it? (Setup > Devices)"})
        from .midi.outputs import VIRTUAL
        from .node.midi_bridge import OUT_PORT

        nout = VIRTUAL[OUT_PORT]() if OUT_PORT in VIRTUAL else None
        if nout is not None and nout.undelivered and not nout.players():
            out.append({"kind": "midi_out", "name": OUT_PORT, "state": "warn",
                        "detail": "No MIDI node is playing laptop MIDI: MIDI out not delivered"})
        if self.midi_outputs is not None:  # v21: a gear whose MIDI out isn't there: one alert per gear (A3)
            for g in self.files.outputs.gear.values():
                if not self._midi_plugged(self._midi_port(g.port)):
                    out.append({"kind": "midi_gear", "name": g.name, "state": "warn",
                                "detail": f"{g.name}: MIDI out {g.port} isn't there (unplugged or node offline)"})
        if self.midi_inputs is not None:
            aliases = self.engine.rig.midi_aliases
            for m in self.midi_inputs.status():
                out.append({"kind": "midi", "name": f"MIDI {aliases.get(m['name']) or m['name']}",
                            "state": "ok" if m["connected"] else "bad",
                            "detail": m.get("port") or ("connected" if m["connected"] else "unplugged")})
        else:
            out.append({"kind": "midi", "name": "MIDI", "state": "sim", "detail": "simulated input"})
        if self.osc is not None:
            out.append(self.osc.state())
        elif self.osc_error:
            out.append({"kind": "osc", "name": "OSC", "state": "bad", "detail": self.osc_error})
        c = self.clients.get("claude")
        now = time.time()
        if c is None or now - c["last"] > 75:
            if c is None:
                try:
                    regs = [t["registered"] for t in self.claude_status()["targets"] if t["installed"]]
                except Exception:  # a config we can't read: say "not connected" rather than fail the status bar
                    regs = []
                detail = ("set up: open Claude to use it" if "current" in regs
                          else "not set up: Setup > Connect to Claude")
            else:
                detail = f"last seen {_ago(now - c['last'])} ago"
            out.append({"kind": "claude", "name": "Claude", "state": "idle", "detail": detail})
        else:
            busy = c["last_call_at"] is not None and now - c["last_call_at"] < 60
            detail = f"{c['last_call']} {_ago(now - c['last_call_at'])} ago" if busy else "connected"
            if self.gig_lock:
                detail += " · read-only (gig lock)"
            out.append({"kind": "claude", "name": "Claude", "state": "ok", "detail": detail, "active": busy})
        screens = list(self.screens.values())  # web threads add/remove while we read
        phones = sum(1 for s in screens if not s["local"])
        n = len(screens)
        out.append({"kind": "screens", "name": "Screens", "state": "ok" if n else "idle",
                    "detail": f"{n} open" + (f" ({phones} phone/tablet)" if phones else "")})
        return out

    # ------------------------------------------------------------------ reload after edits

    def reload(self) -> list[str]:
        with self._lock:  # the web page, Claude and a restore can all reload at once
            return self._reload()

    def _rig_sig(self) -> str:
        """What the patch and rig were loaded from (a change means the rig is rebuilt live)."""
        import hashlib
        import json

        import yaml

        h = hashlib.sha1()
        root, rig = self.files.root, self.names[0]
        try:
            h.update((root / "fixtures.yaml").read_bytes())
        except OSError:
            pass
        for p in sorted((root / "rigs").glob(f"{rig}.y*ml")):
            try:  # v10: the `autopilot:` block isn't part of it - it's applied live (_apply_autopilot)
                data = yaml.safe_load(p.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    data.pop("autopilot", None)
                    data.pop("standby", None)  # v27: STANDBY settings apply live too (no rig rebuild)
                h.update(json.dumps(data, sort_keys=True, default=str).encode())
            except (OSError, yaml.YAMLError):
                try:
                    h.update(p.read_bytes())
                except OSError:
                    pass
        try:  # v26 B3: the show-wide points / zones / safe park are part of every rig
            h.update((root / "points.yaml").read_bytes())
        except OSError:
            pass
        h.update(rig.encode())
        return h.hexdigest()

    def rename_rig(self, old: str, new: str) -> str:
        """v15 (Rig settings): rename a rig file; the running rig keeps running under its new name."""
        self.require_unlocked("renaming a rig")
        with self._lock:
            bid = self.store.rename("rig", old, new)
            if self.names[0] == old:
                self.names = (new, self.names[1], self.names[2])
                self.alert_center.set_rig(new)
        self.reload()
        return bid

    def delete_rig(self, name: str) -> str:
        """v15: delete a rig that isn't running (run another first)."""
        self.require_unlocked("deleting a rig")
        if name == self.names[0]:
            raise ValueError(f"{name} is the running rig: run another rig first")
        bid = self.store.delete("rig", name)
        self.reload()
        return bid

    def switch_rig(self, name: str) -> list[str]:
        """Run another rig config (e.g. the small rig) without a restart."""
        self.require_unlocked("switching rig")
        if not (self.files.root / "rigs" / f"{name}.yaml").exists():
            raise ValueError(f"no rig {name!r}")
        with self._lock:
            old = self.names
            self.names = (name, old[1], old[2])
            try:
                notes = self._reload()
            except Exception:
                self.names = old
                raise
            self.alert_center.set_rig(name)
            return notes

    def _reload(self) -> list[str]:
        try:
            return self._do_reload()
        finally:  # after the new files are in place, so a screen that sees the new number fetches them
            self._load_seen_doc(self.files.root)
            self.files_rev += 1

    def reload_inputs(self) -> None:
        """v24 (#73): after a change to inputs.yaml, the MIDI map and / or midi_seen.yaml only: those are loaded again
        into the router and the Seen list; the rig, scenes and shows aren't (a full reload re-parses every file)."""
        from .midi.map import load_map
        from .midi.named import load_inputs
        from .showfiles import add_kit_flashes, check_map_inputs

        with self._lock:
            files = self.files
            try:
                inputs = load_inputs(files.root / "inputs.yaml")
                mp = load_map(files.midimap_path)
                add_kit_flashes(mp, inputs)
                check_map_inputs(mp, inputs)
                for m in mp.mappings:
                    if m.action == "flash":
                        files.patch.resolve(m.params["fixtures"])
            except Exception:  # noqa: BLE001 - the full reload reports it (or runs the last good files)
                log.debug("inputs-only reload fell back to a full reload", exc_info=True)
                self._reload()
                return
            files.inputs, files.midimap = inputs, mp
            self.router.map = mp
            self.router.inputs = inputs
            self.autopilot.drums_present = self._drums_present()  # G7
            self._load_seen_doc(files.root)
            self.files_rev += 1

    def _load_seen_doc(self, root: Path) -> None:
        """v12: midi_seen.yaml (groups, rules, tags) into the Seen list; a bad file leaves the last good one."""
        from .midi.seen import check_doc
        from .versions import read_doc

        p = Path(root) / "midi_seen.yaml"
        try:
            self.seen.doc = check_doc(read_doc(p, "midi_seen") if p.exists() else None)
        except Exception:  # noqa: BLE001 - check_all reports it on save
            log.warning("midi_seen.yaml not loaded", exc_info=True)

    def _do_reload(self) -> list[str]:
        """Pick up edited show files without stopping. A changed patch or rig (fixtures, addresses,
        profile, limits, haze...) is rebuilt and swapped in on the next frame; what's playing is
        built again on it. Output and input settings (DMX interfaces, MIDI ports, OSC) still need
        a restart."""
        rig, look, midi = self.names
        # signature first: a save landing between the two reads then gets a rebuild on its own reload,
        # instead of the old rig being kept under the new file's signature
        sig = self._rig_sig()
        new = load_show(self.files.root, rig, look, midi)
        notes = []
        if sig != getattr(self, "_loaded_sig", None) and hasattr(self, "_loaded_sig"):
            old_rig = self.files.rig
            if new.rig.osc != old_rig.osc:
                notes.append("OSC changes take effect after a restart")
                new.rig.osc = old_rig.osc
            if new.rig.outputs != old_rig.outputs:  # v4: outputs are rebuilt live (USB interfaces reopen)
                notes += self.rebuild_outputs(new.rig.outputs)
            if new.rig.midi_inputs != old_rig.midi_inputs and self.midi_inputs is not None:
                self.midi_inputs.wanted = [w for w in new.rig.midi_inputs if w]  # its 2 s rescan opens them
            if self.midi_outputs is not None:  # v18: a MIDI out ticked in Setup opens without a restart
                self.midi_outputs.wanted = self.midi_out_wanted(new.rig)
                if not new.rig.node_midi_out:  # v19: switched off: the radio out closes
                    with self.midi_outputs._lock:
                        self.midi_outputs.open.pop(midi_bridge.OUT_PORT, None)
                self.midi_outputs.rescan()
            self.engine.swap_rig(new.rig, new.look)
            for d in self.engine.drivers:  # v19: remembered nodes (new or forgotten) for the missing-node alert
                if isinstance(d, NodeSerialDriver):
                    d.link.health.expect(new.rig.nodes)
            old_ap = self.autopilot.cfg
            self.autopilot.cfg = new.rig.autopilot
            self.autopilot.energy.cfg = new.rig.autopilot
            if (old_ap.get("timing"), old_ap.get("layers")) != (new.rig.autopilot.get("timing"), new.rig.autopilot.get("layers")):
                self.autopilot.st.layer_next.clear()  # v7: new layer timing starts its clocks from now
            self.darkness.configure(new.rig.autopilot)
            self._load_trim()  # v14
            self._loaded_sig = sig
            self.files = new
            self.ctl.files = new
            self.router.map = new.midimap
            self.router.inputs = new.inputs
            self.autopilot.drums_present = self._drums_present()  # G7
            self.ctl.replay()
            self._replay_standby()  # v27
            for d in self.engine.drivers:  # the haze machine or a light may have moved address
                if isinstance(d, NodeSerialDriver):
                    threading.Thread(target=self.send_lost_looks, args=(d.link,), name="node-lost-look", daemon=True).start()
            notes.append(f"rig {new.rig.name} updated live")
            if self.show_problem:
                notes.append("show files fixed: now running them, not the last good version")
                self.show_problem = None
            return notes
        self._loaded_sig = sig
        live = self.files.rig
        new_ap = new.rig.autopilot
        live.layout = new.rig.layout  # the layout is display only: apply now
        for fid, fx in live.patch.fixtures.items():  # groups are labels: apply now too
            if fid in new.patch.fixtures:
                fx.groups = list(new.patch.fixtures[fid].groups)
        live.exempt = resolve_exempt(live.profile, live.patch, live.present)
        live.standby = new.rig.standby  # v27: STANDBY slots / fades: live, a slot playing is rebuilt below
        new.rig, new.patch = live, self.files.patch  # keep the live patch
        self.files = new
        self.ctl.files = new
        self.router.map = new.midimap
        self.router.inputs = new.inputs
        if new_ap != live.autopilot:  # v10: FX settings / priority / timing edits: live, the Autopilot stays on
            self._apply_autopilot(new_ap)
        self._replay_standby()  # v27: an edited slot or scene plays at once
        if self.show_problem:
            notes.append("show files fixed: now running them, not the last good version")
            self.show_problem = None
        return notes

    def capture_step(self, fixtures: list[str]) -> dict[str, Any]:
        """What the chosen lights show now, as a step's `set` (step scene editor: capture)."""
        look = self.engine.look
        try:
            ids = self.engine.rig.patch.resolve(list(fixtures) or ["all"])
        except ConfigError as e:
            raise ValueError(str(e)) from e
        out: dict[str, Any] = {}
        for fid in ids:
            fl = look.fixtures.get(fid)
            fx = self.engine.rig.patch.fixtures[fid]
            if fl is None or fx.kind == Kind.HAZE:
                continue
            d: dict[str, Any] = {}
            if fl.pixels:
                d["pixels"] = [{k: round(v, 4) for k, v in c.items() if v} or "off" for c in fl.pixels]
            elif fl.colour:
                d["colour"] = {k: round(v, 4) for k, v in fl.colour.items() if v} or "off"
            if fl.pan is not None and fl.tilt is not None and not fx.type.colour_only:
                d["position"] = {"pan": round(fl.pan, 5), "tilt": round(fl.tilt, 5)}
            for k in ("gobo", "colour_wheel", "strobe", "prism"):
                v = getattr(fl, k)
                if v is not None:
                    d[k] = int(v)
            for k in ("zoom", "focus", "frost"):
                v = getattr(fl, k)
                if v is not None:
                    d[k] = round(v, 4)
            if d:
                out[fid] = d
        return out

    def _input_hit(self, inp: Any, m: Any, now: float) -> None:
        if "darkness" in inp.roles and m.type in ("control_change", "osc"):  # v6: expression pedal rides darkness
            v = m.level if getattr(m, "level", None) is not None else m.value / 127
            lvl = inp.level(round(v * 127))
            self.darkness.cc = {"input": inp.id, "describe": inp.describe(), "range": list(inp.range)}
            self.darkness.set(lvl, "cc")
            return
        if m.pressed:
            if m.type == "note" and inp.kit:
                self.kit_hits.append((time.time(), inp.id, m.value))
            if m.type == "note" and inp.roles:
                self.bus.add(inp.id, inp.roles, inp.strength(m.value), now, m.value, inp.activity_floor)  # G2: raw vel
                # v6: the drums tempo (tap pads, count-in too), with the kit zone's weight / floor / tempo flag;
                # v11: never from a Drum page test hit
                if not self.router.test_hit and self.autopilot.drum_mode:  # G7: no drum tempo with Drum mode off
                    self.ctl.tempo.hit(inp.roles, m.value, now, inp.tempo_weight, inp.tempo_floor, inp.tempo)
            if m.type == "note" and inp.trigger:
                self._kit_trigger(inp.trigger)
            self.ctl.step_input(inp.id)

    # ------------------------------------------------------------------ FX banks, ride, Flash FX (v3.3)

    def quality(self) -> Any:
        """The look quality rules. Audit L6: quality.yaml is read again only when the file changes; it used to be
        read and checked for every look played and every catalogue the page asked for."""
        from .quality import Quality, load_rules

        root = self.files.root
        try:
            st = (Path(root) / "quality.yaml").stat() if root is not None else None
            stamp: Any = (str(root), st.st_mtime_ns, st.st_size) if st is not None else None
        except OSError:
            stamp = (str(root), None)  # no file: the defaults
        cached = self._quality
        if cached is None or cached[0] != stamp:
            cached = self._quality = (stamp, Quality(load_rules(root)))
        return cached[1]

    def fx_catalogue(self) -> dict[str, Any]:
        """The FX banks for this rig: every item, whether this rig can run it (rig size scaling),
        how the lights are classified, the palettes and the quality rules."""
        from .classify import auto_rig
        from .colourtheory import hex_of
        from .fxbanks import can_run

        ar = auto_rig(self.engine.rig)
        return {"rig": ar.summary(), "items": [{**i.to_json(), "available": can_run(i, ar), "excluded": i.id in ar.excluded_fx}
                                               for i in ar.all_items()],
                "palettes": {k: {"name": v["name"], "tags": v["tags"], "moods": v.get("moods", []),
                                 "excluded": k in ar.excluded_palettes,
                                 "priority": ar.palette_priority.get(k, 3),
                                 "overridden": k in ((self.engine.rig.autopilot or {}).get("palette_settings") or {}),
                                 "swatches": [hex_of(c) for c in v["resolved"]][:6]}
                             for k, v in self.files.palettes.sets.items()},
                "pick": self.ride_pick.to_dict(), "quality": self.quality().r}

    def compose(self, pick: Any, name: str = "Autopilot") -> Any:
        """A pick as a checked scene for the running rig (rules, rig scaling)."""
        from .classify import auto_rig
        from .fxbanks import compose

        pal = self.files.palettes
        sets = pal.sets
        key = pick.palette if pick.palette in sets else next(iter(sets))
        data = compose(pick, auto_rig(self.engine.rig), list(sets[key]["colours"]), name)
        sc = parse_scene(data, self.files.patch, pal, name)
        if sets[key]["colours"]:  # v10: the kick light's colour until the FX gives it one (kicklight.py)
            cols = [pal.colour(c, f"palette {key}") for c in sets[key]["colours"]]
            # v12 8: a black slot (#000000) is colour off, so the kick light takes the first colour that isn't
            self.engine.rules.kick.palette = next((c for c in cols if any(v > 0.004 for v in c.values())), cols[0])
        return sc, data

    def ride_play(self, pick_data: dict[str, Any], fade_s: float | None = None, by: str = "ride") -> dict[str, Any]:
        """Play a Ride look now: FX + palette + ride settings (the Ride page; the autopilot uses it too)."""
        from .fxbanks import Pick

        pick = Pick.from_dict(pick_data)
        if by == "ride":  # picked by hand on the Ride page: the autopilot (if on) carries on from it
            self.autopilot.note_manual_pick(pick, self.engine.clock())
        sc, data = self.compose(pick)
        if sc.uses_intensity and self.engine.rig.profile.master_gate:
            raise ValueError(f"{sc.name} {INTENSITY_RULE1}")
        fade = (pick.ride.fade * 4.0) if fade_s is None else fade_s
        issues = self.quality().combo_issues(pick, "mid")
        # audit L6: one look at a time from here. The Ride page (a web thread) and the Autopilot (its own thread)
        # both come through, and the player kept here must be the one handed to the show.
        with self.ctl.lock:
            self.ride_pick = pick
            label = " + ".join(x for x in (pick.move, pick.colour) if x) + f" · {pick.palette}"
            if by == "replay":  # v10: rebuilt after an edit - labelled as it was
                by = "autopilot" if self.autopilot.is_on() and self.autopilot.current_pick() == pick else "look"
            prefix = "Autopilot" if by == "autopilot" else "Autopilot look"
            self.darkness.fade = pick.ride.fade  # soft black edges and easing follow the look's fade
            now = self.engine.clock()
            player = ScenePlayer(sc, self.engine.rig, now, self.ctl.tempo.eff,  # v6: darkness for Autopilot looks only
                                 darkness=self.darkness, edge=pick.ride.fade,
                                 dark_exp=float(self.autopilot.cfg.get("darkness_exponent", 2.0)))  # v10: perceived
            before = self._ride_live()
            cut_at: float | None = None
            kind = "crossfade"
            if before is not None:  # v10: carry the FX clock; only a new Colour FX crossfades, and not for long
                player.carry(before[1], now)
                if before[0].to_dict() == pick.to_dict():
                    fade, kind = 0.0, "blend"  # nothing changed (a darkness-only change): same FX, same time
                elif before[0].colour != pick.colour:
                    fade, cut_at = self._fx_change_fade(fade, now)
                elif self._shape_timing_changed(before[1], player):
                    # v20: a pile / moving block at a new speed or timing: two of them blended show two shapes. Cut on the
                    # next beat instead, with the effect clock carried to that moment so the shape goes on where it was.
                    fade, cut_at, kind = 0.0, self._next_beat(now), "cut"
                    player.carry(before[1], cut_at)
                else:  # same Colour FX at the same time: only its colours (palette) / the heads change over the fade
                    kind = "blend"
                    fade = self._fade_cap(fade)  # v20: blends are capped like crossfades (crossfade_cap_s, one bar)
            self._ride_player, self._ride_pick_live = player, pick
            self.ctl.select_ride(f"{prefix}: {label}", player, sc, fade, manual=by != "autopilot", cut_at=cut_at)
            self._xfade_note(now, fade if cut_at is None else 0.0, kind if cut_at is None or kind == "cut" else "cut")
        return {"ok": True, "playing": label, "issues": issues, "scene": data}

    # ------------------------------------------------------------------ v10: intensity curves (items 2-4, 9)

    def curves_view(self) -> dict[str, Any]:
        """Every fixture type's light and output curve (and this rig's override), minimum on and 16-bit status."""
        from .intensity import is_linear, samples, to_yaml

        rig = self.engine.rig
        used = {f.type.key for f in rig.fixtures}
        out = {}
        for k, t in rig.patch.types.items():
            if t.kind == Kind.HAZE:
                continue
            oc = t.output_curve
            fine = t.fine_colour or (t.fine_dimmer and t.pixels <= 1)
            out[k] = {"name": t.name, "in_rig": k in used, "light_curve": to_yaml(t.light_curve),
                      "light_curve_backup": to_yaml(t.light_curve_backup) if t.light_curve_backup is not None else None,
                      "fixture_curve_mode": t.fixture_curve_mode, "output_curve": to_yaml(oc),
                      "type_output_curve": to_yaml(t.output_curve), "rig_override": False,
                      "min_on": round(t.min_on * 100, 2), "fine": fine,
                      "warning": None if fine or is_linear(oc) else "8-bit with a curve: few steps near black",
                      "output_samples": samples(oc, 11), "light_samples": samples(t.light_curve, 11)}
        return {"types": out, "rig": rig.name}

    def set_curve(self, type_key: str, which: str, curve: Any, scope: str = "type",
                  rig_name: str | None = None) -> dict[str, Any]:
        """A type's light or output curve (a name or 2-11 points in %), on the fixture type (v15: no rig override;
        scope 'rig' is refused). Checked, backed up, saved at once (v12 7.1); refused under gig lock."""
        with self.store.edit():  # read and write as one step (v12); the reload after, outside the store lock
            bid = self._set_curve(type_key, which, curve, scope, rig_name)
        self.reload()
        return {"ok": True, "backup": bid, **self.curves_view()["types"][type_key]}

    def _set_curve(self, type_key: str, which: str, curve: Any, scope: str, rig_name: str | None) -> str:
        from .intensity import LIGHT_NAMED, NAMED, parse_curve, to_yaml

        rig = self.engine.rig
        if type_key not in rig.patch.types:
            raise ValueError(f"no fixture type {type_key!r}")
        if which not in ("light", "output"):
            raise ValueError("which is light or output")
        if scope != "type":  # v15: no rig override (the Rig tab's table moved to Fixture types)
            raise ValueError("curves live on the fixture type since v15 (Fixtures › Fixture types)")
        c = parse_curve(curve, f"{type_key} {which}_curve", LIGHT_NAMED if which == "light" else NAMED)
        data = self.store.read("fixtures", "fixtures")
        t = dict(data["types"][type_key])
        if which == "light" and to_yaml(c) != t.get("light_curve", "linear"):
            t["light_curve_backup"] = t.get("light_curve", "linear")
        t[f"{which}_curve"] = to_yaml(c)
        data["types"][type_key] = t
        bid = self.store.put("fixtures", "fixtures", data, f"curves: {type_key} {which} curve")
        return bid

    def set_palette_moods(self, palettes: str | list[str], moods: list[str]) -> dict[str, Any]:
        """v12 item 4: which Autopilot moods (low / mid / high) one or more palettes play in. A built-in palette is
        copied into palettes.yaml with the new moods (as editing its colours does). Backed up; gig-locked."""
        from .palettes import CURATED, MOODS

        keys = [palettes] if isinstance(palettes, str) else list(palettes)
        if not keys:
            raise ValueError("name at least one palette")
        if isinstance(moods, str):
            moods = [moods]
        if any(m not in MOODS for m in moods):
            raise ValueError("moods are low, mid and high")
        with self.store.edit():
            data = self.store.read("palettes")
            sets = dict(data.get("palettes") or {})
            for k in keys:
                if k in sets:
                    v = dict(sets[k])
                elif k in CURATED:
                    v = {f: (list(x) if isinstance(x, list) else x) for f, x in CURATED[k].items()}
                else:
                    raise ValueError(f"no palette {k!r}")
                v["moods"] = [m for m in MOODS if m in moods]
                sets[k] = v
            data["palettes"] = sets
            bid = self.store.put("palettes", "", data, f"palette moods: {', '.join(keys)} -> {', '.join(moods) or 'none'}")
        self.reload()
        return {"ok": True, "backup": bid, "palettes": {k: self.files.palettes.sets[k]["moods"] for k in keys}}

    def set_fixture_look(self, fixture: str | list[str] | None = None, type_key: str | None = None,
                         size: float | None = None, cell: str | None = None) -> dict[str, Any]:
        """v10 item 10: how lights are drawn on the layout - per light (this rig's layout) or the type's default.
        size 0.5-3x, cell square | circle; 'default' / 0 clears back to the type's (or 1x square)."""
        from .fixtures import parse_look

        if fixture and type_key:
            raise ValueError("give fixture(s) or a type, not both")
        clear_size, clear_cell = size in (0, "default"), cell in ("", "default")
        look = parse_look({k: v for k, v in (("size", size), ("cell", cell)) if v is not None and v not in (0, "", "default")},
                          "look")
        if type_key:
            data = self.store.read("fixtures", "fixtures")
            if type_key not in data.get("types", {}):
                raise ValueError(f"no fixture type {type_key!r}")
            t = dict(data["types"][type_key])
            lk = {**(t.get("look") or {}), **look}
            for k, clear in (("size", clear_size), ("cell", clear_cell)):
                if clear:
                    lk.pop(k, None)
            if lk:
                t["look"] = lk
            else:
                t.pop("look", None)
            data["types"][type_key] = t
            bid = self.store.put("fixtures", "fixtures", data, f"layout look for type {type_key}")
            self.reload()
            return {"ok": True, "backup": bid, "type": type_key, "look": lk}
        ids = [fixture] if isinstance(fixture, str) else list(fixture or [])
        if not ids:
            raise ValueError("give fixture(s) or a type")
        ids = self.engine.rig.patch.resolve(ids)
        from .layout import full_layout

        lay = {fid: p.to_dict() for fid, p in full_layout(self.engine.rig).items()}
        for fid in ids:
            if fid not in lay:
                raise ValueError(f"{fid} isn't on the layout")
            lay[fid].update(look)
            if clear_size:
                lay[fid].pop("size", None)
            if clear_cell:
                lay[fid].pop("cell", None)
        bid = self.save_layout(lay)
        return {"ok": True, "backup": bid, "fixtures": ids, "look": look}

    def set_min_on(self, type_key: str, value: float) -> dict[str, Any]:
        """A type's minimum on (0-50 %): below it the level sent is 0."""
        with self.store.edit():  # read and write as one step (v12); the reload after, outside the store lock
            bid = self._set_min_on(type_key, value)
        self.reload()
        return {"ok": True, "backup": bid, **self.curves_view()["types"][type_key]}

    def _set_min_on(self, type_key: str, value: float) -> str:
        data = self.store.read("fixtures", "fixtures")
        if type_key not in data.get("types", {}):
            raise ValueError(f"no fixture type {type_key!r}")
        v = float(value)
        if not 0 <= v <= 50:
            raise ValueError("min_on is 0-50 (%)")
        t = dict(data["types"][type_key])
        if v:
            t["min_on"] = v
        else:
            t.pop("min_on", None)
        data["types"][type_key] = t
        return self.store.put("fixtures", "fixtures", data, f"curves: {type_key} minimum on {v} %")

    # ------------------------------------------------------------------ v10: edits never stop the Autopilot

    def _replay_ride(self) -> bool:
        """After a rig edit: rebuild the Ride / Autopilot look playing on the new rig, keeping its FX clock
        (showctl.replay). True if there was one to rebuild."""
        from .fade import top

        live = self._ride_live()
        try:
            if live is not None:
                self.ride_play(live[0].play_dict(), fade_s=0.0, by="replay")
                return True
            sc = getattr(self, "_ride_scene", None)
            with self.engine.lock:
                src = top(self.engine.source)
            if sc is not None and src is sc[1] and sc[0] in self.files.scenes:
                self._autopilot_scene(sc[0], 0.0)
                return True
        except Exception:  # a look the edited rig can't take: the static look, the Autopilot stays on
            log.exception("couldn't rebuild the Ride look after the rig edit")
        return False

    def _apply_autopilot(self, cfg: dict[str, Any]) -> None:
        """v10: a new `autopilot:` block applied live - no rig swap, no replay. The look playing carries on;
        if it's a Ride / Autopilot look it's rebuilt with the new settings on its own clock."""
        old_ap = self.autopilot.cfg
        self.engine.rig.autopilot = cfg
        self.files.rig.autopilot = cfg
        self.autopilot.cfg = cfg
        self.autopilot.energy.cfg = cfg
        if (old_ap.get("timing"), old_ap.get("layers")) != (cfg.get("timing"), cfg.get("layers")):
            self.autopilot.st.layer_next.clear()  # new layer timing starts its clocks from now
        self.darkness.configure(cfg)
        self._load_trim()  # v14
        if self.ctl.mode == "ride":
            self._replay_ride()

    # ------------------------------------------------------------------ v10: no static spells

    def _ride_live(self) -> tuple[Any, ScenePlayer] | None:
        """(pick, player) of the Ride / Autopilot look really playing (the end of any crossfade), or None."""
        from .fade import top

        p = self._ride_player
        with self.engine.lock:
            src = top(self.engine.source)
        if p is None or src is not p or self.ctl.mode != "ride" or self._ride_pick_live is None:
            return None
        return self._ride_pick_live, p

    @staticmethod
    def _shape_timing_changed(old: Any, new: Any) -> bool:
        """v20: a layer running the same phase-shaped FX (Stack, Fill, Bounce ...) with different timing (anything but
        its colours) in the new look."""
        from .effects import REGISTRY

        olds = old._layers
        for i, (ly, _f) in enumerate(new._layers):
            if i >= len(olds) or ly.effect is None or olds[i][0].effect != ly.effect:
                continue
            eff = REGISTRY.get(ly.effect)
            if eff is None or not eff.phase_shaped:
                continue
            a = {k: v for k, v in olds[i][0].params.items() if "colour" not in k}
            b = {k: v for k, v in ly.params.items() if "colour" not in k}
            if a != b or olds[i][0].shift != ly.shift:
                return True
        return False

    def _next_beat(self, now: float) -> float:
        """When the next beat falls, in real time (the tempo's beat, or 0.5 s with no tempo)."""
        from .tempo import BEAT_S

        tempo = self.ctl.tempo
        rate = getattr(tempo, "rate", 1.0) or 1.0
        e = tempo.eff(now)
        nxt = (int(e / BEAT_S) + 1) * BEAT_S
        return now + max(0.0, (nxt - e) / rate)

    def _fade_cap(self, fade: float) -> float:
        """`crossfade_cap_s`, and one bar when a BPM is known: the longest an Autopilot change blends two looks."""
        from .tempo import BEAT_S

        tempo = self.ctl.tempo
        cap = float(self.autopilot.cfg.get("crossfade_cap_s", 2.0))
        if getattr(tempo, "bpm", None):
            cap = min(cap, 4 * BEAT_S / (getattr(tempo, "rate", 1.0) or 1.0))
        return min(fade, cap)

    def _fx_change_fade(self, fade: float, now: float) -> tuple[float, float | None]:
        """A new Colour FX: crossfade capped at `crossfade_cap_s` or one bar (whichever is shorter), or with
        `crossfade_cut_on_beat` a cut on the next beat. Returns (fade, cut time or None)."""

        if self.autopilot.cfg.get("crossfade_cut_on_beat"):
            return 0.0, self._next_beat(now)
        return self._fade_cap(fade), None

    def _xfade_note(self, now: float, fade: float, kind: str = "crossfade") -> None:
        """Count the time spent in crossfades of one Colour FX into another (Now playing / autopilot_status
        diagnostics). A blend (same FX, new palette or move) isn't a crossfade: one FX keeps running."""
        st = self._xfade
        if st["since"] is None:
            st["since"] = now
        last = st.get("last")
        if last is not None and last["at"] + last["fade_s"] > now:  # v20: the one before was cut short by this one
            last["ran_s"] = round(now - last["at"], 3)
        st["last"] = {"kind": kind, "fade_s": round(max(0.0, fade), 3), "at": now, "ran_s": None}
        if kind != "crossfade":
            st["blends"] += 1 if fade > 0 else 0
            return
        if st["end"] > now:  # a fade cut short by this one
            st["total"] -= st["end"] - now
        st["end"] = now + max(0.0, fade)
        st["total"] += max(0.0, fade)
        st["count"] += 1 if fade > 0 else 0

    def crossfade_status(self, now: float) -> dict[str, Any]:
        st = self._xfade
        span = now - st["since"] if st["since"] is not None else 0.0
        done = st["total"] - max(0.0, st["end"] - now)
        p = self._ride_player
        live = self._ride_live()
        return {"running": st["end"] > now, "left_s": round(max(0.0, st["end"] - now), 2),
                "count": st["count"], "blends": st["blends"], "share": round(done / span, 3) if span > 0 else 0.0,
                "fx_clock_s": round(p.clock(now), 2) if (p is not None and live is not None) else None,
                "last": self._last_change(now)}

    def _last_change(self, now: float) -> dict[str, Any] | None:
        """v20: the last Autopilot change: crossfade, blend or cut, the fade it asked for and how long it really ran."""
        last = self._xfade.get("last")
        if last is None:
            return None
        ran = last["ran_s"] if last["ran_s"] is not None else round(min(last["fade_s"], max(0.0, now - last["at"])), 3)
        return {"kind": last["kind"], "fade_s": last["fade_s"], "ran_s": ran, "ago_s": round(now - last["at"], 2)}

    # ------------------------------------------------------------------ autopilot and Ride controls (v3.4)

    def moment_player(self, look: dict[str, Any]) -> tuple[Any, Any, str]:
        """v7 / v27: the player for a between-songs / walk-on / walk-off / STANDBY look - a pre-built scene (`{scene:
        id}`) or a generated look ({colour, move, palette, feel}) - played as authored: no Darkness, no layer timing.
        Returns (player, scene, label). The one path for every "moment" look (the between-songs picker writes these)."""
        from .fxbanks import Pick

        now = self.engine.clock()
        if isinstance(look, dict) and "scene" in look:
            key = str(look["scene"])
            sc = self.files.scenes.get(key)
            if sc is None:
                raise ValueError(f"no scene {key!r}")
            return ScenePlayer(sc, self.engine.rig, now, self.ctl.tempo.eff), sc, sc.name
        pick = Pick.from_dict(look)
        sc, _data = self.compose(pick)
        if sc.uses_intensity and self.engine.rig.profile.master_gate:
            raise ValueError(f"{sc.name} {INTENSITY_RULE1}")
        label = " + ".join(x for x in (pick.move, pick.colour) if x) + f" · {pick.palette}"
        return ScenePlayer(sc, self.engine.rig, now, self.ctl.tempo.eff), sc, label

    def _autopilot_scene(self, key: str, fade_s: float) -> None:
        """v7: a pre-built scene as the between-songs / walk-on / walk-off look: played as authored (no
        Darkness, no layer timing); the autopilot stays on and takes over again when the song starts."""
        player, sc, _label = self.moment_player({"scene": key})
        self.ctl.select_ride(f"Autopilot: {sc.name}", player, sc, fade_s, manual=False)
        self._ride_scene = (key, player)  # v10: rebuilt after a rig edit

    # ------------------------------------------------------------------ v27: the STANDBY key

    def standby_cfg(self) -> Any:
        from .standby import StandbyConfig

        return self.engine.rig.standby or StandbyConfig()

    def set_standby(self, on: bool | None = None, slot: int | None = None, by: str = "ui") -> str:
        """v27 STANDBY: on plays a slot's scene (None = the default slot) over everything but BLACKOUT and MASTER off,
        until it's turned off here (key, quick menu, MIDI, MCP / API) - nothing else ends it. On with STANDBY already
        on swaps straight to that slot (a crossfade). Off fades back to what was playing (On exit: resume), or to the
        Autopilot's next look (On exit: next). A performance control: works under gig lock."""
        cfg = self.standby_cfg()
        e = self.engine
        cur = e.standby
        want = (cur is None) if on is None else bool(on)
        if not want:
            if cur is None:
                return "STANDBY is off"
            return self._standby_off(cfg, by)
        if slot is None:
            slot = cfg.default
        if not isinstance(slot, int) or isinstance(slot, bool) or not 1 <= slot <= len(cfg.slots):
            raise ValueError(f"standby slot 1-{len(cfg.slots)}")
        s = cfg.slot(slot)
        try:
            player, sc, label = self.moment_player(s["look"])
        except ConfigError as err:
            raise ValueError(f"STANDBY {s['name']}: {err}") from err
        e.set_standby(player, sc, slot, s["name"], cfg.fade_in, label)
        self.autopilot.pause(True, e.clock())
        log.info("STANDBY on: slot %s %s (%s)", slot, s["name"], by)
        return f"STANDBY on: {s['name']}" if cur is None else f"STANDBY: {s['name']}"

    def _standby_off(self, cfg: Any, by: str) -> str:
        e, ap = self.engine, self.autopilot
        now = e.clock()
        ap.pause(False, now)  # the Autopilot's clocks move on by the time STANDBY was on
        nxt = cfg.on_exit == "next" and ap.st.on and ap.st.held_look is None
        if nxt:  # a new look underneath first, so the fade back lands on it
            try:
                ap.change(now, "standby_exit", fade=0.0)
            except Exception:  # the look that was playing comes back instead
                log.exception("STANDBY off: no next look")
        e.end_standby(cfg.fade_out)
        log.info("STANDBY off (%s, %s)", by, "next look" if nxt else "resume")
        return "STANDBY off" + (": next look" if nxt else "")

    def standby_slot(self, n: int) -> str:
        """v27 MIDI `standby_slot_n`: off -> on with slot n; on with another slot -> swap; on with slot n -> off."""
        cur = self.engine.standby
        if cur is not None and cur.slot == n:
            return self.set_standby(False, by="slot")
        return self.set_standby(True, n, by="slot")

    def _replay_standby(self) -> None:
        """v27: after a show file edit, the slot playing is built again from the saved settings (no fade)."""
        cur = self.engine.standby
        if cur is None:
            return
        cfg = self.standby_cfg()
        try:
            s = cfg.slot(cur.slot)
            player, sc, label = self.moment_player(s["look"])
            with self.engine.lock:
                if self.engine.standby is cur:
                    cur.source = cur.shown = player
                    cur.scene, cur.name, cur.label = sc, s["name"], label
        except Exception:  # the old player keeps playing (the edit is reported where it was saved)
            log.exception("STANDBY: couldn't rebuild slot %s after the edit", cur.slot)

    def save_standby(self, changes: dict[str, Any]) -> dict[str, Any]:
        """v27: STANDBY settings (slots, default, fades, on exit, start-up) merged into the running rig's `standby:`
        block, checked, backed up. A store edit: refused under gig lock (the key itself still works)."""
        from .standby import merge_standby

        if not isinstance(changes, dict) or not changes:
            raise ValueError("no standby settings given")
        rig_name = self.names[0]
        with self.store.edit():
            data = self.store.read("rig", rig_name)
            try:
                data["standby"] = merge_standby(data.get("standby"), changes)
            except ConfigError as err:
                raise ValueError(str(err)) from err
            for i, s in enumerate(data["standby"]["slots"], 1):  # a scene that isn't in the show is refused here
                sk = s["look"].get("scene") if isinstance(s.get("look"), dict) else None
                if sk is not None and sk not in self.files.scenes:
                    raise ValueError(f"standby slot {i}: no scene {sk!r}")
            bid = self.store.put("rig", rig_name, data, f"standby settings ({', '.join(changes)}) on rig {rig_name}")
        self.reload()
        return {"backup": bid, "config": self.standby_cfg().to_dict(), **self.standby_status()}

    def standby_status(self) -> dict[str, Any]:
        """v27: what the STANDBY key shows and now_playing / autopilot_status report."""
        e = self.engine
        with e.lock:
            sb, now = e.standby, e.clock()
            drum, fading = e.drum, e._standby_out is not None
        return {"standby": sb is not None, "standby_slot": sb.slot if sb else None,
                "standby_name": sb.name if sb else None,
                "standby_scene": sb.label if sb is not None else None,
                "standby_for_s": round(now - sb.since, 1) if sb else None,
                "drum_suspended": bool(sb is not None and drum), "standby_fading": fading,
                "standby_needs_master": bool(sb is not None and e.rig.profile.master_gate and not e.master)}

    def _manual_pick(self) -> None:
        """The band picked a look, scene or show by hand: the autopilot steps aside (and a held look ends, v15)."""
        if self.autopilot.st.on:
            self.autopilot.set_on(False, self.engine.clock())
        elif self.autopilot.st.held_look is not None:
            self.autopilot.release()

    # ------------------------------------------------------------------ v15: Looks (saved looks held)

    def hold_look(self, key: str, mode: str | None = None) -> str:
        """Play a saved look (preset) and hold it: the Autopilot won't change the look until it's exited. With the
        Autopilot off, what was playing (show, scene, a look or the static look) comes back on exit. MASTER, DRUM, haze
        and the rules are untouched. A performance control: works under gig lock."""
        pre = (self.files.presets or {}).get(key)
        if pre is None:
            raise ValueError(f"no saved look {key!r}")
        ap = self.autopilot
        frm = self._playing_ref() if ap.st.held_look is None and not ap.st.on else None
        self.ride_play(pre["pick"], by="look")
        ap.hold_look(key, str(pre.get("name") or key), mode, self.engine.clock(), frm)
        return f"holding {pre.get('name') or key}"

    def exit_look(self, play: bool = True) -> str:
        """End a held look: back to the Autopilot (a new look now unless play=False), or, with the Autopilot off, to
        what was playing before."""
        ap = self.autopilot
        if ap.st.held_look is None:
            return "no saved look held"
        frm = ap.release()
        if ap.st.on:
            if play:
                ap.change(self.engine.clock(), "look_exit")
            return "back to the Autopilot"
        self._restore_playing(frm)
        return "back to what was playing"

    def _held_end(self, now: float, mode: str) -> None:
        """The Autopilot's tick: "This song" ended at a between-songs gap (the between-songs look follows when it's
        on), or "1 look" ran its time."""
        try:
            self.exit_look(play=not (mode == "song" and self.autopilot.st.on and self.autopilot.cfg["between"]["on"]))
        except Exception:  # the Autopilot thread must keep running
            log.exception("ending a held look failed")

    def _playing_ref(self) -> tuple[Any, ...]:
        c = self.ctl
        if c.mode == "show" and c.show is not None:
            return ("show", c.show.key, c.set_name)
        if c.mode == "scene" and c.scene_key:
            return ("scene", c.scene_key)
        if c.mode == "ride":
            return ("ride", self.ride_pick.to_dict())
        return ("look",)

    def _restore_playing(self, frm: Any) -> None:
        kind = frm[0] if isinstance(frm, tuple) and frm else "look"
        try:
            if kind == "show" and frm[1] in self.files.shows:
                return self.ctl.select_show(frm[1], frm[2])
            if kind == "scene" and frm[1] in self.files.scenes:
                return self.ctl.select_scene(frm[1])
            if kind == "ride":
                self.ride_play(frm[1], by="look")
                return None
        except Exception:  # gone or broken since: the static look rather than the held one
            log.exception("putting back %s after a held look failed", frm)
        self.ctl.select_look()

    def _setlist_walk(self, which: str) -> None:
        if self.autopilot.st.on:
            self.autopilot.walk(which, self.engine.clock())

    def look_ratings(self) -> dict[str, int]:
        return dict(getattr(self.files, "ratings", {}) or {})

    def preset_picks(self) -> dict[str, Any]:
        return {k: v["pick"] for k, v in (getattr(self.files, "presets", {}) or {}).items()}

    def _song_auto(self, presets: list[str] | None, mood: str | None) -> None:
        """A setlist song run by the autopilot on some presets only (None: back to any look)."""
        ap, now = self.autopilot, self.engine.clock()
        ap.limit_to(presets)
        if presets is None:
            return
        if mood:
            ap.st.mood, ap.st.mood_manual = mood, True
        if ap.st.on:
            ap.change(now, "preset")
        else:
            ap.set_on(True, now)

    # ------------------------------------------------------------------ presets, ratings, generator (v3.5)

    def generator(self, seed: str | None = None, autopilot: bool = False) -> Any:
        from .classify import auto_rig
        from .generator import Context, Generator

        ctx = Context(auto_rig(self.engine.rig), self.files.palettes.sets, self.quality(), self.look_ratings())
        return Generator(ctx, seed if seed is not None else time.strftime("%Y%m%d%H%M%S"), autopilot)

    def play_preset(self, key: str) -> dict[str, Any]:
        pre = (self.files.presets or {}).get(key)
        if pre is None:
            raise ValueError(f"no preset {key!r}")
        return self.ride_play(pre["pick"])

    def save_preset(self, key: str, name: str | None = None, tags: list[str] | None = None,
                    pick: dict[str, Any] | None = None) -> str:
        """Save a look as a preset (the Ride page's current look when no pick is given)."""
        from .presets import ID

        if not ID.match(key):
            raise ValueError("preset names use lower case letters, digits, _ or -")
        data = self.store.read("presets")
        presets = data.setdefault("presets", {}) or {}
        data["presets"] = presets
        presets[key] = {"name": name or key.replace("_", " ").capitalize(), "tags": list(tags or []),
                        "pick": pick if pick is not None else self._clean_pick(self.ride_pick.to_dict())}
        bid = self.store.put("presets", "", data, f"preset {key}")
        self.reload()
        return bid

    def delete_preset(self, key: str) -> str:
        from .presets import STARTERS

        data = self.store.read("presets")
        if key not in (data.get("presets") or {}):
            raise ValueError(f"{key} is a starter preset" if key in STARTERS else f"no preset {key!r}")
        used = [u for u in self.store._files_using(lambda d: _uses_preset(d, key))]
        if used:
            raise ValueError(f"preset {key} is still used: {', '.join(used)}")
        del data["presets"][key]
        bid = self.store.put("presets", "", data, f"delete preset {key}")
        self.reload()
        return bid

    @staticmethod
    def _clean_pick(d: dict[str, Any]) -> dict[str, Any]:
        defaults = {"speed": 1.0, "fade": 0.5, "fan": 0.5, "size": 0.5, "shift": 0.0}
        from .fxbanks import norm_pick

        d = norm_pick(d)
        out = {k: v for k, v in d.items() if v not in (None, {}, "")}
        out["feel"] = {k: v for k, v in d.get("feel", {}).items() if defaults.get(k) != v}
        if not out["feel"]:
            out.pop("feel")
        return out

    def rate_look(self, pick: dict[str, Any] | str, value: int) -> str:
        """Thumbs up (1), down (-1), ban (-2) or clear (0) a look (look review page)."""
        from .presets import look_key

        if value not in (1, -1, -2, 0):
            raise ValueError("rating is 1 (liked), -1 (disliked), -2 (banned) or 0 (clear)")
        key = pick if isinstance(pick, str) else look_key(pick)
        data = self.store.read("ratings")
        looks = data.setdefault("looks", {}) or {}
        data["looks"] = looks
        if value == 0:
            looks.pop(key, None)
        else:
            looks[key] = value
        bid = self.store.put("ratings", "", data, f"rate {key}: {value}")
        self.reload()
        return bid

    def review_looks(self, mood: str | None = None, bank: str | None = None, palette: str | None = None,
                     offset: int = 0, limit: int = 40) -> dict[str, Any]:
        """Every look the rig can do (or a filtered subset), in a fixed order, with its rating."""
        from .classify import auto_rig
        from .fxbanks import available

        ar = auto_rig(self.engine.rig)
        moves: list[str | None] = [None, *[i.id for i in available(ar, "move", mood)]]
        colours = [i.id for i in available(ar, "colour", mood)]
        pals = [palette] if palette else list(self.files.palettes.sets)
        if bank == "move":
            colours = ["static"]
        elif bank == "colour":
            moves = [None]
        looks = [{"move": m, "colour": c, "palette": p} for p in pals for c in colours for m in moves]
        ratings = self.look_ratings()
        from .presets import look_key

        rows = [{**lk, "key": look_key(lk), "rating": ratings.get(look_key(lk), 0)} for lk in looks]
        return {"total": len(rows), "offset": offset, "looks": rows[offset:offset + limit]}

    def capture_look(self, key: str, name: str | None = None, pick_data: dict[str, Any] | None = None) -> str:
        """"Save this look": what's showing now as a scene (a Ride / autopilot look as its layers,
        anything else as a still of every light), ready to edit in the scene builder. v15: or a saved look's pick
        (Looks › ⋯ › Save as a scene)."""
        from .fxbanks import Pick
        from .store import NAME

        if not NAME.match(key):
            raise ValueError("scene names use lower case letters, digits, _ or -")
        if pick_data is not None or self.ctl.mode == "ride":
            if pick_data is not None:
                pick = Pick.from_dict(pick_data)
            elif self.autopilot.st.on and self.autopilot.st.pick and self.autopilot.st.held_look is None:
                pick = self.autopilot.st.pick
            else:
                pick = self.ride_pick
            gen = self.generator("capture")
            data = gen.scene(pick, name or key.replace("_", " ").capitalize(), self.autopilot.st.mood, None)
            data["generated"]["seed"] = "capture"
        else:
            still = self.capture_step(["all"])
            data = {"name": name or key.replace("_", " ").capitalize(),
                    "layers": ([{"fixtures": [fid], **attrs} for fid, attrs in still.items()]
                               or [{"fixtures": ["all"], "colour": "off"}]),
                    "generated": {"seed": "capture", "from": self.ctl.describe()}}
        bid = self.store.put("scene", key, data, f"capture look as scene {key}")
        self.reload()
        return bid

    def generate(self, kind: str, b: dict[str, Any]) -> dict[str, Any]:
        """Write generated scenes / a show / starter shows for a setlist (validated, backed up)."""
        from .generator import PLAN_DEFAULT, slug, song_plan
        from .versions import stamped

        gen = self.generator(str(b.get("seed") or "") or None)
        changes: dict[Any, str | None] = {}
        made: dict[str, list[str]] = {"scenes": [], "shows": []}

        def add(kind_: str, k: str, data: dict[str, Any]) -> None:
            p = self.store.path(kind_, k)
            if p.exists() and not b.get("overwrite"):
                raise ValueError(f"{p.relative_to(self.files.root).as_posix()} already exists (generate again with overwrite)")
            changes[p] = self.store.text_for(p, stamped(data))
            made["scenes" if kind_ == "scene" else "shows"].append(k)

        if kind == "scenes":
            for k, data in gen.scenes(str(b.get("mood", "mid")), b.get("style"), b.get("palette"), int(b.get("count", 4)),
                                      str(b.get("prefix") or f"gen_{gen.seed}")).items():
                add("scene", k, data)
        elif kind == "show":
            plan = [(str(x["section"]), str(x["mood"]), int(x.get("length", 1))) for x in b.get("plan") or []] or PLAN_DEFAULT
            show, scenes = gen.show(str(b.get("name") or "Generated show"), plan, b.get("style"), b.get("palette"),
                                    float(b.get("hold_s", 30)))
            for k, data in scenes.items():
                add("scene", k, data)
            add("show", slug(str(b.get("name") or "generated_show")), show)
        elif kind == "setlist":
            key = str(b.get("setlist") or "")
            if key not in self.files.setlists:
                raise ValueError(f"no setlist {key!r}")
            for song in self.files.setlists[key].songs:
                plan, hold = song_plan(song.mood, song.bpm)
                show, scenes = gen.show(song.name, plan, b.get("style"), b.get("palette"), hold)
                for k, data in scenes.items():
                    add("scene", k, data)
                add("show", slug(song.name, "song"), show)
        else:
            raise ValueError("generate scenes, show or setlist")
        bid = self.store.apply(changes, f"generate {kind}: {', '.join(made['shows'] or made['scenes'])}")
        self.reload()
        return {"ok": True, "backup": bid, "seed": gen.seed, **made}

    def reroll(self, locks: list[str], mood: str | None = None, seed: str | None = None) -> dict[str, Any]:
        """Lock and re-roll on the Ride page: keep the locked parts of the current look, new rest."""
        gen = self.generator(seed, autopilot=True)
        p = gen.reroll(self.ride_pick, tuple(locks), mood or self.autopilot.st.mood)
        return self.ride_play(p.to_dict())

    def more_like_this(self, n: int = 4, seed: str | None = None) -> list[dict[str, Any]]:
        return [p.to_dict() for p in self.generator(seed, autopilot=True).more_like(self.ride_pick, n)]

    def exclude_fx(self, item: str, excluded: bool) -> dict[str, Any]:
        """Leave an FX type out of the autopilot's picks (or put it back): v8 priority 0, saved in the rig
        file; putting it back restores the priority it had. It can still be played by hand. Allowed under
        gig lock (a type misbehaving mid-gig), like "Use this instead"."""
        from . import fxoverrides as fo

        it = self.rig_auto().item(item)
        if it is None or it.bank == "flash":
            raise ValueError(f"no autopilot FX type {item!r}")
        verb = "leave out" if excluded else "put back"
        out = self._edit_fx(item, lambda ov: fo.exclude(ov, excluded), f"autopilot: {verb} {it.label}", recovery=True)
        return {**out, "excluded": sorted(self.rig_auto().excluded_fx)}

    def exclude_palette(self, palette: str, excluded: bool) -> dict[str, Any]:
        """v7 palette bank: leave a palette out of the autopilot's picks (or put it back). A tap still plays it."""
        from . import fxoverrides as fo

        sets = self.files.palettes.sets
        if palette not in sets:
            raise ValueError(f"no palette {palette!r}")
        verb = "leave out" if excluded else "put back"
        out = self._edit_fx(palette, lambda ov: fo.exclude(ov, excluded), f"autopilot: {verb} palette {sets[palette]['name']}",
                            recovery=True, block="palette_settings")
        return {**out, "excluded": sorted(self.rig_auto().excluded_palettes)}

    def rig_auto(self) -> Any:
        from .classify import auto_rig

        return auto_rig(self.engine.rig)

    def _edit_fx(self, key: str, fn: Any, note: str, *, recovery: bool = False, block: str | None = None) -> dict[str, Any]:
        """Change one entry of the rig's `autopilot: fx / variants / palette_settings` (v8), checked and backed
        up. `fn` gets the entry's overrides (a copy) and returns the new ones ({} = back to defaults)."""
        return self._edit_fx_many({key: fn}, note, recovery=recovery, block=block)

    def _edit_fx_many(self, fns: dict[str, Any], note: str, *, recovery: bool = False,
                      block: str | None = None) -> dict[str, Any]:
        """_edit_fx for several entries at once: one check, one backup, one undo step (v22: moods on several FX)."""
        from .autopilot import parse_config
        from .fixtures import ConfigError

        rig_name = self.names[0]
        data = self.store.read("rig", rig_name)
        ap = dict(data.get("autopilot") or {})
        for key, fn in fns.items():
            blk = block or ("variants" if key in (ap.get("variants") or {}) else "fx")
            entries = dict(ap.get(blk) or {})
            new = fn(dict(entries.get(key) or {}))
            if new is None or (not new and blk != "variants"):
                entries.pop(key, None)
            else:
                entries[key] = new
            if entries:
                ap[blk] = entries
            else:
                ap.pop(blk, None)
        try:
            parse_config(ap)
        except ConfigError as e:
            raise ValueError(str(e)) from e
        if ap:
            data["autopilot"] = ap
        else:
            data.pop("autopilot", None)
        if recovery:
            with self.store.recovery():
                bid = self.store.put("rig", rig_name, data, f"{note} on rig {rig_name}")
        else:
            bid = self.store.put("rig", rig_name, data, f"{note} on rig {rig_name}")
        self.reload()
        return {"ok": True, "backup": bid}

    def set_fx_moods(self, fx: str | list[str], moods: str | list[str]) -> dict[str, Any]:
        """v22 item 6: which Autopilot sets (low / mid / high) one or more Move / Colour FX (or variants) play in - the
        L / M / H letters on their tiles, the same setting as the settings panel's Moods ticks. Stored as the FX's
        `moods` override only when it differs from the FX's default. None ticked = never picked. Backed up; gig-locked."""
        from .autopilot import MOODS
        from .fxbanks import BY_ID

        keys = [fx] if isinstance(fx, str) else list(fx)
        if not keys:
            raise ValueError("name at least one FX")
        if isinstance(moods, str):
            moods = [m.strip() for m in moods.split(",") if m.strip()]
        if any(m not in MOODS for m in moods):
            raise ValueError("moods are low, mid and high")
        want = [m for m in MOODS if m in moods]
        ar = self.rig_auto()
        labels = []
        for k in keys:
            it = ar.item(k)
            if it is None or it.bank not in ("move", "colour"):
                raise ValueError(f"no Move or Colour FX {k!r}")
            labels.append(it.label)
        fns: dict[str, Any] = {}
        for k in keys:
            it = ar.item(k)
            default = list(BY_ID[it.of or it.id].moods)

            def fn(ov: dict[str, Any], d: list[str] = default) -> dict[str, Any]:
                if want == d:
                    ov.pop("moods", None)
                else:
                    ov["moods"] = list(want)
                return ov

            fns[k] = fn
        out = self._edit_fx_many(fns, f"autopilot: {', '.join(labels)} moods -> {', '.join(want) or 'none'}")
        ar = self.rig_auto()
        return {**out, "fx": {k: list(ar.item(k).moods) for k in keys}}

    def fx_item(self, item: str) -> dict[str, Any]:
        """One FX tile for the settings panel (v8): its settings now, the defaults and the editable params."""
        from . import fxoverrides as fo
        from .fxbanks import BY_ID

        ar = self.rig_auto()
        it = ar.item(item)
        if it is None:
            raise ValueError(f"no FX type {item!r}")
        ap = self.engine.rig.autopilot or {}
        ov = dict((ap.get("variants") or {}).get(item) or (ap.get("fx") or {}).get(item) or {})
        base = BY_ID[it.of or it.id]
        params = []
        for p in fo.editable_params(it):
            j = p.to_json()
            if p.key in base.layer:
                j["default"] = base.layer[p.key]
            if p.key in it.layer:
                j["value"] = it.layer[p.key]
            params.append(j)
        out = {**it.to_json(), "overrides": ov, "params": params, "variant": it.of is not None,
               "default_moods": list(base.moods)}
        if it.bank == "move":  # v22: the size field (Master / Override / As before / no size)
            out["size_info"] = self._size_info(it)
        if it.bank == "colour":  # v12: palette cycling - this FX's settings over the rig's default
            from .fxbanks import slots_of
            from .palcycle import settings

            rig_default = settings(ap.get("palette_cycle"))
            out["palette_cycle"] = settings(rig_default, it.palette_cycle)
            out["palette_cycle_default"] = rig_default
            out["palette_slots"] = sorted(set(slots_of(base.layer).values()))  # c1 / c2 / list: what cycling does
            from .filament import DEFAULT_FALL_MS, DEFAULT_RISE_MS

            fil = it.layer.get("filament")  # v12: lamp fades (on by default for the PAR FX)
            out["filament"] = (None if not fil else {"rise_ms": DEFAULT_RISE_MS, "fall_ms": DEFAULT_FALL_MS, "warm_dim": False,
                                                    **(fil if isinstance(fil, dict) else {})})
            out["filament_default"] = bool(base.layer.get("filament"))
        return out

    def save_fx(self, item: str, overrides: dict[str, Any] | None) -> dict[str, Any]:
        """The settings panel's Save (None / {} = Reset to defaults). Refused under gig lock (the store's lock)."""
        from . import fxoverrides as fo

        it = self.rig_auto().item(item)
        if it is None or it.bank == "flash":
            raise ValueError(f"no autopilot FX type {item!r}")
        ov = dict(overrides or {})
        if it.of is not None:  # a variant keeps its of / name
            cur = (self.engine.rig.autopilot.get("variants") or {}).get(item) or {}
            keep = {k: cur[k] for k in ("of", "name") if k in cur}
            ov = {**keep, **{k: v for k, v in ov.items() if k not in ("of",)}}
        bad = set(ov) - set(fo.VARIANT_KEYS if it.of else fo.KEYS)
        if bad:
            raise ValueError(f"FX settings are {', '.join(fo.KEYS)}")
        if isinstance(ov.get("params"), dict):  # v8: points must be on this rig when they're picked
            try:
                names = fo.point_names(it, fo.check_params(it, ov["params"], f"{it.label}"))
            except Exception as e:  # noqa: BLE001 - shown as the save's error
                raise ValueError(str(e)) from e
            have = set(self.engine.rig.points) | set(self.files.palettes.positions)
            missing = sorted(names - have)
            if missing:
                raise ValueError(f"{it.label}: no point {', '.join(missing)} on this rig (save it on the Heads page first)")
        what = "reset" if not overrides else "settings"
        return {**self._edit_fx(item, lambda _: ov, f"autopilot: {it.label} {what}"), "item": self.fx_item(item)}

    def set_fx_priority(self, item: str, priority: int | None = None, palette: bool = False) -> dict[str, Any]:
        """The priority badge (v8): a given priority 0-5, or None = the next one (1 -> 5 -> 1)."""
        from . import fxoverrides as fo

        if palette:
            if item not in self.files.palettes.sets:
                raise ValueError(f"no palette {item!r}")
            cur = self.rig_auto().palette_priority.get(item, fo.DEFAULT_PRIORITY)
            label = f"palette {self.files.palettes.sets[item]['name']}"
        else:
            it = self.rig_auto().item(item)
            if it is None or it.bank == "flash":
                raise ValueError(f"no autopilot FX type {item!r}")
            cur, label = it.priority, it.label
        new = fo.next_badge(cur) if priority is None else int(priority)
        if not 0 <= new <= 5:
            raise ValueError("priority: 0-5 (0 = excluded)")
        fn = (lambda ov: fo.exclude(ov, True)) if new == 0 else (lambda ov: fo.set_priority(ov, new))
        out = self._edit_fx(item, fn, f"autopilot: {label} priority {new}",
                            block="palette_settings" if palette else None)
        return {**out, "priority": new}

    def duplicate_fx(self, item: str, name: str | None = None) -> dict[str, Any]:
        """Duplicate (v8): a copy of the FX as its own tile with the same settings, picked as its own type."""
        from . import fxoverrides as fo

        it = self.rig_auto().item(item)
        if it is None or it.bank == "flash":
            raise ValueError(f"no autopilot FX type {item!r}")
        ap = self.engine.rig.autopilot or {}
        of = it.of or it.id
        cur = dict((ap.get("variants") or {}).get(item) or (ap.get("fx") or {}).get(item) or {})
        cur.pop("name", None)
        cur.pop("of", None)
        taken = set(self.rig_auto().items) | set(ap.get("variants") or {})
        vid = fo.new_variant_id(of, taken)
        label = (name or "").strip() or fo.variant_name(self.rig_auto().item(of).label, vid)
        out = self._edit_fx(vid, lambda _: {"of": of, "name": label, **cur}, f"autopilot: duplicate {it.label} as {label}",
                            block="variants")
        return {**out, "id": vid, "item": self.fx_item(vid)}

    def preview_fx(self, item: str | None = None, palette: str | None = None, seconds: float = 10) -> str:
        """The settings panel's Preview: the playing look with this FX type (or palette) in it, for a while,
        with its settings; then back to what was running. Not under gig lock (as every preview)."""
        from .fxbanks import Pick

        pick = Pick.from_dict(self.ride_pick.to_dict())
        if palette is not None:
            if palette not in self.files.palettes.sets:
                raise ValueError(f"no palette {palette!r}")
            pick.palette = palette
            label = f"palette {self.files.palettes.sets[palette]['name']}"
        else:
            it = self.rig_auto().item(item)
            if it is None or it.bank == "flash":
                raise ValueError(f"no autopilot FX type {item!r}")
            setattr(pick, it.bank, it.id)
            label = it.label
        _, data = self.compose(pick, f"Preview: {label}")
        return self.preview_scene(data, seconds, darkness=self.darkness(self.engine.clock()) * 100)

    def palette_item(self, palette: str) -> dict[str, Any]:
        """A palette tile for the settings panel (v8): priority and darkness; v12 its moods (palettes.yaml)."""
        sets = self.files.palettes.sets
        if palette not in sets:
            raise ValueError(f"no palette {palette!r}")
        ov = dict(((self.engine.rig.autopilot or {}).get("palette_settings") or {}).get(palette) or {})
        return {"id": palette, "bank": "palette", "label": sets[palette]["name"], "priority": ov.get("priority", 3),
                "darkness": ov.get("darkness", "follow"), "overrides": ov, "overridden": bool(ov), "params": [],
                "variant": False, "moods": list(sets[palette].get("moods") or [])}

    def save_palette_settings(self, palette: str, overrides: dict[str, Any] | None) -> dict[str, Any]:
        from . import fxoverrides as fo

        if palette not in self.files.palettes.sets:
            raise ValueError(f"no palette {palette!r}")
        ov = dict(overrides or {})
        if set(ov) - set(fo.PALETTE_KEYS):
            raise ValueError("palette settings are priority and darkness")
        out = self._edit_fx(palette, lambda _: ov, f"autopilot: palette {palette} {'settings' if ov else 'reset'}",
                            block="palette_settings")
        return {**out, "item": self.palette_item(palette)}

    def delete_fx(self, item: str) -> dict[str, Any]:
        """Delete a variant (originals can't be deleted, only excluded)."""
        it = self.rig_auto().item(item)
        if it is None:
            raise ValueError(f"no FX type {item!r}")
        if it.of is None:
            raise ValueError(f"{it.label} is a built-in FX type: it can't be deleted, only excluded (priority 0)")
        return {**self._edit_fx(item, lambda _: None, f"autopilot: delete {it.label}", block="variants"), "deleted": item}

    def priority(self) -> dict[str, Any]:
        """Live control priority, highest first, and which level is in charge now."""
        e, st = self.engine, self.autopilot.st
        # v27: the order is engine.PRIORITY (BLACKOUT > MASTER off > STANDBY > DRUM > held Look > between songs >
        # Autopilot); Override holds (`flash_override`) sit under DRUM as before, a plain Hold beside the held Look
        layers = e.layers(held_look=st.held_look is not None, between=st.on and st.between, autopilot=st.on)
        if e.held():
            layers.insert(next((i for i, k in enumerate(layers) if k in ("held_look", "between", "autopilot")),
                               len(layers)), "flash_override")
        if st.hold and st.held_look is None:
            layers.insert(next((i for i, k in enumerate(layers) if k in ("between", "autopilot")), len(layers)), "hold")
        return {"levels": layers, "top": layers[0] if layers else "show"}

    # ------------------------------------------------------------------ drum kits (v6 Part C)

    def _kit_trigger(self, trig: dict[str, str]) -> None:
        """A drummer trigger pad: its scene / preset / Flash FX, separate from the FCB1010."""
        try:
            if "scene" in trig:
                self.ctl.select_scene(trig["scene"])
            elif "preset" in trig:
                self.play_preset(trig["preset"])
            elif "flash_fx" in trig:
                self.flash_fx(trig["flash_fx"], True, "show", length_ms=500)
        except Exception as e:  # noqa: BLE001 - a bad trigger must never stop the show
            log.warning("kit trigger %s failed: %s", trig, e)

    def _kits_now(self) -> tuple[dict[str, Any], str | None, bool]:
        """(kits by id, active id, derived) - a show without kits gets band_kit as a view of its drum inputs."""
        from .kits import derive_kit

        ins = self.files.inputs
        if ins.kits:
            return ins.kits, ins.active_kit, False
        flashes = {m.input: {k: v for k, v in m.params.items() if k in ("fixtures", "colour", "min_level")}
                   for m in self.files.midimap.mappings if m.type == "input" and m.action == "flash" and m.input}
        kit = derive_kit(self.store.read("inputs"), flashes)
        return ({kit.id: kit} if kit else {}), (kit.id if kit else None), True

    def kit_view(self) -> dict[str, Any]:
        from .kits import KIT_ROLES

        kits, active, derived = self._kits_now()
        now = time.time()
        live = {}
        for t_, iid, vel in list(self.kit_hits):
            if now - t_ < 2.0:
                live[iid] = {"age_ms": round((now - t_) * 1000), "velocity": vel}
        kit = kits.get(active or "")
        ch = kit.channel if kit else 0
        known = {n for k in ([kit] if kit else []) for _, z in k.zones() for n in z.notes}
        unmapped: dict[int, dict[str, Any]] = {}
        from .midi.monitor import note_name

        for r in list(self.seen.rows.values()):  # v12: from the MIDI Seen list (one row per note)
            if r["type"] == "note" and r.get("velocity") and ch in (0, r["channel"]) and not r.get("mapped") \
                    and r["number"] not in known and time.time() - r["last"] < 60:
                unmapped[r["number"]] = {"note": r["number"], "name": note_name(r["number"]), "velocity": r["velocity"],
                                         "age_s": round(time.time() - r["last"], 1)}
        return {"active": active, "derived": derived, "kits": {k: v.to_dict() for k, v in kits.items()},
                "live": live, "unmapped": sorted(unmapped.values(), key=lambda x: x["age_s"]),
                "learning": self.kit_learning, "roles": list(KIT_ROLES), "colours": self.input_colours()}

    def save_kit(self, kid: str, data: dict[str, Any], activate: bool = False, note: str = "") -> dict[str, Any]:
        """Write a kit. The first kit save of a show turns the drum-input view into a real kit (migration):
        drum inputs move into it, their flash mappings leave the MIDI map, both files backed up first."""
        from .kits import migrate, parse_kit

        kit = parse_kit(kid, data)
        ins = self.store.read("inputs")
        midi = self.names[2]
        if not ins.get("kits"):  # first time: migrate (store.apply backs up inputs.yaml and the MIDI map)
            mp = self.store.read("midi", midi)
            kits, _, _ = self._kits_now()
            view = kits.get("band_kit")
            if view is not None and view.id != kid:  # the show's drum inputs become band_kit (active), then this
                new_ins, new_mp = migrate(ins, mp, view)
                new_ins["kits"][kid] = kit.to_dict()
                if activate:
                    new_ins["active_kit"] = kid
            else:  # the kit carries its own flash targets (the view filled them in); the view's inputs go too
                new_ins, new_mp = migrate(ins, mp, kit, also=view)
            if activate or not ins.get("active_kit"):
                new_ins["active_kit"] = kid
            pi, pm = self.store.path("inputs", ""), self.store.path("midi", midi)
            bid = self.store.apply({pi: self.store.text_for(pi, new_ins), pm: self.store.text_for(pm, new_mp)},
                                   note or f"drum kit {kid} (from the drum inputs; MIDI map backed up)")
        else:
            ins["kits"] = {**ins["kits"], kid: kit.to_dict()}
            if activate:
                ins["active_kit"] = kid
            bid = self.store.put("inputs", "", ins, note or f"drum kit {kid}")
        notes = self.reload()
        return {"backup": bid, "notes": notes, **self.kit_view()}

    def _kit_data(self, kid: str) -> dict[str, Any]:
        kits, _, _ = self._kits_now()
        if kid not in kits:
            raise ValueError(f"no kit {kid!r} (have {', '.join(kits) or 'none'})")
        return kits[kid].to_dict()

    def set_kit_piece(self, kid: str, piece: str, zone: str = "head", changes: dict[str, Any] | None = None,
                      remove: bool = False) -> dict[str, Any]:
        """Add / change / remove one piece's zone (notes, role, weight, velocity_floor, tempo, flash, trigger,
        name; piece_name renames the piece). remove with zone "" removes the whole piece."""
        data = self._kit_data(kid)
        pieces = data.setdefault("pieces", {})
        ch = dict(changes or {})
        if remove:
            if piece not in pieces:
                raise ValueError(f"no piece {piece!r}")
            if zone:
                pieces[piece]["zones"].pop(zone, None)
                if not pieces[piece]["zones"]:
                    del pieces[piece]
            else:
                del pieces[piece]
            return self.save_kit(kid, data, note=f"drum kit {kid}: remove {piece}{'/' + zone if zone else ''}")
        p = pieces.setdefault(piece, {"name": ch.get("piece_name") or piece.replace("_", " ").title(), "zones": {}})
        if ch.get("piece_name"):
            p["name"] = ch.pop("piece_name")
        ch.pop("piece_name", None)
        z = dict(p["zones"].get(zone) or {"notes": [], "role": "trigger_only"})
        for k, v in ch.items():
            if v is None or v == "":
                z.pop(k, None)
            else:
                z[k] = v
        p["zones"][zone] = z
        return self.save_kit(kid, data, note=f"drum kit {kid}: {piece}/{zone}")

    def set_active_kit(self, kid: str) -> dict[str, Any]:
        kits, _, derived = self._kits_now()
        if kid not in kits:
            raise ValueError(f"no kit {kid!r}")
        if derived:
            return self.save_kit(kid, kits[kid].to_dict(), activate=True)
        ins = self.store.read("inputs")
        ins["active_kit"] = kid
        bid = self.store.put("inputs", "", ins, f"active drum kit {kid}")
        notes = self.reload()
        return {"backup": bid, "notes": notes, **self.kit_view()}

    def new_kit(self, kid: str, template: str = "gm") -> dict[str, Any]:
        from .kits import ID, gm_kit

        if not ID.match(kid):
            raise ValueError("kit ids use lower case letters, digits, _ or -")
        kits, _, _ = self._kits_now()
        if kid in kits:
            raise ValueError(f"there's already a kit {kid!r}")
        if template != "gm":
            raise ValueError("template: gm (General MIDI)")
        return self.save_kit(kid, gm_kit(kid).to_dict())

    def export_kit(self, kid: str) -> str:
        from .yamlio import plain_dump

        return plain_dump({"kit": kid, **self._kit_data(kid)})

    def import_kit(self, text: str, kid: str | None = None, activate: bool = False) -> dict[str, Any]:
        import yaml as _yaml

        try:
            d = _yaml.safe_load(text)
        except _yaml.YAMLError as e:
            raise ValueError(f"not valid YAML: {e}") from e
        if not isinstance(d, dict):
            raise ValueError("a kit is a mapping: kit, name, channel, pieces")
        kid = kid or str(d.pop("kit", "") or "imported_kit")
        d.pop("kit", None)
        return self.save_kit(kid, d, activate, note=f"import drum kit {kid}")

    def kit_learn(self, kid: str, piece: str, zone: str = "head", add: bool = False) -> dict[str, Any]:
        """Arm learn: the next pad hit becomes this piece's zone note (add=True adds a note)."""
        self.require_unlocked("drum kit learn")
        self._kit_data(kid)
        self.kit_learning = {"kit": kid, "piece": piece, "zone": zone, "armed": True, "result": None}
        state = self.kit_learning

        def learned(msg: dict[str, Any]) -> None:
            if msg.get("type") != "note":
                state.update(armed=False, result="that wasn't a note: arm it again and hit the pad")
                return
            try:
                data = self._kit_data(kid)
                p = data.setdefault("pieces", {}).setdefault(piece, {"name": piece.replace("_", " ").title(), "zones": {}})
                z = dict(p["zones"].get(zone) or {"role": "trigger_only"})
                z["notes"] = list(dict.fromkeys([*(z.get("notes") or [] if add else []), msg["number"]]))
                p["zones"][zone] = z
                # the same note in another zone of this kit moves here
                for opid, op in data["pieces"].items():
                    for ozid, oz in op["zones"].items():
                        if (opid, ozid) != (piece, zone) and msg["number"] in (oz.get("notes") or []):
                            oz["notes"] = [n for n in oz["notes"] if n != msg["number"]]
                with self.store.acting("ui"):
                    self.save_kit(kid, data, note=f"learn {kid} {piece}/{zone}: note {msg['number']}")
                state.update(armed=False, result=f"note {msg['number']} (ch {msg['channel']})")
            except Exception as e:  # noqa: BLE001 - say so on the page
                state.update(armed=False, result=f"not saved: {e}")

        self.router.learn_input(f"kit {kid} {piece}/{zone}", learned)
        return dict(state)

    def kit_learn_cancel(self) -> dict[str, Any]:
        """v12 7.2: Cancel an armed kit learn (the next hit is not learned)."""
        lr = self.kit_learning
        if lr and lr.get("armed"):
            self.router.cancel_learn()
            lr.update(armed=False, result="cancelled")
        return dict(lr or {})

    # ------------------------------------------------------------------ DRUM mode (v11)

    def drum_pads(self) -> list[dict[str, Any]]:
        """The drum flash mappings (kit zones and the MIDI map): which pad flashes which lights, for how long."""
        out: list[dict[str, Any]] = []
        for m in self.router.map.mappings:
            if m.action != "flash":
                continue
            inp = self.router.inputs.inputs.get(m.input) if m.input else None
            notes = list(inp.numbers) if inp is not None else [m.number] if m.type == "note" else []
            out.append({"input": m.input, "name": inp.name if inp is not None else f"note {m.number}",
                        "notes": notes, "channel": inp.channel if inp is not None else m.channel,
                        "roles": list(inp.roles) if inp is not None else [], "fixtures": list(m.params.get("fixtures") or []),
                        "min_level": m.params.get("min_level"),
                        "from_kit": m.from_kit})
        return out

    def drum_view(self) -> dict[str, Any]:
        """The Drum page: DRUM state, settings, drum / excluded lights, pads, and the last drum notes heard."""
        e, rig = self.engine, self.engine.rig
        heard = [{"time": x.time, "note": x.number, "name": x.note, "velocity": x.value, "input": x.input,
                  "result": x.result, "port": x.port, "colour": self.seen_colour(x.port, x.type, x.channel, x.number)}
                 for x in list(self.monitor.entries)[-60:] if x.type == "note_on" and x.value > 0][-16:]
        return {"drum": e.drum, "available": rig.profile.drum_flash, "master": e.master, "blackout": e.blackout,
                "settings": rig.drum.to_dict(), "drum_lights": sorted(rig.drum_lights),
                "excluded": sorted(rig.drum_excluded), "pads": self.drum_pads(), "heard": heard}

    def save_drum(self, changes: dict[str, Any]) -> dict[str, Any]:
        """Write the rig's `drum:` settings (checked, backed up, gig-locked) and apply them from the next hit."""
        from .rig import DRUM_KEYS, parse_drum

        if not isinstance(changes, dict) or set(changes) - DRUM_KEYS:
            raise ValueError(f"drum settings are {', '.join(sorted(DRUM_KEYS))}")
        with self._lock:  # read, merge, write: two quick changes from the page must not undo each other
            rig_name = self.names[0]
            data = self.store.read("rig", rig_name)
            block = {**(data.get("drum") or {}), **changes}
            parse_drum(block, self.engine.rig.patch)
            data["drum"] = block
            bid = self.store.put("rig", rig_name, data, f"drum settings on rig {rig_name}")
            self.reload()
            return {"backup": bid, **self.drum_view()}

    def drum_hit(self, input_id: str | None = None, velocity: int = 110, note: int | None = None,
                 channel: int | None = None) -> str:
        """A test button: a drum hit on a pad (named input, or a note / channel), through the same MIDI route as
        the real pad (velocity curve, flash, energy, triggers; shown in the MIDI monitor as `test`) - but never
        the tempo.
        No pad: every drum light at once. A live control, like the setup page's flash test."""
        from .midi.router import Incoming

        vel = max(1, min(127, int(velocity)))
        if input_id is None and note is None:
            ok = self.engine.flash(sorted(self.engine.rig.drum_lights), vel)
            return "flash all drum lights" if ok else self._drum_ignored()
        if input_id is not None:
            inp = self.router.inputs.inputs.get(input_id)
            if inp is None or inp.type != "note" or not inp.numbers:
                raise ValueError(f"no drum pad {input_id!r}")
            note, channel = inp.numbers[0], inp.channel or channel or 10
            port = inp.port or "test"
        else:
            port = "test"
        self.router.test_hit = True  # the same route as the pad, but never into the tempo
        try:
            res = self.router.handle(Incoming("note", int(channel or 10), int(note or 0), vel, True, "note_on"), port)
            self.router.handle(Incoming("note", int(channel or 10), int(note or 0), 0, False, "note_off"), port)
        finally:
            self.router.test_hit = False
        return res

    def _drum_ignored(self) -> str:
        e = self.engine
        why = ("no drum flash in this rig's profile" if not e.rig.profile.drum_flash else "MASTER off" if not e.master
               else "blackout" if e.blackout else "DRUM off")
        return f"flash ignored ({why})"

    # ------------------------------------------------------------------ tempo from the drums (v6 Part B)

    def tempo_view(self, debug: bool = False) -> dict[str, Any]:
        tc, now = self.ctl.tempo, self.engine.clock()
        out: dict[str, Any] = {"status": tc.status(now), "params": tc.config.beat.to_dict()}
        if debug:
            out["debug"] = tc.tracker.debug(now)
        return out

    def _save_tempo(self, block: dict[str, Any], what: str) -> str:
        rig_name = self.names[0]
        data = self.store.read("rig", rig_name)
        data["tempo"] = {**(data.get("tempo") or {}), **block}
        bid = self.store.put("rig", rig_name, data, f"tempo: {what} on rig {rig_name}")
        self.reload()
        return bid

    def set_tempo_source(self, source: str, save: bool = False) -> dict[str, Any]:
        """drums / tap / midi_clock / off, live (a live control: allowed under gig lock); save writes the rig."""
        self.ctl.tempo.set_source(source, self.engine.clock())
        out = self.tempo_view()
        if save:
            out["backup"] = self._save_tempo({"source": self.ctl.tempo.source}, f"source {source}")
        return out

    def set_tempo_params(self, changes: dict[str, Any], save: bool = False) -> dict[str, Any]:
        """Tune the drums tracker live (deadband, hold, jump, lock range, window, weights, floor, confidence ...)."""
        p = self.ctl.tempo.set_params(changes or {})
        out = self.tempo_view()
        if save:
            out["backup"] = self._save_tempo({k: getattr(p, k) for k in (changes or {})}, "tracker settings")
        return out

    # ------------------------------------------------------------------ Autopilot darkness (v6)

    def set_darkness(self, value: float, source: str = "slider") -> dict[str, Any]:
        """Live darkness 0-100 %: eased in over the look's fade; holds until the next set (mood) change.
        A performance control, so allowed under gig lock."""
        v = float(value)
        if not 0 <= v <= 100:
            raise ValueError("darkness 0-100 (%)")
        self.darkness.set(v / 100, source)
        return self.darkness.status()

    def set_darkness_auto(self, mode: str | None = None, mn: float | None = None, mx: float | None = None,
                          time_at_max: float | None = None, hold_s: float | None = None,
                          source: str = "slider") -> dict[str, Any]:
        """v7 Auto darkness, live (% values): mode manual / auto, Min and Max markers, time at Max, hold."""
        for k, v in (("min", mn), ("max", mx), ("time_at_max", time_at_max)):
            if v is not None and not 0 <= float(v) <= 100:
                raise ValueError(f"darkness {k}: 0-100 (%)")
        if hold_s is not None and not 0 <= float(hold_s) <= 3600:
            raise ValueError("darkness hold_s: 0-3600 s")
        def pct(v: float | None) -> float | None:
            return None if v is None else float(v) / 100

        self.darkness.set_auto(mode, pct(mn), pct(mx), pct(time_at_max), None if hold_s is None else float(hold_s), source)
        return self.darkness.status()

    def set_set_darkness(self, which: str, value: float | dict[str, Any] | None) -> dict[str, Any]:
        """A set's stored darkness (LOW / MID / HIGH), loaded on that set; None clears it. Saved to the rig."""
        from .autopilot import MOODS

        which = str(which).lower()
        if which not in MOODS:
            raise ValueError("set is low, mid or high")
        if isinstance(value, dict):  # v7: {mode, value, min, max, time_at_max, hold_s}
            from .autopilot import _check_darkness_auto
            from .fixtures import ConfigError

            value = {k: v for k, v in value.items() if v is not None}
            try:
                _check_darkness_auto(value, f"{which} darkness", allow={"mode", "value"})
            except ConfigError as e:
                raise ValueError(str(e)) from e
        elif value is not None and not 0 <= float(value) <= 100:
            raise ValueError("darkness 0-100 (%)")
        rig_name = self.names[0]
        data = self.store.read("rig", rig_name)
        ap = dict(data.get("autopilot") or {})
        sd = dict(ap.get("set_darkness") or {})
        if value is None:
            sd.pop(which, None)
        elif isinstance(value, dict):
            old = sd.get(which)
            base = dict(old) if isinstance(old, dict) else ({"value": old} if old is not None else {})
            sd[which] = {**base, **value}
        else:  # a plain number is that set's Manual value (v6 shape; any Auto markers for it go)
            sd[which] = round(float(value), 1)
        ap["set_darkness"] = sd
        data["autopilot"] = ap
        bid = self.store.put("rig", rig_name, data, f"autopilot: {which} darkness on rig {rig_name}")
        self.reload()
        return {"backup": bid, **self.darkness.status()}

    def save_autopilot(self, changes: dict[str, Any]) -> dict[str, Any]:
        """v7: Autopilot page settings (layer timing, between songs, darkness) merged into the running rig's
        `autopilot:` block, checked, backed up (the store's gig lock applies)."""
        from .autopilot import merge_settings
        from .fixtures import ConfigError

        if not isinstance(changes, dict) or not changes:
            raise ValueError("no autopilot settings given")
        rig_name = self.names[0]
        data = self.store.read("rig", rig_name)
        try:
            data["autopilot"] = merge_settings(data.get("autopilot"), changes)
        except ConfigError as e:
            raise ValueError(str(e)) from e
        bid = self.store.put("rig", rig_name, data, f"autopilot settings ({', '.join(changes)}) on rig {rig_name}")
        self.reload()
        return {"backup": bid, "config": self.autopilot.cfg}

    def set_between(self, on: bool | None = None) -> str:
        """v12.1: Between songs on / off (None = toggle) - the rig's `autopilot: between: on`, saved as before
        (backed up). A performance control like MASTER / DRUM, so it works under gig lock: only the gig lock is
        lifted for this one change (a show file open elsewhere still refuses it)."""
        want = (not bool(self.autopilot.cfg["between"]["on"])) if on is None else bool(on)
        with self.store.recovery():
            self.save_autopilot({"between": {"on": want}})
        return f"between songs {'on' if want else 'off'}"

    def set_drum_mode(self, on: bool | None = None) -> str:
        """G7: Drum mode on / off (None = toggle) - the rig's `autopilot: drum_mode`, saved (backed up). A performance
        control like Between songs: works under gig lock (only the gig lock is lifted for this one change)."""
        want = (not self.autopilot.drum_mode) if on is None else bool(on)
        with self.store.recovery():
            self.save_autopilot({"drum_mode": want})
        return f"drum mode {'on' if want else 'off'}"

    def _drums_present(self) -> bool:
        """G7: the show has drum inputs (a kit, or inputs with a drum role): Drum mode's default."""
        from .autopilot import DRUM_ROLES

        ins = getattr(self.router, "inputs", None) if self.router is not None else None
        for i in (getattr(ins, "inputs", None) or {}).values():
            if getattr(i, "kit", None) or set(getattr(i, "roles", ()) or ()) & set(DRUM_ROLES):
                return True
        return False

    def _bar_wait(self, now: float) -> float | None:
        """G7: seconds to the next bar (4 beats) while a tempo is known; None = no tempo (timers on the clock)."""
        from .tempo import BEAT_S

        tc = self.ctl.tempo
        if not tc.bpm:
            return None
        beats = tc.eff(now) / BEAT_S
        left = (4 - (beats % 4)) % 4
        return left * 60.0 / float(tc.bpm)  # beats left at the tempo heard

    def _input_label(self, iid: str) -> str:
        """G8: an input's id, name and kit zone in one string (crash / ride / hat by name)."""
        i = self.router.inputs.inputs.get(iid) if self.router is not None else None
        return " ".join(str(x) for x in (iid, getattr(i, "name", ""), getattr(i, "kit", "") or "") if x)

    def _input_name(self, iid: str) -> str:
        i = self.router.inputs.inputs.get(iid) if self.router is not None else None
        return i.name if i is not None else iid

    def between_ignore(self, input_id: str) -> str:
        """G2: Ignore for between songs (the ghost flag on the Drum page / MIDI tile): adds the input to Between songs
        › Ignore inputs. A performance control like the Between songs switch: works under gig lock (only the gig
        lock is lifted for this one change), backed up."""
        iid = str(input_id or "").strip()
        if not iid:
            raise ValueError("between_ignore needs an input id")
        if self.router is not None and iid not in self.router.inputs.inputs:
            raise ValueError(f"no input {iid!r}")
        ign = list(self.autopilot.cfg["between"].get("ignore") or [])
        if iid in ign:
            return f"{iid} already ignored for between songs"
        with self.store.recovery():
            self.save_autopilot({"between": {"ignore": [*ign, iid]}})
        log.info("between songs: %s ignored (possible ghost notes / crosstalk)", iid)
        return f"{iid} ignored for between songs"

    # ------------------------------------------------------------------ v14 head trim

    def trim_heads(self) -> list[str]:
        """The moving heads the head trim applies to (pan / tilt, not colour only)."""
        return [f.id for f in self.engine.rig.fixtures if f.type.has("pan") and not f.type.colour_only]

    def _load_trim(self) -> None:
        """The rig's saved `head_trim` into the live trim (unless live changes are waiting to be saved), with each
        uncalibrated head's approximate pose for the Throw direction."""
        from .headtrim import TRIM
        from .place3d import approx_pose, placements, type_figures

        rig = self.engine.rig
        poses = {}
        try:
            pl = placements(rig)
            for fid in self.trim_heads():
                if rig.pose(fid) is None and fid in pl:
                    t = rig.patch.fixtures[fid].type
                    poses[fid] = approx_pose(pl[fid], rig.head_mount(fid), type_figures(t).get("size_m"),
                                             t.pan_range, t.tilt_range)
        except Exception as e:  # a half-set place must never stop the show: Throw falls back to + tilt
            log.warning("head trim: no approximate poses (%s)", e)
        cfg = (rig.autopilot or {}).get("head_trim") or {}
        if self._trim_pending is None:
            TRIM.load(cfg, poses)
        else:
            TRIM.poses = poses
        self._load_master()

    # ------------------------------------------------------------------ v22 Move FX master size

    def _load_master(self) -> None:
        """The rig's `move_master` into the live Master (unless a live change is waiting to be saved), with each
        head's saved 3D place and the mid-stage floor (head space turns metres into pan / tilt from these)."""
        from .movemaster import MASTER

        rig = self.engine.rig
        saved = getattr(rig, "place3d", None) or {}
        places = {f: tuple(saved[f]["at"]) for f in self.trim_heads() if f in saved and saved[f].get("at")}
        cal = rig.calibration
        depth = cal.stage[1] if cal is not None and cal.stage else 4.0
        cfg = (rig.autopilot or {}).get("move_master") or {}
        if self._master_pending is None:
            MASTER.load(cfg, places, (0.0, depth / 2, 0.0))
        else:
            MASTER.places, MASTER.centre = places, (0.0, depth / 2, 0.0)

    def set_move_master(self, size_m: float | None = None, default_throw_m: float | None = None,
                        midi_range_m: list[float] | None = None, save: bool = True) -> dict[str, Any]:
        """v22: the Move FX master size (metres) for every Autopilot Move FX on Master, at once (gliding in), saved a
        second after the last change. A performance control like the head trim: works under gig lock (only this
        change is let through)."""
        import time

        from .movemaster import MASTER, parse

        chk = parse({k: v for k, v in (("size_m", size_m), ("default_throw_m", default_throw_m),
                                       ("midi_range_m", midi_range_m)) if v is not None})
        if "size_m" in chk:
            MASTER.set(chk["size_m"], time.time())
            hub = getattr(self, "frames3d", None)
            if hub is not None:  # the 3D window draws a faint circle of the new size for 2 s
                hub.command({"cmd": "size_outline", "centre": list(MASTER.centre), "d": MASTER.target, "s": 2.0})
        if "default_throw_m" in chk:
            MASTER.throw = chk["default_throw_m"]
        if "midi_range_m" in chk:
            MASTER.midi = list(chk["midi_range_m"])
        if save:
            self._master_save_soon()
        return self.master_status()

    def _master_save_soon(self) -> None:
        import threading

        with self._save_timer_lock:  # web and MIDI threads both nudge this: one pending timer at a time
            old = self._master_pending
            if old is not None:
                old.cancel()
            t = threading.Timer(1.0, lambda: self._master_save(t))
            t.daemon = True
            self._master_pending = t
            t.start()

    def _master_save(self, timer: Any = None) -> None:
        from .movemaster import MASTER

        with self._save_timer_lock:  # a newer timer stays pending (only this one's slot is cleared)
            if timer is None or self._master_pending is timer:
                self._master_pending = None
        cfg = {"size_m": round(MASTER.target, 3), "default_throw_m": MASTER.throw, "midi_range_m": list(MASTER.midi)}
        try:
            with self.store.recovery():
                self.save_autopilot({"move_master": cfg})
        except Exception as e:  # the Master stays live, unsaved
            log.warning("move master not saved: %s", e)
            self._master_unsaved = str(e)
        else:
            self._master_unsaved = ""

    def master_status(self) -> dict[str, Any]:
        from .movemaster import MASTER, SIZE_RANGE

        heads = self.trim_heads()
        return {"size_m": round(MASTER.target, 3), "default_throw_m": MASTER.throw, "midi_range_m": list(MASTER.midi),
                "range_m": list(SIZE_RANGE), "unsaved": getattr(self, "_master_unsaved", ""),
                "approx": sorted(h for h in heads if self.engine.rig.pose(h) is None),
                "placed": sorted(MASTER.places), "following": self.master_following()}

    def master_following(self) -> dict[str, Any]:
        """Bug run 09/12/2026 B3: how many of the rig's shape Move FX (variants too) follow the Master size, and the
        ones that don't: {master: n, of: m, own: {fx: metres}, as_before: [fx]}."""
        from .fxoverrides import rig_items
        from .movemaster import has_size, kind

        own: dict[str, float] = {}
        before: list[str] = []
        n = m = 0
        for i, it in rig_items(self.autopilot.cfg).items():
            if it.bank != "move" or not has_size(it.layer):
                continue
            m += 1
            k = kind(it)
            if k == "master":
                n += 1
            elif k == "as_before":
                before.append(i)
            else:
                own[i] = float(k)
        return {"master": n, "of": m, "own": own, "as_before": sorted(before)}

    def _size_info(self, it: Any) -> dict[str, Any]:
        from .movemaster import MASTER, as_before_m, kind

        k = kind(it)
        heads = self.trim_heads()
        rig = self.engine.rig
        pr = rig.patch.fixtures[heads[0]].type.pan_range if heads else 540.0
        out: dict[str, Any] = {"kind": k if k in ("master", "none", "as_before") else "override",
                               "master_m": round(MASTER.target, 3),
                               "approx": any(rig.pose(h) is None for h in heads)}
        if k not in ("master", "none", "as_before"):
            out["size_m"] = float(k)
        if k == "as_before":
            out["as_before_m"] = as_before_m(it.layer, MASTER.throw, pr)
        return out

    def set_fx_size(self, fx: str | list[str], size: Any) -> dict[str, Any]:
        """v22: a Move FX's size: master (Use master), metres (an override). Several ids at once (Put all on Master
        passes every overridden one); `all` = every shape Move FX (with master: those not on it). Backed up, one undo
        step; refused under gig lock (store)."""
        from .fixtures import ConfigError
        from .fxoverrides import check, rig_items
        from .movemaster import has_size

        ids = [fx] if isinstance(fx, str) else list(fx)
        if ids == ["all"]:  # bug run 09/12/2026 B3: every shape Move FX that doesn't follow Master
            f = self.master_following()
            ids = sorted([*f["own"], *f["as_before"]]) if size in (None, "master") else \
                sorted(i for i, it in rig_items(self.autopilot.cfg).items() if it.bank == "move" and has_size(it.layer))
            if not ids:
                return {"fx": [], "size": size or "master", "backup": None}
        rig_name = self.names[0]
        data = self.store.read("rig", rig_name)
        ap = dict(data.get("autopilot") or {})
        items = rig_items(self.autopilot.cfg)
        fxo, var = dict(ap.get("fx") or {}), dict(ap.get("variants") or {})
        for i in ids:
            it = items.get(i)
            if it is None or it.bank != "move":
                raise ValueError(f"no Move FX {i!r}")
            block = var if i in var else fxo
            cur = dict(block.get(i) or {})
            cur.pop("size", None)
            try:
                if size not in (None, "master"):
                    cur["size"] = check(it, {"size": size}, f"autopilot fx {i}")["size"]
                else:
                    check(it, {"size": "master"}, f"autopilot fx {i}")
            except ConfigError as e:
                raise ValueError(str(e)) from e
            if block is fxo and not cur:
                fxo.pop(i, None)
            else:
                block[i] = cur
        ap["fx"], ap["variants"] = fxo, var
        if not ap["variants"]:
            ap.pop("variants")
        data["autopilot"] = ap
        bid = self.store.put("rig", rig_name, data, f"Move FX size {size} on {', '.join(ids)}")
        self.reload()
        return {"fx": ids, "size": size or "master", "backup": bid}

    def set_head_trim(self, width: float | None = None, throw: float | None = None, save: bool = True) -> dict[str, Any]:
        """v14: the rig's Width / Throw (-100 ... 100, every moving head) for the Autopilot's Move FX. Applied at once
        (gliding in); saved to the rig a second after the last change. A performance trim like the Autopilot's energy
        controls, so it works under gig lock (only this change is let through)."""
        from .headtrim import TRIM

        TRIM.set(width, throw)
        if save:
            self._trim_save_soon()
        return self.trim_status()

    def _trim_save_soon(self) -> None:
        import threading

        with self._save_timer_lock:  # web and MIDI threads both nudge this: one pending timer at a time
            old = self._trim_pending
            if old is not None:
                old.cancel()
            t = threading.Timer(1.0, lambda: self._trim_save(t))
            t.daemon = True
            self._trim_pending = t
            t.start()

    def _trim_save(self, timer: Any = None) -> None:
        """The live head trim written into the rig (backed up; lifts only the gig lock, like Between songs)."""
        from .headtrim import TRIM

        with self._save_timer_lock:  # a newer timer stays pending (only this one's slot is cleared)
            if timer is None or self._trim_pending is timer:
                self._trim_pending = None
        try:
            with self.store.recovery():
                self.save_autopilot({"head_trim": TRIM.to_config()})
        except Exception as e:  # e.g. the show file is open read-only elsewhere: the trim stays live, unsaved
            log.warning("head trim not saved: %s", e)
            self._trim_unsaved = str(e)
        else:
            self._trim_unsaved = ""

    def trim_status(self) -> dict[str, Any]:
        from .headtrim import TRIM

        clamped: set[str] = getattr(self.engine.rules, "clamped", set())
        w, t = TRIM.target
        return {"width": w, "throw": t, "unsaved": getattr(self, "_trim_unsaved", ""),
                "clamping": sorted(h for h in self.trim_heads() if h in clamped) if (w or t) else []}

    def preview_between(self, which: str = "between", look: dict[str, Any] | None = None, seconds: float = 10) -> str:
        """v10: the Between songs builder's Preview: the gap look (or walk-on / walk-off), as the page has it
        (`look`, checked as it would be saved) or as saved, for a while; then back to what was running.
        Colour and movement only (never haze: rule 5); rig scaling as when the autopilot plays it."""
        from .autopilot import parse_config
        from .fixtures import ConfigError
        from .fxbanks import Pick

        if which not in ("between", "walk_on", "walk_off"):
            raise ValueError("which: between, walk_on or walk_off")
        if look is None:
            cfg = self.autopilot.cfg
        else:
            try:
                cfg = parse_config({"between": {"look": look}} if which == "between" else {which: look})
            except ConfigError as e:
                raise ValueError(str(e)) from e
        got = cfg["between"]["look"] if which == "between" else cfg[which]
        if "scene" in got:
            return self.preview_scene(str(got["scene"]), seconds)
        label = {"between": "between songs", "walk_on": "walk-on", "walk_off": "walk-off"}[which]
        _, data = self.compose(Pick.from_dict(got), f"Preview: {label}")
        return self.preview_scene(data, seconds)

    def follow_axis(self, axis: str, v: float) -> str:
        """v9: the Follow target from a CC: x 0-1 = across the stage (left edge -> right edge), y 0-1 = back
        (front edge -> back); the other axis stays where it is (the middle of the stage to start)."""
        geo = getattr(self.files.palettes, "stage", None)
        if geo is None:
            return "follow: no calibrated heads (Heads > Calibrate heads)"
        v = min(1.0, max(0.0, v))
        x, y, z = geo.follow or geo.centre
        if axis == "x":
            x = (v - 0.5) * geo.size[0]
        else:
            y = v * geo.size[1]
        geo.follow = (round(x, 3), round(y, 3), z)
        return f"follow {x:.1f} m across, {y:.1f} m back"

    def ride_action(self, action: str, p: dict[str, Any], level: float | None = None) -> str:
        """Autopilot page controls (v3 Ride page), from the page, MIDI or OSC."""
        from .fxbanks import RANGES

        now = self.engine.clock()
        ap = self.autopilot
        if action == "autopilot":
            state = p.get("state", "toggle")
            on = (not ap.st.on) if state == "toggle" else state == "on"
            ap.set_on(on, now)
            return f"autopilot {'on' if on else 'off'}"
        if action == "hold":
            on = not ap.st.hold if p.get("on") is None else bool(p["on"])
            if not on and ap.st.held_look is not None:  # v15: Hold off while a look is held = exit it
                return self.exit_look()
            ap.set_hold(on)
            return f"hold {'on' if on else 'off'}"
        if action == "look_hold":  # v15 Looks: hold a saved look (swap if another is held)
            return self.hold_look(str(p.get("preset", "")), p.get("mode") or None)
        if action == "look_exit":
            return self.exit_look()
        if action == "look_mode":
            ap.set_hold_mode(str(p.get("mode", "exit")))
            return f"hold until {p.get('mode')}"
        if action == "look_next":
            if ap.st.held_look is not None:  # v15: Next look ends a held look (the Autopilot's next look plays)
                return self.exit_look()
            if ap.st.on:
                ap.next(now)
                return "next look"
            return "look_next: autopilot is off"
        if action == "look_prev":
            ap.previous(now)
            return "previous look"
        if action == "mood":
            m = p.get("mood", "auto")
            if m in ("up", "down"):
                return f"mood {ap.mood_step(1 if m == 'up' else -1, now)}"
            ap.set_mood(None if m == "auto" else m, now)
            if m in ("low", "mid", "high") and ap.st.held_look is not None:  # v15: a set pick ends a held look
                self.exit_look()
            return f"mood {m}"
        if action in ("walk_on", "walk_off"):
            ap.walk(action, now)
            return action.replace("_", "-")
        if action == "between_toggle":  # v12.1: the Between songs switch (a performance control)
            return self.set_between(None if p.get("on") is None else bool(p["on"]))
        if action == "between_look":  # G7: the Between look button (works under gig lock)
            return ap.between_look(None if p.get("on") is None else bool(p["on"]), now)
        if action == "alert_mute_toggle":  # G11: alert sound off / back (a performance control: works under gig lock)
            return self.alert_center.toggle_mute()
        if action == "drum_mode_toggle":  # G7: Drum mode (a performance control: works under gig lock)
            return self.set_drum_mode(None if p.get("on") is None else bool(p["on"]))
        if action == "between_ignore":  # G2: a possible ghost input -> Between songs › Ignore inputs
            return self.between_ignore(str(p.get("input", "")))
        if action == "standby_toggle":  # v27: the STANDBY key (a performance control: works under gig lock)
            return self.set_standby(None if p.get("on") is None else bool(p["on"]), by="midi")
        if action.startswith("standby_slot_") and action[-1:].isdigit():
            return self.standby_slot(int(action.rsplit("_", 1)[1]))
        if action == "preset":
            self.play_preset(str(p.get("preset")))
            return f"preset {p.get('preset')}"
        if action in ("trim_width", "trim_throw"):  # v14: head trim on a CC, every moving head (works under gig lock)
            v = level if level is not None else float(p.get("value", 50)) / 100
            val = round((min(1.0, max(0.0, v)) * 2 - 1) * 100, 1)
            if action == "trim_width":
                self.set_head_trim(width=val)
            else:
                self.set_head_trim(throw=val)
            return f"head trim {action[5:]} {val:+g}"
        if action == "move_size_master":  # v22: the Move FX master size on a CC (works under gig lock)
            from .movemaster import MASTER

            v = level if level is not None else float(p.get("value", 50)) / 100
            got = self.set_move_master(size_m=round(MASTER.from_midi(v), 2))["size_m"]
            return f"move size {got:g} m"
        if action in ("follow_x", "follow_y"):  # v9: a CC / fader moves the Follow target across / back
            return self.follow_axis(action[-1], level if level is not None else float(p.get("value", 50)) / 100)
        if action == "darkness":  # v6: live, eased; the look carries on (no re-play)
            v = level if level is not None else float(p.get("value", 0)) / 100
            got = self.darkness.set(v, "cc" if level is not None else str(p.get("source") or "slider"))
            return f"darkness {round(got * 100)}%"
        from .midi.map import canonical

        action = canonical(action)  # v3 names (ride_fx, ride_speed ...) still work
        pick = self.ride_pick
        if action == "autopilot_fx":
            bank, item = p.get("bank"), p.get("item")
            it = self.rig_auto().item(item) if item else None
            if bank not in ("move", "colour") or (item and (it is None or it.bank != bank)):  # v11: no drum bank
                raise ValueError("autopilot_fx needs bank move/colour and an FX item")
            setattr(pick, bank, item or None)
        elif action == "autopilot_palette":
            if p.get("palette") not in self.files.palettes.sets:
                raise ValueError(f"no palette {p.get('palette')!r}")
            pick.palette = p["palette"]
        elif action == "exclude_palette":  # v7 palette bank (MIDI / API / Claude): saved, no look change
            on = p.get("excluded")
            pal = str(p.get("palette") or "")
            if on is None:  # a pedal press toggles
                from .classify import auto_rig

                on = pal not in auto_rig(self.engine.rig).excluded_palettes
            self.exclude_palette(pal, bool(on))
            return f"palette {pal} {'left out' if on else 'put back'}"
        elif action in ("autopilot_lock", "palette_lock"):  # v7 layer lock (palette_lock: the v3 palette one)
            layer = "palette" if action == "palette_lock" else str(p.get("layer") or "")
            on = self.autopilot.set_lock(layer, None if p.get("on") is None else bool(p["on"]))
            return f"{layer} lock {'on' if on else 'off'}"
        elif action.startswith("feel_") and action[5:] in RANGES:
            key = action[5:]
            lo, hi = RANGES[key]
            bank = p.get("bank")
            v = lo + (hi - lo) * float(level if level is not None else p.get("value", 0.5)) if key != "speed" \
                else 4 ** (2 * float(level if level is not None else p.get("value", 0.5)) - 1)
            if p.get("value") is not None and level is None:
                v = max(lo, min(hi, float(p["value"])))
            target = pick.ride if not bank else pick.bank_ride.setdefault(bank, type(pick.ride)())
            setattr(target, key, v)
        else:
            raise ValueError(f"unknown autopilot action {action!r}")
        self.ride_play(pick.to_dict())
        return f"{action} ok"

    def learn_and_save(self, action: str, params: dict[str, Any] | None = None) -> str:
        """MIDI learn from the Ride page: the next pad or pedal does `action`, and the map is saved."""
        self.require_unlocked("MIDI learn")

        def learned(_m: Any) -> None:
            try:
                with self.store.acting("ui"):
                    self.save_midi_map()
            except Exception as e:  # e.g. gig lock came on meanwhile: the mapping still works until restart
                log.warning("couldn't save the learned mapping: %s", e)

        self.router.learn(action, params or {}, learned)
        return f"hit a pad or press a pedal for {action}"

    def flash_fx(self, kind: str, down: bool = True, colour: Any = None, side: str = "left",
                 length_ms: int | None = None) -> str:
        """Flash FX: held while down (length_ms None), or a timed hit."""
        from . import flashfx

        key = f"flashfx/{kind}"
        hit = flashfx.is_hit(kind)
        if hit and length_ms is None:  # v8: a Hit plays through from the press, whatever happens to the button
            length_ms = int(flashfx.HITS[kind] * 1000)
        if not down:
            if hit:
                return f"{kind} plays through"
            if length_ms is None:  # control priority: releasing fades back to the level below
                self.engine.release(key, self.engine.rig.release_fade_s)
            return f"{kind} off"
        lights, left = flashfx.lights_for(self)
        col = None
        if colour not in (None, "show"):
            col = self.files.palettes.colour(colour, "flash_fx colour") if isinstance(colour, str) else colour
        elif colour == "show":
            col = dict(self.engine.look.show_colour)
        now = self.engine.clock()
        length = None if length_ms is None else max(0.02, length_ms / 1000)
        fn = flashfx.make(kind, lights, now, col, length or 0.4, side=side, left=left,
                          frozen=self.engine.look if kind == "freeze" else None)
        self.engine.hold(flashfx.override(key, fn, now, length, 0.0))
        return f"{kind} on"

    def flash_fx_input(self, p: dict[str, Any], pressed: bool, one_shot: bool) -> str:
        """MIDI / OSC flash_fx: a pad or pedal holds it; a program change (no release) is timed."""
        from .flashfx import is_hit

        length = p.get("length_ms")
        if is_hit(str(p.get("fx"))):  # v8 Hit: fires on press, plays through; the release does nothing
            if not pressed:
                return "release"
        elif one_shot and length is None:
            length = 400  # a Hold from a program change (no release): a short burst
        if not pressed and length is not None:
            return "release"
        return self.flash_fx(str(p["fx"]), pressed, p.get("colour"), str(p.get("side", "left")),
                             None if length is None else int(length))

    # ------------------------------------------------------------------ named inputs (v3)

    # ------------------------------------------------------------------ v15: the MIDI page's Does column

    def input_does(self, input_id: str) -> list[dict[str, Any]]:
        """What an input does, as Does items: its MIDI-map entries (kit flashes included) and its role items."""
        from .midi.does import DRUM_ROLES, item_for

        inp = self.router.inputs.inputs.get(input_id)
        if inp is None:
            raise ValueError(f"no input {input_id!r}")
        out: list[dict[str, Any]] = [{"id": item_for(m.action, m.params), "params": dict(m.params), "from_kit": m.from_kit}
                                     for m in self.router.map.inputs_for(input_id)]
        kit = self.router.inputs.kits.get(self.router.inputs.active_kit or "")
        zone = kit.zone_for_input(input_id) if kit is not None else None
        drum = next((r for r in inp.roles if r in DRUM_ROLES), None)
        if drum and (zone is None or zone[1].tempo):
            out.append({"id": "tempo", "params": {"drum": drum}})
        out += [{"id": r, "params": {}} for r in ("count_in", "tap") if r in inp.roles]
        return out

    def set_input_does(self, input_id: str, does: list[dict[str, Any]]) -> str:
        """Set everything an input does (the Does column): its MIDI-map entries and its Tempo / Song start / Tap roles,
        as one checked, backed-up change to the MIDI map and inputs.yaml. Other roles (activity, darkness, labels)
        are left alone. Refused under gig lock."""
        from .midi.does import DOES_ROLES, DRUM_ROLES, items
        from .midi.map import Mapping, validate
        from .versions import stamped

        self.require_unlocked("changing what an input does")
        inp = self.router.inputs.inputs.get(input_id)
        if inp is None:
            raise ValueError(f"no input {input_id!r}")
        table = {d["id"]: d for d in items()}
        maps: list[Mapping] = []
        roles: list[str] = []
        tempo = False
        for x in does or []:
            it = table.get(str(x.get("id")))
            if it is None:
                raise ValueError(f"unknown Does item {x.get('id')!r}")
            params = dict(x.get("params") or {})
            if "role" in it:
                if it["id"] == "tempo":
                    drum = params.get("drum") or next((r for r in inp.roles if r in DRUM_ROLES), None) or "tom"
                    if drum not in DRUM_ROLES:
                        raise ValueError(f"Tempo: which drum is it ({', '.join(DRUM_ROLES)})?")
                    roles.append(drum)
                    tempo = True
                else:
                    roles.append(it["id"])
                continue
            if it["continuous"] and inp.type not in ("control_change", "osc"):
                raise ValueError(f"{it['id']} needs a CC (a fader or pedal) or OSC; {inp.name} is a {inp.type}")
            m = Mapping("input", 0, 0, it["action"], {**it["params"], **params}, input=input_id)
            validate(m, inp.type)
            maps.append(m)
        with self.store.edit():
            path = self.files.midimap_path
            mapdoc = self.router.map.to_dict()
            mapdoc["mappings"] = [m for m in mapdoc["mappings"] if m.get("input") != input_id] + [m.to_dict() for m in maps]
            data = self.store.read("inputs")
            dev = next((v for v in (data.get("devices") or {}).values() if input_id in ((v or {}).get("inputs") or {})), None)
            if dev is not None:
                entry = dev["inputs"][input_id] = dict(dev["inputs"][input_id] or {})
                keep = [r for r in entry.get("roles") or [] if r not in DOES_ROLES]
                if any(r in DRUM_ROLES for r in roles) and "activity" not in keep:
                    keep.append("activity")  # a drum counts for energy and songs, as a kit drum does
                new = keep + [r for r in roles if r not in keep]
                if new:
                    entry["roles"] = new
                else:
                    entry.pop("roles", None)
            else:  # a drum kit pad: Tempo is the zone's tempo flag; Song start / Tap its role
                for kit in (data.get("kits") or {}).values():
                    for piece in ((kit or {}).get("pieces") or {}).values():
                        for zid, z in ((piece or {}).get("zones") or {}).items():
                            if (z or {}).get("input", zid) != input_id and zid != input_id:
                                continue
                            z["tempo"] = tempo
                            other = next((r for r in roles if r in ("count_in", "tap")), None)
                            if other:
                                z["role"] = other
                            elif z.get("role") in ("count_in", "tap"):
                                z["role"] = next((r for r in roles if r in DRUM_ROLES), "trigger_only")
            ip = self.store.path("inputs", "")
            bid = self.store.apply({path: self.store.text_for(path, mapdoc), ip: self.store.text_for(ip, stamped(data))},
                                   f"input {input_id}: does {', '.join(str(x.get('id')) for x in does or []) or 'nothing'}")
        self.reload_inputs()  # v24 (#73)
        return bid

    def show_set_up(self) -> bool:
        """v26 A2 (#90): the open show is already set up (the first-run wizard isn't offered over it): it has lights
        and outputs, and isn't an untouched copy of the starter show (same fixtures.yaml and the same outputs in every
        rig as the shipped show: a new show file is made from it)."""
        from .paths import bundled_shows

        rig = self.engine.rig
        if not rig.patch.fixtures or not rig.outputs:
            return False
        root, ship = self.files.root, bundled_shows()
        try:
            if (root / "fixtures.yaml").read_bytes() != (ship / "fixtures.yaml").read_bytes():
                return True
            shipped = ShowStore(ship)
            for p in sorted((root / "rigs").glob("*.yaml")):
                if not (ship / "rigs" / p.name).exists():
                    return True
                if self.store.read("rig", p.stem).get("outputs") != shipped.read("rig", p.stem).get("outputs"):
                    return True
            return False
        except (OSError, ValueError, StoreError, ConfigError):
            return True  # can't compare: it's someone's show, don't offer the wizard over it

    def raw_mappings_view(self) -> list[dict[str, Any]]:
        """v26 A1 (#85): the running MIDI map's raw (unnamed) entries for the MIDI page: message, label, the key to
        edit it by, and `also`: named inputs on the same message that already do the same action (a duplicate, e.g.
        a legacy ch 10 note 40 flash beside the Band kit Snare's flash)."""
        rows = []
        mp, ins = self.router.map, self.router.inputs
        for m in mp.mappings:
            if m.type == "input" or m.from_kit:
                continue
            key = ({"type": "osc", "address": m.address} if m.type == "osc"
                   else {"type": m.type, "channel": m.channel, "number": m.number, "port": m.port or ""})
            same = ins.candidates(m.type, m.channel, m.number, m.port or "", m.address)
            also = [i.name for i in same if any(x.action == m.action for x in mp.inputs_for(i.id))]
            rows.append({"key": key, "where": where_of(m), "label": m.label(), "action": m.action,
                         "fixtures": list(m.params.get("fixtures") or []), "inputs": [i.name for i in same], "also": also})
        return rows

    def edit_raw_mapping(self, action: str, key: dict[str, Any], fixtures: Any = None) -> dict[str, Any]:
        """v26 A1 (#85): Delete / Edit (a flash's fixtures) / Convert to an input, on the running MIDI map's raw entry.
        Backed up; refused under gig lock."""
        self.require_unlocked("changing a raw MIDI mapping")
        try:
            bid, done = self.store.edit_raw_mapping(self.files.midimap_path.stem, action, key, fixtures)
        except StoreError as e:
            raise ValueError(str(e)) from e
        self.reload_inputs()
        return {"ok": True, "backup": bid, "done": done}

    def seen_add(self, rid: str, name: str, device: str, does: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """v15 "Heard, not named yet" › Add: name a heard message, put it in a device (an existing one, or a new one by
        name) and set what it does, so it joins that device's list."""
        out = self.seen_add_many([{"id": rid, "name": name}], device)[0]
        if does:
            self.set_input_does(out["input"], does)
        return out

    def seen_add_many(self, rows: list[dict[str, Any]], device: str) -> list[dict[str, Any]]:
        """v16: add several heard messages ({id, name}) to one device as one checked, backed-up change (Add ticked,
        a drop, Listen). An existing device by id or name, else a new one by that name."""
        import re as _re

        self.require_unlocked("adding an input")
        slug = lambda x: _re.sub(r"[^a-z0-9_]+", "_", x.lower()).strip("_")[:40]  # noqa: E731
        devs = self.router.inputs.devices
        want = (device or "").strip()
        known = next((d for d in devs.values() if not d.kit and (want in (d.id, d.name) or want.lower() == d.name.lower())), None)
        did = known.id if known else (slug(want) or "learned")
        if not known and did in devs:
            raise ValueError(f"{want} is a drum kit: add its pads on the Drum page")
        from .midi.seen import check_doc

        with self.store.edit():  # read and write as one step: Listen can add several at once
            data = self.store.read("inputs")
            out = self._seen_add_rows(rows, did, want, data)
            # v24 (#73): inputs.yaml and midi_seen.yaml (the tags) as one checked, backed-up change
            doc = check_doc(self.store.read("midi_seen") or None)
            for o in out:
                doc["tags"][o["id"]] = {"name": o["name"], "input": o["input"]}
            doc = check_doc(doc)
            ip, sp = self.store.path("inputs", ""), self.store.path("midi_seen", "")
            with self.store.acting("ui"):
                self.store.apply({ip: self.store.text_for(ip, data),
                                  sp: self.store.text_for(sp, {k: v for k, v in doc.items() if v})},
                                 f"add {', '.join(o['input'] for o in out)} to {did}")
        self.reload_inputs()
        return out

    def _seen_add_rows(self, rows: list[dict[str, Any]], did: str, want: str, data: dict[str, Any]) -> list[dict[str, Any]]:
        """Add the rows to `data` (inputs.yaml as read); the caller writes it."""
        import re as _re

        slug = lambda x: _re.sub(r"[^a-z0-9_]+", "_", x.lower()).strip("_")[:40]  # noqa: E731
        taken = set(self.router.inputs.inputs) | {k for v in (data.get("devices") or {}).values()
                                                 for k in ((v or {}).get("inputs") or {})}
        out: list[dict[str, Any]] = []
        for x in rows:
            rid = str(x.get("id", ""))
            r = self.seen.rows.get(rid)
            if r is None:
                raise ValueError(f"no row {rid!r} in the Seen list")
            have = self.router.inputs.match(r["type"], r["channel"], r["number"], r["port"], address=r.get("address", ""))
            if have:
                raise ValueError(f"{have[0].name} ({have[0].id}) is already this message: change it in its device")
            label = str(x.get("name") or "").strip() or self.seen_suggest(rid)["name"]
            iid = base = slug(label) or "input"
            n = 2
            while iid in taken:  # a new input never takes over another one's id
                iid, n = f"{base[:37]}_{n}", n + 1
            taken.add(iid)
            msg = {"type": r["type"], "channel": r["channel"], "number": r["number"], "port": r["port"],
                   "address": r.get("address", "")}
            self._write_input(iid, msg, device=did, label=label, data=data, device_name=want or None)
            out.append({"id": rid, "input": iid, "device": did, "name": label})
        return out

    # ------------------------------------------------------------------ v16: MIDI page tiles (counts, suggestions,
    # Listen for new, Test)

    def _seen_keep(self, r: dict[str, Any]) -> bool:
        """A named input claims this Seen row (its counts are kept: never evicted or cleared as unnamed)."""
        return bool(self.router.inputs.match(r["type"], r["channel"], r["number"], r["port"], address=r.get("address", "")))

    def input_counts(self) -> dict[str, dict[str, Any]]:
        """Per named input: presses tonight and all time, last heard and first seen (summed over its messages)."""
        out: dict[str, dict[str, Any]] = {}
        for r in list(self.seen.rows.values()):
            for i in self.router.inputs.match(r["type"], r["channel"], r["number"], r["port"], address=r.get("address", "")):
                c = out.setdefault(i.id, {"count_tonight": 0, "count_total": 0, "last": None, "first": None})
                c["count_tonight"] += int(r.get("tonight", 0))
                c["count_total"] += int(r.get("hits", 0))
                if r.get("hits") or r.get("tonight"):
                    c["last"] = max(c["last"] or 0, r["last"])
                    c["first"] = min(c["first"] or r["first"], r["first"])
        return out

    def reset_counts(self) -> dict[str, Any]:
        """Reset counts: tonight back to 0 for every input (all-time kept). Allowed under gig lock (no show data)."""
        return {"since": self.seen.reset_tonight()}

    def seen_suggest(self, rid: str) -> dict[str, Any]:
        """The device a heard message most likely belongs to (its channel, its port, then a group named like a device)
        and a name (the GM drum map for channel 10 notes; pedal / bank numbers on a pedal board)."""
        from .midi.named import GM_DRUMS, suggest

        r = self.seen.rows.get(rid) or {}
        devs = [d for d in self.router.inputs.devices.values() if not d.kit]
        port = str(r.get("port") or "").lower()
        by_port = [d for d in devs if d.port and d.port.lower() in port]
        by_ch = [d for d in devs if d.channel and d.channel == r.get("channel")]
        dev = next((d for d in by_ch if d in by_port), None) or (by_ch[0] if by_ch else None) or (by_port[0] if by_port else None)
        if dev is None and r:
            g = self.seen.doc["groups"].get(self.seen.group_of(rid, r)) or {}
            dev = next((d for d in devs if g.get("name") and d.name.lower() == str(g["name"]).lower()), None)
        typ, ch, num = r.get("type", ""), int(r.get("channel") or 0), int(r.get("number") or 0)
        if typ == "note" and ch == 10 and num in GM_DRUMS:
            name = GM_DRUMS[num][1]
        elif typ == "program_change" and dev is not None and dev.layout == "pedal_board":
            bank, pedal = num // 10 + 1, num % 10 + 1
            name = f"Pedal {pedal}" if bank == 1 else f"Bank {bank} · {pedal}"
        else:
            name = suggest(typ, ch, num, str(r.get("address") or ""))[1] if typ else ""
        return {"device": dev.id if dev else None, "device_name": dev.name if dev else None, "name": name}

    def listen(self, device: str | None) -> dict[str, Any]:
        """Listen for new on a device: unnamed presses that match it (its channel / port; a device with neither takes
        any) become its tiles straight away. One device at a time; None / Done stops. Refused under gig lock."""
        if device is None:
            with self._listen_lock:
                self._listen = None
            return {"listening": None}
        self.require_unlocked("Listen for new")
        d = self.router.inputs.devices.get(device)
        if d is None or d.kit:
            raise ValueError(f"no device {device!r} to listen on" if d is None else "add a kit's pads on the Drum page")
        with self._listen_lock:
            self._listen = {"device": device, "until": time.monotonic() + LISTEN_S, "added": [], "pending": set()}
        return {"listening": device}

    def listening(self) -> dict[str, Any] | None:
        with self._listen_lock:
            lst = self._listen
            if lst is None:
                return None
            if time.monotonic() > lst["until"] or self.gig_lock or lst["device"] not in self.router.inputs.devices:
                self._listen = None  # 60 s with nothing new, gig lock on, or the device gone
                return None
            return {"device": lst["device"], "left_s": round(lst["until"] - time.monotonic(), 1),
                    "added": list(lst["added"])}

    def _listen_hit(self, rid: str) -> None:
        """A Seen row hit (MIDI thread): while listening, an unnamed press for the device is added (off this thread)."""
        r = self.seen.rows.get(rid)
        if r is None or self.listening() is None or self._seen_keep(r) or not r.get("tonight"):
            return
        with self._listen_lock:
            lst = self._listen
            if lst is None:
                return
            d = self.router.inputs.devices.get(lst["device"])
            if d is None:
                return
            if (d.channel and d.channel != r["channel"]) or (d.port and d.port.lower() not in str(r["port"]).lower()):
                return  # not this device's (review 2): it goes to the Heard list as normal
            pending = lst.setdefault("pending", set())
            if rid in pending:
                return
            pending.add(rid)
            device = lst["device"]

        def add() -> None:
            try:
                out = self.seen_add_many([{"id": rid, "name": self.seen_suggest(rid)["name"]}], device)
                with self._listen_lock:
                    lst["added"].append(out[0]["input"])
                    lst["until"] = time.monotonic() + LISTEN_S  # each new one gives another 60 s
            except Exception:  # noqa: BLE001 - e.g. gig lock came on; the message stays in the Heard list
                log.exception("Listen for new: adding %s failed", rid)
            finally:
                with self._listen_lock:
                    pending.discard(rid)

        threading.Thread(target=add, name="listen-add", daemon=True).start()

    def test_input(self, input_id: str) -> str:
        """Test: fire what an input does once, through the same route as the pedal / pad (never the tempo). Notes and
        program changes; not a CC / OSC fader (it would jump to one value). Refused under gig lock."""
        from .midi.router import Incoming

        self.require_unlocked("testing an input")
        inp = self.router.inputs.inputs.get(input_id)
        if inp is None:
            raise ValueError(f"no input {input_id!r}")
        if inp.type == "note":
            return self.drum_hit(input_id)
        if inp.type != "program_change" or not inp.numbers:
            raise ValueError(f"{inp.name} is a {inp.type}: Test is for pads and pedals")
        self.router.test_hit = True
        try:
            return self.router.handle(Incoming("program_change", int(inp.channel or 1), int(inp.numbers[0]), 0, True,
                                               "program_change"), inp.port or "test")
        finally:
            self.router.test_hit = False

    def seen_ignore(self, rid: str) -> dict[str, Any]:
        """v15: "Ignore" a heard message: it leaves the Heard, not named yet box (kept in the Seen list)."""
        self.require_unlocked("MIDI Seen list tags")
        if rid not in self.seen.rows:
            raise ValueError(f"no row {rid!r} in the Seen list")

        def ignore(doc: dict[str, Any]) -> None:
            doc["tags"][rid] = {**(doc["tags"].get(rid) or {}), "ignore": True}

        self._seen_doc_edit(ignore, f"MIDI Seen list: ignore {rid}")
        return {"id": rid, "ignored": True}

    def _map_changes(self, extra: Any = None, data: dict[str, Any] | None = None) -> dict[Path, str | None]:
        """The running MIDI map (plus `extra`, a Mapping) and any inputs MIDI learn made, as file texts. `data`:
        inputs.yaml as already read and changed by the caller."""
        from .versions import stamped

        path = self.files.midimap_path
        mapdoc = self.router.map.to_dict()
        if extra is not None:
            mapdoc["mappings"].append(extra.to_dict())
        changes: dict[Path, str | None] = {path: self.store.text_for(path, mapdoc)}
        if self.router.new_inputs:
            data = data if data is not None else self.store.read("inputs")
            devices = data.setdefault("devices", {}) or {}
            data["devices"] = devices
            for iid in self.router.new_inputs:
                inp = self.router.inputs.get(iid)
                if inp is None:
                    continue
                dev = devices.setdefault(inp.device, {"name": self.router.inputs.devices[inp.device].name, "inputs": {}})
                dev.setdefault("inputs", {})[iid] = inp.to_dict(dev.get("channel"), dev.get("port"))
            ip = self.store.path("inputs", "")
            changes[ip] = self.store.text_for(ip, stamped(data))
        return changes

    def save_midi_map(self) -> str:
        """Save the running MIDI map, with any inputs MIDI learn made, as one checked change."""
        self.require_unlocked("saving the MIDI map")
        bid = self.store.apply(self._map_changes(), f"save MIDI map {self.files.midimap_path.stem}")
        self.router.new_inputs = []
        self.reload_inputs()  # v24 (#73)
        return bid

    def learn_input(self, name: str, device: str | None = None, add: bool = False) -> str:
        """Arm input learn: the next message becomes input `name`'s (new inputs go in `device`).
        add=True adds the note to the ones it has (snare head + rim)."""
        self.require_unlocked("MIDI learn")

        def learned(msg: dict[str, Any]) -> None:
            try:
                self._write_input(name, msg, device, add)
            except Exception as e:  # e.g. the message is already another input's: say so in the monitor
                log.warning("input learn for %s refused: %s", name, e)
                self.learn_error = str(e)

        self.learn_error = ""
        self.router.learn_input(name, learned)
        return f"hit the pad or press the pedal for {name}"

    def _write_input(self, name: str, msg: dict[str, Any], device: str | None = None, add: bool = False,
                     roles: list[str] | None = None, label: str | None = None, data: dict[str, Any] | None = None,
                     device_name: str | None = None) -> None:
        """A named input from a message (Learn, and v12 Seen list Tag), written to inputs.yaml and reloaded. v16: with
        `data` (inputs.yaml already read), only `data` changes - the caller writes several in one change."""
        from .midi.named import suggest

        batch = data is not None
        data = data if data is not None else self.store.read("inputs")
        devs = data.setdefault("devices", {}) or {}
        data["devices"] = devs
        did = next((d for d, v in devs.items() if name in ((v or {}).get("inputs") or {})), None) or device or "learned"
        dev = devs.setdefault(did, {"name": device_name or did.replace("_", " ").title(), "inputs": {}})
        dev.setdefault("inputs", {})
        entry = dict(dev["inputs"].get(name) or {})
        if msg["type"] == "osc":
            entry.update({"type": "osc", "address": msg["address"]})
            for k in ("notes", "number", "numbers", "channel", "port", "velocity"):
                entry.pop(k, None)
        else:
            same = entry.get("type") == msg["type"]
            entry["type"] = msg["type"]
            entry.pop("address", None)
            if msg["type"] == "note":
                had = entry.get("notes") if same and add else []
                entry["notes"] = list(dict.fromkeys([*(had or []), msg["number"]]))
                entry.pop("number", None)
            else:
                entry["number"] = msg["number"]
                entry.pop("notes", None)
                entry.pop("velocity", None)
            if msg["channel"] != dev.get("channel"):
                entry["channel"] = msg["channel"]
            else:
                entry.pop("channel", None)
            if msg.get("port") and dev.get("port") is None and entry.get("port"):
                entry["port"] = msg["port"]
        if label:
            entry["name"] = label
        elif "name" not in entry:
            entry["name"] = suggest(msg["type"], msg["channel"], msg["number"], msg.get("address") or "")[1]
        if roles:
            entry["roles"] = list(dict.fromkeys([*roles, *(entry.get("roles") or [])]))
        dev["inputs"][name] = entry
        if batch:
            return
        with self.store.acting("ui"):
            self.store.put("inputs", "", data, f"learn input {name}")
        self.reload_inputs()

    # ------------------------------------------------------------------ v12: MIDI Seen list

    def seen_view(self, device: str = "", channel: int | None = None, type_: str = "", group: str = "",
                  state: str = "", sort: str = "last") -> dict[str, Any]:
        """Every distinct message heard, with its group (colour), tag and what it's mapped to; filtered and sorted."""
        from .midi.monitor import note_name
        from .midi.seen import UNKNOWN

        doc = self.seen.doc
        groups = {**{k: {"id": k, **v} for k, v in doc["groups"].items()}, "unknown": dict(UNKNOWN, rules=[], mute=False)}
        rows = []
        for rid, r in list(self.seen.rows.items()):
            gid = self.seen.group_of(rid, r)
            tag = doc["tags"].get(rid) or {}
            named = self.router.inputs.match(r["type"], r["channel"], r["number"], r["port"], address=r.get("address", ""))
            row = {"id": rid, **r, "group": gid, "colour": groups[gid]["colour"], "tag": tag, "hand": rid in doc["rows"],
                   "note": note_name(r["number"]) if r["type"] == "note" else "",
                   "named": named[0].id if named else None, "muted": bool(groups[gid].get("mute")),  # v15: Heard box
                   "suggest": self.seen_suggest(rid) if not named else None,  # v16: device guess + name
                   "echo_only": bool(r.get("relayed")) and r.get("relayed") == r.get("count")}  # #72: thru echoes only
            if device and device.lower() not in r["port"].lower():
                continue
            if channel is not None and r["channel"] != channel:
                continue
            if type_ and r["type"] != type_:
                continue
            if group and gid != group:
                continue
            hide = {"mapped": not r.get("mapped"), "unmapped": bool(r.get("mapped")), "tagged": not tag}
            if hide.get(state, False):
                continue
            rows.append(row)
        key = {"number": lambda x: (x["type"], x["channel"], x["number"]), "group": lambda x: (x["group"], -x["last"])}
        rows.sort(key=key.get(sort, lambda x: -x["last"]))
        counts: dict[str, dict[str, Any]] = {}
        for r in rows:
            c = counts.setdefault(r["group"], {"rows": 0, "last": 0.0})
            c["rows"] += 1
            c["last"] = max(c["last"], r["last"])
        from .midi.named import CONTINUOUS_ROLES, TAG_ROLES

        return {"rows": rows, "groups": groups, "group_counts": counts, "total": len(self.seen.rows),
                "counts_since": self.seen.tonight_since,  # v16
                "locked": bool(self.gig_lock), "roles": list(TAG_ROLES), "cc_roles": list(CONTINUOUS_ROLES)}

    def _seen_doc_edit(self, change: Any, note: str, also: dict[Path, str | None] | None = None) -> str:
        """Read midi_seen.yaml, change it, write it (backed up; refused under gig lock), then reload the list.
        v24 (#73): `also` (other files' new text) goes in the same change."""
        from .midi.seen import check_doc

        with self.store.edit():
            doc = check_doc(self.store.read("midi_seen") or None)
            change(doc)
            doc = check_doc(doc)
            sp = self.store.path("midi_seen", "")
            bid = self.store.apply({**(also or {}), sp: self.store.text_for(sp, {k: v for k, v in doc.items() if v})},
                                   note)
        self._load_seen_doc(self.files.root)
        return bid

    def seen_tag(self, rid: str, name: str = "", role: str = "", action: str = "", group: str = "") -> dict[str, Any]:
        """Tag a row: a name and role, and / or map it in one step - a named input (as Learn makes) plus, with
        `action`, a MIDI-map entry for that input. A drum role puts it in its sub-group (kick -> Kick)."""
        import re as _re

        from .midi.map import ACTIONS, Mapping
        from .midi.named import CONTINUOUS_ROLES, TAG_ROLES
        from .midi.seen import ROLE_GROUPS

        self.require_unlocked("MIDI Seen list tags")
        r = self.seen.rows.get(rid)
        if r is None:
            raise ValueError(f"no row {rid!r} in the Seen list")
        label = (name or "").strip()
        role = (role or "").strip()
        # v12.1: everything is checked before anything is written, so a refused Tag leaves nothing half-done
        if role and role not in TAG_ROLES:
            raise ValueError(f"role {role!r} isn't one of {', '.join(TAG_ROLES)}; a role is optional (leave it empty "
                             "for a pedal, button or fader)")
        if role in CONTINUOUS_ROLES and r["type"] not in ("control_change", "osc"):
            raise ValueError(f"role {role!r} needs a CC (e.g. an expression pedal); this row is a {r['type']}")
        if action and action not in ACTIONS:
            raise ValueError(f"unknown action {action!r}")
        if group and group not in self.seen.doc["groups"]:
            raise ValueError(f"no group {group!r}")
        out: dict[str, Any] = {"id": rid}
        # v24 (#73): the input, the MIDI-map entry and the tag go in as one checked, backed-up change
        changes: dict[Path, str | None] = {}

        def change(doc: dict[str, Any]) -> None:
            if label or role:
                doc["tags"][rid] = {k: v for k, v in (("name", label), ("role", role), ("input", out.get("input"))) if v}
            if role in ROLE_GROUPS and role not in doc["groups"]:
                doc["groups"][role] = {"name": role.title(), "colour": ROLE_GROUPS[role], "rules": [], "mute": False}
            if group:
                if group not in doc["groups"]:
                    raise ValueError(f"no group {group!r}")
                doc["rows"][rid] = group

        with self.store.edit():
            if label or role:
                # a message a named input already claims (e.g. an FCB1010 pedal the device file names) re-tags that
                # input rather than adding a second one that would clash with it
                have = self.router.inputs.match(r["type"], r["channel"], r["number"], r["port"], address=r.get("address", ""))
                data = self.store.read("inputs")
                own = {k for v in (data.get("devices") or {}).values() for k in ((v or {}).get("inputs") or {})}
                iid = next((i.id for i in have if i.id in own), None)
                kit = next((i.id for i in have if i.id not in own), None)
                if iid is None and kit is not None and not action:
                    iid = kit  # a drum kit pad: the kit page owns it, the tag just names the row
                else:
                    if iid is None:
                        iid = _re.sub(r"[^a-z0-9_]+", "_", (label or f"{role}_{r['number']}").lower()).strip("_")[:40] or "input"
                    msg = {"type": r["type"], "channel": r["channel"], "number": r["number"], "port": r["port"],
                           "address": r.get("address", "")}
                    self._write_input(iid, msg, device=None, roles=[role] if role else None, label=label or None, data=data)
                    ip = self.store.path("inputs", "")
                    changes[ip] = self.store.text_for(ip, data)
                out["input"] = iid
                if action:  # and map it in one step: input -> action in the MIDI map, saved with it
                    changes.update(self._map_changes(Mapping("input", 0, 0, action, {}, input=iid), data))
                    out["action"] = action
            out["backup"] = self._seen_doc_edit(change, f"Seen list: tag {rid}", changes)
        if action and (label or role):
            self.router.new_inputs = []  # saved with the map
        if changes:
            self.reload_inputs()
        return out

    def seen_set_group(self, ids: list[str], group: str | None) -> dict[str, Any]:
        """Put rows in a group by hand (overrides the rules); group None / '' = back to the rules."""
        self.require_unlocked("MIDI Seen list groups")

        def change(doc: dict[str, Any]) -> None:
            if group and group not in doc["groups"]:
                raise ValueError(f"no group {group!r}")
            for rid in ids:
                if group:
                    doc["rows"][rid] = group
                else:
                    doc["rows"].pop(rid, None)

        return {"backup": self._seen_doc_edit(change, f"Seen list: {len(ids)} rows to {group or 'their rules'}")}

    def save_midi_group(self, gid: str, name: str = "", colour: str = "", rules: Any = None,
                        mute: bool | None = None) -> dict[str, Any]:
        """A Seen list group: name, colour (#rrggbb), auto-group rules ({device, channel, type, low, high}), mute."""
        self.require_unlocked("MIDI Seen list groups")

        def change(doc: dict[str, Any]) -> None:
            g = dict(doc["groups"].get(gid) or {"name": name or gid, "rules": [], "mute": False})
            if name:
                g["name"] = name
            if colour:
                g["colour"] = colour
            if rules is not None:
                g["rules"] = rules
            if mute is not None:
                g["mute"] = bool(mute)
            doc["groups"][gid] = g

        return {"backup": self._seen_doc_edit(change, f"Seen list: group {gid}"), "group": gid}

    def delete_midi_group(self, gid: str) -> dict[str, Any]:
        self.require_unlocked("MIDI Seen list groups")

        def change(doc: dict[str, Any]) -> None:
            if gid not in doc["groups"]:
                raise ValueError(f"no group {gid!r}")
            doc["groups"].pop(gid)
            doc["rows"] = {k: v for k, v in doc["rows"].items() if v != gid}

        return {"backup": self._seen_doc_edit(change, f"Seen list: delete group {gid}")}

    def seen_clear(self, what: str, rid: str | None = None, group: str | None = None) -> dict[str, Any]:
        """Clear rows (never a mapping, group or tag): row, group, all or unmapped. A cleared message that comes
        again is back."""
        self.require_unlocked("clearing the MIDI Seen list")
        if what == "heard":  # the MIDI page's Heard list: exactly the rows it shows (named inputs keep theirs)
            ids = [r["id"] for r in self.seen_view()["rows"] if not r["named"] and not r["muted"] and not r["echo_only"]
                   and not any(r["tag"].get(k) for k in ("name", "input", "ignore"))]
            return {"cleared": sum(self.seen.clear("row", i) for i in ids), "total": len(self.seen.rows)}
        n = self.seen.clear(what, rid, group, mapped={k for k, r in self.seen.rows.items() if r.get("mapped")})
        return {"cleared": n, "total": len(self.seen.rows)}

    def calibrate(self, name: str, level: str, action: str = "start") -> dict[str, Any]:
        """Velocity calibration: `start` listens to input `name`; play it at `level` (quiet, normal
        or loud) a few times; `done` stores the median velocity in its curve (inputs.yaml)."""
        import statistics

        if level not in ("quiet", "normal", "loud"):
            raise ValueError("level is quiet, normal or loud")
        inp = self.router.inputs.get(name)
        if inp is None or inp.type != "note":
            raise ValueError(f"{name!r} isn't a note input: only pads and keys have a velocity")
        if action == "start":
            self.require_unlocked("calibration")
            self._cal_hits: list[int] = []

            def hit(i: Any, m: Any, now: float) -> None:
                if i.id == name and m.pressed:
                    self._cal_hits.append(int(m.value))

            self._cal_listener = hit
            self.router.input_listeners.append(hit)
            return {"ok": True, "listening": name, "level": level}
        listener = getattr(self, "_cal_listener", None)
        if listener in self.router.input_listeners:
            self.router.input_listeners.remove(listener)
        hits = list(getattr(self, "_cal_hits", []))
        if action == "cancel":
            return {"ok": True}
        if not hits:
            raise ValueError(f"no hits on {name} heard: play it a few times, then press done")
        value = int(statistics.median(hits))
        data = self.store.read("inputs")
        for dev in (data.get("devices") or {}).values():
            entry = ((dev or {}).get("inputs") or {}).get(name)
            if entry is not None:
                curve = dict(entry.get("curve") or {})
                curve[level] = value
                order = [curve[k] for k in ("quiet", "normal", "loud") if k in curve]
                if order != sorted(order) or len(set(order)) != len(order):
                    raise ValueError(f"{level} came out at velocity {value}, which doesn't sit between the "
                                     f"other levels ({curve}): play it again")
                entry["curve"] = curve
                bid = self.store.put("inputs", "", data, f"calibrate {name} {level}: velocity {value}")
                self.reload()
                return {"ok": True, "velocity": value, "hits": len(hits), "curve": curve, "backup": bid}
        raise ValueError(f"no input {name!r} in inputs.yaml")

    # ------------------------------------------------------------------ colour wheel and palettes (v3)

    def colour_preview(self, colour: Any, fixtures: list[str]) -> dict[str, Any]:
        """What each light can really make of `colour` (colour wheel): the channel values after
        colour mixing, the colour you'd see, and for wheel lights the slot it snaps to."""
        from .colourmix import brightness, mix, nearest_slot
        from .colourtheory import hex_of
        from .look import parse_colour

        c = self.files.palettes.colour(colour, "colour") if isinstance(colour, str) else parse_colour(colour, "colour")
        try:
            fixtures = self.engine.rig.patch.resolve(list(fixtures))  # groups and "all" too
        except ConfigError:
            pass
        want = hex_of({k: min(1.0, c.get(k, 0.0) + c.get("white", 0.0)) for k in ("red", "green", "blue")})
        out = []
        for fid in fixtures:
            fx = self.engine.rig.patch.fixtures.get(fid)
            if fx is None:
                continue
            t = fx.type
            em = t.emitters
            row: dict[str, Any] = {"id": fid, "emitters": sorted(em)}
            if em:
                m = mix(c, t)
                row["channels"] = {k: round(m.get(k, 0.0), 4) for k in em}
                shown = {k: m.get(k, 0.0) for k in ("red", "green", "blue")}
                for k, (r, g, b) in (("white", (1, 1, 1)), ("amber", (1, 0.5, 0))):
                    if k in em:
                        shown = {"red": shown["red"] + r * m.get(k, 0.0), "green": shown["green"] + g * m.get(k, 0.0),
                                 "blue": shown["blue"] + b * m.get(k, 0.0)}
                if not any(x in em for x in ("red", "green", "blue")):
                    level = brightness(m)
                    shown = {"red": level, "green": level, "blue": level}
                row["shown"] = hex_of({k: min(1.0, v) for k, v in shown.items()})
            slot = nearest_slot(c, t) if t.wheel else None
            if slot is not None:
                row["slot"] = next((k for k, v in t.wheel.items() if v is slot), str(slot.value))
                row["shown"] = hex_of(slot.colour or {})
            row["differs"] = row.get("shown", want) != want
            out.append(row)
        return {"colour": want, "fixtures": out}

    def palette_preview(self, key: str, mode: str = "static", seconds: float = 10) -> str:
        """Show a palette on the rig for a few seconds: one colour per light (static) or a chase."""
        pal = self.files.palettes.sets.get(key)
        if pal is None:
            raise ValueError(f"no palette {key!r}")
        lights = [f.id for f in self.engine.rig.fixtures if f.type.emitters and f.kind != Kind.HAZE
                  and f.id not in self.engine.rig.exempt]
        cols = pal["colours"]
        if mode == "chase":
            if len(cols) < 2:
                cols = [cols[0], "off"]
            layers = [{"fixtures": lights, "effect": "colour_chase", "colours": cols, "period_s": 4, "spread": 1, "fade": True}]
        else:
            layers = [{"fixtures": [f], "colour": cols[i % len(cols)]} for i, f in enumerate(lights)]
        return self.preview_scene({"name": f"palette {pal['name']}", "layers": layers}, seconds)

    def make_starter(self, overwrite: bool = False) -> dict[str, Any]:
        """Write the starter show (and its scenes) for the running rig, then play it."""
        from .starters import starter
        from .versions import stamped

        self.require_unlocked("making the starter show")
        scenes, show = starter(self.engine.rig)
        changes: dict[Any, str | None] = {}
        exists = []
        for name, data in scenes.items():
            p = self.store.path("scene", name)
            exists += [p.name] if p.exists() else []
            changes[p] = self.store.text_for(p, stamped(data))
        p = self.store.path("show", "starter")
        exists += [p.name] if p.exists() else []
        changes[p] = self.store.text_for(p, stamped(show))
        if exists and not overwrite:
            raise ValueError(f"there's already a starter show ({', '.join(exists)}): replace it?")
        bid = self.store.apply(changes, "starter show")
        notes = self.reload()
        self.ctl.select_show("starter", "calm")
        return {"backup": bid, "scenes": sorted(scenes), "notes": notes}

    def save_layout(self, layout: dict[str, Any], centre: Any = ...) -> str:
        """Write the light layout into this rig's file (validated + backed up like any edit). v8 `centre`:
        {x, y} sets the stage centrelines, None clears them (auto: the middle), left out keeps them."""
        from .rig import CENTRE_KEY

        rig_name = self.names[0]
        data = self.store.read("rig", rig_name)
        if not isinstance(layout, dict):
            raise ValueError("layout must map fixture ids to {x, y, rot, shape}")
        old: dict[str, Any] = data["layout"] if isinstance(data.get("layout"), dict) else {}
        keep = old.get(CENTRE_KEY) if CENTRE_KEY not in self.engine.rig.patch.fixtures else None
        data["layout"] = {fid: parse_placement(fid, p).to_dict() for fid, p in layout.items() if fid != CENTRE_KEY
                          or fid in self.engine.rig.patch.fixtures}
        c = keep if centre is ... else centre
        if c is not None and CENTRE_KEY not in self.engine.rig.patch.fixtures:
            if not isinstance(c, dict):
                raise ValueError("centre: {x, y} in grid cells, or null for the middle of the lights")
            data["layout"][CENTRE_KEY] = {"x": c.get("x"), "y": c.get("y")}
        data.pop("stage", None)
        bid = self.store.put("rig", rig_name, data, f"light layout for rig {rig_name}")
        self.reload()
        return bid

    def layout_view(self) -> dict[str, Any]:
        from .layout import layout_view

        return {"rig": self.names[0], **layout_view(self.engine.rig)}

    def set_positions(self, positions: dict[str, Any]) -> str:
        """Set some lights' places ({fid: {x, y, z, rot}}) in this rig's file; the rest stay as they are."""
        from .layout import merge_positions

        rig_name = self.names[0]
        data = self.store.read("rig", rig_name)
        data["layout"] = merge_positions(self.engine.rig, data.get("layout"), positions)
        bid = self.store.put("rig", rig_name, data, f"place {', '.join(sorted(positions))} on rig {rig_name}")
        self.reload()
        return bid

    # ------------------------------------------------------------------ preview

    def preview_scene(self, scene: str | dict, seconds: float = 10, step: int | None = None,
                      play_from: int | None = None, darkness: float | None = None) -> str:
        """Play a scene for a while. step: hold that step (0-based); play_from: run the steps from there."""
        self.require_unlocked("preview")
        if isinstance(scene, str):
            if scene not in self.files.scenes:
                raise ValueError(f"no scene {scene!r}")
            sc = self.files.scenes[scene]
        else:
            scene = upgrade(scene, "scene", "preview")
            sc = parse_scene(scene, self.files.patch, self.files.palettes, scene.get("name", "preview"))
            if sc.uses_intensity and self.engine.rig.profile.master_gate:
                raise ValueError(f"{sc.name} {INTENSITY_RULE1}")
        first = step if step is not None else (play_from or 0)
        dk = None if darkness is None else max(0.0, min(1.0, float(darkness) / 100))
        self.engine.preview(ScenePlayer(sc, self.engine.rig, self.engine.clock(), self.ctl.tempo.eff,
                                        first_step=first, only_step=step,
                                        darkness=None if dk is None else (lambda now: dk),
                                        dark_exp=float(self.autopilot.cfg.get("darkness_exponent", 2.0))), seconds, sc)
        msg = f"previewing {sc.name} for {seconds:.0f} s, then back to {self.ctl.describe()}"
        if dk is not None:
            msg += f" (at darkness {round(dk * 100)} %; the live value is unchanged)"
        if self.engine.rig.profile.master_gate and not self.engine.master:
            msg += " (MASTER is off, so the rig stays dark)"
        return msg

    # ------------------------------------------------------------------ busking

    def busk(self, panel_key: str, wid: str, down: bool = True, level: float | None = None) -> str:
        """A busk widget pressed (down), let go, or its fader moved (level 0-1). From the Busk page,
        or MIDI / OSC (action busk). Plays under gig lock. v10: its MIDI part is sent after the lighting
        part; a port that isn't plugged in gives a warning (kept in busk_warning) and the lighting still runs."""
        panel = self.files.panels.get(panel_key)
        if panel is None:
            raise ValueError(f"no Override panel {panel_key!r}")
        w = panel.widget(wid)
        key = f"{panel_key}/{wid}"
        self._busk_warn.text = ""
        if w.type == "midi":
            with self._busk_lock:  # read and toggle the latch together (MIDI, OSC and web threads)
                was_on = key in self._midi_latched
                result = self._busk_midi_only(w, key, down, was_on)
        else:
            was_on = any(o.key == key for o in self.engine.held())
            result = self._busk_light(panel, w, key, down, level)
        if not w.midi:
            return result
        if w.type == "fader":
            if level is not None:
                self._fader_midi.move(key, w.midi, level)
        elif w.latching:
            if down:
                self._busk_warn.text = "; ".join(self._send_parts(key, w.midi, not was_on, f"Override {w.label}"))
        else:
            self._busk_warn.text = "; ".join(self._send_parts(key, w.midi, down, f"Override {w.label}"))
        return f"{result} ({self.busk_warning})" if self.busk_warning else result

    def _busk_midi_only(self, w: Widget, key: str, down: bool, was_on: bool) -> str:
        if w.mode == "latch":
            if not down:
                return "release"
            with self._busk_lock:
                if was_on:
                    self._midi_latched.discard(key)
                    return f"{w.label} off"
                self._midi_latched.add(key)
            return f"{w.label} on"
        return f"{w.label} {'on' if down else 'off'}"

    def release_all(self, fade_s: float = 0.0) -> None:
        """Release every Override (the page's Release all); latched midi buttons send their off messages."""
        self.engine.release_all(fade_s)
        with self._busk_lock:
            latched, self._midi_latched = sorted(self._midi_latched), set()
        for key in latched:
            panel_key, wid = key.split("/", 1)
            panel = self.files.panels.get(panel_key)
            if panel is not None and any(x.id == wid for x in panel.widgets):
                w = panel.widget(wid)
                self._send_parts(key, w.midi, False, f"Override {w.label}")

    def _busk_light(self, panel: Any, w: Widget, key: str, down: bool, level: float | None) -> str:
        e = self.engine
        present = frozenset(f for f in w.fixtures if f in e.rig.present)
        held = any(o.key == key for o in e.held())
        if w.type in ("colour", "flash", "solo"):
            momentary = w.type == "solo" or w.mode == "flash"
            if momentary and not down:
                e.release(key, 0.0 if w.type == "flash" or w.mode == "flash" else panel.release_fade_s)
                return f"{w.label} off"
            if not down:
                return "release"
            if held and not momentary:
                e.release(key, panel.release_fade_s)
                return f"{w.label} off"
            if w.type == "solo":
                keep = frozenset(e.rig.exempt) - present  # the kick light keeps its own rules (rule 3)
                e.hold(Override(key, "solo", present, keep=keep))
            else:
                e.hold(Override(key, "colour", present, colour=w.colour))
            return f"{w.label} on"
        if w.type == "flashfx":  # v12.1: a Flash FX by hand (Hit plays through; Hold while held), in the show's colour
            assert w.action is not None
            return self.flash_fx(w.action, down, "show")
        if w.type == "effect":
            if not down:
                return "release"
            if held:
                e.release(key, panel.release_fade_s)
                return f"{w.label} off"
            assert w.scene is not None
            sc = self.files.scenes[w.scene]
            e.hold(Override(key, "effect", source=ScenePlayer(sc, e.rig, e.clock(), self.ctl.tempo.eff)))
            return f"{w.label} on"
        if w.type == "go":
            if not down:
                return "release"
            if w.scene:
                self.ctl.select_scene(w.scene)
            elif w.show:
                self.ctl.select_show(w.show, w.set)
            return self.ctl.describe()
        if w.type == "fader":
            if level is None:
                return "fader: needs a value"
            t = w.target or ""
            if t == "grand":
                e.set_grand(level)
            elif t == "flash_level":
                e.set_flash_level(level)
            elif t == "speed":
                self.ctl.set_speed(4 ** (2 * level - 1))
            elif t in ("step_speed", "step_fade"):
                try:
                    self.ctl.step_scene("speed" if t == "step_speed" else "fade",
                                        4 ** (2 * level - 1) if t == "step_speed" else 2 * level)
                except ConfigError:
                    return f"{w.label}: no step scene playing"
            elif t.startswith("sub:"):
                e.set_sub(t[4:], level)
            return f"{w.label} {round(level * 100)}%"
        # haze
        if w.action == "boost":
            ok = e.haze_boost(down)
            return f"{w.label} {'on' if down and ok else 'off'}"
        if not down:
            return "release"
        {"off": e.haze_stop, "manual": e.haze_toggle_manual, "pulse": lambda: e.haze_mode("pulse")}[str(w.action)]()
        return f"haze {w.action}"

    def validate_scene(self, data: Any) -> dict[str, Any]:
        """Check scene data the way saving would, without saving (scene builder). Says which
        layer is at fault so the builder can mark it."""
        try:
            if not isinstance(data, dict):
                raise ValueError("a scene is a mapping with layers")
            data = upgrade(data, "scene", "scene")
            sc = parse_scene_strict(data, self.files.patch, self.files.palettes, data.get("name") or "scene")
            if sc.uses_intensity and self.engine.rig.profile.master_gate:
                raise ValueError(f"{sc.name} {INTENSITY_RULE1}")
        except (ConfigError, ValueError, TypeError, KeyError, AttributeError) as e:
            m = re.search(r"layer (\d+)", str(e))
            st = re.search(r"step (\d+)(?: ([^:]+))?:", str(e))
            return {"ok": False, "error": str(e), "layer": int(m.group(1)) if m and not st else None,
                    "step": int(st.group(1)) - 1 if st else None, "target": st.group(2) if st else None}
        return {"ok": True, "length_s": sc.length, "layers": len(sc.layers), "problems": self._limit_problems(sc)}

    def zones_view(self) -> dict[str, Any]:
        """v7: exclusion zones per head of the running rig (in %), and which heads are held at one now."""
        rig = self.engine.rig
        return {"rig": self.names[0], "speed": round(rig.zone_speed * 100),
                "zones": {fid: [z.to_dict() for z in zs] for fid, zs in rig.head_zones.items()},
                "held": self.zones_held()}

    def zones_held(self) -> dict[str, str]:
        return {fid: f.holding for fid, f in self.engine.rules.zones.items() if f.holding}

    def _limit_problems(self, sc: Any) -> list[dict[str, Any]]:
        """Positions outside the running rig's head limits (rule 8 holds them at the limit, but the
        editor says so against the step)."""
        rig = self.engine.rig
        out: list[dict[str, Any]] = []
        groups = [(None, sc.layers)] + ([(i, st.layers) for i, st in enumerate(sc.steps.steps)] if sc.steps else [])
        for step, layers in groups:
            for ly in layers:
                for fid, (pan, tilt) in (ly.params.get("position") or {}).items():
                    lim = rig.limit(fid)
                    if not (lim.pan[0] - 1e-6 <= pan <= lim.pan[1] + 1e-6 and lim.tilt[0] - 1e-6 <= tilt <= lim.tilt[1] + 1e-6):
                        out.append({"step": step, "fixture": fid,
                                    "message": f"{fid} pan {pan:.0%} tilt {tilt:.0%} is outside its head limits; "
                                               "it's held at the limit (rule 8)"})
                    z = rig.zone_at(fid, pan, tilt)  # v7: exclusion zones, flagged the same way
                    if z is not None:
                        then = "its colour is off there" if z.black else "it's held at the zone's edge"
                        out.append({"step": step, "fixture": fid, "zone": z.name,
                                    "message": f"{fid} pan {pan:.0%} tilt {tilt:.0%} is inside exclusion zone {z.name}; "
                                               f"{then} (rule 8)"})
        return out

    def step_render(self, data: Any, index: int) -> dict[str, Any]:
        """v26 C1: what step `index` (0-based, tracking included) looks like, for the step editor's stage view: the
        unsaved scene data rendered once through a fresh rule layer with MASTER on and full masters. Nothing is sent
        to the rig and the engine is untouched (Live mode is what sends a step)."""
        from .faders import Masters
        from .rules import ControlState, RuleLayer

        data = upgrade(data, "scene", "preview")
        sc = parse_scene(data, self.files.patch, self.files.palettes, data.get("name", "preview"))
        if sc.steps is None:
            raise ValueError("not a step scene")
        if not 0 <= index < len(sc.steps.steps):
            raise ValueError(f"no step {index + 1}; the scene has {len(sc.steps.steps)}")
        rig = self.engine.rig
        now = self.engine.clock()
        player = ScenePlayer(sc, rig, now, first_step=index, only_step=index)
        look = player(now + 30.0)  # past the step's fade: the step as it holds
        frames = RuleLayer(rig).render(look, ControlState(True, False, {}, 0.0, now + 30.0), Masters(1.0, {}, 1.0, 0.0))
        return {"step": index, "fixtures": self._fixture_items(frames)}

    def step_view(self, data: Any, index: int) -> dict[str, Any]:
        from .steps import track_view

        if isinstance(data, str):
            data = self.store.read("scene", data)
        return track_view(upgrade(data, "scene", "scene"), index, self.files.patch)

    def edit_step(self, op: str, scene: str, b: dict[str, Any]) -> dict[str, Any]:
        """Step tools (Claude, the editor): add, update, move, delete one step of a saved step scene."""
        s = self.store
        raw = b.get("step_ref")
        if op != "add" and not isinstance(raw, (int, str)):
            raise ValueError("which step: its number (1 = first) or name")
        ref: int | str = raw if isinstance(raw, (int, str)) else 0
        if op == "add":
            bid = s.add_step(scene, b.get("step") or {}, b.get("at"))
        elif op == "update":
            bid = s.update_step(scene, ref, b.get("set"), b.get("timing"), bool(b.get("replace")))
        elif op == "move":
            bid = s.move_step(scene, ref, int(b.get("to", 1)))
        elif op == "delete":
            bid = s.delete_step(scene, ref)
        else:
            raise ValueError("op is add, update, move or delete")
        notes = self.reload()
        return {"backup": bid, "notes": notes}

    def _busk_state(self) -> dict[str, Any]:
        held = self.engine.held()
        lights: dict[str, list[str]] = {}
        for o in held:
            for fid in (o.fixtures if o.kind != "effect" else []):
                lights.setdefault(fid, []).append(o.key)
        with self._busk_lock:
            latched = sorted(self._midi_latched)
        return {"held": [o.key for o in held] + latched, "lights": lights}

    def effects_catalogue(self) -> dict[str, Any]:
        """What the scene builder needs: every effect's settings, and the palette to pick from."""
        pal = self.files.palettes

        def hexed(c: dict[str, float]) -> str:
            r = min(1.0, c.get("red", 0) + c.get("white", 0) + c.get("amber", 0))
            g = min(1.0, c.get("green", 0) + c.get("white", 0) + 0.6 * c.get("amber", 0))
            b = min(1.0, c.get("blue", 0) + c.get("white", 0) + c.get("uv", 0))
            return "#" + "".join(f"{round(v * 255):02x}" for v in (r, g, b))

        return {
            "effects": effects.schemas(),
            "blends": list(effects.BLENDS),
            "colours": {k: hexed(c) for k, c in pal.colours.items()},
            "palettes": {k: {"name": v["name"], "tags": v["tags"], "moods": v.get("moods", []), "colours": v["colours"],
                             "builtin": bool(v.get("builtin")),
                             "hex": [hexed(c) for c in v["resolved"]]} for k, v in pal.sets.items()},
            "positions": sorted(pal.positions),
            "gobos": sorted(pal.gobos),
            "intensity": not self.engine.rig.profile.master_gate,  # scenes may set intensity
        }

    # ------------------------------------------------------------------ snapshot for the UI

    def clear_calibration(self, heads: Any = "all", keep_position: bool = True, dry_run: bool = False) -> dict[str, Any]:
        """v22: drop heads' poses (back to head angles); see clearcal.py."""
        from .clearcal import clear_heads

        return clear_heads(self, heads, keep_position=keep_position, dry_run=dry_run)

    def head_output(self, fid: str) -> dict[str, Any]:
        """v22 pad readout: where a moving head really points, from the last output frame (after the rule layer):
        out 0-1, dmx coarse / fine, degrees from centre (the type's ranges), limited (rule 8 held it back)."""
        fx = self.engine.rig.patch.fixtures.get(fid)
        if fx is None or not fx.type.has("pan"):
            raise ValueError(f"{fid!r} isn't a moving head in this rig")
        frame = self.engine.frames.get(fx.universe) or bytes(512)
        out: dict[str, Any] = {"fixture": fid, "out": {}, "dmx": {}, "deg": {},
                               "fine": fx.type.has("pan_fine") and fx.type.has("tilt_fine"),
                               "limited": fid in self.engine.rules.clamped,
                               "held": fid in self.engine.position_override}
        chans = {ch.role: ch for ch in fx.type.channels}
        for name, rng in (("pan", fx.type.pan_range), ("tilt", fx.type.tilt_range)):
            c = frame[fx.slot(chans[name])]
            f = frame[fx.slot(chans[name + "_fine"])] if name + "_fine" in chans else None
            v = ((c << 8) | f) / 65535 if f is not None else c / 255
            inv = fx.type.invert(name)
            out.setdefault("invert", {})[name] = inv
            if inv:  # the bytes are inverted on the wire; out / degrees are the head's own direction
                v = 1.0 - v
            out["out"][name] = v
            out["dmx"][name] = [c, f] if f is not None else [c]
            out["deg"][name] = round((v - 0.5) * abs(rng), 1)
        return out

    def fixture_view(self) -> list[dict[str, Any]]:
        drum = self.engine.rig.drum_lights if self.engine.drum else frozenset()  # v11: badged blue on the stage
        return self._fixture_items(self.engine.frames, drum, live=True)

    def _fixture_items(self, frames: dict[int, Any], drum: Any = frozenset(), live: bool = False) -> list[dict[str, Any]]:
        """What each light looks like on screen from DMX frames (v26: also a step editor render, live=False: no
        head readout / override, which belong to the rig's real output)."""
        out = []
        for fx in self.engine.rig.fixtures:
            frame = frames.get(fx.universe)
            if frame is None:
                continue
            vals = {ch: frame[fx.slot(ch)] for ch in fx.type.channels}
            item: dict[str, Any] = {"id": fx.id, "kind": fx.kind.value, "type": fx.type.name,
                                    "colour_only": fx.type.colour_only}
            if fx.kind == Kind.HAZE:
                item["haze"] = next(iter(vals.values())) / 255
            elif fx.type.pixels:
                cells = [display_colour(fx.type, vals, i) for i in range(fx.type.pixels)]
                item["pixels"] = [c for c, _ in cells]
                item["light_px"] = [round(lt, 4) for _, lt in cells]
            else:
                item["colour"], lt = display_colour(fx.type, vals, None)
                item["light"] = round(lt, 4)
            if fx.type.has("pan"):
                def axis(name: str) -> float:
                    c = next(v for ch, v in vals.items() if ch.role == name)
                    f = next((v for ch, v in vals.items() if ch.role == name + "_fine"), None)
                    return ((c << 8) | f) / 65535 if f is not None else c / 255
                item["pan"], item["tilt"] = axis("pan"), axis("tilt")
                if not live:
                    out.append(item)
                    continue
                item["override"] = fx.id in self.engine.position_override
                if not fx.type.colour_only:  # v22 pad readout
                    ro = self.head_output(fx.id)
                    item.update(dmx=ro["dmx"], deg=ro["deg"], limited=ro["limited"], fine=ro["fine"], out=ro["out"],
                                invert=ro["invert"])
            if fx.id in drum:
                item["drum"] = True
            out.append(item)
        return out

    @staticmethod
    def _node_of(port: str) -> str:
        return port[len("0.05 MIDI "):] if port.lower().startswith("0.05 midi ") else port

    def _midi_loop(self, first: str, echo: str) -> None:
        log.warning("MIDI loop: %s messages come back in on %s (gear there has MIDI THRU on?)", first, echo)

    def midi_loops(self) -> list[dict[str, Any]]:
        """#72: thru loops seen this session: {from, to (node ports), count, first, last, message}."""
        out = []
        for r in self.midi_relay.view():
            a, b = self._node_of(r["from"]), self._node_of(r["to"])
            out.append({**r, "message": f"MIDI loop: {a} notes come back in on {b} — gear on {b} has MIDI THRU on?"})
        return out

    def alert_devices(self) -> list[dict[str, Any]]:
        """The status bar's devices plus every 0.05 node and receiver that's offline or weak, and (#72) MIDI loops."""
        out = self.devices()
        for lp in self.midi_loops():  # one alert per loop for the session (dismiss holds: it never clears)
            out.append({"kind": "midi_loop", "name": f"{self._node_of(lp['from'])} → {self._node_of(lp['to'])}",
                        "state": "warn", "detail": lp["message"]})
        out += self.haze_alerts()
        out += self.usb_alerts()  # G3
        for n in self.nodes():
            if n.get("mac") and n["state"] in ("offline", "weak"):
                out.append({"kind": "node", "name": n["name"] or n["mac"], "state": "bad" if n["state"] == "offline" else "warn",
                            "detail": f"{n['name'] or n['mac']} {n['state']}",
                            "unnamed": not n["name"]})  # G11: asked once to name or ignore it
        return out

    def haze_alerts(self) -> list[dict[str, Any]]:
        """G4: the haze machine on for more than half of the last 10 min (the 18/12 gig: on ~99 % for 2 h 20 min), and
        Auto settings with a pulse on for half the interval or more that nobody confirmed."""
        from .haze import DUTY_ALERT, DUTY_WINDOW_S

        out: list[dict[str, Any]] = []
        e = self.engine
        with e.lock:
            now = e.clock()
            duty = e.haze.duty(now)
            longs = [] if e.haze.cfg.long_pulse_ok else e.haze.cfg.long_pulses()
        if duty > DUTY_ALERT:
            out.append({"kind": "haze", "name": "Haze machine", "state": "warn",
                        "detail": f"Haze machine on {duty * 100:.0f} % of the last {DUTY_WINDOW_S / 60:.0f} min: check the "
                                  "Haze tab (Auto on-time and interval, Less / More)"})
        if longs:
            out.append({"kind": "haze", "name": "Haze settings", "state": "warn",
                        "detail": f"Haze Auto pulse on for half the time or more ({'; '.join(longs)}): check the Haze tab"})
        return out

    def alerts_view(self) -> dict[str, Any]:
        self.alert_center.update(self.alert_devices(), gig_lock=self.gig_lock)  # G11: gig lock beeps critical only
        return self.alert_center.snapshot()

    def snapshot(self) -> dict[str, Any]:
        e, now = self.engine, self.engine.clock()
        hz = e.haze_status()
        n = self.ctl.now()
        gear_learn = self._gear_learn  # read once: the MIDI thread can clear it
        return {
            "time": time.time(),
            "files_rev": self.files_rev,
            "master": e.master,
            "drum": e.drum,  # v11 DRUM mode
            "standby": {**self.standby_status(), "slots": [s["name"] for s in self.standby_cfg().slots],  # v27
                        "default": self.standby_cfg().default, "fade_in": self.standby_cfg().fade_in,
                        "fade_out": self.standby_cfg().fade_out},
            "profile": e.rig.profile.summary(),
            "tempo": self.ctl.tempo.status(e.clock()),
            "override": self._busk_state(),
            "fault": {"message": e.fault, "count": e.faults} if e.fault else None,
            "show_problem": self.show_problem,
            "project": self.project_info(),
            "blackout": e.blackout,
            "gig_lock": self.gig_lock,
            "grand": e.masters.grand.target,
            "flash_level": e.masters.flash.target,
            "subs": {k.value: f.target for k, f in e.masters.subs.items() if k != Kind.HAZE},
            "haze": {"enabled": hz.enabled, "mode": hz.mode.value, "on": hz.output_on, "level": hz.level,
                     "boosting": hz.boosting, "resting": hz.resting, "auto_off_s": hz.auto_off_in_s,
                     "next_pulse_s": hz.next_pulse_in_s, "boost_cooldown_s": hz.boost_cooldown_s,
                     "testing": hz.testing, "preset": hz.preset, "settings": e.haze.cfg.to_dict(),
                     "rig": self.names[0],
                     # v12.1: the HAZE button's countdowns and the Haze tab's status
                     "pulse_left_s": hz.pulse_left_s, "rest_left_s": hz.rest_left_s, "boost_left_s": hz.boost_left_s,
                     "warm_left_s": hz.warm_left_s, "modified": hz.modified, "paused": hz.paused,
                     "on_time_s": hz.on_time_s, "today_s": self._haze_today(hz.on_time_s),
                     "since_output_s": hz.since_output_s, "duty_10min_pct": hz.duty_10min_pct,  # G4
                     "presets": [preset_out(p) for p in e.haze.presets], "saved": e.rig.haze.to_dict(),
                     "machines": [f.id for f in e.rig.patch.fixtures.values() if f.type.kind == Kind.HAZE],
                     "fan_pct": round(hz.fan_level * 100, 1), **self.haze_machine_info(),  # G1
                     "history": e.haze.history(e.clock())},  # G12: the Haze page timeline
            "now": n.__dict__,
            "describe": self.ctl.describe(),
            "preview_s": e.previewing,
            "test": e.test_status(),
            "setup": {"find": e.find, "channels": [{"universe": u, "channel": c, "value": v}
                                                   for (u, c), v in e.channel_test.items()]},
            "zones_held": self.zones_held(),  # v7: heads held at an exclusion zone's edge
            "fade_test": self.fade_test.status() if self.fade_test.started is not None else None,  # v10
            "fixtures": self.fixture_view(),
            "nodes": self.nodes(),
            "usb_events": list(self.usb_events), "node_resets": list(self.node_resets.values()),  # G3
            "usb_power": self.usb_power,
            "node_midi_out": self.engine.rig.node_midi_out,  # v19: laptop MIDI out to the nodes
            "nodes_forgotten": self._forgotten_list(),
            "node_setup": self.node_setup,
            "alerts": self._recent_alerts(),
            "alert_center": self.alerts_view(),
            "update": self.updater.view(),
            "instance": self.instance_view(),  # G5: second launch notice / switch prompt
            "held_heads": self.engine.held_view(),  # H: heads held by Test / aim, and when they let go
            "autopilot": {**self.autopilot.status(e.clock()), **self.standby_status(),  # v27: standby fields too
                          "darkness": self.darkness.status(e.clock()),
                          "crossfade": self.crossfade_status(now), "head_trim": self.trim_status(),
                          "move_master": self.master_status()},
            "ride": {"pick": self.ride_pick.to_dict(), "palette_lock": self.autopilot.locked("palette")},
            "priority": self.priority(),
            "learning": self.router.learning,
            "midi_listening": self.listening(), "midi_counts_since": self.seen.tonight_since,  # v16 MIDI page
            "midi_out_learning": None if gear_learn is None else f"{gear_learn.gear}.{gear_learn.message}",
            "midi_out_learned": self.midi_out_learned,  # v21
            "rig": e.rig.name,
            "midi_inputs": self.midi_inputs.status() if self.midi_inputs is not None else [],
            "devices": self.devices(),
            "build": self._build(),  # v12.1: the MCP server compares its tools with this
            "view3d": self.view3d_state(),  # v13: 3D windows open, the shared selection, open requests
        }

    @staticmethod
    @functools.cache
    def _build() -> dict[str, str]:
        """Worked out once when the engine starts (a Claude app started before an update has another one)."""
        from . import __version__
        from .claude_tools import tools_build

        return {"version": __version__, "tools": tools_build()}

    # ------------------------------------------------------------------ v13: the 3D view's data (place3d.py)

    def view3d_static(self, rig_name: str | None = None) -> dict[str, Any]:
        """Everything the 3D window draws that doesn't change frame to frame: stage, room, every light's place
        (with confirmed / seeded / calibrated / approximate flags), props, fixture figures and channel maps, calibration
        marks, stage points, room zones, saved cameras. Refetched by the window when the show files change."""
        from .place3d import aim_check, counts, placements, room_view, stage_size, type_figures
        from .showpoints import view as points_show_view
        from .stagecal import pose_warnings, room_zone_dict

        rig = self.engine.rig if rig_name in (None, "", self.names[0]) else load_rig_named(self, rig_name)
        pl = placements(rig)
        types: dict[str, Any] = {}
        for fx in rig.fixtures:
            t = fx.type
            if t.key in types:
                continue
            types[t.key] = {"name": t.name, "kind": t.kind.value, "pixels": t.pixels, "colour_only": t.colour_only,
                            "pan_range": t.pan_range, "tilt_range": t.tilt_range, "has_dimmer": t.has_dimmer,
                            "light_curve": t.light_curve, "verified": t.verified,
                            "channels": [{"o": c.offset, "role": c.role, "px": c.pixel, "inv": c.invert, "d": c.default}
                                         for c in t.channels],
                            **type_figures(t)}
        cal = rig.calibration
        lay = rig.layout_centre()
        from .layout import full_layout

        full = full_layout(rig)
        stage = stage_size(rig)  # v26 B1: one source with the stage plan
        return {"rig": rig.name, "files_rev": self.files_rev, "stage": {**stage, "set": rig.stage_dims is not None},
                "room": room_view(rig, stage),
                "fixtures": [{"id": f.id, "type": f.type.key, "kind": f.kind.value, "universe": f.universe,
                              "address": f.address, "place": pl[f.id],
                              "reverse": bool(getattr(full.get(f.id), "reverse", False))} for f in rig.fixtures],
                "types": types, "props": list(rig.props), "counts": counts(pl),
                "pose_warnings": pose_warnings(rig),  # #101 / #103: shared poses, 3D place vs calibration mount
                "aim_mismatch": [c for c in aim_check(rig) if not c["ok"]],  # G10: DMX sent vs the 3D beam > 1°
                "marks": {k: list(v) for k, v in (cal.marks.items() if cal is not None and getattr(cal, "marks", None) else [])},
                "points": {n: list(p.at) for n, p in rig.points.items() if p.at is not None},
                "room_zones": [{**room_zone_dict(b), "type": b.type} for b in rig.room_zones],
                # v26 B3: show-wide points, aims, zones, safe park, report; G10 (#100): restore shared places offer
                "points_show": {**points_show_view(rig), "restore_places": self.store.point_places_backup()},
                "centre": {"x": lay[0], "y": lay[1]}, "exempt": sorted(rig.exempt),
                "head_limits": {k: {"pan": list(v.pan), "tilt": list(v.tilt)} for k, v in rig.head_limits.items()},
                "profile": rig.profile.summary(), "simulator": self.simulated_output()}

    def simulated_output(self) -> bool:
        """v13: no real DMX output (only the log / null drivers): the 3D window says "Simulator - no DMX output"."""
        return all(str(getattr(d, "name", "")).split(":")[0] in ("log", "null", "") for d in self.engine.drivers)

    def view3d_live(self) -> dict[str, Any]:
        """v13: the bits of state the 3D window shows beside the frames (cheap reads, no snapshot)."""
        e = self.engine
        h = e.haze
        with e.lock:
            haze_level, haze_mode = round(getattr(h, "_out", 0.0), 3), h.mode.value
        pick = self.ride_pick
        sb = e.standby
        return {"master": e.master, "drum": e.drum, "blackout": e.blackout, "grand": round(e.masters.grand.target, 3),
                "standby": sb.name if sb is not None else None,  # v27: the 3D window's STANDBY badge
                "haze": {"level": haze_level, "mode": haze_mode}, "describe": self.ctl.describe(),
                "look": {"colour": pick.colour, "move": pick.move, "palette": pick.palette} if self.ctl.mode == "ride" else None,
                "files_rev": self.files_rev, "selected": list(getattr(self, "view3d_selected", [])),
                "by": getattr(self, "view3d_select_by", ""), "select_seq": getattr(self, "view3d_select_seq", 0),
                "running": self.ctl.mode != "look",
                "focus": getattr(self, "view3d_focus", None), "gig_lock": bool(self.gig_lock),
                "follow": getattr(getattr(self.files.palettes, "stage", None), "follow", None),
                "held_heads": e.held_view()}  # H: the 3D window's Held badges

    def view3d_select(self, ids: list[str], by: str = "", focus: bool = False) -> dict[str, Any]:
        """v13: the lights selected in a 3D window or on the Layout page; the other side follows (through the state
        feed and the 3D frame feed - one route for browser and desktop windows alike). focus = "show this light"."""
        known = set(self.engine.rig.patch.fixtures)
        self.view3d_selected = [i for i in ids if i in known]
        self.view3d_focus = self.view3d_selected[0] if focus and self.view3d_selected else None
        self.view3d_select_by = by
        self.view3d_select_seq = getattr(self, "view3d_select_seq", 0) + 1
        self.engine._wake.set()
        return {"selected": self.view3d_selected, "seq": self.view3d_select_seq}

    def view3d_state(self) -> dict[str, Any]:
        hub = getattr(self, "frames3d", None)
        return {"open": hub.clients if hub is not None else 0, "selected": list(getattr(self, "view3d_selected", [])),
                "focus": getattr(self, "view3d_focus", None), "requests": getattr(self, "view3d_requests", 0),
                "by": getattr(self, "view3d_select_by", ""), "select_seq": getattr(self, "view3d_select_seq", 0)}

    def snapshot_3d(self, camera: str = "", width: int = 1280, height: int = 720, timeout: float = 10.0) -> bytes:
        """v13 F: a PNG of the current look, drawn by an open 3D window (the server asks it over its frame feed and
        waits for the picture). No window open -> an error saying to open one (open_3d first); no hidden renderer."""
        import base64
        import threading as _th

        hub = self.frames3d
        if not hub.clients:
            raise ValueError("no 3D window is open: open it (the 3D button, Ctrl+3, or open_3d) and ask again")
        w, h = max(160, min(3840, int(width))), max(120, min(2160, int(height)))
        ev = _th.Event()
        box: dict[str, Any] = {}
        waiting = self.__dict__.setdefault("_snapshots", {})
        sid = hub.command({"cmd": "snapshot", "camera": camera or "", "width": w, "height": h})
        waiting[sid] = (ev, box)
        try:
            if not ev.wait(timeout):
                raise ValueError("the 3D window didn't send a picture in time (is it minimised or hidden?)")
        finally:
            waiting.pop(sid, None)
        return base64.b64decode(box["png"])

    def snapshot_3d_result(self, sid: int, png: str) -> bool:
        got = self.__dict__.get("_snapshots", {}).get(int(sid))
        if got is None:
            return False
        got[1]["png"] = png.split(",", 1)[-1]
        got[0].set()
        return True

    def open_3d(self, view: str = "1", camera: str = "") -> str:
        """v13 (MIDI open_3d, Claude open_3d): the desktop app opens / focuses the 3D window itself; a browser
        session can't be opened from here (pop-ups need a click), so the open pages are asked through the state feed."""
        hook = getattr(self, "open_3d_hook", None)
        if hook is not None:
            hook(str(view))
            if camera:
                self.frames3d.command({"cmd": "camera", "camera": camera, "view": str(view)})
            return "3D window opened"
        self.view3d_requests = getattr(self, "view3d_requests", 0) + 1
        return "not the desktop app: open it from the 3D button (Ctrl+3)"

    def kick_logo_path(self) -> Path | None:
        """v13 open item 5: the kick drum's logo - room kick_logo, else kick_logo.png / .jpg / .svg in the show folder."""
        root = Path(self.files.root)
        name = (self.engine.rig.room or {}).get("kick_logo")
        for n in ([name] if name else ["kick_logo.png", "kick_logo.jpg", "kick_logo.svg"]):
            f = root / n
            if f.is_file() and f.resolve().is_relative_to(root.resolve()):
                return f
        return None

    def set_place3d(self, positions: dict[str, Any], confirm: bool = False, rig_name: str | None = None) -> dict[str, Any]:
        """Merge `positions` {fixture: {at, pose, face, tilt, flip}} into the rig's place3d (backed up; refused under
        gig lock). confirm=True marks every light confirmed (the seeded ones are written as seeded, confirmed).
        v14: `flip` (pixel lights) turns the bar over in the 3D picture only."""
        from .place3d import parse_place3d, placements

        if not isinstance(positions, dict):
            raise ValueError("positions: {fixture: {at: [x, y, z], pose, face, tilt}}")
        name = rig_name or self.names[0]
        # v14: `facing` = face; `mount` goes to the rig's mount: (the beam match's); a calibrated / matched head's
        # `at` moves its pose (badged approximate - `source: edited` - until it's matched again)
        live_rig = self.engine.rig if name == self.names[0] else load_rig_named(self, name)
        mounts: dict[str, str] = {}
        moved: dict[str, Any] = {}
        fixed: dict[str, Any] = {}
        cleared: list[str] = []  # v26 B2: a new facing on a matched / calibrated head clears its pose (made for the old one)
        now_pl = placements(live_rig)
        for fid, v in positions.items():
            if isinstance(v, dict):
                v = dict(v)
                if "facing" in v:
                    v["face"] = v.pop("facing")
                if "mount" in v:
                    mounts[str(fid)] = str(v.pop("mount") or "")
                was = float(now_pl.get(str(fid), {}).get("face") or 0.0)
                if (live_rig.pose(str(fid)) is not None and isinstance(v.get("face"), (int, float))
                        and not isinstance(v.get("face"), bool) and abs((float(v["face"]) - was + 180) % 360 - 180) > 0.01):
                    cleared.append(str(fid))
                if v.get("at") is not None and live_rig.pose(str(fid)) is not None and str(fid) not in cleared:
                    moved[str(fid)] = v["at"]  # G10: the 3D place moves and the head aims from it
            fixed[str(fid)] = v
        positions = fixed
        with self.store.edit():
            data = self.store.read("rig", name)
            cur = dict(data.get("place3d") or {})
            if cleared:
                cal = dict(data.get("calibration") or {})
                heads = {k: x for k, x in (cal.get("heads") or {}).items() if k not in cleared}
                if heads:
                    cal["heads"] = heads
                else:
                    cal.pop("heads", None)
                data["calibration"] = cal
                for fid in cleared:  # the 3D place takes over from the old pose's position
                    if str(fid) not in (data.get("place3d") or {}) and "at" not in positions[fid]:
                        positions[fid] = {**positions[fid], "at": list(now_pl[fid]["at"])}
            if moved:
                cal = dict(data.get("calibration") or {})
                heads = dict(cal.get("heads") or {})
                from .place3d import beam_origin, head_size

                for fid, at in moved.items():
                    if fid in heads:
                        if not isinstance(at, (list, tuple)) or len(at) != 3:
                            raise ValueError(f"{fid} at: [x, y, z] in metres")
                        rot = heads[fid].get("rot") or [0.0, 0.0, 0.0]
                        heads[fid] = {**heads[fid], "pos": list(beam_origin(at, rot, head_size(live_rig, fid))),
                                      "source": "edited"}
                cal["heads"] = heads
                data["calibration"] = cal
            for fid, v in positions.items():
                if v is None:
                    cur.pop(str(fid), None)
                    continue
                if not v and str(fid) not in cur:
                    continue  # only a mount / a calibrated head's position
                if str(fid) not in cur and "at" not in v:  # v14: e.g. only a facing: start from the seeded place
                    seed = placements(live_rig).get(str(fid))
                    if seed is None:
                        raise ValueError(f"place3d: unknown fixture {fid!r}")
                    cur[str(fid)] = {"at": list(seed["at"]), "pose": seed["pose"], "confirmed": bool(seed.get("confirmed"))}
                old = dict(cur.get(str(fid)) or {})
                old.update({k: x for k, x in dict(v).items() if k in ("at", "pose", "face", "tilt", "confirmed", "flip")})
                old.setdefault("confirmed", bool(confirm))
                if old.get("flip") is False:  # v14: written only when on
                    del old["flip"]
                cur[str(fid)] = old
            if confirm:
                rig = self.engine.rig if name == self.names[0] else load_rig_named(self, name)
                for fid, p in placements(rig).items():
                    if p.get("calibrated") or p.get("haze"):
                        continue
                    e = dict(cur.get(fid) or {"at": p["at"], "pose": p["pose"], "face": p["face"], "tilt": p["tilt"]})
                    e["confirmed"] = True
                    cur[fid] = e
            parse_place3d(cur, set(self.files.patch.fixtures))  # checked before it's written
            rnd = lambda x: [round(float(a), 4) for a in x] if isinstance(x, list) else x  # noqa: E731
            data["place3d"] = {k: {kk: rnd(x) for kk, x in v.items()} for k, v in cur.items()}
            note = f"3D places on rig {name}" + (f" ({', '.join(cleared)}: facing changed, match cleared)" if cleared else "")
            bid = self.store.put("rig", name, data, note)
        self.reload()
        for fid in cleared:  # v26 B2: a beam match / Axis set session on that head was for the old facing
            if getattr(self.calibration.beam, "head", None) == fid:
                self.calibration.beam.head, self.calibration.beam.marks, self.calibration.beam.result = None, {}, None
            self.calibration.axis.drop(fid)
        for fid, m in mounts.items():  # v14: through the calibration session (clears a pose made for another mount)
            if name != self.names[0]:
                raise ValueError("mount: only on the running rig")
            self.calibration.set_mount({"fixture": fid, "mount": m})
        return {"backup": bid, "count": len(cur), "cleared": cleared}

    def save_prop(self, prop: dict[str, Any], rig_name: str | None = None) -> dict[str, Any]:
        from .place3d import parse_props

        name = rig_name or self.names[0]
        with self.store.edit():
            data = self.store.read("rig", name)
            props = [p for p in (data.get("props") or []) if p.get("name") != prop.get("name")] + [dict(prop)]
            parse_props(props)
            data["props"] = props
            bid = self.store.put("rig", name, data, f"3D prop {prop.get('name')} on rig {name}")
        self.reload()
        return {"backup": bid}

    def delete_prop(self, prop_name: str, rig_name: str | None = None) -> dict[str, Any]:
        name = rig_name or self.names[0]
        with self.store.edit():
            data = self.store.read("rig", name)
            props = data.get("props") or []
            if not any(p.get("name") == prop_name for p in props):
                raise ValueError(f"no prop {prop_name!r}")
            data["props"] = [p for p in props if p.get("name") != prop_name]
            bid = self.store.put("rig", name, data, f"delete 3D prop {prop_name} on rig {name}")
        self.reload()
        return {"backup": bid}

    def set_room(self, changes: dict[str, Any], rig_name: str | None = None) -> dict[str, Any]:
        """The 3D Stage tab / Layout page / MCP set_room. v26 B1: `stage_width` / `stage_depth` write the rig's
        `stage_size:` (the stage plan's size, one source; the other value is kept as it is); `width` is the room's own
        width; `ceiling`, `walls`, `kick_logo` as before. Lights never move. Backed up; refused under gig lock."""
        from .place3d import parse_room, stage_size
        from .rig import parse_stage_size

        if not isinstance(changes, dict):
            raise ValueError("changes: {stage_width, stage_depth, width, ceiling, walls}")
        name = rig_name or self.names[0]
        changes = dict(changes)
        sw, sd = changes.pop("stage_width", None), changes.pop("stage_depth", None)
        rig = self.engine.rig if name == self.names[0] else load_rig_named(self, name)
        with self.store.edit():
            data = self.store.read("rig", name)
            if sw is not None or sd is not None:
                now = stage_size(rig)
                try:
                    size = {"width": float(now["width"] if sw is None else sw),
                            "depth": float(now["depth"] if sd is None else sd)}
                except (TypeError, ValueError) as e:
                    raise ValueError("stage width / depth: a number of metres") from e
                parse_stage_size(size)
                data["stage_size"] = {k: round(v, 3) for k, v in size.items()}
            room = {**(data.get("room") or {}), **{k: v for k, v in changes.items() if v is not None}}
            for k in [k for k, v in changes.items() if v is None]:  # null clears (room width back to the default)
                room.pop(k, None)
            parse_room(room)
            if room:
                data["room"] = room
            else:
                data.pop("room", None)
            bid = self.store.put("rig", name, data, f"3D stage / room on rig {name}")
        self.reload()
        out_rig = self.engine.rig if name == self.names[0] else load_rig_named(self, name)
        return {"backup": bid, "room": room, "stage": stage_size(out_rig)}

    def _head_info(self) -> dict[str, dict[str, Any]]:
        """v26 C2: each moving head's mount and setup status for the Heads page: calibrated / matched / axis (set from
        the wizard, a beam match or an axis set), approximate (placed and mounted in 3D, or edited since) or not_set."""
        from .place3d import placements

        rig = self.engine.rig
        pl = placements(rig)
        out: dict[str, dict[str, Any]] = {}
        for fx in rig.fixtures:
            if not fx.type.has("pan") or fx.type.colour_only:
                continue
            p = pl.get(fx.id, {})
            if p.get("calibrated") and p.get("approximate"):  # #101: copied / stand / edited, or no measured error
                badge = "approximate"
            elif p.get("calibrated"):
                badge = {"match": "matched", "axis": "axis"}.get(str(p.get("source")), "calibrated")
            else:
                badge = "approximate" if p.get("approximate") else "not_set"
            out[fx.id] = {"mount": rig.head_mount(fx.id) or p.get("mount"), "badge": badge}
        return out

    def _stage_view(self) -> dict[str, Any] | None:
        from .stagepoints import view

        return view(self.engine.rig, getattr(self.files.palettes, "stage", None))

    def catalogue(self) -> dict[str, Any]:
        """Names for the UI's buttons and lists."""
        f = self.files
        return {
            "shows": {k: {"name": s.name, "sets": list(s.sets), "default_set": s.default_set,
                          "steps": {sk: [{"scene": st.scene, "name": f.scenes[st.scene].name, "repeats": st.repeats,
                                          "hold_s": st.hold_s, "hold_beats": st.hold_beats}
                                         for st in ss.steps] for sk, ss in s.sets.items()}}
                      for k, s in f.shows.items()},
            "scenes": {k: s.name for k, s in f.scenes.items()},
            # v10: the scene tiles' detail line
            "scene_info": {k: {"layers": len(s.layers), "step": s.steps is not None,
                               "effects": list(dict.fromkeys(ly.effect for ly in s.layers if ly.effect))[:3]}
                           for k, s in f.scenes.items()},
            "generated": sorted([f"show:{k}" for k, s in f.shows.items() if s.generated]
                                + [f"scene:{k}" for k, s in f.scenes.items() if s.generated]),
            "setlists": {k: {"name": s.name, "songs": [x.name for x in s.songs], "send_gear": s.send_gear,  # v21
                             "sends": any(x.send for x in s.songs)} for k, s in f.setlists.items()},
            "positions": sorted(f.palettes.positions),
            "fixtures": [{"id": fx.id, "kind": fx.kind.value, "type": fx.type.name, "colour_only": fx.type.colour_only,
                          "emitters": sorted(fx.type.emitters),
                          "roles": sorted({c.role for c in fx.type.channels}),
                          "moves": fx.type.has("pan") and not fx.type.colour_only, "pixels": fx.type.pixels,
                          "gobo": fx.type.has("gobo"), "wheel": fx.type.has("colour_wheel"),
                          "pan_range": fx.type.pan_range, "tilt_range": fx.type.tilt_range,
                          "type_key": fx.type.key, "universe": fx.universe, "address": fx.address,
                          "look": fx.type.look,  # v10: the type's layout look {size, cell}
                          "footprint": fx.type.footprint, "groups": list(fx.groups),
                          "channels": [c.role + (f" px{c.pixel + 1}" if c.pixel is not None else "") for c in fx.type.channels]}
                         for fx in self.engine.rig.fixtures],
            "layout": {fid: p.to_dict() | {"shape": p.shape, "cols": p.cols}
                       for fid, p in full_layout(self.engine.rig).items()},
            "centre": ({"x": self.engine.rig.centre[0], "y": self.engine.rig.centre[1]}
                       if self.engine.rig.centre is not None else None),  # v8: set on the Layout page, else null
            "centre_auto": dict(zip(("x", "y"), self.engine.rig.layout_centre())) if self.engine.rig.centre is None
            else None,
            "layout_problems": self.layout_problems(),
            "stage_size": {**stage_size(self.engine.rig), "set": self.engine.rig.stage_dims is not None},  # v26 B1
            "stage": self._stage_view(),  # v9: calibrated heads, stage points, room zones (null: no calibration)
            "stage_plan": stage_plan(self.engine.rig),  # v26.1: Layout's stage, points and zones, calibrated or not
            "mounts": {f.id: m for f in self.engine.rig.fixtures if (m := self.engine.rig.head_mount(f.id))},  # v9
            "head_info": self._head_info(),  # v26: Heads page card headers (mount · status), read-only
            "head_limits": {f.id: {"pan": list(self.engine.rig.limit(f.id).pan), "tilt": list(self.engine.rig.limit(f.id).tilt)}
                            for f in self.engine.rig.fixtures if f.type.has("pan") and not f.type.colour_only},
            "rig_name": self.names[0],
            "rigs": sorted(p.stem for p in (self.files.root / "rigs").glob("*.yaml")),
            "groups": self.engine.rig.patch.groups(),
            "pixel_groups": {k: {f: sorted(p + 1 for p in px) for f, px in v.items()}
                             for k, v in self.engine.rig.patch.pixel_groups.items()},
            "actions": sorted(ACTIONS),
            "panels": {k: {"name": p.name, "widgets": [{"id": w.id, "type": w.type, "label": w.label, "mode": w.mode,
                                                         "target": w.target, "action": w.action, "midi": len(w.midi)}
                                                        for w in p.widgets]}
                       for k, p in f.panels.items()},
        }


def _uses_preset(data: Any, key: str) -> int:
    """How many times show-file data names preset `key` (show steps, setlist songs)."""
    if isinstance(data, dict):
        n = 1 if data.get("preset") == key or (isinstance(data.get("presets"), list) and key in data["presets"]) else 0
        return n + sum(_uses_preset(v, key) for v in data.values())
    if isinstance(data, list):
        return sum(_uses_preset(x, key) for x in data)
    return 0



def device_label(dev_id: str) -> str:
    """A device id as words for a 'missing' notice: usb:0403:6001:A1B2 -> FTDI SN A1B2."""
    from .devices import VENDORS

    if dev_id.startswith("usb:"):
        parts = dev_id.split(":")
        try:
            vendor = VENDORS.get(int(parts[1], 16), f"USB {parts[1]}:{parts[2]}")
        except (IndexError, ValueError):
            return dev_id
        return f"{vendor} SN {parts[3]}" if len(parts) > 3 else vendor
    return dev_id.split(":", 1)[-1]

def _ago(seconds: float) -> str:
    s = int(seconds)
    return f"{s} s" if s < 90 else f"{s // 60} min"
