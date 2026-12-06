# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""#73: MIDI › Heard › Add is one checked, backed-up change (inputs.yaml + midi_seen.yaml together), checked against
the files it touches only (no copy of the whole show folder, no check_all), followed by an inputs-only reload (no rig
swap, no output rebuild, no load_show); the .dms is packed in the background once the edits stop; every save is timed
by stage (slow ones in Monitor › Fault find)."""

import time

import mido
import pytest
from test_web import CLAUDE, running  # noqa: F401 - pytest fixture

from dmx_suite import showfiles, store
from dmx_suite.showfiles import check_light


def _note(app, n, ch=10, port="TD-25"):
    app.router.handle_mido(mido.Message("note_on", channel=ch - 1, note=n, velocity=110), port)
    app.router.handle_mido(mido.Message("note_off", channel=ch - 1, note=n, velocity=0), port)


def _row(app, n, ch=10):
    return next(k for k, r in app.seen.rows.items() if r["type"] == "note" and r["number"] == n and r["channel"] == ch)


def _count(monkeypatch, obj, name):
    calls = []
    real = getattr(obj, name)

    def wrapped(*a, **k):
        calls.append(a)
        return real(*a, **k)

    monkeypatch.setattr(obj, name, wrapped)
    return calls


def _no_full(monkeypatch, app):
    """Fail on anything a full reload / full check would do."""
    def boom(*a, **k):
        raise AssertionError("not for an inputs-only change")

    monkeypatch.setattr(app.engine, "swap_rig", boom)
    monkeypatch.setattr(app, "rebuild_outputs", boom)
    monkeypatch.setattr("dmx_suite.app.load_show", boom)
    monkeypatch.setattr(store, "check_all", boom)
    monkeypatch.setattr(store.shutil, "copytree", boom)


@pytest.mark.parametrize("n", [1, 5])
def test_add_is_one_change(running, monkeypatch, n):
    app, url, root = running
    notes = list(range(70, 70 + n))
    for x in notes:
        _note(app, x)
    applies = _count(monkeypatch, app.store, "apply")
    packs = []
    app.store.after_commit = lambda: packs.append(1)
    backups = set((root / ".backups").glob("*")) if (root / ".backups").exists() else set()
    _no_full(monkeypatch, app)
    rev = app.files_rev
    out = app.seen_add_many([{"id": _row(app, x)} for x in notes], "TD-25 kit")
    assert len(out) == n
    assert len(applies) == 1 and len(packs) == 1
    new = set((root / ".backups").glob("*")) - backups
    assert len(new) == 1
    files = {p.relative_to(next(iter(new))).as_posix() for p in next(iter(new)).rglob("*.yaml")}
    assert files <= {"inputs.yaml", "midi_seen.yaml"} and "inputs.yaml" in files
    # the new inputs are live and tagged in the Seen list, without a full reload
    assert all(o["input"] in app.router.inputs.inputs for o in out)
    assert all(app.seen.doc["tags"][o["id"]]["input"] == o["input"] for o in out)
    assert app.files.inputs is app.router.inputs and app.files_rev == rev + 1


def test_tag_with_action_is_one_change(running, monkeypatch):
    app, url, root = running
    _note(app, 80)
    applies = _count(monkeypatch, app.store, "apply")
    _no_full(monkeypatch, app)
    out = app.seen_tag(_row(app, 80), name="Cowbell", action="blackout_toggle")
    assert len(applies) == 1 and out["input"] == "cowbell"
    assert any(m.input == "cowbell" and m.action == "blackout_toggle" for m in app.router.map.mappings)
    assert app.seen.doc["tags"][out["id"]]["name"] == "Cowbell"


def test_set_input_does_reloads_inputs_only(running, monkeypatch):
    app, url, root = running
    _note(app, 81)
    out = app.seen_add_many([{"id": _row(app, 81)}], "TD-25 kit")[0]
    _no_full(monkeypatch, app)
    app.set_input_does(out["input"], [{"id": "blackout_toggle"}])
    assert any(m.input == out["input"] for m in app.router.map.mappings)


def test_add_meets_the_target(running):
    """The shipped show (all fixtures, scenes, kits): Add completes well inside the 300 ms target."""
    app, url, root = running
    for x in (90, 91):
        _note(app, x)
    app.seen_add_many([{"id": _row(app, 90)}], "TD-25 kit")  # warm up (imports)
    t0 = time.perf_counter()
    app.seen_add_many([{"id": _row(app, 91)}], "TD-25 kit")
    assert (time.perf_counter() - t0) * 1000 < 300
    last = app.store.timings[-1]
    assert set(last["stages"]) >= {"check", "backup", "write"} and "copy" not in last["stages"]


# ------------------------------------------------------------------ the light check


def test_light_check_refuses_what_check_all_would(running):
    app, url, root = running
    inputs = (root / "inputs.yaml").read_text(encoding="utf-8")
    assert check_light(root, {"inputs.yaml": inputs}) == []
    assert check_light(root, {"midi_seen.yaml": "version: 20\ngroups: {x: {name: X, rules: 7}}\n"})
    bad_map = "version: 20\nname: x\nmappings:\n  - {input: no_such_input, action: blackout_toggle}\n"
    probs = check_light(root, {"midi/default.yaml": bad_map})
    assert probs and "no such input" in probs[0]
    with pytest.raises(store.StoreError, match="no such input"):
        app.store.apply({root / "midi" / "default.yaml": bad_map}, "bad")
    # anything else, or what it can't vouch for, goes to the full check
    assert check_light(root, {"fixtures.yaml": "x"}) is None
    assert check_light(root, {"inputs.yaml": None}) is None
    assert check_light(root, {"inputs.yaml": "version: 20\ndevices: {}\n"}) is None  # inputs removed
    flash = "version: 20\nname: x\nmappings:\n  - {input: snare, action: flash, fixtures: [nope]}\n"
    assert check_light(root, {"midi/default.yaml": flash}) is None  # a new entry naming fixtures


def test_light_check_matches_check_all_on_good_files(running):
    app, url, root = running
    assert [p for p in showfiles.check_all(root) if not p.startswith("warning")] == []
    changes = {p: (root / p).read_text(encoding="utf-8") for p in ("inputs.yaml", "midi/default.yaml")}
    assert check_light(root, changes) == []


# ------------------------------------------------------------------ the .dms pack, debounced


class _Project:
    read_only = False
    dirty = False
    name = "x.dms"

    def __init__(self):
        self.saves = 0

    def save(self):
        self.saves += 1


def test_dms_pack_waits_for_the_edits_to_stop(running, monkeypatch):
    app, url, root = running
    p = _Project()
    app.attach_project(p)
    monkeypatch.setattr(app, "PACK_DELAY", 0.3)
    for x in (100, 101, 102):
        _note(app, x)
        app.seen_add_many([{"id": _row(app, x)}], "TD-25 kit")
    assert p.saves == 0 and not app.unsaved()  # waiting, on another thread
    end = time.time() + 3
    while p.saves == 0 and time.time() < end:
        time.sleep(0.02)
    time.sleep(0.4)
    assert p.saves == 1  # one pack for the three edits
    _note(app, 103)
    app.seen_add_many([{"id": _row(app, 103)}], "TD-25 kit")
    app.flush_pack()  # Save, switching show file, quit
    assert p.saves == 2
    app.flush_pack()
    assert p.saves == 2  # nothing waiting


def test_slow_saves_in_fault_find(running, monkeypatch):
    app, url, root = running
    app.store.timings.append({"at": time.time(), "note": "slow one", "ms": 4200.0, "stages": {"copy": 3000.0}})
    app.store.timings.append({"at": time.time(), "note": "quick one", "ms": 12.0, "stages": {}})
    v = app.fault_find("status")
    assert [x["note"] for x in v["slow_saves"]] == ["slow one"]
