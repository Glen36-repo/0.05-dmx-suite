"""Audit 27/12/2026 M3: every saved change leaves a folder in .backups and nothing ever removed one. They are now
pruned at start-up: only those both older than 30 days and beyond the newest 1000, never the pre-upgrade originals."""

import shutil
import time
from pathlib import Path

from dmx_suite.store import BACKUPS, ShowStore

SHOWS = Path(__file__).resolve().parent.parent / "shows"
NOW = time.mktime((2026, 12, 27, 12, 0, 0, 0, 0, -1))


def store(tmp_path, locked=None):
    shutil.copytree(SHOWS, tmp_path / "shows")
    return ShowStore(tmp_path / "shows", locked)


def backup(s, days_ago, n=0, note="put scene x"):
    stamp = time.strftime("%Y-%m-%d_%H%M%S", time.localtime(NOW - days_ago * 86400))
    d = s.root / BACKUPS / (stamp if not n else f"{stamp}-{n}")
    (d / "scenes").mkdir(parents=True)
    (d / "scenes" / "x.yaml").write_text("version: 1\n")
    (d / "NOTE.txt").write_text(note + "\n")
    return d


def test_old_backups_beyond_the_newest_go(tmp_path):
    s = store(tmp_path)
    recent = [backup(s, d) for d in (0.1, 1, 29)]
    old = [backup(s, d) for d in (31, 40, 400)]
    assert s.prune_backups(keep=4, now=NOW) == 2  # the newest 4 stay whatever their age
    assert all(d.exists() for d in recent) and old[0].exists()
    assert not old[1].exists() and not old[2].exists()
    assert s.prune_backups(keep=4, now=NOW) == 0


def test_nothing_recent_is_ever_pruned(tmp_path):
    s = store(tmp_path)
    made = [backup(s, 29, n) for n in range(12)]
    assert s.prune_backups(keep=2, now=NOW) == 0
    assert all(d.exists() for d in made)


def test_upgrade_originals_and_other_folders_are_kept(tmp_path):
    s = store(tmp_path)
    up = backup(s, 300, note="upgrade to file format 22: rigs/full.yaml")
    moved = backup(s, 200, note="points and zones move to points.yaml (show-wide), v26")
    plain = backup(s, 100)
    mine = s.root / BACKUPS / "my own copy"
    mine.mkdir()
    assert s.prune_backups(keep=0, now=NOW) == 1
    assert up.exists() and moved.exists() and mine.exists() and not plain.exists()


def test_a_show_that_cannot_be_changed_is_left_alone(tmp_path):
    s = store(tmp_path, lambda: "open on another computer")
    old = backup(s, 100)
    assert s.prune_backups(keep=0, now=NOW) == 0 and old.exists()
    gig = ShowStore(s.root, lambda: True)  # gig lock is about edits by Claude, not housekeeping
    assert gig.prune_backups(keep=0, now=NOW) == 1


def test_start_up_prunes_in_the_background_and_the_backups_list_survives_it(tmp_path):
    s = store(tmp_path)
    backup(s, 1)
    s.prune_backups_later().join(5)
    assert len(s.backups()) == 1
