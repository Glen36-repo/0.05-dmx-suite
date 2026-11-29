# ruff: noqa: F811 - pytest fixtures imported from test_autopilot are used as arguments
"""v9 Part F: what the stage views get (catalogue `stage`, `mounts`), Follow from a MIDI CC."""

import math

from test_autopilot import app  # noqa: F401 - pytest fixture

from dmx_suite import stagegeo as g
from dmx_suite.midi.inputs import FakeMidiIn
from dmx_suite.midi.map import parse_map
from dmx_suite.midi.monitor import MidiMonitor
from dmx_suite.midi.named import parse_inputs
from dmx_suite.midi.router import MidiRouter
from dmx_suite.stagepoints import view

HUNG = g.HeadPose((-1.5, 3.0, 3.0), (math.pi, 0.0, 0.3))
UPRIGHT = g.HeadPose((2.0, 3.5, 1.5), (0.0, 0.0, -0.4))


def calibrate(app, **extra):
    data = app.store.read("rig", app.names[0])
    data["calibration"] = {"stage": {"width": 8, "depth": 5}, "heads": {"mh_a": HUNG.to_dict(), "mh_b": UPRIGHT.to_dict()}}
    data.update(extra)
    app.store.put("rig", app.names[0], data, "test")
    app.reload()


def test_no_calibration_no_stage(app):
    assert view(app.engine.rig) is None
    cat = app.catalogue()
    assert cat["stage"] is None and cat["mounts"] == {}


def test_catalogue_carries_the_stage(app):
    calibrate(app, positions={**app.store.read("rig", app.names[0]).get("positions", {}), "spot": {"at": [0.5, 2.0, 0.0]}},
              room_zones=[{"name": "Audience eyes", "x": [-6, 6], "y": [-10, 0], "z": [1.0, 2.0]}])
    st = app.catalogue()["stage"]
    assert st["width"] == 8 and st["depth"] == 5
    assert st["heads"]["mh_a"]["mount"] == "hung" and st["heads"]["mh_b"]["mount"] == "upright"
    assert st["points"]["spot"] == [0.5, 2.0, 0.0]
    assert st["room_zones"][0]["name"] == "Audience eyes" and st["follow"] is None
    assert app.catalogue()["mounts"] == {"mh_a": "hung", "mh_b": "upright"}


def test_manual_mount_in_the_catalogue(app):
    app.calibration.action({"action": "mount", "fixture": "mh_b", "mount": "hung"})
    assert app.catalogue()["mounts"] == {"mh_b": "hung"}


def test_follow_from_a_cc(app):
    assert "no calibrated heads" in app.ride_action("follow_x", {}, 0.5)
    calibrate(app)
    ins = parse_inputs({"devices": {"p": {"channel": 1, "inputs": {
        "fx": {"type": "control_change", "number": 20}, "fy": {"type": "control_change", "number": 21}}}}})
    r = MidiRouter(app.engine, parse_map({"mappings": [{"input": "fx", "action": "follow_x"},
                                                       {"input": "fy", "action": "follow_y"}]}), MidiMonitor(), app.ctl, ins)
    r.ride = app.ride_action
    m = FakeMidiIn(r.handle_mido)
    m.cc(20, 0)  # stage left edge; back stays mid-stage
    assert app.files.palettes.stage.follow == (-4.0, 2.5, 0.0)
    m.cc(21, 127)  # back edge; across kept
    assert app.files.palettes.stage.follow == (-4.0, 5.0, 0.0)
    m.cc(20, 127)
    assert app.files.palettes.stage.follow == (4.0, 5.0, 0.0)
    assert app.catalogue()["stage"]["follow"] == [4.0, 5.0, 0.0]
