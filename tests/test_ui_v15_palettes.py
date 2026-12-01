# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v15 Part A item 7 in the browser: Palettes › Named colours is a fold at the bottom, shut by default (remembered per
screen) with the count in its header; chips in a wrapping row; tap a chip for a small editor (colour, value, Rename,
Delete, "Used by n palettes"); deleting a colour in use is refused as before; + New colour in the header."""

import pytest
import yaml
from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures
from test_ui_v13_setup import _wait


def _pal(root):
    return yaml.safe_load((root / "palettes.yaml").read_text(encoding="utf-8"))


def test_fold_count_and_remembered(ui):
    page, app, root, errors = ui
    go(page, "palettes")
    page.wait_for_selector("#named-colours .colour-chip", state="attached")
    assert page.eval_on_selector("#named-fold", "d => d.open") is False  # shut by default
    n = len(_pal(root)["colours"])
    assert page.inner_text("#named-count") == str(n)
    assert page.locator("#named-colours .colour-chip").count() == n
    page.click("#named-fold > summary .named-title")
    assert page.eval_on_selector("#named-fold", "d => d.open")
    page.wait_for_function("localStorage.getItem('dmx.palettes.named_open') === 'true'")  # saved on the toggle event
    page.reload()
    page.wait_for_selector("body.ready")
    go(page, "palettes")
    page.wait_for_selector("#named-colours .colour-chip")
    assert page.eval_on_selector("#named-fold", "d => d.open")  # remembered on this screen
    assert not errors


def test_chip_editor_value_rename_delete(ui):
    page, app, root, errors = ui
    go(page, "palettes")
    page.evaluate("document.querySelector('#named-fold').open = true")
    page.click("#named-colours [data-colour=amber]")
    page.wait_for_selector("#colour-pop:not(.hidden)")
    used = sum(1 for p in app.files.palettes.sets.values() if "amber" in (p.get("colours") or []))
    assert page.inner_text("#colour-pop [data-used]") == f"Used by {used} palettes"
    page.fill("#colour-pop input", "#ff7a00")
    page.dispatch_event("#colour-pop input", "change")
    assert _wait(page, lambda: str(_pal(root)["colours"]["amber"]).lower() in ("#ff7a00", "'#ff7a00'"))
    # the page redraws once the save comes back (the chip shows the new colour)
    page.wait_for_function("getComputedStyle(document.querySelector('#named-colours [data-colour=amber] .sw')).backgroundColor"
                           " === 'rgb(255, 122, 0)'")
    # delete a colour scenes still use: refused with the reason, nothing written
    page.click("#named-colours [data-colour=red]")
    page.wait_for_selector("#colour-pop:not(.hidden) [data-act=delete]")
    page.once("dialog", lambda d: d.accept())
    page.click("#colour-pop [data-act=delete]")
    # refused (the server says 400): check the refusal itself, not the toast, which a slow runner can miss
    assert _wait(page, lambda: any("400" in e for e in errors))
    assert "red" in _pal(root)["colours"]
    errors.clear()  # the refused delete logs a 400 in the console
    # rename one (prompt); the page redraws after a save, so let the earlier save's reload land first
    page.wait_for_timeout(600)
    page.click("#named-colours [data-colour=green]")
    page.wait_for_selector("#colour-pop:not(.hidden) [data-act=rename]")
    page.once("dialog", lambda d: d.accept("leaf_green"))
    page.click("#colour-pop [data-act=rename]")
    assert _wait(page, lambda: "leaf_green" in _pal(root)["colours"] and "green" not in _pal(root)["colours"])
    page.keyboard.press("Escape")
    assert page.is_hidden("#colour-pop")
    assert not errors


def test_new_colour_from_the_header(ui):
    page, app, root, errors = ui
    go(page, "palettes")
    page.once("dialog", lambda d: d.accept("band_red"))
    page.click("#colour-new")
    assert page.eval_on_selector("#named-fold", "d => d.open")
    page.wait_for_selector("#wheel-dialog[open]")
    assert not errors


@pytest.mark.parametrize("width", [1200, 1600, 390])
def test_fold_fits(ui, width):
    page, app, root, errors = ui
    page.set_viewport_size({"width": width, "height": 900})
    go(page, "palettes")
    page.evaluate("document.querySelector('#named-fold').open = true")
    page.wait_for_selector("#named-colours .colour-chip")
    rows = page.eval_on_selector_all("#named-colours .colour-chip",
                                     "bs => new Set(bs.map(b => Math.round(b.getBoundingClientRect().top))).size")
    assert rows <= (2 if width >= 1200 else 6)  # a wrapping row, not a 10-row list
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors
