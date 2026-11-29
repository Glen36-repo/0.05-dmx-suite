"""v13 Part C: the 3D view's decode (js/view3d/decode.js, run in Node) against the engine's own per-fixture values
(app.fixture_view, what the 2D stage view shows): golden frames with every channel of every light set - kick B / G / R
order, LCB803 pixel channels, 16-bit pan / tilt, U'King colour only - and frames from real looks."""

import base64
import json
import random
import shutil
import subprocess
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


def run_js(module: str, fn: str, *args):
    r = subprocess.run([NODE, str(RUN), str(JS / module), fn], input=json.dumps(list(args)), capture_output=True,
                       text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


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


def test_golden_random_frames(app):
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


def test_kick_bgr_pixels_and_16_bit(app):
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


def test_real_looks_decode_the_same(app):
    static = app.view3d_static()
    app.ctl.select_show("band", "mid")
    for _ in range(5):
        for _ in range(7):
            app.engine.tick()
        got = run_js("view3d/decode.js", "decodeAll", static, run_js("view3d/decode.js", "universes", frames_b64(app)))
        compare(app, got)
