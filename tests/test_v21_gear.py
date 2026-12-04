"""v21 Part A: MIDI out gear (outputs.yaml), device profiles (data, a safe formula language), stored messages and
`{send: gear.msg}` in Override panels and an input's send_midi; rename / delete with references; format 18."""

import shutil
from pathlib import Path

import mido
import pytest
import yaml

from dmx_suite.app import App
from dmx_suite.busk_midi import parse_midi
from dmx_suite.fixtures import ConfigError
from dmx_suite.midi.expr import Expr
from dmx_suite.midi.gear import parse_outputs, rename_send_refs, send_refs, warnings, where_used
from dmx_suite.midi.outputs import MidiOutputs
from dmx_suite.midi.profiles import load_profiles, parse_profile
from dmx_suite.output import LogDriver
from dmx_suite.showfiles import check_all, load_show
from dmx_suite.store import ShowStore, StoreError
from dmx_suite.versions import FORMAT

from conftest import Clock

SHOWS = Path(__file__).resolve().parents[1] / "shows"

OUTPUTS = {"version": 18, "gear": {
    "hx": {"name": "HX Stomp", "port": "HX", "channel": 4, "profile": "line6_hx_stomp", "messages": {
        "blink": {"name": "02C Blink Bass", "helper": "preset", "fields": {"bank": 2, "slot": "C"}},
        "a3": {"name": "03A", "helper": "preset", "fields": {"bank": 3, "slot": "A"}, "parts": [{"type": "pc", "number": 6}]},
        "snap2": {"name": "Snapshot 2", "parts": [{"type": "cc", "number": 69, "value": 1, "off": None}]},
        "pair": {"name": "Pair", "parts": [{"type": "pc", "number": 1}, {"type": "pc", "number": 2, "delay_ms": 50}]},
    }},
    "kemper": {"name": "Kemper GTR A", "port": "Kemper", "channel": 1, "profile": "kemper_profiler", "messages": {
        "p3": {"name": "Perf 3 slot 2", "helper": "performance", "fields": {"performance": 3, "slot": 2}}}},
}}

PANELS = {"version": 18, "panels": {"band": {"name": "Band", "release_fade_s": 0.0, "widgets": [
    {"id": "blink", "type": "midi", "label": "Blink", "midi": {"send": "hx.blink"}},
    {"id": "raw", "type": "midi", "label": "Raw", "midi": {"type": "pc", "port": "HX", "channel": 4, "number": 5}},
]}}}


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "shows"
    shutil.copytree(SHOWS, r, ignore=shutil.ignore_patterns(".backups", ".state.json", ".giglock"))
    (r / "outputs.yaml").write_text(yaml.safe_dump(OUTPUTS, sort_keys=False), encoding="utf-8")
    (r / "panels.yaml").write_text(yaml.safe_dump(PANELS, sort_keys=False), encoding="utf-8")
    return r


class FakeOut:
    def __init__(self, log, name):
        self.log, self.name = log, name

    def send(self, msg):
        self.log.append((self.name, msg))


@pytest.fixture
def app(root, tmp_path):
    a = App(load_show(root), [LogDriver()], state_path=root / ".state.json", log_dir=tmp_path / "logs", clock=Clock())
    sent: list = []
    a.engine.rig.midi_outputs = [{"device": "midi-out:HX", "alias": "HX"}, {"device": "midi-out:Kemper", "alias": "Kemper"}]
    a.midi_outputs = MidiOutputs(["HX", "Kemper"], a.midi_out_monitor, lister=lambda: ["HX Stomp MIDI", "Kemper MIDI"],
                                 opener=lambda n: FakeOut(sent, n))
    yield a, sent
    a.engine.stop()


def _bytes(sent):
    return [(m.type, m.channel + 1, getattr(m, "program", getattr(m, "control", None)), getattr(m, "value", None))
            for _, m in sent]


# ------------------------------------------------------------------ expressions and profiles

