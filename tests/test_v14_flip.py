# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v14 item 5: a pixel bar's 3D `flip` - parse / round trip, the API and Claude tools, gig lock, the 13 -> 14 upgrade
(layout `reverse` -> `flip` for placed standing bars only), the `.dms` round trip, and frames byte-identical with it
on or off under both profiles (the 3D picture only)."""

import pytest
import yaml
from test_web import CLAUDE, SHOWS, call, running  # noqa: F401 - pytest fixture

from dmx_suite.claude_tools import DmxTools
from dmx_suite.fixtures import ConfigError
from dmx_suite.place3d import parse_place3d
from dmx_suite.versions import FORMAT, upgrade

from conftest import unpinned
from rulecheck import PROFILES, build


def test_parse_flip():
    ids = {"bar_1"}
    p = parse_place3d({"bar_1": {"at": [0, 1.5, 0], "pose": "standing", "flip": True}}, ids)
    assert p["bar_1"]["flip"] is True
    assert parse_place3d({"bar_1": {"at": [0, 1.5, 0]}}, ids)["bar_1"]["flip"] is False  # default off
    with pytest.raises(ConfigError, match="flip"):
        parse_place3d({"bar_1": {"at": [0, 1.5, 0], "flip": "yes"}}, ids)


def test_upgrade_13_to_14_copies_reverse_into_flip():
    assert FORMAT >= 14
    rig = {"version": 13, "name": "x",
           "layout": {"bar_1": {"x": 2, "y": 3, "reverse": True}, "bar_2": {"x": 6, "y": 3, "reverse": True},
                      "bar_3": {"x": 10, "y": 3}},
           "place3d": {"bar_1": {"at": [0, 1.5, 0], "pose": "standing"},     # reversed, standing -> flip
                       "bar_2": {"at": [1, 1.5, 0], "pose": "flat"},         # v13 ignored reverse for flat
                       "bar_3": {"at": [2, 1.5, 0], "pose": "standing"}}}    # not reversed
    up = upgrade(rig, "rig", "rigs/x.yaml")
    assert up["place3d"]["bar_1"]["flip"] is True
    assert "flip" not in up["place3d"]["bar_2"] and "flip" not in up["place3d"]["bar_3"]
    assert up["layout"]["bar_1"]["reverse"] is True  # the layout flag (effects) is left alone
    assert unpinned(upgrade({"version": 13, "name": "y"}, "rig", "rigs/y.yaml")) == {"name": "y"}  # nothing to do


def test_frames_identical_with_flip_both_profiles():
    for profile in PROFILES:
        a, _, ca = build(profile)
        b, _, cb = build(profile, rig={"place3d": {"bar_1": {"at": [0, 1.5, 0], "pose": "standing", "flip": True},
                                                   "bar_2": {"at": [1, 1.5, 0], "pose": "flat", "flip": True}}})
        assert b.rig.place3d["bar_1"]["flip"] is True
        for i in range(80):
            ca.advance(0.025)
            cb.advance(0.025)
            assert a.output() == b.output(), (profile, i)


def test_api_and_claude_round_trip_and_gig_lock(running):
    app, url, root = running
    code, _ = call(url + "/api/view3d/place", "POST",
                   {"positions": {"bar_2": {"at": [-1.25, 1.5, 0], "pose": "standing", "flip": True}}})
    assert code == 200
    saved = yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8"))
    assert saved["version"] == FORMAT and saved["place3d"]["bar_2"]["flip"] is True
    _, v = call(url + "/api/view3d")
    assert next(f for f in v["fixtures"] if f["id"] == "bar_2")["place"]["flip"] is True
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    assert yaml.safe_load(t.get_view3d())["place3d"]["bar_2"]["flip"] is True
    t.set_place3d({"bar_2": {"flip": False}})
    saved = yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8"))
    assert "flip" not in saved["place3d"]["bar_2"]  # written only when on
    app.set_gig_lock(True)
    code, body = call(url + "/api/view3d/place", "POST", {"positions": {"bar_2": {"flip": True}}})
    assert code >= 400 and "gig lock" in body["error"]
    app.set_gig_lock(False)


def test_dms_round_trip(tmp_path):
    import shutil

    from dmx_suite.package import pack, unpack
    from dmx_suite.showfiles import load_show

    work = tmp_path / "show"
    shutil.copytree(SHOWS, work)
    rig = work / "rigs" / "full.yaml"
    d = yaml.safe_load(rig.read_text(encoding="utf-8"))
    d.setdefault("place3d", {})["bar_3"] = {"at": [1.25, 1.5, 0.0], "pose": "standing", "flip": True}
    rig.write_text(yaml.safe_dump(d, sort_keys=False), encoding="utf-8")
    dms = tmp_path / "x.dms"
    pack(work, dms)
    back = tmp_path / "back"
    unpack(dms, back)
    assert load_show(back).rig.place3d["bar_3"]["flip"] is True
