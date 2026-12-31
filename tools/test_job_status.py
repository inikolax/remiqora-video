"""Honest job status, without a GPU or an LLM: «Снять всё» on a graph that cannot be shot ends with an error naming the
nodes (not «done»); a paused autopilot job and a running beat clip say so in progress.stage; the writer's title does not
replace a name the user typed.

    .venv\\Scripts\\python.exe tools\\test_job_status.py
"""
from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.main as main  # noqa: E402,F401 - the routes, as the server has them
from app import autopilot, beat_clip, graph, graph_api, graph_io, jobs, projects  # noqa: E402
from app.engine.comfy import EngineError  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


def _job(kind: str) -> jobs.Job:
    j = jobs.Job(id=f"t-{kind}", params={}, kind=kind, status="running", steps=0)
    j.started = time.time()
    return j


def graph_run_errors() -> None:
    print("«Снять всё» on a graph that cannot be shot")
    pids = []
    try:
        t = next(x for x in graph_io.templates() if x["id"] == "animate-photo")   # a photo node with no photo
        proj = graph_io.new_project("t", "16:9", g=graph_api._fresh_ids({"nodes": t["nodes"], "edges": t["edges"]}))
        pids.append(proj["id"])
        try:
            asyncio.run(graph.run(_job("graph"), proj["id"], None, "draft"))
            msg = None
        except EngineError as e:
            msg = str(e)
        ok(msg is not None, "the job ends with an error, not «done»")
        ok(msg is not None and "Фото" in msg or (msg or "").find("нет фото") >= 0, f"it names the node and what is missing: {msg}")
        ok(msg is not None and msg.count("«") >= 1 and "нет фото" in msg, "…as «node»: reason")

        # nothing to shoot: an output with no scene behind it
        g = {"nodes": [{"id": "o", "type": "output", "position": {"x": 0, "y": 0}, "data": {}}], "edges": []}
        p2 = graph_io.new_project("t2", "16:9", g=g)
        pids.append(p2["id"])
        try:
            asyncio.run(graph.run(_job("graph"), p2["id"], None, "draft"))
            msg = None
        except EngineError as e:
            msg = str(e)
        ok(msg is not None and msg.startswith("Нечего снимать"), f"no scenes at all: «nothing to shoot»: {msg}")

        # a graph on the user's own video has no «Сцена» node, but there is something to make: the real cause leads
        g = {"nodes": [{"id": "f", "type": "footage", "position": {"x": 0, "y": 0}, "data": {}},
                       {"id": "j", "type": "join", "position": {"x": 300, "y": 0}, "data": {"order": ["f"]}},
                       {"id": "o", "type": "output", "position": {"x": 600, "y": 0}, "data": {}}],
             "edges": [{"id": "e1", "source": "f", "sourceHandle": "clip", "target": "j", "targetHandle": "clips"},
                       {"id": "e2", "source": "j", "sourceHandle": "video", "target": "o", "targetHandle": "video"}]}
        p3 = graph_io.new_project("t3", "16:9", g=g)
        pids.append(p3["id"])
        try:
            asyncio.run(graph.run(_job("graph"), p3["id"], None, "draft"))
            msg = None
        except EngineError as e:
            msg = str(e)
        ok(msg is not None and msg.startswith("Ролик не снят"), f"own video without a file: not «no scenes»: {msg}")

        # «Снять до сюда» on a picture with no prompt, in a graph that has scenes: not «nothing to shoot», not «video»
        g3 = {"nodes": [{"id": "pic", "type": "picture", "position": {"x": 0, "y": 0}, "data": {"title": "Картинка", "seed": 1}},
                        {"id": "s", "type": "scene", "position": {"x": 300, "y": 0}, "data": {}}],
              "edges": [{"id": "e", "source": "pic", "sourceHandle": "image", "target": "s", "targetHandle": "start"}]}
        p3 = graph_io.new_project("t3", "16:9", g=g3)
        pids.append(p3["id"])
        try:
            asyncio.run(graph.run(_job("graph"), p3["id"], ["pic"], "draft"))
            msg = None
        except EngineError as e:
            msg = str(e)
        ok(msg is not None and msg.startswith("Не сделано") and "«Картинка»" in msg, f"a picture asked for alone: «not made», its reason: {msg}")

        # a finished graph (every target ready) is not an error: unfinished_why is None
        c = graph.Ctx(projects.load(pids[0]), graph.load(pids[0]))
        ok(graph.unfinished_why(c, [], set()) is None, "no targets: nothing unfinished")
    finally:
        for p in pids:
            projects.remove(p)


