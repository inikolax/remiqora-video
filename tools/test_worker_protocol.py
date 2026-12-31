"""The worker's pipe (review 2026-12-11, backend-engine №1, 3, 13, 15, 26): the real Worker with a fake h3worker - a
small python script that speaks the same protocol. No GPU, no ComfyUI.

- a cancelled graph the worker can't stop at once (it "reads weights"): the next request waits for its end, then gets
  its own answer - never «не ответил» and never the previous question's list (the reviewer's case);
- a cancelled graph that never ends: after DRAIN_TIMEOUT the worker is restarted and the next request works;
- a list request that is never answered: the worker is restarted (not left mid-request);
- replies carry the request's id: a stray reply of another id is skipped; the steps of an old graph are not shown;
- stop() cancelled while it waits for the worker: the process is killed anyway;
- the previous log is kept as h3worker.prev.log;
- a free that kills the worker or fails: free() still returns, the worker is stopped, the next request starts a fresh one.

    .venv/Scripts/python.exe tools/test_worker_protocol.py
"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config  # noqa: E402
from app.engine import worker as wmod  # noqa: E402
from app.engine.errors import EngineError  # noqa: E402

failed = 0


def check(cond, what):
    global failed
    print(f"  {'ok ' if cond else 'FAIL'} {what}")
    failed += not cond


FAKE = r'''
import json, os, queue, sys, threading, time
out = sys.stdout
lock = threading.Lock()
def emit(ev, **d):
    with lock:
        out.write(json.dumps({"event": ev, **d}) + "\n"); out.flush()
mode = os.environ.get("FAKE_MODE", "")
work = queue.Queue()
state = {"running": None, "stop": False}
def reader():
    for line in sys.stdin:
        m = json.loads(line)
        if m.get("cmd") == "interrupt":
            if state["running"] and m.get("id") in (None, state["running"]):
                state["stop"] = True
        else:
            work.put(m)
    if mode != "stubborn":
        work.put({"cmd": "exit"})
threading.Thread(target=reader, daemon=True).start()
emit("ready", pid=os.getpid())
while True:
    m = work.get()
    c, rid = m.get("cmd"), m.get("id")
    if c == "exit":
        break
    if c == "run":
        state["running"], state["stop"] = rid, False
        emit("executing", node="sample", id=rid)
        for k in range(1, 4):
            emit("progress", value=k, max=8, node="sample", id=rid)
        # "loading 20 GB of weights": «стоп» is not seen for LOAD seconds (forever in mode=hang)
        t0 = time.time()
        while time.time() - t0 < float(os.environ.get("FAKE_LOAD", "1.0")) or mode == "hang":
            time.sleep(0.05)
        state["running"] = None
        emit("interrupted" if state["stop"] else "done", id=rid, outputs={})
    elif c == "loras":
        emit("list", id="stray", names=["WRONG"])   # an answer of another request: must be skipped
        emit("list", id=rid, names=["a_lora.safetensors"])
    elif c == "models":
        if m.get("kind") == "hang":
            continue
        emit("list", id=rid, names=["unet.safetensors"])
    elif c == "free":
        if mode == "free_crash":   # 2026-12-11: an access violation in ComfyUI's unload_all_models
            os._exit(3)
        if mode == "free_error":
            emit("error", id=rid, message="RuntimeError: unload failed")
            continue
        emit("freed", id=rid)
while mode == "stubborn":
    time.sleep(1)
'''

tmp = Path(tempfile.mkdtemp(prefix="rv-wtest-"))
(tmp / "ComfyUI" / "comfy").mkdir(parents=True)
(tmp / "models").mkdir()
script = tmp / "fake_h3worker.py"
script.write_text(FAKE, encoding="utf-8")
config.COMFY_DIR, config.COMFY_PYTHON, config.H3_MODEL_ROOTS = tmp, Path(sys.executable), [tmp / "models"]
config.DATA_DIR, config.WORKER_LOG = tmp, tmp / "h3worker.log"
wmod.SCRIPT = script
wmod.winjob.kill_with_us = lambda pid: None   # no job objects in a test (stop() then kills the tree itself)
wmod.DRAIN_TIMEOUT, wmod.LIST_TIMEOUT = 5, 2


def mode(m: str = "", load: float = 1.0) -> None:
    os.environ["FAKE_MODE"], os.environ["FAKE_LOAD"] = m, str(load)


async def main() -> None:
    w = wmod.Worker()
    mode(load=1.5)

    # 1. the reviewer's case: cancel a graph that is "loading weights", ask for the LoRA at once
    steps: list = []
    t = asyncio.ensure_future(w.run({"1": {}}, lambda n: None, lambda v, m, n: steps.append(v)))
    await asyncio.sleep(0.6)
    t.cancel()
    try:
        await t
    except asyncio.CancelledError:
        pass
    pid = w.pid
    try:
        names = await w.lora_names()
        check(names == ["a_lora.safetensors"], f"after a cancel the next list is its own answer ({names})")
    except EngineError as e:
        check(False, f"after a cancel the next list is answered ({str(e)[:60]})")
    info = await w.object_info("UNETLoader")
    check(info["input"]["required"]["unet_name"][0] == ["unet.safetensors"], "the models list answers the models question")
    check(await w.lora_names() == ["a_lora.safetensors"], "and the LoRA list stays in step (no off-by-one)")
    check(w.pid == pid, "the worker was not restarted for a graph that ended in time")

    # a run that finishes: its outputs; the old graph's events never reached the new run's callbacks
    seen: list = []
    out = await w.run({"1": {}}, lambda n: seen.append(n), lambda v, m, n: None)
    check(out == {} and seen == ["sample"], "a plain run: its own executing event, done")

    # 2. a cancelled graph that never ends: the worker is restarted after DRAIN_TIMEOUT
    await w.stop()
    mode("hang")
    t = asyncio.ensure_future(w.run({"1": {}}, lambda n: None, lambda v, m, n: None))
    await asyncio.sleep(0.6)
    old = w.pid
    t0 = time.time()
    t.cancel()
    try:
        await t
    except asyncio.CancelledError:
        pass
    mode(load=0.2)
    names = await w.lora_names()
    check(names == ["a_lora.safetensors"] and w.pid and w.pid != old and time.time() - t0 < wmod.DRAIN_TIMEOUT + 15,
          "a graph that never ends: restarted after the drain, the next request works")

    # 3. a list nobody answers: the worker is restarted, not left mid-request
    old = w.pid
    try:
        await w._list({"cmd": "models", "kind": "hang"})
        check(False, "an unanswered list raises")
    except wmod.NoAnswer:
        check(w.pid is None and w.proc is None, "an unanswered list: the worker is stopped (restarted on the next use)")
    check(await w.lora_names() == ["a_lora.safetensors"] and w.pid != old, "and the next request starts a fresh one")

    # 4. stop() cancelled in the middle: the process is killed anyway
    await w.stop()
    mode("stubborn")
    await w.ensure()
    p = w.proc
    s = asyncio.ensure_future(w.stop())
    await asyncio.sleep(0.3)
    s.cancel()
    try:
        await s
    except asyncio.CancelledError:
        pass
    for _ in range(50):
        if p.poll() is not None:
            break
        await asyncio.sleep(0.1)
    check(p.poll() is not None and w.proc is None, "stop() cancelled while waiting: the worker is killed all the same")

    # 5. a free that crashes the worker (or answers an error): free() never raises, the worker is stopped, the next
    #    request starts a fresh one
    for m in ("free_crash", "free_error"):
        await w.stop()
        mode(m)
        await w.ensure()
        w.warm = True
        old = w.pid
        try:
            await w.free()
            check(w.proc is None and not w.warm, f"{m}: free() returns, the worker is stopped")
        except EngineError as e:
            check(False, f"{m}: free() raised {str(e)[:60]}")
        mode()
        check(await w.lora_names() == ["a_lora.safetensors"] and w.pid and w.pid != old, f"{m}: the next request starts a fresh worker")
    mode()
    await w.ensure()
    await w.free()
    check(w.pid is not None, "a free that works keeps the worker")
    await w.stop()

    # 6. the log of the run before stays
    mode()
    config.WORKER_LOG.write_text("Windows fatal exception: access violation\n", encoding="utf-8")
    await w.ensure()
    prev = config.WORKER_LOG.with_name("h3worker.prev.log")
    check(prev.exists() and "access violation" in prev.read_text(encoding="utf-8"), "the crashed run's log is kept as h3worker.prev.log")
    await w.stop()


asyncio.run(main())
print("failed:", failed)
sys.exit(1 if failed else 0)
