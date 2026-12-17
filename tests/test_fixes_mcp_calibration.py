# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""#107: a head's whole setup over MCP. Acceptance (headless, simulator): re-touch Y only on a head whose saved pose
is 6 degrees off -> solve -> test_point drum_kit lands on the kit -> save, reporting the change; a full Z / X / Y
Axis set on a new head moved only with head_jog. Plus: the jog's steps and readout, rule 8 on a jog, setup_status
of a session started in the app, the place / mount step, direct pose edits (backed up, undone), refusals with
their reason."""

import asyncio

import pytest
import yaml
from test_fixes_mcp_outputs import mcp
from test_web import CLAUDE, running  # noqa: F401 - pytest fixture

from dmx_suite import stagegeo as g
from dmx_suite.claude_tools import DmxTools
from dmx_suite.mcp_server import build_server

TRUE_FACE = 20.0


def _tools(running):
    app, url, root = running
    app.ctl.select_look()  # calibration needs the show stopped
    return app, DmxTools(shows=root, url=url, token=CLAUDE)


def _mcp(t, name, **args):
    """Call a tool the way Claude does: through the MCP server (refusals come back as text)."""
    return mcp(t, name, **args)


def _rig(app):
    return yaml.safe_load((app.files.root / "rigs" / f"{app.names[0]}.yaml").read_text(encoding="utf-8"))


def _place(app, fid, at, mount="hung", face=TRUE_FACE, sign=1.0):
    """The real head: measured place and mount set, its true pose (what the person sees on the rig)."""
    app.calibration.action({"action": "mount", "fixture": fid, "mount": mount})
    app.set_place3d({fid: {"at": list(at), "pose": "hung" if mount == "hung" else "upright", "face": 0}})
    pos = app.calibration.axis.position(fid)
    return g.match_pose_of(pos, mount, face, 0.5, sign * 540, 270)


def _save_pose(app, fid, pose):
    data = app.store.read("rig", app.names[0])
    cal = dict(data.get("calibration") or {})
    cal["heads"] = {**(cal.get("heads") or {}), fid: {**pose.to_dict(), "source": "axis", "error_cm": 2.0}}
    data["calibration"] = cal
    app.store.put("rig", app.names[0], data, "test: saved pose")
    app.reload()


def _floor_line(truth, axis, y_dir):
    """Where the person puts the spot for a line touch: on the floor line under the axis, 2 m out."""
    v = g.axis_target(axis, truth.mount, y_dir)
    return (truth.pos[0] + v[0] * 2, truth.pos[1] + v[1] * 2, 0.0)


def _off_beam_cm(pose, pan, tilt, at):
    d = g.beam(pose, pan, tilt)
    v = g.sub(at, pose.pos)
    return g.norm(g.sub(v, g.scale(d, g.dot(v, d)))) * 100


def test_retouch_y_only_from_chat_solve_test_point_save(running):
    app, t = _tools(running)
    truth = _place(app, "mh_a", (-2.0, 3.5, 3.0))
    old = g.match_pose_of(truth.pos, "hung", TRUE_FACE + 6.0, 0.5, 540, 270)  # Y (the facing) 6 degrees off
    _save_pose(app, "mh_a", old)
    app.store.put_point(app.names[0], "drum_kit", {"at": [0.0, 2.55, 0.5]}, merge=True)  # the kit, measured
    app.reload()
    kit = app.engine.rig.points["drum_kit"].at
    assert kit == (0.0, 2.55, 0.5)
    out = _mcp(t, "axis_set_start", head="mh_a", from_="pose")
    assert "saved pose stands in for" in out and "Refused" not in out
    # the person says "that's on Y now": the head jogged (from chat) onto the real Y floor line
    y_dir = app.calibration.axis.y_dir("mh_a")
    lim = app.engine.rig.limit("mh_a")
    a = g.aim(truth, _floor_line(truth, "y", y_dir), None, (lim.pan, lim.tilt))
    jog = _mcp(t, "head_jog", head="mh_a", to_pan=a.pan, to_tilt=a.tilt)
    assert "held" in jog and "LIMITED" not in jog
    _mcp(t, "axis_set_touch", head="mh_a", axis="y")
    out = _mcp(t, "axis_set_solve", head="mh_a")
    assert "Refused" not in out and "Error" not in out, out
    r = app.calibration.axis.status()["result"]
    assert abs(r["facing"] - TRUE_FACE) < 0.5 and r["good"]
    assert abs(r["change"]["facing_deg"] + 6.0) < 0.5 and "y" in r["change"]["at_touches"]
    assert r["change"]["at_touches"]["y"]["cm"] > 10  # the old pose's Y was well off at the spot
    out = t.test_point("drum_kit")  # uses the unsaved solve
    assert "mh_a (solved)" in out
    pan, tilt = app.engine.position_override["mh_a"]
    assert _off_beam_cm(truth, pan, tilt, kit) < 3.0  # lands on the kit on the real head
    miss = g.aim(old, kit)
    assert _off_beam_cm(truth, miss.pan, miss.tilt, kit) > 15.0  # (the old pose missed it)
    out = _mcp(t, "axis_set_save", head="mh_a")
    assert "Refused" not in out
    saved = _rig(app)["calibration"]["heads"]["mh_a"]
    assert saved["source"] == "axis" and saved["touches"] == {"y": "line"} and len(saved["error_deg"]) == 1
    assert abs(_rig(app)["place3d"]["mh_a"]["face"] - TRUE_FACE) < 0.5
    st = yaml.safe_load(t.setup_status().split("\n", 1)[-1])
    assert abs(st["last_saved"]["change"]["facing_deg"] + 6.0) < 0.5 and st["last_saved"]["backup"]


def test_full_axis_set_on_a_new_head_with_the_mcp_jog_only(running):
    app, t = _tools(running)
    truth = _place(app, "mh_b", (2.0, 3.5, 3.0), face=-15.0)
    assert app.engine.rig.pose("mh_b") is None
    _mcp(t, "axis_set_start", head="mh_b")
    y_dir = app.calibration.axis.y_dir("mh_b")
    lim = app.engine.rig.limit("mh_b")
    fx = app.engine.rig.patch.fixtures["mh_b"]
    assert fx.type.has("pan_fine")  # 16-bit: coarse then fine steps
    for axis in ("z", "x", "y"):
        spot = g.add(truth.pos, (0.0, 0.0, -2.0)) if axis == "z" else _floor_line(truth, axis, y_dir)
        a = g.aim(truth, spot, app.engine.position_override.get("mh_b"), (lim.pan, lim.tilt))
        for _ in range(2):  # "left a bit, down a touch": coarse steps, then fine
            cur = app.engine.position_override["mh_b"]
            n = [round(v * 65535) - round(c * 65535) for v, c in zip((a.pan, a.tilt), cur, strict=True)]
            coarse = [int(k / 256) for k in n]
            out = _mcp(t, "head_jog", head="mh_b", pan=coarse[0], tilt=coarse[1])
            assert out.startswith("mh_b · pan "), out
            cur = app.engine.position_override["mh_b"]
            n = [round(v * 65535) - round(c * 65535) for v, c in zip((a.pan, a.tilt), cur, strict=True)]
            _mcp(t, "head_jog", head="mh_b", pan=n[0], tilt=n[1], step="fine")
        assert all(abs(v - c) < 1.5 / 65535 for v, c in zip((a.pan, a.tilt), app.engine.position_override["mh_b"],
                                                            strict=True))
        out = _mcp(t, "axis_set_touch", head="mh_b", axis=axis)
        assert "Refused" not in out, out
    _mcp(t, "axis_set_solve", head="mh_b")
    r = app.calibration.axis.status()["result"]
    assert abs(r["facing"] + 15.0) < 0.5 and r["good"] and not r["pan_invert"]
    assert r["change"] is None  # nothing saved before
    _mcp(t, "axis_set_save", head="mh_b")
    assert _rig(app)["calibration"]["heads"]["mh_b"]["touches"] == {"z": "z", "x": "line", "y": "line"}


def test_jog_steps_readout_and_rule_8(running):
    app, t = _tools(running)
    _place(app, "mh_a", (-2.0, 3.5, 3.0))
    out = _mcp(t, "head_jog", head="mh_a", pan=1)
    assert "Refused: start an Axis set or Beam match on mh_a first" in out
    _mcp(t, "axis_set_start", head="mh_a")
    _mcp(t, "head_jog", head="mh_a", to_dmx={"pan": [100, 0], "tilt": [50, 0]})
    ro = app.head_output("mh_a")
    assert ro["dmx"]["pan"] == [100, 0] and ro["dmx"]["tilt"] == [50, 0]
    _mcp(t, "head_jog", head="mh_a", pan=2, tilt=-1)  # coarse = one coarse byte
    assert app.head_output("mh_a")["dmx"]["pan"] == [102, 0] and app.head_output("mh_a")["dmx"]["tilt"] == [49, 0]
    _mcp(t, "head_jog", head="mh_a", pan=-3, step="fine")  # fine = one fine byte, carrying into coarse
    assert app.head_output("mh_a")["dmx"]["pan"] == [101, 253]
    out = _mcp(t, "head_jog", head="mh_a", step="sideways")
    assert "Refused: step: coarse or fine" in out
    out = _mcp(t, "head_jog", head="mh_a", to_tilt=0.95)  # mh_a's tilt limit is 75 %: rule 8 holds it at output
    assert "LIMITED" in out
    assert app.head_output("mh_a")["out"]["tilt"] <= 0.75 + 1 / 65535


def test_setup_status_picks_up_a_session_started_in_the_app(running):
    app, t = _tools(running)
    _place(app, "mh_a", (-2.0, 3.5, 3.0))
    assert "none" in t.setup_status()
    app.calibration.action({"action": "axis_set_start", "fixture": "mh_a"})  # the 3D card
    app.calibration.action({"action": "axis_set_touch", "fixture": "mh_a", "axis": "z"})
    out = t.setup_status()
    assert out.startswith("Axis set on mh_a: touch X, Y")
    st = yaml.safe_load(out.split("\n", 1)[1])
    assert set(st["axis_set"]["touches"]["mh_a"]) == {"z"} and st["axis_set"]["still_to_touch"] == ["x", "y"]
    assert st["axis_set"]["can_solve"] is False and st["axis_set"]["held"]


def test_from_pose_without_a_saved_pose_names_why(running):
    app, t = _tools(running)
    _place(app, "mh_b", (2.0, 3.5, 3.0))
    out = _mcp(t, "axis_set_start", head="mh_b", from_="pose")
    assert "Refused: mh_b has no saved pose" in out


def test_place_and_mount_step(running):
    app, t = _tools(running)
    out = _mcp(t, "head_setup_place", head="mh_b", x=1.5, y=3.0, z=2.8, mount="hung")
    assert "Refused" not in out, out
    assert _rig(app)["place3d"]["mh_b"]["at"] == [1.5, 3.0, 2.8]
    assert app.engine.rig.mount["mh_b"] == "hung"
    out = _mcp(t, "head_setup_place", head="mh_b", mount="sideways")
    assert "Refused: mount: upright, hung, side_l or side_r" in out


def test_direct_edits_backed_up_and_undone(running):
    app, t = _tools(running)
    truth = _place(app, "mh_a", (-2.0, 3.5, 3.0))
    _save_pose(app, "mh_a", truth)
    _mcp(t, "edit_head_pose", head="mh_a", pan_invert=True)
    p = app.engine.rig.pose("mh_a")
    assert p.pan_range == -truth.pan_range and app.engine.rig.calibration.heads["mh_a"].source == "edited"
    assert app.engine.rig.calibration.heads["mh_a"].approximate
    assert g.angle(g.beam(p, 0.5, 0.3), g.beam(truth, 0.5, 0.3)) < 1e-4  # centre pan unchanged (stored to 5 places)
    t.undo_last_change()
    assert app.engine.rig.pose("mh_a").pan_range == truth.pan_range
    _mcp(t, "edit_head_pose", head="mh_a", facing=-30)
    p = app.engine.rig.pose("mh_a")
    assert abs(g.facing_of(p) + 30.0) < 0.1 and abs(_rig(app)["place3d"]["mh_a"]["face"] + 30.0) < 0.1
    assert abs(p.tilt_zero - truth.tilt_zero) < 1e-6 and p.mount == "hung"
    _mcp(t, "edit_head_pose", head="mh_a", tilt_zero=0.52)
    assert abs(app.engine.rig.pose("mh_a").tilt_zero - 0.52) < 1e-6
    before = app.engine.rig.pose("mh_a")
    _mcp(t, "edit_head_pose", head="mh_a", tilt_invert=True)
    p = app.engine.rig.pose("mh_a")
    assert g.angle(g.beam(p, 0.3, 0.52), g.beam(before, 0.3, 0.52)) < 1e-4  # along the yoke: unchanged
    assert g.angle(g.beam(p, 0.5, 0.72), g.beam(before, 0.5, 0.32)) < 1e-4  # tilt runs the other way
    assert "Refused: give facing" in _mcp(t, "edit_head_pose", head="mh_a")
    assert "Refused: mh_b has no saved pose to edit" in _mcp(t, "edit_head_pose", head="mh_b", facing=0)


def test_gig_lock_refuses_the_setup_tools(running):
    app, t = _tools(running)
    truth = _place(app, "mh_a", (-2.0, 3.5, 3.0))
    _save_pose(app, "mh_a", truth)
    app.set_gig_lock(True)
    for name, args in (("axis_set_start", {"head": "mh_a"}), ("head_jog", {"head": "mh_a", "pan": 1}),
                       ("edit_head_pose", {"head": "mh_a", "facing": 0}),
                       ("head_setup_place", {"head": "mh_a", "mount": "hung"})):
        out = _mcp(t, name, **args)
        assert out.startswith("Refused:") and "gig lock" in out, (name, out)


@pytest.mark.parametrize("mount,face", [("hung", 35.0), ("upright", -120.0), ("side_l", 10.0), ("side_r", -25.0)])
def test_turn_pose_sets_the_facing_and_keeps_the_rest(mount, face):
    p = g.match_pose_of((1.0, 2.0, 2.5), mount, 0.0, 0.48, -540, 270)
    q = g.turn_pose(p, face)
    assert abs(g.facing_of(q) - face) < 0.05 and q.mount == mount
    assert (q.pos, q.tilt_zero, q.pan_range, q.tilt_range) == (p.pos, p.tilt_zero, p.pan_range, p.tilt_range)


def test_the_tools_are_listed():
    pytest.importorskip("mcp")
    names = {x.name for x in asyncio.run(build_server(DmxTools(shows=None)).list_tools())}
    assert {"setup_status", "head_jog", "head_setup_place", "edit_head_pose"} <= names
