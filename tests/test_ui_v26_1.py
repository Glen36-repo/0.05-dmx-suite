# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v26.1 (docs/v26.1-brief.md) in the browser: the 3D toolbar, zones, point labels, the Setup tabs (Stage, Lights,
Moving heads, Points & zones), Draw zone, preview beams, the Calibrate heads wizard, the Heads pads and Layout."""

from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures
from test_v26_1 import _mirror_heads


def test_heads_pads_draw_mirrored_heads_mirrored(ui):
    page, app, root, errors = ui
    app.ctl.select_look()
    _mirror_heads(app)
    page.reload()
    page.wait_for_selector("body.ready")
    go(page, "heads")
    page.wait_for_selector("[data-pad=mh_b] [data-xh=kit]")

    def at(fid, name):
        s = page.get_attribute(f"[data-pad={fid}] [data-xh={name}]", "style")
        left = float(s.split("left:")[1].split("%")[0])
        top = float(s.split("top:")[1].split("%")[0])
        return left, top

    for a, b in (("kit", "kit"), ("front_c", "front_c"), ("jamie", "chris"), ("audience_l", "audience_r")):
        la, ta = at("mh_a", a)
        lb, tb = at("mh_b", b)
        assert abs(la + lb - 100) < 0.5 and abs(ta - tb) < 0.5, (a, b, la, ta, lb, tb)
    assert not errors
