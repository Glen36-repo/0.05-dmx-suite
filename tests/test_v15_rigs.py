# ruff: noqa: F811 - pytest fixtures imported from test_autopilot are used as arguments
"""v15 Part C item 9: rename a rig (one backed-up change; the running rig keeps running), delete only a rig that
isn't running, both refused under gig lock."""

import pytest
from test_autopilot import app  # noqa: F401 - pytest fixture

from dmx_suite.store import StoreError


def test_rename_and_delete(app):
    rigs = app.files.root / "rigs"
    app.rename_rig("small", "pub")
    assert (rigs / "pub.yaml").exists() and not (rigs / "small.yaml").exists()
    with pytest.raises(StoreError, match="already exists"):
        app.rename_rig("pub", "full")
    with pytest.raises(ValueError, match="running rig"):
        app.delete_rig("full")
    app.delete_rig("pub")
    assert not (rigs / "pub.yaml").exists()
    app.store.undo()  # backed up: undo brings it back
    assert (rigs / "pub.yaml").exists()


def test_rename_the_running_rig(app):
    app.rename_rig("full", "big_room")
    assert app.names[0] == "big_room" and app.engine.rig.fixtures  # still running, on the renamed file
    app.reload()
    assert app.names[0] == "big_room"


def test_gig_lock(app):
    from dmx_suite.app import LockedError

    app.set_gig_lock(True)
    with pytest.raises(LockedError):
        app.rename_rig("small", "pub")
    with pytest.raises(LockedError):
        app.delete_rig("small")
