"""Browser UI + JSON API on the gig laptop. Standard library only, no internet needed.

Security (see access.py):
- The server listens on localhost only, unless phone/LAN access is on (which needs a PIN).
- On this computer the page gets in without a PIN, unless "ask for the PIN here too" is ticked.
- Other devices sign in with the PIN and get a session cookie that times out.
- Every change needs a token in a header: the page's own (per run, or per session), or Claude's.
- Claude's token works only from this computer and only for show edits, preview, haze and nodes,
  so Claude can't turn gig lock off or change access settings.
- The Host header must be localhost or an IP address, which blocks DNS-rebinding pages.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import secrets
import threading
import time
from dataclasses import asdict
from html import escape as html_escape
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import yaml

from .. import qr, settings
from ..access import Access, lan_addresses
from ..access import claude_token as default_claude_token
from ..app import App
from ..atomicio import write_atomic
from ..fixtures import ConfigError
from ..midi.named import device_profiles, load_device_profile
from ..paths import app_token_file
from ..setup import patch_report
from ..store import LockedError, StoreError
from .feed import HEARTBEAT_S, LiveFeed

log = logging.getLogger(__name__)

STATIC = Path(__file__).parent / "static"
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".jpg": "image/jpeg",
         ".jpeg": "image/jpeg",
         ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon",
         ".json": "application/json; charset=utf-8"}
DEFAULT_PORT = 8505
# what Claude's token may change (everything else is the people at the laptop's call)
MAX_UPLOAD = 20 * 1024 * 1024
CLAUDE_WRITES = ("/api/alerts",  # G11: set_alert_sound, mute_alert
                 "/api/store", "/api/preview", "/api/layout/positions", "/api/steps/edit", "/api/steps/view", "/api/steps/render",
                 "/api/routing/output", "/api/claude/haze",
                 "/api/haze/settings", "/api/haze/machine", "/api/devices/set",
                 "/api/nodes/assign", "/api/validate/scene", "/api/undo/claude", "/api/ride/check",
                 "/api/autopilot/check", "/api/generate",
                 "/api/test", "/api/cycle", "/api/faultfind", "/api/darkness", "/api/tempo",
                 "/api/kits",  # v5 / v6
                 "/api/drum",  # v11 DRUM mode: settings (a store edit, gig-locked), test hits
                 "/api/standby",  # v27 STANDBY key: on / off / slot (works under gig lock), settings (gig-locked)
                 "/api/autopilot/palette",  # v7 palette bank: play / leave out (a live control)
                 "/api/autopilot/look",  # v15 Looks: hold / exit a saved look (Claude: refused under gig lock)
                 "/api/autopilot/power",  # #104: start / stop the Autopilot (Claude: refused under gig lock)
                 "/api/autopilot/mode",  # G7: Drum mode, the Between look (Claude: refused under gig lock)
                 "/api/autopilot/fx",  # v8 FX settings (store edits; the gig lock applies)
                 "/api/autopilot/move_master",  # v22 Move FX master size (a live control, like the head trim)
                 "/api/follow",  # v9 D: the Follow target (refused under gig lock)
                 "/api/aim",  # v9: point calibrated heads at a spot in metres (refused under gig lock)
                 "/api/points/show",  # v26 B3: Test / Fine-tune / Starter set / migrate (refused under gig lock)
                 "/api/calibration",  # v9 calibration wizard (moves and lights heads; refused under gig lock)
                 "/api/curves", "/api/curves/match", "/api/fadetest",  # v10 intensity curves (refused under gig lock)
                 "/api/layout/look",  # v10 layout size / shape (a store edit)
                 "/api/autopilot/between_preview",  # v10: the Between songs builder's Preview (a preview)
                 "/api/palettes/moods",  # v12: palette moods (a store edit)
                 "/api/midi/seen",  # v12: MIDI Seen list tag / group / clear (refused under gig lock)
                 "/api/midi_out",  # v21: gear edits (refused under gig lock); send_midi_output (allowed)
                 "/api/midi/does",  # v15: what an input does (a store edit, refused under gig lock)
                 "/api/midi/raw",  # v26 A1: raw MIDI map entries (store edits, refused under gig lock)
                 "/api/view3d/place", "/api/view3d/prop", "/api/view3d/room",  # v13: 3D places (store edits)
                 "/api/view3d/open", "/api/view3d/snapshot",  # v13 F: open_3d / snapshot_3d (camera only)
                 "/api/autopilot/settings")  # v7: layer timing, between songs, darkness (a store edit)
SESSION_COOKIE = "dmx_session"
FRAMES_S = 0.1  # live frame feed (Monitor, address map): 10 a second


def _same(a: str, b: str) -> bool:
    return bool(a) and bool(b) and secrets.compare_digest(a.encode(), b.encode())


class ApiError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


# --------------------------------------------------------------------------- control commands


def _f(args: dict, key: str) -> float:
    try:
        return float(args[key])
    except (KeyError, TypeError, ValueError) as e:
        raise ApiError(400, f"{key} must be a number") from e


def control(app: App, cmd: str, a: dict[str, Any]) -> Any:
    if cmd == "rig":  # run another rig config, live
        return {"ok": True, "notes": app.switch_rig(str(a.get("name", "")))}
    e, c = app.engine, app.ctl
    if cmd == "master":
        e.toggle_master() if a.get("on") is None else e.set_master(bool(a["on"]))
    elif cmd == "drum":  # v11 DRUM mode (rule 2)
        ok = e.toggle_drum() if a.get("on") is None else e.set_drum(bool(a["on"]))
        if not ok:
            raise ApiError(409, "DRUM: this rig's profile has no drum flash (rule 2)")
        c.save()
    elif cmd == "blackout":
        e.toggle_blackout() if a.get("on") is None else e.set_blackout(bool(a["on"]))
    elif cmd == "grand":
        e.set_grand(_f(a, "level"))
    elif cmd == "sub":
        e.set_sub(a.get("kind", ""), _f(a, "level"))
    elif cmd == "flash_level":
        e.set_flash_level(_f(a, "level"))
    elif cmd == "haze":
        act = a.get("action")
        src = str(a.get("_source") or "ui")  # G4: who changed it (the haze log); Claude's route sets "claude"
        if act in ("off", "stop"):
            e.haze_stop(source=src)
        elif act in ("manual", "pulse"):
            e.haze_mode(act, source=src)
        elif act == "toggle_manual":
            e.haze_toggle_manual(source=src)
        elif act == "boost":
            if not e.haze_boost(True):
                raise ApiError(409, "boost refused (disabled or cooling down)")
        elif act == "release":
            e.haze_boost(False)
        elif act == "preset":
            try:
                e.haze_preset(str(a.get("preset", "")), source=src)
            except ValueError as err:
                raise ApiError(400, str(err)) from err
        elif act in ("toggle", "preset_next", "preset_prev", "more", "less", "pulse_now", "level",
                     "fan_level"):  # v12.1 Haze tab (G12: fan_level, level target "mode")
            try:
                if act == "toggle":
                    e.haze_call("toggle", source=src)
                elif act in ("preset_next", "preset_prev"):
                    e.haze_call("step_preset", 1 if act == "preset_next" else -1, source=src)
                elif act in ("more", "less"):
                    e.haze_call("nudge", 1 if act == "more" else -1, source=src)
                elif act == "pulse_now":
                    e.haze_call("pulse_now", source=src)
                elif act == "fan_level":
                    e.haze_call("set_fan_level", _f(a, "level"), source=src)
                else:
                    e.haze_call("set_level", _f(a, "level"), "mode" if a.get("target") == "mode" else "manual", source=src)
            except ValueError as err:
                raise ApiError(400, str(err)) from err
        else:
            raise ApiError(400, "haze action: off, manual, pulse, toggle, toggle_manual, boost, release, preset, "
                                "preset_next, preset_prev, more, less, pulse_now, level, fan_level")
    elif cmd == "show":
        c.select_show(a["show"], a.get("set"))
    elif cmd == "set":
        c.select_set(a["set"])
    elif cmd == "scene":
        c.select_scene(a["scene"])
    elif cmd == "look":
        c.select_look()
    elif cmd == "next":
        c.next_step()
    elif cmd == "setlist":
        c.load_setlist(a["setlist"], int(a.get("song", 0)))
    elif cmd == "setlist_send":  # v21: the setlist's "Send gear messages on song change" (a store edit)
        return {"ok": True, "backup": app.set_setlist_send(str(a["setlist"]), bool(a.get("on")))}
    elif cmd == "song":
        which = a.get("song", "next")
        {"next": c.next_song, "prev": c.prev_song}.get(which, lambda: c.go_song(int(which)))()
    elif cmd == "step":
        c.go_step(int(a["step"]))
    elif cmd == "steps":  # step scene playing (v3.2): next, back, go, speed, fade
        v = a.get("value")
        return {"result": c.step_scene(str(a.get("action", "next")), None if v is None else float(v))}
    elif cmd == "scene_step":  # play a step scene from one of its steps
        c.select_scene(a["scene"], int(a.get("step", 0)))
    elif cmd == "speed":
        c.set_speed(float(a["value"]))
    elif cmd in ("override", "busk"):  # Override panels ("busk" before v4)
        v = a.get("value")
        r = app.busk(str(a["panel"]), str(a["widget"]), bool(a.get("down", True)), None if v is None else float(v))
        return {"result": r, "warning": app.busk_warning}
    elif cmd == "release_all":
        app.release_all(float(a.get("fade_s", 0.5)))
    elif cmd == "tap":
        return {"bpm": c.tap()}
    elif cmd == "tempo":
        c.set_tempo(None if a.get("bpm") in (None, "off") else float(a["bpm"]))
    elif cmd == "find":
        e.find_fixture(a.get("fixture"))
    elif cmd == "chan":
        v = a.get("value")
        e.test_channel(int(a["channel"]), None if v is None else int(v), int(a.get("universe", 0)))
    elif cmd == "setup_off":
        e.clear_setup()
    elif cmd == "position":
        if a.get("release"):
            e.override_position(a["fixture"])
        else:
            e.override_position(a["fixture"], _f(a, "pan"), _f(a, "tilt"))
    elif cmd == "release_positions":  # H: all, or `heads` [ids]
        heads = a.get("heads")
        e.release_positions(None if not heads else [str(h) for h in heads], f"released by {a.get('by') or 'hand'}")
    elif cmd == "preview_end":
        e.end_preview()
    elif cmd == "flash_test":  # drum-flash check from the setup page
        e.flash(app.files.patch.resolve(a.get("fixtures", ["all"])), int(a.get("velocity", 127)))
    else:
        raise ApiError(400, f"unknown command {cmd!r}")
    return {"ok": True, "describe": c.describe()}


# --------------------------------------------------------------------------- handler


IDLE_TIMEOUT_S = 120.0
CSP = "frame-ancestors 'self'; object-src 'none'; base-uri 'self'"


def make_handler(app: App, token: str, access: Access, claude: str, on_lan: Any = None,
                 feed: LiveFeed | None = None, app_token: str = "") -> type[BaseHTTPRequestHandler]:
    live = feed or LiveFeed(app.snapshot)

    class Handler(BaseHTTPRequestHandler):
        server_version = "dmx-suite"
        protocol_version = "HTTP/1.1"
        # audit L8: a connection that says nothing for this long is closed (the live feeds set their own, shorter).
        # Each connection has a thread: with no limit, a phone that wandered off or a half-sent request kept its
        # thread for good.
        timeout = IDLE_TIMEOUT_S

        def log_message(self, fmt: str, *args: Any) -> None:  # quiet console
            log.debug("%s " + fmt, self.client_address[0], *args)

        # ---------------------------------------------------------------- auth helpers

        def _host_ok(self) -> bool:
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
            if host == "localhost":
                return True
            try:
                ipaddress.ip_address(host)
                return True
            except ValueError:
                return False  # a name we don't know: possible DNS rebinding

        def _local(self) -> bool:
            try:
                return ipaddress.ip_address(self.client_address[0]).is_loopback
            except ValueError:
                return False

        def _sid(self) -> str | None:
            c = SimpleCookie(self.headers.get("Cookie") or "")
            return c[SESSION_COOKIE].value if SESSION_COOKIE in c else None

        def _session(self) -> Any:
            return access.session(self._sid())

        def _is_claude(self) -> bool:
            return self._local() and _same(self.headers.get("X-DMX-Token") or "", claude)

        def _reader(self) -> str | None:
            """Who is reading: "ui", "claude" or nobody signed in."""
            if self._is_claude():
                return "claude"
            if self._local() and not access.pin_local:
                return "ui"
            return "ui" if self._session() else None

        def _writer(self) -> str | None:
            """Who is changing something: the page's token for this computer or session, or Claude's."""
            tok = self.headers.get("X-DMX-Token") or ""
            if self._is_claude():
                return "claude"
            if self._local() and not access.pin_local and _same(tok, token):
                return "ui"
            if self._local() and _same(tok, app_token):  # another copy of the app on this computer
                return "ui"
            s = self._session()
            return "ui" if s is not None and _same(tok, s.csrf) else None

        def _page_token(self) -> str:
            if self._local() and not access.pin_local:
                return token
            s = self._session()
            return s.csrf if s else ""

        # ---------------------------------------------------------------- responses

        def _send(self, status: int, body: bytes, ctype: str, extra: dict[str, str] | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            # audit L9: no other site can put the app's screens in a frame and steer taps onto them (the app
            # frames its own manual, so same origin is allowed), nor load plug-ins or re-base its links
            self.send_header("X-Frame-Options", "SAMEORIGIN")
            self.send_header("Content-Security-Policy", CSP)
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, data: Any) -> None:
            self._send(status, json.dumps(data, default=str).encode(), "application/json")

        def _error(self, status: int, msg: str) -> None:
            self._json(status, {"ok": False, "error": msg})

        def _length(self) -> int:
            """Content-Length, refused (400) if it isn't a whole number of bytes, 0 or more."""
            raw = self.headers.get("Content-Length") or 0
            try:
                n = int(raw)
            except ValueError:
                raise ApiError(400, "bad Content-Length") from None
            if n < 0:
                raise ApiError(400, "bad Content-Length")
            return n

        def _raw_body(self, limit: int) -> bytes:
            n = self._length()
            if n > limit:
                raise ApiError(413, "file too large")
            return self.rfile.read(n) if n else b""

        def _body(self) -> dict[str, Any]:
            n = self._length()
            if n > 1_000_000:
                raise ApiError(413, "request too large")
            if not n:
                return {}
            try:
                data = json.loads(self.rfile.read(n))
            except json.JSONDecodeError as e:
                raise ApiError(400, f"bad JSON: {e}") from e
            if not isinstance(data, dict):
                raise ApiError(400, "JSON object expected")
            return data

        # ---------------------------------------------------------------- dispatch

        def _note_client(self) -> None:
            """Local clients (the Claude MCP server) say who they are, for the status bar."""
            name = (self.headers.get("X-DMX-Client") or "").strip().lower()[:20]
            if name and self._local():
                call = (self.headers.get("X-DMX-Call") or "").strip()[:40] or None
                app.note_client(name, call)

        def _guarded(self, fn: Any) -> None:
            if not self._host_ok():
                return self._error(403, "unknown host")
            if not self._local() and not access.lan:
                return self._error(403, "phone/LAN access is off on the laptop")
            self._note_client()
            try:
                fn()
            except ApiError as e:
                self._error(e.status, str(e))
            except LockedError as e:
                self._error(423, str(e))
            except PermissionError as e:
                self._error(403, str(e))
            except (StoreError, ConfigError, ValueError, KeyError) as e:
                msg = f"missing {e}" if isinstance(e, KeyError) else str(e)
                self._error(400, msg)
            except ConnectionError:  # client went away (closed tab or window; Windows reports it as aborted)
                pass
            except Exception:  # never let a UI bug take the server down mid-gig
                log.exception("API error")
                self._error(500, "internal error (see the console)")

        def do_GET(self) -> None:
            self._guarded(self._get)

        def do_POST(self) -> None:
            self._guarded(lambda: self._write("POST"))

        def do_PUT(self) -> None:
            self._guarded(lambda: self._write("PUT"))

        def do_DELETE(self) -> None:
            self._guarded(lambda: self._write("DELETE"))

        def _get(self) -> None:
            url = urlparse(self.path)
            path = url.path
            if path.startswith("/static/"):  # the app's own files: no secrets, needed by the sign-in page
                f = (STATIC / path[len("/static/"):]).resolve()
                if not f.is_relative_to(STATIC.resolve()) or not f.is_file():
                    return self._error(404, "not found")
                return self._send(200, f.read_bytes(), TYPES.get(f.suffix, "application/octet-stream"))
            who = self._reader()
            if path in ("/", "/index.html", "/login"):
                page = "index.html" if who == "ui" and path != "/login" else "login.html"
                return self._page(page)
            if path == "/3d":  # v13: the 3D view's own page (pop-out window); behind the same sign-in
                return self._page("view3d.html" if who == "ui" else "login.html")
            if who is None:
                return self._error(401, "sign in with the PIN")
            if path == "/manual" or path.startswith("/manual/"):  # read-only: fine under gig lock
                return self._manual(path[len("/manual/"):] or "README.md")
            if who == "claude" and path.startswith("/api/access"):
                return self._error(403, "not available to Claude")
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            if path == "/api/access":
                return self._json(200, self._access_status())
            if path == "/api/ping":
                return self._json(200, {"ok": True, "gig_lock": app.gig_lock})
            if path == "/api/instance":  # G5 / G6: this copy's PID and show (the MCP follows it)
                return self._json(200, app.instance_view())
            if path == "/api/effects":
                return self._json(200, app.effects_catalogue())
            if path == "/api/settings":
                first, set_up = settings.first_run(), app.show_set_up()
                return self._json(200, {"settings": settings.load(), "themes": settings.themes(),
                                        "first_run": first, "show_set_up": set_up,
                                        "offer_wizard": first and not set_up})  # v26 A2 (#90)
            if path == "/api/update":  # check only, nothing installed
                return self._json(200, app.updater.check())
            if path == "/api/devices":
                return self._json(200, app.devices())
            if path == "/api/interfaces":  # setup wizard: what's plugged in
                from ..detect import interfaces

                return self._json(200, interfaces())
            if path == "/api/state":
                return self._json(200, app.snapshot())
            if path == "/api/layout":
                return self._json(200, app.layout_view())
            if path == "/api/routing":
                return self._json(200, app.routing())
            if path == "/api/faultfind":
                return self._json(200, app.fault_find("status"))
            if path == "/api/kits":  # v6: drum kits, the active one's live hits and unmapped notes
                return self._json(200, app.kit_view())
            if path == "/api/kits/export":
                return self._json(200, {"kit": q.get("kit", ""), "yaml": app.export_kit(q.get("kit", ""))})
            if path == "/api/drum":  # v11 Drum page
                return self._json(200, app.drum_view())
            if path == "/api/standby":  # v27: the STANDBY settings and state
                return self._json(200, {"config": app.standby_cfg().to_dict(), **app.standby_status()})
            if path == "/api/tempo":  # v6: beat clock status (+ tracker debug for the Input Monitor)
                return self._json(200, app.tempo_view(q.get("debug") == "1"))
            if path == "/api/outputs/check":  # v5: USB DMX (Open) checklist, run now
                return self._json(200, {"outputs": app.check_outputs()})
            if path == "/api/cycle":  # v5 break-method cycle test
                return self._json(200, {"cycle": app.cycle_view()})
            if path == "/api/test":  # v5 test pattern running (or null) and its start / stop log
                return self._json(200, {"test": app.engine.test_status(), "log": app.engine.test_log[-20:]})
            if path == "/api/devices/list":  # v4: devices plugged in, by USB identity / MIDI port name
                return self._json(200, app.devices_view())
            if path == "/api/monitor/status":  # v4 Monitor page: MIDI ports, rates, energy
                return self._json(200, app.monitor_status())
            if path == "/api/monitor/midi":
                ch = q.get("channel")
                return self._json(200, app.monitor_midi(q.get("dir", "in"), int(q.get("n", 200)), int(q.get("since", 0)),
                                                        q.get("port") or None, int(ch) if ch else None, q.get("type") or None,
                                                        q.get("unmapped") == "1"))
            if path == "/api/view3d/window":  # v13: a 3D window's saved state (this machine)
                return self._json(200, {"view": q.get("view", "1"), "state": settings.view3d_window(q.get("view", "1")),
                                        "reopen": settings.view3d_reopen()})
            if path == "/api/view3d/logo":  # v13: the kick drum's logo image (a file in the show folder)
                logo = app.kick_logo_path()
                if logo is None:
                    return self._error(404, "no kick logo")
                return self._send(200, logo.read_bytes(), TYPES.get(logo.suffix.lower(), "application/octet-stream"))
            if path == "/api/view3d":  # v13: the 3D window's static data (stage, room, places, types, props ...)
                return self._json(200, app.view3d_static(q.get("rig") or None))
            if path == "/api/midi_out":  # v21: MIDI out gear, messages, profiles (read-only)
                return self._json(200, app.midi_out_view())
            if path.startswith("/api/midi_out/profile/"):  # v21: export a profile file to share
                pid = path.rsplit("/", 1)[-1]
                prof = app.files.profiles.by_id.get(pid)
                if prof is None or prof.path is None:
                    raise ApiError(404, f"no profile {pid!r}")
                return self._json(200, {"id": pid, "file": f"{pid}.yaml", "text": prof.path.read_text(encoding="utf-8")})
            if path == "/api/midi/seen":  # v12: the MIDI Seen list (read-only, also under gig lock)
                ch = q.get("channel")
                return self._json(200, app.seen_view(q.get("device", ""), int(ch) if ch else None, q.get("type", ""),
                                                     q.get("group", ""), q.get("state", ""), q.get("sort", "last")))
            if path == "/api/monitor/channels":
                return self._json(200, app.channel_names(int(q.get("u", 0))))
            if path == "/api/frame":  # one look at what an interface sent (Monitor, Claude)
                return self._json(200, app.frame_view(int(q.get("u", 0)), q.get("out")))
            if path == "/api/frames3d":  # v13: every universe after the rule layer, for the 3D windows
                rate = int(q.get("rate", 20))
                return self._frames3d(rate if rate in (10, 20, 40) else 20)
            if path == "/api/events/frames":  # live frames, only while a page shows them
                return self._frames(int(q.get("u", 0)), q.get("out"))
            if path == "/api/catalogue":
                return self._json(200, app.catalogue())
            if path == "/api/events":
                return self._events(int(q.get("since", 0)))
            if path == "/api/midi":
                since = int(q.get("since", 0))
                return self._json(200, [asdict(e) for e in app.monitor.since(since)])
            if path == "/api/midi/map":
                return self._json(200, app.router.map.to_dict())
            if path == "/api/inputs":  # named inputs (v3), with where each is used
                ins = app.router.inputs
                input_rows = ins.summary()
                counts = app.input_counts()
                for row in input_rows:
                    ms = app.router.map.inputs_for(row["id"])
                    row["mapped"] = "; ".join(m.label() for m in ms) or None
                    row["does"] = app.input_does(row["id"])  # v15: the Does column
                    c = counts.get(row["id"]) or {}  # v16: tonight / all time / last heard / first seen
                    row["count_tonight"], row["count_total"] = c.get("count_tonight", 0), c.get("count_total", 0)
                    row["last_heard_s"] = round(time.time() - c["last"], 1) if c.get("last") else None
                    row["first_seen"] = c.get("first")
                devices = [{"id": d.id, "name": d.name, "port": d.port, "channel": d.channel, "inputs": d.inputs,
                            "layout": d.layout, "kit": d.kit}  # v16
                           for d in ins.devices.values()]
                from ..midi.does import items as does_items

                return self._json(200, {"devices": devices, "inputs": input_rows, "profiles": device_profiles(app.files.root),
                                        "colours": app.input_colours(),  # v12.1: Seen list group colours
                                        "loops": app.midi_loops(),  # #72: MIDI thru loops between nodes
                                        "does_items": does_items(),  # v15: everything an input can do
                                        "raw": app.raw_mappings_view()})  # v26 A1: unnamed MIDI map entries
            if path == "/api/heads/output":  # v22 pad readout: every moving head's output (after the rule layer)
                return self._json(200, {"heads": {f.id: app.head_output(f.id) for f in app.calibration.heads()}})
            if path == "/api/calibration":  # v9: the calibration wizard's state
                return self._json(200, app.calibration.status())
            if path == "/api/curves/match":  # v10: the match wizard's state
                return self._json(200, app.matcher.status())
            if path == "/api/fadetest":  # v10: the fade test's state
                return self._json(200, app.fade_test.status())
            if path == "/api/curves":  # v10: every type's curves
                return self._json(200, app.curves_view())
            if path == "/api/zones":  # v7: the running rig's exclusion zones and which heads are held at one
                return self._json(200, app.zones_view())
            if path == "/api/points/show":  # v26 B3: show-wide points, zones, safe park, migration report
                from ..showpoints import view as points_show_view

                # G10 (#100): points sharing one place get an offer to restore them from a backup where they were apart
                return self._json(200, {**points_show_view(app.engine.rig), "restore_places": app.store.point_places_backup()})
            if path == "/api/points":  # head points of the running rig, plus what each is used by
                rig = app.engine.rig
                from ..stagepoints import points_view

                sp = points_view(rig)  # v9: stage points (at) and the heads that aim from them
                return self._json(200, {"rig": app.names[0], "points": [
                    {"name": pt.name, "description": pt.description, "tags": pt.tags, "stage": pt.stage,
                     "at": sp[pt.name]["at"], "stage_heads": sorted(sp[pt.name]["stage_heads"]),
                     "heads": {f: {"pan": v[0], "tilt": v[1]} for f, v in {**pt.heads, **sp[pt.name]["stage_heads"]}.items()},
                     "missing": [f.id for f in rig.fixtures if f.type.has("pan") and not f.type.colour_only
                                 and f.id not in pt.heads and "*" not in pt.heads]} for pt in rig.points.values()],
                    "problems": rig.point_problems()})
            if path == "/api/alerts":
                return self._json(200, app.alerts_view())
            if path == "/api/claude":  # Connect to Claude (Setup page)
                if who == "claude":
                    raise ApiError(403, "not available to Claude")
                return self._json(200, app.claude_status(fresh=q.get("fresh") == "1"))
            if path == "/api/fx":  # FX banks for this rig (v3.3)
                return self._json(200, app.fx_catalogue())
            if path == "/api/presets":  # presets (v3.5): starters + the show's own
                return self._json(200, {k: {"name": v["name"], "tags": v["tags"], "pick": v["pick"], "builtin": v["builtin"]}
                                        for k, v in (app.files.presets or {}).items()})
            if path == "/api/review":  # look review: every look the rig can do, with ratings
                return self._json(200, app.review_looks(q.get("mood") or None, q.get("bank") or None, q.get("palette") or None,
                                                        int(q.get("offset", 0)), int(q.get("limit", 40))))
            if path == "/api/autopilot":  # status and the decision log (v3.4)
                n = int(q.get("n", 50))
                from ..autopilot import DEFAULTS as AP_DEFAULTS

                return self._json(200, {"status": {**app.autopilot.status(app.engine.clock()), **app.standby_status(),  # v27
                                                   "held_heads": app.engine.held_view()},  # H
                                        "log": app.autopilot.log_since(n),
                                        "priority": app.priority(), "config": app.autopilot.cfg,
                                        "head_trim": app.trim_status(),  # v14
                                        "move_master": app.master_status(),  # v22
                                        "defaults": {k: AP_DEFAULTS[k] for k in ("walk_on", "walk_off")}
                                        | {"look": AP_DEFAULTS["between"]["look"]},
                                        "darkness": app.darkness.status(),
                                        "crossfade": app.crossfade_status(app.engine.clock())})
            if path == "/api/kelvin":
                from ..colourtheory import KELVIN_PRESETS, hex_of, kelvin

                return self._json(200, [{"name": n, "kelvin": k, "hex": hex_of(kelvin(k))} for n, k in KELVIN_PRESETS])
            if path.startswith("/api/palette/export/"):
                return self._json(200, app.store.export_palette(path.rsplit("/", 1)[1]))
            if path.startswith("/api/colours/used/"):
                return self._json(200, {"used": app.store.colour_users(path.rsplit("/", 1)[1])})
            if path.startswith("/api/points/used/"):
                return self._json(200, {"used": app.store.point_users(path.rsplit("/", 1)[1])})
            if path.startswith("/api/groups/used/"):  # v7: who names a group (Fixtures › Groups)
                return self._json(200, {"used": app.store.group_users(path.rsplit("/", 1)[1])})
            if path.startswith("/api/inputs/used/"):
                return self._json(200, {"used": app.store.input_users(path.rsplit("/", 1)[1])})
            if path == "/api/addresses":
                rows, notes = patch_report(app.files.patch, app.engine.rig)
                return self._json(200, {"rows": [asdict(r) for r in rows], "notes": notes})
            if path == "/api/backups":
                return self._json(200, app.store.backups())
            if path == "/api/undo":
                return self._json(200, app.store.history())
            if path == "/api/project":
                return self._json(200, self._project_info())
            if path == "/api/project/download":
                return self._download()
            if path.startswith("/api/ofl/export/"):
                return self._ofl_export(path.rsplit("/", 1)[1])
            if path.startswith("/api/store/"):
                parts = path.split("/")[3:]
                if len(parts) == 1:
                    kind = parts[0]
                    if kind in ("palettes", "fixtures", "panels"):
                        return self._json(200, app.store.read(kind))
                    return self._json(200, app.store.names(kind))
                if len(parts) == 2:
                    return self._json(200, app.store.read(parts[0], parts[1]))
            return self._error(404, "not found")

        def _page(self, name: str) -> None:
            key, meta = settings.theme()
            html = (STATIC / name).read_text(encoding="utf-8")
            density = settings.load().get("density")
            density = density if density in settings.DENSITIES else "compact"
            for k, v in (("__TOKEN__", self._page_token()), ("__THEME__", key), ("__DENSITY__", density),
                         ("__APP_NAME__", html_escape(meta["app_name"]))):
                html = html.replace(k, v)
            self._send(200, html.encode(), TYPES[".html"])

        def _manual(self, name: str) -> None:
            from .. import manual

            f = manual.page_path(name)
            if f is None:
                return self._error(404, "no such manual page")
            strings = json.loads((STATIC / "i18n" / "en.json").read_text(encoding="utf-8"))
            html = manual.page(name, f.read_text(encoding="utf-8"), settings.theme()[0],
                               title=strings["info.manual"], back=strings["info.contents"])
            self._send(200, html.encode(), TYPES[".html"])

        def _access_status(self) -> dict[str, Any]:
            port = int(self.server.server_address[1])  # type: ignore[index]
            urls = [f"http://{ip}:{port}/" for ip in lan_addresses()]
            out = {**access.status(), "local": self._local(), "port": port, "urls": urls, "qr": None}
            if access.lan and urls:
                out["qr"] = qr.svg(urls[0])
            return out

        def _access_change(self, b: dict) -> dict[str, Any]:
            if not self._local():
                raise PermissionError("access settings can only be changed on the laptop")
            action = b.get("action")
            was = access.lan
            if action == "set_pin":
                access.set_pin(b.get("pin"), b.get("old"))
            elif action == "clear_pin":
                access.clear_pin(b.get("old"))
            elif action == "configure":
                access.configure(b.get("lan"), b.get("pin_local"), b.get("session_hours"))
            else:
                raise ApiError(400, "unknown access action")
            if access.lan != was and on_lan is not None:
                on_lan(access.lan)  # listen on the network, or localhost only (after this reply)
            return {"ok": True, **self._access_status()}

        # ---------------------------------------------------------------- Open Fixture Library

        def _ofl_import(self, b: dict) -> dict[str, Any]:
            """An OFL fixture JSON (picked in the browser) as a fixture type, not saved yet."""
            from ..ofl import ofl_to_type

            data = b.get("json")
            if isinstance(data, str):
                try:
                    data = json.loads(data)
                except json.JSONDecodeError as e:
                    raise ApiError(400, f"not an Open Fixture Library file (JSON): {e}") from e
            if not isinstance(data, dict):
                raise ApiError(400, "not an Open Fixture Library file")
            modes = [m.get("name") for m in data.get("modes") or [] if isinstance(m, dict)]
            mode = b.get("mode") or (modes[0] if len(modes) == 1 else None)
            if mode is None:
                return {"ok": True, "modes": modes, "entry": None}
            entry, warnings = ofl_to_type(data, mode, b.get("key") or None, b.get("kind") or None)
            return {"ok": True, "modes": modes, "entry": entry, "warnings": warnings}

        def _ofl_export(self, key: str) -> None:
            from ..ofl import type_to_ofl

            types = app.store.read("fixtures").get("types") or {}
            if key not in types:
                return self._error(404, f"no fixture type {key!r}")
            data = type_to_ofl(key, types[key], time.strftime("%Y-%m-%d"))
            self._send(200, json.dumps(data, indent=2).encode(), "application/json",
                       {"Content-Disposition": f'attachment; filename="{key}.json"'})

        # ---------------------------------------------------------------- .dms show files

        def _project_info(self) -> dict[str, Any]:
            return {"project": app.project_info(), "folder": str(app.files.root),
                    "recent": settings.load().get("recent", []), "local": self._local()}

        def _switch(self, target: Path, b: dict | None = None) -> dict[str, Any]:
            """Restart the app on another show file (the lights go dark for a moment). v7 Manual save:
            unsaved changes are saved first (`save`) or left (`discard`), else refused with 409."""
            from ..package import read_manifest

            app.require_unlocked("opening another show file")
            b = b or {}
            app.flush_pack()  # v24 (#73): a waiting auto-save first
            if app.unsaved():
                if b.get("save"):
                    try:
                        app.save_project()
                    except OSError as e:  # e.g. the file held by another program: say so, not "not allowed" (403)
                        raise ApiError(409, f"couldn't save {app.project.name} first: {e}") from e
                elif not b.get("discard"):
                    raise ApiError(409, f"unsaved changes in {app.project.name}: save them first or open without saving")
            read_manifest(target)  # refuse a bad or newer file before stopping anything
            settings.add_recent(str(target))
            if app.on_restart is None:
                raise ApiError(409, "this copy of the app can't switch show files; restart it with the file")
            app.on_restart(target)
            return {"ok": True, "restarting": True, "file": str(target)}

        def _instance(self, action: str, b: dict) -> dict[str, Any]:
            """G5: `second` (another copy was launched: front + notice + maybe 'Switch to <file>?'), `switch` (the
            answer: yes opens the file, no keeps this one), `close_other` (the held-port alert, confirmed)."""
            if not self._local():
                raise PermissionError("only on the laptop")
            if action == "second":
                return {"ok": True, **app.second_launch(b.get("shows"))}
            if action == "switch":
                sw = app.instance_switch_answer(bool(b.get("yes")))
                if sw is None:
                    return {"ok": True, "switched": False}
                return {**self._switch(Path(sw["file"]), b), "switched": True}
            if action == "close_other":
                return {"ok": True, **app.close_other_copy(int(b["pid"]), bool(b.get("confirm")))}
            raise ApiError(404, f"unknown instance action {action!r}")

        def _update(self, b: dict) -> dict[str, Any]:
            """Install the update that was found (the page has asked). `save`: save the show just before closing."""
            if not self._local():
                raise PermissionError("only on the laptop")
            save = bool(b.get("save"))
            if app.unsaved() and not (save or b.get("discard")):
                raise ApiError(409, f"unsaved changes in {app.project.name}: save them first")
            app.updater.install(lambda: app.save_project() if save and app.unsaved() else None)
            return {"ok": True}

        def _project(self, action: str, b: dict) -> dict[str, Any]:
            from ..package import DmsError, create, is_dms, pack
            from ..paths import bundled_shows

            if not self._local():
                raise PermissionError("open and save show files on the laptop (phones can download and upload)")
            if action == "save":  # v7 Save / Ctrl+S
                try:
                    app.save_project()
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
                except OSError as e:
                    raise ApiError(409, f"couldn't save {app.project.name}: {e}") from e
                return {"ok": True, **self._project_info()}
            raw = str(b.get("path") or "").strip()
            if not raw:
                raise ApiError(400, "no file picked")
            target = Path(raw).expanduser()
            if not target.is_absolute():
                raise ApiError(400, "give the full path of the show file")
            if not is_dms(target):
                target = target.with_suffix(".dms")
            if action == "open":
                if not target.exists():
                    raise ApiError(404, f"no show file {target}")
                return self._switch(target, b)
            if action == "new":
                app.require_unlocked("starting a new show file")
                if app.unsaved() and not (b.get("save") or b.get("discard")):
                    raise ApiError(409, f"unsaved changes in {app.project.name}: save them first or open without saving")
                create(target, bundled_shows())
                return self._switch(target, b)
            if action == "save_as":
                if target.exists() and not b.get("overwrite"):
                    raise ApiError(409, f"{target.name} already exists")
                if app.project is not None:
                    app.project.save_as(target)
                else:  # a plain show folder: save it as a .dms and carry on with that
                    pack(app.files.root, target)
                    settings.add_recent(str(target))
                    return {"ok": True, "saved": str(target), "restart_to_use": True, **self._project_info()}
                settings.add_recent(str(target))
                return {"ok": True, "saved": str(target), **self._project_info()}
            raise DmsError(f"unknown show file action {action!r}")

        def _download(self) -> None:
            import tempfile

            from ..package import pack

            name = app.project.name if app.project else f"{app.files.root.name}.dms"
            with tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / "show.dms"
                pack(app.files.root, out)
                data = out.read_bytes()
            safe = "".join(c for c in name if c.isalnum() or c in " ._-()") or "show.dms"
            self._send(200, data, "application/octet-stream",
                       {"Content-Disposition": f'attachment; filename="{safe}"'})

        def _upload(self) -> dict[str, Any]:
            """A .dms from a phone or browser: kept next to the open show file (or show folder), then opened."""
            import tempfile

            from ..package import is_dms, unpack

            data = self._raw_body(MAX_UPLOAD)
            name = Path(parse_qs(urlparse(self.path).query).get("name", ["upload.dms"])[0]).name
            name = "".join(c for c in name if c.isalnum() or c in " ._-()").strip() or "upload.dms"
            if not is_dms(name):
                name += ".dms"
            with tempfile.TemporaryDirectory() as tmp:  # check it fully before keeping it
                f = Path(tmp) / "check.dms"
                f.write_bytes(data)
                unpack(f, Path(tmp) / "shows")
            folder = app.project.dms.parent if app.project else app.files.root.parent
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / name
            n = 2
            while target.exists():
                target = folder / f"{Path(name).stem} ({n}).dms"
                n += 1
            target.write_bytes(data)
            return self._switch(target)

        def _login(self, b: dict) -> None:
            try:
                sid, _ = access.login(self.client_address[0], b.get("pin"))
            except PermissionError as e:
                return self._error(429 if "wait" in str(e) else 401, str(e))
            cookie = f"{SESSION_COOKIE}={sid}; Path=/; HttpOnly; SameSite=Strict; Max-Age={7 * 24 * 3600}"
            self._send(200, json.dumps({"ok": True}).encode(), "application/json", {"Set-Cookie": cookie})

        def _logout(self) -> None:
            access.logout(self._sid())
            self._send(200, json.dumps({"ok": True}).encode(), "application/json",
                       {"Set-Cookie": f"{SESSION_COOKIE}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"})

        def _events(self, since: int) -> None:
            """Server-sent events: state 10 times a second, plus new MIDI monitor lines."""
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            self.connection.settimeout(5.0)  # a phone that stops reading can't hold this thread forever
            seq = since
            sid = id(self)
            app.screens[sid] = {"ip": self.client_address[0], "local": self._local(), "since": time.time()}
            try:
                self._stream(seq)
            finally:
                app.screens.pop(sid, None)

        def _frames(self, universe: int, out: str | None) -> None:
            """Server-sent events: one interface's frame on one universe, 10 times a second."""
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            self.connection.settimeout(5.0)
            local, sid = self._local(), self._sid()
            last = None
            quiet = time.monotonic()
            while not app_stopping.is_set() and not live.stopped:
                if not local and (not access.lan or access.session(sid, touch=False) is None):
                    return
                body = json.dumps(app.frame_view(universe, out), default=str)
                if body != last or time.monotonic() - quiet > HEARTBEAT_S:
                    self.wfile.write(f"data: {body}\n\n".encode())
                    self.wfile.flush()
                    last, quiet = body, time.monotonic()
                time.sleep(FRAMES_S)

        def _frames3d(self, rate: int) -> None:
            """v13 Part C: server-sent events for a 3D window - {t, seq, u: {universe: base64}, + live state} on
            change at `rate` a second at most, at once on a drum hit; requests for the window (snapshot) ride along."""
            import base64

            hub = app.frames3d
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            self.connection.settimeout(5.0)
            local, sid = self._local(), self._sid()
            period = 1.0 / rate
            hub.attach()
            try:
                seen = urgent_sent = -1
                cmd_seen = hub.cmd_seq
                last_send = quiet = 0.0
                while not app_stopping.is_set() and not live.stopped:
                    if not local and (not access.lan or access.session(sid, touch=False) is None):
                        return
                    seq, urgent, frames, at = hub.wait(seen, 0.5)
                    cmds = hub.commands_after(cmd_seen)
                    now = time.monotonic()
                    fresh = seq != seen
                    if fresh and urgent <= urgent_sent and now - last_send < period and not cmds:
                        time.sleep(max(0.0, period - (now - last_send)))  # capped: the latest frame after the gap
                        continue
                    if fresh or cmds:
                        body = {"t": at, "seq": seq, "u": {str(u): base64.b64encode(f).decode() for u, f in frames.items()},
                                **app.view3d_live()}
                        if cmds:
                            body["cmds"] = cmds
                            cmd_seen = cmds[-1]["id"]
                        self.wfile.write(f"data: {json.dumps(body, default=str)}\n\n".encode())
                        self.wfile.flush()
                        seen, urgent_sent, last_send, quiet = seq, max(urgent, urgent_sent), now, now
                    elif now - quiet > 0.5:  # a comment now and then: a closed window is noticed within a second
                        self.wfile.write(b": ping\n\n")
                        self.wfile.flush()
                        quiet = now
            finally:
                hub.detach()

        def _stream(self, seq: int) -> None:
            """Send the shared state when it changes, new MIDI monitor lines, else a heartbeat."""
            local, sid = self._local(), self._sid()
            seen, quiet = -1, time.monotonic()
            while not app_stopping.is_set() and not live.stopped:
                if not local and (not access.lan or access.session(sid, touch=False) is None):
                    return
                version, state = live.wait(seen, live.tick_s * 2)
                midi = [asdict(e) for e in app.monitor.since(seq)]
                for m in midi:  # v12.1: the Seen list group colour on the MIDI page's monitor too
                    m["colour"] = app.seen_colour(m["port"], m["type"], m["channel"], m["number"])
                parts = []
                if version != seen:
                    parts.append(f'"state": {state}')
                    seen = version
                if midi:
                    seq = midi[-1]["seq"]
                    parts.append(f'"midi": {json.dumps(midi, default=str)}')
                if not parts:
                    if time.monotonic() - quiet < HEARTBEAT_S:
                        continue
                    parts.append('"beat": 1')
                quiet = time.monotonic()
                self.wfile.write(("data: {" + ", ".join(parts) + "}\n\n").encode())
                self.wfile.flush()

        def _write(self, method: str) -> None:
            path = urlparse(self.path).path
            if path == "/api/login" and method == "POST":
                return self._login(self._body())
            if path == "/api/logout" and method == "POST":
                return self._logout()
            who = self._writer()
            if who is None:
                return self._error(401, "missing or wrong X-DMX-Token (sign in again)")
            if who == "claude" and not path.startswith(CLAUDE_WRITES):
                return self._error(403, "not available to Claude")
            if path == "/api/project/upload" and method == "POST":
                return self._json(200, self._upload())
            body = self._body()
            with app.store.acting(who):  # undo remembers who made each change
                return self._dispatch(method, path, body)

        def _fx_settings(self, b: dict) -> dict[str, Any]:
            """v8: one FX tile's settings. action: get | save | reset | priority | duplicate | delete | moods | preview."""
            a = str(b.get("action", "get"))
            item = str(b.get("item", ""))
            pal = b.get("palette")
            if a == "get":
                return app.palette_item(str(pal)) if pal else app.fx_item(item)
            if a == "save":
                ov = b.get("overrides")
                if not isinstance(ov, dict):
                    raise ValueError("save needs overrides {priority, darkness, moods, min_s, max_s, params, name}")
                return app.save_palette_settings(str(pal), ov) if pal else app.save_fx(item, ov)
            if a == "reset":
                return app.save_palette_settings(str(pal), None) if pal else app.save_fx(item, None)
            if a == "priority":
                p = b.get("priority")
                return app.set_fx_priority(str(pal) if pal else item, None if p is None else int(p), palette=bool(pal))
            if a == "size":  # v22: master (Use master) or metres; items: several (Set all to Master)
                return app.set_fx_size(b.get("items") or item, b.get("size"))
            if a == "duplicate":
                return app.duplicate_fx(item, b.get("name"))
            if a == "delete":
                return app.delete_fx(item)
            if a == "moods":  # v22: the L / M / H letters on Move / Colour FX tiles (one or more FX)
                items = b.get("items") or ([item] if item else [])
                return app.set_fx_moods(items, b.get("moods") or [])
            if a == "preview":
                msg = app.preview_fx(item or None, str(pal) if pal else None, float(b.get("seconds", 10)))
                return {"ok": True, "message": msg}
            raise ValueError("action: get, save, reset, priority, size, duplicate, delete, moods or preview")

        def _dispatch(self, method: str, path: str, body: dict) -> None:
            if method == "POST" and path.startswith("/api/autopilot/"):  # v4 names for the Ride page's routes
                rest = path[len("/api/autopilot/"):]
                path = "/api/ride" if rest == "play" else f"/api/ride/{rest}"
            if path == "/api/access" and method == "POST":
                return self._json(200, self._access_change(body))
            if path == "/api/starter" and method == "POST":
                return self._json(200, {"ok": True, **app.make_starter(bool(body.get("overwrite")))})
            if path == "/api/ofl/import" and method == "POST":
                return self._json(200, self._ofl_import(body))
            if path.startswith("/api/project/") and method == "POST":
                return self._json(200, self._project(path.rsplit("/", 1)[1], body))
            if path == "/api/update/install" and method == "POST":
                return self._json(200, self._update(body))
            if path.startswith("/api/instance/") and method == "POST":  # G5: second launch, switch prompt, other copy
                return self._json(200, self._instance(path.rsplit("/", 1)[1], body))
            if path in ("/api/undo", "/api/redo", "/api/undo/claude") and method == "POST":
                if path == "/api/redo":
                    done = app.store.redo()
                else:
                    done = app.store.undo("claude" if path.endswith("/claude") else None)
                return self._json(200, {"ok": True, "change": done, "notes": app.reload(), **app.store.history()})
            if path == "/api/aim" and method == "POST":  # v9: calibrated heads to a spot in metres (refused under gig lock)
                from ..stagepoints import aim_at

                t = body.get("fixture") or body.get("fixtures") or "all"
                return self._json(200, {"ok": True, **aim_at(app, [t] if isinstance(t, str) else list(t),
                                                              float(body["x"]), float(body["y"]), float(body.get("z", 0)))})
            if path == "/api/points/show" and method == "POST":  # v26 B3: the Points & zones tab's actions
                from .. import showpoints as spm

                a = str(body.get("action", ""))
                if a == "test":
                    return self._json(200, {"ok": True, **spm.test_point(app, str(body["id"]))})
                if a == "fine":
                    return self._json(200, {"ok": True, **spm.nudge_fine(app, str(body["id"]), str(body["head"]),
                                                                        float(body.get("pan", 0)), float(body.get("tilt", 0)))})
                if a == "starter":
                    return self._json(200, {"ok": True, **spm.add_starter(app)})
                if a == "preview":  # v26.1: preview beams while a marker is dragged (nothing moves)
                    return self._json(200, {"ok": True, "aims": spm.preview_aims(app.engine.rig, body["at"])})
                if a in ("migrate", "migrate_preview"):
                    r = app.store.migrate_points(app.names[0], dry_run=a == "migrate_preview")
                    if r.get("ran"):
                        app.reload()
                    return self._json(200, {"ok": True, **r})
                if a == "release":  # H: held heads go back to the show / Autopilot (a live control: fine under gig lock)
                    heads = body.get("heads")
                    gone = app.engine.release_positions([str(h) for h in heads] if heads else None,
                                                        "released by " + ("claude" if self._is_claude() else "hand"))
                    return self._json(200, {"ok": True, "released": gone})
                if a == "restore_places":  # G10 (#100): Restore places from backup <id>
                    bid = app.store.restore_point_places(str(body.get("backup") or "") or None)
                    app.reload()
                    return self._json(200, {"ok": True, "backup": bid})
                raise ApiError(400, "points action: test, fine, starter, preview, migrate, migrate_preview, release or "
                                    "restore_places")
            if path == "/api/follow" and method == "POST":  # v9 D: the Follow Move FX's live target (metres)
                from ..stagepoints import set_follow

                at = None if body.get("clear") else (body["x"], body["y"], body.get("z", 0))
                return self._json(200, {"ok": True, **set_follow(app, at)})
            if path == "/api/calibration" and method == "POST":  # v9 calibration wizard (refused under gig lock)
                return self._json(200, app.calibration.action(body))
            if path == "/api/curves/match" and method == "POST":  # v10 match wizard (refused under gig lock)
                return self._json(200, app.matcher.action(body))
            if path == "/api/fadetest" and method == "POST":  # v10 fade test (refused under gig lock)
                return self._json(200, app.fade_test.action(body))
            if path == "/api/layout/look" and method == "POST":  # v10: layout size / shape (a store edit: gig lock)
                return self._json(200, app.set_fixture_look(body.get("fixture") or body.get("fixtures"), body.get("type"),
                                                            body.get("size"), body.get("cell", body.get("shape"))))
            if path == "/api/curves" and method == "POST":  # v10: set a curve / minimum on (store edits: gig lock)
                if body.get("action") == "set_min_on":
                    return self._json(200, app.set_min_on(str(body["type"]), body["value"]))
                return self._json(200, app.set_curve(str(body["type"]), str(body.get("which", "output")),
                                                     body.get("curve", body.get("points")), str(body.get("scope", "type")),
                                                     body.get("rig") or None))
            if path == "/api/control" and method == "POST":
                return self._json(200, control(app, body.get("cmd", ""), body))
            if path == "/api/validate/scene" and method == "POST":  # read-only check, allowed under gig lock
                return self._json(200, app.validate_scene(body.get("data")))
            if path == "/api/settings" and method == "POST":  # this laptop's settings (theme)
                try:
                    return self._json(200, {"ok": True, "settings": settings.save(body)})
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
            if path == "/api/giglock" and method == "POST":
                app.set_gig_lock(bool(body.get("on")))
                return self._json(200, {"ok": True, "gig_lock": app.gig_lock})
            if path == "/api/layout" and method == "PUT":
                bid = (app.save_layout(body.get("layout") or {}, body["centre"]) if "centre" in body
                       else app.save_layout(body.get("layout") or {}))
                return self._json(200, {"ok": True, "backup": bid})
            if path == "/api/midi_out" and method == "POST":  # v21: gear / messages / Learn / profiles (sends allowed
                try:                                           # under gig lock; every edit refused)
                    if self._is_claude():  # undo and Monitor › MIDI out say it was Claude
                        body = {**body, "who": "claude"}
                        if body.get("action") == "send":
                            body["why"] = "from Claude"
                    return self._json(200, app.midi_out_action(body))
                except (ValueError, ConfigError) as e:
                    raise ApiError(400, str(e)) from e
            if path == "/api/midi/send_test" and method == "POST":  # v18: Send MIDI editor Test (gig-locked)
                try:
                    return self._json(200, {"ok": True, "warnings": app.midi_test_parts(body.get("messages"))})
                except (ValueError, ConfigError) as e:
                    raise ApiError(400, str(e)) from e
            if path == "/api/override/midi_test" and method == "POST":  # v10: Override editor Test (gig-locked)
                sent = app.midi_test(body.get("midi"), bool(body.get("fader")))
                return self._json(200, {"ok": True, "port": sent})
            if path == "/api/monitor/send" and method == "POST":  # MIDI test send (gig-locked)
                sent = app.midi_send(str(body.get("port", "")), str(body.get("type", "note_on")), int(body.get("channel", 1)),
                                     int(body.get("number", 60)), int(body.get("value", 100)))
                return self._json(200, {"ok": True, "port": sent})
            if path == "/api/devices/replace" and method == "POST":  # mid-gig recovery: allowed under gig lock
                r = app.replace_device(str(body.get("missing", "")), str(body.get("use", "")))
                return self._json(200, {"ok": True, **r})
            if path == "/api/devices/set" and method == "POST":
                uni = body.get("universe")
                r = app.set_device(str(body.get("id", "")), body.get("alias"), None if uni in (None, "") else int(uni),
                                   body.get("driver") or None, bool(body.get("use", True)), body.get("din_out") or None)
                return self._json(200, {"ok": True, **r})
            if path == "/api/yaml/dump" and method == "POST":  # v4 step editor: the YAML side panel
                from ..yamlio import plain_dump

                return self._json(200, {"text": plain_dump(body.get("data"))})
            if path == "/api/yaml/load" and method == "POST":
                try:
                    data = yaml.safe_load(str(body.get("text", "")))
                except yaml.YAMLError as e:
                    raise ApiError(400, f"not valid YAML: {e}") from e
                if not isinstance(data, dict):
                    raise ApiError(400, "a scene is a mapping (name, type, steps ...)")
                return self._json(200, {"data": data})
            if path == "/api/steps/render" and method == "POST":  # v26: the step editor's stage view (nothing sent)
                try:  # a scene still being written: no drawing, no error (the check pins it to its step)
                    return self._json(200, {"ok": True, **app.step_render(body.get("scene") or {}, int(body.get("index", 0)))})
                except (ValueError, KeyError, TypeError) as e:
                    return self._json(200, {"ok": False, "error": str(e)})
            if path == "/api/steps/view" and method == "POST":  # v4 step editor: set vs tracked per light
                return self._json(200, app.step_view(body.get("scene") or {}, int(body.get("index", 0))))
            if path == "/api/steps/edit" and method == "POST":  # one step of a saved step scene (Claude, editor)
                return self._json(200, {"ok": True, **app.edit_step(str(body.get("op")), str(body.get("scene")), body)})
            if path == "/api/haze/machine" and method == "POST":  # G1: the haze machine's type / 1ch or 2ch
                try:
                    return self._json(200, app.haze_machine(body.get("fixture") or None, body.get("type") or None,
                                                            body.get("mode") or None))
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
            if path == "/api/haze/settings" and method == "POST":  # Haze settings panel (and Claude, saving)
                r = app.haze_settings(body.get("changes") or {}, bool(body.get("save")),
                                      "claude" if self._is_claude() else "ui")
                return self._json(200, {"ok": True, **r})
            if path == "/api/view3d/window" and method == "POST":  # v13: camera / overlays / place (camera only: any time)
                if body.get("reopen") is not None:
                    settings.view3d_reopen(bool(body["reopen"]))
                st = settings.save_view3d_window(str(body.get("view", "1")), body.get("state") or {})
                return self._json(200, {"state": st})
            if path == "/api/view3d/open" and method == "POST":  # v13 F: MCP open_3d (allowed under gig lock)
                return self._json(200, {"message": app.open_3d(str(body.get("view", "1")), str(body.get("camera", "")))})
            if path == "/api/view3d/snapshot" and method == "POST":  # v13 F: MCP snapshot_3d (an open window draws it)
                import base64 as _b64

                try:
                    png = app.snapshot_3d(str(body.get("camera", "")), int(body.get("width", 1280)), int(body.get("height", 720)))
                except ValueError as e:
                    raise ApiError(409, str(e)) from e
                return self._json(200, {"png": _b64.b64encode(png).decode()})
            if path == "/api/view3d/snapshot_result" and method == "POST":  # the 3D window's answer
                return self._json(200, {"ok": app.snapshot_3d_result(int(body.get("id", 0)), str(body.get("png", "")))})
            if path == "/api/ride/power" and method == "POST":  # #104: Claude starts / stops the Autopilot
                if self._is_claude():
                    app.require_unlocked("Claude starting or stopping the Autopilot")
                if not isinstance(body.get("on"), bool):
                    raise ApiError(400, "on: true or false")
                res = app.ride_action("autopilot", {"state": "on" if body["on"] else "off"})
                return self._json(200, {"ok": True, "result": res, "on": bool(app.autopilot.st.on)})
            if path == "/api/ride/mode" and method == "POST":  # G7: Drum mode / the Between look (Claude: not under gig lock)
                if self._is_claude():
                    app.require_unlocked("Claude changing Drum mode or the between-songs look")
                said: list[str] = []
                if "drum_mode" in body:
                    said.append(app.set_drum_mode(None if body["drum_mode"] is None else bool(body["drum_mode"])))
                if "between_look" in body:
                    v = body["between_look"]
                    try:
                        said.append(app.autopilot.between_look(None if v is None else bool(v), app.engine.clock()))
                    except ValueError as e:
                        raise ApiError(409, str(e)) from e
                if not said:
                    raise ApiError(400, "give drum_mode and / or between_look")
                return self._json(200, {"ok": True, "result": "; ".join(said), "drum_mode": app.autopilot.drum_mode,
                                        "between": bool(app.autopilot.st.between)})
            if path == "/api/ride/look" and method == "POST":  # v15 Looks for Claude (the page uses /api/autopilot/action)
                if self._is_claude():
                    app.require_unlocked("Claude holding or exiting a look")
                try:
                    key, hold = str(body.get("look") or ""), str(body.get("hold") or "")
                    if key == "exit":
                        res = app.exit_look()
                    elif key:
                        res = app.hold_look(key, hold or None)
                    else:
                        app.autopilot.set_hold_mode(hold)
                        res = f"hold until {hold}"
                    return self._json(200, {"ok": True, "result": res})
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
            if path == "/api/ride/move_master" and method == "POST":  # v22 /api/autopilot/move_master (works under gig lock)
                try:
                    return self._json(200, app.set_move_master(body.get("size_m"), body.get("default_throw_m"),
                                                               body.get("midi_range_m")))
                except ConfigError as e:
                    raise ApiError(400, str(e)) from e
            if path == "/api/ride/trim" and method == "POST":  # v14 /api/autopilot/trim: head trim (works under gig lock)
                num = lambda k: None if body.get(k) is None else float(body[k])  # noqa: E731
                return self._json(200, app.set_head_trim(num("width"), num("throw")))
            if path == "/api/view3d/select" and method == "POST":  # v13: the selection shared by the 3D and main windows
                return self._json(200, app.view3d_select(list(body.get("ids") or []), str(body.get("by", "")),
                                                         bool(body.get("focus"))))
            if path == "/api/view3d/place" and method == "POST":  # v13: 3D places (refused under gig lock)
                return self._json(200, app.set_place3d(body.get("positions") or {}, bool(body.get("confirm")),
                                                       body.get("rig") or None))
            if path == "/api/view3d/prop" and method == "POST":
                if body.get("delete"):
                    return self._json(200, app.delete_prop(str(body["delete"]), body.get("rig") or None))
                return self._json(200, app.save_prop(body.get("prop") or {}, body.get("rig") or None))
            if path == "/api/view3d/room" and method == "POST":
                return self._json(200, app.set_room(body.get("changes") or {}, body.get("rig") or None))
            if path == "/api/haze/preset" and method == "POST":  # v12.1: Save current as / Update preset (a store edit)
                return self._json(200, app.haze_save_preset(str(body.get("name", "")), bool(body.get("update"))))
            if path == "/api/haze/revert" and method == "POST":
                return self._json(200, {"ok": True, **app.haze_revert()})
            if path == "/api/haze/test" and method == "POST":
                span = app.haze_test(str(body.get("mode", "")))
                return self._json(200, {"ok": True, "seconds": span})
            if path == "/api/test/run" and method == "POST":  # v5 test pattern (gig lock: keep-alive only)
                return self._json(200, {"ok": True, "test": app.run_test(body, "claude" if self._is_claude() else "ui")})
            if path == "/api/outputs/latency" and method == "POST":  # set via D2XX, after the UI asked
                return self._json(200, {"ok": True, **app.set_output_latency(int(body.get("output", -1)),
                                                                             int(body.get("ms", 1)))})
            if path == "/api/kits" and method == "POST":  # v6: drum kit edits (store: gig-locked, backed up)
                act, kid = str(body.get("action", "")), str(body.get("kit", ""))
                if act == "save":
                    return self._json(200, {"ok": True, **app.save_kit(kid, body.get("data") or {}, bool(body.get("activate")))})
                if act == "piece":
                    return self._json(200, {"ok": True, **app.set_kit_piece(kid, str(body.get("piece", "")),
                                                                            str(body.get("zone", "head") or ""),
                                                                            body.get("changes") or {}, bool(body.get("remove")))})
                if act == "active":
                    return self._json(200, {"ok": True, **app.set_active_kit(kid)})
                if act == "new":
                    return self._json(200, {"ok": True, **app.new_kit(kid, str(body.get("template", "gm")))})
                if act == "import":
                    return self._json(200, {"ok": True, **app.import_kit(str(body.get("yaml", "")), kid or None,
                                                                         bool(body.get("activate")))})
                if act == "learn":
                    return self._json(200, {"ok": True, "learning": app.kit_learn(kid, str(body.get("piece", "")),
                                                                                  str(body.get("zone", "head")),
                                                                                  bool(body.get("add")))})
                if act == "learn_cancel":  # v12 7.2
                    return self._json(200, {"ok": True, "learning": app.kit_learn_cancel()})
                raise ApiError(400, "kits action: save, piece, active, new, import, learn, learn_cancel")
            if path == "/api/midi/seen" and method == "POST":  # v12: tag / group / clear (refused under gig lock)
                act = str(body.get("action", ""))
                if act == "tag":  # name / role, map (an action for the new input), group
                    return self._json(200, app.seen_tag(str(body.get("id", "")), str(body.get("name", "")),
                                                        str(body.get("role", "")), str(body.get("map") or ""),
                                                        str(body.get("group", ""))))
                if act == "group":
                    return self._json(200, app.seen_set_group(list(body.get("ids") or []), body.get("group") or None))
                if act == "save_group":
                    return self._json(200, app.save_midi_group(str(body.get("group", "")), str(body.get("name", "")),
                                                               str(body.get("colour", "")), body.get("rules"), body.get("mute")))
                if act == "delete_group":
                    return self._json(200, app.delete_midi_group(str(body.get("group", ""))))
                if act == "clear":
                    return self._json(200, app.seen_clear(str(body.get("what", "row")), body.get("id"), body.get("group")))
                if act == "add":  # v15: Heard, not named yet › Add (name, device, does)
                    return self._json(200, app.seen_add(str(body.get("id", "")), str(body.get("name", "")),
                                                        str(body.get("device", "")), body.get("does") or []))
                if act == "ignore":
                    return self._json(200, app.seen_ignore(str(body.get("id", ""))))
                if act == "add_many":  # v16: Add ticked to <device>, or a row dropped on a card
                    try:
                        return self._json(200, {"ok": True, "added": app.seen_add_many(list(body.get("rows") or []),
                                                                                       str(body.get("device", "")))})
                    except ValueError as e:
                        raise ApiError(400, str(e)) from e
                raise ApiError(400, "Seen list action: tag, group, save_group, delete_group, clear, add, ignore")
            if path == "/api/midi/counts" and method == "POST":  # v16 Reset counts (allowed under gig lock)
                return self._json(200, {"ok": True, **app.reset_counts()})
            if path == "/api/midi/listen" and method == "POST":  # v16 Listen for new (refused under gig lock)
                try:
                    return self._json(200, {"ok": True, **app.listen(None if body.get("stop") else str(body.get("device", "")))})
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
            if path == "/api/midi/test_input" and method == "POST":  # v16 Test (refused under gig lock)
                try:
                    return self._json(200, {"ok": True, "result": app.test_input(str(body.get("input", "")))})
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
            if path == "/api/midi/raw" and method == "POST":  # v26 A1: raw mapping Delete / Edit / Convert (gig-locked)
                try:
                    return self._json(200, app.edit_raw_mapping(str(body.get("action", "")), body.get("key") or {},
                                                                body.get("fixtures")))
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
            if path == "/api/midi/does" and method == "POST":  # v15: the Does column (refused under gig lock)
                try:
                    bid = app.set_input_does(str(body.get("input", "")), body.get("does") or [])
                    return self._json(200, {"ok": True, "backup": bid})
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
            if path == "/api/standby" and method == "POST":  # v27: STANDBY on / off / slot, settings
                act = str(body.get("action", "set"))
                try:
                    if act == "set":  # a performance control: also for Claude, also under gig lock (like DRUM)
                        on = body.get("on")
                        slot = body.get("slot")
                        res = app.set_standby(None if on is None else bool(on), None if slot is None else int(slot),
                                              by="claude" if self._is_claude() else "ui")
                        return self._json(200, {"ok": True, "result": res, **app.standby_status()})
                    if act == "slot":  # the quick menu / MIDI rule: same slot again = off
                        return self._json(200, {"ok": True, "result": app.standby_slot(int(body.get("slot", 0))),
                                                **app.standby_status()})
                    if act == "settings":  # a store edit: refused under gig lock
                        return self._json(200, {"ok": True, **app.save_standby(body.get("settings") or {})})
                except (TypeError, ValueError, ConfigError) as e:
                    raise ApiError(400, str(e)) from e
                raise ApiError(400, "standby action: set, slot or settings")
            if path == "/api/drum" and method == "POST":  # v11: DRUM on / off, settings, test hits
                act = str(body.get("action", ""))
                try:
                    if act == "set":
                        ok = app.engine.set_drum(bool(body.get("on")))
                        if not ok:
                            raise ApiError(409, "DRUM: this rig's profile has no drum flash (rule 2)")
                        app.ctl.save()
                        return self._json(200, {"ok": True, **app.drum_view()})
                    if act == "settings":
                        return self._json(200, {"ok": True, **app.save_drum(body.get("settings") or {})})
                    if act == "hit":
                        note = body.get("note")
                        res = app.drum_hit(body.get("input"), int(body.get("velocity", 110)),
                                           None if note is None else int(note), body.get("channel"))
                        return self._json(200, {"ok": True, "result": res})
                except (ValueError, ConfigError) as e:
                    raise ApiError(400, str(e)) from e
                raise ApiError(400, "drum action: set, settings or hit")
            if path == "/api/tempo" and method == "POST":  # v6: tap, source, tracker settings
                act = str(body.get("action", ""))
                if act == "tap":
                    bpm = app.ctl.tap()
                    return self._json(200, {"ok": True, "bpm": bpm, **app.tempo_view()})
                if act == "source":
                    return self._json(200, {"ok": True, **app.set_tempo_source(str(body.get("source", "")),
                                                                               bool(body.get("save")))})
                if act == "params":
                    return self._json(200, {"ok": True, **app.set_tempo_params(body.get("params") or {},
                                                                               bool(body.get("save")))})
                raise ApiError(400, "tempo action: tap, source or params")
            if path == "/api/darkness" and method == "POST":  # v6 live Darkness (slider / Claude); gig lock allows it
                src = "claude" if self._is_claude() else str(body.get("source") or "slider")
                try:
                    if any(k in body for k in ("mode", "min", "max", "time_at_max", "hold_s")):  # v7 Auto
                        app.set_darkness_auto(body.get("mode"), body.get("min"), body.get("max"), body.get("time_at_max"),
                                              body.get("hold_s"), src)
                    if "value" in body or not any(k in body for k in ("mode", "min", "max", "time_at_max", "hold_s")):
                        return self._json(200, {"ok": True, **app.set_darkness(float(body.get("value", 0)), src)})
                    return self._json(200, {"ok": True, **app.darkness.status()})
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
            if path == "/api/darkness/set" and method == "POST":  # a set's stored darkness (saved to the rig)
                v = body.get("value")
                if isinstance(v, dict):  # v7: {mode, value, min, max, time_at_max, hold_s}
                    val: Any = v
                else:
                    val = None if v in (None, "") else float(v)
                try:
                    return self._json(200, {"ok": True, **app.set_set_darkness(str(body.get("set", "")), val)})
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
            if path == "/api/faultfind" and method == "POST":  # v5 "Rig not responding" wizard
                return self._json(200, app.fault_find(str(body.get("action", "status")), str(body.get("answer", "")),
                                                      body.get("fixture") or None, "claude" if self._is_claude() else "ui"))
            if path == "/api/cycle/start" and method == "POST":
                return self._json(200, {"ok": True, "cycle": app.start_cycle(int(body.get("output", -1)),
                                                                            "claude" if self._is_claude() else "ui")})
            if path in ("/api/cycle/skip", "/api/cycle/back") and method == "POST":  # v12 7.2
                return self._json(200, {"ok": True, "cycle": app.cycle_nav(path.rsplit("/", 1)[1])})
            if path == "/api/cycle/confirm" and method == "POST":  # "Lights responded"
                return self._json(200, {"ok": True, "cycle": app.cycle_confirm()})
            if path == "/api/cycle/save" and method == "POST":  # a step named afterwards (Claude, from chat)
                return self._json(200, {"ok": True, "saved": app.save_cycle_step(int(body.get("output", -1)),
                                                                                  int(body.get("step", 0)))})
            if path == "/api/test/stop" and method == "POST":  # always allowed
                return self._json(200, {"ok": True, "stopped": app.stop_test(str(body.get("why") or "stopped"))})
            if path == "/api/routing/output" and method == "POST":
                r = app.set_output(int(body.get("index", -1)), body.get("set") or {})
                return self._json(200, {"ok": True, **r})
            if path == "/api/layout/positions" and method == "POST":  # some lights (Claude: set_layout)
                bid = app.set_positions(body.get("positions") or {})
                return self._json(200, {"ok": True, "backup": bid})
            if path == "/api/claude/haze" and method == "POST":
                app.require_unlocked("changing haze")
                return self._json(200, control(app, "haze", {**body, "_source": "claude"}))
            if path == "/api/preview" and method == "POST":
                scene = body.get("scene") or body.get("scene_data")
                if not isinstance(scene, (str, dict)):
                    raise ApiError(400, "preview needs a scene name or scene data")
                step, start = body.get("step"), body.get("play_from")
                dk = body.get("darkness")
                msg = app.preview_scene(scene, float(body.get("seconds", 10)), None if step is None else int(step),
                                        None if start is None else int(start), None if dk in (None, "") else float(dk))
                return self._json(200, {"ok": True, "message": msg})
            if path in ("/api/claude/connect", "/api/claude/disconnect") and method == "POST":
                if not self._local():  # it changes this computer's Claude settings: only from this computer
                    raise ApiError(403, "connect Claude from the laptop itself")
                try:
                    return self._json(200, app.claude_connect(path.endswith("/connect")))
                except (OSError, ValueError) as e:
                    raise ApiError(400, f"couldn't change the Claude settings: {e}") from e
            if path == "/api/alerts" and method == "POST":  # banners: dismiss, minimise, snooze, mute, quiet
                ac, a = app.alert_center, str(body.get("action", ""))
                try:
                    if a == "dismiss":
                        ac.dismiss(str(body["id"]))
                    elif a == "minimise":
                        ac.minimise(str(body["id"]))
                    elif a == "snooze":
                        ac.snooze(str(body["id"]), str(body.get("for", "10min")))
                    elif a == "mute":
                        ac.mute(str(body["id"]), bool(body.get("on", True)))
                    elif a == "quiet":
                        ac.set_quiet(bool(body.get("on", True)))
                    elif a == "sound":  # G11: off / critical / all (works under gig lock)
                        ac.set_sound(str(body.get("sound", "")))
                    elif a == "sound_toggle":  # G11
                        ac.toggle_mute()
                    elif a == "ignore":  # G11: an unnamed / unknown device never alerts
                        ac.ignore(str(body["id"]), bool(body.get("on", True)))
                    elif a == "mute_device":  # G11: Claude's mute_alert {device, on}
                        ac.mute(ac.find(str(body.get("device", ""))), bool(body.get("on", True)))
                    else:
                        raise ApiError(400, "alerts action: dismiss, minimise, snooze, mute, mute_device, quiet, sound, "
                                            "sound_toggle or ignore")
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
                return self._json(200, {"ok": True, **app.alerts_view()})
            if path == "/api/ride" and method == "POST":  # play a Ride look: FX + palette + ride settings (v3.3)
                try:
                    return self._json(200, app.ride_play(body.get("pick") or {}, body.get("fade_s")))
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
            if path == "/api/ride/settings" and method == "POST":  # v7 Autopilot settings, saved to the rig
                try:
                    return self._json(200, {"ok": True, **app.save_autopilot(body.get("changes") or {})})
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
            if path == "/api/ride/between_preview" and method == "POST":  # v10: Between songs builder, 10 s
                look = body.get("look")
                try:
                    msg = app.preview_between(str(body.get("which") or "between"), look if isinstance(look, dict) else None,
                                              float(body.get("seconds", 10)))
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
                return self._json(200, {"ok": True, "message": msg})
            if path == "/api/palettes/moods" and method == "POST":  # v12: low / mid / high per palette (a store edit)
                return self._json(200, app.set_palette_moods(body.get("palettes") or body.get("palette") or [],
                                                             body.get("moods") or []))
            if path == "/api/ride/palette" and method == "POST":  # v7 palette bank: play now and/or leave out
                try:
                    pal = str(body.get("palette", ""))
                    out: dict[str, Any] = {"ok": True}
                    if body.get("excluded") is not None:
                        out.update(app.exclude_palette(pal, bool(body["excluded"])))
                    if body.get("play"):
                        out["message"] = app.ride_action("autopilot_palette", {"palette": pal})
                    return self._json(200, out)
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
            if path == "/api/ride/fx" and method == "POST":  # v8 FX settings panel (long-press a tile)
                try:
                    return self._json(200, self._fx_settings(body))
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
            if path == "/api/ride/exclude" and method == "POST":  # leave an FX type out of the autopilot (v4.1)
                try:
                    return self._json(200, app.exclude_fx(str(body.get("item", "")), bool(body.get("excluded", True))))
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
            if path == "/api/ride/action" and method == "POST":  # Ride page controls (v3.4)
                try:
                    a = str(body.get("action", ""))
                    params = {k: v for k, v in body.items() if k not in ("action", "level")}
                    lvl = body.get("level")
                    result = app.ride_action(a, params, None if lvl is None else float(lvl))
                    return self._json(200, {"ok": True, "result": result})
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
            if path == "/api/generate" and method == "POST":  # generator (v3.5): writes through the store
                try:
                    return self._json(200, app.generate(str(body.get("kind", "scenes")), body))
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
            if method == "POST" and path in ("/api/capture", "/api/ride/reroll", "/api/ride/more", "/api/rate",
                                             "/api/preset/play"):
                try:
                    if path == "/api/capture":
                        pick = body.get("pick")
                        return self._json(200, {"ok": True, "backup": app.capture_look(str(body["key"]), body.get("name"),
                                                                                       pick if isinstance(pick, dict) else None)})
                    if path == "/api/ride/reroll":
                        return self._json(200, app.reroll(list(body.get("locks") or []), body.get("mood"), body.get("seed")))
                    if path == "/api/ride/more":
                        return self._json(200, {"picks": app.more_like_this(int(body.get("n", 4)), body.get("seed"))})
                    if path == "/api/rate":
                        return self._json(200, {"ok": True, "backup": app.rate_look(body.get("key") or body.get("pick") or {},
                                                                                   int(body.get("value", 0)))})
                    return self._json(200, app.play_preset(str(body["preset"])))
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
            if path == "/api/ride/learn" and method == "POST":  # MIDI learn a Ride control, saved when learned
                return self._json(200, {"ok": True, "message": app.learn_and_save(str(body["action"]), body.get("params") or {})})
            if path == "/api/flashfx" and method == "POST":
                try:
                    lm = body.get("length_ms")
                    msg = app.flash_fx(str(body.get("fx", "")), bool(body.get("down", True)), body.get("colour"),
                                       str(body.get("side", "left")), None if lm is None else int(lm))
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
                return self._json(200, {"ok": True, "result": msg})
            if path == "/api/ride/check" and method == "POST":  # a pick as a scene + quality notes, nothing played
                from ..fxbanks import Pick

                pick = Pick.from_dict(body.get("pick") or {})
                ar = app.rig_auto()
                bad = [x for x in (pick.move, pick.colour) if x and ar.item(x) is None]
                if bad:
                    raise ApiError(400, f"unknown FX item(s): {', '.join(bad)}")
                _, scene = app.compose(pick)
                return self._json(200, {"issues": app.quality().combo_issues(pick, str(body.get("mood", "mid"))),
                                        "scene": scene})
            if path == "/api/steps/capture" and method == "POST":  # read only: the lights as a step's `set`
                try:
                    return self._json(200, {"set": app.capture_step(list(body.get("fixtures") or []))})
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
            if path == "/api/colour/preview" and method == "POST":  # read-only: what each light makes of a colour
                return self._json(200, app.colour_preview(body.get("colour"), list(body.get("fixtures") or [])))
            if path == "/api/colour/generate" and method == "POST":
                from ..colourtheory import generate, hex_of
                from ..look import parse_colour

                base = parse_colour(body.get("base", "#ff0000"), "base colour")
                return self._json(200, {"colours": [hex_of(c) for c in generate(base, str(body.get("scheme", "analogous")),
                                                                                   int(body.get("count", 4)))]})
            if path == "/api/palette/preview" and method == "POST":
                msg = app.palette_preview(str(body["palette"]), str(body.get("mode", "static")), float(body.get("seconds", 10)))
                return self._json(200, {"ok": True, "message": msg})
            if path.startswith("/api/midi/") and method == "POST":
                return self._json(200, self._midi(path.rsplit("/", 1)[1], body))
            if path.startswith("/api/nodes/") and method == "POST":
                return self._json(200, self._nodes(path.rsplit("/", 1)[1], body))
            if path.startswith("/api/store"):
                return self._json(200, self._store(method, path.split("/")[3:], body))
            return self._error(404, "not found")

        def _midi(self, action: str, b: dict) -> dict:
            r, m = app.router, app.monitor
            if action == "learn":
                app.require_unlocked("MIDI learn")
                r.learn(b["action"], b.get("params") or {})
                return {"ok": True, "learning": b["action"]}
            if action == "cancel":
                r.cancel_learn()
            elif action == "pause":
                m.paused = bool(b.get("on", not m.paused))
            elif action == "clear":
                m.clear()
            elif action == "remove":
                app.require_unlocked("removing a mapping")
                if b["type"] == "osc":
                    r.map.remove(("osc", 0, 0, b["address"]))
                elif b["type"] == "input":
                    r.map.remove(("input", 0, 0, b["input"]))
                else:
                    r.map.remove((b["type"], int(b["channel"]), int(b["number"]), b.get("port") or ""))
            elif action == "save":  # validated and backed up like every other edit, with learned inputs
                bid = app.save_midi_map()
                return {"ok": True, "saved": str(app.files.midimap_path.name), "backup": bid}
            elif action == "learn_input":
                return {"ok": True, "message": app.learn_input(str(b["input"]), b.get("device"), bool(b.get("add")))}
            elif action == "calibrate":
                return app.calibrate(str(b["input"]), str(b.get("level", "normal")), str(b.get("step", "start")))
            else:
                raise ApiError(404, "unknown MIDI action")
            return {"ok": True}

        def _nodes(self, action: str, b: dict) -> dict:
            from ..node.protocol import AckCode, parse_mac

            if action == "assign":  # waits for the node's heartbeat to confirm it
                return app.assign_node(str(b["mac"]), int(b.get("universe", 0)), str(b["name"]))
            if action == "replace":
                return app.replace_node(str(b["old"]), str(b["new"]))
            if action == "midi_out":  # v19: laptop MIDI out to the nodes on / off (per rig)
                return {"ok": True, **app.set_node_midi_out(bool(b.get("on")))}
            if action == "forget":  # v19: off the rig file and the node list
                return {"ok": True, **app.forget_node(str(b["mac"]))}
            if action == "channel":
                return app.set_radio_channel(int(b["channel"]))
            if action == "setup":  # push the fallback looks and channel again
                app.require_unlocked("node set-up")
                return {"ok": True, **app.setup_node(app.node_driver())}
            link = app.node_link()
            if action == "identify":
                code = link.identify(parse_mac(b["mac"]), int(b.get("seconds", 5)))
            else:
                raise ApiError(404, "unknown node action")
            if code != AckCode.OK:
                raise ApiError(502, f"node answered {code.name if code is not None else 'nothing'}")
            return {"ok": True}

        def _store(self, method: str, parts: list[str], b: dict) -> dict:
            s = app.store
            done: list[str] = []  # v26 A1: what a change also took out (MIDI map entries), shown with the result
            if parts == ["restore"] and method == "POST":
                bid = s.restore(b["backup"], b["file"])
            elif parts == ["fixture"] and method == "POST":
                bid = s.put_fixture(b["entry"])
            elif parts == ["fixture", "remove"] and method == "POST":
                bid, done = s.remove_fixture_report(str(b.get("id", "")))
            elif parts == ["patch"] and method == "PUT":
                bid = s.put_patch(b.get("fixtures"))
            elif parts == ["input"] and method == "POST":  # named inputs (v3)
                a = str(b.get("action", "put"))
                if a == "put":
                    bid = s.put_input(str(b["device"]), str(b["name"]), b.get("value") or {}, b.get("device_info"))
                elif a == "rename":
                    bid = s.rename_input(str(b["name"]), str(b["new_name"]))
                elif a == "delete":
                    bid = s.delete_input(str(b["name"]))
                else:
                    raise ApiError(400, "input action: put, rename or delete")
            elif parts == ["colour"] and method == "POST" and b.get("action") == "rename":  # named colours (v3)
                bid = s.rename_colour(str(b["name"]), str(b["new_name"]))
            elif parts == ["palette"] and method == "POST":
                a = str(b.get("action", ""))
                if a == "rename":
                    bid = s.rename_palette(str(b["name"]), str(b["new_name"]))
                elif a == "import":
                    bid = s.import_palette(b.get("data") or {}, bool(b.get("overwrite")))
                else:
                    raise ApiError(400, "palette action: rename or import")
            elif parts == ["zone"] and method == "POST":  # v7 head exclusion zones
                a = str(b.get("action", "put"))
                rig = str(b.get("rig") or app.names[0])
                scope = str(b.get("scope") or "head")
                if a == "put":
                    bid = s.put_head_zone(rig, str(b["head"]), b.get("zone") or {}, scope, b.get("old_name"))
                elif a == "delete":
                    bid = s.delete_head_zone(rig, str(b["head"]), str(b["name"]), scope)
                elif a == "set":  # v10 zone editor: whole lists per head (auto-save, undo / redo)
                    bid = s.set_head_zones(rig, b.get("zones"), str(b.get("note") or ""))
                else:
                    raise ApiError(400, "zone action: put, delete or set")
            elif parts == ["head_limits"] and method == "POST":  # v8: the Heads page's limit sliders
                bid = s.put_head_limits(str(b.get("rig") or app.names[0]), str(b["fixture"]), b.get("pan"), b.get("tilt"))
            elif parts == ["point"] and method == "POST":  # head position points (v3)
                a = str(b.get("action", "put"))
                rig = str(b.get("rig") or app.names[0])
                if a in ("put", "store"):
                    bid = s.put_point(rig, str(b["name"]), b.get("value") or {}, merge=a == "store")
                elif a == "rename":
                    bid = s.rename_point(str(b["name"]), str(b["new_name"]))
                elif a == "delete":
                    bid = s.delete_point(rig, str(b["name"]))
                elif a in ("convert", "from_beam"):  # v9 stage points (the running rig's calibration)
                    from ..stagepoints import convert_point, point_from_beam

                    res = (convert_point(app, str(b["name"])) if a == "convert"
                           else point_from_beam(app, str(b["name"]), str(b["fixture"]), float(b.get("height", 0))))
                    return {"ok": True, **res}
                else:
                    raise ApiError(400, "point action: put, store, rename, delete, convert or from_beam")
            elif parts == ["preset"] and method == "POST":  # presets (v3.5)
                try:
                    if b.get("action", "put") == "delete":
                        bid = app.delete_preset(str(b["id"]))
                    else:
                        bid = app.save_preset(str(b["id"]), b.get("name"), b.get("tags"), b.get("pick"))
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
            elif parts == ["auto"] and method == "POST":  # classification overrides for the running rig (v3.3)
                rig_name = str(b.get("rig") or app.names[0])
                data = s.read("rig", rig_name)
                auto = {k: v for k, v in (("classes", b.get("classes") or {}), ("exclude", b.get("exclude") or [])) if v}
                if auto:
                    data["auto"] = auto
                else:
                    data.pop("auto", None)
                bid = s.put("rig", rig_name, data, f"auto show lights on rig {rig_name}")
            elif parts == ["device"] and method == "POST":
                a = str(b.get("action", "put"))
                if a == "put":
                    bid = s.put_device(str(b["device"]), b.get("value") or {})
                elif a == "update":  # name / port / channel / layout, keeping the inputs
                    bid = s.update_device(str(b["device"]), b.get("value") or {})
                elif a == "delete":
                    bid = s.delete_device(str(b["device"]))
                elif a == "load":  # a device profile (shipped or the show's devices/ folder)
                    bid = s.put_device(str(b.get("as") or b["profile"]), load_device_profile(app.files.root, str(b["profile"])))
                elif a == "export":
                    bid = s.export_device(str(b["device"]))
                else:
                    raise ApiError(400, "device action: put, update, delete, load or export")
            elif parts == ["group"] and method == "POST":
                bid = s.edit_group(str(b.get("action", "")), str(b.get("name", "")), b.get("fixtures"), b.get("new_name"))
            elif len(parts) == 3 and parts[0] in ("palettes", "fixtures") and method in ("PUT", "DELETE"):
                bid = s.put_entry(parts[0], parts[1], parts[2], None if method == "DELETE" else b.get("value"))
            elif parts == ["panels"] and method == "PUT":
                bid = s.put("panels", "", b.get("data"))
            elif len(parts) == 2 and method == "PUT":
                bid = s.put(parts[0], parts[1], b.get("data"))
            elif parts == ["rig_rename"] and method == "POST":  # v15 Rig settings: Rename (the running rig follows)
                try:
                    bid = app.rename_rig(str(b["old"]), str(b["new"]))
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
            elif len(parts) == 2 and parts[0] == "rig" and method == "DELETE":  # v15: never the running rig
                try:
                    bid = app.delete_rig(parts[1])
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
            elif len(parts) == 2 and method == "DELETE":
                bid = s.delete(parts[0], parts[1])
            elif len(parts) == 3 and parts[2] == "duplicate" and method == "POST":
                bid = s.duplicate(parts[0], parts[1], b["to"])
            else:
                raise ApiError(404, "unknown store request")
            notes = done + app.reload()
            return {"ok": True, "backup": bid, "notes": notes}

    return Handler


