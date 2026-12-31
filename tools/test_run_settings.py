"""«Настройки» changed while a job runs (no GPU, no processes): the job ends on the settings it began with, so every shot
and picture lies under the key of the model that made it; a picture the chosen model can't draw is said on the clip.

  .venv/Scripts/python.exe tools/test_run_settings.py
"""
import asyncio
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")

import app.main as main  # noqa: E402,F401  (the whole app: its modules import each other in this order)
from app import autopilot, checks, clip_api, config, frames, graph, graph_io, hero, jobs, picture, places, projects, render, settings  # noqa: E402
from app.engine import graphs, other_graphs  # noqa: E402

_tmp = tempfile.TemporaryDirectory()
TMP = Path(_tmp.name)
config.DATA_DIR, projects.ROOT, config.COMFY_INPUT, settings.FILE = TMP, TMP / "projects", TMP / "input", TMP / "settings.json"
projects.ROOT.mkdir()
config.COMFY_INPUT.mkdir()
OLD, NEW = "minimax_h3_fl2va_pruned_int8_convrot.safetensors", "my_own_TURBO.safetensors"
config.H3_UNET, config.PIC_TEXT_MODEL, config.PIC_REF_MODEL, config.MOSS_STEPS = OLD, "krea2", "flux2", 50
BAD = 0


def ok(cond, text):
    global BAD
    BAD += not cond
    print(("ok   " if cond else "FAIL ") + text)


async def in_queue(kind, fn, change):
    """`fn(job, at, go)` as the queue runs it; `change` is «Настройки» saved beside it, in a task of its own as a request
    is, once the job says `at`."""
    job = jobs.Job(id=kind, params={}, kind=kind)
    at, go = asyncio.Event(), asyncio.Event()

    async def page():
        await at.wait()
        settings.apply(change)
        seen.update({k: getattr(config, k) for k in change})
        go.set()
    side = asyncio.create_task(page())
    jobs._tasks[job.id] = lambda j: fn(j, at, go)
    await jobs._run(job)
    side.cancel()
    return job

seen: dict = {}

print("three scenes, the H3 weights changed during the second")
checks.check_clip = lambda *a, **k: []
render.lift_quiet = lambda *a, **k: None


async def nothing(*a, **k):
    return []


render.encode_ahead = nothing
N = 3
nodes = [x for i in range(N) for x in (
    {"id": f"p{i}", "type": "prompt", "position": {"x": 0, "y": 0}, "data": {"text": f"A quiet lake at dawn {i}."}},
    {"id": f"s{i}", "type": "scene", "position": {"x": 0, "y": 0}, "data": {"title": f"S{i}", "takes": [5], "take": 0, "retakes": 0}})]
edges = [{"id": f"e{i}", "source": f"p{i}", "sourceHandle": "text", "target": f"s{i}", "targetHandle": "prompt"} for i in range(N)]
pid = graph_io.new_project("x", "16:9", g={"rev": 0, "nodes": nodes, "edges": edges})["id"]
built: list[tuple] = []


def states() -> set:
    a = graph.evaluate(graph.Ctx(projects.load(pid), graph.load(pid), "draft"))
    return {v.state for k, v in a.items() if k[0] == "s"}


async def run_graph(job, at, go):
    async def shoot(job, prompt, w, h, length, seed, loras, first, name, quality, *a, **k):
        if len(built) == 1:
            at.set()
            await go.wait()
        built.append((config.H3_UNET, graphs.h3_turbo_lora()))   # what jobs.scene_graph would be built from
        out = TMP / "engine"
        out.mkdir(exist_ok=True)
        files = [out / f"{name.rsplit('/', 1)[-1]}{x}" for x in (".mp4", ".png")]
        for f in files:
            f.write_bytes(b"x")
        return files
    jobs.shoot = shoot
    return await graph.run(job, pid, [f"s{i}" for i in range(N)], "draft")

