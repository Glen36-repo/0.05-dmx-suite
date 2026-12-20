"""v15 MIDI page: the "Does" list - everything an input can drive, in one table for the page and for Claude.

Each item is either a MIDI-map action (written to the MIDI map as `{input, action, ...params}`; an input may have
several) or a role on the named input (written to inputs.yaml): Tempo (a drum role: the hit counts as a beat and
for energy), Song start (count_in) and Tap (a tap pad seeding the tempo). Items with a target name what they need
(the page opens a picker): fixtures, preset, scene, show, set, mood, palette, layer, haze_preset, flash_fx, kind,
drum, midi (v18 Send MIDI rows), or params (free name=value, for the few with nothing better). Labels are in the
page's strings file (`does.<id>`); this module only says what each item writes.
"""

from __future__ import annotations

from typing import Any

from .map import ACTIONS, CONTINUOUS

# roles the Does list sets; any other role on an input (activity, darkness, pedal, ...) is left as it is
DRUM_ROLES = ("kick", "snare", "hat", "tom", "cymbal")
DOES_ROLES = (*DRUM_ROLES, "count_in", "tap")

# (item id, group, action or None for a role item, fixed params, target)
_ITEMS: list[tuple[str, str, str | None, dict[str, Any], str | None]] = [
    ("master_toggle", "controls", "master_toggle", {}, None), ("master_on", "controls", "master_on", {}, None),
    ("master_off", "controls", "master_off", {}, None), ("drum_toggle", "controls", "drum_toggle", {}, None),
    ("drum_on", "controls", "drum_on", {}, None), ("drum_off", "controls", "drum_off", {}, None),
    ("blackout_toggle", "controls", "blackout_toggle", {}, None), ("blackout_on", "controls", "blackout_on", {}, None),
    ("blackout_off", "controls", "blackout_off", {}, None), ("grand_master", "controls", "grand_master", {}, None),
    ("sub_master", "controls", "sub_master", {}, "kind"), ("flash_level", "controls", "flash_level", {}, None),
    ("haze_toggle", "haze", "haze_toggle", {}, None), ("haze_off", "haze", "haze_off", {}, None),
    ("haze_manual", "haze", "haze_manual", {}, None), ("haze_pulse", "haze", "haze_pulse", {}, None),
    ("haze_boost", "haze", "haze_boost", {}, None), ("haze_preset", "haze", "haze_preset", {}, "haze_preset"),
    ("haze_preset_next", "haze", "haze_preset_next", {}, None), ("haze_preset_prev", "haze", "haze_preset_prev", {}, None),
    ("haze_more", "haze", "haze_more", {}, None), ("haze_less", "haze", "haze_less", {}, None),
    ("select_show", "shows", "select_show", {}, "show"), ("select_set", "shows", "select_set", {}, "set"),
    ("select_scene", "shows", "select_scene", {}, "scene"), ("next_step", "shows", "next_step", {}, None),
    ("next_song", "shows", "next_song", {}, None), ("prev_song", "shows", "prev_song", {}, None),
    ("tap_tempo", "shows", "tap_tempo", {}, None), ("speed", "shows", "speed", {}, None),
    ("autopilot_toggle", "autopilot", "autopilot", {"state": "toggle"}, None),
    ("autopilot_on", "autopilot", "autopilot", {"state": "on"}, None),
    ("autopilot_off", "autopilot", "autopilot", {"state": "off"}, None),
    ("hold", "autopilot", "hold", {}, None), ("look_next", "autopilot", "look_next", {}, None),
    ("look_prev", "autopilot", "look_prev", {}, None), ("mood", "autopilot", "mood", {}, "mood"),
    ("walk_on", "autopilot", "walk_on", {}, None), ("walk_off", "autopilot", "walk_off", {}, None),
    ("between_toggle", "autopilot", "between_toggle", {}, None),
    ("between_look", "autopilot", "between_look", {}, None),  # G7: the Between look button (manual between songs)
    ("drum_mode_toggle", "autopilot", "drum_mode_toggle", {}, None),  # G7: Drum mode on / off
    ("alert_mute_toggle", "controls", "alert_mute_toggle", {}, None),  # G11: alert sound off / on
    ("standby_toggle", "controls", "standby_toggle", {}, None),  # v27 STANDBY key
    ("standby_slot_1", "controls", "standby_slot_1", {}, None), ("standby_slot_2", "controls", "standby_slot_2", {}, None),
    ("standby_slot_3", "controls", "standby_slot_3", {}, None), ("standby_slot_4", "controls", "standby_slot_4", {}, None),
    ("look_hold", "autopilot", "look_hold", {}, "preset"), ("look_exit", "autopilot", "look_exit", {}, None),
    ("preset", "autopilot", "preset", {}, "preset"), ("autopilot_fx", "autopilot", "autopilot_fx", {}, "params"),
    ("autopilot_palette", "autopilot", "autopilot_palette", {}, "palette"),
    ("exclude_palette", "autopilot", "exclude_palette", {}, "palette"),
    ("autopilot_lock", "autopilot", "autopilot_lock", {}, "layer"), ("palette_lock", "autopilot", "palette_lock", {}, None),
    ("feel_speed", "autopilot", "feel_speed", {}, None), ("feel_fade", "autopilot", "feel_fade", {}, None),
    ("feel_fan", "autopilot", "feel_fan", {}, None), ("feel_size", "autopilot", "feel_size", {}, None),
    ("feel_shift", "autopilot", "feel_shift", {}, None), ("darkness", "autopilot", "darkness", {}, None),
    ("follow_x", "autopilot", "follow_x", {}, None), ("follow_y", "autopilot", "follow_y", {}, None),
    ("trim_width", "autopilot", "trim_width", {}, None), ("trim_throw", "autopilot", "trim_throw", {}, None),
    ("move_size_master", "autopilot", "move_size_master", {}, None),
    ("flash", "drums", "flash", {}, "fixtures"), ("tempo", "drums", None, {}, "drum"),
    ("count_in", "drums", None, {}, None), ("tap", "drums", None, {}, None),
    ("flash_fx", "other", "flash_fx", {}, "flash_fx"), ("override", "other", "override", {}, "params"),
    ("step_next", "other", "step_next", {}, None), ("step_back", "other", "step_back", {}, None),
    ("step_speed", "other", "step_speed", {}, None), ("step_fade", "other", "step_fade", {}, None),
    ("open_3d", "other", "open_3d", {}, None),
    ("send_midi", "other", "send_midi", {}, "midi"),  # v18: messages to a MIDI out (the page's rows editor)
]


def items() -> list[dict[str, Any]]:
    """The Does list for the page: id, group, what it writes, target picker and whether it needs a CC / OSC."""
    out = []
    for iid, group, action, params, target in _ITEMS:
        d: dict[str, Any] = {"id": iid, "group": group, "target": target,
                             "continuous": action in CONTINUOUS if action else False}
        if action:
            d["action"], d["params"] = action, params
        else:
            d["role"] = iid
        out.append(d)
    return out


def actions_covered() -> set[str]:
    return {a for _, _, a, _, _ in _ITEMS if a}


def item_for(action: str, params: dict[str, Any]) -> str:
    """The Does item a map entry shows as (the autopilot on / off / toggle items differ only by `state`)."""
    for iid, _, a, fixed, _ in _ITEMS:
        if a == action and all(params.get(k) == v for k, v in fixed.items()):
            return iid
    return action


assert actions_covered() == set(ACTIONS), sorted(set(ACTIONS) ^ actions_covered())  # every action is on the list
