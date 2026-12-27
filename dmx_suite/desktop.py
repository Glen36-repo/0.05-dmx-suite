"""Desktop app: the lighting UI in its own window, with a tray icon.

The window shows the same screens as the browser UI (Windows' built-in WebView2 via pywebview), so
phones on the network still work alongside it. Closing the window hides it to the tray and the
lights keep running; Quit is in the tray menu. Opening the app again while it's running brings up
another window on the running engine instead of starting a second one.
"""

from __future__ import annotations

import argparse
import html
import json
import logging
import re
import sys
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, quote, urlencode

import yaml

from .fixtures import ConfigError

TITLE = "0.05 DMX Suite"
ICON = Path(__file__).parent / "web" / "static" / "brand" / "icon.png"
WINDOW = {"width": 1280, "height": 820, "min_size": (960, 600), "background_color": "#121218"}

log = logging.getLogger(__name__)


def ui_url(port: int) -> str:
    return f"http://127.0.0.1:{port}/"


DEEP_KEYS = ("setup", "head")
DEEP_VALUE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


def deep_query(query: str) -> str:
    """v24: the 3D window's deep link from the page (setup=heads&head=<id>), cleaned: known keys and plain ids only."""
    pairs = parse_qsl(str(query or ""), keep_blank_values=False)
    return urlencode([(k, v) for k, v in pairs if k in DEEP_KEYS and DEEP_VALUE.match(v)])


def running_ui(port: int, timeout: float = 1.0) -> bool:
    """True if this app's UI is already being served on the port (the app is already open)."""
    try:
        with urllib.request.urlopen(ui_url(port), timeout=timeout) as r:
            return r.status == 200 and b'<meta name="application-name" content="dmx-suite">' in r.read(4096)
    except (OSError, ValueError):
        return False


SHOW_FILES_HINT = "Fix the show files (Start menu &rarr; <b>Check show files</b> lists every problem), then open the app again."


def error_page(title: str, detail: str, hint: str = SHOW_FILES_HINT) -> str:
    return f"""<!doctype html><meta charset="utf-8"><title>{TITLE}</title>
<body style="background:#121218;color:#d8d8e0;font:15px system-ui,sans-serif;padding:32px;line-height:1.5">
<h2 style="margin-top:0">{html.escape(title)}</h2>
<pre style="white-space:pre-wrap;background:#1c1c26;padding:16px;border-radius:8px">{html.escape(detail)}</pre>
<p>{hint}</p>
</body>"""


