# ruff: noqa: F811 - pytest fixtures imported from test_autopilot are used as arguments
"""v12 item 7.2: Skip and Back on the multi-step flows (backend)."""

import pytest
from test_autopilot import app  # noqa: F401 - pytest fixture

from dmx_suite import intensity as iv
from dmx_suite.curvematch import STEPS

# ------------------------------------------------------------------ curve match wizard


@pytest.mark.parametrize("skip", [[0], [0, 3]])
def test_match_completes_with_steps_skipped(app, skip):
    a = app
    a.matcher.action({"action": "start", "type": "lcb803"})
    for i, s in enumerate(STEPS):
        if i in skip:
            st = a.matcher.action({"action": "skip", "step": i})
        else:
            st = a.matcher.action({"action": "set", "step": i, "value": s ** 2, "next": i < 3})
    assert st["skipped"] == skip and set(st["values"]) == {str(i) for i in range(4) if i not in skip}
    out = a.matcher.action({"action": "save"})
    lc = a.engine.rig.patch.types["lcb803"].light_curve
    assert iv.apply(lc, 0.5) == pytest.approx(0.25, abs=1e-3)  # fitted from the steps that were matched
    assert out["saved"][0] == 0 and out["saved"][-1] == 100


def test_skip_moves_on_and_set_unskips(app):
    a = app
    a.matcher.action({"action": "start", "type": "lcb803"})
    st = a.matcher.action({"action": "set", "step": 1, "skip": True})  # MCP match_set(skip=True) form
    assert st["step"] == 2 and st["skipped"] == [1]
    st = a.matcher.action({"action": "set", "step": 1, "value": 0.06})
    assert st["skipped"] == [] and st["values"]["1"] == 0.06


def test_every_step_skipped_cannot_save(app):
    a = app
    a.matcher.action({"action": "start", "type": "lcb803"})
    for i in range(4):
        a.matcher.action({"action": "skip", "step": i})
    with pytest.raises(ValueError, match="every step was skipped"):
        a.matcher.action({"action": "save"})


# ------------------------------------------------------------------ Rig not responding (fault finder)


def _ff_app(tmp_path):
    import test_v5_faultfind as ffmod  # its fixture: a USB DMX (Open) output on a fake serial port

    return ffmod.app.__wrapped__(tmp_path)


def test_fault_find_skip_and_back(tmp_path):
    gen = _ff_app(tmp_path)
    a = next(gen)
    try:
        v = a.fault_find("start")
        v = a.fault_find("answer", "yes")
        assert v["step"] == "cycle" and "skip" in v["answers"] and v["can_back"]
        v = a.fault_find("answer", "skip")  # skipped: moves on, recorded, not a fail
        assert v["step"] == "wireless" and v["history"][-1] == {**v["history"][-1], "step": "cycle", "result": "skipped"}
        v = a.fault_find("answer", "fail")
        assert v["step"] == "lead"
        v = a.fault_find("answer", "back")  # back to wireless, its answer off the history
        assert v["step"] == "wireless" and v["history"][-1]["step"] == "cycle"
        v = a.fault_find("answer", "back")
        v = a.fault_find("answer", "back")  # back past the steps to the question
        assert v["stage"] == "question" and [h["step"] for h in v["history"]] == ["Interface checks"]
        with pytest.raises(ValueError, match="nothing to go back"):
            a.fault_find("answer", "back")
        v = a.fault_find("answer", "yes")
        v = a.fault_find("answer", "pass")  # done ...
        assert v["stage"] == "done" and v["can_back"]
        v = a.fault_find("answer", "back")  # ... and Back reopens the step
        assert v["stage"] == "steps" and v["step"] == "cycle" and not v["outcome"]
        with pytest.raises(ValueError, match="pass, fail or skip"):
            a.fault_find("answer", "maybe")
        assert a.fault_find("answer", "back")["stage"] == "question"  # a refused answer added no Back step
    finally:
        gen.close()


# ------------------------------------------------------------------ cycle break methods


def test_cycle_skip_and_back(tmp_path):
    import test_v5_cycle as cmod

    gen = cmod.open_app.__wrapped__(tmp_path)
    app, p = next(gen)
    try:
        app.engine.drivers[0]._d2xx_available = lambda: False
        c = app.start_cycle(0, step_s=30)  # long steps: only Skip / Back move it
        assert c["step"] == 1 and c["of"] == 3
        c = app.cycle_nav("skip")
        assert c["step"] == 2 and app.engine.drivers[0].settings["break_method"] == "baud_drop"
        c = app.cycle_nav("back")
        assert c["step"] == 1 and app.engine.drivers[0].settings["break_method"] == "serial_break"
        assert app.cycle_nav("back")["step"] == 1  # stays on the first
        app.cycle_nav("skip")
        c = app.cycle_confirm()  # confirms the method shown now
        assert c["state"] == "confirmed" and c["result"]["break_method"] == "baud_drop"
        app.start_cycle(0, step_s=30)
        for _ in range(3):
            c = app.cycle_nav("skip")  # past the last: no response, the output put back
        cmod.wait(lambda: app.cycle.state != "running")
        assert app.cycle.state == "no_response"
        with pytest.raises(ValueError, match="skip or back"):
            app.cycle.nav("sideways")
    finally:
        gen.close()


# ------------------------------------------------------------------ drum kit learn: Cancel


def test_kit_learn_cancel(tmp_path):
    import test_v6_kits as kmod

    gen = kmod.app.__wrapped__(tmp_path)  # the kits fixture (a show with the band kit)
    a = next(gen)
    try:
        a.new_kit("my_kit")
        a.set_active_kit("my_kit")
        before = a._kit_data("my_kit")["pieces"]["snare"]["zones"]["head"]["notes"]
        a.kit_learn("my_kit", "snare", "head")
        assert a.kit_learn_cancel()["result"] == "cancelled"
        kmod.note(a, 99)  # the next hit isn't learned
        assert a._kit_data("my_kit")["pieces"]["snare"]["zones"]["head"]["notes"] == before
        assert a.kit_learn_cancel()["result"] == "cancelled"  # nothing armed: no change, no error
    finally:
        gen.close()


def test_match_next_and_back_are_relative(app):
    a = app
    a.matcher.action({"action": "start", "type": "lcb803"})
    assert a.matcher.action({"action": "next"})["step"] == 1
    assert a.matcher.action({"action": "next"})["step"] == 2  # a second click moves on again (never repeats a step)
    assert a.matcher.action({"action": "back"})["step"] == 1
    for _ in range(5):
        st = a.matcher.action({"action": "next"})
    assert st["step"] == 3  # stays on the last step
