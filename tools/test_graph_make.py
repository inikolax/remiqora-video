r"""«Сделать ролик» of the canvas (app/graph_make.py) without a GPU or an LLM: the queue is the real one, the writer and
the engine are stand-ins. The order of the steps, both stops and none, going on after a restart, the user's edited
scenes kept, an outdated plan asked about, an error in the middle, a cancel, a graph without a writer, a double start.

    .venv\Scripts\python.exe tools\test_graph_make.py
"""
from __future__ import annotations

import asyncio
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.main as main  # noqa: E402,F401 - the routes, as the server has them
from fastapi import HTTPException  # noqa: E402
from app import config, graph, graph_api, graph_io, graph_make, jobs, projects  # noqa: E402
from app.engine.comfy import COMFY, EngineError  # noqa: E402
from app.llm import client as llm, describe, writer  # noqa: E402
from app.planner import beat  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


tmp = Path(tempfile.mkdtemp(prefix="test_graph_make_"))
config.DATA_DIR = tmp
projects.ROOT = tmp / "projects"
projects.ROOT.mkdir()

LOG: list = []                 # what the stand-ins did, in order
BAD: dict = {}                 # node title / "writer" / "translate" -> the error it fails with
HOLD: dict = {}                # "writer" / "scene": an Event the stand-in waits on (a cancel, a double start)
MODEL = SimpleNamespace(id="stand-in.gguf", name="stand-in", mmproj="mm.gguf")


class FakeSession:
    depth = 0

    def __init__(self, *a, **kw):
        pass

    async def __aenter__(self):
        if not FakeSession.depth:
            LOG.append("llm up")
        FakeSession.depth += 1
        return SimpleNamespace(model=MODEL)

    async def __aexit__(self, *a):
        FakeSession.depth -= 1
        if not FakeSession.depth:
            LOG.append("llm down")
        return False


async def fake_write(plan, photo=None, folder=None):
    LOG.append("write")
    if "writer" in HOLD:
        await HOLD["writer"].wait()
    if "writer" in BAD:
        raise EngineError(BAD["writer"])
    p = json.loads(json.dumps(plan))
    p.update(title_ru="Море", style_en="Realistic live-action cinematic look.", audio_en="Waves.",
             cast=p.get("cast") or [{"gender": "female", "age": 30, "en": "a woman of 30", "outfit_en": "a blue coat", "ru": "", "outfit_ru": ""}])
    for s in p["scenes"]:
        s.update(kind="new", who=[1], ru=plan["idea"], beats_en=[f"The woman looks at the sea, {plan['idea']}."], place_en="A beach at sunset.", sound_en="waves")
    return p


async def fake_translate(ru, gender="", age=None, model_id=None, kind="person"):
    LOG.append("translate")
    return {"en": "a tall man", "outfit_en": "a grey suit"}


async def fake_describe(client, p, kind="person"):
    LOG.append("describe")
    return {"gender": "male", "age": 40, "en": "a man with a beard", "ru": "мужчина с бородой", "outfit_en": "a coat", "outfit_ru": "пальто"}


async def fake_make(job, c, x, a):
    n = c.by[x]
    LOG.append(n["type"])
    if FakeSession.depth:
        LOG.append("SHOT WITH THE LLM UP")
    if n["type"] == "scene" and "scene" in HOLD:
        await HOLD["scene"].wait()
    if (n["data"].get("title") or "") in BAD:
        raise EngineError(BAD[n["data"]["title"]])
    for p in (a.path, a.png, a.extra.get("phone"), a.extra.get("cover")):
        if p:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"x" * 2000)
    if n["type"] == "join":   # as the engine: its cuts beside it
        a.path.with_suffix(".json").write_text(json.dumps({"cuts": [], "clips": []}))


async def fake_cam(job, c, cam, title):
    LOG.append("cam")
    cam["path"].parent.mkdir(parents=True, exist_ok=True)
    cam["path"].write_bytes(b"x" * 2000)


async def none(*a, **kw):
    return []

writer.write, writer.translate_look, describe.describe_with = fake_write, fake_translate, fake_describe
llm.session, llm.find = FakeSession, lambda model=None: MODEL
graph._make, graph._draw_cam, graph._encode_ahead, graph.face_audit = fake_make, fake_cam, none, none
COMFY.problems = lambda: []
COMFY.interrupt = none


def node(nid, typ, data=None, x=0, y=0):
    return {"id": nid, "type": typ, "position": {"x": x, "y": y}, "data": data or {}}


def edge(s, sp, t, tp):
    return {"id": f"{s}-{t}-{tp}", "source": s, "sourceHandle": sp, "target": t, "targetHandle": tp}


def story(name: str, writer_data=None, extra=None, wires=None) -> str:
    """An idea and a writer; the hero with a look, unless others are given: their portrait and the scenes' frames are drawn."""
    if extra is None:
        extra, wires = [node("h", "hero", {"title": "Она", "en": "a woman of 30", "gender": "female", "age": 30}, 0, 300)], [edge("h", "look", "w", "cast")]
    g = {"rev": 0, "nodes": [node("i", "idea", {"text": "у моря"}), node("w", "writer", {"seconds": 10, "mode": "one", **(writer_data or {})}, 380), *extra],
         "edges": [edge("i", "text", "w", "idea"), *wires]}
    return graph_io.new_project(name, "16:9", g=g)["id"]


def status(pid: str) -> dict:
    return graph_api.nodes_state(pid)["make"]


def press(pid: str, **kw) -> jobs.Job:
    LOG.clear()
    return jobs.JOBS[graph_api.nodes_make(pid, graph_api.MakeRequest(**kw))["id"]]


async def end(j: jobs.Job) -> jobs.Job:
    for _ in range(2000):
        if j.status not in ("queued", "running") and not jobs.busy():
            return j
        await asyncio.sleep(0.005)
    raise RuntimeError("the job hangs")


async def go(pid: str, **kw) -> jobs.Job:
    return await end(press(pid, **kw))


def refused(pid: str, code: int, **kw) -> dict:
    try:
        press(pid, **kw)
    except HTTPException as e:
        return e.detail if e.status_code == code else {}
    return {}


def kinds() -> list:
    """The log with the repeats of a step in one."""
    return [x for i, x in enumerate(LOG) if not i or LOG[i - 1] != x]


def of(pid: str, t: str) -> list[dict]:
    return [n for n in graph.load(pid)["nodes"] if n["type"] == t]


def data(pid: str, nid: str, **kv) -> None:
    graph.update(pid, lambda g: graph.node(g, nid)["data"].update(kv))


async def both_stops() -> str:
    print("both stops: script -> frames -> the video")
    pid = story("обе остановки")
    st = status(pid)
    ok(st["next"] == "script" and st["stops"] == {"script": True, "frames": True} and st["stopped"] is None, f"a new graph: the script is next, both stops on ({st})")
    ok(st["seconds"] and st["seconds"] >= 40, f"the script's time is known ({st['seconds']})")
    j = await go(pid)
    ok(j.status == "done" and j.result.get("stopped") == "script", f"the job ends at the script ({j.status}, {j.result}, {j.error})")
    ok(kinds() == ["llm up", "write", "llm down"], f"only the writer worked, and it is down ({kinds()})")
    ok(len(of(pid, "scene")) == 2 and of(pid, "output") and of(pid, "picture"), "its scenes, frames and output are on the canvas")
    st = status(pid)
    ok(st["stopped"] == "script" and st["next"] == "frames" and st["seconds"], f"the button goes on with the frames ({st})")
    ok(not jobs.busy() and not [x for x in jobs.JOBS.values() if x.status in ("queued", "running")], "the queue is free at a stop")
    j = await go(pid)
    ok(j.result.get("stopped") == "frames" and kinds() == ["picture"], f"then the pictures alone ({kinds()}, {j.error})")
    ok(status(pid)["next"] == "shoot" and status(pid)["stopped"] == "frames", "the shooting is left")
    j = await go(pid)
    ok(j.status == "done" and kinds() == ["scene", "join", "output"], f"then the scenes, the join, the output ({kinds()}, {j.error})")
    ok(status(pid)["next"] == "done" and status(pid)["stopped"] is None, "all done, no stop is remembered")
    return pid


async def restart(pid0: str) -> None:
    print("the state is read, not remembered: a restart, a node run by hand")
    pid = story("перезапуск")
    await go(pid)
    jobs.JOBS.clear()          # a restart: no job, no result in memory
    pic = of(pid, "picture")
    first = next(n for n in pic if n["data"].get("hero"))
    j = jobs.JOBS[graph_api.nodes_run(pid, graph_api.RunRequest(targets=[first["id"]]))["id"]]
    await end(j)
    n_left = status(pid)["frames"]
    j = await go(pid)
    ok(j.result.get("stopped") == "frames" and LOG.count("picture") == n_left == len(pic) - 1, f"the picture drawn by hand is not drawn again ({LOG.count('picture')} of {len(pic)})")
    projects.update(pid, lambda p: p.pop("graph_make"))   # even its own memory lost
    j = await go(pid)
    ok(j.status == "done" and "write" not in LOG and "picture" not in LOG and LOG.count("scene") == 2, f"goes on with the scenes ({kinds()})")
    j = await go(pid0)
    ok(j.status == "done" and LOG == [], "a finished graph: nothing is made again")


async def stops_off() -> None:
    print("the stops off")
    pid = story("без остановок")
    st = graph_api.nodes_make_stops(pid, graph_api.MakeStops(script=False))
    ok(st["stops"] == {"script": False, "frames": True} and st["seconds"] is None, f"one off, the time ahead is not known ({st})")
    ok(graph_api.nodes_make_stops(pid, graph_api.MakeStops(frames=False))["stops"] == {"script": False, "frames": False}, "both off")
    j = await go(pid)
    ok(j.status == "done" and kinds() == ["llm up", "write", "llm down", "picture", "scene", "join", "output"], f"one press to the video ({kinds()}, {j.error})")
    ok("SHOT WITH THE LLM UP" not in LOG and status(pid)["next"] == "done", "the writer is out of the memory before the shooting")
    ok(status(pid)["stops"] == {"script": False, "frames": False}, "the project remembers its stops")


async def edits() -> None:
    print("the user's edits")
    pid = story("правки")
    await go(pid)
    pr = of(pid, "prompt")[0]
    data(pid, pr["id"], text="My own scene.")
    await go(pid)
    j = await go(pid)
    ok(j.status == "done" and graph.node(graph.load(pid), pr["id"])["data"]["text"] == "My own scene.", "an edited scene is shot as it is")
    data(pid, "i", text="в горах")
    st = status(pid)
    ok(st["ask"] == [{"id": "w", "title": "Сценарист", "why": "stale", "write": True}], f"another idea: it asks ({st['ask']})")
    d = refused(pid, 409)
    ok(isinstance(d, dict) and d.get("ask") and "Сценарист" in d.get("message", ""), "without an answer nothing starts")
    ok(LOG == [] and graph.node(graph.load(pid), "w")["data"]["plan"]["idea"] == "у моря", "the plan is not rewritten")
    j = await go(pid, plan="keep")
    ok(j.status == "done" and "write" not in LOG and status(pid)["ask"] == [], f"«as it is»: no writer, not asked again ({j.error})")
    data(pid, "i", text="в пустыне")
    ok(len(status(pid)["ask"]) == 1, "yet another idea: asked again")
    j = await go(pid, plan="redo")
    texts = [n["data"]["text"] for n in of(pid, "prompt")]
    ok(j.result.get("stopped") == "script" and LOG.count("write") == 1, f"«rewrite»: written and stopped for a look ({j.error})")
    ok("My own scene." in texts and any("в пустыне" in t for t in texts), "the edited scene stays, the other has the new text")
    ok(status(pid)["ask"] == [] and any("оставлены" in x for x in j.progress.get("notes", [])), "it says which edits are kept")
    # rewritten by hand and not expanded: the scenes are the old plan's
    w = graph.node(graph.load(pid), "w")["data"]["plan"]
    w["scenes"][1]["beats_en"] = ["She turns away from the sea."]
    data(pid, "w", plan=w)
    ok([a["why"] for a in status(pid)["ask"]] == ["newer"], "a plan newer than its scenes: it asks")
    j = await go(pid, plan="redo")
    ok("write" not in LOG and any("turns away" in n["data"]["text"] for n in of(pid, "prompt")), "«expand again»: laid out without the writer")
    # the canvas' JSON writes 5.0 as 5: not another plan
    def js(v):
        return {k: js(x) for k, x in v.items()} if isinstance(v, dict) else [js(x) for x in v] if isinstance(v, list) else int(v) if isinstance(v, float) and v == int(v) else v
    data(pid, "w", plan=js(graph.node(graph.load(pid), "w")["data"]["plan"]))
    ok(status(pid)["ask"] == [], "a save of the page does not make the plan another one")


