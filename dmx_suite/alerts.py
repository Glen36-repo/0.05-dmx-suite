"""Alerts and banners (v3.1): warnings can be cleared from the screen without losing track of them.

Every problem the status bar knows about (an output down, a MIDI input unplugged, a node offline or
weak, an engine fault) is an alert, keyed by device. Each time a device goes bad is a new
*episode*:

- a new episode shows a banner (and beeps), unless the device is muted for this rig config, the
  alert is snoozed, or quiet mode is on and it isn't critical; info alerts only go to the list
- X dismisses the banner; it stays hidden for the rest of that episode. If the device recovers
  and drops out again, that's a new episode and a new banner
- when the problem goes away the alert clears by itself
- critical alerts (engine fault, a DMX output down, every output lost) can be minimised to the
  red status-bar light but not dismissed while the fault lasts
- mutes ("not using this today") hold for the rig config they were set on and are dropped when
  the rig changes; they're kept in app data (alerts.json) so a restart keeps them
- every change goes to the alerts log (logs/alerts-YYYY-MM-DD.jsonl in app data)

G11 (gig 19/12/2026: an unnamed receiver flapped weak / offline / OK 359 times and beeped all night): the sound is its
own decision (`beep_at`, separate from the banner):
- Alerts › Sound: off / critical (default) / all (MIDI `alert_mute_toggle`, Claude `set_alert_sound`)
- critical = no DMX out (an output down, every output lost, the engine), or a node offline for over 30 s; with gig
  lock on only these beep
- other alerts beep (Sound: all) only when still bad after 10 s: back within 10 s = no beep
- 3 episodes in 5 min = **unstable**: one silent banner, then quiet until steady for 5 min
- weak signal and haze duty: badge only (the list and the bell count, no banner, no beep); Open DMX low fps beeps
  only under 50 % for 10 s
- an unnamed device (a receiver known only by MAC) prompts once to name or ignore it; ignored devices never alert
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .atomicio import write_atomic

log = logging.getLogger(__name__)

SNOOZES = {"10min": 600.0, "1h": 3600.0, "gig": float("inf")}
SEVERITIES = ("info", "warning", "critical")
SOUNDS = ("off", "critical", "all")  # G11
FLAP_S = 10.0  # G11: back within this = no beep
UNSTABLE_N, UNSTABLE_WINDOW_S, STEADY_S = 3, 300.0, 300.0  # G11: 3 episodes in 5 min; steady again after 5 min
NODE_CRITICAL_S = 30.0  # G11: a node offline this long beeps as critical
LOW_FPS_PCT, LOW_FPS_S = 50, 10.0  # G11: Open DMX under 50 % of its frame rate for 10 s beeps (Sound: all)


@dataclass
class Alert:
    key: str  # "kind:name", one per device
    kind: str
    device: str
    message: str
    severity: str
    episode: int = 0
    state: str = "active"  # active / dismissed / minimised / snoozed / muted / cleared
    since: float = 0.0  # this episode's start
    changed: float = 0.0
    dismissed_episode: int = -1
    minimised_episode: int = -1
    snooze_until: float = 0.0
    history: list[tuple[float, str]] = field(default_factory=list)
    action: dict[str, Any] | None = None  # G5: a button on the banner, e.g. {id: close_other, pid}
    starts: list[float] = field(default_factory=list)  # G11: episode starts in the last UNSTABLE_WINDOW_S
    unstable: bool = False  # G11: flapping; quiet until steady
    unstable_episode: int = -1  # G11: the episode that made it unstable (its one silent banner)
    badge_only: bool = False  # G11: weak signal, haze duty: the list and the bell, no banner, no beep
    beep_due: float | None = None  # G11: when this episode beeps if it's still bad (None = never)
    critical_sound: bool = False  # G11: this episode beeps as critical (gig lock, Sound: critical)
    beeped_episode: int = -1
    low_since: float | None = None  # G11: Open DMX under LOW_FPS_PCT since

    def view(self) -> dict[str, Any]:
        return {"id": self.key, "kind": self.kind, "device": self.device, "message": self.message,
                "severity": self.severity, "state": self.state, "since": self.since, "changed": self.changed,
                "episode": self.episode, "snooze_until": None if self.snooze_until in (0.0, float("inf")) else self.snooze_until,
                "action": self.action, "unstable": self.unstable, "badge_only": self.badge_only}


def classify(d: dict[str, Any]) -> str | None:
    """A status-bar device's alert severity, or None when it's fine."""
    state, kind = d.get("state"), d.get("kind")
    if state in ("ok", "sim", "idle", None):
        return None
    if kind in ("claude", "screens"):
        return None  # Claude and screens coming and going is normal
    if kind == "engine" and state == "bad":
        return "critical"
    if kind == "output" and state == "bad":
        return "critical"
    if state == "bad":
        return "warning"
    if state in ("warn", "weak"):
        return "info" if kind == "engine" else "warning"
    return "warning"


class AlertCenter:
    def __init__(self, state_file: Path | None = None, log_dir: Path | None = None,
                 clock: Callable[[], float] = time.time, rig: str = "") -> None:
        self.alerts: dict[str, Alert] = {}
        self.state_file = state_file
        self.log_dir = log_dir
        self.clock = clock
        self.quiet = False  # gig mode: only critical alerts make banners
        self.rig = rig
        self.muted: set[str] = set()
        self._lock = threading.RLock()
        self._depth = 0  # how deep this thread is in _locked() (only one thread can be)
        self._log_queue: list[str] = []  # log lines made under the lock, written once it's released
        self._log_io_lock = threading.Lock()  # keeps the lines in order; never held with _lock waiting on it
        self.new_banner_at = 0.0  # last time a new banner appeared
        self.sound = "critical"  # G11: off / critical / all
        self._sound_before_mute = "critical"
        self.beep_at = 0.0  # G11: last time the page should beep (the sound decision, separate from banners)
        self.beeps = 0  # G11: beeps this session (tests, the alerts log)
        self.ignored: set[str] = set()  # G11: devices that never alert (any rig)
        self.prompted: set[str] = set()  # G11: unnamed devices already asked about
        self.gig_lock = False  # G11: only critical alerts beep
        self._load()

    # ------------------------------------------------------------------ persistence

    def _load(self) -> None:
        if self.state_file is None or not self.state_file.exists():
            return
        try:
            d = json.loads(self.state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if d.get("rig") == self.rig:
            self.muted = {str(x) for x in d.get("muted") or []}
        self.quiet = bool(d.get("quiet", False))
        if d.get("sound") in SOUNDS:
            self.sound = str(d["sound"])
        if d.get("sound_before_mute") in SOUNDS[1:]:
            self._sound_before_mute = str(d["sound_before_mute"])
        self.ignored = {str(x) for x in d.get("ignored") or []}
        self.prompted = {str(x) for x in d.get("prompted") or []}

    def _save(self) -> None:
        if self.state_file is None:
            return
        try:
            write_atomic(self.state_file, json.dumps({"rig": self.rig, "muted": sorted(self.muted), "quiet": self.quiet,
                                                      "sound": self.sound, "sound_before_mute": self._sound_before_mute,
                                                      "ignored": sorted(self.ignored),
                                                      "prompted": sorted(self.prompted)}))
        except OSError:
            log.exception("alerts state save failed")

    def _log(self, a: Alert, what: str) -> None:
        a.history.append((self.clock(), what))
        del a.history[:-20]
        if self.log_dir is None:
            return
        # queued: written by _flush_log() once the lock is released, so a slow disk never holds up snapshot()
        self._log_queue.append(json.dumps({"time": self.clock(), "device": a.device, "kind": a.kind,
                                           "severity": a.severity, "message": a.message, "event": what,
                                           "episode": a.episode}) + "\n")

    def _flush_log(self) -> None:
        if self.log_dir is None:
            return
        with self._log_io_lock:
            with self._lock:
                lines, self._log_queue = self._log_queue, []
            if not lines:
                return
            try:
                self.log_dir.mkdir(parents=True, exist_ok=True)
                path = self.log_dir / f"alerts-{time.strftime('%Y-%m-%d')}.jsonl"
                with path.open("a", encoding="utf-8") as f:
                    f.write("".join(lines))
            except OSError:
                log.exception("alerts log write failed")

    @contextmanager
    def _locked(self) -> Iterator[None]:
        """The state lock; the log lines made inside are written after it's released (outermost use only)."""
        self._lock.acquire()
        self._depth += 1
        try:
            yield
        finally:
            self._depth -= 1
            outer = self._depth == 0
            self._lock.release()
            if outer:
                self._flush_log()

    # ------------------------------------------------------------------ feeding

    def set_rig(self, rig: str) -> None:
        """A different rig config: mutes were for the old one."""
        with self._locked():
            if rig != self.rig:
                self.rig = rig
                self.muted.clear()
                for a in self.alerts.values():
                    if a.state == "muted":
                        a.state = "active"
                self._save()

    def update(self, devices: list[dict[str, Any]], gig_lock: bool | None = None) -> None:
        """The status bar's devices now. New problems start an episode; fixed ones clear."""
        now = self.clock()
        with self._locked():
            if gig_lock is not None:
                self.gig_lock = bool(gig_lock)
            bad: dict[str, tuple[dict[str, Any], str]] = {}
            outputs = [d for d in devices if d.get("kind") == "output"]
            for d in devices:
                key = f"{d.get('kind')}:{d.get('name')}"
                if key in self.ignored:  # G11: ignored devices never alert
                    continue
                if d.get("unnamed") and key not in self.prompted:  # G11: ask once to name or ignore it
                    self._prompt_name(key, d, now)
                sev = classify(d)
                if sev is not None:
                    bad[key] = (d, sev)
            if outputs and all(d.get("state") == "bad" for d in outputs):
                bad["output:all"] = ({"kind": "output", "name": "All outputs", "detail": "no DMX is going out"}, "critical")
            beep = False
            for key, (d, sev) in bad.items():
                a = self.alerts.get(key)
                msg = str(d.get("detail") or d.get("state") or "")
                if a is None:
                    a = self.alerts[key] = Alert(key, str(d.get("kind")), str(d.get("name")), msg, sev, changed=now)
                a.action = d.get("action") if isinstance(d.get("action"), dict) else None
                if a.state == "cleared" or a.episode == 0:
                    a.episode += 1
                    a.since = a.changed = now
                    a.message, a.severity = msg, sev
                    self._new_episode(a, d, now)
                    a.state = self._shown_state(a, now)
                    if a.state == "active" and self._banner(a):
                        self.new_banner_at = now
                    self._log(a, "new")
                else:
                    a.message = msg
                    if sev != a.severity:
                        a.severity = sev
                        a.changed = now
                    if a.state == "snoozed" and now >= a.snooze_until:
                        a.state = "active"
                        a.changed = now
                if a.unstable:  # G11: the message says so while it lasts
                    a.message = f"unstable: dropped {len(a.starts)} times in 5 min ({msg})"
                beep = self._sound_check(a, d, now) or beep
            if beep:  # G11: one beep however many alerts decided to (an output down is also "all outputs lost")
                self.beep_at = now
                self.beeps += 1
            for key, a in self.alerts.items():
                if a.kind == "name":
                    continue  # G11: the name-or-ignore prompt stays until dismissed or ignored
                if key not in bad and a.state != "cleared":
                    a.state = "cleared"
                    a.changed = now
                    a.beep_due, a.low_since = None, None
                    self._log(a, "cleared")
                if a.unstable and (not a.starts or now - a.starts[-1] >= STEADY_S):
                    a.unstable = False  # G11: steady for 5 min
                    self._log(a, "steady")

    # ------------------------------------------------------------------ G11 sound

    def _new_episode(self, a: Alert, d: dict[str, Any], now: float) -> None:
        """G11: flap count, badge-only kinds and when (whether) this episode beeps."""
        a.starts = [s for s in a.starts if now - s < UNSTABLE_WINDOW_S] + [now]
        if not a.unstable and len(a.starts) >= UNSTABLE_N:
            a.unstable, a.unstable_episode = True, a.episode
            self._log(a, "unstable")
        kind, state = a.kind, d.get("state")
        a.badge_only = (kind == "node" and state in ("warn", "weak")) or kind == "haze"
        a.critical_sound = False
        a.low_since = None
        if a.badge_only or d.get("fps_pct") is not None:
            a.beep_due = None  # badge only; low fps is checked each update
        elif a.severity == "critical" and kind in ("engine", "output"):
            a.beep_due, a.critical_sound = now, True  # no DMX out: at once
        elif kind == "node" and state == "bad":
            a.beep_due, a.critical_sound = now + NODE_CRITICAL_S, True  # a node offline for over 30 s
        else:
            a.beep_due = now + FLAP_S  # back within 10 s = no beep

    def _sound_check(self, a: Alert, d: dict[str, Any], now: float) -> bool:
        """G11: True when this alert beeps now (once an episode, when due and allowed)."""
        pct = d.get("fps_pct")
        if pct is not None and a.beep_due is None and not a.badge_only:
            if pct < LOW_FPS_PCT:
                a.low_since = a.low_since if a.low_since is not None else now
                if now - a.low_since >= LOW_FPS_S:
                    a.beep_due = a.low_since + LOW_FPS_S
            else:
                a.low_since = None
        if a.beep_due is None or now < a.beep_due or a.beeped_episode == a.episode:
            return False
        a.beeped_episode = a.episode  # decided once per episode
        if self._may_beep(a):
            self._log(a, "beep")
            return True
        return False

    def _may_beep(self, a: Alert) -> bool:
        if self.sound == "off" or a.state in ("muted", "snoozed", "cleared") or a.badge_only:
            return False
        if a.unstable and a.kind not in ("engine", "output"):
            return False  # one silent banner, then quiet until steady (no DMX out still beeps)
        if a.critical_sound:
            return True
        return self.sound == "all" and not self.gig_lock and a.state == "active"

    def _prompt_name(self, key: str, d: dict[str, Any], now: float) -> None:
        """G11: an unnamed device: one banner (no beep) asking to name or ignore it."""
        self.prompted.add(key)
        pk = f"name:{key}"
        a = self.alerts[pk] = Alert(pk, "name", str(d.get("name")), "unnamed device: name it (Monitor) or ignore it",
                                    "warning", episode=1, since=now, changed=now,
                                    action={"id": "name_or_ignore", "device": key})
        a.beep_due = None
        self.new_banner_at = now
        self._log(a, "new")
        self._save()

    def set_sound(self, sound: str) -> str:
        """G11: Alerts › Sound: off / critical / all."""
        if sound not in SOUNDS:
            raise ValueError(f"alert sound: {', '.join(SOUNDS)}")
        with self._locked():
            self.sound = sound
            if sound != "off":
                self._sound_before_mute = sound
            self._save()
        return f"alert sound {sound}"

    def toggle_mute(self) -> str:
        """G11: MIDI `alert_mute_toggle`: off, or back to what it was."""
        return self.set_sound(self._sound_before_mute if self.sound == "off" else "off")

    def ignore(self, key: str, on: bool = True) -> None:
        """G11: an unnamed / unknown device never alerts (kept across rigs and restarts)."""
        with self._locked():
            if on:
                self.ignored.add(key)
                for k in (key, f"name:{key}"):
                    a = self.alerts.get(k)
                    if a is not None and a.state != "cleared":
                        a.state, a.changed = "cleared", self.clock()
                        self._log(a, "ignored")
            else:
                self.ignored.discard(key)
            self._save()

    def find(self, device: str) -> str:
        """G11: an alert key from a key or a device name (Claude's `mute_alert`)."""
        with self._lock:
            if device in self.alerts or ":" in device:
                return device
            for k, a in self.alerts.items():
                if a.device.lower() == device.lower() and a.kind != "name":
                    return k
        raise ValueError(f"no alert for {device!r}")

    def _shown_state(self, a: Alert, now: float) -> str:
        if a.key in self.muted and a.severity != "critical":
            return "muted"
        if a.snooze_until > now and a.severity != "critical":
            return "snoozed"
        return "active"

    def _banner(self, a: Alert) -> bool:
        """Info alerts (e.g. engine running a little slow) only go to the list. G11: badge-only alerts too, and an
        unstable one shows its one banner only in the episode that made it unstable."""
        if a.state != "active" or a.severity == "info" or a.badge_only:
            return False
        if a.unstable and a.episode != a.unstable_episode:
            return False
        return not self.quiet or a.severity == "critical"

    # ------------------------------------------------------------------ actions (UI only)

    def _get(self, key: str) -> Alert:
        a = self.alerts.get(key)
        if a is None:
            raise ValueError(f"no alert {key!r}")
        return a

    def dismiss(self, key: str) -> None:
        with self._locked():
            a = self._get(key)
            if a.severity == "critical" and a.state != "cleared":
                raise ValueError("a critical alert can't be dismissed while the fault lasts: minimise it")
            if a.state == "active":
                a.state = "dismissed"
                a.dismissed_episode = a.episode
                a.changed = self.clock()
                self._log(a, "dismissed")

    def minimise(self, key: str) -> None:
        with self._locked():
            a = self._get(key)
            if a.state == "active":
                a.state = "minimised"
                a.minimised_episode = a.episode
                a.changed = self.clock()
                self._log(a, "minimised")

    def snooze(self, key: str, how: str) -> None:
        if how not in SNOOZES:
            raise ValueError(f"snooze for {', '.join(SNOOZES)}")
        with self._locked():
            a = self._get(key)
            if a.severity == "critical":
                raise ValueError("critical alerts can't be snoozed")
            a.snooze_until = self.clock() + SNOOZES[how]
            if a.state in ("active", "dismissed"):
                a.state = "snoozed"
                a.changed = self.clock()
            self._log(a, f"snoozed {how}")

    def mute(self, key: str, on: bool = True) -> None:
        """'Not using this today': no alerts for this device until unmuted or the rig changes."""
        with self._locked():
            if on:
                self.muted.add(key)
            else:
                self.muted.discard(key)
            a = self.alerts.get(key)
            if a is not None and a.severity != "critical" and a.state != "cleared":
                a.state = "muted" if on else "active"
                a.changed = self.clock()
                self._log(a, "muted" if on else "unmuted")
            self._save()

    def set_quiet(self, on: bool) -> None:
        with self._locked():
            self.quiet = bool(on)
            self._save()

    # ------------------------------------------------------------------ reading

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            now = self.clock()
            for a in self.alerts.values():
                if a.state == "snoozed" and now >= a.snooze_until:
                    a.state = "active"
            live = [a for a in self.alerts.values() if a.state != "cleared"]
            order = {"critical": 0, "warning": 1, "info": 2}
            banners = sorted((a for a in live if self._banner(a)), key=lambda a: (order[a.severity], -a.since))
            recent = sorted(self.alerts.values(), key=lambda a: -a.changed)[:50]
            return {
                "banners": [a.view() for a in banners],
                "count": len(live),
                "critical": any(a.severity == "critical" for a in live),
                "new_at": self.new_banner_at,
                "beep_at": self.beep_at,  # G11: the page beeps on this
                "sound": self.sound,
                "ignored": sorted(self.ignored),
                "quiet": self.quiet,
                "muted": sorted(self.muted),
                "list": [a.view() for a in recent],
            }
