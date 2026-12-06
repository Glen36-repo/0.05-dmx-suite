# ruff: noqa: F811 - pytest fixtures imported from test_ui are used as arguments
"""v26 C1 (#91) in the browser: the step scene editor edits the step, never drops programmer values, shows the step
(set here vs from step N) and draws the step's colours on the stage view."""

import pytest
from test_ui import browser, ui  # noqa: F401 - pytest fixtures
from test_ui_v4 import open_steps
from test_ui_v8 import wait_for

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")

ROW = "#step-programmer .prog-row[data-attr={}]"
FILL = "getComputedStyle(document.querySelector('#scene-grid [data-id={}] rect.cell')).fill"


def pick(page, fid, add=False):
    """Select a whole light on the scene stage (a double click takes a pixel bar whole)."""
    cell = f"#scene-grid [data-id={fid}] rect.cell"
    page.wait_for_selector(cell)
    mods = ["Shift"] if add else []
    if page.locator(cell).count() > 1:
        page.dblclick(cell + "[data-px='0']", modifiers=mods)
    else:
        page.click(cell, modifiers=mods)


def lit_red(page, fid):
    """The stage view draws this light red (any red, after the display chain)."""
    js = f"() => {{ const m = {FILL.format(fid)}.match(/\\d+/g); return m && +m[0] > 120 && +m[1] < 60 && +m[2] < 60; }}"
    page.wait_for_function(js, timeout=5000)


def steps_of(page):
    return page.evaluate("import('/static/js/stepedit.js').then((m) => m._test.doc.steps)")


def test_pick_red_is_in_the_step_and_drawn_on_stage(ui):
    page, app, _, _ = ui
    open_steps(page)
    pick(page, "bar_2")
    page.click("#step-programmer .swatches button[title=red]")
    assert "set in this step" in page.inner_text(ROW.format("colour"))
    lit_red(page, "bar_2")  # drawn on the stage view without Record (MASTER on or off, nothing sent to the rig)
    page.click("#step-add")
    page.wait_for_function("document.querySelectorAll('#steps-list-pane .steps-list li').length === 2")
    # step 2: empty programmer, bar_2 red from step 1, still drawn red
    page.wait_for_function(f"document.querySelector('{ROW.format('colour')}')?.classList.contains('tracked')")
    assert "from step 1" in page.inner_text(ROW.format("colour"))
    assert page.inner_text("#prog-state") == ""
    lit_red(page, "bar_2")
    page.click("#steps-list-pane .steps-list li[data-step='0'] .name")
    page.wait_for_function(f"document.querySelector('{ROW.format('colour')}')?.classList.contains('set')")
    lit_red(page, "bar_2")
    assert steps_of(page)[0]["set"] == {"bar_2": {"colour": "red"}}
    assert steps_of(page)[1]["set"] == {}


def test_switching_with_programmer_only_values_asks(ui):
    page, app, _, _ = ui
    open_steps(page)
    page.click("#step-add")
    page.wait_for_function("document.querySelectorAll('#steps-list-pane .steps-list li').length === 2")
    page.click("#steps-list-pane .steps-list li[data-step='0'] .name")
    page.click("#write-prog")  # build in the programmer
    pick(page, "wash_l")
    page.click("#step-programmer .swatches button[title=blue]")
    assert "in the programmer" in page.inner_text(ROW.format("colour"))
    # Cancel: stays on step 1 with the programmer as it was
    page.click("#steps-list-pane .steps-list li[data-step='1'] .name")
    page.wait_for_selector("#prog-guard[open]")
    page.click("#guard-cancel")
    assert page.get_attribute("#steps-list-pane li[data-step='0']", "class").split().count("on") == 1
    assert "1 in the programmer" in page.inner_text("#prog-state")
    # Record into step 1, then on to step 2 with an empty programmer
    page.click("#steps-list-pane .steps-list li[data-step='1'] .name")
    page.wait_for_selector("#prog-guard[open]")
    page.click("#guard-record")
    page.wait_for_function("document.querySelector(\"#steps-list-pane li[data-step='1']\").classList.contains('on')")
    assert steps_of(page)[0]["set"] == {"wash_l": {"colour": "blue"}}
    assert page.inner_text("#prog-state") == ""
    # Discard: the programmer value goes, the step keeps what it had
    page.click("#step-programmer .swatches button[title=green]")
    page.click("#steps-list-pane .steps-list li[data-step='0'] .name")
    page.click("#guard-discard")
    page.wait_for_function("document.querySelector(\"#steps-list-pane li[data-step='0']\").classList.contains('on')")
    assert steps_of(page)[1]["set"] == {}
    assert page.inner_text("#prog-state") == ""


def test_swatch_sets_the_rgb_faders(ui):
    page, app, _, _ = ui
    open_steps(page)
    pick(page, "wash_l")
    page.click("#step-programmer .swatches button[title=red]")
    for k, v in (("red", "255"), ("green", "0"), ("blue", "0")):
        assert page.input_value(f"#step-programmer input[data-fader={k}]") == v
    to255 = "e => { e.value = 255; e.dispatchEvent(new Event('change')); }"
    page.eval_on_selector("#step-programmer input[data-fader=blue]", to255)
    page.wait_for_function("document.querySelector('#step-programmer input[data-fader=red]').value === '255'")
    c = steps_of(page)[0]["set"]["wash_l"]["colour"]
    assert c["red"] == 1 and c["blue"] == 1 and not c.get("green")


def test_heading_names_the_lights_and_shift_adds(ui):
    page, app, _, _ = ui
    open_steps(page)
    pick(page, "wash_l")
    assert "wash_l" in page.inner_text("#step-editing")
    pick(page, "wash_r", add=True)
    page.wait_for_function("document.querySelector('#step-editing').textContent.includes('wash_r')")
    assert "wash_l" in page.inner_text("#step-editing")


@pytest.mark.parametrize("fid", ["bar_1", "wash_l", "kick", "mh_a"])
def test_lit_is_saved_in_the_step_on_every_kind(ui, fid):
    page, app, _, _ = ui
    open_steps(page)
    pick(page, fid)
    page.wait_for_selector("#step-programmer input[data-lit]")  # with no colour set too
    page.eval_on_selector("#step-programmer input[data-lit]", "e => { e.value = 50; e.dispatchEvent(new Event('change')); }")
    page.wait_for_function(f"document.querySelector('{ROW.format('lit')}').classList.contains('set')")
    assert steps_of(page)[0]["set"][fid]["lit"] == 50


def doc_is(page, cond):
    """Wait until the step editor's doc passes `cond` (evaluate awaits the import; wait_for_function would not)."""
    return wait_for(page, lambda: page.evaluate(f"import('/static/js/stepedit.js').then((m) => {cond})"))


def test_editing_a_step_is_one_undo_per_change(ui):
    page, app, _, _ = ui
    open_steps(page)
    pick(page, "wash_l")
    page.click("#step-programmer .swatches button[title=red]")
    page.wait_for_timeout(600)
    page.click("#step-programmer .swatches button[title=blue]")
    page.wait_for_timeout(600)
    page.click("#steps-undo")
    assert doc_is(page, "m._test.doc.steps[0].set.wash_l?.colour === 'red'")
    page.click("#steps-undo")
    assert doc_is(page, "!m._test.doc.steps[0].set.wash_l")