def test_expressions_are_safe_whole_number_arithmetic():
    e = Expr("(bank - 1) * 3 + slot", {"bank", "slot"}, "t")
    assert e.eval({"bank": 2, "slot": 2}) == 5
    assert Expr("n / 2", {"n"}, "t").eval({"n": 7}) == 3  # whole-number division
    assert Expr("-n % 128", {"n"}, "t").eval({"n": 1}) == 127
    assert Expr(69, set(), "t").eval({}) == 69
    for bad, msg in (("__import__('os')", "only whole numbers"), ("x + 1", "isn't one of the fields"),
                     ("1.5 * n", "only whole numbers"), ("n.real", "only whole numbers"), ("n if n else 1", "only"),
                     ("n ** 2", "only whole numbers"), ("", "empty"), ("(", "can't read")):
        with pytest.raises(ConfigError, match=msg):
            Expr(bad, {"n"}, "t")
    with pytest.raises(ConfigError, match="divides by zero"):
        Expr("n / 0", {"n"}, "t").eval({"n": 1})


def test_builtin_profiles_load_and_hx_is_the_only_confirmed():
    P = load_profiles(None)
    assert not P.problems
    assert {"generic", "line6_hx_stomp", "line6_helix", "kemper_profiler", "fractal_axefx3", "neural_quad_cortex",
            "boss_gt_katana", "strymon"} <= set(P.by_id)
    confirmed = {pid for pid, p in P.by_id.items() if p.confirmed}
    assert confirmed == {"generic", "line6_hx_stomp"}  # the rest show "check against your manual"
    assert all(p.info()["read_only"] for p in P.by_id.values())


def test_builtin_helpers():
    P = load_profiles(None)
    hx = P.get("line6_hx_stomp").helper("preset")
    assert hx.make({"bank": 2, "slot": "C"}) == [{"type": "pc", "number": 5}]  # confirmed on the unit 04/12/2026
    assert hx.make({"bank": 3, "slot": "A"}) == [{"type": "pc", "number": 6}]
    assert hx.describe({"bank": 2, "slot": "C"}) == "02C"
    k = P.get("kemper_profiler").helper("performance").make({"performance": 3, "slot": 2})
    assert k[-1] == {"type": "pc", "number": 11}  # (3 - 1) * 5 + 2 - 1
    axe = P.get("fractal_axefx3").helper("preset").make({"preset": 300})
    assert axe == [{"type": "cc", "number": 0, "value": 2, "off": None}, {"type": "pc", "number": 44}]
    both = parse_profile({"id": "x", "helpers": {"p": {"fields": {"n": "0-16383"}, "bank": {"msb": "n / 128 / 128",
                                                                                            "lsb": "n / 128 % 128"},
                                                      "pc": "n % 128"}}})
    assert [p["number"] for p in both.helper("p").make({"n": 300})] == [0, 32, 44]
    with pytest.raises(ConfigError, match="bank must be a whole number 1-42"):
        hx.make({"bank": 43, "slot": "A"})
    with pytest.raises(ConfigError, match="slot must be one of A, B, C"):
        hx.make({"bank": 1, "slot": "D"})
    with pytest.raises(ConfigError, match="MIDI needs 0-127"):
        parse_profile({"id": "y", "helpers": {"p": {"fields": {"n": "0-200"}, "pc": "n"}}}).helper("p").make({"n": 200})


def test_profile_validation():
    with pytest.raises(ConfigError, match="give one of pc, cc or note"):
        parse_profile({"id": "a", "helpers": {"p": {"fields": {"n": "1-3"}}}})
    with pytest.raises(ConfigError, match="needs value"):
        parse_profile({"id": "a", "helpers": {"p": {"fields": {"n": "1-3"}, "cc": 69}}})
    with pytest.raises(ConfigError, match="isn't one of the fields"):
        parse_profile({"id": "a", "helpers": {"p": {"fields": {"n": "1-3"}, "pc": "bank"}}})
    with pytest.raises(ConfigError, match="range like 1-42"):
        parse_profile({"id": "a", "helpers": {"p": {"fields": {"n": "lots"}, "pc": "n"}}})


