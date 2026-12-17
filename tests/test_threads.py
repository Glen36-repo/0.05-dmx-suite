"""Several threads at once (engine, MIDI, OSC, web, node reader) must never trip over each other."""

import random
import threading
from pathlib import Path

from dmx_suite.app import App
from dmx_suite.fixtures import ConfigError
from dmx_suite.midi.monitor import MidiMonitor, MonitorEntry
from dmx_suite.node.health import HealthTracker
from dmx_suite.node.protocol import Heartbeat, NodeType
from dmx_suite.output import LogDriver
from dmx_suite.showfiles import load_show

SHOWS = Path(__file__).resolve().parents[1] / "shows"


def hammer(n_threads, fn, rounds=200):
    errors = []

    def run(seed):
        rng = random.Random(seed)
        try:
            for _ in range(rounds):
                fn(rng)
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    ts = [threading.Thread(target=run, args=(i,)) for i in range(n_threads)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(20)
    return errors


def test_show_control_from_many_threads():
    app = App(load_show(SHOWS, "full"), [LogDriver()])
    app.engine.start()
    ctl = app.ctl
    shows = list(app.files.shows)
    scenes = list(app.files.scenes)

    def poke(rng):
        r = rng.random()
        if r < 0.3:
            ctl.select_show(rng.choice(shows))
        elif r < 0.5:
            ctl.select_scene(rng.choice(scenes))
        elif r < 0.6:
            try:
                ctl.next_step()
            except ConfigError:
                pass  # a scene is playing, not a show: refused, as it should be
        elif r < 0.7:
            ctl.tap()
        else:
            ctl.describe()
            app.snapshot()

    try:
        assert hammer(8, poke) == []
        assert ctl.describe()  # still consistent afterwards
    finally:
        app.engine.stop()


def test_nodes_appear_while_the_ui_reads_them():
    h = HealthTracker()

    def beat(rng):
        mac = bytes([0xF4, 0x12, 0, 0, rng.randrange(256), rng.randrange(256)])
        h.update(Heartbeat(mac=mac, node_type=NodeType.DMX_RX, fw=(0, 1, 0), uptime_s=1, rssi=-50, loss_pct=0,
                           last_data_age_ms=10, universe=0, name=""))

    def read(rng):
        for r in h.records():
            _ = r.state
        h.alerts()
        h.tick()

    errors = []
    t1 = threading.Thread(target=lambda: errors.extend(hammer(4, beat, 500)))
    t2 = threading.Thread(target=lambda: errors.extend(hammer(4, read, 500)))
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert errors == [] and len(h.records()) > 100


def test_monitor_reads_while_messages_arrive():
    m = MidiMonitor(size=300)

    def add(rng):
        m.add(MonitorEntry(0.0, "p", 10, "note", rng.randrange(128), 100, "x"))

    def read(rng):
        rows = m.since(rng.randrange(1000))
        assert all(a.seq < b.seq for a, b in zip(rows, rows[1:]))

    assert hammer(6, lambda rng: add(rng) if rng.random() < 0.6 else read(rng), 500) == []


# --- hardening pass: shared App / Autopilot / 3D feed state under many threads ---

def _app():
    return App(load_show(SHOWS, "full"), [LogDriver()])


class _Latch:
    mode, label = "latch", "Loop"


def test_midi_latch_toggles_are_atomic():
    """busk() reads and toggles the latch under one lock: an even number of presses always ends off."""
    app = _app()
    w, key = _Latch(), "band/loop"

    def press(rng):
        with app._busk_lock:  # what busk() does for a midi widget
            app._busk_midi_only(w, key, True, key in app._midi_latched)
        app._busk_state()

    assert hammer(8, press, rounds=250) == []  # 2000 presses
    assert key not in app._midi_latched


def test_release_all_while_latching():
    app = _app()
    app.files.panels.clear()  # release_all sends nothing: only the latch set is under test
    w = _Latch()

    def poke(rng):
        r = rng.random()
        if r < 0.5:
            app._busk_midi_only(w, f"p/{rng.randrange(20)}", True, False)
        elif r < 0.7:
            app.release_all()
        else:
            app._busk_state()

    assert hammer(6, poke) == []


class _FakeNode:
    name = "node:fake"

    def __init__(self):
        self.closed = False

    def send(self, universe, frame):
        pass

    def close(self):
        self.closed = True


def test_node_probe_claims_a_board_once(monkeypatch):
    from dmx_suite.node import finder

    app = _app()
    made = []

    def open_node(port):
        d = _FakeNode()
        made.append(d)
        return d

    monkeypatch.setattr(app, "open_node", open_node)
    monkeypatch.setattr(app, "_hook_node", lambda *a: None)
    monkeypatch.setattr(app, "setup_node", lambda *a: None)
    monkeypatch.setattr(finder, "probe", lambda drv, timeout=0: "AA:BB:CC:DD:EE:01")
    barrier = threading.Barrier(8)

    def probe():
        barrier.wait()
        app._probe_node("COM7", "usb-1")

    ts = [threading.Thread(target=probe) for _ in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(10)
    assert list(app.found_nodes) == ["AA:BB:CC:DD:EE:01"]
    assert sum(not d.closed for d in made) == 1
    assert sum(d in app.engine.drivers for d in made) == 1


def test_nodes_found_and_dropped_while_read(monkeypatch):
    app = _app()
    monkeypatch.setattr(app, "_hook_node", lambda *a: None)

    def poke(rng):
        mac = f"AA:BB:CC:DD:EE:{rng.randrange(8):02X}"
        r = rng.random()
        if r < 0.3:
            with app._node_lock:
                app.found_nodes.setdefault(mac, _FakeNode())
                app.found_ports.setdefault(mac, f"COM{mac[-1]}")
        elif r < 0.5:
            app._drop_found(mac)
        elif r < 0.6:
            app._usb_changed({"id": "x", "port": f"COM{mac[-1]}", "kind": "serial"}, "removed")
        elif r < 0.8:
            app.devices_view()
        else:
            app.snapshot()

    assert hammer(6, poke, rounds=100) == []


def test_flush_remembered_rollback_keeps_boards(monkeypatch):
    """A failed write puts the boards back (under the node lock) for the next try."""
    app = _app()
    app._remember["AA:BB:CC:DD:EE:09"] = {"mac": "AA:BB:CC:DD:EE:09", "name": "rx", "type": "receiver"}

    def boom(*a, **k):
        raise OSError("read-only")

    monkeypatch.setattr(app.store, "read", boom)
    assert app.flush_remembered() == 0
    assert "AA:BB:CC:DD:EE:09" in app._remember


def test_frames3d_attach_detach_while_the_engine_runs():
    app = _app()
    hub = app.frames3d
    app.engine.start()
    try:
        def poke(rng):
            hub.attach()
            hub.wait(-1, 0.001)
            hub.detach()

        assert hammer(8, poke, rounds=150) == []
    finally:
        app.engine.stop()
    assert hub.clients == 0
    assert hub.on_frame not in app.engine.on_frame
    hub.attach()
    assert hub.on_frame in app.engine.on_frame
    hub.detach()


def test_engine_frame_listeners_from_any_thread():
    app = _app()
    e = app.engine
    e.start()
    try:
        def poke(rng):
            def fn(frames):
                pass

            e.add_frame_listener(fn)
            e.add_frame_listener(fn)  # once only
            assert e.on_frame.count(fn) == 1
            e.remove_frame_listener(fn)
            e.remove_frame_listener(fn)  # gone: no error

        assert hammer(6, poke) == []
    finally:
        e.stop()
    assert e.on_frame == [app.frames3d.on_frame] or e.on_frame == []


def test_haze_status_is_read_under_the_engine_lock():
    app = _app()
    got = []
    t = threading.Thread(target=lambda: got.append(app.engine.haze_status()))
    with app.engine.lock:
        t.start()
        t.join(0.2)
        assert t.is_alive()  # waits for the engine lock
    t.join(5)
    assert got and got[0].mode is not None


def test_alerts_append_while_snapshot_reads():
    from dmx_suite.node.health import HealthEvent, State

    app = _app()
    app.log_dir = None

    def poke(rng):
        if rng.random() < 0.6:
            app._health_event(HealthEvent(time=0.0, mac="AA", name="rx", old=State.ONLINE, new=State.OFFLINE))
        else:
            assert len(app._recent_alerts()) <= 5

    assert hammer(6, poke) == []
    assert len(app.alerts) <= 50


def test_gear_learned_once(monkeypatch):
    app = _app()
    done = []
    monkeypatch.setattr(app.store, "put_midi_output", lambda *a, **k: done.append(a))
    monkeypatch.setattr(app, "reload", lambda: [])

    class GL:
        gear, message, parts = "fx", "m1", [{"type": "pc"}]

    gl = GL()
    app._gear_learn = gl
    barrier = threading.Barrier(8)

    def go():
        barrier.wait()
        app._gear_learned(gl)

    ts = [threading.Thread(target=go) for _ in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(10)
    assert len(done) == 1
    assert app._gear_learn is None


def test_save_timers_one_pending(monkeypatch):
    app = _app()
    saved = []
    monkeypatch.setattr(app, "save_autopilot", lambda *a, **k: saved.append(a))

    assert hammer(6, lambda rng: app._trim_save_soon(), rounds=50) == []
    t = app._trim_pending
    assert t is not None and t.is_alive()
    t.join(3)
    assert app._trim_pending is None
    assert len(saved) >= 1


def test_old_timer_does_not_clear_a_newer_one():
    app = _app()
    app._trim_save_soon()
    first = app._trim_pending
    first.cancel()
    app._trim_save_soon()
    second = app._trim_pending
    # the first timer's callback firing late leaves the newer one pending
    app.save_autopilot = lambda *a, **k: None
    app._trim_save(first)
    assert app._trim_pending is second
    second.cancel()


def test_ride_play_while_the_autopilot_reports():
    app = _app()
    ap = app.autopilot
    app.engine.start()
    try:
        ap.set_on(True, app.engine.clock())
        pick = ap.current_pick()

        def poke(rng):
            if rng.random() < 0.3 and pick is not None:
                ap.note_manual_pick(pick, app.engine.clock())
            else:
                ap.status(app.engine.clock())

        assert hammer(6, poke, rounds=150) == []
    finally:
        ap.set_on(False, app.engine.clock())
        app.engine.stop()


def test_note_manual_pick_only_when_on():
    app = _app()
    ap = app.autopilot
    ap.set_on(False, app.engine.clock())
    n = len(ap.st.history)
    assert ap.note_manual_pick(object(), 0.0) is False
    assert len(ap.st.history) == n