app_stopping = threading.Event()


class WebServer:
    """`host=None` (the app) follows the access settings: localhost, or every network when phone/LAN
    access is on, switching over when it's turned on or off. A fixed host (tests) stays put."""

    def __init__(self, app: App, host: str | None = None, port: int = DEFAULT_PORT, token: str | None = None,
                 claude_token: str | None = None, access: Access | None = None) -> None:
        self.access = access or Access()
        self.token = token or secrets.token_urlsafe(24)  # the page's, new each run
        self.claude_token = claude_token or default_claude_token()
        self.follow = host is None
        self.host = self._wanted() if host is None else host
        self.app = app
        self.feed = LiveFeed(app.snapshot)  # one snapshot a tick, shared by every screen
        app.monitor.listeners.append(self.feed.request_poke)  # v16: MIDI lines go out as they come (capped)
        self.app_token = secrets.token_urlsafe(24)  # for a second launch of the app on this computer
        self.handler = make_handler(app, self.token, self.access, self.claude_token, self.lan_changed, self.feed,
                                    self.app_token)
        self.httpd = self._serve(self.host, port)
        self.thread: threading.Thread | None = None
        self._swap = threading.Lock()

    def _wanted(self) -> str:
        return "0.0.0.0" if self.access.lan else "127.0.0.1"

    def _serve(self, host: str, port: int) -> ThreadingHTTPServer:
        httpd = ThreadingHTTPServer((host, port), self.handler)
        httpd.daemon_threads = True
        return httpd

    @property
    def port(self) -> int:
        return self.httpd.server_address[1]

    def start(self) -> None:
        app_stopping.clear()
        self.feed.start()
        if self.follow:  # the real app (not a test server): a second launch can hand over a file
            try:
                write_atomic(app_token_file(), f"{self.port} {self.app_token}", mode=0o600)
            except OSError:
                log.warning("couldn't write the app token file")
        self.thread = threading.Thread(target=self.httpd.serve_forever, name="web", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        app_stopping.set()
        self.feed.stop()
        if self.feed.request_poke in self.app.monitor.listeners:
            self.app.monitor.listeners.remove(self.feed.request_poke)
        self.httpd.shutdown()
        self.httpd.server_close()

    def lan_changed(self, on: bool) -> None:
        if self.follow:  # after the reply that turned it on/off has gone
            t = threading.Timer(0.3, self.rebind)
            t.daemon = True  # never keeps the app open on exit
            t.start()

    def rebind(self) -> None:
        """Listen where the access settings say, on the same port. Open screens reconnect by themselves."""
        with self._swap:
            host = self._wanted()
            if host == self.host:
                return
            port = self.port
            self.httpd.shutdown()
            self.httpd.server_close()
            try:
                self.httpd = self._serve(host, port)
                self.host = host
            except OSError:
                log.exception("couldn't listen on %s:%s; staying on %s", host, port, self.host)
                self.httpd = self._serve(self.host, port)
            self.thread = threading.Thread(target=self.httpd.serve_forever, name="web", daemon=True)
            self.thread.start()
