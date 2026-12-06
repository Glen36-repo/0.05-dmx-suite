# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v16 (MIDI page as device tiles), server side: format 16 and the device `layout`; counts per input (presses, tonight /
all time, kept across restarts, outside undo); Clear and the 500-row cap never drop a named input's counts (review 4);
device and name suggestions; Add ticked in one change; Listen for new, only for the device's own channel / port
(review 2); Test; the rate-capped feed poke that never blocks the MIDI thread, with drum flash timing unchanged
(review 3); Claude's list_inputs fields."""

import threading
import time

import mido
import pytest
import yaml
from test_web import CLAUDE, running  # noqa: F401 - pytest fixture

from dmx_suite.fixtures import ConfigError
from dmx_suite.midi import seen as sl
from dmx_suite.midi.named import parse_inputs
from dmx_suite.versions import FORMAT, upgrade
from dmx_suite.web.feed import POKE_S, LiveFeed


def _note(app, n, ch=10, vel=110, port="TD-25"):
    app.router.handle_mido(mido.Message("note_on", channel=ch - 1, note=n, velocity=vel), port)
    app.router.handle_mido(mido.Message("note_off", channel=ch - 1, note=n, velocity=0), port)


def _pc(app, n, ch=1, port="FCB1010"):
    app.router.handle_mido(mido.Message("program_change", channel=ch - 1, program=n), port)


def _row(app, typ, n, ch):
    return next(k for k, r in app.seen.rows.items() if r["type"] == typ and r["number"] == n and r["channel"] == ch)


# ------------------------------------------------------------------ format 16 and layout

def test_format_16_and_layout():
    assert FORMAT >= 16  # v18: 17
    assert upgrade({"version": 15, "devices": {}}, "inputs", "inputs.yaml") == {"devices": {}}  # no step
    ins = parse_inputs({"devices": {"fcb": {"name": "FCB", "layout": "pedal_board", "inputs": {}}}})
    assert ins.devices["fcb"].layout == "pedal_board"
    assert parse_inputs({"devices": {"x": {"name": "X", "inputs": {}}}}).devices["x"].layout == "grid"
    with pytest.raises(ConfigError, match="layout is"):
        parse_inputs({"devices": {"x": {"name": "X", "layout": "spiral", "inputs": {}}}})


def test_shipped_profiles_and_show_have_layouts(running):
    app, url, root = running
    devs = app.router.inputs.devices
    assert devs["fcb1010"].layout == "pedal_board" and devs["td25"].layout == "drum_kit"


# ------------------------------------------------------------------ counts

def test_counts_presses_tonight_and_all_time(running):
    app, url, root = running
    _note(app, 38)  # snare: note on + off = one press
    _note(app, 38)
    _note(app, 42)  # hi-hat (notes 42 and 46 are one input)
    _note(app, 46)
    _note(app, 61)  # unknown: counted in the Seen list too
    c = app.input_counts()
    assert c["snare"]["count_tonight"] == 2 and c["snare"]["count_total"] == 2
    assert c["hihat"]["count_tonight"] == 2  # both notes summed
    assert app.seen.rows[_row(app, "note", 61, 10)]["tonight"] == 1
    undo_before = len(app.store.undo_stack)
    app.reset_counts()
    c = app.input_counts()
    assert c["snare"]["count_tonight"] == 0 and c["snare"]["count_total"] == 2  # all-time kept
    assert len(app.store.undo_stack) == undo_before  # a hit / reset is never a show change
    app.set_gig_lock(True)
    app.reset_counts()  # allowed under gig lock


def test_all_time_survives_a_restart(tmp_path):
    s = sl.SeenList(tmp_path / "seen.json")
    s.hit("TD-25", "note_on", 10, 38, 100, now=1.0)
    s.hit("TD-25", "note_off", 10, 38, 0, now=1.1)
    s.save(force=True)
    again = sl.SeenList(tmp_path / "seen.json")
    r = again.rows["TD-25|note|10|38"]
    assert r["hits"] == 1 and r["tonight"] == 0 and r["first"] == 1.0  # tonight restarts with the app


def test_clear_and_cap_keep_named_rows(running):
    """Review 4: the Heard list's Clear only removes unnamed rows, and the 500-row cap never evicts a named input's."""
    app, url, root = running
    _note(app, 38)
    _note(app, 61)
    snare = _row(app, "note", 38, 10)
    app.seen.rows[snare]["mapped"] = False  # e.g. a row hit before the input was named
    app.seen_clear("unmapped")
    assert snare in app.seen.rows and _row(app, "note", 38, 10)  # kept, with its counts
    assert not any(r["number"] == 61 for r in app.seen.rows.values())  # the unnamed one went
    for n in range(sl.CAP + 20):  # flood with unnamed CCs past the cap
        app.seen.hit("X", "control_change", 5, n % 128, 1, now=1000.0 + n)
        app.seen.hit("Y", "control_change", 6, n % 128, 1, now=2000.0 + n) if n % 2 else None
    assert snare in app.seen.rows and app.seen.rows[snare]["hits"] >= 1
    assert len(app.seen.rows) <= sl.CAP + 1  # the cap still holds (the named row is the only one kept over it)


