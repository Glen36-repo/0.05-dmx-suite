# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v10 item 10: each light's layout size (0.5-3x) and shape (square / circle), per light or the type's default."""

import pytest
import yaml
from test_web import CLAUDE, running  # noqa: F401 - pytest fixture

from dmx_suite.claude_tools import DmxTools
from dmx_suite.fixtures import ConfigError, parse_look
from dmx_suite.rig import parse_placement
from dmx_suite.store import StoreError


def test_parse():
    p = parse_placement("a", {"x": 1, "y": 2, "size": 1.5, "cell": "circle"})
    assert (p.size, p.cell) == (1.5, "circle") and p.to_dict()["size"] == 1.5
    assert "size" not in parse_placement("a", {"x": 1, "y": 2}).to_dict()  # a v9 layout writes back unchanged
    with pytest.raises(ConfigError, match="0.5-3"):
        parse_placement("a", {"x": 1, "y": 2, "size": 4})
    with pytest.raises(ConfigError, match="square or circle"):
        parse_look({"cell": "star"}, "t")


def test_look_tools(running):
    app, url, root = running
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    before = yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8")).get("layout") or {}
    assert "saved" in t.set_fixture_look(["bar_1", "bar_2"], size=2, shape="circle")
    lay = yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8"))["layout"]
    assert lay["bar_1"]["size"] == 2 and lay["bar_2"]["cell"] == "circle"
    if "wash_l" in before:
        assert lay["wash_l"] == before["wash_l"]  # others untouched
    cat = app.catalogue()
    assert cat["layout"]["bar_1"]["size"] == 2
    t.set_fixture_look(type="starcolor72", size=1.5)
    assert app.engine.rig.patch.types["starcolor72"].look == {"size": 1.5}
    assert next(f for f in app.catalogue()["fixtures"] if f["id"] == "wash_l")["look"] == {"size": 1.5}
    t.set_fixture_look("bar_1", size="default", shape="default")
    assert "size" not in yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8"))["layout"]["bar_1"]
    app.set_gig_lock(True)
    with pytest.raises(StoreError, match="gig lock"):
        t.set_fixture_look("bar_1", size=2)
