"""v23 Part B: frontend hardening (live-gig timers, 10 Hz render hygiene, 3D disposal, toasts, Blob URLs).

There is no browser harness here: source checks, and Node for the 3D disposal helper."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "dmx_suite" / "web" / "static"
JS = STATIC / "js"
NODE = shutil.which("node")


def src(rel: str) -> str:
    return (JS / rel).read_text(encoding="utf-8")


def block_after(text: str, start: str) -> str:
    """The text of a callback / function from `start` to its closing brace at the same depth."""
    i = text.index(start)
    j = text.index("{", i)
    depth = 0
    for k in range(j, len(text)):
        depth += {"{": 1, "}": -1}.get(text[k], 0)
        if depth == 0:
            return text[i:k + 1]
    raise AssertionError(f"unbalanced after {start!r}")


# ---------------------------------------------------------------- B1.1 timers stop on leaving a page


def test_review_auto_step_stops_on_leave():
    s = src("views/review.js")
    assert 'onLeave("review", () => auto(false))' in s


def test_scenes_leave_ends_the_preview():
    s = src("views/scenes.js")
    leave = block_after(s, 'onLeave("scenes"')
    for want in ("clearInterval(keepAlive)", "clearTimeout(previewTimer)", "checked = false", '"preview_end"'):
        assert want in leave, want


def test_setup_polls_only_while_shown():
    s = src("views/setup.js")
    assert "setInterval(() => { if (" not in s  # the old always-running timer
    assert 'onLeave("setup", () => clearInterval(foundTimer))' in s
    assert "foundTimer = setInterval(loadFound, 2000)" in block_after(s, 'onShow("setup"')


# ---------------------------------------------------------------- B1.2 10 Hz render hygiene


@pytest.mark.parametrize("rel,page", [("views/live.js", "live"), ("views/setup.js", "setup"), ("views/masters.js", "masters"),
                                      ("views/override.js", "override"), ("views/heads.js", "heads")])
def test_hidden_pages_skip_state_renders(rel, page):
    s = src(rel)
    assert f'$("#page-{page}").classList.contains("on")' in s
    assert f'onShow("{page}"' in s


def test_health_strip_signature_and_cached_offset():
    s = src("views/top.js")
    assert "health.dataset.key === healthKey" in s
    alerts = block_after(s, "function renderAlerts(")
    assert "if (bannersTop === null)" in alerts  # measured only after a change, not every tick
    assert "ResizeObserver" in s


def test_songs_and_look_banner_signature_checked():
    live = src("views/live.js")
    assert "songs.dataset.key !== songsKey" in live and 'classList.toggle("cur"' in live
    looks = block_after(src("views/looks.js"), "function banner(")
    assert "b.dataset.sig === sig" in looks and "look-held-for" in looks


@pytest.mark.parametrize("rel,box", [("views/apkey.js", "#ap-menu"), ("views/haze.js", "#haze-menu")])
def test_quick_menus_signature_checked(rel, box):
    menu = block_after(src(rel), "function renderMenu(")
    assert "sig === menuSig" in menu and box in menu


def test_haze_status_and_devices_signature_checked():
    assert "status.dataset.key !== statusKey" in src("views/haze.js")
    assert "devices.dataset.key !== devKey" in src("views/setup.js")


# ---------------------------------------------------------------- B2 3D disposal


def test_shared_3d_resources_are_tagged():
    v = JS / "view3d"
    for rel, names in (("beams.js", ["CONE", "DISC"]), ("live.js", ["SPILL"]), ("models.js", ["BODY", "DARK", "PROP"]),
                       ("scene.js", ["FLOOR", "AUDIENCE", "WALL"])):
        text = (v / rel).read_text(encoding="utf-8")
        for n in names:
            assert re.search(rf"const {n} = (keep\(|\(\(\) => \{{)", text), f"{rel}: {n}"
    assert "return keep(g);" in (v / "beams.js").read_text(encoding="utf-8")
    assert "s.geometry.userData.shared = true" in (v / "scene.js").read_text(encoding="utf-8")  # sprites share one quad
    assert "arrow.cone.geometry.userData.shared = true" in (v / "extras.js").read_text(encoding="utf-8")


@pytest.mark.parametrize("rel,call", [("scene.js", "disposeTree(g)"), ("beams.js", "disposeTree(m)"),
                                      ("live.js", "disposeTree(m)"),
                                      ("match.js", "disposeTree(group)"), ("headsetup.js", "disposeTree(gizmo)"),
                                      ("pointszones.js", "disposeTree(o)")])  # v26.1: via drop()
def test_dispose_before_clear(rel, call):
    text = (JS / "view3d" / rel).read_text(encoding="utf-8")
    assert call in text
    if rel == "match.js":
        assert "group.clear()" in text and text.count("clearGroup()") >= 3  # every clear goes through the dispose


def test_beams_frame_loop_allocates_nothing():
    text = (JS / "view3d" / "beams.js").read_text(encoding="utf-8")
    tick = block_after(text, "view.hooks.tick.push(")
    assert "new THREE.Vector3" not in tick and "new THREE.Quaternion" not in tick and ".clone()" not in tick


@pytest.mark.skipif(NODE is None, reason="no Node")
def test_dispose_tree_skips_shared(tmp_path):
    check = tmp_path / "check.mjs"
    check.write_text(f'''
import {{ disposeTree, keep }} from {json.dumps((JS / "view3d" / "dispose.js").as_uri())};
const made = [];
const res = (name, extra = {{}}) => {{
  const r = {{ name, userData: {{}}, disposed: false, dispose() {{ this.disposed = true; }}, ...extra }};
  made.push(r);
  return r;
}};
const node = (geometry, material, children = []) => ({{ geometry, material, children,
  traverse(fn) {{ fn(this); for (const c of this.children) c.traverse(fn); }} }});
const sharedGeo = keep(res("sharedGeo"));
const sharedMat = keep(res("sharedMat"));
const tex = res("tex");
const tex2 = res("emissive");
const root = node(null, null, [
  node(sharedGeo, sharedMat),
  node(res("geo"), res("mat", {{ map: tex, emissiveMap: tex2 }})),
  node(res("geo2"), [res("matA"), sharedMat]),
]);
disposeTree(root);
disposeTree(null);
console.log(JSON.stringify(Object.fromEntries(made.map((r) => [r.name, r.disposed]))));
''', encoding="utf-8")
    r = subprocess.run([NODE, str(check)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    got = json.loads(r.stdout)
    assert got == {"sharedGeo": False, "sharedMat": False, "tex": True, "emissive": True, "geo": True, "mat": True,
                   "geo2": True, "matA": True}


# ---------------------------------------------------------------- B3 contrast, touch, toasts, Blob URLs


def test_dark_theme_contrast_tokens():
    css = (STATIC / "themes" / "005" / "theme.css").read_text(encoding="utf-8")
    assert "--bad-text: #f06066;" in css and "--muted: #8d8d9e;" in css


def test_touch_targets_on_phones():
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    block = block_after(css, "@media (max-width: 760px), (pointer: coarse) and (max-width: 1100px) {\n  .picker-summary")
    for want in (".ride-fx .fx-moods span { min-width: 30px; min-height: 30px; }", ".ride-fx .fx-moods { gap: 4px; }",
                 "button.ride-fx .prio { width: 36px; }", "button.ride-fx:has(> .prio) { padding-right: 38px; }",
                 ".pad-readout .ro-step, .pad-readout .ro-num { min-height: 40px; }"):
        assert want in block, want


def test_hold_toast_shared_timer():
    api = src("api.js")
    hold = block_after(api, "export function holdToast(")
    assert "clearTimeout(toastTimer)" in hold and "toastTimer = setTimeout(" in hold


@pytest.mark.parametrize("rel,fn", [("clearcal.js", "function undoToast("), ("views/heads.js", "function undoToast("),
                                    ("zoneedit.js", "data-zone-undo-toast")])
def test_undo_toasts_use_hold_toast(rel, fn):
    text = src(rel)
    assert re.search(r"import \{[^}]*\bholdToast\b[^}]*\} from \"\.\.?/api\.js\"", text)
    assert not re.search(r"setTimeout\([^;]*#toast", text)  # no bare timer hiding the toast anywhere in the file
    if fn.startswith("function"):
        body = block_after(text, fn)
    else:
        i = text.index(fn)
        body = text[i:i + 300]
    assert "holdToast(8000)" in body
    assert "setTimeout" not in body  # no bare timer hiding #toast


@pytest.mark.parametrize("rel", ["views/midiout.js", "views/monitor.js", "views/palettes.js"])
def test_download_blob_urls_are_revoked(rel):
    text = src(rel)
    assert "URL.createObjectURL(" in text
    assert "setTimeout(() => URL.revokeObjectURL(url), 1000)" in text
