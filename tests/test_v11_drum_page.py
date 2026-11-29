# ruff: noqa: F811 - pytest fixtures imported from test_v6_kits are used as arguments
"""v11 items 2 and 3: the Drum page backend - settings (flash time, tail, lights left out of DRUM) saved to the
rig, the pads, the notes heard, and test hits that go through the real MIDI route."""

import pytest
import yaml
from test_v6_kits import app  # noqa: F401 - pytest fixture

from dmx_suite.store import LockedError


def _lit(app, fid):
    fx = app.engine.rig.patch.fixtures[fid]
    frame = app.engine.frames[fx.universe]
    return any(frame[fx.slot(c)] for c in fx.type.channels if c.role in ("red", "green", "blue", "white", "amber"))


def test_view(app):
    v = app.drum_view()
    assert v["available"] and not v["drum"] and v["settings"] == {"flash_ms": 120, "tail": False, "tail_ms": 250,
                                                                  "exclude": []}
    assert "bar_1" in v["drum_lights"] and v["excluded"] == []
    snare = next(p for p in v["pads"] if p["input"] == "snare")
    assert snare["fixtures"] == ["bars"] and snare["notes"]


def test_settings_saved_per_rig_and_applied_live(app):
    r = app.save_drum({"flash_ms": 200, "tail": True, "tail_ms": 300, "exclude": ["movers"]})
    assert r["settings"]["flash_ms"] == 200 and r["backup"]
    data = yaml.safe_load((app.files.root / "rigs" / "full.yaml").read_text(encoding="utf-8"))
    assert data["drum"] == {"flash_ms": 200, "tail": True, "tail_ms": 300, "exclude": ["movers"]}
    rig = app.engine.rig
    assert rig.drum.tail_s == 0.3 and rig.drum_excluded and rig.drum_excluded.isdisjoint(rig.drum_lights)
    assert set(r["excluded"]) == set(rig.drum_excluded)
    with pytest.raises(Exception, match="10-2000"):
        app.save_drum({"flash_ms": 1})
    with pytest.raises(ValueError, match="settings are"):
        app.save_drum({"colour": "red"})


def test_settings_refused_under_gig_lock(app):
    app.set_gig_lock(True)
    with pytest.raises(LockedError):
        app.save_drum({"flash_ms": 200})
    app.set_gig_lock(False)


def test_test_hit_goes_through_the_midi_route(app):
    assert app.drum_hit("snare") == "flash ignored (DRUM off)"
    app.engine.set_drum(True)
    app.engine.tick()
    assert not _lit(app, "bar_1")
    assert app.drum_hit("snare", 120).startswith("flash bars")
    assert _lit(app, "bar_1")
    heard = app.drum_view()["heard"]
    assert heard[-1]["input"].lower().startswith("snare") and heard[-1]["port"] == "test"
    with pytest.raises(ValueError, match="no drum pad"):
        app.drum_hit("nope")


def test_hit_all_and_by_note(app):
    app.engine.set_drum(True)
    assert app.drum_hit() == "flash all drum lights"
    assert all(_lit(app, f) for f in ("bar_1", "bar_2"))
    app.engine.set_master(False)
    assert app.drum_hit() == "flash ignored (MASTER off)"
    app.engine.set_master(True)
    pad = next(p for p in app.drum_pads() if p["input"] == "snare")
    assert app.drum_hit(note=pad["notes"][0], channel=pad["channel"]).startswith("flash bars")


def test_excluded_pad_light_ignores_test_hits(app):
    app.save_drum({"exclude": ["bars"]})
    app.engine.set_drum(True)
    app.engine.tick()
    before = _lit(app, "bar_1")
    app.drum_hit("snare")
    assert _lit(app, "bar_1") == before and "bar_1" not in app.engine.flashes


def test_api(app):
    from test_web import CLAUDE, TOKEN, call

    from dmx_suite.web.server import WebServer

    web = WebServer(app, "127.0.0.1", 0, token=TOKEN, claude_token=CLAUDE)
    web.start()
    try:
        url = f"http://127.0.0.1:{web.port}/api/drum"
        assert call(url)[1]["available"]
        st, r = call(url, "POST", {"action": "set", "on": True})
        assert st == 200 and r["drum"] and app.engine.drum
        st, r = call(url, "POST", {"action": "hit", "input": "snare", "velocity": 100})
        assert st == 200 and r["result"].startswith("flash bars")
        st, r = call(url, "POST", {"action": "settings", "settings": {"tail": True}})
        assert st == 200 and r["settings"]["tail"]
        assert call(url, "POST", {"action": "settings", "settings": {"tail_ms": 1}})[0] == 400
        assert call(url, "POST", {"action": "nope"})[0] == 400
    finally:
        web.stop()


def test_test_hits_never_feed_the_tempo(app):
    tc = app.ctl.tempo
    tc.set_source("drums", app.engine.clock())
    app.engine.set_drum(True)
    calls = []
    real = tc.hit
    tc.hit = lambda *a, **k: (calls.append(a), real(*a, **k))[1]
    for _ in range(8):
        app.drum_hit("snare")
        app.drum_hit()
    assert calls == []  # Drum page test hits: the lights, never the tempo
    assert not app.router.test_hit
    from test_v6_kits import note

    note(app, app.router.inputs.inputs["snare"].numbers[0])
    assert calls  # a real pad still feeds it


def test_upgrade_drops_per_pad_flash_time(caplog):
    import logging

    from dmx_suite.versions import upgrade

    with caplog.at_level(logging.WARNING):
        mid = upgrade({"version": 10, "mappings": [{"input": "snare", "action": "flash", "fixtures": ["bars"],
                                                    "length_ms": 150}]}, "midi")
        ins = upgrade({"version": 10, "kits": {"k": {"pieces": {"snare": {"zones": {"head": {
            "notes": [38], "flash": {"fixtures": ["bars"], "length_ms": 200}}}}}}}}, "inputs")
    assert mid["mappings"][0] == {"input": "snare", "action": "flash", "fixtures": ["bars"]}
    assert ins["kits"]["k"]["pieces"]["snare"]["zones"]["head"]["flash"] == {"fixtures": ["bars"]}
    assert caplog.text.count("length_ms") == 2


def test_rig_saved_while_a_reload_reads_still_applies(app, monkeypatch):
    """A rig save landing while another reload is reading the show files must still reach the engine on its
    own reload (seen as a stale tail setting when the Drum page saved two settings in a row)."""
    import dmx_suite.app as app_mod

    real = app_mod.load_show
    rig_file = app.files.root / "rigs" / "full.yaml"

    def load_then_save(*a, **k):
        show = real(*a, **k)
        monkeypatch.setattr(app_mod, "load_show", real)
        data = yaml.safe_load(rig_file.read_text(encoding="utf-8"))
        data["drum"] = {**(data.get("drum") or {}), "tail": True}
        rig_file.write_text(yaml.safe_dump(data), encoding="utf-8")  # the other request's write
        return show

    monkeypatch.setattr(app_mod, "load_show", load_then_save)
    app.reload()  # read the files before the write
    app.reload()  # the other request's own reload
    assert app.engine.rig.drum.tail_s == 0.25
