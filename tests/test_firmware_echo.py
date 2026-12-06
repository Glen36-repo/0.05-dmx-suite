"""#72: the MIDI node's thru-loop guard (firmware/include/echo_guard.h), built and run on the host."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "firmware" / "test" / "host_echo_check.cpp"


@pytest.fixture(scope="module")
def results(tmp_path_factory) -> dict[str, str]:
    cxx = shutil.which("g++") or shutil.which("clang++")
    if not cxx:
        if os.environ.get("REQUIRE_FIRMWARE_TEST"):
            pytest.fail("no C++ compiler, and REQUIRE_FIRMWARE_TEST is set")
        pytest.skip("no C++ compiler")
    exe = tmp_path_factory.mktemp("fw") / "echo"
    subprocess.run([cxx, "-std=c++17", "-Wall", "-Werror", "-o", str(exe), str(SRC)], check=True)
    out = subprocess.run([str(exe)], check=True, capture_output=True, text=True).stdout
    return dict(line.split(" ", 1) for line in out.splitlines())


def test_echo_dropped_once_then_real_presses_pass(results):
    assert results["echo_within"] == "1"  # played out of DIN OUT, back on DIN IN 5 ms later: not radioed
    assert results["second_press"] == "0"  # a second real press inside the window: radioed
    assert results["after_window"] == "0"  # 300 ms later: radioed


def test_echo_matching(results):
    assert results["off_as_on_v0"] == "1"
    assert results["other_note"] == "0"
    assert results["pc_other_channel"] == "0" and results["pc_echo"] == "1"
    assert results["cc_echo"] == "1"
    assert results["clock_never"] == "0"
    assert results["guard_off"] == "0"
    assert results["ring_oldest"] == "0" and results["ring_newest"] == "1"
