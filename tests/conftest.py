"""Shared test rig: built in code so tests don't depend on the placeholder show files."""

import pytest

from dmx_suite.engine import Engine
from dmx_suite.fixtures import parse_patch
from dmx_suite.look import parse_look
from dmx_suite.output import LogDriver
from dmx_suite.rig import parse_rig

PATCH = {
    "types": {
        "head": {
            "kind": "head",
            "channels": [
                "pan", "pan_fine", "tilt", "tilt_fine",
                {"role": "pt_speed", "invert": True},
                "dimmer",
                {"role": "strobe", "default": 7},
                "red", "green", "blue",
                "gobo",
                {"role": "fixed", "default": 42},
            ],
        },
        "bar": {
            "kind": "bar",
            "channels": [
                {"role": "red", "pixel": 0}, {"role": "green", "pixel": 0}, {"role": "blue", "pixel": 0},
                {"role": "red", "pixel": 1}, {"role": "green", "pixel": 1}, {"role": "blue", "pixel": 1},
            ],
        },
        "wash": {"kind": "wash", "channels": ["dimmer", "red", "green", "blue"]},
        "uking": {
            "kind": "head",
            "colour_only": True,
            "home": {"pan": 0.25, "tilt": 0.75},
            "channels": ["pan", "tilt", {"role": "pt_speed", "invert": True}, "dimmer", "red", "green", "blue"],
        },
        "kick": {"kind": "kick", "channels": ["red", "green", "blue"]},
        "smoke": {"kind": "haze", "channels": ["haze"]},
    },
    "fixtures": [
        {"id": "mh_a", "type": "head", "address": 1, "groups": ["heads"]},
        {"id": "bar_1", "type": "bar", "address": 20, "groups": ["bars"]},
        {"id": "bar_2", "type": "bar", "address": 30, "groups": ["bars"]},
        {"id": "wash", "type": "wash", "address": 40},
        {"id": "uk", "type": "uking", "address": 50, "groups": ["heads"]},
        {"id": "kick", "type": "kick", "address": 60},
        {"id": "smoke", "type": "smoke", "address": 70},
    ],
}

RIG = {
    "name": "test",
    "fade_s": 0.4,
    "head_limits": {"mh_a": {"pan": [10, 90], "tilt": [0, 75]}},
    "haze": {"enabled": True, "level": 50, "boost_level": 100, "boost_cooldown_s": 10,
             "max_on_s": 60, "rest_s": 30, "pulse_on_s": 5, "pulse_every_s": 60},
    "kick_colour": {"red": 100, "green": 50, "blue": 0},
    "startup": {"master": True},
}

LOOK = {
    "show_colour": [0, 0, 1],
    "fixtures": {
        "mh_a": {"colour": [1, 0, 0], "pan": 0.5, "tilt": 0.5, "gobo": 30},
        "bars": {"colour": [0, 1, 0]},
        "wash": {"colour": [0, 0, 1]},
        "uk": {"colour": [1, 1, 0]},
    },
}


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t

    def advance(self, s: float) -> None:
        self.t += s


class JitterClock(Clock):
    """v20.1: real-world frame timing - each tick advances 1/fps plus a seeded uniform jitter (+-jitter s), never
    backwards. Use `step(fps)` per frame; `advance` still moves by exactly what's asked."""

    def __init__(self, jitter: float = 0.007, seed: int = 1) -> None:
        import random

        super().__init__()
        self.jitter = jitter
        self.rng = random.Random(seed)

    def step(self, fps: float) -> None:
        self.t += max(0.001, 1 / fps + self.rng.uniform(-self.jitter, self.jitter))


@pytest.fixture(autouse=True)
def _app_data(monkeypatch, tmp_path):
    """Resume state and logs go to a scratch app-data folder, never the real one; cli.main doesn't
    attach log handlers during tests (test_project tests the log file itself)."""
    from dmx_suite import logs

    monkeypatch.setenv("DMX_SUITE_DATA", str(tmp_path / "appdata"))
    monkeypatch.setattr(logs, "_done", True)