def autopilot_stage_marks() -> None:
    print("autopilot: a paused step and a beat clip's stage")
    pids = []
    pt = []

    def patch(obj, name, value):
        pt.append((obj, name, getattr(obj, name)))
        setattr(obj, name, value)
    try:
        proj = projects.create({"aspect": "16:9", "quality": "draft"})
        pids.append(proj["id"])
        pid = proj["id"]

        async def fake_write(job, req, p):
            return pid

        async def fake_hero(job, req, p):
            return None
        patch(autopilot, "_estimates", lambda req, p: (0, {}))
        patch(autopilot, "_write_story", fake_write)
        patch(autopilot, "_hero", fake_hero)
        req = autopilot.Autopilot(what="story", idea="a short story about a clockmaker", stops="every", hero=True)
        job = _job("autopilot")
        res = asyncio.run(autopilot.run(job, req, pid))
        ok(res.get("complete") is False and res.get("paused"), f"the run ends paused: {res}")
        ok(job.progress.get("stage") == "paused", "job.progress.stage says «paused»")

        seen = []

        async def fake_stage(job, req, p, stage, note=""):
            seen.append((stage, job.progress.get("stage")))
            job.progress["stage"] = "done"   # what a finished graph run / llm job leaves behind
            return p
        patch(beat_clip, "run_stage", fake_stage)
        patch(beat_clip, "STAGES", ("pool", "pictures", "scenes"))
        patch(beat_clip, "estimates", lambda req, p: (0, {}))
        job = _job("autopilot")
        asyncio.run(autopilot.run(job, autopilot.Autopilot(what="beat", song="x"), pid))
        ok([s for _, s in seen] == ["running"] * 3, f"beat: progress.stage is «running» at every stage's start: {seen}")
    finally:
        for obj, name, value in reversed(pt):
            setattr(obj, name, value)
        for p in pids:
            projects.remove(p)


def names() -> None:
    print("the writer's title and the project's name")
    p = {"name": "", "id": "x"}
    projects.fill_title(p, "Полуночный мотылёк")
    ok(p["name"] == "Полуночный мотылёк", "an unnamed project takes the title")
    p = {"name": "a clockmaker and a moth", "id": "x"}
    projects.fill_title(p, "Title", "a clockmaker and a moth")
    ok(p["name"] == "Title", "the name the studio gave (the idea) is replaced")
    p = {"name": "Мой ролик", "id": "x", "named": True}
    projects.fill_title(p, "Title", "Мой ролик")
    ok(p["name"] == "Мой ролик", "a name the user typed stays")
    p = {"name": "Мой ролик", "id": "x"}
    projects.fill_title(p, "Title", "idea")
    ok(p["name"] == "Мой ролик", "a name that is not the studio's own stays (older projects)")
    # the rename route sets `named`
    proj = projects.create({"aspect": "16:9", "quality": "draft"})
    try:
        proj["name"] = "idea text"
        projects.save(proj)
        main.put_project(proj["id"], main.ProjectEdit(name="Свой"))
        cur = projects.load(proj["id"])
        ok(cur["name"] == "Свой" and cur.get("named") is True, "PUT name: the name is kept and marked as the user's")
        projects.fill_title(cur, "Заголовок", "idea text")
        ok(cur["name"] == "Свой", "…so the next writer step leaves it")
    finally:
        projects.remove(proj["id"])


if __name__ == "__main__":
    graph_run_errors()
    autopilot_stage_marks()
    names()
    print("FAILED: %d" % failed if failed else "all passed")
    sys.exit(1 if failed else 0)
