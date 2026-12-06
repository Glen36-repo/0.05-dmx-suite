"""v9 Part E: room zones (rule 8) - no beam passes through a box in the room, for every calibrated head and every
Move FX; going round, holding at the edge, black boxes; safe park. Rule tests under both profiles."""

import copy
import math

import pytest

from dmx_suite import stagegeo as g
from dmx_suite.classify import auto_rig
from dmx_suite.engine import Engine
from dmx_suite.fixtures import parse_patch
from dmx_suite.fxbanks import ITEMS, Pick, can_run, compose
from dmx_suite.look import FixtureLook, Look, parse_look
from dmx_suite.output import LogDriver
from dmx_suite.palettes import Palettes
from dmx_suite.rig import parse_rig
from dmx_suite.roomzones import RoomFollower
from dmx_suite.scenes import ScenePlayer, parse_scene
from dmx_suite.stagepoints import with_stage_points

from conftest import PATCH, RIG, Clock
from rulecheck import _emitters, rule_matrix

HUNG = g.HeadPose((-1.5, 3.0, 3.0), (math.pi, 0.0, 0.3))
UPRIGHT = g.HeadPose((2.0, 3.5, 1.5), (0.0, 0.0, -0.4))
POSES = {"mh_a": HUNG, "mh_b": UPRIGHT}
AUDIENCE = {"name": "Audience eyes", "x": [-4, 4], "y": [-6, 0], "z": [1.0, 2.0]}
BOX = g.Box((-4, 4), (-6, 0), (1.0, 2.0), "Audience eyes")
FPS = 20


def patch_dict():
    p = copy.deepcopy(PATCH)
    p["fixtures"].append({"id": "mh_b", "type": "head", "address": 80, "groups": ["heads"]})
    return p


def rig_dict(zones=(AUDIENCE,), calibrated=True, safe_park=False, speed=100):
    d = copy.deepcopy(RIG)
    d["head_limits"] = {}
    d["zone_speed"] = speed
    if calibrated:
        d["calibration"] = {"stage": {"width": 6, "depth": 4}, "heads": {f: p.to_dict() for f, p in POSES.items()},
                            "safe_park": safe_park}
    if zones:
        d["room_zones"] = [dict(z) for z in zones]
    return d


def engine(**kw):
    patch = parse_patch(patch_dict())
    rig = parse_rig(rig_dict(**kw), patch)
    pal = with_stage_points(Palettes().with_points(rig.points), rig)
    clock = Clock()
    return Engine(rig, [LogDriver()], parse_look({}, patch), clock=clock), rig, pal, clock


def crosses(fid, p):
    return bool(g.beam_crosses(POSES[fid], p[0], p[1], [BOX]))


def path_crosses(fid, a, b):
    f = RoomFollower(POSES[fid], [BOX], 1.0, ((0, 1), (0, 1)))
    return not f.path_clear(a, b)


def hold(e, fid, pan, tilt):
    e.set_look(Look(fixtures={fid: FixtureLook(colour={"red": 1.0}, pan=pan, tilt=tilt)}))


def aim_into(fid):
    """A pan / tilt pointing at an eye-height spot in the audience."""
    return g.aim(POSES[fid], (0.5, -3.0, 1.5))


# ---------------------------------------------------------------- every Move FX

MOVES = [it for it in ITEMS if it.bank == "move"]


@pytest.mark.parametrize("space", ["stage", "head"])
@pytest.mark.parametrize("item", MOVES, ids=[it.id for it in MOVES])
def test_no_move_fx_puts_a_beam_through_the_audience(item, space):
    e, rig, pal, clock = engine()
    ar = auto_rig(rig)
    if not can_run(item, ar):
        pytest.skip(f"{item.id} can't run on this rig")
    layers = compose(Pick(move=item.id, colour="static", palette="neon"), ar, ["#ff0000", "#0000ff"])
    for layer in layers.get("layers", []):
        if layer.get("effect") == "move":
            layer["space"] = space
    sc = parse_scene(layers, rig.patch, pal, "t")
    e.set_source(ScenePlayer(sc, rig, clock()))
    last = {}
    for _ in range(60 * FPS):
        clock.t += 1 / FPS
        e.tick()
        for fid in POSES:
            p = e.rules.out_position[fid]
            assert not crosses(fid, p), f"{item.id} {space}: {fid} beam into the audience at {p}"
            if fid in last:
                assert not path_crosses(fid, last[fid], p), f"{item.id} {space}: {fid} swept through the audience"
            last[fid] = p


