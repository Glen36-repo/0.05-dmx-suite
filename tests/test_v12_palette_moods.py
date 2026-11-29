# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v12 item 4: palette moods - a `moods` field per palette (format 12 moves low / mid / high out of the tags),
the Autopilot picks by mood (fallback + warning), set_palette_moods, the PAR built-ins."""

import asyncio
import logging

import pytest
import yaml
from test_autopilot import app  # noqa: F401 - pytest fixture

from dmx_suite.fixtures import ConfigError
from dmx_suite.palettes import CURATED, MOODS, parse_sets
from dmx_suite.versions import FORMAT, upgrade


def test_format_12_moves_mood_tags_into_moods(caplog):
    assert FORMAT >= 12  # v13: 13
    doc = {"version": 11, "palettes": {
        "gold": {"name": "Gold", "tags": ["warm", "low", "mid"], "colours": ["#ffb000"]},
        "opera": {"name": "Opera", "tags": ["opera"], "colours": ["#ff0000"]},
        "neon_noir": {"name": "Neon noir", "tags": "high", "colours": ["#000000", "#ff00a0"]},
        "set": {"name": "Set", "tags": ["warm"], "moods": ["high"], "colours": ["#ff0000"]}}}
    with caplog.at_level(logging.INFO):
        out = upgrade(doc, "palettes")["palettes"]
    assert out["gold"]["moods"] == ["low", "mid"] and out["gold"]["tags"] == ["warm"]
    assert out["opera"]["moods"] == list(MOODS) and out["opera"]["tags"] == ["opera"]  # no mood tag: all three
    assert out["neon_noir"]["moods"] == ["high"] and out["neon_noir"]["tags"] == []
    assert out["set"] == doc["palettes"]["set"]  # already has moods: untouched
    assert "gold plays in low, mid" in caplog.text


def test_moods_parsed_and_checked():
    from dmx_suite.palettes import Palettes

    sets = parse_sets({"a": {"colours": ["white"]}, "b": {"colours": ["white"], "moods": ["high", "low"]}}, Palettes())
    assert sets["a"]["moods"] == list(MOODS) and sets["b"]["moods"] == ["low", "high"]
    with pytest.raises(ConfigError, match="moods is a list of low, mid, high"):
        parse_sets({"a": {"colours": ["white"], "moods": ["loud"]}}, Palettes())


def test_par_palettes_built_in():
    assert all(set(CURATED[k]["tags"]) >= {"par"} and CURATED[k]["moods"] == list(MOODS)
               for k in CURATED if k.startswith("par_"))
    assert CURATED["par_congo"]["colours"] == ["#3a00c8", "#ffd23a"]
    assert all("low" not in v["tags"] and "mid" not in v["tags"] and "high" not in v["tags"] for v in CURATED.values())


def test_autopilot_picks_only_palettes_in_the_mood(app):
    ap = app.autopilot
    ap.set_on(True, app.t.t)
    sets = app.files.palettes.sets
    for mood in MOODS:
        ap.set_mood(mood, app.t.t)
        for _ in range(25):
            d = ap.change(app.t.t, "timer")
            app.t.advance(1)
            assert mood in sets[d.look["palette"]]["moods"], (mood, d.look["palette"])
            assert d.to_dict()["palette_moods"] == sets[d.look["palette"]]["moods"]  # in the decision log
        assert not ap.status(app.t.t)["warnings"]


def test_no_palette_in_a_mood_falls_back_with_a_warning(app):
    keys = list(app.files.palettes.sets)
    app.set_palette_moods(keys, ["mid", "high"])  # nothing plays in Low
    ap = app.autopilot
    ap.set_on(True, app.t.t)
    ap.set_mood("low", app.t.t)
    d = ap.change(app.t.t, "timer")
    assert d.look["palette"] in keys  # still plays something
    w = ap.status(app.t.t)["warnings"]
    assert w and "Low" in w[0]
    ap.set_mood("mid", app.t.t)
    ap.change(app.t.t, "timer")
    assert not ap.status(app.t.t)["warnings"]


def test_set_palette_moods_copies_built_ins(app):
    r = app.set_palette_moods(["par_pub", "warm"], ["low"])
    assert r["palettes"] == {"par_pub": ["low"], "warm": ["low"]} and r["backup"]
    own = yaml.safe_load((app.files.root / "palettes.yaml").read_text(encoding="utf-8"))["palettes"]
    assert own["par_pub"]["moods"] == ["low"] and own["par_pub"]["colours"] == CURATED["par_pub"]["colours"]
    assert own["warm"]["tags"] == ["warm"]
    assert not app.files.palettes.sets["warm"]["builtin"]
    with pytest.raises(ValueError, match="no palette 'nope'"):
        app.set_palette_moods(["nope"], ["low"])
    with pytest.raises(ValueError, match="low, mid and high"):
        app.set_palette_moods(["warm"], ["loud"])


def test_list_fx_and_palette_panel_show_moods(app):
    cat = app.fx_catalogue()
    assert cat["palettes"]["ice"]["moods"] == ["low"]
    assert app.palette_item("fire")["moods"] == ["high"]


def test_claude_tools(tmp_path):
    import test_web as w
    from test_web import CLAUDE

    from dmx_suite.claude_tools import DmxTools

    gen = w.running.__wrapped__(tmp_path)
    a, url, root = next(gen)
    try:
        t = DmxTools(shows=root, url=url, token=CLAUDE)
        assert "par_glam: high" in t.set_palette_moods(["par_glam"], ["high"])
        assert a.files.palettes.sets["par_glam"]["moods"] == ["high"]
        assert "par_glam:\n  - high" in t.get_palettes()
        t.save_entry("palettes", "palettes", "gold", '{name: Gold, tags: [warm], moods: [low], colours: ["#ffb000"]}')
        assert a.files.palettes.sets["gold"]["moods"] == ["low"]
    finally:
        gen.close()


def test_set_palette_moods_is_a_tool():
    pytest.importorskip("mcp")
    from test_web import CLAUDE, SHOWS

    from dmx_suite.claude_tools import DmxTools
    from dmx_suite.mcp_server import build_server

    server = build_server(DmxTools(shows=SHOWS, url="http://127.0.0.1:9", token=CLAUDE))
    assert "set_palette_moods" in {x.name for x in asyncio.run(server.list_tools())}
