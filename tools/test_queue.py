"""The queue panel's server side (2026-12-11): «В начало очереди», «Повторить», the history. No GPU, no worker
process - fake task jobs in the real queue loop:

- a waiting job sent to the front runs next; /api/jobs lists the waiting ones in the line's order with queue_pos;
- a failed task is retried with the same function and params as a new job (it ends done this time); a lab scene's
  retry is a new scene with the same params; a done job, a running one and an unknown id are refused;
- a retry of a project's render while that project already has one live is refused (409);
- the history: running, waiting in order, then the ended newest first, light rows (no result), the error text kept;
- the endpoints answer through FastAPI (history is not taken for a job id).

    .venv/Scripts/python.exe tools/test_queue.py
"""
from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import jobs  # noqa: E402
from app import journal  # noqa: E402

journal.record = lambda job: None   # these fake jobs are not the studio's history

failed = 0


def check(cond, what):
    global failed
    print(f"  {'ok ' if cond else 'FAIL'} {what}")
    failed += not cond


async def until(cond, secs=10.0):
    t0 = time.time()
    while not cond() and time.time() - t0 < secs:
        await asyncio.sleep(0.02)
    return cond()


async def queue_tests() -> None:
    loop_task = asyncio.ensure_future(jobs.worker())
    order: list[str] = []
    gate = asyncio.Event()

    async def blocker(job):
        await gate.wait()

    def mark(name):
        async def fn(job):
            order.append(name)
            return name
        return fn

    j0 = jobs.submit_task("render", {"project": "p0"}, blocker)
    check(await until(lambda: j0.status == "running"), "the blocker runs")
    a = jobs.submit_task("write", {"n": "a"}, mark("a"))
    b = jobs.submit_task("write", {"n": "b"}, mark("b"))
    c = jobs.submit_task("write", {"n": "c"}, mark("c"))
    check([jobs.queue_pos(x.id) for x in (a, b, c)] == [1, 2, 3], "the waiting jobs' places 1, 2, 3")
    check(jobs.to_front(c.id), "c goes to the front")
    check([jobs.queue_pos(x.id) for x in (c, a, b)] == [1, 2, 3], "c is 1, a 2, b 3")
    check(c.public()["queue_pos"] == 1, "public() carries queue_pos")
    check(not jobs.to_front(j0.id), "the running job can't be sent to the front")
    check(not jobs.to_front("nope"), "an unknown id can't either")
    jobs.cancel(a.id)
    check(jobs.queue_pos(b.id) == 2 and jobs.queue_pos(a.id) == 0, "a cancelled waiting job leaves its place")

    # a retry of a render while that project's render is live: refused
    jobs.JOBS[a.id].kind, jobs.JOBS[a.id].params = "render", {"project": "p0"}
    jobs._again[a.id] = (blocker, 5)
    try:
        jobs.retry(a.id)
        check(False, "a retry while the project's render is live is refused")
    except jobs.RetryError as e:
        check(e.status == 409, f"a retry while the project's render is live: 409 ({e.status})")

    h = jobs.history()
    check([x["id"] for x in h[:3]] == [j0.id, c.id, b.id], "history: the running one, then the waiting in order")
    check("result" not in h[0] and isinstance(h[0]["progress"], dict), "history rows are light (no result)")

    gate.set()
    check(await until(lambda: b.status == "done"), "the queue runs on")
    check(order == ["c", "b"], f"c ran before b ({order})")

    # a failing task, retried: the same function, the same params, a new job
    tries = {"n": 0}

    async def flaky(job):
        tries["n"] += 1
        if tries["n"] == 1:
            raise RuntimeError("first time fails")
        return job.params["x"]
    f1 = jobs.submit_task("frame", {"project": "p1", "x": 7}, flaky, estimate=12)
    check(await until(lambda: f1.status == "error"), "the flaky task fails")
    check(bool(f1.error) and f1.public()["can_retry"], "it has its error text and can be retried")
    f2 = jobs.retry(f1.id)
    check(f2.id != f1.id and f2.params == f1.params and f2.estimate == 12, "the retry is a new job, the same params and estimate")
    check(await until(lambda: f2.status == "done") and f2.result == 7, "the retry ran the same function and is done")
    for bad, what in ((f2.id, "a done job"), ("nope", "an unknown id")):
        try:
            jobs.retry(bad)
            check(False, f"{what} can't be retried")
        except jobs.RetryError as e:
            check(e.status in (400, 404), f"{what} can't be retried ({e.status})")
    h = jobs.history()
    row = next(x for x in h if x["id"] == f1.id)
    check(row["status"] == "error" and row["error"] and row["can_retry"], "history keeps the failed row with its error")
    ended = [x for x in h if x["status"] not in ("queued", "running")]
    check(all((ended[i]["finished"] or 0) >= (ended[i + 1]["finished"] or 0) for i in range(len(ended) - 1)), "ended rows newest first")
    loop_task.cancel()


