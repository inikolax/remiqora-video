r"""The checks built into the canvas's nodes (2026-12-11): the shared shoot -> check -> retake -> pick loop
(shotcheck.run, render.run's rules: a singer's still lips, a severe problem, a still singer - handheld - one more take,
the better kept; a budget; a hopeless hero miss; a cached shot; a registered detector), the «Сцена»'s «Пересъёмок» on
a canvas run (every take stays the node's, the better is its take, the record next to the takes), the «Картинка»'s
«Вариантов» (the likest face kept, the record, a portrait's one face, no face to judge - one draw), the face audit of
a «Склейка» on by default, the track's loudness at the «Выход» (post.loudnorm on a real little video).
No GPU, no ComfyUI: the engine's shot and the pictures are stubs.

    .venv\Scripts\python.exe tools\test_graph_checks.py
"""
from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.main as main  # noqa: E402,F401 - the routes, as the server has them
from app import checks, config, frames, graph, graph_io, jobs, picture, picture_checks, post, projects, render, shotcheck  # noqa: E402
from app.checks import Problem  # noqa: E402
from PIL import Image  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


tmp = Path(tempfile.mkdtemp(prefix="test_graph_checks_"))
config.DATA_DIR = tmp
projects.ROOT = tmp / "projects"
projects.ROOT.mkdir()
config.COMFY_INPUT = tmp / "input"
config.COMFY_INPUT.mkdir()

# ---------------------------------------------------------------------------------------------------------------
print("the shared loop (shotcheck.run)")
BAD: dict[int, list] = {}      # seed -> the problems its take has
LIPS: dict[int, float] = {}    # seed -> its lips' motion
SEED_OF: dict[str, int] = {}   # a take's mp4 name -> its seed
real_check_clip = checks.check_clip


def fake_check(mp4, reference=None, hero=None, framing=None, people=False):
    return [Problem(**p) if isinstance(p, dict) else p for p in BAD.get(SEED_OF.get(Path(mp4).name, -1), [])]


checks.check_clip = fake_check


def take(seed: int, cached: bool = False) -> dict:
    name = f"t{seed}.mp4"
    SEED_OF[name] = seed
    return {"key": f"k{seed}", "mp4": tmp / name, "png": tmp / f"t{seed}.png", "cached": cached, "seconds": 10, "model": "h3"}


shot_log: list = []


async def retake(seed: int) -> dict:
    shot_log.append(("seed", seed))
    return take(seed)


async def handheld(seed: int) -> dict:
    shot_log.append(("hand", seed))
    t = take(seed + 100000)   # another prompt: another file
    SEED_OF[t["mp4"].name] = seed + 100000
    return t


async def lips(mp4: Path):
    return LIPS.get(SEED_OF.get(Path(mp4).name))


def run(seed=1, budget=1, **kw):
    shot_log.clear()
    return asyncio.run(shotcheck.run(take(seed), seed, shotcheck.Judge(people=True), retake, budget, **kw))


BLACK = Problem("black", 0.0, 1.0, 1.0)
STILL = Problem("still", 0.0, 5.0, 0.5)
HERO = Problem("hero", 0.0, 0.0, 0.1)
BAD.clear()
o = run()
ok(o.seeds == [1] and o.seed == 1 and not o.log and not shot_log and o.seen is None, "a clean shot: no retake, nothing to say")
BAD[1] = [BLACK]
o = run()
ok(shot_log == [("seed", 1 + 7919)] and o.seed == 1 + 7919 and o.seeds == [1, 7920] and o.log[0]["why"] == ["black"] and o.log[0]["kept"],
   f"a severe problem: one more take with seed+7919, the clean one kept ({o.log})")
