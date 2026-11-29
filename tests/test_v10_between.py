# ruff: noqa: F811 - pytest fixtures imported from test_autopilot are used as arguments
"""v10 item 12 "Between songs: generated look can't be edited": the builder's pick (Colour FX, Palette, Move FX,
Feel, Static / Moving) saved as the `look` / `walk_on` / `walk_off` pick the YAML allows, checked; Preview
plays it for 10 s, then back. Colour and movement only: never haze (rule 5), both profiles."""

import json
import shutil

import pytest
import yaml
from test_autopilot import SHOWS, app  # noqa: F401 - pytest fixture
from test_web import TOKEN, call, running  # noqa: F401 - pytest fixture

from dmx_suite.autopilot import parse_config
from dmx_suite.fixtures import ConfigError

from rulecheck import _haze, check_frame

MOVING = {"colour": "colour_chase", "palette": "band", "move": "swim", "feel": {"speed": 1.5, "fade": 0.2}}
STATIC = {"colour": "static", "palette": "warm", "move": "kit", "feel": {"speed": 0.5, "fade": 1.0}}


@pytest.mark.parametrize("look", [MOVING, STATIC, {"colour": "rainbow", "palette": "cool", "move": None,
                                                   "feel": {"speed": 1.0, "fade": 0.5}}])
def test_builder_picks_are_valid_looks(look):
    c = parse_config({"between": {"look": look}, "walk_on": look, "walk_off": look})
    for got in (c["between"]["look"], c["walk_on"], c["walk_off"]):
        assert {k: got[k] for k in look} == look


@pytest.mark.parametrize("look, msg", [
    ({"colour": "swim"}, "is a move FX, not a colour FX"),
    ({"move": "rainbow"}, "is a colour FX, not a move FX"),
    ({"colour": "colour_hit"}, "is a flash FX"),  # Flash FX are played by hand only
    ({"colour": "static", "haze": 50}, "a look has"),  # never haze (rule 5)
    ({"colour": "static", "feel": {"speed": 9}}, "feel speed: 0.25-4"),
    ({"colour": "static", "feel": {"fade": "soft"}}, "feel fade: 0-1"),
    ({"colour": "static", "feel": {"wobble": 1}}, "feel:"),
    ({"colour": "static", "palette": ""}, "palette: a palette name"),
    ({"colour": "nope"}, "unknown FX item"),
])
def test_bad_builder_picks_refused(look, msg):
    for where in ({"between": {"look": look}}, {"walk_on": look}, {"walk_off": look}):
        with pytest.raises(ConfigError, match=msg):
            parse_config(where)


def test_save_to_rig_and_reload(app):
    app.save_autopilot({"between": {"look": MOVING}, "walk_on": STATIC, "walk_off": MOVING})
    rig = app.store.read("rig", app.names[0])["autopilot"]
    assert rig["between"]["look"] == MOVING and rig["walk_on"] == STATIC and rig["walk_off"] == MOVING
    cfg = app.autopilot.cfg
    assert cfg["between"]["look"]["move"] == "swim" and cfg["walk_on"]["move"] == "kit"
    # a scene still replaces the generated look, and back to a generated one
    app.save_autopilot({"between": {"look": {"scene": "blue_chase"}}})
    assert app.autopilot.cfg["between"]["look"] == {"scene": "blue_chase"}
    app.save_autopilot({"between": {"look": STATIC}})
    assert app.autopilot.cfg["between"]["look"]["colour"] == "static"
    with pytest.raises(ValueError, match="not a move FX"):
        app.save_autopilot({"walk_off": {"colour": "static", "move": "rainbow"}})


def test_preview_plays_for_10_s_then_back(app):
    app.ctl.select_show("band", "mid")
    before = app.ctl.describe()
    msg = app.preview_between("between", MOVING)
    assert "previewing Preview: between songs for 10 s" in msg and before in msg
    assert 9.5 <= app.engine.previewing <= 10
    assert app.engine.scene.name == "Preview: between songs"
    app.t.advance(10.5)
    app.engine.tick()
    assert app.engine.previewing is None and app.ctl.now().show == "band"  # back to the show
    assert app.engine.scene is None or app.engine.scene.name != "Preview: between songs"


def test_preview_saved_looks_and_scene(app):
    app.save_autopilot({"walk_on": STATIC, "walk_off": {"scene": "red_movers"}})
    assert "walk-on" in app.preview_between("walk_on")
    assert app.preview_between("walk_off").startswith(f"previewing {app.files.scenes['red_movers'].name} ")
    with pytest.raises(ValueError, match="which"):
        app.preview_between("talking")
    with pytest.raises(ValueError, match="unknown FX item"):
        app.preview_between("between", {"colour": "nope"})


def test_preview_refused_under_gig_lock(app):
    app.set_gig_lock(True)
    with pytest.raises(Exception, match="(?i)gig lock"):
        app.preview_between("between", STATIC)


@pytest.mark.parametrize("profile", ["0.05_band", "generic"])
@pytest.mark.parametrize("look", [MOVING, STATIC])
def test_preview_rules_and_haze(tmp_path, profile, look):
    from dmx_suite.app import App
    from dmx_suite.output import LogDriver
    from dmx_suite.showfiles import load_show

    from conftest import Clock

    root = tmp_path / "shows"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups"))
    p = root / "rigs" / "full.yaml"
    rig = yaml.safe_load(p.read_text(encoding="utf-8"))
    rig["profile"] = profile
    p.write_text(yaml.safe_dump(rig))
    clock = Clock()
    a = App(load_show(root), [LogDriver()], log_dir=tmp_path / "logs", clock=clock)
    a.engine.tick()
    a.engine.haze.set_mode("manual", clock.t)  # haze on: the preview may not change it (rule 5)
    a.engine.tick()
    haze0 = _haze(a.engine)
    a.preview_between("between", look)
    lit = False
    for k in range(60):
        clock.advance(0.1)
        a.engine.tick()
        check_frame(a.engine, haze0, f"{profile} {look['colour']} k={k}")
        lit = lit or any(a.engine.frames[f.universe][f.slot(c)] for f in a.engine.rig.fixtures
                         for c in f.type.channels if c.role in ("red", "green", "blue"))
    assert lit or (a.engine.rig.profile.master_gate and not a.engine.master)


def test_preview_endpoint(running):
    app, url, _ = running
    st, r = call(url + "/api/autopilot/between_preview", "POST", {"which": "walk_on", "look": MOVING})
    assert st == 200 and r["ok"] and "walk-on" in r["message"] and app.engine.previewing is not None
    st, r = call(url + "/api/autopilot/between_preview", "POST", {"which": "between", "look": {"colour": "swim"}})
    assert st == 400 and "not a colour FX" in r["error"]
    st, r = call(url + "/api/autopilot/settings", "POST", {"changes": {"between": {"look": STATIC}}})
    assert st == 200 and json.dumps(r["config"]["between"]["look"]["move"]) == '"kit"'
