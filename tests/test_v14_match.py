# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v14 Part C: two-mark beam match. Solver: 200 random poses x mounts x pan / tilt invert, 2 marks with 2 cm noise ->
the beam within 10 cm at 6 m; marks too close / in line refused; the mount is honoured (hung vs upright, same marks,
different poses); a third mark refines orientation only (position as measured: 20 cm out -> "check the position");
signed pan_range through aim. Session: no mount refused with the reason; gig lock / show running refused; jog and the
test click held in the limits (rule 8, both profiles); save writes source: match, survives reload and .dms; a mount
change clears it; a position edit marks it edited; the MCP tools."""

import math
import random

import pytest
import yaml
from test_autopilot import app  # noqa: F401 - pytest fixture
from test_web import CLAUDE, SHOWS, call, running  # noqa: F401 - pytest fixture

from dmx_suite import stagegeo as g
from dmx_suite.claude_tools import DmxTools
from dmx_suite.stagecal import parse_calibration

from rulecheck import PROFILES, build


def _marks_for(truth, pos, rnd, n=2, have=()):
    marks, aims = [], []
    for _ in range(2000):
        if len(marks) == n:
            break
        p, t = rnd.random(), rnd.random()
        hit = g.beam_hit(truth, p, t)
        if hit is None or g.norm(g.sub(hit, pos)) > 7:
            continue
        if any(g.norm(g.sub(hit, m)) < 1.6 or math.degrees(g.angle(g.sub(hit, pos), g.sub(m, pos))) < 12
               for m in [*have, *marks]):
            continue
        if any(abs(p - a[0]) < 0.02 or abs(t - a[1]) < 0.03 for a in aims):
            continue  # the head turns and tilts between marks (else refused: check_match_aims)
        if math.degrees(g.angle(g.head_dir(p, t, truth), (0, 0, 1))) < 20:
            continue  # right along the yoke axis: which way the head faces can't be seen there
        marks.append(hit)
        aims.append((p, t))
    return marks, aims


def test_solver_200_random_poses_every_mount_and_invert():
    rnd = random.Random(14)
    worst, ambiguous = 0.0, 0
    for _ in range(200):
        for mount in ("upright", "hung", "side_l", "side_r"):
            pos = (rnd.uniform(-3, 3), rnd.uniform(1, 4), rnd.uniform(1.5, 3.0))
            face, t0 = rnd.uniform(-180, 180), rnd.uniform(0.45, 0.55)
            pan_sign = rnd.choice((1, -1))
            tilt_inv = rnd.random() < 0.5
            front = face  # the physical front the person types (coarse)
            if tilt_inv:  # tilt running the other way = the same beam as the head turned round, tilt zero mirrored
                face, t0 = face + 180, 1 - t0
            truth = g.match_pose_of(pos, mount, face, t0, pan_sign * 540, 270)
            marks, aims = _marks_for(truth, pos, rnd)
            assert len(marks) == 2
            noisy = [tuple(c + rnd.gauss(0, 0.02 / math.sqrt(3)) for c in m) for m in marks]
            guess = front + rnd.uniform(-40, 40)
            r = g.match_pose(pos, mount, guess, noisy, aims, pan_range=540, tilt_range=270)
            if r.ambiguous:  # two different orientations fit 2 marks: the third mark settles it
                ambiguous += 1
                m3, a3 = _marks_for(truth, pos, rnd, n=1, have=marks)
                noisy.append(tuple(c + rnd.gauss(0, 0.02 / math.sqrt(3)) for c in m3[0]))
                r = g.match_pose(pos, mount, guess, noisy, aims + a3, pan_range=540, tilt_range=270)
            e = 0.0  # click-to-aim: aim the solved pose at stage spots; where does the real beam land (at 6 m)?
            for _ in range(10):
                tgt = (rnd.uniform(-3, 3), rnd.uniform(0, 4), 0.0)
                a = g.aim(r.pose, tgt)
                d = g.norm(g.sub(tgt, pos))
                if a.reachable and d > 0.3:
                    e = max(e, g.angle(g.beam(truth, a.pan, a.tilt), g.sub(tgt, pos)) * 6.0)
            worst = max(worst, e)
            assert r.pan_invert is (pan_sign < 0) and r.tilt_invert is tilt_inv
    assert worst < 0.10, worst
    assert ambiguous < 16, ambiguous  # rare (2 % or less)


def test_marks_too_close_or_in_line_refused():
    pos = (0.0, 3.0, 2.0)
    with pytest.raises(g.CalibrationError, match="too close"):
        g.check_match_marks(pos, [(0, 1, 0), (0.5, 1, 0)])
    with pytest.raises(g.CalibrationError, match="in line"):
        g.check_match_marks(pos, [(0, 1.0, 0), (0, -1.0, -2.0)])  # one behind the other as the head sees them


def test_mount_is_honoured_never_guessed():
    rnd = random.Random(3)
    pos = (0.0, 3.0, 2.0)
    truth = g.match_pose_of(pos, "upright", 10, 0.5, 540, 270)
    marks, aims = _marks_for(truth, pos, rnd)
    up = g.match_pose(pos, "upright", 0, marks, aims)
    hung = g.match_pose(pos, "hung", 0, marks, aims)
    assert g.mount_of(up.pose.rot) == "upright" and g.mount_of(hung.pose.rot) == "hung"
    assert up.pose.rot != hung.pose.rot


def test_third_mark_orientation_only_and_bad_position_message():
    rnd = random.Random(5)
    pos = (1.0, 3.0, 2.2)
    truth = g.match_pose_of(pos, "hung", -30, 0.5, 540, 270)
    marks, aims = _marks_for(truth, pos, rnd, n=3)
    wrong = (pos[0] + 0.2, pos[1], pos[2])  # measured 20 cm out
    r2 = g.match_pose(wrong, "hung", -30, marks[:2], aims[:2])
    r3 = g.match_pose(wrong, "hung", -30, marks, aims)
    assert r3.pose.pos == wrong and r2.pose.pos == wrong  # the position stays as measured
    assert max(r3.miss_cm) > g.MATCH_GOOD_CM  # three marks show it's wrong: the session says check the position
    good = g.match_pose(pos, "hung", -30, marks, aims)
    assert max(good.miss_cm) < 2


def test_signed_pan_range_round_trips_and_aims():
    pose = g.match_pose_of((0, 3, 2), "upright", 20, 0.5, -540, 270)
    d = pose.to_dict()
    assert d["pan_range"] == -540
    cal = parse_calibration({"heads": {"mh_a": {**d, "source": "match"}}}, {"mh_a": object()})
    assert cal.heads["mh_a"].pose.pan_range == -540 and cal.heads["mh_a"].source == "match"
    target = (1.0, 0.5, 0.0)
    a = g.aim(pose, target)
    hit = g.beam_hit(pose, a.pan, a.tilt)
    assert g.norm(g.sub(hit, target)) < 0.01


# ---------------------------------------------------------------- the session on the running app

def act(app, action, **kw):
    return app.calibration.action({"action": action, **kw})


def rig_file(app):
    return yaml.safe_load((app.files.root / "rigs" / f"{app.names[0]}.yaml").read_text(encoding="utf-8"))


def _setup_head(app, fid="mh_a", mount="hung", face=20.0):
    """A head placed in 3D with its mount set, and the 'real' head it stands for."""
    act(app, "mount", fixture=fid, mount=mount)
    app.set_place3d({fid: {"at": [-2.0, 3.5, 3.0], "pose": "hung" if mount == "hung" else "upright", "face": 0}})
    pos = app.calibration.beam.position(fid)
    return g.match_pose_of(pos, mount, face, 0.5, 540, 270)


def _aim_real(app, truth, fid, target):
    lim = app.engine.rig.limit(fid)
    a = g.aim(truth, target, limits=(lim.pan, lim.tilt))
    assert a.reachable, target
    app.engine.override_position(fid, a.pan, a.tilt)  # the person jogs the real beam onto the spot


SPOTS = ((-1.0, 0.5, 0.0), (1.5, 2.0, 0.0), (0.0, 1.0, 0.0))


def test_no_mount_refused_with_the_reason(app):
    with pytest.raises(ValueError, match="Set how this light is mounted first"):
        act(app, "beam_match_start", fixture="mh_a")


def test_match_solve_test_save_and_reload(app):
    truth = _setup_head(app)
    act(app, "beam_match_start", fixture="mh_a")
    assert "mh_a" in app.calibration.lit  # lit white and held
    for k, spot in enumerate(SPOTS[:2], 1):
        _aim_real(app, truth, "mh_a", spot)
        act(app, "beam_match_set", fixture="mh_a", mark=k, at=list(spot))
    st = act(app, "beam_match_solve", fixture="mh_a")["beam_match"]
    r = st["result"]
    assert r["good"] and max(r["miss_cm"]) < 2 and not r["pan_invert"] and not r["tilt_invert"]
    assert abs(r["facing"] - 20.0) < 1.0
    # test: the head goes where it's sent, with the unsaved pose (held through the rule layer)
    act(app, "beam_match_test", fixture="mh_a", at=list(SPOTS[2]))
    pan, tilt = app.engine.position_override["mh_a"]
    assert g.norm(g.sub(g.beam_hit(truth, pan, tilt), SPOTS[2])) < 0.05
    act(app, "beam_match_save", fixture="mh_a")
    saved = rig_file(app)["calibration"]["heads"]["mh_a"]
    assert saved["source"] == "match" and saved["marks_used"] == 2 and saved["mount"] == "hung"
    assert abs(rig_file(app)["place3d"]["mh_a"]["face"] - 20.0) < 1.0
    pose = app.engine.rig.pose("mh_a")
    assert pose is not None and app.engine.rig.calibration.heads["mh_a"].source == "match"
    from dmx_suite.place3d import placements

    assert placements(app.engine.rig)["mh_a"]["source"] == "match"
    # changing the mount clears the match (it was made for the other mount)
    act(app, "mount", fixture="mh_a", mount="upright")
    assert app.engine.rig.pose("mh_a") is None
    assert "mh_a" not in (rig_file(app).get("calibration") or {}).get("heads", {})


def test_marks_refused_too_close_and_without_turning(app):
    truth = _setup_head(app)
    act(app, "beam_match_start", fixture="mh_a")
    _aim_real(app, truth, "mh_a", SPOTS[0])
    act(app, "beam_match_set", fixture="mh_a", mark=1, at=list(SPOTS[0]))
    near = (SPOTS[0][0] + 0.5, SPOTS[0][1], 0.0)
    _aim_real(app, truth, "mh_a", near)
    with pytest.raises(ValueError, match="too close"):
        act(app, "beam_match_set", fixture="mh_a", mark=2, at=list(near))
    with pytest.raises(ValueError, match="set two marks"):
        act(app, "beam_match_solve", fixture="mh_a")
    act(app, "beam_match_cancel")
    assert app.calibration.beam.head is None


def test_gig_lock_and_a_running_show_refuse(app):
    _setup_head(app)
    app.set_gig_lock(True)
    with pytest.raises(ValueError, match="gig lock"):
        act(app, "beam_match_start", fixture="mh_a")
    act(app, "beam_match_cancel")  # letting go always works
    app.set_gig_lock(False)
    app.autopilot.set_on(True, app.t.t)
    with pytest.raises(ValueError, match="stop the show"):
        act(app, "beam_match_start", fixture="mh_a")
    app.autopilot.set_on(False, app.t.t)


def test_jog_and_test_click_stay_in_the_limits_both_profiles():
    """Rule 8: whatever the pad or a test click asks, the head stays inside its limits (both profiles)."""
    from dmx_suite.look import FixtureLook, Look

    for profile in PROFILES:
        e, _, clock = build(profile)
        lim = e.rig.limit("mh_a")
        for pan, tilt in ((0.0, 0.0), (1.0, 1.0), (0.02, 0.97)):
            e.override_position("mh_a", pan, tilt)
            e.set_look(Look(fixtures={"mh_a": FixtureLook(colour={"red": 1.0, "green": 1.0, "blue": 1.0})}))
            clock.advance(0.025)
            e.tick()
            p, t = e.rules.out_position["mh_a"]
            assert lim.pan[0] - 1e-6 <= p <= lim.pan[1] + 1e-6 and lim.tilt[0] - 1e-6 <= t <= lim.tilt[1] + 1e-6


def test_position_edit_marks_a_match_edited_and_dms_round_trip(app, tmp_path):
    truth = _setup_head(app)
    act(app, "beam_match_start", fixture="mh_a")
    for k, spot in enumerate(SPOTS[:2], 1):
        _aim_real(app, truth, "mh_a", spot)
        act(app, "beam_match_set", fixture="mh_a", mark=k, at=list(spot))
    act(app, "beam_match_solve", fixture="mh_a")
    act(app, "beam_match_save", fixture="mh_a")
    from dmx_suite.package import pack, unpack
    from dmx_suite.showfiles import load_show

    dms = tmp_path / "x.dms"
    pack(app.files.root, dms)
    unpack(dms, tmp_path / "back")
    assert load_show(tmp_path / "back").rig.calibration.heads["mh_a"].source == "match"
    app.set_place3d({"mh_a": {"at": [-1.8, 3.5, 2.6]}})
    h = rig_file(app)["calibration"]["heads"]["mh_a"]
    from dmx_suite.place3d import beam_origin, head_size, placements

    # G10: the 3D place moves and the head aims from it (the base plus the lens height up the yoke axis)
    origin = list(beam_origin([-1.8, 3.5, 2.6], h["rot"], head_size(app.engine.rig, "mh_a")))
    assert h["source"] == "edited" and h["pos"] == origin
    assert rig_file(app)["place3d"]["mh_a"]["at"] == [-1.8, 3.5, 2.6]
    assert list(app.engine.rig.pose("mh_a").pos) == pytest.approx(origin)

    assert placements(app.engine.rig)["mh_a"]["approximate"] is True  # badged approximate until re-matched


def test_mount_and_facing_through_claude(running):
    app, url, root = running
    t = DmxTools(shows=root, url=url, token=CLAUDE)
    t.save_fixture("{id: mh_a, mount: hung, facing: 30}")
    rig = yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8"))
    assert rig["mount"]["mh_a"] == "hung"
    assert yaml.safe_load(t.get_view3d())["place3d"]["mh_a"]["face"] == 30
    from dmx_suite.store import StoreError

    with pytest.raises(StoreError, match="stop the show|mounted"):  # a show runs here (and mh_b has no mount)
        t.beam_match("beam_match_start", "mh_b")
