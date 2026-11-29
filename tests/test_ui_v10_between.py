# ruff: noqa: F811 - pytest fixtures imported from test_ui are used as arguments
"""v10 item 12: the Between songs builder (Autopilot page > Autopilot settings > Between songs). Generated opens
bank tiles (Colour FX, Palette, Move FX, Feel) with a Static / Moving switch; saved as the `look` pick on the
rig; Preview plays it for 10 s. Walk-on and walk-off have the same builder."""

import pytest
import yaml
from test_ui import browser, go, ui  # noqa: F401,F811 - pytest fixtures

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")


def _open(page):
    go(page, "autopilot")
    page.click("#ap-settings summary")
    page.wait_for_selector("#bt-build-look summary")
    assert not page.is_visible("#bt-build-look [data-mode]")  # folded: the look in one line
    assert page.inner_text("#bt-build-look summary").startswith("Look: Static")
    page.click("#bt-build-look summary")


def _saved(app, root, key, want, timeout=2.0):
    for _ in range(int(timeout / 0.025)):
        ap = yaml.safe_load((root / "rigs" / f"{app.names[0]}.yaml").read_text(encoding="utf-8")).get("autopilot") or {}
        got = (ap.get("between") or {}).get("look") if key == "look" else ap.get(key)
        if got and all(got.get(k) == v for k, v in want.items()):
            return got
        import time

        time.sleep(0.025)
    raise AssertionError(f"{key} not saved as {want}: {got}")


def test_build_a_moving_gap_look_and_preview_it(ui):
    page, app, root, _ = ui
    _open(page)
    b = "#bt-build-look"
    assert page.is_visible(b) and page.eval_on_selector(f"{b} [data-mode=static]", "e => e.classList.contains('on')")
    assert not page.is_visible(f"{b} [data-bank=colour]")  # Static: the Static palette colour, heads on the kit
    page.click(f"{b} [data-mode=moving]")
    page.wait_for_selector(f"{b} [data-bank=colour] [data-fx]")
    # only FX this rig can run, no Flash FX, no duplicates
    offered = page.eval_on_selector_all(f"{b} [data-bank=colour] [data-fx]", "es => es.map(e => e.dataset.fx)")
    can = {i["id"] for i in app.fx_catalogue()["items"] if i["bank"] == "colour" and i["available"] and not i["of"]}
    assert set(offered) == can and "colour_hit" not in offered
    assert page.is_visible(f"{b} [data-bank=move] [data-fx='']") and page.is_visible(f"{b} [data-bank=move] [data-fx=kit]")
    page.click(f"{b} [data-bank=colour] [data-fx=colour_chase]")
    page.click(f"{b} [data-bank=move] [data-fx=swim]")
    page.click(f"{b} [data-bank=palette] [data-palette=cool]")
    page.eval_on_selector(f"{b} [data-feel=speed]", "e => { e.value = 0.75; e.dispatchEvent(new Event('input')); }")  # x2
    page.eval_on_selector(f"{b} [data-feel=fade]", "e => { e.value = 0.2; e.dispatchEvent(new Event('input')); }")
    assert page.eval_on_selector(f"{b} [data-fx=colour_chase]", "e => e.classList.contains('sel')")
    page.click(f"{b} .bt-preview")
    page.wait_for_function("document.querySelector('#toast').textContent.includes('previewing Preview: between songs for 10 s')")
    assert app.engine.previewing is not None and app.engine.scene.name == "Preview: between songs"
    page.click("#ap-settings-save")
    got = _saved(app, root, "look", {"colour": "colour_chase", "move": "swim", "palette": "cool"})
    assert got["feel"] == {"speed": 2, "fade": 0.2}
    page.wait_for_function("document.querySelector('#toast').textContent.length > 0")
    for _ in range(80):  # the running autopilot takes the new rig once it has reloaded
        if app.autopilot.cfg["between"]["look"]["colour"] == "colour_chase":
            break
        page.wait_for_timeout(25)
    assert app.autopilot.cfg["between"]["look"]["colour"] == "colour_chase"
    # the page redraws from the saved rig: Moving with the chosen tiles
    page.wait_for_selector(f"{b} [data-mode=moving].on", state="attached")
    assert page.inner_text(f"{b} summary") == "Look: Moving · Colour chase · Swim · Cool"
    assert page.eval_on_selector(f"{b} [data-fx=swim]", "e => e.classList.contains('sel')")


def test_build_static_walk_on_and_walk_off(ui):
    page, app, root, _ = ui
    _open(page)
    w = "#bt-build-walk_on"  # default walk-on: colour fade + swim = Moving
    page.click(f"{w} summary")
    assert page.eval_on_selector(f"{w} [data-mode=moving]", "e => e.classList.contains('on')")
    page.click(f"{w} [data-mode=static]")
    assert not page.is_visible(f"{w} [data-bank=move]")
    page.click(f"{w} [data-bank=palette] [data-palette=fire]")
    page.click(f"{w} .bt-preview")
    page.wait_for_function("document.querySelector('#toast').textContent.includes('walk-on')")
    o = "#bt-build-walk_off"
    page.click(f"{o} summary")
    page.click(f"{o} [data-mode=moving]")
    page.click(f"{o} [data-bank=move] [data-fx=kit]")  # Moving colour, heads still parked
    page.click("#ap-settings-save")
    got = _saved(app, root, "walk_on", {"colour": "static", "move": "kit", "palette": "fire"})
    assert set(got) <= {"colour", "move", "palette", "feel", "drum"}
    off = _saved(app, root, "walk_off", {"move": "kit"})
    assert off["colour"] != "static" or off["move"] == "kit"


def test_scene_hides_the_builder(ui):
    page, app, root, _ = ui
    _open(page)
    page.select_option("#bt-look", "blue_chase")
    assert not page.is_visible("#bt-build-look")
    page.select_option("#bt-look", "")  # Generated opens the builder
    assert page.is_visible("#bt-build-look [data-mode=static]")


def test_builder_on_a_phone(ui):
    page, app, root, _ = ui
    page.set_viewport_size({"width": 390, "height": 844})
    _open(page)
    page.click("#bt-build-look [data-mode=moving]")
    page.wait_for_selector("#bt-build-look [data-bank=colour] [data-fx]")
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    page.click("#bt-build-look [data-bank=colour] [data-fx=rainbow]")
    page.click("#ap-settings-save")
    _saved(app, root, "look", {"colour": "rainbow"})