ok(o.shot["seconds"] == 20, "the kept retake's time counts both takes (render.run's sum)")
o = run(budget=0)
ok(not shot_log and o.seed == 1 and o.seen and o.seen[0]["code"] == "black", "«Пересъёмок: 0» - checks only, a badge")
BAD[7920] = [BLACK, BLACK]
BAD[1 + 2 * 7919] = [BLACK, BLACK, BLACK]
o = run(budget=2)
ok(o.seeds == [1, 7920, 1 + 2 * 7919] and o.seed == 1 and [x["kept"] for x in o.log] == [False, False],
   f"budget 2, both retakes worse: three takes, the first kept ({o.seeds})")
BAD.clear()
BAD[1] = [STILL]
o = run(still=True, still_take=handheld)
ok(shot_log == [("hand", 1)] and o.cam == "handheld" and o.seeds == [1], "a still singer: the same seed handheld, the handheld take kept, no new seed")
o = run(still=True)
ok(shot_log == [("seed", 7920)] and o.seed == 7920 and o.cam is None, "a still singer with no camera of the caller's: another seed")
o = run(still=False)
ok(not shot_log and o.seen and o.seen[0].get("quiet"), "`still` outside a singer: a quiet badge, no retake")
BAD.clear()
LIPS.update({1: 0.001, 7920: 0.05})
BAD[7920] = [BLACK]
o = run(lips=lips)
ok(shot_log == [("seed", 7920)] and o.seed == 7920 and o.lips == 0.05 and o.log[0]["why"] == ["mute"],
   "still lips: one more take, the livelier lips kept")
ok(len(o.log) == 1 and o.seen and o.seen[0]["code"] == "black", "... the budget spent: its black frames are a badge, not another retake")
LIPS.clear()
BAD.clear()
BAD[1] = [HERO]
o = run(hopeless=True)
ok(not shot_log and o.seed == 1, "a hero miss from a start frame that already misses her: no retake (render.unlike_frame)")
o = run(hopeless=False)
ok(shot_log == [("seed", 7920)], "... from a frame like her: a retake")
shot_log.clear()
o = asyncio.run(shotcheck.run(take(1, cached=True), 1, shotcheck.Judge(), retake, 3))
ok(not shot_log and o.found is None and o.seeds == [1], "a cached shot is not judged again")
BAD.clear()
BAD[1] = [Problem("frozen", 0.0, 2.0, 0.1)]
o = asyncio.run(shotcheck.run(take(1), 1, shotcheck.Judge(people=True), retake, 1, lips=lips))
LIPS[1] = 0.05
o2 = asyncio.run(shotcheck.run(take(1), 1, shotcheck.Judge(people=True), retake, 1, lips=lips))
ok(o.log and not o2.log, "a singer whose lips move is never `frozen`; one whose lips are not measured is")
LIPS.clear()

print("a new detector registers into the loop")
BAD.clear()
hands = {"on": False}
shotcheck.register(shotcheck.Check("hands", lambda mp4, j: [Problem("hands", 1.0, 0.0, 0.2)] if hands["on"] and SEED_OF.get(Path(mp4).name) == 1 else []),
                   severe=("hands",), names={"hands": ("лишние пальцы", "extra fingers")})
hands["on"] = True
o = run()
ok(o.log and o.log[0]["why"] == ["hands"] and o.seed == 7920 and checks.name("hands") in ("лишние пальцы", "extra fingers"),
   "a registered severe code asks for a retake and has its name")
shotcheck.register(shotcheck.Check("hands", lambda mp4, j: [Problem("text", 1.0, 0.0, 0.2)] if SEED_OF.get(Path(mp4).name) == 1 else []))
o = run()
ok(not o.log and o.seen and o.seen[0]["code"] == "text", "a code not registered as severe is a badge only")
shotcheck.CHECKS[:] = [c for c in shotcheck.CHECKS if c.name != "hands"]
checks.SEVERE.discard("hands")
ok([c.name for c in shotcheck.CHECKS] == ["clip"], "the built-in list: check_clip")
ok(checks.Problem("black", 0, 1, 1).severe and not checks.Problem("face", 0, 0, 0.1).severe and not checks.Problem("still", 0, 5, 1).severe,
   "severity as before: black severe, face and still not")

