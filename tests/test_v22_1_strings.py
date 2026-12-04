"""v22.1: the strings file has no key twice (a repeat silently replaced the Beam match Save message)."""

import collections
import json
from pathlib import Path

EN = Path(__file__).resolve().parents[1] / "dmx_suite" / "web" / "static" / "i18n" / "en.json"


def test_no_duplicate_keys():
    pairs = json.loads(EN.read_text(encoding="utf-8"), object_pairs_hook=lambda p: p)
    twice = [k for k, n in collections.Counter(k for k, _ in pairs).items() if n > 1]
    assert twice == []
