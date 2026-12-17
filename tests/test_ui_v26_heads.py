# ruff: noqa: F811 - pytest fixtures imported from test_ui are used as arguments
"""v26 C2 (#89) in the browser: the Heads page for live control - a state chip per head (Show / Held by you /
Limited) with Release, compact cards that wrap, Clear and Calibrate under ⋯, the labelled Coarse / Fine / Angle
readout, Go to point buttons and the group toolbar. The v8 extent sliders keep their own tests (test_ui_v8)."""

import math

import pytest
from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures
from test_ui_v8 import head_at, wait_for

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")

CHIP = "#heads [data-pad={}] .state-chip"


def open_heads(page):
    go(page, "heads")
    page.wait_for_selector(CHIP.format("mh_a"))
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(200)


def chip(page, fid):
    return page.get_attribute(CHIP.format(fid), "data-state")


def click_pad(page, fid, fx=0.3, fy=0.5):
    area = page.locator(f"#heads [data-pad={fid}] .area").bounding_box()
    page.mouse.click(area["x"] + area["width"] * fx, area["y"] + area["height"] * fy)


def calibrate_mh_a(page, app):
    from dmx_suite import stagegeo as g

    data = app.store.read("rig", app.names[0])
    data["calibration"] = {"stage": {"width": 6, "depth": 4},
                           "heads": {"mh_a": {**g.HeadPose((-1.5, 3.0, 3.0), (math.pi, 0.0, 0.3)).to_dict(),
                                                      "error_cm": 3.0}}}  # #101: a measured pose
    data.setdefault("positions", {})["singer"] = {"at": [0.0, 1.0, 0.0]}
    app.store.put("rig", app.names[0], data, "test")
    app.reload()
    page.evaluate("location.reload()")
    page.wait_for_selector("body.ready", timeout=10000)


def test_pad_click_holds_and_release_goes_back_to_the_show(ui):
    page, app, _, errors = ui
    open_heads(page)
    assert chip(page, "mh_a") == "show" and page.inner_text(CHIP.format("mh_a")) == "Show"
    assert page.is_hidden("#heads [data-pad=mh_a] [data-release]")
    click_pad(page, "mh_a")
    page.wait_for_function(f"document.querySelector('{CHIP.format('mh_a')}').dataset.state === 'held'")
    assert page.inner_text(CHIP.format("mh_a")) == "Held by you"
    page.click("#heads [data-pad=mh_a] [data-release]")
    page.wait_for_function(f"document.querySelector('{CHIP.format('mh_a')}').dataset.state === 'show'")
    # Release all from the toolbar
    click_pad(page, "mh_a")
    click_pad(page, "mh_b", 0.7)
    page.wait_for_function(f"document.querySelector('{CHIP.format('mh_b')}').dataset.state === 'held'")
    page.click("#heads-toolbar [data-cmd=release_positions]")
    page.wait_for_function(f"document.querySelector('{CHIP.format('mh_a')}').dataset.state === 'show'"
                           f" && document.querySelector('{CHIP.format('mh_b')}').dataset.state === 'show'")
    assert not app.engine.position_override
    assert not errors


def test_limited_chip_when_a_limit_holds_the_head(ui):
    page, app, _, _ = ui
    open_heads(page)
    app.engine.override_position("mh_a", 0.5, 0.95)  # mh_a's tilt limit is 75 %
    page.wait_for_function(f"document.querySelector('{CHIP.format('mh_a')}').dataset.state === 'limited'")
    assert page.inner_text(CHIP.format("mh_a")) == "Limited"
    assert page.is_visible("#heads [data-pad=mh_a] [data-release]")  # held as well: Release is there


def test_clear_and_calibrate_only_from_the_more_menu(ui):
    page, app, _, _ = ui
    calibrate_mh_a(page, app)
    open_heads(page)
    assert page.locator("#heads [data-pad=mh_a] .head-row > .clear-pose").count() == 0  # not beside Release any more
    assert page.is_hidden("#heads [data-pad=mh_a] [data-clear=mh_a]")
    page.click("#heads [data-pad=mh_a] [data-more]")
    page.wait_for_selector("#heads [data-pad=mh_a] [data-clear=mh_a]", state="visible")
    assert page.is_visible("#heads [data-pad=mh_a] [data-calibrate=mh_a]")
    page.click("#heads [data-pad=mh_a] [data-clear=mh_a]")
    page.wait_for_selector("#clear-dialog")
    assert "mh_a" in page.inner_text("#clear-dialog")
    page.click("#clear-cancel")  # the confirm guards it: nothing cleared
    assert "mh_a" in app.engine.rig.calibration.heads


