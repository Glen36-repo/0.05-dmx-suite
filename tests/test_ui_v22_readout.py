# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v22 item 2 in the browser: the pan / tilt readout beside the head pads. A typed coarse / fine value puts out
exactly that DMX (16-bit); fine stepping; a limit shows "limited" with the clamped value as sent (rule 8); the other
heads' live values and Copy from; on all four pads (Heads, Calibrate aim, 3D Beam match, 3D Axis set); the Heads pad
keeps working under gig lock. 8-bit exactness at the rule layer (every coarse value round-trips)."""

import pytest
from test_ui import browser, go, open_cal, ui  # noqa: F401 - pytest fixtures
from test_ui_v13_setup import _wait
from test_ui_v13_view3d import open3d

from dmx_suite.rules import _write


def _ro(app, fid="mh_a"):
    return app.head_output(fid)


def _type(page, fid, axis, byte, value, within=""):
    sel = f"{within} [data-readout={fid}] .ro-num[data-axis={axis}][data-byte={byte}]".strip()
    page.wait_for_function(f"document.querySelector({sel!r})?.value !== ''")  # the first read is in
    page.fill(sel, str(value))
    page.press(sel, "Enter")


@pytest.mark.old_show  # v23: needs the U'Kings
def test_dmx_to_position_is_exact_8_and_16_bit(ui):
    page, app, root, errors = ui
    rig = app.engine.rig
    for fid in ("mh_a", "uking_l"):  # 16-bit pan, 8-bit pan
        fx = rig.patch.fixtures[fid]
        fine = fx.type.has("pan_fine")
        coarse = next(c for c in fx.type.channels if c.role == "pan")
        fch = next((c for c in fx.type.channels if c.role == "pan_fine"), None)
        for c in range(256):
            for f in ((0, 1, 127, 254, 255) if fine else (None,)):
                frame = bytearray(512)
                v = (c * 256 + f) / 65535 if fine else c / 255  # what padreadout.js dmxToPos sends
                _write(fx, frame, "pan", v)
                assert frame[fx.slot(coarse)] == c and (not fine or frame[fx.slot(fch)] == f), (fid, c, f)
    assert not errors


def test_heads_page_readout_typed_values_fine_step_limited_compare(ui):
    page, app, root, errors = ui
    go(page, "heads")
    page.wait_for_selector("[data-readout=mh_a] .ro-num[data-axis=pan][data-byte=fine]")
    assert page.locator("[data-readout]").count() >= 2
    _type(page, "mh_a", "pan", "coarse", 100)
    assert _wait(page, lambda: _ro(app)["dmx"]["pan"][0] == 100)
    _type(page, "mh_a", "pan", "fine", 7)
    assert _wait(page, lambda: _ro(app)["dmx"]["pan"] == [100, 7])
    page.click("[data-readout=mh_a] .ro-step[data-axis=pan][data-byte=fine][data-step=up]")
    assert _wait(page, lambda: _ro(app)["dmx"]["pan"] == [100, 8])
    page.click("[data-readout=mh_a] .ro-step[data-axis=pan][data-byte=coarse][data-step=down]")
    assert _wait(page, lambda: _ro(app)["dmx"]["pan"] == [99, 8])
    # mh_a's tilt limit is 0.75: asking for more is clamped at output and shown as limited, with the value sent
    _type(page, "mh_a", "tilt", "coarse", 250)
    assert _wait(page, lambda: _ro(app)["limited"] and _ro(app)["dmx"]["tilt"] == [191, 255])
    page.wait_for_selector("[data-readout=mh_a] > .ro-limited:not([hidden])")
    tilt = "[data-readout=mh_a] .ro-num[data-axis=tilt][data-byte=coarse]"
    page.wait_for_function(f"document.querySelector('{tilt}').value === '191'")
    # the other heads, live, and Copy from
    app.engine.override_position("mh_b", 0.25, 0.4)
    page.click("[data-readout=mh_a] .ro-compare summary")
    b = _ro(app, "mh_b")["dmx"]
    want = f"{b['pan'][0]} / {b['pan'][1]}"
    page.wait_for_function(f"document.querySelector('[data-readout=mh_a] [data-other=mh_b]')?.textContent.includes('{want}')")
    page.click("[data-readout=mh_a] [data-other=mh_b] .ro-copy")
    assert _wait(page, lambda: _ro(app)["dmx"] == _ro(app, "mh_b")["dmx"])
    assert not errors


def test_heads_pad_readout_works_under_gig_lock(ui):
    page, app, root, errors = ui
    go(page, "heads")
    page.wait_for_selector("[data-readout=mh_a] .ro-num")
    app.set_gig_lock(True)
    page.wait_for_timeout(400)
    assert not page.is_disabled("[data-readout=mh_a] .ro-num[data-axis=pan][data-byte=coarse]")
    _type(page, "mh_a", "pan", "coarse", 60)
    assert _wait(page, lambda: _ro(app)["dmx"]["pan"][0] == 60)
    app.set_gig_lock(False)
    assert not errors


def test_readout_on_the_calibrate_pad(ui):
    page, app, root, errors = ui
    app.calibration.set_stage({"width": 6, "depth": 4})
    app.calibration.set_marks({"standard": True})
    go(page, "heads")
    open_cal(page)
    page.click("#cal-steps button:nth-child(3)")  # the aim step
    page.click(".cal-cell >> nth=0")
    page.wait_for_selector(".cal-cell.on")  # the app has moved the head: the step is redrawn by then
    page.wait_for_timeout(300)
    page.wait_for_selector("#calibrate [data-readout] .ro-num")
    fid = page.get_attribute("#calibrate [data-readout]", "data-readout")
    _type(page, fid, "pan", "coarse", 140, "#calibrate")
    assert _wait(page, lambda: _ro(app, fid)["dmx"]["pan"][0] == 140)
    page.wait_for_function("document.querySelector('#cal-pad .pt').style.left.startsWith('54.')")  # the dot moved too
    page.click("#cal-close")
    assert not errors


@pytest.mark.parametrize("which", ["match", "axis"])
def test_readout_on_the_3d_pads(ui, which):
    page, app, root, errors = ui
    app.calibration.set_mount({"fixture": "mh_a", "mount": "hung"})
    app.set_place3d({"mh_a": {"at": [-2.0, 3.0, 3.0], "pose": "hung", "face": 0}})
    open3d(page)
    page.click("#v3d-setup")
    page.wait_for_selector("#v3d-side:not(.hidden)")
    page.evaluate("window.__v3d.select(['mh_a'])")
    page.wait_for_selector("[data-hc=mh_a].on")  # v26.1: the head's card on Setup › Moving heads
    if which == "match":  # Beam match: the card's Match beam
        page.click("[data-hc=mh_a] [data-hc-match]")
        panel, cancel = "#v3d-match-panel", "#v3d-match-cancel"
    else:  # Set up head (the card's Full wizard), step 4
        page.click("[data-hc=mh_a] [data-hc-wizard]")
        page.click("[data-hs-step=point]")
        panel, cancel = "#v3d-hs-panel", "#v3d-hs-cancel"
    page.wait_for_selector(f"{panel} [data-readout=mh_a] .ro-num")
    _type(page, "mh_a", "tilt", "coarse", 90, panel)
    assert _wait(page, lambda: _ro(app)["dmx"]["tilt"][0] == 90)
    page.click(cancel)
    assert not errors
