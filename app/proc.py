"""Child processes a job starts (ffmpeg, ffprobe, rtx_vsr, RIFE) that go when the job is cancelled.

The tools run in threads (asyncio.to_thread): cancelling the job only cancels the waiting, the process itself went on
encoding next to the following job. A job runs inside `scope()`; every process started through `run()` / `popen()`
while it runs (in the job's coroutine or in a thread it started: to_thread copies the context) is registered there, and
whatever is still alive when the scope ends - a cancel, an error - is killed with its children.

Also the one place that decodes a tool's text output: UTF-8 with replacement, never the Windows code page (cp1251 has
no 0x98 - a «И» in a path made the reader thread die and stderr None).
"""
from __future__ import annotations

import contextlib
import contextvars
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Iterator, Optional

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TEXT = {"text": True, "encoding": "utf-8", "errors": "replace"}   # for any subprocess call that reads text


class Scope:
    """The processes of one job."""

    def __init__(self) -> None:
        self.live: set[subprocess.Popen] = set()
        self.closed = False
        self.lock = threading.Lock()

    def add(self, p: subprocess.Popen) -> None:
        with self.lock:
            self.live = {x for x in self.live if x.poll() is None}
            if not self.closed:
                self.live.add(p)
                return
        kill_tree(p)   # a thread still going after its job ended: what it starts dies at once

    def close(self) -> None:
        with self.lock:
            self.closed, live, self.live = True, self.live, set()
        for p in live:
            kill_tree(p)


_scope: contextvars.ContextVar[Optional[Scope]] = contextvars.ContextVar("rv_proc_scope", default=None)


@contextlib.contextmanager
def scope() -> Iterator[Scope]:
    """A job's processes: those alive when it ends are killed (a cancelled job's encoder does not outlive it)."""
    s = Scope()
    tok = _scope.set(s)
    try:
        yield s
    finally:
        _scope.reset(tok)
        s.close()


def kill_tree(p: subprocess.Popen) -> None:
    """The process and its children (rtx_vsr and RIFE start their own), then reaped."""
    if p.poll() is not None:
        return
    if sys.platform == "win32":
        try:
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW, timeout=15)
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        p.kill()
    except OSError:
        pass
    try:
        p.wait(10)
    except subprocess.TimeoutExpired:
        pass


def popen(args: list, **kw) -> subprocess.Popen:
    """subprocess.Popen, registered with the running job (if any) and with children.in_thread's group (if any); text
    mode is always UTF-8."""
    from . import children
    g = children._group.get()
    if g is not None and g.stopped:
        raise children.Stopped()
    if kw.get("text") or kw.get("universal_newlines"):
        kw.setdefault("encoding", "utf-8")
        kw.setdefault("errors", "replace")
    kw.setdefault("creationflags", NO_WINDOW)
    p = subprocess.Popen([str(a) if isinstance(a, Path) else a for a in args], **kw)
    if (s := _scope.get()) is not None:
        s.add(p)
    if g is not None:
        g.procs.append(p)
        if g.stopped:   # cancelled while it started
            kill_tree(p)
    return p


def run(args: list, *, input=None, capture_output: bool = False, text: bool = False, timeout: Optional[float] = None,
        check: bool = False, **kw) -> subprocess.CompletedProcess:
    """subprocess.run for tools, the same arguments: registered with the running job, killed (with its children) on a
    timeout or when it fails to finish; text output is UTF-8 with replacement; no console window; stdin is empty
    unless `input` is given."""
    if capture_output:
        kw["stdout"] = kw["stderr"] = subprocess.PIPE
    if input is not None:
        kw["stdin"] = subprocess.PIPE
    kw.setdefault("stdin", subprocess.DEVNULL)
    if text:
        kw.update(TEXT)
    p = popen(args, **kw)
    try:
        out, err = p.communicate(input, timeout)
    except BaseException:
        kill_tree(p)
        raise
    r = subprocess.CompletedProcess(args, p.returncode, out, err)
    if check:
        r.check_returncode()
    return r


def unlink(path: Path, tries: int = 1, wait: float = 0.2) -> bool:
    """Remove a file a tool or the worker may still hold (WinError 32): never raises. -> removed (or not there).
    `tries` > 1 waits `wait` seconds between them (only from a thread: it blocks)."""
    for k in range(max(1, tries)):
        try:
            Path(path).unlink(missing_ok=True)
            return True
        except PermissionError:
            if k + 1 < tries:
                time.sleep(wait)
        except OSError:
            return False
    return False

