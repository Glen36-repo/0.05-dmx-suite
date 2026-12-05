"""v23 Part B: frontend hardening (live-gig timers, 10 Hz render hygiene, 3D disposal, toasts, Blob URLs).

There is no browser harness here: source checks, and Node for the 3D disposal helper."""

import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "dmx_suite" / "web" / "static"
JS = STATIC / "js"
NODE = shutil.which("node")


def src(rel: str) -> str:
    return (JS / rel).read_text(encoding="utf-8")


def block_after(text: str, start: str) -> str:
    """The text of a callback / function from `start` to its closing brace at the same depth."""
    i = text.index(start)
    j = text.index("{", i)
    depth = 0
    for k in range(j, len(text)):
        depth += {"{": 1, "}": -1}.get(text[k], 0)
        if depth == 0:
            return text[i:k + 1]
    raise AssertionError(f"unbalanced after {start!r}")


# ---------------------------------------------------------------- B1.1 timers stop on leaving a page


def test_review_auto_step_stops_on_leave():
    s = src("views/review.js")
    assert 'onLeave("review", () => auto(false))' in s


def test_scenes_leave_ends_the_preview():
    s = src("views/scenes.js")
    leave = block_after(s, 'onLeave("scenes"')
    for want in ("clearInterval(keepAlive)", "clearTimeout(previewTimer)", "checked = false", '"preview_end"'):
        assert want in leave, want


def test_setup_polls_only_while_shown():
    s = src("views/setup.js")
    assert "setInterval(() => { if (" not in s  # the old always-running timer
    assert 'onLeave("setup", () => clearInterval(foundTimer))' in s
    assert "foundTimer = setInterval(loadFound, 2000)" in block_after(s, 'onShow("setup"')


# ---------------------------------------------------------------- B1.2 10 Hz render hygiene


@pytest.mark.parametrize("rel,page", [("views/live.js", "live"), ("views/setup.js", "setup"), ("views/masters.js", "masters"),
                                      ("views/override.js", "override"), ("views/heads.js", "heads")])
def test_hidden_pages_skip_state_renders(rel, page):
    s = src(rel)
    assert f'$("#page-{page}").classList.contains("on")' in s
    assert f'onShow("{page}"' in s


def test_health_strip_signature_and_cached_offset():
    s = src("views/top.js")
    assert "health.dataset.key === healthKey" in s
    alerts = block_after(s, "function renderAlerts(")
    assert "if (bannersTop === null)" in alerts  # measured only after a change, not every tick
    assert "ResizeObserver" in s


def test_songs_and_look_banner_signature_checked():
    live = src("views/live.js")
    assert "songs.dataset.key !== songsKey" in live and 'classList.toggle("cur"' in live
    looks = block_after(src("views/looks.js"), "function banner(")
    assert "b.dataset.sig === sig" in looks and "look-held-for" in looks


@pytest.mark.parametrize("rel,box", [("views/apkey.js", "#ap-menu"), ("views/haze.js", "#haze-menu")])
def test_quick_menus_signature_checked(rel, box):
    menu = block_after(src(rel), "function renderMenu(")
    assert "sig === menuSig" in menu and box in menu


def test_haze_status_and_devices_signature_checked():
    assert "status.dataset.key !== statusKey" in src("views/haze.js")
    assert "devices.dataset.key !== devKey" in src("views/setup.js")
