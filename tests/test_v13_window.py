# ruff: noqa: F811 - pytest fixtures imported from other tests are used as arguments
"""v13 Part B: the 3D pop-out window - /3d behind the sign-in, its own entry (the main window never loads three.js),
the window state kept per machine with a screen fallback, the desktop shell's second window (one per view, a
second press focuses it, closing the app closes it), MIDI / Claude open_3d, three.js vendored with its licence."""

import hashlib
import types
from pathlib import Path

import mido
from test_web import TOKEN, call, running  # noqa: F401 - pytest fixture

from dmx_suite import desktop, settings
from dmx_suite.midi.map import Mapping

STATIC = Path(__file__).resolve().parents[1] / "dmx_suite" / "web" / "static"
ROOT = Path(__file__).resolve().parents[1]


def test_three_is_vendored_with_its_licence():
    f = STATIC / "js" / "vendor" / "three.module.min.js"
    assert hashlib.sha256(f.read_bytes()).hexdigest() == "08fd7545d13d2c7fb65ab691530a802dafefd638596501854f267d0fb13c39e7"
    assert "MIT License" in (STATIC / "js" / "vendor" / "three.LICENSE").read_text(encoding="utf-8")
    notices = (ROOT / "installer" / "THIRD-PARTY-NOTICES.txt").read_text(encoding="utf-8")
    assert "three.js r170" in notices and "MIT License" in notices
    assert "THIRD-PARTY-NOTICES" in (ROOT / "installer" / "dmx-suite.spec").read_text(encoding="utf-8")


def test_main_window_never_loads_the_3d_renderer():
    index = (STATIC / "index.html").read_text(encoding="utf-8")
    assert "three" not in index and "view3d/" not in index
    for js in (STATIC / "js").glob("*.js"):  # the main app's modules (not js/view3d/, not js/vendor/)
        text = js.read_text(encoding="utf-8")
        assert "vendor/three" not in text and "view3d/" not in text, js.name
    for js in (STATIC / "js" / "views").glob("*.js"):
        assert "vendor/three" not in js.read_text(encoding="utf-8"), js.name


def test_page_served_behind_the_sign_in(running):
    """/3d goes through the same sign-in as / (whoever gets the app gets the 3D page; the rest the sign-in page)."""
    import urllib.request

    app, url, root = running
    req = urllib.request.Request(url + "/3d", headers={"X-DMX-Token": TOKEN})
    with urllib.request.urlopen(req, timeout=5) as r:
        html = r.read().decode()
    assert "js/view3d/main.js" in html and "dmx-suite-3d" in html and "__TOKEN__" not in html
    src = (ROOT / "dmx_suite" / "web" / "server.py").read_text(encoding="utf-8")
    assert 'self._page("view3d.html" if who == "ui" else "login.html")' in src


def test_window_state_round_trip_and_screen_fallback(running):
    app, url, root = running
    st = {"camera": {"preset": "top", "pos": [0, 2, 12], "target": [0, 2, 0]}, "quality": "high",
          "overlays": {"grid": False}, "window": {"x": 2000, "y": 100, "width": 1280, "height": 720}, "junk": 1}
    assert call(url + "/api/view3d/window", "POST", {"view": "2", "state": st})[0] == 200
    code, got = call(url + "/api/view3d/window?view=2")
    assert got["state"]["quality"] == "high" and "junk" not in got["state"] and got["reopen"] is False
    assert settings.view3d_window("2")["camera"]["preset"] == "top"
    two = [{"x": 0, "y": 0, "width": 1920, "height": 1080}, {"x": 1920, "y": 0, "width": 1920, "height": 1080}]
    assert settings.place_on_screen(st["window"], two) == {"x": 2000, "y": 100, "width": 1280, "height": 720}
    one = two[:1]  # the second screen is gone: centred on the main one
    assert settings.place_on_screen(st["window"], one) == {"x": 320, "y": 180, "width": 1280, "height": 720}
    assert settings.place_on_screen(None, one)["width"] == 1100
    call(url + "/api/view3d/window", "POST", {"view": "1", "state": {}, "reopen": True})
    assert settings.view3d_reopen() is True


class FakeWindow:
    def __init__(self, title, url, **kw):
        self.title, self.url, self.kw = title, url, kw
        self.shown = self.destroyed = self.full = 0
        self.on_top = kw.get("on_top", False)
        self.events = types.SimpleNamespace(closed=Hook(), moved=Hook(), resized=Hook(), closing=Hook())

    def show(self):
        self.shown += 1

    def restore(self):
        pass

    def destroy(self):
        self.destroyed += 1

    def toggle_fullscreen(self):
        self.full += 1


class Hook(list):
    def __iadd__(self, fn):
        self.append(fn)
        return self


def test_desktop_opens_one_window_per_view_and_closes_them(tmp_path):
    made = []

    def create_window(title, url, **kw):
        made.append(FakeWindow(title, url, **kw))
        return made[-1]

    screens = [types.SimpleNamespace(x=0, y=0, width=1920, height=1080)]
    wv = types.SimpleNamespace(create_window=create_window, screens=screens)
    d = desktop.Desktop(types.SimpleNamespace(port=8505), wv, lambda a: None)
    d.port = 8505
    d.window = FakeWindow("main", "/")
    settings.save_view3d_window("1", {"window": {"x": 5000, "y": 50, "width": 800, "height": 600}, "fullscreen": True})
    assert d.open_3d("1")
    w = made[-1]
    assert w.url == "http://127.0.0.1:8505/3d" and w.title.endswith("3D")
    assert (w.kw["x"], w.kw["y"]) == (560, 240)  # that screen is gone: the main one
    assert w.full == 1  # it was full screen last time
    d.open_3d("1")  # the button again: focus it, no second copy
    assert len(made) == 1 and w.shown == 1
    w.events.moved[0](100, 120)
    assert settings.view3d_window("1")["window"]["x"] == 100
    d.open_3d("2")
    assert len(made) == 2 and made[-1].url.endswith("/3d?view=2")
    d.session = None
    d.unsaved_ok = lambda: True
    d.quit()  # closing the main app closes the 3D windows too
    assert all(x.destroyed for x in made) and not d.windows3d


def test_midi_and_claude_open_3d(running):
    app, url, root = running
    app.router.map.add(Mapping("note", 10, 95, "open_3d", {}))
    before = app.snapshot()["view3d"]["requests"]
    app.router.handle_mido(mido.Message("note_on", channel=9, note=95, velocity=100), "TD-25")
    assert app.snapshot()["view3d"]["requests"] == before + 1  # a browser session: the open page is asked
    opened = []
    app.open_3d_hook = lambda view="1": opened.append(view)
    assert app.open_3d() == "3D window opened" and opened == ["1"]