def test_card_header_mount_status_and_room_directions(ui):
    page, app, _, _ = ui
    calibrate_mh_a(page, app)
    open_heads(page)
    meta = page.inner_text("#heads [data-pad=mh_a] .head-meta")
    assert "Hung" in meta and "Calibrated" in meta
    assert page.inner_text("#heads [data-pad=mh_b] .head-meta").endswith("Approximate")
    words = "es => es.map((e) => e.dataset.dir + ':' + e.textContent)"
    sides = page.eval_on_selector_all("#heads [data-pad=mh_a] .pad-frame .dir", words)
    assert "up:up" in sides and "down:audience ↓" in sides
    assert {s.split(":")[1] for s in sides if s.startswith(("left", "right"))} == {"stage L", "stage R"}
    assert page.locator("#heads [data-pad=mh_b] .pad-frame .dir[data-dir=left]").count() == 0  # no pose, no sides
    # Beam is near the closest stage point (mh_a has a pose; singer is a stage point in metres)
    app.engine.override_position("mh_a", *_aim(app, "mh_a", (0.0, 1.0, 0.0)))
    page.wait_for_function("document.querySelector('#heads [data-pad=mh_a] .beam-near').textContent.includes('singer')")
    assert page.inner_text("#heads [data-pad=mh_b] .beam-near").endswith("—")


def _aim(app, fid, at):
    from dmx_suite import stagegeo as g

    pose = g.HeadPose.from_dict(app.engine.rig.calibration.heads[fid].to_dict())
    a = g.aim(pose, at)
    return a.pan, a.tilt


def test_labelled_values_follow_the_engine(ui):
    page, app, _, _ = ui
    open_heads(page)
    head = page.inner_text("#heads [data-readout=mh_a] .ro-head")
    for word in ("Coarse 0–255", "Fine", "Angle"):
        assert word in head
    app.engine.override_position("mh_a", 0.25, 0.5)
    page.wait_for_timeout(100)
    want = app.head_output("mh_a")["dmx"]["pan"][0]
    coarse = "#heads [data-readout=mh_a] .ro-num[data-axis=pan][data-byte=coarse]"
    page.wait_for_function(f"document.querySelector('{coarse}').value === '{want}'")
    assert page.inner_text("#heads [data-readout=mh_a] .ro-row[data-axis=pan] .ro-deg").lstrip("−-").startswith("135")
    # the extent label gives degrees of the full range; mh_b has no tilt limit and there's no room zone
    assert "of 540°" in page.inner_text("#heads [data-pad=mh_a] .range[data-axis=pan] .range-label")
    assert "no audience limit set" in page.inner_text("#heads [data-pad=mh_b] .range[data-axis=tilt] .range-label")
    assert "no audience limit set" not in page.inner_text("#heads [data-pad=mh_a] .range[data-axis=tilt] .range-label")


def test_go_to_point_and_group_toolbar(ui):
    page, app, _, _ = ui
    open_heads(page)
    pts = app.engine.rig.points
    name = next(n for n, p in pts.items() if "mh_a" in p.heads and "mh_b" in p.heads)
    want_a = pts[name].heads["mh_a"]
    page.click(f"#heads [data-pad=mh_a] .goto [data-goto='{name}']")
    assert wait_for(page, lambda: max(abs(x - y) for x, y in zip(head_at(app, "mh_a"), want_a)) < 0.01)
    # All to <point>
    page.select_option("#heads-all-to", name)
    page.click("#heads-all-go")
    assert wait_for(page, lambda: max(abs(x - y) for x, y in zip(head_at(app, "mh_b"), pts[name].heads["mh_b"])) < 0.01)
    # Fan: different pans, both held; Mirror pairs: mh_b mirrors mh_a's pan round the middle
    page.click("#heads-fan")
    assert wait_for(page, lambda: abs(head_at(app, "mh_a")[0] - head_at(app, "mh_b")[0]) > 0.1)
    app.engine.override_position("mh_a", 0.3, 0.4)
    # the page has mh_a's new pan before Mirror reads it (evaluate awaits the import; wait_for_function would not)
    seen = ("import('/static/js/state.js')"
            ".then((m) => Math.abs(m.live.state.fixtures.find((f) => f.id === 'mh_a').pan - 0.3) < 0.002)")
    assert wait_for(page, lambda: page.evaluate(seen))
    page.click("#heads-mirror")
    assert wait_for(page, lambda: abs(head_at(app, "mh_b")[0] - 0.7) < 0.01 and abs(head_at(app, "mh_b")[1] - 0.4) < 0.01)
    # Converge without poses: every head where the first one is
    page.click("#heads-converge")
    assert wait_for(page, lambda: max(abs(x - y) for x, y in zip(head_at(app, "mh_a"), head_at(app, "mh_b"))) < 0.01)
    assert page.is_visible("#heads-toolbar #zones-mode")


def test_cards_wrap_at_narrow_widths(ui):
    page, app, _, _ = ui
    open_heads(page)
    a = page.locator("#heads [data-pad=mh_a]").bounding_box()
    b = page.locator("#heads [data-pad=mh_b]").bounding_box()
    assert abs(a["y"] - b["y"]) < 2  # side by side at 1280
    page.set_viewport_size({"width": 760, "height": 900})
    page.wait_for_timeout(200)
    a = page.locator("#heads [data-pad=mh_a]").bounding_box()
    b = page.locator("#heads [data-pad=mh_b]").bounding_box()
    assert b["y"] >= a["y"] + a["height"] - 1  # one above the other
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
