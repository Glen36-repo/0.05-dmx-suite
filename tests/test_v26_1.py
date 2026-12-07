"""v26.1 (docs/v26.1-brief.md) without a browser: mirrored aims for mirrored heads (item 9), migration naming, the
point note and the tidy of an already-migrated show (item 3), the calibration's stage size (item 8) and the Layout's
stage layer data (item 10)."""

import shutil
from pathlib import Path

import pytest
import yaml

from dmx_suite import stagegeo as g
from dmx_suite.app import App
from dmx_suite.output import LogDriver
from dmx_suite.showfiles import load_show
from dmx_suite.showpoints import head_aims, starter_points
from dmx_suite.stagepoints import stage_aims

SHOWS = Path(__file__).resolve().parents[1] / "shows"


@pytest.fixture
def app(tmp_path):
    root = tmp_path / "shows"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups", ".state.json", ".giglock"))
    a = App(load_show(root), [LogDriver()])
    yield a
    a.engine.stop()


def _mirror_heads(app):
    """The brief's rig: the live show migrated, both MHL36s upright at x -2.5 / +2.5, y 3, 1.8 m, facing 0 (the
    shipped limits: mh_a tilt 0-75 %, mh_b 0-100 %), stage 8 x 3 m, the starter set."""
    app.store.migrate_points(app.names[0])
    app.reload()
    app.set_room({"stage_width": 8.0, "stage_depth": 3.0})
    app.set_place3d({"mh_a": {"mount": "upright", "pose": "upright", "at": [-2.5, 3.0, 1.8], "face": 0},
                     "mh_b": {"mount": "upright", "pose": "upright", "at": [2.5, 3.0, 1.8], "face": 0}})
    app.store.add_points(starter_points(8.0, 3.0))
    app.reload()


# ---------------------------------------------------------------- item 9: mirrored heads, mirrored aims

def test_mirrored_upright_heads_get_mirrored_aims(app):
    _mirror_heads(app)
    rig = app.engine.rig
    assert rig.limit("mh_a").tilt != rig.limit("mh_b").tilt  # the case that went wrong: unequal tilt limits
    pts = {pid: p for pid, p in rig.points.items() if p.shared and p.at is not None}
    assert len(pts) >= 11
    by_at = {tuple(round(c, 3) for c in p.at): pid for pid, p in pts.items()}
    checked = 0
    for pid, p in pts.items():
        twin = by_at.get((round(-p.at[0], 3), round(p.at[1], 3), round(p.at[2], 3)))
        if twin is None:
            continue
        a, b = head_aims(rig, pid)["mh_a"], head_aims(rig, twin)["mh_b"]
        assert b["pan"] == pytest.approx(1 - a["pan"], abs=0.002), pid
        assert b["tilt"] == pytest.approx(a["tilt"], abs=0.002), pid
        checked += 1
    assert checked >= 9  # every centre point with itself, and L / R pairs (front, audience, jamie / chris)
    # the palettes the engine uses solve the same way
    aims, _ = stage_aims(rig)
    assert aims["kit"]["mh_b"][0] == pytest.approx(1 - aims["kit"]["mh_a"][0], abs=0.002)


def test_aim_point_lands_and_keeps_limits():
    pose = g.HeadPose((2.5, 3.0, 2.1), (0.0, 0.0, -1.5707963267948966))
    for target in [(0.0, 2.6, 0.8), (-2.67, 0.25, 0.0), (2.0, -3.0, 2.6), (0.0, 1.5, 3.0)]:
        a = g.aim_point(pose, target)
        assert a.reachable and a.tilt <= pose.tilt_zero + 1e-6  # the low-tilt solution while it's inside the limits
        hit = g.beam_hit(pose, a.pan, a.tilt, g.height_plane(target[2]))
        assert hit is not None and g.norm(g.sub(hit, target)) < 0.03
    # only the high solution is inside: it's used; nothing inside: the nearest reachable (rule 8)
    hi = g.aim_point(pose, (0.0, 2.6, 0.8), ((0.0, 1.0), (0.55, 1.0)))
    assert hi.reachable and hi.tilt > pose.tilt_zero
    none = g.aim_point(pose, (0.0, 2.6, 0.8), ((0.0, 0.05), (0.45, 0.5)))
    assert not none.reachable and 0.45 <= none.tilt <= 0.5


# ---------------------------------------------------------------- item 3: migrated names, the note, tag colours

LIVE = Path(__file__).parent / "data" / "v26_live_show"


def _live(tmp_path):
    root = tmp_path / "live"
    shutil.copytree(LIVE, root, ignore=shutil.ignore_patterns(".backups", ".state.json"))
    return root


def _doc(root):
    return yaml.safe_load((root / "points.yaml").read_text(encoding="utf-8"))


def test_short_titles():
    from dmx_suite.showpoints import short_title

    assert short_title("drum_kit") == "Drum kit"
    assert short_title("audience_l") == "Audience L"
    assert short_title("stage_front") == "Stage front"
    assert short_title("mh-a_2") == "Mh A 2"


