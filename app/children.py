"""Child processes a job's thread starts (ffmpeg, rtx_vsr, RIFE), killed when the job is cancelled.

asyncio.to_thread cannot stop its thread: without this a cancelled «Выход» kept upscaling for minutes beside the next
job. `in_thread(fn, ...)` runs fn in a thread with its own process list (a ContextVar: to_thread copies the context);
`Popen` / `run` here register what they start in that list; on cancel the list is killed (the whole tree) and any
later start in that thread is refused."""
from __future__ import annotations

import asyncio
import contextvars
import subprocess
from typing import Any, Callable

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class Stopped(Exception):
    """The job was cancelled: the thread must not start anything more."""


class _Group:
    def __init__(self) -> None:
        self.procs: list[subprocess.Popen] = []
        self.stopped = False


_group: contextvars.ContextVar[_Group | None] = contextvars.ContextVar("rv_children", default=None)


# One way to start a tool: app/proc.py. It registers every process both with the running job (proc.scope, killed when
# the job ends badly, whatever thread started it) and with the in_thread group below; text output is UTF-8.
def Popen(*a: Any, **kw: Any) -> subprocess.Popen:
    from . import proc
    return proc.popen(*a, **kw)


def run(args: list[str], *, input: Any = None, capture_output: bool = False, text: bool = False, **kw: Any) -> subprocess.CompletedProcess:
    """subprocess.run with the process registered (proc.run)."""
    from . import proc
    return proc.run(args, input=input, capture_output=capture_output, text=text, **kw)


def kill(p: subprocess.Popen) -> None:
    from . import proc
    proc.kill_tree(p)


async def in_thread(fn: Callable[..., Any], *a: Any, **kw: Any) -> Any:
    g = _Group()

    def go() -> Any:
        _group.set(g)
        return fn(*a, **kw)

    try:
        return await asyncio.to_thread(go)
    except asyncio.CancelledError:
        g.stopped = True
        for p in list(g.procs):
            kill(p)
        raise