@pytest.fixture
def patch():
    return parse_patch(PATCH)


@pytest.fixture
def rig(patch):
    return parse_rig(RIG, patch)


@pytest.fixture
def look(patch):
    return parse_look(LOOK, patch)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def out():
    return LogDriver()


@pytest.fixture
def engine(rig, look, out, clock):
    e = Engine(rig, [out], look, clock=clock)
    e.tick()
    return e


class View:
    """Read a fixture's channels by role from the last frame."""

    def __init__(self, engine):
        self.e = engine

    def __call__(self, fid: str, role: str, pixel=None) -> int:
        fx = self.e.rig.patch.fixtures[fid]
        frame = self.e.frames[fx.universe]
        for ch in fx.type.channels:
            if ch.role == role and (pixel is None or ch.pixel == pixel):
                return frame[fx.slot(ch)]
        raise KeyError(role)

    def emitters(self, fid: str) -> list[int]:
        from dmx_suite.fixtures import EMITTERS

        fx = self.e.rig.patch.fixtures[fid]
        frame = self.e.frames[fx.universe]
        return [frame[fx.slot(c)] for c in fx.type.channels if c.role in EMITTERS or c.role == "dimmer"]


@pytest.fixture
def view(engine):
    return View(engine)


def unpinned(d):
    """A rig upgraded to the current format without the v22 Part C pins (format 20: every shape Move FX
    `size: as_before`, `move_master: {size_m: 3.0}`) and without the v27 default `standby:` block (format 22) /
    haze `pause_standby: false`, so older migration tests compare what they tested."""
    import copy

    from dmx_suite.standby import DEFAULTS as STANDBY_DEFAULTS

    d = copy.deepcopy(d)
    if d.get("standby") == STANDBY_DEFAULTS:  # v27 (tested in test_v27_standby)
        del d["standby"]
    if isinstance(d.get("haze"), dict) and d["haze"].get("pause_standby") is False:
        del d["haze"]["pause_standby"]
    ap = d.get("autopilot")
    if not isinstance(ap, dict):
        return d
    for block in ("fx", "variants"):
        b = ap.get(block)
        if not isinstance(b, dict):
            continue
        for k in list(b):
            if isinstance(b[k], dict) and b[k].get("size") == "as_before":
                b[k].pop("size")
                if not b[k] and block == "fx":
                    del b[k]
        if not b:
            del ap[block]
    if ap.get("move_master") == {"size_m": 3.0}:
        del ap["move_master"]
    if not ap:
        del d["autopilot"]
    return d


# v23 A2: the shipped 0.05 show no longer has U'Kings. An old show still does: the shipped show with uking_l /
# uking_r (type uking_mini, colour only) patched back in and a Blue chase layer on the `ukings` group, as before v23.
UKINGS = ("  - {id: uking_l,  type: uking_mini,  address: 135, groups: [heads, ukings]}\n"
          "  - {id: uking_r,  type: uking_mini,  address: 144, groups: [heads, ukings]}\n")
UKING_LAYER = "  - {fixtures: [ukings], effect: colour_chase, colours: [blue, white], period_s: 4, spread: 1}\n"


def old_show(dest):
    """Copy the shipped show to `dest` (a folder that doesn't exist yet) with the U'Kings back in; returns it."""
    import shutil
    from pathlib import Path

    src = Path(__file__).resolve().parents[1] / "shows"
    dest = Path(dest)
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns(".backups", ".state.json"))
    fx = dest / "fixtures.yaml"
    text = fx.read_text(encoding="utf-8")
    assert "uking_l" not in text
    fx.write_text(text.replace("  - {id: kick,", UKINGS + "  - {id: kick,", 1), encoding="utf-8")
    sc = dest / "scenes" / "blue_chase.yaml"
    text = sc.read_text(encoding="utf-8")
    sc.write_text(text.replace("  - {fixtures: [movers], effect: colour_chase", UKING_LAYER +
                               "  - {fixtures: [movers], effect: colour_chase", 1), encoding="utf-8")
    return dest
