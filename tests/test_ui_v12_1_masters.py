# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v12.1 item 4: Masters is a mixing desk - every fader upright, at least 300 px tall on the laptop sizes, all
visible or scrolling sideways on a phone; drag, wheel, keys and double-click move the value the engine reports."""

import pytest
from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures


def _wait(page, check, n=600):  # generous: the drag test flaked under a loaded parallel run
    for _ in range(n):
        if check():
            return True
        page.wait_for_timeout(25)
    return check()


@pytest.mark.parametrize("size", [(1366, 768), (1920, 1080), (390, 844)])
def test_upright_faders_at_every_size(ui, size):
    page, app, root, errors = ui
    page.set_viewport_size({"width": size[0], "height": size[1]})
    go(page, "masters")
    page.wait_for_selector("#faders input[data-key=grand]")
    boxes = page.eval_on_selector_all("#faders input", "es => es.map(e => { const r = e.getBoundingClientRect(); "
                                                       "return [r.width, r.height, r.left, r.right]; })")
    assert len(boxes) == 7
    for w, h, _, _ in boxes:
        assert h > 2 * w  # upright
        if size[0] >= 1366:
            assert h >= 300
    thumb_ok = page.eval_on_selector("#faders input", "e => e.getBoundingClientRect().width >= 44")
    assert thumb_ok
    order = page.eval_on_selector_all("#faders .desk-strip", "es => es.map(e => e.dataset.strip)")
    assert order[0] == "grand" and page.eval_on_selector(".desk-strip.grand", "e => e.getBoundingClientRect().width") > \
        page.eval_on_selector(".desk-strip[data-strip=flash_level]", "e => e.getBoundingClientRect().width")
    desk = page.eval_on_selector("#faders", "e => [e.scrollWidth, e.clientWidth, e.getBoundingClientRect().right]")
    if size[0] >= 1366:
        assert desk[0] <= desk[1] + 1  # every fader in view, spread across
        assert all(b[3] <= desk[2] + 1 for b in boxes)
    else:
        assert desk[0] > desk[1]  # the strip scrolls sideways, faders keep their size
    assert page.is_visible("#masters-all")
    head = page.locator("#masters-all").bounding_box()
    assert head["x"] + head["width"] > size[0] * 0.6  # top right
    assert not errors


def test_drag_wheel_keys_double_click(ui):
    page, app, root, errors = ui
    page.set_viewport_size({"width": 1366, "height": 768})
    go(page, "masters")
    sel = "#faders input[data-key=grand]"
    page.wait_for_selector(sel)
    grand = lambda: app.snapshot()["grand"]  # noqa: E731 - what now_playing reports
    b = page.locator(sel).bounding_box()
    cx = b["x"] + b["width"] / 2
    page.wait_for_function("document.querySelector('#faders input[data-key=grand]').value === '100'")
    page.mouse.move(cx, b["y"] + 22)  # on the thumb (top = 100 %)
    page.mouse.down()
    page.mouse.move(cx, b["y"] + b["height"] / 2, steps=12)  # drag the thumb down to about half
    page.mouse.up()
    assert _wait(page, lambda: 0.2 < grand() < 0.85), grand()  # dragged well down (exact spot varies with load)
    last = None
    for _ in range(40):  # let the drag's last values land (a slow runner) before counting key steps from it
        page.wait_for_timeout(100)
        now = round(grand() * 100)
        if now == last:
            break
        last = now
    start = round(grand() * 100)
    page.focus(sel)
    page.keyboard.press("ArrowUp")
    assert _wait(page, lambda: round(grand() * 100) == start + 1)
    page.keyboard.press("Shift+ArrowDown")
    assert _wait(page, lambda: round(grand() * 100) == start - 9)
    page.mouse.move(cx, b["y"] + b["height"] / 2)
    page.mouse.wheel(0, 100)  # down = -1 %
    assert _wait(page, lambda: round(grand() * 100) == start - 10)
    page.dblclick(sel)
    assert _wait(page, lambda: grand() == 1.0)
    assert page.inner_text(".desk-strip.grand .desk-level") == "100%"
    assert not errors
