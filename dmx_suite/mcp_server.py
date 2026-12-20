"""MCP server so Claude (Desktop) can read, build, check and preview shows in plain words.

Run by Claude Desktop over stdio: `dmx-suite mcp`. Needs the `mcp` package (pip install -e .[claude]).
"""

from __future__ import annotations

import functools
import threading
import time
from typing import Any

import yaml

from .claude_tools import DmxTools, tag_save

PING_S = 20  # how often Claude Desktop tells the engine the 0.05 tools are loaded

KINDS = "scene, show, setlist, rig, look or midi"


def _refusals() -> tuple[type[BaseException], ...]:
    from .fixtures import ConfigError
    from .store import LockedError, StoreError

    return (StoreError, LockedError, ConfigError, ValueError, KeyError, PermissionError)


REFUSALS = _refusals()


def refused(e: BaseException) -> str:
    """#104: a refused call (gig lock, the Autopilot running, a missing touch, bad input) as a normal result with
    its reason, so Claude can tell the person why. The MCP SDK passes only ToolError text through; anything else
    reaches the model as a bare "Error executing tool"."""
    msg = str(e.args[0]) if isinstance(e, KeyError) and e.args else str(e)
    if isinstance(e, KeyError):
        msg = f"missing {msg}"
    return f"Refused: {msg or type(e).__name__}"


