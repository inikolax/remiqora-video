"""The journal (app/journal.py) on temp folders: what the queue writes down, rotation, «since the last visit».

- ended jobs are kept with kind, status, counts and the error, never a prompt; a job that never ran is not;
- a render stopped halfway is «stopped», a paused autopilot and a canvas stop «wait», a graph's failed node is a failure;
- the real queue loop writes a line per job, and a journal that cannot be written costs the job nothing;
- the files rotate and stay two; a torn line is skipped;
- since the last visit: nothing while the user is here, the night's news on their return, gone after «seen»;
- the endpoints answer.

    .venv/Scripts/python.exe tools/test_journal.py
"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config, projects  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="rv_journal_"))
config.DATA_DIR = tmp
projects.ROOT = tmp / "projects"
projects.ROOT.mkdir()

from app import jobs, journal  # noqa: E402

failed = 0


def check(cond, what):
    global failed
    print(f"  {'ok ' if cond else 'FAIL'} {what}")
    failed += not cond


def job(kind, status="done", params=None, progress=None, result=None, error=None, took=10, at=None):
    at = at or time.time()
    return jobs.Job(id=f"j{time.perf_counter_ns() % 10**9}", kind=kind, status=status, params=params or {}, progress=progress or {},
                    result=result, error=error, started=at - took, finished=at)


def clear():
    for f in tmp.glob("journal*"):
        f.unlink()


def entries():
    print("what a line says")
    proj = projects.create({})
    proj["name"] = "Берега"
    projects.save(proj)
    pid = proj["id"]
    rows = [{"status": "done"}, {"status": "done"}, {"status": "cached"}]
    e = journal.entry(job("render", params={"project": pid, "idea": "СЕКРЕТ", "quality": "final"}, progress={"scenes": rows}, result={"complete": True}))
    check(e["status"] == "done" and e["scenes"] == 2 and e["videos"] == 1 and e["name"] == "Берега", "a render: the shots made now, one video")
    check("СЕКРЕТ" not in json.dumps(e, ensure_ascii=False), "no words of the request in the line")
    e = journal.entry(job("render", params={"project": pid}, progress={"scenes": rows}, result={"complete": False}))
    check(e["status"] == "stopped" and "videos" not in e, "stopped after a scene")
    e = journal.entry(job("autopilot", params={"project": None, "name": "x", "req": {"idea": "СЕКРЕТ"}}, result={"project": pid, "complete": False, "paused": "frames"}))
    check(e["waits"] == "paused" and e["pid"] == pid and "СЕКРЕТ" not in json.dumps(e, ensure_ascii=False), "a paused autopilot waits; its project from the result")
    nodes = {"a": {"type": "scene", "status": "done"}, "b": {"type": "scene", "status": "error", "error": "нет памяти"}, "o": {"type": "output", "status": "blocked"}}
    e = journal.entry(job("graph", params={"project": pid, "targets": ["o"]}, progress={"nodes": nodes}, result={"done": []}))
    check(e["status"] == "error" and e["error"] == "нет памяти" and e["scenes"] == 1 and e["node"] == "o", "a graph's failed branch is a failure")
    e = journal.entry(job("graph", params={"project": pid, "make": True}, result={"stopped": "frames"}))
    check(e["waits"] == "frames", "a canvas stop waits")
    e = journal.entry(job("render", status="cancelled", params={"project": pid}))
    check(e["status"] == "stopped", "cancelled is stopped")
    e = journal.entry(job("actor_photo", status="error", params={"actor": "abc"}, error="x" * 900))
    check(e["actor"] == "abc" and len(e["error"]) == 500, "an actor's job; a long error cut")
    check(journal.entry(jobs.Job(id="q", params={}, status="cancelled", finished=1.0)) is None, "a job that never ran is not kept")


def files():
    print("files")
    clear()
    keep, journal.MAX_BYTES = journal.MAX_BYTES, 600
    for i in range(30):
        journal.record(job("frame", at=1000 + i))
    check(sorted(f.name for f in tmp.glob("journal*.jsonl")) == ["journal.1.jsonl", "journal.jsonl"], "two files at most")
    check(all(f.stat().st_size <= 600 for f in tmp.glob("journal*.jsonl")), "each within the bound")
    xs = journal.events()
    check(xs[0]["t"] == 1029 and xs == sorted(xs, key=lambda e: -e["t"]), "newest first")
    journal.MAX_BYTES = keep
    with open(tmp / "journal.jsonl", "a", encoding="utf-8") as f:
        f.write('{"t": 5, "status": "do')
    check(journal.events()[0]["t"] == 1029, "a torn line is skipped")
    broken = job("frame")
    broken.params = 7   # nonsense: record must swallow it
    journal.record(broken)
    check(True, "record never raises")


async def queue():
    print("the real queue")
    clear()
    loop = asyncio.ensure_future(jobs.worker())

    async def ok(j):
        return {"done": True}

    async def bad(j):
        raise ValueError("boom")

    a, b = jobs.submit_task("draw", {}, ok), jobs.submit_task("draw", {}, bad)
    for _ in range(200):
        if len(journal.events()) >= 2:
            break
        await asyncio.sleep(0.02)
    got = {e["id"]: e for e in journal.events()}
    check(got.get(a.id, {}).get("status") == "done" and "boom" in got.get(b.id, {}).get("error", ""), "a line per job")
    (tmp / "journal.jsonl").unlink()
    (tmp / "journal.jsonl").mkdir()   # cannot be written to
    c = jobs.submit_task("draw", {}, ok)
    d = jobs.submit_task("draw", {}, ok)
    for _ in range(200):
        if d.status == "done":
            break
        await asyncio.sleep(0.02)
    check(c.status == "done" and d.status == "done", "a journal that cannot be written: the jobs still end")
    (tmp / "journal.jsonl").rmdir()
    loop.cancel()


def visits():
    print("since the last visit")
    clear()
    check(journal.since(10_000)["show"] is False, "no state: nothing")
    journal.here(10_000)
    journal.here(10_060)
    journal.record(job("render", params={"project": "nope-nope"}, progress={"scenes": [{"status": "done"}]}, result={"complete": True}, at=10_100, took=60))
    journal.here(10_120)
    check(journal.since(10_130)["show"] is False, "seen while here: no news")
    night = 10_120 + 8 * 3600
    journal.record(job("render", params={"project": "nope-nope"}, progress={"scenes": [{"status": "done"}] * 3}, result={"complete": True}, at=night - 3600, took=1800))
    journal.record(job("frame", status="error", error="нет модели", at=night - 1800, took=200))
    journal.record(job("translate", at=night - 900, took=5))
    s = journal.since(night)
    check(s["show"] and s["videos"] == 1 and s["scenes"] == 3 and s["failed"] == 1 and s["other"] == 0 and s["busy"] == 2005, "the night's news on return")
    check(s["events"][0]["status"] == "error", "failures first")
    journal.here(night + 5)
    check(journal.since(night + 10)["show"] is True, "the first input does not wipe it")
    journal.here(night + 100)
    check(journal.since(night + 110)["show"] is True, "nor the next ones")
    journal.mark_seen(night + 120)
    check(journal.since(night + 130)["show"] is False, "hidden once seen")
    journal.record(job("translate", at=night + 200))
    check(journal.since(night + 3 * 3600)["show"] is False, "small helpers alone are no news")


def stops():
    print("what waits")
    clear()
    proj = projects.create({})
    pid = proj["id"]
    proj["autopilot"] = {"paused": True}
    projects.save(proj)
    journal.mark_seen(1000)
    journal.record(job("autopilot", params={"project": pid}, result={"project": pid, "complete": False, "paused": "frames"}, at=2000))
    s = journal.since(9000)
    check(s["show"] and [w["why"] for w in s["waiting"]] == ["paused"], "a paused project waits")
    proj["autopilot"] = {"paused": False}
    projects.save(proj)
    check(journal.since(9000)["waiting"] == [], "not once it went on")


def api():
    print("endpoints")
    want = {("GET", "/api/journal"), ("GET", "/api/journal/since"), ("POST", "/api/journal/here"), ("POST", "/api/journal/seen")}
    check({(m, r.path) for r in journal.router.routes for m in r.methods} == want, "the four routes")
    check(journal.journal_here()["ok"] and journal.journal_seen()["ok"], "here, seen")
    check("events" in journal.journal_list() and "show" in journal.journal_since(), "list, since")


entries()
files()
asyncio.run(queue())
visits()
stops()
api()
print(f"{failed} failed" if failed else "all ok")
sys.exit(1 if failed else 0)
