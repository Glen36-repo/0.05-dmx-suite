"""Golden replays of the v6 tap / count-in tempo paths (tests/data/golden_tempo_seeds.json).

Captured from the code before the v26.2 groove seed: `python tests/tempo_golden.py` rewrites the file.
test_v26_2_auto_seed checks the tracker still gives the same status, beat by beat, with auto_seed off
for every replay and with auto_seed on for the replays that never stop (a stop re-seeds from the groove).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))
from groove import fill, groove  # noqa: E402

GOLDEN = Path(__file__).parent / "data" / "golden_tempo_seeds.json"
KEYS = ("bpm", "raw_bpm", "beat", "bar", "phase", "confidence", "freewheel", "seed", "seed_source")


def _scenarios() -> dict[str, tuple[list[tuple[float, str, Any]], float, bool]]:
    """name: (events, until, stops). An event is (t, 'hit' | 'tap' | 'count_in', hit tuple or bpm)."""
    out: dict[str, tuple[list[tuple[float, str, Any]], float, bool]] = {}
    hits = groove(120, 8, start=0.5) + fill(120, 1, 16.5) + groove(132, 8, start=18.5, seed=2)
    out["tap_then_groove_fill_jump"] = ([(0.0, "tap", 120.0)] + [(h[0], "hit", h) for h in hits], 33.0, False)
    hits = groove(96, 10, start=1.0, hats="16ths", drift=0.004)
    out["tap_drift_16ths"] = ([(0.2, "tap", 96.0)] + [(h[0], "hit", h) for h in hits], 27.0, False)
    ci = [(1.0 + k * 0.5, "count_in", None) for k in range(4)]
    hits = groove(120, 8, start=3.0)
    out["count_in_then_groove"] = (ci + [(h[0], "hit", h) for h in hits], 19.0, False)
    hits = groove(110, 6, start=3.0) + groove(110, 6, start=3.0 + 6 * 4 * 60 / 110 + 4.0, seed=5)
    out["count_in_stop_restart"] = (ci + [(h[0], "hit", h) for h in hits], 38.0, True)
    return out


def replay(name: str, auto_seed: bool) -> list[dict[str, Any]]:
    from dmx_suite.beat import BeatParams, BeatTracker

    events, until, _ = _scenarios()[name]
    p = BeatParams(auto_seed=auto_seed) if "auto_seed" in BeatParams.__dataclass_fields__ else BeatParams()
    tr = BeatTracker(0.0, p)
    events = sorted(events, key=lambda e: e[0])
    log, i, k = [], 0, 0
    while True:
        t = k * 0.025
        if t > until:
            break
        while i < len(events) and events[i][0] <= t:
            et, kind, x = events[i]
            if kind == "hit":
                tr.hit(x[1], x[2], et)
            elif kind == "tap":
                tr.seed(x, et, "tap", beat_at=et)
            else:
                tr.count_in_hit(et)
            i += 1
        tr.update(t)
        if k % 10 == 0:
            s = tr.status(t)
            log.append({key: s[key] for key in KEYS})
        k += 1
    return log


def stops(name: str) -> bool:
    return _scenarios()[name][2]


def names() -> list[str]:
    return list(_scenarios())


if __name__ == "__main__":
    GOLDEN.write_text(json.dumps({n: replay(n, False) for n in names()}, separators=(",", ":")) + "\n")
    print(f"wrote {GOLDEN}")