def build_server(tools: DmxTools | None = None):  # -> MCPServer
    from mcp.server.mcpserver import MCPServer

    t = tools or DmxTools()
    server = MCPServer(
        name="0.05 DMX Suite",
        instructions=(
            "Lighting for the band 0.05. Call get_guide first: it explains scenes, shows, palettes and the hard "
            "rules every change is checked against. Use validate_scene or preview_scene before saving. Writes "
            "are refused while the band has gig lock on."
        ),
    )

    def tool(fn):  # register, and label each call so the status bar can show what Claude is doing
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            t.call_label = fn.__name__
            try:
                t.refresh()  # G6: follow the running app's show; a .dms show file the app saved since the last call
                return tag_save(fn(*args, **kwargs), t.write_mode)
            except REFUSALS as e:  # #104: the SDK hides any other exception's text ("Error executing tool")
                return refused(e)
            finally:
                t.call_label = None

        return server.tool()(wrapper)

    @tool
    def get_status() -> str:
        """Which show the running app has open and which the 0.05 tools are working on (they follow the app),
        and whether saves go live or only to the show file. The tools never start an engine or open a port."""
        return t.get_status()

    @tool
    def release_positions(heads: list[str] | None = None) -> str:
        """Let held heads go (test_point, aim and the Heads page hold them): they follow the show / Autopilot again.
        heads: ids, or none for every held head. Held heads also let go by themselves after the rig's autopilot
        hold_release_s (default 60 s; not during a calibration / head setup), on Autopilot start and on Next look."""
        return t.release_positions(heads)

    @tool
    def restore_point_places(backup: str = "") -> str:
        """Points that ended up on one place (list_points warns and gives restore_places): put their places back from
        the newest backup where they were apart, or from `backup`. Only those points' x / y / z change; backed up."""
        return t.restore_point_places(backup)

    @tool
    def get_guide() -> str:
        """How scenes, shows, setlists and palettes are written, the effects available, and the hard rules."""
        return t.get_guide()

    @tool
    def list_fixtures() -> str:
        """Fixtures in the patch: ids, kinds, groups, which can move, pixels, and fixture type channel maps."""
        return t.list_fixtures()

    @tool
    def get_palettes() -> str:
        """Named colours, positions and gobos (palettes.yaml)."""
        return t.get_palettes()

    @tool
    def list_items(kind: str) -> str:
        """List saved items of one kind: scene, show, setlist, rig, look or midi."""
        return t.list(kind)

    @tool
    def get_item(kind: str, name: str) -> str:
        """Read one saved item as YAML. kind: scene, show, setlist, rig, look or midi."""
        return t.get(kind, name)

    @tool
    def get_midi_map() -> str:
        """The MIDI map(s): which FCB1010 program change / drum note / CC does what."""
        return t.get_midi_map()

    @tool
    def list_fx() -> str:
        """The FX banks (Move, Colour; no drum or Flash FX bank) for the running rig: each item's busy score, speed,
        moods and whether this rig can run it (rig size scaling); how the lights are classified; the palettes."""
        return t.list_fx()

    @tool
    def preview_look(pick_yaml: str, seconds: float = 10, darkness: float | None = None) -> str:
        """Try an auto-show look on the rig: '{move: pan_sweep, colour: colour_chase,
        palette: cool, feel: {speed: 1, fan: 0.5, size: 0.5}, mood: mid}'. Says what the look quality rules
        think. darkness (0-100 %): see the look at that Darkness without touching the live value. Not during
        gig lock. Haze is never part of a look."""
        return t.preview_look(pick_yaml, seconds, darkness)

    @tool
    def get_quality_rules() -> str:
        """The look quality rules (busy scores, mood speeds, contrast, palette rules, autopilot weights)."""
        return t.quality_rules()

    @tool
    def save_quality_rules(yaml_text: str) -> str:
        """Tune the look quality rules (quality.yaml: only the parts you change), e.g. 'max_busy: 1.1' or
        'busy: {ballyhoo: 1.0}' or 'mood_speeds: {low: [slow]}'."""
        return t.save_quality_rules(yaml_text)

    @tool
    def autopilot_status(n: int = 20) -> str:
        """What the autopilot is doing and why: on/off, mood, energy, next change, control priority, and
        the last n decisions (time, energy, mood, look, trigger, reason), and Darkness: current %, its source
        (default / set / slider / cc / claude), each set's stored value and the CC mapped to it; v14 head_trim
        (the rig's Width / Throw; clamping = heads held back by limits / room zones); move_master (v22) with `following`
        {master: n, of: m, own: {fx: metres}, as_before: [fx]} = how many shape Move FX follow the Master size.
        v27: standby, standby_slot, standby_scene, standby_for_s, drum_suspended (the Autopilot waits while STANDBY
        is on: status.standby_paused). G2 (19/12/2026): status.between = {state off|song|between, gap_left_s,
        last_activity: {input, name, velocity, t, ago_s} (what last reset the between-songs gap timer), ghosts: [{input,
        name, hits, since_s, velocity}] (between songs, one input alone for > 10 s: possible ghost notes / crosstalk;
        add it to save_autopilot_settings between.ignore once the band agrees), activity_floor, song_start_hits};
        status.between_now = in the
        between-songs look. Engine must be running."""
        return t.autopilot_status(n)

    @tool
    def list_kits() -> str:
        """Drum kits in inputs.yaml: which is active, each kit's name, channel and number of pieces."""
        return t.list_kits()

    @tool
    def get_kit(kit: str = "") -> str:
        """One drum kit (default the active one): pieces, zones (input id, notes, role, weight, velocity floor,
        tempo, flash target, trigger), and notes heard on the kit's channel that aren't mapped (missed zones)."""
        return t.get_kit(kit)

    @tool
    def set_kit_piece(kit: str, piece: str, zone: str = "head", notes: str = "", role: str = "",
                      weight: float | None = None, velocity_floor: int | None = None, tempo: bool | None = None,
                      flash_yaml: str = "", trigger_yaml: str = "", name: str = "", piece_name: str = "",
                      remove: bool = False, activity_floor: int | None = None) -> str:
        """Add or change one piece's zone of a kit: notes ('38 40'), role (kick, snare, hat, tom, cymbal, tap,
        count_in, trigger_only), tempo weight 0-2, velocity_floor (tempo), activity_floor (G2: hits softer than this
        aren't activity for between songs / energy; empty = the Autopilot's between activity_floor, default 20),
        tempo (include in tempo), flash_yaml
        ('{fixtures: [bars], min_level: 0.6}' or 'none'; v7: a hit opens those lights onto the
        playing look, min_level = how bright the softest hit is), trigger_yaml ('{scene: blue_wave}',
        '{preset: x}', '{flash_fx: x}' or 'none'), name, piece_name. remove=True removes the zone (zone ''
        = the whole piece). Saved and backed up; not under gig lock."""
        return t.set_kit_piece(kit, piece, zone, notes, role, weight, velocity_floor, tempo, flash_yaml, trigger_yaml,
                               name, piece_name, remove, activity_floor)

    @tool
    def set_active_kit(kit: str) -> str:
        """Make this kit the one tempo, drum flash and triggers use."""
        return t.set_active_kit(kit)

    @tool
    def kit_learn_status(kit: str = "", piece: str = "", zone: str = "head", arm: bool = False, add: bool = False) -> str:
        """Remote learn: arm=True arms kit / piece / zone so the drummer's next hit becomes its note (add=True
        adds a note instead of replacing); without arm, says what's armed and what was learned."""
        return t.kit_learn_status(kit, piece, zone, arm, add)

    @tool
    def tempo_status() -> str:
        """The beat clock: BPM, beat in the bar, bar, confidence, freewheel (fills / drums stopped), source
        (drums / tap / midi_clock / off), where the seed came from, and the tracker settings."""
        return t.tempo_status()

    @tool
    def set_standby(on: bool, slot: int | None = None) -> str:
        """STANDBY key (v27): on = play a standby slot's scene (slot 1-4; none = the default slot) over the show until
        it's turned off - breaks, pre-show, post-show, faults. Nothing else ends it (drum hits, count-ins, setlist
        changes, between-songs detection). On with STANDBY already on swaps to that slot (a crossfade). Priority:
        BLACKOUT > MASTER off > STANDBY > DRUM > held Look > between songs > Autopilot - with MASTER off it stays dark
        (but the kick light, in the standby colour); DRUM is suspended while it's on and carries on after; the
        Autopilot waits underneath. off = fade back (On exit: resume, or the Autopilot's next look). Works under gig
        lock (a performance control)."""
        return t.set_standby(on, slot)

    @tool
    def save_standby_settings(slots: Any = None, default: int | None = None, fade_in: float | None = None,
                              fade_out: float | None = None, on_exit: str | None = None,
                              startup: str | None = None) -> str:
        """STANDBY settings on the running rig (v27, saved per rig, backed up; refused under gig lock).
        slots: all 4 as a list [{name, look}] or only some as {slot number: {name?, look?}}, e.g.
        '{2: {name: Break, look: {scene: house_blue}}}'; a look is {scene: id} (played as authored) or a generated
        look {colour, move, palette, feel} - the same as the between-songs look. default: the slot the key's tap plays
        (1-4). fade_in / fade_out: 0-30 s (defaults 2 / 3). on_exit: resume (back to what was playing) | next (the
        Autopilot's next look). startup: autopilot_low | standby (launch in the default slot once DMX connects)."""
        return t.save_standby_settings(slots, default, fade_in, fade_out, on_exit, startup)

    @tool
    def set_drum(on: bool) -> str:
        """DRUM mode (v11, rule 2): on = every drum light (all lights not excluded from DRUM mode) is dark
        except when a mapped drum hit flashes it, showing the playing look's colour; excluded lights (e.g. the
        moving heads) keep running the Autopilot. MASTER off is a blackout (only the kick light stays on) and
        has no drum flash. Refused when the rig's profile has no drum flash (Generic)."""
        return t.set_drum(on)

    @tool
    def list_midi_seen(filter: str = "", group: str = "") -> str:  # noqa: A002
        """The MIDI Seen list: one row per distinct MIDI / OSC message ever received (device, type, channel,
        number, hits, last value, what it's mapped to, group, tag). filter e.g. "device=TD-25, channel=10, unmapped"
        (also type=note|control_change|program_change|osc, mapped, tagged); group = a group id."""
        return t.list_midi_seen(filter, group)

    @tool
    def tag_midi_seen(id: str, name: str = "", role: str = "", map: str = "", group: str = "") -> str:  # noqa: A002
        """Tag a Seen list row (its id from list_midi_seen): name and role (kick, snare, hat, tom, cymbal, tap,
        pedal...) make it a named input like MIDI learn; map = a MIDI action for it in one step (e.g. tap_tempo);
        group = put it in a group. A drum role puts it in its own sub-group. Refused under gig lock."""
        return t.tag_midi_seen(id, name, role, map, group)

    @tool
    def clear_midi_seen(what: str = "row", id: str = "", group: str = "") -> str:  # noqa: A002
        """Clear Seen list rows: what = row (id), group (group), all or unmapped. Rows only: mappings, groups and
        tags stay, and a cleared message comes back when it's heard again. Refused under gig lock."""
        return t.clear_midi_seen(what, id, group)

    @tool
    def save_midi_group(name: str, colour: str = "", rules: list[dict] | None = None, label: str = "",
                        mute: bool | None = None) -> str:
        """A Seen list group: name = its id (lower case), label = the name shown, colour #rrggbb, rules = auto-group
        rules [{device, channel, type, low, high}] (e.g. [{device: TD-25}, {channel: 10}]), mute = hide its rows.
        The colour shows wherever those messages show (Drum page, MIDI monitor). Refused under gig lock."""
        return t.save_midi_group(name, colour, rules, label, mute)

    @tool
    def delete_midi_group(name: str) -> str:
        """Delete a Seen list group (its rows go back to the auto-group rules). Refused under gig lock."""
        return t.delete_midi_group(name)

    @tool
    def list_midi_outputs() -> str:
        """MIDI out gear (outputs.yaml): each gear's port, channel, device profile and stored messages (id, name,
        the helper label e.g. "02C", parts), and overlap warnings. Messages are named `gear.message`."""
        return t.list_midi_outputs()

    @tool
    def save_midi_output(gear: str, message: str = "", value_yaml: str = "{}") -> str:
        """Add or replace MIDI out gear (message empty: {name, port, channel, profile, colour}; leaving out messages
        keeps them) or one stored message on it ({name, parts: [{type: pc|cc|note, number, value?}]} or
        {name, helper, fields} from the gear's profile, e.g. {name: 02C Blink, helper: preset, fields: {bank: 2,
        slot: C}}). Checked like the Outputs panel; backed up. Refused under gig lock."""
        return t.save_midi_output(gear, message, value_yaml)

    @tool
    def rename_midi_output(old: str, new: str) -> str:
        """Rename a gear (hx -> hx2) or a message (hx.blink -> hx.blink2); every Override, Send MIDI and setlist
        reference follows in the same change. Refused under gig lock."""
        return t.rename_midi_output(old, new)

    @tool
    def delete_midi_output(gear: str, message: str = "") -> str:
        """Delete a stored message (or the whole gear when message is empty). Refused while anything still sends
        it, and under gig lock."""
        return t.delete_midi_output(gear, message)

    @tool
    def list_device_profiles() -> str:
        """Device profiles (built-in, this laptop's, the show's): helpers with their fields, and whether each is
        confirmed on hardware. Only Generic and Line 6 HX Stomp are confirmed: tell the user to check others."""
        return t.list_device_profiles()

    @tool
    def save_device_profile(value_yaml: str) -> str:
        """Save a user device profile to this laptop ({id, name, maker, helpers: {id: {name, fields, pc | cc+value
        | note+value, bank?, label?}}}). Built-in ids are refused (copy under a new id). Refused under gig lock."""
        return t.save_device_profile(value_yaml)

    @tool
    def send_midi_output(ref: str) -> str:
        """Send a stored message now (ref = gear.message, e.g. hx.blink). A live action: allowed under gig lock;
        Monitor › MIDI out shows it as from Claude."""
        return t.send_midi_output(ref)

    @tool
    def get_panels() -> str:
        """The Override panels (panels.yaml): each panel's widgets, including MIDI buttons ({send: gear.msg})."""
        return t.get_panels()

    @tool
    def save_panel(id: str, value_yaml: str) -> str:  # noqa: A002
        """Add or replace one Override panel ({name, widgets: [...], release_fade_s?}); checked like the Override
        editor (fixtures, scenes, gear messages must exist); backed up. Refused under gig lock."""
        return t.save_panel(id, value_yaml)

    @tool
    def set_drum_exclude(fixtures: list[str]) -> str:
        """Lights left out of DRUM mode (fixture ids, groups or kinds, e.g. ["kick"] to keep the kick logo light
        lit under DRUM, or ["movers"]); they keep playing the look and ignore drum hits. [] = none left out.
        Saved to the rig (backed up); refused under gig lock."""
        return t.set_drum_exclude(fixtures)

    @tool
    def tap_tempo() -> str:
        """One tap on the beat (two or more set the tempo; following the drums, a tap seeds the tracker)."""
        return t.tap_tempo()

    @tool
    def set_tempo_source(source: str, save: bool = False) -> str:
        """Where the tempo comes from: drums (the drummer's playing, seeded by a tap, count-in or the groove), tap (taps
        only), midi_clock, off (keep the tempo as it is). Live; save=True writes it to the rig."""
        return t.set_tempo_source(source, save)

    @tool
    def set_tempo_params(params_yaml: str, save: bool = False) -> str:
        """Tune the drums tracker live, e.g. '{deadband_pct: 3, hold_beats: 4, jump_pct: 15, jump_hold_beats: 8,
        lock_pct: 15, window_s: 6, velocity_floor: 30, confidence: 0.4, weights: {hat: 0.3}}'. Also merge_ms,
        glide_beats, median_beats, phase_nudge, count_in_silence_s, count_in_hits, and the groove seed's auto_seed
        (true / false), bpm_min, bpm_max, auto_seed_beats. save=True writes the rig."""
        return t.set_tempo_params(params_yaml, save)

    @tool
    def set_autopilot(darkness: float | None = None, look: str = "", hold: str = "", on: bool | None = None,
                      drum_mode: bool | None = None, between_look: bool | None = None) -> str:
        """Autopilot Darkness 0-100 %: black put into the Autopilot's effects (narrower bands, black palette
        slots, gaps), never a dimmer; the kick light is exempt; hand-made scenes and Override aren't touched.
        Eases in over the look's fade; holds until the next LOW / MID / HIGH set change. Allowed under gig lock
        (a live control). v15 Looks: look = a saved look's id (list_presets) to play and hold (the Autopilot stops
        changing the look), or 'exit' to go back; hold = exit (until exited, default) | song (until the next
        between-songs gap) | look (one look's time). Looks are refused under gig lock for Claude. on: true starts
        the Autopilot, false stops it (refused under gig lock). G7: drum_mode true = the kit drives tempo, song
        start / stop, energy and fills; false = plain Autopilot on clock timers (saved). between_look true plays and
        holds the between-songs look (needs Between songs on), false ends it (also Next look)."""
        return t.set_autopilot(darkness, look, hold, on, drum_mode, between_look)

    @tool
    def set_darkness(mode: str | None = None, min: float | None = None, max: float | None = None,
                     time_at_max: float | None = None, hold_s: float | None = None, value: float | None = None,
                     set: str | None = None) -> str:
        """Autopilot Darkness, v7. mode manual (the value holds) | auto (moves between the Min and Max markers on
        the Darkness layer's clock, spending time_at_max % of the time at Max, holding each marker at least
        hold_s, default the layer's interval). min / max / value 0-100 %. Live (allowed under gig lock) unless
        `set` (low, mid or high) is given: then it's saved to that set in the rig (not under gig lock)."""
        return t.set_darkness(mode, min, max, time_at_max, hold_s, value, set)

    @tool
    def set_set_darkness(set: str, value: float | None = None) -> str:
        """Store the darkness (0-100 %) a set loads: set = low, mid or high; value None clears it. Saved to the
        rig's autopilot block (set_darkness). Not under gig lock."""
        return t.set_set_darkness(set, value)

    @tool
    def play_palette(palette: str) -> str:
        """Play a palette on the Autopilot now (palette bank tile tap): the running look keeps its FX and takes
        this palette. Works on an excluded palette too. Allowed under gig lock (a live control)."""
        return t.play_palette(palette)

    @tool
    def exclude_palette(palette: str, excluded: bool = True) -> str:
        """Leave a palette out of the Autopilot's picks (excluded=True) or put it back (False). Saved in the rig
        (v8: priority 0 under autopilot: palette_settings); it stays on the page and can still be played by
        hand. Allowed under gig lock."""
        return t.exclude_palette(palette, excluded)

    @tool
    def get_fx(item: str = "", palette: str = "") -> str:
        """One Autopilot FX type's settings (v8 settings panel): priority 0-5 (0 = excluded), darkness (follow,
        exempt or 0-1 Reduced), moods, min_s / max_s, its overrides, and every editable param of its effect
        with the default and current value; Move FX (v22) size_info {kind master | override | as_before | none,
        master_m, size_m, as_before_m, approx}. Give `palette` instead for a palette tile (priority, darkness)."""
        return t.get_fx(item, palette)

    @tool
    def save_fx(item: str = "", overrides_yaml: str = "{}", palette: str = "") -> str:
        """Save an FX type's settings on the running rig, e.g. item fan, overrides_yaml
        '{priority: 4, darkness: exempt, moods: [mid, high], min_s: 20, params: {period_s: 8}}'. Only what you
        give is stored (the rest stays default); '{}' resets it. For a variant, `name` renames it. Palette tiles
        take priority and darkness. Colour FX (v12) also take palette_cycle: {cycle, lock_primary, random_pct
        0-100, every: cycle | beats | bars, every_n} (how its colour slots move through the palette) and filament:
        {rise_ms, fall_ms, warm_dim} or false (PAR lamp fades; on by default for the PAR FX). The rig default for
        cycling is save_autopilot_settings palette_cycle. Not during gig lock."""
        return t.save_fx(item, overrides_yaml, palette)

    @tool
    def set_fx_priority(item: str = "", priority: int | None = None, palette: str = "") -> str:
        """Set an FX type's (or palette's) priority 0-5: how often the Autopilot picks it (a 5 about 5x a 1;
        0 = excluded, still playable by hand). No priority = the next one 1 -> 5 -> 1 (the tile's badge)."""
        return t.set_fx_priority(item, priority, palette)

    @tool
    def set_fx_size(fx: str | list[str], size: str | float = "master") -> str:
        """v22: a Move FX's size: `master` (follows the Move FX master size; also how to undo `as_before`) or metres
        0.5-10 (an override, e.g. Ballyhoo at 4 m). Several ids at once; fx `all` = every shape Move FX (with
        master: all that don't follow it, i.e. Put all on Master). Not during gig lock."""
        return t.set_fx_size(fx, size)

    @tool
    def duplicate_fx(item: str, name: str = "") -> str:
        """Duplicate an FX type as a variant with its own settings (e.g. a slow wide Fan and a fast tight one):
        its own tile, picked as its own type, never straight after its original. Returns the new id."""
        return t.duplicate_fx(item, name)

    @tool
    def delete_fx(item: str) -> str:
        """Delete an FX variant (built-in types can't be deleted, only excluded with priority 0)."""
        return t.delete_fx(item)

    @tool
    def save_autopilot_settings(rig: str, yaml_text: str = "{}", timing: str | None = None,
                                layers: dict[str, Any] | None = None, between: dict[str, Any] | None = None) -> str:
        """Tune the autopilot for a rig (merged into its `autopilot:` block), e.g. yaml_text
        '{moods: {low: 75, mid: 45, high: 25}, palettes: [cool, ice], no_repeat: 6}'.
        timing: together (every layer changes at each look change) | staggered (a clock per layer).
        layers: {move|colour|palette|darkness: {every_s: 30 | every_looks: 1.5 | on: song|set, spread: 0-50 (%),
        locked: bool}} (a layer's schedule replaces its old one).
        between: {on, gap_s, start: first_hit|count_in, count_in, min_song_s, fade_in, fade_out, ignore: [input ids],
        activity_floor: 0-127 (softer hits aren't activity; default 20), song_start_hits: 2-16 (one input alone needs
        this many hits in 3 s to keep a song going or start one; default 4), look: {colour, move, palette, feel} |
        {scene: id}}.
        v14 head trim: yaml_text '{head_trim: {width: -40, throw: 30}}' - one pair for every moving head:
        width -100 (narrower, x0.5) ... 100 (wider, x2) and throw -100 (toward the stage) ... 100 (out to the crowd,
        3 m on a calibrated head), on the Autopilot's shape Move FX only; head limits and room
        zones still win. Refused under gig lock (the band can still trim from the app and MIDI).
        v22 Move FX master size: yaml_text '{move_master: {size_m: 2.5, default_throw_m: 5, midi_range_m: [1, 6]}}'
        - every Autopilot Move FX on Master draws S metres (circle diameter, sweep length); on its own this one
        works under gig lock (a live control)."""
        return t.save_autopilot_settings(rig, yaml_text, timing, layers, between)

    @tool
    def generate(kind: str, settings_yaml: str = "{}") -> str:
        """Generate editable scenes or shows for the running rig from the FX banks. kind: scenes
        ('{mood: low, style: ballad, palette: cool, count: 5, prefix: slow_blues}'), show
        ('{name: Opener, plan: [{section: verse, mood: low, length: 2}, {section: chorus, mood: high, length: 2}]}')
        or setlist ('{setlist: example, style: rock}': a starter show per song from its mood and bpm).
        Same seed gives the same files. Not during gig lock."""
        return t.generate(kind, settings_yaml)

    @tool
    def list_presets() -> str:
        """Presets (saved auto-show looks): id, name, tags, pick; starters are built in."""
        return t.list_presets()

    @tool
    def save_preset(name: str, yaml_text: str) -> str:
        """Save a preset: '{name: Verse blues, tags: [low], pick: {move: swim, colour: colour_fade, palette: cool,
        feel: {speed: 0.8}}}'. Use presets in show steps ({preset: id}) and setlist songs ({preset: id} or
        {presets: [ids], mood: high} to have the autopilot play only those for the song)."""
        return t.save_preset(name, yaml_text)

    @tool
    def get_alerts() -> str:
        """Alerts: what's offline or failing now and recently (time, device, message, state: active,
        dismissed, muted, snoozed, cleared), and which devices are muted for this rig. Read only."""
        return t.get_alerts()

    @tool
    def set_alert_sound(sound: str) -> str:
        """Alert sound (G11): "off", "critical" (default: beeps only for no DMX out, MAIN lost or a node offline over
        30 s) or "all" (also other alerts still bad after 10 s; never weak signal or haze duty). Works under gig lock;
        with gig lock on only critical alerts beep whatever this says."""
        return t.set_alert_sound(sound)

    @tool
    def mute_alert(device: str, on: bool = True) -> str:
        """Mute (on=True) or unmute one device's alerts for this rig: no banner, no beep (critical alerts still show).
        device: the name the alert shows (e.g. "MAIN", a receiver's MAC) or its alert id ("node:E8:F6:0A:98:EF:94")."""
        return t.mute_alert(device, on)

    @tool
    def list_inputs() -> str:
        """Named MIDI/OSC inputs (inputs.yaml): devices, each input's notes / numbers / OSC address, roles. With the
        engine running (v15): each input's `does` (the MIDI page's Does column) and the Does item ids; v16: each input's
        count_tonight, count_total (presses), last_heard_s, first_seen, and each device's layout."""
        return t.list_inputs()

    @tool
    def set_input_does(input: str, does: list) -> str:  # noqa: A002
        """v15: set everything an input does (the MIDI page's Does column), replacing what it did: Does item ids from
        list_inputs, or {id, params} for those that need a target, e.g. ['next_song', {id: flash, params: {fixtures:
        [bars]}}, {id: tempo, params: {drum: snare}}]. Tempo / count_in / tap set the input's roles; the rest are MIDI
        map entries (an input may drive several). v18: {id: send_midi, params: {messages: [{type: note|cc|pc, port:
        <MIDI out alias, e.g. HX>, channel, number, value (or "pass": the incoming velocity / value), off (cc),
        delay_ms 0-2000}, ...]}} sends up to 16 messages out on press (offs on release); it works under gig lock,
        editing doesn't. Refused under gig lock."""
        return t.set_input_does(input, does)

    @tool
    def save_input(device_id: str, name: str, value_yaml: str, device_info_yaml: str = "") -> str:
        """Add or change a named input in a device (made if new), e.g. device_id 'td25', name 'kick',
        value_yaml '{name: Kick, type: note, notes: [35], roles: [kick, activity]}'. Every MIDI map
        entry that names the input follows. Types: note (notes: [...]), program_change / control_change
        (number), osc (address). Optional: channel (1-16 or any), port, velocity [lo, hi], shared, colour,
        activity_floor (G2: 0-127, softer hits aren't activity for between songs / energy; default the Autopilot's).
        device_info_yaml names a new device: '{name: TD-25 drums, port: TD-25, channel: 10}' (v16: also layout grid |
        pedal_board | drum_kit, how the MIDI page lays out its tiles). device_id is required."""
        return t.save_input(device_id, name, value_yaml, device_info_yaml)

    @tool
    def rename_input(name: str, new_name: str) -> str:
        """Rename a named input; every file that uses it is updated in the same change."""
        return t.rename_input(name, new_name)

    @tool
    def list_points() -> str:
        """v26: the show-wide stage points (every rig uses them): name, x / y / z in metres, tags, fine offsets,
        fallback angles and where each head aims (pose / approximate / fallback); the zones (with type), safe park
        and warnings (a point inside a zone). The reference for aiming heads in scenes (`position: <point>`)."""
        return t.list_points()

    @tool
    def save_point(rig: str, name: str, value_yaml: str) -> str:
        """Add or replace a show-wide point (v26: every rig shares it; `rig` only picks whose head limits are checked),
        e.g. '{name: Lead singer, x: 0, y: 1.0, z: 1.6, tags: [band], fallback: {mh_a: {pan: 0.45, tilt: 0.4}},
        fine: {mh_b: {pan: 0.003, tilt: 0}}}' (metres from front-centre at floor level; x left -> right, y downstage
        -> upstage, z up). A head with a pose solves its own aim to x / y / z and adds `fine`; one without uses
        `fallback`. The old '{description, at: [x, y, z], heads: {...}}' still works (heads -> fallback). A head
        outside its head limits is refused (rule 8)."""
        return t.save_point(rig, name, value_yaml)

    @tool
    def starter_points() -> str:
        """v26: add the starter points made from the stage size (Front L / C / R, Kit (Callen), Jamie, Chris, Stew,
        Glen, Audience L / R, Ceiling); ones already there are left alone. Not under gig lock."""
        return t.starter_points()

    @tool
    def test_point(name: str) -> str:
        """v26: every moving head to a point now (its own aim, or its fallback angles), held like the Heads page
        (release_positions lets go). Not under gig lock or while a show runs;
        with the Autopilot on only these heads are held (they let go on Next look or after hold_release_s)."""
        return t.test_point(name)

    @tool
    def migrate_points() -> str:
        """v26 (read-only): the report of moving every rig's points and room zones into the show-wide points.yaml
        (edge points -> head limits, the Audience zone, safe park), or a preview of it when it hasn't run yet (it runs
        when the app starts)."""
        return t.migrate_points()

    @tool
    def aim(fixture: str, x: float, y: float, z: float = 0.0) -> str:
        """v9: point calibrated moving heads (a fixture, a group or 'all') at a spot in metres now (x left -> right,
        y downstage -> upstage, z up from the stage floor). Held like the Heads page (release_positions lets go).
        Heads that aren't calibrated don't move. Not under gig lock or while a show runs; with the Autopilot on
        only these heads are held."""
        return t.aim(fixture, x, y, z)

    @tool
    def follow(x: float | None = None, y: float | None = None, z: float = 0.0) -> str:
        """v9: where the Follow Move FX's heads go (metres: x left -> right, y downstage -> upstage, z up), e.g. the
        singer's spot; leave x / y out to send them back along their path through the stage points. Only while a
        look with Follow plays; not under gig lock."""
        return t.follow(x, y, z)

    @tool
    def list_room_zones() -> str:
        """Room zones (rule 8; v26: show-wide, points.yaml): boxes in the room (metres) with a type - keep_out (no
        moving head's beam passes through, e.g. the audience at eye height), black (colour off instead), allowed
        (beams stay inside). And whether safe park is on."""
        return t.room_zones()

    @tool
    def save_room_zone(zone_yaml: str, old_name: str = "") -> str:
        """Add or replace a show-wide room zone, e.g. '{name: Audience eyes, type: keep_out, x: [-5, 5], y: [-10, 0],
        z: [1.0, 2.0]}' (metres: x left -> right, y downstage -> upstage from the stage edge, z up; type keep_out |
        black (colour off instead of steering round) | allowed (beams stay inside)). Only calibrated heads are
        guarded. Not under gig lock."""
        import yaml

        return t.calibration("room_zone", zone=yaml.safe_load(zone_yaml), old_name=old_name or None)

    @tool
    def delete_room_zone(name: str) -> str:
        """Delete a room zone by name."""
        return t.calibration("room_zone_delete", name=name)

    @tool
    def convert_point(name: str) -> str:
        """v9: turn a head point into a stage point: where the calibrated heads' beams for it meet (shows how far
        apart they were). The per-head values stay for heads that aren't calibrated."""
        return t.point_action("convert", name)

    @tool
    def point_from_beam(name: str, fixture: str, height: float = 0.0) -> str:
        """v9: save a stage point where a calibrated head's beam (as it's held now) meets the floor, or a level
        `height` metres up (e.g. 1.6 for a singer's face)."""
        return t.point_action("from_beam", name, fixture=fixture, height=height)

    @tool
    def validate_scene(scene_yaml: str) -> str:
        """Check a scene (YAML) against the fixtures, palettes and hard rules without saving it."""
        return t.validate_scene(scene_yaml)

    @tool
    def save_item(kind: str, name: str, yaml_text: str) -> str:
        """Create or replace a scene, show, setlist, rig, look or MIDI map from YAML. The whole show folder is
        re-checked first; anything that breaks a rule or a reference is rejected with the reason. The old file
        is kept in backups. name: lower case letters, digits, _ or -."""
        return t.save(kind, name, yaml_text)

    @tool
    def duplicate_item(kind: str, source: str, new_name: str) -> str:
        """Copy a scene/show/setlist/rig to a new name."""
        return t.duplicate(kind, source, new_name)

    @tool
    def delete_item(kind: str, name: str) -> str:
        """Delete a scene/show/setlist/rig/look. Refused if something still uses it (a show, setlist or MIDI map)."""
        return t.delete(kind, name)

    @tool
    def save_palette_entry(section: str, name: str, value_yaml: str) -> str:
        """Add or change one palette entry. section: colours, gobos or palettes. value_yaml e.g. '"#ff3300"'
        for a colour, or '{name: Warm, tags: [warm], moods: [low, mid], colours: [amber, "#ff4000"]}' for a
        palette (moods = which Autopilot moods it plays in; default all three). (Head positions are points in
        the rig file: use save_point.)"""
        return t.save_entry("palettes", section, name, value_yaml)

    @tool
    def set_palette_moods(palettes: list[str], moods: list[str]) -> str:
        """Which Autopilot moods (low, mid, high) palettes play in, e.g. palettes ["par_pub", "warm"], moods
        ["low", "mid"]. The Autopilot only picks palettes enabled for the current mood (if none are, it plays any
        and warns). Built-ins are copied into palettes.yaml. Refused under gig lock."""
        return t.set_palette_moods(palettes, moods)

    @tool
    def set_fx_moods(fx: list[str], moods: list[str]) -> str:
        """v22: which Autopilot sets (low, mid, high) Move FX / Colour FX (and their variants) play in - the L / M / H
        letters on their tiles, the same setting as save_fx moods. e.g. fx ["ballyhoo"], moods ["mid"]. moods [] =
        never picked. If a set ends up with no Move FX (or Colour FX) on, the Autopilot plays any of that bank and
        warns. Refused under gig lock."""
        return t.set_fx_moods(fx, moods)

    @tool
    def delete_palette_entry(section: str, name: str) -> str:
        """Remove a palette entry (refused if a scene or show still uses it)."""
        return t.save_entry("palettes", section, name, None)

    @tool
    def save_fixture_type(key: str, yaml_text: str) -> str:
        """Add or change a fixture type (channel map), e.g. from a fixture manual. Channel roles: dimmer, red,
        green, blue, white, amber, uv, pan, tilt, pt_speed (invert: true if 0 = fastest), colour_wheel, gobo,
        strobe (default = shutter open value), zoom, focus, frost, prism, haze, fixed (default value); add
        `<role>_fine` after dimmer/pan/tilt/zoom/focus for 16-bit; `invert: true` on pan/tilt/zoom/focus/frost.
        Optional: colour_mix: auto (mix colours for the fixture's emitters; the default for new types),
        wheel: {name: {value, colour: "#rrggbb"}}, gobos: {name: value}, sub: head|bar|wash|kick. v13 (3D view):
        size_m: [w, d, h], beam_deg, lens: spot|wash|pixel, move_speed: {pan_s, tilt_s}.
        Set verified: false until it's checked on the real fixture."""
        return t.save_entry("fixtures", "types", key, yaml_text)

    @tool
    def save_fixture(yaml_text: str) -> str:
        """Add or replace one patched fixture: {id, type, address, universe, groups}. Needs an engine restart.
        v14: a moving head may also take mount (upright | hung | side_l | side_r - what the beam match uses; changing
        it clears a calibration made for another mount) and facing (degrees the front of the base faces, 0 = the
        audience); {id, mount, facing} alone changes only those."""
        return t.save_fixture(yaml_text)

    @tool
    def list_backups() -> str:
        """Recent changes with the files each one backed up."""
        return t.list_backups()

    @tool
    def restore_backup(backup: str, file: str) -> str:
        """Put one file back as it was before a change (e.g. backup '2026-11-26_201500', file 'scenes/opera.yaml')."""
        return t.restore_backup(backup, file)

    @tool
    def undo_last_change() -> str:
        """Undo your own last change to the show files (changes made at the laptop are never touched).
        Refused if the files have changed since; then use restore_backup."""
        return t.undo_last_change()

    @tool
    def now_playing() -> str:
        """What's running: show/set/song, MASTER, blackout, masters, haze (mode, output, settings, preset),
        gig lock; v27 standby, standby_slot, standby_name, standby_scene, standby_for_s, drum_suspended. Engine must
        be running."""
        return t.now_playing()

    @tool
    def preview_scene(scene: str, seconds: float = 10, step: int = 0) -> str:
        """Play a scene on the rig for a few seconds, then go back to what was running. `scene` is a saved
        scene name or a whole scene as YAML (to try before saving). step: hold a step scene on that step
        (1 = first). Not allowed during gig lock."""
        return t.preview_scene(scene, seconds, step)

    @tool
    def add_step(scene: str, step_yaml: str, at: int = 0) -> str:
        """Add one step to a saved step scene without rewriting it: '{name: Chorus hit, set: {bars:
        {colour: red}, "bars:px1,8": {colour: white}, movers: {position: drum_kit}}, step_s: 2}'. at = place
        (1 = first; default the end). Pixel selectors (bar_1:px1-4, bars:odd) are colour only. Validated
        and backed up; not during gig lock."""
        return t.add_step(scene, step_yaml, at)

    @tool
    def update_step(scene: str, step: str, set_yaml: str = "", timing_yaml: str = "", replace: bool = False) -> str:
        """Change one step (number, 1 = first, or its name). set_yaml is merged per light/group into the step's
        set: ('{bars: {colour: blue}, wash_l: null}' - null takes a light out of the step so it tracks the
        one before); replace=true swaps the whole set:. timing_yaml: '{step_s: 1.5, fade_s: 0.3, move: lit,
        name: Verse}' (null clears a step's own value)."""
        return t.update_step(scene, step, set_yaml, timing_yaml, replace)

    @tool
    def move_step(scene: str, step: str, to: int) -> str:
        """Move one step (number or name) to place `to` (1 = first)."""
        return t.move_step(scene, step, to)

    @tool
    def delete_step(scene: str, step: str) -> str:
        """Delete one step (number or name). A step scene keeps at least one step."""
        return t.delete_step(scene, step)

    @tool
    def list_head_zones() -> str:
        """Head exclusion zones per rig (v7, rule 8): rectangles / ellipses in % of a head's pan / tilt range it
        must never point into; `black: true` = colour off inside instead of being held at the edge."""
        return t.list_head_zones()

    @tool
    def save_head_zone(rig: str, head: str, zone_yaml: str, scope: str = "head", old_name: str = "") -> str:
        """Add or replace an exclusion zone on a moving head (by name; old_name renames). zone_yaml e.g.
        '{name: Mirror, shape: rect, pan: [40, 55], tilt: [10, 30]}' or
        '{name: Front row, shape: ellipse, centre: [50, 80], radius: [20, 8], black: true}' (all %).
        scope: head (this one), type (every head of the same type in the rig) or all (every moving head); a
        zone dict may also carry `scope: type | all` (v10), kept in the rig so heads added later get it too.
        Not under gig lock."""
        return t.save_head_zone(rig, head, zone_yaml, scope, old_name)

    @tool
    def set_head_limits(fixture: str, pan: list[float] | None = None, tilt: list[float] | None = None,
                        rig: str = "") -> str:
        """A moving head's pan / tilt limits in % of its range, e.g. pan [10, 90], tilt [5, 60] (an axis left
        out keeps its limits; [0, 100] on both clears them). The head never goes outside them (rule 8).
        Also on the Heads page (sliders under each pad). Not under gig lock. Default: the running rig."""
        return t.set_head_limits(fixture, pan, tilt, rig)

    # ------------------------------------------------------------------ v10 intensity curves

    @tool
    def list_curves() -> str:
        """Every fixture type's light curve (what the fixture does with DMX), output curve (what the software
        sends; on the type since v15), minimum on, 16-bit status and the 8-bit + curve warning."""
        return t.list_curves()

    @tool
    def set_curve(type: str, which: str, curve: str = "", points: list[float] | None = None) -> str:  # noqa: A002
        """Set a fixture type's curve. which: light | output. curve: linear | square | log | s_curve (log is output
        only), or points = 2-11 values in % at evenly spaced levels (custom). v15: on the type, the same in every
        rig. Linear output sends exactly what v9 sent. Refused under gig lock."""
        return t.set_curve(type, which, points if points else curve)

    @tool
    def set_min_on(type: str, value: float) -> str:  # noqa: A002
        """A fixture type's minimum on, 0-50 %: a level below it is sent as 0, so fades end at true black."""
        return t.set_min_on(type, value)

    @tool
    def set_fixture_look(fixture: str = "", type: str = "", size: float | None = None, shape: str = "") -> str:  # noqa: A002
        """How lights are drawn on the layout (Layout page, Stage view, simulator): size 0.5-3 (x) and shape
        square | circle, for a light / group (this rig) or a fixture type's default ('default' clears). Bars scale as
        a whole; the shape applies to each segment. Display only. Refused under gig lock."""
        return t.set_fixture_look(fixture or None, type, size, shape)

    @tool
    def fade_test(fixture: str = "", type: str = "", mode: str = "ramp", seconds: float = 8.0) -> str:  # noqa: A002
        """Fade test on a fixture or every fixture of a type: mode ramp (0 -> 100 -> 0 % over seconds, repeating)
        or steps (10 / 25 / 50 / 75 / 100 %), white, the rest off (MASTER must be on); mode stop ends it. Show
        stopped, not under gig lock."""
        if mode == "stop":
            return t.fade_test(action="stop")
        return t.fade_test(action="start", fixture=fixture or None, type=type or None, mode=mode, seconds=seconds)

    @tool
    def match_start(type: str) -> str:  # noqa: A002
        """Match wizard: light one fixture of the type at 10 % (then 25 / 50 / 75 %) so the person can match the
        on-screen swatch to the real light. Show stopped, not under gig lock."""
        return t.match("start", type=type)

    @tool
    def match_set(step: int, value: float = 0.0, next: bool = True, skip: bool = False) -> str:  # noqa: A002
        """The person's match at a step (0-3): the light they matched in % (0-100); next moves on to the next step.
        skip = leave this step out of the fit (e.g. the light can't be seen at that level) and move on."""
        if skip:
            return t.match("skip", step=step)
        return t.match("set", step=step, value=max(0.0, min(100.0, value)) / 100, next=next)

    @tool
    def match_save() -> str:
        """Fit the type's light curve from the matches and save it (the previous curve is kept for Undo)."""
        return t.match("save")

    @tool
    def calibration_status() -> str:
        """v9 moving-head calibration (five steps, v26.1): stage size, tape marks, aims taken, solved and saved heads
        (position, mount, error in cm), and why it's blocked if it is (gig lock, a show or the Autopilot running)."""
        return t.calibration("status")

    @tool
    def calibration_start(width: float, depth: float, standard: bool = True, m5: bool = False,
                          marks_yaml: str = "") -> str:
        """Start calibrating: stage width / depth in metres and the tape marks. standard = the 2 m square 1 m
        downstage (M1 front-left, M2 front-right, M3 back-right, M4 back-left; m5 adds one at the back centre);
        or marks_yaml e.g. '{M1: [-3, 0.5, 0], M2: [3, 0.5, 0], ...}' (x left -> right, y downstage -> upstage,
        z up, metres from front-centre at floor level). Marks that move drop the aims taken at them."""
        t.calibration("stage", width=width, depth=depth)
        if marks_yaml:
            import yaml

            return t.calibration("marks", marks=yaml.safe_load(marks_yaml))
        return t.calibration("marks", standard=standard, m5=m5)

    @tool
    def calibration_aim(fixture: str, mark: str, pan: float | None = None, tilt: float | None = None,
                        skip: bool = False) -> str:
        """Store where a moving head points as aimed at a tape mark: its held position (move it with the Heads
        page pad first), or pan / tilt 0-1 given here. skip = forget that aim (a mark the head can't reach)."""
        if skip:
            return t.calibration("skip", fixture=fixture, mark=mark)
        if pan is None or tilt is None:
            t.calibration("select", fixture=fixture)
        return t.calibration("aim", fixture=fixture, mark=mark, pan=pan, tilt=tilt)

    @tool
    def calibration_solve(refine: bool | None = None, check_mark: str = "") -> str:
        """Work out each aimed head's position and mount from its aims (3+ marks). refine: also measure tilt zero
        and the pan / tilt ranges (needs 6+ marks spread wide, one 1 m+ up; default = when the marks allow it).
        check_mark: then send every calibrated head to that mark: their beams should meet on it."""
        out = t.calibration("solve", refine=refine)
        if check_mark:
            out = t.calibration("check", mark=check_mark)
        return out

    @tool
    def calibration_save() -> str:
        """Keep the solved calibration in the rig file (the previous one stays in the backups)."""
        return t.calibration("save")

    @tool
    def calibration_quick(action: str, fixture: str = "", mark: str = "", pan: float | None = None,
                          tilt: float | None = None) -> str:
        """Quick re-cal (same rig on the same stands / truss, new room): action aim {fixture, mark} for 2 marks
        (pan / tilt 0-1, or the head's held position), then solve (shows how far the rig moved and turned), then
        save."""
        if action not in ("aim", "solve", "save"):
            return "action: aim, solve or save"
        return t.calibration(f"quick_{action}", fixture=fixture or None, mark=mark or None, pan=pan, tilt=tilt)

    # v14 two-mark beam match (names kept apart from the v10 light-curve match_start / match_set / match_save)
    @tool
    def beam_match_start(head: str) -> str:
        """Two-mark beam match: light this moving head (white) and hold it, so it can be jogged onto a spot. Needs
        its mount set first (save_fixture {id, mount}); show stopped, Autopilot off, not under gig lock."""
        return t.beam_match("beam_match_start", head)

    @tool
    def beam_match_set(head: str, mark: int, at: list[float], pan: float | None = None, tilt: float | None = None) -> str:
        """Mark 1, 2 (or 3): the spot in metres [x, y, z] (stage frame) the real beam is on now; takes the head's
        held pan / tilt (or pan / tilt 0-1 given). Marks 1.5 m+ apart, not in line with the head, and the head must
        turn and tilt between them (refused with the reason)."""
        return t.beam_match("beam_match_set", head, mark=mark, at=at, pan=pan, tilt=tilt)

    @tool
    def beam_match_solve(head: str) -> str:
        """Solve the head's facing, tilt zero and pan / tilt invert from its marks (position as measured, mount as
        set). Returns the miss per mark in cm (15 or under = good) and whether a third mark is needed."""
        return t.beam_match("beam_match_solve", head)

    @tool
    def beam_match_test(head: str, at: list[float]) -> str:
        """Point the head at a spot [x, y, z] m with the solved (unsaved) pose, to check it on the real light."""
        return t.beam_match("beam_match_test", head, at=at)

    @tool
    def beam_match_save(head: str) -> str:
        """Save the solved pose as the head's calibration (source: match), backed up. Not under gig lock."""
        return t.beam_match("beam_match_save", head)

    @tool
    def beam_match_cancel() -> str:
        """Stop a beam match and release the head."""
        return t.beam_match("beam_match_cancel", "")

    # v22 Axis set
    @tool
    def axis_set_start(head: str, from_: str | None = None) -> str:
        """Axis set: light this moving head (white) and hold it, to jog onto its axes (head_jog). Needs its mount and
        measured place (head_setup_place). from_ 'pose' on a head with a saved pose: the saved pose stands in for
        every axis, so re-touch only the one that's off (e.g. Y), then axis_set_solve, test_point / axis_set_test
        (they use the unsaved solve), axis_set_save; the save reports the change in degrees and cm. from_ 'stand'
        keeps a stand's pan direction (Z + one sideways touch). Show stopped, Autopilot off, no gig lock."""
        return t.axis_set("axis_set_start", head, **({"from": from_} if from_ else {}))

    @tool
    def axis_set_touch(head: str, axis: str, ref: str | None = None, pan: float | None = None,
                       tilt: float | None = None) -> str:
        """Set one axis from where the head points now (its output pan / tilt after head limits and zones; or move
        it to pan / tilt 0-1 first): axis z, x, y (side mounts: z, y, down). x is stage LEFT (the audience's right);
        x / y can be anywhere along the axis's line (wall or floor line), so ref can be left out."""
        return t.axis_set("axis_set_touch", head, axis=axis, ref=ref, pan=pan, tilt=tilt)

    @tool
    def axis_set_solve(head: str) -> str:
        """Solve the head's facing, tilt zero and pan direction from its touches. Returns the error per touch in
        degrees and cm (over 2 degrees = re-touch that axis) and any warnings."""
        return t.axis_set("axis_set_solve", head)

    @tool
    def axis_set_test(head: str, at: list[float]) -> str:
        """Point the head at a spot [x, y, z] m with the solved (unsaved) pose, to check it on the real light."""
        return t.axis_set("axis_set_test", head, at=at)

    @tool
    def axis_set_check_front(head: str) -> str:
        """Point the head at front centre, stage floor (0, 0, 0) with the solved (unsaved) pose: the spot should land
        on the centre mark. Then axis_set_save."""
        return t.axis_set("axis_set_check_front", head)

    @tool
    def axis_set_save(head: str) -> str:
        """Save the solved pose as the head's calibration (source: axis), backed up. Not under gig lock."""
        return t.axis_set("axis_set_save", head)

    @tool
    def axis_set_copy_pair(head: str, to: str, how: str = "") -> str:
        """Copy this head's pose (solved, else saved) onto its partner head at the partner's own 3D place, saved as
        Approximate (source: approx) until the partner is touched itself. how: mirrored (the pair is mounted as mirror
        images: pan runs the other way) or same (hung the same way round: same rotation and pan direction). Left out,
        it's read from the two heads' mount and facing, and refused when they don't say - ask the person."""
        return t.axis_set("axis_set_copy_pair", head, to=to, how=how or None)

    @tool
    def clear_calibration(heads: list[str] | None = None, keep_position: bool = True, dry_run: bool = True) -> str:
        """Clear moving heads' poses (heads, or all when left out) so they go back to head angles. dry_run (the
        default) only lists what goes and what is affected - including room zones that stop protecting those heads;
        tell the person, then call again with dry_run false. keep_position false (all heads only) also clears 3D
        places and mounts. Backed up; not under gig lock."""
        return t.clear_calibration(heads or "all", keep_position, dry_run)

    # v22 stand presets
    @tool
    def list_stands() -> str:
        """Stand presets on this laptop and in the show (type, mount, place, facing), and which heads use them."""
        return t.stands("list")

    @tool
    def save_stand(name: str, head: str) -> str:
        """Save a posed head's place, facing, mount and pose as a stand preset (this laptop, plus a copy in the
        show). The head needs a pose (Axis set, Beam match or the wizard). Not under gig lock."""
        return t.stands("save_stand", name=name, fixture=head)

    @tool
    def apply_stand(head: str, stand: str) -> str:
        """Put a stand preset on a head: place, facing, mount and pose, badged Approximate until re-touched
        (axis_set_start {head, from_: stand}, then touch Z and X). Not under gig lock."""
        return t.stands("apply_stand", fixture=head, stand=stand)

    @tool
    def rename_stand(name: str, new_name: str) -> str:
        """Rename a stand preset (heads set from it follow)."""
        return t.stands("rename_stand", name=name, new_name=new_name)

    @tool
    def delete_stand(name: str) -> str:
        """Delete a stand preset from this laptop and the show; heads set from it keep their pose."""
        return t.stands("delete_stand", name=name)

    @tool
    def axis_set_cancel() -> str:
        """Stop an Axis set, forget its touches and release the head."""
        return t.axis_set("axis_set_cancel", "")

    # #107 head setup over MCP
    @tool
    def setup_status() -> str:
        """The open head setup, as the 3D card shows it: the Axis set (head, touches, which axes the saved pose stands
        in for, still to touch, can_solve, the pending solve with error per touch in degrees / cm and its change from
        the saved pose, the pad readout, held pan / tilt) or Beam match, plus the last save. Use it to pick up a setup
        started in the app, or to check before solving."""
        return t.setup_status()

    @tool
    def head_jog(head: str, pan: int = 0, tilt: int = 0, step: str = "coarse", to_pan: float | None = None,
                 to_tilt: float | None = None, to_dmx: dict | None = None) -> str:
        """Move the head being set up (Axis set or Beam match open on it). pan / tilt: whole steps, + or -, of `step`
        coarse (one coarse DMX byte) or fine (one fine byte on a 16-bit head). Or go to to_pan / to_tilt (0-1) or
        to_dmx {pan: [coarse, fine], tilt: [coarse, fine]} as on the wire. Returns the pad readout: DMX, degrees from
        centre, LIMITED when head limits / zones hold it back (rule 8), held. "Left a bit": a few coarse pan steps,
        then fine ones; check by eye with the person before axis_set_touch."""
        return t.head_jog(head, pan, tilt, step, to_pan, to_tilt, to_dmx)

    @tool
    def head_setup_place(head: str, x: float | None = None, y: float | None = None, z: float | None = None,
                         mount: str = "", stand: str = "") -> str:
        """The wizard's Place and Mount steps: the head's measured place in metres (x left -> right as the audience
        sees it, y from the stage front, z height of the yoke) and mount (upright, hung, side_l, side_r), or a stand
        preset. Changing a calibrated head's mount means re-touching it. Not under gig lock."""
        return t.head_setup_place(head, x, y, z, mount, stand)

    @tool
    def edit_head_pose(head: str, facing: float | None = None, tilt_zero: float | None = None, pan_invert: bool = False,
                       tilt_invert: bool = False) -> str:
        """Change one thing on a head's saved pose: facing (degrees, 0 = to the audience, + = turned stage right),
        tilt_zero (0-1 of the tilt channel where the beam runs along the yoke), pan_invert ("pan is backwards") or
        tilt_invert. Backed up (undo_last_change puts it back); badged Approximate (source edited) until re-touched.
        Not under gig lock."""
        return t.edit_head_pose(head, facing, tilt_zero, pan_invert, tilt_invert)

    @tool
    def delete_head_zone(rig: str, head: str, name: str, scope: str = "head") -> str:
        """Delete an exclusion zone from a head (scope type: from every head of its type; all: every head)."""
        return t.delete_head_zone(rig, head, name, scope)

    @tool
    def get_view3d(rig: str = "") -> str:
        """The 3D view's data (v13): stage size, room (ceiling, walls), every light's 3D place in metres (stage
        frame: origin front-centre at floor level, x left -> right as the audience sees it, y downstage -> upstage,
        z up) with confirmed / seeded / calibrated / approximate flags, props, fixture type figures (size_m,
        beam_deg, lens, move_speed; `defaults` = guessed by kind) and whether a 3D window is open."""
        return t.get_view3d(rig)

    @tool
    def set_place3d(positions: dict, confirm: bool = False, rig: str = "") -> str:
        """Set lights' true 3D places: {fixture: {at: [x, y, z] m, pose: floor|stand|standing|flat|hung|upright|kick,
        face: degrees (0 = to the audience, + = turned stage right), tilt: degrees up, flip: true for a pixel bar that's
        upside down / reversed in the room (3D picture only; the layout's reverse flag is what effects use)}}; null
        removes one (back to seeded). confirm=True marks every light confirmed. A calibrated head keeps its
        calibration pose. Only the 3D view uses this (spatial effects keep the 2D layout). Refused under gig lock."""
        return t.set_place3d(positions, confirm, rig)

    @tool
    def save_prop(prop: dict, rig: str = "") -> str:
        """A 3D prop that catches light (by name, replaced if it exists): {name, kind: box|cylinder|person|kit|amp|mic,
        at: [x, y, z] m, size: [w, d, h] m, face}. Refused under gig lock."""
        return t.save_prop(prop, rig)

    @tool
    def delete_prop(name: str, rig: str = "") -> str:
        """Delete a 3D prop by name. Refused under gig lock."""
        return t.delete_prop(name, rig)

    @tool
    def set_room(changes: dict, rig: str = "") -> str:
        """The stage and 3D room: {stage_width: m, stage_depth: m (the stage plan's size, one source with Layout;
        each kept separately, lights never move), width: m (the room's own width, at least the stage's; null = stage
        + 2 m), ceiling: m, walls: back|back+sides|none, kick_logo: file in the show folder}. Refused under gig lock."""
        return t.set_room(changes, rig)

    @tool
    def open_3d(camera: str = "") -> str:
        """Open (or focus) the 3D view window on the lighting laptop (desktop app only), optionally at a camera
        preset: audience, front, top, side, drummer. Allowed under gig lock (it only shows)."""
        return t.open_3d(camera)

    @tool
    def snapshot_3d(camera: str = "", width: int = 1280, height: int = 720):
        """A PNG of the current look as the open 3D window draws it (camera preset audience / front / top / side /
        drummer, or the window's own view), to check a look by eye. Needs a 3D window open (open_3d first)."""
        from mcp.server.mcpserver import Image

        return Image(data=t.snapshot_3d(camera, width, height), format="png")

    @tool
    def set_haze(action: str = "", settings_yaml: str = "", preset: str = "") -> str:
        """Haze: action off, manual, pulse (Auto), toggle, more, less, next or prev ('' to leave it); preset = an
        Auto preset's name (e.g. Small pub: its pulse level / on-time / interval, Auto stays on).
        With settings_yaml, also tune the haze controller and save it to the running rig: '{level: 41,
        pulse_level: 30, pulse_on_s: 1, pulse_every_s: 61, start_delay_s: 0, boost_level: 100,
        boost_s: 0, boost_cooldown_s: 20, max_on_s: 60, rest_s: 30, min_gap_s: 0, warm_up_s: 0, auto_off_min: 120,
        pause_between: false, pause_blackout: false, machine: haze, min_useful: 0,
        default_mode: off, presets: [{name: Small pub, pulse_level: 25, pulse_on_s: 2, pulse_every_s: 240}]}'
        (levels %; variation_pct / mood_link / mood_every were removed 20/12/2026 and are refused). An Auto pulse
        (or preset) on for half its interval or more is refused
        unless the settings carry confirm_long_pulse: true - ask the band first. G1 (2-ch machines such as the Antari
        Z-350): fan: {mode: fixed | follow | pulse, level: 40, min: 20, run_on_s: 5, idle: 20} (levels %; idle empty =
        the machine's minimum, the fan is never forced off); now_playing haze shows fan_pct, machine_type, machine_mode.
        Not during gig lock. Scenes and shows never set haze (rule 5)."""
        out = []
        if settings_yaml.strip():
            out.append(t.save_haze_settings(settings_yaml))
        if preset:
            out.append(t.set_haze("preset", preset))
        if action:
            out.append(t.set_haze(action))
        return "; ".join(out) or "nothing to do: give an action or settings"

    @tool
    def set_haze_machine(type_key: str = "", mode: str = "", fixture: str = "") -> str:
        """G1: the haze machine's fixture type and channels. type_key: a haze type in the show or a built-in
        (antari_z350: the Antari Z-350, haze + fan; added to fixtures.yaml when picked); mode: 1ch (haze output only)
        or 2ch (haze + fan: the next DMX channel must be free, an overlap is refused naming the light). fixture: the
        haze fixture (default the rig's machine). Backed up; not during gig lock. Rule 5 still holds."""
        return t.set_haze_machine(type_key, mode, fixture)

    @tool
    def save_haze_settings(settings_yaml: str, rig: str = "") -> str:
        """Tune the haze controller (same settings as set_haze) for a rig without changing the mode."""
        return t.save_haze_settings(settings_yaml, rig)

    @tool
    def get_layout(rig: str = "") -> str:
        """Where every light sits on the stage plan: {x, y, z, rot} per fixture (x, y in 25 cm cells from the
        top left, back of the stage at the top; rot degrees, 0 = facing the audience), the stage size, and
        lights in the same place or touching. Spatial effects use these places. `centre` (v8) is where the stage
        centrelines are ({x, y} cells; set: false = the middle of the lights). Default: the running rig."""
        return t.get_layout(rig)

    @tool
    def set_layout(positions_yaml: str, rig: str = "") -> str:
        """Place one or many lights: '{par_1: {x: 4, y: 2}, par_4: {x: 30, y: 2, rot: 90}, bar_2: {reverse: true}}'.
        Only the lights named change; a partial place (just rot) keeps the rest. z = height in metres.
        v8: 'centre: {x: 12, y: 6}' moves the stage centrelines (centre-out effects, Split sides, left / right
        looks); 'centre: null' puts them back in the middle of the lights.
        Validated and backed up; not during gig lock. Default: the running rig."""
        return t.set_layout(positions_yaml, rig)

    @tool
    def save_layout_position(fixture: str, x: float, y: float, rot: float = 0, rig: str = "") -> str:
        """Place one light (same as set_layout with one entry)."""
        return t.set_layout(yaml.safe_dump({fixture: {"x": x, "y": y, "rot": rot}}), rig)

    @tool
    def list_outputs() -> str:
        """The routing table: which universe goes out which interface (USB DMX, Art-Net/sACN, the 0.05 node
        link, each wireless node), with state, fps, frames, errors, last frame age and whether the last frame
        sent was all zeros. Plus routing problems (a universe with lights but no output, an output with no
        lights, an output with no universe: given). Open DMX rows add `timing`: break method, target and
        measured break / MAB / fps / write time / jitter, and warnings. Use it first when the software runs
        but the rig is dark."""
        return t.list_outputs()

    @tool
    def set_output(index: int, driver: str = "", port: str = "", universe: int | None = None, mac: str = "",
                   alias: str = "", break_method: str = "", break_us: float | None = None, mab_us: float | None = None,
                   fps: float | None = None, channels: str = "") -> str:
        """Change output `index` (from list_outputs; -1 adds one): driver (usb_dmx_open, usb_dmx_pro, node,
        artnet, sacn), port (COM3), universe (0-15), alias (e.g. Stage DMX). With mac: set a wireless node's
        universe instead. Open DMX (usb_dmx_open) timing: break_method (auto, d2xx, serial_break, baud_drop),
        break_us 88-1000 (176), mab_us 8-100 (12), fps 1-44 (40), channels 24-512 or 'patched' (512).
        Not during gig lock. Applied live: the outputs are rebuilt between frames."""
        return t.set_output(index, driver, port, universe, mac, alias, break_method, break_us, mab_us, fps, channels)

    @tool
    def run_test_pattern(pattern: str, universe: int | None = None, output: int | None = None, fixture: str = "",
                         channel: int | None = None, value: int | None = None, dwell_s: float | None = None,
                         timeout_s: float | None = None, patched_only: bool = False, role: str = "") -> str:
        """DMX test pattern straight to a universe (or one interface: output = index from list_outputs),
        bypassing scenes, autopilot, Override, grand master and MASTER. Head limits still apply; haze stays 0.
        pattern: all_full (lights at full, strobe off; patched_only leaves unpatched channels 0), chase (one
        light at a time, dwell_s, default 2), find (fixture flashes at 1 Hz, heads nod), ramp (channel 1-512, or
        fixture + role e.g. red: 0-255-0, or held at value), keep_alive (fixed frame at value, default 0: do the
        lights stay in DMX mode?). Stops after timeout_s (default 60). Gig lock: keep_alive only. Tell the
        band before lighting the rig."""
        return t.run_test_pattern(pattern, universe, output, fixture, channel, value, dwell_s, timeout_s,
                                  patched_only, role)

    @tool
    def fault_find(action: str = "start", answer: str = "", fixture: str = "") -> str:
        """"Rig not responding" guided fault-find, the same steps as the Monitor page wizard, so you can walk
        Glen through it in chat. action: start (runs the interface checks; stops on a fail with its fix),
        answer (answer = yes / no to "lights in auto / sound mode?", a fixture id when asked which light is
        dark, pass / fail / skip for each step, back to undo the last answer, or restart), test (starts the
        current step's test pattern or cycle test; tell the band first), status. Each reply: the instruction,
        allowed answers, the test, and at the end the outcome and a summary (also logged). Pass = that fixed
        it; fail = next likely cause; skip = move on without counting it as a fail."""
        return t.fault_find(action, answer, fixture)

    @tool
    def check_outputs() -> str:
        """Checklist per USB DMX (Open) interface, run now: driver (VCP COM port vs D2XX), FTDI latency timer
        (amber over 1 ms), port opened exclusively (red when another program - Daslight, QLC+, FreeStyler -
        holds it), 250k 8N2, USB selective suspend, measured timing. Each check pass / warn / fail / unknown
        with fix text. Use it early when the rig is dark but frames are counting."""
        return t.check_outputs()

    @tool
    def test_output_methods(output: int, save_step: int = 0) -> str:
        """Break-method cycle test on a USB DMX (Open) output (index from list_outputs): runs "all full" on it
        while it steps through each break method (D2XX if installed, serial break, baud drop, long 500 µs
        break), 5 s each. Tell the band first and ask them to tap "Lights responded" on the Monitor page when
        the lights come on; returns the confirmed step (saved to the rig) or none (output put back). If they
        tell you the step in chat instead, call again with save_step = its number. Not under gig lock."""
        return t.test_output_methods(output, save_step)

    @tool
    def stop_test_pattern() -> str:
        """Stop the running test pattern; the show's output is back on the next frame."""
        return t.stop_test_pattern()

    @tool
    def monitor_dmx(universe: int = 0, output: str = "", channels: str = "") -> str:
        """Fault-find 'software running, rig dark': the frame one interface really sent on a universe (default:
        the first output carrying it; output = an index from list_outputs, or 'engine' for the engine's frame
        before the outputs), with fps, frames, errors, last frame age, all-zero flag, and each channel's value
        and name (bar_2 red px5). channels: '1-14, 300' (default: patched and non-zero ones)."""
        return t.monitor_dmx(universe, output, channels)

    @tool
    def monitor_midi(direction: str = "in", n: int = 50, port: str = "", channel: int = 0, type: str = "",
                     unmapped_only: bool = False) -> str:
        """The last n MIDI events in (from the gear) or out (sent by the app): time, port, channel, type, number
        and note name, velocity/value, the named input it matched and its roles, and what it triggered (or
        'unmapped'); plus port states, hits a second and the autopilot's energy. Fault-find 'pedal does nothing'."""
        return t.monitor_midi(direction, n, port, channel, type, unmapped_only)

    @tool
    def list_devices() -> str:
        """Devices plugged into the laptop, as they report themselves: USB DMX interfaces and the 0.05 node
        (product name, manufacturer, serial number, VID:PID, COM port, driver guess) and MIDI ports (OS name),
        with their alias and what each is used for (universe, MIDI in/out); configured devices that are
        missing; new ones not assigned yet. Engine must be running (not the simulator)."""
        return t.list_devices()

    @tool
    def set_device(device_id: str, alias: str = "", universe: int | None = None, driver: str = "", use: bool = True,
                   din_out: str = "") -> str:
        """Name a device and say what it's for. device_id is an id from list_devices (usb:0403:6001:A1B2C3,
        midi-in:UM-ONE, midi-out:...). A USB interface sends `universe` (driver usb_dmx_open / usb_dmx_pro /
        node; default from what was detected); a MIDI input is opened; use=false stops using it. Saved to the
        running rig by device identity, so a new COM number keeps its universe. v18: `midi-out:0.05 MIDI Out` is
        the radio MIDI out (through the node to the MIDI nodes' DIN OUT; alias it e.g. "HX"); device_id
        `node:<MAC>` with din_out laptop | nodes | both | off sets where a MIDI node's DIN OUT takes MIDI from
        (node_health shows it); v19: `node:<MAC>` also takes alias (the board's name) and universe (a receiver's).
        Our boards need no other setup: list_devices lists them under `nodes`, interfaces under `interfaces`.
        Not during gig lock."""
        return t.set_device(device_id, alias, universe, driver, use, din_out)

    @tool
    def delete_fixture(fixture: str) -> str:
        """Take a patched light out of the patch, every rig (layout, head limits) and every MIDI map entry's fixtures
        (v26: an entry left with none is removed; the result lists them). Refused if a look names it directly;
        not during gig lock. One backup (undo_last_change restores all of it)."""
        return t.delete_fixture(fixture)

    @tool
    def list_raw_mappings() -> str:
        """v26: MIDI map entries tied to a raw message (type, channel, number) instead of a named input. They don't
        show as tiles on the MIDI page; `also` lists named inputs on the same message already doing the same thing
        (a duplicate). Fix with edit_raw_mapping."""
        return t.list_raw_mappings()

    @tool
    def edit_raw_mapping(action: str, type: str, channel: int = 0, number: int = 0, address: str = "",  # noqa: A002
                         port: str = "", fixtures: list[str] | None = None) -> str:
        """v26: one raw MIDI map entry (see list_raw_mappings), named by type (note / program_change / control_change /
        osc), channel and number (or address). action: delete; fixtures (a flash's lights, `fixtures`); convert (to a
        named input: an input already that message is used, else one is made; refused when that input already does the
        same thing: delete the duplicate instead). Backed up; not during gig lock."""
        return t.edit_raw_mapping(action, type, channel, number, address, port, fixtures)

    @tool
    def node_health() -> str:
        """0.05 nodes and receivers: state, signal, packet loss, last data, recent drop-outs. MIDI nodes (v18):
        din_out (what the node reports), rig_din_out, midi_out_sent / midi_out_dropped. v19: remembered / unsaved /
        on_usb per board, universes per node on USB, laptop MIDI out on / off, boards forgotten this session. Plus
        each USB DMX (Open) interface's break method, target and measured timings."""
        return t.node_health()

    @tool
    def forget_node(mac: str) -> str:
        """v19: forget a 0.05 board (node, receiver, MIDI node): off the running rig's remembered nodes, and its
        missing alert goes. Heard again this session it still works but isn't remembered until the app restarts.
        Not during gig lock."""
        return t.forget_node(mac)

    @tool
    def set_node_midi_out(on: bool) -> str:
        """v19: laptop MIDI out to the nodes on / off for the running rig (default on). Off: `0.05 MIDI Out` isn't
        offered and nothing is sent to the MIDI nodes (mapped sends show "off in Setup"); node-to-node MIDI and MIDI
        in are unaffected. Not during gig lock."""
        return t.set_node_midi_out(on)

    @tool
    def assign_node(mac: str, name: str, universe: int = 0) -> str:
        """Name a new node (or a spare taking over a dead one's slot) and set its DMX universe."""
        return t.assign_node(mac, name, universe)

    return server


def _pinger(tools: DmxTools) -> None:
    while True:
        tools.ping()
        time.sleep(PING_S)


def main() -> None:
    # a separate client for check-ins, so they never mix with a running tool call
    threading.Thread(target=_pinger, args=(DmxTools(),), name="dmx-ping", daemon=True).start()
    build_server().run("stdio")


if __name__ == "__main__":
    main()
