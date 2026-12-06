"""v24: moving-head setup usability. Source checks (the browser flows are in test_ui_v22_axisset.py)."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "dmx_suite" / "web" / "static"
JS = STATIC / "js"
EN = json.loads((STATIC / "i18n" / "en.json").read_text(encoding="utf-8"))


def src(rel: str) -> str:
    return (JS / rel).read_text(encoding="utf-8")


def block_after(text: str, start: str) -> str:
    i = text.index(start)
    j = text.index("{", i)
    depth = 0
    for k in range(j, len(text)):
        depth += {"{": 1, "}": -1}.get(text[k], 0)
        if depth == 0:
            return text[i:k + 1]
    raise AssertionError(f"unbalanced after {start!r}")


# ---------------------------------------------------------------- Batch 1


def test_four_steps_place_first():
    s = src("view3d/headsetup.js")
    assert 'const STEPS = ["place", "mount", "point", "check"];' in s
    assert "stepLoc" not in s and "stepHeight" not in s and '"loc"' not in s
    place = block_after(s, "function stepPlace()")
    assert "standRow()" in place
    for i in ("v3d-hs-x", "v3d-hs-y", "v3d-hs-z", "v3d-hs-pick"):
        assert i in place
    assert "standRow" not in block_after(s, "function stepMount()")
    assert "j >= 2 && !place().mount_set" in s
    assert "i < 2 ?" in s and "i === 1 && !place().mount_set" in s


def test_place_strings():
    assert "hs.step_place" in EN and "hs.place_help" in EN
    for gone in ("hs.step_loc", "hs.step_height", "hs.loc_help", "hs.height_help"):
        assert gone not in EN
    assert "Enter" in EN["hs.point_help"]


def test_jogpad_on_enter():
    m = src("view3d/match.js")
    assert "export function jogPad(S, send, { onEnter } = {})" in m
    keys = block_after(m, 'area.addEventListener("keydown"')
    assert re.search(r'ev\.key === "Enter"\) \{ ev\.preventDefault\(\); onEnter\?\.\(\);', keys)
    assert "jogPad(M, send)" in m  # beam match passes nothing
    s = src("view3d/headsetup.js")
    assert "jogPad(H, send, { onEnter: () => !blocked() && H.axis && touch() })" in s


def test_target_ring_made_and_disposed():
    s = src("view3d/headsetup.js")
    draw = block_after(s, "function drawTarget(on)")
    assert "new THREE.RingGeometry(0.18, 0.24, 32)" in draw
    assert "0xffb020" in draw and "depthWrite: false" in draw
    assert "dot.position.set(0, 0, 0.012)" in draw
    assert "disposeTree(target)" in draw and "scene.remove(target)" in draw
    assert 'drawTarget(H.step === "check" && !!H.checked)' in block_after(s, "function render()")
    assert "drawTarget(false)" in block_after(s, "function close()")  # cancel and save both close()
    assert "close()" in block_after(s, "async function cancel()")
    assert "close()" in block_after(s, "async function save()")
