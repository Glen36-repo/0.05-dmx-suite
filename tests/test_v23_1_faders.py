"""v23.1: console-style desk faders (Masters, Haze) and coloured top-bar keys - source checks (the look is covered by
the Masters / Haze / top UI tests, which still pass unchanged)."""

from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "dmx_suite" / "web" / "static"


def test_fill_follows_the_value():
    js = (STATIC / "js" / "deskfader.js").read_text(encoding="utf-8")
    assert 'setProperty("--f"' in js
    for view in ("masters.js",):  # G12 (20/12/2026): the Haze page has design D's own 96 px faders
        src = (STATIC / "js" / "views" / view).read_text(encoding="utf-8")
        assert 'from "../deskfader.js"' in src and "paint(" in src and "scale(" in src


def test_fader_and_key_styles():
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    assert "--fill-to: calc(16px + (100% - 32px) * var(--f))" in css  # fill ends at the 32 px cap's centre
    assert ".desk-fader::-webkit-slider-thumb" in css and ".desk-fader::-moz-range-thumb" in css
    assert ".desk-scale" in css and ".desk-track::before" in css
    assert ":not(.on)" in css and "--key: var(--drum)" in css and ".top #ap-btn.on { border-color: var(--accent)" in css
    assert ".top .tempo { min-height: var(--perform-h)" in css
