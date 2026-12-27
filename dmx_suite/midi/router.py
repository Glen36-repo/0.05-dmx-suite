"""MIDI router: incoming message -> mapping -> engine action. Also MIDI learn."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ..engine import FLASH_MIN_LEVEL, Engine
from .map import ACTIONS, AUTOPILOT_ACTIONS, CONTINUOUS, Mapping, MidiMap, canonical, validate
from .monitor import MidiMonitor, MonitorEntry, note_name
from .named import InputDef, Inputs, suggest

SHOW_ACTIONS = {"select_show", "select_set", "select_scene", "next_step", "next_song", "prev_song", "tap_tempo"}

log = logging.getLogger(__name__)


@dataclass
class Incoming:
    """A MIDI message, normalised. `pressed` is False for note-off / velocity 0 / CC < 64."""

    type: str  # note / program_change / control_change / osc / other
    channel: int  # 1-16 (0 for OSC)
    number: int
    value: int
    pressed: bool
    raw_type: str
    address: str = ""  # OSC
    level: float | None = None  # OSC fader value 0-1 (MIDI: value / 127)

    @classmethod
    def from_osc(cls, address: str, args: list[Any]) -> Incoming:
        from ..osc import level_of

        lv = level_of(args)
        pressed = True if lv is None else lv >= 0.5
        return cls("osc", 0, 0, round((1.0 if lv is None else lv) * 127), pressed, "osc", address, lv)

    @classmethod
    def from_mido(cls, msg: Any) -> Incoming:
        t = msg.type
        ch = getattr(msg, "channel", 0) + 1
        if t == "note_on":
            return cls("note", ch, msg.note, msg.velocity, msg.velocity > 0, t if msg.velocity else "note_off")
        if t == "note_off":
            return cls("note", ch, msg.note, msg.velocity, False, t)
        if t == "program_change":
            return cls("program_change", ch, msg.program, 0, True, t)
        if t == "control_change":
            return cls("control_change", ch, msg.control, msg.value, msg.value >= 64, t)
        if t in ("clock", "start", "continue", "stop"):
            return cls(t, 0, 0, 0, False, t)
        return cls("other", ch, 0, 0, False, t)


InputListener = Callable[[InputDef, Incoming, float], None]


class MidiRouter:
    def __init__(self, engine: Engine, midimap: MidiMap, monitor: MidiMonitor | None = None, shows: Any = None,
                 inputs: Inputs | None = None) -> None:
        self.engine = engine
        self.shows = shows  # ShowController
        self.map = midimap
        self.inputs = inputs if inputs is not None else Inputs()
        self.monitor = monitor or MidiMonitor()
        self.busk: Callable[[str, str, bool, float | None], str] | None = None  # App.busk
        self.flash_fx: Callable[[dict[str, Any], bool, bool], str] | None = None  # App.flash_fx_input
        self.open_3d: Callable[[], str] | None = None  # v13: App.open_3d
        self.send_midi: Callable[[Mapping, Incoming, InputDef | None], str] | None = None  # v18: App.input_send_midi
        self.seen: Any = None  # v12: the MIDI Seen list (midi/seen.py), set by the app
        self.ride: Callable[[str, dict[str, Any], float | None], str] | None = None  # App.ride_action (v3.4)
        self.echo: Any = None  # v10: busk_midi.EchoGuard - our own MIDI out sends, never routed when they loop back
        self.relay: Any = None  # #72: busk_midi.RelayGuard - one node's MIDI back in on another node (gear THRU)
        # (action, params, callback, port fragment the mapping is tied to)
        self._learn: tuple[str, dict[str, Any], Callable[[Mapping], None] | None, str | None] | None = None
        # learn an input's message: (input id, callback with the learned message)
        self._learn_input: tuple[str, Callable[[dict[str, Any]], None] | None] | None = None
        self.test_hit = False  # v11: a Drum page test hit is being routed (it never feeds the tempo)
        self.input_listeners: list[InputListener] = []  # every named input hit (auto show, step scenes, calibration)
        self.raw_listeners: list[Callable[[Incoming, str], None]] = []  # v21: every message as it arrives (gear Learn)
        self.new_inputs: list[str] = []  # inputs MIDI learn made in memory, written when the map is saved
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ learn

    def learn(self, action: str, params: dict[str, Any] | None = None,
              on_learned: Callable[[Mapping], None] | None = None) -> None:
        """Arm learn: the next note-on / PC / CC becomes the input for `action`.
        params may include port: "this" (tie the mapping to whichever port the message comes from)
        or a port-name fragment such as "H2MIDI"."""
        action = canonical(action)
        if action not in ACTIONS:
            raise ValueError(f"unknown action {action!r}")
        params = dict(params or {})
        port = params.pop("port", None)
        # validate params now with a dummy input so a bad learn fails before the pedal press
        dummy_type = "control_change" if action in ("grand_master", "sub_master", "flash_level", "speed") else "note"
        validate(Mapping(dummy_type, 1, 0, action, dict(params or {})))
        with self._lock:
            self._learn = (action, params, on_learned, port)

    def learn_input(self, name: str, on_learned: Callable[[dict[str, Any]], None] | None = None) -> None:
        """Arm input learn: the next note-on / PC / CC / OSC message becomes input `name`'s message.
        `on_learned` gets {type, channel, number, port, address} (the app writes it to inputs.yaml)."""
        with self._lock:
            self._learn = None
            self._learn_input = (name, on_learned)

    def cancel_learn(self) -> None:
        with self._lock:
            self._learn = None
            self._learn_input = None

    @property
    def learning(self) -> str | None:
        if self._learn_input:
            return f"input {self._learn_input[0]}"
        return self._learn[0] if self._learn else None

    # ------------------------------------------------------------------ handling

    def handle_mido(self, msg: Any, port: str = "") -> str:
        return self.handle(Incoming.from_mido(msg), port)

    def handle_osc(self, address: str, args: list[Any], source: str = "") -> str:
        return self.handle(Incoming.from_osc(address, args), f"OSC {source}".strip())

    def handle(self, m: Incoming, port: str = "") -> str:
        if m.type in ("clock", "start", "continue", "stop"):  # 24 a beat: not worth a monitor row each
            if m.type == "clock":
                self.monitor.clock()
            return self._clock(m)
        if (self.echo is not None and m.type in ("note", "program_change", "control_change")
                and self.echo.is_echo(port, m.type, m.channel, m.number, m.value, m.pressed)):
            result, names, ids = "ignored: our own MIDI out coming back (loop guard)", list[str](), list[str]()
        elif (self.relay is not None and m.type in ("note", "program_change", "control_change")
              and (first := self.relay.check(port, m.type, m.channel, m.number, m.value, m.pressed)) is not None):
            # #72: a node relayed it to gear with MIDI THRU, which sent it back in on this node's port
            node = port[len("0.05 MIDI "):] if port.lower().startswith("0.05 midi ") else port
            result, names, ids = f"ignored: relayed back by {node} (thru loop)", list[str](), list[str]()
            log.info("MIDI %s %s on %s (first on %s)", m.raw_type, m.number, port, first)
        else:
            for fn in list(self.raw_listeners):
                try:
                    fn(m, port)
                except Exception:  # noqa: BLE001 - a listener never stops the MIDI
                    pass
            result, names, ids = self._route(m, port)
        kind = f"osc {m.address}" if m.type == "osc" else m.raw_type
        seen = getattr(self, "seen", None)
        if seen is not None:  # v12: the MIDI Seen list (one row per distinct message)
            try:
                seen.hit(port, kind, m.channel, m.number, m.value, m.address,
                         to=result if result != "unmapped" and not result.startswith("ignored") else "",
                         names=", ".join(names), relayed=result.startswith("ignored: relayed back"))
            except Exception:  # noqa: BLE001 - the list never stops the MIDI
                pass
        roles = sorted({r for i in self.inputs.inputs.values() if i.name in names for r in i.roles})
        self.monitor.add(
            MonitorEntry(time.time(), port, m.channel, kind, m.number, m.value, result, ", ".join(names),
                         note=note_name(m.number) if m.type == "note" else "", roles=", ".join(roles),
                         ids=",".join(ids if names else []))
        )
        return result

    def _clock(self, m: Incoming) -> str:
        tempo = self.shows.tempo if self.shows is not None else None
        if tempo is None or tempo.source != "midi_clock":
            return "ignored"
        now = self.engine.clock()
        if m.type == "clock":
            tempo.clock_tick(now)
        elif m.type in ("start", "continue"):
            tempo.clock_start(now)
        return m.type

    def _named(self, m: Incoming, port: str) -> list[InputDef]:
        if m.type == "osc":
            return self.inputs.match("osc", 0, 0, port, address=m.address)
        if m.type not in ("note", "program_change", "control_change"):
            return []
        return self.inputs.match(m.type, m.channel, m.number, port, m.value, m.pressed)

    def _route(self, m: Incoming, port: str = "") -> tuple[str, list[str], list[str]]:
        """(result, input names, input ids): the ids are returned, not kept on the router, as MIDI, OSC and node
        threads all route at once (v16: the MIDI page lights these inputs' tiles)."""
        ids: list[str] = []
        result, names = self._route_named(m, port, ids)
        return result, names, ids

    def _route_named(self, m: Incoming, port: str, ids: list[str]) -> tuple[str, list[str]]:
        if m.type == "other":
            return "ignored", []
        tempo = self.shows.tempo if self.shows is not None else None
        if (tempo is not None and tempo.source == "drums" and not self.inputs.has_role("kick") and not self.test_hit
                and m.type == "note" and m.pressed and m.number == tempo.config.kick_note):
            tempo.hit(["kick"], m.value, self.engine.clock())  # no named kick: the rig's kick note (v3)
        named = self._named(m, port)
        names = [i.name for i in named]
        ids[:] = [i.id for i in named]
        # learn takes any CC or OSC value (a pedal or fader may start low), note-ons and program changes
        learnable = m.pressed or m.type in ("control_change", "osc")
        with self._lock:
            learn, learn_input = self._learn, self._learn_input
            if learnable and learn_input:
                self._learn_input = None
            elif learn and learnable:
                action, params, cb, want_port = learn
                if action in CONTINUOUS and m.type not in ("control_change", "osc"):
                    return "learn: needs a CC or OSC fader (move a pedal, knob or fader)", names
                bind = port if want_port == "this" else want_port
                mapping = self._learned_mapping(m, action, params, named, bind or None)
                self.map.remove(("input", 0, 0, mapping.input))  # learn sets what the input does, as before v15
                self.map.add(mapping)
                if m.type == "osc":  # the raw mapping for this message (if any) gives way to the input's
                    self.map.remove(("osc", 0, 0, m.address))
                else:
                    self.map.remove((m.type, m.channel, m.number, bind or ""))
                self._learn = None
        if learn_input and learnable:
            msg = {"type": m.type, "channel": m.channel, "number": m.number,
                   "port": (port if port and not port.startswith("OSC") else None), "address": m.address}
            if learn_input[1]:
                learn_input[1](msg)
            return f"learned input {learn_input[0]}", names
        if learn and learnable:
            if cb:
                cb(mapping)
            return f"learned: {mapping.describe()}", names

        now = self.engine.clock()
        for i in named:
            for fn in list(self.input_listeners):
                try:
                    fn(i, m, now)
                except Exception:  # a listener (auto show, step scene) must never stop the router
                    pass
        results = []
        for i in named:
            for mp in self.map.inputs_for(i.id):  # v15: every action the input drives
                results.append(self._do(mp, m, i))
        if results:
            return "; ".join(results), names
        raw = self.map.get_osc(m.address) if m.type == "osc" else self.map.get(m.type, m.channel, m.number, port)
        if raw is None:
            return "unmapped", names
        return self._do(raw, m), names

    def _do(self, mp: Mapping, m: Incoming, inp: InputDef | None = None) -> str:
        """Audit L3: an action that raises (a flash on a light that's gone, a show that was deleted) used to end the
        message there: no monitor row, the input's other actions skipped, the error left to whichever thread brought
        the MIDI. Now it's logged and shown as the result."""
        try:
            return self._act(mp, m, inp)
        except Exception as e:  # noqa: BLE001
            log.exception("MIDI action %s failed", mp.action)
            return f"{mp.action} failed: {e}"

    def _learned_mapping(self, m: Incoming, action: str, params: dict[str, Any], named: list[InputDef],
                         port: str | None) -> Mapping:
        """MIDI learn for an action: an input that already is this message, or a new one in the
        "learned" device (written to inputs.yaml when the map is saved)."""
        fit = [i for i in named if (i.port or None) == port] or ([] if port else named)
        if fit:
            return Mapping("input", 0, 0, action, dict(params), input=fit[0].id)
        if m.type == "osc":
            iid, name, roles = suggest("osc", 0, 0, m.address, taken=set(self.inputs.inputs))
            new = InputDef(iid, name, "learned", "osc", address=m.address, roles=roles)
        else:
            iid, name, roles = suggest(m.type, m.channel, m.number, port=port, taken=set(self.inputs.inputs))
            new = InputDef(iid, name, "learned", m.type, m.channel, [m.number], port=port, roles=roles)
        self.inputs.add(new)  # device "learned" ("Learned") is made if new
        self.new_inputs.append(iid)
        return Mapping("input", 0, 0, action, dict(params), input=iid)

    def _act(self, mp: Mapping, m: Incoming, inp: InputDef | None = None) -> str:
        e, a, p = self.engine, mp.action, mp.params
        if a == "haze_boost":
            ok = e.haze_boost(m.pressed if m.type != "program_change" else True)
            if m.pressed and not ok:
                return "haze boost refused (disabled or cooling down)"
            return "haze boost on" if m.pressed else "haze boost release"
        if a == "send_midi":  # v18: MIDI out from an input (press / release / pass handled by the app)
            return self.send_midi(mp, m, inp) if self.send_midi is not None else "send_midi: not running"
        if a == "open_3d":  # v13: the 3D view window
            if not m.pressed:
                return "release"
            return self.open_3d() if self.open_3d is not None else "open_3d: not running"
        if a in ("haze_toggle", "haze_preset_next", "haze_preset_prev", "haze_more", "haze_less"):  # v12.1
            if not m.pressed:
                return "release"
            try:
                if a == "haze_toggle":
                    return f"haze {e.haze_call('toggle', source='midi').value}"
                if a in ("haze_more", "haze_less"):
                    e.haze_call("nudge", 1 if a == "haze_more" else -1, source="midi")
                    return a.replace("_", " ")
                return f"haze preset {e.haze_call('step_preset', 1 if a.endswith('next') else -1, source='midi')}"
            except ValueError as err:
                return f"{a}: {err}"
        if a == "haze_preset":
            if not m.pressed:
                return "release"
            try:
                e.haze_preset(str(p.get("preset")), source="midi")
            except ValueError as err:
                return f"haze_preset: {err}"
            return f"haze preset {p.get('preset')}"
        if a == "override":
            if self.busk is None:
                return "override: not running"
            level = m.level if m.level is not None else (m.value / 127 if m.type == "control_change" else None)
            try:
                return self.busk(p["panel"], p["widget"], m.pressed, level)
            except Exception as err:  # a bad press must never stop the show
                return f"override failed: {err}"
        if a in ("step_speed", "step_fade"):
            level = m.level if m.level is not None else m.value / 127
            value = 4 ** (2 * level - 1) if a == "step_speed" else 2 * level
            if self.shows is None:
                return f"{a}: no show control running"
            try:
                self.shows.step_scene("speed" if a == "step_speed" else "fade", value)
            except Exception as err:
                return f"{a}: {err}"
            return f"{a} x{value:.2f}"
        if a in AUTOPILOT_ACTIONS:
            if self.ride is None:
                return f"{a}: not running"
            level = None
            if a in CONTINUOUS:
                level = m.level if m.level is not None else m.value / 127
            elif not m.pressed:
                return "release"
            try:
                return self.ride(a, dict(p), level)
            except Exception as err:  # a bad press must never stop the show
                return f"{a} failed: {err}"
        if a == "flash_fx":
            if self.flash_fx is None:
                return "flash_fx: not running"
            try:
                return self.flash_fx(p, m.pressed, m.type == "program_change")
            except Exception as err:  # a bad press must never stop the show
                return f"flash_fx failed: {err}"
        if a in ("step_next", "step_back"):
            if not m.pressed:
                return "release"
            if self.shows is None:
                return f"{a}: no show control running"
            try:
                return self.shows.step_scene("next" if a == "step_next" else "back")
            except Exception as err:
                return f"{a} failed: {err}"
        if a == "speed":
            level = m.level if m.level is not None else m.value / 127
            speed = 4 ** (2 * level - 1)  # fader bottom = quarter speed, middle = as set, top = 4x
            if self.shows is not None:
                self.shows.set_speed(speed)
            return f"speed x{speed:.2f}"
        if a in ("grand_master", "sub_master", "flash_level"):
            level = m.level if m.level is not None else m.value / 127
            if a == "grand_master":
                e.set_grand(level)
            elif a == "sub_master":
                e.set_sub(p["kind"], level)
            else:
                e.set_flash_level(level)
            return f"{mp.describe()} {round(level * 100)}%"
        if not m.pressed:
            return "release"  # note-off / CC up: only boost cares
        if a == "flash":
            fixtures = e.rig.patch.resolve(p["fixtures"])
            vel = m.value if m.type == "note" else 127
            if inp is not None and m.type == "note":
                vel = max(1, round(inp.strength(vel) * 127))  # calibrated velocity curve (linear = as hit)
            ok = e.flash(fixtures, vel, None, float(p.get("min_level", FLASH_MIN_LEVEL)))  # v11: the Drum page's Flash time
            if ok:
                return f"flash {','.join(p['fixtures'])} vel {vel}"
            return "flash ignored (" + ("MASTER off" if not e.master else "DRUM off" if not e.drum else
                                        "STANDBY" if e.standby is not None else "blackout") + ")"
        if a in SHOW_ACTIONS:
            return self._show_action(a, p)
        simple = {
            "master_on": lambda: e.set_master(True),
            "master_off": lambda: e.set_master(False),
            "master_toggle": e.toggle_master,
            "drum_on": lambda: e.set_drum(True),
            "drum_off": lambda: e.set_drum(False),
            "drum_toggle": e.toggle_drum,
            "blackout_on": lambda: e.set_blackout(True),
            "blackout_off": lambda: e.set_blackout(False),
            "blackout_toggle": e.toggle_blackout,
            "haze_off": lambda: e.haze_stop(source="midi"),
            "haze_manual": lambda: e.haze_toggle_manual(source="midi"),
            "haze_pulse": lambda: e.haze_mode("pulse", source="midi"),
        }
        res: Any = simple[a]()
        if (a.startswith("master") or a.startswith("drum_")) and self.shows is not None:
            self.shows.save()  # a restart comes back with the same MASTER (v11: and DRUM) state
        if a == "master_toggle":
            return f"MASTER {'on' if e.master else 'off'}"
        if a.startswith("drum_"):
            return f"DRUM {'on' if e.drum else 'off'}" if res is not False else "DRUM: this rig's profile has no drum flash"
        if a == "blackout_toggle":
            return f"blackout {'on' if e.blackout else 'off'}"
        return a

    def _show_action(self, a: str, p: dict[str, Any]) -> str:
        c = self.shows
        if c is None:
            return f"{a}: no show control running"
        try:
            if a == "tap_tempo":
                bpm = c.tap()
                return f"tap: {bpm:.0f} BPM" if bpm else "tap"
            if a == "select_show":
                c.select_show(p["show"], p.get("set"))
            elif a == "select_set":
                c.select_set(p["set"])
            elif a == "select_scene":
                c.select_scene(p["scene"])
            elif a == "next_step":
                c.next_step()
            elif a == "next_song":
                c.next_song()
            elif a == "prev_song":
                c.prev_song()
        except Exception as e:  # a bad pedal press must never stop the show
            return f"{a} failed: {e}"
        return c.describe()
