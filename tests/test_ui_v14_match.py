# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v14 Part C in the browser (3D window Setup): no mount -> Match beam disabled with the reason; a whole match on the
simulator (mark 1, mark 2 typed / picked, Solve, Save) writes a matched pose; gig lock -> no match. From v22.2 Beam
match sits under Other methods in the head's Set up head block, and the mount is set in Set up head step 3. v26.1:
Match beam is the head's card button on Setup › Moving heads and the match opens inside that card."""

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
    page.evaluate("window.__v3d.select(['mh_a'])")  # v26.1: the head's card on the Moving heads tab
    page.wait_for_selector("[data-hc=mh_a].on")


MATCH = "[data-hc=mh_a] [data-hc-match]"


def test_no_mount_disables_match_with_the_reason(ui):
    page, app, root, errors = ui
    _setup(page)
    assert page.is_disabled(MATCH)
    assert "mounted first" in page.get_attribute(MATCH, "title")
    app.calibration.set_mount({"fixture": "mh_a", "mount": "hung"})
    page.evaluate("window.__v3d.loadStatic().then(() => window.__v3d.select(['mh_a']))")
    page.wait_for_function(f"document.querySelector('{MATCH}') && !document.querySelector('{MATCH}').disabled")
    assert not errors


def test_full_match_on_the_simulator(ui):
    page, app, root, errors = ui
    app.calibration.set_mount({"fixture": "mh_a", "mount": "upright"})
    app.set_place3d({"mh_a": {"at": [-2.0, 3.0, 1.8], "pose": "upright", "face": 0}})
    pos = app.calibration.beam.position("mh_a")
    truth = g.match_pose_of(pos, "upright", 15.0, 0.5, 540, 270)  # the 'real' head, turned 15 degrees
    _setup(page)
    page.click(MATCH)
    page.wait_for_selector("[data-hc=mh_a] #v3d-match-panel")  # inside the card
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
    page.wait_for_selector("#v3d-readonly", timeout=5000)  # v26.1: Setup read-only, Match beam disabled
    assert page.is_disabled(MATCH)
    import pytest

    with pytest.raises(ValueError, match="gig lock"):
        app.calibration.action({"action": "beam_match_start", "fixture": "mh_a"})
    app.set_gig_lock(False)
    assert not errors
