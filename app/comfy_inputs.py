"""The files a job puts into ComfyUI's input folder (COMFY_INPUT) - start frames, a project's track, reference pictures,
a voice sample - are removed when the job ends, however it ends. Before this only a shot's start / end frame and its
audio were, and only after a shot that went well: tracks of 60 MB a project stayed for good (2.4 GB on one
machine). sweep() removes what an earlier run left behind: our own names only (h3s_*, v2v_*), only older than
SWEEP_AGE, never a file something still holds open (main.sweep_scratch runs the start-up sweep of h3s_*).
"""
from __future__ import annotations

import contextlib
import contextvars
import time
from pathlib import Path
from typing import Iterator, Optional

from . import config, proc

SWEEP_AGE = 2 * 24 * 3600   # seconds: a page's upload waits for its request at most this long
PREFIXES = ("h3s_", "v2v_")

_job: contextvars.ContextVar[Optional[set]] = contextvars.ContextVar("rv_comfy_inputs", default=None)


@contextlib.contextmanager
def scope() -> Iterator[set]:
    """A job's input files: put() registers them, they are removed when the scope ends."""
    files: set = set()
    tok = _job.set(files)
    try:
        yield files
    finally:
        _job.reset(tok)
        for f in files:
            proc.unlink(f)


def put(name: str | Path) -> Path:
    """A file the running job put into COMFY_INPUT (a name there, or its path): removed when the job ends. -> its path.
    Outside a job (a test, a page's preview) nothing is registered."""
    p = Path(name) if Path(name).is_absolute() else config.COMFY_INPUT / str(name)
    if (files := _job.get()) is not None:
        files.add(p)
    return p


def sweep(max_age: float = SWEEP_AGE, folder: Optional[Path] = None, prefixes: tuple[str, ...] = PREFIXES) -> int:
    """Our old files out of COMFY_INPUT (the studio's start: no job runs yet), names starting with `prefixes`. A file
    still open somewhere (Windows refuses to remove it) stays. -> the number removed."""
    folder = folder or config.COMFY_INPUT
    now, n = time.time(), 0
    try:
        entries = list(folder.iterdir())
    except OSError:
        return 0
    for f in entries:
        try:
            if not (f.name.startswith(prefixes) and f.is_file()) or now - f.stat().st_mtime < max_age:
                continue
            f.unlink()
            n += 1
        except OSError:   # in use (WinError 32) or gone: left alone
            continue
    return n
