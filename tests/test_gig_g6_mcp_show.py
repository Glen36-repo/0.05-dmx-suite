# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""G6 (gig 19/12/2026): the MCP and the running app on the same show. The MCP follows the app's show (a different
--shows is logged and reported by get_status), saves say (live) or (file only), and the MCP never opens a port."""

import asyncio
import logging
import shutil

import pytest
import yaml
from test_web import CLAUDE, SHOWS, running  # noqa: F401 - pytest fixture

from dmx_suite.claude_tools import DmxTools, tag_save

SCENE = "name: G6 test\nlayers:\n  - fixtures: [washes]\n    colour: red\n"
DEAD = "http://127.0.0.1:9"


def _server(t):
    pytest.importorskip("mcp")
    from dmx_suite.mcp_server import build_server

    return build_server(t)


def _call(server, tool, **args):
    out = asyncio.run(server.call_tool(tool, args))
    blocks = getattr(out, "content", None) or (out[0] if isinstance(out, tuple) else out)
    return "".join(getattr(b, "text", "") for b in blocks)


def _other_copy(tmp_path):
    b = tmp_path / "other"
    shutil.copytree(SHOWS, b, ignore=shutil.ignore_patterns(".backups", ".state.json"))
    return b


def test_mcp_follows_the_apps_show_and_saves_land_live(running, tmp_path, caplog):
    app, url, root = running
    other = _other_copy(tmp_path)
    t = DmxTools(shows=other, url=url, token=CLAUDE)
    server = _server(t)
    with caplog.at_level(logging.INFO, logger="dmx_suite.claude_tools"):
        st = yaml.safe_load(_call(server, "get_status"))
    assert st["followed"] is True and st["app_running"] is True and st["saves"] == "live"
    assert st["app_show"] == str(root) and st["started_with"] == str(other)
    assert any("following the app's show" in r.getMessage() for r in caplog.records)
    out = _call(server, "save_item", kind="scene", name="g6_test", yaml_text=SCENE)
    assert out.startswith("saved") and out.endswith("(live)")
    assert (root / "scenes" / "g6_test.yaml").exists()  # the app's show has it
    assert not (other / "scenes" / "g6_test.yaml").exists()  # the --shows copy is untouched
    # reads come from the app's show too
    assert "g6_test" in _call(server, "list_items", kind="scene")


def test_no_app_edits_the_file_and_says_file_only(tmp_path):
    other = _other_copy(tmp_path)
    server = _server(DmxTools(shows=other, url=DEAD, token=CLAUDE))
    st = yaml.safe_load(_call(server, "get_status"))
    assert st["app_running"] is False and st["followed"] is False and st["saves"] == "file only"
    assert st["mcp_show"] == str(other)
    out = _call(server, "save_item", kind="scene", name="g6_test", yaml_text=SCENE)
    assert out.endswith("(file only)") and (other / "scenes" / "g6_test.yaml").exists()


def test_back_on_shows_when_the_app_stops(running, tmp_path):
    app, url, root = running
    other = _other_copy(tmp_path)
    t = DmxTools(shows=other, url=url, token=CLAUDE)
    t.refresh()
    assert t.source == str(root)
    t.url = DEAD  # the app closed
    t.refresh()
    assert t.source == str(other) and t.app_show is None


def test_mcp_never_opens_a_port(tmp_path, monkeypatch):
    import mido
    import serial

    def boom(*a, **k):
        raise AssertionError("the MCP opened a port")

    monkeypatch.setattr(serial, "Serial", boom)
    monkeypatch.setattr(mido, "open_input", boom)
    monkeypatch.setattr(mido, "open_output", boom)
    other = _other_copy(tmp_path)
    server = _server(DmxTools(shows=other, url=DEAD, token=CLAUDE))
    _call(server, "get_status")
    _call(server, "list_fixtures")
    assert _call(server, "save_item", kind="scene", name="g6_test", yaml_text=SCENE).endswith("(file only)")


def test_tag_save_only_tags_saves():
    assert tag_save("saved (backup 1)", "live") == "saved (backup 1) (live)"
    assert tag_save("saved (backup 1)", "file") == "saved (backup 1) (file only)"
    assert tag_save("fixtures: []", "live") == "fixtures: []"
    assert tag_save("saved", None) == "saved"
