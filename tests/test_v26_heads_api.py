# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v26 B2 (#87): the Moving heads card's writes - mount through the one rig `mount:`, a facing change on a matched /
calibrated head clears its pose (made for the old facing; backed up), plain place edits, gig lock refuses."""

import copy

import yaml
from test_ui_v13_beams import CAL
from test_web import SHOWS, call, running  # noqa: F401 - pytest fixture


def _rig(root):
    return yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8"))


def _match(app, root):
    p = root / "rigs" / "full.yaml"
    d = _rig(root)
    d["calibration"] = copy.deepcopy(CAL)
    d["calibration"]["heads"]["mh_a"]["source"] = "match"
    p.write_text(yaml.safe_dump(d, sort_keys=False), encoding="utf-8")
    app.reload()


def test_mount_and_face_without_the_wizard(running):
    app, url, root = running
    st, r = call(url + "/api/view3d/place", "POST", {"positions": {"mh_b": {"mount": "hung", "pose": "hung"}}})
    assert st == 200 and _rig(root)["mount"]["mh_b"] == "hung" and app.engine.rig.head_mount("mh_b") == "hung"
    st, r = call(url + "/api/view3d/place", "POST", {"positions": {"mh_b": {"face": 315}}})
    assert st == 200 and _rig(root)["place3d"]["mh_b"]["face"] == 315 and r["cleared"] == []


def test_face_change_on_a_matched_head_clears_the_match(running):
    app, url, root = running
    _match(app, root)
    assert app.engine.rig.pose("mh_a") is not None
    st, r = call(url + "/api/view3d/place", "POST", {"positions": {"mh_a": {"face": 0}}})  # unchanged: kept
    assert st == 200 and r["cleared"] == [] and app.engine.rig.pose("mh_a") is not None
    st, r = call(url + "/api/view3d/place", "POST", {"positions": {"mh_a": {"face": 90}}})
    assert st == 200 and r["cleared"] == ["mh_a"]
    assert app.engine.rig.pose("mh_a") is None and "heads" not in (_rig(root).get("calibration") or {})
    p = _rig(root)["place3d"]["mh_a"]
    assert p["face"] == 90 and p["at"] == [-1.5, 3.0, 2.2]  # the place carries on from the old pose's position
    assert any("match cleared" in b["note"] for b in app.store.backups(5))


def test_gig_lock_refuses_card_edits(running):
    app, url, root = running
    app.set_gig_lock(True)
    for change in ({"mount": "hung"}, {"face": 45}, {"at": [1, 2, 1.8]}):
        st, _ = call(url + "/api/view3d/place", "POST", {"positions": {"mh_a": change}})
        assert st >= 400
    app.set_gig_lock(False)
    assert "mount" not in _rig(root) and "mh_a" not in (_rig(root).get("place3d") or {})