# ---------------------------------------------------------------------------------------------------------------
print("«Сцена» on the canvas: «Пересъёмок»")
SHOT_SEEDS: list[int] = []


async def fake_shoot(job, prompt, w, h, length, seed, loras, first, name, quality, *a, **k):
    key = name.rsplit("/", 1)[-1]
    out = tmp / "engine"
    out.mkdir(exist_ok=True)
    mp4, png = out / f"{key}.mp4", out / f"{key}.png"
    mp4.write_bytes(b"x")
    png.write_bytes(b"x")
    SEED_OF[f"{key}.mp4"] = seed
    SHOT_SEEDS.append(seed)
    return mp4, png


async def no_ahead(*a, **k):
    return []


jobs.shoot = fake_shoot
render.encode_ahead = no_ahead
render.lift_quiet = lambda mp4, prompt="": None


def scene_graph(data: dict) -> dict:
    return {"rev": 0, "nodes": [
        {"id": "p1", "type": "prompt", "position": {"x": 0, "y": 0}, "data": {"text": "A quiet lake at dawn, mist over the water."}},
        {"id": "s1", "type": "scene", "position": {"x": 300, "y": 0}, "data": {"title": "Озеро", "takes": [5], "take": 0, **data}}],
        "edges": [{"id": "e1", "source": "p1", "sourceHandle": "text", "target": "s1", "targetHandle": "prompt"}]}


def shoot(pid: str, targets: list[str]) -> dict:
    job = jobs.Job(id="t", params={}, kind="graph")
    return asyncio.run(graph.run(job, pid, targets, "draft")), job


BAD.clear()
BAD[5] = [BLACK]
proj = graph_io.new_project("checks-scene", "16:9", g=scene_graph({}))
pid = proj["id"]
SHOT_SEEDS.clear()
res, job = shoot(pid, ["s1"])
g = graph.load(pid)
d = graph.node(g, "s1")["data"]
ok(SHOT_SEEDS == [5, 5 + 7919], f"black frames: shot again with seed+7919 ({SHOT_SEEDS})")
ok(d["takes"] == [5, 5 + 7919] and d["take"] == 1, f"both takes stay the node's, the clean one is its take ({d.get('takes')}, {d.get('take')})")
st = graph.state(projects.load(pid), g)["nodes"]["s1"]
ok(st["state"] == "ready" and st.get("checked", {}).get("chosen") == 5 + 7919 and st["checked"]["log"][0]["why"] == ["black"],
   f"the card says what was checked, why it was shot again and which take won ({st.get('checked')})")
ok(not st.get("checks"), "the kept take has no badge")
first_take = next(t for t in st["takes"] if t["seed"] == 5)
rec = shotcheck.recorded(projects.folder(pid) / "scenes" / f"{first_take['key']}.mp4")
ok(rec and rec["seen"] and rec["seen"][0]["code"] == "black" and rec["run"]["chosen"] == 5 + 7919, "the first take keeps its own badge and the run")
SHOT_SEEDS.clear()
shoot(pid, ["s1"])
ok(SHOT_SEEDS == [], "shot again: everything cached, nothing judged again")

proj = graph_io.new_project("checks-off", "16:9", g=scene_graph({"retakes": 0}))
SHOT_SEEDS.clear()
shoot(proj["id"], ["s1"])
g = graph.load(proj["id"])
st = graph.state(projects.load(proj["id"]), g)["nodes"]["s1"]
ok(SHOT_SEEDS == [5] and graph.node(g, "s1")["data"]["takes"] == [5] and st.get("checks") and st["checks"][0]["code"] == "black",
   "«Пересъёмок: 0»: one shot, its black frames a badge")
ok(graph.retakes_of({}) == 1 and graph.retakes_of({"retakes": 9}) == shotcheck.MAX_RETAKES and graph.retakes_of({"retakes": "x"}) == 1,
   "«Пересъёмок»: 1 unless it says, at most MAX_RETAKES")
ok(graph.retakes_of({"role": "hero"}) == 0 and graph.retakes_of({"role": "hero", "retakes": 2}) == 2,
   "a beat clip's pool scene keeps its own rounds: 0 unless it says")