def log_to_file(log_dir: Path) -> Path | None:
    """The windowed app has no console: send prints and errors to logs/desktop.log."""
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        path = log_dir / "desktop.log"
        f = open(path, "a", encoding="utf-8", buffering=1)  # noqa: SIM115 - lives for the whole app
    except OSError:
        return None
    f.write(f"\n--- {time.strftime('%d/%m/%Y %H:%M:%S')} start\n")
    sys.stdout = sys.stderr = f
    logging.basicConfig(stream=f, level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    return path


def make_tray(on_open: Callable[[], None], on_blackout: Callable[[], None], is_blackout: Callable[[], bool],
              on_quit: Callable[[], None]) -> Any | None:
    """Tray icon with Open / Blackout / Quit. None if pystray isn't available."""
    try:
        import pystray
        from PIL import Image
    except Exception:  # noqa: BLE001 - tray is optional (e.g. Linux without an indicator)
        return None
    image: Any
    try:
        image = Image.open(ICON)
    except OSError:
        image = Image.new("RGB", (64, 64), "#121218")
    menu = pystray.Menu(
        pystray.MenuItem("Open", lambda: on_open(), default=True),
        pystray.MenuItem("Blackout", lambda: on_blackout(), checked=lambda _: is_blackout()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit (lights off)", lambda: on_quit()),
    )
    return pystray.Icon("dmx-suite", image, TITLE, menu)


class Bridge:
    """Called from the page (window.pywebview.api): native file dialogs for show files."""

    def __init__(self, desktop: Desktop) -> None:
        self._desktop = desktop

    def open_url(self, url: str) -> bool:
        """A web link from the manual: the system browser, never the app's own window. http(s) only."""
        import webbrowser

        if not isinstance(url, str) or not url.lower().startswith(("http://", "https://")):
            return False
        return bool(webbrowser.open(url))

    def open_3d(self, view: str = "1", query: str = "") -> bool:
        """v13: the 3D button / Ctrl+3 in the desktop app opens (or focuses) the 3D window. v24: `query` is a deep
        link (setup=heads&head=<id>, the Heads page's "Set up heads in 3D")."""
        return self._desktop.open_3d(str(view), str(query or ""))

    def full_3d(self, view: str = "1") -> bool:
        return self._desktop.full_3d(str(view))

    def on_top_3d(self, view: str = "1", on: bool = True) -> bool:
        return self._desktop.on_top_3d(str(view), bool(on))

    def set_title(self, title: str) -> bool:
        """v7: the window title follows the page's ("● " in front while there are unsaved changes)."""
        w = self._desktop.window
        if w is None or not isinstance(title, str):
            return False
        try:
            w.set_title(title[:200])
            return True
        except Exception:  # noqa: BLE001 - an older pywebview without set_title
            return False

    def pick(self, mode: str, suggested: str = "") -> str | None:
        import webview

        w = self._desktop.window
        kinds = ("Show files (*.dms)",)
        dialog = getattr(webview, "FileDialog", None)
        if mode == "save":
            kind = dialog.SAVE if dialog else webview.SAVE_DIALOG
            got = w.create_file_dialog(kind, save_filename=suggested or "show.dms", file_types=kinds)
        else:
            kind = dialog.OPEN if dialog else webview.OPEN_DIALOG
            got = w.create_file_dialog(kind, file_types=kinds)
        if not got:
            return None
        return str(got[0] if isinstance(got, (list, tuple)) else got)


def hand_over(port: int, shows: Any) -> bool:
    """Another copy is running: ask it to open this show file instead. True if it took it."""
    import json as _json

    from .package import is_dms
    from .paths import app_token_file

    if not is_dms(shows):
        return False
    try:
        saved_port, token = app_token_file().read_text(encoding="utf-8").split()
        if int(saved_port) != port:
            return False
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/project/open", method="POST",
                                     data=_json.dumps({"path": str(Path(shows).resolve())}).encode(),
                                     headers={"Content-Type": "application/json", "X-DMX-Token": token})
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status == 200
    except (OSError, ValueError):
        return False


def _default_guard() -> Any:
    from .instance import InstanceGuard

    return InstanceGuard()


def tell_running(port: int, shows: Any) -> bool:
    """G5: a second launch tells the running copy (POST /api/instance/second with the app's own token)."""
    import json as _json

    from .paths import app_token_file

    try:
        saved_port, token = app_token_file().read_text(encoding="utf-8").split()
        if int(saved_port) != port:
            return False
        body = {"shows": str(Path(shows).resolve()) if shows else ""}
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/instance/second", method="POST",
                                     data=_json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "X-DMX-Token": token})
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status == 200
    except (OSError, ValueError):
        return False