def test_user_profile_from_this_laptop_and_the_show(tmp_path):
    user = tmp_path / "user"
    user.mkdir()
    (user / "mine.yaml").write_text("version: 18\nid: mine\nname: Mine\nhelpers:\n  p: {fields: {n: 1-10}, pc: n + 100}\n")
    (user / "generic.yaml").write_text("version: 18\nid: generic\nname: Hijack\n")  # can't shadow a built-in
    show = tmp_path / "show"
    (show / "profiles").mkdir(parents=True)
    (show / "profiles" / "theirs.yaml").write_text("version: 18\nid: theirs\nhelpers:\n  p: {fields: {n: 1-3}, pc: n}\n")
    P = load_profiles(show, user)
    assert P.get("mine").source == "user" and P.get("theirs").source == "show"
    assert P.get("generic").name == "Generic MIDI"
    assert P.get("mine").helper("p").make({"n": 2}) == [{"type": "pc", "number": 102}]


# ------------------------------------------------------------------ outputs.yaml

def test_outputs_parse_helper_bytes_and_kept_bytes():
    out = parse_outputs({k: v for k, v in OUTPUTS.items() if k != "version"}, load_profiles(None))
    hx = out.gear["hx"]
    assert hx.messages["blink"].parts == [{"type": "pc", "number": 5}]  # worked out by the profile
    p = out.resolve("hx.blink")
    assert [(x.type, x.port, x.channel, x.number) for x in p] == [("pc", "HX", 4, 5)]
    assert [x.number for x in out.resolve("kemper.p3")] == [32, 11]  # bank select CC32 then the PC
    kept = parse_outputs({"gear": {"hx": {"port": "HX", "channel": 4, "profile": "generic", "messages": {
        "a3": {"name": "03A", "helper": "preset", "fields": {"bank": 3, "slot": "A"}, "parts": [{"type": "pc", "number": 6}]}}}}},
        load_profiles(None))
    m = kept.gear["hx"].messages["a3"]
    assert m.parts == [{"type": "pc", "number": 6}] and m.helper is None  # profile changed: bytes stay (B5)
    for bad, msg in (({"gear": {"hx": {"port": "HX", "channel": 17}}}, "channel must be 1-16"),
                     ({"gear": {"hx": {"channel": 1}}}, "port must name"),
                     ({"gear": {"hx": {"port": "HX", "profile": "nope"}}}, "no device profile"),
                     ({"gear": {"hx": {"port": "HX", "messages": {"m": {"name": "x"}}}}}, "needs parts"),
                     ({"gear": {"hx": {"port": "HX", "messages": {"m": {"parts": [{"send": "hx.m"}]}}}}}, "can't send another"),
                     ({"gear": {"hx": {"port": "HX", "messages": {"m": {"parts": [{"type": "pc", "number": 200}]}}}}}, "0-127")):
        with pytest.raises(ConfigError, match=msg):
            parse_outputs(bad, load_profiles(None))


def test_send_parts_parse_only_where_they_belong():
    p = parse_midi({"send": "hx.blink"}, "button")
    assert p[0].type == "send" and p[0].send == "hx.blink"
    assert parse_midi([{"send": "hx.blink", "delay_ms": 100}], "x", input_part=True)[0].delay_ms == 100
    with pytest.raises(ConfigError, match="fader sends a cc"):
        parse_midi({"send": "hx.blink"}, "fader", fader=True)
    with pytest.raises(ConfigError, match="takes only send"):
        parse_midi({"send": "hx.blink", "delay_ms": 5}, "button")  # Override: no delay
    with pytest.raises(ConfigError, match="gear.message"):
        parse_midi({"send": "blink"}, "button")


def test_unknown_reference_is_a_load_problem(root):
    assert not [p for p in check_all(root) if not p.startswith("warning")]
    doc = yaml.safe_load((root / "panels.yaml").read_text())
    doc["panels"]["band"]["widgets"][0]["midi"] = {"send": "hx.nope"}
    (root / "panels.yaml").write_text(yaml.safe_dump(doc))
    probs = check_all(root)
    assert any("panels.yaml: send hx.nope" in p and "no message 'nope'" in p for p in probs)
    with pytest.raises(ConfigError, match="hx.nope"):
        load_show(root)