async def old_graphs() -> None:
    print("older graphs, a writer aside")
    pid = story("старый")
    await go(pid)
    graph.update(pid, lambda g: graph.node(g, "w")["data"].pop("laid"))
    ok(status(pid)["next"] == "frames" and status(pid)["ask"] == [], "a graph expanded before `laid`: its scenes are taken as they are")
    graph.update(pid, lambda g: g["nodes"].append(node("w2", "writer", {}, 0, 900)))
    ok(status(pid)["next"] == "frames", "an empty writer put aside is not a step")
    ok(not graph_make.left(projects.load(pid), graph.load(pid))["write"], "… and not written")

    def cut(g):
        gone = {n["id"] for n in g["nodes"] if n["data"].get("from") == "w" and n["type"] in ("scene", "prompt", "picture")}
        g["nodes"] = [n for n in g["nodes"] if n["id"] not in gone] + [node("mp", "prompt", {"text": "A cat."}), node("ms", "scene", {"takes": [5]})]
        jn = next(n["id"] for n in g["nodes"] if n["type"] == "join")
        g["edges"] = [e for e in g["edges"] if e["source"] not in gone and e["target"] not in gone] + [edge("mp", "text", "ms", "prompt"), edge("ms", "clip", jn, "clips")]
        graph.node(g, "w")["data"]["laid"] = graph.plan_sig(graph.node(g, "w"))
    graph.update(pid, cut)
    j = await go(pid)
    ok(j.status == "done" and LOG.count("scene") == 1 and len(of(pid, "scene")) == 1, f"the writer's scenes the user took out do not come back ({kinds()}, {j.error})")
    # the same canvas from before `laid`: it is not known that the user took them out
    graph.update(pid, lambda g: graph.node(g, "w")["data"].pop("laid"))
    ok([(a["id"], a["why"], a["write"]) for a in status(pid)["ask"]] == [("w", "apart", False)], f"without `laid`: asked ({status(pid)['ask']})")
    d = refused(pid, 409)
    ok("не от этого сценариста" in d.get("message", "") and len(of(pid, "scene")) == 1, "nothing starts before the answer")
    j = await go(pid, plan="keep")
    ok(j.status == "done" and len(of(pid, "scene")) == 1 and status(pid)["ask"] == [], f"«as it is»: the own scene alone, not asked again ({j.error})")
    data(pid, "i", text="на крыше")
    ok([(a["why"], a["write"]) for a in status(pid)["ask"]] == [("apart", True)], "another idea: asked again, the answer would write first")
    j = await go(pid, plan="redo")
    ok(j.result and j.result.get("stopped") == "script" and LOG.count("write") == 1 and len(of(pid, "scene")) == 3, f"«add its scenes»: beside the own one ({kinds()}, {j.error})")
    ok(status(pid)["ask"] == [], "... and they are its own now")


