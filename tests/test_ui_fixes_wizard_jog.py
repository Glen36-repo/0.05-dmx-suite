# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""#102 (rig 17/12/2026): the head setup wizard's jog. Faults found and fixed: the Beam match pad never started from
the head it was on (its first nudge sent the previous head's pan / tilt, or centre, to the new head); the Axis set pad
didn't follow the head when something else moved it (Test, Check front, the Heads page), so a nudge jumped it back;
arrow keys stepped 0.003 / 0.0005 / 4 fine units - not whole DMX bytes (uneven on 16-bit, nothing at all on 8-bit for
fine); the readout's fine + / - stuck at 255 / 0 instead of carrying into the coarse byte. Checked and fine: the jog
moves only the head being set up; the readout matches what's sent (monitor_dmx)."""

import pytest
from test_ui import browser, ui  # noqa: F401 - pytest fixtures
from test_ui_v13_setup import _wait
from test_ui_v22_axisset import _open, _truth, _wizard
from test_v13_decode import node  # noqa: F401 - pytest fixture

COARSE = 256 / 65535


def _point_step(page, app, fid="mh_a"):
    _truth(app, fid)
    _open(page, fid)
    _wizard(page, fid)
    page.click("[data-hs-step=point]")
    page.wait_for_selector("#v3d-hs-panel .match-pad")
    page.wait_for_selector("#v3d-hs-panel .pad-readout .ro-num[data-axis=pan][data-byte=coarse]")


def _bytes(app, fid, axis):
    return app.head_output(fid)["dmx"][axis]


def _readout_shows(page, axis, byte, value):
    sel = f"#v3d-hs-panel .pad-readout .ro-num[data-axis={axis}][data-byte={byte}]"
    page.wait_for_function(f"document.querySelector('{sel}')?.value === '{value}'")


def test_beam_match_pad_starts_where_that_head_is(ui):
    page, app, root, errors = ui
    for fid, at in (("mh_a", (-2.0, 3.0, 3.0)), ("mh_b", (2.0, 3.0, 3.0))):
        app.calibration.set_mount({"fixture": fid, "mount": "hung"})
        app.set_place3d({fid: {"at": list(at), "pose": "hung", "face": 0}})
    app.engine.override_position("mh_b", 0.7, 0.4)  # mh_b aimed earlier (Heads page)
    _open(page, "mh_a")
    page.click("[data-hc=mh_a] [data-hc-match]")
    page.wait_for_selector("[data-hc=mh_a] #v3d-match-panel .match-pad")
    page.focus("[data-hc=mh_a] #v3d-match-panel .match-pad")
    page.keyboard.press("ArrowDown")  # mh_a jogged a little
    assert _wait(page, lambda: app.engine.position_override["mh_a"][1] < 0.5)
    page.click("#v3d-match-cancel")
    page.wait_for_selector("#v3d-match-panel", state="detached")
    page.wait_for_timeout(600)
    page.evaluate("window.__v3d.select(['mh_b'])")
    page.wait_for_selector("[data-hc=mh_b].on")
    page.click("[data-hc=mh_b] [data-hc-match]")
    page.wait_for_selector("[data-hc=mh_b] #v3d-match-panel .match-pad")
    page.focus("[data-hc=mh_b] #v3d-match-panel .match-pad")
    page.keyboard.press("ArrowRight")
    assert _wait(page, lambda: app.engine.position_override["mh_b"][0] != 0.7)
    pan, tilt = app.engine.position_override["mh_b"]
    assert abs(pan - (0.7 + COARSE)) < 2 / 65535 and abs(tilt - 0.4) < 2 / 65535, (pan, tilt)  # not mh_a's or centre
    assert "mh_a" not in app.engine.position_override  # mh_a (released by Cancel) didn't move with it
    assert not errors


def test_axis_set_pad_follows_the_head_when_something_else_moves_it(ui):
    page, app, root, errors = ui
    _point_step(page, app)
    page.focus("#v3d-hs-panel .match-pad")
    page.keyboard.press("ArrowRight")
    assert _wait(page, lambda: "mh_a" in app.engine.position_override)
    page.wait_for_timeout(600)
    app.engine.override_position("mh_a", 0.25, 0.65)  # moved by a Test click / Check front / the Heads page
    _readout_shows(page, "pan", "coarse", str(_bytes(app, "mh_a", "pan")[0]))
    page.focus("#v3d-hs-panel .match-pad")
    page.keyboard.press("ArrowUp")
    assert _wait(page, lambda: app.engine.position_override["mh_a"][1] != 0.65)
    pan, tilt = app.engine.position_override["mh_a"]
    assert abs(pan - 0.25) < 1e-4 and abs(tilt - (0.65 + COARSE)) < 1e-4, (pan, tilt)  # no jump back
    assert not errors


def test_arrow_keys_step_whole_dmx_bytes_on_a_16_bit_head(ui):
    page, app, root, errors = ui
    _point_step(page, app)
    assert app.head_output("mh_a")["fine"]
    page.wait_for_timeout(600)
    before = _bytes(app, "mh_a", "pan")
    page.focus("#v3d-hs-panel .match-pad")
    page.keyboard.press("ArrowRight")  # one coarse byte, the fine byte kept
    assert _wait(page, lambda: _bytes(app, "mh_a", "pan") != before)
    assert _bytes(app, "mh_a", "pan") == [before[0] + 1, before[1]]
    before = _bytes(app, "mh_a", "pan")
    page.keyboard.press("Shift+ArrowLeft")  # one fine byte
    assert _wait(page, lambda: _bytes(app, "mh_a", "pan") != before)
    v = before[0] * 256 + before[1] - 1
    assert _bytes(app, "mh_a", "pan") == [v // 256, v % 256]
    assert not errors


def test_readout_fine_plus_carries_into_coarse(ui):
    page, app, root, errors = ui
    _point_step(page, app)
    app.engine.override_position("mh_a", (100 * 256 + 255) / 65535, 0.5)
    _readout_shows(page, "pan", "fine", "255")
    page.click("#v3d-hs-panel .pad-readout .ro-step[data-axis=pan][data-byte=fine][data-step=up]")
    assert _wait(page, lambda: _bytes(app, "mh_a", "pan") == [101, 0])
    page.click("#v3d-hs-panel .pad-readout .ro-step[data-axis=pan][data-byte=fine][data-step=down]")
    assert _wait(page, lambda: _bytes(app, "mh_a", "pan") == [100, 255])
    assert not errors


def test_readout_matches_monitor_dmx(ui):
    page, app, root, errors = ui
    _truth(app, "mh_a")
    for pos in ((0.1234, 0.6543), (0.5, 0.5), (1.0, 0.0)):  # inside mh_a's limits (tilt 0-75 %)
        app.engine.override_position("mh_a", *pos)
        app.engine.tick()
        fx = app.engine.rig.patch.fixtures["mh_a"]
        frame = app.engine.frames[fx.universe]
        ch = {c.role: c for c in fx.type.channels}
        ro = app.head_output("mh_a")
        for axis in ("pan", "tilt"):
            assert ro["dmx"][axis] == [frame[fx.slot(ch[axis])], frame[fx.slot(ch[axis + "_fine"])]]
        assert abs(ro["out"]["pan"] - pos[0]) < 1 / 65535 and abs(ro["out"]["tilt"] - pos[1]) < 1 / 65535


STEP = "dmxstep.js"


def test_steps_on_8_and_16_bit_heads(node):
    assert node.call(STEP, "stepSize", False, False) == pytest.approx(1 / 255)
    assert node.call(STEP, "stepSize", False, True) == pytest.approx(1 / 255)  # 8-bit: fine is one byte too
    assert node.call(STEP, "stepSize", True, False) == pytest.approx(256 / 65535)
    assert node.call(STEP, "stepSize", True, True) == pytest.approx(1 / 65535)
    # an 8-bit head moves one whole byte per press, coarse or fine
    for fine in (False, True):
        p = 100 / 255
        for k in range(1, 4):
            p = node.call(STEP, "nudge", p, 1, False, fine)
            assert round(p * 255) == 100 + k
    assert node.call(STEP, "stepBytes", [100, 255], 1, 1) == [101, 0]
    assert node.call(STEP, "stepBytes", [101, 0], 1, -1) == [100, 255]
    assert node.call(STEP, "stepBytes", [255, 255], 1, 1) == [255, 255]
    assert node.call(STEP, "stepBytes", [0, 7], 0, -1) == [0, 0]
    assert node.call(STEP, "stepBytes", [200], 0, 1) == [201]
