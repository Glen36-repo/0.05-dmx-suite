# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v22 items 1 and 2: Axis set. Solver: 300 random heads (every mount x pan invert) with 0-1 degree touch noise ->
95 % of aims within 10.5 cm at 6 m, all within 15 cm (v22.2 line touches: 10 cm before, with wall heights); line
touches anywhere along the line (floor, wall, between) solve, and old wall / floor touches still do; Z is needed;
one sideways touch needs Y unless the pan direction is known (a stand / pose); a wrong mount or an X touched toward
stage right is refused naming the touch; a line touch almost under the head is refused; a touch 4 degrees off flags
that 6 degrees sideways shows amber on X and Y; Copy to pair mirrors exactly;
Axis set and Beam match agree on the same head. Session: start / touch / solve / test / save on the running app,
source: axis, the badge, resumable touches, a limited head's touch refused, rule 8 for every jog and test click under
both profiles, gig lock, the MCP tools."""

import math
import random

import pytest
import yaml
from test_autopilot import app  # noqa: F401 - pytest fixture
from test_web import CLAUDE, running  # noqa: F401 - pytest fixture

from dmx_suite import stagegeo as g
from dmx_suite.claude_tools import DmxTools

from rulecheck import PROFILES, build

MOUNTS = ("upright", "hung", "side_l", "side_r")


def _perturb(d, deg, rng):
    r = g.unit(g.cross(d, g.unit((rng.gauss(0, 1), rng.gauss(0, 1), rng.gauss(0, 1)))))
    return g.mat_vec(g.rotation(g.scale(r, math.radians(deg))), d)


def _touch(truth, d, rng=None, noise=0.0):
    if noise:
        d = _perturb(d, noise, rng)
    a = g.aim(truth, g.add(truth.pos, g.scale(d, 5.0)))
    return (a.pan, a.tilt)


def _floor(truth, axis_vec, rng, noise):
    k = rng.uniform(1.5, 4.0)
    p = (truth.pos[0] + axis_vec[0] * k, truth.pos[1] + axis_vec[1] * k, 0.0)
    return _touch(truth, g.unit(g.sub(p, truth.pos)), rng, noise)


def _truth(rng, mount, level=2.0, sign=None):
    hung = mount == "hung"
    pos = (rng.uniform(-3, 3), rng.uniform(0.5, 3.5), rng.uniform(1.8, 3.5) if hung else rng.uniform(0.3, 2.0))
    face = rng.uniform(-180, 180) if mount in ("upright", "hung") else rng.uniform(-40, 40)
    lev = (math.radians(rng.uniform(-level, level)), math.radians(rng.uniform(-level, level)), 0.0)
    m = g.mat_mul(g.rotation(lev), g.mount_frame(mount, face))
    s = sign if sign is not None else rng.choice((1.0, -1.0))
    return g.HeadPose(pos, g.rotvec(m), rng.uniform(0.45, 0.55), s * 540.0, 270.0)


def _touches(truth, mount, rng, noise=1.0, refs=("line",), y_dir=-1.0):
    """refs: the label written; `line` (v22.2) lands on the wall or the floor line at random, wall / floor (v22) as
    named."""
    out = {"z": ("z", _touch(truth, g.MATCH_AXES[mount], rng, noise * rng.random()))}
    for axis in g.axis_steps(mount)[1:]:
        vec = g.axis_target(axis, mount, y_dir)
        if axis == "down":
            out[axis] = ("down", _touch(truth, vec, rng, noise * rng.random()))
            continue
        ref = rng.choice(refs)
        where = rng.choice(("wall", "floor")) if ref == "line" else ref
        nz = noise * rng.random()
        out[axis] = (ref, _touch(truth, vec, rng, nz) if where == "wall" else _floor(truth, vec, rng, nz))
    return out


def _miss_cm(truth, est, rng, n=25):
    worst = 0.0
    for _ in range(n):
        a = g.aim(truth, (rng.uniform(-3, 3), rng.uniform(0, 4), 0.0))
        worst = max(worst, g.angle(g.beam(truth, a.pan, a.tilt), g.beam(est, a.pan, a.tilt)) * 600)
    return worst


def test_solver_noise_target_300_heads():
    rng = random.Random(22)
    miss = []
    for i in range(300):
        mount = MOUNTS[i % 4]
        truth = _truth(rng, mount, level=0.0)  # the yoke hangs plumb (see test_off_level_costs_accuracy)
        y_dir = -1.0 if truth.pos[1] > 2.0 else 1.0
        fit = g.axis_pose(truth.pos, mount, _touches(truth, mount, rng, y_dir=y_dir), y_dir=y_dir)
        assert fit.pan_invert == (truth.pan_range < 0), (i, mount)
        miss.append(_miss_cm(truth, fit.pose, rng))
    miss.sort()
    assert miss[int(0.95 * len(miss))] <= 10.5, miss[-20:]
    assert miss[-1] <= 15.0, miss[-5:]


def test_off_level_costs_accuracy_but_stays_inside_the_documented_figure():
    """The solve assumes the yoke is plumb (a level fit isn't stable with 1 degree touches): a stand / truss 1 degree
    off level costs up to about 25 cm at 6 m - the manual says to level the stand / truss first."""
    rng = random.Random(23)
    miss = []
    for i in range(80):
        mount = MOUNTS[i % 4]
        truth = _truth(rng, mount, level=1.0)
        fit = g.axis_pose(truth.pos, mount, _touches(truth, mount, rng, noise=0.0))
        miss.append(_miss_cm(truth, fit.pose, rng))
    assert max(miss) <= 30.0


@pytest.mark.parametrize("refs", [("line",), ("floor",), ("wall",)])
def test_floor_lines_and_walls_both_solve_exactly(refs):
    rng = random.Random(3)
    for mount in MOUNTS:
        for _ in range(10):
            truth = _truth(rng, mount, level=0.0)
            fit = g.axis_pose(truth.pos, mount, _touches(truth, mount, rng, noise=0.0, refs=refs))
            assert _miss_cm(truth, fit.pose, rng) < 0.5 and all(fit.square.values()) and not fit.warnings


def test_z_is_needed():
    rng = random.Random(5)
    truth = _truth(rng, "hung", level=0.0)
    walls = {"x": ("line", _touch(truth, (1.0, 0.0, 0.0))), "y": ("line", _touch(truth, (0.0, -1.0, 0.0)))}
    with pytest.raises(g.CalibrationError, match="Touch Z first"):
        g.axis_pose(truth.pos, "hung", walls)


def test_line_touches_anywhere_along_the_line():
    """v22.2: the beam anywhere in the upright plane through the head and the axis, on its side: the floor line near
    or far, the wall at head height or above / below it - all the same touch."""
    rng = random.Random(55)
    for mount in ("upright", "hung"):
        for _ in range(10):
            truth = _truth(rng, mount, level=0.0)
            t = {"z": ("z", _touch(truth, g.MATCH_AXES[mount]))}
            for axis in ("x", "y"):
                a = g.axis_target(axis, mount)
                el = math.radians(rng.uniform(-60, 30))  # 60 degrees down to 30 up
                t[axis] = ("line", _touch(truth, (a[0] * math.cos(el), a[1] * math.cos(el), math.sin(el))))
            fit = g.axis_pose(truth.pos, mount, t)
            assert _miss_cm(truth, fit.pose, rng) < 0.5 and all(fit.square.values())


def test_x_touched_toward_stage_right_fits_mirrored_and_check_front_shows_it():
    """The v22 rig test: X aimed at stage right (-x) while +x is stage left. That's the same touches as a head whose
    pan runs the other way, so the maths can't refuse it - Check front (v22.2) lands mirrored about the head's x,
    which is why Save waits for it."""
    rng = random.Random(56)
    truth = _truth(rng, "hung", level=0.0)
    t = {"z": ("z", _touch(truth, (0.0, 0.0, -1.0))), "x": ("line", _touch(truth, (-1.0, 0.0, 0.0))),
         "y": ("line", _touch(truth, (0.0, -1.0, 0.0)))}
    fit = g.axis_pose(truth.pos, "hung", t)
    assert fit.pan_invert != (truth.pan_range < 0)  # pan taken the wrong way round
    a = g.aim(fit.pose, (0.0, 0.0, 0.0))
    hit = g.beam_hit(truth, a.pan, a.tilt)
    assert abs(hit[0] - 2 * truth.pos[0]) < 0.05 and abs(hit[1]) < 0.05  # front centre mirrored about the head


def test_a_line_touch_almost_under_the_head_is_refused():
    rng = random.Random(57)
    truth = _truth(rng, "hung", level=0.0)
    t = {"z": ("z", _touch(truth, (0.0, 0.0, -1.0))), "y": ("line", _touch(truth, (0.0, -1.0, 0.0))),
         "x": ("line", _touch(truth, g.unit((0.1, 0.0, -1.0))))}  # about 6 degrees out from straight down
    with pytest.raises(g.CalibrationError, match="X: aim further out"):
        g.axis_pose(truth.pos, "hung", t)


def test_one_sideways_touch_needs_y_unless_the_pan_direction_is_known():
    rng = random.Random(6)
    truth = _truth(rng, "hung", level=0.0, sign=-1.0)
    t = _touches(truth, "hung", rng, noise=0.0, refs=("wall",))
    zx = {"z": t["z"], "x": t["x"]}
    with pytest.raises(g.CalibrationError, match="Touch Y too"):
        g.axis_pose(truth.pos, "hung", zx)
    fit = g.axis_pose(truth.pos, "hung", zx, pan_sign=-1.0)  # from a stand / earlier pose
    assert fit.pan_invert and _miss_cm(truth, fit.pose, rng) < 0.5


def test_a_wrong_mount_fits_but_check_front_lands_nowhere_near():
    """v22.2: the mount is the person's (step 3) and the touches alone can't show it's wrong (an upright head is a
    hung one turned over); Check front can: the spot misses front centre by metres."""
    rng = random.Random(7)
    truth = _truth(rng, "hung", level=0.0)
    t = _touches(truth, "hung", rng, noise=0.0)
    fit = g.axis_pose(truth.pos, "upright", t)
    a = g.aim(fit.pose, (0.0, 0.0, 0.0))
    hit = g.beam_hit(truth, a.pan, a.tilt)
    assert hit is None or g.norm(g.sub(hit, (0.0, 0.0, 0.0))) > 1.0


def test_a_sideways_touch_6_degrees_off_shows_amber_on_x_and_y():
    """v22.2: X and Y both only fix the facing, so a 6 degree sideways error shares out (about 3 each, both amber);
    Z stays green. 'a touch 4 degrees off' in the summary above now reads as this."""
    rng = random.Random(8)
    truth = _truth(rng, "hung", level=0.0)
    t = _touches(truth, "hung", rng, noise=0.0)
    turn = g.rotation((0.0, 0.0, math.radians(6.0)))  # 6 degrees sideways off the line (not along it)
    t["y"] = ("line", _touch(truth, g.mat_vec(turn, (0.0, -1.0, 0.0))))
    t["x"] = ("line", _touch(truth, (1.0, 0.0, 0.0)))
    fit = g.axis_pose(truth.pos, "hung", t)
    assert fit.square["z"] and not fit.square["x"] and not fit.square["y"]
    assert abs(fit.error_deg["x"] + fit.error_deg["y"] - 6.0) < 0.2


def test_copy_to_pair_mirrors_exactly():
    rng = random.Random(9)
    for mount in MOUNTS:
        truth = _truth(rng, mount)
        m = g.mirror_pose(truth)
        assert m.pan_range == -truth.pan_range and m.pos == (-truth.pos[0], truth.pos[1], truth.pos[2])
        for _ in range(20):
            p, t = rng.random(), rng.random()
            a, b = g.beam(truth, p, t), g.beam(m, p, t)
            assert abs(a[0] + b[0]) < 1e-9 and abs(a[1] - b[1]) < 1e-9 and abs(a[2] - b[2]) < 1e-9
        mm = m.matrix
        det = (mm[0][0] * (mm[1][1] * mm[2][2] - mm[1][2] * mm[2][1]) - mm[0][1] * (mm[1][0] * mm[2][2] - mm[1][2] * mm[2][0])
               + mm[0][2] * (mm[1][0] * mm[2][1] - mm[1][1] * mm[2][0]))
        assert abs(det - 1) < 1e-9  # a proper rotation


def test_axis_set_and_beam_match_agree_on_the_same_head():
    rng = random.Random(10)
    for mount in ("upright", "hung"):
        truth = g.match_pose_of((1.0, 3.5, 3.0 if mount == "hung" else 1.0), mount, 25.0, 0.5, 540.0, 270.0)
        ax = g.axis_pose(truth.pos, mount, _touches(truth, mount, rng, noise=0.0))
        spots = [(-2.0, 0.5, 0.0), (2.5, 2.0, 0.0), (0.5, 5.0, 0.0)]
        aims = [(a.pan, a.tilt) for a in (g.aim(truth, s) for s in spots)]
        bm = g.match_pose(truth.pos, mount, 0.0, spots, aims, pan_range=540.0, tilt_range=270.0, tilt_zero=0.5)
        for x in range(-3, 4):
            for y in range(0, 5):
                a = g.aim(ax.pose, (float(x), float(y), 0.0))
                b = g.aim(bm.pose, (float(x), float(y), 0.0))
                ha, hb = g.beam_hit(truth, a.pan, a.tilt), g.beam_hit(truth, b.pan, b.tilt)
                assert ha is not None and hb is not None and g.norm(g.sub(ha, hb)) < 0.05


# ---------------------------------------------------------------- the session on the running app

def act(app, action, **kw):
    return app.calibration.action({"action": action, **kw})


def rig_file(app):
    return yaml.safe_load((app.files.root / "rigs" / f"{app.names[0]}.yaml").read_text(encoding="utf-8"))


def _setup(app, fid="mh_a", mount="hung", face=20.0, sign=1.0, at=(-2.0, 3.5, 3.0)):
    act(app, "mount", fixture=fid, mount=mount)
    app.set_place3d({fid: {"at": list(at), "pose": "hung" if mount == "hung" else "upright", "face": 0}})
    pos = app.calibration.axis.position(fid)
    return g.match_pose_of(pos, mount, face, 0.5, sign * 540, 270)


def _jog(app, truth, fid, d):
    a = g.aim(truth, g.add(truth.pos, g.scale(d, 5.0)))
    app.engine.override_position(fid, a.pan, a.tilt)  # the person jogs the real beam onto the axis
    app.engine.tick()


def _do_touches(app, truth, fid="mh_a", mount="hung"):
    y = app.calibration.axis.y_dir(fid)
    for axis, ref in (("z", "z"), ("x", "wall"), ("y", None)):  # v22.2: no ref = a line touch
        vec = g.axis_target(axis, mount, y)
        if ref is None:
            vec = g.unit(g.sub((truth.pos[0] + vec[0] * 2, truth.pos[1] + vec[1] * 2, 0.0), truth.pos))
        _jog(app, truth, fid, vec)
        act(app, "axis_set_touch", fixture=fid, axis=axis, **({"ref": ref} if ref else {}))


def test_no_mount_refused(app):
    with pytest.raises(ValueError, match="Set how this light is mounted first"):
        act(app, "axis_set_start", fixture="mh_a")


def test_touch_solve_test_save_reload_and_badge(app):
    truth = _setup(app)
    act(app, "axis_set_start", fixture="mh_a")
    assert "mh_a" in app.calibration.lit
    _do_touches(app, truth)
    st = act(app, "axis_set_solve", fixture="mh_a")["axis_set"]
    r = st["result"]
    assert r["good"] and max(r["error_deg"].values()) < 0.5 and not r["pan_invert"]
    assert abs(r["facing"] - 20.0) < 1.0
    assert st["readout"]["dmx"]["pan"] and "limited" in st["readout"]
    act(app, "axis_set_test", fixture="mh_a", at=[0.0, 1.0, 0.0])
    pan, tilt = app.engine.position_override["mh_a"]
    assert g.norm(g.sub(g.beam_hit(truth, pan, tilt), (0.0, 1.0, 0.0))) < 0.05
    act(app, "axis_set_check_front", fixture="mh_a")  # v22.2: front centre, stage floor
    pan, tilt = app.engine.position_override["mh_a"]
    assert g.norm(g.sub(g.beam_hit(truth, pan, tilt), (0.0, 0.0, 0.0))) < 0.05
    act(app, "axis_set_save", fixture="mh_a")
    saved = rig_file(app)["calibration"]["heads"]["mh_a"]
    assert saved["source"] == "axis" and saved["touches"] == {"z": "z", "x": "wall", "y": "line"}
    assert len(saved["error_deg"]) == 3 and saved["mount"] == "hung"
    assert abs(rig_file(app)["place3d"]["mh_a"]["face"] - 20.0) < 1.0
    assert app.engine.rig.calibration.heads["mh_a"].source == "axis"
    from dmx_suite.place3d import placements

    p = placements(app.engine.rig)["mh_a"]
    assert p["source"] == "axis" and p["approximate"] is False
    assert app.calibration.axis.touches.get("mh_a") is None  # Save drops the touches
    # a position edit badges it Approximate, a mount change clears it
    app.set_place3d({"mh_a": {"at": [-1.9, 3.5, 3.0]}})
    assert rig_file(app)["calibration"]["heads"]["mh_a"]["source"] == "edited"
    act(app, "mount", fixture="mh_a", mount="upright")
    assert app.engine.rig.pose("mh_a") is None


def test_touches_are_kept_across_heads_and_closing(app):
    truth = _setup(app)
    act(app, "axis_set_start", fixture="mh_a")
    _jog(app, truth, "mh_a", (0.0, 0.0, -1.0))
    act(app, "axis_set_touch", fixture="mh_a", axis="z")
    act(app, "close")
    act(app, "mount", fixture="mh_b", mount="hung")
    act(app, "axis_set_start", fixture="mh_b")
    act(app, "axis_set_start", fixture="mh_a")
    assert set(app.calibration.axis.touches["mh_a"]) == {"z"}
    act(app, "axis_set_untouch", fixture="mh_a", axis="z")
    assert not app.calibration.axis.touches["mh_a"]
    act(app, "axis_set_cancel")
    assert "mh_a" not in app.calibration.axis.touches and app.calibration.axis.head is None


def test_a_limited_head_cant_be_touched(app):
    truth = _setup(app)
    act(app, "axis_set_start", fixture="mh_a")
    lim = app.engine.rig.limit("mh_a")
    _jog(app, truth, "mh_a", (0.0, 0.0, -1.0))
    if lim.tilt[0] <= 0.0 and lim.pan[0] <= 0.0:
        app.engine.rig.head_limits["mh_a"] = type(lim)(pan=(0.4, 0.6), tilt=(0.4, 0.6))
    app.engine.override_position("mh_a", 0.0, 0.0)
    app.engine.tick()
    assert "mh_a" in app.engine.rules.clamped
    with pytest.raises(ValueError, match="limited here"):
        act(app, "axis_set_touch", fixture="mh_a", axis="z")


def test_copy_to_pair_saves_approximate(app):
    truth = _setup(app, at=(-2.0, 3.5, 3.0))
    act(app, "axis_set_start", fixture="mh_a")
    _do_touches(app, truth)
    act(app, "axis_set_solve", fixture="mh_a")
    act(app, "axis_set_copy_pair", fixture="mh_a", to="mh_b", how="mirrored")  # #101: the way round is asked
    h = rig_file(app)["calibration"]["heads"]["mh_b"]
    assert h["source"] == "approx" and h["pos"][0] == pytest.approx(-app.calibration.axis.position("mh_a")[0], abs=1e-3)
    assert rig_file(app)["mount"]["mh_b"] == "hung"
    from dmx_suite.place3d import placements

    assert placements(app.engine.rig)["mh_b"]["approximate"] is True


def test_gig_lock_and_a_running_show_refuse(app):
    _setup(app)
    app.set_gig_lock(True)
    for action in ("axis_set_start", "axis_set_touch", "axis_set_solve", "axis_set_save", "axis_set_copy_pair"):
        with pytest.raises(ValueError, match="gig lock"):
            act(app, action, fixture="mh_a", axis="z", to="mh_b")
    act(app, "axis_set_cancel")  # letting go always works
    app.set_gig_lock(False)
    app.autopilot.set_on(True, app.t.t)
    with pytest.raises(ValueError, match="stop the show"):
        act(app, "axis_set_start", fixture="mh_a")
    app.autopilot.set_on(False, app.t.t)


def test_jog_and_test_click_stay_in_the_limits_both_profiles():
    """Rule 8 under both profiles: an Axis set pose's test aim outside the limits is clamped at output."""
    from dmx_suite.look import FixtureLook, Look

    for profile in PROFILES:
        e, _, clock = build(profile)
        lim = e.rig.limit("mh_a")
        pose = g.match_pose_of((0.0, 3.0, 3.0), "hung", 0.0, 0.5, 540, 270)
        for target in ((-6.0, 0.0, 0.0), (6.0, 6.0, 0.0), (0.0, 3.0, 9.0)):
            a = g.aim(pose, target)
            e.override_position("mh_a", a.pan, a.tilt)
            e.set_look(Look(fixtures={"mh_a": FixtureLook(colour={"red": 1.0, "green": 1.0, "blue": 1.0})}))
            clock.advance(0.025)
            e.tick()
            p, t = e.rules.out_position["mh_a"]
            assert lim.pan[0] - 1e-6 <= p <= lim.pan[1] + 1e-6 and lim.tilt[0] - 1e-6 <= t <= lim.tilt[1] + 1e-6


def test_axis_set_through_claude(running):
    app, url, root = running
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    t.save_fixture("{id: mh_a, mount: hung}")
    with pytest.raises(Exception, match="stop the show"):
        t.axis_set("axis_set_start", "mh_a")
    app.ctl.select_scene(next(iter(app.files.scenes)))
    out = t.axis_set("axis_set_start", "mh_a")
    assert "mh_a" in out and "Z" in out
    out = t.axis_set("axis_set_touch", "mh_a", axis="z")
    assert "dmx" in out.lower()
    with pytest.raises(Exception, match="Touch X|touch X"):
        t.axis_set("axis_set_solve", "mh_a")
    assert "axis_set_start" in t.get_guide()
    t.axis_set("axis_set_cancel", "")
    pytest.importorskip("mcp")
    import asyncio

    from dmx_suite.mcp_server import build_server

    names = {x.name for x in asyncio.run(build_server(t).list_tools())}
    assert {"axis_set_start", "axis_set_touch", "axis_set_solve", "axis_set_test", "axis_set_save", "axis_set_cancel",
            "axis_set_copy_pair"} <= names
