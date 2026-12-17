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
    assert "export function jogPad(S, send, { onEnter, current } = {})" in m  # #102: current = the head's readout
    keys = block_after(m, 'area.addEventListener("keydown"')
    assert re.search(r'ev\.key === "Enter"\) \{ ev\.preventDefault\(\); onEnter\?\.\(\);', keys)
    assert "jogPad(M, send, { current:" in m  # beam match passes no onEnter
    s = src("view3d/headsetup.js")
    assert "jogPad(H, send, { onEnter: () => !blocked() && H.axis && touch()," in s


def test_target_ring_made_and_disposed():
    s = src("view3d/headsetup.js")
    draw = block_after(s, "function drawTarget(on)")
    assert "new THREE.RingGeometry(0.18, 0.24, 32)" in draw
    assert "0xffb020" in draw and "depthWrite: false" in draw
    assert "dot.position.set(0, 0, 0.012)" in draw
    assert "disposeTree(target)" in draw and "scene.remove(target)" in draw
    assert 'drawTarget(H.step === "check" && !!H.checked)' in block_after(s, "function build()")  # v26.1: built into the card
    assert "drawTarget(false)" in block_after(s, "function close()")  # cancel and save both close()
    assert "close()" in block_after(s, "async function cancel()")
    assert "close()" in block_after(s, "async function save()")


# ---------------------------------------------------------------- Batch 2


def test_aim_mode_in_points_and_zones():
    s = src("view3d/pointszones.js")
    assert 'P.mode === "aim"' in s and 'setMode("aim")' in s
    assert "ticks: new Set(loadTicks())" in s and "sessionStorage" in s  # none ticked unless remembered
    assert 'disabled: lock || !heads.length || undefined' in block_after(s, 'el("button", { id: "v3d-pz-aim"')
    aim = block_after(s, "async function aimAt(e)")
    assert "const heads = aimHeads();" in aim and '"/api/aim", { fixtures: heads' in aim
    assert "e.shiftKey" in aim and "/api/store/point" in aim  # Shift-click = stage point (moved from setup.js)
    assert "aimable().filter((id) => P.ticks.has(id))" in s  # v26: calibrated + approximate heads, ticked only
    assert "view.selected?.()" in block_after(s, "function preTick(")  # Setup's selection pre-ticks
    assert "view.pz?.preTick?.();" in block_after(src("view3d/setup.js"), "function setTab(")  # v26.1: the tab opens


def test_setup_has_no_aim_button():
    s = src("view3d/setup.js")
    assert "v3d-aim" not in s and "aimAt" not in s and "S.aim" not in s
    for gone in ("v3d.aim", "v3d.aim_tip", "v3d.aim_pick_heads", "v3d.aimed"):
        assert gone not in EN


def test_open3d_builds_the_setup_link():
    s = src("open3d.js")
    assert "export function open3d(view = \"1\", opts = {})" in s
    assert 'q.set("setup", setup)' in s and 'q.set("head", head)' in s
    assert "api.open_3d(view, deep.toString())" in s
    m = src("view3d/main.js")
    assert 'params.get("setup")' in m and 'params.get("head")' in m and "window.__v3dDeep" in m
    assert "H.deep = (want)" in src("view3d/headsetup.js")
    assert 'open3d("1", { setup: "heads" })' in src("views/heads.js")


def test_heads_page_markup():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    fold = html[html.index('<details class="section" id="other-cal" data-remember="heads.other_cal">'):]
    fold = fold[:fold.index("</details>")]
    assert 'id="cal-open"' in fold and 'id="calibrate"' in fold
    assert html.index('id="heads-setup-3d"') < html.index('id="other-cal"')
    assert 'class="primary" data-i18n="heads.setup_3d"' in html
    assert EN["heads.setup_3d"] == "Set up heads in 3D" and EN["heads.other_cal_title"] == "Other calibration methods"


def test_desktop_open_3d_passes_the_deep_link():
    import types

    from dmx_suite import desktop

    assert desktop.deep_query("setup=heads&head=mh_a") == "setup=heads&head=mh_a"
    assert desktop.deep_query("setup=heads&head=<x>&evil=1") == "setup=heads"
    made, js = [], []

    class Win:
        def __init__(self, title, url, **kw):
            self.url, self.events = url, None

        def show(self):
            pass

        def restore(self):
            pass

        def evaluate_js(self, code):
            js.append(code)

    def create_window(title, url, **kw):
        made.append(Win(title, url, **kw))
        return made[-1]

    d = desktop.Desktop(types.SimpleNamespace(port=8505), types.SimpleNamespace(create_window=create_window, screens=[]),
                        lambda a: None)
    d.port = 8505
    assert desktop.Bridge(d).open_3d("1", "setup=heads&head=mh_b")
    assert made[-1].url == "http://127.0.0.1:8505/3d?setup=heads&head=mh_b"
    assert d.open_3d("1", "setup=heads&head=mh_a")  # open already: brought forward and sent there, no second window
    assert len(made) == 1 and js == ['window.__v3dDeep && window.__v3dDeep({"setup": "heads", "head": "mh_a"})']
    d.open_3d("2", "setup=heads")
    assert made[-1].url.endswith("/3d?view=2&setup=heads")