async def from_elsewhere() -> None:
    print("a writer whose scenes are not here: an own template, a copy")
    pid = story("шаблон")
    await go(pid)
    g = graph.load(pid)
    away = ("file", "photo", "poster", "plan", "sig", "from", "scene")   # lib/templates.ts KEEP_OUT
    tpl = {"rev": 0, "edges": g["edges"], "nodes": [{**n, "data": {k: v for k, v in n["data"].items() if k not in away}} for n in g["nodes"]]}
    p2 = graph_io.new_project("из шаблона", "16:9", g=json.loads(json.dumps(tpl)))["id"]
    ok([(a["why"], a["write"]) for a in status(p2)["ask"]] == [("apart", True)] and not graph_make.left(projects.load(p2), graph.load(p2))["write"], "the template's scenes are here, their writer is asked about")
    data(p2, "w", laid=None)
    ok(len(status(p2)["ask"]) == 1, "... a template saved before `laid` too")
    await go(p2, plan="keep")
    j = await go(p2)
    ok(j.status == "done" and [len(of(p2, t)) for t in ("scene", "join", "output")] == [2, 1, 1] and LOG.count("scene") == 2, f"«as it is»: one video, not two ({kinds()}, {j.error})")

    def copy(g):
        w = graph.node(g, "w")
        g["nodes"] += [node("w2", "writer", {**json.loads(json.dumps(w["data"])), "title": "Копия"}), node("i2", "idea", {"text": "совсем другое"})]
        g["edges"].append(edge("i2", "text", "w2", "idea"))
    graph.update(pid, copy)
    ok([(a["id"], a["why"]) for a in status(pid)["ask"]] == [("w2", "apart")], f"a copied writer with another idea: asked, not passed over ({status(pid)['ask']})")
    j = await go(pid, plan="redo")
    ok(LOG.count("write") == 1 and len(of(pid, "scene")) == 4, f"... and written on the answer ({j.error})")

    def second(g):
        g["nodes"] += [node("w3", "writer", {"seconds": 10, "mode": "none"}), node("i3", "idea", {"text": "третье"})]
        g["edges"].append(edge("i3", "text", "w3", "idea"))
    graph.update(pid, second)
    r = graph_make.left(projects.load(pid), graph.load(pid))
    ok(r["write"] == ["w3"] and not r["ask"], "a new writer beside others that have their scenes: simply written")


async def double_press() -> None:
    print("two presses at once")

    async def both(fn) -> list:
        """Six presses in threads, as the routes run; another project's job holds the queue till all are answered."""
        gate = asyncio.Event()
        first = jobs.submit_task("write", {"project": "another"}, lambda job: gate.wait())

        def one():
            try:
                return fn()["id"]
            except HTTPException as e:
                return e.status_code
        got = await asyncio.gather(*(asyncio.to_thread(one) for _ in range(6)))
        gate.set()
        await end(first)
        return got
    pid = story("двойной клик")
    find = llm.find
    llm.find = lambda model=None: (time.sleep(0.05), MODEL)[1]   # as slow as a real scan of the models: the hole was here
    try:
        for name, fn in (("«Сделать ролик»", lambda: graph_api.nodes_make(pid, graph_api.MakeRequest())),
                         ("«Написать»", lambda: graph_api.nodes_llm(pid, graph_api.LlmRequest(ids=["w"]))),
                         ("«Снять всё»", lambda: graph_api.nodes_run(pid, graph_api.RunRequest()))):
            got = await both(fn)
            ids = [x for x in got if isinstance(x, str)]
            ok(len(ids) == 1 and got.count(409) == 5, f"{name}: one job, the others refused ({got})")
            for x in ids:
                await end(jobs.JOBS[x])
    finally:
        llm.find = find
    pid = story("остановка на месте")
    got = await both(lambda: graph_api.nodes_make(pid, graph_api.MakeRequest()))
    await end(jobs.JOBS[next(x for x in got if isinstance(x, str))])
    ok(status(pid)["stopped"] == "script", "the stop after the script is not passed")


