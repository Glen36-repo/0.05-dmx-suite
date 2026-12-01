# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v13 Part D in the browser: a calibrated head's pool lands where stagegeo.py says its beam meets the floor, the
head model turns to it (Instant and Real travel), haze Fixed / Auto, and a beam through a room zone is drawn red
with a warning."""

import math

import yaml
from test_ui import browser, ui  # noqa: F401 - pytest fixtures
from test_ui_v13_live import _set_dark_but
from test_ui_v13_view3d import open3d

from dmx_suite import stagegeo as g

CAL = {"stage": {"width": 6.0, "depth": 4.0},
       "heads": {"mh_a": {"pos": [-1.5, 3.0, 2.2], "rot": [math.pi, 0.0, 0.0], "tilt_zero": 0.5, "pan_range": 540,
                          "tilt_range": 270}}}


def _calibrate(app, root, zones=None):
    p = root / "rigs" / f"{app.names[0]}.yaml"
    rig = yaml.safe_load(p.read_text(encoding="utf-8"))
    rig["calibration"] = CAL
    if zones:
        rig["room_zones"] = zones
    p.write_text(yaml.safe_dump(rig, sort_keys=False), encoding="utf-8")
    app.reload()


def _aim(app, pan, tilt, lit=True):
    _set_dark_but(app, "bar_1", 0)
    f = app.engine.rig.patch.fixtures["mh_a"]
    vals = {}
    for c in f.type.channels:
        v = pan if c.role == "pan" else tilt if c.role == "tilt" else None
        if c.role in ("pan", "tilt"):
            raw = 1 - v if c.invert else v
            hi = round(raw * 65535)
            vals[c.offset] = hi >> 8 if any(x.role == c.role + "_fine" for x in f.type.channels) else round(raw * 255)
            for x in f.type.channels:
                if x.role == c.role + "_fine":
                    vals[x.offset] = hi & 0xFF
        elif c.role in ("red", "green", "blue", "white", "dimmer") and lit:
            vals[c.offset] = 255
        elif c.role == "strobe":
            vals[c.offset] = c.default
    for o, v in vals.items():
        app.engine.channel_test[(f.universe, f.address + o)] = v


def test_calibrated_head_pool_where_stagegeo_says(ui):
    page, app, root, errors = ui
    _calibrate(app, root)
    pan, tilt = 0.55, 0.62
    _aim(app, pan, tilt)
    open3d(page)
    page.select_option("#v3d-travel", "instant")
    page.wait_for_function("window.__v3d.beams.items.get('mh_a').pool.visible")
    page.wait_for_timeout(300)
    got = page.evaluate("window.__v3d.beams.items.get('mh_a').pool.userData.centre")
    pose = app.engine.rig.pose("mh_a")
    want = g.beam_hit(pose, pan, tilt)
    assert want is not None and math.dist(got, want) < 0.02, (got, want)
    aim = page.evaluate("window.__v3d.stageScene.lights.get('mh_a').userData.aim")
    assert abs(aim["pan"] - pan) < 1e-3 and abs(aim["tilt"] - tilt) < 1e-3
    # Real travel: a new aim takes time to get there (the type's travel speed)
    page.select_option("#v3d-travel", "real")
    _aim(app, 0.2, 0.62)
    page.wait_for_function("window.__v3d.stageScene.lights.get('mh_a').userData.aim.moving")
    page.wait_for_function("!window.__v3d.stageScene.lights.get('mh_a').userData.aim.moving", timeout=20000)
    # haze: Fixed 0 = beams nearly invisible, Fixed 100 = solid
    page.select_option("#v3d-haze-mode", "fixed")
    page.fill("#v3d-haze-level", "100")
    page.dispatch_event("#v3d-haze-level", "input")
    page.wait_for_function("window.__v3d.beams.haze > 0.99")
    assert not errors


def test_beam_through_a_room_zone_is_flagged(ui):
    page, app, root, errors = ui
    _calibrate(app, root, zones=[{"name": "Audience eyes", "x": [-4, 4], "y": [-6, 0.5], "z": [1.0, 2.0]}])
    pose = app.engine.rig.pose("mh_a")
    best = None  # find an aim whose beam runs through the box (the rule layer would stop this; channel test doesn't)
    box = app.engine.rig.room_zones[0]
    for i in range(1, 40):
        for j in range(1, 40):
            if g.beam_crosses(pose, i / 40, j / 40, [box]):
                best = (i / 40, j / 40)
                break
        if best:
            break
    assert best
    _aim(app, *best)
    open3d(page)
    page.wait_for_selector("#v3d-zone-warn", timeout=10000)
    assert page.evaluate("window.__v3d.beams.warnings.has('mh_a')")
    assert not errors