# ---------------------------------------------------------------- going round, holding, black

def test_a_sweep_through_the_box_goes_round_never_faster_than_the_zone_speed():
    """mh_a (hung) sweeps its spot from the stage edge on the left, deep into the audience and out to the stage
    edge on the right: its beam never goes through eye height there, and it never moves faster than the zone
    speed while held or going round."""
    f = RoomFollower(HUNG, [BOX], 1.0, ((0, 1), (0, 1)))
    way = [(-3.0, -0.3, 0.0), (0.0, -4.0, 0.0), (3.0, -0.3, 0.0)]
    targets = []
    for (x0, y0, _z0), (x1, y1, _z1) in zip(way, way[1:], strict=False):
        for k in range(3 * FPS):
            s = k / (3 * FPS)
            targets.append((x0 + (x1 - x0) * s, y0 + (y1 - y0) * s, 0.0))
    targets += [way[-1]] * (6 * FPS)  # then hold the end, so it catches up
    cur, t, out, held = None, 0.0, [], []
    for tgt in targets:
        a = g.aim(HUNG, tgt, cur)
        cur = (a.pan, a.tilt)
        t += 1 / FPS
        was = f.engaged
        out.append(f.step(cur, t))
        held.append(was and f.engaged)  # a step taken while going round / holding
    assert any(crosses("mh_a", (g.aim(HUNG, tg).pan, g.aim(HUNG, tg).tilt)) for tg in targets)  # they do go through
    assert any(held)
    for i, (p, q) in enumerate(zip(out, out[1:], strict=False)):
        assert not crosses("mh_a", q) and not path_crosses("mh_a", p, q)
        if held[i + 1]:
            assert math.hypot(q[0] - p[0], q[1] - p[1]) <= 1.0 / FPS + 1e-9  # never faster than the zone speed
    end = g.aim(HUNG, way[-1], cur)
    assert out[-1] == pytest.approx((end.pan, end.tilt), abs=1e-9)  # back on target


def test_a_target_in_the_box_holds_at_the_edge_then_catches_up():
    f = RoomFollower(UPRIGHT, [BOX], 1.0, ((0, 1), (0, 1)))
    safe = g.aim(UPRIGHT, (0.5, 1.0, 0.0))
    inside = aim_into("mh_b")
    t = 0.0
    p = f.step((safe.pan, safe.tilt), t)
    for _ in range(3 * FPS):
        t += 1 / FPS
        p = f.step((inside.pan, inside.tilt), t)
        assert not crosses("mh_b", p)
    held = p
    t += 1 / FPS
    assert f.step((inside.pan, inside.tilt), t) == held  # holds at the edge, no wandering round
    for _ in range(3 * FPS):
        t += 1 / FPS
        p = f.step((safe.pan, safe.tilt), t)
    assert p == (safe.pan, safe.tilt)


def test_black_box_doesnt_move_the_head_and_turns_its_colour_off():
    e, rig, pal, clock = engine(zones=({**AUDIENCE, "black": True},))
    a = aim_into("mh_b")
    hold(e, "mh_b", a.pan, a.tilt)
    clock.t += 0.1
    e.tick()
    assert e.rules.out_position["mh_b"] == pytest.approx((a.pan, a.tilt), abs=1e-6)
    assert set(_emitters(e, "mh_b")) == {0}


def test_no_room_zones_or_no_calibration_changes_nothing():
    a = aim_into("mh_b")
    outs = []
    for kw in ({"zones": ()}, {"calibrated": False}):
        e, *_rest, clock = engine(**kw)
        hold(e, "mh_b", a.pan, a.tilt)
        clock.t += 0.1
        e.tick()
        outs.append((e.rules.out_position["mh_b"], bytes(e.frames[0])))
    assert outs[0][0] == pytest.approx((a.pan, a.tilt), abs=1e-6) and outs[0] == outs[1]


def test_uncalibrated_heads_get_a_warning():
    patch = parse_patch(patch_dict())
    d = rig_dict()
    d["calibration"]["heads"].pop("mh_b")
    rig = parse_rig(d, patch)
    pal = with_stage_points(Palettes().with_points(rig.points), rig)
    assert any("mh_b isn't calibrated" in w for w in pal.warnings)


# ---------------------------------------------------------------- safe park