job = asyncio.run(in_queue("graph", run_graph, {"H3_UNET": NEW}))
ok(job.status == "done" and not (job.result or {}).get("errors"), f"the run ends without an error ({job.error})")
ok({v["status"] for k, v in job.progress["nodes"].items() if k[0] == "s"} == {"done"} and len(built) == N, "every scene is done, shot once")
ok(len(set(built)) == 1 and built[0][0] == OLD and built[0][1], "all three on the weights the run began with, their Turbo LoRA too")
ok(seen["H3_UNET"] == NEW == config.H3_UNET, "the page sees the new weights at once, they are the next run's")
ok(states() == {"todo"}, "with the new weights the scenes are to be shot anew")
config.H3_UNET = OLD
ok(states() == {"ready"}, "back on the old ones all three are found by their keys")

print("a picture's variants, the model changed between the first and the second")


def picture_art(by_ref: bool):
    c = graph.Ctx.__new__(graph.Ctx)
    c.folder, c.pw, c.ph, c.w, c.auto_outfit, c.failed = TMP, 64, 64, 64, set(), {}
    c.by, c.memo = {"p": {"id": "p", "type": "picture", "data": {"prompt": "a cat", "seed": 1, **({"model": "flux2"} if by_ref else {})}}}, {}
    c.inputs = lambda *_: []
    return c, graph._evaluate(c, c.by["p"], set())


for by_ref, was, change in ((False, "krea2", {"PIC_TEXT_MODEL": "moss", "MOSS_STEPS": 10}), (True, "flux2", {"PIC_REF_MODEL": "flux3"})):
    who: list = []

    async def run_variants(job, at, go):
        async def draw(dest, model):
            if len(who) == 1:
                at.set()
                await go.wait()
            who.append(model)
            dest.write_bytes(model.encode())

        async def generate(job, prompt, seed, w, h, dest, loras=(), pick=None):
            await draw(dest, picture.text_model(pick))
            return []

        async def edit(job, prompt, refs, seed, w, h, dest, loras=(), pick=None):
            await draw(dest, picture.edit_model(pick))
        picture.generate, picture.edit = generate, edit
        hero.faces_on = lambda *a: 0 if len(who) == 1 else 1
        c, a = picture_art(by_ref)
        await graph._draw_variants(job, c, "p", a, "a cat", {"mode": "portrait"}, 3)
    job = asyncio.run(in_queue("graph", run_variants, change))
    ok(job.status == "done" and set(who) == {was} and len(who) > 1, f"every variant by the model the job began with: {who}")
    ok(picture_art(by_ref)[1].state == "todo", "nothing lies under the new model's key")
    settings.apply({"PIC_TEXT_MODEL": "krea2", "PIC_REF_MODEL": "flux2"})
    ok(picture_art(by_ref)[1].path.read_bytes() == was.encode(), "the old key holds the old model's picture")

print("a node with no model of its own is drawn by the one its key was made with, even outside a job")
picks = []


async def keep(job, prompt, *a, **k):
    picks.append(a[-1])
    a[-3].write_bytes(b"x")
    return []
picture.generate = picture.edit = keep
graph.picture_judge = lambda *a: None
for by_ref, was in ((False, "krea2"), (True, "flux2")):
    c, a = picture_art(by_ref)
    settings.apply({"PIC_TEXT_MODEL": "moss", "PIC_REF_MODEL": "flux3"})
    asyncio.run(graph._make(jobs.Job(id="m", params={}), c, "p", a))
    ok(picks[-1] == was == a.drawer, f"drawn by {picks[-1]}")
    settings.apply({"PIC_TEXT_MODEL": "krea2", "PIC_REF_MODEL": "flux2"})

print("the frozen view")
config.MOSS_STEPS = 10
with config.frozen(("MOSS_STEPS",)):
    config.MOSS_STEPS = 33
    ok(config.MOSS_STEPS == 10 == getattr(config, "MOSS_STEPS"), "read by name or by getattr")

    async def in_thread():
        return await asyncio.to_thread(lambda: config.MOSS_STEPS)
    ok(asyncio.run(in_thread()) == 10, "a thread of the job sees the same")
