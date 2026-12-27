"""Two copies of Claude's (MCP) side on one .dms show file: each has its own working copy.

From the 0.25.1 build test: two copies started at the same moment shared one folder, each unpacked over the other
while it was being read, and one quit ("... has no show files to save")."""

import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from dmx_suite import package
from dmx_suite.claude_tools import DmxTools
from dmx_suite.store import ShowStore

SHOWS = Path(__file__).resolve().parent.parent / "shows"


@pytest.fixture
def dms(tmp_path):
    f = tmp_path / "Gig.dms"
    package.pack(SHOWS, f)
    return f


def test_each_claude_process_has_its_own_working_copy(dms, monkeypatch):
    a = DmxTools(dms, url="http://127.0.0.1:9")
    assert a.project.work.name.endswith(f"-claude-{os.getpid()}")
    monkeypatch.setattr(package.os, "getpid", lambda: 999_999_001)  # "another process"
    monkeypatch.setattr(package, "pid_alive", lambda pid: True)
    b = DmxTools(dms, url="http://127.0.0.1:9")
    assert b.project.work != a.project.work
    assert a.project.work.is_dir() and b.project.work.is_dir()  # a live copy is never swept


def test_copies_left_by_processes_that_have_gone_are_removed(dms, monkeypatch):
    gone = package.work_dir(dms, "-claude-999999002")
    left = package.DmsProject(dms, gone, lock=False)
    left.open()
    other_show = package.work_dir(dms.with_name("Other.dms"), "-claude-999999002")
    other_show.mkdir(parents=True)
    app_copy = package.work_dir(dms)
    app_copy.mkdir(parents=True)
    monkeypatch.setattr(package, "pid_alive", lambda pid: False)
    t = DmxTools(dms, url="http://127.0.0.1:9")
    assert not gone.exists() and t.project.work.is_dir()
    assert other_show.is_dir() and app_copy.is_dir()  # only this show's Claude copies
    assert not list(dms.parent.glob("*recovered*"))  # nothing unsaved in it: nothing to keep


def test_unsaved_changes_in_a_dead_copy_are_kept_as_a_recovered_file(dms, monkeypatch):
    gone = package.work_dir(dms, "-claude-999999003")
    left = package.DmsProject(dms, gone, lock=False)
    left.open()
    ShowStore(gone).remove_fixture("bar_4")  # written to its working copy, never packed into the .dms
    monkeypatch.setattr(package, "pid_alive", lambda pid: False)
    t = DmxTools(dms, url="http://127.0.0.1:9")
    kept = list(dms.parent.glob("Gig (recovered *).dms"))
    assert len(kept) == 1 and not gone.exists()
    assert t.project.notes and kept[0].name in t.project.notes[0]
    out = dms.parent / "look"
    package.unpack(kept[0], out)
    assert "bar_4" not in (out / "fixtures.yaml").read_text(encoding="utf-8")
    assert "bar_4" in t.local.read_text("fixtures")  # the show file itself is as it was


def test_a_show_file_being_replaced_is_waited_for(dms, monkeypatch):
    real, calls = zipfile.ZipFile, []

    def busy(path, *a, **k):
        calls.append(path)
        if len(calls) <= 2:
            raise PermissionError(13, "Permission denied")  # Windows, while another copy puts a saved file in place
        return real(path, *a, **k)

    monkeypatch.setattr(package.zipfile, "ZipFile", busy)
    monkeypatch.setattr(package.time, "sleep", lambda s: None)
    assert package.read_manifest(dms)["dms"] == package.DMS_VERSION
    assert len(calls) == 3


def test_copies_started_at_the_same_moment_all_open(dms, tmp_path):
    env = {**os.environ, "DMX_SUITE_DATA": str(tmp_path / "data"), "DMX_SUITE_URL": "http://127.0.0.1:9"}
    code = ("import sys\nfrom dmx_suite.claude_tools import DmxTools\n"
            "for _ in range(6):\n    DmxTools(shows=sys.argv[1])\n")
    procs = [subprocess.Popen([sys.executable, "-c", code, str(dms)], env=env, stderr=subprocess.PIPE, text=True)
             for _ in range(4)]
    errors = [err.strip().splitlines()[-1] for p in procs if (err := p.communicate(timeout=120)[1]) is not None
              and p.returncode]
    assert errors == []  # 3 of 4 failed before, with a file missing from the shared folder
