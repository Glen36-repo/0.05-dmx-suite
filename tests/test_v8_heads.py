# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v8 Part B item 13: head limits are set on the Heads page (and by Claude); the Fixtures page's number
fields are gone. Same rig data (`head_limits`, % of the range); rule 8 enforces them at output."""

import pytest
import yaml
from test_v6_darkness import running  # noqa: F401 - pytest fixture

from dmx_suite.store import LockedError, StoreError


def rig_file(root):
    return yaml.safe_load((root / "rigs" / "full.yaml").read_text(encoding="utf-8"))


def test_store_sets_keeps_and_clears(running):
    app, url, root, claude = running
    s = app.store
    assert rig_file(root)["head_limits"]["mh_a"] == {"pan": [0, 100], "tilt": [0, 75]}  # shipped
    s.put_head_limits("full", "mh_a", pan=[10, 90])
    assert rig_file(root)["head_limits"]["mh_a"] == {"pan": [10.0, 90.0], "tilt": [0, 75]}  # tilt kept
    s.put_head_limits("full", "mh_a", tilt=[5, 60])  # pan kept
    assert rig_file(root)["head_limits"]["mh_a"] == {"pan": [10.0, 90.0], "tilt": [5.0, 60.0]}
    app.reload()
    assert app.engine.rig.limit("mh_a").pan == pytest.approx((0.1, 0.9))
    s.put_head_limits("full", "mh_a", pan=[0, 100], tilt=[0, 100])  # full range: the entry goes
    assert "mh_a" not in rig_file(root)["head_limits"]
    for bad in ([50, 40], [0, 101], [1], "x"):
        with pytest.raises(StoreError):
            s.put_head_limits("full", "mh_a", pan=bad)


def test_api_mcp_and_gig_lock(running):
    from test_web import call

    from dmx_suite.claude_tools import DmxTools

    app, url, root, claude = running
    st, r = call(f"{url}/api/store/head_limits", "POST", {"fixture": "mh_b", "pan": [20, 80]})
    assert st == 200 and app.engine.rig.limit("mh_b").pan == pytest.approx((0.2, 0.8))
    t = DmxTools(shows=root, url=url, token=claude)
    assert "saved" in t.set_head_limits("mh_b", tilt=[10, 50])
    assert app.engine.rig.limit("mh_b").tilt == pytest.approx((0.1, 0.5))
    assert call(f"{url}/api/store/head_limits", "POST", {"fixture": "uking_l", "pan": [20, 80]})[0] == 400  # not a mover
    app.set_gig_lock(True)
    with pytest.raises(LockedError):
        app.store.put_head_limits("full", "mh_b", pan=[0, 50])


def test_all_heads_points(running):
    from dmx_suite.fixtures import ConfigError
    from dmx_suite.rig import parse_point

    app, url, root, claude = running
    patch = app.files.patch
    pt = parse_point("sky", {"heads": {"*": {"pan": 0.5, "tilt": 0.9}, "mh_b": {"pan": 0.4, "tilt": 0.8}}}, patch)
    assert pt.heads["*"] == (0.5, 0.9)
    with pytest.raises(ConfigError, match="needs pan and tilt"):
        parse_point("sky", {"heads": {"*": {"pan": 0.5}}}, patch)
    app.store.put_point("full", "sky", {"heads": {"*": {"pan": 0.5, "tilt": 0.9}}})
    app.reload()
    probs = app.engine.rig.point_problems()
    assert any("point sky: mh_a is outside its head limits" in p for p in probs)  # mh_a tilt limit 75 %
    assert not any("point sky: mh_b" in p for p in probs)
    from test_web import call

    pts = {p["name"]: p for p in call(f"{url}/api/points")[1]["points"]}
    assert pts["sky"]["missing"] == [] and pts["sky"]["heads"]["*"] == {"pan": 0.5, "tilt": 0.9}