ok(config.MOSS_STEPS == 33, "after it the new value")
ok({"H3_UNET", "LTX23_CKPT", "KREA_STEPS", "MOSS_CFG", "PIC_TEXT_MODEL", "PIC_REF_MODEL"} <= set(settings.RUN_KEYS)
   and "LLM_MODEL" not in settings.RUN_KEYS, "what a run keeps")

print("LTX 2.3 distilled goes without the LoRA")
for ck, has in (("ltx-2.3-22b-dev-fp8.safetensors", True), ("ltx-2.3-22b-Distilled.safetensors", False)):
    config.LTX23_CKPT = ck
    for g in (other_graphs.ltx23("a", 960, 544, 121, 1, "x"), other_graphs.ltx_facefix("a", 512, 512, 121, 1, "x", "v.mp4", [], 1.0, "0.4, 0.0"),
              other_graphs.ltx_ic("ltx23", "a", 960, 544, 121, 1, "x", "v.mp4", [("ic.safetensors", 1.0)])):
        links = all(v[0] in g for n in g.values() for v in n["inputs"].values() if isinstance(v, list) and v and isinstance(v[0], str))
        ok(("lora_distilled" in g) == has and links, f"{ck}: {'with' if has else 'without'} its node, every link leads to a node")

print("a picture the chosen model can't draw is said on the clip")


def project(clip: bool) -> str:
    x = projects.create({"aspect": "16:9"})
    x["plan"] = {"mode": "several", "cast": [{"name": "A", "en": "a woman", "photo": "a.png"}, {"name": "B", "en": "a man"}],
                 "places": [{"id": "p1", "name_ru": "Дом", "en": "a house"}],
                 "scenes": [{"id": "a", "index": 0, "kind": "new", "who": [1], "start": 0, "end": 5}], **({"clip": {}} if clip else {})}
    projects.save(x)
    return x["id"]


picture.problem, picture.edit_problem = (lambda m=None: "no MOSS files"), (lambda m=None: "no FLUX files")
frames.auto_draw = lambda plan, s: True
job = jobs.Job(id="n", params={}, kind="clip")
a = project(True)
asyncio.run(clip_api.draw_places(job, a))
asyncio.run(clip_api.draw_frames(job, a))
ok(projects.load(a)["plan"]["clip"] == {"places_error": "no MOSS files", "frames_error": "no FLUX files"}, "a clip: the places and the frames, each with its reason")
b = project(False)
asyncio.run(clip_api.draw_places(job, b))
req = autopilot.Autopilot(what="story", idea="two people in a house", ask=False)
x = projects.load(b)
x["settings"]["photo"] = "a.png"   # hero 1 is on the user's photo
projects.save(x)
asyncio.run(autopilot._hero(job, req, b))
ok(projects.load(b)["autopilot"]["notes"] == {"places_error": "no MOSS files", "draw_error": "no FLUX files"}, "a story from text: in the autopilot's notes, the portraits too")
picture.edit_problem, autopilot._tries, autopilot._best = (lambda m=None: None), nothing, (lambda *a, **k: None)
asyncio.run(autopilot._hero(job, req, b))
ok(projects.load(b)["autopilot"]["notes"]["draw_error"] == "no MOSS files", "the photo's tries drawn, the second hero's portrait not: said too")
picture.edit_problem = lambda m=None: "no FLUX files"
picture.problem, places.draw = (lambda m=None: None), nothing
asyncio.run(clip_api.draw_places(job, a))
ok(projects.load(a)["plan"]["clip"] == {"frames_error": "no FLUX files"}, "drawn the next time: the note goes")

_tmp.cleanup()
print("FAILED" if BAD else "all ok")
sys.exit(1 if BAD else 0)
