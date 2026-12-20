# ruff: noqa: F811 - pytest fixtures imported from test_ui are used as arguments
"""Gig fixes 19/12/2026 G1 UI: Perform › Haze › Machine picks the machine type (the built-in Antari Z-350) and 1 / 2
channels; the Fan card shows only for a 2-ch machine and saves to the rig's `haze: fan:`."""

import yaml
from test_ui import browser, go, ui  # noqa: F401,F811 - pytest fixtures


def _wait(page, check, n=400):
    for _ in range(n):
        if check():
            return True
        page.wait_for_timeout(25)
    return check()


def test_pick_z350_then_fan_card(ui):
    page, app, root, _ = ui
    go(page, "haze")
    page.wait_for_selector("[data-hz-machine=mtype] option[value=antari_z350]", state="attached")
    page.wait_for_selector('#hz-tab [data-block="fan"].hidden', state="attached")  # 1-ch machine: no fan card
    page.evaluate("document.getElementById('hz-more-machine').open = true")  # machine settings are under More (G12)
    page.select_option("[data-hz-machine=mtype]", "antari_z350")
    assert _wait(page, lambda: app.snapshot()["haze"]["machine_mode"] == "2ch")
    fx = yaml.safe_load((root / "fixtures.yaml").read_text(encoding="utf-8"))
    assert "antari_z350" in fx["types"]
    page.wait_for_selector('#hz-tab [data-block="fan"]:not(.hidden)')
    page.select_option('[data-hz="fan.mode"]', "pulse")
    page.fill('[data-hz="fan.level"]', "45")
    page.dispatch_event('[data-hz="fan.level"]', "change")
    rig = root / "rigs" / f"{app.names[0]}.yaml"
    assert _wait(page, lambda: (yaml.safe_load(rig.read_text(encoding="utf-8"))["haze"].get("fan") or {}).get("level") == 45)
    assert yaml.safe_load(rig.read_text(encoding="utf-8"))["haze"]["fan"]["mode"] == "pulse"
    page.select_option("[data-hz-machine=mmode]", "1ch")
    assert _wait(page, lambda: app.snapshot()["haze"]["machine_mode"] == "1ch")
    page.wait_for_selector('#hz-tab [data-block="fan"].hidden', state="attached")
