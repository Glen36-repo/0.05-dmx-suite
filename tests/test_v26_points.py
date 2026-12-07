# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v26 B3 (#88): show-wide stage points in metres (points.yaml) shared by every rig, per-head aims (pose /
approximate / fallback) with fine offsets, the starter set, one zone model (keep_out / black / allowed) with the
Audience zone, safe park, the migration of the live show (fixture: tests/data/v26_live_show) with its report and
backup, gig lock, MCP."""

import math
import shutil
from pathlib import Path

import pytest
import yaml
from test_web import CLAUDE, call, running  # noqa: F401 - pytest fixture

from dmx_suite import stagegeo as g
from dmx_suite.claude_tools import DmxTools
from dmx_suite.fixtures import ConfigError
from dmx_suite.rig import load_rig
from dmx_suite.roomzones import RoomFollower
from dmx_suite.showfiles import check_all, load_show
from dmx_suite.showpoints import EDGE_POINTS, audience_zone, head_aims, parse_doc, starter_points, view, zone_warnings
from dmx_suite.stagecal import parse_room_zones
from dmx_suite.store import LockedError, ShowStore

LIVE = Path(__file__).parent / "data" / "v26_live_show"
POSE_A = g.HeadPose((-2.0, 3.5, 3.0), (math.pi, 0.0, 0.2))  # mh_a hung over the back of the stage


def _copy(tmp_path, src=LIVE):
    root = tmp_path / "shows"
    shutil.copytree(src, root, ignore=shutil.ignore_patterns(".backups", ".state.json"))
    return root


def _calibrate(root, rig="full"):
    p = root / "rigs" / f"{rig}.yaml"
    d = yaml.safe_load(p.read_text(encoding="utf-8"))
    d["calibration"] = {"heads": {"mh_a": {**POSE_A.to_dict(), "source": "match"}}}
    d.setdefault("head_limits", {}).pop("mh_a", None)
    p.write_text(yaml.safe_dump(d, sort_keys=False), encoding="utf-8")


def _points(root):
    return yaml.safe_load((root / "points.yaml").read_text(encoding="utf-8"))


def lands(pose, pan, tilt, target, tol=0.03):
    hit = g.beam_hit(pose, pan, tilt, g.height_plane(target[2]))
    return hit is not None and g.norm(g.sub(hit, tuple(target))) < tol


# ---------------------------------------------------------------- the file

def test_parse_doc_and_bad_input():
    kit = {"name": "Kit", "x": 0, "y": 2.6, "z": 0.8, "tags": ["band"], "fine": {"mh_a": {"pan": 0.01, "tilt": 0}},
           "fallback": {"mh_b": {"pan": 0.4, "tilt": 0.3}}}
    sp = parse_doc({"points": {"kit": kit},
                    "zones": [{"name": "Audience", "type": "keep_out", "x": [-5, 5], "y": [-6, -0.5], "z": [1, 2]},
                              {"name": "Stage", "type": "allowed", "x": [-4, 4], "y": [0, 3], "z": [0, 3]}],
                    "safe_park": True})
    assert sp.points["kit"].at == (0.0, 2.6, 0.8) and sp.points["kit"].fine == {"mh_a": (0.01, 0.0)}
    assert [z.type for z in sp.zones] == ["keep_out", "allowed"] and sp.safe_park is True
    for bad, msg in (({"points": {"Kit": {"x": 0, "y": 0}}}, "lower case"), ({"points": {"k": {"x": 0}}}, "name, x, y"),
                     ({"points": {"k": {"x": 0, "y": 0, "fine": {"mh_a": {"pan": 0.5, "tilt": 0}}}}}, "-0.25"),
                     ({"zones": [{"name": "z", "type": "wall", "x": [0, 1], "y": [0, 1], "z": [0, 1]}]},
                      "keep_out, black or allowed"),
                     ({"safe_park": "yes"}, "true or false"), ({"stuff": 1}, "points, zones")):
        with pytest.raises(ConfigError, match=msg):
            parse_doc(bad)


def test_a_point_made_on_full_shows_on_2_bars(tmp_path):
    root = _copy(tmp_path)
    s = ShowStore(root)
    s.put_point("full", "singer", {"name": "Singer", "x": 0.0, "y": 1.0, "z": 1.6, "tags": ["band"]})
    assert _points(root)["points"]["singer"] == {"name": "Singer", "x": 0.0, "y": 1.0, "z": 1.6, "tags": ["band"]}
    for rig in ("full", "2_bars", "small"):
        pt = load_show(root, rig=rig).rig.points["singer"]
        assert pt.shared and pt.at == (0.0, 1.0, 1.6) and pt.label == "Singer"
    assert "singer" not in (yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8")).get("positions") or {})


def test_editing_a_legacy_rig_point_moves_it_show_wide(tmp_path):
    root = _copy(tmp_path)
    ShowStore(root).put_point("full", "drums", {"at": [0, 2.6, 1.0]}, merge=True)
    pt = _points(root)["points"]["drums"]
    assert (pt["x"], pt["y"], pt["z"]) == (0.0, 2.6, 1.0) and pt["fallback"]["mh_a"] == {"pan": 0.43, "tilt": 0.31}
    assert "drums" not in (yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8")).get("positions") or {})


# ---------------------------------------------------------------- aims

def test_pose_approximate_fallback_and_fine(tmp_path):
    root = _copy(tmp_path)
    _calibrate(root)
    target = (0.4, 2.0, 0.0)
    s = ShowStore(root)
    s.put_point("full", "spot", {"x": target[0], "y": target[1], "z": target[2],
                                 "fallback": {"mh_b": {"pan": 0.33, "tilt": 0.22}}})
    sf = load_show(root)
    pan, tilt = sf.palettes.position("spot", "mh_a", "t")
    assert lands(POSE_A, pan, tilt, target)  # a head with a pose aims at x / y / z
    assert sf.palettes.position("spot", "mh_b", "t") == (0.33, 0.22)  # no pose (no mount set): the fallback
    assert head_aims(sf.rig, "spot")["mh_b"]["by"] == "fallback" and head_aims(sf.rig, "spot")["mh_a"]["by"] == "pose"
    # fine offset on the solved aim
    s.put_point("full", "spot", {"fine": {"mh_a": {"pan": 0.01, "tilt": -0.005}}}, merge=True)
    p2, t2 = load_show(root).palettes.position("spot", "mh_a", "t")
    assert p2 == pytest.approx(pan + 0.01, abs=1e-6) and t2 == pytest.approx(tilt - 0.005, abs=1e-6)
    # mh_b's mount set (Moving heads tab): approximate pose from its 3D place, aims by itself now
    d = yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8"))
    d["mount"] = {"mh_b": "hung"}
    d["place3d"] = {"mh_b": {"at": [2.0, 3.0, 3.0], "pose": "hung"}}
    (root / "rigs" / "full.yaml").write_text(yaml.safe_dump(d, sort_keys=False), encoding="utf-8")
    rig = load_show(root).rig
    a = head_aims(rig, "spot")["mh_b"]
    assert a["by"] == "approximate" and (a["pan"], a["tilt"]) != (0.33, 0.22)
    assert lands(rig.aim_pose("mh_b"), a["pan"], a["tilt"], target)


def test_starter_set_from_8_by_3():
    st = starter_points(8.0, 3.0, 3.0)
    assert list(st) == ["front_l", "front_c", "front_r", "kit", "jamie", "chris", "stew", "glen", "audience_l",
                        "audience_r", "ceiling"]
    assert (st["front_l"]["x"], st["front_r"]["x"], st["front_c"]["y"]) == (-2.667, 2.667, 0.25)
    assert (st["kit"]["name"], st["kit"]["y"], st["kit"]["z"], st["kit"]["tags"]) == ("Kit (Callen)", 2.61, 0.8, ["band"])
    assert st["ceiling"]["z"] == 3.0 and st["audience_l"]["y"] < 0 and st["stew"]["tags"] == ["band"]
    assert {t for p in st.values() for t in p["tags"]} == {"band", "stage", "room"}


def test_starter_set_through_the_api(running):
    app, url, root = running
    app.set_room({"stage_width": 8.0, "stage_depth": 3.0})
    st, r = call(url + "/api/points/show", "POST", {"action": "starter"})
    # the shipped Full rig already has audience_l / audience_r / ceiling (legacy rig points): left alone
    assert st == 200 and len(r["added"]) == 8 and "ceiling" not in r["added"]
    assert "kit" in app.engine.rig.points and app.engine.rig.points["kit"].at == (0.0, 2.61, 0.8)
    st, r = call(url + "/api/points/show", "POST", {"action": "starter"})
    assert r["added"] == []
    st, v = call(url + "/api/points/show")
    assert any(p["id"] == "jamie" and p["colour"] == "#f5a524" for p in v["points"])


def test_test_point_moves_every_head_it_can(running):
    app, url, root = running
    app.ctl.select_look()  # Test moves the heads: not while a show runs
    app.store.put_point(app.names[0], "spot", {"x": 0, "y": 1, "z": 0, "fallback": {"mh_a": {"pan": 0.4, "tilt": 0.3},
                                                                                 "mh_b": {"pan": 0.6, "tilt": 0.3}}})
    app.reload()
    st, r = call(url + "/api/points/show", "POST", {"action": "test", "id": "spot"})
    assert st == 200 and r["moved"] == ["mh_a", "mh_b"]
    assert app.engine.position_override["mh_b"] == pytest.approx((0.6, 0.3))
    app.set_gig_lock(True)
    st, _ = call(url + "/api/points/show", "POST", {"action": "test", "id": "spot"})
    assert st >= 400
    app.set_gig_lock(False)


# ---------------------------------------------------------------- zones

def _follower(zones):
    return RoomFollower(POSE_A, parse_room_zones(zones), 1.0, ((0.0, 1.0), (0.0, 1.0)))


def test_audience_zone_blocks_a_sweep_through_it():
    z = audience_zone(8.0, 3.0)
    assert z == {"name": "Audience", "type": "keep_out", "x": [-5.0, 5.0], "y": [-6.0, -0.5], "z": [1.0, 2.0]}
    rf = _follower([z])
    start = g.aim(POSE_A, (0.0, 1.0, 0.0))  # on the stage
    end = g.aim(POSE_A, (0.0, -10.0, 0.0))  # far out over the audience floor: its beam crosses the zone
    assert rf.clear((start.pan, start.tilt)) and not rf.clear((end.pan, end.tilt))
    out = None
    for i in range(400):  # a sweep from the stage out over the audience
        k = min(1.0, i / 100)
        out = rf.step((start.pan + (end.pan - start.pan) * k, start.tilt + (end.tilt - start.tilt) * k), i * 0.025)
        assert rf.clear(out), f"frame {i}: the beam went through the audience zone"
    assert out != (end.pan, end.tilt)


def test_allowed_zone_keeps_beams_inside():
    rf = _follower([{"name": "Stage", "type": "allowed", "x": [-4, 4], "y": [0, 3], "z": [0, 3]}])
    inside = g.aim(POSE_A, (0.0, 1.5, 0.0))
    outside = g.aim(POSE_A, (0.0, -3.0, 0.0))
    assert rf.clear((inside.pan, inside.tilt)) and not rf.clear((outside.pan, outside.tilt))
    out = None
    for i in range(400):
        out = rf.step((outside.pan, outside.tilt), i * 0.025)
        assert rf.clear(out)
    hit = g.beam_hit(POSE_A, out[0], out[1])
    assert hit is not None and -4 <= hit[0] <= 4 and 0 <= hit[1] <= 3  # held at the edge, still on the stage


def test_point_inside_a_zone_warns(tmp_path):
    root = _copy(tmp_path)
    s = ShowStore(root)
    s.put_zone({"name": "Audience", "type": "keep_out", "x": [-5, 5], "y": [-6, -0.5], "z": [1, 2]})
    s.put_point("full", "crowd", {"x": 0, "y": -2, "z": 1.5})
    rig = load_show(root).rig
    assert zone_warnings(rig) == ["point crowd is inside zone Audience"]
    assert any("point crowd is inside zone Audience" in p for p in check_all(root))
    assert view(rig)["zones"][0]["type"] == "keep_out"


def test_zone_type_change_and_safe_park_are_show_wide(tmp_path):
    root = _copy(tmp_path)
    s = ShowStore(root)
    s.put_zone({"name": "Pillar", "shape": "circle", "centre": [2, 1], "radius": 0.5, "z": [0, 3]})
    s.put_zone({"name": "Pillar", "type": "black", "shape": "circle", "centre": [2, 1], "radius": 0.5, "z": [0, 3]}, "Pillar")
    s.set_safe_park(True)
    for rig in ("full", "2_bars"):
        r = load_show(root, rig=rig).rig
        assert [(z.name, z.type) for z in r.room_zones] == [("Pillar", "black")] and r.safe_park is True
    s.set_safe_park(False)
    assert _points(root)["safe_park"] is False and load_show(root).rig.safe_park is False


def test_gig_lock_refuses_point_and_zone_writes(tmp_path):
    root = _copy(tmp_path)
    s = ShowStore(root, lambda: True)
    with pytest.raises(LockedError):
        s.put_point("full", "x", {"x": 0, "y": 1})
    with pytest.raises(LockedError):
        s.put_zone({"name": "Z", "x": [0, 1], "y": [0, 1], "z": [0, 1]})
    with pytest.raises(LockedError):
        s.set_safe_park(True)
    assert not (root / "points.yaml").exists()


# ---------------------------------------------------------------- migration (the live show)

def test_migration_of_the_live_show(tmp_path):
    root = _copy(tmp_path)
    before = {p.name: p.read_text(encoding="utf-8") for p in (root / "rigs").glob("*.yaml")}
    s = ShowStore(root)
    preview = s.migrate_points("full", dry_run=True)
    assert preview["preview"] and not (root / "points.yaml").exists()  # a preview writes nothing
    r = s.migrate_points("full")
    assert r["ran"] and r["backup"] and r["report"] == preview["report"]
    doc = _points(root)
    pts = doc["points"]
    assert sorted(pts) == ["audience_l", "audience_r", "ceiling", "centre", "drum_kit", "drums", "guitar_l", "guitar_r",
                           "stage_front", "vocals"]  # the ten usable points; the edge points aren't points
    assert not set(EDGE_POINTS) & set(pts)
    # word places -> metres from the rig's stage size; the angles kept as the fallback
    w, d = (load_rig(root / "rigs" / "2_bars.yaml", load_show(root).patch).stage_dims or (None, None))
    assert w is None  # no stage_size in the live show: the stage plan's extent is used
    dk = pts["drum_kit"]
    assert dk["x"] == 0.0 and dk["z"] == 1.2 and dk["y"] > 0 and dk["fallback"]["mh_a"] == {"pan": 0.42, "tilt": 0.3}
    assert pts["guitar_l"]["x"] < 0 < pts["guitar_r"]["x"] and pts["stage_front"]["z"] == 0.0
    assert pts["ceiling"]["z"] == 3.0
    # duplicates merge by name: 2_bars first (name order), Full's angles only fill gaps
    assert pts["drums"]["fallback"]["mh_a"] == {"pan": 0.44, "tilt": 0.32} and pts["drums"]["name"] == "Drums"
    assert pts["drums"]["note"] == "Drums (2 bars copy)"  # v26.1: a short name from the id, the description as the note
    # the edge points became 2_bars head limits (narrowed only)
    two = yaml.safe_load((root / "rigs" / "2_bars.yaml").read_text(encoding="utf-8"))
    assert two["head_limits"]["mh_a"] == {"pan": [30.0, 68.0], "tilt": [2.0, 44.1]}  # tilt kept inside the old 44.1 %
    assert two["head_limits"]["mh_b"] == {"pan": [32.0, 70.0], "tilt": [4.0, 60.0]}
    assert "positions" not in two
    full = yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8"))
    assert "positions" not in full and full["head_limits"]["mh_a"]["tilt"] == [0, 44.1]  # Full's limits untouched
    # the Audience zone and safe park
    assert [z["name"] for z in doc["zones"]] == ["Audience"] and doc["zones"][0]["type"] == "keep_out"
    assert doc["zones"][0]["z"] == [1.0, 2.0] and doc["safe_park"] is True
    rep = doc["migration"]["report"]
    assert any("pan_in_extent dropped" in x for x in rep) and any("mh_a pan limit 30.0-68.0 %" in x for x in rep)
    assert any("zone Audience: added" in x for x in rep) and any("point drums: merged from rig full" in x for x in rep)
    # every rig loads with the show-wide points, the scenes still find theirs
    for rig in ("full", "2_bars", "small"):
        sf = load_show(root, rig=rig)
        assert sorted(sf.rig.points) == sorted(pts) and sf.rig.safe_park
    assert [p for p in check_all(root) if not p.startswith("warning")] == []
    # backed up: the originals are in the backup
    bdir = root / ".backups" / r["backup"]
    for name in ("full.yaml", "2_bars.yaml"):  # the rigs it changed (small had nothing to move)
        assert (bdir / "rigs" / name).read_text(encoding="utf-8") == before[name]
    # once only
    again = s.migrate_points("full")
    assert not again["ran"] and again["report"] == rep


def test_migration_on_a_new_show_adds_the_audience_zone(tmp_path):
    from test_web import SHOWS

    root = _copy(tmp_path, SHOWS)
    r = ShowStore(root).migrate_points("full")
    doc = _points(root)
    assert r["ran"] and doc["safe_park"] is True and doc["zones"][0]["name"] == "Audience"
    assert "drum_kit" in doc["points"]  # the starter show's points move too


def test_migration_keeps_rig_zones_and_turns_black_into_a_type(tmp_path):
    root = _copy(tmp_path)
    p = root / "rigs" / "full.yaml"
    d = yaml.safe_load(p.read_text(encoding="utf-8"))
    d["room_zones"] = [{"name": "Front rows", "x": [-4, 4], "y": [-3, 0], "z": [1, 2], "black": True}]
    d["calibration"] = {"heads": {"mh_a": POSE_A.to_dict()}, "safe_park": False}
    p.write_text(yaml.safe_dump(d, sort_keys=False), encoding="utf-8")
    ShowStore(root).migrate_points("full")
    doc = _points(root)
    assert [(z["name"], z["type"]) for z in doc["zones"]] == [("Front rows", "black"), ("Audience", "keep_out")]
    full = yaml.safe_load(p.read_text(encoding="utf-8"))
    assert "room_zones" not in full and "safe_park" not in full["calibration"]


# ---------------------------------------------------------------- MCP

def test_mcp_list_and_migrate_points(running):
    app, url, root = running
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    prev = yaml.safe_load(t.migrate_points())
    assert any("Audience" in line for line in list(prev.values())[0])
    assert not (root / "points.yaml").exists()  # read-only
    assert "added" in t.starter_points()
    out = yaml.safe_load(t.list_points())
    assert "kit" in out["points"] and out["points"]["kit"]["name"] == "Kit (Callen)" and "legacy_rig_points" in out
    t.save_point("full", "mic", "{name: Mic, x: 0, y: 0.5, z: 1.5, tags: [band]}")
    assert yaml.safe_load(t.list_points())["points"]["mic"]["at"] == [0.0, 0.5, 1.5]
    z = yaml.safe_load(t.room_zones())
    assert z["room_zones"] == [] or all("type" in x for x in z["room_zones"])

