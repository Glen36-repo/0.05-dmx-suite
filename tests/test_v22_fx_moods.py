# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v22 item 6: L / M / H on Move FX and Colour FX tiles - set_fx_moods (one setting with the settings panel's Moods
ticks), the Autopilot never picks an FX outside the set, a set with nothing on falls back to the bank with a warning,
none ticked is allowed, gig lock, undo, Claude tool."""

import asyncio

import pytest
import yaml
from test_autopilot import app  # noqa: F401 - pytest fixture

from dmx_suite.fxbanks import BY_ID, Pick, available
from dmx_suite.store import LockedError

from rulecheck import check_frame


def rig_file(app):
    return yaml.safe_load((app.files.root / "rigs" / f"{app.names[0]}.yaml").read_text(encoding="utf-8"))


def picks(app, n, mood):
    ap = app.autopilot
    ap.set_on(True, app.t.t)
    ap.set_mood(mood, app.t.t)
    out = []
    for _ in range(n):
        out.append(Pick.from_dict(ap.change(app.t.t, "timer").look))
        app.t.advance(1)
    return out


def test_set_fx_moods_writes_the_override_only_when_it_differs(app):
    assert BY_ID["float"].moods == ("low",)
    r = app.set_fx_moods("float", ["low", "mid"])
    assert r["fx"] == {"float": ["low", "mid"]} and r["backup"]
    assert rig_file(app)["autopilot"]["fx"]["float"] == {"moods": ["low", "mid"]}
    assert app.fx_item("float")["moods"] == ["low", "mid"]  # what the settings panel ticks
    app.set_fx_moods("float", ["low"])  # back to its default: no override left
    assert "float" not in (rig_file(app).get("autopilot") or {}).get("fx", {})
    # several at once (one backup), Colour FX too, other settings kept
    app.save_fx("ballyhoo", {"priority": 5})
    app.set_fx_moods(["ballyhoo", "rainbow"], "mid")
    fx = rig_file(app)["autopilot"]["fx"]
    assert fx["ballyhoo"] == {"priority": 5, "moods": ["mid"]} and fx["rainbow"] == {"moods": ["mid"]}
    with pytest.raises(ValueError, match="no Move or Colour FX 'nope'"):
        app.set_fx_moods(["nope"], ["low"])
    with pytest.raises(ValueError, match="low, mid and high"):
        app.set_fx_moods(["float"], ["loud"])


def test_variants_have_their_own_moods(app):
    vid = app.duplicate_fx("circle")["item"]["id"]
    app.set_fx_moods(vid, ["low"])
    assert rig_file(app)["autopilot"]["variants"][vid]["moods"] == ["low"]
    assert app.rig_auto().item(vid).moods == ("low",)
    assert app.rig_auto().item("circle").moods == ("mid", "high")


def test_none_ticked_means_never_picked(app):
    app.set_fx_moods("ballyhoo", [])
    assert app.rig_auto().item("ballyhoo").moods == ()
    assert all(p.move != "ballyhoo" for p in picks(app, 300, "high"))


def test_autopilot_never_picks_an_fx_with_the_set_off(app):
    app.set_fx_moods("ballyhoo", ["mid"])  # Glen's acceptance: H off on Ballyhoo, run HIGH
    app.set_fx_moods("float", ["mid"])  # and Float's only set (L) off
    hi = picks(app, 300, "high")
    assert all(p.move != "ballyhoo" for p in hi)
    lo = picks(app, 300, "low")
    assert all(p.move != "float" for p in lo)
    assert any(p.move == "float" for p in picks(app, 300, "mid"))  # still plays where it's on
    assert not app.autopilot.status(app.t.t)["warnings"]


def test_a_set_with_no_move_fx_falls_back_to_the_bank_with_a_warning(app):
    ar = app.rig_auto()
    moves = [i.id for i in available(ar, "move")]
    app.set_fx_moods(moves, ["low", "mid"])  # nothing plays in High
    ps = picks(app, 200, "high")
    assert {p.move for p in ps} - {None}, "falls back to the bank, not to no movement"
    w = app.autopilot.status(app.t.t)["warnings"]
    assert any("No Move FX is set to play in High" in x for x in w), w
    # the heads stay inside their limits while the fallback plays (rule 8)
    for _ in range(40):
        app.t.advance(1 / 40)
        app.engine.tick()
        check_frame(app.engine, None, "fallback")
    picks(app, 3, "mid")
    assert not app.autopilot.status(app.t.t)["warnings"]


def test_a_set_with_no_colour_fx_warns(app):
    colours = [i.id for i in available(app.rig_auto(), "colour")]
    app.set_fx_moods(colours, ["high"])
    ps = picks(app, 50, "low")
    assert all(p.colour for p in ps)
    assert any("No Colour FX is set to play in Low" in x for x in app.autopilot.status(app.t.t)["warnings"])


def test_a_mood_change_doesnt_change_the_playing_look(app):
    ap = app.autopilot
    ap.set_on(True, app.t.t)
    ap.set_mood("high", app.t.t)
    d = ap.change(app.t.t, "timer")
    while not d.look.get("move"):
        app.t.advance(1)
        d = ap.change(app.t.t, "timer")
    look = dict(d.look)
    app.t.advance(5)  # past the crossfade (a save mid-fade restarts it - for any rig save, not just moods)
    app.engine.tick()
    frame = {u: bytes(f) for u, f in app.engine.frames.items()}
    app.set_fx_moods(look["move"], ["low"])  # the playing Move FX is now off for High
    assert ap.st.pick.to_dict() == Pick.from_dict(look).to_dict()  # it keeps playing; only the next pick changes
    app.engine.tick()  # same clock: the same frame (no change until the next pick)
    assert {u: bytes(f) for u, f in app.engine.frames.items()} == frame


def test_gig_lock_refuses_and_undo_restores(app):
    app.set_fx_moods("swim", ["high"])
    app.store.undo()
    app.reload()
    assert app.rig_auto().item("swim").moods == BY_ID["swim"].moods
    app.set_gig_lock(True)
    with pytest.raises(LockedError):
        app.set_fx_moods("swim", ["high"])


def test_claude_tool(tmp_path):
    import test_web as w
    from test_web import CLAUDE

    from dmx_suite.claude_tools import DmxTools

    gen = w.running.__wrapped__(tmp_path)
    a, url, root = next(gen)
    try:
        t = DmxTools(shows=root, url=url, token=CLAUDE)
        out = t.set_fx_moods(["ballyhoo", "par_bump"], ["mid", "high"])
        assert "ballyhoo: mid, high" in out and "par_bump: mid, high" in out
        assert a.rig_auto().item("ballyhoo").moods == ("mid", "high")
        assert "never picked" in t.set_fx_moods("ballyhoo", [])
        assert "set_fx_moods" in t.get_guide()
    finally:
        gen.close()


def test_set_fx_moods_is_a_tool():
    pytest.importorskip("mcp")
    from test_web import CLAUDE, SHOWS

    from dmx_suite.claude_tools import DmxTools
    from dmx_suite.mcp_server import build_server

    server = build_server(DmxTools(shows=SHOWS, url="http://127.0.0.1:9", token=CLAUDE))
    assert "set_fx_moods" in {x.name for x in asyncio.run(server.list_tools())}
