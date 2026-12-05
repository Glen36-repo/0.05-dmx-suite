from dmx_suite.node import protocol as p
from dmx_suite.node.health import HealthTracker, State


def hb(name="Left bars", rssi=-50, loss=0, mac=b"\x01\x02\x03\x04\x05\x06"):
    return p.Heartbeat(mac, p.NodeType.DMX_RX, (0, 1, 0), 1, rssi, loss, 10, 0, name)


def make():
    t = [0.0]
    return t, HealthTracker(clock=lambda: t[0], wall_clock=lambda: t[0])


def test_expected_node_missing_shows_offline_straight_away():
    _, h = make()
    h.expect([("01:02:03:04:05:06", "Left bars")])
    h.tick()
    rec = h.nodes["01:02:03:04:05:06"]
    assert rec.state == State.OFFLINE
    assert rec.name == "Left bars"
    assert rec in h.alerts()


def test_states():
    t, h = make()
    assert h.update(hb()).state == State.ONLINE
    assert h.update(hb(rssi=-81)).state == State.WEAK
    assert h.update(hb(loss=11)).state == State.WEAK
    assert h.update(hb(name="")).state == State.ONLINE  # v19: unnamed is just online (no "new" state)
    assert h.update(hb(rssi=None, loss=None)).state == State.ONLINE  # wired: n/a
    t[0] = 3.4
    h.tick()
    assert h.nodes["01:02:03:04:05:06"].state == State.ONLINE
    t[0] = 3.6
    h.tick()
    assert h.nodes["01:02:03:04:05:06"].state == State.LATE  # v23: 3 missed beats
    t[0] = 5.4
    h.tick()
    assert h.nodes["01:02:03:04:05:06"].state == State.LATE
    t[0] = 5.6
    h.tick()
    assert h.nodes["01:02:03:04:05:06"].state == State.OFFLINE  # 5 missed
    assert h.update(hb()).state == State.ONLINE  # heard again: straight back


def test_late_is_amber_not_an_alert_and_beats_weak():
    t, h = make()
    rec = h.update(hb(rssi=-90))
    assert rec.state == State.WEAK and rec in h.alerts()
    t[0] = 4.0
    h.tick()
    assert rec.state == State.LATE and rec not in h.alerts()  # late wins over weak, and raises no alert
    t[0] = 6.0
    h.tick()
    assert rec.state == State.OFFLINE and rec in h.alerts()
    assert [(e.old, e.new) for e in h.log] == [(None, State.WEAK), (State.WEAK, State.LATE), (State.LATE, State.OFFLINE)]


def test_late_thresholds_are_settings():
    from dmx_suite.node.health import Thresholds

    t = [0.0]
    h = HealthTracker(Thresholds(late_after_s=1.0, offline_after_s=2.0), clock=lambda: t[0])
    rec = h.update(hb())
    for at, want in ((0.9, State.ONLINE), (1.5, State.LATE), (2.5, State.OFFLINE)):
        t[0] = at
        h.tick()
        assert rec.state == want, at


def test_log_and_listeners_only_on_change():
    t, h = make()
    seen = []
    h.listeners.append(seen.append)
    h.update(hb())
    h.update(hb())
    t[0] = 10
    h.tick()
    h.update(hb())
    assert [(e.old, e.new) for e in seen] == [
        (None, State.ONLINE),
        (State.ONLINE, State.OFFLINE),
        (State.OFFLINE, State.ONLINE),
    ]
