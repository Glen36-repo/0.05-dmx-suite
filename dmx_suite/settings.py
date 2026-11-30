"""Per-laptop settings (app data `settings.json`), as opposed to the show folder, which may be
shared through OneDrive: things like the UI theme, which differ from one screen to another."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from .paths import data_dir

log = logging.getLogger(__name__)

THEMES = Path(__file__).parent / "web" / "static" / "themes"
DEFAULTS: dict[str, Any] = {"theme": "neutral", "recent": [], "wizard": "", "density": "compact",  # wizard: "", "done", "skipped"
            "save_mode": "auto",  # v7: auto (every change written to the .dms, as before) | manual (Save)
            "startup": "autopilot_low",  # v7: autopilot_low (Autopilot on, LOW, MASTER on) | resume (v4 behaviour)
            "view3d": {}}  # v13: the 3D windows on this machine: {windows: {view: state}, reopen: false}
SAVE_MODES = ("auto", "manual")
STARTUP_MODES = ("autopilot_low", "resume")
RECENT = 8
DENSITIES = ("compact", "comfortable")  # v4: button size, per laptop


def path() -> Path:
    return data_dir() / "settings.json"


def load() -> dict[str, Any]:
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return dict(DEFAULTS)
    return {**DEFAULTS, **(data if isinstance(data, dict) else {})}


def save(changes: dict[str, Any]) -> dict[str, Any]:
    unknown = set(changes) - set(DEFAULTS)
    if unknown:
        raise ValueError(f"unknown settings {sorted(unknown)}")
    if "wizard" in changes and changes["wizard"] not in ("", "done", "skipped"):
        raise ValueError("wizard is done or skipped")
    if "density" in changes and changes["density"] not in DENSITIES:
        raise ValueError(f"density is {' or '.join(DENSITIES)}")
    if "save_mode" in changes and changes["save_mode"] not in SAVE_MODES:
        raise ValueError(f"save_mode is {' or '.join(SAVE_MODES)}")
    if "startup" in changes and changes["startup"] not in STARTUP_MODES:
        raise ValueError(f"startup is {' or '.join(STARTUP_MODES)}")
    if "view3d" in changes and not isinstance(changes["view3d"], dict):
        raise ValueError("view3d is {windows: {view: state}, reopen}")
    if "theme" in changes and changes["theme"] not in themes():
        raise ValueError(f"no theme {changes['theme']!r}; have {', '.join(themes())}")
    data = {**load(), **changes}
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    os.replace(tmp, p)
    return data


def first_run() -> bool:
    """A new laptop: the setup wizard hasn't been finished or skipped here."""
    return load().get("wizard") not in ("done", "skipped")


def add_recent(path: str) -> list[str]:
    """Remember a show file opened on this laptop (newest first)."""
    recent = [p for p in load().get("recent", []) if isinstance(p, str) and p.lower() != path.lower()]
    recent = [path, *recent][:RECENT]
    save({"recent": recent})
    return recent


def themes() -> dict[str, dict[str, str]]:
    """Theme folders under web/static/themes: key -> {name, app_name}."""
    out = {}
    for d in sorted(THEMES.iterdir()):
        try:
            meta = json.loads((d / "theme.json").read_text(encoding="utf-8"))
            out[d.name] = {"name": str(meta["name"]), "app_name": str(meta.get("app_name", "DMX Suite"))}
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out


def theme() -> tuple[str, dict[str, str]]:
    """The theme in use (falls back to neutral if the saved one has gone)."""
    have = themes()
    key = load().get("theme", "neutral")
    if key not in have:
        key = "neutral"
    return key, have[key]


def last_file() -> str | None:
    """v7: the show file (or folder) opened most recently on this laptop: what a launch opens."""
    recent = [r for r in load().get("recent", []) if isinstance(r, str) and r.strip()]
    return recent[0] if recent else None


# ---------------------------------------------------------------- v13: 3D windows (per machine)

VIEW_KEYS = {"overlays", "quality", "camera", "fullscreen", "haze", "cameras", "window", "on_top", "travel", "reduce_flash",
             "orbit", "caption", "rate"}


def view3d_window(view: str) -> dict[str, Any]:
    """A 3D window's saved state (camera, overlays, quality, haze, window place / size, full screen ...)."""
    return dict(((load().get("view3d") or {}).get("windows") or {}).get(str(view)) or {})


def save_view3d_window(view: str, state: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(state, dict) or not str(view).strip() or len(str(view)) > 20:
        raise ValueError("a 3D window's state is {camera, overlays, quality, ...} for a view id")
    clean = {k: v for k, v in state.items() if k in VIEW_KEYS}
    v3 = dict(load().get("view3d") or {})
    wins = dict(v3.get("windows") or {})
    wins[str(view)] = {**wins.get(str(view), {}), **clean}
    v3["windows"] = wins
    save({"view3d": v3})
    return wins[str(view)]


def view3d_reopen(on: bool | None = None) -> bool:
    """Reopen the 3D window(s) with the app (default off)."""
    v3 = dict(load().get("view3d") or {})
    if on is not None:
        v3["reopen"] = bool(on)
        save({"view3d": v3})
    return bool(v3.get("reopen", False))


def place_on_screen(saved: dict[str, Any] | None, screens: list[dict[str, int]], default: tuple[int, int] = (1100, 700)
                    ) -> dict[str, int]:
    """Where to open a 3D window: its saved place if that's on a screen that's still there (its centre inside one),
    else centred on the main screen (the first)."""
    w = int((saved or {}).get("width") or default[0])
    h = int((saved or {}).get("height") or default[1])
    if saved and saved.get("x") is not None and saved.get("y") is not None:
        cx, cy = int(saved["x"]) + w // 2, int(saved["y"]) + h // 2
        for s in screens:
            if s["x"] <= cx < s["x"] + s["width"] and s["y"] <= cy < s["y"] + s["height"]:
                return {"x": int(saved["x"]), "y": int(saved["y"]), "width": w, "height": h}
    main = screens[0] if screens else {"x": 0, "y": 0, "width": 1920, "height": 1080}
    w, h = min(w, main["width"]), min(h, main["height"])
    return {"x": main["x"] + (main["width"] - w) // 2, "y": main["y"] + (main["height"] - h) // 2, "width": w, "height": h}
