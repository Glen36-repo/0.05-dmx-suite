"""Rule layer: turns the show's Look plus the control state into DMX frames.

Sits just before output, so no look can break the rules (CLAUDE.md; profiles in profile.py).

Safety rules, always on:
4. No background glow: every frame starts at zero; a fixture not lit gets 0 on every emitter
   and dimmer. Non-light channels (gobo, wheel, strobe, mode) sit at their defaults.
5. Haze channel comes only from the haze controller.
6. Grand/sub-masters scale intensity only (dimmer, or RGB when there's no dimmer).
8. Pan/tilt clamped to the rig's head limits, then kept out of its exclusion zones (v7, zones.py):
   held at a zone's edge on the side the head came from, or colour off inside a `black` zone; then
   (v9, roomzones.py) a calibrated head's beam never passes through a room zone. Safe park (v9): under
   blackout, calibrated heads point at the floor just in front of them.
Profile rules, per the rig's profile:
1. `master_gate`: MASTER owns on/off; dimmers are written here only and any `intensity` in the
   look is ignored. Without it, a fixture lights when its look does, at the look's intensity.
2. `drum_flash` (v11): DRUM on (and MASTER on) -> each drum light (not excluded from DRUM mode) is dark
   except while a drum hit opens it onto the playing look (a gate, no colour of its own), then it cuts or fades
   to black. MASTER off -> no drum flash. Excluded lights keep the look. Immediate send is the engine's job.
3. `master_exempt`: those fixtures ignore MASTER (the kick light stays on with MASTER off). v11: under DRUM
   the kick light is a drum light like any other, unless it is excluded from DRUM mode.

Fixture definition:
7. Colour-only heads stay at home position; pan/tilt speed: 1.0 = fastest = DMX 0 when inverted.

v10 intensity (intensity.py): the output curve and minimum on are applied here and nowhere else, after
darkness, fades, effects and colour mixing and before the frame; Linear (the default) is byte-identical to v9.

Colours are mixed for each fixture's emitters (colourmix.py) when its type says `colour_mix: auto`;
16-bit `<role>_fine` channels and `invert` are handled for every role that has them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .colourmix import brightness, mix, nearest_slot
from .faders import Masters
from .fixtures import DMX_CHANNELS, EMITTER_FINE, EMITTERS, Channel, Fixture, Kind
from .kicklight import KickHold
from .look import Colour, FixtureLook, Look
from .rig import Rig


@dataclass
class Flash:
    level: float  # 0..1 from velocity (v7: between the pad's min level and full)
    until: float  # clock time the flash time ends
    tail: float = 0.0  # v11: fade to black over this long after `until` (0 = cut)

    def factor(self, now: float) -> float:
        """1 during the flash time, then falling in a straight line to 0 over the tail."""
        if now < self.until:
            return 1.0
        if self.tail <= 0:
            return 0.0
        return max(0.0, 1.0 - (now - self.until) / self.tail)

    @property
    def ends(self) -> float:
        return self.until + max(0.0, self.tail)


@dataclass
class ControlState:
    master: bool
    blackout: bool
    flashes: dict[str, Flash]
    haze_level: float
    now: float = 0.0  # clock time of this frame
    gate: float = 1.0  # MASTER on / blackout off fading the look back in (v3.4 priority release), 0-1
    gate_all: bool = False  # the fade is from a blackout: exempt lights fade in too
    drum: bool = False  # v11: DRUM mode (rule 2)
    fan_level: float = 0.0  # G1: a 2-ch haze machine's fan, from the haze controller only (rule 5)


def _byte(v: float) -> int:
    return max(0, min(255, round(v * 255)))


def _write(fx: Fixture, frame: bytearray, role: str, v: float) -> None:
    """A continuous value 0-1 on `role` (and its `_fine` channel for 16 bits), inverted if set."""
    t = fx.type
    if t.invert(role):
        v = 1.0 - v
    fine = t.has(f"{role}_fine")
    v16 = max(0, min(65535, round(v * 65535)))
    for ch in t.channels:
        if ch.role == role:
            frame[fx.slot(ch)] = (v16 >> 8) if fine else _byte(v)
        elif fine and ch.role == f"{role}_fine":
            frame[fx.slot(ch)] = v16 & 0xFF


class RuleLayer:
    def __init__(self, rig: Rig) -> None:
        self.rig = rig
        # last commanded position per head; heads hold position when the look doesn't move them
        self.position: dict[str, tuple[float, float]] = {
            f.id: (f.type.home["pan"], f.type.home["tilt"]) for f in rig.fixtures
        }
        # v7: exclusion zones, per head (rule 8, after the limits); black-zone heads this frame; who's held
        from .zones import ZoneFollower

        self.zones = {fid: ZoneFollower(zs, rig.zone_speed) for fid, zs in rig.head_zones.items()}
        from .roomzones import followers

        self.room = followers(rig)  # v9: room zones on calibrated heads (rule 8, after the pad zones)
        self.blackout = False
        self.zone_black: set[str] = set()
        self.clamped: set[str] = set()  # v14: heads held back from where the look asked (limits / zones, rule 8)
        self.out_position: dict[str, tuple[float, float]] = dict(self.position)  # where heads really point (zones)
        self._curves: dict[str, Any] = {}  # v10: fixture id -> (output curve, min on) or None (linear 8-bit)
        self.now = 0.0
        self.kick = KickHold()  # v10: rule 3 lights hold their last colour through the FX's black (kicklight.py)

    def render(self, look: Look, state: ControlState, masters: Masters) -> dict[int, bytearray]:
        frames = {u: bytearray(DMX_CHANNELS) for u in self.rig.universes}
        self.now = state.now
        self.blackout = state.blackout
        self.zone_black = set()
        self.clamped = set()
        for fx in self.rig.fixtures:
            fl = look.fixtures.get(fx.id)
            if look.solo and fl is None:  # v10: a solo look (match wizard, fade test): nothing else lights
                fl = FixtureLook()
                solo = ControlState(state.master, True, {}, state.haze_level, state.now, fan_level=state.fan_level)
                self._fixture(fx, fl, solo, masters, frames[fx.universe])
                continue
            self._fixture(fx, fl, state, masters, frames[fx.universe])
        return frames

    # ------------------------------------------------------------------ per fixture

    def _fixture(self, fx: Fixture, fl: FixtureLook | None, st: ControlState, masters: Masters, frame: bytearray) -> None:
        t = fx.type
        for ch in t.channels:  # defaults for non-light channels; emitters/dimmer stay 0 (rule 4)
            if (ch.role not in EMITTERS and ch.role not in ("dimmer", "dimmer_fine", "haze", "haze_fan")
                    and ch.role not in EMITTER_FINE):
                frame[fx.slot(ch)] = ch.default

        if t.kind == Kind.HAZE:  # rule 5: only the haze controller
            machine = getattr(getattr(self.rig, "haze", None), "machine", None)  # v12.1: only the chosen machine
            for ch in t.channels:
                mine = machine in (None, fx.id)
                if ch.role == "haze":  # G1: through the type's DMX range (Z-350: 1 % -> 5)
                    frame[fx.slot(ch)] = t.haze_byte(st.haze_level) if mine else 0
                elif ch.role == "haze_fan":  # G1: the fan (0 = the machine's minimum, never off)
                    frame[fx.slot(ch)] = t.fan_byte(st.fan_level) if mine else 0
            return

        self._position(fx, fl, frame)
        if fx.id in self.zone_black:  # v7: pointed into a black exclusion zone: colour off there (rule 8)
            return

        # decide what (if anything) lights this fixture
        prof = self.rig.profile
        scale = masters.level(fx.sub)  # rule 6
        colour: Colour | None = None
        pixels: list[Colour] | None = None
        use_look = False
        if st.blackout:
            pass
        elif prof.drum_flash and st.drum and st.master and fx.id in self.rig.drum_lights:
            # rule 2 (v11): DRUM on - a drum light is dark except while a hit opens it onto what the playing look
            # has on it at this moment (colour, pixels, wheel, gobo, shutter); nothing added, so a light the look
            # leaves dark (or a darkness black slot) stays dark. Then it cuts, or fades over the tail, to black.
            # The kick light is a drum light too (it keeps its held colour, kicklight.py)
            fls = st.flashes.get(fx.id)
            f = fls.factor(st.now) if fls is not None else 0.0
            if f > 0 and fls is not None:
                if fx.id in self.rig.exempt:
                    colour, pixels, use_look = self.kick.colour(fx.id, fl, self.rig), fl.pixels if fl else None, fl is not None
                    scale *= fls.level * f * masters.flash.value
                elif fl is not None and (fl.is_on() or fl.unlit):
                    colour, pixels, use_look = fl.colour, fl.pixels, True
                    scale *= fls.level * f * masters.flash.value
            elif fx.id in self.rig.exempt:
                self.kick.colour(fx.id, fl, self.rig)  # keep the held colour current between hits
        elif fx.id in self.rig.exempt:  # rule 3: MASTER doesn't touch exempt fixtures (kick light)
            colour = self.kick.colour(fx.id, fl, self.rig)
            pixels = fl.pixels if fl else None
            use_look = fl is not None
            if st.gate_all:
                scale *= st.gate
        elif not prof.master_gate:  # no MASTER on/off: the look decides, at its intensity
            if fl is not None and (fl.is_on() or fl.unlit):  # v6: black from darkness is colour off, dimmer as it was
                colour, pixels, use_look = fl.colour, fl.pixels, True
                if fl.intensity is not None:
                    scale *= fl.intensity
                scale *= st.gate
        elif st.master and fl is not None and (fl.is_on() or fl.unlit):  # rule 1: MASTER owns on/off
            # (v6: a light blacked by darkness keeps its dimmer; only colour goes to 0)
            colour, pixels, use_look = fl.colour, fl.pixels, True
            scale *= st.gate

        if colour is None and pixels is None:
            return  # dark: emitters and dimmer stay 0 (rule 4)

        auto = t.colour_mix == "auto"
        wheel: int | None = None
        if auto and not t.emitters and colour:  # dimmer-only or colour wheel: the colour's brightness
            scale *= brightness(colour)
            if t.has("colour_wheel") and not (use_look and fl is not None and fl.colour_wheel is not None):
                slot_ = nearest_slot(colour, t)
                wheel = slot_.value if slot_ else None
        if auto:
            colour = mix(colour, t) if colour else colour
            pixels = [mix(p, t) for p in pixels] if pixels else pixels
        has_dimmer = t.has_dimmer
        emit_scale = 1.0 if has_dimmer else scale
        curve = self._curve(fx)
        if curve is not None:  # v10: the output curve, once, here (intensity.py); Linear skips it
            self._curved(fx, frame, curve, colour, pixels, scale, emit_scale)
        elif has_dimmer:
            _write(fx, frame, "dimmer", scale)
        for ch in t.channels:
            slot = fx.slot(ch)
            if ch.role in EMITTERS:
                if curve is not None:
                    continue  # written by _curved
                src = colour or {}
                if ch.pixel is not None and pixels:
                    src = pixels[ch.pixel] if ch.pixel < len(pixels) else {}
                frame[slot] = _byte(src.get(ch.role, 0.0) * emit_scale)
            elif ch.role == "colour_wheel" and wheel is not None:
                frame[slot] = wheel
            elif use_look and fl is not None:
                if ch.role == "colour_wheel" and fl.colour_wheel is not None:
                    frame[slot] = fl.colour_wheel
                elif ch.role == "gobo" and fl.gobo is not None:
                    frame[slot] = fl.gobo
                elif ch.role == "strobe" and fl.strobe is not None:
                    frame[slot] = fl.strobe
                elif ch.role == "prism" and fl.prism is not None:
                    frame[slot] = fl.prism
        if use_look and fl is not None:  # beam: zoom, focus, frost (0-1)
            for role in ("zoom", "focus", "frost"):
                v = getattr(fl, role)
                if v is not None and t.has(role):
                    _write(fx, frame, role, v)

    # ------------------------------------------------------------------ v10 output curve (intensity.py)

    def _curve(self, fx: Fixture) -> tuple[Any, float] | None:
        """(output curve, minimum on) for a fixture, or None for plain linear 8-bit output (as v9)."""
        c = self._curves.get(fx.id, False)
        if c is False:
            from .intensity import is_linear

            cv = self.rig.output_curve(fx.id)
            t = fx.type
            c = None if (is_linear(cv) and t.min_on <= 0 and not t.fine_colour) else (cv, t.min_on)
            self._curves[fx.id] = c
        return c

    def _curved(self, fx: Fixture, frame: bytearray, cv: tuple[Any, float], colour: Colour | None,
                pixels: list[Colour] | None, scale: float, emit_scale: float) -> None:
        """Emitters (and dimmer) through the output curve. Each cell's light level is its peak emitter x the
        dimmer; the curve is worked out on that and every colour channel of the cell scaled by the same factor,
        so the hue holds through a fade. Below minimum on the cell is 0. 16-bit `<colour>_fine` channels are used
        where the type has them; a single-cell light with only a 16-bit dimmer takes the curve on the dimmer."""
        from .intensity import apply

        curve, min_on = cv
        t = fx.type
        emit: dict[Channel, float] = {}
        for ch in t.channels:
            if ch.role in EMITTERS:
                src = colour or {}
                if ch.pixel is not None and pixels:
                    src = pixels[ch.pixel] if ch.pixel < len(pixels) else {}
                emit[ch] = src.get(ch.role, 0.0) * emit_scale
        dim = scale if t.has_dimmer else 1.0
        dim_out = scale
        if not emit:  # dimmer-only light: the curve on the dimmer
            lv = apply(curve, scale)
            dim_out = 0.0 if lv < min_on - 1e-12 else lv
        else:
            groups: dict[int | None, list[Channel]] = {}
            for ch in emit:
                groups.setdefault(ch.pixel, []).append(ch)
            on_dimmer = t.has_dimmer and len(groups) == 1 and t.fine_dimmer and not t.fine_colour
            for chans in groups.values():
                lvl = max(emit[c] for c in chans) * dim
                if lvl <= 0:
                    continue
                out = apply(curve, lvl)
                f = 0.0 if out < min_on - 1e-12 else out / lvl
                if on_dimmer and f > 0:  # colour at full, the 16-bit dimmer carries the whole level
                    dim_out = out
                    f = 1.0 / max(emit[c] for c in chans)
                for c in chans:
                    emit[c] *= f
        if t.has_dimmer:
            _write(fx, frame, "dimmer", dim_out)
        fines = {(c.role[:-5], c.pixel): c for c in t.channels if c.role.endswith("_fine") and c.role[:-5] in EMITTERS}
        for ch, v in emit.items():
            fine = fines.get((ch.role, ch.pixel))
            if fine is None:
                frame[fx.slot(ch)] = _byte(v)
            else:
                v16 = max(0, min(65535, round(v * 65535)))
                frame[fx.slot(ch)], frame[fx.slot(fine)] = v16 >> 8, v16 & 0xFF

    def _safe_park(self, fid: str) -> tuple[float, float] | None:
        """v9: under blackout with `calibration: safe_park: true`, a calibrated head points at the floor half a
        metre downstage of itself (inside its limits); room zones still apply after."""
        cal = self.rig.calibration
        if not self.blackout or cal is None or not self.rig.safe_park or fid not in cal.heads:  # v26: show-wide setting
            return None
        from .stagegeo import aim

        pose = cal.heads[fid].pose
        lim = self.rig.limit(fid)
        a = aim(pose, (pose.pos[0], pose.pos[1] - 0.5, 0.0), self.position.get(fid), (lim.pan, lim.tilt))
        return a.pan, a.tilt

    def _position(self, fx: Fixture, fl: FixtureLook | None, frame: bytearray) -> None:
        t = fx.type
        if not (t.has("pan") or t.has("tilt") or t.has("pt_speed")):
            return
        if t.colour_only:  # rule 7: U'King heads never move
            pan, tilt = t.home["pan"], t.home["tilt"]
        else:
            pan, tilt = self.position.get(fx.id, (t.home["pan"], t.home["tilt"]))
            if fl is not None:
                pan = fl.pan if fl.pan is not None else pan
                tilt = fl.tilt if fl.tilt is not None else tilt
            lim = self.rig.limit(fx.id)  # rule 8
            pan, tilt = lim.clamp("pan", pan), lim.clamp("tilt", tilt)
            self.position[fx.id] = (pan, tilt)
            park = self._safe_park(fx.id)
            if park is not None:  # v9: blackout with safe park on: the floor just in front of the head (the
                pan, tilt = park  # look's position is kept, so the head goes back when blackout ends)
            zf = self.zones.get(fx.id)
            if zf is not None:  # v7, rule 8: exclusion zones (the held position stays the target, so the
                if zf.black((pan, tilt)):  # head comes back out the way it went round)
                    self.zone_black.add(fx.id)
                pan, tilt = zf.step((pan, tilt), self.now)
            rf = self.room.get(fx.id)
            if rf is not None:  # v9, rule 8: room zones (no beam through them; black ones turn the colour off)
                pan, tilt = rf.step((pan, tilt), self.now)
                if rf.black((pan, tilt)):
                    self.zone_black.add(fx.id)
            if fl is not None and fl.pan is not None and fl.tilt is not None and park is None and (
                    abs(pan - fl.pan) > 1e-3 or abs(tilt - fl.tilt) > 1e-3):
                self.clamped.add(fx.id)  # v14: "limited by zone" next to the head trim sliders
        self.out_position[fx.id] = (pan, tilt)
        speed = fl.speed if (fl is not None and fl.speed is not None and not t.colour_only) else 1.0
        _write(fx, frame, "pan", pan)
        _write(fx, frame, "tilt", tilt)
        _write(fx, frame, "pt_speed", speed)  # rule 7: MHL36 0 = fastest (invert: true)
