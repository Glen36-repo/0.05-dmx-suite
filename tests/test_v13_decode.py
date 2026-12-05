"""v13 Part C: the 3D view's decode (js/view3d/decode.js, run in Node) against the engine's own per-fixture values
(app.fixture_view, what the 2D stage view shows): golden frames with every channel of every light set - kick B / G / R
order, LCB803 pixel channels, 16-bit pan / tilt, U'King colour only - and frames from real looks."""

import base64
import json
import queue
import random
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from dmx_suite.app import App
from dmx_suite.output import LogDriver
from dmx_suite.showfiles import load_show

ROOT = Path(__file__).resolve().parents[1]
SHOWS = ROOT / "shows"
JS = ROOT / "dmx_suite" / "web" / "static" / "js"
RUN = Path(__file__).resolve().parent / "js" / "run_module.mjs"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="no Node to run the browser modules")


CALL_TIMEOUT_S = 120  # generous: the first call includes Node's start-up, slow on a busy Windows runner


class NodeWorker:
    """One Node process (tests/js/run_module.mjs) for the whole module: one JSON line per call each way."""

    def __init__(self) -> None:
        assert NODE is not None
        self.proc = subprocess.Popen([NODE, str(RUN)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True, encoding="utf-8", bufsize=1)
        self.lines: queue.Queue[str] = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            self.lines.put(line)
        self.lines.put("")  # EOF: Node has gone

    def call(self, module: str, fn: str, *args):
        assert self.proc.stdin is not None
        self.proc.stdin.write(json.dumps({"module": str(JS / module), "fn": fn, "args": list(args)}) + "\n")
        self.proc.stdin.flush()
        line = self.lines.get(timeout=CALL_TIMEOUT_S)
        if not line:
            err = self.proc.stderr.read() if self.proc.stderr else ""
            raise AssertionError(f"Node exited ({self.proc.wait()}): {err}")
        reply = json.loads(line)
        assert reply["ok"], reply["error"]
        return reply.get("result")

    def close(self) -> None:
        if self.proc.stdin:
            self.proc.stdin.close()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()


@pytest.fixture(scope="module")
def node():
    w = NodeWorker()
    yield w
    w.close()


@pytest.fixture
def run_js(node):
    return node.call


@pytest.fixture
def app(tmp_path):
    root = tmp_path / "shows"
    shutil.copytree(SHOWS, root, ignore=shutil.ignore_patterns(".backups"))
    a = App(load_show(root), [LogDriver()])
    a.engine.tick()
    return a


def frames_b64(app):
    return {str(u): base64.b64encode(bytes(f)).decode() for u, f in app.engine.frames.items()}


def compare(app, got):
    for want in app.fixture_view():
        g = got[want["id"]]
        if "pixels" in want:
            assert [p["colour"] for p in g["pixels"]] == want["pixels"], want["id"]
            assert [round(p["light"], 4) for p in g["pixels"]] == pytest.approx(want["light_px"], abs=1e-4)
        elif "colour" in want:
            assert g["colour"] == want["colour"], want["id"]
            assert g["light"] == pytest.approx(want["light"], abs=1e-4)
        if "pan" in want:
            assert g["pan"] == pytest.approx(want["pan"], abs=1e-6) and g["tilt"] == pytest.approx(want["tilt"], abs=1e-6)


def test_golden_random_frames(app, run_js):
    rng = random.Random(13)
    static = app.view3d_static()
    for _ in range(6):
        app.engine.channel_test.clear()
        for f in app.engine.rig.fixtures:
            if f.kind.value == "haze":
                continue
            for c in f.type.channels:
                app.engine.channel_test[(f.universe, f.address + c.offset)] = rng.randrange(256)
        app.engine.tick()
        got = run_js("view3d/decode.js", "decodeAll", static, run_js("view3d/decode.js", "universes", frames_b64(app)))
        compare(app, got)


def test_kick_bgr_pixels_and_16_bit(app, run_js):
    static = app.view3d_static()
    types = static["types"]
    # the live rig's kick light is wired B / G / R: decoded by role, not position
    bgr = {**types["kick_rgb"], "pixels": 0, "has_dimmer": False, "light_curve": "linear",
           "channels": [{"o": 0, "role": "blue", "px": None, "inv": False}, {"o": 1, "role": "green", "px": None, "inv": False},
                        {"o": 2, "role": "red", "px": None, "inv": False}]}
    one = run_js("view3d/decode.js", "decodeLight", {"id": "k", "address": 1}, bgr, [255, 0, 0] + [0] * 509)
    assert one["colour"] == "#0000ff"
    bar = next(f for f in static["fixtures"] if f["id"] == "bar_1")
    app.engine.channel_test.clear()
    t = app.engine.rig.patch.types[bar["type"]]
    red1 = next(c for c in t.channels if c.role == "red" and c.pixel == 0)
    for c in t.channels:  # bar_1 dark but px1 red
        app.engine.channel_test[(bar["universe"], bar["address"] + c.offset)] = 0
    app.engine.channel_test[(bar["universe"], bar["address"] + red1.offset)] = 255  # bar_1 px1 full red
    mh = app.engine.rig.patch.fixtures["mh_a"]
    for c in mh.type.channels:
        if c.role in ("pan", "pan_fine", "tilt", "tilt_fine"):
            app.engine.channel_test[(mh.universe, mh.address + c.offset)] = {"pan": 0x80, "pan_fine": 0x40, "tilt": 0x20,
                                                                             "tilt_fine": 0xFF}[c.role]
    app.engine.tick()
    got = run_js("view3d/decode.js", "decodeAll", static, run_js("view3d/decode.js", "universes", frames_b64(app)))
    assert got["bar_1"]["pixels"][0]["colour"] == "#ff0000" and got["bar_1"]["pixels"][1]["light"] == 0
    has_fine = any(c.role == "pan_fine" for c in mh.type.channels)
    want_pan = (0x80 << 8 | 0x40) / 65535 if has_fine else 0x80 / 255
    assert got["mh_a"]["pan"] == pytest.approx(want_pan, abs=1e-6)
    assert "pan" not in got["uking_l"] or got["uking_l"].get("pan") is not None  # colour only: still decoded, never moved
    compare(app, got)


def test_real_looks_decode_the_same(app, run_js):
    static = app.view3d_static()
    app.ctl.select_show("band", "mid")
    for _ in range(5):
        for _ in range(7):
            app.engine.tick()
        got = run_js("view3d/decode.js", "decodeAll", static, run_js("view3d/decode.js", "universes", frames_b64(app)))
        compare(app, got)