def test_migration_names_points_from_their_ids_and_keeps_the_description_as_the_note(tmp_path):
    from dmx_suite.store import ShowStore

    root = _live(tmp_path)
    ShowStore(root).migrate_points("full")
    pts = _doc(root)["points"]
    assert pts["audience_l"]["name"] == "Audience L" and pts["audience_l"]["note"] == "Audience left, above head height"
    assert pts["drum_kit"]["name"] == "Drum kit" and pts["drum_kit"]["note"].startswith("Drum kit, centre back")
    assert all(len(p["name"]) <= 18 for p in pts.values())
    # the note reaches the Points & zones tab (view) and the file still loads
    from dmx_suite.showpoints import view

    sf = load_show(root, rig="full")
    v = {p["id"]: p for p in view(sf.rig)["points"]}
    assert v["audience_l"]["note"] == "Audience left, above head height"


def test_tidy_of_an_already_migrated_show(tmp_path):
    from dmx_suite.store import ShowStore

    root = _live(tmp_path)
    s = ShowStore(root)
    s.migrate_points("full")
    doc = _doc(root)
    # as v26 left it: the long descriptions as names, no notes; plus a point named by hand since (left alone)
    for p in doc["points"].values():
        if p.get("note"):
            p["name"] = p.pop("note")
    doc["points"]["my_spot"] = {"name": "My own very long spot name", "x": 0.0, "y": 1.0, "z": 0.0}
    (root / "points.yaml").write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    before = (root / "points.yaml").read_text(encoding="utf-8")
    r = s.migrate_points("full")
    assert r["ran"] and r["backup"]
    new = _doc(root)
    assert new["points"]["audience_l"] == {**doc["points"]["audience_l"], "name": "Audience L",
                                           "note": "Audience left, above head height"}
    assert new["points"]["centre"]["name"] == doc["points"]["centre"]["name"]  # 18 or fewer: kept
    assert new["points"]["my_spot"]["name"] == "My own very long spot name"  # not from the migration: kept
    assert any('point audience_l: named "Audience L"' in x for x in new["migration"]["report"])
    assert new["migration"]["tidied"]
    assert (root / ".backups" / r["backup"] / "points.yaml").read_text(encoding="utf-8") == before  # backed up
    again = s.migrate_points("full")  # once only
    assert not again["ran"] and _doc(root) == new


def test_old_daslight_tags_have_colours():
    from dmx_suite.showpoints import TAG_COLOURS, tag_colour

    assert tag_colour(["audience"]) == tag_colour(["ceiling", "safe"]) == TAG_COLOURS["room"]
    assert tag_colour(["safe", "floor"]) == tag_colour(["floor"]) == TAG_COLOURS["stage"]
    assert tag_colour(["band", "safe"]) == TAG_COLOURS["band"]
    assert tag_colour([]) == tag_colour(["odd"]) == "#33d17a"


# ---------------------------------------------------------------- item 7: preview beams

def test_preview_beams_end_on_the_point(app):
    from dmx_suite import showpoints

    _mirror_heads(app)
    rig = app.engine.rig
    for pid in ("kit", "front_c", "jamie", "audience_l"):
        at = rig.points[pid].at
        for fid, a in showpoints.head_aims(rig, pid).items():
            assert a["from"] and a["end"]
            if a["reachable"]:
                assert max(abs(e - t) for e, t in zip(a["end"], at)) < 0.03, (pid, fid, a)
    assert not app.engine.position_override  # a preview never moves a head
    out = showpoints.preview_aims(rig, [0.5, 1.0, 0.0])
    assert set(out) == {"mh_a", "mh_b"}
    assert all(max(abs(e - t) for e, t in zip(a["end"], (0.5, 1.0, 0.0))) < 0.03 for a in out.values() if a["reachable"])


def test_preview_beam_of_an_unreachable_point_stops_short(app):
    from dmx_suite import showpoints

    _mirror_heads(app)
    out = showpoints.preview_aims(app.engine.rig, [-2.5, 3.0, 0.0])  # straight down under an upright head: past 135°
    a = out["mh_a"]
    assert a["reachable"] is False
    assert max(abs(e - t) for e, t in zip(a["end"], (-2.5, 3.0, 0.0))) > 0.1


def test_layout_stage_plan_without_calibration(app):
    """Item 10: the catalogue always carries the stage plan (the one stage size, points with a place coloured by tag,
    zones with their type), calibrated or not; `stage` (heads and beams) stays null until a head is calibrated."""
    from dmx_suite.showpoints import tag_colour

    data = app.store.read("rig", app.names[0])
    data["stage_size"] = {"width": 8, "depth": 3}
    app.store.put("rig", app.names[0], data, "test")
    app.reload()
    rig = app.engine.rig
    cat = app.catalogue()
    assert cat["stage"] is None
    plan = cat["stage_plan"]
    assert (plan["width"], plan["depth"]) == (8.0, 3.0)
    placed = {pid: p for pid, p in rig.points.items() if p.at is not None}
    assert set(plan["points"]) == set(placed)
    for pid, p in placed.items():
        assert plan["points"][pid]["at"] == list(p.at) and plan["points"][pid]["colour"] == tag_colour(list(p.tags))
    assert [z["name"] for z in plan["room_zones"]] == [z.name for z in rig.room_zones]
    assert all("type" in z for z in plan["room_zones"])
