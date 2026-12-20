# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v13 Part A: 3D placement data - place3d / props / room parse and round trip, type figures with kind defaults,
seeding from the 2D layout (x through the centrelines, y / z by kind, flagged not confirmed, no haze light),
calibrated heads ignore place3d, format 13, the API / Claude tools, gig lock."""

import shutil
from pathlib import Path

import pytest
import yaml
from test_web import CLAUDE, SHOWS, call, running  # noqa: F401 - pytest fixture

from dmx_suite.claude_tools import DmxTools
from dmx_suite.fixtures import ConfigError, Kind
from dmx_suite.layout import full_layout
from dmx_suite.place3d import (
    KIND_DEFAULTS,
    parse_place3d,
    parse_props,
    parse_room,
    placements,
    plan_size,
    stage_size,
    type_figures,
)
from dmx_suite.showfiles import load_show
from dmx_suite.versions import FORMAT, FormatError, upgrade

from conftest import unpinned


def _rig():
    return load_show(SHOWS).rig


def test_parse_and_bad_input():
    ids = {"bar_1", "mh_a"}
    p = parse_place3d({"bar_1": {"at": [-3.75, 1.5, 0], "pose": "standing"}}, ids)
    assert p["bar_1"] == {"at": [-3.75, 1.5, 0.0], "pose": "standing", "face": 0.0, "tilt": 0.0, "confirmed": True,
                         "flip": False}
    for bad, msg in (({"nope": {"at": [0, 0, 0]}}, "unknown fixture"), ({"bar_1": {"at": [0, 0]}}, r"\[x, y, z\]"),
                     ({"bar_1": {"at": [0, 0, 0], "pose": "sideways"}}, "pose"),
                     ({"bar_1": {"at": [0, 0, 0], "colour": 1}}, "at:"), ({"bar_1": {"at": [0, 0, 99]}}, "-50")):
        with pytest.raises(ConfigError, match=msg):
            parse_place3d(bad, ids)
    props = parse_props([{"name": "Riser", "kind": "box", "at": [0, 2.6, 0], "size": [2, 2, 0.3]},
                         {"name": "Singer", "kind": "person"}])
    assert props[1]["size"] == [0.5, 0.3, 1.75]
    with pytest.raises(ConfigError, match="twice"):
        parse_props([{"name": "a"}, {"name": "a"}])
    assert parse_room(None) == {"ceiling": 3.0, "walls": "back"}  # open item 7
    with pytest.raises(ConfigError, match="walls"):
        parse_room({"walls": "glass"})
    with pytest.raises(ConfigError, match="kick_logo"):
        parse_room({"kick_logo": "../x.png"})


def test_seeding_the_full_rig():
    rig = _rig()
    pl = placements(rig)
    lights = [f for f in rig.fixtures if f.kind != Kind.HAZE]
    assert sum(1 for p in pl.values() if not p["haze"]) == len(lights)  # every light but the haze machine
    cx = rig.layout_centre()[0]
    lay = full_layout(rig)
    for f in lights:
        p = pl[f.id]
        assert p["seeded"] and not p["confirmed"]  # all flagged not confirmed
        assert p["at"][0] == pytest.approx((lay[f.id].x - cx) / 4, abs=1e-3)  # x through the centrelines
    assert pl["bar_1"]["pose"] == "standing" and pl["bar_1"]["at"][1:] == [1.5, 0.0]
    assert pl["mh_a"]["at"][1:] == [3.0, 1.8] and pl["mh_a"]["approximate"]  # uncalibrated: a guess
    assert pl["wash_l"]["at"][1:] == [0.6, 0.0] and pl["wash_l"]["pose"] == "floor"
    assert pl["kick"]["pose"] == "kick" and pl["kick"]["at"][1:] == [2.6, 0.3]
    assert pl["smoke"]["haze"]
    s = stage_size(rig)
    assert (s["width"], s["depth"]) == plan_size(rig)  # v26 B1: the stage plan's size (was a guess >= 6 x 4)


def test_calibrated_head_aims_from_place3d(tmp_path):
    """G10 (was: the calibration's position won over place3d): the pose gives the axes, the 3D place the position."""
    root = tmp_path / "shows"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups"))
    p = root / "rigs" / "full.yaml"
    rig = yaml.safe_load(p.read_text(encoding="utf-8"))
    rig["calibration"] = {"stage": {"width": 6.0, "depth": 4.0},
                          "heads": {"mh_a": {"pos": [-2.0, 3.2, 2.1], "rot": [3.1, 0.0, 0.0], "tilt_zero": 0.5,
                                             "pan_range": 540, "tilt_range": 270}}}
    rig["place3d"] = {"mh_a": {"at": [5, 5, 5], "pose": "upright"}, "bar_1": {"at": [-3, 1.2, 0], "pose": "standing"}}
    p.write_text(yaml.safe_dump(rig), encoding="utf-8")
    r = load_show(root).rig
    pl = placements(r)
    lens = type_figures(r.patch.fixtures["mh_a"].type)["size_m"][2] * 0.75
    assert pl["mh_a"]["calibrated"] and pl["mh_a"]["mount"] == "hung"
    assert pl["mh_a"]["at"] == pytest.approx([5, 5, 5 - lens], abs=0.02)  # hung: the lens is below the base
    assert pl["mh_a"]["calib"]["pos"] == pl["mh_a"]["at"] and r.pose("mh_a").rot == (3.1, 0.0, 0.0)
    assert pl["bar_1"]["at"] == [-3.0, 1.2, 0.0] and pl["bar_1"]["confirmed"] and not pl["bar_1"]["seeded"]
    assert tuple(stage_size(r).values()) == plan_size(r)  # v26 B1: the stage plan wins over the calibration's stage


def test_type_figures_defaults_and_own():
    rig = _rig()
    bar = rig.patch.types["lcb803"]
    f = type_figures(bar)
    assert f["lens"] == "pixel" and f["size_m"][0] == pytest.approx(1.0) and "beam_deg" in f["defaults"]
    head = type_figures(rig.patch.types["mhl36"])
    assert head["beam_deg"] == KIND_DEFAULTS["head"]["beam_deg"] and head["move_speed"]["pan_s"] > 0
    from dmx_suite.fixtures import parse_patch

    data = yaml.safe_load((SHOWS / "fixtures.yaml").read_text(encoding="utf-8"))
    data.pop("version", None)
    data["types"]["mhl36"].update({"beam_deg": 13, "move_speed": {"pan_s": 3.1, "tilt_s": 1.9}, "size_m": [0.3, 0.3, 0.5]})
    t = parse_patch(data).types["mhl36"]
    g = type_figures(t)
    assert g["beam_deg"] == 13 and g["move_speed"] == {"pan_s": 3.1, "tilt_s": 1.9} and g["defaults"] == ["lens"]
    data["types"]["mhl36"]["lens"] = "laser"
    with pytest.raises(ConfigError, match="lens"):
        parse_patch(data)


def test_format_13():
    assert FORMAT >= 13
    up = unpinned(upgrade({"version": 12, "name": "x", "fixtures": ["all"]}, "rig", "rigs/x.yaml"))
    assert up == {"name": "x", "fixtures": ["all"]}  # 12 -> 13 is a no-op
    with pytest.raises(FormatError, match="newer"):
        upgrade({"version": FORMAT + 1}, "rig", "rigs/x.yaml")
    for p in Path(SHOWS).rglob("*.yaml"):
        assert yaml.safe_load(p.read_text(encoding="utf-8")).get("version") == FORMAT, p


def test_api_round_trip_and_gig_lock(running):
    app, url, root = running
    code, v = call(url + "/api/view3d")
    assert code == 200 and v["counts"]["not_confirmed"] >= 8 and v["room"]["walls"] == "back"
    assert {"channels", "size_m", "beam_deg", "lens"} <= set(v["types"]["lcb803"])
    code, r = call(url + "/api/view3d/place", "POST", {"positions": {"bar_1": {"at": [-3.75, 1.5, 0], "pose": "standing"}}})
    assert code == 200
    saved = yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8"))
    assert saved["place3d"]["bar_1"]["at"] == [-3.75, 1.5, 0.0] and saved["place3d"]["bar_1"]["confirmed"] is False
    call(url + "/api/view3d/place", "POST", {"positions": {}, "confirm": True})
    _, v = call(url + "/api/view3d")
    assert v["counts"]["not_confirmed"] == 0  # Confirm clears the flags (calibrated / haze aside)
    assert call(url + "/api/view3d/prop", "POST", {"prop": {"name": "Riser", "kind": "box", "at": [0, 2.6, 0]}})[0] == 200
    assert call(url + "/api/view3d/room", "POST", {"changes": {"ceiling": 4.2, "walls": "back+sides"}})[0] == 200
    _, v = call(url + "/api/view3d")
    assert v["props"][0]["name"] == "Riser"
    assert {k: v["room"][k] for k in ("ceiling", "walls")} == {"ceiling": 4.2, "walls": "back+sides"}
    assert call(url + "/api/view3d/prop", "POST", {"delete": "Riser"})[0] == 200
    app.set_gig_lock(True)
    code, body = call(url + "/api/view3d/place", "POST", {"positions": {"bar_1": {"at": [0, 0, 0]}}})
    assert code >= 400 and "gig lock" in body["error"]
    assert call(url + "/api/view3d")[0] == 200  # reads still fine
    app.set_gig_lock(False)


def test_claude_tools(running):
    app, url, root = running
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    v = yaml.safe_load(t.get_view3d())
    assert v["place3d"]["bar_1"]["seeded"] and v["window_open"] is False and "lcb803" in v["types"]
    assert "saved" in t.set_place3d({"kick": {"at": [0, 2.7, 0.3], "pose": "kick"}})
    assert yaml.safe_load(t.get_view3d())["place3d"]["kick"]["at"] == [0.0, 2.7, 0.3]
    assert "saved prop" in t.save_prop({"name": "Amp", "kind": "amp", "at": [1, 3, 0]})
    assert "deleted" in t.delete_prop("Amp")
    assert "room" in t.set_room({"ceiling": 3.5})
    off = DmxTools(shows=SHOWS, url="http://127.0.0.1:9", token=CLAUDE)  # app closed: read from the files
    assert yaml.safe_load(off.get_view3d())["counts"]["lights"] >= 9
