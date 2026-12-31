"""Safe file writes shared by the project and graph code.

- `replace`: os.replace that waits a little when Windows refuses it (another thread reading the file, an antivirus or
  the indexer holding it: PermissionError / WinError 5, 32).
- `read_text`: the same wait for a read that lands in that moment.
- `write_json`: JSON through a temp file with a unique name in the same folder, then `replace`; the temp goes on failure.
- `output`: a context manager for a media file a tool (ffmpeg, Demucs) writes: the tool writes a temp name in the same
  folder, the real name appears only when the file is whole (exists, not empty); a failed or cancelled run leaves nothing
  under the real name, so a «ready if the file exists» check never sees half a file.
- `lock`: one re-entrant lock per key (a project id), for read -> change -> write. Held only around synchronous code,
  so it is safe from worker threads and from the event loop alike."""
from __future__ import annotations

import contextlib
import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Iterator

TRIES = 10       # Windows sharing violations last milliseconds: 10 tries over ~0.5 s cover them
PAUSE = 0.05


def _busy(e: OSError) -> bool:
    return isinstance(e, PermissionError) or getattr(e, "winerror", None) in (5, 32, 33)


def replace(src: Path, dst: Path) -> None:
    for i in range(TRIES):
        try:
            os.replace(src, dst)
            return
        except OSError as e:
            if not _busy(e) or i == TRIES - 1:
                raise
            time.sleep(PAUSE)


def read_text(p: Path) -> str:
    for i in range(TRIES):
        try:
            return p.read_text(encoding="utf-8")
        except OSError as e:
            if not _busy(e) or i == TRIES - 1:
                raise
            time.sleep(PAUSE)
    raise AssertionError("unreachable")


def temp_name(dest: Path) -> Path:
    """A temp name beside `dest` that keeps its extension (ffmpeg picks the container by it) and is unique per call."""
    return dest.with_name(f"{dest.stem}.part-{uuid.uuid4().hex[:8]}{dest.suffix}")


def write_text(p: Path, text: str) -> None:
    """Text through a temp file and `replace`: a cut write never leaves half a file (cloud.json, the writer's cache)."""
    tmp = temp_name(p)
    try:
        tmp.write_text(text, encoding="utf-8")
        replace(tmp, p)
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def write_json(p: Path, data: Any, indent: int | None = 1) -> None:
    write_text(p, json.dumps(data, ensure_ascii=False, indent=indent))


def ready(p: Path | None) -> bool:
    """A finished output: there and not empty (a 0-byte file is a failed write, never a result)."""
    try:
        return bool(p) and p.stat().st_size > 0
    except OSError:
        return False


@contextlib.contextmanager
def output(dest: Path) -> Iterator[Path]:
    """with output(dest) as tmp: <write tmp>  ->  dest appears only when tmp was written whole."""
    tmp = temp_name(dest)
    try:
        yield tmp
        if not ready(tmp):
            raise OSError(f"{dest.name}: the tool wrote nothing")
        replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)


_locks: dict[str, threading.RLock] = {}
_guard = threading.Lock()


def lock(key: str) -> threading.RLock:
    with _guard:
        lk = _locks.get(key)
        if lk is None:
            lk = _locks[key] = threading.RLock()
        return lk