class Desktop:
    """Owns the window, the tray and (unless another copy is running) the engine session."""

    def __init__(self, args: argparse.Namespace, webview: Any, start_session: Callable[..., Any]) -> None:
        self.args = args
        self.webview = webview
        self.start_session = start_session
        self.session: Any = None
        self.window: Any = None
        self.tray: Any = None
        self.quitting = False
        self.told_tray = False
        self.windows3d: dict[str, Any] = {}  # v13: view id -> its 3D window
        self.port: int | None = None
        self.guard: Any = None  # G5: instance.InstanceGuard
        self.make_guard: Callable[[], Any] = _default_guard
        self.second_wait_s = 20.0
        self.other_silent = False  # audit H2: the copy that holds the lock never answered
        self.guard_sim = False  # tests: take the instance guard in simulator mode too

    # ------------------------------------------------------------------ actions

    def open(self) -> None:
        self.window.show()
        self.window.restore()

    def blackout(self) -> None:
        self.session.engine.toggle_blackout()

    def is_blackout(self) -> bool:
        return bool(self.session and self.session.engine.blackout)

    def quit(self) -> None:
        if not self.unsaved_ok():
            return
        self.quitting = True
        self.close_3d()  # v13: closing the main app closes the 3D windows too
        self.window.destroy()

    def update(self, setup: Path) -> bool:
        """Run a downloaded installer. Once the user has said Yes to Windows, close, so it can replace this app; it
        opens the new one. Unsaved changes were asked about on the page."""
        from .update import run_installer

        if not run_installer(setup, self.session.app.current_show_path()):
            return False
        log.info("closing for the update")
        self.quitting = True
        self.close_3d()
        self.window.destroy()
        return True

    # ------------------------------------------------------------------ v13: the 3D view window(s)

    def screens(self) -> list[dict[str, int]]:
        try:
            return [{"x": int(s.x), "y": int(s.y), "width": int(s.width), "height": int(s.height)}
                    for s in getattr(self.webview, "screens", [])]
        except Exception:  # noqa: BLE001 - an older pywebview: no screen list (open on the main screen)
            return []

    def open_3d(self, view: str = "1", query: str = "") -> bool:
        """Open the 3D window for `view`, or bring it to the front if it's open. A second native window on the same
        server (same WebView2 profile, so the same sign-in); where it was last time if that screen is still there.
        v24: `query` (a deep link, see deep_query) goes on the new window's URL, or to the open window's page."""
        from . import settings

        view = str(view or "1")
        deep = deep_query(query)
        w = self.windows3d.get(view)
        if w is not None:
            try:
                w.show()
                w.restore()
                if deep:
                    w.evaluate_js(f"window.__v3dDeep && window.__v3dDeep({json.dumps(dict(parse_qsl(deep)))})")
                return True
            except Exception:  # noqa: BLE001 - it was closed under us: open a new one
                self.windows3d.pop(view, None)
        saved = settings.view3d_window(view)
        place = settings.place_on_screen(saved.get("window"), self.screens())
        q = "&".join(x for x in (f"view={quote(view)}" if view != "1" else "", deep) if x)
        url = ui_url(self.port or self.args.port).rstrip("/") + "/3d" + (f"?{q}" if q else "")
        title = f"{TITLE} — 3D" + (f" {view}" if view != "1" else "")
        w = self.webview.create_window(title, url, js_api=Bridge(self), x=place["x"], y=place["y"], width=place["width"],
                                       height=place["height"], on_top=bool(saved.get("on_top")), min_size=(480, 320),
                                       background_color="#050507")
        self.windows3d[view] = w
        events = getattr(w, "events", None)
        if events is not None:
            events.closed += lambda: self.windows3d.pop(view, None)
            events.moved += lambda x, y: self._save_place(view, w, x=x, y=y)
            events.resized += lambda width, height: self._save_place(view, w, width=width, height=height)
        if saved.get("fullscreen"):
            try:
                w.toggle_fullscreen()
            except Exception:  # noqa: BLE001
                pass
        return True

    def _save_place(self, view: str, w: Any, **kw: int) -> None:
        from . import settings

        cur = dict(settings.view3d_window(view).get("window") or {})
        cur.update({k: int(v) for k, v in kw.items()})
        try:
            settings.save_view3d_window(view, {"window": cur})
        except (OSError, ValueError):
            pass

    def full_3d(self, view: str = "1") -> bool:
        from . import settings

        w = self.windows3d.get(str(view))
        if w is None:
            return False
        w.toggle_fullscreen()
        st = settings.view3d_window(str(view))
        settings.save_view3d_window(str(view), {"fullscreen": not st.get("fullscreen")})
        return True

    def on_top_3d(self, view: str, on: bool) -> bool:
        from . import settings

        w = self.windows3d.get(str(view))
        if w is None:
            return False
        w.on_top = bool(on)
        settings.save_view3d_window(str(view), {"on_top": bool(on)})
        return True

    def close_3d(self) -> None:
        for w in list(getattr(self, "windows3d", {}).values()):
            try:
                w.destroy()
            except Exception:  # noqa: BLE001
                pass
        getattr(self, "windows3d", {}).clear()

    def unsaved_ok(self) -> bool:
        """v7 Manual save: unsaved changes on Quit. Save them, quit without (they come back next time as a
        recovered file), or stay. True = go ahead."""
        app = getattr(self.session, "app", None)
        if app is None or not app.unsaved():
            return True
        name = app.project.name
        if self.window.create_confirmation_dialog("Unsaved changes", f"Save the changes to {name} before quitting?"):
            try:
                app.save_project()
                return True
            except Exception as e:  # noqa: BLE001 - say so and stay open
                self.window.create_confirmation_dialog("Couldn't save", f"{name} wasn't saved: {e}")
                return False
        return bool(self.window.create_confirmation_dialog(
            "Quit without saving?", f"Quit without saving {name}? The changes come back as a recovered copy next time."))

    def on_closing(self) -> bool:
        """Close button: hide to the tray (lights keep running). Returns False to cancel the close."""
        if self.quitting or self.session is None:
            return True
        if self.tray is None:  # no tray: ask instead
            ok = bool(self.window.create_confirmation_dialog("Quit", "Stop the lights and quit 0.05 DMX Suite?"))
            return ok and self.unsaved_ok()
        self.window.hide()
        if not self.told_tray:
            self.told_tray = True
            try:
                self.tray.notify("Still running. Open or quit from the tray icon.", TITLE)
            except Exception:  # noqa: BLE001
                pass
        return False

    # ------------------------------------------------------------------ run

    def create(self) -> int:
        """Set up the window (and engine). Returns the exit code to use after the window closes."""
        port = self.args.port
        if self.guard_sim or not getattr(self.args, "sim", False):  # G5: one copy per laptop, decided first
            self.guard = self.make_guard()
            if not self.guard.acquire(getattr(self.args, "dms_path", None) or self.args.shows, port):
                self.second_copy(port)
                if self.other_silent:  # audit H2: say so, instead of closing with no window and no word
                    pid = (self.guard.holder or {}).get("pid")
                    self.window = self.webview.create_window(TITLE, html=error_page(
                        "DMX Suite is already open, but it isn't answering",
                        f"Another copy of 0.05 DMX Suite{f' (PID {pid})' if pid else ''} holds the lock and its window "
                        f"did not answer in {self.second_wait_s:.0f} seconds.",
                        "End <b>0.05 DMX Suite</b> in Task Manager (Ctrl + Shift + Esc), then open the app again."),
                        **WINDOW)
                    return 4
                return 0
            self.args.instance_lock = self.guard.state
        if running_ui(port):  # already open: hand it the show file (double-clicked), or another window on it
            dms = getattr(self.args, "dms_path", None)
            if dms is not None and hand_over(port, dms):
                time.sleep(3)  # it restarts on the file
            self.window = self.webview.create_window(TITLE, ui_url(port), **WINDOW)
            return 0
        try:
            self.session = self.start_session(self.args)
        except (ConfigError, yaml.YAMLError) as e:
            self.window = self.webview.create_window(TITLE, html=error_page("Show file problem", str(e)), **WINDOW)
            return 2
        except Exception as e:  # noqa: BLE001 - e.g. the UI port is taken by something else
            log.exception("start-up failed")
            self.window = self.webview.create_window(TITLE, html=error_page("Couldn't start", str(e)), **WINDOW)
            return 1
        self.port = self.session.web.port
        self.window = self.webview.create_window(TITLE, ui_url(self.session.web.port), js_api=Bridge(self), **WINDOW)
        self.window.events.closing += self.on_closing
        app = getattr(self.session, "app", None)
        if app is not None:  # v13: MIDI open_3d / Claude open_3d ask the shell
            app.open_3d_hook = lambda view="1": self.open_3d(view)
            app.front_hook = self.open  # G5: a second launch brings this window to the front
            if sys.platform == "win32" and getattr(sys, "frozen", False) and self.guard is not None:
                # the installed app only, not the simulator: the installer waits for this copy's instance lock to go
                app.updater.install_hook = self.update
                app.updater.check_later()
        self.tray = make_tray(self.open, self.blackout, self.is_blackout, self.quit)
        return 0

    def second_copy(self, port: int) -> bool:
        """G5: this is a second copy. Tell the running one (it comes to the front and says it's already open; another
        show file is only opened after a yes there), then quit without an engine, window or ports."""
        deadline = time.monotonic() + self.second_wait_s
        while not running_ui(port, timeout=0.5):  # the first copy may still be starting (19/12: 6 s apart)
            if time.monotonic() >= deadline:
                log.warning("instance: another copy holds the lock but its UI isn't answering on port %s", port)
                self.other_silent = True
                return False
            time.sleep(0.5)
        shows = getattr(self.args, "dms_path", None) or getattr(self.args, "shows_given", None)
        ok = tell_running(port, shows)
        log.info("instance: second launch handed to the running copy (%s)", "ok" if ok else "no answer")
        return ok

    def smoke(self, seconds: float) -> None:
        """Build check: wait (up to `seconds`, at least 30) for the page to be this app's UI and
        started, then quit. Says what it last saw, and any page errors, if it never got there."""
        js = ("(document.querySelector('meta[name=application-name]') || {}).content"
              " + (document.body.classList.contains('ready') ? ' ready' : ' not ready')")
        deadline = time.monotonic() + max(seconds, 30.0)
        time.sleep(min(seconds, 2.0))
        app = "not checked"
        while True:
            try:
                app = self.window.evaluate_js(js)
            except Exception as e:  # noqa: BLE001
                app = f"error: {e}"
            if app == "dmx-suite ready" or time.monotonic() >= deadline:
                break
            time.sleep(0.5)
        print(f"smoke test: page {app!r}", flush=True)
        if app != "dmx-suite ready":
            try:
                text = self.window.evaluate_js("document.body.innerText.slice(0, 400)")
                print(f"smoke test: page text {text!r}", flush=True)
            except Exception as e:  # noqa: BLE001
                print(f"smoke test: couldn't read the page: {e}", flush=True)
        self.smoke_ok = app == "dmx-suite ready"
        self.quit()

    def started(self) -> None:
        """v13: reopen the 3D window(s) with the app (a setting, default off), where they were."""
        from . import settings

        if self.session is None or not settings.view3d_reopen():
            return
        for view in (settings.load().get("view3d") or {}).get("windows") or {"1": {}}:
            if (settings.view3d_window(view) or {}).get("open", True):
                self.open_3d(view)

    def run(self) -> int:
        code = self.create()
        if self.window is None:  # G5: a second copy - nothing to show here
            return code
        if self.tray is not None:
            self.tray.run_detached()
        smoke = getattr(self.args, "smoke_test", None)
        self.smoke_ok = smoke is None
        # Windows takes the window icon from the exe (its icon parameter only accepts .ico)
        kw = {} if sys.platform == "win32" else {"icon": str(ICON)}
        try:
            if smoke is not None:
                self.webview.start(lambda: self.smoke(smoke), **kw)
            else:
                self.webview.start(self.started, **kw)
        finally:
            if self.tray is not None:
                self.tray.stop()
            if self.session is not None:
                self.session.stop()
            if self.guard is not None:
                self.guard.release()
        return code if self.smoke_ok else 3


def run_desktop(args: argparse.Namespace) -> int:
    from .cli import start_session

    if getattr(sys, "frozen", False) or sys.stdout is None:
        from .paths import log_dir

        log_to_file(log_dir())
    try:
        import webview
    except ImportError:
        print("the desktop app needs pywebview: pip install -e .[desktop]", file=sys.stderr)
        return 1
    return Desktop(args, webview, start_session).run()


def main(argv: list[str] | None = None) -> int:
    """Entry point for the windowed exe: opens the app (live) unless another command is given."""
    from .cli import main as cli_main

    argv = list(sys.argv[1:] if argv is None else argv)
    commands = {"app", "run", "check", "midi-ports", "midi-monitor", "mcp", "claude-setup", "addresses", "import-ofl",
                "export-ofl", "pack", "unpack", "update-check"}
    if not any(a in commands for a in argv):
        # global options (--shows X) go before the command, the rest (e.g. --sim) after it
        head = argv[:2] if argv[:1] == ["--shows"] else [a for a in argv[:1] if a.startswith("--shows=")]
        argv = head + ["app"] + argv[len(head):]
    return cli_main(argv)

