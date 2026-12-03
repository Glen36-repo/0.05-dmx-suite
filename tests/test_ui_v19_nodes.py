# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v19 Part A in the browser: Setup › 0.05 nodes lists every board (one row each: name or MAC end, type, firmware
with an update badge, state, signal, universe picker / DIN OUT), with Identify, Rename and Forget; boards joining
under gig lock say "not saved yet"; Interfaces never list our boards."""

import pytest
from test_node_app import pump
from test_ui import browser, go  # noqa: F401 - pytest fixture
from test_ui_v18_midi_out import OLD, nodeui  # noqa: F401 - pytest fixture

from dmx_suite.node import protocol as p


@pytest.mark.parametrize("width", [1280, 390])
def test_nodes_section(nodeui, width):
    page, app, node, errors = nodeui
    page.set_viewport_size({"width": width, "height": 900})
    go(page, "setup")
    rx = node.receivers[0]
    row = f"#nodes [data-node='{p.mac_str(rx.mac)}']"
    page.wait_for_selector(row)
    assert page.locator("#nodes tr[data-node]").count() == 6  # node + 3 receivers + 2 MIDI nodes
    assert "Receiver" in page.inner_text(row)
    assert "update" in page.inner_text(f"#nodes [data-node='{p.mac_str(OLD)}']")  # firmware 0.3: an update badge
    page.select_option(f"{row} [data-universe]", "2")  # a receiver's universe, no naming needed
    assert pump(app, lambda: rx.universe == 2)
    page.on("dialog", lambda d: d.accept("Stage left") if d.type == "prompt" else d.accept())
    page.click(f"{row} [data-rename]")
    assert pump(app, lambda: rx.name == "Stage left")
    app.flush_remembered()
    page.click(f"{row} [data-forget]")
    assert pump(app, lambda: p.mac_str(rx.mac) not in {m for m, _ in app.engine.rig.nodes})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    assert not errors


def test_not_saved_yet_under_gig_lock(nodeui):
    page, app, node, errors = nodeui
    from dmx_suite.node.sim import SimMidiNode

    app.flush_remembered()
    app.set_gig_lock(True)
    new = bytes.fromhex("F412FA00B009")
    node.midi_nodes.append(SimMidiNode(new, "Pads"))
    node._next_hb_ms = 0
    assert pump(app, lambda: any(n["mac"] == p.mac_str(new) for n in app.nodes()))
    go(page, "setup")
    page.wait_for_selector(f"#nodes [data-node='{p.mac_str(new)}'] .chip.warn")
    assert "not saved yet" in page.inner_text(f"#nodes [data-node='{p.mac_str(new)}']")
    assert not errors


def test_laptop_midi_out_switch(nodeui):
    page, app, node, errors = nodeui
    go(page, "setup")
    page.wait_for_selector("#node-midi-out")
    assert page.is_checked("#node-midi-out")
    page.uncheck("#node-midi-out")
    assert pump(app, lambda: app.engine.rig.node_midi_out is False)
    page.wait_for_function("!('want' in document.querySelector('#node-midi-out').dataset)")  # the page has caught up
    page.check("#node-midi-out")
    assert pump(app, lambda: app.engine.rig.node_midi_out is True)
    assert not errors