def test_safe_park_points_at_the_floor_in_front_and_never_through_a_zone():
    e, rig, pal, clock = engine(safe_park=True)
    a = aim_into("mh_a")
    hold(e, "mh_a", a.pan, a.tilt)
    e.set_blackout(True)
    for _ in range(3 * FPS):
        clock.t += 1 / FPS
        e.tick()
        for fid in ("mh_a", "mh_b"):
            assert not crosses(fid, e.rules.out_position[fid])
    for fid, pose in POSES.items():  # the spot in front of the head, or the nearest it can reach (an upright head
        want = g.aim(pose, (pose.pos[0], pose.pos[1] - 0.5, 0.0))  # can't point straight down at its own feet)
        hit = g.beam_hit(pose, *e.rules.out_position[fid])
        assert g.norm(g.sub(hit, g.beam_hit(pose, want.pan, want.tilt))) < 0.01  # same spot (either way round)
        assert hit is not None and hit[1] < pose.pos[1]  # on the floor, downstage of the head
    e.set_blackout(False)  # the look's position comes back
    clock.t += 3
    e.tick()
    assert not crosses("mh_a", e.rules.out_position["mh_a"])


def test_safe_park_is_off_by_default():
    e, rig, pal, clock = engine()
    hold(e, "mh_a", 0.4, 0.6)
    e.set_blackout(True)
    clock.t += 0.1
    e.tick()
    assert e.rules.out_position["mh_a"] == pytest.approx((0.4, 0.6), abs=1e-6)


# ---------------------------------------------------------------- the rules, both profiles

def test_room_zones_keep_the_rules_under_both_profiles():
    rig = {"calibration": {"heads": {"mh_a": HUNG.to_dict()}}, "room_zones": [AUDIENCE], "head_limits": {}}
    target = g.aim(HUNG, (0.5, -3.0, 1.5))

    def action(e, clock):
        e.set_look(Look(fixtures={"mh_a": FixtureLook(colour={"red": 1.0}, pan=target.pan, tilt=target.tilt)}))

    def after(e, clock):
        assert not g.beam_crosses(HUNG, *e.rules.out_position["mh_a"], [BOX])

    rule_matrix(action, seconds=1.0, rig=rig, unused=("bar_1", "bar_2", "wash", "uk"), after=after)


# ---------------------------------------------------------------- editing (wizard / Claude)

def test_room_zone_editing_on_the_app(tmp_path):
    import shutil

    import yaml
    from test_autopilot import SHOWS

    from dmx_suite.app import App
    from dmx_suite.showfiles import load_show
    from dmx_suite.store import LockedError

    root = tmp_path / "shows"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups"))
    app = App(load_show(root), [LogDriver()], log_dir=tmp_path / "logs")
    act = lambda **b: app.calibration.action(b)  # noqa: E731
    s = act(action="room_zone", zone=AUDIENCE)
    assert s["room_zones"] == [{"name": "Audience eyes", "x": [-4.0, 4.0], "y": [-6.0, 0.0], "z": [1.0, 2.0], "black": False,
                                "type": "keep_out"}]  # v26 B3: one zone model with a type
    s = act(action="room_zone", old_name="Audience eyes", zone={**AUDIENCE, "name": "Front rows", "black": True})
    assert [z["name"] for z in s["room_zones"]] == ["Front rows"] and s["room_zones"][0]["black"]
    with pytest.raises(Exception, match="must be less than"):
        act(action="room_zone", zone={**AUDIENCE, "x": [4, -4]})
    s = act(action="safe_park", on=True)
    assert s["safe_park"] is True  # stored; it parks calibrated heads only
    # v26 B3: zones and safe park are show-wide (points.yaml), not in the rig
    pts = yaml.safe_load((root / "points.yaml").read_text(encoding="utf-8"))
    assert pts["safe_park"] is True and pts["zones"][0]["name"] == "Front rows" and pts["zones"][0]["type"] == "black"
    rig = yaml.safe_load((root / "rigs" / f"{app.names[0]}.yaml").read_text(encoding="utf-8"))
    assert "room_zones" not in rig and "safe_park" not in (rig.get("calibration") or {})
    app.autopilot.set_on(True, 0.0)  # rig edits are fine while a show runs ...
    act(action="room_zone_delete", name="Front rows")
    app.autopilot.set_on(False, 0.0)
    app.set_gig_lock(True)  # ... but not under gig lock
    with pytest.raises(LockedError):
        act(action="room_zone", zone=AUDIENCE)


# ---------------------------------------------------------------- v10: circle room zones (upright cylinders)