print("what a canvas scene is judged against (scene_judge)")
g = {"rev": 0, "nodes": [
    {"id": "ph", "type": "photo", "position": {"x": 0, "y": 0}, "data": {"file": "face.png"}},
    {"id": "t", "type": "prompt", "position": {"x": 0, "y": 300}, "data": {"text": "She sings."}},
    {"id": "sc", "type": "scene", "position": {"x": 300, "y": 0}, "data": {"cut": {"start": 1.0, "end": 3.0, "voice": True, "face": True}}},
    {"id": "st", "type": "scene", "position": {"x": 300, "y": 300}, "data": {}},
    {"id": "m", "type": "montage", "position": {"x": 600, "y": 0}, "data": {"faces": True}}],
    "edges": [{"id": "e1", "source": "ph", "sourceHandle": "image", "target": "m", "targetHandle": "face"},
              {"id": "e2", "source": "t", "sourceHandle": "text", "target": "sc", "targetHandle": "prompt"},
              {"id": "e3", "source": "sc", "sourceHandle": "clip", "target": "m", "targetHandle": "clips"},
              {"id": "e4", "source": "t", "sourceHandle": "text", "target": "st", "targetHandle": "prompt"},
              {"id": "e5", "source": "ph", "sourceHandle": "image", "target": "st", "targetHandle": "faces"}]}
p_ = graph_io.new_project("judge", "16:9", g=g)
Image.new("RGB", (32, 32)).save(projects.folder(p_["id"]) / "face.png")
c = graph.Ctx(projects.load(p_["id"]), graph.load(p_["id"]))
face = projects.folder(p_["id"]) / "face.png"
j, sings, still = graph.scene_judge(c, "sc", {"start": None, "refs": [], "track": None, "model": "h3"})
ok(j.hero == face and j.framing == "medium" and j.people and not sings, "a clip's scene marked `cut.face`: the montage's «лицо» is its hero (medium)")
j, sings, still = graph.scene_judge(c, "st", {"start": None, "refs": [face], "track": None, "model": "h3"})
ok(j.hero == face and j.reference == face and j.framing is None and j.people and not sings,
   "a story's scene with one face on «лица»: that face (judged against the start as before without the writer's framing)")
j, sings, still = graph.scene_judge(c, "sc", {"start": None, "refs": [], "track": Path("song.wav"), "model": "ltx23"})
ok(not sings, "a clip's scene with no «голос» song is no singer")

# ---------------------------------------------------------------------------------------------------------------
print("«Картинка» with a face: «Вариантов»")
SIM: dict[int, float | None] = {}
DRAWN: list[int] = []


async def fake_edit(job, prompt, refs, seed, w, h, dest, loras=(), pick=None):
    dest.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (32, 32), (seed % 255, 10, 10)).save(dest)
    DRAWN.append(seed)


async def fake_generate(job, prompt, seed, w, h, dest, loras=(), pick=None):
    dest.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (32, 32), (seed % 255, 10, 10)).save(dest)
    DRAWN.append(seed)
    return []


def seed_of_png(p: Path) -> int:
    return Image.open(p).getpixel((0, 0))[0]


picture.edit = fake_edit
picture.generate = fake_generate
frames.similarity = lambda frame, photo: SIM.get(seed_of_png(frame))
picture_checks.face_measure = lambda path, video_w: {"faces": 1, "eyes": 60.0, "big": True, "mouth": 0.0}


def pic_graph(extra: dict | None = None) -> dict:
    return {"rev": 0, "nodes": [
        {"id": "ph", "type": "photo", "position": {"x": 0, "y": 0}, "data": {"file": "face.png"}},
        {"id": "pc", "type": "picture", "position": {"x": 300, "y": 0}, "data": {"model": "flux2", "seed": 3, "prompt": "She sings on a rooftop.", **(extra or {})}}],
        "edges": [{"id": "e1", "source": "ph", "sourceHandle": "image", "target": "pc", "targetHandle": "ref"}]}


