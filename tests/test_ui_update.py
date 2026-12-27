# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""Update from inside the app: the offer beside the status strip and on Setup, the confirm, and what went wrong."""

import pytest
from test_ui import browser, go, ui  # noqa: F401 - pytest fixtures


@pytest.mark.parametrize("width", [390, 1366])
def test_offer_confirm_and_refusal(ui, width):
    page, app, root, errors = ui
    page.set_viewport_size({"width": width, "height": 800})
    assert page.is_hidden("#update-chip")
    ran = []
    app.updater.install = lambda before: ran.append(before)
    app.updater.install_hook = lambda p: True
    app.updater.found = {"latest": "v9.0.0", "file": {}}
    page.wait_for_selector("#update-chip:not(.hidden)")
    assert page.inner_text("#update-chip") == "Update to 9.0.0"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    said = []
    page.once("dialog", lambda d: (said.append(d.message), d.dismiss()))
    page.click("#update-chip")
    assert "lights may come on" in said[0] and not ran
    page.once("dialog", lambda d: d.accept())
    with page.expect_response("**/api/update/install") as r:
        page.click("#update-chip")
    assert r.value.ok and ran
    app.updater.state, app.updater.error = "idle", "Not updated: the download was damaged"
    go(page, "setup")
    page.wait_for_function("document.querySelector('#update-result').textContent.includes('damaged')")
    assert page.is_visible("#update-install")
    page.screenshot(path=f"/tmp/up{width}.png")
