"""v23 A3 item 6 (app side): a receiver is late (amber) after 3 missed heartbeats and offline only after 5.
Late shows amber in the status tiles and the Setup node list, and raises no alert or banner."""

import json
import shutil
from pathlib import Path

import pytest

from dmx_suite.app import App
from dmx_suite.node import protocol as p
from dmx_suite.node.health import State
from dmx_suite.output import NodeSerialDriver
from dmx_suite.showfiles import load_show

ROOT = Path(__file__).resolve().parents[1]
SHOWS = ROOT / "shows"
STATIC = ROOT / "dmx_suite" / "web" / "static"
RX = b"\x0a\x0b\x0c\x0d\x0e\x0f"


@pytest.fixture
def rig(tmp_path):
    root = tmp_path / "shows"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups", ".state.json", ".giglock"))
    drv = NodeSerialDriver("sim")
    app = App(load_show(root), [drv])
    h = drv.link.health
    t = [1000.0]
    h._clock = lambda: t[0]  # the board's age is ours to set
    h.update(p.Heartbeat(RX, p.NodeType.DMX_RX, (0, 4, 2), 0, -55, 0, 10, 0, "Late rx"))
    yield app, h, t
    app.engine.stop()


def row(app):
    return next(n for n in app.nodes() if n.get("mac") == p.mac_str(RX))


def node_alerts(app):
    return [d for d in app.alert_devices() if d["kind"] == "node" and "Late rx" in d["name"]]


def test_late_after_three_missed_beats_offline_after_five(rig):
    app, h, t = rig
    assert row(app)["state"] == "online"
    t[0] += 3.6
    h.tick()
    assert row(app)["state"] == "late"
    assert node_alerts(app) == []  # amber only: no status-bar alert, so no banner
    assert not [a for a in app._recent_alerts(50) if a["mac"] == p.mac_str(RX)]
    t[0] += 2.0  # 5.6 s without a heartbeat
    h.tick()
    assert row(app)["state"] == "offline"
    assert [d["state"] for d in node_alerts(app)] == ["bad"]
    assert [a["state"] for a in app._recent_alerts(50) if a["mac"] == p.mac_str(RX)] == ["offline"]


def test_late_board_still_counts_for_laptop_midi(rig):
    _, h, t = rig
    t[0] += 4.0
    h.tick()
    assert h.nodes[p.mac_str(RX)].state == State.LATE
    assert h.nodes[p.mac_str(RX)] not in h.alerts()


def test_late_is_amber_in_tiles_and_node_list():
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    assert ".dot.warn, .dot.weak, .dot.late, .dot.new {" in css and ".st-dot.warn, .st-dot.weak, .st-dot.late {" in css
    top = (STATIC / "js" / "views" / "top.js").read_text(encoding="utf-8")
    assert '["bad", "warn", "offline", "weak", "late"].includes(x)' in top  # counts on the amber summary chip
    assert 'n.state === "late"' in top
    setup = (STATIC / "js" / "views" / "setup.js").read_text(encoding="utf-8")
    assert '["weak", "late"].includes(n.state) ? "warn"' in setup
    strings = json.loads((STATIC / "i18n" / "en.json").read_text(encoding="utf-8"))
    assert "setup.node_late_tip" in strings