def new_pic(name: str, g: dict) -> str:
    p = graph_io.new_project(name, "16:9", g=g)
    Image.new("RGB", (32, 32)).save(projects.folder(p["id"]) / "face.png")
    return p["id"]


S2, S3 = 3 + 7919, 3 + 2 * 7919
SIM.update({3 % 255: 0.2, S2 % 255: 0.7, S3 % 255: 0.4})
pid = new_pic("pic-variants", pic_graph())
ok(graph.state(projects.load(pid), graph.load(pid))["nodes"]["pc"].get("judged") == "face", "a FLUX.2 Klein picture of a photo's face is judged")
DRAWN.clear()
shoot(pid, ["pc"])
a = graph.evaluate_node(graph.Ctx(projects.load(pid), graph.load(pid)), "pc")
ok(DRAWN == [3, S2] and a.state == "ready" and seed_of_png(a.path) == S2 % 255,
   f"the likest variant is the picture, it passed its aim: no third draw ({DRAWN})")
ok(a.checked and a.checked["seed"] == S2 and a.checked["ok"] and [v["face"] for v in a.checked["tried"]] == [0.2, 0.7],
   f"the record says what was tried and kept ({a.checked})")
ok(not list((projects.folder(pid) / "pictures").glob("*.v*.png")), "the other variants are gone")
SIM.update({3 % 255: 0.1, S2 % 255: 0.25, S3 % 255: 0.2})
pid = new_pic("pic-miss", pic_graph({"seed": 3}))
DRAWN.clear()
shoot(pid, ["pc"])
a = graph.evaluate_node(graph.Ctx(projects.load(pid), graph.load(pid)), "pc")
ok(DRAWN == [3, S2, S3] and a.checked["seed"] == S2 and a.checked["ok"] is False, "none passes: all variants drawn, the likest kept, not ok")
SIM.clear()
pid = new_pic("pic-noface", pic_graph())
DRAWN.clear()
shoot(pid, ["pc"])
ok(DRAWN == [3], "no face to judge: one draw, as frames.draw_one")
pid = new_pic("pic-one", pic_graph({"variants": 1}))
DRAWN.clear()
shoot(pid, ["pc"])
a = graph.evaluate_node(graph.Ctx(projects.load(pid), graph.load(pid)), "pc")
ok(DRAWN == [3] and a.checked is None, "«Вариантов: 1»: drawn once, as before")
pid = new_pic("pic-plain", {"rev": 0, "nodes": [{"id": "pc", "type": "picture", "position": {"x": 0, "y": 0}, "data": {"model": "krea2", "seed": 3, "prompt": "A lake."}}], "edges": []})
DRAWN.clear()
shoot(pid, ["pc"])
ok(DRAWN == [3] and not graph.state(projects.load(pid), graph.load(pid))["nodes"]["pc"].get("judged"), "a picture with no face to keep: one draw, not judged")

print("a portrait for others' faces: one face wanted")
from app import hero as hero_lib  # noqa: E402
FACES: dict[int, int] = {3 % 255: 2, S2 % 255: 1}
hero_lib.faces_on = lambda path, c=None: FACES.get(seed_of_png(path), 0)
pid = new_pic("portrait", {"rev": 0, "nodes": [
    {"id": "pt", "type": "picture", "position": {"x": 0, "y": 0}, "data": {"model": "krea2", "seed": 3, "prompt": "A portrait of a woman."}},
    {"id": "t", "type": "prompt", "position": {"x": 0, "y": 300}, "data": {"text": "She walks."}},
    {"id": "s", "type": "scene", "position": {"x": 300, "y": 0}, "data": {}}],
    "edges": [{"id": "e1", "source": "pt", "sourceHandle": "image", "target": "s", "targetHandle": "faces"},
              {"id": "e2", "source": "t", "sourceHandle": "text", "target": "s", "targetHandle": "prompt"}]})
