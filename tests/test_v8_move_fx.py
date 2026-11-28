"""v8 Part B: Move FX. Every Move FX writes pan / tilt through `Run.aim` (one place for v9's stage space);
the new Move FX, Position and Point tour."""

import re
from pathlib import Path

EFFECTS = Path(__file__).resolve().parents[1] / "dmx_suite" / "effects"


def test_every_move_fx_aims_through_run_aim():
    """No effect writes a head's pan / tilt itself (v9 adds stage space in Run.aim)."""
    bad = []
    for f in EFFECTS.glob("*.py"):
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"\.(pan|tilt)\s*(,\s*\w+\.(pan|tilt))?\s*=(?!=)", line) and not (
                    f.name == "base.py" and "def aim" in f.read_text(encoding="utf-8")
                    and line.strip().startswith(("fl.pan = min", "fl.tilt = min"))):
                bad.append(f"{f.name}:{i}: {line.strip()}")
    assert bad == []