# ------------------------------------------------------------------ suggestions, Add ticked

def test_suggest_device_and_name(running):
    app, url, root = running
    _note(app, 61)
    _pc(app, 14)
    s = app.seen_suggest(_row(app, "note", 61, 10))
    assert s["device"] == "td25"  # the channel a known device uses
    app.router.inputs.devices["td25"]  # noqa: B018 - exists
    # note 43 is the floor tom in the GM drum map (the shipped show names it, so suggest on a fresh row id)
    app.seen.rows["X|note|10|43"] = {"port": "X", "type": "note", "channel": 10, "number": 43, "address": "",
                                     "first": 1.0, "last": 1.0, "count": 1, "value": 100}
    assert app.seen_suggest("X|note|10|43")["name"] == "Floor tom"
    p = app.seen_suggest(_row(app, "program_change", 14, 1))
    assert p["device"] == "fcb1010" and p["name"] == "Bank 2 · 5"  # PC 14 on a pedal board


def test_add_ticked_in_one_change(running):
    app, url, root = running
    for n in (61, 62, 63):
        _note(app, n)
    rows = [{"id": _row(app, "note", n, 10)} for n in (61, 62, 63)]
    before = len(app.store.undo_stack)
    out = app.seen_add_many(rows, "TD-25 kit")
    assert len(out) == 3 and all(o["device"] == "td25" for o in out)
    assert len(app.store.undo_stack) - before == 1  # v24 (#73): inputs.yaml and the Seen tags in one change
    assert all(o["input"] in app.router.inputs.inputs for o in out)
    app.set_gig_lock(True)
    _note(app, 64)
    with pytest.raises(Exception, match="gig lock"):
        app.seen_add_many([{"id": _row(app, "note", 64, 10)}], "td25")


# ------------------------------------------------------------------ Listen for new

def _wait(fn, s=3.0):
    end = time.time() + s
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.02)
    return False


def test_listen_adds_matching_and_leaves_the_rest(running):
    app, url, root = running
    app.listen("td25")
    for n in (61, 62, 63):
        _note(app, n)
    assert _wait(lambda: len(app.listening()["added"]) == 3)
    from dmx_suite.midi.named import GM_DRUMS

    got = {app.router.inputs.inputs[i].numbers[0]: app.router.inputs.inputs[i].name for i in app.listening()["added"]}
    assert got == {n: GM_DRUMS[n][1] if n in GM_DRUMS else f"Note {n} ch 10" for n in (61, 62, 63)}  # suggested names
    assert all(app.router.inputs.inputs[i].device == "td25" for i in app.listening()["added"])
    _note(app, 38)  # a known pad only lights
    time.sleep(0.2)
    assert len(app.listening()["added"]) == 3
    app.listen(None)
    assert app.listening() is None


def test_listen_ignores_another_devices_channel(running):
    """Review 2: a ch 10 note while the FCB1010 (ch 1) listens doesn't become an FCB tile; it's in the Heard list."""
    app, url, root = running
    app.listen("fcb1010")
    _note(app, 61, ch=10)
    time.sleep(0.3)
    assert app.listening()["added"] == []
    assert not any(i.device == "fcb1010" and i.numbers == [61] for i in app.router.inputs.inputs.values())
    row = next(x for x in app.seen_view()["rows"] if x["number"] == 61)
    assert row["named"] is None  # still heard, not named yet
    _pc(app, 40)  # its own channel: added
    assert _wait(lambda: len(app.listening()["added"]) == 1)


def test_listen_timeout_and_gig_lock(running, monkeypatch):
    app, url, root = running
    import dmx_suite.app as appmod

    monkeypatch.setattr(appmod, "LISTEN_S", 0.2)
    app.listen("td25")
    time.sleep(0.3)
    assert app.listening() is None  # 60 s (here 0.2 s) with nothing new
    app.set_gig_lock(True)
    with pytest.raises(Exception, match="gig lock"):
        app.listen("td25")


# ------------------------------------------------------------------ Test