DRAWN.clear()
shoot(pid, ["pt"])
a = graph.evaluate_node(graph.Ctx(projects.load(pid), graph.load(pid)), "pt")
ok(DRAWN == [3, S2] and seed_of_png(a.path) == S2 % 255 and a.checked["mode"] == "portrait", f"two faces, then one: the one-face portrait kept ({DRAWN})")

# ---------------------------------------------------------------------------------------------------------------
print("«Снять ролик» (render.run) through the same loop: its takes as before")


async def no_finish(*a, **k):
    return {"video": "video_draft.mp4"}


render.finish = no_finish
render.frame_count = lambda mp4: 121
from app import videomodels  # noqa: E402
videomodels.weights_missing = lambda c: []


def storyboard(seed: int) -> str:
    p = projects.create({"aspect": "16:9", "video_model": "h3", "quality": "draft"})
    p["plan"] = {"mode": "none", "seconds": 5, "cast": [], "scenes": [
        {"index": 0, "id": "a0", "kind": "new", "raw": "A quiet lake at dawn.", "prompt": "A quiet lake at dawn.", "seed": seed}]}
    projects.save(p)
    return p["id"]


BAD.clear()
BAD[11] = [BLACK]
pid = storyboard(11)
SHOT_SEEDS.clear()
res = asyncio.run(render.run(jobs.Job(id="r", params={}, kind="render"), pid))
s0 = projects.load(pid)["plan"]["scenes"][0]
ok(SHOT_SEEDS == [11, 11 + 7919] and res["shots"][0]["seed"] == 11 + 7919 and not res["shots"][0].get("checks"),
   f"black frames: one more take, the clean one in the video ({SHOT_SEEDS})")
ok(s0.get("takes") == [11, 11 + 7919] and s0.get("seed") == 11 + 7919, f"the scene keeps both takes, the retake chosen ({s0.get('takes')}, {s0.get('seed')})")
BAD[11 + 7919] = [BLACK, BLACK]
pid = storyboard(11)
SHOT_SEEDS.clear()
res = asyncio.run(render.run(jobs.Job(id="r", params={}, kind="render"), pid))
s0 = projects.load(pid)["plan"]["scenes"][0]
ok(SHOT_SEEDS == [11, 11 + 7919] and s0.get("seed") == 11 and s0.get("takes") == [11, 11 + 7919] and res["shots"][0]["checks"][0]["code"] == "black",
   "the retake worse: still one retake (the storyboard's budget), the first take in the video with its badge")
BAD.clear()
pid = storyboard(11)
SHOT_SEEDS.clear()
asyncio.run(render.run(jobs.Job(id="r", params={}, kind="render"), pid))
ok(SHOT_SEEDS == [11] and "takes" not in projects.load(pid)["plan"]["scenes"][0], "a clean shot: one take, nothing added")

# ---------------------------------------------------------------------------------------------------------------
print("the face audit of a «Склейка»: on unless switched off")
ok(graph.face_audit_on({"type": "join", "data": {}}) and not graph.face_audit_on({"type": "join", "data": {"faces": False}}),
   "a join audits by default, «Проверять лица» off stops it")
ok(not graph.face_audit_on({"type": "montage", "data": {}}) and graph.face_audit_on({"type": "montage", "data": {"faces": True}}),
   "a montage as before: only with its switch")
ok(not graph.face_audit_on({"type": "scene", "data": {"faces": True}}), "nothing else audits")

# ---------------------------------------------------------------------------------------------------------------
print("the face audit takes another take of a scene the next one begins with: the next is shot again, not an error")
MADE: list[str] = []
real = graph._make, graph.face_audit, graph.face_judged


async def fake_make(job, c, x, a):
    MADE.append(x)
    if x not in LOST:
        p = a.path or c.folder / "scenes" / f"{a.key}.mp4"   # a scene's file is named only once it is there
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(CLIP, p)
        Image.new("RGB", (64, 64), "#" + a.key[:6]).save(p.with_suffix(".png"))   # another take, another last frame
        p.with_suffix(".json").write_text('{"cuts": []}', encoding="utf-8")


