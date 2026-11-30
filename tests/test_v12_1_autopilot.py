# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v12.1 item 7: the Flash FX bank left the Autopilot - never picked (soak, with drum fills), not on the page or in
list_fx; old rig settings for Flash FX load and are dropped; Flash FX still play by hand (Override Flash FX buttons,
MIDI flash_fx, hand-built scenes)."""

import yaml
from test_autopilot import app, hits  # noqa: F401 - pytest fixture

from dmx_suite.autopilot import parse_config
from dmx_suite.busk import TYPES
from dmx_suite.fxbanks import BANKS, BY_ID, FLASH_ITEMS
from dmx_suite.showfiles import load_show

FLASH = {i.id for i in FLASH_ITEMS}


def test_no_flash_bank_in_the_autopilot(app):
    assert "flash" not in BANKS
    ar = app.autopilot.rig_auto()
    assert not {i.id for i in ar.all_items()} & FLASH
    assert not [i for i in app.fx_catalogue()["items"] if i["bank"] == "flash"]  # list_fx reads this


def test_soak_never_picks_or_fires_a_flash_fx(app):
    """10 simulated minutes in every mood, with drum fills and crashes (the v12 Autopilot fired Colour hit there)."""
    ap = app.autopilot
    ap.set_on(True, app.t.t)
    for mood in ("low", "mid", "high"):
        ap.set_mood(mood, app.t.t)
        end = app.t.t + 200
        while app.t.t < end:
            if int(app.t.t) % 20 == 0:
                hits(app.bus, app.t.t, 6, 0.1, roles=("snare", "activity"))
                app.bus.add("crash", ["cymbal", "activity"], 1.0, app.t.t + 0.65)
            app.t.advance(0.25)
            ap.tick(app.t.t)
            app.engine.tick()
            p = ap.st.pick
            assert p is None or (p.move not in FLASH and p.colour not in FLASH)
            assert not any(o.key.startswith("flashfx/") for o in app.engine.overrides)
            scene = app.compose(p)[1] if p else {"layers": []}
            assert not [ly for ly in scene["layers"] if "flash" in ly]


def test_old_rig_with_flash_settings_loads(tmp_path):
    import shutil
    from pathlib import Path

    root = tmp_path / "shows"
    shutil.copytree(Path(__file__).resolve().parents[1] / "shows", root, ignore=shutil.ignore_patterns(".backups"))
    p = root / "rigs" / "full.yaml"
    rig = yaml.safe_load(p.read_text(encoding="utf-8"))
    ap = rig.setdefault("autopilot", {}) or {}
    rig["autopilot"] = ap
    ap["fx"] = {"strobe": {"priority": 0}, "blinder": {"priority": 5}, "static": {"priority": 4}}
    p.write_text(yaml.safe_dump(rig), encoding="utf-8")
    files = load_show(root)
    assert set(files.rig.autopilot["fx"]) == {"static"}  # flash settings dropped, the rest kept
    assert parse_config({"fx": {"colour_hit": {"priority": 2}}})["fx"] == {}


def test_flash_fx_still_play_by_hand(app):
    from dmx_suite.busk import parse_panels

    assert "flashfx" in TYPES
    panels = parse_panels({"panels": {"default": {"name": "P", "widgets": [
        {"id": "bl", "type": "flashfx", "label": "Blinder", "action": "blinder"},
        {"id": "ch", "type": "flashfx", "label": "Hit", "action": "colour_hit"}]}}},
        app.files.patch, app.files.palettes, app.files.scenes, app.files.shows)
    app.files.panels = panels
    app.busk("default", "bl", True)  # a Hold: on while held
    assert any(o.key == "flashfx/blinder" for o in app.engine.overrides)
    app.busk("default", "bl", False)
    app.t.advance(0.5)
    app.engine.tick()
    assert not any(o.key == "flashfx/blinder" and not o.released_at for o in app.engine.overrides)
    app.busk("default", "ch", True)  # a Hit plays through
    assert any(o.key == "flashfx/colour_hit" for o in app.engine.overrides)
    # MIDI flash_fx and the ids still resolve
    assert app.flash_fx("strobe", True).endswith("on") and all(k in BY_ID for k in FLASH)