def test_overlap_warning():
    out = parse_outputs({"gear": {"a": {"name": "A", "port": "0.05 MIDI Out", "channel": 4},
                                  "b": {"name": "B", "port": "0.05 MIDI Out", "channel": 4},
                                  "c": {"name": "C", "port": "0.05 MIDI Out", "channel": 2}}}, load_profiles(None))
    w = warnings(out, {2}, "0.05 MIDI Out")
    assert any("B and A are both on 0.05 MIDI Out channel 4" in x for x in w)
    assert any(x.startswith("C is on 0.05 MIDI Out channel 2, which a MIDI node's input also uses") for x in w)
    assert warnings(out, set(), "0.05 MIDI Out") == [w[0]]


# ------------------------------------------------------------------ sending by name

def test_override_sends_the_same_bytes_as_the_raw_form(app):
    a, sent = app
    a.busk("band", "blink", True)
    a.busk("band", "blink", False)
    named = _bytes(sent)
    sent.clear()
    a.busk("band", "raw", True)
    a.busk("band", "raw", False)
    assert named == _bytes(sent) == [("program_change", 4, 5, None)]
    assert a.gear_sent["hx.blink"][0] == 1
    view = a.gear_view()
    hx = next(g for g in view["gear"] if g["id"] == "hx")
    assert hx["online"] and next(m for m in hx["messages"] if m["id"] == "blink")["count"] == 1


def test_input_send_midi_by_name(app):
    a, sent = app
    a.engine.set_drum(True)
    a.set_input_does("snare", [{"id": "send_midi", "params": {"messages": [{"send": "hx.a3"}, {"send": "kemper.p3"}]}}])
    a.router.handle_mido(mido.Message("note_on", channel=9, note=38, velocity=100), "TD-25")
    a.router.handle_mido(mido.Message("note_off", channel=9, note=38, velocity=0), "TD-25")
    assert _bytes(sent) == [("program_change", 4, 6, None), ("control_change", 1, 32, 0), ("program_change", 1, 11, None)]


def test_edit_a_message_changes_every_button_without_reload(app, root):
    a, sent = app
    a.store.put_midi_output("hx", "blink", {"name": "02C", "parts": [{"type": "pc", "number": 9}]})
    a.reload()
    a.busk("band", "blink", True)
    assert _bytes(sent) == [("program_change", 4, 9, None)]


def test_delayed_parts_from_an_override_keep_their_order(app):
    a, sent = app
    a.store.put("panels", "", {"panels": {"band": {"name": "Band", "widgets": [
        {"id": "pair", "type": "midi", "label": "Pair", "midi": {"send": "hx.pair"}}]}}})
    a.reload()
    a.busk("band", "pair", True)
    assert a.input_midi.wait_idle()
    assert [x[2] for x in _bytes(sent)] == [1, 2]


def test_send_gear_works_under_gig_lock_and_edits_do_not(app):
    a, sent = app
    a.set_gig_lock(True)
    assert "sent" in a.send_gear("hx.snap2")
    assert _bytes(sent) == [("control_change", 4, 69, 1)]
    with pytest.raises(Exception, match="gig lock|locked"):
        a.store.put_midi_output("hx", "x", {"name": "x", "parts": [{"type": "pc", "number": 1}]})


def test_missing_port_is_one_alert_per_gear(app):
    a, _ = app
    a.midi_outputs = MidiOutputs(["HX", "Kemper"], a.midi_out_monitor, lister=lambda: [], opener=lambda n: None)
    gear = [d for d in a.devices() if d["kind"] == "midi_gear"]
    assert sorted(d["name"] for d in gear) == ["HX Stomp", "Kemper GTR A"]


# ------------------------------------------------------------------ store: rename / delete

def test_rename_message_and_gear_rewrite_references(root):
    s = ShowStore(root)
    s.rename_midi_output("hx.blink", "hx.blink_bass")
    widget = yaml.safe_load((root / "panels.yaml").read_text())["panels"]["band"]["widgets"][0]
    assert widget["midi"] == {"send": "hx.blink_bass"}
    s.rename_midi_output("hx", "stomp")
    doc = yaml.safe_load((root / "outputs.yaml").read_text())
    assert list(doc["gear"]) == ["stomp", "kemper"] and "blink_bass" in doc["gear"]["stomp"]["messages"]
    widget = yaml.safe_load((root / "panels.yaml").read_text())["panels"]["band"]["widgets"][0]
    assert widget["midi"] == {"send": "stomp.blink_bass"}
    with pytest.raises(StoreError, match="within its gear"):
        s.rename_midi_output("stomp.a3", "kemper.a3")
    assert not [p for p in check_all(root) if not p.startswith("warning")]


