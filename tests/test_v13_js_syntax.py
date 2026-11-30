"""Every browser module parses (node --check as an ES module), so a syntax slip can't reach a page; the vendored
three.js is left alone."""

import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path(__file__).resolve().parents[1] / "dmx_suite" / "web" / "static" / "js"
NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="no Node")
@pytest.mark.parametrize("f", sorted(p for p in JS.rglob("*.js") if "vendor" not in p.parts), ids=lambda p: p.name)
def test_module_parses(f):
    # js/package.json marks these as ES modules, so a plain --check works on every Node version CI may have
    r = subprocess.run([NODE, "--check", str(f)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