async def errors() -> None:
    print("errors and a cancel")
    pid = story("ошибка")
    BAD["writer"] = "модель упала"
    j = await go(pid)
    ok(j.status == "error" and "Сценарист" in (j.error or "") and "модель упала" in j.error, f"the writer fails: the job says who and why ({j.error})")
    n = graph_api.nodes_state(pid)["nodes"]["w"]
    ok(n["state"] == "error" and "модель упала" in n["error"] and status(pid)["stopped"] == "error", "… and so does its node")
    BAD.clear()
    j = await go(pid)
    ok(j.result and j.result.get("stopped") == "script" and graph_api.nodes_state(pid)["nodes"]["w"]["state"] == "ready", "pressed again: written, the error is gone")
    title = next(n["data"]["title"] for n in of(pid, "picture") if isinstance(n["data"].get("scene"), int))
    BAD[title] = "нет памяти"
    j = await go(pid)
    ok(j.status == "error" and title in j.error and LOG.count("scene") == 0, f"a frame fails: the scenes are not shot over it ({j.error})")
    ok([n["error"] for n in graph_api.nodes_state(pid)["nodes"].values() if n["state"] == "error"] == ["нет памяти"], "the error is on the frame's node")
    BAD.clear()
    j = await go(pid)
    ok(j.result.get("stopped") == "frames" and LOG == ["picture"], f"fixed: only that frame ({LOG})")
    st = of(pid, "scene")[1]["data"]["title"]
    BAD[st] = "сцена не вышла"
    j = await go(pid)
    ok(j.status == "error" and LOG.count("scene") == 2 and "join" not in LOG, f"a scene fails: the others are shot ({kinds()})")
    BAD.clear()
    j = await go(pid)
    ok(j.status == "done" and kinds() == ["scene", "join", "output"] and LOG.count("scene") == 1, f"then the rest ({kinds()})")

    pid = story("отмена")
    HOLD["writer"] = asyncio.Event()
    j = press(pid)
    while "write" not in LOG:
        await asyncio.sleep(0.005)
    jobs.cancel(j.id)
    await end(j)
    HOLD.clear()
    ok(j.status == "cancelled" and FakeSession.depth == 0 and status(pid)["stopped"] == "cancel" and status(pid)["next"] == "script", "«Стоп» while writing: the model is down, the script is next again")
    await go(pid)
    await go(pid)
    HOLD["scene"] = asyncio.Event()
    j = press(pid)
    while "scene" not in LOG:
        await asyncio.sleep(0.005)
    print("a double start")
    ok("уже" in str(refused(pid, 409)), "the button again: refused")
    try:
        graph_api.nodes_run(pid, graph_api.RunRequest())
        ok(False, "«Снять всё» meanwhile: refused")
    except HTTPException as e:
        ok(e.status_code == 409, "«Снять всё» meanwhile: refused")
    jobs.cancel(j.id)
    await end(j)
    HOLD.clear()
    j = jobs.retry(j.id)
    ok("уже" in str(refused(pid, 409)), "a queued job counts too")
    await end(j)
    ok(j.status == "done" and status(pid)["next"] == "done", f"«Повторить» of the cancelled job finishes it ({j.error})")


async def stop_after() -> None:
    print("«Остановить после текущего узла»")
    pid = story("после узла")
    await go(pid)
    await go(pid)
    HOLD["scene"] = asyncio.Event()
    j = press(pid)
    while "scene" not in LOG:
        await asyncio.sleep(0.005)
    j.stop_after = True
    HOLD["scene"].set()
    await end(j)
    HOLD.clear()
    ok(j.status == "done" and LOG.count("scene") == 1 and status(pid)["stopped"] == "hand" and status(pid)["next"] == "shoot", f"one scene shot, the rest waits ({kinds()})")


async def no_writer() -> None:
    print("a graph without a writer")
    g = {"rev": 0, "nodes": [node("p", "prompt", {"text": "A cat on a roof."}), node("s", "scene", {"takes": [3]}), node("j", "join"), node("o", "output")],
         "edges": [edge("p", "text", "s", "prompt"), edge("s", "clip", "j", "clips"), edge("j", "video", "o", "video")]}
    pid = graph_io.new_project("без сценариста", "16:9", g=g)["id"]
    ok(status(pid)["next"] == "shoot", "it starts at the shooting")
    j = await go(pid)
    ok(j.status == "done" and kinds() == ["scene", "join", "output"], f"no stop on the way ({kinds()}, {j.error})")
    data(pid, "p", text="A dog on a roof.")
    data(pid, "s", size="wide")
    ok(status(pid)["next"] == "frames", "a scene with its camera set: its first frame is a frame to look at")
    j = await go(pid)
    ok(j.result.get("stopped") == "frames" and LOG == ["cam"], f"drawn before the stop ({LOG}, {j.error})")
    j = await go(pid)
    ok(j.status == "done" and "cam" not in LOG and status(pid)["next"] == "done", f"… and not again ({kinds()})")
    pid = graph_io.new_project("пустой", "16:9", g={"rev": 0, "nodes": [node("n", "note")], "edges": []})["id"]
    ok(status(pid)["next"] == "none" and "Нечего" in str(refused(pid, 400)), "nothing to make: said")