def test_delete_used_is_refused_with_the_users(root):
    s = ShowStore(root)
    with pytest.raises(StoreError, match=r"hx.blink is still used: panels.yaml \(Blink\)"):
        s.delete_midi_output("hx", "blink")
    with pytest.raises(StoreError, match="gear hx is still used"):
        s.delete_gear("hx")
    s.delete_midi_output("hx", "snap2")
    s.delete_gear("kemper")
    assert list(yaml.safe_load((root / "outputs.yaml").read_text())["gear"]) == ["hx"]


def test_put_helper_message_stores_its_bytes_and_user_profile_travels(root, tmp_path, monkeypatch):
    from dmx_suite.midi import profiles

    user = tmp_path / "userprof"
    user.mkdir()
    (user / "mine.yaml").write_text("version: 18\nid: mine\nname: Mine\nhelpers:\n  p: {fields: {n: 1-10}, pc: n + 100}\n")
    monkeypatch.setattr(profiles, "user_dir", lambda: user)
    s = ShowStore(root)
    s.put_midi_output("hx", "b1", {"name": "01B", "helper": "preset", "fields": {"bank": 1, "slot": "B"}})
    b1 = yaml.safe_load((root / "outputs.yaml").read_text())["gear"]["hx"]["messages"]["b1"]
    assert b1["parts"] == [{"type": "pc", "number": 1}]
    msg = {"name": "m", "helper": "p", "fields": {"n": 3}, "parts": [{"type": "pc", "number": 103}]}
    s.put_gear("fx", {"name": "FX", "port": "FX", "channel": 2, "profile": "mine", "messages": {"m": msg}})
    assert (root / "profiles" / "mine.yaml").exists()  # a copy in the show (travels in the .dms)
    monkeypatch.setattr(profiles, "user_dir", lambda: tmp_path / "other-laptop")
    sf = load_show(root)
    assert sf.profiles.get("mine").source == "show"
    assert sf.outputs.resolve("fx.m")[0].number == 103


def test_refs_helpers():
    d = {"songs": [{"name": "One", "send": ["hx.blink", "kemper.p3"]}],
         "widgets": [{"label": "B", "midi": [{"send": "hx.blink"}]}]}
    assert send_refs(d) == ["hx.blink", "kemper.p3", "hx.blink"]
    assert where_used(d, "hx.blink") == ["One", "B"]
    assert where_used(d, "kemper") == ["One"]
    r = rename_send_refs(d, "hx", "stomp")
    assert send_refs(r) == ["stomp.blink", "kemper.p3", "stomp.blink"]


def test_old_raw_panels_load_unchanged_and_format_18(root):
    sf = load_show(root)
    raw = sf.panels["band"].widget("raw").midi[0]
    assert (raw.type, raw.port, raw.channel, raw.number) == ("pc", "HX", 4, 5)
    assert FORMAT >= 18


@pytest.mark.parametrize("profile", ["0.05_band", "generic"])
def test_gear_sends_change_no_dmx_under_both_profiles(root, tmp_path, profile):
    rig = root / "rigs" / "full.yaml"
    rig.write_text(rig.read_text().replace("profile: 0.05_band", f"profile: {profile}"))
    clock = Clock()
    a = App(load_show(root), [LogDriver()], state_path=root / ".state.json", log_dir=tmp_path / "logs", clock=clock)
    try:
        a.engine.set_master(True)
        before = {u: bytes(f) for u, f in a.engine.output().items()}
        a.send_gear("hx.snap2")
        a.busk("band", "blink", True)
        a.busk("band", "blink", False)
        assert {u: bytes(f) for u, f in a.engine.output().items()} == before  # MIDI only: no DMX, haze or master
    finally:
        a.engine.stop()
