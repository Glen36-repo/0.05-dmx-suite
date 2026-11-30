# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v14 Part C in the browser (3D window Setup): no mount -> Match beam disabled with the reason; the mount buttons
write the rig's mount and turn the model; the front arrow follows Facing; a whole match on the simulator (mark 1,
mark 2 typed / picked, Solve, Save) writes a matched pose; gig lock -> no match."""

import yaml
from test_ui import browser, ui  # noqa: F401 - pytest fixtures
from test_ui_v13_setup import _wait
from test_ui_v13_view3d import open3d

from dmx_suite import stagegeo as g


def _rig(app, root):
    return yaml.safe_load((root / "rigs" / f"{app.names[0]}.yaml").read_text(encoding="utf-8"))


def _setup(page):
    open3d(page)
    page.click("#v3d-setup")
    page.wait_for_selector("#v3d-side:not(.hidden)")
    page.evaluate("window.__v3d.select(['mh_a'])")
    page.wait_for_selector("[data-block=match]")


def _arrow_dir(page):
    """Where the model's front arrow points in the room (x, y), from its world matrix."""
    return page.evaluate("""() => { const g = window.__v3d.stageScene.lights.get('mh_a'); let a = null;
      g.traverse((c) => { if (c.userData.front) a = c; });
      const e = a.matrixWorld.elements; return [e[0], e[1], e[2]]; }""")


def test_mount_buttons_facing_and_disabled_reason(ui):
    page, app, root, errors = ui
    _setup(page)
    assert page.is_disabled("#v3d-match")
    assert "mounted first" in page.inner_text("[data-match-why]")
    up = _arrow_dir(page)
    assert up[1] < -0.9  # facing 0: the front arrow points at the audience (-y)
    page.click("[data-mount=hung]")
    assert _wait(page, lambda: (_rig(app, root).get("mount") or {}).get("mh_a") == "hung")
    page.evaluate("window.__v3d.select(['mh_a'])")
    page.wait_for_selector("[data-mount=hung].on")
    assert not page.is_disabled("#v3d-match")
    zaxis = page.evaluate("() => window.__v3d.stageScene.lights.get('mh_a').matrixWorld.elements[10]")
    assert zaxis < -0.9  # the model hangs: its yoke axis points down
    page.fill("[data-f=face]", "90")
    page.dispatch_event("[data-f=face]", "change")
    page.click("#v3d-save")
    assert _wait(page, lambda: (_rig(app, root).get("place3d") or {}).get("mh_a", {}).get("face") == 90)
    page.wait_for_function("window.__v3d.data.fixtures.find(f => f.id === 'mh_a').place.face === 90")
    d = _arrow_dir(page)
    assert d[0] < -0.9  # 90 = turned to stage right (-x)
    assert not errors


def test_full_match_on_the_simulator(ui):
    page, app, root, errors = ui
    app.calibration.set_mount({"fixture": "mh_a", "mount": "upright"})
    app.set_place3d({"mh_a": {"at": [-2.0, 3.0, 1.8], "pose": "upright", "face": 0}})
    pos = app.calibration.beam.position("mh_a")
    truth = g.match_pose_of(pos, "upright", 15.0, 0.5, 540, 270)  # the 'real' head, turned 15 degrees
    _setup(page)
    page.click("#v3d-match")
    page.wait_for_selector("#v3d-match-panel")
    lim = app.engine.rig.limit("mh_a")
    for k, spot in enumerate(((-1.0, 0.5, 0.0), (1.5, 1.5, 0.0)), 1):
        a = g.aim(truth, spot, limits=(lim.pan, lim.tilt))
        assert a.reachable
        app.engine.override_position("mh_a", a.pan, a.tilt)  # jogged onto the spot (the pad does this)
        for i, v in enumerate(spot):
            page.fill(f"[data-match-xyz='{i}']", str(v))
            page.dispatch_event(f"[data-match-xyz='{i}']", "change")
        page.click("#v3d-match-set")
        page.wait_for_function(f"Object.keys(window.__v3d.match.st?.marks || {{}}).length === {k}")
    page.click("#v3d-match-solve")
    page.wait_for_selector("[data-match-good='1']")
    page.click("#v3d-match-save")
    heads = lambda: (_rig(app, root).get("calibration") or {}).get("heads") or {}  # noqa: E731
    assert _wait(page, lambda: heads().get("mh_a", {}).get("source") == "match")
    page.wait_for_selector("#v3d-match-panel", state="detached")
    page.evaluate("window.__v3d.select(['mh_a'])")
    page.wait_for_selector("[data-badge=matched]")
    assert not errors


def test_gig_lock_no_match(ui):
    page, app, root, errors = ui
    app.calibration.set_mount({"fixture": "mh_a", "mount": "upright"})
    _setup(page)
    app.set_gig_lock(True)
    page.wait_for_selector("#v3d-side.hidden", state="attached", timeout=5000)  # Setup (and the match) close
    import pytest

    with pytest.raises(ValueError, match="gig lock"):
        app.calibration.action({"action": "beam_match_start", "fixture": "mh_a"})
    app.set_gig_lock(False)
    assert not errors
