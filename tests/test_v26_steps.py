"""v26 C1 (#91) backend: lit and colour track together per target in a step scene (a lone Lit % used to do nothing),
and /api/steps/render draws a step for the editor's stage view without touching the rig."""

import pytest
from test_step_tools import running  # noqa: F401 - pytest fixture
from test_web import call


def blue(hexc):
    r, g, b = (int(hexc[i:i + 2], 16) for i in (1, 3, 5))
    return b > 200 and r < 40


def render(app, scene, i):
    return {f["id"]: f for f in app.step_render(scene, i)["fixtures"]}


def lit_cells(item):
    return sum(1 for c in item["pixels"] if c != "#000000")


def scene(*sets):
    return {"name": "t", "type": "steps", "steps": [{"set": s} for s in sets]}


def test_step_render_draws_the_step_with_master_off(running):  # noqa: F811
    app, url, root = running
    app.engine.set_master(False)
    before = {u: bytes(f) for u, f in app.engine.frames.items()}
    sc = scene({"bar_2": {"colour": "red"}}, {"wash_l": {"colour": "blue"}})
    v = render(app, sc, 1)
    assert lit_cells(v["bar_2"]) == 8 and v["bar_2"]["pixels"][0].startswith("#ff")  # tracked from step 1
    assert blue(v["wash_l"]["colour"])
    assert v["bar_1"]["pixels"] == ["#000000"] * 8
    assert "override" not in v["mh_a"] and "dmx" not in v["mh_a"]  # the rig's readout isn't the step's
    assert render(app, sc, 0)["wash_l"]["colour"] == "#000000"
    assert app.engine.previewing is None
    assert {u: bytes(f) for u, f in app.engine.frames.items()} == before
    status, r = call(f"{url}/api/steps/render", "POST", {"scene": sc, "index": 1})
    assert status == 200 and r["step"] == 1 and len(r["fixtures"]) == len(v)
    status, r = call(f"{url}/api/steps/render", "POST", {"scene": sc, "index": 5})
    assert status == 200 and not r["ok"] and "no step 6" in r["error"]  # (not an error the page logs)


def test_lit_alone_cuts_the_tracked_colour(running):  # noqa: F811
    app, _, _ = running
    sc = scene({"bar_2": {"colour": "red"}}, {"bar_2": {"lit": 50}}, {"bar_2": {"colour": "blue"}}, {"bar_2": {"lit": 100}})
    assert lit_cells(render(app, sc, 0)["bar_2"]) == 8
    assert lit_cells(render(app, sc, 1)["bar_2"]) == 4  # was 8: the lone lit had no colour to cut
    third = render(app, sc, 2)["bar_2"]
    assert lit_cells(third) == 4 and all(c == "#000000" or blue(c) for c in third["pixels"])  # lit tracks too
    assert lit_cells(render(app, sc, 3)["bar_2"]) == 8


@pytest.mark.parametrize("fid", ["wash_l", "mh_a"])  # (the kick light holds its colour through black: rule 3)
def test_lit_zero_blacks_every_kind(running, fid):  # noqa: F811
    app, _, _ = running
    sc = scene({fid: {"colour": "red"}}, {fid: {"lit": 0}})
    assert render(app, sc, 0)[fid]["colour"] != "#000000"
    assert render(app, sc, 1)[fid]["colour"] == "#000000"
