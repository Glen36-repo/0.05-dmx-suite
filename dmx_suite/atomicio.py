"""Atomic file writes that cope with Windows.

On Windows something else (OneDrive syncing, the search indexer, an antivirus scan) can hold a file for a fraction of
a second, and a replace onto it is then refused with PermissionError: the replace is retried for a moment. Each write
goes to its own temp file beside the target, so two threads (or two processes) saving the same file never share one.
"""

from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path

__all__ = ["TEMP_PATTERN", "replace_retry", "write_atomic"]

# The temp files write_atomic leaves beside a target for a moment: folder copies (store validation, first-run copy)
# skip them, or a copy that lists one just before its replace fails on the missing file.
TEMP_PATTERN = ".*.tmp"


def replace_retry(src: str | os.PathLike[str], dst: str | os.PathLike[str], tries: int = 8) -> None:
    """os.replace, retried on PermissionError (about 1.4 s in all) before giving up."""
    for n in range(tries):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if n == tries - 1:
                raise
            time.sleep(0.05 * (n + 1))


def write_atomic(path: str | os.PathLike[str], data: str | bytes, *, encoding: str = "utf-8",
                 newline: str | None = None, mode: int | None = None, tries: int = 8) -> None:
    """Write `data` to `path` in one step: readers see the old file or the new one, never half of it.
    `mode` (e.g. 0o600) is set on the temp file before it takes the target's place."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=p.parent, prefix=f".{p.name}.", suffix=".tmp")
    tmp = Path(name)
    try:
        if isinstance(data, bytes):
            with os.fdopen(fd, "wb") as fb:
                fb.write(data)
        else:
            with os.fdopen(fd, "w", encoding=encoding, newline=newline) as ft:
                ft.write(data)
        if mode is not None:
            try:
                os.chmod(tmp, mode)
            except OSError:
                pass  # not every file system takes it (Windows keeps only the read-only bit)
        replace_retry(tmp, p, tries)
    finally:
        tmp.unlink(missing_ok=True)