PILLAR = {"name": "Pillar", "shape": "circle", "centre": [0.0, 2.0], "radius": 0.5, "z": [0.0, 3.0]}


def test_circle_room_zone_parses_and_round_trips():
    from dmx_suite.fixtures import ConfigError
    from dmx_suite.stagecal import parse_room_zones, room_zone_dict

    b = parse_room_zones([PILLAR])[0]
    assert b.shape == "circle" and b.centre == (0.0, 2.0) and b.radius == 0.5 and b.x == (-0.5, 0.5)
    assert room_zone_dict(b) == PILLAR
    assert parse_room_zones([AUDIENCE])[0].shape == "box"  # no shape = a box (v9 files unchanged)
    assert room_zone_dict(parse_room_zones([AUDIENCE])[0]) == {**AUDIENCE, "x": [-4, 4]}
    with pytest.raises(ConfigError, match="box or circle"):
        parse_room_zones([{**PILLAR, "shape": "star"}])
    with pytest.raises(ConfigError, match="a circle has"):
        parse_room_zones([{**PILLAR, "x": [0, 1]}])
    with pytest.raises(ConfigError, match="radius"):
        parse_room_zones([{**PILLAR, "radius": 0}])


def test_segment_against_a_cylinder():
    c = g.Box((-0.5, 0.5), (1.5, 2.5), (0.0, 3.0), "Pillar", shape="circle")
    assert g.segment_hits_box((-2, 2, 1), (2, 2, 1), c)  # straight through the middle
    assert not g.segment_hits_box((-2, 2.6, 1), (2, 2.6, 1), c)  # just past it
    assert not g.segment_hits_box((0.48, 2.48, 0.5), (0.49, 2.49, 0.5), c)  # in the box's corner, outside the circle
    assert g.segment_hits_box((0.48, 2.48, 0.5), (0.49, 2.49, 0.5), g.Box(c.x, c.y, c.z))  # ... which a box would hit
    assert not g.segment_hits_box((-2, 2, 3.5), (2, 2, 3.2), c)  # over the top
    assert g.segment_hits_box((0, 2, 5), (0, 2, 1), c)  # straight down into it
    assert c.contains((0.1, 2.1, 1.0)) and not c.contains((0.45, 2.45, 1.0))


def test_circle_room_zone_keeps_the_rules_under_both_profiles():
    pillar = {"name": "Pillar", "shape": "circle", "centre": [0.5, -3.0], "radius": 1.0, "z": [0.0, 2.0]}
    rig = {"calibration": {"heads": {"mh_a": HUNG.to_dict()}}, "room_zones": [pillar], "head_limits": {}}
    cyl = g.Box((-0.5, 1.5), (-4.0, -2.0), (0.0, 2.0), "Pillar", shape="circle")
    target = g.aim(HUNG, (0.5, -3.0, 1.0))

    def action(e, clock):
        e.set_look(Look(fixtures={"mh_a": FixtureLook(colour={"red": 1.0}, pan=target.pan, tilt=target.tilt)}))

    def after(e, clock):
        assert g.beam_crosses(HUNG, target.pan, target.tilt, [cyl])  # the target would put the beam through it
        assert not g.beam_crosses(HUNG, *e.rules.out_position["mh_a"], [cyl])

    rule_matrix(action, seconds=1.0, rig=rig, unused=("bar_1", "bar_2", "wash", "uk"), after=after)


def test_room_zones_action_sets_the_whole_list(tmp_path):
    import shutil

    from test_autopilot import SHOWS

    from dmx_suite.app import App
    from dmx_suite.showfiles import load_show
    from dmx_suite.store import LockedError

    root = tmp_path / "shows"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups"))
    app = App(load_show(root), [LogDriver()], log_dir=tmp_path / "logs")
    s = app.calibration.action({"action": "room_zones", "zones": [AUDIENCE, PILLAR]})
    assert [z["name"] for z in s["room_zones"]] == ["Audience eyes", "Pillar"] and s["room_zones"][1]["shape"] == "circle"
    assert app.engine.rig.room_zones[1].shape == "circle"  # live at once (rule 8)
    s = app.calibration.action({"action": "room_zones", "zones": []})
    assert s["room_zones"] == [] and "room_zones" not in app.store.read("rig", app.names[0])
    with pytest.raises(Exception, match="a list"):
        app.calibration.action({"action": "room_zones", "zones": {}})
    app.set_gig_lock(True)
    with pytest.raises(LockedError):
        app.calibration.action({"action": "room_zones", "zones": [AUDIENCE]})
