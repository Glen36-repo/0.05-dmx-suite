# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v12 item 8: MCP fixes - save_autopilot_settings errors and the excluded_palettes shorthand, set_drum_exclude,
set_drum over Claude's API, black palette slots and the kick light."""

import asyncio

import pytest
import yaml
from test_web import CLAUDE, SHOWS, running  # noqa: F401 - pytest fixture

from dmx_suite.claude_tools import DmxTools
from dmx_suite.store import StoreError


def test_save_autopilot_settings_names_the_bad_key(running):
    app, url, root = running
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    with pytest.raises(StoreError, match="unknown setting colourz") as e:
        t.save_autopilot_settings("full", "{colourz: 3}")
    assert "palette_settings" not in str(e.value).split("settings are")[0]  # no palette hint for an unrelated key
    with pytest.raises(StoreError, match="exclude_palette"):
        t.save_autopilot_settings("full", "{exclude_palettez: [warm]}")
    with pytest.raises(StoreError, match="no rig 'nope'"):
        t.save_autopilot_settings("nope", "{fade: 0.5}")


def test_excluded_palettes_shorthand(running):
    app, url, root = running
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    t.save_autopilot_settings("full", "{excluded_palettes: [neon, fire]}")
    ap = yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8"))["autopilot"]
    assert ap["palette_settings"]["neon"]["priority"] == 0 and ap["palette_settings"]["fire"]["priority"] == 0
    assert ap["palette_settings"]["neon"]["restore"] == 3
    assert "excluded_palettes" not in ap
    with pytest.raises(StoreError, match="no palette 'gold'"):
        t.save_autopilot_settings("full", "{excluded_palettes: [gold]}")


def test_set_drum_and_set_drum_exclude_over_claude(running):
    app, url, root = running
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    assert t.set_drum(True).startswith("DRUM on")  # was refused: /api/control isn't a Claude write
    assert app.engine.drum
    out = t.set_drum_exclude(["kick"])
    assert "kick" in out and "kick" not in app.engine.rig.drum_lights
    assert yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8"))["drum"]["exclude"] == ["kick"]
    assert "none" in t.set_drum_exclude([])
    t.set_drum(False)


def test_set_drum_exclude_is_a_tool():
    pytest.importorskip("mcp")
    from dmx_suite.mcp_server import build_server

    server = build_server(DmxTools(shows=SHOWS, url="http://127.0.0.1:9", token=CLAUDE))
    names = {x.name for x in asyncio.run(server.list_tools())}
    assert {"set_drum_exclude", "exclude_palette", "play_palette", "list_curves", "set_curve", "match_set"} <= names


def _rgb(app, fid):
    fx = app.engine.rig.patch.fixtures[fid]
    frame = app.engine.frames[fx.universe]
    return tuple(frame[fx.slot(c)] for c in fx.type.channels if c.role in ("red", "green", "blue") and c.pixel in (None, 0))


def test_black_palette_slot_is_colour_off_and_the_kick_light_skips_it(running):
    app, url, root = running
    pal = root / "palettes.yaml"
    data = yaml.safe_load(pal.read_text(encoding="utf-8"))
    data["palettes"] = {"sharks": {"name": "Sharks", "tags": ["mid"], "colours": ["#000000", "#00a0b0"]}}
    app.store.put("palettes", "", data, "test")
    app.reload()
    app.ride_play({"colour": "static", "palette": "sharks"}, 0)
    assert app.engine.rules.kick.palette == app.files.palettes.colour("#00a0b0", "t")  # not the black slot
    app.engine.tick()
    washes = [_rgb(app, f) for f in ("wash_l", "wash_r")]
    bars = [_rgb(app, f"bar_{i}") for i in range(1, 5)]
    seen = set(washes + bars)
    assert (0, 0, 0) in seen  # the black slot is colour off, not filtered out of the palette
    assert any(c != (0, 0, 0) for c in seen)  # and the teal slot is lit