def test_test_input_fires_once(running):
    app, url, root = running
    app.engine.set_drum(True)
    app.engine.flashes.clear()
    app.set_input_does("tom_1", [{"id": "flash", "params": {"fixtures": ["bar_1"]}}])
    app.test_input("tom_1")
    assert "bar_1" in app.engine.flashes
    with pytest.raises(ValueError, match="Test is for pads and pedals"):
        app.test_input("expression")  # a CC fader: no Test


# ------------------------------------------------------------------ the feed poke (review 3)

def test_poke_is_capped_coalesced_and_never_blocks():
    feed = LiveFeed(lambda: {"x": 1}, tick_s=10)
    feed.start()
    try:
        with feed.cond:  # hold the feed's lock: a MIDI-thread poke must not wait on it
            t0 = time.perf_counter()
            for _ in range(1000):
                feed.request_poke()
            assert time.perf_counter() - t0 < 0.05
        start = feed.pokes
        t_end = time.time() + 1.0
        while time.time() < t_end:  # a CC stream: ~1000 messages a second
            feed.request_poke()
            time.sleep(0.001)
        made = feed.pokes - start
        assert 5 <= made <= int(1.0 / POKE_S) + 3, made  # about 30 a second at most
    finally:
        feed.stop()


def test_drum_flash_frame_timing_unchanged_with_the_poker(running):
    app, url, root = running  # the web server (and its poker) is running
    out = app.engine.drivers[0]
    app.engine.set_drum(True)
    before = out.frames
    _note(app, 38)  # the snare flashes the bars
    assert out.frames > before  # the frame went out inside handle, not on the next tick (rule 2)


def test_feed_wakes_soon_after_a_midi_line(running):
    app, url, root = running
    import urllib.request

    from test_web import TOKEN

    got: list[float] = []
    req = urllib.request.Request(url + f"/api/events?t={TOKEN}", headers={"X-DMX-Token": TOKEN})

    def read():
        with urllib.request.urlopen(req, timeout=5) as r:
            for line in r:
                if b'"midi"' in line and got == []:
                    got.append(time.perf_counter())
                    return

    th = threading.Thread(target=read, daemon=True)
    th.start()
    time.sleep(0.5)  # connected, first state sent
    t0 = time.perf_counter()
    _note(app, 38)
    th.join(3)
    assert got and got[0] - t0 < 0.1, got


# ------------------------------------------------------------------ Claude

def test_list_inputs_counts(running):
    from dmx_suite.claude_tools import DmxTools

    app, url, root = running
    _note(app, 38)
    out = yaml.safe_load(DmxTools(shows=root, url=url, token=CLAUDE).list_inputs())
    snare = next(i for i in out["inputs"] if i["id"] == "snare")
    assert snare["count_tonight"] == 1 and snare["count_total"] == 1 and snare["last_heard_s"] is not None
    assert out["devices"]["fcb1010"]["layout"] == "pedal_board"


# ------------------------------------------------------------------ fixes after v17 (Glen 02/12/2026)

def test_device_update_keeps_inputs(running):
    """Layout / Rename device change only the device's own settings; its inputs stay."""
    app, url, root = running
    before = set(yaml.safe_load((root / "inputs.yaml").read_text())["devices"]["fcb1010"]["inputs"])
    app.store.update_device("fcb1010", {"layout": "grid", "name": "Pedals"})
    d = yaml.safe_load((root / "inputs.yaml").read_text())["devices"]["fcb1010"]
    assert d["layout"] == "grid" and d["name"] == "Pedals" and set(d["inputs"]) == before
    from dmx_suite.store import StoreError

    with pytest.raises(StoreError, match="layout is"):
        app.store.update_device("fcb1010", {"layout": "spiral"})
    with pytest.raises(StoreError, match="can't be changed"):
        app.store.update_device("fcb1010", {"inputs": {}})


def test_heard_clear_takes_every_row_shown(running):
    """Clear on the Heard list removes every row it shows (a MIDI-map-claimed or group-tagged unnamed row too);
    named inputs keep theirs."""
    app, url, root = running
    _note(app, 38)  # named: kept
    for n in (61, 62, 63):
        _note(app, n)
    app.seen.rows[_row(app, "note", 62, 10)]["mapped"] = True  # claimed by a raw map entry, not a named input
    app.seen.doc["tags"][_row(app, "note", 63, 10)] = {"colour": "#ff0000"}  # a tag that isn't a name / ignore
    heard = lambda: [r for r in app.seen_view()["rows"] if not r["named"] and not r["muted"]  # noqa: E731
                     and not any(r["tag"].get(k) for k in ("name", "input", "ignore"))]
    assert len(heard()) >= 3
    app.seen_clear("heard")
    assert heard() == []
    assert _row(app, "note", 38, 10)
