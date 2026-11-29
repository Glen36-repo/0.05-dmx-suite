# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v12.1 item 1: every tool the guide names is on the MCP server and the other way round, the build check that
tells a stale Claude app from a current one, and the v12 tools working end to end over MCP."""

import asyncio
import re

import mido
import pytest
import yaml
from test_web import CLAUDE, SHOWS, running  # noqa: F401 - pytest fixture

from dmx_suite import claude_tools
from dmx_suite.claude_tools import DmxTools, guide, guide_tool_names, tools_build


def _server(t):
    pytest.importorskip("mcp")
    from dmx_suite.mcp_server import build_server

    return build_server(t)


def _names(server):
    return {x.name for x in asyncio.run(server.list_tools())}


def _call(server, tool, **args):
    out = asyncio.run(server.call_tool(tool, args))
    blocks = getattr(out, "content", None) or (out[0] if isinstance(out, tuple) else out)
    return "".join(getattr(b, "text", "") for b in blocks)


def test_guide_and_mcp_tools_match_both_ways():
    names = _names(_server(DmxTools(shows=SHOWS, url="http://127.0.0.1:9", token=CLAUDE)))
    listed = set(guide_tool_names())
    assert listed - names == set(), "named in get_guide but not an MCP tool"
    assert names - listed == set(), "an MCP tool the guide doesn't describe"
    # and any DmxTools method the guide's text mentions anywhere is a tool too (the v12 bug: guide said, server hadn't)
    methods = {m for m in dir(DmxTools) if not m.startswith("_") and callable(getattr(DmxTools, m))}
    words = set(re.findall(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b", guide()))
    assert (words & methods) - names - {"build_check", "get_guide"} == set()


def test_v12_tools_are_registered():
    names = _names(_server(DmxTools(shows=SHOWS, url="http://127.0.0.1:9", token=CLAUDE)))
    assert {"list_midi_seen", "tag_midi_seen", "clear_midi_seen", "save_midi_group", "delete_midi_group",
            "set_palette_moods", "set_drum_exclude"} <= names


def test_build_check_and_stale_warning(running, monkeypatch):
    app, url, root = running
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    g = t.get_guide()
    assert g.startswith(f"Build: tools {tools_build()}, app {tools_build()}") and "WARNING" not in g
    assert yaml.safe_load(t.now_playing())["build"]["app"] == tools_build()
    # a Claude app still running the tools from before an update
    monkeypatch.setattr(claude_tools, "tools_build", lambda: "0.0.9+deadbeef")  # Claude's tools (the engine's is cached)
    g = t.get_guide()
    assert "WARNING" in g and "restart the Claude app" in g
    assert "restart the Claude app" in yaml.safe_load(t.now_playing())["build"]["warning"]


def test_build_check_with_the_engine_off():
    t = DmxTools(shows=SHOWS, url="http://127.0.0.1:9", token=CLAUDE)
    assert t.get_guide().startswith(f"Build: tools {tools_build()}\n")


def test_v12_tools_end_to_end_over_mcp(running):
    app, url, root = running
    server = _server(DmxTools(shows=root, url=url, token=CLAUDE))
    app.router.handle_mido(mido.Message("note_on", channel=9, note=36, velocity=100), "TD-25")
    app.router.handle_mido(mido.Message("program_change", channel=0, program=120), "FCB1010")
    seen = yaml.safe_load(_call(server, "list_midi_seen"))
    ids = {r["id"] for r in seen["rows"]}
    assert {"TD-25|note|10|36", "FCB1010|program_change|1|120"} <= ids
    assert "saved" in _call(server, "save_midi_group", name="drums", label="Drums", colour="#2f7bff",
                            rules=[{"device": "TD-25"}]) or app.seen.doc["groups"].get("drums")
    assert app.seen.doc["groups"]["drums"]["name"] == "Drums"
    _call(server, "tag_midi_seen", id="FCB1010|program_change|1|120", name="Bank 1")
    assert app.seen.doc["tags"]["FCB1010|program_change|1|120"]["name"] == "Bank 1"
    _call(server, "clear_midi_seen", what="row", id="TD-25|note|10|36")
    assert "TD-25|note|10|36" not in app.seen.rows
    _call(server, "delete_midi_group", name="drums")
    assert "drums" not in app.seen.doc["groups"]
    _call(server, "set_palette_moods", palettes=["warm"], moods=["low"])
    pal = yaml.safe_load((root / "palettes.yaml").read_text(encoding="utf-8"))
    assert pal["palettes"]["warm"]["moods"] == ["low"]
    _call(server, "set_drum_exclude", fixtures=["kick"])
    assert yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8"))["drum"]["exclude"] == ["kick"]