async def other_take(job, pid, mid, quality, failed):
    graph.update(pid, lambda g: graph.node(g, "s1")["data"].update(takes=[1, 2], take=1))
    c = graph.Ctx(projects.load(pid), graph.load(pid), quality, failed)
    await fake_make(job, c, "s1", graph.evaluate_node(c, "s1"))


CLIP, LOST = tmp / "chain.mp4", set()
subprocess.run([config.FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=64x64:d=1:r=24", "-c:v", "libx264", str(CLIP)], check=True)
graph._make, graph.face_audit, graph.face_judged = fake_make, other_take, lambda c, x: True
sc = lambda i: {"id": f"s{i}", "type": "scene", "position": {"x": 300 * i, "y": 0}, "data": {"title": f"Сцена {i}", "takes": [i], "take": 0}}  # noqa: E731
tx = lambda i: {"id": f"p{i}", "type": "prompt", "position": {"x": 300 * i, "y": -300}, "data": {"text": f"A quiet lake, view {i}."}}  # noqa: E731
wire = lambda a, ah, b, bh: {"id": a + b, "source": a, "sourceHandle": ah, "target": b, "targetHandle": bh}  # noqa: E731
chain = {"rev": 0, "nodes": [sc(1), sc(2), tx(1), tx(2), {"id": "j", "type": "join", "position": {"x": 900, "y": 0}, "data": {"order": ["s1", "s2"]}}],
         "edges": [wire("p1", "text", "s1", "prompt"), wire("p2", "text", "s2", "prompt"), wire("s1", "frame", "s2", "start"),
                   wire("s1", "clip", "j", "clips"), wire("s2", "clip", "j", "clips")]}
res, job = shoot(graph_io.new_project("chain", "16:9", g=chain)["id"], ["j"])
ok(MADE == ["s1", "s2", "s1", "s2", "j"] and not res["errors"] and any("Сцена 2" in n for n in job.progress["notes"]), f"{MADE}, said in the notes")
MADE.clear()
LOST.add("s1")
try:
    shoot(graph_io.new_project("lost", "16:9", g=chain)["id"], ["s1"])
    ok(False, "a made scene without its file is an error")
except graph.EngineError as e:
    ok(MADE == ["s1"] and "файла нет" in str(e), "a made scene without its file is still an error, not a loop")
graph._make, graph.face_audit, graph.face_judged = real

# ---------------------------------------------------------------------------------------------------------------
print("the track's loudness at the «Выход»")
g = {"rev": 0, "nodes": [
    {"id": "sg", "type": "song", "position": {"x": 0, "y": 0}, "data": {}},
    {"id": "m", "type": "montage", "position": {"x": 300, "y": 0}, "data": {}},
    {"id": "j", "type": "join", "position": {"x": 300, "y": 300}, "data": {}},
    {"id": "o", "type": "output", "position": {"x": 600, "y": 0}, "data": {}},
    {"id": "o2", "type": "output", "position": {"x": 600, "y": 300}, "data": {}}],
    "edges": [{"id": "e", "source": "sg", "sourceHandle": "audio", "target": "m", "targetHandle": "track"},
              {"id": "e2", "source": "m", "sourceHandle": "video", "target": "o", "targetHandle": "video"},
              {"id": "e3", "source": "j", "sourceHandle": "video", "target": "o2", "targetHandle": "video"}]}
p = graph_io.new_project("loud", "16:9", g=g)
c = graph.Ctx(projects.load(p["id"]), graph.load(p["id"]))
ok(graph.carries_track(c, "o") and not graph.carries_track(c, "o2"), "a montage with a song on its «трек» is levelled; a story's join is not")
src = tmp / "quiet.mp4"
r = subprocess.run([config.FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=64x64:d=3", "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=3", "-af", "volume=-24dB", "-shortest", "-c:v", "libx264", "-c:a", "aac", str(src)],
                   capture_output=True, text=True)
if r.returncode:
    ok(False, f"ffmpeg made the test video: {r.stderr[-300:]}")
else:
    before = render.loudness(src)
    dest = tmp / "loud.mp4"
    lv = post.loudnorm(src, dest)
    after = render.loudness(dest) if dest.exists() else None
    ok(lv and after is not None and abs(after - post.TRACK_LUFS) <= 1.0, f"a quiet video to -14 LUFS ({before} -> {after}, {lv})")
    ok(post.loudnorm(dest, tmp / "again.mp4") is None and not (tmp / "again.mp4").exists(), "already -14: left as it is, nothing written")

checks.check_clip = real_check_clip

# ---------------------------------------------------------------------------------------------------------------
print("`hero` judges only a face it can judge")
import numpy as np  # noqa: E402


def row(nose=0.0, down=1.1, eyes=80.0, score=0.93, roll=0.0, width=200.0):
    """A YuNet row: the eyes `eyes` px apart, the nose `nose` eye distances aside, the mouth `down` below the eyes."""
    pts = np.array([[-0.5, 0], [0.5, 0], [nose, down * 0.55], [-0.35, down], [0.35, down]]) * eyes
    a = np.radians(roll)
    pts = pts @ np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]]) + 300
    return np.array([200, 200, width, width * 1.3, *pts.ravel(), score], np.float32)


