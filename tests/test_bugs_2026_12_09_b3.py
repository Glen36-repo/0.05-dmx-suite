# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""Bug run 09/12/2026 B3: the Move FX master size did nothing to most Move FX, because the v22 format-20 upgrade
pinned every older shape FX `size: as_before`. Format 21 drops the pins (every FX follows Master); own metres are
kept and still ignore Master; the start-up upgrade backs up and reports what moved; .dms round trip; `following`
in the status; set_fx_size {fx: all}."""

import copy
import shutil

import pytest
import yaml
from test_stage_fx import floor_hit, play
from test_web import SHOWS, call, running  # noqa: F401 - pytest fixture

from dmx_suite import movemaster as mm
from dmx_suite import versions
from dmx_suite.autopilot import parse_config
from dmx_suite.fxbanks import RideSettings, _apply_ride
from dmx_suite.fxoverrides import rig_items
from dmx_suite.headtrim import TRIM
from dmx_suite.movemaster import MASTER
from dmx_suite.package import pack, unpack
from dmx_suite.store import ShowStore
from dmx_suite.versions import FORMAT, upgrade

from conftest import unpinned

# the 17 Move FX the live rig had pinned (list_fx, 09/12/2026)
PINNED = ["pan_sweep", "tilt_sweep", "circle", "figure8", "fan", "swim", "float", "crossfire", "audience", "ballyhoo",
          "mirror", "pendulum", "spiral", "shape", "lissajous", "tilt_nod", "contrast"]


@pytest.fixture(autouse=True)
def _clean():
    MASTER.reset()
    TRIM.reset()
    yield
    MASTER.reset()
    TRIM.reset()


def _format_20_autopilot():
    fx = {i: {"size": "as_before"} for i in PINNED}
    fx["swim"]["priority"] = 4
    fx["ballyhoo"] = {"size": 4.0}  # its own metres: kept
    return {"move_master": {"size_m": 3.0}, "fx": fx,
            "variants": {"fan_v1": {"of": "fan", "params": {"period_s": 12}, "size": "as_before"}}}


def test_format_21_drops_as_before_keeps_own_metres_and_reports():
    assert FORMAT >= 21
    old = {"version": 20, "name": "r", "profile": "0.05_band", "autopilot": _format_20_autopilot()}
    versions.NOTES.clear()
    ap = upgrade(copy.deepcopy(old), "rig")["autopilot"]
    assert "as_before" not in yaml.safe_dump(ap)
    assert ap["fx"] == {"swim": {"priority": 4}, "ballyhoo": {"size": 4.0}}  # emptied entries go
    assert ap["variants"]["fan_v1"] == {"of": "fan", "params": {"period_s": 12}}
    assert ap["move_master"] == {"size_m": 3.0}
    moved = [i for i in PINNED if i != "ballyhoo"] + ["fan_v1"]
    assert versions.NOTES == ["Move FX now on Master: " + ", ".join(moved)]
    items = rig_items(parse_config(ap))
    for i in PINNED:
        assert mm.kind(items[i]) == ("4.0" if i == "ballyhoo" else "master"), i
    assert mm.kind(items["fan_v1"]) == "master"
    # a rig from before v22 (format 19) now ends up on Master too
    assert "as_before" not in yaml.safe_dump(upgrade({"version": 19, "name": "r"}, "rig"))
    versions.NOTES.clear()
    assert unpinned(upgrade({"version": 20, "name": "r"}, "rig")) == {"name": "r"} and versions.NOTES == []  # nothing to move


def _old_show(tmp_path):
    root = tmp_path / "shows"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups", ".state.json"))
    rig = root / "rigs" / "full.yaml"
    data = yaml.safe_load(rig.read_text(encoding="utf-8"))
    data["version"] = 20
    data["autopilot"] = {**(data.get("autopilot") or {}), **_format_20_autopilot()}
    rig.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return root, rig


def test_startup_upgrade_backs_up_and_lists_the_fx_moved(tmp_path):
    root, rig = _old_show(tmp_path)
    original = rig.read_text(encoding="utf-8")
    store = ShowStore(root)
    bid, names = store.upgrade()
    assert "rigs/full.yaml" in names and bid
    new = yaml.safe_load(rig.read_text(encoding="utf-8"))
    assert new["version"] == FORMAT and "as_before" not in rig.read_text(encoding="utf-8")
    assert new["autopilot"]["fx"]["ballyhoo"] == {"size": 4.0}
    assert store.upgrade_notes == ["rigs/full.yaml: Move FX now on Master: "
                                   + ", ".join([i for i in PINNED if i != "ballyhoo"] + ["fan_v1"])]
    backups = list((root / ".backups").glob("*/rigs/full.yaml"))
    assert len(backups) == 1 and backups[0].read_text(encoding="utf-8") == original  # the original, untouched
    note = (backups[0].parents[1] / "NOTE.txt").read_text(encoding="utf-8")
    assert "Move FX now on Master: pan_sweep" in note
    assert ShowStore(root).upgrade() == (None, [])  # once only


def test_cli_start_up_line_lists_them(tmp_path):
    from test_package import _args

    from dmx_suite.cli import start_session

    root, _ = _old_show(tmp_path)
    f = tmp_path / "old.dms"
    pack(root, f)
    lines: list[str] = []
    session = start_session(_args(f), out=lines.append)
    session.stop()
    assert any("Move FX now on Master: pan_sweep" in x for x in lines), lines


def _layers(ap, item, ride=None):
    it = rig_items(parse_config(ap))[item]
    lay = _apply_ride(copy.deepcopy(it.layer), it, ride or RideSettings())
    lay.pop("trim", None)
    return {**lay, "spread": 0}


def _extent(frames, fid, axis):
    vals = [floor_hit(fid, f[fid])[axis] for f in frames]
    return max(vals) - min(vals)


@pytest.mark.parametrize("item,axis", [("circle", 0), ("pan_sweep", 0)])
def test_master_1_vs_6_m_resizes_the_upgraded_fx_and_not_own_metres(item, axis):
    ap = upgrade({"version": 20, "name": "r", "autopilot": _format_20_autopilot()}, "rig")["autopilot"]
    got = {}
    for s in (1.0, 6.0):
        MASTER.reset()
        MASTER.set(s)
        lay = _layers(ap, item)
        frames, _ = play(lay, seconds=lay["period_s"], fps=40)  # calibrated: metres on the floor
        got[s] = _extent(frames, "mh_a", axis)
        head, _ = play(lay, calibrated=False, seconds=lay["period_s"], fps=40)  # head space: pan swing
        got[("head", s)] = max(f["mh_a"][0] for f in head) - min(f["mh_a"][0] for f in head)
    assert got[1.0] == pytest.approx(1.0, abs=0.03) and got[6.0] == pytest.approx(6.0, abs=0.08)
    assert got[("head", 6.0)] > 3 * got[("head", 1.0)]
    own = []
    for s in (1.0, 6.0):  # Ballyhoo has its own 4 m: Master doesn't move it
        MASTER.reset()
        MASTER.set(s)
        lay = _layers(ap, "ballyhoo")
        frames, _ = play(lay, seconds=lay["period_s"], fps=40)
        own.append(_extent(frames, "mh_a", 0))
    assert own[0] == pytest.approx(own[1], abs=0.01) == pytest.approx(4.0, abs=0.05)


def test_dms_round_trip_keeps_format_21_and_own_metres(tmp_path):
    root, _ = _old_show(tmp_path)
    ShowStore(root).upgrade()
    f = tmp_path / "gig.dms"
    pack(root, f)
    back = tmp_path / "back"
    m = unpack(f, back)
    assert m["format"] == FORMAT
    rig = yaml.safe_load((back / "rigs" / "full.yaml").read_text(encoding="utf-8"))
    assert rig["version"] == FORMAT and rig["autopilot"]["fx"]["ballyhoo"] == {"size": 4.0}
    assert "as_before" not in yaml.safe_dump(rig)


def test_following_status_and_put_all_on_master(running):
    app, url, root = running
    data = app.store.read("rig", app.names[0])
    data["autopilot"] = {**(data.get("autopilot") or {}), "fx": {"swim": {"size": "as_before"}, "circle": {"size": 4.0}}}
    app.store.put("rig", app.names[0], data, "old")
    app.reload()
    code, r = call(url + "/api/autopilot")
    f = r["move_master"]["following"]
    assert code == 200 and f["own"] == {"circle": 4.0} and f["as_before"] == ["swim"] and f["master"] == f["of"] - 2
    assert f["of"] >= 21  # every shape Move FX of the bank
    code, r = call(url + "/api/autopilot/fx", "POST", {"action": "size", "items": ["all"], "size": "master"})
    assert code == 200 and r["fx"] == ["circle", "swim"] and r["backup"]
    f = app.master_status()["following"]
    assert f["master"] == f["of"] and not f["own"] and not f["as_before"]
    r = app.set_fx_size("all", "master")  # nothing left to move: no write
    assert r["fx"] == [] and r["backup"] is None
