# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v12 items 1-3 in the browser: the Colour FX settings panel's Palette (cycle, lock primary, random, change
every) and Lamp fades (filament) controls save to the rig."""

import yaml
from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures


def _fx(root, k):
    rig = yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8"))
    return ((rig.get("autopilot") or {}).get("fx") or {}).get(k)


def _wait(page, check, n=400):
    for _ in range(n):
        if check():
            return True
        page.wait_for_timeout(25)
    return check()


def test_palette_cycle_and_lamp_controls(ui):
    page, app, root, errors = ui
    go(page, "autopilot")
    tile = "#ride-colour [data-fx=wave]"
    page.wait_for_selector(tile)
    page.click(f"{tile} .lbl", button="right")
    page.wait_for_selector("#fx-panel[open] #fxp-cycle")
    assert page.is_checked("#fxp-cycle") and not page.is_checked("#fxp-lock") and not page.is_checked("#fxp-fil")
    page.check("#fxp-lock")
    page.fill("#fxp-random", "40")
    page.dispatch_event("#fxp-random", "input")
    page.select_option("#fxp-every", "bars")
    page.fill("#fxp-every-n", "2")
    page.check("#fxp-fil")
    page.fill("#fxp-fall", "800")
    page.check("#fxp-warm")
    page.click("#fxp-save")
    assert _wait(page, lambda: (_fx(root, "wave") or {}).get("palette_cycle") == {"lock_primary": True, "random_pct": 40,
                                                                                  "every": "bars", "every_n": 2})
    assert _fx(root, "wave")["filament"] == {"rise_ms": 120, "fall_ms": 800, "warm_dim": True}
    # a PAR FX has its lamp fades on by default: turning them off saves `filament: false`
    page.wait_for_function("!document.querySelector('#fx-panel').open")
    page.click("#ride-colour [data-fx=par_chase] .lbl", button="right")
    page.wait_for_selector("#fx-panel[open] #fxp-fil:checked")
    page.uncheck("#fxp-fil")
    page.click("#fxp-save")
    assert _wait(page, lambda: (_fx(root, "par_chase") or {}).get("filament") is False)
    assert not errors