ok(checks.frontal(row()) and checks.frontal(row(roll=30)) and checks.frontal(row(nose=0.2)), "facing the camera (a tilted or slightly turned head too)")
ok(not checks.frontal(row(nose=0.6)), "turned: the nose far off the middle")
ok(not checks.frontal(row(down=2.6)), "a profile: the eyes foreshortened")
ok(not checks.frontal(row(eyes=14)), "too small a face")
ok(not checks.frontal(row(score=0.84)), "a face the detector is unsure of")


class FakeRec:
    """The face of a frame is the frame's first pixel; a portrait is 100. Like itself 0.6, another 0.05."""
    def alignCrop(self, image, face):
        who = int(image[0, 0, 0])
        noise = np.random.default_rng(1).integers(0, 255, (112, 112, 1), np.uint8)
        crop = np.repeat(noise, 3, axis=2)
        crop[0, 0] = who
        return crop

    def feature(self, crop):
        return int(crop[0, 0, 0])

    def match(self, a, b, how):
        return 0.6 if b in (a, a - 1) else 0.05


real = (checks._confident_faces, checks._recognizer, checks.frames_at, checks.imread)
FRAMES: list = []   # (who, row) per frame of the shot


def frame(who: int, face) -> np.ndarray:
    im = np.zeros((4, 4, 3), np.uint8)
    im[0, 0] = who
    FACES_OF[who] = face
    return im


FACES_OF: dict = {}
checks._confident_faces = lambda im: [FACES_OF[int(im[0, 0, 0])]]
checks._recognizer = lambda: FakeRec()
checks.frames_at = lambda video, at=checks.FACE_AT: FRAMES
checks.imread = lambda path, flags=1: frame(100, row())
# frames by «who»: 99 - the hero facing, 98 - the hero in profile (scores low), 50 - another person facing
hero_front, hero_side, other = frame(99, row()), frame(98, row(nose=0.9)), frame(50, row())
FRAMES[:] = [hero_front] * 3 + [hero_side] * 6
ok(checks.hero_similarity(Path("v.mp4"), Path("p.png")) == 0.6, "she turns away after three frames: judged on the frontal ones, alike")
FRAMES[:] = [hero_front] * 2 + [hero_side] * 7
ok(checks.hero_similarity(Path("v.mp4"), Path("p.png")) is None, "too few frontal frames: cannot judge (no retake, no «alike»)")
FRAMES[:] = [other] * 9
ok(checks.hero_similarity(Path("v.mp4"), Path("p.png")) == 0.05, "a different frontal face is still caught")
checks._confident_faces, checks._recognizer, checks.frames_at, checks.imread = real

if __name__ == "__main__":
    print("FAILED: %d" % failed if failed else "all passed")
    sys.exit(1 if failed else 0)