async def heroes() -> None:
    print("the heroes first")
    pid = story("герои", {"mode": "several"}, [node("h1", "hero", {"title": "Он", "ru": "высокий мужчина"}, 0, 200), node("h2", "hero", {"title": "Друг", "photo": "h.png"}, 0, 400),
                                              node("spare", "hero", {"photo": "h.png"}, 0, 900)],
                [edge("h1", "look", "w", "cast"), edge("h2", "look", "w", "cast")])
    from PIL import Image
    Image.new("RGB", (64, 64), (9, 9, 9)).save(projects.folder(pid) / "h.png")
    j = await go(pid)
    ok(j.result and kinds() == ["llm up", "translate", "describe", "write", "llm down"], f"words, photos, then the script - one model load ({kinds()}, {j.error})")
    ok(LOG.count("describe") == 1, "a hero wired to nothing is not described")
    pid = story("без внешности", None, [node("h", "hero", {"title": "Он"}, 0, 200)], [edge("h", "look", "w", "cast")])
    j = await go(pid)
    ok(j.status == "error" and "герой без внешности" in j.error and not of(pid, "scene"), f"a hero with nothing: said, not skipped ({j.error})")


async def other_writers() -> None:
    print("the pool writer and the screenplay")
    from app import graph_beat

    async def pool(client, proj, c, w):
        LOG.append("pool")
        s = [{"title": f"shot {k}", "framing": "medium", "role": "atmos", "picture_en": "A masked figure.", "motion_en": "Slow push in."} for k in range(2)]
        return {"pool": s, "sig": graph_beat.sig(c, w), "seed": 1, "style": beat.styles()[0], "mstyle": beat.styles()[1]}
    graph_beat.write = pool
    pid = graph_io.new_project("пул", "9:16", g={"rev": 0, "nodes": [node("i", "idea", {"text": "техно"}), node("pw", "pool_writer")], "edges": [edge("i", "text", "pw", "idea")]})["id"]
    j = await go(pid)
    ok(j.result and j.result.get("stopped") == "script" and "pool" in LOG and len(of(pid, "scene")) == 2, f"the pool: written and laid out ({j.error})")
    j = await go(pid)
    ok(j.result and j.result.get("stopped") == "frames" and LOG == ["picture", "picture"], f"its pictures ({LOG}, {j.error})")
    pid = graph_io.new_project("пул 2", "9:16", g={"rev": 0, "nodes": [node("i", "idea", {"text": "техно"}), node("pw", "pool_writer", {"pool": [{"title": "мой", "picture_en": "Mine."}], "sig": "old"})],
                                                 "edges": [edge("i", "text", "pw", "idea")]})["id"]
    ok([a["id"] for a in status(pid)["ask"]] == ["pw"], "an outdated pool may hold the user's shots: asked, not rewritten")

    async def tr(client, todo, seed=1):
        LOG.append("play translate")
        return {t: "English" for _, t in todo}
    writer.translate_screenplay = tr
    text = "СЦЕНА 1. Кухня, утро.\nМАША (сердито): Где кофе?\n— Маша открывает шкаф."
    pid = graph_io.new_project("сценарий", "16:9", g={"rev": 0, "nodes": [node("h", "hero", {"title": "Маша", "en": "a woman"}), node("sp", "screenplay", {"text": text})],
                                                   "edges": [edge("h", "look", "sp", "cast")]})["id"]
    j = await go(pid)
    ok(j.result and j.result.get("stopped") == "script" and LOG.count("play translate") == 1 and of(pid, "scene"), f"an own screenplay: translated and laid out ({kinds()}, {j.error})")
    data(pid, "sp", text=text + "\nМАША: Нашла!")
    ok([a["why"] for a in status(pid)["ask"]] == ["newer"], "its text changed after: asked")


async def run_all() -> None:
    queue = asyncio.create_task(jobs.worker())
    try:
        pid = await both_stops()
        await restart(pid)
        await stops_off()
        await edits()
        await old_graphs()
        await from_elsewhere()
        await double_press()
        await errors()
        await stop_after()
        await no_writer()
        await heroes()
        await other_writers()
    finally:
        queue.cancel()

if __name__ == "__main__":
    try:
        asyncio.run(run_all())
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("FAILED: %d" % failed if failed else "all passed")
    sys.exit(1 if failed else 0)