asyncio.run(queue_tests())

# a lab scene: retried as a new scene with the same params (not run here: no worker)
jobs.estimate = lambda p: 30
s1 = jobs.Job(id="scene1", params={"prompt": "x", "seed": 5, "quality": "draft", "width": 64, "height": 64, "length": 9}, status="error", error="boom")
jobs.JOBS[s1.id] = s1
check(jobs.can_retry(s1), "a failed lab scene can be retried")
s2 = jobs.retry(s1.id)
check(s2.kind == "scene" and s2.params == s1.params and s2.params is not s1.params and s2.status == "queued", "its retry is a queued scene with the same params")
jobs.cancel(s2.id)

# the endpoints (called as functions: the venv's starlette TestClient wants a package it lacks)
from fastapi import HTTPException  # noqa: E402
import app.main as main  # noqa: E402


def status_of(fn, *a):
    try:
        return 200, fn(*a)
    except HTTPException as e:
        return e.status_code, e.detail


code, body = status_of(main.jobs_history, 5)
check(code == 200 and isinstance(body, list) and len(body) <= 5, f"GET /api/jobs/history ({code})")
check(status_of(main.job_to_front, "nope")[0] == 404, "POST front of an unknown job: 404")
check(status_of(main.job_retry, "nope")[0] == 404, "POST retry of an unknown job: 404")
code, body = status_of(main.job_retry, s1.id)
check(code == 200 and body["kind"] == "scene" and body["queue_pos"] >= 1, f"POST retry of the failed scene ({code})")
live = [x for x in main.get_jobs() if x["status"] == "queued"]
check([x["queue_pos"] for x in live] == sorted(x["queue_pos"] for x in live), "/api/jobs lists the waiting jobs in the line's order")
paths = [getattr(r, "path", "") for r in main.app.routes]
check(paths.index("/api/jobs/history") < paths.index("/api/jobs/{job_id}"), "/api/jobs/history is matched before /api/jobs/{job_id}")


# POST /api/engine/free never answers 500 (2026-12-11): a free that fails stops the worker and still says ok
class _BadEngine:
    stopped = 0

    async def free(self):
        raise RuntimeError("access violation\nmore")

    async def stop(self):
        self.stopped += 1


real_comfy, real_busy = main.COMFY, main.jobs.busy
main.COMFY, main.jobs.busy = _BadEngine(), lambda: False
try:
    body = asyncio.run(main.engine_free())
    check(body.get("ok") and body.get("restarted") and main.COMFY.stopped == 1, f"POST /api/engine/free that fails: ok, worker stopped ({body})")
except Exception as e:  # noqa: BLE001
    check(False, f"POST /api/engine/free that fails raised {type(e).__name__}: {e}")
finally:
    main.COMFY, main.jobs.busy = real_comfy, real_busy

print("failed:", failed)
sys.exit(1 if failed else 0)
